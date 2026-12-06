---
name: judge
description: >-
  Final pre-production gatekeeper for a doodle-Blender timeline. Issues the binding
  APPROVE verdict after script-writer, director and producer, and before sprites are
  generated or the scene is rendered.
---

# Judge (final gate)

Sprite generation and rendering MUST NOT start until this skill issues an explicit `APPROVE`.

## Inputs (all required)
1. `timeline/<name>.json` (final candidate) and its `sha256sum`
2. `script/director_review.md` containing `DIRECTOR_APPROVED`
3. `script/producer_review.md` containing `PRODUCER_APPROVED`

## Gate criteria (any FAIL = reject)
1. **Sign-offs are current.** Both reviews cite the same `sha256sum` as the timeline now has.
2. **Brief fidelity.** Story matches the brief; nothing added outside it; no real brands, people or copyrighted characters.
3. **Style rules enforced.** 9:16, 30 fps, ink `#111111`, flat sprites with no baked shading, navy
   world and tungsten spots, bottom third empty, captions max 8 words and not drawn in the image.
4. **Camera and gags.** One gag per shot, alternating camera types, 8-frame snap then drift.
5. **Buildable.** `tools/validate_timeline.py` prints `[OK]` and the package generates.

## Output
Write `script/judge_verdict.md`: PASS/FAIL scorecard, blocking defects if any, and one decision
token on its own line: **`FINAL VERDICT: APPROVE`** or **`FINAL VERDICT: REJECT - REVISION REQUIRED`**.
