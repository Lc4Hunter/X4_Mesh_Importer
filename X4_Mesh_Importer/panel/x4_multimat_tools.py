import json
import os
import shutil
import struct
import tempfile
import xml.etree.ElementTree as ET
import zlib

import bmesh
import bpy
import bpy.utils.previews
import numpy as np
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    FloatVectorProperty,
    IntProperty,
    StringProperty,
)

from .. import x4_mod_paths

UI_CATEGORY = x4_mod_paths.MESH_UI_CATEGORY
MULTIMAT_MATERIAL_NAME = "p2multimat.p2_multimat_01"

BUILTIN_MULTIMATS = [
    (1,  "1-empty",                      "01 - Empty (Smooth Base)",        "METAL",   False, 0.50, 0.00, (200, 200, 200)),
    (2,  "2-perforated metal 01",        "02 - Perforated Metal 01",        "METAL",   False, 0.50, 1.00, (200, 200, 200)),
    (3,  "3-leather",                    "03 - Leather",                    "ORGANIC", False, 0.30, 0.00, (64,  60,  55)),
    (4,  "4-rough plastic",              "04 - Rough Plastic",              "PLASTIC", False, 0.50, 0.00, (64,  64,  64)),
    (5,  "5-dark rubber",                "05 - Dark Rubber",                "PLASTIC", False, 0.40, 0.00, (40,  40,  40)),
    (6,  "6-scratched metal",            "06 - Scratched Metal",            "METAL",   False, 0.70, 1.00, (200, 200, 200)),
    (7,  "7-cardboard",                  "07 - Cardboard",                  "ORGANIC", False, 0.15, 0.00, (126, 116, 103)),
    (8,  "8-fabric_01",                  "08 - Fabric 01",                  "ORGANIC", False, 0.10, 0.00, (48,  58,  64)),
    (9,  "9-plain metal",                "09 - Plain Metal",                "METAL",   False, 0.70, 1.00, (200, 200, 200)),
    (10, "10-painted wood",              "10 - Painted Wood",               "ORGANIC", False, 0.70, 0.00, (115, 97,  77)),
    (11, "11-parquet wood",              "11 - Parquet Wood",               "ORGANIC", False, 0.85, 0.25, (243, 214, 182)),
    (12, "12-linoleum bumps",            "12 - Linoleum Bumps",             "PLASTIC", False, 0.85, 0.00, (133, 152, 161)),
    (13, "13-weaved metal wire",         "13 - Weaved Metal Wire",          "METAL",   False, 0.85, 1.00, (222, 236, 254)),
    (14, "14-brushed metal",             "14 - Brushed Metal",              "METAL",   False, 0.75, 1.00, (239, 244, 254)),
    (15, "15-plastic pipe",              "15 - Plastic Pipe",               "PLASTIC", False, 0.85, 0.00, (236, 207, 36)),
    (16, "16-ceramic tiles",             "16 - Ceramic Tiles",              "ORGANIC", False, 0.90, 0.00, (200, 200, 200)),
    (17, "17-rough metal",               "17 - Rough Metal",                "METAL",   False, 0.80, 1.00, (80,  80,  80)),
    (18, "18-cables",                    "18 - Cables",                     "METAL",   False, 0.85, 1.00, (254, 237, 223)),
    (19, "19-metal plates 01",           "19 - Metal Plates 01",            "METAL",   False, 0.85, 1.00, (224, 236, 254)),
    (20, "20-fabric wrapped",            "20 - Fabric Wrapped Padding",     "ORGANIC", False, 0.85, 0.00, (200, 200, 200)),
    (21, "21-triangular plates",         "21 - Triangular Plates",          "METAL",   False, 0.80, 1.00, (224, 236, 254)),
    (22, "22-triangular foil",           "22 - Triangular Thermal Foil",    "METAL",   False, 1.00, 1.00, (254, 212, 162)),
    (23, "23-trims_01",                  "23 - Trims 01",                   "METAL",   False, 0.85, 1.00, (200, 200, 200)),
    (24, "24-perforated metal 02",       "24 - Perforated Metal 02",        "METAL",   False, 0.85, 1.00, (200, 200, 200)),
    (25, "25-granite floor 01",          "25 - Granite Floor 01",           "ORGANIC", False, 1.00, 0.00, (77,  82,  91)),
    (26, "26-perforated metal 03",       "26 - Perforated Metal 03",        "METAL",   False, 0.95, 1.00, (169, 180, 200)),
    (27, "27-metal plates 02",           "27 - Metal Plates 02",            "METAL",   False, 0.95, 1.00, (200, 200, 200)),
    (28, "28-metal plates 03",           "28 - Metal Plates 03 (Greeble)",  "METAL",   False, 0.50, 1.00, (200, 194, 191)),
    (29, "29-plastic foil 01",           "29 - Plastic Foil 01",            "PLASTIC", False, 0.80, 0.00, (73,  73,  73)),
    (30, "30-rubble 01",                 "30 - Rubble / Rock 01",           "ORGANIC", False, 0.70, 0.00, (102, 89,  80)),
    (31, "31-hightech floor 01",         "31 - Hightech Hex Floor 01",      "METAL",   False, 0.75, 1.00, (200, 200, 200)),
    (32, "32-container 01",              "32 - Container Ribbed 01",        "METAL",   False, 0.75, 1.00, (200, 200, 200)),
    (33, "33-metal plates 04",           "33 - Metal Plates 04 (Isobar)",   "METAL",   False, 0.85, 1.00, (200, 200, 200)),
    (34, "34-perforated metal 01 alpha", "34 - Perforated Metal 01 [Alpha]","ALPHA",   True,  0.50, 1.00, (200, 200, 200)),
    (35, "35-perforated metal 02 alpha", "35 - Perforated Metal 02 [Alpha]","ALPHA",   True,  0.85, 1.00, (200, 200, 200)),
    (36, "36-perforated metal 03 alpha", "36 - Perforated Metal 03 [Alpha]","ALPHA",   True,  0.85, 1.00, (200, 200, 200)),
    (37, "37-perforated metal 04 alpha", "37 - Perforated Metal 04 [Alpha]","ALPHA",   True,  0.85, 1.00, (200, 200, 200)),
    (38, "38-corrugated panel",          "38 - Corrugated Panel",           "PLASTIC", False, 0.85, 0.00, (80,  80,  80)),
    (39, "39-cargo net alpha",           "39 - Cargo Net Straps [Alpha]",   "ALPHA",   True,  0.55, 0.00, (153, 98,  43)),
]

BUILTIN_VARIANTS = {
    1: [
        ("VAR_CHROME",      "Chrome / Piston Rod",       0.78, 1.00, (204, 204, 204)),
        ("VAR_DARK_STEEL",  "Dark Anodized Metal",       0.65, 1.00, (70,  74,  80)),
        ("VAR_GOLD_METAL",  "Gold / Brass Accent",       0.88, 1.00, (245, 198, 110)),
        ("VAR_MATTE_PLAST", "Matte Trim Plastic",        0.35, 0.00, (55,  55,  58)),
    ],
    6: [
        ("VAR_DARK_SCRATCH","Dark Scratched Hull Metal", 0.70, 1.00, (102, 102, 102)),
    ],
    14: [
        ("VAR_DARK_BRUSH",  "Dark Gunmetal Brushed",     0.75, 1.00, (95,  100, 108)),
    ],
    22: [
        ("VAR_SILVER_FOIL", "Silver Thermal Foil",       1.00, 1.00, (230, 235, 242)),
    ],
    35: [
        ("VAR_DARK_GRATE",  "Dark Cockpit Grate [Alpha]",0.78, 1.00, (35,  35,  35)),
    ],
    38: [
        ("VAR_RUBBER_DARK", "Dark Ribbed Rubber Mat",    0.85, 0.00, (45,  45,  45)),
        ("VAR_CORR_METAL",  "Corrugated Metal Bright",   0.70, 1.00, (204, 204, 204)),
        ("VAR_CORR_DARKM",  "Corrugated Metal Dark",     0.85, 1.00, (76,  76,  76)),
    ],
}

GENERIC_FINISH_VARIANTS = [
    ("FIN_POLISHED_METAL", "Finish: Polished Metal (S=0.90, M=1.0)", 0.90, 1.00, None),
    ("FIN_BRUSHED_METAL",  "Finish: Brushed Metal (S=0.70, M=1.0)",  0.70, 1.00, None),
    ("FIN_WORN_METAL",     "Finish: Rough Metal (S=0.45, M=1.0)",    0.45, 1.00, None),
    ("FIN_GLOSS_PLASTIC",  "Finish: Glossy Plastic (S=0.85, M=0.0)", 0.85, 0.00, None),
    ("FIN_MATTE_RUBBER",   "Finish: Matte Rubber (S=0.35, M=0.0)",   0.35, 0.00, None),
]

_PREVIEW_COLLECTIONS = {}
_MULTIMAT_DB = {}
_USER_PRESETS_CACHE = None
_ENUM_ITEMS_CACHE = []
_SUBPRESET_ITEMS_CACHE = []
_UPDATING_PROPS = False

_MAPS_128_CACHE = None
_LIGHT_STUDIO_128 = None
_DYN_PREVIEW_STATE = {"sig": None, "key": None, "counter": 0}
_LAST_CACHE_ATTEMPT_ROOT = None


def _addon_root_dir():
    return os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def _multimat_config_cache_dir():
    from .. import x4_mod_paths
    return os.path.join(x4_mod_paths._get_config_dir(), "x4_multimat_cache")


def _preview_icons_dir():
    return _multimat_config_cache_dir()


def _maps_128_npz_filepath():
    return os.path.join(_multimat_config_cache_dir(), "multimat_maps_128.npz")


def _user_presets_filepath():
    return os.path.join(_multimat_config_cache_dir(), "multimat_user_presets.json")


def _egosoft_xml_presets_filepath():
    return os.path.join(os.path.expanduser("~"), "Documents", "Blender", "material_presets.xml")


def _write_rgba_png(path, rgba_u8):
    h, w, _ = rgba_u8.shape

    def _chunk(tag, d):
        return struct.pack(">I", len(d)) + tag + d + struct.pack(">I", zlib.crc32(tag + d) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + rgba_u8[y].tobytes() for y in range(h))
    with open(path, "wb") as f:
        f.write(
            b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + _chunk(b"IDAT", zlib.compress(raw, 6))
            + _chunk(b"IEND", b"")
        )


def _is_preview_cache_complete():
    cdir = _preview_icons_dir()
    if not os.path.exists(_maps_128_npz_filepath()):
        return False
    return os.path.exists(os.path.join(cdir, "mm_01.png")) and os.path.exists(os.path.join(cdir, "mm_39.png"))


def _reload_static_previews_into_pcoll():
    pcoll = _PREVIEW_COLLECTIONS.get("main")
    if pcoll is None:
        return
    for k in list(pcoll.keys()):
        if k.startswith("mm_") and not k.startswith("mm_dyn_"):
            del pcoll[k]
    prev_dir = _preview_icons_dir()
    if os.path.isdir(prev_dir):
        for idx in range(1, 65):
            key = f"mm_{idx:02d}"
            fp = os.path.join(prev_dir, f"{key}.png")
            if os.path.exists(fp):
                try:
                    pcoll.load(key, fp, 'IMAGE')
                except Exception:
                    pass


def ensure_multimat_preview_cache(root_path="", force=False):
    global _MAPS_128_CACHE, _LAST_CACHE_ATTEMPT_ROOT

    if not force and _is_preview_cache_complete():
        return True

    if not hasattr(bpy.data, "images"):
        return False

    from .. import x4_mod_paths
    from ..shaders import p2_multimat

    eff_root = root_path or ""
    if not eff_root:
        scene = getattr(bpy.context, "scene", None)
        if scene is not None:
            eff_root = getattr(scene, "x4_current_root_path", "")
    if not x4_mod_paths._has_unpacked_base_libraries(eff_root):
        fb = x4_mod_paths._find_fallback_unpacked_x4_root(current_root_path=eff_root)
        if fb:
            eff_root = fb

    if not force and _LAST_CACHE_ATTEMPT_ROOT == eff_root and not eff_root:
        return False
    _LAST_CACHE_ATTEMPT_ROOT = eff_root

    d_dds, d_gz = p2_multimat.resolve_multimat_dds_file(r"assets\textures\multimat\p2_multimat_01_diff", root_path=eff_root)
    n_dds, n_gz = p2_multimat.resolve_multimat_dds_file(r"assets\textures\multimat\p2_multimat_01_normal", root_path=eff_root)
    if (d_dds is None and d_gz is None) or (n_dds is None and n_gz is None):
        return False

    tmp_dir = tempfile.mkdtemp(prefix="x4_mm_prevgen_")
    try:
        nd = p2_multimat.slice_dds_array_to_dir(d_dds, d_gz, tmp_dir, "d", max_slices=39, skip_trailing_empty=False)
        nn = p2_multimat.slice_dds_array_to_dir(n_dds, n_gz, tmp_dir, "n", max_slices=39, skip_trailing_empty=False)
        count = min(nd, nn, 39)
        if count < 1:
            return False

        diffs_128 = np.zeros((count, 128, 128, 4), dtype=np.uint8)
        norms_128 = np.zeros((count, 128, 128, 3), dtype=np.uint8)

        for idx in range(count):
            tnum = 1001 + idx
            im_d = bpy.data.images.load(os.path.join(tmp_dir, f"d.{tnum}.dds"), check_existing=False)
            im_d.colorspace_settings.name = 'Non-Color'
            arr_d = np.array(im_d.pixels[:], dtype=np.float32).reshape((512, 512, 4))[::-1]
            bpy.data.images.remove(im_d)
            d128 = arr_d.reshape((128, 4, 128, 4, 4)).mean(axis=(1, 3))
            diffs_128[idx] = np.clip(np.rint(d128 * 255.0), 0, 255).astype(np.uint8)

            im_n = bpy.data.images.load(os.path.join(tmp_dir, f"n.{tnum}.dds"), check_existing=False)
            im_n.colorspace_settings.name = 'Non-Color'
            arr_n = np.array(im_n.pixels[:], dtype=np.float32).reshape((512, 512, 4))[::-1]
            bpy.data.images.remove(im_n)
            n128_rg = arr_n[..., :2].reshape((128, 4, 128, 4, 2)).mean(axis=(1, 3))
            nx = n128_rg[..., 0] * 2.0 - 1.0
            ny = n128_rg[..., 1] * 2.0 - 1.0
            nz = np.sqrt(np.maximum(0.0, 1.0 - nx * nx - ny * ny)) * 0.5 + 0.5
            n128 = np.concatenate([n128_rg, nz[..., None]], axis=-1)
            norms_128[idx] = np.clip(np.rint(n128 * 255.0), 0, 255).astype(np.uint8)

        cdir = _preview_icons_dir()
        os.makedirs(cdir, exist_ok=True)
        np.savez_compressed(_maps_128_npz_filepath(), diff=diffs_128, norm=norms_128)
        _MAPS_128_CACHE = (diffs_128.astype(np.float32) / 255.0, norms_128.astype(np.float32) / 255.0)

        db = get_multimat_db()
        for mm_i in range(1, count + 1):
            entry = db.get(mm_i)
            sm = entry["smoothness"] if entry else 0.5
            mt = entry["metalness"] if entry else 0.0
            rgb = entry["color_255"] if entry else (200, 200, 200)
            col_srgb = (rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
            buf_bottom_up, _ = _render_tinted_preview_buffers(mm_i, sm, mt, col_srgb)
            if buf_bottom_up is not None:
                top_down = np.clip(np.rint(buf_bottom_up.reshape((128, 128, 4))[::-1] * 255.0), 0, 255).astype(np.uint8)
                _write_rgba_png(os.path.join(cdir, f"mm_{mm_i:02d}.png"), top_down)

        _reload_static_previews_into_pcoll()
        print(f"INFO: Generated {count} Multimat preview icons in '{cdir}'")
        return True
    except Exception as e:
        print(f"WARNING: Failed to generate Multimat preview cache: {e}")
        return False
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def srgb_to_linear(c):
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb(v):
    if v <= 0.0:
        return 0.0
    if v >= 1.0:
        return 1.0
    if v <= 0.0031308:
        return v * 12.92
    return 1.055 * (v ** (1.0 / 2.4)) - 0.055


def _get_maps_128():
    global _MAPS_128_CACHE
    if _MAPS_128_CACHE is not None and _MAPS_128_CACHE[0] is not None:
        return _MAPS_128_CACHE
    fp = _maps_128_npz_filepath()
    if not os.path.exists(fp):
        ensure_multimat_preview_cache()
    if os.path.exists(fp):
        try:
            with np.load(fp) as data:
                _MAPS_128_CACHE = (
                    data["diff"].astype(np.float32) / 255.0,
                    data["norm"].astype(np.float32) / 255.0,
                )
            return _MAPS_128_CACHE
        except Exception as e:
            print(f"WARNING: Could not load multimat_maps_128.npz: {e}")
    return (None, None)


def _get_studio_128():
    global _LIGHT_STUDIO_128
    if _LIGHT_STUDIO_128 is not None:
        return _LIGHT_STUDIO_128

    sz = 128
    yy, xx = np.mgrid[0:sz, 0:sz].astype(np.float32)
    u = (xx / (sz - 1.0)) * 2.0 - 1.0
    v = 1.0 - (yy / (sz - 1.0)) * 2.0

    l1 = np.array([-0.48, 0.52, 0.707], dtype=np.float32)
    l1 /= np.linalg.norm(l1)
    l2 = np.array([0.60, -0.35, 0.718], dtype=np.float32)
    l2 /= np.linalg.norm(l2)
    v_vec = np.array([0.0, 0.0, 1.0], dtype=np.float32)
    h1 = l1 + v_vec
    h1 /= np.linalg.norm(h1)
    h2 = l2 + v_vec
    h2 /= np.linalg.norm(h2)

    chk_mask = (((xx.astype(np.int32) // 8) + (yy.astype(np.int32) // 8)) & 1) == 0
    chk_bg = np.where(chk_mask[..., None], 0.035, 0.11).astype(np.float32)

    _LIGHT_STUDIO_128 = (u, v, l1, l2, v_vec, h1, h2, chk_bg)
    return _LIGHT_STUDIO_128


def _render_tinted_preview_buffers(mm_idx, smoothness, metalness, col_srgb_rgb):
    diffs, norms = _get_maps_128()
    if diffs is None or mm_idx < 1 or mm_idx > diffs.shape[0]:
        return None, None

    u, v, l1, l2, v_vec, h1, h2, chk_bg = _get_studio_128()
    d = diffs[mm_idx - 1]
    n = norms[mm_idx - 1]

    diff_r = d[..., 0:1]
    diff_g = d[..., 1:2]
    diff_b = d[..., 2:3]
    diff_a = d[..., 3:4]

    c_arr = np.clip(np.array(col_srgb_rgb[:3], dtype=np.float32), 0.0, 1.0)
    col_lin = np.where(c_arr <= 0.04045, c_arr / 12.92, ((c_arr + 0.055) / 1.055) ** 2.4)[None, None, :]

    base_col = col_lin * diff_r
    smooth = np.clip(float(smoothness) * diff_g, 0.0, 1.0)
    metal = np.clip(float(metalness) * diff_b, 0.0, 1.0)
    rough = np.clip((1.0 - smooth) ** 2, 0.06, 1.0)

    nx = (n[..., 0] * 2.0 - 1.0) * 1.5 + u * 0.28
    ny = ((1.0 - n[..., 1]) * 2.0 - 1.0) * 1.5 + v * 0.28
    nz = np.maximum(0.15, n[..., 2] * 2.0 - 1.0)
    n_vec = np.stack([nx, ny, nz], axis=-1)
    n_vec /= np.maximum(np.linalg.norm(n_vec, axis=-1, keepdims=True), 1e-6)

    ndotl1 = np.clip((n_vec * l1).sum(axis=-1, keepdims=True), 0.0, 1.0)
    ndotl2 = np.clip((n_vec * l2).sum(axis=-1, keepdims=True), 0.0, 1.0)
    ndoth1 = np.clip((n_vec * h1).sum(axis=-1, keepdims=True), 0.0, 1.0)
    ndoth2 = np.clip((n_vec * h2).sum(axis=-1, keepdims=True), 0.0, 1.0)
    ndotv = np.clip(n_vec[..., 2:3], 0.05, 1.0)

    a2 = (rough ** 2) ** 2
    d1 = a2 / np.maximum(np.pi * (((ndoth1 ** 2) * (a2 - 1.0) + 1.0) ** 2), 1e-5)
    d2 = a2 / np.maximum(np.pi * (((ndoth2 ** 2) * (a2 - 1.0) + 1.0) ** 2), 1e-5)

    f0 = 0.04 * (1.0 - metal) + base_col * metal
    f_schlick = f0 + (1.0 - f0) * ((1.0 - ndotv) ** 5)

    diff_term = base_col * (1.0 - metal * 0.88) / np.pi
    r_vec = 2.0 * ndotv * n_vec - v_vec
    env_t = np.clip(r_vec[..., 1:2] * 0.5 + 0.5, 0.0, 1.0)
    env_spec = f_schlick * ((0.14 + 0.55 * (env_t ** 1.6)) * (1.0 - 0.55 * rough))

    spec1 = np.minimum(d1 * 0.22, 6.0) * f_schlick * ndotl1
    spec2 = np.minimum(d2 * 0.12, 3.0) * f_schlick * ndotl2

    lit = (
        diff_term * (2.6 * ndotl1 + 1.1 * ndotl2 + 0.55)
        + spec1 * 1.45
        + spec2 * 0.65
        + env_spec * (0.45 + 0.75 * metal)
    )
    lit = (lit * (2.51 * lit + 0.03)) / (lit * (2.43 * lit + 0.59) + 0.14)

    alpha_mask = (diff_a >= 0.5).astype(np.float32)
    comp_lin = np.clip(lit * alpha_mask + chk_bg * (1.0 - alpha_mask), 0.0, 1.0)
    srgb_128 = np.where(comp_lin <= 0.0031308, comp_lin * 12.92, 1.055 * (comp_lin ** (1.0 / 2.4)) - 0.055)

    out_rgba = np.ones((128, 128, 4), dtype=np.float32)
    out_rgba[..., :3] = srgb_128
    out_rgba[0, :, :3] *= 0.35
    out_rgba[-1, :, :3] *= 0.35
    out_rgba[:, 0, :3] *= 0.35
    out_rgba[:, -1, :3] *= 0.35

    img_bottom_up = np.ascontiguousarray(out_rgba[::-1])
    ico_bottom_up = np.ascontiguousarray(img_bottom_up.reshape((32, 4, 32, 4, 4)).mean(axis=(1, 3)))
    return img_bottom_up.ravel(), ico_bottom_up.ravel()


def _compute_scene_tint_sig(scene):
    if scene is None:
        return None
    mm_id = int(getattr(scene, "x4_multimat_id", 1))
    sm = round(float(getattr(scene, "x4_multimat_smoothness", 0.5)), 3)
    mt = round(float(getattr(scene, "x4_multimat_metalness", 0.0)), 3)
    apply_c = bool(getattr(scene, "x4_multimat_apply_col", True))
    if apply_c:
        c = getattr(scene, "x4_multimat_base_color", (0.7843, 0.7843, 0.7843))
        rgb255 = (int(round(c[0] * 255.0)), int(round(c[1] * 255.0)), int(round(c[2] * 255.0)))
    else:
        rgb255 = (255, 255, 255)
    return (mm_id, sm, mt, rgb255)


def _is_default_preset_sig(sig):
    if sig is None:
        return True
    mm_id, sm, mt, rgb255 = sig
    entry = get_multimat_db().get(mm_id)
    if entry is None:
        return True
    return (
        abs(sm - entry["smoothness"]) < 0.002
        and abs(mt - entry["metalness"]) < 0.002
        and rgb255 == tuple(entry["color_255"])
    )


def refresh_active_dynamic_preview(scene):
    pcoll = _PREVIEW_COLLECTIONS.get("main")
    if pcoll is None or scene is None:
        return 0

    sig = _compute_scene_tint_sig(scene)
    if sig is None or _is_default_preset_sig(sig):
        old_k = _DYN_PREVIEW_STATE.get("key")
        if old_k and old_k in pcoll:
            del pcoll[old_k]
        _DYN_PREVIEW_STATE["sig"] = None
        _DYN_PREVIEW_STATE["key"] = None
        return get_static_preview_icon_id(sig[0] if sig else 1)

    cur_k = _DYN_PREVIEW_STATE.get("key")
    if _DYN_PREVIEW_STATE.get("sig") == sig and cur_k and cur_k in pcoll:
        return pcoll[cur_k].icon_id

    mm_id, sm, mt, rgb255 = sig
    col_srgb = (rgb255[0] / 255.0, rgb255[1] / 255.0, rgb255[2] / 255.0)
    img_buf, ico_buf = _render_tinted_preview_buffers(mm_id, sm, mt, col_srgb)
    if img_buf is None:
        return get_static_preview_icon_id(mm_id)

    if cur_k and cur_k in pcoll:
        del pcoll[cur_k]

    _DYN_PREVIEW_STATE["counter"] = int(_DYN_PREVIEW_STATE.get("counter", 0)) + 1
    new_k = f"mm_dyn_{_DYN_PREVIEW_STATE['counter']}"
    p = pcoll.new(new_k)
    p.image_size = (128, 128)
    p.image_pixels_float = img_buf
    p.icon_size = (32, 32)
    p.icon_pixels_float = ico_buf

    _DYN_PREVIEW_STATE["sig"] = sig
    _DYN_PREVIEW_STATE["key"] = new_k
    return p.icon_id


def _tag_ui_redraw(context):
    wm = getattr(context, "window_manager", None)
    if wm is None:
        return
    for win in wm.windows:
        if win.screen:
            for area in win.screen.areas:
                if area.type == 'VIEW_3D':
                    area.tag_redraw()


def _build_multimat_db(load_external_xml=False):
    global _MULTIMAT_DB
    db = {}
    for idx, raw_name, label, cat, has_alpha, smooth, metal, rgb255 in BUILTIN_MULTIMATS:
        db[idx] = {
            "index": idx,
            "raw_name": raw_name,
            "label": label,
            "category": cat,
            "has_alpha": has_alpha,
            "smoothness": float(smooth),
            "metalness": float(metal),
            "color_255": tuple(rgb255),
        }

    if load_external_xml:
        xml_p = _egosoft_xml_presets_filepath()
        if os.path.exists(xml_p):
            try:
                tree = ET.parse(xml_p)
                for p_node in tree.getroot().findall(".//preset"):
                    n_idx_str = p_node.get("normalindex")
                    if not n_idx_str:
                        continue
                    idx = int(float(n_idx_str))
                    if idx < 1 or idx > 64:
                        continue
                    p_name = p_node.get("name") or f"{idx}-custom"
                    sm = float(p_node.get("smoothness", "0.5"))
                    mt = float(p_node.get("metalness", "0.0"))
                    c_node = p_node.find("color")
                    if c_node is not None:
                        rgb = (
                            int(float(c_node.get("r", "200"))),
                            int(float(c_node.get("g", "200"))),
                            int(float(c_node.get("b", "200"))),
                        )
                    else:
                        rgb = (200, 200, 200)

                    if idx in db:
                        db[idx]["smoothness"] = sm
                        db[idx]["metalness"] = mt
                        db[idx]["color_255"] = rgb
                        db[idx]["raw_name"] = p_name
                    else:
                        has_a = "alpha" in p_name.lower()
                        cat = "ALPHA" if has_a else ("METAL" if mt >= 0.5 else "PLASTIC")
                        db[idx] = {
                            "index": idx,
                            "raw_name": p_name,
                            "label": f"{idx:02d} - {p_name}",
                            "category": cat,
                            "has_alpha": has_a,
                            "smoothness": sm,
                            "metalness": mt,
                            "color_255": rgb,
                        }
            except Exception as e:
                print(f"WARNING: Could not parse '{xml_p}': {e}")

    _MULTIMAT_DB = db
    return _MULTIMAT_DB


def get_multimat_db():
    if not _MULTIMAT_DB:
        _build_multimat_db(load_external_xml=False)
    return _MULTIMAT_DB


def load_user_presets():
    global _USER_PRESETS_CACHE
    if _USER_PRESETS_CACHE is not None:
        return _USER_PRESETS_CACHE
    fp = _user_presets_filepath()
    if os.path.exists(fp):
        try:
            with open(fp, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                _USER_PRESETS_CACHE = data
                return _USER_PRESETS_CACHE
        except Exception as e:
            print(f"WARNING: Could not read user multimat presets: {e}")
    _USER_PRESETS_CACHE = []
    return _USER_PRESETS_CACHE


def save_user_presets(presets_list):
    global _USER_PRESETS_CACHE
    _USER_PRESETS_CACHE = list(presets_list)
    fp = _user_presets_filepath()
    try:
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(_USER_PRESETS_CACHE, f, indent=2)
        return True
    except Exception as e:
        print(f"ERROR: Could not save user multimat presets: {e}")
        return False


def get_static_preview_icon_id(mm_index):
    pcoll = _PREVIEW_COLLECTIONS.get("main")
    if pcoll is None:
        return 0
    key = f"mm_{mm_index:02d}"
    if key in pcoll:
        return pcoll[key].icon_id
    fp = os.path.join(_preview_icons_dir(), f"{key}.png")
    if not os.path.exists(fp) and mm_index <= 39:
        ensure_multimat_preview_cache()
        if key in pcoll:
            return pcoll[key].icon_id
    if os.path.exists(fp):
        try:
            thumb = pcoll.load(key, fp, 'IMAGE')
            return thumb.icon_id
        except Exception:
            pass
    return 0


def get_preview_icon_id(mm_index, scene=None):
    if scene is not None and int(getattr(scene, "x4_multimat_id", 1)) == mm_index:
        return refresh_active_dynamic_preview(scene)
    return get_static_preview_icon_id(mm_index)


def _get_multimat_enum_items(self, context):
    global _ENUM_ITEMS_CACHE
    scene = getattr(context, "scene", None)
    cur_id = int(getattr(scene, "x4_multimat_id", 1)) if scene else 1
    db = get_multimat_db()
    items = []
    for idx in sorted(db.keys()):
        entry = db[idx]
        if scene is not None and idx == cur_id:
            icon_id = refresh_active_dynamic_preview(scene)
        else:
            icon_id = get_static_preview_icon_id(idx)
        r, g, b = entry["color_255"]
        desc = (
            f"{entry['raw_name']} | UDIM {1000 + idx} | "
            f"Smoothness: {entry['smoothness']:.2f}, Metalness: {entry['metalness']:.2f}, "
            f"Color: ({r}, {g}, {b})"
        )
        items.append((str(idx), entry["label"], desc, icon_id if icon_id else 'MATERIAL', idx))
    _ENUM_ITEMS_CACHE = items
    return _ENUM_ITEMS_CACHE


def _get_subpreset_enum_items(self, context):
    global _SUBPRESET_ITEMS_CACHE
    scene = getattr(context, "scene", None)
    mm_id = getattr(scene, "x4_multimat_id", 1) if scene else 1
    db = get_multimat_db()
    entry = db.get(mm_id)

    items = []
    if entry:
        r, g, b = entry["color_255"]
        items.append((
            "DEFAULT",
            f"Egosoft Default (S:{entry['smoothness']:.2f} M:{entry['metalness']:.2f})",
            f"Official preset for {entry['raw_name']}: Smooth={entry['smoothness']:.2f}, Metal={entry['metalness']:.2f}, RGB=({r},{g},{b})",
        ))
    else:
        items.append(("DEFAULT", "Default Values (S:0.50 M:0.00)", "Default values for custom Multimat slot"))

    for v_id, v_label, v_sm, v_mt, v_rgb in BUILTIN_VARIANTS.get(mm_id, []):
        items.append((
            v_id,
            f"{v_label} (S:{v_sm:.2f} M:{v_mt:.2f})",
            f"X4 variant preset: Smooth={v_sm:.2f}, Metal={v_mt:.2f}, RGB={v_rgb}",
        ))

    user_list = load_user_presets()
    for i, up in enumerate(user_list):
        if int(up.get("mm_id", 0)) == mm_id or bool(up.get("global", False)):
            u_key = f"USER_{i}"
            u_name = up.get("name", f"Custom {i+1}")
            u_sm = float(up.get("smoothness", 0.5))
            u_mt = float(up.get("metalness", 0.0))
            items.append((
                u_key,
                f"[Custom] {u_name} (S:{u_sm:.2f} M:{u_mt:.2f})",
                f"Saved user preset '{u_name}'",
            ))

    for f_id, f_label, f_sm, f_mt, _ in GENERIC_FINISH_VARIANTS:
        items.append((f_id, f_label, "Quick finish override (keeps current Base Color)"))

    items.append(("CUSTOM_EDITED", "Custom / Manual Values", "Manually adjusted Color Attribute sliders"))
    _SUBPRESET_ITEMS_CACHE = items
    return _SUBPRESET_ITEMS_CACHE


def apply_entry_preset_to_scene(scene, mm_idx):
    global _UPDATING_PROPS
    db = get_multimat_db()
    entry = db.get(mm_idx)
    prev_flag = _UPDATING_PROPS
    _UPDATING_PROPS = True
    try:
        scene.x4_multimat_id = mm_idx
        if str(mm_idx) in {str(k) for k in db.keys()}:
            scene.x4_multimat_enum = str(mm_idx)
        scene.x4_multimat_subpreset = "DEFAULT"
        if entry:
            scene.x4_multimat_smoothness = entry["smoothness"]
            scene.x4_multimat_metalness = entry["metalness"]
            r, g, b = entry["color_255"]
            scene.x4_multimat_base_color = (r / 255.0, g / 255.0, b / 255.0)
    finally:
        _UPDATING_PROPS = prev_flag
    refresh_active_dynamic_preview(scene)


def _on_multimat_enum_update(self, context):
    if _UPDATING_PROPS:
        return
    scene = context.scene
    try:
        idx = int(scene.x4_multimat_enum)
    except (ValueError, TypeError):
        return
    apply_entry_preset_to_scene(scene, idx)
    _tag_ui_redraw(context)


def _on_multimat_id_update(self, context):
    global _UPDATING_PROPS
    if _UPDATING_PROPS:
        return
    scene = context.scene
    mm_id = scene.x4_multimat_id
    db = get_multimat_db()
    _UPDATING_PROPS = True
    try:
        if mm_id in db and scene.x4_multimat_enum != str(mm_id):
            scene.x4_multimat_enum = str(mm_id)
    finally:
        _UPDATING_PROPS = False
    refresh_active_dynamic_preview(scene)
    _tag_ui_redraw(context)


def _on_subpreset_update(self, context):
    global _UPDATING_PROPS
    if _UPDATING_PROPS:
        return
    scene = context.scene
    sel = scene.x4_multimat_subpreset
    mm_id = scene.x4_multimat_id
    db = get_multimat_db()

    _UPDATING_PROPS = True
    try:
        if sel == "DEFAULT":
            entry = db.get(mm_id)
            if entry:
                scene.x4_multimat_smoothness = entry["smoothness"]
                scene.x4_multimat_metalness = entry["metalness"]
                r, g, b = entry["color_255"]
                scene.x4_multimat_base_color = (r / 255.0, g / 255.0, b / 255.0)
        else:
            matched = False
            for v_id, _, v_sm, v_mt, v_rgb in BUILTIN_VARIANTS.get(mm_id, []):
                if sel == v_id:
                    scene.x4_multimat_smoothness = v_sm
                    scene.x4_multimat_metalness = v_mt
                    if v_rgb:
                        scene.x4_multimat_base_color = (v_rgb[0] / 255.0, v_rgb[1] / 255.0, v_rgb[2] / 255.0)
                    matched = True
                    break

            if not matched and sel.startswith("USER_"):
                try:
                    u_idx = int(sel.split("_", 1)[1])
                    user_list = load_user_presets()
                    if 0 <= u_idx < len(user_list):
                        up = user_list[u_idx]
                        scene.x4_multimat_smoothness = float(up.get("smoothness", 0.5))
                        scene.x4_multimat_metalness = float(up.get("metalness", 0.0))
                        rgb = up.get("color_255")
                        if rgb and len(rgb) >= 3:
                            scene.x4_multimat_base_color = (rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
                    matched = True
                except Exception:
                    pass

            if not matched:
                for f_id, _, f_sm, f_mt, _ in GENERIC_FINISH_VARIANTS:
                    if sel == f_id:
                        scene.x4_multimat_smoothness = f_sm
                        scene.x4_multimat_metalness = f_mt
                        break
    finally:
        _UPDATING_PROPS = False

    refresh_active_dynamic_preview(scene)
    _tag_ui_redraw(context)


def _on_slider_manual_edit(self, context):
    global _UPDATING_PROPS
    if _UPDATING_PROPS:
        return
    scene = context.scene
    if scene.x4_multimat_subpreset != "CUSTOM_EDITED":
        _UPDATING_PROPS = True
        try:
            scene.x4_multimat_subpreset = "CUSTOM_EDITED"
        finally:
            _UPDATING_PROPS = False
    refresh_active_dynamic_preview(scene)
    _tag_ui_redraw(context)


def _on_apply_col_update(self, context):
    if _UPDATING_PROPS:
        return
    refresh_active_dynamic_preview(context.scene)
    _tag_ui_redraw(context)


def _is_multimat_material(mat):
    if mat is None:
        return False
    if mat.get("x4_shader") in ("p2_multimat", "p1_multimat"):
        return True
    return "multimat" in mat.name.lower()


def ensure_p2_multimat_material(context):
    from .. import x4_material_import, x4_mod_paths
    from ..shaders import p2_multimat

    eff_root = getattr(context.scene, "x4_current_root_path", "") if context and context.scene else ""
    if not x4_mod_paths._has_unpacked_base_libraries(eff_root):
        fb_root = x4_mod_paths._find_fallback_unpacked_x4_root(current_root_path=eff_root, context=context)
        if fb_root:
            eff_root = fb_root
    if eff_root and x4_mod_paths._has_unpacked_base_libraries(eff_root):
        x4_mod_paths.remember_unpacked_x4_root(eff_root)

    mat = bpy.data.materials.get(MULTIMAT_MATERIAL_NAME)
    if mat is not None and mat.library is None and mat.use_nodes and mat.node_tree is not None:
        diff_nd = mat.node_tree.nodes.get("X4_MM_UDIM_Diff")
        if diff_nd is not None and diff_nd.image is not None:
            p2_multimat.ensure_multimat_mesh_attributes(mat)
            p2_multimat.refresh_multimat_ao_factor(mat)
            return mat

    if mat is None or mat.library is not None:
        mat = bpy.data.materials.new(name=MULTIMAT_MATERIAL_NAME)

    props = {}
    if eff_root and os.path.exists(eff_root):
        xml_cache = {}
        lib_dir = os.path.join(eff_root, "libraries")
        if os.path.isdir(lib_dir):
            for fn in sorted(os.listdir(lib_dir)):
                if fn.startswith("material_library") and fn.endswith(".xml"):
                    try:
                        x4_material_import._parse_material_library_file(os.path.join(lib_dir, fn), xml_cache)
                    except Exception:
                        pass
        col_d = xml_cache.get("p2multimat")
        if col_d and "p2_multimat_01" in col_d:
            props = col_d["p2_multimat_01"].get("props", {})

    p2_multimat.build_shader(
        mat, props=props, root_path=eff_root, blend_mode="ALPHA1", unpack_gz=True, keep_unpacked=False
    )
    return mat


def _refresh_multimat_ao_node(mat):
    from ..shaders import p2_multimat
    p2_multimat.refresh_multimat_ao_factor(mat)


def _ensure_mesh_slot_for_material(mesh, mat):
    for i, slot_mat in enumerate(mesh.materials):
        if slot_mat == mat:
            return i
    if len(mesh.materials) == 1 and mesh.materials[0] is None:
        mesh.materials[0] = mat
        return 0
    mesh.materials.append(mat)
    return len(mesh.materials) - 1


def _set_ca_loop_srgb(ca_layer, loop_idx, rgba_srgb):
    elem = ca_layer.data[loop_idx]
    if hasattr(elem, "color_srgb"):
        elem.color_srgb = rgba_srgb
    else:
        elem.color = (
            srgb_to_linear(rgba_srgb[0]),
            srgb_to_linear(rgba_srgb[1]),
            srgb_to_linear(rgba_srgb[2]),
            rgba_srgb[3],
        )


def _get_ca_loop_srgb(ca_layer, loop_idx):
    elem = ca_layer.data[loop_idx]
    if hasattr(elem, "color_srgb"):
        c = elem.color_srgb
        return (c[0], c[1], c[2], c[3])
    c = elem.color
    return (linear_to_srgb(c[0]), linear_to_srgb(c[1]), linear_to_srgb(c[2]), c[3])


def _ensure_object_mode_color_attr(mesh, attr_name, default_srgb):
    ca = mesh.color_attributes.get(attr_name)
    if ca is not None and ca.domain == 'CORNER':
        return ca
    if ca is not None and ca.domain != 'CORNER':
        mesh.color_attributes.remove(ca)
    ca = mesh.color_attributes.new(name=attr_name, type='BYTE_COLOR', domain='CORNER')
    n_loops = len(mesh.loops)
    if n_loops > 0:
        if hasattr(ca.data[0], "color_srgb"):
            ca.data.foreach_set("color_srgb", list(default_srgb) * n_loops)
        else:
            lin_rgba = (
                srgb_to_linear(default_srgb[0]),
                srgb_to_linear(default_srgb[1]),
                srgb_to_linear(default_srgb[2]),
                default_srgb[3],
            )
            ca.data.foreach_set("color", list(lin_rgba) * n_loops)
    return ca


def _ensure_bmesh_color_layer(bm, layer_name, default_srgb):
    lay = bm.loops.layers.color.get(layer_name)
    if lay is not None:
        return lay
    lay = bm.loops.layers.color.new(layer_name)
    for f in bm.faces:
        for l in f.loops:
            l[lay] = default_srgb
    return lay


def assign_multimat_to_meshes(
    context,
    mm_id,
    smoothness,
    metalness,
    apply_col=True,
    col_srgb_rgb=(0.7843, 0.7843, 0.7843),
):
    mm_mat = ensure_p2_multimat_material(context)
    if mm_mat is None:
        return 0, 0, "Could not build 'p2multimat.p2_multimat_01' (ensure an unpacked X4 root path is available)."

    id_srgb = max(0.0, min(1.0, float(mm_id - 1) / 255.0))
    sm_srgb = max(0.0, min(1.0, float(smoothness)))
    mt_srgb = max(0.0, min(1.0, float(metalness)))

    id_rgba = (id_srgb, id_srgb, id_srgb, 1.0)
    sm_rgba = (sm_srgb, sm_srgb, sm_srgb, 1.0)
    mt_rgba = (mt_srgb, mt_srgb, mt_srgb, 1.0)
    col_rgba = (
        max(0.0, min(1.0, float(col_srgb_rgb[0]))),
        max(0.0, min(1.0, float(col_srgb_rgb[1]))),
        max(0.0, min(1.0, float(col_srgb_rgb[2]))),
        1.0,
    )
    black_rgba = (0.0, 0.0, 0.0, 1.0)
    white_rgba = (1.0, 1.0, 1.0, 1.0)

    active_obj = context.active_object
    in_edit_mode = active_obj is not None and active_obj.type == 'MESH' and active_obj.mode == 'EDIT'

    total_meshes = 0
    total_faces = 0

    if in_edit_mode:
        edit_objs = [o for o in getattr(context, "objects_in_mode_unique_data", [active_obj]) if o.type == 'MESH']
        for obj in edit_objs:
            mesh = obj.data
            if mesh.library is not None:
                continue
            bm = bmesh.from_edit_mesh(mesh)
            sel_faces = [f for f in bm.faces if f.select]
            if not sel_faces:
                continue

            mm_slot_idx = _ensure_mesh_slot_for_material(mesh, mm_mat)
            for f in sel_faces:
                f.material_index = mm_slot_idx

            mm_slot_indices = {i for i, m in enumerate(mesh.materials) if _is_multimat_material(m)}

            _ensure_bmesh_color_layer(bm, "multimatid", black_rgba)
            _ensure_bmesh_color_layer(bm, "multimatsmooth", black_rgba)
            _ensure_bmesh_color_layer(bm, "multimatmetal", black_rgba)
            _ensure_bmesh_color_layer(bm, "col", white_rgba)
            _ensure_bmesh_color_layer(bm, "ao", white_rgba)
            _ensure_bmesh_color_layer(bm, "dirt", black_rgba)

            lay_id = bm.loops.layers.color.get("multimatid")
            lay_sm = bm.loops.layers.color.get("multimatsmooth")
            lay_mt = bm.loops.layers.color.get("multimatmetal")
            lay_col = bm.loops.layers.color.get("col")

            for f in bm.faces:
                if f.select:
                    for l in f.loops:
                        l[lay_id] = id_rgba
                        l[lay_sm] = sm_rgba
                        l[lay_mt] = mt_rgba
                        if apply_col:
                            l[lay_col] = col_rgba
                elif f.material_index not in mm_slot_indices:
                    for l in f.loops:
                        l[lay_id] = black_rgba
                        l[lay_sm] = black_rgba
                        l[lay_mt] = black_rgba

            bmesh.update_edit_mesh(mesh, loop_triangles=False, destructive=False)
            mesh.update_tag()
            total_meshes += 1
            total_faces += len(sel_faces)

        if total_faces == 0:
            return 0, 0, "No faces selected in Edit Mode."
    else:
        target_objs = [o for o in context.selected_objects if o.type == 'MESH']
        if not target_objs and active_obj is not None and active_obj.type == 'MESH':
            target_objs = [active_obj]
        if not target_objs:
            return 0, 0, "No Mesh object selected."

        seen_meshes = set()
        skipped_existing = 0
        for obj in target_objs:
            mesh = obj.data
            if mesh is None or mesh.library is not None or mesh in seen_meshes or len(mesh.polygons) == 0:
                continue
            seen_meshes.add(mesh)

            existing_mm_slots = {i for i, m in enumerate(mesh.materials) if _is_multimat_material(m)}
            has_existing_mm_faces = any(p.material_index in existing_mm_slots for p in mesh.polygons)
            if has_existing_mm_faces:
                skipped_existing += 1
                continue

            mm_slot_idx = _ensure_mesh_slot_for_material(mesh, mm_mat)
            for p in mesh.polygons:
                p.material_index = mm_slot_idx

            _ensure_object_mode_color_attr(mesh, "multimatid", black_rgba)
            _ensure_object_mode_color_attr(mesh, "multimatsmooth", black_rgba)
            _ensure_object_mode_color_attr(mesh, "multimatmetal", black_rgba)
            _ensure_object_mode_color_attr(mesh, "col", white_rgba)
            _ensure_object_mode_color_attr(mesh, "ao", white_rgba)
            _ensure_object_mode_color_attr(mesh, "dirt", black_rgba)

            ca_id = mesh.color_attributes["multimatid"]
            ca_sm = mesh.color_attributes["multimatsmooth"]
            ca_mt = mesh.color_attributes["multimatmetal"]
            ca_col = mesh.color_attributes["col"]

            for p in mesh.polygons:
                for li in p.loop_indices:
                    _set_ca_loop_srgb(ca_id, li, id_rgba)
                    _set_ca_loop_srgb(ca_sm, li, sm_rgba)
                    _set_ca_loop_srgb(ca_mt, li, mt_rgba)
                    if apply_col:
                        _set_ca_loop_srgb(ca_col, li, col_rgba)

            mesh.update()
            total_meshes += 1
            total_faces += len(mesh.polygons)

        if total_faces == 0:
            if skipped_existing > 0:
                return (
                    0,
                    0,
                    "Mesh already uses Multimats — switch to Edit Mode and select the faces to assign so existing Multimats remain untouched.",
                )
            return 0, 0, "No assignable Mesh object selected."

    _refresh_multimat_ao_node(mm_mat)
    return total_meshes, total_faces, ""


class X4_OT_SelectMultimatEntry(bpy.types.Operator):
    bl_idname = "x4.select_multimat_entry"
    bl_label = "Select Multimat"
    bl_description = "Select this Multimat and load its default Color Attribute preset"
    bl_options = {'INTERNAL'}

    mm_id: IntProperty(default=1, min=1, max=64)

    def execute(self, context):
        apply_entry_preset_to_scene(context.scene, self.mm_id)
        _tag_ui_redraw(context)
        return {'FINISHED'}


class X4_OT_AssignMultimat(bpy.types.Operator):
    bl_idname = "x4.assign_multimat"
    bl_label = "Assign Multimat"
    bl_description = (
        "Assigns p2_multimat_01 and writes multimatid, multimatsmooth, and multimatmetal to selected faces "
        "(keeping existing Multimats untouched and non-multimat areas black)"
    )
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        n_meshes, n_faces, err = assign_multimat_to_meshes(
            context=context,
            mm_id=scene.x4_multimat_id,
            smoothness=scene.x4_multimat_smoothness,
            metalness=scene.x4_multimat_metalness,
            apply_col=scene.x4_multimat_apply_col,
            col_srgb_rgb=scene.x4_multimat_base_color,
        )
        if err:
            self.report({'WARNING'}, err)
            return {'CANCELLED'}

        db = get_multimat_db()
        entry = db.get(scene.x4_multimat_id)
        mm_title = entry["raw_name"] if entry else f"ID {scene.x4_multimat_id}"
        self.report({'INFO'}, f"Assigned Multimat '{mm_title}' to {n_faces} face(s) on {n_meshes} mesh(es).")
        return {'FINISHED'}


class X4_OT_SelectSameMultimat(bpy.types.Operator):
    bl_idname = "x4.select_same_multimat"
    bl_label = "Select Same Multimat"
    bl_description = (
        "Select a face with a Multimat in Edit Mode and click to select all faces on the mesh "
        "that use the same Multimat sub-material ID"
    )
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obj = context.active_object
        if not obj or obj.type != 'MESH':
            self.report({'WARNING'}, "No active Mesh object.")
            return {'CANCELLED'}

        if obj.mode != 'EDIT':
            self.report({'WARNING'}, "Switch to Edit Mode and select a face with a Multimat first.")
            return {'CANCELLED'}

        mesh = obj.data
        mm_slots = {i for i, m in enumerate(mesh.materials) if _is_multimat_material(m)}
        if not mm_slots:
            self.report({'WARNING'}, "Mesh has no Multimat material assigned.")
            return {'CANCELLED'}

        bm = bmesh.from_edit_mesh(mesh)
        lay_id = bm.loops.layers.color.get("multimatid")
        if not lay_id:
            self.report({'WARNING'}, "Mesh has no 'multimatid' Color Attribute.")
            return {'CANCELLED'}

        sel_mm_faces = [f for f in bm.faces if f.select and f.material_index in mm_slots and len(f.loops) > 0]
        if not sel_mm_faces:
            self.report({'WARNING'}, "Please select at least one face that uses a Multimat.")
            return {'CANCELLED'}

        ref_face = bm.faces.active if (bm.faces.active in sel_mm_faces) else sel_mm_faces[0]
        target_bytes = {int(round(f.loops[0][lay_id][0] * 255.0)) for f in sel_mm_faces}

        if context.tool_settings:
            context.tool_settings.mesh_select_mode = (False, False, True)
        bm.select_mode = {'FACE'}

        for v in bm.verts:
            v.select = False
        for e in bm.edges:
            e.select = False
        for f in bm.faces:
            f.select = False

        selected_count = 0
        for f in bm.faces:
            if f.material_index in mm_slots and len(f.loops) > 0:
                b_val = int(round(f.loops[0][lay_id][0] * 255.0))
                if b_val in target_bytes:
                    f.select_set(True)
                    selected_count += 1

        bm.faces.active = ref_face
        bm.select_flush_mode()
        bmesh.update_edit_mesh(mesh, loop_triangles=False, destructive=False)

        lay_sm = bm.loops.layers.color.get("multimatsmooth")
        lay_mt = bm.loops.layers.color.get("multimatmetal")
        lay_col = bm.loops.layers.color.get("col")
        ref_loop = ref_face.loops[0]
        picked_id = max(1, min(64, int(round(ref_loop[lay_id][0] * 255.0)) + 1))

        scene = context.scene
        global _UPDATING_PROPS
        _UPDATING_PROPS = True
        try:
            scene.x4_multimat_id = picked_id
            if picked_id in get_multimat_db():
                scene.x4_multimat_enum = str(picked_id)
            if lay_sm:
                scene.x4_multimat_smoothness = max(0.0, min(1.0, float(ref_loop[lay_sm][0])))
            if lay_mt:
                scene.x4_multimat_metalness = max(0.0, min(1.0, float(ref_loop[lay_mt][0])))
            if lay_col:
                c = ref_loop[lay_col]
                scene.x4_multimat_base_color = (float(c[0]), float(c[1]), float(c[2]))
            scene.x4_multimat_subpreset = "CUSTOM_EDITED"
        finally:
            _UPDATING_PROPS = False

        refresh_active_dynamic_preview(scene)
        _tag_ui_redraw(context)

        db = get_multimat_db()
        ids_sorted = sorted(b + 1 for b in target_bytes)
        names = [db[i]["raw_name"] if i in db else f"ID {i}" for i in ids_sorted]
        self.report({'INFO'}, f"Selected {selected_count} face(s) using {', '.join(names)}.")
        return {'FINISHED'}


class X4_OT_ResetMultimatPreset(bpy.types.Operator):
    bl_idname = "x4.reset_multimat_preset"
    bl_label = "Reset to Preset Default"
    bl_description = "Reset Smoothness, Metalness, and Base Color to the official Egosoft preset for this Multimat"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        apply_entry_preset_to_scene(context.scene, context.scene.x4_multimat_id)
        _tag_ui_redraw(context)
        return {'FINISHED'}


class X4_OT_SaveMultimatUserPreset(bpy.types.Operator):
    bl_idname = "x4.save_multimat_user_preset"
    bl_label = "Save Custom Multimat Preset"
    bl_description = "Save current Smoothness, Metalness, and Base Color as a reusable preset for this Multimat"
    bl_options = {'REGISTER'}

    preset_name: StringProperty(name="Preset Name", default="My Preset")
    all_multimats: BoolProperty(
        name="Available on All Multimats",
        description="Show this preset in the Preset dropdown for every Multimat",
        default=False,
    )

    def invoke(self, context, event):
        db = get_multimat_db()
        entry = db.get(context.scene.x4_multimat_id)
        base = entry["raw_name"].split("-", 1)[-1].strip() if entry else f"MM {context.scene.x4_multimat_id}"
        self.preset_name = f"{base} Custom"
        return context.window_manager.invoke_props_dialog(self, width=340)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "preset_name")
        layout.prop(self, "all_multimats")

    def execute(self, context):
        name_clean = self.preset_name.strip()
        if not name_clean:
            self.report({'WARNING'}, "Preset name cannot be empty.")
            return {'CANCELLED'}

        scene = context.scene
        c = scene.x4_multimat_base_color
        rgb255 = [int(round(c[0] * 255.0)), int(round(c[1] * 255.0)), int(round(c[2] * 255.0))]
        presets = list(load_user_presets())
        presets.append({
            "name": name_clean,
            "mm_id": int(scene.x4_multimat_id),
            "global": bool(self.all_multimats),
            "smoothness": round(float(scene.x4_multimat_smoothness), 4),
            "metalness": round(float(scene.x4_multimat_metalness), 4),
            "color_255": rgb255,
        })
        if save_user_presets(presets):
            new_key = f"USER_{len(presets) - 1}"
            global _UPDATING_PROPS
            _UPDATING_PROPS = True
            try:
                scene.x4_multimat_subpreset = new_key
            finally:
                _UPDATING_PROPS = False
            self.report({'INFO'}, f"Saved preset '{name_clean}'.")
            return {'FINISHED'}
        self.report({'ERROR'}, "Failed to save preset file.")
        return {'CANCELLED'}


class X4_OT_DeleteMultimatUserPreset(bpy.types.Operator):
    bl_idname = "x4.delete_multimat_user_preset"
    bl_label = "Delete Custom Preset"
    bl_description = "Delete the currently selected custom user preset"
    bl_options = {'REGISTER'}

    @classmethod
    def poll(cls, context):
        sel = getattr(context.scene, "x4_multimat_subpreset", "")
        return sel.startswith("USER_")

    def execute(self, context):
        scene = context.scene
        sel = scene.x4_multimat_subpreset
        try:
            u_idx = int(sel.split("_", 1)[1])
        except Exception:
            return {'CANCELLED'}

        presets = list(load_user_presets())
        if 0 <= u_idx < len(presets):
            removed = presets.pop(u_idx)
            save_user_presets(presets)
            apply_entry_preset_to_scene(scene, scene.x4_multimat_id)
            _tag_ui_redraw(context)
            self.report({'INFO'}, f"Deleted preset '{removed.get('name', '')}'.")
            return {'FINISHED'}
        return {'CANCELLED'}


class X4_OT_ReloadEgosoftPresetsXML(bpy.types.Operator):
    bl_idname = "x4.reload_multimat_presets_xml"
    bl_label = "Refresh Previews & Presets"
    bl_description = "Rebuild Multimat preview icons from X4 DDS textures and reload Documents/Blender/material_presets.xml if available"

    def execute(self, context):
        xml_p = _egosoft_xml_presets_filepath()
        if os.path.exists(xml_p):
            _build_multimat_db(load_external_xml=True)
        root_p = getattr(context.scene, "x4_current_root_path", "")
        rebuilt = ensure_multimat_preview_cache(root_path=root_p, force=True)
        apply_entry_preset_to_scene(context.scene, context.scene.x4_multimat_id)
        _tag_ui_redraw(context)
        if rebuilt:
            self.report({'INFO'}, f"Rebuilt Multimat previews & loaded {len(get_multimat_db())} presets.")
        elif os.path.exists(xml_p):
            self.report({'INFO'}, f"Reloaded {len(get_multimat_db())} presets from material_presets.xml.")
        else:
            self.report({'WARNING'}, "Set an X4 Root Path first to generate Multimat preview icons from X4 DDS files.")
        return {'FINISHED'}


class X4_OT_OpenMultimatSelector(bpy.types.Operator):
    bl_idname = "x4.open_multimat_selector"
    bl_label = "X4 Multimat Selector"
    bl_description = "Open standalone Multimat Selector window with large PBR previews, filtering, and presets"

    search_filter: StringProperty(
        name="Search",
        description="Filter Multimats by name or ID number",
        default="",
        options={'TEXTEDIT_UPDATE'},
    )
    category_filter: EnumProperty(
        name="Category",
        items=[
            ('ALL',     "All",             "Show all Multimats"),
            ('METAL',   "Metals",          "Metallic plates, trims, wires, and foils"),
            ('ALPHA',   "Alpha / Grates",  "Alpha-cutout perforated grates and cargo nets"),
            ('PLASTIC', "Plastic / Rubber","Plastics, rubber mats, pipes, and foils"),
            ('ORGANIC', "Wood / Fabric / Stone", "Leather, fabric, cardboard, wood, ceramic, granite, rubble"),
        ],
        default='ALL',
    )
    columns: IntProperty(
        name="Columns",
        description="Number of preview columns in the grid",
        default=5,
        min=3,
        max=8,
    )

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=840)

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        db = get_multimat_db()
        cur_id = scene.x4_multimat_id

        top_row = layout.row(align=True)
        top_row.prop(self, "search_filter", text="", icon='VIEWZOOM')
        top_row.separator()
        sub_cat = top_row.row(align=True)
        sub_cat.prop(self, "category_filter", expand=True)
        top_row.separator()
        top_row.prop(self, "columns", text="Cols")

        q = self.search_filter.strip().lower()
        cat = self.category_filter

        filtered = []
        for idx in sorted(db.keys()):
            entry = db[idx]
            if cat != 'ALL' and entry["category"] != cat:
                continue
            if q and (q not in entry["raw_name"].lower() and q not in entry["label"].lower() and q != str(idx)):
                continue
            filtered.append(entry)

        if not filtered:
            box = layout.box()
            box.label(text="No Multimats match the current filter.", icon='INFO')
        else:
            grid = layout.grid_flow(
                row_major=True,
                columns=self.columns,
                even_columns=True,
                even_rows=True,
                align=False,
            )
            for entry in filtered:
                idx = entry["index"]
                is_sel = (idx == cur_id)
                card = grid.box()
                col = card.column(align=True)

                icon_id = get_preview_icon_id(idx, scene=scene if is_sel else None)
                if icon_id:
                    col.template_icon(icon_value=icon_id, scale=5.2)

                short_lbl = entry["raw_name"]
                if len(short_lbl) > 22:
                    short_lbl = short_lbl[:20] + ".."
                op = col.operator(
                    "x4.select_multimat_entry",
                    text=short_lbl,
                    depress=is_sel,
                    icon='RADIOBUT_ON' if is_sel else 'NONE',
                )
                op.mm_id = idx

                meta_row = col.row(align=True)
                meta_row.scale_y = 0.8
                tag = " [A]" if entry["has_alpha"] else ""
                meta_row.label(text=f"S:{entry['smoothness']:.2f} M:{entry['metalness']:.2f}{tag}")

        layout.separator()

        bot = layout.box()
        active_entry = db.get(cur_id)
        hdr = bot.row(align=True)
        title_txt = active_entry["label"] if active_entry else f"Custom ID {cur_id}"
        hdr.label(text=f"Selected: {title_txt}  (UDIM {1000 + cur_id}, Byte {cur_id - 1})", icon='MATERIAL')
        hdr.prop(scene, "x4_multimat_subpreset", text="Preset")

        vals = bot.row(align=True)
        vals.prop(scene, "x4_multimat_smoothness", text="Smoothness", slider=True)
        vals.prop(scene, "x4_multimat_metalness", text="Metalness", slider=True)
        vals.prop(scene, "x4_multimat_apply_col", text="Col")
        c_sub = vals.row(align=True)
        c_sub.enabled = scene.x4_multimat_apply_col
        c_sub.prop(scene, "x4_multimat_base_color", text="")

        act_row = bot.row(align=True)
        act_row.scale_y = 1.25
        act_row.operator("x4.assign_multimat", text="Assign Multimat", icon='CHECKMARK')

    def execute(self, context):
        return {'FINISHED'}


class X4_PT_MultimatTools(bpy.types.Panel):
    bl_label = "Multimat Tools"
    bl_idname = "X4_PT_multimat_tools"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 3
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return not x4_mod_paths.is_universe_scene_context(context)

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        db = get_multimat_db()
        cur_id = scene.x4_multimat_id
        entry = db.get(cur_id)

        sel_box = layout.box()
        hdr = sel_box.row(align=True)
        hdr.label(text="Multimat Library", icon='MATERIAL_DATA')
        hdr.operator("x4.reload_multimat_presets_xml", text="", icon='FILE_REFRESH')

        sel_box.template_icon_view(scene, "x4_multimat_enum", show_labels=True, scale=5.0, scale_popup=5.5)
        sel_box.prop(scene, "x4_multimat_enum", text="")

        win_row = sel_box.row(align=True)
        win_row.scale_y = 1.2
        win_row.operator("x4.open_multimat_selector", text="Open Multimat Selector...", icon='ASSET_MANAGER')

        attr_box = layout.box()
        p_hdr = attr_box.row(align=True)
        p_hdr.label(text="Presets & Color Attributes", icon='GROUP_VCOL')
        p_hdr.operator("x4.reset_multimat_preset", text="", icon='LOOP_BACK')

        p_row = attr_box.row(align=True)
        p_row.prop(scene, "x4_multimat_subpreset", text="")
        p_row.operator("x4.save_multimat_user_preset", text="", icon='ADD')
        del_sub = p_row.row(align=True)
        del_sub.enabled = scene.x4_multimat_subpreset.startswith("USER_")
        del_sub.operator("x4.delete_multimat_user_preset", text="", icon='REMOVE')

        col = attr_box.column(align=True)
        col.prop(scene, "x4_multimat_id", text="multimatid (Layer)")
        col.prop(scene, "x4_multimat_smoothness", text="multimatsmooth", slider=True)
        col.prop(scene, "x4_multimat_metalness", text="multimatmetal", slider=True)

        id_byte = cur_id - 1
        info_row = attr_box.row(align=True)
        info_row.scale_y = 0.8
        alpha_str = " | Alpha Cutout" if (entry and entry["has_alpha"]) else ""
        info_row.label(
            text=f"UDIM {1000 + cur_id} | ID Byte: {id_byte}/255 ({id_byte / 255.0:.4f}){alpha_str}",
            icon='INFO',
        )

        col_row = attr_box.row(align=True)
        col_row.prop(scene, "x4_multimat_apply_col", text="Base Color (col)")
        swatch = col_row.row(align=True)
        swatch.enabled = scene.x4_multimat_apply_col
        swatch.prop(scene, "x4_multimat_base_color", text="")

        act_col = layout.column(align=True)
        assign_row = act_col.row(align=True)
        assign_row.scale_y = 1.35
        assign_row.operator("x4.assign_multimat", text="Assign Multimat", icon='CHECKMARK')

        act_col.separator(factor=0.5)
        sel_row = act_col.row(align=True)
        sel_row.operator("x4.select_same_multimat", text="Select Same Multimat", icon='RESTRICT_SELECT_OFF')


classes = (
    X4_OT_SelectMultimatEntry,
    X4_OT_AssignMultimat,
    X4_OT_SelectSameMultimat,
    X4_OT_ResetMultimatPreset,
    X4_OT_SaveMultimatUserPreset,
    X4_OT_DeleteMultimatUserPreset,
    X4_OT_ReloadEgosoftPresetsXML,
    X4_OT_OpenMultimatSelector,
    X4_PT_MultimatTools,
)


def register():
    _build_multimat_db(load_external_xml=False)
    load_user_presets()
    _DYN_PREVIEW_STATE["sig"] = None
    _DYN_PREVIEW_STATE["key"] = None

    pcoll = bpy.utils.previews.new()
    _PREVIEW_COLLECTIONS["main"] = pcoll
    ensure_multimat_preview_cache(force=False)
    _reload_static_previews_into_pcoll()

    for cls in classes:
        bpy.utils.register_class(cls)

    bpy.types.Scene.x4_multimat_enum = EnumProperty(
        name="Multimat",
        description="Select an X4 Multimat surface layer",
        items=_get_multimat_enum_items,
        update=_on_multimat_enum_update,
    )
    bpy.types.Scene.x4_multimat_subpreset = EnumProperty(
        name="Preset",
        description="Preset values for multimatid, multimatsmooth, multimatmetal, and Base Color",
        items=_get_subpreset_enum_items,
        update=_on_subpreset_update,
    )
    bpy.types.Scene.x4_multimat_id = IntProperty(
        name="Multimat ID",
        description="1-based Multimat texture array layer (1..39 official, up to 64; stored as (ID-1)/255 in multimatid)",
        default=1,
        min=1,
        max=64,
        update=_on_multimat_id_update,
    )
    bpy.types.Scene.x4_multimat_smoothness = FloatProperty(
        name="Smoothness",
        description="Value written to the 'multimatsmooth' Color Attribute (0.0 = rough, 1.0 = mirror smooth)",
        default=0.50,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_slider_manual_edit,
    )
    bpy.types.Scene.x4_multimat_metalness = FloatProperty(
        name="Metalness",
        description="Value written to the 'multimatmetal' Color Attribute (0.0 = dielectric, 1.0 = metallic)",
        default=0.00,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_slider_manual_edit,
    )
    bpy.types.Scene.x4_multimat_apply_col = BoolProperty(
        name="Apply Base Color (col)",
        description="Also write the Base Color into the 'col' Color Attribute on assigned faces",
        default=True,
        update=_on_apply_col_update,
    )
    bpy.types.Scene.x4_multimat_base_color = FloatVectorProperty(
        name="Base Color",
        description="sRGB vertex color written to 'col' (multiplied onto Multimat diffuse albedo)",
        subtype='COLOR_GAMMA',
        size=3,
        min=0.0,
        max=1.0,
        default=(200.0 / 255.0, 200.0 / 255.0, 200.0 / 255.0),
        update=_on_slider_manual_edit,
    )


def unregister():
    props = (
        "x4_multimat_base_color",
        "x4_multimat_apply_col",
        "x4_multimat_metalness",
        "x4_multimat_smoothness",
        "x4_multimat_id",
        "x4_multimat_subpreset",
        "x4_multimat_enum",
    )
    for p in props:
        if hasattr(bpy.types.Scene, p):
            delattr(bpy.types.Scene, p)

    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass

    for pcoll in _PREVIEW_COLLECTIONS.values():
        try:
            bpy.utils.previews.remove(pcoll)
        except Exception:
            pass
    _PREVIEW_COLLECTIONS.clear()
    _DYN_PREVIEW_STATE["sig"] = None
    _DYN_PREVIEW_STATE["key"] = None

