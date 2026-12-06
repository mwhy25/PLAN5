---
name: doodle-blender
description: >-
  Turns one story brief into a full production package for a 9:16, 30 fps vertical
  short: hand-drawn black-marker stick-figure sprites inside a lit 2.5D Blender (EEVEE)
  corridor. Use when building or revising the timeline JSON, sprite prompts, shot list
  or the bpy scene for the doodle-Blender pipeline.
---

# Doodle-Blender (master prompt as a working pipeline)

Flat doodle cutouts ("Ricks Clips" style) on alpha-clipped planes, lit by a navy world and
warm tungsten spots, filmed by a camera that never sleeps. The original master prompt is kept
verbatim in `master_prompt.xml` (its placeholders are unfilled on purpose). This skill is the
working version of it: the rules below are the master prompt after its internal conflicts were
resolved, and everything is wired to `config/style.json` and `timeline/*.json`.

## Procedure

1. **Fill the story brief** (theme, tone, ending, caption language, optional full script) by
   editing a copy of `timeline/timeline.example.json`: `meta`, `palette`, `characters`, `zones`,
   `shots`. The example is the "Clockwork Threshold" story from the Plan 4 references, re-cast as
   a doodle comedy.
2. **Gate the script** with the pre-production skills: `script-writer` -> `director` ->
   `producer` -> `judge` (same four-step gate as Plan 4, adapted to Blender).
3. **Validate**: `python tools/validate_timeline.py timeline/<file>.json` must print `[OK]`.
4. **Write the package**: `python tools/build_package.py timeline/<file>.json --srt build/captions.srt`
   produces `script/production_package.md` (narration, character sheet prompt, one sprite prompt
   per pose, shot list with `sprite_or_plate_prompt`, `animation_prompt`, `blender_motion`,
   checklist) and the subtitle file.
5. **Make the sprites**: generate `{id}_{pose}.png` and `gag_{type}.png` with the prompts, drop
   them in `assets/sprites/`. Missing files fall back to procedural placeholders.
6. **Build the scene**: `blender -b -P blender/build_scene.py -- --timeline timeline/<file>.json --out build/scene.blend`
   (add `--render` for `build/doodle.mp4`, `--frames 0 120` for a quick range).

## Rules (resolved)

| Topic | Rule |
|---|---|
| Format | 1080x1920, 30 fps everywhere (timeline, Blender, animation prompts) |
| Captions | max 8 words, added in editing, never drawn in the image or the 3D scene |
| Safe area | main subject in the upper two thirds; bottom third (NDC y < -0.333) empty of characters and props in every shot |
| Ink | `#111111` on sprites, props and the `ink` palette entry; pure `#000000` is forbidden anywhere |
| Sprites | flat solid fills, no baked shading, gradient or shadow; all light and shadow come from the 3D scene |
| Environment | muted, minimal PBR corridor; the white paper background exists only for sprite generation, never in the render |
| Light | world `#081021`-`#0d1b2a`, volume scatter density 0.015-0.025 and anisotropy 0.3, warm spots `#ffaa44`/`#ffd180`, cool navy area fill `#3a5a8c`, Fog Glow bloom |
| Characters | max 4; they differ only by accessories (headwear, face detail, clothing, accent color); never change accessories between shots |
| Shots | one clear idea readable in under 2 s, one visual gag each, camera types alternate close-up / medium / wide / low angle, lens 40-45 mm |
| Camera | 8-frame exponential ease-out snap between beats, then slow linear drift; no shake |
| Motion | 8 fps line-boil (each wobble held 3-4 frames), squash and stretch, gags pop in with overshoot |
| Zones | each beat gets its own corridor zone along +Y (spacing 30 m) so nothing collides; reuse a small set of locations |

## Deliberate interpretations of the master prompt

- **Yaw-only facing.** The prompt asks for a Track To constraint "locked to Z-axis rotation only".
  `build_scene.py` uses a pivot empty with a **Locked Track** (lock axis Z) toward the camera,
  which does exactly that; a plain Track To would pitch the cutouts backward.
- **Palette.** The prompt leaves accent hex values open; the example uses vermilion `#ff4a2b`,
  gold `#ffd21f`, teal `#19e6d0`, cyan `#00d9ff`.
- **Close-ups** keep the full-body sprite and are framed so the feet stay above the bottom third
  (the subject fills the upper two thirds) instead of cropping the body.

## Hard limits to remember

`tools/validate_timeline.py` checks frame math, caption length, character limit, camera variety,
light colors and the projected safe area. It does not judge whether the jokes land; that is the
director's job.
