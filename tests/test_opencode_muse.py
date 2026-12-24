"""内置 usage 插件 opencode、muse：用照着真实格式造的样例（不需要装这两个 agent）。"""
import json
import os
import sqlite3
import time
import unittest

from tests import env
from tests.helpers import new_engine, run_builtin, write
from weiming_bridge.builtin import muse, opencode

T0 = 1797565000000  # 2026-12-18 毫秒


def oc_db(name="opencode.db"):
    os.makedirs(env.PATHS["WEIMING_OPENCODE_HOME"], exist_ok=True)
    con = sqlite3.connect(os.path.join(env.PATHS["WEIMING_OPENCODE_HOME"], name))
    con.execute("CREATE TABLE IF NOT EXISTS session_message (id text PRIMARY KEY, session_id text, type text, seq integer, "
                "time_created integer, time_updated integer, data text)")
    con.execute("CREATE TABLE IF NOT EXISTS message (id text PRIMARY KEY, session_id text, time_created integer, "
                "time_updated integer, data text)")
    return con


def v2(con, mid, kind="assistant", updated=T0, tokens=None, cost=0, model="claude-sonnet-5-5", provider="anthropic"):
    data = {"time": {"created": T0, "completed": T0 + 900}, "agent": "build", "content": [{"text": "private"}],
            "model": {"providerID": provider, "id": model, "variant": "default"}}
    if tokens is not None:
        data.update(tokens=tokens, cost=cost, finish="stop")
    con.execute("INSERT OR REPLACE INTO session_message VALUES(?,?,?,?,?,?,?)",
                (mid, "ses_1", kind, 1, T0, updated, json.dumps(data)))
    con.commit()


def toks(inp=100, out=20, reasoning=5, read=1000, write_=50):
    return {"input": inp, "output": out, "reasoning": reasoning, "cache": {"read": read, "write": write_}}


class OpenCode(unittest.TestCase):
    def setUp(self):
        self.ledger, self.engine = new_engine()
        self.addCleanup(self.ledger.close)

    def rows(self):
        return self.ledger.db.execute("SELECT id, provider, model, ts, input, cache_read, cache_write, output, cost "
                                      "FROM records WHERE tool='opencode' ORDER BY id").fetchall()

    def scan(self):
        run_builtin(self.engine, "opencode")

    def test_new_format_assistant_turns(self):
        con = oc_db()
        v2(con, "msg_a", tokens=toks(), cost=0.0123)
        v2(con, "msg_err")                              # 报错的调用没有 tokens
        v2(con, "msg_u", kind="user", tokens=toks())    # 用户消息不算
        con.close()
        self.scan()
        self.assertEqual(self.rows(), [("opencode:msg_a", "anthropic", "claude-sonnet-5-5", T0, 100, 1000, 50, 25, 0.0123)])

    def test_zero_cost_is_left_to_the_price_table(self):
        con = oc_db()
        v2(con, "msg_a", tokens=toks(), cost=0)
        con.close()
        self.scan()
        self.assertIsNone(self.rows()[0][-1])

    def test_same_message_in_old_table_and_json_counts_once(self):
        con = oc_db()
        v2(con, "msg_a", tokens=toks())
        legacy = {"id": "msg_a", "role": "assistant", "providerID": "anthropic", "modelID": "claude-sonnet-5-5",
                  "time": {"created": T0}, "tokens": toks(), "cost": 0}
        con.execute("INSERT INTO message VALUES(?,?,?,?,?)", ("msg_a", "ses_1", T0, T0, json.dumps(legacy)))
        con.commit()
        con.close()
        path = os.path.join(env.PATHS["WEIMING_OPENCODE_HOME"], "storage", "message", "ses_1", "msg_a.json")
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(legacy, fh)
        self.scan()
        self.assertEqual([r[0] for r in self.rows()], ["opencode:msg_a"])

    def test_updates_and_new_rows_are_picked_up_incrementally(self):
        con = oc_db()
        v2(con, "msg_a", tokens=toks(out=1, reasoning=0))
        self.scan()
        time.sleep(0.05)
        v2(con, "msg_a", updated=T0 + 5000, tokens=toks(out=300, reasoning=0))  # 流式补全
        v2(con, "msg_b", updated=T0 + 6000, tokens=toks())
        self.scan()
        self.assertEqual([(r[0], r[7]) for r in self.rows()], [("opencode:msg_a", 300), ("opencode:msg_b", 25)])
        self.scan()  # 没变化：不重复
        self.assertEqual(len(self.rows()), 2)
        con.close()

    def test_preview_channel_database_is_read_too(self):
        con = oc_db("opencode-beta.db")
        v2(con, "msg_c", tokens=toks())
        con.close()
        self.scan()
        self.assertEqual([r[0] for r in self.rows()], ["opencode:msg_c"])

    def test_available_only_when_installed(self):
        self.assertFalse(opencode.available())
        oc_db().close()
        self.assertTrue(opencode.available())


US = 1797565000000000  # 微秒


def mline(kind, record=None, event=None, at=US, as_text=False):
    payload = {"record": record} if record is not None else {"event": event}
    return {"payload_type": kind, "recorded_at": at, "payload": json.dumps(payload) if as_text else payload}


def completed(at, inp=1200, cached=1000, out=80, reasoning=30, model=None):
    event = {"kind": "model_completed", "usage": {"input_tokens": inp, "cached_tokens": cached, "output_tokens": out,
                                                  "reasoning_tokens": reasoning}}
    if model:
        event["model"] = model
    return mline("runtime.session", event=event, at=at)


class Muse(unittest.TestCase):
    SID = "0193f6c2-1111-7abc-8def-0123456789ab"

    def setUp(self):
        self.ledger, self.engine = new_engine()
        self.addCleanup(self.ledger.close)
        self.dir = os.path.join(env.PATHS["WEIMING_MUSE_SESSIONS"], "2026", "12", "18", self.SID)

    def rows(self):
        return self.ledger.db.execute("SELECT id, model, ts, input, cache_read, output FROM records "
                                      "WHERE tool='muse' ORDER BY ts").fetchall()

    def scan(self):
        run_builtin(self.engine, "muse")

    def test_model_completed_events_with_current_model(self):
        write(os.path.join(self.dir, "session.jsonl"), [
            mline("runtime.session.metadata", record={"model_id": "muse-spark", "workspace_root": "/secret"}, as_text=True),
            {"payload_type": "runtime.session", "recorded_at": US, "payload": {"event": {"kind": "text", "text": "hi"}}},
            completed(US + 1000),
            mline("runtime.model_reconfigure.completed", record={"effective": {"model_id": "muse-spark-pro"}}, at=US + 2000),
            completed(US + 3000, inp=10, cached=0, out=5, reasoning=0),
            completed(US + 4000, model="muse-lite", inp=7, cached=0, out=1, reasoning=0),
        ])
        self.scan()
        rows = self.rows()
        self.assertEqual(rows[0][1:], ("muse-spark", (US + 1000) // 1000, 200, 1000, 80))
        self.assertEqual([r[1] for r in rows], ["muse-spark", "muse-spark-pro", "muse-lite"])

    def test_children_wrapper_and_subagent_copy_count_once(self):
        event = completed(US + 1000)
        write(os.path.join(self.dir, "session.jsonl"),
              [{"children": [{"record_json": json.dumps(event)}, {"record_json": {"payload_type": "x"}}]}])
        write(os.path.join(self.dir, "subagent", "sub-1", "session.jsonl"), [event, completed(US + 9000)])
        self.scan()
        self.assertEqual(len(self.rows()), 2)

    def test_incremental_with_partial_last_line_and_model_kept(self):
        path = os.path.join(self.dir, "session.jsonl")
        write(path, [mline("run.model.configured", record={"model_id": "muse-spark"}), completed(US + 1000)])
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(completed(US + 2000))[:40])
        self.scan()
        self.assertEqual(len(self.rows()), 1)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            for line in (mline("run.model.configured", record={"model_id": "muse-spark"}), completed(US + 1000),
                         completed(US + 2000)):
                fh.write(json.dumps(line) + "\n")
        self.scan()
        self.assertEqual([r[1] for r in self.rows()], ["muse-spark", "muse-spark"])

    def test_available_only_when_installed(self):
        self.assertFalse(muse.available())
        os.makedirs(self.dir)
        self.assertTrue(muse.available())


if __name__ == "__main__":
    unittest.main()
