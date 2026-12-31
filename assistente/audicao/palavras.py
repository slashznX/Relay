"""Reconhecedor de vocabulário fechado, sem pesos de terceiros."""
from pathlib import Path
import numpy as np

from .sinal import BANDAS

MODELO = Path(__file__).with_name("vocabulario.npz")
CONSULTAS = {
    "agenda": "/agenda hoje",
    "tarefas": "/agenda listar",
    "rotinas": "/rotina hoje",
    "agora": "/plano agora",
    "prioridade": "O que devo fazer agora?",
    "planos": "/plano listar",
    "diário": "/diario hoje",
    "semana": "/diario semana",
    "lembranças": "/juntos",
    "computador": "/pc sistema",
}


def caracteristicas(matriz):
    # Contorno no tempo e contraste relativo entre bandas vizinhas.
    x = np.sqrt(np.maximum(matriz, 0))
    x = np.concatenate((x - x.mean(axis=-1, keepdims=True), np.diff(x, axis=-1)), axis=-1)
    x = x.reshape(-1, 32*(2*BANDAS-1))
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-6)


class Palavras:
    def __init__(self, arquivo=MODELO):
        self.pesos = None
        if arquivo is not None and arquivo.is_file():
            with np.load(arquivo, allow_pickle=False) as dados:
                if list(dados["classes"]) == list(CONSULTAS):
                    self.pesos = dados["pesos"]
                    self.referencias = dados["referencias"]
                    self.ids = dados["ids"]

    def sugerir(self, vetor, exemplos):
        pessoal = exemplos.reconhecimento(vetor)
        if pessoal:
            # Um som conhecido com outro nome também é evidência contra a consulta.
            return pessoal if pessoal in CONSULTAS else None
        return self.classificar(vetor)

    def classificar(self, vetor):
        if self.pesos is None:
            return None
        x = caracteristicas(vetor)[0]
        scores = x @ self.pesos
        segundo, primeiro = np.argsort(scores)[-2:]
        if scores[primeiro] < .44 or scores[primeiro]-scores[segundo] < .23:
            return None
        afinidade = np.max(self.referencias[self.ids == primeiro] @ x)
        if afinidade < .68:
            return None
        return list(CONSULTAS)[primeiro]
