---
name: script-writer
description: >-
  Writes and revises the narration, captions and shot beats for a doodle-Blender short
  (9:16, 30 fps) as timeline JSON, before Director, Producer and Judge review. Use when
  drafting or revising the story, captions, gags or per-shot staging.
---

# Script Writer

Author the story as data: `timeline/<name>.json`. The human-readable package is generated from
it by `tools/build_package.py`, so never hand-edit `script/production_package.md`.

## Inputs
- Story brief: theme, tone, one-sentence ending, caption language, optional full script.
- Revision notes from `director`, `producer` or `judge`.
- Reference material in `references/` (the Plan 4 "Clockwork Threshold" script is one).

## Procedure
1. **Spine and characters.** Max 4 recurring characters. Each gets 1 headwear + 1 face detail +
   1 clothing item + 1 unique accent color, plus a pose list (`idle`, `run`, `shocked`, `smug`, ...).
   Bodies are identical; only accessories differ.
2. **Shots.** Target 60-90 s at 30 fps. Per shot: contiguous `start`/`end` frames, `zone`, camera
   `type` (alternate close-up / medium / wide / low angle), lens 40-45 mm, `characters` with `poses`
   and `path`, optional `props`, exactly one `gag`, one-sentence `visual`, `impact_frames`.
3. **Captions.** Max 8 words each, inside their shot, never overlapping, in the brief's language.
4. **Stay inside the brief.** Do not add story elements the brief did not ask for. No real brands,
   logos, real people or copyrighted characters.
5. **Run** `python tools/validate_timeline.py <file>` until it prints `[OK]`, then hand off.

## Output
The updated `timeline/<name>.json` and a `Draft vN` note in `meta.note`.
