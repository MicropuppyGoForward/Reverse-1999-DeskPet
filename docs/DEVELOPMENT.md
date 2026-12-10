# Development guide

Windows 10/11 x64, Python 3.12. Everything runs from the repository root.

## 1. Install

```powershell
python -m pip install -r requirements-dev.txt
```

Runtime dependencies are pinned in `requirements.txt` (PySide6 6.12, pygame,
requests, urllib3); `requirements-dev.txt` adds PyInstaller 6.22.

Optional: prefer a local virtualenv (`.venv` is git-ignored):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

## 2. Run from source

```powershell
# Isolate config from your real profile while developing
$env:REVERSE1999_DATA_DIR = "$env:TEMP\r1999-dev"

python panel.py              # control panel (recommended entry)
python main.py               # pet window directly
python panel.py --oobe       # replay the first-run wizard
python panel.py --run-pet    # panel -> pet IPC
python panel.py --run-spider --lore beryl
```

The pet opens a local HTTP server on `127.0.0.1:8000` and a `QWebEngineView`
loads `index.html`; do not run two pets at once.

## 3. Configuration and secrets

- Canonical config: `%LOCALAPPDATA%\Reverse1999Pet\userdata`
  (`setting.txt`, `ai_config.json`, `app_config.json`), overridable with
  `REVERSE1999_DATA_DIR`.
- Legacy configs in the repo root or `%APPDATA%\Program` are migrated on first
  run by `app_paths.ensure_ready()`; they are git-ignored and should not be
  edited by hand.
- API keys are encrypted with Windows DPAPI (`secretbox.py`, `dpapi:v1:`). They
  cannot be moved to another machine/user; re-enter the key there.
- Never commit configs, keys, logs, or `characters/` assets.

## 4. Checks

```powershell
tools\check.ps1        # py_compile + offline smoke checks
tools\check.ps1 -Ui    # + offscreen PanelWindow/DesktopPet instantiation
```

`tools/smoke.py` covers imports, i18n zh/en key parity, version, app paths,
DPAPI round-trip, and pure spider helpers. It does not touch the network or the
real config (UI mode uses a temp data dir).

Headless limitation: `QT_QPA_PLATFORM=offscreen` cannot create a GLES context,
so Spine/WebGL visuals cannot be asserted. Use a real desktop run (or an
external Playwright probe kept outside the repo) for rendering checks.

## 5. Build

```powershell
cmd /c "build.bat < nul"
```

- `build.bat` is the authoritative build recipe; `Reverse1999_Pet.spec` is a
  legacy reference and is not invoked by the build.
- Produces `dist\Reverse1999_pet\Reverse1999_pet.exe` (PyInstaller onedir,
  ~600–700 MB with characters).
- Copies `index.html` / `skill_ui.html` / `spine-player.js` / `icons/` /
  `characters/` to the exe directory and SwiftShader DLLs into
  `_internal\PySide6`.
- If `dist` is locked by a running process, the script builds into `build_out`
  instead; close the running pet and rebuild to get `dist`.
- Installer creation (Setup Factory 9.5.3) is documented in
  [`DISTRIBUTION.md`](../DISTRIBUTION.md).

## 6. Code map

See [`AGENTS.md`](../AGENTS.md) §2 for the module table, and
[`docs/COLLABORATION.md`](COLLABORATION.md) for the two-agent workflow.

Quick orientation:

- `main.py` — window/mask (`_apply_window_mask`, `visible_height`), WebEngine,
  gravity/drag, walking (`start_walk`/`_walk_tick`), skills
  (`execute_skill_from_board`), voices (`play_sound` priority gate), AI chat
  (`AIChatWorker`).
- `panel.py` — tabs, `OobeWizard`, installer jobs, `DetailDialog`,
  preferences.
- `spider.py` — `fetch_character_list`, `fetch_lore`, `fetch_anecdote`,
  `install_character`, `sync_voices`; CLI with `--lore`, `--install`,
  `--voice-only`, `--sync-voices`.
- `index.html` — stage, subtitle typewriter/stream, gait; `skill_ui.html` —
  skill cards; `spine-player.js` — vendored player (DPR/PMA patches).

### Character data layout

`characters/<slug>/` contains `config.json`, the chibi model
(`<gid>.skel/.atlas/.webp`), optional `udimo/<uid>.skel/.atlas/.webp`,
`icons/`, `sounds/<lang>/`, `subtitles.json`, `lore.json`, `headicon.webp`.

`config.json.udimo` (optional, written by `spider.install_character`) is
`{id, skel, atlas}`. The udimo id equals the garment id; a skin without its own
udimo falls back to the default skin's udimo. Installs created before this
feature have no `udimo` key and simply start as chibi; use the detail dialog's
🐾 **Add udimo model** button (`spider.supplement_udimo`) to probe the CDN with
the same pairing rule and update their `config.json` in place.

### Stage title protocol (JS → Qt)

- Chibi-only load: `READY` → Qt fetches `availableAnimations` and plays
  `born`.
- Udimo load (`udimo_skel`/`udimo_atlas` query params): JS shows the udimo
  `born→idle` silently and sends `UDIMO_READY`; the chibi preloads in the hidden
  second layer and sends `READY` (animations sync, born suppressed while the
  udimo is active). The first interaction calls `window.udimoInteract()`:
  udimo `jump` → swap to the chibi `born` → `TRANSFORMED` (Qt plays the born
  voice only).
- Character switch: `window.preloadCharacter()` loads the next model in the
  standby layer; `PRELOAD_READY` makes Qt call `window.activatePreloaded()`
  after a ≥700 ms minimum, crossfading layers without reloading the page.
- Failure paths: `UDIMO_FAILED` falls back to the chibi immediately;
  `PRELOAD_ERROR` or a 15 s timeout falls back to a full page reload.

Layer scaling is per slot (`.spine-layer`); `#player-container` only carries the
stage offset and walk lean. Do not resize the window or move the web view for
any of these transitions.

## 7. Adding strings

1. Add the key to both `STRINGS["zh"]` and `STRINGS["en"]` in `i18n.py`.
2. Use `i18n.t("key", **kwargs)` in Python, or pass localized text from Python
   into JS (do not hardcode Chinese in HTML except fallbacks).
3. Run `tools\check.ps1`; the i18n parity check must pass.

## 8. Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| WebGL error page in a fresh VM | Missing SwiftShader/Vulkan files; ensure `build.bat` copied `vendor/swiftshader/*` into `_internal\PySide6`. Never use `--disable-gpu`. |
| `dist` cannot be deleted / PyInstaller WinError 32 | Running pet or Explorer/AV holds the folder; close it, or let the script use `build_out`. |
| `setting.txt` FileNotFoundError in a packaged exe | Should be handled by the tolerant readers; re-check `app_paths.ensure_ready()` and `spider` module import. |
| Scraping fails with a TLS certificate error | Trust the corporate CA via `REQUESTS_CA_BUNDLE`; `REVERSE1999_SPIDER_INSECURE=1` is a last-resort local override. |
| API key shows empty after moving to a new machine | DPAPI is user/machine-bound; re-enter the key. |
| Port 8000 already in use | Another pet instance is running; close its pets (pet right-click → close, or tray → close all) — quitting the panel is the real exit. |
| `python panel.py` exits immediately | Another panel instance owns the IPC name `Reverse1999PetPanel_IPC`; close the old one. |
| No born/click voice for one character | Old `config.json` may miss that `action_sounds` category while `sounds/<lang>/<category>_1.ogg` exists; `play_action_voice` now falls back to the numbered file. If the files are absent too, run 🌐 sync voices. |
| Voice plays but no subtitle | Skin `subtitles.json` may lack entries for voice files shared from the default skin. `load_character` now merges the base skin's subtitles for missing keys; install/sync also merges them into the skin. |
| Offscreen check crashes on GLES | Expected; offscreen cannot render WebGL. Use the pure checks only. |
| `build.bat` garbled commands | File was saved as UTF-8/LF; restore ASCII + CRLF. |

## 9. Manual smoke before release

1. `python panel.py` → three tabs, character list groups/collapses.
2. Install/refresh one character (`--lore`, `--sync-voices`) and open details.
3. `python main.py` → pet appears; subtitle expands/collapses; drag/drop;
   right-click → walk/stop, forms, skill board.
4. Chat: configure a temporary key, send one message, verify streaming and
   history; then remove the temporary key.
5. `cmd /c "build.bat < nul"` and run the exe once (`--oobe`).
