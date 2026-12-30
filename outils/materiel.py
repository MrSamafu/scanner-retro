"""Fabrique la reconnaissance du materiel (consoles, accessoires). Tourne dans GitHub Actions.

Chaque objet du catalogue recoit un vecteur : sa description lue par un modele image-texte,
combinee a des photos Wikimedia Commons quand il y en a. Les photos ne sont pas distribuees,
seulement leurs empreintes. Une partie des photos est mise de cote pour mesurer le resultat.
"""
import collections
import glob
import hashlib
import io
import json
import os
import random
import re
import shutil
import sys
import time
import unicodedata
import urllib.parse
import urllib.request

import numpy as np
import onnxruntime as ort
from huggingface_hub import hf_hub_download
from PIL import Image, ImageEnhance, ImageFilter
from transformers import AutoTokenizer

ICI = os.path.dirname(os.path.abspath(__file__))
WWW = os.path.join(ICI, '..', 'www')
CACHE = os.path.join(ICI, '..', 'cache')
RAP = os.path.join(ICI, '..', 'rapport')
UA = {'User-Agent': 'scanner-retro/0.2 (https://github.com/MrSamafu/scanner-retro)'}
os.makedirs(CACHE, exist_ok=True)
os.makedirs(RAP, exist_ok=True)
MODELES = {
    'siglip-b16': ('Xenova/siglip-base-patch16-224', 64, [.5] * 3, [.5] * 3),
}
GABARITS = ['a photo of a {}.', 'a close-up photo of a {} on a table.', 'a {}, video game hardware.', 'a photo of a used {} held in a hand.']
COULEURS = [('noir', 'black'), ('blanc', 'white'), ('gris', 'grey'), ('rouge', 'red'), ('bleu', 'blue'), ('vert', 'green'),
            ('jaune', 'yellow'), ('orange', 'orange'), ('violet', 'purple'), ('rose', 'pink'), ('doré', 'gold')]
lignes = []


def dit(*a):
    t = ' '.join(map(str, a))
    print(t, flush=True)
    lignes.append(t)
    open(os.path.join(RAP, 'materiel.txt'), 'w').write('\n'.join(lignes) + '\n')


def nz(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-9)


def catalogue():
    r = []
    for l in open(os.path.join(ICI, 'catalogue.txt'), encoding='utf8'):
        l = l.rstrip('\n')
        if l and l[0] != '#':
            c = l.split('|')
            assert len(c) == 8, l
            d = dict(zip(['type', 'nom', 'marque', 'plat', 'an', 'en', 'q', 'info'], c + [''] * 8))
            if d['type'] in 'CA' and not d['q']:
                d['q'] = d['nom']
            r.append(d)
    return r


codes = collections.Counter()


def lire(url, essais=8):
    for k in range(essais):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
        except urllib.error.HTTPError as e:
            codes[e.code] += 1
            if e.code == 404:
                return None
            # Wikimedia limite le debit : on attend le delai demande.
            time.sleep(min(120, max(int(e.headers.get('Retry-After') or 0), 5 * 2 ** min(k, 4))))
        except OSError:
            time.sleep(3)
    return None


etats = collections.Counter()


def api(p):
    x = lire('https://commons.wikimedia.org/w/api.php?' + urllib.parse.urlencode(p))
    return json.loads(x) if x else {'error': 'pas de reponse'}


def mots(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    return re.findall(r'[a-z]+|\d+', s)


EXCLU = set('logo icon screenshot pcb motherboard mainboard board inside internals teardown svg diagram schematic advertisement ad '
            'chart sales map store shop booth event expo conference people playing cosplay box boxes packaging manual cake'.split())


EXCLU |= set('patent plug connector cartridge price exhibit logos inserted port ports collection all and kiosk ad e3 launch reveal gamescom panel tournament crowd keynote presentation ceo press factory forza announcement'.split())
DEBUT = time.time()


PIECES = set('controller controllers gamepad joystick memory card cards cable cables adapter adaptor modem keyboard mouse stick remote motherboard '
             'open opened disassembled breakdown interior multitap pad pads gun battery charger power supply led screen port'.split())
CLES = []  # (objet, mots de la recherche), rempli apres lecture du catalogue


def cle(it, q):
    m = mots(q)
    return m if it['type'] != 'C' or len(m) < 2 else [x for x in m if x not in ('console', 'computer')]


def proprietaire(titre):
    """Objet le plus precis que le titre designe, ou None. Etiquette independante du modele."""
    l = mots(titre)
    t, colle = set(l), ''.join(l)
    r = None
    for i, m in CLES:
        if not all(x in t or (len(x) > 4 and x in colle) for x in m):
            continue
        if t & EXCLU - set(m):
            continue
        if C[i]['type'] == 'C' and (t & PIECES) - set(m) or C[i]['type'] == 'A' and t & {'console', 'wcontroller', 'set'} - set(m):
            continue
        k = (len(m), len(''.join(m)), C[i]['type'] == 'A')
        if r is None or k > r[0]:
            r = (k, i)
    return r and r[1]


def photos(i):
    r = {}
    for q in C[i]['q'].split(';'):
        for p in cherche(C[i], q, i):
            if proprietaire(p['t']) == i:
                r.setdefault(p['u'], p)
    r = list(r.values())
    # Reparties sur toute la liste : les premieres se ressemblent souvent.
    return r if len(r) <= MAXI else [r[int(k * len(r) / MAXI)] for k in range(MAXI)]


MAXI = 45


def cherche(it, q, i):
    """Photos Commons dont le titre contient tous les mots recherches : etiquette independante du modele."""
    f = os.path.join(CACHE, hashlib.md5(('v3' + q).encode()).hexdigest() + '.json')
    if os.path.exists(f):
        L = json.load(open(f))
    else:
        base = dict(action='query', format='json', prop='imageinfo', iiprop='url|mime|size|extmetadata', iiurlwidth=500,
                    iiextmetadatafilter='LicenseShortName|Artist')
        # D'abord les categories et les debuts de noms de fichiers : fiable, sans le moteur de recherche.
        court = re.sub(r' (console|controller|computer)$', '', q)
        marque = it['marque'].split(' / ')[0]
        pg, complet = {}, True
        req = [{'generator': 'categorymembers', 'gcmtitle': 'Category:' + c, 'gcmtype': 'file', 'gcmlimit': 100}
               for c in dict.fromkeys((q, q + 's', court))]
        for n in dict.fromkeys((court, f'{marque} {court}'.strip() if marque.lower() not in court.lower() else court)):
            req += [{'generator': 'allimages', 'gaiprefix': n.replace(' ', x), 'gailimit': 100} for x in ('-', '_')]
        for r in req:
            r = api({**base, **r})
            complet &= 'error' not in r
            for k, v in r.get('query', {}).get('pages', {}).items():
                pg.setdefault(k, {**v, 'index': len(pg)})
            time.sleep(.5)
        ok = sum(proprietaire(v['title'][5:]) == i for v in pg.values())
        if ok < 6 and time.time() - DEBUT < 1200 and etats['recherche occupee'] < 12:
            r = api({**base, 'generator': 'search', 'gsrnamespace': 6, 'gsrlimit': 30, 'gsrsearch': q + ' filetype:bitmap'})
            if 'error' in r:
                etats['recherche occupee'] += 1
                complet = complet and ok >= 3
            for k, v in r.get('query', {}).get('pages', {}).items():
                pg.setdefault(k, {**v, 'index': len(pg)})
        d = {'query': {'pages': pg}}
        etats['objets interroges'] += 1
        L = []
        for p in sorted(d.get('query', {}).get('pages', {}).values(), key=lambda p: p.get('index', 99)):
            i = (p.get('imageinfo') or [{}])[0]
            if i.get('mime') in ('image/jpeg', 'image/png') and i.get('width', 0) >= 300 and i.get('thumburl'):
                m = i.get('extmetadata', {})
                a = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', m.get('Artist', {}).get('value', ''))).strip()[:60]
                L.append(dict(t=p['title'][5:], u=i['thumburl'], page=i['descriptionurl'], lic=m.get('LicenseShortName', {}).get('value', ''), aut=a))
        if complet:  # sinon, sera retente a la prochaine fabrication
            json.dump(L, open(f, 'w'))
        time.sleep(1.2)
    return L


def image(p):
    f = os.path.join(CACHE, hashlib.md5(p['u'].encode()).hexdigest() + '.jpg')
    if not os.path.exists(f):
        d = lire(p['u'])
        time.sleep(.15)
        if not d:
            return None
        try:
            im = Image.open(io.BytesIO(d)).convert('RGBA')
        except Exception:
            return None
        bg = Image.new('RGBA', im.size, 'white')
        bg.alpha_composite(im)
        bg.convert('RGB').save(f, quality=90)
    return f


def carre(f):
    im = f if isinstance(f, Image.Image) else Image.open(f).convert('RGB')
    c = max(im.size)
    o = Image.new('RGB', (c, c), (127, 127, 127))
    o.paste(im, ((c - im.width) // 2, (c - im.height) // 2))
    return np.asarray(o.resize((224, 224), Image.BICUBIC), dtype='f4')


class Modele:
    def __init__(self, nom):
        self.depot, self.long, self.m, self.s = MODELES[nom]
        self.f = hf_hub_download(self.depot, 'onnx/vision_model_quantized.onnx')
        self.v = ort.InferenceSession(self.f)
        self.t = ort.InferenceSession(hf_hub_download(self.depot, 'onnx/text_model_quantized.onnx'))
        self.tok = AutoTokenizer.from_pretrained(self.depot)
        self.sortie = self.choix(self.v)

    @staticmethod
    def choix(s):
        n = [o.name for o in s.get_outputs()]
        return next(x for x in ('image_embeds', 'text_embeds', 'pooler_output') if x in n)

    def textes(self, L):
        r = []
        noms = {i.name for i in self.t.get_inputs()}
        for x in L:
            e = self.tok(x, padding='max_length' if self.long == 64 else False, truncation=True, max_length=self.long, return_tensors='np')
            d = {k: v.astype('i8') for k, v in e.items() if k in noms}
            if 'attention_mask' in noms and 'attention_mask' not in d:
                d['attention_mask'] = np.ones_like(d['input_ids'])
            r.append(self.t.run([self.choix(self.t)], d)[0][0])
        return nz(np.array(r))

    def images(self, F):
        r = []
        for f in F:
            x = ((carre(f) / 255 - self.m) / self.s).astype('f4').transpose(2, 0, 1)[None]
            r.append(self.v.run([self.sortie], {'pixel_values': x})[0][0])
        return nz(np.array(r))


C = catalogue()
dit(f'{len(C)} entrees :', dict(collections.Counter(c['type'] for c in C)))
CLES = [(i, cle(c, q)) for i, c in enumerate(C) for q in c['q'].split(';') if q]
vus, P = {}, []
for i, c in enumerate(C):
    if c['q']:
        for p in photos(i):
            f = image(p)
            if f:
                P.append((i, p, f))
                vus.setdefault(p['u'], set()).add(i)
boite = next(i for i, c in enumerate(C) if c['nom'] == 'Boîte de jeu')
nue = next(i for i, c in enumerate(C) if c['nom'] == 'Cartouche de jeu')
P += [(nue if 'cartouche' in f else boite, dict(t=os.path.basename(f), u=''), f) for f in sorted(glob.glob(os.path.join(ICI, '..', 'base', 'boites', '*.jpg')))]
Y = np.array([x[0] for x in P])
dit('nouvelles recherches', dict(etats))
dit(len(P), 'photos Wikimedia,', len(set(Y)), 'objets avec photo, codes', dict(codes))
dit('sans photo :', ', '.join(c['nom'] for i, c in enumerate(C) if c['q'] and i not in set(Y)))
rang = collections.Counter()
essai = []
for i in Y:
    rang[i] += 1
    essai.append(rang[i] % 3 == 0)  # une photo sur trois sert de test
essai = np.array(essai)
noms = [c['nom'] for c in C]
types = np.array([c['type'] for c in C])


def poids(T, V, masque, b):
    mt, mi = T.mean(0), V[masque].mean(0)
    W = []
    for i in range(len(C)):
        k = masque & (Y == i)
        # Sans photo : la description, deplacee vers l'espace des images.
        img = nz(V[k].mean(0)) if k.any() else nz(T[i] - mt + mi)
        W.append((1 - b) * (T[i] - mt) + b * (img - mi))
    return np.array(W)


def affine(W, x, y, lam, tours=250):
    """Ajuste les vecteurs sur les photos (regression logistique), sans trop s'eloigner du depart."""
    W0 = W * 30
    W, m, v = W0.copy(), 0, 0
    b = np.zeros(len(W))
    n = np.bincount(y, minlength=len(W))
    pw = 1 / np.sqrt(n[y])
    pw /= pw.sum()
    for t in range(1, tours + 1):
        z = x @ W.T
        z = np.exp(z - z.max(1, keepdims=True))
        z /= z.sum(1, keepdims=True)
        z[np.arange(len(y)), y] -= 1
        g = (z * pw[:, None]).T @ x + lam * (W - W0)
        m, v = .9 * m + .1 * g, .999 * v + .001 * g * g
        W = W - .05 * (m / (1 - .9 ** t)) / (np.sqrt(v / (1 - .999 ** t)) + 1e-8)
    return W / 30


def mesure(S, y):
    o = np.argsort(-S, 1)
    return np.mean(o[:, 0] == y), np.mean([a in b[:5] for a, b in zip(y, o)])


nom = 'siglip-b16'
m = Modele(nom)
T = nz(np.mean([m.textes([g.format(c['en']) for c in C]) for g in GABARITS], 0))
V = m.images([x[2] for x in P])
# Photos d'apprentissage les moins ressemblantes a la description (titre trompeur) : ecartees.
sim = np.einsum('ij,ij->i', V, T[Y])
garde = np.ones(len(P), bool)
for i in set(Y.tolist()):
    k = np.where((Y == i) & ~essai)[0]
    if len(k) >= 7:
        garde[k[np.argsort(sim[k])[:len(k) // 7]]] = False
app = ~essai & garde
dit(int((~garde).sum()), 'photos ecartees de l\'apprentissage')
# Chaque photo d'apprentissage revient deux fois, recadree, eclairee et inclinee autrement : plus proche d'un vrai telephone.
alea = random.Random(11)


def variante(f):
    im = Image.open(f).convert('RGB')
    w, h = im.size
    if alea.random() < .5:  # objet plus petit, sur un fond
        k = alea.uniform(1.15, 1.7)
        fond = Image.effect_noise((8, 8), 60).resize((int(w * k), int(h * k)), Image.BICUBIC).convert('RGB')
        fond = Image.blend(fond, Image.new('RGB', fond.size, tuple(alea.randrange(50, 235) for _ in range(3))), .75)
        fond.paste(im, (int((fond.width - w) * alea.random()), int((fond.height - h) * alea.random())))
        im = fond
    else:
        k = alea.uniform(.72, .95)
        x, y = int(w * (1 - k) * alea.random()), int(h * (1 - k) * alea.random())
        im = im.crop((x, y, x + int(w * k), y + int(h * k)))
    im = im.rotate(alea.uniform(-14, 14), Image.BICUBIC, fillcolor=(127, 127, 127))
    im = ImageEnhance.Brightness(im).enhance(alea.uniform(.55, 1.3))
    im = ImageEnhance.Color(im).enhance(alea.uniform(.6, 1.3))
    return im.filter(ImageFilter.GaussianBlur(alea.uniform(0, 1.6)))


def variantes(L):
    return np.concatenate([m.images([variante(x[2]) for x in L[a:a + 200]]) for a in range(0, len(L), 200)])


VA = [variantes(P) for _ in range(2)]
# Epreuve plus dure : les photos de test, degradees de la meme facon, jamais vues a l'apprentissage.
VE = VA[0][essai]


def empile(masque):
    return np.concatenate([V[masque]] + [v[masque] for v in VA]), np.concatenate([Y[masque]] * 3)


mi = V[app].mean(0)
XA, YA = empile(app)
X = V - mi  # centre : sans cela, quelques objets « attirent » toutes les photos
res = {}
for b in (.5,):  # .7 donne pareil
    W0 = poids(T, V, app, b)
    r = mesure(X[essai] @ W0.T, Y[essai])
    dit(f'photos {b:.2f} sans ajustement : top1 {r[0]:.0%} top5 {r[1]:.0%}')
    res[b, 0, 0] = (0, W0)
    for lam in (1e-6,):  # 1e-5 : un point de moins
        for nv, xa, ya in ((0, X[app], Y[app]), (1, XA - mi, YA)):
            W = affine(W0, xa, ya, lam)
            r, d = mesure(X[essai] @ W.T, Y[essai]), mesure((VE - mi) @ W.T, Y[essai])
            dit(f'   ajuste {lam} {"avec variantes" if nv else "sans variantes"} : photos {r[0]:.0%} {r[1]:.0%} | degradees {d[0]:.0%} {d[1]:.0%}')
            res[b, lam, nv] = (sum(r) + sum(d), W)
b, lam, nv = max(res, key=lambda k: res[k][0])
W = res[b, lam, nv][1]
dit('CHOIX', b, lam, nv, 'essai sur', int(essai.sum()), 'photos')
S = X[essai] @ W.T
# Echelle des probabilites : celle qui decrit le mieux les photos de test.
nll = {}
for e in (10, 15, 20, 30, 40, 60, 80, 120, 160):
    z = S * e
    z -= z.max(1, keepdims=True)
    nll[e] = -np.mean(z[np.arange(len(z)), Y[essai]] - np.log(np.exp(z).sum(1)))
ech = min(nll, key=nll.get)
z = np.exp(S * ech - (S * ech).max(1, keepdims=True))
pr = z / z.sum(1, keepdims=True)
o = np.argsort(-S, 1)
ok = o[:, 0] == Y[essai]
for s in (.3, .5, .7):
    k = pr.max(1) >= s
    dit(f'probabilite >= {s} : {k.mean():.0%} des photos, juste {ok[k].mean() if k.any() else 0:.0%}')
for t in 'CAJX':
    k = types[Y[essai]] == t
    dit('type', t, f'{k.sum()} photos, bon type {np.mean(types[o[k, 0]] == t):.0%}, bon objet {ok[k].mean():.0%}, dans les 5 {np.mean([y in x[:5] for y, x in zip(Y[essai][k], o[k])]):.0%}')
for j, i in enumerate(Y[essai]):
    if noms[i] in ('Manette Xbox One', 'Manette Xbox Series'):
        dit('  ', noms[i], '->', [noms[x] for x in o[j][:5]])
for j, i in enumerate(Y[essai]):
    if noms[i] in ('GameCube', 'Carte mémoire GameCube', 'Game Boy Player'):
        dit('  ', noms[i], '->', [f'{noms[x]} {pr[j][x]:.2f}' for x in o[j][:4]])
dit('photos par objet :', {noms[i]: n for i, n in collections.Counter(Y.tolist()).most_common()})
dit('Erreurs :')
F = [x for x, e in zip(P, essai) if e]
for j in np.where(~ok)[0][:60]:
    dit('  ', noms[Y[essai][j]], '->', [noms[x] for x in o[j][:3]], '|', F[j][1]['t'][:60])

# Plusieurs objets sur une photo : montages de photos de test, parcourus par zones comme dans l'appli.
FEN = [(x, y, .5) for y in (0, .25, .5) for x in (0, .25, .5)]
fam = [c['plat'] or c['nom'] for c in C]


def commun(a, b):
    x = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    y = max(0, min(a[1] + a[2], b[1] + b[2]) - max(a[1], b[1]))
    return x * y / (a[2] ** 2 + b[2] ** 2 - x * y)


def reperes(PR, seuil, iou):
    """Un objet par zone, en ecartant les doublons ; console et accessoire peuvent se chevaucher."""
    L = sorted(((PR[j].max(), int(PR[j].argmax()), FEN[j]) for j in range(len(FEN))), reverse=True)
    r = []
    for p, i, f in L:
        if p < seuil or types[i] not in 'CA' or any(i == k for _, k, _ in r):
            continue
        if any(commun(f, g) > iou and types[i] == types[k] for _, k, g in r):
            continue
        r.append((p, i, f))
    return r


rng = random.Random(5)
bons = [j for j in range(len(F)) if types[Y[essai][j]] in 'CA' and ok[j] and pr[j].max() > .5]
montages = []
for n in range(120):
    k = rng.sample(bons, rng.choice((2, 3, 3, 4)))
    if len({Y[essai][j] for j in k}) < len(k):
        continue
    fond = Image.new('RGB', (1000, 1000), tuple(rng.randrange(90, 230) for _ in range(3)))
    for j, (x, y) in zip(k, rng.sample([(0, 0), (1, 0), (0, 1), (1, 1)], len(k))):
        im = Image.open(F[j][2]).convert('RGB')
        im.thumbnail((rng.randrange(330, 480),) * 2)
        fond.paste(im, (x * 500 + rng.randrange(0, 501 - im.width), y * 500 + rng.randrange(0, 501 - im.height)))
    montages.append((fond, [int(Y[essai][j]) for j in k]))


def zones(im):
    c = im.width
    v = m.images([im.crop((int(x * c), int(y * c), int((x + s) * c), int((y + s) * c))) for x, y, s in FEN])
    z = (v - mi) @ W.T * ech
    z = np.exp(z - z.max(1, keepdims=True))
    return z / z.sum(1, keepdims=True)


ZP = [zones(im) for im, _ in montages]
seul = np.mean([len({int(x) for x in np.argsort(-((m.images([im]) - mi) @ W.T)[0])[:5]} & set(k)) / len(k) for im, k in montages])
dit(f'{len(montages)} montages de 2 a 4 objets. Sans parcours, dans les 5 premiers : {seul:.0%} des objets')
choix_z = None
for iou in (.2, .4):
    for se in (.4, .5, .6, .7, .8):
        v = n_ = t = 0
        for z, (_, k) in zip(ZP, montages):
            r = {i for _, i, _ in reperes(z, se, iou)}
            v += len(r & set(k))
            n_ += len(r)
            t += len(k)
        f = 1.25 * (v / max(1, n_)) * (v / t) / max(1e-9, .25 * v / max(1, n_) + v / t)  # la precision compte plus
        dit(f'  seuil {se} recouvrement {iou} : trouves {v / t:.0%}, justes {v / max(1, n_):.0%}')
        if choix_z is None or f > choix_z[0]:
            choix_z = (f, se, iou)
dit('CHOIX zones', choix_z)

# Par generation, de la plus ancienne a la plus recente.
def annee(i):
    a = C[i]['an'] or next((c['an'] for c in C if c['nom'] == C[i]['plat']), '')
    return int(a) if a.isdigit() else 0


def par_generation():
    SV = (VE - mi) @ W.T
    od = np.argsort(-SV, 1)
    for a, z in ((1970, 1983), (1984, 1987), (1988, 1993), (1994, 1997), (1998, 2004), (2005, 2012), (2013, 2030)):
        k = np.array([types[i] in 'CA' and a <= annee(i) <= z for i in Y[essai]])
        if k.any():
            ye = Y[essai][k]
            dit(f'GENERATION {a}-{z} ({k.sum()}) : premier {ok[k].mean():.0%}, dans les 5 {np.mean([y in x[:5] for y, x in zip(ye, o[k])]):.0%}'
                f' | photos degradees {np.mean(od[k, 0] == ye):.0%}, {np.mean([y in x[:5] for y, x in zip(ye, od[k])]):.0%}')
            c5 = collections.defaultdict(list)
            for y_, x in zip(ye, o[k]):
                c5[y_].append(y_ in x[:5])
            dit('   a renforcer :', ', '.join(f'{noms[i]} {np.mean(v):.0%} ({int((Y == i).sum())} photos)' for i, v in sorted(c5.items(), key=lambda t: np.mean(t[1])) if np.mean(v) < .8))


par_generation()


def vraies_cartouches():
    # Vraies cartouches : photos Wikimedia dont le titre nomme un jeu connu de la base.
    try:
        J = json.load(open(os.path.join(WWW, 'games.json')))
        lit = lambda f, t: np.fromfile(os.path.join(WWW, f), t)
        D = J['dim']
        js, jl = lit('js.bin', 'i1').reshape(-1, D).astype('f4'), lit('jl.bin', 'i1').reshape(-1, D).astype('f4')
        jp = lit('jp.bin', '<f4')
        nd = V.shape[1]
        R0, R1 = jp[2 * nd:2 * nd + D * nd].reshape(D, nd), jp[2 * nd + D * nd:].reshape(D, nd)
        colle = lambda s: re.sub('[^a-z0-9]', '', unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower())
        tj = [colle(g[0]) for g in J['jeux']]
        cc = set(J.get('consolesCartouche', []))
        hors = np.array([not ({g[1]} if isinstance(g[1], int) else set(g[1])) & cc for g in J['jeux']])
        longs = sorted({t for t in tj if len(t) >= 7}, key=len, reverse=True)
        R_ = []
        vuf = set()
        for q in ('Game Boy cartridge', 'SNES cartridge', 'NES cartridge', 'Nintendo 64 cartridge', 'Mega Drive cartridge', 'Famicom cartridge', 'Atari 2600 cartridge',
                  'Super Famicom cartridge', 'Game Boy Advance cartridge', 'Sega Genesis cartridge', 'Master System cartridge', 'Game cartridge', 'Game Gear cartridge',
                  'ColecoVision cartridge', 'Intellivision cartridge', 'Neo Geo cartridge', 'Atari cartridge'):
            for p in cherche({'marque': '', 'type': 'J'}, q, -1):
                c = colle(re.sub(r'\.\w+$', '', p['t']))
                t = next((t for t in longs if t in c), None)
                if t and p['u'] not in vuf and re.search('cart|cassette|module', p['t'], re.I) and not re.search(r'pcb|board|inside|back|box|placa|bottom|left|right|top\.|\bwith\b|chip|HVC-001|controller|commodore|arcadia|memory|2001', p['t'], re.I):
                    f = image(p)
                    if f:
                        vuf.add(p['u'])
                        R_.append((t, p['t'], f))
        if R_:
            vv = m.images([x[2] for x in R_])
            a1, a2 = nz((vv - jp[:nd]) @ R0.T) @ nz(js).T, nz((vv - jp[nd:2 * nd]) @ R1.T) @ nz(jl).T
            for lam in (0, .2, .5, 1, 2):
                f = a1 + lam * a2 - 5 * hors
                r = [list(dict.fromkeys(tj[k] for k in np.argsort(-l)[:40]))[:5] for l in f]
                dit(f'VRAIES CARTOUCHES ({len(R_)}), modele image-texte, poids du titre {lam} : premier {np.mean([x[0] == t[0] for x, t in zip(r, R_)]):.0%}, dans les 5 {np.mean([t[0] in x for x, t in zip(r, R_)]):.0%}')
            for t, x in zip(R_, r):
                dit('   ', 'ok ' if t[0] in x else 'RATE', t[1][:70], '->', x[:3])
    except Exception as e:
        dit('essai des vraies cartouches impossible :', repr(e)[:200])


vraies_cartouches()

# Couleur : description de l'objet dans chaque couleur, comparee a la moyenne des couleurs.
gen = {'C': 'video game console', 'A': 'game controller'}
CV = {t: nz(np.array([m.textes([f'a photo of a {c[1]} {g}.', f'a {c[1]} colored {g}'])[:].mean(0) for c in COULEURS])) for t, g in gen.items()}
n = g = 0
for (i, p, f), v in zip(P, V):
    t = set(mots(p['t']))
    k = [j for j, c in enumerate(COULEURS) if c[1] in t or (c[1] == 'grey' and 'gray' in t)]
    if len(k) == 1 and C[i]['type'] in CV and not set(mots(C[i]['q'])) & {COULEURS[k[0]][1]}:
        q = CV[C[i]['type']]
        n += 1
        g += int(np.argmax((q - q.mean(0)) @ v) == k[0])
dit(f'couleur juste : {g}/{n} photos dont le titre donne la couleur')

# Livraison : toutes les photos servent, test compris.
tout = garde
mi = V[tout].mean(0)
W = poids(T, V, tout, b)
if lam:
    xa, ya = empile(tout) if nv else (V[tout], Y[tout])
    W = affine(W, xa - mi, ya, lam)
q = np.abs(W).max() / 127
W8 = np.round(W / q).astype('i1')
W8.tofile(os.path.join(WWW, 'materiel.bin'))
objets = []
for i, c in enumerate(C):
    r = None
    k = np.where(Y == i)[0]
    if len(k) and c['type'] in 'CA':
        # Photo de reference : bien reconnue par le modele, pour eviter un titre trompeur.
        s = (V[k] - mi) @ W.T
        # Evan-Amos photographie le materiel seul, sur fond blanc : ideal comme reference.
        j = max(range(len(k)), key=lambda a: (s[a][i] > np.delete(s[a], i).max(), 'Amos' in P[k[a]][1].get('aut', ''), sim[k[a]]))
        p = P[k[j]][1]
        r = [p['u'], p['page'], p['aut'], p['lic']]
    objets.append([c['type'], c['nom'], c['marque'], c['plat'], c['an'], c['info'], r])
json.dump(dict(modele=nom, dim=int(W.shape[1]), pas=float(q), ech=ech, moy=m.m, ect=m.s, sortie=m.sortie, objets=objets,
               mi=[round(float(x), 5) for x in mi], biais=[round(float(x), 5) for x in -(W @ mi)], couleurs=[c[0] for c in COULEURS],
               zones=dict(seuil=.45, sur=.75, recouvrement=.2),
               cv={t: np.round(a - a.mean(0), 5).tolist() for t, a in CV.items()}),
          open(os.path.join(WWW, 'materiel.json'), 'w'), ensure_ascii=False, separators=(',', ':'))
shutil.copyfile(m.f, os.path.join(WWW, 'materiel.onnx'))
dit('sha256', hashlib.sha256(open(m.f, 'rb').read()).hexdigest(), m.depot)
# Quelques photos pour l'essai de l'interface.
os.makedirs(os.path.join(CACHE, 'essai'), exist_ok=True)
L = []
for j, i in enumerate(Y[essai]):
    if types[i] in 'CA' and (noms[i] == 'Manette Xbox One' and len(L) < 4 or j % max(1, len(F) // 14) == 0) and len(L) < 20:
        L.append([os.path.relpath(F[j][2], os.path.join(ICI, '..')), noms[i]])
json.dump(L, open(os.path.join(CACHE, 'essai', 'liste.json'), 'w'))
L = []
for n, (im, k) in enumerate(montages[:5]):
    f = os.path.join(CACHE, 'essai', f'montage-{n}.jpg')
    im.save(f)
    L.append([os.path.relpath(f, os.path.join(ICI, '..')), [noms[i] for i in k]])
json.dump(L, open(os.path.join(CACHE, 'essai', 'montages.json'), 'w'))
