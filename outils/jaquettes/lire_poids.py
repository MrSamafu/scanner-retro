"""Lit l'ancien format de poids PyTorch sans executer de code : seuls des tableaux sont acceptes."""
import collections
import pickle
import numpy as np
import torch

TYPES = {'FloatStorage': np.dtype('<f4'), 'LongStorage': np.dtype('<i8')}


def lire(chemin):
    stock, vues = {}, []

    def rebuild(st, off, size, stride, *_):
        v = (st, off, tuple(size), tuple(stride))
        vues.append(v)
        return v

    class Lecteur(pickle.Unpickler):
        def find_class(self, mod, nom):
            if (mod, nom) == ('collections', 'OrderedDict'):
                return collections.OrderedDict
            if (mod, nom) == ('torch._utils', '_rebuild_tensor_v2'):
                return rebuild
            if mod == 'torch' and nom in TYPES:
                return nom
            raise pickle.UnpicklingError(f'refuse : {mod}.{nom}')

        def persistent_load(self, p):
            _, typ, cle, _, n = p[:5]
            stock.setdefault(cle, [TYPES[typ], n, None])
            return cle

    with open(chemin, 'rb') as f:
        assert Lecteur(f).load() == 0x1950a86a20f9469cfc6c
        Lecteur(f).load()
        Lecteur(f).load()
        etat = Lecteur(f).load()
        for cle in Lecteur(f).load():
            typ, n, _ = stock[cle]
            assert int.from_bytes(f.read(8), 'little') == n
            stock[cle][2] = np.frombuffer(f.read(n * typ.itemsize), typ)
    res = collections.OrderedDict()
    for k, (st, off, size, stride) in etat.items():
        n = int(np.prod(size)) if size else 1
        attendu = tuple(int(np.prod(size[i + 1:])) for i in range(len(size)))
        assert all(a == b or s == 1 for a, b, s in zip(stride, attendu, size)), k
        res[k] = torch.from_numpy(stock[st][2][off:off + n].reshape(size).copy())
    return res
