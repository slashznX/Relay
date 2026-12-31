"""Reconstrução de detalhes espectrais da voz com uma rede própria por perfil."""
from pathlib import Path
from time import monotonic
from hashlib import sha256
import numpy as np

from .oficina import ler, salvar, TAXA
from .neural import espectros


def reduzir(x):
    return x.reshape(-1,8,8).mean(2)


def prever(x,pesos):
    a,b,c,d = pesos
    h = np.tanh(x@a+b)
    return h@c+d,h


def aplicar(p,pesos,ativo):
    if not ativo.any():
        return
    y = p[ativo,:64]
    x = reduzir(y-y.mean(1,keepdims=True))
    detalhe = prever(x/3,pesos)[0]
    detalhe -= detalhe.mean(1,keepdims=True)
    alvo = np.repeat(x,8,axis=1)+detalhe
    p[ativo,:64] += .25*np.clip(alvo-(y-y.mean(1,keepdims=True)),-1.2,1.2)
