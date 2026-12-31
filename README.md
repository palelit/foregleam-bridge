# Foregleam Quota Bridge

[简体中文](README.zh-CN.md)

The quota bridge reads how much of your AI coding quota and how many tokens you have used on this computer, encrypts a summary, and sends it to the **Foregleam** (微明) iPhone and Apple Watch app.

> The Foregleam app is not on the App Store yet. Until it is, the bridge runs but there is nothing to pair it with.

It reads local records of Claude Code, Codex, Gemini (Antigravity CLI), OpenCode and Muse Code. Quota percentages come from Orca or the herdr-usage plugin when you have one of them.

## Install

You need Python 3.9 or newer and two packages:

```
python -m pip install cryptography qrcode
```

Then pick the tool you already use. Each plugin contains the same bridge, and only one copy runs at a time, so installing several is fine.

| Tool | Install |
|---|---|
| Orca | `orca plugin install palelit/foregleam-orca` |
| Paseo | `paseo plugin add git:palelit/foregleam-bridge:hosts/paseo` |
| herdr (terminal) | `herdr plugin install palelit/foregleam-bridge/hosts/herdr` |
| Herdr desktop app | Clone this repository, then `python hosts/herdr-app/install.py` |
| Anything else (T3 Code, Cursor, VS Code, a plain terminal…) | Run the bridge on its own: see the [integration guide](docs/integration.md#my-editor-has-no-foregleam-plugin) |

## Where your data goes

- **Only to you.** The summary goes to your own WebDAV drive (Koofr, Jianguoyun or any other), or straight to your phone on the same Wi-Fi. It never goes through Foregleam’s servers.
- **Encrypted.** It is encrypted with AES-256-GCM before upload. The key is only in the pairing QR code and in `~/.weiming-bridge.json` on this computer. That file also holds your drive's app password, so keep it private.
- **What is sent:** quota percentages, reset times, plan names, token counts and estimated cost by day (today also by hour), model names, and the short names you give your accounts. Prompts, conversations, file paths, account IDs and email addresses are never sent. [PROTOCOL.md](PROTOCOL.md) lists every field.
- **No analytics or telemetry.**
- **Gemini plan name:** when your quota data has no plan name, the bridge runs your own installed `agy` in the background once a day to read it. No prompt is sent and no quota is used; `agy` contacts Google as it normally does. To turn this off, add `"disabledPlugins": ["agy-plan"]` to `~/.weiming-bridge.json`.

Costs are estimates based on public API prices, not your bill.

## Several accounts

Quotas of different accounts are shown separately when the source tells them apart, and usage is counted together. See [Several accounts](docs/integration.md#several-accounts) for adding folders and naming accounts.

## Connect your own tool or editor

- [Integration guide](docs/integration.md): run the bridge at startup, write an editor plugin, or send usage and quotas from your own tool
- [PROTOCOL.md](PROTOCOL.md): the full data format and command line reference
- [`examples/my-tool`](examples/my-tool): a small plugin that runs as is

## Repository layout

| Path | Contents |
|---|---|
| `quota_bridge.py`, `weiming_bridge/` | The bridge |
| `hosts/` | One thin plugin per tool |
| `hosts/*/bridge/`, `hosts/herdr-app/weiming/.bridge/` | Generated copies of the bridge. Don't edit them |
| `docs/`, `PROTOCOL.md`, `examples/` | Integration guide, data format, example plugin |

The Orca plugin is published from its own repository because Orca needs the plugin at the repository root. `scripts/export_orca.py` generates it from `hosts/orca/`.

## Develop

```
python -m pip install -r requirements.txt
python -I tests/run_all.py                # all tests, no network needed
python -I scripts/bundle_bridge.py        # after changing the bridge: refresh the copies in each plugin
```

For a release, raise `VERSION` in `weiming_bridge/__init__.py`. When several plugins are installed, the bridge with the highest version runs.

"Weiming" (微明) is the app's Chinese name, which is why it appears in file and folder names. Code comments are in Chinese.

## License

[Apache-2.0](LICENSE). Third-party code and price data are listed in [weiming_bridge/NOTICE](weiming_bridge/NOTICE).

Foregleam is an independent project and is not affiliated with the tools and companies named above.
