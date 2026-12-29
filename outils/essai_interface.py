"""Ouvre le contenu de l'APK dans un navigateur mobile et identifie de vraies photos."""
import functools
import http.server
import json
import subprocess
import sys
import threading
import time

from playwright.sync_api import sync_playwright

subprocess.run('rm -rf out/x && mkdir -p out/x rapport && unzip -q scanner-retro.apk -d out/x', shell=True, check=True)
R = open('rapport/interface.txt', 'w')


def dit(*a):
    print(*a, flush=True)
    print(*a, file=R, flush=True)


class H(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, '.mjs': 'text/javascript', '.wasm': 'application/wasm'}

    def log_message(self, *a):
        pass


s = http.server.ThreadingHTTPServer(('127.0.0.1', 8123), functools.partial(H, directory='out/x/assets/www'))
threading.Thread(target=s.serve_forever, daemon=True).start()
L = json.load(open('cache/essai/liste.json'))
err = []
with sync_playwright() as p:
    b = p.chromium.launch(args=['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'])
    g = b.new_context(viewport={'width': 390, 'height': 800}, permissions=['camera']).new_page()
    g.on('pageerror', lambda e: err.append(str(e)))
    t = time.time()
    g.goto('http://127.0.0.1:8123/index.html')
    g.wait_for_function("document.getElementById('etat').textContent.includes('consoles')", timeout=180000)
    dit(g.inner_text('#etat'), f'| pret en {time.time() - t:.1f} s')
    g.screenshot(path='rapport/1-accueil.png')
    un = cinq = 0
    for n, (f, nom) in enumerate(L):
        t = time.time()
        g.set_input_files('#file', f)
        g.wait_for_selector('#liste:not([hidden])', timeout=60000)
        N = g.eval_on_selector_all('.res b', 'e=>e.map(x=>x.textContent)')
        un += N[0] == nom
        cinq += nom in N
        dit(f'{time.time() - t:.1f} s', nom, '->', g.inner_text('#liste h1'), N[:3])
        if n < 2:
            g.screenshot(path=f'rapport/2-liste-{n}.png')
            g.click('.res')
            g.wait_for_timeout(2500)
            g.screenshot(path=f'rapport/3-fiche-{n}.png')
            g.evaluate('retour()')
        g.click('#liste [data-v]')
    dit('materiel : premier', un, 'dans la liste', cinq, 'sur', len(L))
    B = json.load(open('base/interface/liste.json'))
    un = cinq = 0
    for n, (f, nom, plat) in enumerate(B):
        g.set_input_files('#file', f)
        g.wait_for_selector('#liste:not([hidden])', timeout=60000)
        N = g.eval_on_selector_all('.res', 'e=>e.map(x=>x.querySelector("b").textContent+" | "+x.querySelector("small").textContent)')
        bon = [nom + ' | ' in x and any(p in x for p in plat) for x in N]
        un += bon[0]
        cinq += any(bon)
        dit(nom, plat, '->', g.inner_text('#liste h1'), N[:3])
        if n == 0:
            g.screenshot(path='rapport/2-liste-jeu.png')
            g.click('.res')
            g.wait_for_timeout(2500)
            g.screenshot(path='rapport/3-fiche-jeu.png')
            g.evaluate('retour()')
        g.click('#liste [data-v]')
    t = v = n_ = 0
    for n, (f, K) in enumerate(json.load(open('cache/essai/montages.json'))):
        g.set_input_files('#file', f)
        g.wait_for_selector('#liste:not([hidden])', timeout=60000)
        d = time.time()
        g.wait_for_function("analyse.reste === 0", timeout=120000)
        N = g.eval_on_selector_all('.res[data-z] b', 'e=>e.map(x=>x.textContent)') + g.eval_on_selector_all('.res[data-i] b', 'e=>e.slice(0,1).map(x=>x.textContent)')
        t += len(K)
        n_ += len(set(N))
        v += len(set(N) & set(K))
        dit(f'montage {time.time() - d:.1f} s', K, '->', N)
        if n == 0:
            g.screenshot(path='rapport/6-plusieurs.png', full_page=True)
            if g.query_selector('[data-z]'):
                g.click('[data-z]')
                g.wait_for_timeout(1500)
                g.screenshot(path='rapport/7-fiche-zone.png', full_page=True)
                g.evaluate('retour()')
        g.click('#liste [data-v]')
    dit('plusieurs objets : trouves', v, 'sur', t, ', affiches', n_)
    t = v = n_ = 0
    for n, (f, K) in enumerate(json.load(open('base/interface/boites.json'))):
        g.set_input_files('#file', f)
        g.wait_for_selector('#liste:not([hidden])', timeout=60000)
        g.wait_for_function("analyse.reste === 0", timeout=120000)
        N = g.eval_on_selector_all('.res[data-z] b', 'e=>e.map(x=>x.textContent)') + g.eval_on_selector_all('.res[data-i] b', 'e=>e.slice(0,1).map(x=>x.textContent)')
        import base as B_
        S = {B_.norme(x) for x in N}
        t += len(K)
        v += len(S & set(K))
        n_ += len(S)
        dit('boites', K, '->', N)
        if n == 0:
            g.screenshot(path='rapport/8-boites.png', full_page=True)
        g.click('#liste [data-v]')
    dit('plusieurs boites : trouvees', v, 'sur', t, ', affichees', n_)
    dit('jeux : premier', un, 'dans la liste', cinq, 'sur', len(B))
    # Ajout d'un objet personnel, puis retrouvaille apres redemarrage.
    g.set_input_files('#file', L[0][0])
    g.wait_for_selector('#liste:not([hidden])')
    g.click('[data-c]')
    g.wait_for_selector('#cadre:not([hidden])')
    g.click('#ident')
    g.wait_for_selector('#liste:not([hidden])')
    g.click('[data-n]')
    g.fill('#a_nom', 'Mon objet')
    g.click('#ajout .go')
    g.wait_for_selector('#fiche:not([hidden])')
    g.reload()
    g.wait_for_function("document.getElementById('etat').textContent.includes('1 à toi')", timeout=180000)
    g.set_input_files('#file', L[0][0])
    g.wait_for_selector('#liste:not([hidden])')
    ok = g.inner_text('.res b >> nth=0') == 'Mon objet'
    dit('objet personnel retrouve', ok)
    g.click('#liste [data-v]')
    g.wait_for_function("!document.getElementById('shot').disabled", timeout=20000)
    g.click('#shot')
    g.wait_for_selector('#liste:not([hidden])', timeout=60000)
    dit('appareil photo ->', g.inner_text('#liste h1'))
dit('erreurs', err)
sys.exit(bool(err) or not ok)
