import json
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path


def today_string():
    return date.today().isoformat()


def load_records(path):
    p = Path(path)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return data


def append_record(path, record):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    records = load_records(p)
    records.append(record)
    p.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")


def total_tokens(records):
    return sum((r.get("prompt_tokens", 0) + r.get("completion_tokens", 0)) for r in records)


def today_tokens(records, today):
    return sum((r.get("prompt_tokens", 0) + r.get("completion_tokens", 0)) for r in records if r.get("day") == today)


def week_tokens(records, today):
    try:
        y, m, d = (int(x) for x in today.split("-"))
        base = date(y, m, d)
    except ValueError:
        return 0
    out = 0
    for r in records:
        try:
            ry, rm, rd = (int(x) for x in r.get("day", "").split("-"))
            rdate = date(ry, rm, rd)
        except ValueError:
            continue
        if base - timedelta(days=6) <= rdate <= base:
            out += r.get("prompt_tokens", 0) + r.get("completion_tokens", 0)
    return out


def last_tok_s(records):
    for r in reversed(records):
        v = r.get("tok_per_s")
        if v is not None:
            return v
    return None


def cache_hit(records):
    prompt = sum(r.get("prompt_tokens", 0) for r in records)
    cache = sum(r.get("cache_tokens", 0) for r in records)
    if prompt == 0:
        return None
    return cache / prompt * 100.0


def streak(records, today):
    days = set()
    for r in records:
        if (r.get("prompt_tokens", 0) + r.get("completion_tokens", 0)) > 0:
            days.add(r.get("day"))
    try:
        y, m, d = (int(x) for x in today.split("-"))
        base = date(y, m, d)
    except ValueError:
        return (len(days), 0)
    seq = 0
    cur = base
    while cur.isoformat() in days:
        seq += 1
        cur = cur - timedelta(days=1)
    return (len(days), seq)


def aggregate_models(records):
    agg = defaultdict(lambda: {"tokens": 0, "ts_sum": 0.0, "n": 0})
    for r in records:
        model = r.get("model", "")
        toks = r.get("prompt_tokens", 0) + r.get("completion_tokens", 0)
        agg[model]["tokens"] += toks
        ts = r.get("tok_per_s")
        if ts is not None:
            agg[model]["ts_sum"] += ts
            agg[model]["n"] += 1
    total = sum(v["tokens"] for v in agg.values())
    out = []
    for model, v in agg.items():
        out.append({
            "model": model,
            "tokens": v["tokens"],
            "pct": (v["tokens"] / total * 100.0) if total else 0.0,
            "tok_s": (v["ts_sum"] / v["n"]) if v["n"] else 0.0,
            "requests": v["n"],
        })
    out.sort(key=lambda x: x["tokens"], reverse=True)
    return out


def last_84_days(today):
    try:
        y, m, d = (int(x) for x in today.split("-"))
        base = date(y, m, d)
    except ValueError:
        return []
    out = []
    for i in range(83, -1, -1):
        out.append((base - timedelta(days=i)).isoformat())
    return out
