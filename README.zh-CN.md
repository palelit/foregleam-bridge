# 微明额度桥

[English](README.md)

额度桥读取这台电脑上 AI 编程工具的额度和 token 用量，把汇总加密后传给 iPhone 和 Apple Watch 上的「**微明**」（Foregleam）。

> 微明 App 还没有上架。上架之前，额度桥可以运行，但没有 App 可以配对。

它读取 Claude Code、Codex、Gemini（Antigravity CLI）、OpenCode 和 Muse Code 的本地记录。额度百分比来自 Orca 或 herdr-usage 插件，装了其中一个才有。

## 安装

需要 Python 3.9 或更新，以及两个包：

```
python -m pip install cryptography qrcode
```

然后选你已经在用的工具。每个插件里带的是同一份额度桥，同时只会运行一份，装了好几个也没关系。

| 工具 | 安装方法 |
|---|---|
| Orca | `orca plugin install palelit/foregleam-orca` |
| Paseo | `paseo plugin add git:palelit/foregleam-bridge:hosts/paseo` |
| herdr（终端） | `herdr plugin install palelit/foregleam-bridge/hosts/herdr` |
| Herdr 桌面 App | 下载这个仓库，运行 `python hosts/herdr-app/install.py` |
| 其他（T3 Code、Cursor、VS Code、只用终端…） | 单独运行额度桥，见[接入指南](docs/integration.zh-CN.md#我用的编辑器没有微明插件) |

## 数据去哪里

- **只到你自己手里。** 汇总传到你自己的网盘（Koofr、坚果云或任何 WebDAV），或者在同一 Wi-Fi 下直接传给手机，不经过微明的服务器。
- **加密。** 上传前用 AES-256-GCM 加密。密钥只在配对二维码和本机的 `~/.weiming-bridge.json` 里。这个文件还存着网盘的应用密码，不要发给别人。
- **传什么：** 额度百分比、重置时间、套餐名、按天汇总的 token 数和估算费用（当天还按小时）、模型名，以及你给账号起的短名。不传提示词、对话内容、文件路径、账号 ID 和邮箱。全部字段见 [PROTOCOL.zh-CN.md](PROTOCOL.zh-CN.md)。
- **不做统计，没有遥测。**
- **Gemini 套餐名：** 额度数据里没有套餐名时，额度桥每天在后台运行一次你自己装的 `agy` 来读取。不发提示词、不消耗额度；`agy` 会像平时一样连接 Google。不想用，就在 `~/.weiming-bridge.json` 里加 `"disabledPlugins": ["agy-plan"]`。

费用按公开的 API 价格估算，不是你的账单。

## 多个账号

来源能区分账号时，不同账号的额度分开显示；用量合并统计。添加目录和给账号起名见[多个账号](docs/integration.zh-CN.md#多个账号)。

## 接入自己的工具或编辑器

- [接入指南](docs/integration.zh-CN.md)：开机自动运行、给编辑器写插件、把自己工具的用量和额度交给额度桥
- [PROTOCOL.zh-CN.md](PROTOCOL.zh-CN.md)：完整的数据格式和命令行说明
- [`examples/my-tool`](examples/my-tool)：能直接运行的小插件

## 仓库结构

| 路径 | 内容 |
|---|---|
| `quota_bridge.py`、`weiming_bridge/` | 额度桥本体 |
| `hosts/` | 每个工具一个薄插件 |
| `hosts/*/bridge/`、`hosts/herdr-app/weiming/.bridge/` | 自动生成的额度桥副本，不要直接改 |
| `docs/`、`PROTOCOL.zh-CN.md`、`examples/` | 接入指南、数据格式、示例插件 |

Orca 要求插件放在仓库根目录，所以 Orca 插件单独一个仓库，由 `scripts/export_orca.py` 从 `hosts/orca/` 生成。

## 开发

```
python -m pip install -r requirements.txt
python -I tests/run_all.py                # 全部测试，不联网
python -I scripts/bundle_bridge.py        # 改了额度桥之后：更新各插件里的副本
```

发新版时要调高 `weiming_bridge/__init__.py` 里的 `VERSION`。装了好几个插件时，运行的是版本号最高的那份。

## 许可证

[Apache-2.0](LICENSE)。第三方代码和价格数据见 [weiming_bridge/NOTICE](weiming_bridge/NOTICE)。

微明是独立项目，和上面提到的工具、公司没有关联。
