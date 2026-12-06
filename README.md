# PLAN5: Doodle-Blender pipeline

Vertical short (9:16, 1080x1920, 30 fps) made of hand-drawn black-marker stick-figure sprites
standing inside a lit 2.5D Blender (EEVEE) corridor. It merges two things:

- the **doodle-Blender master prompt** (`.agents/skills/doodle-blender/master_prompt.xml`, verbatim), and
- the **pre-production gate** from `mwhy25/Plan-4-Track-B` (script-writer, director, producer, judge),
  adapted from the pure-code SDF pipeline to Blender.

One timeline JSON drives everything: validation, the written package, subtitles and the `bpy` scene.

```text
.agents/skills/        doodle-blender (master prompt + working rules), script-writer, director, producer, judge
config/style.json      format, ink, light colors, limits (single source of truth)
timeline/              timeline.example.json  ("Clockwork Threshold" as a deadpan doodle comedy, 60 s, 10 shots)
tools/                 validate_timeline.py, build_package.py
blender/build_scene.py builds the whole scene, keyframes it, optional render
script/                production_package.md (generated from the timeline) + gate files (reviews, verdict)
assets/sprites/        {id}_{pose}.png and gag_{type}.png go here (placeholders are generated when missing)
docs/                  placeholder_sprites.png (what the generated placeholders look like)
references/            Plan 4 Track B material kept for reference only (script, reviews, old skills, palette code)
```

## Quick start

```bash
# 1. check the timeline (frame math, captions <= 8 words, camera variety, light colors, bottom-third safe area)
python tools/validate_timeline.py timeline/timeline.example.json

# 2. write the package (narration, sprite prompts, shot list, checklist) and subtitles
python tools/build_package.py --srt build/captions.srt

# 3. build the scene in Blender 4.x (background mode), optionally render
blender -b -P blender/build_scene.py -- --timeline timeline/timeline.example.json --out build/scene.blend
blender -b -P blender/build_scene.py -- --render --frames 0 120     # quick 4 s test render
```

The tools need only Python 3.10+. The Blender script uses numpy, which ships with Blender.

## Workflow for a new story

1. Copy `timeline/timeline.example.json`, rewrite `meta`, `palette`, `characters`, `zones`, `shots`.
2. Run the gate: `script-writer` -> `director` -> `producer` -> `judge`. Reviews are written to
   `script/` and must cite the timeline's `sha256sum`, so stale approvals are detectable.
3. Generate sprites from `script/production_package.md` and save them in `assets/sprites/`.
4. Build and render. Add the captions in editing from `build/captions.srt`.

## What changed versus Plan 4 Track B

| | Plan 4 Track B | PLAN5 |
|---|---|---|
| Renderer | moderngl SDF raymarch + Skia, zero Blender | Blender EEVEE, procedural meshes + sprite planes |
| Format | 1920x1080, 24 fps, 16 shots | 1080x1920, 30 fps, 10-shot example (any count) |
| Look | cel shading, halftones, 4 px ObjectID outlines | flat doodle sprites, inverted-hull ink outlines, line-boil |
| Asset rule | zero Blender scenes | zero external 3D assets (all geometry is procedural) |
| Gate | 4 skills | same 4 skills, rewritten for this pipeline |

`references/plan4_track_b/` holds the original script, director/producer/judge files, the four old
skills and `palette_track_b.py` exactly as they were at commit `1facbd8` of Plan-4-Track-B.

## Status and honest limits

- `tools/validate_timeline.py` passes on the example (403 checks), and `tools/build_package.py` runs.
- `blender/build_scene.py` has **not been run in real Blender** yet: the machine that wrote it had no
  Blender. Its drawing code was run and checked (`docs/placeholder_sprites.png`), and its control flow
  was smoke-tested against a mock `bpy`, but real API behavior (especially compositor, volumetrics and
  alpha settings on Blender 4.2+ versus 5.x) still needs a first run. Fixes will likely be small.
- The example's story brief (tone, ending, palette) was assumed from the Plan 4 script; replace it freely.
- The webtoon / "Kita Gakuen" reference images mentioned earlier are not in this repo yet.
