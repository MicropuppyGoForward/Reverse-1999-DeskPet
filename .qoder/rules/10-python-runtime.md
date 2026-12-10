---
description: Python/Qt conventions for the desktop pet runtime and control panel.
paths:
  - "**/*.py"
---

# Python & Qt rules

## Threading

- UI work stays on the Qt main thread. Long network/scrape tasks run in
  `QThread` workers (`AIChatWorker`, `ToneJob`, `InstallJob`, `BatchInstallJob`,
  `ListJob`, `VoiceJob`, `LoreJob`) and report back via signals.
- Never touch widgets from a worker thread. Use signals (`log_line`, `progress`,
  `done`, `chunk_received`, …).
- Cancellation: every job must observe its `should_stop` callable / cancel flag
  and exit promptly; stop timers and disconnect signals before `wait()`.

## Process I/O

- Console output on Chinese Windows is GBK; `main.py`/`panel.py` install a
  `SafeStream` that drops unencodable characters. Do not print emoji or raw
  user text without going through that path.
- `print()` is acceptable for CLI diagnostics (`spider.py`), but GUI code must
  surface errors in the UI and in the log pane, not only stdout.

## Configuration and secrets

- Read/write config only through `app_paths.py` and `secretbox.py`.
- API keys are `dpapi:v1:` ciphertext. Never call `secretbox.unprotect()` for
  logging, never put a real key in tests or docs.
- Preserve unknown keys when rewriting JSON configs.

## i18n and text

- All user-facing text goes through `i18n.t(key, **kwargs)`. Add zh and en
  entries together; keep parameter names identical.
- Voice/subtitle language selection (`zh`/`en`/`both`) is independent from UI
  language; when displaying subtitles use the existing `_subtitle_text` helper.

## Style

- Prefer small, local changes; this codebase has few abstractions and no test
  framework. Do not introduce dataclasses/frameworks for one call site.
- Keep public helpers module-level and typed by docstring when non-obvious.
- Avoid broad refactors of `main.py`/`panel.py` in the same change as a feature.
- Close resources (`requests` sessions, QProcess/QThread, temp dirs) and keep
  package imports at module top unless the import is optional/heavy.
