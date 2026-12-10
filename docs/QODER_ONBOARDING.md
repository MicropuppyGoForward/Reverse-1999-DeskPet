# Qoder onboarding

Qoder joins the **same working tree** as the existing DeepSeek Harness agent.
Read `AGENTS.md` and `.qoder/rules/*.md` first; the rules there override this
note when they conflict.

## 1. Open the workspace

1. Open `D:\SICP\Projects\chibi_r1999` (trust the folder if prompted).
2. Wait for the initial index. It should exclude `.gitignore` and
   `.qoderignore` entries: `characters/`, `dist/`, `build/`, `res/`, `.venv/`,
   `vendor` binaries, configs and `_*.png`.
3. Verify in the Index panel that those directories are **not** indexed. If they
   are, fix `.qoderignore` before continuing (indexing 2.6 GB of game assets will
   slow every request).

## 2. Read these, in order

1. `AGENTS.md` — shared contract, invariants, boundaries.
2. `.qoder/rules/00-project.md` … `40-testing.md` — topic rules.
3. `docs/COLLABORATION.md` — task claims, hot-file ownership, build lock.
4. `docs/TASKS.md` — current work; claim a row before editing.
5. `docs/DEVELOPMENT.md` — setup, run, test, build, troubleshooting.
6. `README.md` / `DISTRIBUTION.md` — product behavior and packaging.

## 3. Environment setup

```powershell
python -m pip install -r requirements-dev.txt
$env:REVERSE1999_DATA_DIR = "$env:TEMP\r1999-qoder"   # never use the real config
tools\check.ps1
```

Do not read `ai_config.json`/`setting.txt` or decrypt the user's API key. Use a
throwaway key only if a manual chat test is explicitly requested.

## 4. First task (read-only audit)

Paste this to Qoder as the first instruction:

> Read AGENTS.md, .qoder/rules/*, docs/DEVELOPMENT.md, docs/COLLABORATION.md and
> docs/TASKS.md. Then do a READ-ONLY audit: (1) summarize the runtime
> architecture and the five invariants you must never break; (2) run
> `tools\check.ps1` and report the result; (3) check that the workspace index
> excludes `characters/`, `dist/`, `res/`, `.venv/`; (4) list risks you see for
> parallel work. Do not edit files, do not build, do not read `ai_config.json`
> or `setting.txt`.

Claim **T-006** in `docs/TASKS.md` for this audit.

## 5. Working rules for Qoder

- One agent at a time on `main.py`, `panel.py`, `spider.py`, `index.html`,
  `skill_ui.html`; check `docs/TASKS.md` before touching them.
- Never run `build.bat` while another build/pet is running.
- Commit small, with `area: summary`; never commit configs, `characters/`,
  `dist/`, `build/`, `res/`, `backup.rar`, logs or `_*.png`.
- Run `tools\check.ps1` (and `-Ui` for UI code) before handoff; record results in
  the task card.
- If a change needs a real GPU/installer check, write the manual steps and ask
  the owner instead of claiming it was verified.

## 6. Useful paths

| Need | Path |
| --- | --- |
| Developer guide | `docs/DEVELOPMENT.md` |
| Task board | `docs/TASKS.md` |
| Collaboration rules | `docs/COLLABORATION.md` |
| Agent contract | `AGENTS.md` |
| Qoder rules | `.qoder/rules/` |
| Index exclusions | `.qoderignore` |
| Packaging | `DISTRIBUTION.md` |
