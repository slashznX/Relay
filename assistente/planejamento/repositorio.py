"""Planos e tarefas usam a mesma transação no SQLite da agenda."""
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
import sqlite3

from .motor import Etapa, Objetivo, distribuir, horario, objetivo


@contextmanager
def conectar(arquivo, escrita=False):
    with closing(sqlite3.connect(arquivo, timeout=2)) as db, db:
        db.execute("BEGIN IMMEDIATE" if escrita else "BEGIN")
        yield db


def iniciar(arquivo):
    with conectar(arquivo, True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS planos (
            id INTEGER PRIMARY KEY AUTOINCREMENT, modo TEXT NOT NULL, criado TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS blocos (
            tarefa INTEGER PRIMARY KEY, plano INTEGER NOT NULL, inicio TEXT NOT NULL,
            minutos INTEGER NOT NULL, reaproveitado INTEGER NOT NULL)""")
        db.execute("""CREATE TRIGGER IF NOT EXISTS remover_vinculo AFTER DELETE ON tarefas
            BEGIN
                DELETE FROM blocos WHERE tarefa=OLD.id;
                DELETE FROM planos WHERE NOT EXISTS (SELECT 1 FROM blocos WHERE plano=planos.id);
            END""")


def calcular(db, entrada, agora):
    pendencias = db.execute("""SELECT id,texto FROM tarefas
        WHERE feita=0 AND horario IS NULL ORDER BY id LIMIT 13""").fetchall()
    meta = objetivo(entrada, agora, pendencias)
    if meta.modo == "estudo":
        existente = db.execute("""SELECT b.plano FROM blocos b JOIN tarefas t ON b.tarefa=t.id
            WHERE t.texto=? COLLATE NOCASE AND t.horario=? AND t.feita=0""",
            (meta.etapas[0].texto, meta.inicio.isoformat())).fetchone()
        if existente:
            raise ValueError(f"Já existe o plano #{existente[0]} nesse horário. Use /plano ver {existente[0]}.")
    blocos, desvios = distribuir(meta, ocupacoes(db, meta.inicio))
    return meta, blocos, desvios, len(pendencias) > len(blocos) and meta.flexivel


def ocupacoes(db, data, ignorar=()):
    inicio = data.replace(hour=0, minute=0, second=0, microsecond=0)
    ocupados = []
    for numero, momento, duracao in db.execute("""SELECT t.id,t.horario,COALESCE(b.minutos,15)
            FROM tarefas t LEFT JOIN blocos b ON b.tarefa=t.id
            WHERE t.feita=0 AND t.horario>=? AND t.horario<?""",
            ((inicio - timedelta(hours=4)).isoformat(), (inicio + timedelta(days=1)).isoformat())):
        if numero in ignorar:
            continue
        quando = datetime.fromisoformat(momento)
        ocupados.append((quando, quando + timedelta(minutes=duracao)))
    return ocupados


def retomada(db, numero, quando, referencia):
    plano = db.execute("SELECT modo FROM planos WHERE id=?", (numero,)).fetchone()
    if not plano:
        raise ValueError("Plano não encontrado. Consulte /plano listar.")
    linhas = detalhes(db, numero)
    abertas = [r for r in linhas if not r[3] and r[2] == r[4]]
    if not abertas:
        raise ValueError("Não há etapas para mover. Mantive as concluídas e as adiadas individualmente.")
    etapas = tuple(Etapa(r[1], r[5], r[0]) for r in abertas)
    meta = Objetivo(plano[0], f"Retomar plano #{numero}", horario(quando, referencia),
                    etapas, plano[0] == "dia")
    ignorar = {e.tarefa for e in etapas}
    blocos, ajustes = distribuir(meta, ocupacoes(db, meta.inicio, ignorar))
    if len(blocos) != len(etapas):
        raise ValueError("Nem todas as etapas cabem nesse dia. Escolha um horário mais cedo.")
    return blocos, ajustes, tuple(linhas)


def mover(db, numero, blocos):
    for bloco in blocos:
        horario_novo = bloco.inicio.isoformat()
        tid = bloco.etapa.tarefa
        db.execute("UPDATE tarefas SET horario=?, avisada=0 WHERE id=? AND feita=0", (horario_novo, tid))
        db.execute("UPDATE blocos SET inicio=? WHERE plano=? AND tarefa=?", (horario_novo, numero, tid))
    conferidos = {r[0]: (r[2], r[4], r[7]) for r in detalhes(db, numero)}
    for bloco in blocos:
        hora = bloco.inicio.isoformat()
        if conferidos.get(bloco.etapa.tarefa) != (hora, hora, 0):
            raise ValueError("Falha na conferência. Os horários anteriores foram preservados.")


def aplicar(db, meta, blocos, agora):
    numero = db.execute("INSERT INTO planos(modo,criado) VALUES(?,?)",
                        (meta.modo, agora.isoformat())).lastrowid
    for bloco in blocos:
        e = bloco.etapa
        inicio = bloco.inicio.isoformat()
        if e.tarefa is None:
            tid = db.execute("INSERT INTO tarefas(texto,horario) VALUES(?,?)", (e.texto, inicio)).lastrowid
        else:
            tid = e.tarefa
            alteradas = db.execute("""UPDATE tarefas SET horario=?, avisada=0
                WHERE id=? AND feita=0 AND horario IS NULL AND texto=?""", (inicio, tid, e.texto))
            if alteradas.rowcount != 1:
                raise ValueError("Uma tarefa mudou. Refaça a prévia.")
        db.execute("INSERT INTO blocos VALUES(?,?,?,?,?)",
                   (tid, numero, inicio, e.minutos, int(e.tarefa is not None)))
        linha = db.execute("SELECT texto, horario FROM tarefas WHERE id=?", (tid,)).fetchone()
        if linha != (e.texto, inicio):
            raise ValueError("Não foi possível conferir os horários. O plano não foi salvo.")
    return numero


def detalhes(db, numero):
    return db.execute("""SELECT t.id,t.texto,t.horario,t.feita,b.inicio,b.minutos,b.reaproveitado,t.avisada
        FROM blocos b JOIN tarefas t ON t.id=b.tarefa WHERE b.plano=? ORDER BY b.inicio""",
                      (numero,)).fetchall()


def reversiveis(db, numero, agora):
    # Uma etapa realizada, movida ou já iniciada fica intacta.
    return [r for r in detalhes(db, numero)
            if not r[3] and r[2] == r[4] and not r[7] and r[2] > agora.isoformat()]


def desfazer(db, linhas):
    for tid, _, _, _, _, _, antiga, _ in linhas:
        if antiga:
            db.execute("UPDATE tarefas SET horario=NULL, avisada=0 WHERE id=?", (tid,))
            db.execute("DELETE FROM blocos WHERE tarefa=?", (tid,))
        else:
            db.execute("DELETE FROM tarefas WHERE id=?", (tid,))
    db.execute("DELETE FROM planos WHERE NOT EXISTS (SELECT 1 FROM blocos WHERE plano=planos.id)")


def resumo(db, numero=None):
    if numero is None:
        planos = db.execute("""SELECT p.id,p.modo,MIN(b.inicio),SUM(t.feita),COUNT(*)
            FROM planos p JOIN blocos b ON b.plano=p.id JOIN tarefas t ON t.id=b.tarefa
            GROUP BY p.id ORDER BY p.id DESC LIMIT 30""").fetchall()
        return "\n".join(f"#{n} · {modo} · {datetime.fromisoformat(i):%d/%m/%Y %H:%M} · {feitas}/{total} concluídas"
                         for n, modo, i, feitas, total in planos) or "Nenhum plano salvo."
    linhas = detalhes(db, numero)
    if not linhas:
        return "Plano não encontrado."
    saida = [f"Plano #{numero} · {sum(l[3] for l in linhas)}/{len(linhas)} concluídas"]
    for tid, texto, horario, feita, original, minutos, _, _ in linhas:
        marca = "feita" if feita else "reagendada" if horario != original else "pendente"
        saida.append(f"#{tid} · {datetime.fromisoformat(horario):%d/%m %H:%M} · {minutos} min · {texto} · {marca}")
    return "\n".join(saida)


def agora_ou_proximo(db, instante):
    """Usa os horários atuais, inclusive quando um bloco foi adiado manualmente."""
    ativos, atrasados, proximos = [], [], []
    linhas = db.execute("""SELECT b.plano,t.id,t.texto,t.horario,b.minutos
        FROM blocos b JOIN tarefas t ON t.id=b.tarefa
        WHERE t.feita=0 ORDER BY t.horario,t.id""")
    for plano, tid, texto, horario, minutos in linhas:
        inicio = datetime.fromisoformat(horario)
        fim = inicio + timedelta(minutes=minutos)
        legenda = f"Plano #{plano} · {inicio:%d/%m %H:%M} – {fim:%H:%M} · {texto} (tarefa #{tid})"
        if inicio <= instante < fim:
            ativos.append(legenda)
        elif instante >= fim:
            atrasados.append(legenda)
        else:
            proximos.append(legenda)
            break
    saida = []
    if ativos:
        saida.append("Em andamento\n" + "\n".join(ativos))
    if proximos:
        saida.append("A seguir\n" + proximos[0])
    if atrasados:
        saida.append(f"Sem conclusão registrada · {len(atrasados)}\nÚltima · {atrasados[-1]}")
    if not saida:
        return "Nenhuma etapa em aberto. Use /plano listar ou crie outro plano."
    saida.append("Use /agenda concluir ID quando terminar a tarefa.")
    return "\n\n".join(saida)
