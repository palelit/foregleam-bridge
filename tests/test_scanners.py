"""内置 usage 插件（移植自 herdr-quota 的测试）和账本去重。"""
import json
import os
import time
import unittest

from tests import env
from tests.helpers import (BASE, LATER, agy_db, agy_gen, assistant, claude_path, context, meta, new_engine, pb,
                           rollout, run_builtin, tokens, write)
from weiming_bridge.builtin import antigravity, codex


class Base(unittest.TestCase):
    def setUp(self):
        self.ledger, self.engine = new_engine()
        self.addCleanup(self.ledger.close)

    def rows(self, tool=None):
        sql = "SELECT id, total FROM records" + (" WHERE tool=?" if tool else "") + " ORDER BY id"
        return self.ledger.db.execute(sql, (tool,) if tool else ()).fetchall()

    def scan(self, *plugins):
        for p in plugins or ("claude-code", "codex", "antigravity"):
            run_builtin(self.engine, p)


class Ledger(Base):
    def rec(self, rid="x:1", total_split=(10, 5, 0, 0), total=None, **extra):
        from weiming_bridge import protocol
        line = {"type": "usage", "id": rid, "ts": "2026-12-01T10:00:00Z", "tool": "t", "model": "m"}
        if total is not None:
            line["total"] = total
        else:
            line.update(dict(zip(("input", "output", "cacheRead", "cacheWrite"), total_split)))
        line.update(extra)
        return protocol.normalize(line)[1]

    def test_bigger_total_wins_either_order(self):
        self.ledger.add_records([self.rec(total_split=(10, 5, 0, 0))], "p")
        self.ledger.add_records([self.rec(total_split=(10, 50, 0, 0))], "p")
        self.ledger.add_records([self.rec(total_split=(10, 20, 0, 0))], "p")
        self.assertEqual(self.rows(), [("x:1", 60)])

    def test_split_replaces_total_only_even_if_smaller(self):
        self.ledger.add_records([self.rec(total=100)], "p")
        self.ledger.add_records([self.rec(total_split=(10, 5, 0, 0))], "p")
        row = self.ledger.db.execute("SELECT input, output, n, total FROM records").fetchone()
        self.assertEqual(row, (10, 5, 0, 15))

    def test_reported_cost_is_kept(self):
        self.ledger.add_records([self.rec(cost=0.5, currency="cny")], "p")
        self.assertEqual(self.ledger.db.execute("SELECT cost, currency FROM records").fetchone(), (0.5, "CNY"))

    def test_version_moves_only_on_change(self):
        v = self.ledger.version
        self.ledger.add_records([self.rec()], "p")
        v2 = self.ledger.version
        self.ledger.add_records([self.rec()], "p")
        self.assertEqual((v2 > v, self.ledger.version), (True, v2))


class ClaudeScan(Base):
    def test_streamed_copies_count_once_at_their_fullest(self):
        write(claude_path(), [assistant("m1", 5), assistant("m1", 50), assistant("m1", 20), assistant("m2", 1)])
        self.scan("claude-code")
        self.assertEqual(self.rows(), [("claude-code:m1", 160), ("claude-code:m2", 111)])

    def test_copy_in_another_session_file_counts_once(self):
        write(claude_path("p/a.jsonl"), [assistant("m1", 5)])
        write(claude_path("p/sub/subagents/b.jsonl"), [assistant("m1", 5), assistant("m9", 5)])
        self.scan("claude-code")
        self.assertEqual(len(self.rows()), 2)

    def test_synthetic_and_broken_lines_are_ignored(self):
        os.makedirs(os.path.dirname(claude_path()), exist_ok=True)
        with open(claude_path(), "w", encoding="utf-8", newline="\n") as fh:
            fh.write('{ broken "usage" "assistant"\n')
            fh.write(json.dumps(assistant("m3", 5, model="<synthetic>")) + "\n")
            fh.write(json.dumps(assistant("m4", 5)) + "\n")
        self.scan("claude-code")
        self.assertEqual([r[0] for r in self.rows()], ["claude-code:m4"])

    def test_incremental_and_partial_last_line(self):
        write(claude_path(), [assistant("m1", 5)])
        with open(claude_path(), "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(assistant("m2", 5))[:30])  # 还在写
        self.scan("claude-code")
        self.assertEqual(len(self.rows()), 1)
        with open(claude_path(), encoding="utf-8", newline="") as fh:
            whole = fh.read()
        with open(claude_path(), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(whole[:whole.index("\n") + 1])
        write(claude_path(), [assistant("m2", 5)], "a")
        self.scan("claude-code")
        self.assertEqual(len(self.rows()), 2)

    def test_ledger_outlives_the_transcript(self):
        write(claude_path(), [assistant("m1", 5)])
        self.scan("claude-code")
        os.remove(claude_path())
        self.scan("claude-code")
        self.assertEqual(len(self.rows()), 1)

    def test_split_and_one_hour_cache_writes_are_kept(self):
        write(claude_path(), [assistant("m1", 5, cache_creation={"ephemeral_5m_input_tokens": 7,
                                                                  "ephemeral_1h_input_tokens": 3}, speed="fast")])
        self.scan("claude-code")
        row = self.ledger.db.execute("SELECT input, cache_read, cache_write, cw1h, output, speed FROM records").fetchone()
        self.assertEqual(row, (10, 100, 10, 3, 5, "fast"))


class CodexScan(Base):
    def test_token_count_uses_last_usage(self):
        write(rollout("a"), [meta("t1"), context(), tokens(100, 100), tokens(150, 50, LATER.format(1))])
        self.scan("codex")
        self.assertEqual(sorted(r[1] for r in self.rows()), [51, 101])

    def test_repeated_total_counts_once(self):
        write(rollout("a"), [meta("t1"), context(), tokens(100, 100), tokens(100, 100, LATER.format(1))])
        self.scan("codex")
        self.assertEqual(len(self.rows()), 1)

    def test_usage_record_is_not_counted_again_by_token_count(self):
        record = {"type": "token_usage_record", "timestamp": LATER.format(0), "payload": {
            "thread_id": "t1", "response_id": "r1", "usage": {"input_tokens": 70, "output_tokens": 3}}}
        write(rollout("a"), [meta("t1"), context(), record, tokens(70, 70, LATER.format(1))])
        self.scan("codex")
        self.assertEqual(self.rows(), [("codex:response:r1", 73)])

    def test_same_response_in_two_rollouts_counts_once(self):
        record = lambda t: {"type": "token_usage_record", "timestamp": LATER.format(0), "payload": {  # noqa: E731
            "thread_id": t, "response_id": "r1", "usage": {"input_tokens": 70, "output_tokens": 3}}}
        write(rollout("a"), [meta("t1"), context(), record("t1")])
        write(rollout("b"), [meta("t2"), context(), record("t2")])
        self.scan("codex")
        self.assertEqual(len(self.rows()), 1)

    def test_fork_does_not_recount_the_parent(self):
        write(rollout("parent"), [meta("p"), context(), tokens(100, 100), tokens(150, 50, LATER.format(1))])
        write(rollout("child"), [meta("c", forked_from_id="p"), context(),
                                 tokens(100, 100, BASE.format(1)), tokens(150, 50, BASE.format(1)),
                                 tokens(170, 20, LATER.format(5))])
        self.scan("codex")
        self.assertEqual(sorted(r[1] for r in self.rows()), [21, 51, 101])

    def test_fork_with_unknown_parent_counts_only_after_the_burst(self):
        write(rollout("child"), [meta("c", forked_from_id="gone"), context(), tokens(100, 100, BASE.format(1)),
                                 tokens(170, 70, LATER.format(5))])
        self.scan("codex")
        self.assertEqual([r[1] for r in self.rows()], [71])

    def test_subagent_prefix_is_skipped_until_its_trigger(self):
        trigger = {"type": "inter_agent_communication", "timestamp": BASE.format(1), "payload": {"trigger_turn": True}}
        write(rollout("sub"), [meta("s", session_id="root"), context(), tokens(100, 100, BASE.format(1)), trigger,
                               tokens(130, 30, LATER.format(5))])
        self.scan("codex")
        self.assertEqual([r[1] for r in self.rows()], [31])

    def test_state_survives_between_scans(self):
        write(rollout("a"), [meta("t1"), context(), tokens(100, 100)])
        self.scan("codex")
        write(rollout("a"), [tokens(100, 100, LATER.format(1)), tokens(160, 60, LATER.format(2))], "a")
        self.scan("codex")
        self.assertEqual(sorted(r[1] for r in self.rows()), [61, 101])

    def test_archived_copy_is_read_once(self):
        lines = [meta("t1"), context(), tokens(100, 100)]
        write(rollout("a"), lines)
        write(os.path.join(os.environ["CODEX_HOME"], "archived_sessions", "rollout-a.jsonl"), lines)
        self.assertEqual(len(codex.files()), 1)

    def test_rewritten_file_is_counted_afresh(self):
        write(rollout("a"), [meta("t1"), context(), tokens(100, 100), tokens(150, 50, LATER.format(1))])
        self.scan("codex")
        write(rollout("a"), [meta("t1"), context(), tokens(40, 40)])
        self.scan("codex")
        self.assertEqual([r[1] for r in self.rows()], [41])

    def test_provider_is_inferred_from_the_model_not_the_tool(self):
        write(rollout("a"), [meta("t1"), context(model="deepseek-v4.1-flash"), tokens(100, 100)])
        self.scan("codex")
        self.assertEqual(self.ledger.db.execute("SELECT provider, model, tier FROM records").fetchone(),
                         (None, "deepseek-v4.1-flash", "standard"))


class Antigravity(Base):
    STEP = 1796713392

    def test_call_is_read_with_step_time_and_api_model_name(self):
        agy_db("c1", [agy_gen("r1", inp=1000, out=200, read=5000)], self.STEP)
        self.scan("antigravity")
        row = self.ledger.db.execute("SELECT id, tool, model, ts, input, cache_read, output, total FROM records").fetchone()
        self.assertEqual(row, ("antigravity:r1", "antigravity", "gemini-4-neon", self.STEP * 1000, 1000, 5000, 200, 6200))

    def test_model_suffixes_map_to_the_api_name(self):
        self.assertEqual(antigravity.model_name("gemini-4-hydrogen-tiered-high"), "gemini-4-hydrogen")
        self.assertEqual(antigravity.model_name("gemini-3.8-flash-n"), "gemini-3.8-flash")
        self.assertEqual(antigravity.model_name("gemini-4-neon"), "gemini-4-neon")
        self.assertEqual(antigravity.model_name("gemini-9-mystery"), "gemini-9-mystery")

    def test_rescan_adds_new_calls_once_and_skips_empty_ones(self):
        agy_db("c1", [agy_gen("r1")], self.STEP)
        self.scan("antigravity")
        empty = pb((1, pb((4, pb((7, "r0"))), (19, ""))))
        time.sleep(0.05)
        agy_db("c1", [agy_gen("r1"), agy_gen("r2"), empty, b"\xff\xff not protobuf"], self.STEP)
        self.scan("antigravity")
        self.assertEqual([r[0] for r in self.rows("antigravity")], ["antigravity:r1", "antigravity:r2"])
        self.scan("antigravity")
        self.assertEqual(len(self.rows("antigravity")), 2)


class HerdrHistory(Base):
    def make_herdr_ledger(self):
        import sqlite3
        path = os.environ["WEIMING_HERDR_LEDGER"]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        con = sqlite3.connect(path)
        con.executescript("""CREATE TABLE records(key TEXT PRIMARY KEY, program TEXT, model TEXT, ts INTEGER, total INTEGER,
            cost REAL, unpriced INTEGER, source TEXT, input INTEGER, cache_read INTEGER, cache_write INTEGER,
            write5m INTEGER, write1h INTEGER, output INTEGER, tier TEXT, speed TEXT, estimated INTEGER)""")
        now = int(time.time() * 1000)
        con.executemany("INSERT INTO records VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [
            ("claude:m1", "claude", "claude-opus-5-5", now, 115, 0.001, 0, r"C:\x\a.jsonl", 10, 100, 0, 0, 0, 5, None, None, 0),
            ("codex:gone", "codex", "gpt-6.2-astra", now, 5000, 0.5, 0, r"C:\x\gone.jsonl", None, None, None, None, None, None, None, None, 1),
            ("agy:r9", "agy", "gemini-4-neon", now, 30, None, 30, r"C:\x\c.db", 10, 0, 0, 0, 0, 20, None, None, 0),
        ])
        con.commit()
        con.close()

    def test_import_maps_ids_and_keeps_prior_costs(self):
        self.make_herdr_ledger()
        self.scan("herdr-history")
        rows = self.ledger.db.execute("SELECT id, tool, n, total, prior_cost, prior_est, origin FROM records ORDER BY id").fetchall()
        self.assertEqual(rows, [("antigravity:r9", "antigravity", 0, 30, None, 0, None),
                                ("claude-code:m1", "claude-code", 0, 115, None, 0, None),
                                ("codex:gone", "codex", 5000, 5000, 0.5, 1, None)])

    def test_own_scan_and_import_dedupe(self):
        self.make_herdr_ledger()
        write(claude_path(), [assistant("m1", 5)])
        self.scan("herdr-history", "claude-code")
        self.assertEqual(self.rows("claude-code"), [("claude-code:m1", 115)])



class ExtraDirs(Base):
    """一个账号一个配置目录：手动添加的目录也读，重复的调用按 id 只算一次。"""

    def setUp(self):
        super().setUp()
        import shutil
        self.extra = os.path.join(env.ROOT, "extra")
        shutil.rmtree(self.extra, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.extra, True)

    def dir(self, *parts):
        path = os.path.join(self.extra, *parts)
        os.makedirs(path, exist_ok=True)
        return path

    def test_added_claude_and_codex_dirs_are_read_and_duplicates_count_once(self):
        from weiming_bridge.builtin import dirs
        work = self.dir("claude-work")
        write(claude_path(), [assistant("m1", 5)])
        write(os.path.join(work, "projects", "p", "b.jsonl"), [assistant("m2", 7), assistant("m1", 5)])
        codex2 = self.dir("codex-2")
        write(os.path.join(codex2, "sessions", "2026", "rollout-z.jsonl"), [meta("t9"), context(), tokens(100, 100)])
        self.assertTrue(dirs.add("claude-code", work)["ok"])
        self.assertTrue(dirs.add("codex", codex2)["ok"])
        self.scan("claude-code", "codex")
        self.assertEqual(sorted(r[1] for r in self.rows("claude-code")), [115, 117])
        self.assertEqual(len(self.rows("codex")), 1)
        self.assertEqual([d["path"] for d in dirs.listing()], [work, codex2])

    def test_add_checks_the_folder(self):
        from weiming_bridge.builtin import dirs
        self.assertEqual(dirs.add("claude-code", os.path.join(self.extra, "nope"))["error"], "bad-dir")
        self.assertEqual(dirs.add("claude-code", self.dir("empty"))["error"], "bad-dir")
        self.assertEqual(dirs.add("gemini-web", self.dir("empty"))["error"], "bad-tool")
        os.makedirs(os.path.join(os.environ["CLAUDE_CONFIG_DIR"], "projects"), exist_ok=True)
        self.assertEqual(dirs.add("claude-code", os.environ["CLAUDE_CONFIG_DIR"])["error"], "default")
        # 选到了 projects 文件夹本身：退到上一层
        work = self.dir("claude-work", "projects")
        added = dirs.add("claude-code", work)
        self.assertTrue(added["ok"])
        self.assertEqual(added["path"], os.path.dirname(work))
        self.assertEqual(dirs.add("claude-code", os.path.dirname(work) + os.sep)["error"], "exists")

    def test_remove_stops_reading_but_keeps_records(self):
        from weiming_bridge.builtin import dirs
        from weiming_bridge.config import load_config
        work = self.dir("claude-work")
        write(os.path.join(work, "projects", "p", "b.jsonl"), [assistant("m2", 7)])
        dirs.add("claude-code", work)
        self.scan("claude-code")
        self.assertEqual(dirs.remove("claude-code", work + "-other")["error"], "not-found")
        self.assertTrue(dirs.remove("claude-code", work)["ok"])
        self.assertNotIn("extraDirs", load_config())
        self.assertEqual(len(self.rows("claude-code")), 1)
        write(os.path.join(work, "projects", "p", "b.jsonl"), [assistant("m3", 9)], "a")
        self.scan("claude-code")
        self.assertEqual(len(self.rows("claude-code")), 1)

    def test_opencode_counts_as_installed_when_only_an_extra_dir_exists(self):
        from weiming_bridge.builtin import dirs, opencode
        self.assertFalse(opencode.available())
        other = self.dir("opencode-2", "storage")
        self.assertTrue(dirs.add("opencode", other)["ok"])  # 选到 storage：退到上一层
        self.assertTrue(opencode.available())


if __name__ == "__main__":
    unittest.main()
