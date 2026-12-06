# Sprites

Put transparent PNGs here. `blender/build_scene.py` loads them by name and generates a flat
procedural placeholder for anything missing, so the scene always builds.

- Characters: `{id}_{pose}.png`, 2:3 portrait, for example `A_idle.png`, `A_run.png`, `B_smug.png`
- Gags: `gag_{type}.png`, 1:1, for example `gag_exclaim.png`, `gag_sparkle.png`
  (types: exclaim, question, sweat, sparkle, lines, impact, music)

Prompts for every file are in `script/production_package.md`. Sprites must be flat fills with
`#111111` marker outlines, no shading and no baked shadow.
