"""herdr 外壳（hosts/herdr/weiming_herdr.py）：状态栏的字、什么时候拉起额度桥、改 config.toml。"""
import importlib.util
import sys
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from tests import env  # noqa: F401
import weiming_bridge  # noqa: F401,E402  先导入仓库里的额度桥，免得外壳把打包副本放到 sys.path 前面后用了旧代码

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("weiming_herdr", ROOT / "hosts" / "herdr" / "weiming_herdr.py")
wh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wh)

ENTRY = "  { type = \"command\", command = 'python weiming_herdr.py bar', interval_seconds = 30, timeout_seconds = 60 },"


def iso(seconds_ago=0):
    return (datetime.now().astimezone() - timedelta(seconds=seconds_ago)).isoformat(timespec="seconds")


def status(**kw):
    base = {"running": True, "build": {"sha": "new"}, "runningBuild": {"sha": "new"},
            "webdav": {"configured": True, "providerName": "Koofr", "lastUpload": {"ok": True, "at": iso(120)}},
            "lan": {"listening": True, "port": 4188}, "plugins": []}
    base.update(kw)
    return base


class Summary(unittest.TestCase):
    def test_synced(self):
        s = wh.summarize(status())
        self.assertEqual((s["level"], s["text"]), ("ok", "微明 ✓ 2分钟前同步"))

    def test_rate_limited_is_not_a_config_problem(self):
        s = wh.summarize(status(webdav={"configured": True, "providerName": "Koofr",
                                        "lastUpload": {"ok": False, "http": 429, "reason": "rate", "at": iso()}}))
        self.assertEqual(s["text"], "微明 ⏳ 网盘限流")
        self.assertIn("不是配置问题", s["detail"])

    def test_stopped_and_stale(self):
        self.assertEqual(wh.summarize(status(running=False), user_stopped=True)["level"], "off")
        old = status(webdav={"configured": True, "lastUpload": {"ok": True, "at": iso(3 * 3600)}})
        self.assertEqual(wh.summarize(old)["level"], "warn")

    def test_failing_source_is_a_warning(self):
        s = wh.summarize(status(plugins=[{"id": "codex", "enabled": True, "ok": False}]))
        self.assertEqual(s["level"], "warn")
        self.assertIn("codex", s["detail"])


class Watchdog(unittest.TestCase):
    def test_decisions(self):
        self.assertEqual(wh.decide(status(), {}), "none")
        self.assertEqual(wh.decide(status(running=False), {}), "start")
        self.assertEqual(wh.decide(status(running=False), {"userStopped": True}), "none")
        self.assertEqual(wh.decide(status(runningBuild=None), {}), "upgrade")        # 旧版没有指纹
        self.assertEqual(wh.decide(status(runningBuild={"sha": "x"}), {"upgradeTried": "x"}), "none")  # 只试一次

    def test_backoff_after_failures(self):
        now = time.time()
        state = {"failures": 2, "lastAttemptAt": now - 30}
        self.assertEqual(wh.decide(status(running=False), state, now=now), "wait")    # 第二次失败后等 60 秒
        self.assertEqual(wh.decide(status(running=False), state, first=True, now=now), "start")
        self.assertEqual(wh.decide(status(running=False), {"failures": 2, "lastAttemptAt": now - 61}, now=now), "start")


class Bar(unittest.TestCase):
    MINE = ("onboarding = false\n\n[ui]\n# quota\ntab_bar_right = [\n"
            "  { type = \"command\", command = 'python3 C:\\tools\\x.py', interval_seconds = 30 },\n]\n\n"
            "[[keys.custom]]\ntype = \"plugin_action\"\n")

    def test_adds_into_an_existing_multiline_array_and_removes_cleanly(self):
        new = wh.add_bar(self.MINE, ENTRY)
        lines = new.splitlines()
        i = lines.index("  " + wh.BAR_MARK)
        self.assertEqual(lines[i + 1], ENTRY)
        self.assertEqual(lines[i + 2], "]")
        self.assertIn("x.py", lines[i - 1])
        self.assertIsNone(wh.add_bar(new, ENTRY))                 # 装过了
        self.assertEqual(wh.remove_bar(new), self.MINE)
        self.assertIsNone(wh.remove_bar(self.MINE))

    def test_other_shapes(self):
        self.assertIn("[ui]\ntab_bar_right = [\n  " + wh.BAR_MARK, wh.add_bar("a = 1\n", ENTRY))
        self.assertIn("[ui]\ntab_bar_right = [\n  " + wh.BAR_MARK, wh.add_bar("[ui]\nfoo = 1\n", ENTRY))
        self.assertIn("tab_bar_right = [\n  " + wh.BAR_MARK, wh.add_bar("[ui]\ntab_bar_right = []\n", ENTRY))
        # 写在一行里的非空数组：不改
        self.assertIsNone(wh.add_bar("[ui]\ntab_bar_right = [{ type = \"zoom\" }]\n", ENTRY))
        # 别的表里的 tab_bar_right 不算
        other = "[ui]\nfoo = 1\n\n[other]\ntab_bar_right = [\n]\n"
        self.assertTrue(wh.add_bar(other, ENTRY).startswith("[ui]\ntab_bar_right = [\n"))

    def test_command_runs_in_powershell(self):
        self.assertEqual(wh.bar_command("D:\\Py\\python.exe", "F:\\w\\weiming_herdr.py", True),
                         "D:\\Py\\python.exe F:\\w\\weiming_herdr.py bar")
        self.assertEqual(wh.bar_command("C:\\Program Files\\Py\\python.exe", "F:\\w.py", True),
                         '& "C:\\Program Files\\Py\\python.exe" "F:\\w.py" bar')
        with mock.patch.object(wh.sys, "executable", "D:\\x"):
            self.assertIn("D:\\\\x", wh.bar_entry())  # 写进 TOML 时反斜杠要转义


class English(unittest.TestCase):
    """herdr 没有语言设置：跟随用户选的 > 系统语言。这里用 WEIMING_HOST_LANG 模拟英文环境。"""

    def setUp(self):
        import os
        patcher = mock.patch.dict(os.environ, {"WEIMING_HOST_LANG": "en"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(wh.reset_lang)
        wh.reset_lang()

    def test_summary_in_english(self):
        s = wh.summarize(status())
        self.assertEqual(s["text"], "Foregleam ✓ synced 2m ago")
        self.assertEqual(s["detail"], "Synced to Koofr (2m ago)")
        self.assertEqual(wh.summarize(status(running=False), user_stopped=True)["text"], "Foregleam stopped")

    def test_panel_in_english(self):
        text = wh.render_panel(status(plugins=[{"id": "herdr-history", "ok": True, "records": 1234, "latest": iso()}]), {})
        self.assertIn("Foregleam quota bridge  ✓ synced 2m ago", text)
        self.assertIn("herdr history ledger", text)
        self.assertIn("1,234 records · latest today", text)
        self.assertIn("[g] Language: auto", text)
        self.assertNotRegex(text, "[\u4e00-\u9fff]")  # 没有漏翻的中文


class OldMarks(unittest.TestCase):
    def test_remove_recognises_marks_from_earlier_versions(self):
        for mark in wh.OLD_BAR_MARKS:
            text = "[ui]\ntab_bar_right = [\n  " + mark + "\n" + ENTRY + "\n]\n"
            self.assertIsNone(wh.add_bar(text, ENTRY))           # 旧标记也算装过了
            self.assertEqual(wh.remove_bar(text), "[ui]\ntab_bar_right = [\n]\n")


class Manifest(unittest.TestCase):
    """herdr-plugin.toml：每个平台都有一整套动作和面板，Windows 用 python，macOS / Linux 用 python3。"""

    @unittest.skipIf(sys.version_info < (3, 11), "tomllib 从 Python 3.11 开始才有")
    def test_every_platform_gets_every_entry(self):
        import tomllib
        m = tomllib.loads((ROOT / "hosts" / "herdr" / "herdr-plugin.toml").read_text(encoding="utf-8"))
        for kind in ("actions", "panes"):
            ids = [e["id"] for e in m[kind]]
            self.assertEqual(len(ids), len(set(ids)), kind)
        for plat, py in (("windows", "python"), ("macos", "python3"), ("linux", "python3")):
            mine = {kind: [e for e in m[kind] if plat in e["platforms"]] for kind in ("actions", "panes", "startup")}
            self.assertEqual(len(mine["startup"]), 1, plat)
            self.assertEqual({e["title"] for e in mine["actions"]}, {e["title"] for e in m["actions"]}, plat)
            self.assertEqual(len(mine["panes"]), 1, plat)
            for entry in mine["actions"] + mine["panes"] + mine["startup"]:
                self.assertEqual(entry["command"][0], py, (plat, entry.get("id")))
        self.assertIn("panel", {e["id"] for e in m["panes"]})          # Windows 用户已经绑了 weiming.panel
        self.assertEqual(wh.pane_id(), "panel" if wh.sys.platform == "win32" else "panel-posix")


if __name__ == "__main__":
    unittest.main()
