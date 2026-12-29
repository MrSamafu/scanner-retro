import glob
import json
import random
import time
import cv2
import numpy as np
import torch
from ev import M, photo, prep

n = M()


@torch.no_grad()
def emb(L):
    o = []
    for i in range(0, len(L), 64):
        x = np.stack(L[i:i + 64])[:, :, :, ::-1].copy()
        o.append(n(torch.from_numpy(x).permute(0, 3, 1, 2).float()))
    return torch.cat(o).numpy()


fs = sorted(glob.glob('cov/*.jpg'))
t = time.time()
D = np.concatenate([emb([prep(cv2.imread(f)) for f in fs[i:i + 640]]) for i in range(0, len(fs), 640)])
ids = [int(f[4:-4]) for f in fs]
np.savez('D.npz', D=D, ids=ids)
print(D.shape, round(time.time() - t), 's')
S = json.load(open('sel.json'))
ti = [S[i]['t'] for i in ids]
q = random.sample(range(len(fs)), 300)
CAS = {'coins': (None, 14, 0), 'coins dur': (None, 20, 1), 'cadre +4%': (.04, 0, 0), 'cadre +12% dur': (.12, 0, 1)}
Q = {k: emb([prep(photo(cv2.imread(fs[i]), *a)) for i in q]) for k, a in CAS.items()}
np.savez('Q.npz', q=q, **Q)


def nz(x):
    return x / np.linalg.norm(x, axis=1, keepdims=True)


def rep(D, Q, l):
    for k, v in Q.items():
        o = np.argsort(-(v @ D.T), 1)[:, :5]
        r1 = np.mean([ti[o[j, 0]] == ti[i] for j, i in enumerate(q)])
        r5 = np.mean([any(ti[x] == ti[i] for x in o[j]) for j, i in enumerate(q)])
        print(f'{l:14}{k:16} top1 {r1:.0%} top5 {r5:.0%}')


rep(nz(D), {k: nz(v) for k, v in Q.items()}, 'brut')
mu = D.mean(0)
w, V = np.linalg.eigh(np.cov((D - mu).T))
w, V = w[::-1], V[:, ::-1]
for d in (256, 512):
    for p in (.25, .5):
        P = V[:, :d] * w[:d] ** -p
        rep(nz((D - mu) @ P), {k: nz((v - mu) @ P) for k, v in Q.items()}, f'pca{d} p{p}')
