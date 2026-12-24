// 守护额度桥：Paseo 运行期间每 45 秒看一次，没跑就拉起，跑的是旧版就换成插件自带的新版。
// 额度桥自己脱离 Paseo 运行（start 子命令），采集和上传都由它做；这里只做启动、查询和转发指令。
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import type { ActionResult, BridgeSettings, BridgeState } from "../shared/contracts";
import { normalizeLang, pick, resolveLang, type Lang, type LangSetting } from "../shared/lang";
import * as core from "./core";

const PYTHON_RETRY_MS = 5 * 60 * 1000;
const POLL_MS = 45 * 1000;
const DEFAULTS: BridgeSettings = { autoRestart: true, lanEnabled: true, lanPort: 4188, pythonPath: "" };

function weimingHome(): string {
  return process.env.WEIMING_HOME || join(homedir(), ".weiming");
}

/** 用户点过「停止」就记在 ~/.weiming/paseo-host.json，Paseo 重启后也不自动拉起。 */
function readUserStopped(): boolean {
  try {
    return JSON.parse(readFileSync(join(weimingHome(), "paseo-host.json"), "utf8")).userStopped === true;
  } catch {
    return false;
  }
}

function writeUserStopped(value: boolean): void {
  try {
    const file = join(weimingHome(), "paseo-host.json");
    mkdirSync(dirname(file), { recursive: true });
    writeFileSync(file, JSON.stringify({ userStopped: value }) + "\n", "utf8");
  } catch {}
}

function clean(value: string, max: number): string {
  return value.trim().slice(0, max);
}

export class BridgeHost {
  private python: core.PythonInfo | null = null;
  private pythonKey: string | null = null;
  private pythonCheckedAt = 0;
  private bridge: core.BridgeLocation | null = null;
  private status: any = null;
  private startError: { short: string; message: string } | null = null;
  private userStopped = readUserStopped();
  private settings: BridgeSettings = DEFAULTS;
  private checkedAt: string | null = null;
  private busy: string | null = null;
  private failures = 0;
  private lastAttemptAt = 0;
  private first = true;
  private upgradeTried: string | null = null;
  private polling: Promise<void> | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private stopped = false;
  /** 界面最近一次告诉后台的语言（Paseo 的 locale）。调额度桥时放在 WEIMING_HOST_LANG。 */
  private locale: string | null = null;

  constructor(
    private readonly searchFrom: string[],
    private readonly log: (message: string) => void,
  ) {}

  /** 界面带来的语言；变了就重新读一次状态，让额度桥的提示换成新语言。 */
  setLocale(locale: string | undefined): void {
    if (!locale || !normalizeLang(locale)) return;
    const changed = normalizeLang(locale) !== normalizeLang(this.locale);
    this.locale = locale;
    if (changed && this.checkedAt) void this.poll();
  }

  /** 实际显示的语言：额度桥里用户选的 > Paseo 的语言 > 额度桥按系统语言算的。 */
  lang(): Lang {
    const system = Intl.DateTimeFormat().resolvedOptions().locale;
    return resolveLang(this.status?.lang?.setting, this.locale, this.status?.lang?.effective ?? system);
  }

  private t(zh: string, en: string): string {
    return pick(this.lang())(zh, en);
  }

  setSettings(values: Partial<BridgeSettings> | null): void {
    this.settings = { ...DEFAULTS, ...(values ?? {}) };
  }

  begin(): void {
    void this.poll().finally(() => this.schedule());
  }

  dispose(): void {
    this.stopped = true;
    if (this.timer) clearTimeout(this.timer);
    // 额度桥不随 Paseo 退出：手机靠它持续同步
  }

  private schedule(): void {
    if (this.stopped) return;
    this.timer = setTimeout(() => {
      void this.poll().finally(() => this.schedule());
    }, POLL_MS);
  }

  private async ensurePython(): Promise<void> {
    const key = this.settings.pythonPath;
    const stale = !this.python?.found && Date.now() - this.pythonCheckedAt > PYTHON_RETRY_MS;
    if (this.python && key === this.pythonKey && !stale) return;
    this.python = await core.findPython({ configured: key });
    this.pythonKey = key;
    this.pythonCheckedAt = Date.now();
    this.log(this.python.found ? `Python：${this.python.cmd} ${this.python.version?.join(".")}` : `Python：没找到（试过 ${this.python.tried.join("、")}）`);
  }

  /** 调额度桥的一个子命令，返回它的 JSON。 */
  private async call(args: string[], { timeout = 30000, input = null as string | null } = {}): Promise<any> {
    if (!this.python?.found || !this.python.exe || !this.bridge?.exists) {
      return { ok: false, error: "not-ready", message: this.t("没有 Python 或额度桥", "Python or the bridge is missing") };
    }
    const res = await core.runProcess(this.python.exe, [this.bridge.entry, ...args, "--json"], {
      timeout,
      input,
      cwd: dirname(this.bridge.entry),
      env: this.locale ? { WEIMING_HOST_LANG: this.locale } : {},
    });
    if (res.error === "timeout") return { ok: false, error: "timeout", message: this.t(`${args[0]} 超时`, `${args[0]} timed out`) };
    try {
      return core.parseJsonOutput(res.stdout);
    } catch {
      const tail = (res.stderr || "").trim().split("\n").pop() || "";
      return { ok: false, error: "bad-output", message: tail.slice(0, 200) || this.t(`退出码 ${res.code}`, `exit code ${res.code}`) };
    }
  }

  private async start(): Promise<any> {
    this.lastAttemptAt = Date.now();
    const result = await this.call(["start", "--upgrade", ...core.serveArgs(this.settings)], { timeout: 45000 });
    if (result.ok) {
      this.failures = 0;
      this.startError = null;
      this.log(result.upgraded ? `已换成插件自带的新版额度桥（pid ${result.pid}）` : result.started ? `额度桥已启动（pid ${result.pid}）` : "额度桥已经在运行");
    } else {
      this.failures += 1;
      this.startError = core.describeStartError(result, this.settings, this.lang());
      this.log(`额度桥启动失败：${result.error ?? ""} ${result.message ?? ""}`);
    }
    return result;
  }

  private async readStatus(): Promise<void> {
    const status = await this.call(["status"], { timeout: 30000 });
    this.status = typeof status.running === "boolean" ? status : null;
  }

  private async pollOnce(): Promise<void> {
    this.userStopped = readUserStopped();
    await this.ensurePython();
    if (!this.bridge?.exists) {
      this.bridge = core.locateBridge(this.searchFrom);
      this.log(this.bridge.exists ? `额度桥：${this.bridge.entry}（${this.bridge.version ?? "?"}）` : `找不到额度桥，查过：${this.searchFrom.join("；")}`);
    }
    if (this.python?.found && this.bridge.exists) {
      await this.readStatus();
      const decision = core.decideWatchdog({
        status: this.status,
        autoRestart: this.settings.autoRestart,
        userStopped: this.userStopped,
        first: this.first,
        failures: this.failures,
        lastAttemptAt: this.lastAttemptAt,
      });
      // upgrade：正在跑的是另一份额度桥（比如 Orca 插件带的），交给 start --upgrade 判断谁新；每个版本只试一次
      const tryUpgrade = decision.action === "upgrade" && this.upgradeTried !== decision.reason;
      if ((decision.action === "start" || tryUpgrade) && !this.stopped) {
        if (tryUpgrade) this.upgradeTried = decision.reason;
        await this.start();
        await this.readStatus();
      }
    } else {
      this.status = null;
    }
    this.first = false;
    this.checkedAt = new Date().toISOString();
  }

  poll(): Promise<void> {
    if (!this.polling) {
      this.polling = this.pollOnce()
        .catch((error) => this.log(`检查出错：${(error as Error)?.message ?? error}`))
        .finally(() => {
          this.polling = null;
        });
    }
    return this.polling;
  }

  async state(refresh = false): Promise<BridgeState> {
    if (refresh || !this.checkedAt) await this.poll();
    return this.snapshot();
  }

  snapshot(): BridgeState {
    const p = this.python;
    const lang = this.lang();
    const summary = this.busy
      ? { level: "warn" as const, text: `${pick(lang)("微明", "Foregleam")} ↻ ${this.busy}`, detail: this.busy }
      : core.summarize(this.status, { python: p, bridge: this.bridge, startError: this.startError, userStopped: this.userStopped }, Date.now(), lang);
    return {
      python: p ? { found: p.found, ok: p.ok, cmd: p.cmd, version: p.version, crypto: p.crypto, qrcode: p.qrcode, tried: p.tried } : null,
      bridge: this.bridge ? { exists: this.bridge.exists, version: this.bridge.version } : null,
      status: this.status,
      summary,
      startError: this.startError,
      userStopped: this.userStopped,
      settings: { autoRestart: this.settings.autoRestart, lanEnabled: this.settings.lanEnabled, lanPort: this.settings.lanPort },
      checkedAt: this.checkedAt,
      busy: this.busy,
      lang,
    };
  }

  private async withBusy<T>(label: string, fn: () => Promise<T>): Promise<T> {
    this.busy = label;
    try {
      return await fn();
    } finally {
      this.busy = null;
      await this.poll();
    }
  }

  private result(raw: any, fallback: string): ActionResult {
    return {
      ok: !!raw?.ok,
      error: raw?.ok ? null : String(raw?.error ?? "failed"),
      message: String(raw?.message || (raw?.ok ? fallback : this.t("失败", "Failed"))),
    };
  }

  async sync(): Promise<ActionResult> {
    if (!this.status?.running) {
      await this.poll();
      if (!this.status?.running) return { ok: false, error: "not-running", message: this.t("额度桥没有在运行", "The bridge is not running") };
    }
    const raw = await this.withBusy(this.t("同步中", "syncing"), () => this.call(["sync", "--wait", "90"], { timeout: 110000 }));
    return this.result(raw, this.t("已同步", "Synced"));
  }

  async startByUser(): Promise<ActionResult> {
    writeUserStopped(false);
    this.userStopped = false;
    this.failures = 0;
    return this.result(await this.withBusy(this.t("启动中", "starting"), () => this.start()), this.t("已启动", "Started"));
  }

  async stopByUser(): Promise<ActionResult> {
    writeUserStopped(true);
    this.userStopped = true;
    const raw = await this.withBusy(this.t("停止中", "stopping"), () => this.call(["stop"], { timeout: 30000 }));
    return this.result(raw, this.t("已停止", "Stopped"));
  }

  /** 界面语言设置：存在额度桥配置里（所有外壳共用），改完重新读状态。 */
  async setLang(setting: LangSetting): Promise<ActionResult> {
    const raw = await this.call(["lang", "--set", setting], { timeout: 30000 });
    await this.poll();
    return this.result(raw, this.t("已保存", "Saved"));
  }

  async pair() {
    const info = await this.call(["pair", "--svg", ...core.serveArgs(this.settings)], { timeout: 30000 });
    if (!info?.webdav) {
      return { ok: false, message: String(info?.message || this.t("读不到配对信息", "Could not read the pairing info")), webdav: null, lan: null, qrcodeMissing: false };
    }
    // 只把二维码图片交给界面；二维码里的明文（含应用密码和密钥）不传
    return {
      ok: true,
      message: "",
      webdav: {
        configured: !!info.webdav.configured,
        svg: info.webdav.svg || null,
        hasQr: !!info.webdav.qr,
        providerName: this.status?.webdav?.providerName ?? null,
      },
      lan: { svg: info.lan?.svg || null, hasQr: !!info.lan?.qr, port: info.lan?.port ?? null, addresses: info.lan?.addresses || [] },
      qrcodeMissing: (!!info.webdav.qr && !info.webdav.svg) || (!!info.lan?.qr && !info.lan?.svg),
    };
  }

  async dirs(input: { action: "add" | "remove"; tool: string; path: string }): Promise<ActionResult> {
    const path = clean(input.path, 1000);
    if (!path) return { ok: false, error: "missing", message: this.t("请填写目录", "Enter a folder") };
    // 用 --add=路径 的写法，路径以 - 开头也不会被当成参数
    const flag = input.action === "add" ? `--add=${path}` : `--remove=${path}`;
    const label = input.action === "add" ? this.t("添加目录", "adding folder") : this.t("移除目录", "removing folder");
    const raw = await this.withBusy(label, () => this.call(["dirs", "--tool", input.tool, flag], { timeout: 60000 }));
    return this.result(raw, this.t("已保存", "Saved"));
  }

  async webdavSetup(input: { provider: "jianguoyun" | "koofr" | "custom"; base: string; user: string; password: string; path: string }): Promise<ActionResult> {
    const user = clean(input.user, 200);
    const password = clean(input.password, 200);
    const path = clean(input.path, 200);
    const base = input.provider === "custom" ? clean(input.base, 300) : "";
    if (!user || !password) return { ok: false, error: "missing", message: this.t("请填写账号和应用密码", "Enter the account and app password") };
    if (input.provider === "custom" && !/^https:\/\//i.test(base)) {
      return { ok: false, error: "bad-url", message: this.t("WebDAV 地址要以 https:// 开头", "The WebDAV address must start with https://") };
    }
    const raw = await this.withBusy(this.t("设置网盘", "setting up the drive"), () =>
      this.call(["webdav-setup"], { timeout: 45000, input: JSON.stringify({ provider: input.provider, base, user, password, path }) }),
    );
    return this.result(raw, this.t("已保存", "Saved"));
  }
}
