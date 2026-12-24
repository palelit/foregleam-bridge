"""测试用的记录构造（沿用 herdr-quota 测试里的写法）。"""
import json
import os
import sqlite3
from pathlib import Path

from tests import env

BASE = "2026-11-06T12:00:{:02d}.000Z"
LATER = "2026-11-06T12:05:{:02d}.000Z"


def write(path, lines, mode="w"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode, encoding="utf-8", newline="\n") as fh:
        for line in lines:
            fh.write((line if isinstance(line, str) else json.dumps(line)) + "\n")


def claude_path(name="p/a.jsonl"):
    return os.path.join(os.environ["CLAUDE_CONFIG_DIR"], "projects", name)


def assistant(msg_id, output, ts=BASE.format(0), model="claude-opus-5-5", **usage):
    return {"type": "assistant", "timestamp": ts, "sessionId": "s", "cwd": "C:\\Users\\someone\\secret-project",
            "message": {"id": msg_id, "model": model, "content": [{"type": "text", "text": "a private prompt"}],
                        "usage": {"input_tokens": 10, "cache_read_input_tokens": 100, "output_tokens": output, **usage}}}


def meta(thread, ts=BASE.format(0), **extra):
    return {"type": "session_meta", "timestamp": ts, "payload": {"id": thread, **extra}}


def context(ts=BASE.format(1), model="gpt-6-astra"):
    return {"type": "turn_context", "timestamp": ts, "payload": {"model": model}}


def tokens(total, last=None, ts=LATER.format(0)):
    usage = {"input_tokens": total, "output_tokens": 1}
    info = {"total_token_usage": usage}
    if last is not None:
        info["last_token_usage"] = {"input_tokens": last, "output_tokens": 1}
    return {"type": "event_msg", "timestamp": ts, "payload": {"type": "token_count", "info": info}}


def rollout(name):
    return os.path.join(os.environ["CODEX_HOME"], "sessions", "2026", f"rollout-{name}.jsonl")


def pb_varint(n):
    out = bytearray()
    while True:
        out.append((n & 0x7F) | (0x80 if n > 0x7F else 0))
        n >>= 7
        if not n:
            return bytes(out)


def pb(*fields):
    out = b""
    for number, value in fields:
        if isinstance(value, int):
            out += pb_varint(number << 3) + pb_varint(value)
        else:
            value = value.encode() if isinstance(value, str) else value
            out += pb_varint(number << 3 | 2) + pb_varint(len(value)) + value
    return out


def agy_gen(response_id, model="gemini-4-neon-r", step=1, inp=1000, out=200, read=5000, write=0):
    usage = pb((1, 1535), (2, inp), (3, out), *([(4, write)] if write else []), (5, read), (7, response_id),
               (9, out // 2), (10, out - out // 2))
    entries = [pb((1, "last_step_index"), (2, str(step))), pb((1, "request_id"), (2, "req-" + response_id))]
    return pb((1, pb((4, usage), (19, model), *[(20, e) for e in entries], (21, "Gemini 4 Neon (XHigh)"))))


def agy_db(name, gens, step_time):
    path = os.path.join(os.environ["WEIMING_AGY_HOME"], "conversations", name + ".db")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = sqlite3.connect(path)
    con.executescript("CREATE TABLE IF NOT EXISTS steps(idx INTEGER PRIMARY KEY, metadata BLOB);"
                      "CREATE TABLE IF NOT EXISTS gen_metadata(idx INTEGER PRIMARY KEY, data BLOB, size INTEGER)")
    con.execute("INSERT OR REPLACE INTO steps VALUES(1, ?)", (pb((1, pb((1, step_time), (2, 5)))),))
    for i, blob in enumerate(gens):
        con.execute("INSERT OR REPLACE INTO gen_metadata VALUES(?, ?, ?)", (i, blob, len(blob)))
    con.commit()
    con.close()
    return path


def home() -> Path:
    return Path(os.environ["WEIMING_HOME"])


def new_engine(include_builtins=True):
    from weiming_bridge.ledger import Ledger
    from weiming_bridge.plugins import Engine
    env.reset()
    ledger = Ledger(home() / "ledger.sqlite")
    return ledger, Engine(ledger, home(), include_builtins=include_builtins)


def run_builtin(engine, plugin_id):
    from weiming_bridge.builtin import builtins
    from weiming_bridge.plugins import Plugin
    b = next(x for x in builtins() if x.id == plugin_id)
    ok = engine.run_plugin(Plugin(b.id, b.name, b.provides, b.interval, "builtin", b.tools, b.run, b.available))
    assert ok, engine.ledger.plugin_runs()
