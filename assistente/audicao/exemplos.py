"""Somente exemplos ensinados explicitamente são gravados."""
from contextlib import closing
import sqlite3
import numpy as np
from .sinal import BANDAS


class Exemplos:
    def __init__(self, pasta):
        self.arquivo = pasta / "sons.sqlite3"
        self.amostras = []
        if self.arquivo.exists():
            with closing(sqlite3.connect(self.arquivo)) as db:
                for nome, sinal in db.execute("SELECT nome,sinal FROM sons ORDER BY rowid"):
                    vetor = np.frombuffer(sinal, dtype="float32")
                    if vetor.size == BANDAS * 32:
                        self.amostras.append((nome, vetor.reshape(32, BANDAS)))

    def ensinar(self, nome, vetor):
        nome = " ".join(nome.split()).casefold()
        if not nome or len(nome) > 60 or not nome.isprintable():
            raise ValueError("Escolha um nome de até 60 caracteres.")
        if len(self.amostras) >= 500:
            raise ValueError("Limite de 500 exemplos. Remova alguns para continuar.")
        with closing(sqlite3.connect(self.arquivo)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS sons(nome TEXT NOT NULL, sinal BLOB NOT NULL)")
            db.execute("INSERT INTO sons VALUES(?,?)", (nome, vetor.astype("float32").tobytes()))
        self.amostras.append((nome, vetor.copy()))

    def esquecer(self, nome):
        if not self.amostras:
            return
        with closing(sqlite3.connect(self.arquivo)) as db, db:
            db.execute("DELETE FROM sons WHERE nome=?", (nome,))
        self.amostras = [(n, v) for n, v in self.amostras if n != nome]

    def _comparar(self, vetor):
        resultados = {}
        for nome, ref in self.amostras:
            resultados[nome] = max(resultados.get(nome, 0), float(np.vdot(ref, vetor)))
        ranking = sorted(resultados, key=resultados.get, reverse=True)
        if not ranking:
            return None, 0
        melhor = resultados[ranking[0]]
        if melhor < .82 or (len(ranking) > 1 and melhor - resultados[ranking[1]] < .05):
            return None, melhor
        return ranking[0], melhor

    def identificar(self, vetor):
        nome, melhor = self._comparar(vetor)
        if not nome:
            return "som desconhecido ou ambíguo" if self.amostras else "som detectado"
        return f"parecido com {nome} · similaridade {min(melhor, 1):.2f}"

    def reconhecimento(self, vetor):
        nome, score = self._comparar(vetor)
        if not nome or score < .90:
            return
        primeira = None
        for n, v in self.amostras:
            if n == nome and np.vdot(v, vetor) >= .85:
                if primeira is None:
                    primeira = v
                elif not np.array_equal(primeira, v):
                    return nome

    def consulta(self, vetor):
        nome = self.reconhecimento(vetor)
        return {"agenda": "/agenda hoje", "agora": "/plano agora", "rotinas": "/rotina hoje",
                "prioridade": "O que devo fazer agora?"}.get(nome)
