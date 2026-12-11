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
  (`AIChatWorker`). Normal chat floors the request `max_tokens` at 1024
  (cross-talk at 512) since reasoning-capable models spend part of the budget
  before the visible answer; the worker logs a warning on
  `finish_reason=length`.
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

### Pet cross-talk (`crosstalk.py` + `CrossTalkManager`)

When at least two pets are on screen, they occasionally chat with each other.

- Frequency: `app_config.cross_talk` ∈ `off/low/normal/high` (default `low`),
  edited in the panel settings tab. The panel is re-read before every check;
  `off` stops conversations immediately and the scheduler keeps a 60 s idle
  poll, so re-enabling applies without restarting the pet.
- Participation: random 2–3 visible, idle pets (not sleeping/dragging/switching/
  walking/udimo, no running AI request, no user interaction in the last 30 s);
  pets that have a room model must also be in the room persona, so the gathering
  walk always has a real `walk` clip. 2–4 lines, speakers rotate without
  repeating the same pet twice in a row.
- Gathering: before the first line the participants walk toward the group
  midpoint (targets spaced ~0.55× window width) via `start_walk(target_x,
  manual=True)` with a mildly faster `walk_speed` (`gather_walk_speed`: +10,
  capped at 70, never slower than the user's setting), capped at 12 s.
  `start_walk` defers (and requests the room persona) whenever a room model is
  loaded but the pet is not in it, so strolls never fall back to the procedural
  fight gait. If the group is already closer than the target spread, nobody
  moves — they keep their positions instead of being pushed apart. Right before
  the first line everyone turns toward the group center via `window.setFacing`
  (mirror only, no walk lean). Cancel stops the walks and restores the speed.
- Tone: the cross-talk prompt keeps replies on everyday small talk (weather,
  food, rest, small observations) and forbids expanding grand world lore —
  explicitly no "Storm"/setting events — while still allowing character habits
  and identity to color the lines.
- Output hygiene: cross-talk no longer reuses the player-facing world prompt.
  `persona.build_cross_talk_messages` assembles its own system prompt (suitcase
  scene + character card + style profile without the `address` field + voice
  samples whose leading participant/player names are stripped and remaining
  司辰/维尔汀/Timekeeper/Vertin mentions replaced with a plain “you”), then
  states the identities and asks to avoid address-heavy openings: “you are
  <speaker>, the other(s) are <partners>; do not start most lines with an
  address, and if you must, never player names or your own name”.
  Speaker prefixes / multi-speaker output are forbidden. The transcript uses
  `[name] line` formatting (not `name:`), and `crosstalk.clean_line` strips
  `A:` / `Name：` prefixes (real participant names included), keeps only the
  first line, drops quotes/actions/parentheticals and clamps to one sentence.
  The normal-chat world prompt likewise asks for few address-heavy openings,
  the tone profile's `address` line is marked optional, and few-shot examples
  use a neutral 用户/User label with leading 司辰 stripped.
- Content: each line is one request through `persona.build_cross_talk_messages`
  (cross-talk-specific system prompt + the transcript so far). AI lines are
  subtitle-only — there is no TTS. When no API key is configured or a request
  fails/times out (12 s per line, 90 s per conversation), the remaining lines
  fall back to each pet's `idle_chats` voice line via `play_sound(priority=10)`.
- Display: `showSubtitleStream` per line (4–7 s from text length) plus a
  `posture`/`giddy` gesture. Any interaction on any pet (click, double-click,
  right-click, switch, close, chat) cancels the rest and hides the subtitles
  (`DesktopPet._note_interaction`).
- While busy, the per-pet idle chat / random actions / auto-walk are suppressed.
  Cross-talk never writes `chat_history` and never touches the roster.
- `crosstalk.py` holds the Qt-free logic (intervals, eligibility, participant
  picking, line planning, duration, text cleaning); `tools/smoke.py` covers it.

### Wilderness (room) model and personas

- Optional `characters/<slug>/room/` holds the community-unpacked wilderness Spine
  model (`*_room.skel`, atlas, png). `config.json.room` is
  `{id, skel, atlas, time_scale?}`; a missing file, `"enabled": false`, or the
  global `app_config.room_persona == "off"` turns the feature off.
- Install tries a best-effort fetch from `myssal/Reverse-1999-CN-Asset`
  (`spider.supplement_room`: `mappings/ArcanistMap.json` → `roles/<dir>` → raw
  skel/atlas/png). Failures only log `[ROOM]` lines and never gate install.
  Three consecutive failures pause retries for `ROOM_RETRY_SEC` (default 60 s;
  override with `REVERSE1999_ROOM_RETRY_SEC` when debugging, 1–3600 s).
  Backfill with the 🌿 button in the character detail dialog, the home-screen
  「🌿 批量补充荒原模型」 button (`BatchRoomJob`), or
  `python spider.py --room-only <base>`.
- Runtime keeps two players in the existing two stage layers (no third WebGL
  context): peace persona = room model (`idle`/`click`/`hit`/`sleep` + real
  `walk` clip), combat persona = the current fight model. Long-press skill board
  crossfades to fight; board close or skill cooldown returns to peace.
  Click/random interactions draw from all non-locomotion room clips (click
  variants weighted ×6); `idle_birthday_up` is merged with
  `idle_birthday_loop` into one interaction (up once, then loop until the next
  action). Persona switches clear tracks and restore the setup pose first, so a
  model paused mid-`born` cannot flash a stale pose during the crossfade.
- Stage messages: Qt → `window.loadRoom`, `window.setPersona`,
  `window.disposeRoom`; JS reports `ROOM_READY` / `ROOM_FAILED` /
  `PERSONA_READY:room|fight` through `document.title`. After the fight model's
  `born` finishes (or when the character has no `born`), JS reports
  `BORN_DONE`; Qt keeps the fight persona until then before fading to the room
  model (4500 ms fallback), so the udimo jump → born → wilderness order stays
  natural. A `setPersona` request arriving during the 300 ms crossfade is queued
  in JS and runs after the current fade; Qt only executes the pending persona
  callback when `PERSONA_READY` matches `_persona_wanted` (with
  `_persona_ack_pending` preventing stale-ack shortcuts), so skills requested
  mid-transition still land on the fight model. Facing is kept in the global
  `stageFacing` sign and applied by `skeletonPose`, so a crossfade never mirrors
  the incoming model back to the default left-facing pose.
  `window.availableAnimations` stays the fight list; room actions live in
  `window.roomAnimations`.
- Walking loops the room `walk` clip when available (`walkTimeScale` from
  `room.time_scale`); the lifecycle `complete` event of a looping clip must not
  be treated as “finished”. The 220 ms `stopGait` fade aborts when a new gait
  has already started, so a stale stop transition cannot replace a fresh walk
  with idle. Procedural gait remains the fallback for models without a walk
  clip. Character switches dispose the room player and reload it after `READY`.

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
| Wilderness model never appears | Check the install log for `[ROOM]` lines: the community repo may be unreachable or the character may be missing from the index. Use the detail dialog 🌿 button or `python spider.py --room-only <base>`; `room_persona` must be `on`. |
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
