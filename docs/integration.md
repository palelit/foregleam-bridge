# Integration guide

[简体中文](integration.zh-CN.md)

Pick the section that fits you:

- [My editor has no Foregleam plugin](#my-editor-has-no-foregleam-plugin): run the bridge on its own, for example with T3 Code, Cursor, VS Code or just a terminal
- [I want to write an editor plugin](#i-want-to-write-an-editor-plugin): control the bridge from the command line
- [I want to connect my own AI tool](#i-want-to-connect-my-own-ai-tool): hand your tool's usage and quotas to the bridge

[PROTOCOL.md](../PROTOCOL.md) describes every field.

## My editor has no Foregleam plugin

The bridge is a standalone program and needs nothing from your editor. If your editor runs the Claude Code, Codex, Antigravity CLI, OpenCode or Muse Code installed on your computer, usage ends up in those tools' own records, and the bridge reads it from there.

### 1. Install

You need Python 3.9 or newer.

```
git clone https://github.com/palelit/foregleam-bridge
cd foregleam-bridge
python -m pip install cryptography qrcode
```

On macOS and Linux, use a virtual environment, and `.venv/bin/python` in every command below:

```
python3 -m venv .venv
.venv/bin/python -m pip install cryptography qrcode
```

### 2. Pair

Choose one:

- **Cloud drive (syncs anywhere):** run `python quota_bridge.py --setup-webdav`, enter your WebDAV drive's account and app password, then scan the code on screen with Foregleam.
- **Same Wi-Fi:** run `python quota_bridge.py start`, then `python quota_bridge.py pair`, and scan the "Same Wi-Fi" code.

The codes contain the decryption key, and the cloud drive one also contains the app password. Don't share screenshots of them.

### 3. Start and check

```
python quota_bridge.py start      # run in the background
python quota_bridge.py status     # is it running, which tools it reads, last upload
python quota_bridge.py sync       # sync now
python quota_bridge.py stop
```

### 4. Run at startup

Replace the paths with your own. If you also have a plugin such as the Orca one, it starts the bridge for you and you can skip this step. Only one copy runs at a time.

**Windows** (PowerShell, no administrator rights needed). This checks every 10 minutes and starts the bridge if it isn't running:

```powershell
$action  = New-ScheduledTaskAction -Execute (Get-Command pythonw).Source -Argument '"C:\path\to\foregleam-bridge\quota_bridge.py" watchdog'
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 10)
$options = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask "Foregleam Bridge" -Action $action -Trigger $trigger -Settings $options
```

To undo: `Unregister-ScheduledTask "Foregleam Bridge"`

**macOS.** Save as `~/Library/LaunchAgents/com.palelit.foregleam-bridge.plist`:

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

To turn it on: `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.palelit.foregleam-bridge.plist`<br>
To undo: `launchctl bootout gui/$(id -u)/com.palelit.foregleam-bridge`, then delete the file

**Linux** (systemd). Save as `~/.config/systemd/user/foregleam-bridge.service`:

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

To turn it on: `systemctl --user enable --now foregleam-bridge`<br>
To undo: `systemctl --user disable --now foregleam-bridge`

Undoing this on Windows or macOS leaves the running copy alone. Stop it with `python quota_bridge.py stop`. On Linux it stops too.

### Several accounts

**Usage:** if you sign in to one tool with several config folders, add the ones other than the default. Usage from all accounts is counted together.

```
python quota_bridge.py dirs --tool claude-code --add ~/.claude_work
python quota_bridge.py dirs --tool codex --add ~/.codex-2
```

**Quotas:** when a source tells accounts apart (for example several accounts signed in to Orca), your phone shows them separately. Give each account a short name so it fits in widgets:

```
python quota_bridge.py accounts                                              # list tools and numbers
python quota_bridge.py accounts --tool claude-code --account 2 --name Work
```

The name is sent to your phone, so don't use an email address.

### Example: T3 Code

T3 Code has no plugin system, so run the bridge on its own as described above. The notes below come from T3 Code's documentation and source code (December 2026). We have not tested them.

- **Usage:** T3 Code runs the Claude Code, Codex and other tools on your computer. They keep their records in their own folders, where the bridge reads them as usual. If you gave a second Claude account its own `CLAUDE_CONFIG_DIR` in T3 Code, add that folder with `dirs`.
- **Quotas:** the bridge does not read quotas from T3 Code. T3 Code recently added `t3 usage limits`, which prints JSON per account (v0.1.17 does not have it yet). To connect it yourself, write a [plugin](#i-want-to-connect-my-own-ai-tool) with this mapping:

| `t3 usage limits` output | Quota line |
|---|---|
| `accounts[].driver` | `tool`, for example `claude-code` for Claude |
| `accounts[].id` | `account`. Leave it out for the main account, signed in to the default folder |
| `accounts[].plan` | `plan` |
| `accounts[].limits.checkedAt` | `readAt` |
| `limits.windows[].usedPercent`, `resetsAt` | `usedPercent`, `resetAt` |
| `limits.windows[].windowDurationMins` × 60 | `windowSeconds` |
| `accounts[].email`, `displayName` | Don't use |

## I want to write an editor plugin

A plugin does two things: run the bridge's commands and show the results. Don't read or write files in `~/.weiming` directly.

1. **Ship the bridge.** Include `quota_bridge.py` and `weiming_bridge/` in your plugin (Apache-2.0; keep `LICENSE` and `NOTICE`), or let users enter the path to their own copy. It needs Python 3.9+ with `cryptography` and `qrcode`.
2. **When the editor starts,** run `start --upgrade --json`. It is fine if a copy is already running: one that is as new or newer stays, an older one is replaced.
3. **Show the status** with `status --json`. Every 30 seconds or so while your panel is open is enough. You can show `message` to users as is.
4. **Set up a cloud drive** with `webdav-setup --json`. Pass the account and app password through stdin, never as command-line arguments.
5. **Pair** with `pair --json --svg` and draw the QR code for the user to scan. It contains a password and a key, so don't log it or send it anywhere.
6. **For a "Sync now" button,** run `sync --json`.

With `--json`, stdout is a single JSON object in UTF-8, and exit code 0 means success. Set the environment variable `WEIMING_HOST_LANG` to `zh` or `en` to make messages follow your editor's language.

A minimal example (Node.js):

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

[PROTOCOL.md, part 4](../PROTOCOL.md#part-4-command-line) lists the commands and the fields they return. See [`hosts/`](../hosts) for working plugins.

## I want to connect my own AI tool

Write usage and quotas as one JSON object per line. The bridge removes duplicates, estimates costs, encrypts and uploads, and the app shows your tool without an app update. There are two ways to hand the lines over.

### Write a plugin

The bridge runs your program on a schedule and reads its stdout. This suits reading from logs or a database.

[`examples/my-tool`](../examples/my-tool) runs as is, with usage and quotas for two accounts. Its data is made up, so try it in a temporary place where it can't mix with your own usage:

```
export WEIMING_HOME=/tmp/weiming-try WEIMING_BRIDGE_CONFIG=/tmp/weiming-try.json
mkdir -p $WEIMING_HOME/plugins
cp -r examples/my-tool $WEIMING_HOME/plugins/
python quota_bridge.py payload
```

In Windows PowerShell:

```powershell
$env:WEIMING_HOME = "$env:TEMP\weiming-try"; $env:WEIMING_BRIDGE_CONFIG = "$env:TEMP\weiming-try.json"
mkdir "$env:WEIMING_HOME\plugins"
cp -r examples\my-tool "$env:WEIMING_HOME\plugins"
python quota_bridge.py payload
```

`my-tool` appears under `tools` and `quotas` in the output. Once you have put in your own code, move the folder to `~/.weiming/plugins/`. Its name must match `id` in the manifest. A running bridge finds it in about a minute.

### Append to a file

If your tool is running anyway, append complete lines to `~/.weiming/inbox/<tool name>.jsonl`. The bridge reads what is new every 30 seconds:

```python
import json, pathlib, time

inbox = pathlib.Path.home() / ".weiming" / "inbox"
inbox.mkdir(parents=True, exist_ok=True)
line = {"type": "usage", "id": "my-tool:session-1:message-1", "ts": time.time(),
        "tool": "my-tool", "model": "claude-opus-5-5", "input": 1200, "output": 340}
with open(inbox / "my-tool.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps(line) + "\n")
```

### Checklist

- `id` is stable and unique: the same call always has the same `id`, so repeats count once.
- A quota's `readAt` is **when the number was actually read**, not when your program ran. If you couldn't get a new number, print nothing.
- When a tool has several accounts, tell them apart with `account`, and leave it out for the main one.
- Don't print prompts, paths or email addresses. The bridge drops unknown fields, but `label`, `plan`, `accountName` and model names go to the phone as they are.
- `status` shows whether your plugin succeeded and how many lines were invalid.
