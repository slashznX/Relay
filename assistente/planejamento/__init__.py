"""Prévia, execução e verificação de objetivos na agenda local."""
from dataclasses import dataclass
from datetime import datetime
import re
from time import monotonic

from . import repositorio as repo

AJUDA = """Planejamento local
Organize meu dia amanhã às 09:00
Quero estudar matemática por 60 minutos amanhã às 14:00
/plano projeto Apresentação | amanhã 10:00 | 20 Pesquisar | 30 Escrever | 10 Revisar
/plano agora   ·   /plano listar   ·   /plano ver 1   ·   /plano desfazer 1
/plano retomar 1 amanhã às 10:00
Os horários usam a agenda deste programa. Confira a prévia antes de confirmar."""


@dataclass(frozen=True)
class Previa:
    entrada: str
    referencia: datetime
    dados: tuple
    vence: float
    desfazer: int | None = None
    retomar: int | None = None


def traduzir_plano(texto):
    if texto.startswith("/") or len(texto) > 500 or not texto.isprintable():
        return texto
    if texto.casefold().rstrip("?!.") in ("o que faço agora", "qual a próxima etapa", "o que tenho agora"):
        return "/plano agora"
    retomar = re.fullmatch(r"(?:retome|retomar|reorganize|replaneje) (?:o )?plano #?(\d{1,12})(?: (?:para )?(.+?))?[.!]?", texto, re.I)
    if retomar:
        return f"/plano retomar {retomar[1]} {retomar[2] or ''}"
    diario = re.fullmatch(r"(?:organize|planeje|organizar|planejar|prepare) (?:o )?meu dia(?: (.+?))?[.!]?", texto, re.I)
    if diario:
        return "/plano dia " + (diario[1] or "")
    sessao = re.fullmatch(r"(?:quero |planeje )?(estudar .+ por \d{1,3} *(?:minutos?|min|m)\b.*?)[.!]?", texto, re.I)
    if sessao:
        return "/plano " + sessao[1]
    return texto


def exibir(dados):
    meta, blocos, desvios, sobraram = dados
    linhas = [f"Prévia · {meta.assunto} · {blocos[0].inicio:%d/%m/%Y}",
              f"{len(blocos)} etapas · {sum(b.etapa.minutos for b in blocos)} min em blocos"]
    for b in blocos:
        identificador = f"#{b.etapa.tarefa} " if b.etapa.tarefa else ""
        linhas.append(f"{b.inicio:%H:%M} – {b.fim:%H:%M}   {identificador}{b.etapa.texto}")
    if desvios:
        linhas.append("Ajustei os horários para evitar compromissos. Reservei 15 min por lembrete sem duração.")
    if sobraram:
        linhas.append("As demais tarefas ficam sem horário. Limite de 12 blocos e fim à meia-noite.")
    linhas.append("Vou colocar avisos no início de cada bloco. Use /plano confirmar em 60 s ou /cancelar.")
    return "\n".join(linhas)


class Planejador:
    def __init__(self, agenda):
        self.confirmado = None
        self.arquivo = agenda.arquivo
        self.agora = agenda.relogio
        self.pendente = None
        repo.iniciar(self.arquivo)

    def cancelar(self):
        self.pendente = None

    def _propor_retomada(self, numero, quando, agora, dados):
        blocos, ajustes, linhas = dados
        antigas = {r[0]: datetime.fromisoformat(r[2]) for r in linhas}
        saida = [f"Retomar plano #{numero} · horários anteriores e propostos"]
        for bloco in blocos:
            tid = bloco.etapa.tarefa
            saida.append(f"#{tid} · {antigas[tid]:%d/%m %H:%M} → {bloco.inicio:%d/%m %H:%M} · {bloco.etapa.texto}")
        if ajustes:
            saida.append("Desviei de horários já ocupados.")
        saida.append(f"{len(linhas) - len(blocos)} etapas mantidas por conclusão ou adiamento individual.")
        saida.append("As etapas abertas serão remarcadas e avisadas novamente. Use /plano confirmar em 60 s ou /cancelar.")
        self.pendente = Previa(quando, agora, dados, monotonic()+60, retomar=numero)
        return "\n".join(saida)

    def executar(self, texto):
        self.confirmado = None
        anterior, self.pendente = self.pendente, None
        arg = texto.partition(" ")[2].strip()
        if not arg or arg.casefold() == "ajuda":
            return AJUDA
        if arg.casefold() == "cancelar":
            return "Prévia cancelada."
        agora = self.agora()
        if arg.casefold().startswith("confirmar") and texto.strip().casefold() != "/plano confirmar":
            return "Prévia descartada. Só /plano confirmar autoriza o plano."
        if texto.strip().casefold() == "/plano confirmar":
            if not anterior or monotonic() >= anterior.vence:
                return "Não há prévia válida. Peça um novo plano."
            return self._confirmar(anterior, agora)
        with repo.conectar(self.arquivo) as db:
            if arg.casefold() == "agora":
                return repo.agora_ou_proximo(db, agora)
            if arg.casefold() == "listar":
                return repo.resumo(db)
            retomar = re.fullmatch(r"retomar #?(\d{1,12})(?: (.+))?", arg, re.I)
            if retomar:
                numero, quando = int(retomar[1]), retomar[2] or ""
                return self._propor_retomada(numero, quando, agora, repo.retomada(db, numero, quando, agora))
            consulta = re.fullmatch(r"(ver|desfazer) #?([0-9]{1,12})", arg, re.I)
            if consulta:
                numero = int(consulta[2])
                if consulta[1].casefold() == "ver":
                    return repo.resumo(db, numero)
                linhas = tuple(repo.reversiveis(db, numero, agora))
                if not linhas:
                    return "Não encontrei etapas futuras intactas para desfazer."
                self.pendente = Previa(arg, agora, linhas, monotonic()+60, numero)
                saida = [f"Desfazer etapas futuras do plano #{numero}"]
                for linha in linhas:
                    acao = "Retirar horário" if linha[6] else "Excluir tarefa criada pelo plano"
                    saida.append(f"{acao} · #{linha[0]} {linha[1]}")
                return "\n".join(saida) + "\nUse /plano confirmar em 60 s ou /cancelar."
            dados = repo.calcular(db, arg, agora)
            self.pendente = Previa(arg, agora, dados, monotonic()+60)
            return exibir(dados)

    def _confirmar(self, previa, agora):
        with repo.conectar(self.arquivo, True) as db:
            if previa.retomar is not None:
                numero = previa.retomar
                dados = repo.retomada(db, numero, previa.entrada, previa.referencia)
                if dados[0][0].inicio <= agora:
                    return "O horário já passou. Peça uma nova retomada."
                if dados != previa.dados:
                    return "A agenda mudou. Confira novamente.\n" + self._propor_retomada(
                        numero, previa.entrada, previa.referencia, dados)
                repo.mover(db, numero, dados[0])
                self.confirmado = numero
                return "Etapas remarcadas e conferidas.\n" + repo.resumo(db, numero)
            if previa.desfazer is not None:
                linhas = tuple(repo.reversiveis(db, previa.desfazer, agora))
                if linhas != previa.dados:
                    return "O plano mudou. Reveja a prévia antes de desfazer."
                repo.desfazer(db, linhas)
                return f"Desfiz {len(linhas)} etapas futuras do plano #{previa.desfazer}."
            dados = repo.calcular(db, previa.entrada, previa.referencia)
            meta, blocos, _, _ = dados
            if blocos[0].inicio <= agora:
                return "O início já passou. Solicite outro horário."
            if dados != previa.dados:
                self.pendente = Previa(previa.entrada, previa.referencia, dados, monotonic()+60)
                return "A agenda mudou. Nada foi salvo. Confira a nova proposta.\n" + exibir(dados)
            numero = repo.aplicar(db, meta, blocos, agora)
            self.confirmado = numero
            return "Horários conferidos e salvos.\n" + repo.resumo(db, numero)
