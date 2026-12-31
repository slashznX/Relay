"""Aprendizagem ativa. Compare as políticas sem consultar os alvos de avaliação."""
from collections import Counter
from random import Random

from assistente.aprendizado import escolher_pergunta, prever
from assistente.memoria.associativa import Memoria


def gerar(semente):
    # Nomes embaralhados para que as letras não indiquem vizinhança ou classe.
    rng = Random(semente)
    nomes = [f"conceito {i:02}" for i in range(36)]
    rng.shuffle(nomes)
    pares, treino, candidatos, alvos = [], {}, {}, {}
    for grupo in range(6):
        raiz, conhecido, opcao, outra, normal, excecao = nomes[grupo*6:grupo*6+6]
        valor = grupo % 2 == 0
        if grupo < 2:
            treino[conhecido] = valor
        else:
            candidatos[conhecido] = valor
        candidatos[raiz] = candidatos[opcao] = valor
        candidatos[outra] = not valor if grupo in (0, 3) else valor
        alvos[normal] = (valor, "regular")
        alvos[excecao] = (not valor if grupo % 3 == 0 else valor,
                          "exceção" if grupo % 3 == 0 else "regular")
        pares.extend((raiz, termo) for termo in (conhecido, opcao, outra, normal, excecao))
    return Memoria(pares), treino, candidatos, alvos


def ensaio(semente, politica, limites=(0, 2, 4, 8)):
    rede, treino, candidatos, alvos = gerar(semente)
    rng = Random(semente + 1000)
    resultado = Counter()
    perguntas = []
    for passo in range(max(limites)+1):
        scores = prever(rede, treino)
        if passo in limites:
            for alvo, (gosta, tipo) in alvos.items():
                score = scores.get(alvo)
                status = "abstenção" if score is None else "acerto" if (score > 0) == gosta else "erro"
                resultado[passo, tipo, status] += 1
                resultado[passo, "total", status] += 1
        if passo == max(limites):
            break
        if politica == "rede":
            nome = escolher_pergunta(candidatos, scores)
        elif politica == "aleatória":
            nome = rng.choice(sorted(candidatos))
        else:
            raise ValueError("Política desconhecida")
        perguntas.append(nome)
        treino[nome] = candidatos.pop(nome)
    return resultado, perguntas


if __name__ == "__main__":
    for politica in ("rede", "aleatória"):
        soma = Counter()
        for semente in range(20):
            soma.update(ensaio(semente, politica)[0])
        print(politica, "· acertos, erros, abstenções")
        for passo in (0, 2, 4, 8):
            for tipo in ("total", "exceção"):
                print(passo, tipo, *(soma[passo, tipo, nome] for nome in ("acerto", "erro", "abstenção")))
