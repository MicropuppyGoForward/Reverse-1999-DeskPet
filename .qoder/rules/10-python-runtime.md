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

## Cross-talk

- `CrossTalkManager` (main.py) drives pet-to-pet chats. Keep the eligibility
  guards (udimo / sleeping / dragging / switching / running AI request) and the
  30 s quiet gate from `crosstalk.is_eligible`; 2–4 lines, ≥2 visible pets.
- AI lines are subtitle-only (`showSubtitleStream`); the canned fallback must go
  through `play_sound` so it keeps voice + subtitles. Never append cross-talk
  turns to `chat_history`.
- Participants gather first via `start_walk(target_x, manual=True)` with a
  temporary faster speed; always stop the walks and restore `walk_speed` on
  cancel/finish before reusing the pet.
- `crosstalk.clean_line` must stay the single output filter: first line only,
  strip `A:`/`Name：` speaker prefixes (pass participant `names=`), quotes,
  actions and parentheticals; keep the `[name] line` transcript format so the
  model does not imitate colon prefixes. The prompt must keep the player
  ("司辰"/Timekeeper) out of the chat and forbid addressing partners that way.
- Qt-free logic (intervals, picking, planning, cleaning) belongs in
  `crosstalk.py`; Qt scheduling/timers belong in `CrossTalkManager`.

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
