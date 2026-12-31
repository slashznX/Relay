"""Execute na raiz com python -B -m experimentos.preferencias."""
from collections import Counter
from random import Random

from assistente.aprendizado import prever
from assistente.memoria.associativa import Memoria


def cenario(semente):
    treino = {"jardim": True, "mar": True, "fila": False, "ruído": False}
    testes = {
        "direto": {"flores": True, "buzina": False},
        "indireto": {"mudas": True, "trânsito": False},
        "conflito": {"feira": True, "porto": False},
        "isolado": {"xadrez": True, "boliche": False},
        "exceção": {"espinhos": False, "concerto": True},
    }
    pares = [
        ("jardim", "flores"), ("ruído", "buzina"),
        ("flores", "mudas"), ("buzina", "trânsito"),
        ("jardim", "feira"), ("fila", "feira"),
        ("mar", "porto"), ("ruído", "porto"),
        ("xadrez", "boliche"),
        ("jardim", "espinhos"), ("ruído", "concerto"),
    ]
    # Mantém a sequência do experimento original.
    Random(semente).shuffle(pares)
    return Memoria(pares), treino, testes


def inedito(semente):
    treino = {"trilha": True, "livro": True, "pressa": False, "poeira": False}
    testes = {
        "consenso": {"mapa": True, "obra": False},
        "divergente": {"corrida": False, "sebo": True},
        "distante": {"riacho": True, "garganta": False},
        "repetido": {"caminhada": True, "prazo": False},
        "exceção": {"subida": False, "sótão": True},
    }
    pares = [
        ("trilha", "mapa"), ("livro", "mapa"),
        ("pressa", "obra"), ("poeira", "obra"),
        ("trilha", "corrida"), ("trilha", "corrida"), ("pressa", "corrida"),
        ("poeira", "sebo"), ("poeira", "sebo"), ("livro", "sebo"),
        ("trilha", "mata"), ("mata", "ponte"), ("ponte", "riacho"),
        ("poeira", "ar"), ("ar", "tosse"), ("tosse", "garganta"),
        ("trilha", "caminhada"), ("pressa", "prazo"),
        ("trilha", "caminhada"), ("pressa", "prazo"),
        ("trilha", "subida"), ("poeira", "sótão"),
    ]
    rng = Random(semente)
    rng.shuffle(pares)
    rotulos = list(treino.items())
    rng.shuffle(rotulos)
    return Memoria(pares), dict(rotulos), testes


def voto(rede, treino):
    sinais = [1 if treino.get(n) else -1 if n in treino else 0 for n in rede.nomes]
    return dict(zip(rede.nomes, rede.pesos @ sinais))


def resultado(score, resposta):
    if score is None:
        return "abstenção"
    if abs(score) <= 1e-9:
        return "empate"
    return "acerto" if (score > 0) == resposta else "erro"


def avaliar(repeticoes=20, gerar=cenario):
    linhas = {}
    decisoes = {}
    for semente in range(repeticoes):
        rede, treino, testes = gerar(semente)
        for metodo, modelo in (("rede", prever), ("voto", voto)):
            scores = modelo(rede, treino)
            for grupo, respostas in testes.items():
                contagem = linhas.setdefault((grupo, metodo), Counter())
                for nome, resposta in respostas.items():
                    chave = resultado(scores.get(nome), resposta)
                    decisoes.setdefault((metodo, nome), set()).add(chave)
                    contagem[chave] += 1
                    linhas.setdefault(("total", metodo), Counter())[chave] += 1
    instaveis = {m: sorted(n for (metodo, n), d in decisoes.items()
                           if metodo == m and len(d) > 1) for m in ("rede", "voto")}
    return linhas, instaveis


if __name__ == "__main__":
    for titulo, gerar in (("Original", cenario), ("Inédito", inedito)):
        linhas, instaveis = avaliar(gerar=gerar)
        print(titulo, "· alvos instáveis", instaveis)
        print("Grupo       Método   Acertos  Erros  Empates  Abstenções  Cobertura")
        for (grupo, metodo), c in linhas.items():
            cobertura = (c["acerto"] + c["erro"]) / c.total()
            print(f"{grupo:11} {metodo:7} {c['acerto']:7} {c['erro']:6} {c['empate']:8}"
                  f" {c['abstenção']:11} {cobertura:10.1%}")
