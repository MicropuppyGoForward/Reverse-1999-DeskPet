<p align="center">
  <img src="icon.png" width="120" alt="Reverse1999Pet icon">
</p>

<h1 align="center">Reverse1999Pet</h1>

<p align="center">
  《重返未来：1999》非盈利同人桌面宠物<br>
  A non-profit fan-made desktop pet for <i>Reverse: 1999</i>
</p>

<p align="center">
  <img alt="version" src="https://img.shields.io/badge/version-3.2.5-d4b278">
  <img alt="platform" src="https://img.shields.io/badge/platform-Windows%2010%20%2F%2011%20x64-4c8eda">
  <img alt="license" src="https://img.shields.io/badge/license-MIT%20%2B%20asset%20terms-8b8f98">
</p>

<p align="center">
  <a href="#中文">中文</a> · <a href="#english">English</a>
</p>

---

## 中文

### 简介

Reverse1999Pet 把《重返未来：1999》的角色带到 Windows 桌面：她会待机、闲聊、做动作，长时间没人理会就自己睡觉；长按可以展开技能盘，像游戏里一样合卡、升星、攒满激情放大招；接上大模型后，双击还能和她聊上几句。

本项目**免费、开源、非盈利**，与深蓝互动（Bluepoch）官方无任何关联。

### 功能

| 模块 | 说明 |
| --- | --- |
| 角色与语音 | Spine / Live2D 动画、角色语音、逐字字幕；界面 / 语音 / 字幕语言可分别设置（中文、English，字幕另含中英对照） |
| 桌面互动 | 点击互动、双击聊天、拖拽移动与掉落回弹、桌面散步（带摇摆步态与扬尘）、自动睡眠、随机闲聊、托盘与右键菜单 |
| 荒原形态 | 为支持的角色下载荒原（房间）模型后，待机、点击与走动使用荒原动作（含真实行走循环、生日等组合动作）；长按技能盘自动切回战斗模型，关闭后淡回荒原 |
| 技能盘 | 长按展开三张技能卡，合卡升星，激情满溢释放大招，悬停查看技能详情 |
| AI 对话 | 兼容智谱 BigModel / Z.AI 接口（默认 GLM-4-Flash），流式回复、上下文记忆、角色语气档案 |
| 角色库 | 浏览、切换、设为默认；从 UTTU 资料站按需下载模型、技能图标、双语语音与档案故事，并可从社区仓库补拉荒原模型 |
| 开箱引导 | OOBE 三步完成：语言 → AI 接口 → 角色素材；之后可在偏好设置中重跑 |
| 偏好设置 | 自动睡眠、闲聊间隔、窗口尺寸、走动积极性（关 / 低 / 普通 / 高）、荒原形态开关、AI 模型 / Key / 记忆轮数 / 流式输出等 |

### 下载与安装

1. 前往 [Releases](https://github.com/MicropuppyGoForward/Reverse-1999-DeskPet/releases) 下载最新安装包（v3.2.5，`setup.exe`）。
2. 建议安装到当前用户目录（默认 `%LOCALAPPDATA%\Reverse1999Pet`），无需管理员权限。
3. 首次启动进入开箱引导；没有智谱 API Key 可以先跳过，之后在偏好设置里补。
4. 角色素材按需下载（约 5–10 MB / 角色，含荒原模型时略多），稍等片刻就能在桌面上见到她。

**系统要求**：Windows 10 / 11 x64；安装后约 600–700 MB；下载角色与语音需要联网。

### 数据与隐私

- 配置与程序分离，存放在 `%LOCALAPPDATA%\Reverse1999Pet\userdata`；可用环境变量 `REVERSE1999_DATA_DIR` 覆盖。
- API Key 使用 Windows DPAPI 加密（`dpapi:v1:` 前缀），仅同一台机器、同一 Windows 用户可解密。
- 角色素材位于安装目录，卸载时随程序删除；userdata 会保留（语言、Key、OOBE 状态），重装无需重填。
- 本项目不收集、不上传任何用户数据；AI 对话直接发送至你配置的 API 服务商。

### 从源码运行

需要 Windows 与 Python 3.12（开发环境已验证）。

```bat
python -m pip install -r requirements-dev.txt
set REVERSE1999_DATA_DIR=%TEMP%\r1999-dev
python panel.py
```

首次运行会创建配置并进入开箱引导；面板随后启动桌宠（`main.py`）。角色素材不随源码分发，需要在程序内联网下载。开发约定、协作规则与检查命令见 [`AGENTS.md`](AGENTS.md)、[`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md)；改完代码运行 `tools\check.ps1`。

### 参与开发

- [`AGENTS.md`](AGENTS.md)：AI/人类协作者都必须遵守的契约与硬性约束
- [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md)：环境、运行、测试、构建、排障
- [`docs/COLLABORATION.md`](docs/COLLABORATION.md) 与 [`docs/TASKS.md`](docs/TASKS.md)：多 agent 协作、任务认领与文件所有权
- [`docs/QODER_ONBOARDING.md`](docs/QODER_ONBOARDING.md)：Qoder 首次进入工作区的步骤

### 目录结构

| 路径 | 说明 |
| --- | --- |
| `main.py` | 桌宠主程序：窗口、悬停 / 拖拽、托盘、本地 HTTP 服务 |
| `panel.py` | 控制面板：角色库、偏好设置、安装向导、关于与致谢 |
| `spider.py` | 角色素材抓取与下载（UTTU 资料站 + 社区荒原模型仓库） |
| `persona.py` / `tone.py` | 角色语气档案与 LLM 语气提炼 |
| `i18n.py` | 界面 / 语音 / 字幕多语言支持 |
| `secretbox.py` | API Key 加密（Windows DPAPI） |
| `app_paths.py` | 数据目录与路径管理 |
| `index.html` / `skill_ui.html` / `spine-player.js` | 桌宠舞台、技能盘前端与 Spine 播放器 |
| `icons/` | 技能图标与界面素材 |
| `uninstall_cleanup.py` | 清理控制面板中的旧版本卸载项 |

### 许可与免责声明

- **源代码**：MIT License，见 [LICENSE](LICENSE)。
- **游戏资产**：所有《重返未来：1999》相关模型、语音、图像与文本版权归深蓝互动（Bluepoch）所有；严禁商用，仅供个人学习与交流，请在下载后 24 小时内删除。荒原模型来自第三方社区仓库 `myssal/Reverse-1999-CN-Asset`，该仓库未声明开源许可证，本项目仅按需下载到本机、不打包不分发。
- 本项目为第三方同人作品，与官方无任何关联；使用产生的风险由使用者自行承担。

完整条款（含荒原模型说明）见 [license.txt](license.txt)。

### 致谢

- 深蓝互动（Bluepoch）——《重返未来：1999》
- [UTTU 资料站](https://uttu.merui.net) 与八咫烏_Merui —— 角色数据与素材
- [myssal/Reverse-1999-CN-Asset](https://github.com/myssal/Reverse-1999-CN-Asset) —— 社区解包的荒原（房间）模型（仅按需本地下载）
- PySide6（LGPL-3.0）、Pygame（LGPL-2.1）、Spine Runtimes（Spine Runtimes License）
- DeepSeek —— 开发过程中的 AI 协助
- 还有大肥鱼……

---

## English

### Overview

Reverse1999Pet brings the characters of *Reverse: 1999* to your Windows desktop. She idles, chats, and moves through her animations — and dozes off if left alone for a while. Long-press to open her skill board: merge cards, raise star levels, build up passion, and unleash an ultimate, just like in the game. Connect an LLM and a double-click starts a conversation.

This is a **free, open-source, non-profit** fan project, not affiliated with Bluepoch.

### Features

| Module | Description |
| --- | --- |
| Characters & voice | Spine / Live2D animations, character voice lines, and word-by-word subtitles; UI, voice, and subtitle languages can be set independently (Chinese / English; subtitles also offer a bilingual mode) |
| Desktop interaction | Click reactions, double-click chat, drag-and-drop with a bouncy landing, desktop strolling with a wobbling gait and dust puffs, auto-sleep, random chatter, tray icon, and right-click menu |
| Wilderness persona | Characters with a downloaded wilderness (room) model idle, react, and walk with the room animations (real looping walk, combined birthday actions); long-pressing the skill board crossfades to the fight model and back |
| Skill board | Long-press to unfold three skill cards; merge cards, raise star levels, and fire an ultimate at full passion; hover for skill details |
| AI chat | Works with Zhipu BigModel / Z.AI endpoints (GLM-4-Flash by default), with streaming replies, context memory, and per-character tone profiles |
| Character library | Browse, switch, and set defaults; download models, skill icons, bilingual voices, and lore from the UTTU resource site on demand, plus wilderness models from the community repository |
| OOBE | Three-step first-run setup: language → AI endpoint → character assets; can be re-run from Preferences |
| Preferences | Auto-sleep, chatter interval, window size, walking activity (off / low / normal / high), wilderness persona toggle, AI model / key / memory turns / streaming, and more |

### Download & install

1. Get the latest installer (`setup.exe`, v3.2.5) from [Releases](https://github.com/MicropuppyGoForward/Reverse-1999-DeskPet/releases).
2. Install for the current user (defaults to `%LOCALAPPDATA%\Reverse1999Pet`); administrator rights are not required.
3. On first launch, follow the OOBE. You can skip the Zhipu API key and add it later in Preferences.
4. Character assets are downloaded on demand (~5–10 MB per character, a little more with the wilderness model); she will appear on your desktop shortly.

**Requirements**: Windows 10 / 11 x64; about 600–700 MB installed; an internet connection for character and voice downloads.

### Data & privacy

- Configuration lives separately from the program in `%LOCALAPPDATA%\Reverse1999Pet\userdata`; override it with the `REVERSE1999_DATA_DIR` environment variable.
- API keys are encrypted with Windows DPAPI (prefix `dpapi:v1:`) and can only be decrypted on the same machine under the same Windows user.
- Character assets live in the install directory and are removed with the program; userdata (language, key, OOBE state) is kept, so a reinstall won't ask again.
- The project collects and uploads no user data. AI conversations go directly to the API provider you configure.

### Run from source

Requires Windows and Python 3.12 (verified in the development environment).

```bat
python -m pip install -r requirements-dev.txt
set REVERSE1999_DATA_DIR=%TEMP%\r1999-dev
python panel.py
```

The first run creates the configuration and starts the OOBE; the panel then launches the pet (`main.py`). Character assets are not included with the source and are downloaded inside the app. See [`AGENTS.md`](AGENTS.md) and [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) for conventions, collaboration rules, and the check command (`tools\check.ps1`).

### Project layout

| Path | Purpose |
| --- | --- |
| `main.py` | Desktop pet runtime: window, hover / drag, tray, local HTTP server |
| `panel.py` | Control panel: character library, preferences, install wizard, about & credits |
| `spider.py` | Character asset scraper / downloader (UTTU resource site + community wilderness repo) |
| `persona.py` / `tone.py` | Character tone profiles and LLM tone extraction |
| `i18n.py` | UI / voice / subtitle localization |
| `secretbox.py` | API key encryption (Windows DPAPI) |
| `app_paths.py` | Data directory and path management |
| `index.html` / `skill_ui.html` / `spine-player.js` | Pet stage, skill board front end, and Spine player |
| `icons/` | Skill icons and UI assets |
| `uninstall_cleanup.py` | Cleans up stale uninstall entries in Control Panel |

### License & disclaimer

- **Source code**: MIT License — see [LICENSE](LICENSE).
- **Game assets**: All *Reverse: 1999* models, voices, images, and text are copyright © Bluepoch. Commercial use is strictly prohibited; for personal study and exchange only. Please delete downloaded assets within 24 hours. Wilderness models come from the third-party `myssal/Reverse-1999-CN-Asset` repository, which declares no open-source license; this project only downloads them on demand and never bundles or redistributes them.
- This is an unofficial fan-made project with no affiliation to Bluepoch. Use at your own risk.

See [license.txt](license.txt) for the full terms (including the wilderness model notice).

### Acknowledgements

- Bluepoch — *Reverse: 1999*
- [UTTU resource site](https://uttu.merui.net) and 八咫烏_Merui — character data and assets
- [myssal/Reverse-1999-CN-Asset](https://github.com/myssal/Reverse-1999-CN-Asset) — community-unpacked wilderness (room) models (downloaded locally on demand)
- PySide6 (LGPL-3.0), Pygame (LGPL-2.1), Spine Runtimes (Spine Runtimes License)
- DeepSeek — AI assistance during development
- And 大肥鱼 (Big Fat Fish)…

---

<p align="center">
  <sub>免费 · 开源 · 非盈利同人作品 · Free · Open source · Non-profit fan work</sub>
</p>
