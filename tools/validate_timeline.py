#!/usr/bin/env python3
"""Validate a doodle-Blender timeline against config/style.json.

Usage:
    python tools/validate_timeline.py [timeline/timeline.example.json]

Exit code 0 = all checks pass, 1 = at least one failure.
Pure standard library, so it runs without Blender.

This is the automated half of the `producer` gate: frame math, caption length,
character limits, camera variety, lighting colors and the bottom-third safe area
(projected through the same pinhole model Blender uses for a vertical sensor fit).
"""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


# ----------------------------------------------------------------- math helpers
def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(a):
    n = math.sqrt(_dot(a, a)) or 1.0
    return (a[0] / n, a[1] / n, a[2] / n)


def _lerp(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(len(a)))


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def project(point, cam_pos, cam_target, lens_mm, style):
    """Return (ndc_x, ndc_y) of a world point, or None when behind the camera.

    Blender world is Z-up. The sensor is fitted to the vertical axis (sensor_fit
    VERTICAL), so tan(vfov/2) = sensor/2/lens and the horizontal extent is scaled
    by width/height.
    """
    w, h = style["resolution"]
    tan_v = style["sensor_mm"] / 2.0 / lens_mm
    tan_h = tan_v * (w / h)
    fwd = _norm(_sub(cam_target, cam_pos))
    right = _norm(_cross(fwd, (0.0, 0.0, 1.0)))
    up = _cross(right, fwd)
    rel = _sub(point, cam_pos)
    depth = _dot(rel, fwd)
    if depth <= 0.05:
        return None
    return (_dot(rel, right) / depth / tan_h, _dot(rel, up) / depth / tan_v)


def interp_path(keys, frame):
    """Linear interpolation over [{'frame': int, 'pos': [x, y, z]}], clamped."""
    keys = sorted(keys, key=lambda k: k["frame"])
    if frame <= keys[0]["frame"]:
        return tuple(keys[0]["pos"])
    for a, b in zip(keys, keys[1:]):
        if frame <= b["frame"]:
            span = max(b["frame"] - a["frame"], 1)
            return _lerp(a["pos"], b["pos"], (frame - a["frame"]) / span)
    return tuple(keys[-1]["pos"])


def pose_at(pose_keys, frame):
    current = pose_keys[0]["pose"]
    for k in sorted(pose_keys, key=lambda k: k["frame"]):
        if k["frame"] <= frame:
            current = k["pose"]
    return current


def camera_at(shot, frame, snap):
    """Camera pose after the snap: linear drift from `from` (f0+snap) to `to` (end)."""
    cam = shot["camera"]
    t0 = shot["start"] + snap
    t1 = shot["end"]
    t = min(max((frame - t0) / max(t1 - t0, 1), 0.0), 1.0)
    return (
        _lerp(cam["from"]["pos"], cam["to"]["pos"], t),
        _lerp(cam["from"]["target"], cam["to"]["target"], t),
    )


# ---------------------------------------------------------------------- checks
class Report:
    def __init__(self):
        self.failures: list[str] = []
        self.passes = 0

    def check(self, ok: bool, message: str):
        if ok:
            self.passes += 1
        else:
            self.failures.append(message)


def validate(timeline: dict, style: dict) -> Report:
    r = Report()
    lim = style["limits"]
    meta = timeline["meta"]
    shots = timeline["shots"]
    chars = {c["id"]: c for c in timeline["characters"]}

    # --- format ---------------------------------------------------------------
    r.check(meta["fps"] == style["fps"], f"fps must be {style['fps']}, got {meta['fps']}")
    r.check(
        list(meta["resolution"]) == list(style["resolution"]),
        f"resolution must be {style['resolution']}",
    )
    r.check(shots[0]["start"] == 0, "first shot must start at frame 0")
    for a, b in zip(shots, shots[1:]):
        r.check(b["start"] == a["end"] + 1, f"shots {a['id']}->{b['id']} are not contiguous")
    total = shots[-1]["end"] + 1
    r.check(meta["total_frames"] == total, f"total_frames {meta['total_frames']} != {total}")
    runtime = total / style["fps"]
    r.check(
        lim["min_runtime_s"] <= runtime <= lim["max_runtime_s"],
        f"runtime {runtime:.1f}s outside {lim['min_runtime_s']}-{lim['max_runtime_s']}s",
    )

    # --- colors ----------------------------------------------------------------
    def all_colors(obj, path=""):
        if isinstance(obj, dict):
            for k, v in obj.items():
                yield from all_colors(v, f"{path}.{k}")
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                yield from all_colors(v, f"{path}[{i}]")
        elif isinstance(obj, str) and HEX_RE.match(obj):
            yield path, obj.lower()

    for path, col in all_colors(timeline):
        r.check(col not in style["forbidden_hex"], f"pure black used at {path}")
    r.check(meta["ink"].lower() == style["ink"].lower(), "meta.ink must equal style ink")
    bg = hex_to_rgb(timeline["world"]["background"])
    lo, hi = (hex_to_rgb(c) for c in style["world"]["background_range"])
    r.check(
        all(lo[i] <= bg[i] <= hi[i] for i in range(3)),
        "world.background must sit between #081021 and #0d1b2a",
    )
    dens = timeline["world"]["volume_density"]
    d_lo, d_hi = style["world"]["volume_density_range"]
    r.check(d_lo <= dens <= d_hi, f"volume_density {dens} outside {d_lo}-{d_hi}")
    r.check(
        timeline["world"]["fill_color"].lower() == style["world"]["fill_color"],
        "fill light must be the navy #3a5a8c",
    )
    for col in timeline["world"]["warm_colors"]:
        r.check(col.lower() in style["world"]["warm_colors"], f"warm light {col} not tungsten")

    # --- characters ------------------------------------------------------------
    r.check(len(chars) <= lim["max_characters"], f"more than {lim['max_characters']} characters")
    accents = [c["accent"].lower() for c in chars.values()]
    r.check(len(set(accents)) == len(accents), "character accent colors must be unique")
    for c in chars.values():
        for field in ("headwear", "face_detail", "clothing", "accent", "poses"):
            r.check(bool(c.get(field)), f"character {c['id']} missing {field}")

    # --- shots -----------------------------------------------------------------
    types = [s["camera"]["type"] for s in shots]
    for a, b in zip(types, types[1:]):
        r.check(a != b, f"camera type repeats back to back: {a}")
    for needed in style["camera_types"]:
        r.check(needed in types, f"camera type '{needed}' never used")

    zone_ids = {z["id"] for z in timeline["zones"]}
    ys = sorted(z["y"] for z in timeline["zones"])
    r.check(
        all(b - a >= style["zone_spacing_m"] for a, b in zip(ys, ys[1:])),
        "zones overlap (spacing below zone_spacing_m)",
    )

    snap = lim["snap_frames"]
    last_caption_end = -1
    for s in shots:
        sid = s["id"]
        r.check(s["zone"] in zone_ids, f"{sid}: unknown zone {s['zone']}")
        r.check(
            lim["lens_mm"][0] <= s["camera"]["lens"] <= lim["lens_mm"][1],
            f"{sid}: lens {s['camera']['lens']}mm outside {lim['lens_mm']}",
        )
        r.check(s["end"] - s["start"] > snap, f"{sid}: shot shorter than the snap")

        gag = s.get("gag")
        r.check(gag is not None, f"{sid}: every shot needs one visual gag")
        if gag:
            r.check(s["start"] <= gag["frame"] <= s["end"], f"{sid}: gag frame outside shot")
            r.check(gag["character"] in chars, f"{sid}: gag character unknown")

        for cap in s["captions"]:
            words = len(cap["text"].split())
            r.check(
                0 < words <= lim["max_caption_words"],
                f"{sid}: caption has {words} words (max {lim['max_caption_words']}): {cap['text']!r}",
            )
            r.check(s["start"] <= cap["start"] < cap["end"] <= s["end"], f"{sid}: caption outside shot")
            r.check(cap["start"] > last_caption_end, f"{sid}: caption overlaps the previous one")
            last_caption_end = cap["end"]

        # safe area: sample just after the snap, mid shot, and at the last frame
        w_m, h_m = style["sprite_size_m"]
        sq = lim["squash_margin"]
        samples = [s["start"] + snap, (s["start"] + snap + s["end"]) // 2, s["end"]]
        for sc in s["characters"]:
            r.check(sc["id"] in chars, f"{sid}: unknown character {sc['id']}")
            r.check(
                all(s["start"] <= k["frame"] <= s["end"] for k in sc["path"] + sc["poses"]),
                f"{sid}/{sc['id']}: path or pose key outside shot",
            )
            for pk in sc["poses"]:
                r.check(
                    pk["pose"] in chars[sc["id"]]["poses"],
                    f"{sid}/{sc['id']}: pose {pk['pose']} not declared",
                )
        for f in samples:
            cam_pos, cam_tgt = camera_at(s, f, snap)
            lens = s["camera"]["lens"]
            for sc in s["characters"]:
                x, y, z = interp_path(sc["path"], f)
                half = w_m * sq / 2.0
                for px, pz, tag in (
                    (x - half, z, "foot-left"),
                    (x + half, z, "foot-right"),
                    (x - half, z + h_m * sq, "head-left"),
                    (x + half, z + h_m * sq, "head-right"),
                ):
                    ndc = project((px, y, pz), cam_pos, cam_tgt, lens, style)
                    ok = (
                        ndc is not None
                        and abs(ndc[0]) <= 1.0
                        and ndc[1] <= 1.0
                        and (tag.startswith("head") or ndc[1] >= lim["bottom_third_ndc"] - 1e-6)
                    )
                    r.check(ok, f"{sid}/{sc['id']} f{f}: {tag} leaves the safe area (ndc={ndc})")
            for p in s.get("props", []):
                px, py, pz = p["pos"]
                sx, sy, sz = p["size"]
                ndc = project((px, py - sy / 2, pz), cam_pos, cam_tgt, lens, style)
                ok = ndc is not None and ndc[1] >= lim["bottom_third_ndc"] - 1e-6
                r.check(ok, f"{sid} f{f}: prop {p['type']} base enters the bottom third (ndc={ndc})")
    return r


def main(argv: list[str]) -> int:
    path = Path(argv[1]) if len(argv) > 1 else ROOT / "timeline" / "timeline.example.json"
    style = json.loads((ROOT / "config" / "style.json").read_text(encoding="utf-8"))
    timeline = json.loads(path.read_text(encoding="utf-8"))
    report = validate(timeline, style)
    if report.failures:
        print(f"[FAIL] {path.name}: {len(report.failures)} problem(s), {report.passes} checks passed")
        for line in report.failures:
            print("  -", line)
        return 1
    print(f"[OK] {path.name}: {report.passes} checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
