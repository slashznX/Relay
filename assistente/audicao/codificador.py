"""Previsão de um quadro omitido com quatro vizinhos independentes."""
from pathlib import Path
import numpy as np


def extrair(x):
    from ..voz.neural import espectros
    _, env = espectros(x)
    return reduzir(np.log(env+1e-8))


def reduzir(p):
    return p[:,:64].reshape(-1,32,2).mean(axis=2).astype("float32")


def contexto(m, indices):
    return np.hstack([m[indices+j] for j in (-8,-4,4,8)])


def media(x):
    return (x[:,32:64]+x[:,64:96])*.5


def pesos(w):
    return w[:6144].reshape(128,48), w[6144:].reshape(48,32)


def prever(x,w):
    a,b = pesos(w)
    z = np.tanh(x@a)
    return media(x)+z@b, z


def ler(pasta):
    caminho = Path(pasta)/"voz"/"audicao.npz"
    if caminho.exists():
        with np.load(caminho,allow_pickle=False) as d:
            if float(d["melhor"]) < float(d["base"]):
                return d["w"],d["centro"],d["escala"]


def representar(m, modelo):
    w,centro,escala = modelo
    x = (m-centro)/escala
    indices = np.arange(8,len(x)-8)
    if not len(indices):
        return None
    pred,z = prever(contexto(x,indices),w)
    erro = float(np.mean((pred-x[indices])**2))
    return np.r_[z.mean(axis=0),z.std(axis=0)],erro


def ligar(p, posicoes, modelo):
    """Ajuste conservador restrito às emendas da fala, sem tocar nas pausas."""
    w,centro,escala = modelo
    m = reduzir(p)
    ids = np.unique([i for j in posicoes for i in range(j-2,j+3)
                     if 8<=i<len(p)-8 and np.all(p[i-8:i+9,:64].max(axis=1)>-18.9)]).astype(int)
    if not len(ids):
        return
    x = (m-centro)/escala
    estimativa,_ = prever(contexto(x,ids),w)
    delta = (estimativa-x[ids])*escala
    p[ids,:64] += .16*np.repeat(delta.clip(-2,2),2,axis=1)
