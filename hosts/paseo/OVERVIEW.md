Foregleam quota bridge keeps the Foregleam iPhone app up to date with how much AI coding you do on this computer.

It starts a small Python service (the quota bridge) that reads local usage records of Claude Code, Codex, Gemini (Antigravity CLI), OpenCode and Muse Code, encrypts a daily summary, and uploads it to your own WebDAV drive (Koofr by default, Jianguoyun, or any WebDAV server). The phone can also read it directly over the same Wi-Fi. The service keeps running after Paseo quits, and only one copy runs even when another host app such as Orca ships the same bridge.

Setup: Python 3.9 or newer with the `cryptography` and `qrcode` packages. Open the Foregleam page from the sidebar footer, enter a WebDAV account and app password, then scan the pairing QR code in the Foregleam app. The account and password are stored only in `~/.weiming-bridge.json` on this computer, not in Paseo settings.

The interface is in English and Simplified Chinese. It follows Paseo's language unless you pick one on the Foregleam page; that choice is shared with the Foregleam plugins for other host apps.

When your Gemini quota has no plan name, the bridge runs your own installed `agy` in the background once a day to read it. No prompt is sent and no quota is used; `agy` contacts Google as it normally does. To turn this off, add `"disabledPlugins": ["agy-plan"]` to `~/.weiming-bridge.json`.

Data never leaves your own drive or LAN, and the plugin sends no analytics. Settings under Settings > Plugins > Foregleam control automatic restart, the LAN port and the Python path.
