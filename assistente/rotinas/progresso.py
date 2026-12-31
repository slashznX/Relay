"""Contagem por dias de calendário local, sem considerar duração das atividades."""
from datetime import timedelta


def progresso(nome, inicio, marcacoes, hoje):
    dia = timedelta(days=1)
    cursor = hoje if hoje in marcacoes else hoje - dia
    sequencia = 0
    while cursor in marcacoes:
        sequencia += 1
        cursor -= dia

    semana = [hoje - timedelta(days=i) for i in range(6, -1, -1)]
    total = sum(d in marcacoes for d in semana)
    elegiveis = sum(d >= inicio for d in semana)
    def situacao(d):
        if d in marcacoes:
            return "feito"
        if d < inicio:
            return "antes da criação"
        return "em aberto" if d == hoje else "sem registro"

    linhas = [nome, f"Sequência atual · {sequencia} {'dia' if sequencia == 1 else 'dias'}",
              f"Últimos 7 dias · {total} de {elegiveis} dias disponíveis"]
    linhas.extend(f"{d:%d/%m} · {situacao(d)}" for d in semana)
    return "\n".join(linhas)
