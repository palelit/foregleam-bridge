// 不依赖 Paseo 的纯逻辑：找 Python、调用额度桥、解析状态、守护判断。和 Orca 外壳的 worker/core.mjs 同一套规则。
import { spawn } from "node:child_process";
import { existsSync, readFileSync, statSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { pick, type Lang } from "../shared/lang";

export const MIN_PYTHON = [3, 9];

export interface PythonInfo {
  found: boolean;
  ok: boolean;
  cmd: string | null;
  exe: string | null;
  version: number[] | null;
  crypto: boolean;
  qrcode: boolean;
  tried: string[];
}

export interface ProcessResult {
  code: number | null;
  stdout: string;
  stderr: string;
  error?: "timeout" | "not-found" | "spawn";
}

export function pythonCandidates(platform: NodeJS.Platform = process.platform, configured = ""): string[][] {
  const list: string[][] = [];
  if (configured.trim()) list.push([configured.trim()]);
  if (platform === "win32") list.push(["py", "-3"], ["python"], ["python3"]);
  else list.push(["python3"], ["python"]);
  return list;
}

const PROBE = [
  "import importlib.util as u, json, sys",
  'print(json.dumps({"exe": sys.executable, "version": list(sys.version_info[:3]),',
  ' "crypto": u.find_spec("cryptography") is not None, "qrcode": u.find_spec("qrcode") is not None}))',
].join("\n");

/** 运行一个进程，收集输出。不经过 shell；input 走 stdin（密码只走这里，不进命令行参数）。 */
export function runProcess(
  cmd: string,
  args: string[],
  {
    timeout = 30000,
    input = null as string | null,
    cwd = undefined as string | undefined,
    env = {} as Record<string, string>,
  } = {},
): Promise<ProcessResult> {
  return new Promise((done) => {
    let child: ReturnType<typeof spawn>;
    try {
      child = spawn(cmd, args, {
        cwd,
        windowsHide: true,
        stdio: ["pipe", "pipe", "pipe"],
        env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1", PYTHONIOENCODING: "utf-8", ...env },
      });
    } catch (error) {
      done({ code: -1, stdout: "", stderr: String((error as Error)?.message ?? error), error: "spawn" });
      return;
    }
    const out: Buffer[] = [];
    const err: Buffer[] = [];
    let finished = false;
    const finish = (result: ProcessResult) => {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      done(result);
    };
    const timer = setTimeout(() => {
      try {
        child.kill();
      } catch {}
      finish({ code: -1, stdout: Buffer.concat(out).toString("utf8"), stderr: Buffer.concat(err).toString("utf8"), error: "timeout" });
    }, timeout);
    child.stdout?.on("data", (d: Buffer) => out.push(d));
    child.stderr?.on("data", (d: Buffer) => err.push(d));
    child.on("error", (e: NodeJS.ErrnoException) =>
      finish({ code: -1, stdout: "", stderr: String(e?.message ?? e), error: e?.code === "ENOENT" ? "not-found" : "spawn" }),
    );
    child.on("close", (code) =>
      finish({ code, stdout: Buffer.concat(out).toString("utf8"), stderr: Buffer.concat(err).toString("utf8") }),
    );
    child.stdin?.on("error", () => {});
    if (input != null) child.stdin?.end(input);
    else child.stdin?.end();
  });
}

export function versionOk(version: unknown, min = MIN_PYTHON): boolean {
  if (!Array.isArray(version)) return false;
  const [a = 0, b = 0] = version as number[];
  return a > min[0] || (a === min[0] && b >= min[1]);
}

/** 依次试候选命令。优先装了 cryptography 的；都没有就返回第一个版本够的（界面提示装依赖）。 */
export async function findPython({
  configured = "",
  platform = process.platform,
  run = runProcess,
}: { configured?: string; platform?: NodeJS.Platform; run?: typeof runProcess } = {}): Promise<PythonInfo> {
  const tried: string[] = [];
  let fallback: PythonInfo | null = null;
  for (const cand of pythonCandidates(platform, configured)) {
    const [cmd, ...pre] = cand;
    tried.push(cand.join(" "));
    const res = await run(cmd, [...pre, "-c", PROBE], { timeout: 15000 });
    let info: { exe?: string; version?: number[]; crypto?: boolean; qrcode?: boolean } | null = null;
    if (res.code === 0) {
      try {
        info = parseJsonOutput(res.stdout);
      } catch {}
    }
    if (!info?.exe || !versionOk(info.version)) continue;
    const entry: PythonInfo = {
      found: true,
      ok: true,
      cmd: cand.join(" "),
      exe: info.exe,
      version: info.version ?? null,
      crypto: !!info.crypto,
      qrcode: !!info.qrcode,
      tried,
    };
    if (entry.crypto) return { ...entry, tried: [...tried] };
    fallback = fallback ?? entry;
  }
  if (fallback) return { ...fallback, tried: [...tried] };
  return { found: false, ok: false, cmd: null, exe: null, version: null, crypto: false, qrcode: false, tried };
}

/** 额度桥输出一个 JSON 对象；取最后一个以 { 开头的完整对象。 */
export function parseJsonOutput(stdout: string): any {
  const text = String(stdout || "").trim();
  if (!text) throw new Error("empty output");
  try {
    return JSON.parse(text);
  } catch {}
  const start = text.lastIndexOf("\n{");
  if (start >= 0) return JSON.parse(text.slice(start + 1));
  throw new Error("no json in output");
}

export interface BridgeLocation {
  entry: string;
  exists: boolean;
  version: string | null;
  root: string | null;
}

/**
 * 插件自带的额度桥在插件目录的 bridge/ 下。Paseo 不告诉插件自己装在哪，
 * 所以从几个起点往上找：带 paseo-plugin.json（id 是 weiming）和 bridge/quota_bridge.py 的目录。
 */
export function locateBridge(starts: string[]): BridgeLocation {
  const seen = new Set<string>();
  for (const start of starts) {
    if (!start) continue;
    let dir = resolve(start);
    for (let i = 0; i < 6; i += 1) {
      if (seen.has(dir)) break;
      seen.add(dir);
      const entry = join(dir, "bridge", "quota_bridge.py");
      if (isWeimingPlugin(dir) && existsSync(entry)) {
        let version: string | null = null;
        try {
          version = JSON.parse(readFileSync(join(dir, "bridge", "BUNDLE.json"), "utf8")).version ?? null;
        } catch {}
        return { entry, exists: true, version, root: dir };
      }
      const parent = dirname(dir);
      if (parent === dir) break;
      dir = parent;
    }
  }
  return { entry: "", exists: false, version: null, root: null };
}

function isWeimingPlugin(dir: string): boolean {
  try {
    const manifest = join(dir, "paseo-plugin.json");
    if (!statSync(manifest).isFile()) return false;
    return JSON.parse(readFileSync(manifest, "utf8")).id === "weiming";
  } catch {
    return false;
  }
}

export function serveArgs(settings: { lanEnabled: boolean; lanPort: number }): string[] {
  const args = ["--port", String(settings.lanPort)];
  if (!settings.lanEnabled) args.push("--no-lan");
  return args;
}

export function relativeTime(iso: string | null | undefined, now = Date.now(), lang: Lang = "zh"): string {
  const t = Date.parse(iso || "");
  if (!Number.isFinite(t)) return "";
  const tr = pick(lang);
  const s = Math.max(0, Math.round((now - t) / 1000));
  if (s < 60) return tr("刚刚", "just now");
  if (s < 3600) return tr(`${Math.floor(s / 60)}分钟前`, `${Math.floor(s / 60)} min ago`);
  if (s < 86400) return tr(`${Math.floor(s / 3600)}小时前`, `${Math.floor(s / 3600)} h ago`);
  return tr(`${Math.floor(s / 86400)}天前`, `${Math.floor(s / 86400)} d ago`);
}

const STALE_UPLOAD_MS = 45 * 60 * 1000;

export interface Summary {
  level: "ok" | "warn" | "error" | "off";
  text: string;
  detail: string;
}

function clock(iso: string | null | undefined): string {
  const t = Date.parse(iso || "");
  if (!Number.isFinite(t)) return "";
  const d = new Date(t);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

/** 侧边栏那一行和状态页标题用的短句。品牌名中文界面是「微明」，英文界面是「Foregleam」。 */
export function summarize(
  status: any,
  ctx: { python?: PythonInfo | null; bridge?: BridgeLocation | null; startError?: { short: string; message: string } | null; userStopped?: boolean },
  now = Date.now(),
  lang: Lang = "zh",
): Summary {
  const tr = pick(lang);
  const brand = tr("微明", "Foregleam");
  const { python, bridge, startError, userStopped } = ctx;
  if (python && !python.found) return { level: "error", text: `${brand} ⚠ ${tr("未找到 Python", "Python not found")}`, detail: tr("需要 Python 3.9 以上", "Needs Python 3.9 or later") };
  if (bridge && !bridge.exists) return { level: "error", text: `${brand} ⚠ ${tr("找不到额度桥", "Bridge missing")}`, detail: tr("插件目录里没有 bridge/", "No bridge/ folder in the plugin") };
  if (!status) return { level: "warn", text: `${brand} …`, detail: tr("正在检查额度桥", "Checking the bridge") };
  if (!status.running) {
    if (userStopped) return { level: "off", text: `${brand} ${tr("已停止", "stopped")}`, detail: tr("在微明页面点「启动」", "Press Start on the Foregleam page") };
    if (startError) return { level: "error", text: `${brand} ⚠ ${startError.short}`, detail: startError.message };
    return { level: "warn", text: `${brand} ${tr("未运行", "not running")}`, detail: tr("额度桥没有在运行", "The bridge is not running") };
  }
  const dav = status.webdav || {};
  const lan = status.lan || {};
  const up = dav.lastUpload;
  const name = dav.providerName || tr("网盘", "cloud drive");
  const failing = (status.plugins || []).filter((p: any) => p.enabled && p.ok === false).map((p: any) => p.id);
  const extra = failing.length ? tr(`；读取失败：${failing.join("、")}`, `; failed to read: ${failing.join(", ")}`) : "";
  if (dav.configured) {
    if (!up) return { level: "warn", text: `${brand} ↻ ${tr("等待首次同步", "waiting for first sync")}`, detail: tr("第一轮读取完成后上传", "Uploads after the first read") + extra };
    if (!up.ok) {
      if (up.reason === "rate" || up.http === 429) {
        const at = clock(up.retryAt);
        return {
          level: "warn",
          text: `${brand} ⏳ ${tr("网盘限流", "rate limited")}`,
          detail: tr(`${name}暂时限流，不是配置问题，${at ? at + " " : "稍后"}自动重试`, `${name} is rate limiting; your settings are fine. Retrying ${at ? "at " + at : "shortly"}`),
        };
      }
      if (up.reason === "auth") return { level: "error", text: `${brand} ⚠ ${tr("账号被拒绝", "sign-in rejected")}`, detail: tr(`${name}拒绝了账号或应用密码（HTTP ${up.http}）`, `${name} rejected the account or app password (HTTP ${up.http})`) };
      return {
        level: "error",
        text: `${brand} ⚠ ${tr("上传失败", "upload failed")}`,
        detail: tr(`${name}返回 HTTP ${up.http ?? "?"}，${relativeTime(up.at, now, lang)}`, `${name} returned HTTP ${up.http ?? "?"}, ${relativeTime(up.at, now, lang)}`) + extra,
      };
    }
    const age = now - Date.parse(up.at);
    const when = relativeTime(up.at, now, lang);
    if (Number.isFinite(age) && age > STALE_UPLOAD_MS) return { level: "warn", text: `${brand} ⚠ ${tr(`${when}同步`, `synced ${when}`)}`, detail: tr("很久没有上传了", "No upload for a long time") + extra };
    return { level: failing.length ? "warn" : "ok", text: `${brand} ✓ ${tr(`${when}同步`, `synced ${when}`)}`, detail: tr(`已同步到${name}（${when}）`, `Synced to ${name} (${when})`) + extra };
  }
  if (lan.listening) return { level: failing.length ? "warn" : "ok", text: `${brand} ✓ ${tr("局域网", "LAN")}`, detail: tr(`局域网端口 ${lan.port}，网盘未设置`, `LAN port ${lan.port}; no cloud drive set up`) + extra };
  if (lan.error) return { level: "error", text: `${brand} ⚠ ${tr("局域网没开", "LAN off")}`, detail: String(lan.error) };
  return { level: "warn", text: `${brand} ${tr("未配对", "not paired")}`, detail: tr("网盘和局域网都没开，打开微明页面设置", "Neither cloud drive nor LAN is on; open the Foregleam page to set one up") };
}

export function describeStartError(result: any, settings: { lanPort: number }, lang: Lang = "zh"): { short: string; message: string } {
  const tr = pick(lang);
  if (!result) return { short: tr("启动失败", "Failed to start"), message: tr("没有输出", "No output") };
  if (result.error === "port-in-use") return { short: tr(`端口 ${settings.lanPort} 被占用`, `Port ${settings.lanPort} in use`), message: result.message || "" };
  return { short: tr("启动失败", "Failed to start"), message: result.message || result.error || "" };
}

export const BACKOFF_BASE_MS = 30 * 1000;
export const BACKOFF_MAX_MS = 5 * 60 * 1000;

/** 要不要拉起额度桥。first：插件刚启动的第一次检查（不看 autoRestart，除非用户点过停止）。 */
export function decideWatchdog({
  status,
  autoRestart = true,
  userStopped = false,
  first = false,
  failures = 0,
  lastAttemptAt = 0,
  now = Date.now(),
}: {
  status: any;
  autoRestart?: boolean;
  userStopped?: boolean;
  first?: boolean;
  failures?: number;
  lastAttemptAt?: number;
  now?: number;
}): { action: "none" | "wait" | "start" | "upgrade"; reason: string } {
  if (!status) return { action: "none", reason: "unknown" };
  if (status.running) {
    // 旧版额度桥没有 build 指纹，记作 legacy（额度桥那边也把它当作更旧的）
    const running = status.runningBuild?.sha || "legacy";
    if (status.build?.sha && running !== status.build.sha) return { action: "upgrade", reason: running };
    return { action: "none", reason: "running" };
  }
  if (userStopped) return { action: "none", reason: "user-stopped" };
  if (!first && !autoRestart) return { action: "none", reason: "auto-restart-off" };
  if (failures > 0) {
    const wait = Math.min(BACKOFF_MAX_MS, BACKOFF_BASE_MS * 2 ** (failures - 1));
    if (now - lastAttemptAt < wait) return { action: "wait", reason: "backoff" };
  }
  return { action: "start", reason: first ? "activate" : "watchdog" };
}
