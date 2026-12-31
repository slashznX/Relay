"""Bridge NDJSON do Estúdio. Cada execução representa um pedido explícito."""
import json
import os
import re
import subprocess
import sys
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

if __package__:
    from .historicos import catalogo, importar
    from .tokens import append_record as _append_token_record
    from .uso import (carregar_contas, atualizar_contas_com_uso, salvar_contas,
                     adicionar_conta, remover_conta, definir_manual, definir_ativa,
                     selecionar_conta, op_accounts, op_account_add, op_account_remove,
                     op_account_rename, op_account_set_config, op_account_set_manual,
                     op_account_set_active, op_select_available, op_refresh)
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from historicos import catalogo, importar
    from tokens import append_record as _append_token_record
    from uso import (carregar_contas, atualizar_contas_com_uso, salvar_contas,
                     adicionar_conta, remover_conta, definir_manual, definir_ativa,
                     selecionar_conta, op_accounts, op_account_add, op_account_remove,
                     op_account_rename, op_account_set_config, op_account_set_manual,
                     op_account_set_active, op_select_available, op_refresh)

ROOT = Path(__file__).resolve().parents[2]
HIDDEN = 0x08000000
OUTPUT = threading.Lock()
PERMISSION = threading.Lock()


def emit(**event):
    with OUTPUT:
        print(json.dumps(event, ensure_ascii=False), flush=True)


def detectar(home):
    local = Path(os.getenv("LOCALAPPDATA", home / "AppData/Local"))
    runtime = home / ".config/freebuff-desktop/runtimes"
    candidates = {
        "Claude Code": ("claude", [home / ".local/bin/claude.exe"]),
        "Codex": ("codex", [home / ".codex/bin/codex.exe"]),
        "Antigravity": ("agy", [local / "agy/bin/agy.exe"]),
        "OpenCode": ("opencode", [local / "Programs/ai.opencode.desktop/opencode-cli.exe"]),
    }
    paths = [Path(p.strip('"')) for p in os.get_exec_path() if Path(p.strip('"')).is_absolute()]
    result = {}
    for agent, (name, extra) in candidates.items():
        bundled = sorted((runtime / name).glob("*/win32-*/bin/"+name+".exe"),
                         key=lambda p: tuple(map(int, re.findall(r"\d+", p.parents[2].name))), reverse=True)
        files = [*extra, *(p/(name+".exe") for p in paths if p != Path.cwd()), *bundled]
        result[agent] = next((str(p.resolve()) for p in files if p.is_file()), "")
    return result


def approval(label, tool, args):
    details = json.dumps(args, indent=2, ensure_ascii=False)
    if len(details) > 48000:
        emit(tool=label+" · Solicitação grande demais, recusada")
        return False
    with PERMISSION:
        emit(approval=f"{label} · {tool}\n{details}")
        line = sys.stdin.readline()
        return bool(line) and json.loads(line).get("allow") is True


class Session:
    def __init__(self, process, label, cwd):
        self.p = process
        self.label = label
        self.cwd = str(cwd)
        self.seq = 0
        self.sent = False
        self.output = []
        self.items = {}
        self.usage = None
        self.thread_id = None
        self.model_captured = ""

    def send(self, obj):
        self.p.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
        self.p.stdin.flush()

    def receive(self):
        for line in self.p.stdout:
            if line.strip():
                return json.loads(line)
        raise RuntimeError("CLI encerrado sem resultado. Confira login, modelo e versão.")

    def delta(self, text):
        if text:
            self.sent = True
            self.output.append(text)
            emit(delta=text, source=self.label)

    def tool(self, name):
        emit(tool=self.label+" · "+str(name)[:200])

    def request(self, method, params):
        self.seq += 1
        self.send(dict(jsonrpc="2.0", id=self.seq, method=method, params=params))
        while True:
            x = self.receive()
            if "method" in x:
                self.event(x)
            elif x.get("id") == self.seq:
                if x.get("error"):
                    raise RuntimeError(x["error"].get("message", "Erro no agente"))
                return x["result"]

    def event(self, x):
        method = x.get("method")
        p = x.get("params") or {}
        if "id" in x:
            answer = dict(jsonrpc="2.0", id=x["id"])
            if method in ("item/commandExecution/requestApproval", "item/fileChange/requestApproval"):
                item = self.items.get(p.get("itemId"), {})
                allow = approval(self.label, method, dict(item=item, request=p))
                answer["result"] = {"decision": "accept" if allow else "decline"}
            elif method == "session/request_permission":
                option = next((o for o in p.get("options", []) if o["kind"] == "allow_once"), None)
                outcome = {"outcome": "cancelled"}
                if option and approval(self.label, "ACP", p["toolCall"]):
                    outcome = dict(outcome="selected", optionId=option["optionId"])
                answer["result"] = dict(outcome=outcome)
            else:
                answer["error"] = {"code": -32601, "message": "Operação não suportada pelo Estúdio"}
            self.send(answer)
        elif method == "session/update":
            u = p["update"]
            if u["sessionUpdate"] == "agent_message_chunk":
                self.delta(u["content"].get("text"))
            elif u["sessionUpdate"] == "tool_call":
                self.tool(u.get("title", u.get("kind", "Ferramenta")))
        elif method == "item/agentMessage/delta":
            self.delta(p["delta"])
        elif method == "item/started":
            item = p["item"]
            if item["type"] in ("commandExecution", "fileChange", "mcpToolCall", "webSearch", "dynamicToolCall"):
                self.items[item["id"]] = item
                self.tool(item.get("command", item["type"]))
        elif method == "item/completed":
            item = p["item"]
            if item["type"] == "agentMessage" and not self.sent:
                self.delta(item.get("text"))
        elif method == "thread/tokenUsage/updated":
            usage = (p.get("tokenUsage") or {}).get("last") or {}
            if p.get("threadId") == self.thread_id and usage:
                self.usage = dict(prompt_tokens=usage.get("inputTokens"),
                                  completion_tokens=usage.get("outputTokens"),
                                  cache_tokens=usage.get("cachedInputTokens"),
                                  model=self.model_captured)
        elif method == "turn/completed":
            turn = p["turn"]
            if turn.get("status") != "completed":
                raise RuntimeError((turn.get("error") or {}).get("message") or turn.get("status"))
            return True
        return False

    def codex(self, prompt, model):
        self.request("initialize", {"clientInfo": {"name": "estudio", "version": "1.0.0"}})
        self.send({"jsonrpc": "2.0", "method": "initialized"})
        params = dict(cwd=self.cwd, ephemeral=True, sandbox="read-only", approvalPolicy="untrusted")
        if model:
            params["model"] = model
        res = self.request("thread/start", params)
        thread = res["thread"]
        self.thread_id = thread["id"]
        if not self.model_captured:
            self.model_captured = res.get("model") or ""
        self.request("turn/start", dict(threadId=thread["id"], input=[dict(type="text", text=prompt)]))
        while not self.event(self.receive()):
            pass

    def acp(self, prompt, model):
        self.request("initialize", dict(protocolVersion=1, clientCapabilities={}))
        session = self.request("session/new", dict(cwd=self.cwd, mcpServers=[]))
        sid = session["sessionId"]
        if model:
            options = session.get("configOptions") or []
            selector = next((o for o in options if o.get("category") == "model"), None)
            if selector:
                self.request("session/set_config_option", dict(sessionId=sid, configId=selector["id"], value=model))
            else:
                self.request("session/set_model", dict(sessionId=sid, modelId=model))
        result = self.request("session/prompt", dict(sessionId=sid, prompt=[dict(type="text", text=prompt)]))
        if isinstance(result, dict):
            u = result.get("usage") or result.get("tokenUsage") or {}
            if isinstance(u, dict) and u:
                input_t = int(u.get("input_tokens") or u.get("prompt_tokens") or u.get("input") or 0)
                output_t = int(u.get("output_tokens") or u.get("completion_tokens") or u.get("output") or 0)
                cache_t = int(u.get("cache_read_input_tokens") or u.get("cached_tokens") or u.get("cache") or 0)
                if isinstance(cache_t, dict):
                    cache_t = int(cache_t.get("read") or 0)
                if input_t or output_t:
                    self.usage = {
                        "prompt_tokens": input_t,
                        "completion_tokens": output_t,
                        "cache_tokens": cache_t,
                        "model": self.model_captured,
                    }
        if result.get("stopReason") != "end_turn":
            raise RuntimeError("ACP · "+str(result.get("stopReason")))

    def claude(self, prompt):
        self.send(dict(type="user", message=dict(role="user", content=prompt)))
        partial = False
        while True:
            x = self.receive()
            kind = x.get("type")
            if kind == "stream_event":
                delta = x["event"].get("delta") or {}
                if delta.get("type") == "text_delta":
                    partial = True
                    self.delta(delta["text"])
            elif kind == "assistant":
                for block in x["message"]["content"]:
                    if block["type"] == "text" and not partial:
                        self.delta(block["text"])
                    if block["type"] == "tool_use":
                        self.tool(block["name"])
                partial = False
            elif kind == "control_request":
                r = x["request"]
                response = dict(behavior="deny", message="Não autorizado")
                if r.get("subtype") == "can_use_tool" and approval(self.label, r["tool_name"], r["input"]):
                    response = dict(behavior="allow", updatedInput=r["input"])
                self.send(dict(type="control_response", response=dict(
                    subtype="success", request_id=x["request_id"], response=response)))
            elif kind == "result":
                if x.get("is_error") or x.get("subtype") != "success":
                    raise RuntimeError(x.get("result") or str(x.get("errors", "Erro Claude Code")))
                u = x.get("usage") or {}
                input_t = int(u.get("input_tokens") or 0)
                cache_read = int(u.get("cache_read_input_tokens") or 0)
                cache_create = int(u.get("cache_creation_input_tokens") or 0)
                output_t = int(u.get("output_tokens") or 0)
                total_prompt = input_t + cache_read + cache_create
                model_usage = x.get("modelUsage") or {}
                model_name = next(iter(model_usage.keys()), "") if isinstance(model_usage, dict) and model_usage else ""
                self.usage = {
                    "prompt_tokens": total_prompt,
                    "completion_tokens": output_t,
                    "cache_tokens": cache_read,
                    "model": model_name or self.model_captured,
                }
                if not self.sent:
                    self.delta(x.get("result"))
                return


def _hoje():
    return date.today().isoformat()


def _gravar_token(record):
    try:
        _append_token_record(ROOT / "dados" / "uso-tokens.json", record)
    except Exception:
        pass


def _recordar_tokens(agent, session, model):
    # Somente o turno atual pode comprovar o consumo desta conversa.
    usage = session.usage
    if not isinstance(usage, dict):
        return
    prompt = int(usage.get("prompt_tokens") or 0)
    completion = int(usage.get("completion_tokens") or 0)
    cache = int(usage.get("cache_tokens") or 0)
    if prompt == 0 and completion == 0:
        return
    m = usage.get("model") or model or agent
    if not m:
        m = agent
    record = {
        "day": _hoje(),
        "model": m,
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "cache_tokens": cache,
        "duration_ms": 0,
        "tok_per_s": None,
        "source": agent,
    }
    _gravar_token(record)


def run(agent, exe, cwd, prompt, model, label, config_dir=""):
    if not exe:
        raise ValueError(agent + " indisponível")
    if agent == "Claude Code":
        args = ["-p", "--verbose", "--input-format", "stream-json", "--output-format", "stream-json",
                "--include-partial-messages", "--permission-mode", "manual", "--permission-prompts", "host",
                "--permission-prompt-tool", "stdio", "--disable-slash-commands"]
        if model:
            args += ["--model", model]
    elif agent == "Codex":
        args = ["app-server", "--listen", "stdio://"]
    else:
        args = ["acp"]
    env = dict(os.environ)
    if config_dir:
        if agent == "Claude Code":
            env["CLAUDE_CONFIG_DIR"] = config_dir
        elif agent == "Codex":
            env["CODEX_HOME"] = config_dir
        elif agent in ("OpenCode", "Antigravity"):
            env["XDG_CONFIG_HOME"] = str(Path(config_dir).parent)
    with subprocess.Popen([exe, *args], cwd=cwd, creationflags=HIDDEN, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          encoding="utf8", errors="replace", bufsize=1, env=env) as p:
        # Never forward credentials, debugging output or environmental dumps.
        drain = threading.Thread(target=drain_errors, args=(p.stderr,), daemon=True)
        drain.start()
        try:
            s = Session(p, label, cwd)
            s.model_captured = model or ""
            if agent == "Claude Code":
                s.claude(prompt)
            elif agent == "Codex":
                s.codex(prompt, model)
            else:
                s.acp(prompt, model)
            if not s.sent:
                raise ValueError(agent+" terminou sem resposta de texto.")
            _recordar_tokens(agent, s, model)
            return "".join(s.output)
        finally:
            p.kill()
            p.wait()
            drain.join(timeout=1)


def drain_errors(pipe):
    while pipe.read(8192):
        pass


def worktrees(root):
    out = subprocess.run(["git.exe", "--no-optional-locks", "worktree", "list", "--porcelain", "-z"],
                         cwd=root, capture_output=True, check=True, timeout=8, creationflags=HIDDEN)
    return [Path(f[9:]).resolve() for f in out.stdout.decode("utf8").split("\0")
            if f.startswith("worktree ") and Path(f[9:]).is_dir()]


def criar_worktree(root, base):
    from uuid import uuid4
    if base not in worktrees(root):
        raise ValueError("Worktree de origem não encontrada.")
    path = root.with_name(root.name + "-agente-" + uuid4().hex[:8])
    result = subprocess.run(["git.exe", "worktree", "add", "--detach", str(path), "HEAD"],
                            cwd=base, stdin=subprocess.DEVNULL, capture_output=True,
                            creationflags=HIDDEN, timeout=90)
    if result.returncode:
        raise ValueError("Falha ao criar worktree · "+result.stderr.decode("utf8", "replace")[:350])
    return str(path)


def executar(req, installed, trees):
    config = req["config"]
    main = Path(req["cwd"]).resolve()
    other = Path(config["parallel"]).resolve() if config.get("parallel") else None
    if main not in trees or (other and (other not in trees or main == other)):
        raise ValueError("Confira as worktrees. O trabalho paralelo exige duas pastas diferentes.")
    members = [config["lead"]]
    if config["team"]:
        members = [config["planner"], config["lead"], config["reviewer"]]
    for m in members:
        if not installed.get(m["agent"]):
            raise ValueError((m["agent"] or "Agente") + " indisponível")
    task = req["prompt"]

    def step(member, role, extra="", cwd=main):
        label = role + " · " + member["agent"]
        prompt = task
        if config["team"]:
            prompt += "\n\nSeu papel nesta equipe: " + role + ". " + extra
        return run(member["agent"], installed[member["agent"]], cwd, prompt,
                   member["model"].strip(), label, member.get("config_dir", ""))

    if not config["team"]:
        return step(members[0], "Resposta")
    if other:
        with ThreadPoolExecutor(max_workers=2) as pool:
            plan = pool.submit(step, members[0], "Planejamento", "Analise sem editar arquivos.", other)
            code = pool.submit(step, members[1], "Implementação", "Trabalhe na pasta principal da tarefa.")
            a, b = plan.result(), code.result()
    else:
        a = step(members[0], "Planejamento", "Analise sem editar arquivos.")
        b = step(members[1], "Implementação", "Considere o plano do colega:\n" + a[:16000])
    step(members[2], "Revisão", "Revise o resultado na pasta da implementação, sem alterar arquivos. "
         "Entregue uma síntese com pendências. Os relatos abaixo não comprovam execução.\n"
         + json.dumps(dict(plano=a[:16000], resultado=b[:24000]), ensure_ascii=False))


def main():
    for pipe in (sys.stdin, sys.stdout):
        pipe.reconfigure(encoding="utf8")
    req = json.loads(sys.stdin.readline())
    root = Path(__file__).resolve().parents[2]
    home = Path.home()
    if req["op"] == "detect":
        emit(installed=detectar(home), trees=list(map(str, worktrees(root))))
    elif req["op"] == "new_tree":
        created = criar_worktree(root, Path(req["cwd"]).resolve())
        emit(installed=detectar(home), trees=list(map(str, worktrees(root))), created=created)
    elif req["op"] == "sessions":
        rows = [dict(id=k, app=a, title=t, stamp=d) for k, a, t, d, _ in catalogo(home, root)]
        emit(sessions=sorted(rows, key=lambda x: x["stamp"], reverse=True))
    elif req["op"] == "import":
        emit(chat=importar(home, req["id"], root))
    elif req["op"] == "run":
        executar(req, detectar(home), worktrees(root))
        emit(done=True)
    elif req["op"] == "accounts":
        store = op_accounts(root, home, bool(req.get("refresh_command")))
        emit(accounts=store["accounts"], store=store)
    elif req["op"] == "account_add":
        res = op_account_add(root, home, req["agent"], req.get("alias", ""), req.get("config_dir", ""))
        emit(account=res["account"], accounts=res["store"]["accounts"])
    elif req["op"] == "account_remove":
        store = op_account_remove(root, home, req["id"])
        emit(accounts=store["accounts"])
    elif req["op"] == "account_rename":
        store = op_account_rename(root, home, req["id"], req.get("alias", ""))
        emit(accounts=store["accounts"])
    elif req["op"] == "account_set_config":
        store = op_account_set_config(root, home, req["id"], req.get("config_dir", ""))
        emit(accounts=store["accounts"])
    elif req["op"] == "account_set_manual":
        store = op_account_set_manual(root, home, req["id"], req.get("windows", []))
        emit(accounts=store["accounts"])
    elif req["op"] == "account_set_active":
        store = op_account_set_active(root, home, req["agent"], req.get("id"))
        emit(accounts=store["accounts"])
    elif req["op"] == "account_select_available":
        res = op_select_available(root, home, req["agent"])
        emit(account_id=res["account_id"])
    elif req["op"] == "accounts_refresh":
        store = op_refresh(root, home, bool(req.get("command")))
        emit(accounts=store["accounts"])
    else:
        raise ValueError("Operação desconhecida")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        emit(error=(str(exc) or type(exc).__name__)[:800])
        sys.exit(1)
