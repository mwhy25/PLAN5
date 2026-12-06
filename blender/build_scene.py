"""Doodle-Blender scene builder (Blender 4.x, EEVEE).

Builds the whole 2.5D scene from timeline/timeline.example.json + config/style.json:
flat hand-drawn doodle sprites on alpha-clipped planes inside a lit, muted 3D corridor
(navy world, warm tungsten spots, cool area fill, volumetric haze, compositor bloom),
a camera with 8-frame exponential snap + linear drift per shot, line-boil wobble,
squash-and-stretch, and pop-in gags.

Run (background, writes a .blend):
    blender -b -P blender/build_scene.py -- --timeline timeline/timeline.example.json --out build/scene.blend
Add --render to render build/doodle.mp4 as well, or --frames 0 120 for a quick range.

Sprites are read from assets/sprites/{id}_{pose}.png and assets/sprites/gag_{type}.png.
When a file is missing a flat procedural doodle placeholder is generated instead, so the
script always runs. The drawing code needs only numpy and works without bpy (importable).
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

try:  # bpy only exists inside Blender; the drawing helpers stay importable without it
    import bpy
except ImportError:  # pragma: no cover
    bpy = None

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

ROOT = Path(__file__).resolve().parent.parent if "__file__" in globals() else Path.cwd()


# =============================================================== color helpers
def hex_srgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))


def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_linear(h: str) -> tuple[float, float, float]:
    r, g, b = hex_srgb(h)
    return (_lin(r), _lin(g), _lin(b))


# ===================================================== procedural doodle drawing
class Canvas:
    """RGBA float canvas, row 0 = bottom (matches Blender image pixel order)."""

    def __init__(self, w: int, h: int, ink: str = "#111111"):
        self.w, self.h = w, h
        self.ink = hex_srgb(ink)
        self.px = np.zeros((h, w, 4), dtype=np.float32)
        yy, xx = np.mgrid[0:h, 0:w]
        self.xx = xx.astype(np.float32) + 0.5
        self.yy = yy.astype(np.float32) + 0.5

    def _paint(self, mask, rgb):
        self.px[mask, 0:3] = rgb
        self.px[mask, 3] = 1.0

    def disc(self, cx, cy, r, rgb, outline=4):
        d2 = (self.xx - cx) ** 2 + (self.yy - cy) ** 2
        if outline:
            self._paint(d2 <= (r + outline) ** 2, self.ink)
        self._paint(d2 <= r * r, rgb)

    def _seg_dist(self, x0, y0, x1, y1):
        dx, dy = x1 - x0, y1 - y0
        l2 = dx * dx + dy * dy or 1e-9
        t = np.clip(((self.xx - x0) * dx + (self.yy - y0) * dy) / l2, 0.0, 1.0)
        return np.hypot(self.xx - (x0 + t * dx), self.yy - (y0 + t * dy))

    def line(self, x0, y0, x1, y1, width, rgb, outline=0):
        d = self._seg_dist(x0, y0, x1, y1)
        if outline:
            self._paint(d <= width / 2 + outline, self.ink)
        self._paint(d <= width / 2, rgb)

    def polyline(self, pts, width, rgb, outline=0):
        """Ink pass for every segment first, then the fill pass, so outlines merge cleanly."""
        if outline:
            for a, b in zip(pts, pts[1:]):
                d = self._seg_dist(*a, *b)
                self._paint(d <= width / 2 + outline, self.ink)
        for a, b in zip(pts, pts[1:]):
            d = self._seg_dist(*a, *b)
            self._paint(d <= width / 2, rgb)

    def poly(self, pts, rgb, outline=4):
        """Convex polygon, any winding."""
        area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
        if area < 0:
            pts = list(reversed(pts))

        def inside(grow):
            m = np.ones(self.xx.shape, dtype=bool)
            for i in range(len(pts)):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % len(pts)]
                ln = math.hypot(x1 - x0, y1 - y0) or 1e-9
                dist = ((x1 - x0) * (self.yy - y0) - (y1 - y0) * (self.xx - x0)) / ln
                m &= dist >= -grow
            return m

        if outline:
            self._paint(inside(outline), self.ink)
        self._paint(inside(0), rgb)

    def to_uint8(self):
        return (np.clip(self.px, 0, 1) * 255 + 0.5).astype(np.uint8)


SPR_W, SPR_H = 256, 384
HEAD = (128, 262, 54)  # cx, cy, r
EYES = ((110, 266), (146, 266))
POSES = {
    "idle": dict(
        armL=[(92, 200), (66, 165), (70, 128)], armR=[(164, 200), (190, 165), (186, 128)],
        legL=[(112, 130), (108, 70), (104, 24)], legR=[(144, 130), (148, 70), (152, 24)],
        mouth="flat", eye=6),
    "run": dict(
        armL=[(92, 200), (60, 215), (48, 180)], armR=[(164, 200), (196, 170), (214, 196)],
        legL=[(112, 130), (86, 84), (52, 60)], legR=[(144, 130), (168, 96), (188, 26)],
        mouth="o_small", eye=6),
    "shocked": dict(
        armL=[(92, 200), (56, 236), (50, 292)], armR=[(164, 200), (200, 236), (206, 292)],
        legL=[(112, 130), (104, 70), (98, 24)], legR=[(144, 130), (152, 70), (158, 24)],
        mouth="o", eye=8),
    "smug": dict(
        armL=[(92, 200), (58, 176), (98, 150)], armR=[(164, 200), (192, 165), (188, 128)],
        legL=[(112, 130), (108, 70), (104, 24)], legR=[(144, 130), (148, 70), (152, 24)],
        mouth="smirk", eye=6),
}


def _mouth(c: Canvas, kind: str):
    cx, cy = 128, 232
    if kind == "flat":
        c.line(cx - 14, cy, cx + 14, cy, 5, c.ink)
    elif kind == "smirk":
        pts = [(cx - 14, cy - 2), (cx, cy - 4), (cx + 12, cy + 2), (cx + 18, cy + 8)]
        c.polyline(pts, 5, c.ink)
    elif kind == "o":
        c.disc(cx, cy, 11, c.ink, outline=0)
        c.disc(cx, cy, 6, (1, 1, 1), outline=0)
    elif kind == "o_small":
        c.disc(cx, cy, 8, c.ink, outline=0)


def draw_character(char: dict, pose: str, palette: dict, ink: str = "#111111") -> "Canvas":
    """Stick-figure doodle sprite (2:3) with the character's fixed accessories."""
    c = Canvas(SPR_W, SPR_H, ink)
    spec = POSES[pose]
    accent = hex_srgb(char["accent"])
    gold = hex_srgb(palette["accent_2"])
    cyan = hex_srgb(palette["accent_4"])
    paper = (1.0, 1.0, 1.0)
    # limbs: marker lines, hands/feet as small strokes
    for key in ("legL", "legR"):
        p = spec[key]
        c.polyline(p, 9, c.ink)
        c.line(p[-1][0], p[-1][1], p[-1][0] + 17, p[-1][1], 9, c.ink)
    # torso (clothing)
    torso = [(86, 212), (170, 212), (158, 130), (98, 130)]
    c.poly(torso, accent if char["id"] == "A" else paper, outline=5)
    if char["id"] == "B":  # ice-white poncho with a teal trim stripe
        c.poly([(97, 130), (159, 130), (161, 150), (95, 150)], accent, outline=0)
    else:  # fluttering gold scarf
        c.polyline([(112, 208), (146, 200), (184, 210), (214, 196)], 9, gold, outline=3)
    for key in ("armL", "armR"):
        p = spec[key]
        c.polyline(p, 8, c.ink)
        c.disc(p[-1][0], p[-1][1], 8, c.ink, outline=0)
    # head
    c.disc(HEAD[0], HEAD[1], HEAD[2], paper, outline=5)
    if char["id"] == "A":  # round pilot cap + gold band
        c.poly([(84, 312), (172, 312), (158, 352), (98, 352)], accent, outline=4)
        c.line(86, 316, 170, 316, 8, gold)
        for ex, ey in EYES:  # thin cyan ring around each eye
            c.disc(ex, ey, 15, cyan, outline=0)
            c.disc(ex, ey, 11, paper, outline=0)
    else:  # tall teal knit hat with bobble, freckles
        c.poly([(92, 314), (164, 314), (152, 362), (104, 362)], accent, outline=4)
        c.disc(128, 368, 9, accent, outline=3)
        for dx in (-1, 1):
            for ox, oy in ((0, 0), (8, 6), (16, 0)):
                c.disc(128 + dx * (30 + ox), 250 + oy, 3, accent, outline=0)
    r = spec["eye"]
    for ex, ey in EYES:
        c.disc(ex, ey, r, c.ink, outline=0)
    _mouth(c, spec["mouth"])
    return c


GAG_SIZE = 128


def draw_gag(kind: str, palette: dict, ink: str = "#111111") -> "Canvas":
    c = Canvas(GAG_SIZE, GAG_SIZE, ink)
    gold = hex_srgb(palette["accent_2"])
    cyan = hex_srgb(palette["accent_4"])
    if kind == "exclaim":
        c.line(64, 108, 64, 54, 18, gold, outline=4)
        c.disc(64, 30, 10, gold, outline=4)
    elif kind == "question":
        pts = [(64 + 22 * math.cos(math.radians(a)), 86 + 22 * math.sin(math.radians(a))) for a in range(170, -70, -15)]
        pts += [(64, 62), (64, 52)]
        c.polyline(pts, 14, gold, outline=4)
        c.disc(64, 26, 9, gold, outline=4)
    elif kind == "sweat":
        c.poly([(64, 112), (44, 68), (84, 68)], cyan, outline=4)
        c.disc(64, 56, 22, cyan, outline=4)
    elif kind == "sparkle":
        v = [(64, 118), (77, 64), (64, 10), (51, 64)]
        h = [(10, 64), (64, 51), (118, 64), (64, 77)]
        c.poly(v, gold, 4)
        c.poly(h, gold, 4)
        c.poly(v, gold, 0)
        c.poly(h, gold, 0)
    elif kind == "lines":
        for y, x1 in ((88, 104), (64, 118), (40, 104)):
            c.line(14, y, x1, y, 8, c.ink)
    elif kind == "impact":
        for a in range(0, 360, 45):
            ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
            c.line(64 + 26 * ca, 64 + 26 * sa, 64 + 54 * ca, 64 + 54 * sa, 8, c.ink)
    elif kind == "music":
        c.disc(44, 34, 14, gold, outline=4)
        c.line(56, 36, 56, 100, 7, c.ink)
        c.line(56, 100, 88, 84, 7, c.ink)
    else:
        raise ValueError(f"unknown gag {kind!r}")
    return c


# =========================================================== Blender utilities
def _need_bpy():
    if bpy is None:
        raise RuntimeError("This step must run inside Blender: blender -b -P blender/build_scene.py -- ...")


def _fcurves(idblock):
    """F-curves for both the legacy (<=4.3) and layered (4.4+) action APIs."""
    ad = getattr(idblock, "animation_data", None)
    act = ad.action if ad else None
    if not act:
        return []
    try:
        legacy = getattr(act, "fcurves", None)
        if legacy is not None:
            return list(legacy)
    except Exception:
        pass
    out = []
    for layer in getattr(act, "layers", []):
        for strip in layer.strips:
            for cb in getattr(strip, "channelbags", []):
                out.extend(cb.fcurves)
    return out


_PREF_OK = [True]


def _use_interp(owner, path, frame, interp):
    """Make the NEXT keyframe use `interp`. Returns False when the preference is unavailable."""
    if not _PREF_OK[0]:
        return False
    try:
        bpy.context.preferences.edit.keyframe_new_interpolation_type = interp
        return True
    except Exception:
        _PREF_OK[0] = False
        print("[warn] keyframe interpolation preference unavailable; fixing interpolation per key instead")
        return False


def _fix_interp(owner, path, frame, interp):
    """Fallback: set the interpolation of the key just inserted at `frame` on `path`."""
    for fc in _fcurves(owner):
        if fc.data_path != path:
            continue
        for kp in fc.keyframe_points:
            if int(round(kp.co[0])) == int(frame):
                kp.interpolation = interp


def key(owner, path, frame, value, index=-1, interp="LINEAR"):
    """Set a property and insert a keyframe with a given interpolation."""
    pref = _use_interp(owner, path, frame, interp)
    if index >= 0:
        vec = list(getattr(owner, path))
        vec[index] = value
        setattr(owner, path, vec)
    else:
        setattr(owner, path, value)
    owner.keyframe_insert(path, index=index, frame=frame)
    if not pref:
        _fix_interp(owner, path, frame, interp)


def key_vec(owner, path, frame, vec, interp="LINEAR"):
    pref = _use_interp(owner, path, frame, interp)
    setattr(owner, path, tuple(vec))
    owner.keyframe_insert(path, frame=frame)
    if not pref:
        _fix_interp(owner, path, frame, interp)


def set_easing(owner, frames, interpolation="EXPO", easing="EASE_OUT", data_path="location"):
    """Ease the keys at `frames` on one property (default: location) of `owner`."""
    wanted = set(frames)
    done = 0
    for fc in _fcurves(owner):
        if fc.data_path != data_path:
            continue
        for kp in fc.keyframe_points:
            if int(round(kp.co[0])) in wanted:
                kp.interpolation = interpolation
                kp.easing = easing
                done += 1
    return done


def new_collection(scene, name):
    col = bpy.data.collections.new(name)
    scene.collection.children.link(col)
    return col


def plane_mesh(name, w, h, centered=False):
    """Vertical plane in the XZ plane facing -Y (toward the camera). Origin at the feet by default."""
    z0 = -h / 2 if centered else 0.0
    verts = [(-w / 2, 0, z0), (w / 2, 0, z0), (w / 2, 0, z0 + h), (-w / 2, 0, z0 + h)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], [(0, 1, 2, 3)])
    mesh.update()
    uv = mesh.uv_layers.new(name="UVMap")
    for loop, co in zip(mesh.loops, [(0, 0), (1, 0), (1, 1), (0, 1)]):
        uv.data[loop.index].uv = co
    return mesh


def box_mesh(name, w, d, h):
    """Box with its base centered on the origin (z = 0..h)."""
    x, y = w / 2, d / 2
    verts = [(-x, -y, 0), (x, -y, 0), (x, y, 0), (-x, y, 0), (-x, -y, h), (x, -y, h), (x, y, h), (-x, y, h)]
    faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    return mesh


def _try(fn, *a, **k):
    try:
        return fn(*a, **k)
    except Exception:
        return None


def _setattr_try(obj, name, value):
    try:
        setattr(obj, name, value)
        return True
    except Exception:
        return False


def sprite_material(name, image):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexImage")
    gt = nt.nodes.new("ShaderNodeMath")
    tex.image = image
    tex.extension = "CLIP"
    gt.operation = "GREATER_THAN"
    gt.inputs[1].default_value = 0.5
    bsdf.inputs["Roughness"].default_value = 0.85
    for spec in ("Specular IOR Level", "Specular"):
        if spec in bsdf.inputs:
            bsdf.inputs[spec].default_value = 0.1
            break
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex.outputs["Alpha"], gt.inputs[0])
    nt.links.new(gt.outputs["Value"], bsdf.inputs["Alpha"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    _setattr_try(mat, "surface_render_method", "DITHERED")  # 4.2+
    _setattr_try(mat, "blend_method", "CLIP")  # <= 4.1
    _setattr_try(mat, "shadow_method", "CLIP")
    _setattr_try(mat, "alpha_threshold", 0.5)
    return mat


def flat_material(name, hex_color, emission=False):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    r, g, b = hex_linear(hex_color)
    if emission:
        node = nt.nodes.new("ShaderNodeEmission")
        node.inputs["Color"].default_value = (r, g, b, 1)
        nt.links.new(node.outputs["Emission"], out.inputs["Surface"])
    else:
        node = nt.nodes.new("ShaderNodeBsdfPrincipled")
        node.inputs["Base Color"].default_value = (r, g, b, 1)
        node.inputs["Roughness"].default_value = 0.85
        nt.links.new(node.outputs["BSDF"], out.inputs["Surface"])
    return mat


def load_or_draw(path: Path, name: str, draw):
    """Load a PNG when it exists; otherwise generate the doodle placeholder in memory."""
    if path.exists():
        img = bpy.data.images.load(str(path), check_existing=True)
    else:
        canvas = draw()
        img = bpy.data.images.new(name, canvas.w, canvas.h, alpha=True)
        img.pixels.foreach_set(canvas.px.ravel())
        _try(img.pack)
    img.alpha_mode = "STRAIGHT"
    img.colorspace_settings.name = "sRGB"
    return img


def srgb_to_view(hex_color):
    return hex_linear(hex_color)


# ================================================================ scene builder
def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return bpy.context.scene


def setup_render(scene, style, total_frames):
    w, h = style["resolution"]
    scene.render.resolution_x, scene.render.resolution_y = w, h
    scene.render.resolution_percentage = 100
    scene.render.fps, scene.render.fps_base = style["fps"], 1.0
    scene.frame_start, scene.frame_end = 0, total_frames - 1
    items = [i.identifier for i in scene.render.bl_rna.properties["engine"].enum_items]
    engine = next((e for e in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE") if e in items), items[0])
    scene.render.engine = engine
    ev = scene.eevee
    for name, val in (
        ("use_raytracing", True),  # EEVEE Next
        ("use_soft_shadows", True),  # EEVEE Legacy
        ("use_volumetric_shadows", True),
        ("taa_render_samples", 32),
        ("volumetric_tile_size", "2"),
        ("volumetric_samples", 64),
        ("volumetric_end", 120.0),
    ):
        _setattr_try(ev, name, val)
    vs = scene.view_settings
    _setattr_try(vs, "view_transform", "AgX") or _setattr_try(vs, "view_transform", "Standard")
    for look in ("AgX - High Contrast", "High Contrast"):
        if _setattr_try(vs, "look", look):
            break
    img = scene.render.image_settings
    _setattr_try(img, "media_type", "VIDEO")  # Blender 5.x: pick video first, then the FFMPEG format
    video_ok = _setattr_try(img, "file_format", "FFMPEG")
    if video_ok:
        ff = scene.render.ffmpeg
        for name, val in (
            ("format", "MPEG4"), ("codec", "H264"), ("constant_rate_factor", "HIGH"), ("audio_codec", "NONE"),
        ):
            _setattr_try(ff, name, val)
    else:
        print("[warn] FFMPEG video output not available here; --render will write PNG frames instead")
        _setattr_try(img, "media_type", "IMAGE")
        _setattr_try(img, "file_format", "PNG")
    scene.render.filepath = str(ROOT / "build" / "doodle_")
    return video_ok


def setup_compositor(scene):
    """Render Layers -> Glare (Fog Glow) -> Composite."""
    _setattr_try(scene, "use_nodes", True)  # <= 4.x; deprecated but harmless on 5.x
    tree = getattr(scene, "node_tree", None)
    if tree is None:
        tree = getattr(scene, "compositing_node_group", None)
    if tree is None:
        group = _try(bpy.data.node_groups.new, "Compositor", "CompositorNodeTree")
        if group is not None and _setattr_try(scene, "compositing_node_group", group):
            tree = group
    if tree is None:
        print("[warn] compositor not available in this Blender version; bloom skipped")
        return
    tree.nodes.clear()
    rl = tree.nodes.new("CompositorNodeRLayers")
    glare = tree.nodes.new("CompositorNodeGlare")

    def set_prop(node, attr, values, socket_names=()):
        """Blender <= 4.x keeps these as node properties, 5.x moved them to input sockets."""
        for v in values:
            if _setattr_try(node, attr, v):
                return True
        for sname in socket_names:
            if sname in node.inputs:
                for v in values:
                    try:
                        node.inputs[sname].default_value = v
                        return True
                    except Exception:
                        continue
        return False

    set_prop(glare, "glare_type", ("FOG_GLOW", "Fog Glow"), ("Type", "Glare Type"))
    set_prop(glare, "threshold", (1.0,), ("Threshold",))
    set_prop(glare, "mix", (-0.3,), ("Mix",))
    set_prop(glare, "quality", ("HIGH", "High"), ("Quality",))
    comp = _try(tree.nodes.new, "CompositorNodeComposite")
    if comp is None:  # 5.x compositor node groups end in a Group Output
        comp = tree.nodes.new("NodeGroupOutput")
        _try(tree.interface.new_socket, "Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    src = rl.outputs["Image"]
    if "Image" in glare.inputs:
        tree.links.new(src, glare.inputs["Image"])
        src = glare.outputs["Image"]
    tree.links.new(src, comp.inputs[0])


def setup_world(scene, tl, style):
    world = bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    r, g, b = hex_linear(tl["world"]["background"])
    bg.inputs["Color"].default_value = (r, g, b, 1)
    bg.inputs["Strength"].default_value = 1.0
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    vol = nt.nodes.new("ShaderNodeVolumeScatter")
    vol.inputs["Color"].default_value = (r * 2.5, g * 2.5, b * 2.5, 1)
    vol.inputs["Density"].default_value = tl["world"]["volume_density"]
    vol.inputs["Anisotropy"].default_value = tl["world"]["volume_anisotropy"]
    nt.links.new(vol.outputs["Volume"], out.inputs["Volume"])


def build_zone(scene, cols, style, zone, location):
    """Floor, side walls and back wall for one corridor zone, plus its light pair."""
    y = zone["y"]
    loc = style["locations"][location]
    col = cols["env"]
    parts = (
        ("floor", (16.0, 28.0, 0.4), (0, y - 2.0, -0.4), loc["floor"]),
        ("wall_L", (0.4, 28.0, 8.0), (-8.2, y - 2.0, 0.0), loc["wall"]),
        ("wall_R", (0.4, 28.0, 8.0), (8.2, y - 2.0, 0.0), loc["wall"]),
        ("wall_back", (16.8, 0.4, 8.0), (0, y + 12.2, 0.0), loc["wall"]),
    )
    for name, (w, d, h), pos, color in parts:
        mesh = box_mesh(f"{zone['id']}_{name}", w, d, h)
        obj = bpy.data.objects.new(f"{zone['id']}_{name}", mesh)
        obj.location = pos
        mesh.materials.append(flat_material(f"{zone['id']}_{name}_mat", color))
        col.objects.link(obj)


def build_lights(scene, cols, tl, zone, index):
    y = zone["y"]
    col = cols["light"]
    target = bpy.data.objects.new(f"{zone['id']}_light_target", None)
    target.location = (0, y, 1.2)
    col.objects.link(target)
    warm = tl["world"]["warm_colors"][index % len(tl["world"]["warm_colors"])]
    spot = bpy.data.lights.new(f"{zone['id']}_tungsten", "SPOT")
    spot.color = hex_linear(warm)
    spot.energy = 3500.0
    spot.spot_size = math.radians(60)
    spot.spot_blend = 0.45
    spot.shadow_soft_size = 0.4
    so = bpy.data.objects.new(f"{zone['id']}_tungsten", spot)
    so.location = (3.5, y - 5.0, 6.5)
    col.objects.link(so)
    fill = bpy.data.lights.new(f"{zone['id']}_navy_fill", "AREA")
    fill.color = hex_linear(tl["world"]["fill_color"])
    fill.energy = 900.0
    fill.size = 8.0
    fo = bpy.data.objects.new(f"{zone['id']}_navy_fill", fill)
    fo.location = (-5.0, y - 7.0, 4.5)
    col.objects.link(fo)
    for obj in (so, fo):
        c = obj.constraints.new("TRACK_TO")
        c.target = target
        c.track_axis = "TRACK_NEGATIVE_Z"
        c.up_axis = "UP_Y"


def wobble_frames(start, end, hold=(3, 4)):
    """Frames where a new line-boil pose starts (each held 3-4 frames at 30 fps = ~8 fps)."""
    frames, f, i = [], start, 0
    while f <= end:
        frames.append(f)
        f += hold[i % len(hold)]
        i += 1
    return frames


def build_all(timeline_path: Path, style_path: Path, out_blend: Path | None, render: bool, frame_range=None):
    _need_bpy()
    if np is None:
        raise RuntimeError("numpy is required for placeholder sprites (it ships with Blender)")
    style = json.loads(style_path.read_text(encoding="utf-8"))
    tl = json.loads(timeline_path.read_text(encoding="utf-8"))
    total = tl["meta"]["total_frames"]
    lim = style["limits"]
    ink = style["ink"]
    sprites_dir = ROOT / "assets" / "sprites"
    palette = tl["palette"]

    scene = clear_scene()
    cols = {
        "cam": new_collection(scene, "01_Camera_Rig"),
        "light": new_collection(scene, "02_Lighting"),
        "env": new_collection(scene, "03_Environment"),
        "chars": new_collection(scene, "04_Characters_Props"),
    }
    video_ok = setup_render(scene, style, total)
    setup_world(scene, tl, style)
    try:
        setup_compositor(scene)
    except Exception as exc:  # bloom is polish; never let it stop the scene build
        print(f"[warn] compositor setup failed ({exc}); bloom skipped")

    # ---- camera rig -----------------------------------------------------------
    cam_data = bpy.data.cameras.new("Camera")
    cam_data.sensor_fit = "VERTICAL"
    cam_data.sensor_height = style["sensor_mm"]
    cam_data.clip_end = 200.0
    cam = bpy.data.objects.new("Camera", cam_data)
    tgt = bpy.data.objects.new("Camera_Target", None)
    cols["cam"].objects.link(cam)
    cols["cam"].objects.link(tgt)
    tc = cam.constraints.new("TRACK_TO")
    tc.target, tc.track_axis, tc.up_axis = tgt, "TRACK_NEGATIVE_Z", "UP_Y"
    scene.camera = cam

    # ---- zones ----------------------------------------------------------------
    zones = {z["id"]: z for z in tl["zones"]}
    for i, z in enumerate(tl["zones"]):
        build_zone(scene, cols, style, z, z["location"])
        build_lights(scene, cols, tl, z, i)

    # ---- characters: one pivot (Locked Track to camera, Z only) + one plane per pose
    chars = {c["id"]: c for c in tl["characters"]}
    sw, sh = style["sprite_size_m"]
    pivots, planes = {}, {}
    for cid, ch in chars.items():
        pv = bpy.data.objects.new(f"PIV_{cid}", None)
        pv.empty_display_type = "PLAIN_AXES"
        cols["chars"].objects.link(pv)
        lt = pv.constraints.new("LOCKED_TRACK")  # yaw only: cutouts face the lens, never tilt back
        lt.target, lt.track_axis, lt.lock_axis = cam, "TRACK_NEGATIVE_Y", "LOCK_Z"
        pivots[cid] = pv
        for pose in ch["poses"]:
            img = load_or_draw(
                sprites_dir / f"{cid}_{pose}.png", f"{cid}_{pose}",
                lambda ch=ch, pose=pose: draw_character(ch, pose, palette, ink),
            )
            mesh = plane_mesh(f"{cid}_{pose}", sw, sh)
            mesh.materials.append(sprite_material(f"{cid}_{pose}_mat", img))
            obj = bpy.data.objects.new(f"{cid}_{pose}", mesh)
            obj.parent = pv
            cols["chars"].objects.link(obj)
            planes[(cid, pose)] = obj

    # ---- animation ------------------------------------------------------------
    rng = random.Random(1337)
    snap = lim["snap_frames"]
    wob = lim["wobble_hold_frames"]
    active_ranges = {cid: [] for cid in chars}  # (start, end, motion) per shot where char appears
    pose_events = {cid: [] for cid in chars}  # (frame, pose)
    snap_frames = []
    prev_to = None

    for shot in tl["shots"]:
        f0, f1 = shot["start"], shot["end"]
        cm = shot["camera"]
        from_p, to_p = cm["from"], cm["to"]
        # camera: hold previous end pose, 8-frame exponential snap, then linear drift
        start_pose = prev_to or from_p
        key(cam_data, "lens", f0, cm["lens"], interp="CONSTANT")
        key_vec(cam, "location", f0, start_pose["pos"])
        key_vec(tgt, "location", f0, start_pose["target"])
        key_vec(cam, "location", f0 + snap, from_p["pos"])
        key_vec(tgt, "location", f0 + snap, from_p["target"])
        key_vec(cam, "location", f1, to_p["pos"])
        key_vec(tgt, "location", f1, to_p["target"])
        snap_frames.append(f0)
        prev_to = to_p

        for sc in shot["characters"]:
            cid = sc["id"]
            pv = pivots[cid]
            first = sc["path"][0]
            if first["frame"] > f0:
                key_vec(pv, "location", f0, first["pos"], interp="CONSTANT")
            for i, k in enumerate(sc["path"]):
                last = i == len(sc["path"]) - 1
                key_vec(pv, "location", k["frame"], k["pos"], interp="CONSTANT" if last else "LINEAR")
            active_ranges[cid].append((f0, f1, sc.get("motion")))
            for pk in sc["poses"]:
                pose_events[cid].append((pk["frame"], pk["pose"]))
            if sc["poses"][0]["frame"] > f0:
                pose_events[cid].append((f0, sc["poses"][0]["pose"]))

        # props
        for pi, prop in enumerate(shot.get("props", [])):
            build_prop(cols, shot, prop, pi, rng, wob, f0, f1)

        # gag
        gag = shot.get("gag")
        if gag:
            build_gag(cols, pivots, shot, gag, palette, ink, sprites_dir, style)

    set_easing(cam, snap_frames)
    set_easing(tgt, snap_frames)

    # pose visibility + line-boil wobble + squash and stretch
    for cid, ch in chars.items():
        events = sorted(set(pose_events[cid]))
        # keep only the last event per frame
        by_frame = {}
        for f, p in events:
            by_frame[f] = p
        timeline_events = sorted(by_frame.items())
        for pose in ch["poses"]:
            obj = planes[(cid, pose)]
            for owner_prop in ("hide_render", "hide_viewport"):
                key(obj, owner_prop, 0, True, interp="CONSTANT")
            for f, p in timeline_events:
                hidden = p != pose
                for owner_prop in ("hide_render", "hide_viewport"):
                    key(obj, owner_prop, f, hidden, interp="CONSTANT")
        for (s, e, motion) in active_ranges[cid]:
            for f in wobble_frames(s, e, wob):
                for pose in ch["poses"]:
                    obj = planes[(cid, pose)]
                    jitter = rng.uniform(-0.006, 0.006)
                    rot = rng.uniform(-0.011, 0.011)
                    if motion == "run":
                        b = math.sin(2 * math.pi * (f - s) / 10.0)
                        sc3 = (1 - 0.03 * b + jitter, 1.0, 1 + 0.035 * b + jitter)
                    else:
                        b = math.sin(2 * math.pi * (f - s) / 36.0)
                        sc3 = (1 - 0.008 * b + jitter, 1.0, 1 + 0.012 * b + jitter)
                    key_vec(obj, "scale", f, sc3, interp="CONSTANT")
                    key(obj, "rotation_euler", f, rot, index=2, interp="CONSTANT")

    if frame_range:
        scene.frame_start, scene.frame_end = frame_range
    scene.frame_set(scene.frame_start)
    if out_blend:
        out_blend.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))
        print(f"[OK] saved {out_blend}")
    if render:
        scene.render.filepath = str(ROOT / "build" / ("doodle.mp4" if video_ok else "frames/f_"))
        bpy.ops.render.render(animation=True)
        print(f"[OK] rendered {scene.render.filepath}")


def build_prop(cols, shot, prop, index, rng, wob, f0, f1):
    """Flat-filled prop with an inverted-hull ink outline; lever and door animate."""
    kind, (sx, sy, sz) = prop["type"], prop["size"]
    name = f"{shot['id']}_{kind}_{index}"
    fill = flat_material(f"{name}_fill", prop["color"])
    ink_mat = flat_material(f"{name}_ink", "#111111", emission=True)
    _setattr_try(ink_mat, "use_backface_culling", True)

    def make(obj_name, w, d, h, pos):
        mesh = box_mesh(obj_name, w, d, h)
        mesh.materials.append(fill)
        mesh.materials.append(ink_mat)
        obj = bpy.data.objects.new(obj_name, mesh)
        obj.location = pos
        mod = obj.modifiers.new("ink_outline", "SOLIDIFY")
        mod.thickness = 0.05
        mod.offset = 1.0
        mod.use_flip_normals = True
        mod.material_offset = 1
        cols["chars"].objects.link(obj)
        return obj

    px, py, pz = prop["pos"]
    objs = []
    if kind == "door":
        half = sx / 2
        left = make(f"{name}_L", half, sy, sz, (px - half / 2, py, pz))
        right = make(f"{name}_R", half, sy, sz, (px + half / 2, py, pz))
        objs = [left, right]
        t = prop["open_at"]
        for obj, direction in ((left, -1), (right, 1)):
            x0 = obj.location[0]
            key(obj, "location", f0, x0, index=0, interp="CONSTANT")
            key(obj, "location", t, x0, index=0, interp="EXPO")
            key(obj, "location", t + 12, x0 + direction * half, index=0, interp="LINEAR")
            set_easing(obj, [t])
    else:
        obj = make(name, sx, sy, sz, (px, py, pz))
        objs = [obj]
        if kind == "lever":
            t = prop["pull_at"]
            key(obj, "rotation_euler", f0, 0.0, index=1, interp="CONSTANT")
            key(obj, "rotation_euler", t, 0.0, index=1, interp="LINEAR")
            key(obj, "rotation_euler", t + 8, 1.05, index=1, interp="LINEAR")
    for obj in objs:  # gentle line-boil on the outline
        for f in wobble_frames(f0, f1, wob):
            key(obj, "rotation_euler", f, rng.uniform(-0.007, 0.007), index=2, interp="CONSTANT")


def build_gag(cols, pivots, shot, gag, palette, ink, sprites_dir, style):
    """Doodle symbol on its own plane, child of the character, popping in with overshoot."""
    kind = gag["type"]
    size = style["gag_size_m"]
    img = load_or_draw(
        sprites_dir / f"gag_{kind}.png", f"gag_{kind}", lambda: draw_gag(kind, palette, ink)
    )
    mesh = plane_mesh(f"{shot['id']}_gag", size, size, centered=True)
    mesh.materials.append(sprite_material(f"{shot['id']}_gag_mat", img))
    obj = bpy.data.objects.new(f"{shot['id']}_gag_{kind}", mesh)
    obj.parent = pivots[gag["character"]]
    ox, oh, od = gag["offset"]
    obj.location = (ox, -od, oh)
    cols["chars"].objects.link(obj)
    f = gag["frame"]
    dur = gag.get("duration", 40)
    key_vec(obj, "scale", 0, (0, 0, 0), interp="CONSTANT")
    key_vec(obj, "scale", f - 1, (0, 0, 0), interp="LINEAR")
    key_vec(obj, "scale", f + 2, (1.25, 1.25, 1.25), interp="LINEAR")
    key_vec(obj, "scale", f + 5, (1, 1, 1), interp="CONSTANT")
    key_vec(obj, "scale", f + dur, (0, 0, 0), interp="CONSTANT")


def parse_args(argv):
    import argparse

    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    ap = argparse.ArgumentParser(description="Build the doodle-Blender scene from a timeline JSON.")
    ap.add_argument("--timeline", type=Path, default=ROOT / "timeline" / "timeline.example.json")
    ap.add_argument("--style", type=Path, default=ROOT / "config" / "style.json")
    ap.add_argument("--out", type=Path, default=ROOT / "build" / "scene.blend")
    ap.add_argument("--render", action="store_true", help="also render build/doodle.mp4")
    ap.add_argument("--frames", type=int, nargs=2, metavar=("START", "END"), help="limit the render range")
    return ap.parse_args(argv)


def main():
    args = parse_args(sys.argv)
    build_all(args.timeline, args.style, args.out, args.render, tuple(args.frames) if args.frames else None)


if __name__ == "__main__":
    main()
