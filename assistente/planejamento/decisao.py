"""Compara opções locais com o tempo disponível e justifica a sugestão."""
from datetime import datetime
import re
from .repositorio import conectar


def pedido_decisao(texto):
    return re.fullmatch(
        r"(?:(?:tenho|só tenho) (\d{1,3}) (?:minutos|min)[,.]? )?"
        r"(?:o que (?:devo|posso) fazer(?: agora)?|por onde começo|qual é a prioridade)[?!.]*",
        texto.strip(), re.I)


def recomendar(agenda, minutos=None):
    if minutos is not None and minutos <= 0:
        return "Informe pelo menos um minuto disponível."
    agora = agenda.relogio()
    with conectar(agenda.arquivo) as db:
        tarefas = db.execute("""SELECT t.id,t.texto,t.horario,b.minutos,b.plano,b.inicio
            FROM tarefas t LEFT JOIN blocos b ON b.tarefa=t.id
            WHERE t.feita=0 ORDER BY t.horario IS NULL,t.horario,t.id""").fetchall()
    if not tarefas:
        return "Não encontrei tarefas abertas na agenda local."
    seguintes = [r for r in tarefas if r[2] and datetime.fromisoformat(r[2]) > agora]
    intervalo = int((datetime.fromisoformat(seguintes[0][2])-agora).total_seconds()//60) if seguintes else None
    limites = [n for n in (minutos, intervalo) if n is not None]
    janela = min(limites) if limites else None
    motivo = []
    if seguintes:
        proxima = seguintes[0]
        motivo.append(f"Próximo horário · {datetime.fromisoformat(proxima[2]):%d/%m %H:%M} · {proxima[1]}.")
    if janela is not None:
        motivo.append(f"Janela disponível · {janela} min.")
    opcoes = []
    vistos = set()
    for tid, texto, hora, duracao, plano, original in tarefas:
        if hora and datetime.fromisoformat(hora) > agora:
            continue
        if plano and plano in vistos:
            continue
        if plano:
            vistos.add(plano)
        estimativa = duracao or (15 if hora else 25)
        cabe = janela is None or estimativa <= janela
        # Uma tarefa com hora vencida tem precedência entre as que cabem.
        prioridade = (not cabe, hora is None, hora or "", tid)
        opcoes.append((prioridade, tid, texto, hora, estimativa, duracao is None))
    if not opcoes:
        return "Não há pendências anteriores ao próximo horário.\n" + "\n".join(motivo)
    opcoes.sort()
    chave, tid, texto, hora, estimativa, suposta = opcoes[0]
    if chave[0]:
        return ("Nenhuma etapa inteira cabe no intervalo. Evitei iniciar uma tarefa que pode ultrapassá-lo.\n"
                + "\n".join(motivo) + "\nA menor estimativa é de " + str(min(r[4] for r in opcoes)) + " min.")
    motivo.append("O horário dessa tarefa já chegou." if hora else "É a primeira tarefa sem horário que cabe.")
    motivo.append(f"Duração {'estimada por padrão' if suposta else 'planejada'} · {estimativa} min.")
    longas = sum(r[0][0] for r in opcoes)
    if longas:
        motivo.append(f"Deixei de fora {longas} opção(ões) que ultrapassam a janela.")
    return f"Minha sugestão é começar pela tarefa #{tid} · {texto}.\n" + "\n".join(motivo)
