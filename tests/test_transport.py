"""局域网接口、坚果云推送（本地假 WebDAV），以及外壳命令 start / status / watchdog / stop / pair 的端到端往返。"""
import base64
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from tests import env
from tests.helpers import home, new_engine
from tests.mock_webdav import MockDav
from weiming_bridge import config, payload, protocol, service, transport

TOOLS = env.TOOLS
ENTRY = os.path.join(TOOLS, "quota_bridge.py")


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def get(url, token=None):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if token else {})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def usage(rid, output=5):
    return protocol.normalize({"type": "usage", "id": rid, "ts": time.time(), "tool": "codex", "model": "gpt-6.2-sol",
                               "input": 100, "output": output})


class Lan(unittest.TestCase):
    def setUp(self):
        env.reset()
        self.key = secrets.token_bytes(32)
        self.svc = service.Service({"token": "246810", "key": b64(self.key)}, home(), include_builtins=False)
        self.addCleanup(self.svc.ledger.close)
        self.svc.engine.ingest([usage("a")], "test")
        self.server = service.serve_lan(0, "246810", self.svc.blob, host="127.0.0.1")
        self.port = self.server.server_address[1]
        import threading
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def test_ping_needs_no_token(self):
        code, body = get(self.url("/v1/ping"))
        self.assertEqual((code, json.loads(body)["v2"]), (200, True))

    def test_v2_payload_needs_the_pairing_code_and_decrypts(self):
        self.assertEqual(get(self.url("/v2/payload"))[0], 401)
        self.assertEqual(get(self.url("/v2/payload"), "000000")[0], 401)
        code, blob = get(self.url("/v2/payload"), "246810")
        self.assertEqual(code, 200)
        body = payload.decode(blob, self.key)
        self.assertEqual(body["v"], 2)
        self.assertEqual(body["models"][0]["id"], "gpt-6.2-sol")

    def test_v1_quota_still_served(self):
        code, body = get(self.url("/v1/quota"), "246810")
        self.assertEqual((code, json.loads(body)["version"]), (200, 1))

    def test_no_key_means_503(self):
        self.svc.cfg.pop("key")
        self.assertEqual(get(self.url("/v2/payload"), "246810")[0], 503)


class WebDav(unittest.TestCase):
    def setUp(self):
        env.reset()
        self.dav = MockDav()
        self.addCleanup(self.dav.close)
        self.key = secrets.token_bytes(32)
        cfg = {"token": "1", "key": b64(self.key),
               "dav": {"base": self.dav.base, "user": self.dav.user, "password": self.dav.password, "path": "weiming/quota.bin"}}
        self.svc = service.Service(cfg, home(), include_builtins=False)
        self.addCleanup(self.svc.ledger.close)

    def remote(self):
        return payload.decode(self.dav.files["/dav/weiming/quota.bin"], self.key)

    def test_push_round_trip_only_on_change_and_heartbeat(self):
        self.svc.engine.ingest([usage("a")], "test")
        self.assertTrue(self.svc.push_once())
        self.assertIn(("MKCOL", "/dav/weiming/"), self.dav.log)  # 文件夹不存在时先建
        first = self.remote()
        self.assertEqual(first["usage"]["days"][-1]["rows"][0]["out"], 5)
        self.assertTrue(self.svc.push_once())
        self.assertEqual(len(self.dav.puts()), 2)  # 第一次 409 + 重试，之后没变化不传
        self.svc.engine.ingest([usage("a", output=50)], "test")  # 同 id 更完整：有变化
        self.svc.push_once()
        self.assertEqual(len(self.dav.puts()), 3)
        self.assertEqual(self.remote()["usage"]["days"][-1]["rows"][0]["out"], 50)
        self.svc._last_upload -= service.HEARTBEAT_UPLOAD + 1  # 30 分钟没传：心跳
        self.svc.push_once()
        self.assertEqual(len(self.dav.puts()), 4)
        upload = json.loads(self.svc.ledger.meta("upload"))
        self.assertEqual((upload["ok"], upload["format"]), (True, "v2"))

    def test_plugin_run_times_alone_do_not_trigger_upload(self):
        self.svc.engine.ingest([usage("a")], "test")
        self.svc.ledger.save_run("test", True, int(time.time() * 1000), None, "x", "external")
        self.svc.push_once()
        self.svc.ledger.save_run("test", True, int(time.time() * 1000) + 65000, None, "x", "external")
        self.svc.payload(max_age=0)
        self.svc.push_once()
        self.assertEqual(len(self.dav.puts()), 2)

    def test_wrong_password_is_reported(self):
        self.svc.cfg["dav"]["password"] = "nope"
        self.assertFalse(self.svc.push_once())
        self.assertEqual(json.loads(self.svc.ledger.meta("upload"))["code"], 401)

    def test_plugin_totals_count_the_whole_ledger(self):
        self.svc.engine.ingest([usage("a"), usage("b"), usage("a", output=50)], "test")  # a 去重
        totals = self.svc.ledger.plugin_totals()["test"]
        self.assertEqual(totals["records"], 2)
        self.assertIsInstance(totals["latest"], int)
        # 同一工具的记录由别的插件（如 herdr 历史账本）先导入：工具同名的插件按工具算
        self.svc.engine.ingest([usage("c")], "history")
        tool = "codex"  # usage() 造的都是 codex 的记录
        self.svc.engine.ingest([usage("d")], tool)
        totals = self.svc.ledger.plugin_totals()
        self.assertEqual(totals[tool]["records"], 4)
        self.assertEqual(totals["history"]["records"], 1)

    def test_manual_sync_and_timer_upload_never_overlap(self):
        """「立即同步」撞上定时上传：两次 PUT 要排队，不然网盘回 423 Locked。"""
        import threading
        from unittest import mock
        self.svc.engine.ingest([usage("a")], "test")
        active, overlaps, real_put = [0], [0], service.dav_put

        def slow_put(*args, **kwargs):
            active[0] += 1
            overlaps[0] = max(overlaps[0], active[0])
            time.sleep(0.3)
            try:
                return real_put(*args, **kwargs)
            finally:
                active[0] -= 1

        with mock.patch.object(service, "dav_put", slow_put):
            threads = [threading.Thread(target=self.svc.push_once, kwargs={"force": True}) for _ in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(overlaps[0], 1)
        self.assertTrue(json.loads(self.svc.ledger.meta("upload"))["ok"])

    def test_v1_format_for_old_apps(self):
        self.svc.dav_format = "v1"
        self.assertTrue(self.svc.push_once())
        self.assertEqual(self.remote()["version"], 1)


class RateLimit(unittest.TestCase):
    """网盘限流（HTTP 429）：认出来、退避、不当成配置错误。"""

    def setUp(self):
        env.reset()
        self.dav = MockDav()
        self.addCleanup(self.dav.close)
        self.home = home()
        self.cfg = {"token": "1", "key": b64(secrets.token_bytes(32)),
                    "dav": {"base": self.dav.base, "user": self.dav.user, "password": self.dav.password,
                            "path": "weiming/quota.dat"}}
        self.svc = service.Service(self.cfg, self.home, include_builtins=False)
        self.addCleanup(self.svc.ledger.close)
        self.svc.engine.ingest([usage("a")], "test")

    def upload(self):
        return json.loads(self.svc.ledger.meta("upload"))

    def test_retry_after_is_honoured_and_explained(self):
        self.dav.limited = "1800"
        before = time.time()
        self.assertFalse(self.svc.push_once())
        up = self.upload()
        self.assertEqual((up["code"], up["reason"]), (429, "rate"))
        self.assertAlmostEqual(up["retryAt"] / 1000, before + 1800, delta=5)
        view = service._upload_view(up)
        self.assertEqual(view["reason"], "rate")
        self.assertIn("不是配置问题", view["message"])
        puts = len(self.dav.puts())
        self.assertFalse(self.svc.push_once())             # 退避期内不再请求
        self.assertFalse(self.svc.push_once(force=True))   # 手动同步也不请求，只记一笔
        self.assertEqual(len(self.dav.puts()), puts)
        self.assertTrue(self.upload()["skipped"])
        self.dav.limited = None
        self.svc._retry_at = 0.0                           # 时间到了
        self.assertTrue(self.svc.push_once())
        self.assertEqual((self.svc._rate_strikes, self.upload()["reason"]), (0, None))

    def test_backoff_grows_without_retry_after(self):
        self.dav.limited = ""
        waits = []
        for _ in range(4):
            start = time.time()
            self.svc._retry_at = 0.0
            self.svc.push_once()
            waits.append(round((self.svc._retry_at - start) / 60))
        self.assertEqual(waits, [10, 20, 40, 60])

    def test_backoff_survives_restart(self):
        self.dav.limited = "900"
        self.svc.push_once()
        again = service.Service(dict(self.cfg), self.home, include_builtins=False)
        self.addCleanup(again.ledger.close)
        self.assertGreater(again._retry_at, time.time() + 800)

    def test_wrong_password_is_not_called_rate_limit(self):
        self.svc.cfg["dav"]["password"] = "nope"
        self.svc.push_once()
        view = service._upload_view(self.upload())
        self.assertEqual(view["reason"], "auth")
        self.assertEqual(self.svc._retry_at, 0.0)

    def test_wrong_password_pauses_automatic_uploads(self):
        """密码被拒后定时上传不再请求（一直用错密码试，Koofr 会把整个账号限流），手动同步照常试；
        重启后接着停着；改好配置就恢复。"""
        self.svc.cfg["dav"]["password"] = "nope"
        self.assertFalse(self.svc.push_once())
        puts = len(self.dav.puts())
        for _ in range(3):
            self.assertFalse(self.svc.push_once())        # 定时上传：不发请求
        self.assertEqual(len(self.dav.puts()), puts)
        again = service.Service(json.loads(json.dumps(self.svc.cfg)), self.home, include_builtins=False)
        self.addCleanup(again.ledger.close)
        self.assertTrue(again._auth_failed)                # 重启后接着停着
        self.assertFalse(self.svc.push_once(force=True))   # 手动同步：照常试一次
        self.assertEqual(len(self.dav.puts()), puts + 1)
        self.svc.cfg["dav"]["password"] = self.dav.password  # 改好了：手动同步成功后自动上传恢复
        self.assertTrue(self.svc.push_once(force=True))
        self.assertFalse(self.svc._auth_failed)
        fixed = service.Service(json.loads(json.dumps(self.svc.cfg)), self.home, include_builtins=False)
        self.addCleanup(fixed.ledger.close)
        self.assertFalse(fixed._auth_failed)

    def test_parse_retry_after(self):
        from email.utils import formatdate
        from weiming_bridge.transport import parse_retry_after
        now = time.time()
        self.assertEqual(parse_retry_after("120"), 120.0)
        self.assertAlmostEqual(parse_retry_after(formatdate(now + 300, usegmt=True), now), 300, delta=2)
        self.assertIsNone(parse_retry_after("soon"))
        self.assertIsNone(parse_retry_after(None))


class Providers(unittest.TestCase):
    def test_builtin_and_custom_bases(self):
        from weiming_bridge.transport import KOOFR, JIANGUOYUN, provider_of, resolve_base
        self.assertEqual(resolve_base("koofr", ""), (KOOFR, "Koofr"))
        self.assertEqual(resolve_base(None, ""), (KOOFR, "Koofr"))  # 默认 Koofr：大陆也能用，开应用密码不用装客户端
        self.assertEqual(resolve_base("custom", "https://dav.example.org/remote")[0], "https://dav.example.org/remote/")
        self.assertIsNone(resolve_base("custom", "http://dav.example.org/")[0])  # 明文 http 不收
        self.assertEqual(provider_of("https://app.koofr.net/dav/Koofr"), ("koofr", "Koofr"))
        self.assertEqual(provider_of(JIANGUOYUN), ("jianguoyun", "坚果云"))
        self.assertEqual(provider_of("https://dav.example.org/x/"), ("custom", "dav.example.org"))

    def test_setup_rejects_bad_custom_url_without_network(self):
        r = service.setup_webdav_from({"provider": "custom", "base": "ftp://x", "user": "u", "password": "p"}, None, "a/b")
        self.assertFalse(r["ok"])
        self.assertEqual(r["error"], "bad-url")


class Commands(unittest.TestCase):
    """真的起一个后台进程（临时目录、临时端口、假 WebDAV），不碰正在运行的旧额度桥。"""

    def setUp(self):
        env.reset()
        self.dav = MockDav()
        self.addCleanup(self.dav.close)
        self.key = secrets.token_bytes(32)
        self.port = free_port()
        cfg = {"token": "135790", "key": b64(self.key),
               "dav": {"base": self.dav.base, "user": self.dav.user, "password": self.dav.password, "path": "w/q.bin"}}
        with open(os.environ["WEIMING_BRIDGE_CONFIG"], "w", encoding="utf-8") as fh:
            json.dump(cfg, fh)
        self.addCleanup(self.cli, "stop")

    def cli(self, *args, stdin=None):
        out = subprocess.run([sys.executable, "-I", ENTRY, *args, "--json", "--port", str(self.port), "--interval", "10"],
                             capture_output=True, timeout=120, input=stdin,
                             env=dict(os.environ, PYTHONIOENCODING="utf-8", WEIMING_DAV_BASE=self.dav.base))
        return json.loads(out.stdout.decode("utf-8")) if out.stdout.strip() else {"stderr": out.stderr.decode("utf-8", "replace")}

    def test_start_status_watchdog_stop(self):
        self.assertFalse(self.cli("status")["running"])
        started = self.cli("start")
        self.assertTrue(started["ok"] and started["started"], started)
        self.assertFalse(self.cli("start")["started"])  # 已在跑：不重复启动
        self.assertFalse(self.cli("watchdog")["started"])
        deadline = time.time() + 30
        while "/dav/w/q.bin" not in self.dav.files and time.time() < deadline:
            time.sleep(0.3)
        self.assertEqual(payload.decode(self.dav.files["/dav/w/q.bin"], self.key)["v"], 2)
        code, blob = get(f"http://127.0.0.1:{self.port}/v2/payload", "135790")
        self.assertEqual((code, payload.decode(blob, self.key)["v"]), (200, 2))
        status = self.cli("status")
        self.assertTrue(status["running"])
        self.assertTrue(status["webdav"]["configured"])
        self.assertTrue(status["lan"]["listening"])
        self.assertIn("claude-code", [p["id"] for p in status["plugins"]])
        text = json.dumps(status)
        for secret in (self.dav.password, b64(self.key), "135790", self.dav.user):
            self.assertNotIn(secret, text)
        deadline = time.time() + 15
        while not status["webdav"]["lastUpload"] and time.time() < deadline:
            time.sleep(0.3)
            status = self.cli("status")
        self.assertTrue(status["webdav"]["lastUpload"]["ok"])
        stopped = self.cli("stop")
        self.assertTrue(stopped["stopped"], stopped)
        self.assertFalse(self.cli("status")["running"])
        rewoken = self.cli("watchdog")  # 不在跑：拉起
        self.assertTrue(rewoken["started"], rewoken)
        self.assertTrue(self.cli("stop")["stopped"])

    def test_lan_server_does_not_look_up_the_host_name(self):
        with mock.patch.object(socket, "getfqdn", side_effect=AssertionError("不该反查主机名")):
            server = transport.serve_lan(0, "135790", host="127.0.0.1")
        server.server_close()

    def test_lan_ips_gives_up_on_a_slow_host_name(self):
        with mock.patch.object(socket, "getaddrinfo", side_effect=lambda *a, **k: time.sleep(5) or []):
            began = time.time()
            config.lan_ips()
        self.assertLess(time.time() - began, 3)

    def test_outside_command_carries_settings(self):
        cmd = service._outside_command(Path("h&m"), "run", {"WEIMING_BRIDGE_CONFIG": "a b.json", "PATH": "x", "WEIMING_X": 'a"b'})
        self.assertIn('set "WEIMING_BRIDGE_CONFIG=a b.json"&& ', cmd)
        self.assertIn('set "WEIMING_HOME=h&m"&& ', cmd)
        self.assertNotIn("PATH=", cmd)
        self.assertNotIn("WEIMING_X", cmd)  # 带引号的值会打乱整条命令，不传
        self.assertTrue(cmd.endswith('&& run"'))

    @unittest.skipUnless(sys.platform == "win32", "只有 Windows 有作业对象")
    def test_start_outside_the_job_uses_the_same_config(self):
        home = Path(os.environ["WEIMING_HOME"])
        with mock.patch.dict(os.environ, {"WEIMING_DAV_BASE": self.dav.base}):
            result = service._spawn_outside_job(home, Path(ENTRY), ["--port", str(self.port), "--interval", "10"],
                                                Path(sys.executable))
        self.assertTrue(result and result["ok"], result)
        deadline = time.time() + 30
        while "/dav/w/q.bin" not in self.dav.files and time.time() < deadline:
            time.sleep(0.3)
        self.assertIn("/dav/w/q.bin", self.dav.files)

    def test_upgrade_replaces_an_older_bridge_only(self):
        """Orca、Paseo 各带一份额度桥：新的一份 start --upgrade 会接管旧的，旧的不会反过来抢。"""
        import shutil
        import tempfile
        first = self.cli("start")
        self.assertTrue(first["started"], first)
        self.assertFalse(self.cli("start", "--upgrade")["started"])  # 同一份代码：不重启
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        shutil.copyfile(ENTRY, os.path.join(tmp, "quota_bridge.py"))
        shutil.copytree(os.path.join(TOOLS, "weiming_bridge"), os.path.join(tmp, "weiming_bridge"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        with open(os.path.join(tmp, "weiming_bridge", "__init__.py"), "a", encoding="utf-8") as fh:
            fh.write("\n# newer build\n")
        future = time.time() + 60
        os.utime(os.path.join(tmp, "weiming_bridge", "__init__.py"), (future, future))
        newer_entry = os.path.join(tmp, "quota_bridge.py")
        up = self.cli_at(newer_entry, "start", "--upgrade")
        self.assertTrue(up["ok"] and up["started"], up)
        self.assertEqual(up["message"], "已换成新版额度桥")
        self.assertNotEqual(up["pid"], first["pid"])
        self.assertNotEqual(up["upgraded"]["from"]["sha"], up["upgraded"]["to"]["sha"])
        again = self.cli("start", "--upgrade")  # 旧的那份：不抢回来
        self.assertFalse(again["started"], again)
        status = self.cli("status")
        self.assertEqual(status["runningBuild"]["sha"], up["upgraded"]["to"]["sha"])
        self.assertTrue(self.cli("stop")["stopped"])

    def cli_at(self, entry, *args):
        out = subprocess.run([sys.executable, "-I", entry, *args, "--json", "--port", str(self.port), "--interval", "10"],
                             capture_output=True, timeout=120,
                             env=dict(os.environ, PYTHONIOENCODING="utf-8", WEIMING_DAV_BASE=self.dav.base))
        return json.loads(out.stdout.decode("utf-8")) if out.stdout.strip() else {"stderr": out.stderr.decode("utf-8", "replace")}

    def test_build_info_covers_price_tables(self):
        """只改价格表也要算新版，不然正在跑的额度桥不会换。"""
        root = Path(service.__file__).resolve().parent
        prices, real = root / "data" / "pricing.json", Path.read_bytes
        old, service._BUILD = service._BUILD, None
        try:
            before = service.build_info()["sha"]
            service._BUILD = None
            with mock.patch.object(Path, "read_bytes", lambda p: real(p) + (b" " if p == prices else b"")):
                self.assertNotEqual(service.build_info()["sha"], before)
        finally:
            service._BUILD = old

    def test_bundled_copy_uses_the_bundle_time(self):
        """从 GitHub 装的副本，文件时间是下载那一刻：新旧要看打包时间，不然后装的旧版会顶掉新版。"""
        real, old = Path.read_text, service._BUILD
        stamp = {"text": '{"bundledAt": "2026-01-02T03:04:05Z"}'}

        def read_text(p, *args, **kw):
            return stamp["text"] if p.name == "BUNDLE.json" else real(p, *args, **kw)

        try:
            with mock.patch.object(Path, "read_text", read_text):
                service._BUILD = None
                self.assertEqual(service.build_info()["at"], 1767323045)
                stamp["text"] = "not json"  # 坏了就退回文件时间
                service._BUILD = None
                self.assertNotEqual(service.build_info()["at"], 1767323045)
        finally:
            service._BUILD = old

    def test_is_newer(self):
        ours = {"version": "2.0.0", "sha": "a", "at": 100}
        self.assertTrue(service.is_newer(ours, None))  # 旧版没有 build 字段
        self.assertFalse(service.is_newer(ours, {"version": "2.0.0", "sha": "a", "at": 50}))  # 内容相同
        self.assertTrue(service.is_newer(ours, {"version": "2.0.0", "sha": "b", "at": 50}))
        self.assertFalse(service.is_newer(ours, {"version": "2.0.0", "sha": "b", "at": 150}))
        self.assertFalse(service.is_newer(ours, {"version": "2.1.0", "sha": "b", "at": 50}))  # 版本号优先
        self.assertTrue(service.is_newer({"version": "2.10.0", "sha": "c", "at": 1}, {"version": "2.9.0", "sha": "b"}))

    def test_start_refuses_a_busy_port(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", self.port))
            s.listen(1)
            result = self.cli("start")
        self.assertEqual((result["ok"], result["error"]), (False, "port-in-use"))

    def test_pair_json(self):
        info = self.cli("pair")
        self.assertTrue(info["webdav"]["qr"].startswith("weiming-quota:1?dav="))
        self.assertIn("k=" + b64(self.key), info["webdav"]["qr"])
        self.assertEqual(info["lan"]["port"], self.port)
        if info["lan"]["qr"]:  # 本机有局域网地址时
            self.assertTrue(info["lan"]["qr"].endswith("&k=" + b64(self.key)))  # 和坚果云同一把密钥

    def test_pair_svg(self):
        info = self.cli("pair", "--svg")
        self.assertIn("<svg", info["webdav"]["svg"])
        if info["lan"]["qr"]:
            self.assertIn("<svg", info["lan"]["svg"])

    def write_cfg(self, cfg):
        with open(os.environ["WEIMING_BRIDGE_CONFIG"], "w", encoding="utf-8") as fh:
            json.dump(cfg, fh)

    def read_cfg(self):
        with open(os.environ["WEIMING_BRIDGE_CONFIG"], encoding="utf-8") as fh:
            return json.load(fh)

    def test_webdav_setup_from_stdin(self):
        self.write_cfg({"token": "135790"})
        bad = self.cli("webdav-setup", stdin=json.dumps({"user": self.dav.user, "password": "wrong"}).encode())
        self.assertEqual((bad["ok"], bad["error"]), (False, "auth"))
        self.assertNotIn("dav", self.read_cfg())
        self.assertEqual(self.cli("webdav-setup", stdin=b"{}")["error"], "missing")
        good = self.cli("webdav-setup", stdin=json.dumps({"user": self.dav.user, "password": self.dav.password,
                                                         "path": "x/q.bin"}).encode())
        self.assertTrue(good["ok"], good)
        self.assertNotIn(self.dav.password, json.dumps(good))
        self.assertNotIn(self.dav.user, json.dumps(good))
        cfg = self.read_cfg()
        self.assertEqual((cfg["dav"]["user"], cfg["dav"]["path"], cfg["dav"]["base"]), (self.dav.user, "x/q.dat", self.dav.base))
        self.assertEqual(len(payload.key_bytes(cfg["key"])), 32)

    def test_sync_and_config_picked_up_while_running(self):
        self.write_cfg({"token": "135790"})  # 起服务时还没设置坚果云
        self.assertEqual(self.cli("sync")["error"], "not-running")
        self.assertTrue(self.cli("start")["started"])
        setup = self.cli("webdav-setup", stdin=json.dumps({"user": self.dav.user, "password": self.dav.password}).encode())
        self.assertTrue(setup["ok"], setup)
        key = payload.key_bytes(self.read_cfg()["key"])
        result = self.cli("sync", "--wait", "60")
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["upload"]["ok"])
        self.assertEqual(payload.decode(self.dav.files["/dav/weiming/quota.dat"], key)["v"], 2)
        self.assertTrue(self.cli("stop")["stopped"])

    def test_pair_creates_a_key_for_lan_only_setups(self):
        with open(os.environ["WEIMING_BRIDGE_CONFIG"], "w", encoding="utf-8") as fh:
            json.dump({"token": "135790"}, fh)
        info = self.cli("pair")
        with open(os.environ["WEIMING_BRIDGE_CONFIG"], encoding="utf-8") as fh:
            key = json.load(fh)["key"]
        self.assertEqual(len(payload.key_bytes(key)), 32)
        self.assertIsNone(info["webdav"]["qr"])
        if info["lan"]["qr"]:
            self.assertIn("&t=135790&k=" + key, info["lan"]["qr"])
        self.assertEqual(self.cli("pair")["lan"]["qr"], info["lan"]["qr"])  # 第二次不换密钥

    def test_lan_qr_format_is_v1_plus_optional_k(self):
        old = config.private_ips
        config.private_ips = lambda: ["192.168.1.9"]
        self.addCleanup(setattr, config, "private_ips", old)
        self.assertEqual(config.lan_payload("123456", 4188), "weiming-quota:1?lan=192.168.1.9:4188&t=123456")
        self.assertEqual(config.lan_payload("123456", 4188, "abc"), "weiming-quota:1?lan=192.168.1.9:4188&t=123456&k=abc")


if __name__ == "__main__":
    unittest.main()
