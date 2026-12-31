"""Medidor de uso dos agentes externos e suas contas.

Leitura honesta: apenas dados gravados localmente pelos CLIs ou informados
manualmente pelo dono. Nenhum percentual estimado e apresentado como real.
"""
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

HIDDEN = 0x08000000
WINDOWS = ("session_5h", "daily", "weekly")
WINDOW_MINUTES = {"session_5h": 300, "daily": 1440, "weekly": 10080}


def project_root():
    return Path(__file__).resolve().parents[2]


def data_dir(root=None):
    root = Path(root) if root is not None else project_root()
    d = root / "dados"
    d.mkdir(parents=True, exist_ok=True)
    return d


def contas_path(root=None):
    return data_dir(root) / "agentes-contas.json"


def carregar_contas(root=None, home=None):
    home = Path(home) if home is not None else Path.home()
    path = contas_path(root)
    store = {"accounts": []}
    if path.is_file():
        try:
            store = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            store = {"accounts": []}
    if not isinstance(store, dict) or not isinstance(store.get("accounts"), list):
        store = {"accounts": []}
    if not store["accounts"]:
        store["accounts"] = detectar_contas(home)
        salvar_contas(root, store)
    return store


def salvar_contas(root, store):
    path = contas_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
    return store


def _conta(agent, alias, config_dir, active=False, manual=False, windows=None):
    return {
        "id": None,
        "agent": agent,
        "alias": alias,
        "config_dir": str(config_dir) if config_dir else "",
        "active": bool(active),
        "manual": bool(manual),
        "windows": windows or [
            {"kind": k, "used_percent": None, "used": None, "limit": None,
             "reset_at": None, "source": "none", "fetched_at": None}
            for k in WINDOWS
        ],
    }


def detectar_contas(home):
    home = Path(home)
    local = Path(os.getenv("LOCALAPPDATA", home / "AppData" / "Local"))
    encontradas = []
    candidatos = [
        ("Claude Code", home / ".claude", "Claude Code (padrao)"),
        ("Codex", home / ".codex", "Codex (padrao)"),
        ("OpenCode", home / ".local" / "share" / "opencode", "OpenCode (padrao)"),
        ("OpenCode", home / ".config" / "opencode", "OpenCode (config)"),
        ("Antigravity", home / ".config" / "antigravity", "Antigravity (padrao)"),
        ("Antigravity", home / ".antigravity", "Antigravity (home)"),
    ]
    seen = set()
    for agent, path, alias in candidatos:
        if path.is_dir():
            key = (agent, str(path.resolve()) if path.exists() else str(path))
            if key in seen:
                continue
            seen.add(key)
            c = _conta(agent, alias, path)
            encontradas.append(c)
    # garantir id unico
    for i, c in enumerate(encontradas):
        c["id"] = f"{c['agent'].lower().replace(' ', '-')}-{i+1}"
    # se nenhuma detectada, criar uma conta padrao por agente? Nao: so detectadas.
    return encontradas


def _parse_iso(s):
    if not s:
        return None
    try:
        # aceita ISO com Z
        txt = str(s).replace("Z", "+00:00")
        dt = datetime.fromisoformat(txt)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except (ValueError, TypeError):
        return None


def _window(kind, used_percent=None, used=None, limit=None, reset_at=None, source="none", fetched_at=None):
    return {
        "kind": kind,
        "used_percent": used_percent,
        "used": used,
        "limit": limit,
        "reset_at": reset_at,
        "source": source,
        "fetched_at": fetched_at,
    }


def ler_codex(home, account):
    home = Path(home)
    config_dir = Path(account.get("config_dir") or (home / ".codex"))
    now = int(time.time())
    fetched = now
    # coletar snapshots de rate_limits
    best = None  # (record_ts, primary, secondary)
    best_mtime = 0
    sessions = config_dir / "sessions"
    files = []
    if sessions.is_dir():
        for p in sessions.rglob("*.jsonl"):
            try:
                if p.is_file():
                    files.append(p)
            except OSError:
                continue
    # ordenar por mtime desc, limitar
    files.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    files = files[:20]
    for p in files:
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            if "rate_limits" not in line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            # procurar rate_limits em varios locais
            rl = None
            for path_keys in (("payload", "info", "rate_limits"),
                              ("payload", "rate_limits"),
                              ("rate_limits",)):
                cur = obj
                ok = True
                for k in path_keys:
                    if isinstance(cur, dict) and k in cur:
                        cur = cur[k]
                    else:
                        ok = False
                        break
                if ok and isinstance(cur, dict):
                    rl = cur
                    break
            if not rl:
                continue
            # timestamp do registro
            ts = obj.get("timestamp")
            record_ts = None
            if isinstance(ts, str):
                record_ts = _parse_iso(ts)
            elif isinstance(ts, (int, float)):
                record_ts = int(ts)
            primary = rl.get("primary")
            secondary = rl.get("secondary")
            # escolher o mais recente por record_ts, senao mtime
            key = (record_ts or 0, p.stat().st_mtime)
            if best is None or key > best[0]:
                best = (key, primary, secondary, rl)
    # montar janelas
    windows = {k: _window(k, source="none") for k in WINDOWS}
    if best is not None:
        _, primary, secondary, rl = best
        for w in (primary, secondary):
            if not isinstance(w, dict):
                continue
            pct = w.get("used_percent")
            wm = w.get("window_minutes")
            reset = w.get("resets_at")
            if reset is None and "resets_in_seconds" in w:
                # nao temos timestamp do registro confiavel; usar now
                reset = now + int(w.get("resets_in_seconds") or 0)
            kind = None
            if wm == 300:
                kind = "session_5h"
            elif wm == 1440:
                kind = "daily"
            elif wm == 10080:
                kind = "weekly"
            else:
                # fallback: primary -> session_5h, secondary -> weekly
                pass
            if kind is None:
                # tentar por ordem: se primary e kind None, assume session_5h se ainda vazio
                if windows["session_5h"]["source"] == "none":
                    kind = "session_5h"
                elif windows["weekly"]["source"] == "none":
                    kind = "weekly"
                else:
                    kind = "daily"
            windows[kind] = _window(kind, used_percent=pct, reset_at=reset if reset is not None else None,
                                    source="detected", fetched_at=fetched)
    # se nada detectado, manter none
    for k in WINDOWS:
        if windows[k]["source"] == "none":
            windows[k] = _window(k, source="none")
    return [windows[k] for k in WINDOWS]


def ler_claude(home, account):
    home = Path(home)
    config_dir = Path(account.get("config_dir") or (home / ".claude"))
    # .claude.json fica ao lado da pasta .claude (ou ao lado do config_dir?)
    candidates = [home / ".claude.json", config_dir.parent / ".claude.json",
                  config_dir / ".claude.json"]
    data = None
    for c in candidates:
        try:
            if c.is_file():
                data = json.loads(c.read_text(encoding="utf-8"))
                break
        except (OSError, json.JSONDecodeError):
            continue
    now = int(time.time())
    windows = {k: _window(k, source="none") for k in WINDOWS}
    if isinstance(data, dict):
        cached = data.get("cachedUsageUtilization")
        if isinstance(cached, dict):
            util = cached.get("utilization") or {}
            # five_hour
            fh = util.get("five_hour")
            if isinstance(fh, dict):
                windows["session_5h"] = _window("session_5h",
                    used_percent=fh.get("utilization"),
                    reset_at=_parse_iso(fh.get("resets_at")),
                    source="detected", fetched_at=cached.get("fetchedAtMs", now * 1000) // 1000
                    if isinstance(cached.get("fetchedAtMs"), (int, float)) else now)
            sd = util.get("seven_day")
            if isinstance(sd, dict):
                windows["weekly"] = _window("weekly",
                    used_percent=sd.get("utilization"),
                    reset_at=_parse_iso(sd.get("resets_at")),
                    source="detected", fetched_at=windows["session_5h"].get("fetched_at") or now)
            # per-model weekly windows (opus/sonnet) -> weekly se principal ausente? manter
    return [windows[k] for k in WINDOWS]


def ler_uso(home, account, usar_comando=False, timeout=8):
    home = Path(home)
    agent = account.get("agent", "")
    if agent == "Codex":
        wins = ler_codex(home, account)
    elif agent == "Claude Code":
        wins = ler_claude(home, account)
    else:
        wins = [_window(k, source="none") for k in WINDOWS]
    # comando oficial opcional
    if usar_comando:
        try:
            if agent == "Codex":
                wins = _codex_app_server_usage(home, account, wins, timeout)
            elif agent == "Claude Code":
                wins = _claude_usage_command(home, account, wins, timeout)
        except Exception:
            pass
    # aplicar manual se conta manual tiver windows informados
    if account.get("manual") and account.get("manual_windows"):
        for i, mw in enumerate(account["manual_windows"]):
            if i < len(wins) and isinstance(mw, dict):
                wins[i] = _window(
                    wins[i]["kind"],
                    used_percent=mw.get("used_percent"),
                    used=mw.get("used"),
                    limit=mw.get("limit"),
                    reset_at=mw.get("reset_at"),
                    source="informed",
                    fetched_at=int(time.time()),
                )
    return wins


def _codex_app_server_usage(home, account, wins, timeout):
    # tenta chamar codex app-server account/rateLimits/read
    config_dir = account.get("config_dir") or ""
    exe = None
    # detectar codex
    import shutil
    exe = shutil.which("codex")
    if not exe:
        # caminhos comuns
        for p in [Path(home) / ".codex" / "bin" / "codex.exe",
                  Path(home) / ".local" / "bin" / "codex.exe"]:
            if p.is_file():
                exe = str(p)
                break
    if not exe:
        return wins
    env = dict(os.environ)
    if config_dir:
        env["CODEX_HOME"] = config_dir
    proc = subprocess.Popen([exe, "app-server", "--listen", "stdio://"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, env=env,
                            creationflags=HIDDEN)
    try:
        import json as _j
        req = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
               "params": {"clientInfo": {"name": "estudio", "version": "1.0"}}}
        proc.stdin.write(_j.dumps(req) + "\n")
        proc.stdin.write(_j.dumps({"jsonrpc": "2.0", "method": "initialized"}) + "\n")
        proc.stdin.write(_j.dumps({"jsonrpc": "2.0", "id": 2, "method": "account/rateLimits/read", "params": {}}) + "\n")
        proc.stdin.flush()
        # ler ate resposta id 2
        deadline = time.time() + timeout
        result = None
        while time.time() < deadline:
            line = proc.stdout.readline()
            if not line:
                break
            try:
                obj = _j.loads(line)
            except json.JSONDecodeError:
                continue
            if obj.get("id") == 2:
                result = obj.get("result")
                break
        if not isinstance(result, dict):
            return wins
        # result pode ter rateLimitsByLimitId ou primary/secondary
        rl = result.get("rateLimits") or result
        primary = rl.get("primary") if isinstance(rl, dict) else None
        secondary = rl.get("secondary") if isinstance(rl, dict) else None
        for w in (primary, secondary):
            if not isinstance(w, dict):
                continue
            pct = w.get("usedPercent") or w.get("used_percent")
            wm = w.get("windowMinutes") or w.get("window_minutes")
            reset = w.get("resetsAt") or w.get("resets_at")
            kind = None
            if wm == 300:
                kind = "session_5h"
            elif wm == 1440:
                kind = "daily"
            elif wm == 10080:
                kind = "weekly"
            if kind is None:
                continue
            wins[WINDOWS.index(kind)] = _window(kind, used_percent=pct, reset_at=reset,
                                                 source="detected", fetched_at=int(time.time()))
    finally:
        try:
            proc.kill()
        except Exception:
            pass
        try:
            proc.wait(timeout=2)
        except Exception:
            pass
    return wins


def _claude_usage_command(home, account, wins, timeout):
    import shutil
    exe = shutil.which("claude")
    if not exe:
        for p in [Path(home) / ".local" / "bin" / "claude.exe",
                  Path(home) / ".claude" / "local" / "claude.exe"]:
            if p.is_file():
                exe = str(p)
                break
    if not exe:
        return wins
    config_dir = account.get("config_dir") or ""
    env = dict(os.environ)
    if config_dir:
        env["CLAUDE_CONFIG_DIR"] = config_dir
    try:
        out = subprocess.run([exe, "-p", "/usage", "--output-format", "json"],
                             capture_output=True, text=True, timeout=timeout, env=env,
                             creationflags=HIDDEN)
    except subprocess.TimeoutExpired:
        return wins
    text = out.stdout or ""
    # tentar extrair JSON
    try:
        obj = json.loads(text)
        text = obj.get("result", text)
    except json.JSONDecodeError:
        pass
    now = int(time.time())
    # regex para "Current session: 60% used · resets Aug 10 at 8:59pm" etc.
    # Claude output varia; tentar padroes genericos de porcentagem + reset
    # Mapear: session -> session_5h, week -> weekly
    patterns = [
        (r"session[^%]*?(\d+)\s*%\s*used[^]*?resets?\s+([^\n]+)", "session_5h"),
        (r"week[^%]*?(\d+)\s*%\s*used[^]*?resets?\s+([^\n]+)", "weekly"),
    ]
    for pat, kind in patterns:
        m = re.search(pat, text, re.IGNORECASE | re.DOTALL)
        if m:
            pct = float(m.group(1))
            # reset textual nao convertido para epoch com seguranca -> deixar None
            wins[WINDOWS.index(kind)] = _window(kind, used_percent=pct, reset_at=None,
                                                 source="detected", fetched_at=now)
    return wins


def disponivel(account, now=None):
    now = now or int(time.time())
    wins = account.get("windows") or []
    if not wins:
        return True
    has_data = False
    for w in wins:
        pct = w.get("used_percent")
        if pct is None:
            continue
        has_data = True
        reset = w.get("reset_at")
        if pct >= 100:
            if reset is None or reset > now:
                return False
    # se nao tem dado em nenhum, considerar disponivel
    if not has_data:
        return True
    return True


def selecionar_conta(agent, store, now=None):
    now = now or int(time.time())
    candidatas = [a for a in store.get("accounts", []) if a.get("agent") == agent]
    # selecao automatica considera todas as contas do agente
    disponiveis = [a for a in candidatas if disponivel(a, now)]
    if disponiveis:
        ativa = next((a for a in disponiveis if a.get("active")), None)
        if ativa:
            return ativa.get("id")
        return disponiveis[0].get("id")
    # todas esgotadas
    return None


def atualizar_contas_com_uso(store, home, usar_comando=False):
    for acc in store.get("accounts", []):
        acc["windows"] = ler_uso(home, acc, usar_comando=usar_comando)
    return store


def adicionar_conta(store, agent, alias, config_dir, active=False):
    idx = len(store.get("accounts", [])) + 1
    c = _conta(agent, alias or f"{agent} ({idx})", config_dir, active=active)
    c["id"] = f"{agent.lower().replace(' ', '-')}-{idx}"
    # garantir id unico
    ids = {a.get("id") for a in store.get("accounts", [])}
    while c["id"] in ids:
        idx += 1
        c["id"] = f"{agent.lower().replace(' ', '-')}-{idx}"
    store.setdefault("accounts", []).append(c)
    return c


def remover_conta(store, cid):
    store["accounts"] = [a for a in store.get("accounts", []) if a.get("id") != cid]
    return store


def definir_manual(store, cid, windows):
    for a in store.get("accounts", []):
        if a.get("id") == cid:
            a["manual"] = True
            a["manual_windows"] = windows
            a["windows"] = [
                _window(w.get("kind", WINDOWS[i] if i < len(WINDOWS) else "weekly"),
                        used_percent=w.get("used_percent"),
                        used=w.get("used"),
                        limit=w.get("limit"),
                        reset_at=w.get("reset_at"),
                        source="informed",
                        fetched_at=int(time.time()))
                for i, w in enumerate(windows)
            ]
    return store


def definir_ativa(store, agent, cid):
    for a in store.get("accounts", []):
        if a.get("agent") == agent:
            a["active"] = (a.get("id") == cid)
    return store


def tempo_ate_reset(reset_at, now=None):
    now = now or int(time.time())
    if reset_at is None:
        return None
    return max(0, int(reset_at) - now)


def formatar_duracao(segundos):
    if segundos is None:
        return "sem dado"
    if segundos < 0:
        segundos = 0
    h = segundos // 3600
    m = (segundos % 3600) // 60
    if h >= 24:
        d = h // 24
        h = h % 24
        return f"{d}d {h}h {m}m"
    if h > 0:
        return f"{h}h {m:02d}m"
    return f"{m}m"


# Operacoes para o bridge
def op_accounts(root, home, usar_comando=False):
    store = carregar_contas(root, home)
    store = atualizar_contas_com_uso(store, home, usar_comando=usar_comando)
    salvar_contas(root, store)
    return store


def op_account_add(root, home, agent, alias="", config_dir=""):
    store = carregar_contas(root, home)
    c = adicionar_conta(store, agent, alias, config_dir)
    salvar_contas(root, store)
    return {"account": c, "store": store}


def op_account_remove(root, home, cid):
    store = carregar_contas(root, home)
    remover_conta(store, cid)
    salvar_contas(root, store)
    return store


def op_account_rename(root, home, cid, alias):
    store = carregar_contas(root, home)
    for a in store.get("accounts", []):
        if a.get("id") == cid:
            a["alias"] = alias
    salvar_contas(root, store)
    return store


def op_account_set_config(root, home, cid, config_dir):
    store = carregar_contas(root, home)
    for a in store.get("accounts", []):
        if a.get("id") == cid:
            a["config_dir"] = config_dir
    salvar_contas(root, store)
    return store


def op_account_set_manual(root, home, cid, windows):
    store = carregar_contas(root, home)
    definir_manual(store, cid, windows)
    salvar_contas(root, store)
    return store


def op_account_set_active(root, home, agent, cid):
    store = carregar_contas(root, home)
    definir_ativa(store, agent, cid)
    salvar_contas(root, store)
    return store


def op_select_available(root, home, agent):
    store = carregar_contas(root, home)
    store = atualizar_contas_com_uso(store, home, usar_comando=False)
    salvar_contas(root, store)
    cid = selecionar_conta(agent, store)
    return {"account_id": cid}


def op_refresh(root, home, usar_comando=False):
    store = carregar_contas(root, home)
    store = atualizar_contas_com_uso(store, home, usar_comando=usar_comando)
    salvar_contas(root, store)
    return store
