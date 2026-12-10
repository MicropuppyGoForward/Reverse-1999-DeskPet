---
description: Project overview, entry points, hard invariants, and required reading for chibi_r1999.
---

# Project rules — reverse1999 desktop pet

Read `AGENTS.md` and `docs/DEVELOPMENT.md` first. This rule file is a reminder of
the non-negotiables; the full rationale lives in AGENTS.md.

## What to touch

- Python runtime: `main.py`, `panel.py`, `spider.py`, `persona.py`, `tone.py`,
  `i18n.py`, `app_paths.py`, `secretbox.py`, `uninstall_cleanup.py`, `version.py`.
- Front end: `index.html`, `skill_ui.html` (vanilla JS, no bundler), vendored
  `spine-player.js` (avoid editing unless a rendering bug requires it).
- Docs: `README.md`, `DISTRIBUTION.md`, `docs/`.

## Commands

```powershell
python -m pip install -r requirements-dev.txt
$env:REVERSE1999_DATA_DIR = "$env:TEMP\r1999-dev"
python panel.py
python main.py
tools\check.ps1
cmd /c "build.bat < nul"
```

## Non-negotiables

1. Config lives in the DPAPI-protected user data directory; never add a config
   file to the repo or read the user's decrypted API key.
2. Window size is user-configurable (default 200×320); show/hide with the
   `QRegion` mask, never by resizing the window or moving the web view. Use
   `visible_height()` for anchored UI.
3. Straight-alpha Spine textures need `premultipliedAlpha=false`; keep the
   2× DPR supersampling and the SwiftShader vendor fallback.
4. `build.bat` must remain ASCII + CRLF; never run two builds at once.
5. `characters/`, `res/`, `backup.rar` are copyrighted/local-only and
   git-ignored. Never add or redistribute them.
6. User-visible strings require zh + en i18n entries.
7. Scraping is `requests`-only; Playwright is intentionally removed.

## Before committing

- `tools\check.ps1` passes; UI changes also run `tools\check.ps1 -Ui`.
- `git status` contains no configs, assets, `dist/`, or scratch screenshots.
- Update `docs/TASKS.md` and the changelog note in your task card.
