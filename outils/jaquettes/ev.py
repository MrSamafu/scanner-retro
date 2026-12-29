"""Modele d'empreinte d'image (MobileNetV2) et photos simulees pour les tests."""
import random
import cv2
import numpy as np
import torch
from lire_poids import lire
from torch import nn

torch.set_num_threads(2)
random.seed(1)
np.random.seed(1)


def conv(i, o, k, s=1, g=1):
    return [nn.Conv2d(i, o, k, s, k // 2, groups=g, bias=False), nn.BatchNorm2d(o)]


class Bloc(nn.Module):
    def __init__(self, i, o, s, t):
        super().__init__()
        h = i * t
        self.res = s == 1 and i == o
        c = [] if t == 1 else conv(i, h, 1) + [nn.ReLU6()]
        self.conv = nn.Sequential(*c, *conv(h, h, 3, s, h), nn.ReLU6(), *conv(h, o, 1))

    def forward(self, x):
        return x + self.conv(x) if self.res else self.conv(x)


class M(nn.Module):
    def __init__(self, poids='m/v2.pth'):
        super().__init__()
        c = [nn.Sequential(*conv(3, 32, 3, 2), nn.ReLU6())]
        i = 32
        for t, o, n, s in [(1, 16, 1, 1), (6, 24, 2, 2), (6, 32, 3, 2), (6, 64, 4, 2),
                           (6, 96, 3, 1), (6, 160, 3, 2), (6, 320, 1, 1)]:
            for k in range(n):
                c.append(Bloc(i, o, s if k == 0 else 1, t))
                i = o
        self.f = nn.ModuleList(c)
        self.fin = nn.Sequential(*conv(320, 1280, 1), nn.ReLU6())
        # Correspondance par ordre : les poids sont lus sans executer de code (lire_poids).
        src = [(k, v) for k, v in lire(poids).items()
               if not k.startswith('classifier')]
        dst = self.state_dict()
        assert len(src) == len(dst), (len(src), len(dst))
        for (a, v), (b, w) in zip(src, dst.items()):
            assert v.shape == w.shape and a.split('.')[-1] == b.split('.')[-1], (a, b)
        self.load_state_dict({b: v for (_, v), b in zip(src, dst)})
        self.register_buffer('m', torch.tensor([.485, .456, .406]).view(1, 3, 1, 1) * 255)
        self.register_buffer('d', torch.tensor([.229, .224, .225]).view(1, 3, 1, 1) * 255)
        self.eval()

    def forward(self, x):
        x = (x - self.m) / self.d
        for n, l in enumerate(self.f):
            x = l(x)
            if n == 13:
                a = x
        b = self.fin(x)
        a = nn.functional.avg_pool2d(a, 7).flatten(1)
        b = (b.clamp(min=1e-6) ** 3).mean((2, 3)) ** (1 / 3)
        z = nn.functional.normalize
        return torch.cat([z(a), z(b)], 1)


def prep(im):
    return cv2.resize(im, (224, 224), interpolation=cv2.INTER_AREA)


def photo(im, marge, jit, dur):
    """Jaquette en perspective sur un fond, ombre, reflet, flou, bruit, puis cadrage approximatif."""
    h, w = im.shape[:2]
    W, H = 900, 1200
    k = min(W * .7 / w, H * .7 / h)
    cw, ch = w * k, h * k
    x0, y0 = (W - cw) / 2, (H - ch) / 2
    q = np.float32([[x0, y0], [x0 + cw, y0], [x0 + cw, y0 + ch], [x0, y0 + ch]])
    q = q + np.random.uniform(-1, 1, (4, 2)) * (45 if dur else 22)
    a = np.radians(random.uniform(-8, 8))
    c = q.mean(0)
    q = ((q - c) @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]]) + c).astype('f4')
    A = cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]), q)
    bg = cv2.resize(np.random.randint(40, 200, (6, 5, 3), np.uint8), (W, H), interpolation=cv2.INTER_CUBIC)
    m = cv2.warpPerspective(np.ones((h, w), 'f4'), A, (W, H))[..., None]
    p = cv2.warpPerspective(im, A, (W, H)).astype('f4') * m + bg * (1 - m)
    yy, xx = np.mgrid[0:H, 0:W].astype('f4')
    gx, gy = random.uniform(x0, x0 + cw), random.uniform(y0, y0 + ch)
    omb = xx / W if random.random() < .5 else yy / H
    p *= (.55 if dur else .75) + (.6 if dur else .4) * omb[..., None]
    d2 = ((xx - gx) * random.uniform(.5, 1)) ** 2 + (yy - gy) ** 2
    p += random.uniform(60, 190 if dur else 110) * np.exp(-d2 / (2 * (110 if dur else 70) ** 2))[..., None]
    p *= np.random.uniform(.85, 1.15, 3)
    p = cv2.GaussianBlur(p, (0, 0), random.uniform(.8, 3 if dur else 1.8)) + np.random.normal(0, 7, p.shape)
    p = p.clip(0, 255).astype('u1')
    if marge is None:
        s = (q + np.random.uniform(-jit, jit, (4, 2))).astype('f4')
    else:
        l, t = q.min(0)
        r, b = q.max(0)
        e = marge * max(cw, ch)
        s = np.float32([[l - e, t - e], [r + e, t - e], [r + e, b + e], [l - e, b + e]])
    T = cv2.getPerspectiveTransform(s, np.float32([[0, 0], [448, 0], [448, 448], [0, 448]]))
    return cv2.warpPerspective(p, T, (448, 448), borderMode=cv2.BORDER_REPLICATE)
