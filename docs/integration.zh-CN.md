# 接入指南

[English](integration.md)

按你的情况选一节：

- [我用的编辑器没有微明插件](#我用的编辑器没有微明插件)：单独运行额度桥，例如 T3 Code、Cursor、VS Code 或只用终端
- [我想给编辑器写插件](#我想给编辑器写插件)：用命令行控制额度桥
- [我想接入自己的 AI 工具](#我想接入自己的-ai-工具)：把工具的用量和额度交给额度桥

字段的完整说明在 [PROTOCOL.zh-CN.md](../PROTOCOL.zh-CN.md)。

## 我用的编辑器没有微明插件

额度桥是独立程序，不需要编辑器配合。只要你的编辑器调用的是电脑上装的 Claude Code、Codex、Antigravity CLI、OpenCode 或 Muse Code，用量就会留在这些工具自己的记录里，额度桥能直接读到。

### 1. 安装

需要 Python 3.9 或更新。

```
git clone https://github.com/palelit/foregleam-bridge
cd foregleam-bridge
python -m pip install cryptography qrcode
```

macOS 和 Linux 上建议装在虚拟环境里，后面的命令都用 `.venv/bin/python`：

```
python3 -m venv .venv
.venv/bin/python -m pip install cryptography qrcode
```

### 2. 配对

任选一种：

- **网盘（在哪里都能同步）：** `python quota_bridge.py --setup-webdav`，按提示填 WebDAV 网盘的账号和应用密码，然后用微明扫屏幕上的二维码。
- **同一 Wi-Fi：** 先 `python quota_bridge.py start`，再 `python quota_bridge.py pair`，扫「同一 Wi-Fi」那个码。

二维码里有解密密钥，网盘那个还有应用密码，不要截图发给别人。

### 3. 启动和检查

```
python quota_bridge.py start      # 在后台运行
python quota_bridge.py status     # 看是否在运行、读到了哪些工具、上次上传
python quota_bridge.py sync       # 马上同步一次
python quota_bridge.py stop
```

### 4. 开机自动运行

把路径换成你自己的。如果你也装了 Orca 等插件，它们会启动额度桥，可以跳过这步；同时只会运行一份。

**Windows**（PowerShell，不需要管理员）。每 10 分钟检查一次，没在运行就启动：

```powershell
$action  = New-ScheduledTaskAction -Execute (Get-Command pythonw).Source -Argument '"C:\path\to\foregleam-bridge\quota_bridge.py" watchdog'
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 10)
$options = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask "Foregleam Bridge" -Action $action -Trigger $trigger -Settings $options
```

取消：`Unregister-ScheduledTask "Foregleam Bridge"`

**macOS**。存成 `~/Library/LaunchAgents/com.palelit.foregleam-bridge.plist`：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.palelit.foregleam-bridge</string>
  <key>ProgramArguments</key>
  <array>
    <string>/path/to/foregleam-bridge/.venv/bin/python</string>
    <string>/path/to/foregleam-bridge/quota_bridge.py</string>
    <string>watchdog</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>StartInterval</key><integer>600</integer>
  <key>AbandonProcessGroup</key><true/>
</dict>
</plist>
```

启用：`launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.palelit.foregleam-bridge.plist`<br>
取消：`launchctl bootout gui/$(id -u)/com.palelit.foregleam-bridge`，再删掉这个文件

**Linux**（systemd）。存成 `~/.config/systemd/user/foregleam-bridge.service`：

```ini
[Unit]
Description=Foregleam quota bridge

[Service]
ExecStart=/path/to/foregleam-bridge/.venv/bin/python /path/to/foregleam-bridge/quota_bridge.py serve
Restart=on-failure
RestartSec=60

[Install]
WantedBy=default.target
```

启用：`systemctl --user enable --now foregleam-bridge`<br>
取消：`systemctl --user disable --now foregleam-bridge`

取消自动运行后，已经在后台的那份要再用 `python quota_bridge.py stop` 停掉（Linux 会一起停）。

### 多个账号

**用量**：同一个工具用几个配置目录分开登录时，把默认目录之外的加进来。所有账号的用量合并统计。

```
python quota_bridge.py dirs --tool claude-code --add ~/.claude_work
python quota_bridge.py dirs --tool codex --add ~/.codex-2
```

**额度**：来源能区分账号时（例如 Orca 里登录了多个账号），手机上会分开显示。给账号起个短名，两三个字最合适，小组件放得下：

```
python quota_bridge.py accounts                                              # 看工具和编号
python quota_bridge.py accounts --tool claude-code --account 2 --name 工作
```

名字会传到手机，所以不要用邮箱。

### 例子：T3 Code

T3 Code 没有插件系统，按上面的步骤单独运行额度桥就行。以下内容来自 T3 Code 的文档和源码（2026 年 12 月），我们没有实际测试过。

- **用量：** T3 Code 运行的是你电脑上的 Claude Code、Codex 等，记录写在它们自己的目录里，额度桥照常读取。在 T3 Code 里给第二个 Claude 账号设置了 `CLAUDE_CONFIG_DIR` 的话，用上面的 `dirs` 把那个目录加进来。
- **额度：** 额度桥目前不读 T3 Code 的额度。T3 Code 新加的 `t3 usage limits` 会按账号输出 JSON（v0.1.17 还没有这个命令）。想自己接的话，写一个[插件](#我想接入自己的-ai-工具)，对应关系如下：

| `t3 usage limits` 的输出 | 额度行 |
|---|---|
| `accounts[].driver` | `tool`，例如 Claude 对应 `claude-code` |
| `accounts[].id` | `account`；默认目录登录的主账号不要填 |
| `accounts[].plan` | `plan` |
| `accounts[].limits.checkedAt` | `readAt` |
| `limits.windows[].usedPercent`、`resetsAt` | `usedPercent`、`resetAt` |
| `limits.windows[].windowDurationMins` × 60 | `windowSeconds` |
| `accounts[].email`、`displayName` | 不要用 |

## 我想给编辑器写插件

插件只做两件事：运行额度桥的命令，显示结果。不要直接读写 `~/.weiming` 里的文件。

1. **带上额度桥。** 把 `quota_bridge.py` 和 `weiming_bridge/` 放进插件（Apache-2.0，请保留 `LICENSE` 和 `NOTICE`），或者让用户填已下载的路径。需要 Python 3.9+ 和 `cryptography`、`qrcode`。
2. **编辑器启动时**运行 `start --upgrade --json`。已经有一份在运行也没关系：同样新或更新的会留着，更旧的会被换掉。
3. **显示状态**用 `status --json`。界面打开时每 30 秒左右查一次就够了，`message` 可以直接显示给用户。
4. **设置网盘**用 `webdav-setup --json`，账号和应用密码从 stdin 传，不要放在命令行参数里。
5. **配对**用 `pair --json --svg`，把二维码画出来给用户扫。里面有密码和密钥，不要写进日志，也不要传到别处。
6. **「立即同步」按钮**用 `sync --json`。

每条命令加 `--json` 后，stdout 只有一个 JSON 对象，编码是 UTF-8；退出码 0 表示成功。设置环境变量 `WEIMING_HOST_LANG=zh` 或 `en`，提示文字就跟随编辑器的语言。

最小的例子（Node.js）：

```js
import { execFile } from 'node:child_process'

function bridge(...args) {
  return new Promise((resolve, reject) => {
    execFile('python', ['-I', '/path/to/quota_bridge.py', ...args, '--json'],
      { encoding: 'utf8', timeout: 60000, windowsHide: true },
      (error, stdout) => {
        try { resolve(JSON.parse(stdout)) } catch { reject(error ?? new Error('No JSON from the bridge')) }
      })
  })
}

await bridge('start', '--upgrade')
const status = await bridge('status')
console.log(status.running, status.webdav.lastUpload?.message)
```

命令和返回字段见 [PROTOCOL.zh-CN.md 第四部分](../PROTOCOL.zh-CN.md#第四部分外壳插件调用约定)。现成的实现可以参考 [`hosts/`](../hosts)。

## 我想接入自己的 AI 工具

把用量和额度写成一行一个 JSON，额度桥负责去重、估价、加密和上传，App 会自动显示，不用等 App 更新。有两种交法：

### 写一个插件

额度桥定时运行你的程序，读它的 stdout。适合从日志或数据库里读数据。

[`examples/my-tool`](../examples/my-tool) 是一个能直接运行的例子，有用量和两个账号的额度：

例子里是编造的数据，先在临时位置试，不会混进你自己的用量：

```
export WEIMING_HOME=/tmp/weiming-try WEIMING_BRIDGE_CONFIG=/tmp/weiming-try.json
mkdir -p $WEIMING_HOME/plugins
cp -r examples/my-tool $WEIMING_HOME/plugins/
python quota_bridge.py payload
```

Windows PowerShell：

```powershell
$env:WEIMING_HOME = "$env:TEMP\weiming-try"; $env:WEIMING_BRIDGE_CONFIG = "$env:TEMP\weiming-try.json"
mkdir "$env:WEIMING_HOME\plugins"
cp -r examples\my-tool "$env:WEIMING_HOME\plugins"
python quota_bridge.py payload
```

输出的 `tools` 和 `quotas` 里会有 `my-tool`。换成你自己的代码后，把文件夹放进 `~/.weiming/plugins/`，文件夹名和清单里的 `id` 要一致；正在运行的额度桥一分钟左右会发现它。

### 往文件里追加

你的工具本身在运行时，直接往 `~/.weiming/inbox/<工具名>.jsonl` 追加完整的行即可，额度桥每 30 秒读一次新增部分：

```python
import json, pathlib, time

inbox = pathlib.Path.home() / ".weiming" / "inbox"
inbox.mkdir(parents=True, exist_ok=True)
line = {"type": "usage", "id": "my-tool:session-1:message-1", "ts": time.time(),
        "tool": "my-tool", "model": "claude-opus-5-5", "input": 1200, "output": 340}
with open(inbox / "my-tool.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps(line) + "\n")
```

### 检查清单

- `id` 稳定且唯一：同一次调用每次输出都是同一个 `id`，重复了也只算一次。
- 额度的 `readAt` 填**真正读到数字的时间**，不是程序运行的时间。拿不到新数字就不要输出。
- 同一个工具有多个账号时用 `account` 区分，主账号不填。
- 不要输出提示词、路径或邮箱。额度桥会丢掉多余的字段，但 `label`、`plan`、`accountName` 和模型名会原样传到手机。
- `status` 里能看到插件是否成功、有几行无效。
