"""Rede neural de preferências treinada do zero."""


def escolher_pergunta(opcoes, previsoes):
    """Usada pelo aplicativo e pelo experimento de aprendizagem ativa."""
    return min(opcoes, key=lambda t: (abs(previsoes.get(t, 0)), t), default=None)


def prever(rede, gostos):
    # Cada linha representa o próprio conceito e seus vizinhos diretos.
    # A saída só serve para ordenar perguntas, nunca para gravar fatos.
    if set(gostos.values()) != {True, False}:
        return {}
    import numpy as np
    # Cada coluna deve receber os mesmos pesos iniciais em qualquer ordem.
    nomes = sorted(set(rede.nomes).union(gostos))
    indice = {nome: i for i, nome in enumerate(nomes)}
    posicoes = [indice[nome] for nome in rede.nomes]
    n = len(nomes)
    x = np.eye(n)
    x[np.ix_(posicoes, posicoes)] += np.log1p(rede.pesos)
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    ids = [i for i, nome in enumerate(nomes) if nome in gostos]
    dados = x[ids]
    y = np.array([float(gostos[nomes[i]]) for i in ids])
    # Duas linhas partilham uma coluna quando os conceitos estão ligados
    # diretamente ou por um vizinho comum. Qualquer oposição veta a hipótese.
    relacionados = (x @ dados.T) > 0
    positivos = relacionados[:, y == 1].any(axis=1)
    negativos = relacionados[:, y == 0].any(axis=1)
    candidatos = positivos ^ negativos
    candidatos[ids] = False
    if not candidatos.any():
        return {}
    rng = np.random.default_rng(42)
    w = rng.normal(0, 0.15, (n, 24))
    v = rng.normal(0, 0.15, 24)
    # Recomeçar evita carregar pesos de preferências já corrigidas.
    for _ in range(180):
        h = np.tanh(dados @ w)
        erro = (1 / (1 + np.exp(-(h @ v))) - y) / len(y)
        dw = dados.T @ (erro[:, None] * v * (1 - h*h))
        v -= 0.25 * (h.T @ erro)
        w -= 0.25 * dw
    scores = np.tanh(x @ w) @ v
    concordam = np.where(positivos, scores > 0, scores < 0)
    return {nomes[i]: float(scores[i]) for i in np.flatnonzero(candidatos & concordam)}
