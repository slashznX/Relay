"""Sugestões locais. Este pacote não executa comandos nem acessa a rede."""
import re
import unicodedata
from .exemplos import EXEMPLOS


def termos(texto):
    simples = unicodedata.normalize("NFKD", texto.casefold()).encode("ascii", "ignore").decode()
    palavras = re.findall("[a-z]+", simples)
    ignorar = {"de", "do", "da", "um", "uma", "que", "quais", "qual", "meus", "meu",
               "minha", "quero", "mostre", "por", "favor", "voce", "como", "ver", "no", "na"}
    return [p for p in palavras if len(p) >= 3 and p not in ignorar]


def atributos(palavras):
    for palavra in palavras:
        yield palavra, 2.
        bordas = "^" + palavra + "$"
        for i in range(len(bordas)-2):
            yield ":" + bordas[i:i+3], 1.


class Sugerir:
    def __init__(self, exemplos=EXEMPLOS):
        import numpy as np
        self.exemplos = exemplos
        self.comandos = tuple(exemplos)
        amostras = [(i, termos(frase)) for i, (_, frases) in enumerate(exemplos.values())
                    for frase in frases]
        self.vocab = {}
        for _, palavras in amostras:
            for termo, _ in atributos(palavras):
                self.vocab.setdefault(termo, len(self.vocab))
        self.x = np.stack([self._vetor(p) for _, p in amostras])
        self.y = np.array([i for i, _ in amostras])
        alvos = np.eye(len(self.comandos))[self.y]
        # Regressão logística multiclasse treinada do zero por gradiente em lote.
        self.pesos = np.zeros((len(self.vocab), len(self.comandos)))
        for _ in range(80):
            logits = self.x @ self.pesos
            exp = np.exp(logits - logits.max(axis=1, keepdims=True))
            erro = exp / exp.sum(axis=1, keepdims=True) - alvos
            self.pesos -= 0.3 * (self.x.T @ erro + 0.01 * self.pesos)

    def _vetor(self, palavras):
        import numpy as np
        v = np.zeros(len(self.vocab))
        for termo, valor in atributos(palavras):
            if termo in self.vocab:
                v[self.vocab[termo]] = valor
        return v / (np.linalg.norm(v) or 1.)

    def sugerir(self, texto: str) -> str:
        import numpy as np
        if not texto.strip() or texto.lstrip().startswith("/") or len(texto) > 250:
            return ""
        palavras = termos(texto)
        conhecidas = {p for p in palavras if p in self.vocab}
        if not conhecidas or len(conhecidas) * 2 < len(set(palavras)):
            return ""
        if len(conhecidas) == 1 and conhecidas <= {"quem", "onde", "abrir", "listar", "usar"}:
            return ""
        v = self._vetor(palavras)
        logits = v @ self.pesos
        i = int(logits.argmax())
        prob = 1 / np.exp(logits - logits[i]).sum()
        similaridade = (self.x[self.y == i] @ v).max()
        if prob < 0.50 or similaridade < 0.42:
            return ""
        comando = self.comandos[i]
        return f"Talvez ajude usar {comando} para {self.exemplos[comando][0]}."
