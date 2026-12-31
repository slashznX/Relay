import json
import tempfile
import unittest
from pathlib import Path

from assistente.estudio import tokens


class TokenBasico(unittest.TestCase):
    def test_today_week_total(self):
        r = [{"day": "2026-12-28", "model": "m", "prompt_tokens": 10, "completion_tokens": 5,
              "cache_tokens": 0, "tok_per_s": 1.0}]
        self.assertEqual(tokens.today_tokens(r, "2026-12-28"), 15)
        self.assertEqual(tokens.week_tokens(r, "2026-12-28"), 15)
        self.assertEqual(tokens.total_tokens(r), 15)

    def test_dia_sem_dado(self):
        r = []
        self.assertEqual(tokens.today_tokens(r, "2026-12-28"), 0)
        self.assertIsNone(tokens.last_tok_s(r))
        self.assertIsNone(tokens.cache_hit(r))

    def test_streak_quebrado(self):
        r = [
            {"day": "2026-12-28", "prompt_tokens": 1, "completion_tokens": 0},
            {"day": "2026-12-26", "prompt_tokens": 1, "completion_tokens": 0},
        ]
        days, seq = tokens.streak(r, "2026-12-28")
        self.assertEqual(days, 2)
        self.assertEqual(seq, 1)

    def test_cache_ausente(self):
        r = [{"day": "2026-12-28", "prompt_tokens": 10, "cache_tokens": 0}]
        self.assertEqual(tokens.cache_hit(r), 0.0)
        self.assertIsNone(tokens.cache_hit([]))

    def test_agregacao_modelo(self):
        r = [
            {"day": "d", "model": "a", "prompt_tokens": 10, "completion_tokens": 5, "tok_per_s": 10.0},
            {"day": "d", "model": "b", "prompt_tokens": 2, "completion_tokens": 1, "tok_per_s": 5.0},
            {"day": "d", "model": "a", "prompt_tokens": 5, "completion_tokens": 2, "tok_per_s": 20.0},
        ]
        m = tokens.aggregate_models(r)
        self.assertEqual(m[0]["model"], "a")
        self.assertEqual(m[0]["tokens"], 22)
        self.assertEqual(m[1]["tokens"], 3)

    def test_last_84_days(self):
        days = tokens.last_84_days("2026-12-28")
        self.assertEqual(len(days), 84)
        self.assertEqual(days[-1], "2026-12-28")

    def test_io_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "uso-tokens.json"
            tokens.append_record(path, {"day": "2026-12-28", "model": "m", "prompt_tokens": 1})
            v = tokens.load_records(path)
            self.assertEqual(len(v), 1)


if __name__ == "__main__":
    unittest.main()
