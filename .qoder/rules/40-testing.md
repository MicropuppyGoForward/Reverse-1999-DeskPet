---
description: How to run checks and tests safely without touching the user's config or real APIs.
---

# Testing rules

## Required check

```powershell
tools\check.ps1        # py_compile + smoke
tools\check.ps1 -Ui    # + offscreen PanelWindow / DesktopPet construction
```

Both must pass before handoff for any code change. `-Ui` needs
`QT_QPA_PLATFORM=offscreen` (the script sets it); it cannot validate WebGL
rendering because offscreen QtWebEngine has no GLES context.

## Isolation

- Always run with a disposable data dir:
  `$env:REVERSE1999_DATA_DIR = "$env:TEMP\r1999-dev"`.
- Never read, print, or reuse the user’s `ai_config.json` / `setting.txt`.
- Do not call real LLM endpoints in tests. Use fake keys and assert error paths
  locally; network scraping tests are opt-in and limited to one small request.
- Do not start the pet on the default HTTP port while another instance is
  running; it will conflict. Close the installed pet or use a temporary port.

## Manual smoke (when UI/rendering changed)

1. `python panel.py` offscreen or normal: tabs load, character list populates.
2. `python main.py`: pet shows, subtitle expands/collapses, skill board opens and
   closes, drag/drop and walking stop on interaction.
3. WebGL-specific changes need a real desktop run (or external Playwright probe);
   note that the headless check cannot cover them.

## Reporting

Record in the task card: command run, pass/fail, environment caveats (offscreen,
no GPU), and any manual check performed. Do not claim visual verification from a
headless run.
