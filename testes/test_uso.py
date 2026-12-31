import json
import tempfile
import time
import unittest
from pathlib import Path

from assistente.estudio import uso


class Contas(unittest.TestCase):
    def test_detectar_codex(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            (home / ".codex").mkdir()
            (home / ".claude").mkdir()
            contas = uso.detectar_contas(home)
            agents = {c["agent"] for c in contas}
            self.assertIn("Codex", agents)
            self.assertIn("Claude Code", agents)
            self.assertTrue(all(c["id"] for c in contas))

    def test_adicionar_remover(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = {"accounts": []}
            uso.salvar_contas(root, store)
            c = uso.adicionar_conta(store, "Codex", "segunda", "/tmp/codex2")
            self.assertEqual(c["alias"], "segunda")
            uso.salvar_contas(root, store)
            loaded = uso.carregar_contas(root, Path(td) / "home")
            self.assertEqual(len(loaded["accounts"]), 1)
            uso.remover_conta(loaded, c["id"])
            uso.salvar_contas(root, loaded)
            self.assertEqual(uso.carregar_contas(root, Path(td) / "home")["accounts"], [])


class CodexLeitura(unittest.TestCase):
    def test_ler_rate_limits(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            base = home / ".codex" / "sessions" / "2026" / "12" / "27"
            base.mkdir(parents=True)
            f = base / "rollout-x.jsonl"
            now = int(time.time())
            reset5 = now + 3600
            resetw = now + 86400 * 3
            lines = [
                {"type": "event_msg", "timestamp": "2026-12-27T10:00:00+00:00",
                 "payload": {"type": "token_count", "rate_limits": {
                     "primary": {"used_percent": 42.0, "window_minutes": 300, "resets_at": reset5},
                     "secondary": {"used_percent": 17.0, "window_minutes": 10080, "resets_at": resetw}}}},
            ]
            f.write_text("\n".join(__import__("json").dumps(x) for x in lines), encoding="utf-8")
            acc = {"agent": "Codex", "config_dir": str(home / ".codex"), "manual": False}
            wins = uso.ler_codex(home, acc)
            by = {w["kind"]: w for w in wins}
            self.assertEqual(by["session_5h"]["used_percent"], 42.0)
            self.assertEqual(by["session_5h"]["reset_at"], reset5)
            self.assertEqual(by["weekly"]["used_percent"], 17.0)
            self.assertEqual(by["daily"]["source"], "none")

    def test_payload_info_rate_limits(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            base = home / ".codex" / "sessions" / "2026" / "12" / "27"
            base.mkdir(parents=True)
            f = base / "rollout-y.jsonl"
            now = int(time.time())
            lines = [
                {"type": "event_msg", "payload": {"type": "token_count", "info": {
                    "rate_limits": {"primary": {"used_percent": 9.0, "window_minutes": 300,
                                                "resets_in_seconds": 100}}}}},
            ]
            f.write_text(__import__("json").dumps(lines[0]), encoding="utf-8")
            acc = {"agent": "Codex", "config_dir": str(home / ".codex")}
            wins = uso.ler_codex(home, acc)
            by = {w["kind"]: w for w in wins}
            self.assertEqual(by["session_5h"]["used_percent"], 9.0)
            self.assertIsNotNone(by["session_5h"]["reset_at"])


class ClaudeLeitura(unittest.TestCase):
    def test_cached_usage(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            (home / ".claude").mkdir()
            data = {
                "cachedUsageUtilization": {
                    "fetchedAtMs": 1700000000000,
                    "utilization": {
                        "five_hour": {"utilization": 60, "resets_at": "2026-12-27T18:50:00+00:00"},
                        "seven_day": {"utilization": 32, "resets_at": "2026-12-30T09:00:00+00:00"},
                    },
                }
            }
            (home / ".claude.json").write_text(__import__("json").dumps(data), encoding="utf-8")
            acc = {"agent": "Claude Code", "config_dir": str(home / ".claude")}
            wins = uso.ler_claude(home, acc)
            by = {w["kind"]: w for w in wins}
            self.assertEqual(by["session_5h"]["used_percent"], 60)
            self.assertEqual(by["weekly"]["used_percent"], 32)
            self.assertEqual(by["daily"]["source"], "none")


class Selecao(unittest.TestCase):
    def test_tudo_esgotado(self):
        now = int(time.time())
        store = {"accounts": [
            {"id": "c1", "agent": "Codex", "active": True, "windows": [
                {"kind": "session_5h", "used_percent": 100, "reset_at": now + 1000, "source": "detected"},
                {"kind": "daily", "used_percent": None, "reset_at": None, "source": "none"},
                {"kind": "weekly", "used_percent": 100, "reset_at": now + 1000, "source": "detected"},
            ]},
            {"id": "c2", "agent": "Codex", "active": False, "windows": [
                {"kind": "session_5h", "used_percent": 100, "reset_at": now + 1000, "source": "detected"},
                {"kind": "daily", "used_percent": None, "reset_at": None, "source": "none"},
                {"kind": "weekly", "used_percent": 50, "reset_at": now + 1000, "source": "detected"},
            ]},
        ]}
        self.assertIsNone(uso.selecionar_conta("Codex", store, now))

    def test_uma_disponivel(self):
        now = int(time.time())
        store = {"accounts": [
            {"id": "c1", "agent": "Codex", "active": True, "windows": [
                {"kind": "session_5h", "used_percent": 100, "reset_at": now + 1000, "source": "detected"},
                {"kind": "daily", "used_percent": None, "reset_at": None, "source": "none"},
                {"kind": "weekly", "used_percent": 100, "reset_at": now + 1000, "source": "detected"},
            ]},
            {"id": "c2", "agent": "Codex", "active": False, "windows": [
                {"kind": "session_5h", "used_percent": 10, "reset_at": now + 1000, "source": "detected"},
                {"kind": "daily", "used_percent": None, "reset_at": None, "source": "none"},
                {"kind": "weekly", "used_percent": 50, "reset_at": now + 1000, "source": "detected"},
            ]},
        ]}
        self.assertEqual(uso.selecionar_conta("Codex", store, now), "c2")

    def test_reset_proximo_disponivel(self):
        now = int(time.time())
        store = {"accounts": [
            {"id": "c1", "agent": "Codex", "active": True, "windows": [
                {"kind": "session_5h", "used_percent": 100, "reset_at": now - 1, "source": "detected"},
                {"kind": "daily", "used_percent": None, "reset_at": None, "source": "none"},
                {"kind": "weekly", "used_percent": 100, "reset_at": now - 1, "source": "detected"},
            ]},
        ]}
        self.assertEqual(uso.selecionar_conta("Codex", store, now), "c1")

    def test_informado(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = {"accounts": []}
            c = uso.adicionar_conta(store, "Codex", "manual", "")
            uso.definir_manual(store, c["id"], [
                {"kind": "session_5h", "used_percent": 50, "limit": 100, "reset_at": int(time.time()) + 100},
            ])
            self.assertTrue(store["accounts"][0]["manual"])
            self.assertEqual(store["accounts"][0]["windows"][0]["source"], "informed")


class Formatacao(unittest.TestCase):
    def test_tempo(self):
        self.assertEqual(uso.formatar_duracao(None), "sem dado")
        self.assertEqual(uso.formatar_duracao(3661), "1h 01m")
        self.assertEqual(uso.formatar_duracao(90000), "1d 1h 0m")


if __name__ == "__main__":
    unittest.main()
