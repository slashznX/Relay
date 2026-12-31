"""Hábitos diários locais com marcação manual."""
import re
import sqlite3
import time
from contextlib import closing
from datetime import date
from pathlib import Path

from .progresso import progresso


AJUDA = """Rotinas diárias · marcação manual
/rotina criar Ler um capítulo
/rotina hoje
/rotina marcar 1   ·   /rotina desmarcar 1
/rotina progresso 1
/rotina apagar 1   ·   /rotina confirmar   ·   /rotina cancelar"""


class Rotinas:
    def __init__(self, pasta: Path, relogio=date.today):
        self.arquivo = Path(pasta) / "rotinas.sqlite3"
        self.relogio = relogio
        self.pendente = None
        with closing(sqlite3.connect(self.arquivo)) as banco:
            banco.executescript("""
                CREATE TABLE IF NOT EXISTS habitos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL, chave TEXT NOT NULL UNIQUE, inicio TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS marcacoes (
                    habito INTEGER REFERENCES habitos(id) ON DELETE CASCADE,
                    dia TEXT NOT NULL, PRIMARY KEY (habito, dia)
                );
            """)

    def cancelar(self):
        self.pendente = None

    def executar(self, texto: str) -> str:
        anterior, self.pendente = self.pendente, None
        partes = texto.strip().split(maxsplit=2)
        if len(partes) < 2 or partes[0].casefold() != "/rotina":
            return AJUDA
        acao = partes[1].casefold()
        resto = partes[2] if len(partes) == 3 else ""
        hoje = self.relogio()
        with closing(sqlite3.connect(self.arquivo)) as banco, banco:
            banco.execute("PRAGMA foreign_keys = ON")
            if texto.strip().casefold() == "/rotina confirmar":
                if anterior is None or time.monotonic() >= anterior[1]:
                    return "Nenhuma exclusão de rotina válida. Se necessário, solicite novamente."
                exclusao = banco.execute("DELETE FROM habitos WHERE id=?", (anterior[0],))
                return "Rotina e histórico apagados." if exclusao.rowcount else "Rotina não encontrada."
            if acao == "cancelar":
                return "Exclusão cancelada."
            if acao == "criar":
                nome = " ".join(resto.split())
                if not nome or len(nome) > 120 or not nome.isprintable():
                    return "Use /rotina criar seguido de um nome com até 120 caracteres."
                try:
                    item = banco.execute("INSERT INTO habitos(nome,chave,inicio) VALUES(?,?,?)",
                                         (nome, nome.casefold(), hoje.isoformat()))
                except sqlite3.IntegrityError:
                    return "Essa rotina já existe. Consulte /rotina hoje."
                return f"Rotina criada · #{item.lastrowid} · {nome}"
            if acao == "hoje" and not resto:
                itens = banco.execute("""SELECT h.id, h.nome, m.dia FROM habitos h
                    LEFT JOIN marcacoes m ON m.habito=h.id AND m.dia=? ORDER BY h.id""",
                    (hoje.isoformat(),))
                return "\n".join(f"#{i} · {nome} · {'feito' if dia else 'em aberto'}"
                                 for i, nome, dia in itens) or "Crie um hábito com /rotina criar NOME."
            if acao not in ("marcar", "desmarcar", "progresso", "apagar") or not re.fullmatch(
                    r"#?[0-9]{1,12}", resto):
                return AJUDA
            numero = int(resto.lstrip("#"))
            registro = banco.execute("SELECT nome,inicio FROM habitos WHERE id=?", (numero,)).fetchone()
            if not registro:
                return "Rotina não encontrada. Consulte /rotina hoje."
            nome, inicio = registro
            if acao == "apagar":
                self.pendente = numero, time.monotonic() + 60
                return (f"Apagar #{numero} · {nome} e todo o histórico? "
                        "Digite /rotina confirmar em até 60 segundos. Outra mensagem cancela.")
            if acao == "progresso":
                linhas = banco.execute("SELECT dia FROM marcacoes WHERE habito=?", (numero,))
                return progresso(nome, date.fromisoformat(inicio),
                                 {date.fromisoformat(d) for d, in linhas}, hoje)
            params = numero, hoje.isoformat()
            if acao == "desmarcar":
                banco.execute("DELETE FROM marcacoes WHERE habito=? AND dia=?", params)
                return f"{nome} · em aberto hoje."
            if hoje < date.fromisoformat(inicio):
                return "A data local é anterior à criação da rotina. Confira o relógio."
            marca = banco.execute("INSERT OR IGNORE INTO marcacoes(habito,dia) VALUES(?,?)", params)
            return f"{nome} · feito hoje." if marca.rowcount else f"{nome} · já marcado hoje."
