"""Tarefas e avisos locais. Horários seguem o relógio do Windows."""
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta


AJUDA = """Agenda local  •  avisos nesta janela enquanto estiver aberta
Me lembre em 20 minutos de fazer uma pausa
Me lembre amanhã às 09:30 de ligar para Ana
/agenda adicionar Revisar o projeto
/agenda listar   ·   /agenda hoje   ·   /agenda feitas
/agenda concluir 1   ·   /agenda adiar 1 15   (minutos)
/agenda apagar 1   ·   /agenda confirmar"""


def interpretar(texto, agora):
    padrao = r"(?:me lembre|me lembra|lembrar)(?: de)? (.+)"
    pedido = re.fullmatch(padrao, texto, re.I)
    if not pedido:
        return
    quando = pedido[1]
    relativo = re.fullmatch(r"em (\d{1,5}) *(minutos?|min|m|horas?|h) (?:de )?(.+)", quando, re.I)
    if relativo:
        minutos = int(relativo[1]) * (60 if relativo[2].lower().startswith("h") else 1)
        if minutos == 0:
            raise ValueError("Escolha um intervalo maior que zero.")
        return agora + timedelta(minutes=minutos), relativo[3]
    horario = re.fullmatch(
        r"(?:(hoje|amanh[ãa]|\d{2}/\d{2}/\d{4}) )?(?:[àa]s )?(\d{1,2}):(\d{2}) (?:de )?(.+)",
        quando, re.I)
    if not horario:
        raise ValueError("Use “me lembre em 15 minutos de fazer uma pausa” ou “me lembre amanhã às 08:00 de sair”.")
    dia = (horario[1] or "").lower()
    try:
        base = datetime.strptime(dia, "%d/%m/%Y") if "/" in dia else agora
        data = base.replace(hour=int(horario[2]), minute=int(horario[3]), second=0, microsecond=0)
    except ValueError:
        raise ValueError("Confira a data e a hora. Use DD/MM/AAAA e HH:MM.") from None
    if dia.startswith("amanh") or (not dia and data <= agora):
        data += timedelta(days=1)
    if data <= agora:
        raise ValueError("Escolha um horário futuro.")
    return data, horario[4]


def formatar(linha):
    numero, texto, horario = linha
    data = datetime.fromisoformat(horario).strftime("%d/%m/%Y %H:%M") if horario else "sem horário"
    return f"#{numero} · {data} · {texto}"


class Agenda:
    def __init__(self, pasta, relogio=datetime.now):
        self.arquivo = pasta / "agenda.sqlite3"
        self.relogio = relogio
        self.ultimo = None
        self.pendente = None
        with closing(sqlite3.connect(self.arquivo)) as banco, banco:
            banco.execute("""CREATE TABLE IF NOT EXISTS tarefas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                texto TEXT NOT NULL, horario TEXT,
                feita INTEGER DEFAULT 0, avisada INTEGER DEFAULT 0)""")

    def cancelar(self):
        self.pendente = self.ultimo = None

    @staticmethod
    def em_plano(banco, numero):
        existe = banco.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='blocos'").fetchone()
        return bool(existe and banco.execute("SELECT 1 FROM blocos WHERE tarefa=?", (numero,)).fetchone())

    def avisos(self):
        with closing(sqlite3.connect(self.arquivo)) as banco, banco:
            linhas = banco.execute("""SELECT id, texto, horario FROM tarefas
                WHERE feita=0 AND avisada=0 AND horario<=? ORDER BY horario,id""",
                (self.relogio().isoformat(),)).fetchall()
            banco.executemany("UPDATE tarefas SET avisada=1 WHERE id=?", [(r[0],) for r in linhas])
            return [formatar(r) for r in linhas]

    def executar(self, texto):
        pendente, self.pendente = self.pendente, None
        self.ultimo = None
        agora = self.relogio()
        self.vence_contexto = agora + timedelta(minutes=5)
        if not texto.isprintable() or "?" in texto or "？" in texto:
            return "Não alterei a agenda. Faça um pedido direto, sem pergunta."
        if not texto.casefold().startswith("/agenda ") and re.search(
                r"\b(?:n[aã]o|nunca|nem|talvez|ou|ser[aá] que|acho que|na d[uú]vida)\b", texto, re.I):
            return "Não alterei a agenda. Qual é o lembrete desejado?"
        lembrete = interpretar(texto, agora)
        argumento = texto.partition(" ")[2].strip()
        acao, _, resto = argumento.partition(" ")
        acao = acao.casefold()
        with closing(sqlite3.connect(self.arquivo)) as banco, banco:
            if lembrete or (acao == "adicionar" and resto.strip()):
                data, assunto = lembrete or (None, resto.strip())
                hora = data.isoformat() if data else None
                banco.execute("BEGIN IMMEDIATE")
                iguais = banco.execute("""SELECT id,texto,horario FROM tarefas WHERE feita=0
                    AND texto=? COLLATE NOCASE AND horario IS ?""", (assunto, hora)).fetchmany(2)
                if len(iguais) > 1:
                    return "Há mais de uma tarefa igual. Confira os números em /agenda listar."
                if iguais:
                    igual = iguais[0]
                    if not self.em_plano(banco, igual[0]):
                        self.ultimo = igual
                    return "Já está na agenda · " + formatar(igual)
                item = banco.execute("INSERT INTO tarefas(texto,horario) VALUES(?,?)", (assunto, hora))
                self.ultimo = (item.lastrowid, assunto, hora)
                return "Agendado · " + formatar(self.ultimo)
            if acao in ("listar", "hoje", "feitas"):
                itens = banco.execute("""SELECT id,texto,horario FROM tarefas WHERE feita=?
                    ORDER BY horario IS NULL, horario, id""", (acao == "feitas",))
                return "\n".join(formatar(r) for r in itens if acao != "hoje" or
                                 (r[2] or "").startswith(agora.date().isoformat())) or "Nenhuma tarefa nessa lista."
            if texto.strip().casefold() == "/agenda confirmar":
                if not pendente or agora >= pendente[1]:
                    return "Nenhuma exclusão pendente na agenda."
                if len(pendente) == 3:
                    original, _, novo = pendente
                    if datetime.fromisoformat(novo[2]) <= agora:
                        return "Horário vencido. Nada alterado."
                    banco.execute("BEGIN IMMEDIATE")
                    if self.em_plano(banco, original[0]):
                        return "A tarefa agora pertence a um plano. Confira a agenda novamente."
                    if banco.execute("SELECT 1 FROM tarefas WHERE id<>? AND texto=? COLLATE NOCASE AND horario=? AND feita=0",
                                     novo).fetchone():
                        return "Já existe outro lembrete igual. Nada alterado."
                    mudou = banco.execute("""UPDATE tarefas SET texto=?,horario=?,avisada=0
                        WHERE id=? AND texto=? AND horario IS ? AND feita=0""", (*novo[1:], *original))
                    if not mudou.rowcount:
                        return "A tarefa mudou. Confira a agenda novamente."
                    self.ultimo = novo
                    return "Atualizado · " + formatar(novo)
                banco.execute("BEGIN IMMEDIATE")
                original, vinculo = pendente[0]
                if self.em_plano(banco, original[0]) != vinculo:
                    return "O vínculo da tarefa mudou. Peça outra prévia."
                apagada = banco.execute("""DELETE FROM tarefas WHERE id=? AND texto=? AND horario IS ?
                    AND feita=? AND avisada=?""", original)
                if not apagada.rowcount:
                    return "A tarefa mudou ou não existe mais. Nada foi apagado."
                return "Tarefa apagada."
            op = re.fullmatch(r"(concluir|adiar|apagar) #?([0-9]{1,12})(?: ([0-9]{1,5}))?", argumento, re.I)
            if not op or (acao == "adiar") != bool(op[3]):
                return AJUDA
            numero = int(op[2])
            banco.execute("BEGIN IMMEDIATE")
            linha = banco.execute("SELECT id,texto,horario,feita,avisada FROM tarefas WHERE id=?", (numero,)).fetchone()
            if not linha:
                return "Não encontrei essa tarefa."
            if acao == "apagar":
                self.pendente = ((linha, self.em_plano(banco, numero)), agora + timedelta(seconds=60))
                return f"Apagar {formatar(linha[:3])}? Use /agenda confirmar em até 60 segundos."
            if acao == "concluir":
                banco.execute("UPDATE tarefas SET feita=1 WHERE id=?", (numero,))
                return f"Tarefa #{numero} concluída."
            if not int(op[3]):
                raise ValueError("Informe um número positivo de minutos.")
            nova = (agora + timedelta(minutes=int(op[3]))).isoformat()
            banco.execute("UPDATE tarefas SET horario=?, avisada=0, feita=0 WHERE id=?", (nova, numero))
            return "Reagendado · " + formatar((numero, linha[1], nova))
