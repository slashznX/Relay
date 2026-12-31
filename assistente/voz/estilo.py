"""Adaptação não supervisionada da base neural. Salva apenas parâmetros agregados."""
from pathlib import Path
import numpy as np
from . import neural
from .oficina import salvar, TAXA


def caminho(pasta):
    return Path(pasta)/"voz"/"estilo.npz"


def carregar(pasta):
    perfil = {}
    try:
        with np.load(caminho(pasta),allow_pickle=False) as z:
            perfil = {k:z[k] for k in ("cor","voz","altura")}
    except FileNotFoundError:
        if not (caminho(pasta).with_name("timbre.npz")).exists():
            raise ValueError("Selecione uma voz treinada ou adicione uma gravação.") from None
        perfil = dict(cor=0,altura=0,voz=1)
    rede = caminho(pasta).with_name("timbre.npz")
    if rede.exists():
        with np.load(rede,allow_pickle=False) as z:
            perfil["timbre"] = [z[k] for k in "abcd"]
    return perfil
