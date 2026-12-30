'use strict';
const $ = i => document.getElementById(i);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const DIM = 512, SUR = 0.45, PEUT = 0.28;
let mat = null, matW = null, matS = null, filtre = 'T', analyse = null, reglage = false;
let session, games, JM, JS, JT, JL, JP, JN, perso = [], stream = null, fmt = 0.75;
let img = null, quad = null, disp = null, drag = -1, vignette = '', hits = [];

/* ---------- Navigation ---------- */
const PRE = { cadre: 'vue', liste: 'vue', fiche: 'liste', ajout: 'liste' };
let ici = 'vue';
function aller(v) {
  ici = v;
  for (const k of ['vue', 'cadre', 'liste', 'fiche', 'ajout']) $(k).hidden = k !== v;
  scrollTo(0, 0);
  if (v === 'vue') { reglage = false; camera(); } else arretCamera();
  if (v === 'cadre') dessine();
}
// Appelee par le bouton Retour d'Android : renvoie false s'il faut quitter l'appli.
window.retour = () => { if (ici === 'vue') return false; aller(ici === 'cadre' && reglage ? 'liste' : PRE[ici]); return true; };
addEventListener('click', e => { if (e.target.closest('[data-back]')) window.retour(); });

/* ---------- References personnelles (IndexedDB) ---------- */
const bdd = new Promise((ok, ko) => {
  const r = indexedDB.open('scanner', 1);
  r.onupgradeneeded = () => r.result.createObjectStore('perso', { keyPath: 'id' });
  r.onsuccess = () => ok(r.result); r.onerror = () => ko(r.error);
});
const op = async (mode, f) => {
  const t = (await bdd).transaction('perso', mode), q = f(t.objectStore('perso'));
  return new Promise((ok, ko) => { t.oncomplete = () => ok(q.result); t.onerror = t.onabort = () => ko(t.error); });
};

/* ---------- Chargement ---------- */
(async () => {
  try {
    ort.env.wasm.numThreads = 1; ort.env.wasm.wasmPaths = new URL('./', location.href).href;
    const buf = u => fetch(u).then(r => { if (!r.ok) throw Error(u); return r.arrayBuffer(); });
    const [m, g, a, b, c, d, e] = await Promise.all([buf('model.onnx'), fetch('games.json').then(r => r.json()), buf('jm.bin'), buf('js.bin'), buf('jt.bin'), buf('jp.bin'), buf('jl.bin')]);
    session = await ort.InferenceSession.create(m, { executionProviders: ['wasm'] });
    games = g; JM = new Int8Array(a); JS = new Int8Array(b); JT = new Int8Array(c); JP = new Float32Array(d); JL = new Int8Array(e);
    // Longueur de chaque empreinte, pour comparer des angles.
    JN = [JM, JS, JT, JL].map(M => { const D = g.dim, n = new Float32Array(M.length / D); for (let i = 0; i < n.length; i++) { let s = 0; for (let k = i * D, e = k + D; k < e; k++) s += M[k] * M[k]; n[i] = Math.sqrt(s) || 1; } return n; });
    perso = await op('readonly', s => s.getAll()).catch(() => []);
    const [mm, mw, mj] = await Promise.all([buf('materiel.onnx'), buf('materiel.bin'), fetch('materiel.json').then(r => r.json())]);
    matS = await ort.InferenceSession.create(mm, { executionProviders: ['wasm'] }); matW = new Int8Array(mw); mat = mj;
    etat(); pret();
  } catch (e) {
    $('etat').textContent = 'La base ne se charge pas. Mets à jour « Android System WebView » sur le Play Store. Détail : ' + (e?.message || e);
  }
})();
const etat = () => $('etat').textContent = `${games.jeux.length.toLocaleString('fr-FR')} jaquettes, ${mat.objets.filter(o => 'CA'.includes(o[0])).length} consoles et accessoires` + (perso.length ? `, ${perso.length} à toi` : '');
const pret = () => $('shot').disabled = !(matS && stream && $('cam').videoWidth);

/* ---------- Appareil photo ---------- */
let essai = 0;
async function camera() {
  const n = ++essai;
  try {
    const s = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: 'environment', width: { ideal: 1920 }, height: { ideal: 1080 } } });
    if (n !== essai || ici !== 'vue') { s.getTracks().forEach(t => t.stop()); return; }
    stream = s; $('cam').srcObject = s; $('cmsg').textContent = '';
  } catch { if (n === essai) $('cmsg').textContent = "Appareil photo indisponible. Autorise-le dans les réglages de l'appli, ou passe par la galerie."; }
  pret();
}
function arretCamera() { essai++; stream?.getTracks().forEach(t => t.stop()); stream = null; $('cam').srcObject = null; pret(); }
document.addEventListener('visibilitychange', () => { if (document.hidden) arretCamera(); else if (ici === 'vue') camera(); });
function guide() {
  const b = $('guide').parentElement.getBoundingClientRect(), w = Math.min(b.width * .8, b.height * .8 * fmt);
  $('guide').style.width = w + 'px'; $('guide').style.height = w / fmt + 'px';
  for (const x of document.querySelectorAll('[data-f]')) { const a = +x.dataset.f === fmt; x.setAttribute('aria-pressed', a); x.style.background = a ? 'var(--ink)' : ''; x.style.color = a ? 'var(--bg)' : ''; }
}
for (const x of document.querySelectorAll('[data-f]')) x.onclick = () => { fmt = +x.dataset.f; guide(); };
const ro = new ResizeObserver(() => { if (ici === 'vue') guide(); else if (ici === 'cadre') dessine(); });
ro.observe($('guide').parentElement); ro.observe($('cbox'));

function toile(src, w, h) {
  const k = Math.min(1, 1600 / Math.max(w, h)), c = document.createElement('canvas');
  c.width = Math.round(w * k); c.height = Math.round(h * k);
  const x = c.getContext('2d', { willReadFrequently: true }); x.imageSmoothingQuality = 'high'; x.drawImage(src, 0, 0, c.width, c.height);
  return c;
}
$('cam').onloadeddata = $('cam').onresize = pret;
$('shot').onclick = () => {
  const v = $('cam'); if (!v.videoWidth) return;
  const b = v.getBoundingClientRect(), g = $('guide').getBoundingClientRect();
  img = toile(v, v.videoWidth, v.videoHeight);
  // Le cadre jaune a l'ecran, converti en pixels de l'image (video en object-fit: cover).
  const k = Math.max(b.width / img.width, b.height / img.height);
  const X = x => (x - b.left - (b.width - img.width * k) / 2) / k, Y = y => (y - b.top - (b.height - img.height * k) / 2) / k;
  quad = [[X(g.left), Y(g.top)], [X(g.right), Y(g.top)], [X(g.right), Y(g.bottom)], [X(g.left), Y(g.bottom)]];
  lance($('shot'));
};
$('gal').onclick = () => { if (matS) $('file').click(); };
const coinsParDefaut = () => { const a = img.width * .06, b = img.height * .06; quad = [[a, b], [img.width - a, b], [img.width - a, img.height - b], [a, img.height - b]]; };
$('file').onchange = e => {
  const f = e.target.files[0]; e.target.value = ''; if (!f) return;
  const u = URL.createObjectURL(f), i = new Image();
  i.onload = () => { img = toile(i, i.naturalWidth, i.naturalHeight); URL.revokeObjectURL(u); coinsParDefaut(); lance($('gal')); };
  i.onerror = () => { URL.revokeObjectURL(u); $('etat').textContent = "Cette image n'est pas lisible."; };
  i.src = u;
};
$('tour').onclick = () => {
  const c = document.createElement('canvas'), h = img.height; c.width = h; c.height = img.width;
  const x = c.getContext('2d', { willReadFrequently: true }); x.translate(h, 0); x.rotate(Math.PI / 2); x.drawImage(img, 0, 0);
  const q = quad.map(([a, b]) => [h - b, a]); img = c; quad = [q[3], q[0], q[1], q[2]]; dessine();
};

/* ---------- Reglage des coins ---------- */
function dessine() {
  if (!img) return;
  const c = $('cv'), b = $('cbox').getBoundingClientRect(), r = devicePixelRatio || 1, m = 22; if (!b.width) return;
  c.width = b.width * r; c.height = b.height * r;
  const k = Math.min((b.width - 2 * m) / img.width, (b.height - 2 * m) / img.height), ox = (b.width - img.width * k) / 2, oy = (b.height - img.height * k) / 2;
  disp = { k, ox, oy };
  const x = c.getContext('2d'); x.scale(r, r); x.drawImage(img, ox, oy, img.width * k, img.height * k);
  const p = quad.map(([a, d]) => [ox + a * k, oy + d * k]);
  x.beginPath(); p.forEach((q, i) => i ? x.lineTo(...q) : x.moveTo(...q)); x.closePath(); x.strokeStyle = '#ffd21f'; x.lineWidth = 3; x.stroke();
  for (const q of p) { x.beginPath(); x.arc(...q, 15, 0, 7); x.fillStyle = '#ffd21f66'; x.fill(); x.stroke(); }
  if (drag >= 0) { // loupe, dans le coin oppose au doigt
    const [a, d] = quad[drag], R = 58, cx = p[drag][0] < b.width / 2 ? b.width - R - 8 : R + 8, cy = R + 8, z = k * 3;
    x.save(); x.beginPath(); x.arc(cx, cy, R, 0, 7); x.fillStyle = '#0c0c10'; x.fill(); x.clip();
    x.drawImage(img, cx - a * z, cy - d * z, img.width * z, img.height * z); x.restore();
    x.beginPath(); x.arc(cx, cy, R, 0, 7); x.moveTo(cx - 14, cy); x.lineTo(cx + 14, cy); x.moveTo(cx, cy - 14); x.lineTo(cx, cy + 14); x.stroke();
  }
}
let dec = [0, 0];
const pt = e => { const b = $('cbox').getBoundingClientRect(); return [(e.clientX - b.left - disp.ox) / disp.k, (e.clientY - b.top - disp.oy) / disp.k]; };
$('cbox').onpointerdown = e => {
  const p = pt(e), d = quad.map(q => Math.hypot(q[0] - p[0], q[1] - p[1])), i = d.indexOf(Math.min(...d));
  if (d[i] * disp.k > 90) return;
  drag = i; dec = [quad[i][0] - p[0], quad[i][1] - p[1]]; $('cbox').setPointerCapture(e.pointerId); dessine();
};
$('cbox').onpointermove = e => { if (drag < 0) return; const p = pt(e); quad[drag] = [Math.min(img.width, Math.max(0, p[0] + dec[0])), Math.min(img.height, Math.max(0, p[1] + dec[1]))]; dessine(); };
$('cbox').onpointerup = $('cbox').onpointercancel = () => { drag = -1; dessine(); };

/* ---------- Empreinte et comparaison ---------- */
// Homographie du carre unite vers le quadrilatere q.
function homographie(q) {
  const [[x0, y0], [x1, y1], [x2, y2], [x3, y3]] = q, sx = x0 - x1 + x2 - x3, sy = y0 - y1 + y2 - y3;
  const a = x1 - x2, b = x3 - x2, c = y1 - y2, d = y3 - y2, D = a * d - b * c || 1e-9, g = (sx * d - b * sy) / D, h = (a * sy - sx * c) / D;
  return [x1 - x0 + g * x1, x3 - x0 + h * x3, x0, y1 - y0 + g * y1, y3 - y0 + h * y3, y0, g, h];
}
// Redresse la jaquette en 224x224, avec sx x sx echantillons par pixel. Renvoie des plans R, V, B.
function redresse(q, out, o0) {
  const N = 224, W = img.width, H = img.height, d = redresse.src === img ? redresse.d : (redresse.src = img, redresse.d = img.getContext('2d', { willReadFrequently: true }).getImageData(0, 0, W, H).data);
  const m = homographie(q), cote = Math.max(...q.map((p, i) => Math.hypot(p[0] - q[(i + 1) % 4][0], p[1] - q[(i + 1) % 4][1]))), S = Math.min(6, Math.max(2, Math.ceil(cote / N)));
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
    let R = 0, G = 0, B = 0;
    for (let t = 0; t < S; t++) for (let s = 0; s < S; s++) {
      const u = (i + (s + .5) / S) / N, v = (j + (t + .5) / S) / N, w = m[6] * u + m[7] * v + 1;
      const x = Math.min(W - 1.001, Math.max(0, (m[0] * u + m[1] * v + m[2]) / w - .5)), y = Math.min(H - 1.001, Math.max(0, (m[3] * u + m[4] * v + m[5]) / w - .5));
      const xi = x | 0, yi = y | 0, fx = x - xi, fy = y - yi, p = (yi * W + xi) * 4, r = p + W * 4;
      const a = (1 - fx) * (1 - fy), b = fx * (1 - fy), c = (1 - fx) * fy, e = fx * fy;
      R += d[p] * a + d[p + 4] * b + d[r] * c + d[r + 4] * e; G += d[p + 1] * a + d[p + 5] * b + d[r + 1] * c + d[r + 5] * e; B += d[p + 2] * a + d[p + 6] * b + d[r + 2] * c + d[r + 6] * e;
    }
    const n = S * S, o = o0 + j * N + i; out[o] = R / n; out[o + N * N] = G / n; out[o + 2 * N * N] = B / n;
  }
}
const serre = (q, k) => { const cx = (q[0][0] + q[1][0] + q[2][0] + q[3][0]) / 4, cy = (q[0][1] + q[1][1] + q[2][1] + q[3][1]) / 4; return q.map(([x, y]) => [cx + (x - cx) * k, cy + (y - cy) * k]); };
const scal = (v, o, w, p, n) => { let s = 0; for (let k = 0; k < n; k++) s += v[o + k] * w[p + k]; return s; };
const uni = v => { const n = Math.sqrt(scal(v, 0, v, 0, v.length)) || 1; return Float32Array.from(v, x => x / n); };
// Projette l'empreinte du modele image-texte dans l'espace des jaquettes (0) ou des titres (1).
function projette(v, t) {
  const N = v.length, D = games.dim, o = 2 * N + t * N * D, r = new Float32Array(D);
  for (let i = 0; i < D; i++) { let s = 0; for (let k = 0; k < N; k++) s += (v[k] - JP[t * N + k]) * JP[o + i * N + k]; r[i] = s; }
  return uni(r);
}
// Plateforme d'un jeu. Une image Wikipedia vaut pour plusieurs : la plus vraisemblable d'apres la photo passe en tete.
const ordre = new Map();
function classe(i, v) {
  const P = games.jeux[i][1]; if (!Array.isArray(P)) return;
  const N = v.length; ordre.set(i, P.map(p => { let s = 0; const w = games.pv[p]; for (let k = 0; k < N; k++) s += (v[k] - JP[k]) * w[k]; return [s, p]; }).sort((a, b) => b[0] - a[0]).map(x => x[1]));
}
const cleT = t => t.normalize('NFKD').toLowerCase().replace(/[^a-z0-9]+/g, '');
async function jaquettes(q, sv, seule) {
  const V = [1, .93], T = 3 * 224 * 224, a = new Float32Array(T * V.length), D = games.dim, n = games.jeux.length;
  V.forEach((k, i) => redresse(serre(q, k), a, i * T)); // second cadrage plus serre : tolere un cadre un peu large
  const v = (await session.run({ x: new ort.Tensor('float32', a, [V.length, 3, 224, 224]) })).v.data;
  const m1 = uni(v.slice(0, D)), m2 = uni(v.slice(DIM, DIM + D)), p = projette(sv, 0), pt = projette(sv, 1), [f, lam] = seule ? games.cartouche : games.boite, l = [];
  // Trois avis : la jaquette vue par deux modeles, et le titre lu.
  const C = seule && new Set(games.consolesCartouche), hors = i => C && ![games.jeux[i][1]].flat().some(p => C.has(p));
  for (let i = 0; i < n; i++) if (!hors(i)) l.push([(f * Math.max(scal(m1, 0, JM, i * D, D), scal(m2, 0, JM, i * D, D)) / JN[0][i] + (1 - f) * scal(p, 0, JS, i * D, D) / JN[1][i] + lam * scal(pt, 0, JL, i * D, D) / JN[3][i]) / (1 + lam), i]);
  l.sort((x, y) => y[0] - x[0]);
  const vu = new Set(), g = [];
  for (const h of l) {
    const [t, p] = games.jeux[h[1]], c = cleT(t), P = Array.isArray(p) ? p : [p];
    // Deja propose pour ces plateformes : inutile de le repeter.
    if (P.every(x => vu.has(c + '|' + x))) continue;
    P.forEach(x => vu.add(c + '|' + x)); classe(h[1], sv); g.push(h); if (g.length === 8) break;
  }
  // Titres lus sur la boite, pour les jeux dont on n'a pas la jaquette.
  const t = [];
  for (let i = 0; i < games.textes.length; i++) if (!C || C.has(games.textes[i][1])) t.push([scal(pt, 0, JT, i * D, D) / JN[2][i], i]);
  t.sort((x, y) => y[0] - x[0]);
  return { v: Array.from(v.slice(0, DIM)), l: g, t: t.slice(0, 4) };
}
// Materiel : region carree autour du cadre, lue par le modele image-texte.
function carre(q, marge) {
  const N = 224, X = q.map(p => p[0]), Y = q.map(p => p[1]), l = Math.min(...X), r = Math.max(...X), t = Math.min(...Y), b = Math.max(...Y), S = Math.max(r - l, b - t) * marge;
  const faire = n => { const c = document.createElement('canvas'); c.width = c.height = n; const x = c.getContext('2d', { willReadFrequently: true }); x.fillStyle = '#7f7f7f'; x.fillRect(0, 0, n, n); x.imageSmoothingQuality = 'high'; return [c, x]; };
  const [g, gx] = faire(N * 2), k = N * 2 / S; gx.drawImage(img, ((S - r - l) / 2) * k, ((S - b - t) / 2) * k, img.width * k, img.height * k);
  const [, px] = faire(N); px.drawImage(g, 0, 0, N, N);
  const d = px.getImageData(0, 0, N, N).data, a = new Float32Array(3 * N * N);
  for (let i = 0; i < N * N; i++) for (let c = 0; c < 3; c++) a[c * N * N + i] = d[i * 4 + c];
  return a;
}
// Jaquette redressee, avec ses proportions, sur fond gris.
function droit(q) {
  const N = 224, w = Math.hypot(q[1][0] - q[0][0], q[1][1] - q[0][1]), h = Math.hypot(q[3][0] - q[0][0], q[3][1] - q[0][1]), c = Math.max(w, h) || 1;
  const o = new Float32Array(3 * N * N), a = new Float32Array(3 * N * N).fill(127), W = Math.max(1, Math.round(N * w / c)), H = Math.max(1, Math.round(N * h / c)), x0 = (N - W) >> 1, y0 = (N - H) >> 1;
  redresse(q, o, 0);
  for (let p = 0; p < 3; p++) for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const xa = x * N / W, xb = (x + 1) * N / W, ya = y * N / H, yb = (y + 1) * N / H; let s = 0, n = 0;
    for (let j = ya | 0; j < yb && j < N; j++) for (let i = xa | 0; i < xb && i < N; i++) { s += o[p * N * N + j * N + i]; n++; }
    a[p * N * N + (y + y0) * N + x + x0] = s / n;
  }
  return a;
}
async function lecture(a) {
  const n = a.length / 3; for (let c = 0; c < 3; c++) for (let i = c * n; i < (c + 1) * n; i++) a[i] = (a[i] / 255 - mat.moy[c]) / mat.ect[c];
  return uni((await matS.run({ pixel_values: new ort.Tensor('float32', a, [1, 3, 224, 224]) }))[mat.sortie].data.slice(0, mat.dim));
}
async function materiel(q) {
  const D = mat.dim, v = await lecture(carre(q, 1.04));
  const s = mat.objets.map((_, i) => (scal(v, 0, matW, i * D, D) * mat.pas + mat.biais[i]) * mat.ech), m = Math.max(...s), e = s.map(x => Math.exp(x - m)), z = e.reduce((x, y) => x + y);
  return { v: Array.from(v), p: e.map(x => x / z) };
}
const centre = v => { const r = v.map((x, i) => x - mat.mi[i]), n = Math.hypot(...r); return r.map(x => x / n); };
// Cartouche ou disque sans boite ?
const seul = p => { let n = 0, b = 0; mat.objets.forEach((o, i) => { if (o[0] === 'J') o[1].startsWith('Boîte') ? b += p[i] : n += p[i]; }); return n > b; };
const famille = o => o[3] || o[1];
async function identifie(q) {
  const m = await materiel(q), sv = games.redresse ? await lecture(droit(q)) : m.v, nu = seul(m.p), j = await jaquettes(q, sv, nu), T = { J: 0, C: 0, A: 0, X: 0 }, cv = centre(m.v);
  mat.objets.forEach((o, i) => T[o[0]] += m.p[i]);
  const O = mat.objets, h = O.map((o, i) => ({ g: o[0], p: m.p[i], x: { mat: i } })).filter(r => 'CA'.includes(r.g)).sort((a, b) => b.p - a.p);
  for (const r of h.slice(0, 40)) {
    // Une console et son accessoire peuvent etre sur la meme photo : ils ne se font pas concurrence.
    const f = famille(O[r.x.mat]), t = r.g; let autres = 0;
    O.forEach((o, i) => { if (i !== r.x.mat && !(o[0] !== t && 'CA'.includes(o[0]) && famille(o) === f)) autres += m.p[i]; });
    r.c = r.p < .02 ? r.p : r.p / (r.p + autres);
    r.n = r.c >= .5 ? 2 : r.c >= .15 ? 1 : 0;
  }
  h.forEach(r => { r.c ??= r.p; r.n ??= 0; }); h.sort((a, b) => b.n - a.n || b.p - a.p);
  // Une image tres simple peut ressembler a une jaquette : on se mefie si rien n'indique un jeu.
  const doute = T.J < .02 && j.l[0][0] < games.sur + .12, G = j.l.map(([s, x]) => ({ g: 'J', s, x, n: s >= games.sur && !doute ? 2 : s >= games.peut ? 1 : 0 }));
  // Deux titres differents presque aussi proches : on ne tranche pas.
  if (G.some(r => r !== G[0] && G[0].s - r.s < .04 && cleT(games.jeux[r.x][0]) !== cleT(games.jeux[G[0].x][0]))) G.forEach(r => r.n = Math.min(r.n, 1));
  const moi = perso.map(p => ({ g: p.type === 'Jeu' ? 'J' : p.type === 'Console' ? 'C' : 'A', x: p, s: Math.max(scal(j.v, 0, p.v, 0, DIM), p.c?.length === m.v.length ? scal(cv, 0, centre(p.c), 0, m.v.length) - .25 : -1) })).filter(r => r.s >= PEUT).sort((a, b) => b.s - a.s);
  moi.forEach(r => r.n = r.s >= SUR ? 2 : 1);
  const txt = j.t.map(([s, i]) => ({ g: 'J', s, x: { txt: i }, n: 0, t: 1 }));
  return { nu, v: j.v, c: m.v, T, h, G, moi, txt, jeu: G[0].n === 2 || T.J > T.C + T.A || (G[0].s >= games.sur && !doute) };
}
// Parcourt la photo par zones pour reperer les autres objets. Les resultats principaux sont deja affiches.
let tour = 0;
const commun = (a, b) => { const x = Math.max(0, Math.min(a[0] + a[2], b[0] + b[2]) - Math.max(a[0], b[0])), y = Math.max(0, Math.min(a[1] + a[2], b[1] + b[2]) - Math.max(a[1], b[1])); return x * y / (a[2] ** 2 + b[2] ** 2 - x * y); };
async function parcours(A, q) {
  const id = ++tour, X = q.map(p => p[0]), Y = q.map(p => p[1]), l = Math.min(...X), t = Math.min(...Y), w = Math.max(...X) - l, h = Math.max(...Y) - t, S = Math.max(w, h);
  const x0 = l + w / 2 - S / 2, y0 = t + h / 2 - S / 2, F = [0, .25, .5].flatMap(y => [0, .25, .5].map(x => [x, y, .5])), R = [];
  A.autres = []; A.reste = F.length;
  for (const f of F) {
    await new Promise(r => setTimeout(r, 30));
    if (id !== tour || !['liste', 'fiche'].includes(ici)) return;
    const c = [x0 + f[0] * S, y0 + f[1] * S, S / 2], z = [[c[0], c[1]], [c[0] + c[2], c[1]], [c[0] + c[2], c[1] + c[2]], [c[0], c[1] + c[2]]];
    try {
      // Zone surtout hors de la photo : rien a lire.
      const vu = Math.max(0, Math.min(img.width, c[0] + c[2]) - Math.max(0, c[0])) * Math.max(0, Math.min(img.height, c[1] + c[2]) - Math.max(0, c[1])) / c[2] ** 2;
      if (vu > .4) {
        const m = await materiel(z), i = m.p.indexOf(Math.max(...m.p)), g = mat.objets[i][0];
        if ('CA'.includes(g)) R.push({ g, p: m.p[i], x: { mat: i }, f, z, n: m.p[i] >= mat.zones.sur ? 2 : 1, c: m.v });
        else if (g === 'J') {
          const p = projette(Float32Array.from(m.v), 0), D = games.dim; let b = -1, k = 0;
          for (let i = 0; i < games.jeux.length; i++) { const s = scal(p, 0, JS, i * D, D) / JN[1][i]; if (s > b) { b = s; k = i; } }
          if (b >= games.zone) { classe(k, m.v); R.push({ g, p: b, x: k, f, z, n: b >= games.sur ? 2 : 1, c: m.v }); }
        }
      }
    } catch { /* zone ignoree */ }
    if (id !== tour) return;
    A.reste--;
    const G = [], nom = r => { const o = info(r.x); return o.nom + '|' + o.plat; }, premier = A.premier;
    for (const r of R.slice().sort((a, b) => b.p - a.p)) {
      if ((r.g !== 'J' && r.p < mat.zones.seuil) || G.some(k => nom(k) === nom(r) || (k.g === r.g && commun(k.f, r.f) > mat.zones.recouvrement))) continue;
      G.push(r);
    }
    A.autres = G.filter(r => nom(r) !== premier);
    if (analyse === A && ici === 'liste') autres();
  }
}
function autres() {
  const A = analyse, d = $('autres'); if (!d || filtre !== 'T') return;
  // Vue d'ensemble indecise mais objets reperes un par un : ils passent en tete.
  if (A.autres.length && (!hits[0] || hits[0].n < 2)) { d.parentNode.insertBefore(d, d.parentNode.querySelector('.res[data-i]')); $('liste').querySelector('h1').textContent = A.autres.length > 1 ? 'Plusieurs objets' : 'Trouvé'; const p = $('liste').querySelector('.note'); if (p) p.remove(); }
  d.innerHTML = (A.autres.length ? `<h2>${hits[0]?.n === 2 ? 'Aussi sur la photo' : 'Sur la photo'}</h2>` : '') + A.autres.map((r, i) => { const o = info(r.x); r.v ??= mini(r.z); return `<button class="res" data-z="${i}"><img src="${r.v}" alt="" width="48" height="48"><span><b>${esc(o.nom)}</b><small>${esc([o.type, o.plat].filter(Boolean).join(', '))}</small></span><small>${avis(r)}</small></button>`; }).join('') + (A.reste ? `<p>Recherche d’autres objets… ${9 - A.reste} sur 9</p>` : '');
}
function mini(q) { // vignette redressee, pour l'affichage
  const o = new Float32Array(3 * 224 * 224); redresse(q, o, 0);
  const c = document.createElement('canvas'); c.width = c.height = 224; const x = c.getContext('2d'), d = x.createImageData(224, 224), n = 224 * 224;
  for (let i = 0; i < n; i++) { d.data[i * 4] = o[i]; d.data[i * 4 + 1] = o[i + n]; d.data[i * 4 + 2] = o[i + 2 * n]; d.data[i * 4 + 3] = 255; }
  x.putImageData(d, 0, 0);
  const r = Math.hypot(q[1][0] - q[0][0], q[1][1] - q[0][1]) / Math.hypot(q[3][0] - q[0][0], q[3][1] - q[0][1]) || 1;
  const e = document.createElement('canvas'); e.width = r > 1 ? 224 : Math.max(40, 224 * r); e.height = r > 1 ? Math.max(40, 224 / r) : 224; e.getContext('2d').drawImage(c, 0, 0, e.width, e.height);
  return e.toDataURL('image/jpeg', .8);
}
$('ident').onclick = () => lance($('ident'));
let occupe = false, grande = '';
async function lance(b) {
  if (!matS || occupe) return;
  const t = b.textContent; occupe = true; b.disabled = true; b.textContent = 'Analyse…'; await new Promise(r => setTimeout(r, 40));
  try { analyse = await identifie(quad); vignette = grande = mini(quad); filtre = 'T'; liste(); aller('liste'); const o = hits[0] && info(hits[0].x); analyse.premier = o && hits[0].n ? o.nom + '|' + o.plat : ''; parcours(analyse, quad.slice()); }
  catch (e) { (ici === 'cadre' ? $('cadre').querySelector('p') : $('etat')).textContent = "L'analyse a échoué : " + (e?.message || e); }
  occupe = false; b.disabled = false; b.textContent = t; pret();
}

/* ---------- Resultats ---------- */
const fmat = i => { const [g, nom, marque, plat, an, infos, r] = mat.objets[i]; return { type: g === 'C' ? 'Console' : 'Accessoire', nom, ed: marque, plat, an, infos, url: r?.[0], credit: r ? [r[2], r[3], 'Wikimedia Commons'].filter(Boolean).join(', ') : '', couleur: couleur(g) }; };
const couleur = (g, v) => { const c = mat.cv[g].map((w, i) => [scal(v || analyse.c, 0, w, 0, w.length), i]).sort((a, b) => b[0] - a[0]); return mat.couleurs[c[0][1]]; };
const jeu = (L, i) => { const [t, p, r, an, ed, dev, g, f] = L[i]; const O = L === games.jeux && ordre.get(i) || [p].flat(), n = O.map(x => games.plats[x]); return { type: 'Jeu', nom: t, plat: n.length > 3 ? n.slice(0, 3).join(', ') + '…' : n.join(', '), aussi: n.length > 1 ? n.join(', ') : '', region: r, an, ed, dev, genre: g, url: f ? 'https://raw.githubusercontent.com/libretro-thumbnails/' + games.depots[p].replaceAll(' ', '_') + '/master/Named_Boxarts/' + encodeURIComponent(f) + '.png' : '', credit: '' }; };
const info = x => typeof x.mat === 'number' ? fmat(x.mat) : typeof x === 'number' ? jeu(games.jeux, x) : typeof x.txt === 'number' ? jeu(games.textes, x.txt)
  : { type: x.type, nom: x.nom, plat: x.plat, an: x.an, infos: x.info, url: x.photo, id: x.id };
const REG = { Europe: 'Europe', World: 'Monde', France: 'France', Germany: 'Allemagne', Spain: 'Espagne', Italy: 'Italie', 'United Kingdom': 'Royaume-Uni', Australia: 'Australie', USA: 'États-Unis', Japan: 'Japon' };
const region = r => (r || '').split(', ').map(x => REG[x] || x).join(', ');
const avis = r => r.t ? 'Titre voisin' : ['Peu probable', 'À confirmer', 'Très probable'][r.n];
function choix() {
  const { h, G, moi, jeu, txt } = analyse, f = l => l.filter(r => r.g === filtre).slice(0, 6), T = games.titres >= .4 && G[0].n < 2 ? txt : [];
  if (filtre !== 'T') return [...f(moi), ...(filtre === 'J' ? [...G.slice(0, 6), ...T] : f(h))].slice(0, 10);
  if (jeu) return [...moi.slice(0, 2), ...G.slice(0, 5), ...T.slice(0, 3), ...h.slice(0, 1)];
  return [...moi.slice(0, 2), ...h.slice(0, 5), ...G.slice(0, G[0].n ? 2 : 0)];
}
function liste() {
  hits = choix(); const n = hits.length ? hits[0].n : 0, rien = analyse.T.X > .5 && !analyse.moi.length && analyse.G[0].n < 2 && filtre === 'T';
  $('liste').innerHTML = `<h1>${rien ? 'Objet non reconnu' : ['Pas sûr du tout', 'À confirmer', 'Trouvé'][n]}</h1>
  ${rien ? '<p class="note">Je ne vois pas d’objet de jeu vidéo sur cette photo. Rapproche-toi, ou choisis un type.</p>' : analyse.jeu && analyse.nu && n < 2 ? '<p class="note">Pour une cartouche, cadre l’étiquette de près, bien nette et sans reflet.</p>' : analyse.jeu && n < 2 ? '<p class="note">Si c’est une boîte, ajuste les coins : le résultat sera meilleur.</p>' : ''}
  <div class="tabs" role="group" aria-label="Type d’objet">${[['T', 'Tout'], ['J', 'Jeux'], ['C', 'Consoles'], ['A', 'Accessoires']].map(([k, t]) => `<button data-t="${k}" aria-pressed="${k === filtre}">${t}</button>`).join('')}</div>` +
    hits.map((r, i) => { const o = info(r.x); return `<button class="res" data-i="${i}"><i>${i + 1}</i><span><b>${esc(o.nom)}</b><small>${esc([o.type, o.plat, region(o.region)].filter(Boolean).join(', '))}</small></span><small>${avis(r)}</small></button>`; }).join('') + '<div id="autres" class="v" style="min-height:0;padding:0"></div>' +
    `<div class="r"><button data-c>Ajuster le cadre</button><button data-n>Ajouter l’objet</button></div><button class="go" data-v>Nouvelle photo</button>`;
  if (analyse.autres) autres();
}
$('liste').onclick = e => {
  const b = e.target.closest('button'); if (!b) return; const d = b.dataset;
  if (d.t) { filtre = d.t; liste(); } else if (d.i) { vignette = grande; fiche(hits[+d.i]); aller('fiche'); }
  else if (d.z) { const r = analyse.autres[+d.z]; vignette = r.v; fiche(r); aller('fiche'); } else if ('c' in d) { reglage = true; aller('cadre'); }
  else if ('n' in d) { $('ajout').reset(); $('a_type').value = analyse.jeu ? 'Jeu' : analyse.T.C > analyse.T.A ? 'Console' : 'Accessoire'; $('aerr').textContent = ''; aller('ajout'); }
  else if ('v' in d) aller('vue');
};
let zone = null;
function fiche(R) {
  zone = R.z || zone;
  const o = info(R.x); if (o.couleur && R.c?.length) o.couleur = couleur(o.type === 'Console' ? 'C' : 'A', R.c);
  const L = [['Type', o.type], ['Plateforme', o.aussi || o.plat], ['Région', region(o.region)], ['Année', o.an], [o.type === 'Jeu' ? 'Éditeur' : 'Marque', o.ed], ['Développeur', o.dev], ['Genre', o.genre], ['Couleur probable', o.couleur]].filter(l => l[1]);
  $('fiche').innerHTML = `<h2>${esc(o.nom)}</h2><p><b>${avis(R)}</b></p>
  <div class="duo"><figure><img src="${vignette}" alt="Ta photo">Ta photo</figure><figure id="ref"><img alt="Référence"><span>Référence</span>${o.credit ? `<small style="display:block">${esc(o.credit)}</small>` : ''}</figure></div>
  <dl>${L.map(l => `<div><dt>${l[0]}</dt><dd>${esc(l[1])}</dd></div>`).join('')}</dl>${o.infos ? `<p class="note" style="white-space:pre-wrap">${esc(o.infos)}</p>` : ''}
  ${R.z ? '<button data-g>Analyser seulement cet objet</button>' : ''}<div class="r"><button data-back>Autres résultats</button>${o.id ? `<button data-x="${esc(o.id)}">Supprimer</button>` : ''}</div><button class="go" data-v>Nouvelle photo</button>`;
  const f = $('ref').querySelector('img'); f.onerror = () => { f.remove(); if ($('ref')) $('ref').querySelector('span').textContent = o.url ? 'Image de référence visible avec une connexion internet.' : 'Pas d’image de référence.'; }; if (o.url) f.src = o.url; else f.onerror();
}
$('fiche').onclick = async e => {
  const b = e.target.closest('button'); if (!b) return;
  if ('v' in b.dataset) aller('vue');
  else if ('g' in b.dataset) { quad = zone.map(p => p.slice()); reglage = true; aller('cadre'); }
  else if (b.dataset.x) {
    if (b.textContent !== 'Confirmer') { b.textContent = 'Confirmer'; return; }
    try { await op('readwrite', s => s.delete(b.dataset.x)); perso = perso.filter(p => p.id !== b.dataset.x); etat(); aller('vue'); } catch { b.textContent = 'Échec, réessaie'; }
  }
};
$('ajout').onsubmit = async e => {
  e.preventDefault(); const nom = $('a_nom').value.trim(); if (!nom || !analyse) return;
  const o = { id: 'p' + Date.now().toString(36), type: $('a_type').value, nom, plat: $('a_plat').value.trim(), an: $('a_an').value.trim(), info: $('a_info').value.trim(), photo: vignette, v: analyse.v, c: analyse.c };
  try { await op('readwrite', s => s.put(o)); perso.push(o); etat(); const R = { g: 'A', s: 1, x: o, n: 2 }; analyse.moi.unshift(R); liste(); fiche(R); aller('fiche'); }
  catch { $('aerr').textContent = "L'enregistrement a échoué. Vérifie l'espace libre du téléphone."; }
};
guide(); camera();
