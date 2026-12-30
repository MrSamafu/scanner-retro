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
GEN = [('1 annees 70-83', 'Atari 2600,Atari 5200,Intellivision,ColecoVision,SG-1000'),
       ('2 8 bits', 'NES,Famicom Disk System,Master System,Atari 7800,Game Boy,Game Boy Color,Game Gear,Atari Lynx,Commodore 64,MSX'),
       ('3 16 bits', 'Mega Drive,Mega-CD,32X,Super Nintendo,PC Engine,PC Engine CD,Neo Geo,Neo Geo CD,Atari ST,Amiga,Amiga CD32,CD-i'),
       ('4 32-64 bits', 'PlayStation,Saturn,Nintendo 64,3DO,Atari Jaguar,PC-FX,Virtual Boy,Neo Geo Pocket,Neo Geo Pocket Color,WonderSwan,WonderSwan Color'),
       ('5 annees 2000', 'Dreamcast,PlayStation 2,GameCube,Xbox,Game Boy Advance,Pokémon mini'),
       ('6 2005-2012', 'Xbox 360,PlayStation 3,Wii,Nintendo DS,PSP'),
       ('7 recents', 'PS Vita,Nintendo 3DS,Wii U,PlayStation 4,Xbox One,Nintendo Switch,PlayStation 5,Xbox Series')]
GEN_L = GEN
GEN = {p: g for g, l in GEN_L for p in l.split(',')}
CARTOUCHE = set('Atari 2600,Atari 5200,Atari 7800,Intellivision,ColecoVision,SG-1000,NES,Master System,Game Boy,Game Boy Color,Game Boy Advance,Game Gear,Atari Lynx,'
                'MSX,Mega Drive,32X,Super Nintendo,PC Engine,Neo Geo,Nintendo 64,Atari Jaguar,Virtual Boy,Neo Geo Pocket,Neo Geo Pocket Color,WonderSwan,WonderSwan Color'.split(','))
MAUVAIS = re.compile(r'\((Beta|Proto|Demo|Sample|Pirate|Unl|Aftermarket|Taikenban|Kiosk|Program|Test|Hack|Debug|Promo|Possible|Update|'
                     r'Virtual Console|Disc [2-9]|Disk [2-9]|Side B|Trade Demo|PD|DLC|Theme|Avatar)[^)]*\)|\[(BIOS|b|h|t|a)|'
                     r'^Interactive Multi-Game|Action Replay|^Xploder|^GameShark|Magazine|Demo Disc|Demo CD', re.I)


# Materiel, puces, utilitaires et programmes d'essai ranges parmi les jeux.
PASJEU = re.compile(r'HuC6280|Brainfuck|Final Cartridge|1541 Ultimate|Philips NMS|Data ?Recorder|Controller Test|Test Cassette|Data ?Book|Nintendo Power Menu|'
                    r'PAM System|Memory Dumps|Sample Program|Card-e\+|Diagnostic|System Test|Test Cartridge|Mobile Adapter|Super 8$|Ultimate II|^XBAND|SGB2?-CPU|'
                    r'Dreamkey|Download Cartridge|PlayStation Underground|Dorimaga|Web Browser|Boot ?ROM', re.I)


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
AUTRES = {'Mega Drive': ('genesis', 'segagenesis', 'megadrive', 'segamegadrivegenesis', 'segamegadrive'), 'Mega-CD': ('segacd', 'megacd', 'segamegacd'),
          'Master System': ('segamastersystem', 'mastersystem'), '32X': ('sega32x', '32x'), 'Famicom Disk System': ('famicomdisksystem', 'familycomputerdisksystem'),
          'PC Engine CD': ('turbografxcd', 'turbografxcdromsup2sup', 'cdrom2'), 'Atari ST': ('atarist',)}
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
    m, noms = {}, []
    if c:
        v = ' '.join('wd:' + e for e in dict.fromkeys(c))
        for r in sparql(f'SELECT ?p ?l (COUNT(?g) AS ?n) WHERE {{ VALUES ?p {{ {v} }} ?g wdt:P400 ?p . ?p rdfs:label ?l FILTER(LANG(?l) IN ("en", "mul")) }} GROUP BY ?p ?l'):
            noms.append((r['p'].rsplit('/', 1)[1], r['l'], r['n']))
            # Nom exact, avec ou sans la marque : « Xbox » ne doit pas donner « Xbox Series ».
            if norme(r['l']) in AUTRES.get(nom, ()) or norme(r['l']) in {m + norme(wd) for m in ('', 'nintendo', 'sega', 'sony', 'microsoft', 'philips', 'snk', 'bandai', 'atari', 'commodore')}:
                m[r['p'].rsplit('/', 1)[1]] = (int(r['n']), r['l'])
    if not m:  # nom inattendu, mais identifiant de la liste et mot propre a la console
        for q, l, n in noms:
            if q == QID.get(nom) and any(x in norme(l) for x in AUTRES.get(nom, ())):
                m[q] = (int(n), l)
    e = max(m, key=lambda k: m[k][0]) if m else None
    return e, m.get(e) or noms or c


def liste():
    # Reprise : les jaquettes d'une fabrication precedente, pour ne refaire que les fiches.
    vieux = json.load(open('ancien/jaquettes.json')) if os.path.exists('ancien/jaquettes.json') else None
    tete = {'Authorization': 'Bearer ' + os.environ['GH_TOKEN'], 'Accept': 'application/vnd.github+json'}
    I, W = [], {}
    cache = json.load(open('ancien/fiches.json')) if os.path.exists('ancien/fiches.json') else {}
    vieuxG = json.load(open('ancien/wiki.json')) if os.path.exists('ancien/wiki.json') else []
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
        w = {x['id']: x for x in cache.get(nom, [])}
        if wd and not w:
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
                for x in sparql(f'SELECT ?g ?n WHERE {{ ?g wdt:P400 wd:{e} . ?a schema:about ?g ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?n }}'):
                    if x['g'] in w:
                        w[x['g']]['wp'] = x['n']
            dit('   Wikidata', nom, e, det)
        for k, x in w.items():
            x['id'] = k
        W[nom] = [x for x in w.values() if x['t']]
        dit(f'{nom:22} {n:6} jaquettes {len(w):6} fiches Wikidata')
    if vieux:
        I = [{k: x[k] for k in ('t', 'p', 'r', 'f', 'd')} for x in vieux]
    else:
        random.Random(1).shuffle(I)
    dit('reponses en erreur', dict(pannes))
    json.dump(W, open(f'{B}/fiches.json', 'w'), ensure_ascii=False)
    # Images des articles Wikipedia : une par jeu, avec toutes ses plateformes.
    G = {}
    for nom, L in W.items():
        for x in L:
            if x.get('wp'):
                y = G.setdefault(x['id'], dict(t=x['t'], wp=x['wp'], P=[]))
                y['P'].append(nom)
                for k in ('a', 'ed', 'dev', 'g'):
                    if x.get(k) and not (k == 'a' and y.get('a', '9999') <= x['a']):
                        y[k] = x[k]
    G = list(G.values())
    par = {y['wp']: y for y in G}
    connu = {y['wp']: y['u'] for y in vieuxG}
    for y in G:
        if y['wp'] in connu:
            y['u'] = connu[y['wp']]
    N = [n for n in par if n not in connu]
    for a in range(0, len(N), 50):
        d = json.loads(lire('https://en.wikipedia.org/w/api.php', data=urllib.parse.urlencode(dict(
            action='query', format='json', prop='pageimages', piprop='thumbnail|name', pithumbsize=500, pilicense='any', pilimit=50,
            titles='|'.join(N[a:a + 50]))).encode()) or b'{}')
        for p in d.get('query', {}).get('pages', {}).values():
            t, y = p.get('thumbnail'), par.get(p.get('title'))
            if t and y and .55 < t['width'] / t['height'] < 1.6 and not re.search('logo|screenshot|gameplay|icon', p.get('pageimage', ''), re.I):
                y['u'] = t['source']
        time.sleep(.5)
    G = [y for y in G if y.get('u')]
    # Ordre stable : les anciennes d'abord, pour reprendre leurs empreintes.
    rang = {y['wp']: i for i, y in enumerate(vieuxG)}
    neufs = [y for y in G if y['wp'] not in rang]
    random.Random(2).shuffle(neufs)
    neuf = {y['wp']: y for y in G}
    G = [neuf.get(y['wp'], y) for y in vieuxG] + neufs
    json.dump(len(vieuxG), open(f'{B}/wiki-anciens.json', 'w'))
    json.dump(G, open(f'{B}/wiki.json', 'w'), ensure_ascii=False)
    dit(len(N), 'articles Wikipedia,', len(G), 'images de jaquette ;', dict(collections.Counter(p for y in G for p in y['P']).most_common()))
    # Titres connus de Wikidata mais sans jaquette : reconnus par le texte.
    avec = {(norme(x['t']), x['p']) for x in I} | {(norme(y['t']), p) for y in G for p in y['P']}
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
    u = x.get('u') or 'https://raw.githubusercontent.com/libretro-thumbnails/' + x['d'].replace(' ', '_') + '/master/Named_Boxarts/' + urllib.parse.quote(x['f']) + '.png'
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
    W = json.load(open(f'{B}/wiki.json'))
    wi, WM, WS = [], [], []
    vz = np.load(vieux) if os.path.exists(vieux) else {}
    na = json.load(open(f'{B}/wiki-anciens.json')) if 'WS' in vz else 0
    if na:
        wi, WM, WS = vz['wi'].tolist(), list(vz['WM']), list(vz['WS'])
    with ThreadPoolExecutor(2) as ex:
        K = [j for j in range(k, len(W), n) if j >= na]
        for j, im in zip(K, ex.map(lambda j: (time.sleep(.3), telecharge(W[j]))[1], K)):
            if im is not None:
                wi.append(j)
                WM.append(mob([im])[0])
                WS.append(sig([im])[0])
    WT = textes([f"{W[j]['t']}, {W[j]['P'][0]} video game box cover" for j in wi]) if wi else np.zeros((0, 768))
    print('wikipedia', len(wi), len(K), round(time.time() - t), flush=True)
    # Titres sans jaquette, et titres des images d'essai pour mesurer la lecture du texte.
    X = json.load(open(f'{B}/textes.json'))
    X = X + [dict(t=x['t'], p=x['p']) for x in I]
    T = textes([f"{x['t']}, {x['p']} video game box cover" for x in X[k::n]])
    if os.path.exists(vieux):
        z = np.load(vieux)
        ids, M, S = z['ids'], z['M'], z['S']
    np.savez(f'{B}/part-{k}.npz', ids=ids, M=np.array(M, 'f4'), S=np.array(S, 'f4'), xi=np.arange(k, len(X), n), T=T.astype('f4'),
             WT=WT.astype('f4').reshape(-1, 768), wi=wi, WM=np.array(WM, 'f4').reshape(-1, 512), WS=np.array(WS, 'f4').reshape(-1, 768))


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


def cartouche(im, p):
    """Cartouche simulee : une coque, et une etiquette qui reprend une partie de la jaquette."""
    import cv2
    h, w = im.shape[:2]
    bh = random.uniform(.5, .85)
    bw = random.uniform(.85, 1)
    y0, x0 = int(h * (1 - bh) * random.random()), int(w * (1 - bw) * random.random())
    e = im[y0:y0 + int(h * bh), x0:x0 + int(w * bw)]
    r = random.uniform(.9, 1.1) if p.startswith(('Game Boy', 'Neo Geo P', 'Wonder', 'Game Gear')) else random.uniform(1.1, 1.6)
    e = cv2.resize(e, (int(330 * r ** .5), int(330 / r ** .5)), interpolation=cv2.INTER_AREA)
    H, W = e.shape[0] + random.randrange(90, 190), e.shape[1] + random.randrange(40, 110)
    c = np.full((H, W, 3), random.choice(((150, 150, 155), (40, 40, 42), (190, 190, 195), (70, 70, 75))), np.uint8)
    y0, x0 = random.randrange(20, 50), (W - e.shape[1]) // 2
    c[y0:y0 + e.shape[0], x0:x0 + e.shape[1]] = e
    for y in range(y0 + e.shape[0] + 15, H - 6, 12):
        c[y:y + 4, W // 6:-W // 6] = (c[0, 0] * .8).astype('u1')
    return c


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
    # Les images Wikipedia s'ajoutent a la suite des jaquettes.
    G = json.load(open(f'{B}/wiki.json'))
    wi = np.concatenate([z['wi'] for z in Z]).astype(int)
    nL = len(ids)
    Sl = S
    M = np.concatenate([M] + [z['WM'] for z in Z])
    S = np.concatenate([S] + [z['WS'] for z in Z])
    dit(len(wi), 'images Wikipedia')
    dit(nL, 'empreintes sur', len(I), 'jaquettes ;', len(X), 'titres sans jaquette')
    D = 256
    M2 = nz(M[:, :D])
    mu = Sl.mean(0)
    w, V = np.linalg.eigh(np.cov((Sl - mu).T.astype('f8')))
    w, V = w[::-1], V[:, ::-1]
    cle = np.array([norme(I[i]['t']) + '|' + I[i]['p'] for i in ids])
    cle = np.concatenate([cle, [norme(G[i]['t']) + '|' for i in wi]])
    tit = np.array([c.split('|')[0] for c in cle])
    plats = [{I[i]['p']} for i in ids] + [set(G[i]['P']) for i in wi]
    # Images generiques : la meme image pour beaucoup de jeux differents ne permet d'en reconnaitre aucun.
    Sn, Mn = nz(Sl - mu).astype('f4'), nz(M[:nL]).astype('f4')
    pl = np.array([I[i]['p'] for i in ids])
    generique = np.zeros(nL, bool)
    for p in P:
        J = np.where(pl == p)[0]
        if len(J) < 5:
            continue
        ex = []
        for a in range(0, len(J), 2000):
            K = J[a:a + 2000]
            pareil = (Sn[K] @ Sn[J].T > .96) & (Mn[K] @ Mn[J].T > .96)
            for u, l in zip(K, pareil):
                n = len(set(tit[J[l]]))
                # Meme jeu traduit en plusieurs langues : on garde une image, de preference europeenne en anglais.
                g_ = J[l]
                chef = min(g_, key=lambda q: (not re.search('Europe|World', I[ids[q]].get('r', '')), 'USA' not in I[ids[q]].get('r', ''), q))
                if n >= 4 and not (n <= 10 and u == chef):
                    generique[u] = True
                    ex.append((n, I[ids[u]]['t']))
        if len(ex) > 3:
            dit(f'   images generiques {p} : {len(ex)} sur {len(J)}, ex.', sorted(ex, reverse=True)[:3])
    generique |= np.array([bool(PASJEU.search(I[i]['t'])) for i in ids])
    ok = np.concatenate([~generique, np.ones(len(wi), bool)])
    # Ces jeux restent proposes par leur titre.
    garde_t = generique & np.array([not PASJEU.search(I[i]['t']) for i in ids])
    perdus = [I[i] for i, g_ in zip(ids, garde_t) if g_]
    dit(int(generique.sum()), 'jaquettes generiques retirees')
    TP = T[len(X) + ids[garde_t]]
    ids, wi_ = ids[~generique], wi
    nL = len(ids)
    M2, S, cle, tit = M2[ok], S[ok], cle[ok], tit[ok]
    plats = [q for q, o_ in zip(plats, ok) if o_]
    avecimage = {(t, p) for t, q in zip(tit, plats) for p in q}
    pos = {i: n for n, i in enumerate(ids)}
    # Epreuve equilibree : autant de jaquettes pour chaque generation, de la plus ancienne a la plus recente.
    os.makedirs(f'{B}/essai', exist_ok=True)
    deja = [int(os.path.basename(f)[:-4]) for f in glob.glob(f'{B}/essai/*.jpg')]
    E = []
    for g, _ in GEN_L:
        L = sorted(e for e in deja if e in pos and GEN.get(I[e]['p']) == g)
        random.shuffle(L)
        L = L[:110]
        reste = [int(i) for i in ids if GEN.get(I[i]['p']) == g and i not in set(L)]
        random.shuffle(reste)
        with ThreadPoolExecutor(8) as ex:
            K = reste[:max(0, 110 - len(L))]
            for i, im in zip(K, ex.map(lambda i: telecharge(I[i]), K)):
                if im is not None:
                    cv2.imwrite(f'{B}/essai/{i}.jpg', im, [cv2.IMWRITE_JPEG_QUALITY, 92])
                    L.append(i)
        E += L[:110]
    random.shuffle(E)
    y = np.array([pos[e] for e in E])
    gen = np.array([GEN[I[e]['p']] for e in E])
    cart = np.array([I[e]['p'] in CARTOUCHE for e in E])
    mob, sig = modeles()

    def prises(L):
        m, s = [], []
        for p, q in L:  # cadre droit de l'appli, pose a peu pres
            a, b = q.min(0), q.max(0)
            d = (b - a) * np.random.uniform(-.02, .1, 2)
            a, b = a - d, b + d
            q = np.float32([a, [b[0], a[1]], b, [a[0], b[1]]])
            c = q.mean(0)
            m.append(mob([redresse(p, c + (q - c) * k) for k in (1, .93)]))
            s.append(sig([carre(p, q)])[0])
        return np.array(m)[:, :, :D], np.array(s)
    IM = [cv2.imread(f'{B}/essai/{e}.jpg') for e in E]
    Q = {'normale': prises([scene(im, 0) for im in IM]), 'difficile': prises([scene(im, 1) for im in IM]),
         'cartouche': prises([scene(cartouche(im, I[e]['p']), 0) for im, e in zip(IM, E)])}
    # Trois avis sur chaque photo : l'image (deux modeles) et le titre lu.
    pw, v = .25, 0
    R = V[:, :D] * w[:D] ** -pw
    S2 = nz((S - mu) @ R).astype('f4')
    mt = T.mean(0)
    wt, Vt = np.linalg.eigh(np.cov((T - mt).T.astype('f8')))
    Rt = Vt[:, ::-1][:, :D] * wt[::-1][:D] ** -.15
    nX = len(X)
    vus = set()
    gp = []
    for n, x in enumerate(perdus):
        c = (norme(x['t']), x['p'])
        if c not in vus and c not in avecimage:
            vus.add(c)
            gp.append(n)
    X = X + [{k: v_ for k, v_ in perdus[n].items() if k not in ('f', 'd')} for n in gp]
    T2 = nz((np.concatenate([T[:nX], TP[gp]]) - mt) @ Rt).astype('f4')
    L2 = nz((np.concatenate([T[nX + ids]] + [z['WT'] for z in Z]) - mt) @ Rt).astype('f4')
    M2 = M2.astype('f4')

    def avis(q):
        m, s = q
        return (np.maximum(nz(m[:, 0]) @ M2.T, nz(m[:, 1]) @ M2.T).astype('f4'),
                (nz((s - mu) @ R).astype('f4') @ S2.T), (nz((s - mu) @ Rt).astype('f4') @ L2.T))
    A3 = {k: avis(q) for k, q in Q.items()}

    def note(f, sel=None):
        """Bon jeu et bonne plateforme : en premier, dans les 5 ; et bon titre dans les 5."""
        J = range(len(y)) if sel is None else np.where(sel)[0]
        r = []
        for j in J:
            top = np.argpartition(-f[j], 25)[:25]
            c = {}
            for x in top[np.argsort(-f[j][top])]:
                c.setdefault(cle[x], x)
            c = list(c.values())[:5]
            b = [tit[x] == tit[y[j]] and I[E[j]]['p'] in plats[x] for x in c]
            r.append((b[0], any(b), any(tit[x] == tit[y[j]] for x in c)))
        return np.array(r)
    # Une cartouche ne peut etre qu'un jeu de console a cartouches.
    pasCart = np.array([not (q & CARTOUCHE) for q in plats])
    A3['cartouche'][1][:, pasCart] -= 5
    regle = {}
    for sorte, K in (('boite', ('normale', 'difficile')), ('cartouche', ('cartouche',))):
        meilleur = None
        for a in (0, .25, .5, .7):
            for lam in (0, .1, .2, .35, .5, .8):
                n = [note(a * A3[k][0] + (1 - a) * A3[k][1] + lam * A3[k][2], cart if sorte == 'cartouche' else None).mean(0) for k in K]
                n = np.mean(n, 0)
                dit(f'{sorte:9} mobile {a} titre {lam} : {n[0]:.0%} {n[1]:.0%} | titre {n[2]:.0%}')
                t = n[0] + n[1]
                if not meilleur or t > meilleur[0]:
                    meilleur = (t, a, lam)
        regle[sorte] = meilleur[1:]
        dit('CHOIX', sorte, meilleur)

    # Intrus : images qui sortent premieres a tort pour plusieurs photos sans rapport.
    fauxp = collections.Counter()
    for k, q in A3.items():
        a, lam = regle['cartouche' if k == 'cartouche' else 'boite']
        t = (a * q[0] + (1 - a) * q[1] + lam * q[2]).argmax(1)
        for g_, h_ in {(int(t[j]), tit[y[j]]) for j in range(len(y)) if tit[t[j]] != tit[y[j]]}:
            fauxp[g_] += 1
    intrus = [i for i, n in fauxp.items() if n >= 3]
    dit('intrus ecartes :', [(tit[i], sorted(plats[i])[0], fauxp[i]) for i in intrus])
    for q in A3.values():
        q[1][:, intrus] -= 5
    S2[intrus] = 0
    M2[intrus] = 0
    L2[intrus] = 0

    def finale(k):
        a, lam = regle['cartouche' if k == 'cartouche' else 'boite']
        return (a * A3[k][0] + (1 - a) * A3[k][1] + lam * A3[k][2]) / (1 + lam)
    for k in Q:
        f = finale(k)
        for g, _ in GEN_L:
            sel = (gen == g) & (cart if k == 'cartouche' else True)
            if sel.sum() >= 8:
                n = note(f, sel).mean(0)
                dit(f'GENERATION {g:16} {k:9} ({sel.sum():3}) : premier {n[0]:.0%}, dans les 5 {n[1]:.0%}, bon titre dans les 5 {n[2]:.0%}')
        n = note(f)
        for p in P:
            sel = np.array([I[e]['p'] == p for e in E]) & (cart if k == 'cartouche' else True)
            if sel.sum() >= 5 and n[sel, 1].mean() < .85:
                dit('      rates :', [(I[E[j]]['t'], tit[f[j].argmax()]) for j in np.where(sel)[0] if not n[j, 1]][:12])
                dit(f'   faible : {p} {k} ({sel.sum()}) {n[sel, 1].mean():.0%} | titre {n[sel, 2].mean():.0%}')
    faux, juste, haut = [], [], []
    for k in ('normale', 'difficile'):
        f = finale(k)
        for j in range(len(y)):
            faux.append(f[j][tit != tit[y[j]]].max())
        j = f.argmax(1)
        haut += f.max(1).tolist()
        juste += (tit[j] == tit[y]).tolist()
    haut, juste, faux = np.array(haut), np.array(juste), np.array(faux)
    sur = float(np.quantile(faux, .8))
    peut = float(min(np.quantile(faux, .5), sur - .05))
    dit(f'seuils sur {sur:.2f} ({np.mean(haut >= sur):.0%} des photos, juste {juste[haut >= sur].mean():.0%}) peut {peut:.2f}')
    titres = np.mean([[tit[y[j]] in list(dict.fromkeys(tit[np.argsort(-t[j])[:25]]))[:5] for j in range(len(y))] for t in (A3['normale'][2],)])
    dit(f'titre lu seul : {titres:.0%} dans les 5')

    # Epreuve honnete des images Wikipedia : photo d'une jaquette libretro, cherchee parmi elles seules.
    tw = tit[nL:]
    stw = set(tw)
    dans = np.array([t in stw for t in tit[y]])
    f = finale('normale')[:, nL:]
    o = np.argsort(-f, 1)[:, :5]
    for g, _ in GEN_L:
        J = np.where(dans & (gen == g))[0]
        if len(J) > 5:
            dit(f'Wikipedia seul {g:16} ({len(J)}) : premier {np.mean([tw[o[j, 0]] == tit[y[j]] for j in J]):.0%}, dans les 5 {np.mean([tit[y[j]] in tw[o[j]] for j in J]):.0%}')

    # Plateforme la plus vraisemblable d'apres la boite, quand l'image vaut pour plusieurs.
    noms = list(P)
    PV = nz(sum(textes([g.format(p) for p in noms]) for g in ('a {} game case', 'the front of a {} video game box', 'a photo of a boxed {} game')))
    PV = PV - PV.mean(0)
    par_t = collections.defaultdict(set)
    for i, x in zip(range(nL, len(tit)), wi):
        par_t[tit[i]] |= set(G[x]['P'])
    n = b = h = 0
    for s in (Q['normale'][1], Q['difficile'][1]):
        for j in range(len(y)):
            c, vrai = sorted(par_t[tit[y[j]]]), I[E[j]]['p']
            if len(c) > 1 and vrai in c:
                sc = [(s[j] - mu) @ PV[noms.index(p)] for p in c]
                n += 1
                b += c[int(np.argmax(sc))] == vrai
                h += 1 / len(c)
    dit(f'plateforme devinee : {b / max(1, n):.0%} (au hasard {h / max(1, n):.0%}, {n} cas)')

    # Plusieurs boites sur une photo, parcourue par zones comme dans l'appli.
    FEN = [(x, z, .5) for z in (0, .25, .5) for x in (0, .25, .5)]
    LM = []
    for _ in range(100):
        k = random.sample(range(len(E)), random.choice((2, 3, 4)))
        fond = cv2.resize(np.random.randint(60, 220, (5, 5, 3), np.uint8), (1000, 1000), interpolation=cv2.INTER_CUBIC)
        for j, (cx, cy) in zip(k, random.sample([(0, 0), (1, 0), (0, 1), (1, 1)], len(k))):
            im = cv2.imread(f'{B}/essai/{E[j]}.jpg')
            z = random.uniform(400, 480) / max(im.shape[:2])
            im = cv2.resize(im, None, fx=z, fy=z, interpolation=cv2.INTER_AREA)
            hh, ww = im.shape[:2]
            x0, y0 = cx * 500 + random.randrange(0, 501 - ww), cy * 500 + random.randrange(0, 501 - hh)
            fond[y0:y0 + hh, x0:x0 + ww] = im
        fond = (cv2.GaussianBlur(fond, (0, 0), 1.2) * random.uniform(.7, 1.1) + np.random.normal(0, 6, fond.shape)).clip(0, 255).astype('u1')
        vz = sig([fond[int(b * 1000):int((b + c) * 1000), int(a_ * 1000):int((a_ + c) * 1000)] for a_, b, c in FEN])
        sc = nz((vz - mu) @ R) @ S2.T
        LM.append((fond, [tit[y[j]] for j in k], sc.max(1), sc.argmax(1)))

    def commun(p, q):
        x = max(0, min(p[0], q[0]) + .5 - max(p[0], q[0]))
        z = max(0, min(p[1], q[1]) + .5 - max(p[1], q[1]))
        return x * z / (.5 - x * z)
    bz = None
    for se in (.3, .35, .4, .45, .5, .55, .6):
        nv = t = n = 0
        for _, k, sc, ar in LM:
            r = []
            for q in np.argsort(-sc):
                if sc[q] >= se and tit[ar[q]] not in [tit[ar[u]] for u in r] and all(commun(FEN[q], FEN[u]) <= .2 for u in r):
                    r.append(q)
            nv += len({tit[ar[q]] for q in r} & set(k))
            n += len(r)
            t += len(k)
        g = nv / max(1, n)
        dit(f'plusieurs boites, seuil {se} : trouvees {nv / t:.0%}, justes {g:.0%}')
        z = 1.25 * g * (nv / t) / max(1e-9, .25 * g + nv / t)
        if not bz or z > bz[0]:
            bz = (z, se)
    dit('CHOIX boites', bz)

    def i8(A):
        q = np.abs(A).max() / 127
        return np.round(A / q).astype('i1')
    i8(M2).tofile('www/jm.bin')
    i8(S2).tofile('www/js.bin')
    i8(T2).tofile('www/jt.bin')
    i8(L2).tofile('www/jl.bin')
    np.concatenate([mu, mu, R.T.ravel(), Rt.T.ravel()]).astype('<f4').tofile('www/jp.bin')
    deps = [p[0] for p in P.values()]

    def rang(x):
        i = noms.index(x['p']) if 'p' in x else [noms.index(p) for p in x['P']]
        r = [x['t'], i, x.get('r', ''), x.get('a', ''), x.get('ed', ''), x.get('dev', ''), x.get('g', '')]
        f = x.get('f')
        return r + ([f] if f else [])
    json.dump(dict(plats=noms, depots=deps, dim=D, boite=regle['boite'], cartouche=regle['cartouche'], consolesCartouche=[noms.index(p) for p in P if p in CARTOUCHE], sur=round(sur, 3), peut=round(peut, 3), titres=round(float(titres), 2),
                   zone=bz[1], pv=np.round(PV, 4).tolist(),
                   jeux=[rang(I[i]) for i in ids] + [rang(G[i]) for i in wi], textes=[rang(x) for x in X]),
              open('www/games.json', 'w'), ensure_ascii=False, separators=(',', ':'))
    for f in ('jm.bin', 'js.bin', 'jt.bin', 'jl.bin', 'jp.bin', 'games.json'):
        dit(f, os.path.getsize('www/' + f) // 1000, 'Ko')
    cv = [i for i in ids if norme(I[i]['t']) == 'conflictvietnam']
    dit('Conflict Vietnam :', [(I[i]['p'], I[i]['r'], I[i].get('ed'), I[i].get('a')) for i in cv])
    # Photos simulees pour l'essai de l'interface.
    os.makedirs('base/interface', exist_ok=True)
    L = []
    retro = []
    for g, _ in GEN_L[:5]:
        retro += [e for e in E if GEN[I[e]['p']] == g][:4]
    recents = [i for i in wi if set(G[i]['P']) <= {'Nintendo Switch', 'PlayStation 5', 'PlayStation 4', 'Xbox One', 'Xbox Series'}][:4]
    for i, x in [(i, I[i]) for i in cv[:3] + retro] + [(1000000 + i, dict(G[i], p=G[i]['P'][0])) for i in recents]:
        im = telecharge(x)
        if im is not None:
            p, _ = scene(im, 0)
            cv2.imwrite(f'base/interface/{i}.jpg', p)
            L.append([f'base/interface/{i}.jpg', x['t'], x.get('P') or [x['p']]])
    for e in [e for e in E if I[e]['p'] in CARTOUCHE][:6]:
        p, _ = scene(cartouche(cv2.imread(f'{B}/essai/{e}.jpg'), I[e]['p']), 0)
        cv2.imwrite(f'base/interface/c{e}.jpg', p)
        L.append([f'base/interface/c{e}.jpg', I[e]['t'], [I[e]['p']]])
    json.dump(L, open('base/interface/liste.json', 'w'))
    L = []
    for n, (im, k, _, _) in enumerate(LM[:4]):
        cv2.imwrite(f'base/interface/boites-{n}.jpg', im)
        L.append([f'base/interface/boites-{n}.jpg', k])
    json.dump(L, open('base/interface/boites.json', 'w'))
    # Boites photographiees (simulees) : apprennent au modele du materiel ce qu'est une boite de jeu.
    os.makedirs('base/boites', exist_ok=True)
    for n, i in enumerate([e for e in E if I[e]['p'] in CARTOUCHE][6:126]):
        p, q = scene(cartouche(cv2.imread(f'{B}/essai/{i}.jpg'), I[i]['p']), n % 2)
        a, b = np.maximum(q.min(0) - 15, 0).astype(int), (q.max(0) + 15).astype(int)
        im = p[a[1]:b[1], a[0]:b[0]]
        k = 450 / max(im.shape[:2])
        cv2.imwrite(f'base/boites/cartouche-{n}.jpg', cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA))
    for n, i in enumerate([e for e in E if e not in retro][:320]):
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
