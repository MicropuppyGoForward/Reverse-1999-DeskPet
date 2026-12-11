# 打包与分发指南（Setup Factory 9.5.3）

本文说明「重返未来 1999 · 桌面宠物」发布包里**内置什么**、**哪些放到 OOBE 引导里下载**，以及如何用 Setup Factory 9.5.3 做一个开箱即用的安装包。

---

## 1. 发布产物

| 产物 | 说明 |
| --- | --- |
| `dist/Reverse1999_pet/` | PyInstaller onedir 免安装目录，含 `Reverse1999_pet.exe` 与 `_internal/` |
| `Reverse1999_Pet_Setup.exe` | Setup Factory 生成的安装包（建议 per-user 安装） |
| `DISTRIBUTION.md` | 本文件，随源码仓库分发，不打进安装包 |

构建命令：双击 `build.bat`（纯 ASCII + CRLF，CMD 下可直接运行），或

```bat
pyinstaller --noconfirm Reverse1999_Pet.spec
```

`build.bat` 的行为：

- 先结束可能占用文件的 `QtWebEngineProcess.exe` / `Reverse1999_Pet.exe` / `python.exe`，再清理 `build/`、`dist/`。
- 如果 `dist/Reverse1999_pet` 被资源管理器、杀毒软件或未知句柄锁住，会自动改用 `build_out/` 输出，并打印 `[WARN] dist folder is locked...`。此时产物在 `build_out\Reverse1999_pet\`。
- 若 `dist` 长期无法删除（提示“正由另一进程使用”，且重启资源管理器也无效），重启电脑后再构建即可；不影响使用 `build_out` 出包。
- 构建参数已包含 `persona` / `spider` / `i18n` / `tone` / `app_paths` / `secretbox` / `version` / `uninstall_cleanup` 的 hidden-import；根目录 `Reverse1999_Pet.spec` 会被 PyInstaller 重新生成，内容与 CLI 参数一致。
- PyInstaller 会把 `index.html` / `skill_ui.html` / `spine-player.js` / `icons/` 放进 `_internal\`；构建完成后脚本会把它们**复制到 exe 同级目录**，因为桌宠的本地 HTTP 服务器以 exe 目录为根，页面必须在这里才能加载。
- `build.bat` 还会把当前 `characters\` 整目录复制到 `%APPDIR%\characters`，所以出包时自带你本机已安装的角色（models/语音/lore/语气档案）。想减小安装包，构建前把不需要的角色目录移出 `characters\` 即可。
- 运行期还有兜底：`main.ensure_web_assets()` 在启动时检查上述文件，缺失就从 `sys._MEIPASS` 复制回来（已存在不覆盖，方便你改前端）。所以即使误删，重新启动 exe 也能自愈。
- 静态文件因此位于用户可写目录：想改字幕样式、技能盘布局，直接编辑 exe 同级的 `index.html` / `skill_ui.html` 即可，无需重新打包。

> 注意：`build.bat` 会先清空 `dist/`。如果 `dist/` 是旧版本，里面可能残留 `_internal/ms-playwright`（约 737 MB）与手工拷入的 `characters/`，务必重新构建而不是直接压缩旧目录。

---

## 2. 内置 vs OOBE 下载

### 内置（安装包携带）

| 内容 | 原因 |
| --- | --- |
| Python 运行时 + PyInstaller `_internal/` | 用户无需装 Python |
| PySide6（QtWebEngine、QtMultimedia） | 界面与 Spine 渲染 |
| pygame | 音频播放 |
| `index.html` / `skill_ui.html` / `spine-player.js` | 桌宠与技能盘前端（构建后复制到 exe 同级） |
| `icons/` | 技能类型/卡面等通用图标 |
| `panel.py` / `main.py` / `spider.py` / `persona.py` / `tone.py` / `i18n.py` | 业务代码 |
| `characters/`（当前已安装角色） | 开箱即用；构建时由 `build.bat` 从项目目录复制，未安装的角色仍可在 OOBE / 安装向导里联网下载 |

预计安装体积：**约 600–700 MB**（QtWebEngine 约 520 MB + 角色素材；当前 5 个角色约 50 MB）。不要内置 `ms-playwright`：本项目已完全移除 Playwright。

### OOBE / 首次联网下载

| 内容 | 大小 | 说明 |
| --- | --- | --- |
| 追加角色（`.skel/.atlas/.webp`、语音、技能图标） | 单角色约 5–8 MB | 安装包已带当前角色；玩家想加新角色时在 OOBE / 安装向导里联网下载 |
| `lore.json`（故事/档案/生日信） | 几十 KB | 安装角色时自动抓取 |
| `voice_profile.json` | 几 KB | 可选，面板详情页「🎭 提炼说话语气」生成 |

### 用户数据（卸载时保留）

从 2.2.0 起，用户配置不再放在安装目录，而是放在：

```
%LOCALAPPDATA%\Reverse1999Pet\userdata\
  setting.txt        # 运行参数、默认角色（第一次启动仍会兼容读取旧位置并迁移）
  ai_config.json     # 接口预设/模型/温度/加密后的 Key
  app_config.json    # 界面/语音/字幕语言、OOBE 状态
```

- 可用环境变量 `REVERSE1999_DATA_DIR` 覆盖数据目录（绿色版/测试用）。
- 旧版本的 `setting.txt` / `ai_config.json` / `app_config.json` 会从
  「exe 同级」「`%APPDATA%\Program`」「`%LOCALAPPDATA%\Reverse1999Pet`」
  自动复制到新目录（目标已存在则不覆盖）。
- `characters/` 仍随安装目录，卸载会删除内置角色；玩家自装角色重装后需重新下载。
- **API Key 加密**：`setting.txt` 第三行与 `ai_config.json` 的 `api_key` 使用 Windows DPAPI
  加密，格式 `dpapi:v1:...`，只能在同一台机器、同一个 Windows 用户下解密。
  旧明文 Key 会在首次启动时自动加密；把配置拷到别的电脑/账户会无法解密，需要重新填写。

建议安装到 **当前用户目录**（`%LocalAppData%\Reverse1999Pet`），避免 Program Files 写权限问题。

---

## 3. Setup Factory 9.5.3 手动配置清单

以下步骤在 Setup Factory IDE 里完成，不需要改本项目代码。

### 3.1 项目设置

1. **Project → Settings → Installer**：
   - `Install Directory`：`%LocalAppDataFolder%\Reverse1999Pet`
   - 勾选 per-user（当前用户）安装，避免 UAC。
2. **Start Menu**：创建 `重返未来 1999 桌宠` 文件夹，放两个快捷方式：
   - `Reverse1999_pet.exe`（普通启动，会自动判断是否进入 OOBE）
   - `Reverse1999_pet.exe --oobe`（重新运行引导）
3. **Add/Remove Programs**：填写显示名、版本 `3.2.5`、发布者、图标 `icon.ico`。
   - 版本号请与 `version.py` 的 `APP_VERSION`、程序「关于」保持一致。
   - Setup Factory 默认用「产品名 + 版本号」作为卸载注册表键名（实测：
     `HKLM\...\Uninstall\重返未来1999桌宠2.1.0`）。每次版本变化都会新建一个键，
     所以**必须**在 Post Install 里调用下面的清理命令，否则控制面板会累积多条。

### 3.2 文件

1. `Files` 页添加整个 `dist\Reverse1999_pet\` 目录（递归）。
2. `dist\Reverse1999_pet\characters\` 已包含构建时项目里的全部角色，直接随 Files 页一起打包即可。
3. 不要打包 `dist` 里的 `setting.txt`、`ai_config.json`、`app_config.json`——首次启动由 OOBE 生成。
4. 确认 `_internal\PySide6\` 下有 `vk_swiftshader.dll`、`vk_swiftshader_icd.json`、`vulkan-1.dll`、
   `d3dcompiler_47.dll`（`build.bat` 会自动从 `vendor/swiftshader/` 复制）。缺这几个文件时，
   无 GPU 驱动的新系统会无法渲染 WebGL，只显示 “Please use the latest version of…” 错误页。
5. 安装器建议额外携带 `vendor\prereq\vc_redist.x64.exe`（见 3.3），不必放进 `dist`。

### 3.3 运行库（全新 Windows / 虚拟机必看）

Qt 与 QtWebEngine 需要两类“系统里通常没有”的东西：

| 依赖 | 为什么需要 | 怎么带进安装包 |
| --- | --- | --- |
| **Microsoft Visual C++ 2015–2022 Redistributable (x64)** | Qt / QtWebEngine 依赖 `MSVCP140.dll`、`VCRUNTIME140*.dll`；PyInstaller 已把一部分打进 `_internal`，但干净系统仍建议装完整运行库 | 已放在 `vendor/prereq/vc_redist.x64.exe`（约 25 MB），用 Setup Factory 的 Prerequisites/Runtime Modules 添加，或在 Install 动作里静默执行 |
| **SwiftShader（软件 WebGL）** | 虚拟机/无独显驱动的新系统没有 D3D11/Vulkan，Chromium 会禁用 WebGL → 桌宠页面显示 “support WebG…” | 已放在仓库 `vendor/swiftshader/`，`build.bat` 会自动复制到 `_internal\PySide6\`，随 Files 页一起打包 |

`vendor/swiftshader/` 里应包含（约 11 MB）：

- `vk_swiftshader.dll` —— SwiftShader Vulkan 驱动（软件渲染 WebGL）
- `vk_swiftshader_icd.json` —— Vulkan ICD 描述文件
- `vulkan-1.dll` —— Vulkan loader（无显卡驱动的系统不带）
- `d3dcompiler_47.dll` —— ANGLE D3D11 后端需要（部分精简系统缺）

`main.py` 启动时会自动追加 Chromium 参数：

```
--enable-unsafe-swiftshader --ignore-gpu-blocklist
```

新版本 Chromium 默认禁止软件 WebGL，`--enable-unsafe-swiftshader` 才允许回退到 SwiftShader。
如果目标机器仍然白屏/报 WebGL 错误，可让程序强制走软件 ANGLE（启动前设置环境变量）：

```
set REVERSE1999_FORCE_SOFTWARE_GL=1
Reverse1999_pet.exe
```

> 注意：不要用 `--disable-gpu` 来“模拟无显卡”，它会把 GL 整个关掉，
> 反而导致 `Failed to create shared context for virtualization`，这不是正确的软件渲染路径。

**Setup Factory 里加 VC++ 运行库的两种做法**：

1. 首选：`Prerequisites` / Runtime Modules 页添加 `vc_redist.x64.exe`；
2. 若你的破解版内置列表太老，直接把它当普通文件打包，在 `Install` 或 `Post Install` 动作里执行：

```lua
-- 静默安装 VC++ 2015-2022 x64；已安装时返回 0/1638/3010
File.Run(
  SessionVar.Expand("%AppFolder%") .. "\\prereq\\vc_redist.x64.exe",
  "/install /quiet /norestart",
  "",
  SW_HIDE,
  true
);
```

> 安装包体积会增加约 25 MB；建议把 `vc_redist.x64.exe` 放在 `prereq\` 子目录，
> 安装完成后可删除，不必长期保留。

### 3.4 安装/卸载动作脚本

**Post Install**（安装完成后自动进入引导，并清理旧版控制面板条目）：

```lua
-- 1) 删除其它版本的「程序和功能」条目，只保留当前版本
Shell.Execute(
  SessionVar.Expand("%AppFolder%") .. "\\Reverse1999_pet.exe",
  "--cleanup-uninstall --version 3.2.5",
  "",
  SW_HIDE,
  true
);

-- 2) 首次运行引导
Shell.Execute(
  SessionVar.Expand("%AppFolder%") .. "\\Reverse1999_pet.exe",
  "--oobe",
  "",
  SW_SHOWNORMAL,
  true
);
```

> 卸载键清理需要写 HKLM 时会请求管理员权限；若安装器以普通用户运行，脚本会跳过并写日志，
> 不影响安装。日志位置：`%TEMP%\Reverse1999Pet_uninstall_cleanup.log`。

**Pre Uninstall**（保留用户数据）：

```lua
-- 数据在 %LOCALAPPDATA%\Reverse1999Pet\userdata，安装器不会碰它。
-- 只删除程序文件；characters 里的内置角色会被安装器按文件清单删除，属预期。
Folder.Delete(SessionVar.Expand("%AppFolder%") .. "\\_internal", false, false, false);
File.Delete(SessionVar.Expand("%AppFolder%") .. "\\Reverse1999_pet.exe", false, false, false);
```

> 数据目录与安装目录分离后，卸载时即使整目录删除，`setting.txt` / `ai_config.json` /
> `app_config.json` 仍然保留；重装后 OOBE 不会重复弹，Key 也还在。

### 3.5 安装界面建议

- 欢迎页放免责声明：非盈利同人作品，素材版权归深蓝互动所有。
- 许可页勾选“我已知晓并同意”。
- 安装目录页允许修改（默认当前用户目录）。
- 完成页勾选“立即运行入门引导”。

### 3.6 静默安装

```bat
Reverse1999_Pet_Setup.exe /S
```

静默安装不会自动弹 OOBE；可在部署脚本里追加：

```bat
"%LocalAppData%\Reverse1999Pet\Reverse1999_pet.exe" --oobe
```

---

## 3.7 控制面板出现多条「重返未来1999桌宠」怎么办

**原因**：Setup Factory 用「产品名 + 版本号」作为卸载注册表键名，例如
`HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall\重返未来1999桌宠2.0.0`
和 `...2.1.0`。升级安装只覆盖文件，不会删除旧键，所以控制面板保留历史项。

**一次性清理**（升级到当前版本之后执行，先预览再执行；示例为 3.2.5）：

```powershell
# 预览：保留 3.2.5，删除 2.0.0 / 2.1.0 / 2.2.0 / 2.2.1 / 2.3.1 等旧条目
.\Reverse1999_pet.exe --cleanup-uninstall --version 3.2.5 --dry-run
# 实际清理
.\Reverse1999_pet.exe --cleanup-uninstall --version 3.2.5
```

> `--version` 必须是**要保留的当前版本**（与 `version.py` 的 `APP_VERSION`、安装器版本一致）。
> 旧版 exe 没有这个命令，所以需要先装带清理功能的新版；
> 或者直接手动删除旧条目（见下）。
>
> 清理规则：存在与 `--version` 完全一致的条目时保留它、删除其余；若该条目尚未写入
> （Setup Factory 可能在 Post Install 之后才注册卸载键），则删除全部旧条目，
> 之后安装器写入的当前版本就是唯一一条。

**以后自动清理**：按 3.4 的 Post Install 脚本，每次安装后传入当前版本号，
程序会枚举 HKCU/HKLM 的 Uninstall 键，删除同产品名、同安装目录下的旧版本键，只保留当前版本。

**手动替代**：删除
`HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall\重返未来1999桌宠2.0.0`
即可（保留当前版本那条；删除注册表项不会卸载文件）。

> 若将来 Setup Factory 支持自定义卸载键名，建议固定为 `Reverse1999Pet`（不带版本），
> 可从根本上避免此问题；当前版本靠安装后清理兜底。

---

## 4. 首次启动流程（OOBE）

安装完成 → 自动运行 `--oobe`：

1. **语言**：界面语言（中文/English）、语音语言、字幕语言（含中英对照）。
2. **AI 设置**：预设（智谱 BigModel / Z.AI）、API Key、Base URL、模型；可点「🔌 测试连接」。
3. **角色**：从推荐列表（marsha / flutterpage / regulus / beryl / rhiannon）选一个下载，显示进度；也可跳过，稍后在面板安装。
4. **基本操作**：双击说话、长按技能盘、右键菜单、拖动、托盘。

完成时写入数据目录的 `app_config.json` 的 `oobe_done/version/completed_at`，并把 Key
以 DPAPI 密文同步到 `ai_config.json` 与 `setting.txt` 第三行（兼容旧逻辑）。

首次运行若还没有 `setting.txt`，面板启动时会自动生成一份默认配置（空 Key、默认角色为空），
spider 也能在缺少配置时安全导入，不会闪退。

跳过引导也能用，但桌宠会提示“还没有安装任何角色”，并自动打开面板。

重新运行：面板「偏好设置 → 🧭 重新运行入门引导」，或命令行 `Reverse1999_pet.exe --oobe`。

---

## 5. 发布前测试矩阵

| 场景 | 期望 |
| --- | --- |
| 全新 Windows 10/11 x64，无 Python | 安装、启动、OOBE 四步走完 |
| 无网络 | OOBE 可跳过；面板提示网络错误，不崩溃 |
| 无效 API Key | 测试连接报错；可继续保存，聊天时提示 Key 错误 |
| 安装角色失败 | 显示日志与重试，不退出引导 |
| 安装到中文路径/带空格路径 | 模型与语音正常加载 |
| 已有旧数据升级安装 | 旧配置自动迁移到 `%LOCALAPPDATA%\Reverse1999Pet\userdata`，明文 Key 变密文，OOBE 不重复弹 |
| 卸载后重装 | 数据目录保留，Key/语言/OOBE 状态仍在，无需重填 Key |
| 连续安装两个版本 | 控制面板只保留一条当前版本条目 |
| 配置文件被拷到另一台电脑/账户 | 应用可启动，提示 Key 无法解密，重新填写后正常 |
| 卸载 | 程序文件删除，数据目录保留 |
| 双屏 / 150% DPI | 桌宠、技能盘、字幕位置正常 |
| 静默安装 `/S` | 无界面完成，可手动 `--oobe` |
| **全新虚拟机（无 GPU 驱动，未装 VC++）** | 先装/自动装 `vc_redist.x64`；桌宠角色能显示（SwiftShader 软件 WebGL），不出现 “support WebG…” 报错 |
| 虚拟机仍白屏 | 设 `REVERSE1999_FORCE_SOFTWARE_GL=1` 后启动，角色应正常显示 |

---

## 6. 体积与优化

- 安装包约 **250–350 MB**（压缩后），安装后约 **550–650 MB**。
- 若需要进一步瘦身：
  - PyInstaller `excludes=['numpy','pandas','matplotlib']`；
  - 不打包 `QtWebEngine` 的开发工具（`QtWebEngineProcess` 必须保留）；
  - 默认内置构建机上的 `characters/` 角色；如发行版不想带某些角色，构建前把它们移出项目 `characters/` 再打包。
- 不要打包 `build/`、`code/`、`ms-playwright/`、`.venv/`。

---

## 7. 已知限制

- 角色素材来自 UTTU 资料站，仅供个人学习交流，禁止商用；内置角色仅限本机自用，公开发布前请按版权要求移出 `characters/` 或改为 OOBE 下载。
- 语音/故事抓取依赖 UTTU 页面结构，站点改版可能导致安装失败，需更新 `spider.py`。
- LLM 语气提炼是可选增强：不填 Key 时使用本地启发式档案，效果略弱但可用。

---

## 8. Nuitka 评估（未实测，仅预估）

结论：**现阶段不建议切换到 Nuitka**，PyInstaller 仍是更合适的发布方案。

| 维度 | PyInstaller（现状） | Nuitka（预估） |
| --- | --- | --- |
| 构建时间 | 2–5 分钟 | 15–40 分钟（首次编译 PySide6 相关模块明显更久） |
| 安装体积 | 约 600–700 MB（QtWebEngine 为主） | 接近，Qt 库仍需原样携带；`--onefile` 会让 QtWebEngine 子进程与资源定位更麻烦 |
| 运行性能 | Python 层不是瓶颈，瓶颈在 QtWebEngine/Spine 渲染 | C 编译带来的 Python 提速对桌宠几乎无感；启动时间可能略好或持平 |
| 结构调整 | 已跑通 onedir + 复制网页/角色到 exe 同级 | 需要新增 Nuitka 插件配置、数据目录规则、`--include-data-dir`、QtWebEngine 资源处理 |
| 风险 | 低（已验证） | 中高：QtWebEngine 在 standalone/onefile 下常需额外参数，调试成本高 |

建议：继续用 PyInstaller + Setup Factory；等 Nuitka 对 PySide6/QtWebEngine 的 standalone 支持更成熟、或确实需要代码保护时再评估。
