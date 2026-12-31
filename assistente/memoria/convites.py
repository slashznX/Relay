"""Convites opcionais com contagens e datas locais, sem copiar conversas."""
from datetime import date, timedelta
from ..planejamento.repositorio import conectar


class Convites:
    def __init__(self, arquivo):
        self.arquivo = arquivo
        self.ativo = False
        self.pendente = ""

    def sugerir(self):
        if not self.ativo or self.pendente:
            return
        hoje = date.today().isoformat()
        with conectar(self.arquivo, True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS convites (
                tipo TEXT PRIMARY KEY, dia TEXT, aceitos INTEGER DEFAULT 0, recusados INTEGER DEFAULT 0)""")
            anterior = db.execute("""SELECT 1 FROM tarefas t JOIN blocos b ON b.tarefa=t.id
                WHERE t.feita=0 AND t.horario<? LIMIT 1""", (hoje,)).fetchone()
            opcoes = [("resumo", "Quer um resumo das tarefas e rotinas do dia?")]
            if anterior:
                opcoes.insert(0, ("planos", "Há etapas de dias anteriores em aberto. Quer ver onde paramos?"))
            for tipo, pergunta in opcoes:
                linha = db.execute("SELECT dia,recusados,aceitos FROM convites WHERE tipo=?", (tipo,)).fetchone()
                if linha and (linha[0] == hoje or (linha[1] > linha[2] and
                        date.fromisoformat(linha[0])+timedelta(days=7) > date.today())):
                    continue
                db.execute("""INSERT INTO convites(tipo,dia) VALUES(?,?)
                    ON CONFLICT(tipo) DO UPDATE SET dia=excluded.dia""", (tipo, hoje))
                self.pendente = tipo
                return pergunta + " (sim, não ou pular)"

    def responder(self, texto):
        tipo, self.pendente = self.pendente, ""
        if texto in ("/iniciativa ligar", "/iniciativa desligar"):
            self.ativo = texto.endswith(" ligar")
            return "Convites de agenda ligados nesta sessão." if self.ativo else "Convites de agenda desligados."
        if not tipo or texto not in ("sim", "não", "nao", "pular"):
            return
        if texto == "pular":
            return "Vou pular por hoje."
        aceita = texto == "sim"
        with conectar(self.arquivo, True) as db:
            db.execute("UPDATE convites SET aceitos=aceitos+?, recusados=recusados+? WHERE tipo=?",
                       (int(aceita), int(not aceita), tipo))
        if aceita:
            return "/plano agora" if tipo == "planos" else "resuma meu dia"
        return "Vou reduzir esses convites."
