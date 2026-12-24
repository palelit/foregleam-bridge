#!/usr/bin/env python3
"""微明额度桥 · herdr 外壳（TUI 插件和 Herdr 桌面 App 的 mod 共用）。

额度桥本体在旁边的 bridge/（TUI 插件）或同一个文件夹（App mod 的 .bridge/），这里只负责：
拉起和看住额度桥、给状态栏一行字、在弹出窗格里显示状态和配对二维码、设置网盘、添加目录。

    python weiming_herdr.py startup         herdr 启动时：额度桥没在跑就拉起来（用户点过停止则不拉）
    python weiming_herdr.py bar [--json]    状态栏一行字；顺带看住额度桥（挂了就拉起、旧了就换新）
    python weiming_herdr.py panel           弹出窗格里的状态页和菜单
    python weiming_herdr.py sync|start|stop 动作；结果用 herdr 通知显示
    python weiming_herdr.py install-bar | remove-bar   在 herdr 的 config.toml 顶栏右侧加上 / 去掉微明

「用户点过停止」记在 ~/.weiming/herdr-host.json，TUI 和 App 共用。
界面语言：用户在面板里选的（g 键，存在额度桥配置）> 系统语言；herdr 没有自己的语言设置。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _candidate in (HERE, HERE / "bridge"):
    if (_candidate / "quota_bridge.py").exists():
        BRIDGE_DIR = _candidate
        break
else:
    BRIDGE_DIR = HERE / "bridge"
ENTRY = BRIDGE_DIR / "quota_bridge.py"
sys.path.insert(0, str(BRIDGE_DIR))

PORT = 4188
STALE_UPLOAD_S = 45 * 60
BACKOFF_BASE_S, BACKOFF_MAX_S = 30, 5 * 60
BAR_MARK = "# weiming: Foregleam 微明 status (the \"Foregleam 微明: Remove status from the tab bar\" action removes these two lines)"
# 以前版本写进 config.toml 的标记，remove-bar 也要认得
OLD_BAR_MARKS = ("# weiming: Firstglow 微明 status (the \"Firstglow 微明: Remove status from the tab bar\" action removes these two lines)",
                 "# weiming: Weiming 微明 status (the \"Weiming 微明: Remove status from the tab bar\" action removes these two lines)",
                 "# weiming: 微明额度桥的状态（命令面板「微明：去掉顶栏的状态」会删掉这两行）",
                 "# weiming: 微明额度桥（微明 › 安装状态栏 加的，微明 › 去掉状态栏 删掉）")
PLUGIN_NAMES = {"claude-code": ("Claude Code", "Claude Code"), "codex": ("Codex", "Codex"),
                "antigravity": ("Gemini（Antigravity CLI）", "Gemini (Antigravity CLI)"),
                "opencode": ("OpenCode", "OpenCode"), "muse": ("Muse Code", "Muse Code"),
                "herdr-history": ("herdr 历史账本", "herdr history ledger"), "orca": ("Orca 额度", "Orca quotas"),
                "herdr-usage": ("herdr 额度", "herdr quotas"), "agy-plan": ("Gemini 套餐", "Gemini plan"), "inbox": ("inbox", "inbox")}
LANG_CYCLE = {"auto": "zh", "zh": "en", "en": "auto"}
_lang_cache = (0.0, "en")


def lang() -> str:
    """当前界面语言 zh / en（用户设置 > 宿主 > 系统；一秒内不重复读配置）。"""
    global _lang_cache
    if time.time() - _lang_cache[0] > 1:
        try:
            from weiming_bridge.i18n import current
            _lang_cache = (time.time(), current())
        except ImportError:  # 找不到额度桥时只能用英文
            _lang_cache = (time.time(), "en")
    return _lang_cache[1]


def reset_lang() -> None:
    global _lang_cache
    _lang_cache = (0.0, _lang_cache[1])


def L(zh: str, en: str) -> str:
    return zh if lang() == "zh" else en


def plugin_name(pid: str) -> str:
    return L(*PLUGIN_NAMES[pid]) if pid in PLUGIN_NAMES else pid


def bridge_available() -> bool:
    return ENTRY.exists()


def service():
    from weiming_bridge import service as svc
    return svc


def weiming_home() -> Path:
    from weiming_bridge.util import weiming_home as wh
    return wh()


# ------------------------------------------------------------------ 外壳自己的小状态

def host_path() -> Path:
    return weiming_home() / "herdr-host.json"


def host_state() -> dict:
    try:
        data = json.loads(host_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_host_state(data: dict) -> None:
    path = host_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


# ------------------------------------------------------------------ 文字

def parse_time(iso):
    try:
        return datetime.fromisoformat(str(iso)).timestamp()
    except (TypeError, ValueError):
        return None


def rel(iso, now=None) -> str:
    t = parse_time(iso)
    if t is None:
        return "—"
    s = max(0, int((now or time.time()) - t))
    if s < 60:
        return L("刚刚", "just now")
    if s < 3600:
        return L(f"{s // 60}分钟前", f"{s // 60}m ago")
    if s < 86400:
        return L(f"{s // 3600}小时前", f"{s // 3600}h ago")
    return L(f"{s // 86400}天前", f"{s // 86400}d ago")


def clock(iso) -> str:
    t = parse_time(iso)
    return time.strftime("%H:%M", time.localtime(t)) if t is not None else ""


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def day_text(iso) -> str:
    t = parse_time(iso)
    if t is None:
        return ""
    d, now = datetime.fromtimestamp(t), datetime.now()
    if d.date() == now.date():
        return L(f"今天 {d:%H:%M}", f"today {d:%H:%M}")
    if d.year == now.year:
        return L(f"{d.month}月{d.day}日", f"{MONTHS[d.month - 1]} {d.day}")
    return L(f"{d.year}年{d.month}月{d.day}日", f"{MONTHS[d.month - 1]} {d.day}, {d.year}")


def source_text(p: dict) -> str:
    if p.get("ok") is False:
        return p.get("message") or ""
    if p.get("quotas"):
        return L(f"{p['quotas']} 项额度", f"{p['quotas']} quotas")
    if not isinstance(p.get("records"), int):
        return p.get("message") or ""
    if not p["records"]:
        return L("还没有记录", "no records yet")
    return L(f"累计 {p['records']:,} 条 · 最近 {day_text(p.get('latest'))}",
             f"{p['records']:,} records · latest {day_text(p.get('latest'))}")


def upload_text(up: dict) -> str:
    if up.get("ok"):
        return L(f"✓ 已上传，{rel(up.get('at'))}", f"✓ uploaded {rel(up.get('at'))}")
    if up.get("reason") == "rate" or up.get("http") == 429:
        t = parse_time(up.get("retryAt"))
        soon = bool(t and t > time.time())
        return L("⏳ 网盘暂时限流（请求太频繁），不是配置问题" + (f"，{clock(up.get('retryAt'))} 自动重试" if soon else "，稍后自动重试"),
                 "⏳ The drive is rate limiting (too many requests); your settings are fine. "
                 + (f"Retrying at {clock(up.get('retryAt'))}" if soon else "Retrying shortly"))
    if up.get("reason") == "auth":
        return L(f"✗ 账号或应用密码被拒绝（HTTP {up.get('http')}），按 w 重新填写",
                 f"✗ Account or app password rejected (HTTP {up.get('http')}); press w to enter them again")
    return L(f"✗ 失败 HTTP {up.get('http') or '?'}，{rel(up.get('at'))}", f"✗ Failed, HTTP {up.get('http') or '?'}, {rel(up.get('at'))}")


def summarize(status, user_stopped=False, start_error=None, now=None) -> dict:
    """状态栏一行字。level：ok / warn / error / off。"""
    now = now or time.time()
    brand = L("微明", "Foregleam")

    def out(level, zh, en, detail):
        return {"level": level, "text": f"{brand} {L(zh, en)}", "detail": detail}

    if not bridge_available():
        return out("error", "⚠ 找不到额度桥", "⚠ bridge not found", L(f"缺少 {ENTRY}", f"Missing {ENTRY}"))
    if not status:
        return out("warn", "…", "…", L("正在检查额度桥", "Checking the bridge"))
    if not status.get("running"):
        if user_stopped:
            return out("off", "已停止", "stopped", L("打开微明面板按 t 启动", "Open the Foregleam panel and press t to start"))
        if start_error:
            return out("error", "⚠ 启动失败", "⚠ failed to start", start_error)
        return out("warn", "未运行", "not running", L("额度桥没有在运行", "The bridge is not running"))
    dav, lan = status.get("webdav") or {}, status.get("lan") or {}
    up, name = dav.get("lastUpload"), dav.get("providerName") or L("网盘", "cloud drive")
    failing = [p["id"] for p in status.get("plugins") or [] if p.get("enabled") and p.get("ok") is False]
    extra = L(f"；读取失败：{'、'.join(failing)}", f"; failed to read: {', '.join(failing)}") if failing else ""
    if dav.get("configured"):
        if not up:
            return out("warn", "↻ 等待首次同步", "↻ waiting for first sync",
                       L("第一轮读取完成后上传", "Uploads after the first read") + extra)
        if not up.get("ok"):
            if up.get("reason") == "rate" or up.get("http") == 429:
                at = clock(up.get("retryAt"))
                return out("warn", "⏳ 网盘限流", "⏳ drive rate limited",
                           L(f"{name}暂时限流，不是配置问题，{at + ' ' if at else '稍后'}自动重试",
                             f"{name} is rate limiting; your settings are fine. Retrying {'at ' + at if at else 'shortly'}"))
            if up.get("reason") == "auth":
                return out("error", "⚠ 账号被拒绝", "⚠ account rejected",
                           L(f"{name}拒绝了账号或应用密码（HTTP {up.get('http')}）",
                             f"{name} rejected the account or app password (HTTP {up.get('http')})"))
            return out("error", "⚠ 上传失败", "⚠ upload failed",
                       L(f"{name}返回 HTTP {up.get('http') or '?'}，{rel(up.get('at'), now)}",
                         f"{name} returned HTTP {up.get('http') or '?'}, {rel(up.get('at'), now)}") + extra)
        t = parse_time(up.get("at"))
        when = rel(up.get("at"), now)
        if t is not None and now - t > STALE_UPLOAD_S:
            return out("warn", f"⚠ {when}同步", f"⚠ synced {when}", L("很久没有上传了", "No upload for a long time") + extra)
        return out("warn" if failing else "ok", f"✓ {when}同步", f"✓ synced {when}",
                   L(f"已同步到{name}（{when}）", f"Synced to {name} ({when})") + extra)
    if lan.get("listening"):
        return out("warn" if failing else "ok", "✓ 局域网", "✓ LAN",
                   L(f"局域网端口 {lan.get('port')}，网盘未设置", f"LAN port {lan.get('port')}; no cloud drive set up") + extra)
    if lan.get("error"):
        return out("error", "⚠ 局域网没开", "⚠ LAN is off", str(lan["error"]))
    return out("warn", "未配对", "not paired",
               L("网盘和局域网都没开，打开微明面板设置", "Neither cloud drive nor LAN is on; set them up in the Foregleam panel"))


# ------------------------------------------------------------------ 看住额度桥

def decide(status, state: dict, first=False, now=None) -> str:
    """none / wait / start / upgrade。"""
    now = now or time.time()
    if not status:
        return "none"
    if status.get("running"):
        running = (status.get("runningBuild") or {}).get("sha") or "legacy"
        ours = (status.get("build") or {}).get("sha")
        # 每个在跑的版本只试一次：别的外壳带的更新的版本不会被换回去（start --upgrade 只换更旧的）
        if ours and running != ours and state.get("upgradeTried") != running:
            return "upgrade"
        return "none"
    if state.get("userStopped"):
        return "none"
    failures = int(state.get("failures") or 0)
    if failures and not first:
        wait = min(BACKOFF_MAX_S, BACKOFF_BASE_S * 2 ** (failures - 1))
        if now - float(state.get("lastAttemptAt") or 0) < wait:
            return "wait"
    return "start"


def start_bridge(state: dict) -> dict:
    svc = service()
    state["lastAttemptAt"] = time.time()
    try:
        result = svc.start(weiming_home(), ENTRY, ["--port", str(PORT)], True, PORT, upgrade=True)
    except Exception as exc:  # 外壳出错不能抛到状态栏
        result = {"ok": False, "error": type(exc).__name__, "message": str(exc)[:200]}
    if result.get("ok"):
        state["failures"], state["startError"] = 0, None
    else:
        state["failures"] = int(state.get("failures") or 0) + 1
        state["startError"] = (L("端口 4188 被占用", "Port 4188 is in use") if result.get("error") == "port-in-use"
                               else (result.get("message") or result.get("error") or L("启动失败", "Failed to start")))[:200]
    return result


def read_status():
    try:
        return service().status(weiming_home())
    except Exception:
        return None


def watchdog(first=False):
    """检查一次；该拉起就拉起，该换新就换新。返回 (status, state)。"""
    state = host_state()
    status = read_status()
    action = decide(status, state, first)
    if action in ("start", "upgrade"):
        if action == "upgrade":
            state["upgradeTried"] = (status.get("runningBuild") or {}).get("sha") or "legacy"
        start_bridge(state)
        save_host_state(state)
        status = read_status()
    return status, state


# ------------------------------------------------------------------ herdr 通知、config.toml

def pane_id() -> str:
    """清单里面板的 id：Windows 是 panel，macOS / Linux 是 panel-posix（两边的 Python 命令名不同，id 不能重复）。"""
    return "panel" if sys.platform == "win32" else "panel-posix"


def herdr_bin() -> str:
    return os.environ.get("HERDR_BIN_PATH") or shutil.which("herdr") or "herdr"


def notify(title: str, body: str = "") -> None:
    try:
        subprocess.run([herdr_bin(), "notification", "show", title] + (["--body", body] if body else []),
                       capture_output=True, timeout=10, **_no_window())
    except (OSError, subprocess.SubprocessError):
        pass
    print(title + (f": {body}" if body else ""))


def _no_window() -> dict:
    return {"creationflags": 0x08000000} if sys.platform == "win32" else {}


def herdr_config_path() -> Path:
    if os.environ.get("HERDR_CONFIG_PATH"):
        return Path(os.environ["HERDR_CONFIG_PATH"])
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "herdr" / "config.toml"
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "herdr" / "config.toml"


def bar_entry() -> str:
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    return (f"  {{ type = \"command\", command = {json.dumps(bar_command(str(python), str(Path(__file__).resolve())), ensure_ascii=False)}, "
            f"interval_seconds = 30, timeout_seconds = 60 }},")


def bar_command(python: str, script: str, windows: bool | None = None) -> str:
    """herdr 在 Windows 上用 PowerShell 跑这条命令：带引号的路径只是字符串，要用 & 调用；没有空格就不加引号。"""
    windows = sys.platform == "win32" if windows is None else windows
    if not any(c in python + script for c in " '&;()"):
        return f"{python} {script} bar"
    return f'& "{python}" "{script}" bar' if windows else f'"{python}" "{script}" bar'


def has_mark(line: str) -> bool:
    return line.strip() in (BAR_MARK,) + OLD_BAR_MARKS


def add_bar(text: str, entry: str) -> str | None:
    """在 [ui] 的 tab_bar_right 里加微明那一项。已经有了，或数组写法看不懂（不敢改），返回 None。"""
    if any(has_mark(line) for line in text.splitlines()):
        return None
    lines = text.splitlines()
    block = ["  " + BAR_MARK, entry]
    header = re.compile(r"\s*\[[^\]=]+\]\s*(#.*)?$")  # [表] 或 [[表]]
    ui = next((i for i, line in enumerate(lines) if line.strip() == "[ui]"), None)
    if ui is None:
        return text.rstrip("\n") + "\n\n[ui]\ntab_bar_right = [\n" + "\n".join(block) + "\n]\n"
    end = next((i for i in range(ui + 1, len(lines)) if header.match(lines[i])), len(lines))
    start = next((i for i in range(ui + 1, end) if re.match(r"\s*tab_bar_right\s*=", lines[i])), None)
    if start is None:
        lines[ui + 1:ui + 1] = ["tab_bar_right = ["] + block + ["]"]
    elif re.match(r"\s*tab_bar_right\s*=\s*\[\s*\]\s*(#.*)?$", lines[start]):
        lines[start:start + 1] = ["tab_bar_right = ["] + block + ["]"]
    elif re.match(r"\s*tab_bar_right\s*=\s*\[\s*(#.*)?$", lines[start]):
        close = next((i for i in range(start + 1, end) if lines[i].strip().startswith("]")), None)
        if close is None:
            return None
        lines[close:close] = block
    else:
        return None  # 写在一行里的数组：不改，免得改坏
    return "\n".join(lines) + "\n"


def remove_bar(text: str) -> str | None:
    lines = text.splitlines()
    i = next((n for n, line in enumerate(lines) if has_mark(line)), None)
    if i is None:
        return None
    del lines[i:i + 2]
    return "\n".join(lines) + "\n"


def change_bar(install: bool) -> None:
    path = herdr_config_path()
    try:
        text = path.read_text(encoding="utf-8") if path.exists() else ""
    except OSError as exc:
        notify(L("微明：读不了 herdr 配置", "Foregleam: cannot read the herdr config"), str(exc))
        return
    new = add_bar(text, bar_entry()) if install else remove_bar(text)
    if new is None:
        notify(L("微明：状态栏已经装过了", "Foregleam: the status is already in the tab bar") if install
               else L("微明：顶栏本来就没有状态", "Foregleam: the tab bar has no Foregleam status"))
        return
    if path.exists():
        shutil.copy2(path, path.with_name(f"config.toml.bak-before-weiming-{time.strftime('%Y%m%d-%H%M%S')}"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(new, encoding="utf-8")
    try:
        subprocess.run([herdr_bin(), "server", "reload-config"], capture_output=True, timeout=15, **_no_window())
    except (OSError, subprocess.SubprocessError):
        pass
    notify(L("微明：已在顶栏右侧加上状态", "Foregleam: status added to the right of the tab bar") if install
           else L("微明：已去掉顶栏的状态", "Foregleam: status removed from the tab bar"),
           L("改之前的配置已备份在 config.toml 旁边", "The previous config is backed up next to config.toml"))


# ------------------------------------------------------------------ 面板（弹出窗格）

def width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def pad(text: str, n: int) -> str:
    return text + " " * max(1, n - width(text))


def getkey() -> str:
    if sys.platform == "win32":
        import msvcrt
        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            msvcrt.getwch()
            return ""
        return ch
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        return sys.stdin.read(1)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def clear() -> None:
    sys.stdout.write("\x1b[2J\x1b[H")
    sys.stdout.flush()


def render_panel(status, state) -> str:
    s = summarize(status, state.get("userStopped"), state.get("startError"))
    brand = L("微明", "Foregleam")
    out = [f"{L('微明额度桥', 'Foregleam quota bridge')}  {s['text'].replace(brand + ' ', '', 1)}", f"  {s['detail']}", ""]
    if status:
        dav, lan = status.get("webdav") or {}, status.get("lan") or {}
        out.append(L("同步", "Sync"))
        rows = []
        if dav:
            up = dav.get("lastUpload")
            rows.append((dav.get("providerName") or L("网盘", "Cloud drive"),
                         (upload_text(up) if up else L("已设置，等待首次上传", "Set up, waiting for the first upload"))
                         if dav.get("configured") else L("未设置（按 w 设置）", "Not set up (press w)")))
            if dav.get("configured") and dav.get("path"):
                rows.append((L("保存位置", "Save location"), dav["path"]))
        if lan:
            rows.append((L("局域网", "LAN"), L(f"端口 {lan.get('port')}", f"port {lan.get('port')}") if lan.get("listening")
                         else (L(f"没开：{lan['error']}", f"off: {lan['error']}") if lan.get("error") else L("未监听", "not listening"))))
            if lan.get("listening") and lan.get("addresses"):
                rows.append((L("本机地址", "Addresses"), L("、", ", ").join(lan["addresses"])))
        if status.get("running"):
            rows.append((L("运行", "Running"), L(f"pid {status.get('pid')}，{rel(status.get('startedAt'))}启动",
                                                f"pid {status.get('pid')}, started {rel(status.get('startedAt'))}")))
        label_w = max((width(k) for k, _ in rows), default=0) + 2
        out += [f"  {pad(k, label_w)}{v}" for k, v in rows]
        out += ["", L("数据来源", "Data sources")]
        names = {p["id"]: plugin_name(p["id"]) for p in status.get("plugins") or []}
        name_w = max((width(n) for n in names.values()), default=0) + 2
        for p in status.get("plugins") or []:
            ok = "—" if p.get("ok") is None else (L("正常", "OK") if p.get("ok") else L("失败", "Failed"))
            out.append(f"  {pad(names[p['id']], name_w)}{pad(ok, 7)}{source_text(p)}")
        out += ["", L("其他账号的目录（一个账号一个配置目录时添加）", "Other accounts' folders (for one config folder per account)")]
        dirs = status.get("extraDirs") or []
        dir_w = max((width(d["name"]) for d in dirs), default=0) + 2
        out += [f"  {i + 1}. {pad(d['name'], dir_w)}{d['path']}{'' if d.get('exists') else L('（目录不在了）', ' (folder is gone)')}"
                for i, d in enumerate(dirs)] or [L("  （没有）", "  (none)")]
    running = bool(status and status.get("running"))
    setting = lang_setting()
    lang_label = {"auto": L("跟随系统", "auto"), "zh": "中文", "en": "English"}[setting]
    keys = [("s", L("立即同步", "Sync now")), ("p", L("网盘配对码", "Drive pairing code")), ("l", L("局域网配对码", "LAN pairing code")),
            ("w", L("设置网盘", "Set up drive")), ("a", L("添加目录", "Add folder")), ("x", L("移除目录", "Remove folder")),
            ("t", L("停止", "Stop") if running else L("启动", "Start")), ("g", L(f"语言：{lang_label}", f"Language: {lang_label}")),
            ("r", L("刷新", "Refresh")), ("q", L("关闭", "Close"))]
    cells = [f"[{k}] {v}" for k, v in keys]
    cell_w = max(width(c) for c in cells) + 2  # 英文一行四格约 96 列，弹窗宽 100
    out += [""] + ["".join(pad(c, cell_w) for c in cells[i:i + 4]).rstrip() for i in range(0, len(cells), 4)]
    return "\n".join(out)


def lang_setting() -> str:
    try:
        from weiming_bridge.i18n import setting
        return setting()
    except ImportError:
        return "auto"


def cycle_lang() -> str:
    from weiming_bridge.i18n import set_lang
    result = set_lang(LANG_CYCLE[lang_setting()])
    reset_lang()
    return result.get("message") or ""


def ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def wait_key(message=None) -> None:
    print("\n" + (message or L("按任意键返回", "Press any key to go back")))
    getkey()


def panel_show_qr(kind: str) -> None:
    from weiming_bridge.config import ensure_key, load_config, load_token, show_qr
    cfg = load_config()
    info = service().pair_info(cfg, load_token(), PORT)
    clear()
    if kind == "webdav":
        if not info["webdav"]["qr"]:
            print(L("网盘还没设置，按 w 设置，或者用局域网配对码。", "No cloud drive yet. Press w to set one up, or use the LAN pairing code."))
        else:
            show_qr(info["webdav"]["qr"], L("网盘配对码（微明：设置 › 扩展模块 › AI 额度 › 从电脑同步 › 扫码配对）",
                                            "Drive pairing code (Foregleam: Settings › Extensions › AI Quota › Sync from Computer › Scan to pair)"))
    else:
        ensure_key()
        info = service().pair_info(load_config(), load_token(), PORT)
        if not info["lan"]["qr"]:
            print(L("没有找到本机的局域网地址。", "No LAN address found on this computer."))
        else:
            show_qr(info["lan"]["qr"], L("局域网配对码（手机和电脑在同一 Wi-Fi）", "LAN pairing code (phone and computer on the same Wi-Fi)"))
    print("\n" + L("二维码里有解密密钥（网盘的还有应用密码），不要截图发给别人。",
                    "The code contains the decryption key (and the drive app password); don't share screenshots of it."))
    wait_key()


def panel_setup() -> None:
    import getpass
    clear()
    print(L("设置网盘（账号和应用密码只保存在这台电脑的 ~/.weiming-bridge.json）\n",
            "Set up a cloud drive (the account and app password stay on this computer, in ~/.weiming-bridge.json)\n"))
    choice = ask(L("用哪个网盘？1 Koofr（默认）  2 坚果云  3 其他 WebDAV：",
                   "Which drive? 1 Koofr (default)  2 Jianguoyun (Nutstore)  3 Other WebDAV: "))
    provider = {"2": "jianguoyun", "3": "custom"}.get(choice, "koofr")
    base = ask(L("WebDAV 地址（https://…）：", "WebDAV address (https://…): ")) if provider == "custom" else ""
    if provider == "jianguoyun":
        print(L("应用密码：网页版坚果云 › 右上角账户信息 › 安全选项 › 第三方应用管理 › 添加应用。",
                "App password: Jianguoyun web app › account info (top right) › Security › Third-party apps › Add app."))
    elif provider == "koofr":
        print(L("应用密码：app.koofr.net › 右上角头像 › Preferences › Password › App passwords › Generate。",
                "App password: app.koofr.net › avatar (top right) › Preferences › Password › App passwords › Generate."))
    user = ask(L("账号：", "Account: "))
    try:
        password = getpass.getpass(L("应用密码（输入时不显示）：", "App password (hidden while typing): ")).strip()
    except EOFError:
        password = ""
    path = ask(L("保存位置（直接回车用 weiming/quota.dat）：", "Save location (Enter for weiming/quota.dat): "))
    if not user or not password:
        wait_key(L("没有填账号或密码，已取消。按任意键返回", "No account or password entered; cancelled. Press any key to go back"))
        return
    print("\n" + L("正在验证…", "Checking…"))
    from weiming_bridge.transport import DEFAULT_PATH
    result = service().setup_webdav_from({"provider": provider, "base": base, "user": user,
                                          "password": password, "path": path}, None, DEFAULT_PATH)
    password = ""
    print(result.get("message") or (L("已保存", "Saved") if result.get("ok") else L("失败", "Failed")))
    wait_key()


def panel_add_dir() -> None:
    from weiming_bridge.builtin import dirs
    clear()
    print(L("添加其他账号的目录：同一个工具用多个账号、每个账号一个配置目录时用。\n",
            "Add another account's folder: for a tool used with several accounts, one config folder each.\n"))
    tools = dirs.tools()
    name_w = max(width(t["name"]) for t in tools) + 2
    for i, t in enumerate(tools, 1):
        print(f"  {i}. {pad(t['name'], name_w)}{t['hint']}")
    choice = ask(L("\n选工具（数字，回车取消）：", "\nTool (number, Enter to cancel): "))
    if not choice.isdigit() or not 1 <= int(choice) <= len(tools):
        return
    path = ask(L("目录的完整路径：", "Full path of the folder: "))
    if path:
        print(dirs.add(tools[int(choice) - 1]["id"], path)["message"])
        wait_key()


def panel_remove_dir(status) -> None:
    from weiming_bridge.builtin import dirs
    listed = (status or {}).get("extraDirs") or []
    if not listed:
        return
    choice = ask(L("移除第几个目录（数字，回车取消）：", "Remove which folder (number, Enter to cancel): "))
    if choice.isdigit() and 1 <= int(choice) <= len(listed):
        d = listed[int(choice) - 1]
        print(dirs.remove(d["tool"], d["path"])["message"])
        wait_key()


def panel() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass
    message = ""
    while True:
        status, state = watchdog()
        clear()
        print(render_panel(status, state))
        if message:
            print(f"\n{message}")
        key = getkey().lower()
        message = ""
        if key in ("q", "\x1b", "\x03"):
            return
        if key == "s":
            print("\n" + L("正在同步（读取用量并上传）…", "Syncing (reading usage and uploading)…"))
            message = service().request_sync(weiming_home(), 90).get("message") or ""
        elif key == "p":
            panel_show_qr("webdav")
        elif key == "l":
            panel_show_qr("lan")
        elif key == "w":
            panel_setup()
        elif key == "a":
            panel_add_dir()
        elif key == "x":
            panel_remove_dir(status)
        elif key == "t":
            message = do_toggle(status)
        elif key == "g":
            message = cycle_lang()


def do_start() -> str:
    state = host_state()
    state["userStopped"], state["failures"] = False, 0
    result = start_bridge(state)
    save_host_state(state)
    return result.get("message") or (L("已启动", "Started") if result.get("ok") else L("启动失败", "Failed to start"))


def do_stop() -> str:
    state = host_state()
    state["userStopped"] = True
    save_host_state(state)
    return service().stop(weiming_home()).get("message") or L("已停止", "Stopped")


def do_toggle(status) -> str:
    return do_stop() if status and status.get("running") else do_start()


# ------------------------------------------------------------------ 入口

def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "panel"
    as_json = "--json" in argv
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    if not bridge_available() and cmd not in ("install-bar", "remove-bar"):
        s = summarize(None)
        print(json.dumps(s, ensure_ascii=False) if as_json else s["text"])
        return 1
    if cmd == "startup":
        watchdog(first=True)
        return 0
    if cmd == "bar":
        status, state = watchdog()
        s = summarize(status, state.get("userStopped"), state.get("startError"))
        print(json.dumps({**s, "lang": lang()}, ensure_ascii=False) if as_json else s["text"])
        return 0
    if cmd == "panel":
        panel()
        return 0
    if cmd == "open-panel":  # 动作：在弹出窗格里打开面板
        subprocess.run([herdr_bin(), "plugin", "pane", "open", "--plugin", "weiming", "--entrypoint", pane_id(), "--focus"],
                       timeout=15, **_no_window())
        return 0
    if cmd == "sync":
        result = service().request_sync(weiming_home(), 90)
        notify(L("微明：", "Foregleam: ") + (result.get("message") or (L("已同步", "Synced") if result.get("ok") else L("同步失败", "Sync failed"))))
        return 0 if result.get("ok") else 1
    if cmd == "start":
        notify(L("微明：", "Foregleam: ") + do_start())
        return 0
    if cmd == "stop":
        notify(L("微明：", "Foregleam: ") + do_stop())
        return 0
    if cmd in ("install-bar", "remove-bar"):
        change_bar(cmd == "install-bar")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
