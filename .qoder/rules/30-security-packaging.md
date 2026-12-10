---
description: Security, configuration and packaging rules (DPAPI, data dir, PyInstaller, Setup Factory).
paths:
  - "build.bat"
  - "app_paths.py"
  - "secretbox.py"
  - "uninstall_cleanup.py"
  - "version.py"
  - "DISTRIBUTION.md"
---

# Security & packaging rules

## User data

- Canonical config dir: `%LOCALAPPDATA%\Reverse1999Pet\userdata`, overridable by
  `REVERSE1999_DATA_DIR`. `app_paths.ensure_ready()` creates it, migrates legacy
  `setting.txt`/`ai_config.json`/`app_config.json`, and encrypts plaintext keys.
- Never reintroduce a config read/write that bypasses `app_paths.py`.
- Installed state migrations must be idempotent and must not overwrite an
  existing file in the data dir.

## API keys

- DPAPI only (`secretbox.py`, prefix `dpapi:v1:`). Tokens are machine/user
  bound; document that copying data to another machine requires re-entering the
  key.
- `load_ai_config`/`save_ai_config` must return/handle decrypt failures without
  leaking ciphertext or plaintext into logs/UI.
- Never add a sample key, token, or `.env` file to the repo.

## Build

- `build.bat` must remain **pure ASCII with CRLF** and use `^` line
  continuations carefully; verify with a hex/`file` check after editing.
- After PyInstaller: copy `index.html`, `skill_ui.html`, `spine-player.js`,
  `icons/`, `characters/`, and SwiftShader files into the dist layout. Static
  files must exist next to the exe (the HTTP server root is the exe directory),
  with `main.ensure_web_assets()` as the runtime self-heal.
- `dist` locking: the script falls back to `build_out`; do not delete a locked
  dist manually. Only one build at a time; close the running pet first.
- New Python modules imported by the packaged app need a `--hidden-import` entry
  and, if runtime files, a data copy step.

## Versioning / installer

- `version.py:APP_VERSION` is the single source of truth; Setup Factory’s
  DisplayVersion and the `--cleanup-uninstall --version` argument must match it.
- Uninstall keys are named “product + version”; keep the cleanup command in the
  installer’s Post Install step.
- Do not change the installer layout or registry behavior without updating
  `DISTRIBUTION.md` and recording a manual test.
