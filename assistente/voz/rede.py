"""Autoencoder espectral. Só a magnitude é prevista, a fase vem da gravação."""
import numpy as np
from ..audicao.sinal import TAXA


def separar(x):
    from scipy.signal import stft
    z = stft(x, TAXA, nperseg=320, noverlap=160)[2].T
    mag = np.abs(z)
    norma = np.maximum(np.linalg.norm(mag, axis=1, keepdims=True), 1e-8)
    return mag/norma, norma, np.exp(1j*np.angle(z))


def conjunto(clipes):
    treino, prova = [], []
    for x in clipes:
        m, energia, _ = separar(x)
        m = m[energia[:, 0] > energia.max()*.03]
        if len(m) < 12:
            raise ValueError("Pouco som útil. Selecione uma fala mais longa.")
        i = int(.8*len(m))
        treino.append(m[:i-1])
        prova.append(m[i:])
    return np.vstack(treino), np.vstack(prova)


def iniciar():
    rng = np.random.default_rng(41)
    w = rng.normal(0, .08, (161, 48)).astype("float32")
    return dict(w=w, v=w.T.copy(), passo=0, historico=np.empty((0, 2)))


def prever(x, w, v):
    return np.maximum(0, np.tanh(x @ w) @ v)


def reconstruir(x, d, versao="melhor"):
    m, energia, fase = separar(x)
    p = prever(m, d[versao+"_w"], d[versao+"_v"])
    z = p * energia * fase
    from scipy.signal import istft
    y = istft(z.T, TAXA, nperseg=320, noverlap=160)[1][:len(x)]
    return np.clip(y, -.98, .98).astype("float32")


def comparar(x, y):
    if len(x) != len(y):
        raise ValueError("A duração mudou.")
    snr = 10*np.log10((np.mean(x*x)+1e-12)/(np.mean((x-y)**2)+1e-12))
    return float(snr)
