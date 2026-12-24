// 微明额度桥：把 AI 编程工具的用量和额度加密同步到手机上的微明。
//
// 只有对话框：命令面板「Foregleam 微明: Status & pairing」（mod.open weiming）打开，显示同步情况、配对二维码、
// 设置网盘、数据来源、其他账号的目录。不常驻界面（App 自带布局只读，不为一行字复制布局），
// 所以 App 不负责一直看住额度桥；打开对话框时会检查一次（挂了就拉起、旧了就换新，
// 逻辑在 .bridge/weiming_herdr.py，和 herdr TUI 插件共用）。平时由 herdr TUI 顶栏、Orca、Paseo 看着。
//
// 额度桥代码在 mods/weiming/.bridge/（隐藏文件夹，Python 写文件不会触发热加载）。

import { View, div } from "gpui-kit";
import { v_flex, h_flex, InputState, Input } from "gpui-base";
import { exec, appHome, home, theme, props, closeOverlay, run, checking, pickFolder, writeTextFile, window } from "herdr";

const BRIDGE = () => `${appHome()}/mods/weiming/.bridge`;
// ------------------------------------------------------------------ 文字（中英对照）
//
// 界面语言 = 额度桥 status 里的 lang.effective（用户在这里选的 > 系统语言；Herdr App 没有自己的语言设置）。
// 还没读到 status 时只显示标题和「…」，不先按某种语言把整页画出来。

const TEXT = {
  zh: {
    title: "微明额度桥", checking: "正在检查额度桥", noPython: "微明 ⚠ 未找到 Python",
    noPythonDetail: "需要 Python 3.9 以上（py -3、python 或 python3）", pythonMissing: "没有找到 Python 3.9 以上",
    exitCode: (c) => `退出码 ${c}`, done: "完成", failed: "失败",
    sync: "立即同步", syncing: "正在同步（读取用量并上传）…", stop: "停止", stopping: "正在停止…",
    start: "启动", starting: "正在启动…", qrDav: "网盘配对码", qrLan: "局域网配对码", refresh: "刷新",
    makingQr: "正在生成二维码…", noPairInfo: "读不到配对信息", davNotSet: "网盘还没设置，先设置网盘或用局域网配对",
    noLanAddr: "没有找到本机的局域网地址", noQrcode: "额度桥所用的 Python 缺少 qrcode 库：pip install qrcode",
    pairTitle: "用微明扫码配对",
    pairHint: "微明：设置 › 扩展模块 › AI 额度 › 从电脑同步 › 扫码配对。二维码里有解密密钥（网盘的还有应用密码），不要截图发给别人。",
    davCaption: (n) => `${n}（推荐，手机在哪都能同步）`, lanCaption: "同一 Wi-Fi", hideQr: "收起二维码",
    syncCard: "同步", drive: "网盘", davWaiting: "已设置，等待首次上传", notSet: "未设置", savePath: "保存位置",
    lan: "局域网", port: (n) => `端口 ${n}`, lanOff: (e) => `没开：${e}`, notListening: "未监听", addresses: "本机地址",
    listSep: "、", uptime: "运行时间", startedAt: (pid, when) => `pid ${pid}，${when}启动`,
    afterQuit: "Herdr 关闭后", keepsRunning: "额度桥继续运行", changeDav: "更换网盘或账号", setupDav: "设置网盘",
    davKept: "账号和密码只保存在这台电脑的额度桥配置里（~/.weiming-bridge.json），Herdr 不保存。",
    davBase: "WebDAV 地址", appPassword: "应用密码", savePathLabel: "保存位置（默认 weiming/quota.dat）",
    saveVerify: "保存并验证", cancel: "取消", verifying: (n) => `正在验证${n}…`,
    needAccount: "请填写账号和应用密码", needHttps: "WebDAV 地址要以 https:// 开头",
    sources: "数据来源", ok: "正常", noRecords: "还没有运行记录", checked: (when) => `${when}检查`, notRun: "未运行",
    dirsCard: "其他账号的目录",
    dirsHint: "同一个工具用多个账号、每个账号一个配置目录时（比如 CLAUDE_CONFIG_DIR=~/.claude-work），把默认目录之外的那几个添加在这里。在同一个目录里切换登录不用添加。同一次调用只算一次，不会重复计数。",
    dirGone: "（目录不在了）", remove: "移除", removingDir: "正在移除目录…", addingDir: "正在添加目录…",
    dirFill: (h) => `填${h}。`, dirPath: "目录的完整路径", pickFolder: "选择文件夹…", pickPrompt: "选择配置目录",
    add: "添加", addDir: "添加目录",
    envCard: "环境", language: "界面语言", langAuto: "自动", setLang: "正在切换语言…",
    footer: "数据只传到你自己的网盘（Koofr / 坚果云等），或同一局域网里的手机，全程加密。插件不做任何统计。",
    // 时间和数据来源
    justNow: "刚刚", minAgo: (n) => `${n} 分钟前`, hourAgo: (n) => `${n} 小时前`, dayAgo: (n) => `${n} 天前`,
    today: (c) => `今天 ${c}`, monthDay: (m, d) => `${m}月${d}日`, ymd: (y, m, d) => `${y}年${m}月${d}日`,
    quotas: (n) => `${n} 项额度`, noData: "还没有记录", records: (n, when) => `累计 ${n} 条 · 最近 ${when}`,
    uploaded: (when) => `✓ 已上传，${when}`,
    rate: (retry) => `⏳ 网盘暂时限流（请求太频繁），不是配置问题${retry ? `，${retry} 自动重试` : "，稍后自动重试"}`,
    authFail: (h) => `✗ 账号或应用密码被拒绝（HTTP ${h}），请点「更换网盘或账号」重新填写`,
    httpFail: (h, when) => `✗ 失败 HTTP ${h}，${when}`,
  },
  en: {
    title: "Foregleam quota bridge", checking: "Checking the bridge", noPython: "Foregleam ⚠ Python not found",
    noPythonDetail: "Needs Python 3.9 or later (py -3, python or python3)", pythonMissing: "Python 3.9 or later not found",
    exitCode: (c) => `Exit code ${c}`, done: "Done", failed: "Failed",
    sync: "Sync now", syncing: "Syncing (reading usage and uploading)…", stop: "Stop", stopping: "Stopping…",
    start: "Start", starting: "Starting…", qrDav: "Cloud drive code", qrLan: "LAN code", refresh: "Refresh",
    makingQr: "Making the pairing code…", noPairInfo: "Could not read the pairing info",
    davNotSet: "No cloud drive yet. Set one up, or pair over the LAN", noLanAddr: "No LAN address found on this computer",
    noQrcode: "The bridge's Python is missing the qrcode package: pip install qrcode",
    pairTitle: "Scan with Foregleam to pair",
    pairHint: "In Foregleam: Settings › Extensions › AI Quota › Sync from Computer › Scan to pair. The code holds the decryption key (and, for the cloud drive, the app password); don't share screenshots of it.",
    davCaption: (n) => `${n} (recommended; syncs wherever your phone is)`, lanCaption: "Same Wi-Fi", hideQr: "Hide code",
    syncCard: "Sync", drive: "Cloud drive", davWaiting: "Set up; waiting for the first upload", notSet: "Not set up",
    savePath: "Save location", lan: "LAN", port: (n) => `Port ${n}`, lanOff: (e) => `Off: ${e}`,
    notListening: "Not listening", addresses: "Addresses", listSep: ", ", uptime: "Running",
    startedAt: (pid, when) => `pid ${pid}, started ${when}`, afterQuit: "When Herdr quits", keepsRunning: "The bridge keeps running",
    changeDav: "Change drive or account", setupDav: "Set up a cloud drive",
    davKept: "The account and password are kept only in this computer's bridge settings (~/.weiming-bridge.json); Herdr does not store them.",
    davBase: "WebDAV address", appPassword: "App password", savePathLabel: "Save location (default weiming/quota.dat)",
    saveVerify: "Save and verify", cancel: "Cancel", verifying: (n) => `Verifying ${n}…`,
    needAccount: "Enter the account and app password", needHttps: "The WebDAV address must start with https://",
    sources: "Data sources", ok: "OK", noRecords: "No runs yet", checked: (when) => `checked ${when}`, notRun: "not run",
    dirsCard: "Folders for other accounts",
    dirsHint: "If you use one tool with several accounts, each in its own config folder (for example CLAUDE_CONFIG_DIR=~/.claude-work), add the folders other than the default here. Switching accounts inside one folder needs nothing. Each call is counted once, never twice.",
    dirGone: " (folder is gone)", remove: "Remove", removingDir: "Removing the folder…", addingDir: "Adding the folder…",
    dirFill: (h) => `Enter ${h}.`, dirPath: "Full folder path", pickFolder: "Choose folder…", pickPrompt: "Choose the config folder",
    add: "Add", addDir: "Add folder",
    envCard: "Environment", language: "Language", langAuto: "Auto", setLang: "Switching language…",
    footer: "Data goes only to your own cloud drive (Koofr, Jianguoyun and others) or to a phone on the same LAN, encrypted end to end. The plugin collects no analytics.",
    justNow: "just now", minAgo: (n) => `${n} min ago`, hourAgo: (n) => `${n} h ago`, dayAgo: (n) => `${n} d ago`,
    today: (c) => `today ${c}`, monthDay: (m, d) => `${MONTHS[m - 1]} ${d}`, ymd: (y, m, d) => `${MONTHS[m - 1]} ${d}, ${y}`,
    quotas: (n) => `${n} quotas`, noData: "No records yet", records: (n, when) => `${n} records · latest ${when}`,
    uploaded: (when) => `✓ Uploaded ${when}`,
    rate: (retry) => `⏳ The drive is rate limiting (too many requests); your settings are fine. ${retry ? `Retrying at ${retry}` : "Retrying shortly"}`,
    authFail: (h) => `✗ Account or app password rejected (HTTP ${h}); click "Change drive or account" to enter them again`,
    httpFail: (h, when) => `✗ Failed, HTTP ${h}, ${when}`,
  },
};
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const PLUGIN_NAMES = {
  zh: { "claude-code": "Claude Code", codex: "Codex", antigravity: "Gemini（Antigravity CLI）", opencode: "OpenCode",
    muse: "Muse Code", "herdr-history": "herdr 历史账本", orca: "Orca 额度", "herdr-usage": "herdr 额度", "agy-plan": "Gemini 套餐", inbox: "inbox" },
  en: { "claude-code": "Claude Code", codex: "Codex", antigravity: "Gemini (Antigravity CLI)", opencode: "OpenCode",
    muse: "Muse Code", "herdr-history": "herdr history ledger", orca: "Orca quotas", "herdr-usage": "herdr quotas", "agy-plan": "Gemini plan", inbox: "inbox" },
};
// 网盘：Koofr 默认（大陆也能用，开应用密码不用装客户端），其次坚果云，再其他 WebDAV
const PROVIDERS = {
  koofr: {
    label: { zh: "Koofr", en: "Koofr" }, user: { zh: "Koofr 账号（注册邮箱）", en: "Koofr account (sign-up email)" },
    hint: { zh: "app.koofr.net › 右上角头像 › Preferences › Password › App passwords，填个名字点 Generate，复制生成的密码。",
      en: "app.koofr.net › avatar (top right) › Preferences › Password › App passwords: enter a name, click Generate and copy the password." },
  },
  jianguoyun: {
    label: { zh: "坚果云", en: "Jianguoyun (Nutstore)" }, user: { zh: "坚果云账号（邮箱或手机号）", en: "Jianguoyun account (email or phone)" },
    hint: { zh: "网页版坚果云 › 右上角账户信息 › 安全选项 › 第三方应用管理 › 添加应用，生成一个应用密码。",
      en: "Jianguoyun web app › account info (top right) › Security › Third-party apps › Add app, to create an app password." },
  },
  custom: {
    label: { zh: "其他 WebDAV", en: "Other WebDAV" }, user: { zh: "用户名", en: "User name" },
    hint: { zh: "填 WebDAV 服务给的 https 地址、用户名和密码（最好是应用专用密码）。",
      en: "Enter the https address, user name and password your WebDAV service gives you (an app-specific password is best)." },
  },
};
// 额度桥的 status 里有按语言给好的 dirTools；这里只是还没读到时的后备
const DIR_TOOLS = {
  zh: [
    { id: "claude-code", name: "Claude Code", hint: "Claude Code 的配置目录（CLAUDE_CONFIG_DIR），里面有 projects 文件夹" },
    { id: "codex", name: "Codex", hint: "Codex 的配置目录（CODEX_HOME），里面有 sessions 文件夹" },
    { id: "antigravity", name: "Gemini（Antigravity CLI）", hint: "Antigravity CLI 的目录，里面有 conversations 文件夹" },
    { id: "opencode", name: "OpenCode", hint: "OpenCode 的数据目录，里面有 opencode.db" },
  ],
  en: [
    { id: "claude-code", name: "Claude Code", hint: "Claude Code's config folder (CLAUDE_CONFIG_DIR), the one with a projects folder" },
    { id: "codex", name: "Codex", hint: "Codex's config folder (CODEX_HOME), the one with a sessions folder" },
    { id: "antigravity", name: "Gemini (Antigravity CLI)", hint: "the Antigravity CLI folder, the one with a conversations folder" },
    { id: "opencode", name: "OpenCode", hint: "OpenCode's data folder, the one with opencode.db" },
  ],
};
const LANGS = [["auto", null], ["zh", "中文"], ["en", "English"]];

function rel(T, iso) {
  const t = Date.parse(iso || "");
  if (!Number.isFinite(t)) return "—";
  const s = Math.max(0, Math.round((Date.now() - t) / 1000));
  if (s < 60) return T.justNow;
  if (s < 3600) return T.minAgo(Math.floor(s / 60));
  if (s < 86400) return T.hourAgo(Math.floor(s / 3600));
  return T.dayAgo(Math.floor(s / 86400));
}
function clock(iso) {
  const t = Date.parse(iso || "");
  if (!Number.isFinite(t)) return "";
  const d = new Date(t);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}
function dayText(T, iso) {
  const t = Date.parse(iso || "");
  if (!Number.isFinite(t)) return "";
  const d = new Date(t), now = new Date();
  if (d.toDateString() === now.toDateString()) return T.today(clock(iso));
  if (d.getFullYear() === now.getFullYear()) return T.monthDay(d.getMonth() + 1, d.getDate());
  return T.ymd(d.getFullYear(), d.getMonth() + 1, d.getDate());
}
function sourceText(T, p) {
  if (p.ok === false) return p.message || "";
  if (p.quotas) return T.quotas(p.quotas);
  if (typeof p.records !== "number") return p.message || "";
  if (!p.records) return T.noData;
  return T.records(String(p.records).replace(/\B(?=(\d{3})+$)/g, ","), dayText(T, p.latest));
}
function uploadText(T, up) {
  if (up.ok) return T.uploaded(rel(T, up.at));
  if (up.reason === "rate" || up.http === 429) {
    const t = Date.parse(up.retryAt || "");
    return T.rate(Number.isFinite(t) && t > Date.now() ? clock(up.retryAt) : null);
  }
  if (up.reason === "auth") return T.authFail(up.http);
  return T.httpFail(up.http ?? "?", rel(T, up.at));
}
function parseJson(stdout) {
  const text = (stdout || "").trim();
  try { return JSON.parse(text); } catch {}
  const i = text.indexOf("{");
  if (i >= 0) try { return JSON.parse(text.slice(i)); } catch {}
  return null;
}

// ------------------------------------------------------------------ 找 Python、调额度桥

async function findPython() {
  const list = window()?.platform === "windows" ? [["py", "-3"], ["python"], ["python3"]] : [["python3"], ["python"]];
  for (const [cmd, ...pre] of list) {
    const r = await exec(cmd, [...pre, "-c", "import sys;print(sys.version_info[0]*100+sys.version_info[1])"], { timeout: 15000 }).catch(() => null);
    if (r?.code === 0 && Number(r.stdout.trim()) >= 309) return { cmd, pre };
  }
  return null;
}

async function callPy(py, script, args, timeout = 30000) {
  if (!py) return { ok: false, error: "no-python", message: null };
  const r = await exec(py.cmd, [...py.pre, "-B", `${BRIDGE()}/${script}`, ...args], { timeout }).catch((e) => ({ code: -1, stdout: "", stderr: String(e) }));
  const data = parseJson(r.stdout);
  if (data) return data;
  const tail = (r.stderr || "").trim().split("\n").pop() || "";
  return { ok: false, error: "bad-output", message: tail.slice(0, 200) || null, code: r.code };
}
const bridge = (py, args, timeout) => callPy(py, "quota_bridge.py", [...args, "--json"], timeout);
const helper = (py, args, timeout) => callPy(py, "weiming_herdr.py", [...args, "--json"], timeout);

// ------------------------------------------------------------------ 界面小件

function button(t, id, label, onClick, { primary = false, disabled = false } = {}) {
  return h_flex().id(id).h(28).px(12).items_center().rounded(7)
    .border_1().border_color(primary ? t.solid : t.input).bg(primary ? t.solid : t.raised)
    .text_color(primary ? t.solid_foreground : t.foreground).text_size(12.5)
    .when(disabled, (el) => el.opacity(0.45))
    .when(!disabled, (el) => el.cursor_pointer().hover((s) => s.opacity(0.88)).on_click(onClick))
    .child(label);
}
function chip(t, id, label, active, onClick) {
  return h_flex().id(id).h(26).px(10).items_center().rounded(13).border_1()
    .border_color(active ? t.accent : t.input).bg(active ? t.accent : t.raised)
    .text_color(active ? t.accent_foreground : t.foreground).text_size(12).cursor_pointer().on_click(onClick).child(label);
}
function card(t, title, children) {
  return v_flex().w_full().p(14).gap(8).rounded(10).bg(t.surface).border_1().border_color(t.border)
    .child(div().text_size(13).text_color(t.muted).child(title))
    .children(children);
}
function rows(t, list) {
  return list.map(([k, v], i) => h_flex().w_full().gap(12).items_start()
    .child(div().w(120).text_size(12.5).text_color(t.dim).child(k))
    .child(div().flex_1().min_w(0).text_size(12.5).text_color(t.foreground).child(String(v ?? ""))));
}
function field(t, state, focused) {
  return Input.new(state).h(32).px(10).rounded(8).border_1().border_color(focused ? t.accent : t.input).bg(t.background)
    .text_size(12.5).text_color(t.foreground);
}
function qrView(matrix) {
  const cell = 4;
  return v_flex().p(10).bg("#ffffff").rounded(8).children(matrix.map((row, y) => {
    const runs = [];
    let start = 0;
    for (let x = 1; x <= row.length; x++) {
      if (x === row.length || row[x] !== row[start]) {
        runs.push(div().w((x - start) * cell).h(cell).bg(row[start] === "1" ? "#000000" : "#ffffff"));
        start = x;
      }
    }
    return h_flex().id(`qr-${y}`).children(runs);
  }));
}

// ------------------------------------------------------------------ 视图

export default class Weiming extends View {
  init(_props, cx) {
    this.py = undefined; // undefined：还没找；null：没找到
    this.lang = null;    // 读到额度桥的 status 之前不知道用哪种语言
    this.summary = null;
    this.status = null;
    this.busy = null;
    this.result = null;
    this.qr = null;        // {kind, matrix}
    this.editingDav = false;
    this.provider = "koofr";
    this.addingDir = false;
    this.dirTool = "claude-code";
    this.focus = {};
    this.inputs = {};
    // 占位文字不随语言变（InputState 不能改占位文字），说明放在输入框上面的标签里
    for (const [key, placeholder] of [["base", "https://"], ["user", ""], ["password", ""],
      ["path", "weiming/quota.dat"], ["dir", ""]]) {
      const s = InputState.new({ placeholder });
      s.on("focus", (_e, cx) => { this.focus[key] = true; cx.notify(); });
      s.on("blur", (_e, cx) => { this.focus[key] = false; cx.notify(); });
      s.on("change", (_e, cx) => cx.notify());
      this.inputs[key] = s;
    }
    this.inputs.password.set_masked(true);
    this.handle = cx.focus_handle();
    if (checking()) return;
    cx.spawn(async (cx) => {
      this.py = await findPython();
      await this.tick(cx);
    });
    // 开着时 15 秒刷新一次状态
    cx.timer.every(15000, (cx) => {
      if (this.ticking || this.busy || this.py === undefined) return;
      cx.spawn(async (cx) => this.tick(cx));
    });
  }

  get T() {
    return TEXT[this.lang === "zh" ? "zh" : "en"];
  }

  async tick(cx) {
    this.ticking = true;
    try {
      if (!this.py) {
        this.lang = this.lang ?? "en";
        this.summary = { level: "error", text: this.T.noPython, detail: this.T.noPythonDetail };
      } else {
        const bar = await helper(this.py, ["bar"], 60000); // 顺带看住额度桥
        const st = await bridge(this.py, ["status"]);
        this.status = typeof st?.running === "boolean" ? st : null;
        const lang = this.status?.lang?.effective ?? bar?.lang;
        if (lang === "zh" || lang === "en") this.lang = lang;
        else this.lang = this.lang ?? "en";
        if (bar?.text) this.summary = bar;
      }
    } finally {
      this.ticking = false;
      cx.notify();
    }
  }

  act(label, fn, cx) {
    if (this.busy) return;
    this.busy = label;
    this.result = { text: label, bad: false };
    cx.notify();
    cx.spawn(async (cx) => {
      try {
        const res = await fn();
        const T = this.T;
        const fallback = res?.error === "no-python" ? T.pythonMissing
          : !res?.ok && res?.code != null ? T.exitCode(res.code) : res?.ok ? T.done : T.failed;
        this.result = { text: res?.message || fallback, bad: !res?.ok };
        return res;
      } finally {
        this.busy = null;
        await this.tick(cx);
      }
    });
  }

  // ---------------------------------------------------------------- 对话框

  saveDav(cx) {
    const T = this.T;
    const value = (k) => this.inputs[k].value().trim();
    const user = value("user"), password = this.inputs.password.value(), path = value("path"), base = value("base");
    this.inputs.password.set_value(""); // 不留在界面里
    if (!user || !password) { this.result = { text: T.needAccount, bad: true }; cx.notify(); return; }
    if (this.provider === "custom" && !/^https:\/\//i.test(base)) { this.result = { text: T.needHttps, bad: true }; cx.notify(); return; }
    this.act(T.verifying(PROVIDERS[this.provider].label[this.lang] ?? PROVIDERS[this.provider].label.en), async () => {
      // Herdr 的 exec 写不了 stdin：账号经 ~/.weiming 下的临时文件交给额度桥，它读完立刻删掉
      const file = `${home()}/.weiming/herdr-app-setup-${Date.now()}-${Math.random().toString(36).slice(2)}.json`;
      await writeTextFile(file, JSON.stringify({ provider: this.provider, base, user, password, path }), null);
      const res = await bridge(this.py, ["webdav-setup", `--input-file=${file}`], 60000);
      if (res?.ok) {
        this.editingDav = false;
        for (const k of ["user", "path", "base"]) this.inputs[k].set_value("");
      }
      return res;
    }, cx);
  }

  showQr(kind, cx) {
    const T = this.T;
    this.act(T.makingQr, async () => {
      const info = await bridge(this.py, ["pair", "--matrix"]);
      const part = info?.[kind];
      if (!part) return { ok: false, message: info?.message || T.noPairInfo };
      if (!part.qr) return { ok: false, message: kind === "webdav" ? T.davNotSet : T.noLanAddr };
      if (!part.matrix) return { ok: false, message: T.noQrcode };
      this.qr = { kind, matrix: part.matrix };
      return { ok: true, message: "" };
    }, cx);
  }

  addDir(cx) {
    const path = this.inputs.dir.value().trim();
    if (!path) return;
    this.act(this.T.addingDir, async () => {
      const res = await bridge(this.py, ["dirs", "--tool", this.dirTool, `--add=${path}`], 60000);
      if (res?.ok) { this.inputs.dir.set_value(""); this.addingDir = false; }
      return res;
    }, cx);
  }

  setLang(value, cx) {
    this.act(this.T.setLang, () => bridge(this.py, ["lang", "--set", value]), cx);
  }

  renderLoading() {
    const t = theme();
    return v_flex().id("weiming-dialog").track_focus(this.handle)
      .on_key_down((e, cx) => { if (e.key === "escape") { closeOverlay(props().overlay); cx.stop_propagation(); } })
      .w_full().p(18).gap(12).bg(t.popover).text_color(t.foreground)
      .child(div().text_size(15).font_medium().child("Foregleam 微明"))
      .child(div().text_size(13).text_color(t.dim).child("…"));
  }

  renderDialog() {
    const t = theme();
    const T = this.T;
    const lang = this.lang === "zh" ? "zh" : "en";
    const st = this.status;
    const running = !!st?.running;
    const blocked = !!this.busy || !this.py;
    const dav = st?.webdav, lan = st?.lan;
    const davConfigured = !!dav?.configured;
    const summary = this.summary ?? { level: "warn", text: "…", detail: T.checking };
    const color = { ok: t.ansi2, warn: t.blocked, error: t.blocked, off: t.dim }[summary.level] ?? t.dim;
    const r = (iso) => rel(T, iso);

    const syncRows = [];
    if (dav) {
      syncRows.push([dav.providerName || T.drive, davConfigured ? (dav.lastUpload ? uploadText(T, dav.lastUpload) : T.davWaiting) : T.notSet]);
      if (davConfigured && dav.path) syncRows.push([T.savePath, dav.path]);
    }
    if (lan) {
      syncRows.push([T.lan, lan.listening ? T.port(lan.port) : lan.error ? T.lanOff(lan.error) : T.notListening]);
      if (lan.listening && lan.addresses?.length) syncRows.push([T.addresses, lan.addresses.join(T.listSep)]);
    }
    if (running) syncRows.push([T.uptime, T.startedAt(st.pid, r(st.startedAt))]);
    syncRows.push([T.afterQuit, T.keepsRunning]);

    const showDavForm = st && (!davConfigured || this.editingDav);
    const prov = PROVIDERS[this.provider];
    const fallbackTools = DIR_TOOLS[lang];
    const tools = (st?.dirTools ?? fallbackTools).filter((x) => fallbackTools.some((d) => d.id === x.id));
    const tool = tools.find((x) => x.id === this.dirTool) ?? tools[0];
    const langSetting = st?.lang?.setting ?? "auto";
    const label = (text) => div().text_size(11.5).text_color(t.dim).child(text);

    return v_flex().id("weiming-dialog").track_focus(this.handle)
      .on_key_down((e, cx) => { if (e.key === "escape") { closeOverlay(props().overlay); cx.stop_propagation(); } })
      .w_full().max_h(760).overflow_y_scrollbar().p(18).gap(12).bg(t.popover).text_color(t.foreground)
      // 标题
      .child(h_flex().items_center().gap(8)
        .child(div().flex_1().text_size(15).font_medium().child(T.title))
        .child(div().text_size(11).text_color(t.dim).child("Esc")))
      .child(h_flex().gap(8).items_center()
        .child(div().size(7).rounded(4).bg(color))
        .child(div().text_size(13).child(this.busy ? `↻ ${this.busy}` : summary.text.replace(/^(微明|Foregleam|Firstglow|Weiming) /, "")))
        .child(div().flex_1().min_w(0).text_size(12).text_color(t.dim).child(summary.detail || "")))
      // 按钮
      .child(h_flex().gap(8).flex_wrap()
        .child(button(t, "w-sync", T.sync, (_e, cx) => this.act(T.syncing, () => bridge(this.py, ["sync", "--wait", "90"], 110000), cx), { primary: true, disabled: blocked || !running }))
        .child(running
          ? button(t, "w-stop", T.stop, (_e, cx) => this.act(T.stopping, () => helper(this.py, ["stop"]), cx), { disabled: blocked })
          : button(t, "w-start", T.start, (_e, cx) => this.act(T.starting, () => helper(this.py, ["start"], 60000), cx), { disabled: blocked }))
        .child(button(t, "w-qr-dav", T.qrDav, (_e, cx) => this.showQr("webdav", cx), { disabled: blocked }))
        .child(button(t, "w-qr-lan", T.qrLan, (_e, cx) => this.showQr("lan", cx), { disabled: blocked }))
        .child(button(t, "w-refresh", T.refresh, (_e, cx) => cx.spawn(async (cx) => this.tick(cx)), { disabled: blocked })))
      .when(Boolean(this.result?.text), (el) => el.child(div().text_size(12.5).text_color(this.result.bad ? t.blocked : t.muted).child(this.result.text)))
      // 二维码
      .when(Boolean(this.qr), (el) => el.child(card(t, T.pairTitle, [
        div().text_size(12).text_color(t.muted).child(T.pairHint),
        h_flex().justify_center().child(qrView(this.qr.matrix)),
        div().text_size(12).text_color(t.dim).child(this.qr.kind === "webdav" ? T.davCaption(dav?.providerName || T.drive) : T.lanCaption),
        h_flex().child(button(t, "w-qr-hide", T.hideQr, (_e, cx) => { this.qr = null; cx.notify(); })),
      ])))
      // 同步
      .child(card(t, T.syncCard, [
        ...rows(t, syncRows),
        ...(st && davConfigured && !this.editingDav ? [h_flex().child(button(t, "w-dav-edit", T.changeDav, (_e, cx) => { this.editingDav = true; cx.notify(); }))] : []),
      ]))
      // 设置网盘
      .when(Boolean(showDavForm), (el) => el.child(card(t, davConfigured ? T.changeDav : T.setupDav, [
        h_flex().gap(6).flex_wrap().children(Object.keys(PROVIDERS).map((id) =>
          chip(t, `w-prov-${id}`, PROVIDERS[id].label[lang], id === this.provider, (_e, cx) => { this.provider = id; cx.notify(); }))),
        div().text_size(12).text_color(t.muted).child(`${prov.hint[lang]} ${T.davKept}`),
        ...(this.provider === "custom" ? [label(T.davBase), field(t, this.inputs.base, this.focus.base)] : []),
        label(prov.user[lang]),
        field(t, this.inputs.user, this.focus.user),
        label(T.appPassword),
        field(t, this.inputs.password, this.focus.password),
        label(T.savePathLabel),
        field(t, this.inputs.path, this.focus.path),
        h_flex().gap(8)
          .child(button(t, "w-dav-save", T.saveVerify, (_e, cx) => this.saveDav(cx), { primary: true, disabled: blocked }))
          .when(davConfigured, (el) => el.child(button(t, "w-dav-cancel", T.cancel, (_e, cx) => { this.editingDav = false; this.inputs.password.set_value(""); cx.notify(); }))),
      ])))
      // 数据来源
      .child(card(t, T.sources, (st?.plugins ?? []).length ? st.plugins.map((pl) => h_flex().id(`src-${pl.id}`).w_full().gap(12).items_start()
        .child(div().w(170).text_size(12.5).text_color(t.dim).child(PLUGIN_NAMES[lang][pl.id] ?? pl.id))
        .child(div().flex_1().min_w(0).text_size(12.5)
          .text_color(pl.ok == null ? t.muted : pl.ok ? t.foreground : t.blocked)
          .child(`${pl.ok == null ? "—" : pl.ok ? T.ok : T.failed}  ${sourceText(T, pl)}`))
        .child(div().text_size(12).text_color(t.dim).child(pl.lastRun ? T.checked(r(pl.lastRun)) : T.notRun)))
        : [div().text_size(12.5).text_color(t.dim).child(st ? T.noRecords : "—")]))
      // 其他账号的目录
      .when(Boolean(st), (el) => el.child(card(t, T.dirsCard, [
        div().text_size(12).text_color(t.muted).child(T.dirsHint),
        ...(st?.extraDirs ?? []).map((d, i) => h_flex().id(`dir-${i}`).w_full().gap(12).items_center()
          .child(div().w(170).text_size(12.5).text_color(t.dim).child(d.name))
          .child(div().flex_1().min_w(0).text_size(12.5).text_color(d.exists ? t.foreground : t.blocked).child(d.path + (d.exists ? "" : T.dirGone)))
          .child(button(t, `dir-rm-${i}`, T.remove, (_e, cx) => this.act(T.removingDir, () => bridge(this.py, ["dirs", "--tool", d.tool, `--remove=${d.path}`], 60000), cx), { disabled: blocked }))),
        ...(this.addingDir ? [
          h_flex().gap(6).flex_wrap().children(tools.map((x) => chip(t, `w-tool-${x.id}`, x.name, x.id === tool?.id, (_e, cx) => { this.dirTool = x.id; cx.notify(); }))),
          div().text_size(12).text_color(t.dim).child(tool ? T.dirFill(tool.hint) : ""),
          label(T.dirPath),
          h_flex().gap(8).items_center()
            .child(div().flex_1().min_w(0).child(field(t, this.inputs.dir, this.focus.dir)))
            .child(button(t, "w-dir-pick", T.pickFolder, (_e, cx) => cx.spawn(async (cx) => {
              const folder = await pickFolder({ prompt: T.pickPrompt }).catch(() => null);
              if (folder) { this.inputs.dir.set_value(folder); cx.notify(); }
            }))),
          h_flex().gap(8)
            .child(button(t, "w-dir-add", T.add, (_e, cx) => this.addDir(cx), { primary: true, disabled: blocked || !this.inputs.dir.value().trim() }))
            .child(button(t, "w-dir-cancel", T.cancel, (_e, cx) => { this.addingDir = false; cx.notify(); })),
        ] : [h_flex().child(button(t, "w-dir-open", T.addDir, (_e, cx) => { this.addingDir = true; cx.notify(); }, { disabled: blocked }))]),
      ])))
      // 环境：界面语言
      .when(Boolean(st), (el) => el.child(card(t, T.envCard, [
        h_flex().w_full().gap(12).items_center()
          .child(div().w(120).text_size(12.5).text_color(t.dim).child(T.language))
          .child(h_flex().gap(6).flex_wrap().children(LANGS.map(([value, name]) =>
            chip(t, `w-lang-${value}`, name ?? T.langAuto, value === langSetting, (_e, cx) => {
              if (value !== langSetting && !blocked) this.setLang(value, cx);
            })))),
      ])))
      .child(div().text_size(11.5).text_color(t.dim).child(T.footer));
  }

  render() {
    return this.lang ? this.renderDialog() : this.renderLoading();
  }
}
