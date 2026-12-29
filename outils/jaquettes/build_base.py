"""Produit www/model.onnx, www/vecs.bin (int8, 512 par jaquette) et www/games.json."""
import json
import os
import numpy as np
import onnxruntime as ort
import torch
from ev import M

DIM = 512
os.makedirs('www', exist_ok=True)
z = np.load('D.npz')
D, ids = z['D'].astype('f8'), z['ids']
Qz = np.load('Q.npz')
S = json.load(open('sel.json'))
mu = D.mean(0)
w, V = np.linalg.eigh(np.cov((D - mu).T))
P = V[:, ::-1][:, :DIM] * w[::-1][:DIM] ** -.5


class Export(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.n = M()
        self.register_buffer('mu', torch.tensor(mu, dtype=torch.float32))
        self.register_buffer('P', torch.tensor(P.copy(), dtype=torch.float32))

    def forward(self, x):
        return torch.nn.functional.normalize((self.n(x) - self.mu) @ self.P, dim=1)


e = Export().eval()
x = torch.rand(2, 3, 224, 224) * 255
torch.onnx.export(e, (x,), 'www/model.onnx', input_names=['x'], output_names=['v'],
                  dynamic_axes={'x': {0: 'n'}, 'v': {0: 'n'}}, opset_version=17, dynamo=False)
o = ort.InferenceSession('www/model.onnx').run(None, {'x': x.numpy()})[0]
with torch.no_grad():
    print('ecart onnx', np.abs(o - e(x).numpy()).max(), os.path.getsize('www/model.onnx') // 1000, 'Ko')


def nz(a):
    return a / np.linalg.norm(a, axis=1, keepdims=True)


E = nz((D - mu) @ P)
I = np.clip(np.round(E * 400), -127, 127).astype('i1')
I.tofile('www/vecs.bin')
C = ['t', 'p', 'r', 'releaseyear', 'publisher', 'developer', 'genre', 'maxusers', 'serial', 'n', 'pp']
json.dump([[S[i].get(c, '') for c in C] for i in ids], open('www/games.json', 'w'), ensure_ascii=False, separators=(',', ':'))
ti = np.array([S[i]['t'] for i in ids])
F = nz(I.astype('f8'))
for k in Qz.files:
    if k == 'q':
        continue
    s = nz((Qz[k] - mu) @ P) @ F.T
    q = Qz['q']
    top = np.argsort(-s, 1)[:, :5]
    ok = [ti[top[j, 0]] == ti[i] for j, i in enumerate(q)]
    r5 = np.mean([ti[i] in ti[top[j]] for j, i in enumerate(q)])
    bon = np.array([s[j][ti == ti[i]].max() for j, i in enumerate(q)])
    abs_ = np.array([s[j][ti != ti[i]].max() for j, i in enumerate(q)])
    print(f'{k:16} top1 {np.mean(ok):.0%} top5 {r5:.0%} | bon p5 {np.quantile(bon, .05):.2f} med {np.median(bon):.2f}'
          f' | objet absent med {np.median(abs_):.2f} p95 {np.quantile(abs_, .95):.2f} max {abs_.max():.2f}')
