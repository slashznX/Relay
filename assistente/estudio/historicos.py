"""Importação local e somente leitura. O catálogo não lê o texto das mensagens."""
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path


def banco(home):
    path = home / ".local/share/opencode/opencode.db"
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)


def documentos(home, root):
    # Import only Markdown selected by the owner. Never execute a skill or copy settings.
    for base in (root, home / ".claude", home / ".codex", home / ".agents"):
        for path in [base / "AGENTS.md", base / "CLAUDE.md", *(base / "skills").glob("*/SKILL.md")]:
            if path.is_file() and path.resolve().is_relative_to(base.resolve()):
                key = "doc:" + hashlib.sha256(str(path).encode()).hexdigest()
                title = str(path.relative_to(base.parent))
                yield key, "Documento", title, int(path.stat().st_mtime), path


def catalogo(home, root=None):
    if root is not None:
        yield from documentos(home, root)
    for app, sub, pattern in (("Claude Code", ".claude/projects", "*/*.jsonl"),
                              ("Codex", ".codex/sessions", "**/*.jsonl")):
        base = home / sub
        for path in base.glob(pattern):
            try:
                if not path.is_file() or not path.resolve().is_relative_to(base.resolve()):
                    continue
                info = path.stat()
                # The identifier travels back to the UI, never an arbitrary path to read.
                key = hashlib.sha256(str(path).encode()).hexdigest()
                title = (path.parent.name if app == "Claude Code" else "Codex") + " · " + path.stem
                yield key, app, title, int(info.st_mtime), path
            except OSError:
                continue
    if not (home / ".local/share/opencode/opencode.db").is_file():
        return
    with closing(banco(home)) as db:
        table = "session_v2" if db.execute(
            "select 1 from sqlite_master where type='table' and name='session_v2'").fetchone() else "session"
        for sid, title, updated in db.execute(f"select id,title,time_updated from {table}"):
            yield "opencode:" + sid, "OpenCode", title or sid, int(updated or 0)//1000, (table, sid)


def texto(content):
    if isinstance(content, str):
        return content
    return "\n".join(x["text"] for x in (content or []) if isinstance(x, dict)
                     and x.get("type") in ("text", "Text", "input_text", "output_text")
                     and isinstance(x.get("text"), str))


def mensagens(app, source, home):
    if app == "OpenCode":
        table, sid = source
        with closing(banco(home)) as db:
            if table == "session_v2":
                for mid, role, data in db.execute(
                        "select id,type,data from session_message where session_id=? "
                        "and type in ('user','assistant') order by seq", (sid,)):
                    if role == "user":
                        yield role, json.loads(data).get("text", "")
                    else:
                        parts = db.execute("select data from session_part where session_id=? and "
                                           "message_id=? and type='text' order by ordinal", (sid, mid))
                        yield role, texto([json.loads(p) for p, in parts]) or texto(json.loads(data).get("content"))
            else:
                for mid, data in db.execute("select id,data from message where session_id=? order by time_created,id", (sid,)):
                    parts = db.execute("select data from part where message_id=? order by time_created,id", (mid,))
                    yield json.loads(data).get("role"), texto([json.loads(p) for p, in parts])
        return

    # Pick a single representation per Codex rollout. Newer logs include
    # both raw provider messages and completed UI items, sometimes all three.
    mode = "response_item"
    if app == "Codex":
        with source.open(encoding="utf-8-sig") as log:
            for line in log:
                if not line.strip():
                    continue
                event = json.loads(line)
                if event.get("type") != "event_msg":
                    continue
                p = event.get("payload") or {}
                if p.get("type") == "item_completed" and (p.get("item") or {}).get("type") == "UserMessage":
                    mode = "item_completed"
                    break
                if p.get("type") == "user_message":
                    mode = "event_msg"
    with source.open(encoding="utf-8-sig") as log:
        for line in log:
            if not line.strip():
                continue
            x = json.loads(line)
            if app == "Claude Code":
                if x.get("type") not in ("assistant", "user") or x.get("isMeta") or x.get("isSidechain"):
                    continue
                msg = x.get("message", {})
                yield msg.get("role"), texto(msg.get("content"))
            elif mode == "response_item" and x.get("type") == "response_item":
                msg = x.get("payload") or {}
                if msg.get("type") == "message" and msg.get("role") in ("user", "assistant"):
                    body = texto(msg.get("content"))
                    if not body.startswith(("<environment_context>", "<permissions instructions>", "# AGENTS.md instructions")):
                        yield msg["role"], body
            elif x.get("type") == "event_msg":
                msg = x.get("payload", {})
                if mode == "item_completed" and msg.get("type") == "item_completed":
                    item = msg.get("item", {})
                    role = {"UserMessage": "user", "AgentMessage": "assistant"}.get(item.get("type"))
                    if role:
                        yield role, texto(item.get("content"))
                    continue
                if mode != "event_msg":
                    continue
                role = {"user_message": "user", "agent_message": "assistant"}.get(msg.get("type"))
                if role:
                    yield role, msg.get("message", "")


def importar(home, key, root=None):
    for ident, app, title, _, source in catalogo(home, root):
        if key != ident:
            continue
        if app == "Documento":
            if source.stat().st_size > 128*1024:
                raise ValueError("Documento acima de 128 KiB.")
            return dict(title=title, turns=[dict(question="Referência local · "+title,
                        answer=source.read_text(encoding="utf-8-sig"), automatic=False, model="Documento")],
                        persistent=False, effort=0, imported=key)
        turns = []
        size = 0
        for role, body in mensagens(app, source, home):
            if not isinstance(body, str) or not body.strip() or role not in ("user", "assistant"):
                continue
            size += len(body.encode())
            if size > 8 * 1024**2:
                raise ValueError("Sessão acima de 8 MiB de texto. Exporte uma parte menor.")
            if role == "user":
                turns.append(dict(question=body, answer="", automatic=False, model=app))
            elif turns:
                last = turns[-1]
                last["answer"] += ("\n\n" if last["answer"] else "") + body
        if not turns:
            raise ValueError("Esta sessão não contém mensagens de texto compatíveis.")
        return dict(title=app+" · "+turns[0]["question"][:56].replace("\n", " "),
                    turns=turns, persistent=False, effort=0, imported=key)
    raise ValueError("Sessão não encontrada. Atualize a lista.")
