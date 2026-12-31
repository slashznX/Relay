"""Agent transports and imports with scripted messages only."""
import io
import json
import sqlite3
import tempfile
import sys
import subprocess
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from assistente.estudio import agentes as a, historicos as h


class Protocolos(unittest.TestCase):
    def session(self, lines):
        stream = io.StringIO("".join(json.dumps(x)+"\n" for x in lines))
        self.writes = io.StringIO()
        self.events = []
        self.enterContext(patch.object(a, "emit", side_effect=lambda **x: self.events.append(x)))
        return a.Session(SimpleNamespace(stdout=stream, stdin=self.writes), "mock", ".")

    def sent(self):
        return [json.loads(x) for x in self.writes.getvalue().splitlines()]

    def test_codex(self):
        s = self.session([
            {"id": 1, "result": {}}, {"id": 2, "result": {"thread": {"id": "t"}}}, {"id": 3, "result": {}},
            {"method": "item/started", "params": {"item": {"id": "x", "type": "commandExecution", "command": "teste"}}},
            {"method": "item/commandExecution/requestApproval", "id": 7, "params": {"itemId": "x"}},
            {"method": "item/fileChange/requestApproval", "id": 8, "params": {"itemId": "f"}},
            {"method": "item/agentMessage/delta", "params": {"delta": "Olá"}},
            {"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": "Olá"}}},
            {"method": "thread/tokenUsage/updated", "params": {"threadId":"t", "tokenUsage":{"last":{
                "inputTokens": 31, "outputTokens": 6, "cachedInputTokens": 12}}}},
            {"method": "thread/tokenUsage/updated", "params": {"threadId":"outra", "tokenUsage":{"last":{"inputTokens": 99}}}},
            {"method": "turn/completed", "params": {"turn": {"status": "completed"}}},
        ])
        with patch.object(a, "approval", side_effect=[False, True]) as ask:
            s.codex("pedido", "modelo")
        self.assertEqual(s.usage["prompt_tokens"], 31)
        self.assertEqual(s.usage["completion_tokens"], 6)
        self.assertEqual(s.usage["cache_tokens"], 12)
        self.assertEqual(s.output, ["Olá"])
        sent = self.sent()
        self.assertEqual(sent[2]["params"]["model"], "modelo")
        self.assertEqual(sent[2]["params"]["approvalPolicy"], "untrusted")
        self.assertEqual(sent[-2]["result"]["decision"], "decline")
        self.assertEqual(sent[-1]["result"]["decision"], "accept")
        self.assertIn("teste", str(ask.call_args_list[0]))

    def test_claude(self):
        s = self.session([
            {"type": "control_request", "request_id": "r", "request": {
                "subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "teste"}}},
            {"type": "stream_event", "event": {"delta": {"type": "text_delta", "text": "um"}}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "um"}]}},
            {"type": "result", "subtype": "success", "result": "um"},
        ])
        with patch.object(a, "approval", return_value=False):
            s.claude("pedido")
        self.assertEqual(self.sent()[-1]["response"]["response"]["behavior"], "deny")
        self.assertEqual(s.output, ["um"])

    def test_acp(self):
        s = self.session([
            {"id": 1, "result": {}}, {"id": 2, "result": {"sessionId": "s", "configOptions": [{"category": "model", "id": "modelo"}]}},
            {"id": 3, "result": {}},
            {"method": "session/request_permission", "id": 8, "params": {"toolCall": {"title": "teste"},
                "options": [{"kind": "allow_always", "optionId": "all"}, {"kind": "allow_once", "optionId": "one"}]}},
            {"method": "session/update", "params": {"update": {
                "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "ok"}}}},
            {"id": 4, "result": {"stopReason": "end_turn"}},
        ])
        with patch.object(a, "approval", return_value=True):
            s.acp("pedido", "abc")
        self.assertEqual(self.sent()[2]["params"]["value"], "abc")
        self.assertEqual(self.sent()[-1]["result"]["outcome"]["optionId"], "one")
        self.assertEqual(s.output, ["ok"])

    def test_cli_falha_sem_texto(self):
        s = self.session([])
        with self.assertRaisesRegex(RuntimeError, "login"):
            s.claude("pedido")

    def test_cli_com_pipes_reais(self):
        original = subprocess.Popen
        commands = []
        def child(args, **kwargs):
            commands.append(args)
            return original([sys.executable, "-B", "-c", FAKE_CLI, args[0]], **kwargs)
        with patch.object(a.subprocess, "Popen", side_effect=child), patch.object(a, "emit"), patch.object(a, "_gravar_token"):
            for agent in ("Codex", "Claude Code", "Antigravity", "OpenCode"):
                response = a.run(agent, agent, Path.cwd(), "olá", "teste", agent)
                self.assertEqual(response, "abc")
        self.assertIn("app-server", commands[0])
        self.assertIn("--include-partial-messages", commands[1])
        self.assertEqual(commands[2][1:], ["acp"])
        self.assertEqual(commands[3][1:], ["acp"])

    def test_comando_negado_por_padrao(self):
        with patch.object(a, "emit"), patch.object(a.sys, "stdin", io.StringIO("")):
            self.assertFalse(a.approval("teste", "Bash", {"cmd": "x"}))


class Times(unittest.TestCase):
    def setUp(self):
        self.cwd = Path.cwd()
        self.dirs = [self.cwd, self.cwd.parent]
        self.available = {"Codex": "codex", "Claude Code": "claude"}
        self.cfg = dict(team=True, lead=dict(agent="Codex", model="a"),
                        planner=dict(agent="Claude Code", model="b"),
                        reviewer=dict(agent="Codex", model="c"), parallel=None)
        self.req = dict(cwd=str(self.cwd), config=self.cfg, prompt="objetivo")

    def test_sequencia_e_revisao(self):
        with patch.object(a, "run", side_effect=["plano1", "código2", "resumo3"]) as run:
            a.executar(self.req, self.available, self.dirs)
        self.assertIn("plano1", run.call_args_list[1].args[3])
        self.assertIn("código2", run.call_args_list[2].args[3])

    def test_paralelo_isolado(self):
        self.cfg["parallel"] = str(self.dirs[1])
        gate = threading.Barrier(2, timeout=3)
        def answer(agent, exe, cwd, prompt, model, label, config_dir=""):
            if model in ("a", "b"):
                self.assertEqual(cwd, self.dirs[model == "b"])
                gate.wait()
            else:
                self.assertIn("resultadoA", prompt)
                self.assertIn("resultadoB", prompt)
            return "resultado"+model.upper()
        with patch.object(a, "run", side_effect=answer) as run:
            a.executar(self.req, self.available, self.dirs)
        self.assertEqual(run.call_count, 3)

    def test_criar_worktree_isolada(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "repo"
            root.mkdir()
            def git(*args):
                subprocess.run(["git.exe", *args], cwd=root, creationflags=a.HIDDEN, capture_output=True, check=True)
            git("init", "-b", "teste")
            git("config", "core.hooksPath", "disabled-hooks")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-m", "base")
            (root/"pendente").write_text("pendente")
            tree = Path(a.criar_worktree(root, root))
            self.assertIn(tree, a.worktrees(root))
            self.assertFalse((tree/"pendente").exists())
            git("worktree", "remove", str(tree))

    def test_sem_cli_ou_worktree_duplicada(self):
        with patch.object(a, "run") as run:
            with self.assertRaisesRegex(ValueError, "indisponível"):
                a.executar(self.req, {}, self.dirs)
            self.cfg["parallel"] = str(self.cwd)
            with self.assertRaisesRegex(ValueError, "worktrees"):
                a.executar(self.req, self.available, self.dirs)
            run.assert_not_called()


class Historicos(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def check(self):
        key, *_ = next(h.catalogo(self.home))
        chat = h.importar(self.home, key)
        self.assertEqual(len(chat["turns"]), 1)
        self.assertFalse(chat["persistent"])
        self.assertEqual(chat["turns"][0]["question"], "pergunta")
        self.assertEqual(chat["turns"][0]["answer"], "resposta")
        self.assertNotIn("privado", str(chat))

    def log(self, name, lines):
        path = self.home / name
        path.parent.mkdir(parents=True)
        path.write_text("\n".join(map(json.dumps, lines)), encoding="utf8")
        self.check()

    def test_claude(self):
        self.log(".claude/projects/repo/id.jsonl", [
            {"type": "user", "message": {"role": "user", "content": "pergunta"}},
            {"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "thinking", "text": "privado"}, {"type": "text", "text": "resposta"}]}},
            {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "text": "privado"}]}},
        ])

    def test_codex(self):
        self.log(".codex/sessions/2026/12/id.jsonl", [
            {"type": "event_msg", "payload": {"type": "item_completed", "item": {
                "type": kind, "content": [{"type": "Text", "text": msg}]}}}
            for kind, msg in [("UserMessage", "pergunta"), ("Reasoning", "privado"), ("AgentMessage", "resposta")]])

    def test_codex_legacy(self):
        self.log(".codex/sessions/legacy.jsonl", [
            {"type": "response_item", "payload": {"type": "message", "role": role,
                 "content": [{"type": "input_text", "text": text}]}}
            for role, text in (("developer", "privado"), ("user", "pergunta"), ("assistant", "resposta"))])

    def test_codex_sem_duplicatas(self):
        self.log(".codex/sessions/both.jsonl", [
            {"type": "response_item", "payload": {"type": "message", "role": "user",
                "content": [{"type": "input_text", "text": "privado"}]}},
            {"type": "event_msg", "payload": {"type": "user_message", "message": "pergunta"}},
            {"type": "event_msg", "payload": {"type": "agent_message", "message": "resposta"}}])

    def test_opencode(self):
        path = self.home / ".local/share/opencode/opencode.db"
        path.parent.mkdir(parents=True)
        db = sqlite3.connect(path)
        db.executescript("""
        create table session_v2 (id,title,time_updated);
        insert into session_v2 values('s','teste',0);
        create table session_message (session_id,id,type,seq,data);
        insert into session_message values('s','u','user',1,'{"text":"pergunta"}'),('s','a','assistant',2,'{}');
        create table session_part (session_id,message_id,type,ordinal,data);
        insert into session_part values('s','a','reasoning',1,'{"text":"privado"}'),
        ('s','a','text',2,'{"type":"text","text":"resposta"}');
        """)
        db.close()
        self.check()

    def test_markdown_como_referencia(self):
        root = self.home / "repo"
        root.mkdir()
        (root / "CLAUDE.md").write_text("referência", encoding="utf8")
        (root / "settings.json").write_text("privado")
        entries = list(h.catalogo(self.home, root))
        self.assertEqual(len(entries), 1)
        chat = h.importar(self.home, entries[0][0], root)
        self.assertEqual(chat["turns"][0]["answer"], "referência")
        self.assertNotIn("agents", chat)

    def test_arquivo_arbitrario_rejeitado(self):
        with self.assertRaises(ValueError):
            h.importar(self.home, "../arquivo")

FAKE_CLI = r"""
import json, sys
def send(**event):
    print(json.dumps(event),flush=True)
for line in sys.stdin:
    x=json.loads(line)
    if sys.argv[1]=="Claude Code":
        send(type="assistant", message={"content":[{"type":"text","text":"abc"}]})
        send(type="result", subtype="success")
        break
    if "id" not in x:
        continue
    method=x["method"]
    if method=="thread/start":
        send(id=x["id"],result={"thread":{"id":"t"}})
    elif method=="turn/start":
        send(id=x["id"],result={})
        send(method="item/agentMessage/delta",params={"delta":"abc"})
        send(method="turn/completed",params={"turn":{"status":"completed"}})
        break
    elif method=="session/new":
        send(id=x["id"],result={"sessionId":"s"})
    elif method=="session/prompt":
        send(method="session/update",params={"update":{"sessionUpdate":"agent_message_chunk","content":{"text":"abc"}}})
        send(id=x["id"],result={"stopReason":"end_turn"})
        break
    else:
        send(id=x["id"],result={})
"""
