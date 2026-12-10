---
description: Stage, gait, skill board and rendering rules for index.html / skill_ui.html / spine-player.js.
paths:
  - "index.html"
  - "skill_ui.html"
  - "spine-player.js"
---

# Front-end stage rules

## Window / stage model

- The Qt window has a user-configured size (default 200×320) and a logical stage
  height supplied by the `stage` query parameter. Visibility is controlled by a
  mask in `main.py`; the page must not assume the viewport height equals the
  visible height.
- `#player-container` is bottom-anchored with `height: var(--stage-h, 100vh)`.
  The stage height comes from the `stage` query parameter (`window.setStageMetrics`
  keeps it in sync). Do not resize the canvas or body to hide content.
- The container transform goes through `applyBodyTransform()` (`translateY` +
  `rotate`). Model scale lives per slot on `.spine-layer` via `applyLayerScale()`
  because the outgoing character and the preloaded one can have different
  `scale` values during a crossfade; do not put `scale()` back on the container
  or set layer transforms directly outside `applyLayerScale()`.

## Gait

- `startGait({direction, speed, cadence, effect})` animates only
  `window.petPlayer.skeleton` (`x` sway, `y` bob, `scaleX` facing) plus the
  `#gait-shadow` / `#gait-dust` layers. It must stay reversible:
  `stopGait()` returns `x=0`, `y=-550`, lean 0 without changing the stage.
- `window.setFacing(dir)` mirrors the skeleton only (no walk lean); cross-talk
  uses it so pets that do not need to walk still face each other.
- If a future model ships a real `walk|run|move` animation, `gaitFindWalkClip()`
  loops it and reduces procedural sway; otherwise the procedural gait is used.
- Walk effects live in the `window.GAIT_EFFECTS` registry (`registerGaitEffect(id,
  {cadenceScale, bob, sway, trailScale, emitScale, createDot})`); `trailScale`
  scales particle count and `emitScale` scales emission frequency (default 1).
  Built-ins are `dust` (default, neutral) and `star` (blue-white stars, higher
  bob, lower cadence, sparse trail plus ~40 % of stars floating around the feet).
  The id comes from `app_config.walk_effect` via the `startGait` payload — adding
  an effect means touching index.html, `main.py` (`WALK_EFFECTS`), the panel combo
  and i18n.
- Keep dust subtle and color-neutral: it must be visible on light wallpapers
  without looking like a dark smear (current values are tuned; re-check both a
  light and a dark background). For new effects, check readability on both light
  and dark wallpapers too.

## Skill board

- `renderSkills(payload)` accepts either an array or
  `{skills, ult_points, ult_max, lang}`. Card size is computed by
  `fitSkillBoard()` from the actual viewport; the board must never scroll
  (`html, body { overflow: hidden }`) and cards must never clip.
- Card clicks set `document.title = "SKILL_SELECTED:<id>:<timestamp>"`, hover
  sets `SKILL_HOVER:<id>:<timestamp>`, close sets `SKILL_CLOSE`. Keep the
  300 ms same-card debounce: Qt reads `document.title` changes.
- Three-star “enhanced” state is conveyed by card feedback (`skillFeedback`),
  not a permanent “强化” badge. Do not re-add the badge.

## Rendering quality

- Straight-alpha atlases: `premultipliedAlpha: false` in both SpinePlayer config
  and the WebGL context; `window.__SPINE_DPR = max(devicePixelRatio, 2)` drives
  supersampling in `spine-player.js`.
- Avoid touching the vendored player unless fixing a rendering bug; document
  the exact config change.
