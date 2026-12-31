"""Modelo neural de próxima palavra. Não interpreta instruções nem executa saídas."""
from pathlib import Path
import re
import numpy as np


def tokens(s):
    return re.findall(r"[^\W\d_]+", s.casefold())


def caminho(pasta):
    return Path(pasta)/"linguagem"/"palavras.npz"


def prever(pesos,x):
    emb,w,b,v,c = pesos
    a = emb[x].reshape(len(x),-1)
    h = np.tanh(a@w+b)
    z = h@v+c
    p = np.exp(z-z.max(axis=1,keepdims=True))
    return a,h,p/p.sum(axis=1,keepdims=True)


def completar(pasta,texto):
    if not tokens(texto):
        return resumo(pasta)+"\nUse /completar quero ver"
    if not caminho(pasta).exists():
        return "Modelo de linguagem indisponível."
    with np.load(caminho(pasta),allow_pickle=False) as d:
        vocab = list(d["vocab"])
        pesos = [d[f"b{i}"] for i in range(5)]
    idx = {p:i for i,p in enumerate(vocab)}
    x = ([0]*4+[idx.get(p,1) for p in tokens(texto)])[-4:]
    if max(x)<2:
        return "Não reconheci essas palavras no material de treino."
    p = prever(pesos,np.array([x]))[2][0]
    return "Próximas palavras sugeridas · "+" · ".join(vocab[i] for i in np.argsort(-p[2:])[:5]+2)
