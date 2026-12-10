# AGENTS.md — chibi_r1999 shared agent contract

This file is the shared contract for **every** AI agent working in this repository
(Qoder, DeepSeek Harness, Cursor, Claude Code, …). Read it before editing.
Qoder also loads `.qoder/rules/*.md`; those rules are topic-scoped and take
precedence over this file when they conflict.

## 1. What this project is

`Reverse1999Pet` is a Windows desktop pet for *Reverse: 1999*: a frameless
always-on-top Qt window renders a Spine chibi, plays character voices, shows a
skill board, and talks to an LLM through an OpenAI-compatible endpoint.

- Platform: **Windows 10/11 x64 only** (DPI, DPAPI, `QRegion` masks, `winreg`).
- Python **3.12**, PySide6 **6.12** / QtWebEngine, pygame mixer, requests.
- No web framework, no npm build chain, no test framework (plain scripts).
- Source language: Python + vanilla HTML/JS. UI strings are zh/en.

## 2. Runtime map

| Path | Responsibility |
| --- | --- |
| `main.py` | Desktop pet: window + mask, WebEngine page, gravity/drag, walking, skill board, voices/mixer, gestures, tray, right-click menu, AI chat worker. |
| `panel.py` | Control panel: character library, preferences (incl. AI + walk activity), installer wizard + batch install, OOBE wizard, detail dialog, tone job, uninstall cleanup CLI. |
| `spider.py` | UTTU scraper: profile/story/anecdote/voices/skills, character list, install & sync commands. Pure `requests`. |
| `persona.py` | Builds the role-play system prompt from `lore.json` + tone profile (zh/en). |
| `tone.py` | Heuristic + optional LLM voice profile (`voice_profile.json`). |
| `i18n.py` | UI/voice/subtitle localization, `app_config.json` read/write, OOBE state. |
| `app_paths.py` | User data directory (`%LOCALAPPDATA%\Reverse1999Pet\userdata`), legacy migration, setting/JSON helpers. |
| `secretbox.py` | Windows DPAPI wrapper for API keys (`dpapi:v1:`). |
| `uninstall_cleanup.py` | Removes stale Control Panel uninstall entries. |
| `version.py` | Single source of `APP_VERSION`. |
| `index.html` / `skill_ui.html` / `spine-player.js` | Pet stage + gait, skill board UI, vendored Spine player. |

Entry points: `python main.py`, `python panel.py`, `python panel.py --oobe`,
`python panel.py --run-pet`, `python spider.py --help`.

## 3. Setup & commands

```powershell
python -m pip install -r requirements-dev.txt
$env:REVERSE1999_DATA_DIR = "$env:TEMP\r1999-dev"   # isolated dev config
python panel.py
python main.py
tools\check.ps1            # compile + smoke checks
tools\check.ps1 -Ui       # + offscreen Qt instantiation
cmd /c "build.bat < nul"   # PyInstaller build (no pause)
```

- Full dev guide: `docs/DEVELOPMENT.md`.
- Collaboration/task rules: `docs/COLLABORATION.md`, `docs/TASKS.md`.
- Packaging/Setup Factory: `DISTRIBUTION.md`.
- Qoder onboarding: `docs/QODER_ONBOARDING.md`.

## 4. Hard invariants (do not break)

1. **Data directory**: runtime config lives in `%LOCALAPPDATA%\Reverse1999Pet\userdata`
   (override with `REVERSE1999_DATA_DIR`). Never write config next to the source
   or the exe except through `app_paths.py`.
2. **API keys**: only via `secretbox.py` (DPAPI). Never log, print, commit or
   copy a decrypted key. Configs are git-ignored; do not “fix” that.
3. **Window geometry**: the window size is user-configurable (default 200×320,
   set from the control panel / `setting.txt`); visible height is controlled by a
   `QRegion` mask (`_apply_window_mask`, `visible_height()`). Do **not** resize
   the window or move the `QWebEngineView` to show/hide content — that causes
   repaint flicker. Any position relative to the pet (skill board, chat box) must
   use `visible_height()`.
4. **WebGL/quality**: Spine atlases are straight alpha; keep
   `premultipliedAlpha=false` in both `SpinePlayer` config and the WebGL context.
   Keep `window.__SPINE_DPR = max(dpr, 2)` supersampling. Fresh VMs need the
   SwiftShader files in `vendor/swiftshader/` copied next to
   `QtWebEngineProcess.exe`. Never “fix” black WebGL with `--disable-gpu`; it
   disables the GL path entirely.
5. **Build script**: `build.bat` must stay **pure ASCII + CRLF**; cmd.exe
   misparses UTF-8/LF batch files. It copies `characters/`, static assets and
   SwiftShader into `dist\Reverse1999_pet`. `dist` being locked falls back to
   `build_out` — do not delete a locked `dist` manually.
6. **Assets are copyrighted**: `characters/`, `res/`, `backup.rar` and downloaded
   voices are for local personal use only. They are git-ignored. Do not upload,
   redistribute, or add them to the repo.
7. **i18n**: every user-visible string goes through `i18n.t`; zh and en keys must
   both exist. Voice/subtitle languages are independent settings.
8. **Playwright is gone**: scraping is pure `requests`. Do not reintroduce a
   browser dependency.

## 5. Change boundaries

- **Do not edit**: `dist/`, `build/`, `build_out/`, `characters/`, `res/`,
  `backup.rar`, `vendor/**/*.dll|*.exe`, `.venv/`, `__pycache__/`.
- **Do not commit**: `setting.txt`, `ai_config.json`, `app_config.json`,
  `userdata/`, logs, `_*.png` scratch screenshots.
- **Ask before**: changing dependencies, bumping `APP_VERSION`, changing the
  PyInstaller spec/Setup Factory layout, renaming data files or lore schema.
- New runtime dependency ⇒ update `requirements.txt` (and dev deps in
  `requirements-dev.txt`) in the same change, with a one-line reason.

## 6. Collaboration protocol (two agents, one folder)

- Claim work in `docs/TASKS.md` **before** editing (ID, owner, files).
- **Single writer per hot file**: `main.py`, `panel.py`, `spider.py`,
  `index.html`, `skill_ui.html` — one agent at a time. If parallel work is
  unavoidable, split by function and announce exact line ranges first.
- **One builder at a time**: never run `build.bat` concurrently with another
  build or with the packaged pet running.
- Small commits with `area: summary` prefix (`voice: gate low-priority lines`).
  Do not rewrite history or force-push (local repo, shared working tree).
- Before handoff: working tree state known, `tools\check.ps1` result recorded,
  changed files + risks listed in the task card.
- If you need a real LLM/API test, use a disposable `REVERSE1999_DATA_DIR` and a
  throwaway key; never the user’s config.

## 7. Definition of done

- `tools\check.ps1` passes (and `-Ui` when UI code was touched).
- Relevant manual check recorded (source run, offscreen limitation noted).
- i18n keys added in both languages.
- No secrets/assets/build output staged (`git status`, `git diff --cached`).
- Task card updated with outcome and remaining risks.

## 8. Known environment limits

- `QT_QPA_PLATFORM=offscreen` cannot create a GLES context, so WebGL/Spine
  rendering cannot be asserted headlessly; use external Playwright only for
  visual probes, never as a runtime dependency.
- `build.bat` ends with `pause`; automation must call it as
  `cmd /c "build.bat < nul"`.
- The installed/packaged pet may be running and holding port 8000 or `dist`;
  close it before rebuilding.
