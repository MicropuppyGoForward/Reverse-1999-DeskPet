# Collaboration guide (two agents, one working tree)

This project is developed by a human owner plus multiple AI agents in the **same
folder** (`D:\SICP\Projects\chibi_r1999`). Git is local-only; there is no remote
and no CI. The goal of these rules is to prevent two agents from silently
overwriting each other.

## 1. Roles

- **Owner (human)**: decides priorities, approves plans, runs the installer and
  real-machine checks.
- **lead**: DeepSeek Harness session; coordinates, reviews diffs, does the
  riskier runtime changes.
- **qoder**: Qoder workspace agent; same repository, same rules.

Agents are peers; nobody has implicit authority over the other's uncommitted
work. The task card is the source of truth for “who is editing what”.

## 2. Task flow

1. Pick a task from [`TASKS.md`](TASKS.md) or ask the owner for one.
2. Claim it: set `Owner`, `Status = in progress`, and list the **exact files**
   you expect to touch.
3. Announce in the task notes if you need a file already claimed by someone
   else; agree on a split before editing.
4. Work in small commits (`area: summary`). Do not rewrite history or revert
   someone else's commit without asking.
5. Run `tools\check.ps1` (and `-Ui` for UI work) before handoff.
6. Update the task card: outcome, files changed, tests run, remaining risks.

## 3. Hot files (single writer)

These files are large and frequently touched; **one agent at a time**:

| File | Typical changes |
| --- | --- |
| `main.py` | window/mask, gait, skills, voices, AI chat, menu |
| `panel.py` | tabs, OOBE, installer jobs, detail dialog |
| `spider.py` | scraping, install, lore/anecdote |
| `index.html` | stage, gait, subtitles |
| `skill_ui.html` | skill board UI |

Everything else (docs, tools, small modules like `version.py`, `i18n.py`
strings) can be edited more freely, but still claim it if the change spans
multiple areas.

If parallel editing is unavoidable:

- split by function/block and write the line ranges in the task card first;
- avoid running formatters or global renames;
- pull/rebase is impossible (no remote); instead `git diff` and merge manually;
- the second agent reviews the first agent's diff before committing.

## 4. Build lock

- Only one `build.bat` at a time.
- Close the running packaged pet (`Reverse1999_pet.exe`) and
  `QtWebEngineProcess.exe` before building; `dist` may be locked otherwise.
- Never delete a locked `dist` by force; let the script fall back to
  `build_out`, or reboot/close the holder.
- Do not build while another agent is running a long scrape/install job (CPU and
  disk contention, and both may touch `characters/`).

## 5. Commit discipline

- Commit only source/docs/tools; never configs (`setting.txt`,
  `ai_config.json`, `app_config.json`), `characters/`, `dist/`, `build/`,
  `res/`, `backup.rar`, logs or scratch screenshots.
- Prefix messages by area: `voice:`, `walk:`, `panel:`, `spider:`, `docs:`,
  `build:`.
- Before committing: `git status` clean of ignored-secret paths,
  `git diff --cached` reviewed, `tools\check.ps1` green.
- No force-push and no history rewriting: the working tree is shared.

## 6. Secrets and user data

- Never read, print, or copy a decrypted API key; never store one in the repo.
- Tests use `REVERSE1999_DATA_DIR=%TEMP%\...` with a throwaway config.
- If a secret is accidentally staged/committed, stop, remove it from the index,
  rotate the key, and tell the owner.

## 7. Handoff checklist

```
Task:            <id + title>
Owner:           <lead|qoder>
Status:          <in progress|review|done>
Changed files:   <paths>
Tests:           tools\check.ps1 [ok/fail], -Ui [ok/fail/na]
Manual checks:   <what you ran, on which machine>
Open risks:      <known gaps / TODOs>
Notes:           <anything the next agent must know>
```

Leave the tree in a state where the other agent can run `tools\check.ps1`
immediately. If you must leave a half-finished change, say so in the task card
and keep it uncommitted with a clear diff.
