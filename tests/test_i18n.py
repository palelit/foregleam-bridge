"""界面语言：用户设置 > 宿主语言（WEIMING_HOST_LANG）> 系统语言；zh 开头的算中文。"""
import os
import unittest
from unittest import mock

from tests import env
from weiming_bridge import i18n
from weiming_bridge.builtin import dirs
from weiming_bridge.config import load_config


class Lang(unittest.TestCase):
    def setUp(self):
        env.reset()
        self.addCleanup(env.reset)

    def test_normalize(self):
        for tag, want in [("zh_CN", "zh"), ("zh-Hans-CN", "zh"), ("zh-TW", "zh"), ("en-US", "en"), ("fr", "en"),
                          ("", None), (None, None), ("C", None), ("auto", None)]:
            self.assertEqual(i18n.normalize(tag), want, tag)

    def test_order(self):
        with mock.patch.dict(os.environ, {"WEIMING_HOST_LANG": "en-US"}):
            self.assertEqual(i18n.L("中", "en"), "en")
            self.assertEqual(i18n.set_lang("zh")["effective"], "zh")   # 用户选的优先
            self.assertEqual(i18n.L("中", "en"), "中")
            self.assertEqual(i18n.set_lang("auto")["effective"], "en")
            self.assertNotIn("lang", load_config())
        with mock.patch.dict(os.environ, {"WEIMING_HOST_LANG": ""}), mock.patch.object(i18n, "_system_cache", "en"):
            self.assertEqual(i18n.current(), "en")                    # 没有宿主语言：看系统
        self.assertFalse(i18n.set_lang("fr")["ok"])

    def test_messages_follow_the_language(self):
        with mock.patch.dict(os.environ, {"WEIMING_HOST_LANG": "en"}):
            self.assertEqual(dirs.add("claude-code", "/nope/nowhere")["message"], "This folder does not exist")
            self.assertEqual(dirs.tools()[2]["name"], "Gemini (Antigravity CLI)")
        self.assertEqual(dirs.add("claude-code", "/nope/nowhere")["message"], "这个目录不存在")


if __name__ == "__main__":
    unittest.main()
