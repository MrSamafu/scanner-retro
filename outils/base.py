"""Base des jeux. Tourne dans GitHub Actions, en trois etapes :
  liste          choisit les jaquettes (libretro-thumbnails) et lit les fiches (Wikidata)
  calcul K N     telecharge la part K sur N et calcule les empreintes
  fusion         assemble, mesure sur des photos simulees et ecrit les fichiers de l'appli
Les images ne sont pas distribuees, seulement leurs empreintes.
"""
import collections
import glob
import io
import json
import os
import random
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np

UA = {'User-Agent': 'scanner-retro/0.3 (https://github.com/MrSamafu/scanner-retro)'}
B = 'base'
os.makedirs(B, exist_ok=True)
# nom affiche -> (depot libretro ou None, nom anglais Wikidata)
P = {
    'Xbox': ('Microsoft - Xbox', 'Xbox'), 'Xbox 360': ('Microsoft - Xbox 360', 'Xbox 360'), 'Xbox One': (None, 'Xbox One'),
    'Xbox Series': (None, 'Xbox Series X and Series S'), 'PlayStation': ('Sony - PlayStation', 'PlayStation'),
    'PlayStation 2': ('Sony - PlayStation 2', 'PlayStation 2'), 'PlayStation 3': ('Sony - PlayStation 3', 'PlayStation 3'),
    'PlayStation 4': ('Sony - PlayStation 4', 'PlayStation 4'), 'PlayStation 5': (None, 'PlayStation 5'),
    'PSP': ('Sony - PlayStation Portable', 'PlayStation Portable'), 'PS Vita': ('Sony - PlayStation Vita', 'PlayStation Vita'),
    'NES': ('Nintendo - Nintendo Entertainment System', 'Nintendo Entertainment System'),
    'Famicom Disk System': ('Nintendo - Family Computer Disk System', 'Family Computer Disk System'),
    'Super Nintendo': ('Nintendo - Super Nintendo Entertainment System', 'Super Nintendo Entertainment System'),
    'Nintendo 64': ('Nintendo - Nintendo 64', 'Nintendo 64'), 'GameCube': ('Nintendo - GameCube', 'GameCube'),
    'Wii': ('Nintendo - Wii', 'Wii'), 'Wii U': ('Nintendo - Wii U', 'Wii U'), 'Nintendo Switch': (None, 'Nintendo Switch'),
    'Game Boy': ('Nintendo - Game Boy', 'Game Boy'), 'Game Boy Color': ('Nintendo - Game Boy Color', 'Game Boy Color'),
    'Game Boy Advance': ('Nintendo - Game Boy Advance', 'Game Boy Advance'), 'Nintendo DS': ('Nintendo - Nintendo DS', 'Nintendo DS'),
    'Nintendo 3DS': ('Nintendo - Nintendo 3DS', 'Nintendo 3DS'), 'Virtual Boy': ('Nintendo - Virtual Boy', 'Virtual Boy'),
    'Pokémon mini': ('Nintendo - Pokemon Mini', None), 'Master System': ('Sega - Master System - Mark III', 'Master System'),
    'Mega Drive': ('Sega - Mega Drive - Genesis', 'Sega Mega Drive'), 'Mega-CD': ('Sega - Mega-CD - Sega CD', 'Sega CD'),
    '32X': ('Sega - 32X', 'Sega 32X'), 'Game Gear': ('Sega - Game Gear', 'Game Gear'), 'Saturn': ('Sega - Saturn', 'Sega Saturn'),
    'Dreamcast': ('Sega - Dreamcast', 'Dreamcast'), 'SG-1000': ('Sega - SG-1000', 'SG-1000'),
    'PC Engine': ('NEC - PC Engine - TurboGrafx 16', 'TurboGrafx-16'), 'PC Engine CD': ('NEC - PC Engine CD - TurboGrafx-CD', None),
    'PC-FX': ('NEC - PC-FX', 'PC-FX'), 'Neo Geo': ('SNK - Neo Geo', 'Neo Geo'), 'Neo Geo CD': ('SNK - Neo Geo CD', 'Neo Geo CD'),
    'Neo Geo Pocket': ('SNK - Neo Geo Pocket', None), 'Neo Geo Pocket Color': ('SNK - Neo Geo Pocket Color', 'Neo Geo Pocket Color'),
    'WonderSwan': ('Bandai - WonderSwan', 'WonderSwan'), 'WonderSwan Color': ('Bandai - WonderSwan Color', None),
    'Atari 2600': ('Atari - 2600', 'Atari 2600'), 'Atari 5200': ('Atari - 5200', 'Atari 5200'), 'Atari 7800': ('Atari - 7800', 'Atari 7800'),
    'Atari Jaguar': ('Atari - Jaguar', 'Atari Jaguar'), 'Atari Lynx': ('Atari - Lynx', 'Atari Lynx'), 'Atari ST': ('Atari - ST', 'Atari ST'),
    'Amiga': ('Commodore - Amiga', 'Amiga'), 'Amiga CD32': ('Commodore - CD32', 'Amiga CD32'), 'Commodore 64': ('Commodore - 64', 'Commodore 64'),
    'MSX': ('Microsoft - MSX', 'MSX'), '3DO': ('The 3DO Company - 3DO', '3DO'), 'CD-i': ('Philips - CD-i', 'CD-i'),
    'ColecoVision': ('Coleco - ColecoVision', 'ColecoVision'), 'Intellivision': ('Mattel - Intellivision', 'Intellivision'),
}
MAUVAIS = re.compile(r'\((Beta|Proto|Demo|Sample|Pirate|Unl|Aftermarket|Taikenban|Kiosk|Program|Test|Hack|Debug|Promo|Possible|Update|'
                     r'Virtual Console|Disc [2-9]|Disk [2-9]|Side B|Trade Demo|PD|DLC|Theme|Avatar)[^)]*\)|\[(BIOS|b|h|t|a)|'
                     r'^Interactive Multi-Game|Action Replay|^Xploder|^GameShark|Magazine|Demo Disc|Demo CD', re.I)


def dit(*a):
    print(*a, flush=True)
    os.makedirs('rapport', exist_ok=True)
    print(*a, file=open('rapport/base.txt', 'a'))


def lire(u, h=None, essais=6, data=None):
    for k in range(essais):
        try:
            return urllib.request.urlopen(urllib.request.Request(u, data=data, headers={**UA, **(h or {})}), timeout=90).read()
        except urllib.error.HTTPError as e:
            if e.code in (404, 451):
                return None
            time.sleep(min(90, max(int(e.headers.get('Retry-After') or 0), 4 * 2 ** k)))
        except OSError:
            time.sleep(3 * (k + 1))
    return None


def norme(t):
    t = unicodedata.normalize('NFKD', t).encode('ascii', 'ignore').decode().lower().replace('&', ' and ')
    m = re.match(r'(.*), (the|a|le|la|les|l\')( - .*)?$', t)
    if m:
        t = f'{m[2]} {m[1]}{m[3] or ""}'
    return re.sub(r'[^a-z0-9]+', '', re.sub(r'\b(the|a|le|la|les)\b', ' ', t))


QID = {'Xbox': 'Q132020', 'Xbox 360': 'Q48263', 'Xbox One': 'Q13361286', 'PlayStation': 'Q10677', 'PlayStation 2': 'Q10680', 'PlayStation 3': 'Q10683',
       'PlayStation 4': 'Q5014725', 'PlayStation 5': 'Q63184502', 'Nintendo Switch': 'Q19610114', 'GameCube': 'Q182172', 'Game Boy Advance': 'Q188642',
       'Mega Drive': 'Q10676', 'Master System': 'Q209868', 'Game Gear': 'Q751719', 'Saturn': 'Q200912', 'Dreamcast': 'Q184198', 'Mega-CD': 'Q1047516',
       '32X': 'Q1063978', 'Atari ST': 'Q627302', 'Amiga': 'Q100047', '3DO': 'Q229429', 
       'Neo Geo Pocket Color': 'Q1977455'}
pannes = collections.Counter()


def sparql(q):
    for k in range(5):
        try:
            r = urllib.request.Request('https://query.wikidata.org/sparql', urllib.parse.urlencode({'query': q}).encode(),
                                       {**UA, 'Accept': 'application/sparql-results+json'})
            d = json.loads(urllib.request.urlopen(r, timeout=90).read())
            time.sleep(1)
            return [{k: v['value'] for k, v in r.items()} for r in d['results']['bindings']]
        except urllib.error.HTTPError as e:
            pannes[e.code] += 1
            time.sleep(min(120, max(int(e.headers.get('Retry-After') or 0), 10 * (k + 1))))
        except (OSError, ValueError) as e:  # delai depasse, reponse coupee
            pannes[type(e).__name__] += 1
            time.sleep(10)
    return []


def plateforme(nom, wd):
    """Identifiant Wikidata : celui de la liste si son nom colle, sinon recherche par nom."""
    c = [QID[nom]] if nom in QID else []
    x = lire('https://www.wikidata.org/w/api.php?' + urllib.parse.urlencode(dict(action='wbsearchentities', search=wd, language='en', format='json', limit=7)))
    c += [e['id'] for e in json.loads(x or b'{}').get('search', [])]
    m = {}
    if c:
        v = ' '.join('wd:' + e for e in dict.fromkeys(c))
        for r in sparql(f'SELECT ?p ?l (COUNT(?g) AS ?n) WHERE {{ VALUES ?p {{ {v} }} ?g wdt:P400 ?p . ?p rdfs:label ?l FILTER(LANG(?l) IN ("en", "mul")) }} GROUP BY ?p ?l'):
            # Nom exact, avec ou sans la marque : « Xbox » ne doit pas donner « Xbox Series ».
            if norme(r['l']) in {m + norme(wd) for m in ('', 'nintendo', 'sega', 'sony', 'microsoft', 'philips', 'snk', 'bandai', 'atari', 'commodore')}:
                m[r['p'].rsplit('/', 1)[1]] = (int(r['n']), r['l'])
    e = max(m, key=lambda k: m[k][0]) if m else None
    return e, m.get(e)


def liste():
    # Reprise : les jaquettes d'une fabrication precedente, pour ne refaire que les fiches.
    vieux = json.load(open('ancien/jaquettes.json')) if os.path.exists('ancien/jaquettes.json') else None
    tete = {'Authorization': 'Bearer ' + os.environ['GH_TOKEN'], 'Accept': 'application/vnd.github+json'}
    I, W = [], {}
    for nom, (dep, wd) in P.items():
        n = 0
        if dep and not vieux:
            r = 'https://api.github.com/repos/libretro-thumbnails/' + dep.replace(' ', '_') + '/git/trees/'
            racine = json.loads(lire(r + 'master', tete) or b'{"tree":[]}')
            sha = next((t['sha'] for t in racine['tree'] if t['path'] == 'Named_Boxarts'), None)
            arbre = json.loads(lire(r + sha, tete) or b'{"tree":[]}') if sha else {'tree': []}
            g = {}
            for t in arbre['tree']:
                f = t['path']
                if not f.endswith('.png') or t['mode'] == '120000' or t.get('size', 0) < 1500 or MAUVAIS.search(f):
                    continue
                f = f[:-4]
                m = re.search(r'\(([^)]*)\)', f)
                reg = m[1] if m else ''
                z = ('EU' if re.search('Europe|World|France|Germany|Spain|Italy|United Kingdom|Australia|Netherlands|Sweden', reg)
                     else 'US' if 'USA' in reg else 'JP' if 'Japan' in reg else 'XX')
                titre = f.split(' (')[0].replace('_', '&' if ' _ ' in f else '-')
                c = (norme(titre), z)
                # Une image par titre et par zone : de preference sans mention (Rev, Alt...).
                s = (0 if re.search('Europe|World|France|USA|Japan', reg) else 1, f.count('('), len(f))
                if c[0] and (c not in g or s < g[c][0]):
                    g[c] = (s, dict(t=titre, p=nom, r=reg if z != 'XX' else '', f=f, d=dep))
            I += [v[1] for v in g.values()]
            n = len(g)
            if arbre.get('truncated'):
                dit('liste tronquee :', nom)
        w = {}
        if wd:
            e, det = plateforme(nom, wd)
            if e:
                for l in ('fr', 'mul', 'en'):  # l'anglais en dernier : il l'emporte comme titre principal
                    for x in sparql(f'SELECT ?g ?l WHERE {{ ?g wdt:P400 wd:{e} ; rdfs:label ?l FILTER(LANG(?l)="{l}") }}'):
                        y = w.setdefault(x['g'], dict(t='', f=''))
                        y['t'] = x['l']
                        if l == 'fr':
                            y['f'] = x['l']
                for x in sparql(f'SELECT ?g ?d WHERE {{ ?g wdt:P400 wd:{e} ; wdt:P577 ?d }}'):
                    y = w.get(x['g'])
                    if y and x['d'][:4].isdigit() and x['d'][:4] < (y.get('a') or '9999'):
                        y['a'] = x['d'][:4]
                for k, pr, l in (('ed', 'P123', 'en'), ('dev', 'P178', 'en'), ('g', 'P136', 'fr')):
                    for x in sparql(f'SELECT ?g ?n WHERE {{ ?g wdt:P400 wd:{e} ; wdt:{pr} ?o . ?o rdfs:label ?n FILTER(LANG(?n) IN ("{l}", "mul")) }}'):
                        if x['g'] in w:
                            w[x['g']].setdefault(k, x['n'])
            dit('   Wikidata', nom, e, det)
        W[nom] = list(w.values())
        dit(f'{nom:22} {n:6} jaquettes {len(w):6} fiches Wikidata')
    if vieux:
        I = [{k: x[k] for k in ('t', 'p', 'r', 'f', 'd')} for x in vieux]
    else:
        random.Random(1).shuffle(I)
    dit('reponses en erreur', dict(pannes))
    # Titres connus de Wikidata mais sans jaquette : reconnus par le texte.
    avec = {(norme(x['t']), x['p']) for x in I}
    X, vus = [], set(avec)
    for nom, L in W.items():
        for x in L:
            c = (norme(x['t']), nom)
            if c[0] and c not in vus:
                vus.add(c)
                X.append(dict(t=x['t'], p=nom))
    # Completer les fiches.
    fiche = {}
    for nom, L in W.items():
        for x in L:
            for t in {x['t'], x['f']}:
                if t:
                    fiche.setdefault((norme(t), nom), x)
    ok = 0
    for x in I + X:
        w = fiche.get((norme(x['t']), x['p']))
        if w:
            ok += 1
            x.update({k: w[k] for k in ('a', 'ed', 'dev', 'g') if w.get(k)})
    json.dump(I, open(f'{B}/jaquettes.json', 'w'), ensure_ascii=False)
    json.dump(X, open(f'{B}/textes.json', 'w'), ensure_ascii=False)
    dit(len(I), 'jaquettes,', len(X), 'titres sans jaquette,', ok, 'fiches completees')


# ---------- Empreintes ----------
def modeles():
    import cv2
    import onnxruntime as ort
    from huggingface_hub import hf_hub_download
    m = ort.InferenceSession('www/model.onnx')
    s = ort.InferenceSession(hf_hub_download('Xenova/siglip-base-patch16-224', 'onnx/vision_model_quantized.onnx'))

    def mob(L):  # images BGR
        x = np.stack([cv2.resize(i, (224, 224), interpolation=cv2.INTER_AREA)[:, :, ::-1] for i in L]).transpose(0, 3, 1, 2).astype('f4')
        return m.run(None, {'x': x})[0]

    def sig(L):
        r = []
        for i in L:
            h, w = i.shape[:2]
            c = max(h, w)
            o = np.full((c, c, 3), 127, np.uint8)
            o[(c - h) // 2:(c - h) // 2 + h, (c - w) // 2:(c - w) // 2 + w] = i
            o = cv2.resize(o, (224, 224), interpolation=cv2.INTER_AREA)[:, :, ::-1]
            v = s.run(['pooler_output'], {'pixel_values': ((o / 255 - .5) / .5).astype('f4').transpose(2, 0, 1)[None]})[0][0]
            r.append(v / np.linalg.norm(v))
        return np.array(r)
    return mob, sig


def telecharge(x):
    from PIL import Image
    u = 'https://raw.githubusercontent.com/libretro-thumbnails/' + x['d'].replace(' ', '_') + '/master/Named_Boxarts/' + urllib.parse.quote(x['f']) + '.png'
    d = lire(u)
    try:
        im = Image.open(io.BytesIO(d)).convert('RGBA')
        bg = Image.new('RGBA', im.size, 'white')
        bg.alpha_composite(im)
        im = bg.convert('RGB')
        im.thumbnail((640, 640))
        return np.asarray(im)[:, :, ::-1].copy() if min(im.size) > 60 else None
    except Exception:
        return None


def calcul(k, n):
    import cv2
    I = json.load(open(f'{B}/jaquettes.json'))
    J = list(range(k, len(I), n))
    vieux = f'ancien/part-{k}.npz'
    if os.path.exists(vieux):
        J = []
    else:
        mob, sig = modeles()
    ids, M, S = [], [], []
    os.makedirs(f'{B}/essai', exist_ok=True)
    t = time.time()
    with ThreadPoolExecutor(12) as ex:
        for a in range(0, len(J), 64):
            for j, im in zip(J[a:a + 64], ex.map(lambda j: telecharge(I[j]), J[a:a + 64])):
                if im is None:
                    continue
                ids.append(j)
                M.append(mob([im])[0])
                S.append(sig([im])[0])
                if j % 60 == 0:
                    cv2.imwrite(f'{B}/essai/{j}.jpg', im, [cv2.IMWRITE_JPEG_QUALITY, 92])
            print(a, len(J), round(time.time() - t), flush=True)
    # Titres sans jaquette, et titres des images d'essai pour mesurer la lecture du texte.
    X = json.load(open(f'{B}/textes.json'))
    X = X + [dict(t=x['t'], p=x['p']) for x in I]
    T = textes([f"{x['t']}, {x['p']} video game box cover" for x in X[k::n]])
    if os.path.exists(vieux):
        z = np.load(vieux)
        ids, M, S = z['ids'], z['M'], z['S']
    np.savez(f'{B}/part-{k}.npz', ids=ids, M=np.array(M, 'f4'), S=np.array(S, 'f4'), xi=np.arange(k, len(X), n), T=T.astype('f4'))


def textes(L):
    import onnxruntime as ort
    from huggingface_hub import hf_hub_download
    from transformers import AutoTokenizer
    d = 'Xenova/siglip-base-patch16-224'
    s = ort.InferenceSession(hf_hub_download(d, 'onnx/text_model_quantized.onnx'))
    tok = AutoTokenizer.from_pretrained(d)
    nom = s.get_inputs()[0].name
    r = []
    for t in L:
        e = tok(t, padding='max_length', truncation=True, max_length=64, return_tensors='np')['input_ids'].astype('i8')
        v = s.run(['pooler_output'], {nom: e})[0][0]
        r.append(v / np.linalg.norm(v))
    return np.array(r)


# ---------- Assemblage et mesure ----------
def nz(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-9)


def scene(im, dur):
    """Photo simulee : renvoie la scene entiere et les vrais coins."""
    import cv2
    h, w = im.shape[:2]
    W, H = 900, 1200
    k = min(W * .72 / w, H * .72 / h)
    cw, ch = w * k, h * k
    x0, y0 = (W - cw) / 2, (H - ch) / 2
    q = np.float32([[x0, y0], [x0 + cw, y0], [x0 + cw, y0 + ch], [x0, y0 + ch]]) + np.random.uniform(-1, 1, (4, 2)) * (45 if dur else 22)
    a = np.radians(random.uniform(-7, 7))
    c = q.mean(0)
    q = ((q - c) @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]]) + c).astype('f4')
    A = cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]), q)
    bg = cv2.resize(np.random.randint(30, 220, (7, 6, 3), np.uint8), (W, H), interpolation=cv2.INTER_CUBIC)
    m = cv2.warpPerspective(np.ones((h, w), 'f4'), A, (W, H))[..., None]
    p = cv2.warpPerspective(im, A, (W, H)).astype('f4') * m + bg * (1 - m)
    yy, xx = np.mgrid[0:H, 0:W].astype('f4')
    gx, gy = random.uniform(x0, x0 + cw), random.uniform(y0, y0 + ch)
    p *= (.55 if dur else .75) + (.6 if dur else .4) * (xx / W if random.random() < .5 else yy / H)[..., None]
    p += random.uniform(60, 190 if dur else 110) * np.exp(-(((xx - gx) * random.uniform(.5, 1)) ** 2 + (yy - gy) ** 2) / (2 * (110 if dur else 70) ** 2))[..., None]
    p *= np.random.uniform(.85, 1.15, 3)
    p = cv2.GaussianBlur(p, (0, 0), random.uniform(.8, 3 if dur else 1.8)) + np.random.normal(0, 7, p.shape)
    return p.clip(0, 255).astype('u1'), q


def redresse(p, q, cote=448):
    import cv2
    q = np.float32(q)
    r = np.linalg.norm(q[1] - q[0]) / max(1, np.linalg.norm(q[3] - q[0]))
    w, h = (cote, int(cote / r)) if r > 1 else (int(cote * r), cote)
    return cv2.warpPerspective(p, cv2.getPerspectiveTransform(q, np.float32([[0, 0], [w, 0], [w, h], [0, h]])), (w, h), borderMode=cv2.BORDER_REPLICATE)


def carre(p, q):
    import cv2
    a, b = q.min(0), q.max(0)
    s = max(b - a) * 1.04
    c = (a + b) / 2
    return cv2.warpAffine(p, np.float32([[448 / s, 0, 224 - c[0] * 448 / s], [0, 448 / s, 224 - c[1] * 448 / s]]), (448, 448), borderValue=(127,) * 3)


def fusion():
    import cv2
    random.seed(3)
    np.random.seed(3)
    I = json.load(open(f'{B}/jaquettes.json'))
    X = json.load(open(f'{B}/textes.json'))
    Z = [np.load(f) for f in sorted(glob.glob(f'{B}/part-*.npz'))]
    ids = np.concatenate([z['ids'] for z in Z])
    o = np.argsort(ids)
    ids = ids[o]
    M = np.concatenate([z['M'] for z in Z])[o]
    S = np.concatenate([z['S'] for z in Z])[o]
    xi = np.concatenate([z['xi'] for z in Z])
    ox = np.argsort(xi)
    T = np.concatenate([z['T'] for z in Z])[ox]
    dit(len(ids), 'empreintes sur', len(I), 'jaquettes ;', len(X), 'titres sans jaquette')
    D = 256
    M2 = nz(M[:, :D])
    mu = S.mean(0)
    w, V = np.linalg.eigh(np.cov((S - mu).T.astype('f8')))
    w, V = w[::-1], V[:, ::-1]
    cle = np.array([norme(I[i]['t']) + '|' + I[i]['p'] for i in ids])
    tit = np.array([norme(I[i]['t']) for i in ids])
    pos = {i: n for n, i in enumerate(ids)}
    E = [int(os.path.basename(f)[:-4]) for f in glob.glob(f'{B}/essai/*.jpg')]
    E = [e for e in E if e in pos]
    random.shuffle(E)
    E = E[:450]
    y = np.array([pos[e] for e in E])
    mob, sig = modeles()
    Q = {}
    for nom, dur in (('normale', 0), ('difficile', 1)):
        L = [scene(cv2.imread(f'{B}/essai/{e}.jpg'), dur) for e in E]
        for cad in ('cadre', 'coins'):
            m, s, r = [], [], []
            for p, q in L:
                if cad == 'cadre':  # cadre droit de l'appli, pose a peu pres
                    a, b = q.min(0), q.max(0)
                    d = (b - a) * np.random.uniform(-.02, .1, 2)
                    a, b = a - d, b + d
                    q = np.float32([a, [b[0], a[1]], b, [a[0], b[1]]])
                else:
                    q = q + np.random.uniform(-14, 14, (4, 2)).astype('f4')
                c = q.mean(0)
                m.append(mob([redresse(p, c + (q - c) * k) for k in (1, .93)]))
                s.append(sig([carre(p, q)])[0])
                r.append(sig([redresse(p, q)])[0])
            Q[nom, cad] = (np.array(m)[:, :, :D], np.array(s), np.array(r))
    meilleur = None
    for pw in (.25, .5):
        R = V[:, :D] * w[:D] ** -pw
        S2 = nz((S - mu) @ R)
        for v in (0,):  # (1 : redresse, meme resultat a 1 point pres et deux fois plus lent) SigLIP sur le carre autour du cadre, ou sur la jaquette redressee
            for a in (0, .3, .5, .7, 1):
                if a == 1 and (v or pw == .5):
                    continue
                t, l = 0, []
                for k, (m, s, r) in Q.items():
                    sm = np.maximum(nz(m[:, 0]) @ M2.T, nz(m[:, 1]) @ M2.T)
                    ss = nz(((r if v else s) - mu) @ R) @ S2.T
                    f = a * sm + (1 - a) * ss
                    top = np.argpartition(-f, 12, 1)[:, :12]
                    t1 = t5 = 0
                    for j in range(len(y)):
                        c = list(dict.fromkeys(cle[top[j][np.argsort(-f[j][top[j]])]]))
                        t1 += c[0] == cle[y[j]]
                        t5 += cle[y[j]] in c[:5]
                    l.append(f'{k[0][:5]}/{k[1]} {t1 / len(y):.0%} {t5 / len(y):.0%}')
                    t += t1 + t5
                dit(f'pca {pw} {"redresse" if v else "carre   "} mobile {a} :', ' | '.join(l))
                if not meilleur or t > meilleur[0]:
                    meilleur = (t, pw, v, a)
    _, pw, v, a = meilleur
    dit('CHOIX', meilleur)
    R = V[:, :D] * w[:D] ** -pw
    S2 = nz((S - mu) @ R)
    bon, faux = [], []
    for k, (m, s, r) in Q.items():
        f = a * np.maximum(nz(m[:, 0]) @ M2.T, nz(m[:, 1]) @ M2.T) + (1 - a) * nz(((r if v else s) - mu) @ R) @ S2.T
        for j in range(len(y)):
            g = tit == tit[y[j]]
            bon.append(f[j][g].max())
            faux.append(f[j][~g].max())
    # « Tres probable » : au moins 95 % de titres justes a partir de cette ressemblance,
    # et au-dessus de ce qu'obtiennent 80 % des jeux absents de la base.
    juste, haut = [], []
    for k, (m, s, r) in Q.items():
        f = a * np.maximum(nz(m[:, 0]) @ M2.T, nz(m[:, 1]) @ M2.T) + (1 - a) * nz(((r if v else s) - mu) @ R) @ S2.T
        j = f.argmax(1)
        haut += f.max(1).tolist()
        juste += (tit[j] == tit[y]).tolist()
    haut, juste = np.array(haut), np.array(juste)
    dit('titre juste en premier', f'{juste.mean():.0%}', '| absents, quantiles 50 80 90 95 :', np.quantile(faux, [.5, .8, .9, .95]).round(2))
    # Les erreurs restantes sont surtout la meme jaquette sous un autre nom de region : l'appli
    # les traite en refusant « tres probable » quand un autre titre est presque aussi proche.
    for t in np.arange(.4, .8, .05):
        dit(f'   ressemblance >= {t:.2f} : {np.mean(haut >= t):.0%} des photos, titre juste {juste[haut >= t].mean():.0%}, absents acceptes {np.mean(np.array(faux) >= t):.0%}')
    sur = float(np.quantile(faux, .8))
    peut = float(min(np.quantile(faux, .5), sur - .05))
    dit(f'seuils sur {sur:.2f} ({np.mean(haut >= sur):.0%} des photos, juste {juste[haut >= sur].mean():.0%}) peut {peut:.2f} ({np.mean(np.array(bon) >= peut):.0%})')

    # Lecture du titre : les jaquettes d'essai sont cherchees par leur seul titre.
    mt = T.mean(0)
    wt, Vt = np.linalg.eigh(np.cov((T - mt).T.astype('f8')))
    wt, Vt = wt[::-1], Vt[:, ::-1]
    nX = len(X)
    ct = np.array([norme(x['t']) + '|' + x['p'] for x in X] + [norme(x['t']) + '|' + x['p'] for x in I])
    tt = np.array([c.split('|')[0] for c in ct])
    mt5 = None
    for pw2 in (0, .15, .25):
        Rt = Vt[:, :D] * wt[:D] ** -pw2
        T2 = nz((T - mt) @ Rt)
        l, tot = [], 0
        for k, (m, s, r) in Q.items():
            f = nz(((r if v else s) - mu) @ Rt) @ T2.T
            top = np.argsort(-f, 1)[:, :25]
            t5 = np.mean([tt[nX + E[j]] in list(dict.fromkeys(tt[top[j]]))[:5] for j in range(len(y))])
            l.append(f'{k[0][:5]}/{k[1]} top5 {t5:.0%}')
            tot += t5
        dit(f'titre seul, pca {pw2} :', ' | '.join(l))
        if not mt5 or tot > mt5[0]:
            mt5 = (tot, pw2)
    Rt = Vt[:, :D] * wt[:D] ** -mt5[1]
    T2 = nz((T[:nX] - mt) @ Rt)

    def i8(A):
        q = np.abs(A).max() / 127
        return np.round(A / q).astype('i1')
    i8(M2).tofile('www/jm.bin')
    i8(S2).tofile('www/js.bin')
    i8(T2).tofile('www/jt.bin')
    np.concatenate([mu, mu, R.T.ravel(), Rt.T.ravel()]).astype('<f4').tofile('www/jp.bin')
    deps = [p[0] for p in P.values()]
    noms = list(P)

    def rang(x):
        i = noms.index(x['p'])
        r = [x['t'], i, x.get('r', ''), x.get('a', ''), x.get('ed', ''), x.get('dev', ''), x.get('g', '')]
        f = x.get('f')
        return r + ([f] if f else [])
    json.dump(dict(plats=noms, depots=deps, dim=D, mobile=a, redresse=v, sur=round(sur, 3), peut=round(peut, 3), titres=round(mt5[0] / 4, 2),
                   jeux=[rang(I[i]) for i in ids], textes=[rang(x) for x in X]),
              open('www/games.json', 'w'), ensure_ascii=False, separators=(',', ':'))
    for f in ('jm.bin', 'js.bin', 'jt.bin', 'jp.bin', 'games.json'):
        dit(f, os.path.getsize('www/' + f) // 1000, 'Ko')
    cv = [i for i in ids if norme(I[i]['t']) == 'conflictvietnam']
    dit('Conflict Vietnam :', [(I[i]['p'], I[i]['r'], I[i].get('ed'), I[i].get('a')) for i in cv])
    # Photos simulees pour l'essai de l'interface.
    os.makedirs('base/interface', exist_ok=True)
    L = []
    C = cv[:3] + E[:12]
    for i in C:
        im = telecharge(I[i])
        if im is not None:
            p, _ = scene(im, 0)
            cv2.imwrite(f'base/interface/{i}.jpg', p)
            L.append([f'base/interface/{i}.jpg', I[i]['t'], I[i]['p']])
    json.dump(L, open('base/interface/liste.json', 'w'))
    # Boites photographiees (simulees) : apprennent au modele du materiel ce qu'est une boite de jeu.
    os.makedirs('base/boites', exist_ok=True)
    for n, i in enumerate(E[12:332]):
        p, q = scene(cv2.imread(f'{B}/essai/{i}.jpg'), n % 2)
        a, b = q.min(0), q.max(0)
        d = (b - a) * np.random.uniform(-.03, .15, 2)
        a, b = np.maximum(a - d, 0).astype(int), (b + d).astype(int)
        im = p[a[1]:b[1], a[0]:b[0]]
        k = 450 / max(im.shape[:2])
        cv2.imwrite(f'base/boites/{n}.jpg', cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA))


if __name__ == '__main__':
    if sys.argv[1] == 'calcul':
        calcul(int(sys.argv[2]), int(sys.argv[3]))
    else:
        {'liste': liste, 'fusion': fusion}[sys.argv[1]]()
