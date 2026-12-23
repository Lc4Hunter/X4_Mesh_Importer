import os
import re
import math
import fnmatch
import itertools
import xml.etree.ElementTree as ET
from collections import OrderedDict
from pathlib import Path

try:
    import bpy
    import mathutils
except ImportError:
    bpy = None
    mathutils = None

from . import x4_mod_paths


MAP_SCALE = 1.0 / 10000.0
INV_MAP_SCALE = 10000.0

X4_HEX_STEP_X = 15000000
X4_HEX_HALF_STEP_Z = 8660000
X4_HEX_FULL_STEP_Z = 17320000

BL_HEX_STEP_X = X4_HEX_STEP_X * MAP_SCALE
BL_HEX_HALF_STEP_Z = X4_HEX_HALF_STEP_Z * MAP_SCALE
BL_HEX_FULL_STEP_Z = X4_HEX_FULL_STEP_Z * MAP_SCALE

BL_HEX_GRID_RADIUS = 1000.0
CLUSTER_HEX_RADIUS = 975.0
CLUSTER_HEX_THICKNESS = 0.055
SECTOR_HEX_RADIUS = 910.0

SOURCE_COLOR_PALETTE = {
    "basegame":          (0.26, 0.58, 0.92, 1.0),
    "ego_dlc_split":     (0.88, 0.31, 0.18, 1.0),
    "ego_dlc_terran":    (0.75, 0.85, 0.96, 1.0),
    "ego_dlc_pirate":    (0.88, 0.66, 0.18, 1.0),
    "ego_dlc_boron":     (0.14, 0.80, 0.68, 1.0),
    "ego_dlc_timelines": (0.62, 0.38, 0.90, 1.0),
    "ego_dlc_mini_01":   (0.50, 0.72, 0.95, 1.0),
    "ego_dlc_mini_02":   (0.45, 0.82, 0.78, 1.0),
}

MOD_FALLBACK_COLORS = [
    (0.32, 0.90, 0.36, 1.0),
    (0.95, 0.30, 0.68, 1.0),
    (0.98, 0.55, 0.16, 1.0),
    (0.45, 0.92, 0.92, 1.0),
    (0.86, 0.88, 0.25, 1.0),
]

DEFAULT_FACTION_SRGB = {
    "ownerless":   (150, 154, 160),
    "argon":       (0, 105, 179),
    "antigone":    (0, 149, 255),
    "boron":       (77, 181, 255),
    "terran":      (153, 213, 255),
    "pioneers":    (0, 175, 179),
    "teladi":      (179, 179, 0),
    "ministry":    (0, 102, 51),
    "paranid":     (179, 0, 179),
    "holyorder":   (255, 153, 255),
    "trinity":     (255, 204, 255),
    "alliance":    (102, 0, 102),
    "split":       (179, 97, 0),
    "freesplit":   (255, 139, 0),
    "court":       (255, 191, 0),
    "xenon":       (179, 0, 0),
    "x3xenon":     (170, 0, 65),
    "khaak":       (255, 0, 255),
    "yaki":        (255, 77, 77),
    "hatikvah":    (0, 249, 255),
    "buccaneers":  (0, 100, 102),
    "scaleplate":  (102, 102, 0),
    "loanshark":   (179, 134, 0),
    "scavenger":   (0, 60, 102),
    "kaori":       (255, 185, 102),
    "player":      (77, 255, 77),
}

_UNIVERSE_CACHE = {
    "sig": None,
    "data": None,
}


def _srgb_byte_to_linear(val_255):
    c = max(0.0, min(1.0, float(val_255) / 255.0))
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def srgb_tuple_to_linear_rgba(r255, g255, b255, alpha=1.0):
    return (
        _srgb_byte_to_linear(r255),
        _srgb_byte_to_linear(g255),
        _srgb_byte_to_linear(b255),
        float(alpha),
    )


def invalidate_universe_cache(clear_data=True):
    _UNIVERSE_CACHE["sig"] = None
    if clear_data:
        _UNIVERSE_CACHE["data"] = None


def get_source_color(source_name):
    key = (source_name or "basegame").lower()
    if key == "base_game":
        key = "basegame"
    if key in SOURCE_COLOR_PALETTE:
        return SOURCE_COLOR_PALETTE[key]
    h = sum(ord(ch) * (idx + 1) for idx, ch in enumerate(key))
    return MOD_FALLBACK_COLORS[h % len(MOD_FALLBACK_COLORS)]


def get_faction_color(faction_id, factions_db=None):
    fid = (faction_id or "ownerless").strip().lower() or "ownerless"
    if factions_db is None and _UNIVERSE_CACHE["data"] is not None:
        factions_db = _UNIVERSE_CACHE["data"].get("factions")

    if factions_db and fid in factions_db:
        return factions_db[fid]["rgba"]

    if fid in DEFAULT_FACTION_SRGB:
        r, g, b = DEFAULT_FACTION_SRGB[fid]
        return srgb_tuple_to_linear_rgba(r, g, b, 1.0)

    if fid == "ownerless":
        return srgb_tuple_to_linear_rgba(150, 154, 160, 1.0)

    h = sum(ord(ch) * (idx + 3) for idx, ch in enumerate(fid))
    return MOD_FALLBACK_COLORS[h % len(MOD_FALLBACK_COLORS)]


def get_faction_display_name(faction_id, factions_db=None):
    fid = (faction_id or "ownerless").strip().lower() or "ownerless"
    if fid == "ownerless":
        return "Neutral / Ownerless"
    if factions_db is None and _UNIVERSE_CACHE["data"] is not None:
        factions_db = _UNIVERSE_CACHE["data"].get("factions")
    if factions_db and fid in factions_db:
        f_info = factions_db[fid]
        nm = f_info.get("name") or fid.capitalize()
        sn = f_info.get("shortname") or ""
        return f"{nm} ({sn})" if sn and sn.lower() != nm.lower() else nm
    return fid.capitalize()


def resolve_display_rgba(color_mode, owner_faction="ownerless", source_ext="basegame", factions_db=None):
    mode = (color_mode or "FACTION").upper()
    if mode == "SOURCE":
        return get_source_color(source_ext)
    if mode == "UNIFORM":
        return (0.30, 0.56, 0.86, 1.0)
    return get_faction_color(owner_faction, factions_db=factions_db)


def offset_to_half_row(col, row):
    col = int(col)
    row = int(row)
    return 2 * row + (col & 1)


def half_row_to_offset_row(col, half_row):
    col = int(col)
    half_row = int(half_row)
    return (half_row - (col & 1)) // 2


def offset_to_x4_xz(col, row):
    hr = offset_to_half_row(col, row)
    return int(col) * X4_HEX_STEP_X, hr * X4_HEX_HALF_STEP_Z


def offset_to_blender_xy(col, row):
    hr = offset_to_half_row(col, row)
    return float(col) * BL_HEX_STEP_X, float(hr) * BL_HEX_HALF_STEP_Z


def x4_xz_to_offset(x4_x, x4_z):
    return blender_xy_to_offset(float(x4_x) * MAP_SCALE, float(x4_z) * MAP_SCALE)


def blender_xy_to_offset(bx, by):
    fq = float(bx) / BL_HEX_STEP_X
    fr = (float(by) / BL_HEX_HALF_STEP_Z - fq) * 0.5
    fs = -fq - fr

    rq = round(fq)
    rr = round(fr)
    rs = round(fs)

    dq = abs(rq - fq)
    dr = abs(rr - fr)
    ds = abs(rs - fs)

    if dq > dr and dq > ds:
        rq = -rr - rs
    elif dr > ds:
        rr = -rq - rs

    col = int(rq)
    half_row = int(2 * rr + rq)
    row = half_row_to_offset_row(col, half_row)
    return col, row


def hex_ring_vertices_2d(cx, cy, radius):
    verts = []
    for i in range(6):
        ang = math.radians(i * 60.0)
        verts.append((cx + math.cos(ang) * radius, cy + math.sin(ang) * radius))
    return verts


def calculate_sector_hex_layout(sectors_data):
    num = len(sectors_data)
    if num == 0:
        return [], 1.0
    if num == 1:
        return [(0.0, 0.0)], 1.0

    X_FULL, X_HALF, Y_STEP = 463.125, 231.562, 401.078
    SLOT_OFFSETS = {
        "CENTER":       (0.0, 0.0),
        "RIGHT":        (X_FULL, 0.0),
        "LEFT":         (-X_FULL, 0.0),
        "TOP_RIGHT":    (X_HALF, Y_STEP),
        "TOP_LEFT":     (-X_HALF, Y_STEP),
        "BOTTOM_RIGHT": (X_HALF, -Y_STEP),
        "BOTTOM_LEFT":  (-X_HALF, -Y_STEP),
    }

    if num == 2:
        s0, s1 = sectors_data[0], sectors_data[1]
        dx = float(s1.get("raw_x", 0.0)) - float(s0.get("raw_x", 0.0))
        dy = float(s1.get("raw_y", 0.0)) - float(s0.get("raw_y", 0.0))

        if dx > 10.0:
            if dy >= -10.0:
                pos_s0, pos_s1 = SLOT_OFFSETS["BOTTOM_LEFT"], SLOT_OFFSETS["TOP_RIGHT"]
            else:
                pos_s0, pos_s1 = SLOT_OFFSETS["TOP_LEFT"], SLOT_OFFSETS["BOTTOM_RIGHT"]
        else:
            if dy > 10.0:
                pos_s0, pos_s1 = SLOT_OFFSETS["BOTTOM_RIGHT"], SLOT_OFFSETS["TOP_LEFT"]
            else:
                pos_s0, pos_s1 = SLOT_OFFSETS["TOP_RIGHT"], SLOT_OFFSETS["BOTTOM_LEFT"]

        return [pos_s0, pos_s1], 0.5

    elif num == 3:
        avg_x = sum(float(s.get("raw_x", 0.0)) for s in sectors_data) / 3.0
        avg_y = sum(float(s.get("raw_y", 0.0)) for s in sectors_data) / 3.0
        angles = [
            math.degrees(math.atan2(float(s.get("raw_y", 0.0)) - avg_y, float(s.get("raw_x", 0.0)) - avg_x))
            for s in sectors_data
        ]

        pat_A = {"LEFT": 180, "TOP_RIGHT": 60, "BOTTOM_RIGHT": -60}
        pat_B = {"RIGHT": 0, "TOP_LEFT": 120, "BOTTOM_LEFT": -120}

        def ang_diff(a1, a2):
            diff = abs(a1 - a2) % 360
            return diff if diff <= 180 else 360 - diff

        best_error, best_assignment = float("inf"), {}
        for pat_dict in (pat_A, pat_B):
            slots, slot_angles = list(pat_dict.keys()), list(pat_dict.values())
            for perm in itertools.permutations((0, 1, 2)):
                error = sum(ang_diff(angles[i], slot_angles[perm[i]]) for i in range(3))
                if error < best_error:
                    best_error = error
                    best_assignment = {id(sectors_data[i]): SLOT_OFFSETS[slots[perm[i]]] for i in range(3)}
        return [best_assignment[id(s)] for s in sectors_data], 0.5

    else:
        avg_x = sum(float(s.get("raw_x", 0.0)) for s in sectors_data) / num
        avg_y = sum(float(s.get("raw_y", 0.0)) for s in sectors_data) / num
        final_positions = []
        for s in sectors_data:
            dx = float(s.get("raw_x", 0.0)) - avg_x
            dy = float(s.get("raw_y", 0.0)) - avg_y
            deg = math.degrees(math.atan2(dy, dx))
            if -30 <= deg < 30:
                slot = "RIGHT"
            elif 30 <= deg < 90:
                slot = "TOP_RIGHT"
            elif 90 <= deg < 150:
                slot = "TOP_LEFT"
            elif deg >= 150 or deg <= -150:
                slot = "LEFT"
            elif -150 < deg < -90:
                slot = "BOTTOM_LEFT"
            else:
                slot = "BOTTOM_RIGHT"
            final_positions.append(SLOT_OFFSETS[slot])

        gx = sum(p[0] for p in final_positions) / num
        gy = sum(p[1] for p in final_positions) / num
        return [(p[0] - gx, p[1] - gy) for p in final_positions], 0.5


def _load_t_pages(sources):
    locale = ""
    if bpy is not None:
        try:
            locale = (bpy.app.translations.locale or "").lower()
        except Exception:
            locale = ""

    order = ["0001.xml", "0001-l044.xml", "0001-l049.xml"] if locale.startswith("de") else ["0001.xml", "0001-l049.xml", "0001-l044.xml"]
    pages = {}

    for _, base_dir in sources:
        t_dir = os.path.join(base_dir, "t")
        if not os.path.isdir(t_dir):
            continue
        try:
            dir_entries = {fn.lower(): fn for fn in os.listdir(t_dir)}
        except OSError:
            continue

        chosen_files = []
        for cand in order:
            actual = dir_entries.get(cand.lower())
            if actual:
                chosen_files.append(os.path.join(t_dir, actual))
        if not chosen_files:
            for fn_l in sorted(dir_entries.keys()):
                if fn_l.startswith("0001") and fn_l.endswith(".xml"):
                    chosen_files.append(os.path.join(t_dir, dir_entries[fn_l]))
                    break

        for chosen in chosen_files:
            try:
                root = ET.parse(chosen).getroot()
                for page in root.findall(".//page"):
                    pid = (page.get("id") or "").strip()
                    if not pid:
                        continue
                    pdict = pages.setdefault(pid, {})
                    for t_el in page.findall(".//t"):
                        tid = (t_el.get("id") or "").strip()
                        if tid and t_el.text is not None:
                            pdict[tid] = t_el.text
            except Exception:
                pass

    return pages


_COMMENT_PARENS_RE = re.compile(r"\([^()]*\)")
_TREF_RE = re.compile(r"\{\s*(\d+)\s*,\s*(\d+)\s*\}")


def parse_first_tref(raw_text):
    if not raw_text:
        return 0, 0
    m = _TREF_RE.search(str(raw_text))
    if not m:
        return 0, 0
    return int(m.group(1)), int(m.group(2))


def _compute_vfs_rel_path(src_name, src_dir, filepath, root_path=""):
    if not filepath:
        return ""
    norm_fp = os.path.abspath(filepath)
    if root_path:
        norm_root = os.path.abspath(root_path)
        try:
            rel_r = os.path.relpath(norm_fp, norm_root)
            if not rel_r.startswith(".."):
                return rel_r.replace("\\", "/")
        except ValueError:
            pass

    if src_dir:
        norm_sd = os.path.abspath(src_dir)
        try:
            rel_s = os.path.relpath(norm_fp, norm_sd).replace("\\", "/")
            if not rel_s.startswith(".."):
                if (src_name or "").lower() in ("basegame", "base_game", ""):
                    return rel_s
                if rel_s.lower().startswith("extensions/"):
                    return rel_s
                ext_folder = os.path.basename(os.path.normpath(src_name or norm_sd))
                return f"extensions/{ext_folder}/{rel_s}"
        except ValueError:
            pass
    return os.path.basename(norm_fp)


def resolve_x4_text(raw_text, pages, depth=0):
    if not raw_text or depth > 6:
        return (raw_text or "").strip()

    fallback_comment = ""
    m_fb = re.search(r"\(([^()]+)\)", raw_text)
    if m_fb:
        fallback_comment = m_fb.group(1).strip()

    cleaned = re.sub(r"\\?\([^()]*\\?\)", "", raw_text)

    unresolved = False

    def _sub(m):
        nonlocal unresolved
        pg, tid = m.group(1), m.group(2)
        val = pages.get(pg, {}).get(tid)
        if val is not None:
            return resolve_x4_text(val, pages, depth + 1)
        unresolved = True
        return ""

    out = _TREF_RE.sub(_sub, cleaned).strip()
    out = re.sub(r"\s{2,}", " ", out)
    if not out and unresolved:
        return fallback_comment or ""
    return out or raw_text.strip()


def _load_mapdefaults(sources, pages, root_path=""):
    info = {}

    def _parse_dataset(ds, vfs_rel="", is_diff=False, src_name=""):
        macro_exact = (ds.get("macro") or "").strip()
        macro = macro_exact.lower()
        if not macro:
            return
        eff_vfs_rel = (vfs_rel if (vfs_rel and not is_diff) else "libraries/mapdefaults.xml")
        entry = info.setdefault(macro, {
            "macro_exact": macro_exact,
            "name": "",
            "raw_name": "",
            "description": "",
            "raw_description": "",
            "has_ident": False,
            "has_desc_attr": False,
            "vfs_rel": eff_vfs_rel,
            "owner_ext": src_name or "basegame",
            "sunlight": "",
            "economy": "",
            "security": "",
        })
        if not is_diff and macro_exact:
            entry["macro_exact"] = macro_exact
            if vfs_rel:
                entry["vfs_rel"] = vfs_rel
        ident = ds.find(".//identification")
        if ident is not None:
            entry["has_ident"] = True
            if ident.get("name"):
                entry["raw_name"] = ident.get("name")
                entry["name"] = resolve_x4_text(ident.get("name"), pages)
            if ident.get("description") is not None:
                entry["has_desc_attr"] = True
                entry["raw_description"] = ident.get("description")
                entry["description"] = resolve_x4_text(ident.get("description"), pages)
        area = ds.find(".//area")
        if area is not None:
            for k in ("sunlight", "economy", "security"):
                if area.get(k) is not None:
                    entry[k] = area.get(k)

    for src_name, base_dir in sources:
        md_path = os.path.join(base_dir, "libraries", "mapdefaults.xml")
        if not os.path.isfile(md_path):
            continue
        vfs_rel = _compute_vfs_rel_path(src_name, base_dir, md_path, root_path=root_path)
        try:
            root = ET.parse(md_path).getroot()
            is_diff_doc = (root.tag.lower() == "diff")
            for ds in root.findall(".//dataset"):
                _parse_dataset(ds, vfs_rel=vfs_rel, is_diff=is_diff_doc, src_name=src_name)
            if is_diff_doc:
                for op in root:
                    if not isinstance(op.tag, str) or op.tag.lower() not in ("replace", "add"):
                        continue
                    sel = op.get("sel") or ""
                    m_mac = re.search(r"dataset\[@macro=['\"]([^'\"]+)['\"]\]", sel, re.IGNORECASE)
                    if not m_mac:
                        continue
                    t_entry = info.get(m_mac.group(1).lower())
                    if not t_entry:
                        continue
                    op_tag = op.tag.lower()
                    if op_tag == "replace":
                        if sel.endswith("/@name") and op.text:
                            t_entry["raw_name"] = op.text.strip()
                            t_entry["name"] = resolve_x4_text(t_entry["raw_name"], pages)
                        elif sel.endswith("/@description") and op.text is not None:
                            t_entry["has_desc_attr"] = True
                            t_entry["raw_description"] = op.text.strip()
                            t_entry["description"] = resolve_x4_text(t_entry["raw_description"], pages)
                    elif op_tag == "add":
                        if (op.get("type") or "").strip() == "@description" and op.text is not None:
                            t_entry["has_desc_attr"] = True
                            t_entry["raw_description"] = op.text.strip()
                            t_entry["description"] = resolve_x4_text(t_entry["raw_description"], pages)
                        else:
                            ident_sub = op.find(".//identification")
                            if ident_sub is None and isinstance(op.tag, str) and len(op) and isinstance(op[0].tag, str) and op[0].tag.lower() == "identification":
                                ident_sub = op[0]
                            if ident_sub is not None:
                                t_entry["has_ident"] = True
                                if ident_sub.get("name"):
                                    t_entry["raw_name"] = ident_sub.get("name")
                                    t_entry["name"] = resolve_x4_text(t_entry["raw_name"], pages)
                                if ident_sub.get("description") is not None:
                                    t_entry["has_desc_attr"] = True
                                    t_entry["raw_description"] = ident_sub.get("description")
                                    t_entry["description"] = resolve_x4_text(t_entry["raw_description"], pages)
        except Exception:
            pass

    return info


def _load_factions_and_colors(sources, pages):
    raw_colors = dict(DEFAULT_FACTION_SRGB)
    mappings = {}

    for _, base_dir in sources:
        c_fp = _find_case_insensitive_subdir(base_dir, ("libraries", "colors.xml"))
        if not c_fp or not os.path.isfile(c_fp):
            continue
        try:
            c_root = ET.parse(c_fp).getroot()
            for col_el in c_root.findall(".//color"):
                cid = (col_el.get("id") or "").strip().lower()
                if cid and col_el.get("r") is not None:
                    raw_colors[cid] = (
                        int(float(col_el.get("r", 160))),
                        int(float(col_el.get("g", 160))),
                        int(float(col_el.get("b", 160))),
                    )
            for map_el in c_root.findall(".//mapping"):
                mid = (map_el.get("id") or "").strip().lower()
                mref = (map_el.get("ref") or "").strip().lower()
                if mid and mref:
                    mappings[mid] = mref
        except Exception:
            pass

    def _resolve_color_ref(ref_id):
        cur = (ref_id or "").strip().lower()
        for _ in range(5):
            if cur in raw_colors:
                return raw_colors[cur]
            if cur in mappings:
                cur = mappings[cur]
            else:
                break
        return raw_colors.get(cur)

    factions = OrderedDict()
    r_own, g_own, b_own = DEFAULT_FACTION_SRGB["ownerless"]
    factions["ownerless"] = {
        "id": "ownerless",
        "name": "Neutral / Ownerless",
        "shortname": "---",
        "tags": set(),
        "claimspace": False,
        "srgb": (r_own, g_own, b_own),
        "rgba": srgb_tuple_to_linear_rgba(r_own, g_own, b_own, 1.0),
    }

    def _apply_color_elem(f_entry, col_el):
        if col_el is None:
            return
        if col_el.get("r") is not None:
            srgb = (
                int(float(col_el.get("r", 160))),
                int(float(col_el.get("g", 160))),
                int(float(col_el.get("b", 160))),
            )
            f_entry["srgb"] = srgb
            f_entry["rgba"] = srgb_tuple_to_linear_rgba(*srgb, 1.0)
        elif col_el.get("ref"):
            resolved = _resolve_color_ref(col_el.get("ref"))
            if resolved is not None:
                f_entry["srgb"] = resolved
                f_entry["rgba"] = srgb_tuple_to_linear_rgba(*resolved, 1.0)

    def _parse_faction_elem(f_el):
        fid = (f_el.get("id") or "").strip().lower()
        if not fid:
            return
        def_srgb = DEFAULT_FACTION_SRGB.get(fid, (150, 154, 160))
        entry = factions.setdefault(fid, {
            "id": fid,
            "name": fid.capitalize(),
            "shortname": "",
            "tags": set(),
            "claimspace": False,
            "srgb": def_srgb,
            "rgba": srgb_tuple_to_linear_rgba(*def_srgb, 1.0),
        })
        if f_el.get("name"):
            entry["name"] = resolve_x4_text(f_el.get("name"), pages)
        if f_el.get("shortname"):
            entry["shortname"] = resolve_x4_text(f_el.get("shortname"), pages)
        if f_el.get("tags") is not None:
            tags_set = set(f_el.get("tags", "").lower().split())
            entry["tags"] = tags_set
            entry["claimspace"] = ("claimspace" in tags_set and fid != "player")
        _apply_color_elem(entry, f_el.find("color"))

    for _, base_dir in sources:
        f_fp = _find_case_insensitive_subdir(base_dir, ("libraries", "factions.xml"))
        if not f_fp or not os.path.isfile(f_fp):
            continue
        try:
            f_root = ET.parse(f_fp).getroot()
            for f_el in f_root.findall(".//faction"):
                _parse_faction_elem(f_el)
            if f_root.tag.lower() == "diff":
                for op in f_root:
                    if op.tag.lower() in ("replace", "add"):
                        sel = op.get("sel") or ""
                        m_fid = re.search(r"faction\[@id=['\"]([^'\"]+)['\"]\]", sel, re.IGNORECASE)
                        if m_fid and m_fid.group(1).lower() in factions:
                            target_f = factions[m_fid.group(1).lower()]
                            col_child = op.find("color")
                            if col_child is not None:
                                _apply_color_elem(target_f, col_child)
        except Exception:
            pass

    return factions


def _resolve_sector_and_cluster_owners(sources, factions, sector_macros, cluster_macros, clusters):
    zone_to_sector = {}
    for s_low, s_entry in sector_macros.items():
        for z_data in s_entry["zones"].values():
            zone_to_sector[z_data["macro_ref"].lower()] = s_low

    stations_db = OrderedDict()

    def _upsert_station(st_el):
        sid = (st_el.get("id") or "").strip()
        if not sid:
            sid = f"_anon_{len(stations_db)}"
        if (st_el.get("active") or "true").strip().lower() == "false":
            stations_db.pop(sid.lower(), None)
            return
        owner = (st_el.get("owner") or "").strip().lower()
        if not owner or owner == "player":
            return
        loc = st_el.find("location")
        if loc is None:
            return
        l_cls = (loc.get("class") or "").strip().lower()
        l_mac = (loc.get("macro") or "").strip().lower()
        if not l_mac:
            return

        stype = (st_el.get("type") or "").strip().lower()
        sel_el = st_el.find(".//select")
        stags = (sel_el.get("tags") or "").lower() if sel_el is not None else ""
        st_sub = st_el.find("station")
        smacro = (st_sub.get("macro") or "").lower() if st_sub is not None else ""

        haystack = f"{sid.lower()} {stype} {stags} {smacro}"
        is_admin = any(
            kw in haystack
            for kw in ("defence", "shipyard", "wharf", "equipmentdock", "tradestation", "tradingstation", "piratebase", "headquarters", "torus")
        )
        stations_db[sid.lower()] = {
            "owner": owner,
            "loc_class": l_cls,
            "loc_macro": l_mac,
            "weight": 25 if is_admin else 1,
        }

    for _, base_dir in sources:
        g_fp = _find_case_insensitive_subdir(base_dir, ("libraries", "god.xml"))
        if not g_fp or not os.path.isfile(g_fp):
            continue
        try:
            g_root = ET.parse(g_fp).getroot()
            if g_root.tag.lower() != "diff":
                for st_el in g_root.findall(".//stations/station") or g_root.findall(".//station"):
                    _upsert_station(st_el)
            else:
                for op in g_root:
                    op_tag = op.tag.lower()
                    if op_tag == "remove":
                        sel = op.get("sel") or ""
                        m_sid = re.search(r"station\[@id=['\"]([^'\"]+)['\"]\]", sel, re.IGNORECASE)
                        if m_sid:
                            stations_db.pop(m_sid.group(1).lower(), None)
                    elif op_tag in ("add", "replace"):
                        for st_el in op.findall(".//station"):
                            _upsert_station(st_el)
        except Exception:
            pass

    sector_votes = {}
    cluster_direct_votes = {}

    for st in stations_db.values():
        owner = st["owner"]
        f_info = factions.get(owner)
        if not f_info or not f_info.get("claimspace"):
            continue
        l_cls = st["loc_class"]
        l_mac = st["loc_macro"]
        w = st["weight"]

        if l_cls == "cluster":
            d = cluster_direct_votes.setdefault(l_mac, {})
            d[owner] = d.get(owner, 0) + w
            continue

        sec_m = ""
        if l_cls == "sector":
            sec_m = l_mac
        elif l_cls == "zone":
            sec_m = zone_to_sector.get(l_mac, "")
            if not sec_m:
                m_sec = re.search(r"(cluster_[a-z0-9_]+_sector\d+)", l_mac, re.IGNORECASE)
                if m_sec:
                    sec_m = f"{m_sec.group(1).lower()}_macro"
        if sec_m:
            d = sector_votes.setdefault(sec_m, {})
            d[owner] = d.get(owner, 0) + w

    for c_m_low, cm in cluster_macros.items():
        agg_votes = dict(cluster_direct_votes.get(c_m_low, {}))
        for sec in cm["sectors"].values():
            s_m_low = sec["macro_ref"].lower()
            sv = sector_votes.get(s_m_low)
            if sv:
                s_owner = max(sv.items(), key=lambda kv: kv[1])[0]
                for k_ow, v_wt in sv.items():
                    agg_votes[k_ow] = agg_votes.get(k_ow, 0) + v_wt
            else:
                s_owner = "ownerless"
            sec["owner_faction"] = s_owner
            sec["owner_name"] = get_faction_display_name(s_owner, factions_db=factions)

        c_owner = max(agg_votes.items(), key=lambda kv: kv[1])[0] if agg_votes else "ownerless"
        cm["owner_faction"] = c_owner
        cm["owner_name"] = get_faction_display_name(c_owner, factions_db=factions)

    for c_info in clusters.values():
        cm = cluster_macros.get(c_info["macro_ref"].lower())
        c_owner = cm.get("owner_faction", "ownerless") if cm else "ownerless"
        c_info["owner_faction"] = c_owner
        c_info["owner_name"] = get_faction_display_name(c_owner, factions_db=factions)


def _find_case_insensitive_subdir(base_dir, rel_parts):
    cur = base_dir
    for part in rel_parts:
        if not os.path.isdir(cur):
            return ""
        direct = os.path.join(cur, part)
        if os.path.exists(direct):
            cur = direct
            continue
        part_low = part.lower()
        matched = ""
        try:
            for entry in os.listdir(cur):
                if entry.lower() == part_low:
                    matched = os.path.join(cur, entry)
                    break
        except OSError:
            return ""
        if not matched:
            return ""
        cur = matched
    return cur


def _infer_universe_rel_parts(galaxy_filepath=""):
    if galaxy_filepath:
        try:
            p = Path(os.path.abspath(galaxy_filepath))
            parts = list(p.parent.parts)
            for idx in range(len(parts) - 1, -1, -1):
                if parts[idx].lower() == "maps" and idx + 1 < len(parts):
                    return ("maps", parts[idx + 1])
        except Exception:
            pass
    return ("maps", "xu_ep2_universe")


def resolve_root_path(context=None, galaxy_filepath=""):
    ctx = context or (bpy.context if bpy is not None else None)
    scene = getattr(ctx, "scene", None) if ctx else None

    if galaxy_filepath and os.path.isfile(galaxy_filepath):
        inferred = x4_mod_paths.infer_x4_root_path(
            galaxy_filepath,
            current_root_path=getattr(scene, "x4_current_root_path", "") if scene else "",
            context=ctx,
        )
        if inferred and os.path.isdir(inferred):
            return inferred

    if scene is not None:
        for attr in ("x4_current_root_path", "x4_root_dir"):
            val = getattr(scene, attr, "")
            if val and os.path.isdir(val):
                return os.path.normpath(val)
        cs_props = getattr(scene, "x4cs_props", None)
        if cs_props and getattr(cs_props, "root_path", "") and os.path.isdir(cs_props.root_path):
            return os.path.normpath(cs_props.root_path)

    fb = x4_mod_paths._find_fallback_unpacked_x4_root(context=ctx)
    if fb and os.path.isdir(fb):
        return fb
    return ""


def _extract_attr_name_from_sel(sel, tag_hint=None):
    if not sel:
        return ""
    if tag_hint:
        m = re.search(rf"{tag_hint}\[@name=['\"]([^'\"]+)['\"]\]", sel, re.IGNORECASE)
        if m:
            return m.group(1)
    matches = re.findall(r"@name=['\"]([^'\"]+)['\"]", sel)
    return matches[-1] if matches else ""


def _safe_elem_float(elem, attr_name, default=0.0):
    if elem is None:
        return float(default)
    raw = elem.get(attr_name)
    if raw is None or str(raw).strip() == "":
        return float(default)
    try:
        return float(raw)
    except (TypeError, ValueError):
        return float(default)


def _parse_pos_xyz(parent_elem):
    pos = parent_elem.find(".//position")
    if pos is None:
        if isinstance(parent_elem.tag, str) and parent_elem.tag.lower() == "position":
            pos = parent_elem
        else:
            return 0.0, 0.0, 0.0
    return (
        _safe_elem_float(pos, "x", 0.0),
        _safe_elem_float(pos, "y", 0.0),
        _safe_elem_float(pos, "z", 0.0),
    )


def _parse_quat_wxyz(parent_elem):
    rot = parent_elem.find(".//quaternion")
    if rot is None:
        if isinstance(parent_elem.tag, str) and parent_elem.tag.lower() == "quaternion":
            rot = parent_elem
        else:
            return (1.0, 0.0, 0.0, 0.0), False
    qw = _safe_elem_float(rot, "qw", 1.0)
    qx = _safe_elem_float(rot, "qx", 0.0)
    qy = _safe_elem_float(rot, "qy", 0.0)
    qz = _safe_elem_float(rot, "qz", 0.0)
    norm = math.sqrt(qw * qw + qx * qx + qy * qy + qz * qz)
    if norm > 1e-9:
        qw, qx, qy, qz = qw / norm, qx / norm, qy / norm, qz / norm
    else:
        qw, qx, qy, qz = 1.0, 0.0, 0.0, 0.0
    return (qw, qx, qy, qz), True


def _compute_yaw_from_wxyz(qw, qx, qy, qz):
    if mathutils is not None:
        q_x4 = mathutils.Quaternion((qw, qx, qy, qz))
        dir_x4 = q_x4 @ mathutils.Vector((0.0, 0.0, 1.0))
        return math.atan2(-dir_x4.x, dir_x4.z)
    vx = 2.0 * (qx * qz + qw * qy)
    vz = 1.0 - 2.0 * (qx * qx + qy * qy)
    return math.atan2(-vx, vz)


def _compute_yaw_from_quat_elem(rot_elem):
    if rot_elem is None:
        return 0.0
    (qw, qx, qy, qz), _ = _parse_quat_wxyz(rot_elem)
    return _compute_yaw_from_wxyz(qw, qx, qy, qz)


def load_universe_data(root_path="", galaxy_filepath="", context=None, force_reload=False, exclude_mod_dir=""):
    root_path = root_path or resolve_root_path(context=context, galaxy_filepath=galaxy_filepath)
    if not root_path or not os.path.isdir(root_path):
        return None

    rel_parts = _infer_universe_rel_parts(galaxy_filepath)
    mod_loc_dirs = x4_mod_paths.get_mod_locations(context=context, existing_only=True)
    mod_loc_ids = set()
    mod_loc_norm_paths = set()
    for md in mod_loc_dirs:
        mod_loc_ids.update(x4_mod_paths.get_extension_ids(md))
        mod_loc_norm_paths.add(os.path.normcase(os.path.abspath(md)))

    base_sources = [("basegame", os.path.normpath(root_path))]
    for ext_name, ext_dir in x4_mod_paths.get_extension_dirs(root_path, context=context, xml_path=galaxy_filepath):
        if exclude_mod_dir and is_same_mod_target(exclude_mod_dir, ext_name, source_dir=ext_dir):
            continue
        norm_ed = os.path.normcase(os.path.abspath(ext_dir))
        if norm_ed not in mod_loc_norm_paths:
            ed_ids = x4_mod_paths.get_extension_ids(ext_dir)
            if ed_ids & mod_loc_ids:
                continue
        base_sources.append((ext_name, ext_dir))

    sources = []
    for src_name, src_dir in base_sources:
        sources.append((src_name, src_dir))
        if src_name != "basegame":
            nested_ext_root = _find_case_insensitive_subdir(src_dir, ("extensions",))
            if nested_ext_root and os.path.isdir(nested_ext_root):
                try:
                    for sub_entry in sorted(os.listdir(nested_ext_root)):
                        sub_full = os.path.join(nested_ext_root, sub_entry)
                        if os.path.isdir(sub_full):
                            sources.append((src_name, sub_full))
                except OSError:
                    pass

    tracked_files = []
    for src_name, src_dir in sources:
        u_dir = _find_case_insensitive_subdir(src_dir, rel_parts)
        if u_dir and os.path.isdir(u_dir):
            try:
                for fn in sorted(os.listdir(u_dir)):
                    if fn.lower().endswith(".xml"):
                        fp = os.path.join(u_dir, fn)
                        try:
                            tracked_files.append((os.path.normcase(fp), os.path.getmtime(fp)))
                        except OSError:
                            pass
            except OSError:
                pass
        t_sub_dir = _find_case_insensitive_subdir(src_dir, ("t",))
        if t_sub_dir and os.path.isdir(t_sub_dir):
            try:
                for fn in sorted(os.listdir(t_sub_dir)):
                    if fn.lower().startswith("0001") and fn.lower().endswith(".xml"):
                        fp = os.path.join(t_sub_dir, fn)
                        try:
                            tracked_files.append((os.path.normcase(fp), os.path.getmtime(fp)))
                        except OSError:
                            pass
            except OSError:
                pass
        for sub in (
            ("index", "macros.xml"),
            ("libraries", "mapdefaults.xml"),
            ("libraries", "colors.xml"),
            ("libraries", "factions.xml"),
            ("libraries", "god.xml"),
        ):
            fp = _find_case_insensitive_subdir(src_dir, sub)
            if fp and os.path.isfile(fp):
                try:
                    tracked_files.append((os.path.normcase(fp), os.path.getmtime(fp)))
                except OSError:
                    pass

    sig = (os.path.normcase(root_path), rel_parts, tuple(tracked_files))
    if not exclude_mod_dir and not force_reload and _UNIVERSE_CACHE["sig"] == sig and _UNIVERSE_CACHE["data"] is not None:
        return _UNIVERSE_CACHE["data"]

    t_pages = _load_t_pages(sources)
    mapdefaults = _load_mapdefaults(sources, t_pages, root_path=root_path)
    factions = _load_factions_and_colors(sources, t_pages)

    exact_macros = {}
    wildcard_macros = []
    for src_name, src_dir in sources:
        idx_fp = _find_case_insensitive_subdir(src_dir, ("index", "macros.xml"))
        if not idx_fp or not os.path.isfile(idx_fp):
            continue
        try:
            idx_root = ET.parse(idx_fp).getroot()
            if idx_root.tag.lower() == "diff":
                for op in idx_root:
                    op_tag = op.tag.lower()
                    if op_tag in ("add", "replace"):
                        for entry in op.findall(".//entry"):
                            en, ev = entry.get("name"), entry.get("value")
                            if en and ev:
                                en_l = en.lower()
                                if "*" in en_l or "?" in en_l:
                                    wildcard_macros.append((en_l, ev, src_name, src_dir))
                                else:
                                    exact_macros[en_l] = (ev, src_name, src_dir)
                    elif op_tag == "remove":
                        rem_name = _extract_attr_name_from_sel(op.get("sel", ""), "entry").lower()
                        if rem_name:
                            exact_macros.pop(rem_name, None)
            else:
                for entry in idx_root.findall(".//entry"):
                    en, ev = entry.get("name"), entry.get("value")
                    if en and ev:
                        en_l = en.lower()
                        if "*" in en_l or "?" in en_l:
                            wildcard_macros.append((en_l, ev, src_name, src_dir))
                        else:
                            exact_macros[en_l] = (ev, src_name, src_dir)
        except Exception as e:
            print(f"WARNING: Failed reading {idx_fp}: {e}")

    excl_prefix = (
        os.path.normcase(os.path.abspath(exclude_mod_dir)).rstrip(os.sep) + os.sep
        if exclude_mod_dir
        else ""
    )

    def _is_inside_excluded_mod(fp):
        if not excl_prefix or not fp:
            return False
        norm_f = os.path.normcase(os.path.abspath(fp))
        return norm_f == excl_prefix[:-1] or norm_f.startswith(excl_prefix)

    def _resolve_indexed_xml(macro_name):
        m_low = (macro_name or "").lower()
        cand_tuple = exact_macros.get(m_low)
        if not cand_tuple:
            for pat, ev, s_name, s_dir in reversed(wildcard_macros):
                if fnmatch.fnmatch(m_low, pat):
                    cand_tuple = (ev, s_name, s_dir)
                    break
        if not cand_tuple:
            return ""
        ev, _, s_dir = cand_tuple
        found = x4_mod_paths.resolve_existing_file(ev, root_path=root_path, extensions=(".xml", ""), context=context)
        if found and not _is_inside_excluded_mod(found):
            return found
        rel_ev = ev.replace("\\", os.sep).replace("/", os.sep).lstrip(os.sep)
        for base_cand in (s_dir, root_path):
            if not base_cand:
                continue
            for ext_sfx in (".xml", ""):
                direct = os.path.join(base_cand, rel_ev + ext_sfx)
                if os.path.isfile(direct) and not _is_inside_excluded_mod(direct):
                    return direct
        return ""

    galaxy_files = []
    cluster_files = []
    sector_files = []
    zone_files = []
    seen_cluster_fp = set()
    seen_sector_fp = set()
    seen_zone_fp = set()

    def _add_unique(lst, seen_set, src_name, fp):
        if not fp or not os.path.isfile(fp) or _is_inside_excluded_mod(fp):
            return
        k = os.path.normcase(os.path.abspath(fp))
        if k not in seen_set:
            seen_set.add(k)
            lst.append((src_name, fp))

    for src_name, src_dir in sources:
        u_dir = _find_case_insensitive_subdir(src_dir, rel_parts)
        if not u_dir or not os.path.isdir(u_dir):
            continue
        for fn in sorted(os.listdir(u_dir)):
            fn_l = fn.lower()
            if not fn_l.endswith(".xml"):
                continue
            fp = os.path.join(u_dir, fn)
            if fn_l == "galaxy.xml":
                galaxy_files.append((src_name, fp))
            elif "cluster" in fn_l:
                _add_unique(cluster_files, seen_cluster_fp, src_name, fp)
            elif "sector" in fn_l:
                _add_unique(sector_files, seen_sector_fp, src_name, fp)
            elif "zone" in fn_l and "highway" not in fn_l:
                _add_unique(zone_files, seen_zone_fp, src_name, fp)

    if galaxy_filepath and os.path.isfile(galaxy_filepath):
        norm_gf = os.path.normcase(os.path.abspath(galaxy_filepath))
        if all(os.path.normcase(os.path.abspath(p)) != norm_gf for _, p in galaxy_files):
            galaxy_files.append(("custom", galaxy_filepath))

    src_dir_by_name = {}
    for s_nm, s_dr in base_sources:
        src_dir_by_name.setdefault(s_nm, s_dr)

    universe_macro = "XU_EP2_universe_macro"
    universe_name = "XU_EP2_universe"
    clusters = OrderedDict()
    gate_links = OrderedDict()

    def _upsert_cluster_conn(conn_el, src_name, xml_fp):
        cname = (conn_el.get("name") or "").strip()
        if not cname:
            return
        macro_el = conn_el.find("macro")
        m_ref = (macro_el.get("ref") or "").strip() if macro_el is not None else ""
        has_offset = any(isinstance(ch.tag, str) and ch.tag.lower() == "offset" for ch in conn_el)
        x, y, z = _parse_pos_xyz(conn_el)
        col, row = x4_xz_to_offset(x, z)
        hr = offset_to_half_row(col, row)
        cid = re.sub(r"_connection$", "", cname, flags=re.IGNORECASE)
        md = mapdefaults.get(m_ref.lower(), {})
        clusters[cname.lower()] = {
            "conn_name": cname,
            "cluster_id": cid,
            "macro_ref": m_ref,
            "x": x,
            "y": y,
            "z": z,
            "col": col,
            "row": row,
            "half_row": hr,
            "has_offset": bool(has_offset),
            "source_ext": src_name,
            "source_dir": src_dir_by_name.get(src_name, "") if src_name != "basegame" else "",
            "xml_path": xml_fp,
            "ingame_name": md.get("name", ""),
            "description": md.get("description", ""),
        }

    def _upsert_gate_link(conn_el, src_name):
        cname = (conn_el.get("name") or "").strip()
        src_p = (conn_el.get("path") or "").strip()
        m_el = conn_el.find("macro")
        dst_p = (m_el.get("path") or "").strip() if m_el is not None else ""
        if not src_p or not dst_p:
            return
        key = (cname or f"{src_p}->{dst_p}").lower()
        gate_links[key] = {
            "conn_name": cname or key,
            "src_path": src_p,
            "dest_path": dst_p,
            "source_ext": src_name,
        }

    for src_name, g_fp in galaxy_files:
        try:
            g_root = ET.parse(g_fp).getroot()
        except Exception as e:
            print(f"WARNING: Error parsing galaxy XML {g_fp}: {e}")
            continue

        if g_root.tag.lower() != "diff":
            g_macro = g_root.find(".//macro[@class='galaxy']")
            if g_macro is not None and g_macro.get("name"):
                universe_macro = g_macro.get("name")
                universe_name = re.sub(r"_macro$", "", universe_macro, flags=re.IGNORECASE)
            for conn in g_root.findall(".//connection"):
                ref = (conn.get("ref") or "").lower()
                if ref == "clusters":
                    _upsert_cluster_conn(conn, src_name, g_fp)
                elif ref == "destination":
                    _upsert_gate_link(conn, src_name)
        else:
            for op in g_root:
                op_tag = op.tag.lower()
                sel = op.get("sel", "")
                if op_tag == "remove":
                    target_name = _extract_attr_name_from_sel(sel, "connection").lower()
                    if target_name:
                        clusters.pop(target_name, None)
                        gate_links.pop(target_name, None)
                elif op_tag == "replace":
                    target_name = _extract_attr_name_from_sel(sel, "connection").lower()
                    pos_child = op.find(".//position")
                    if target_name in clusters and pos_child is not None and op.find(".//connection") is None:
                        nx, ny, nz = _parse_pos_xyz(op)
                        ncol, nrow = x4_xz_to_offset(nx, nz)
                        clusters[target_name].update({
                            "x": nx, "y": ny, "z": nz,
                            "col": ncol, "row": nrow,
                            "half_row": offset_to_half_row(ncol, nrow),
                            "has_offset": True,
                        })
                    for conn in op.findall(".//connection"):
                        ref = (conn.get("ref") or "").lower()
                        if ref == "clusters":
                            _upsert_cluster_conn(conn, src_name, g_fp)
                        elif ref == "destination":
                            _upsert_gate_link(conn, src_name)
                elif op_tag == "add":
                    target_name = _extract_attr_name_from_sel(sel, "connection").lower()
                    pos_child = op.find(".//position")
                    if target_name in clusters and pos_child is not None and op.find(".//connection") is None:
                        nx, ny, nz = _parse_pos_xyz(op)
                        ncol, nrow = x4_xz_to_offset(nx, nz)
                        clusters[target_name].update({
                            "x": nx, "y": ny, "z": nz,
                            "col": ncol, "row": nrow,
                            "half_row": offset_to_half_row(ncol, nrow),
                            "has_offset": True,
                        })
                    for conn in op.findall(".//connection"):
                        ref = (conn.get("ref") or "").lower()
                        if ref == "clusters":
                            _upsert_cluster_conn(conn, src_name, g_fp)
                        elif ref == "destination":
                            _upsert_gate_link(conn, src_name)

    for c_info in clusters.values():
        m_ref = c_info["macro_ref"]
        if m_ref:
            idx_xml = _resolve_indexed_xml(m_ref)
            if idx_xml:
                _add_unique(cluster_files, seen_cluster_fp, c_info["source_ext"], idx_xml)

    cluster_macros = {}

    def _extract_cluster_children(parent_el, c_entry):
        for conn in parent_el.findall("./connections/connection") or parent_el.findall(".//connection"):
            ref = (conn.get("ref") or "").lower()
            cname = (conn.get("name") or "").strip()
            if ref == "sectors":
                m_el = conn.find("macro")
                if m_el is None or not m_el.get("ref"):
                    continue
                s_mref = m_el.get("ref").strip()
                s_has_off = any(isinstance(ch.tag, str) and ch.tag.lower() == "offset" for ch in conn)
                sx, sy, sz = _parse_pos_xyz(conn)
                s_id = re.sub(r"_macro$", "", s_mref, flags=re.IGNORECASE)
                s_md = mapdefaults.get(s_mref.lower(), {})
                sn_pg, sn_id = parse_first_tref(s_md.get("raw_name", ""))
                sd_pg, sd_id = parse_first_tref(s_md.get("raw_description", ""))
                c_entry["sectors"][(cname or s_mref).lower()] = {
                    "conn_name": cname or f"{s_id}_connection",
                    "sector_id": s_id,
                    "macro_ref": s_mref,
                    "x": sx,
                    "y": sy,
                    "z": sz,
                    "has_offset": bool(s_has_off),
                    "ingame_name": s_md.get("name", ""),
                    "description": s_md.get("description", ""),
                    "t_name_page": sn_pg,
                    "t_name_id": sn_id,
                    "t_desc_page": sd_pg,
                    "t_desc_id": sd_id,
                    "md_vfs_rel": s_md.get("vfs_rel", "libraries/mapdefaults.xml"),
                    "md_macro_exact": s_md.get("macro_exact") or s_mref,
                    "md_has_ident": bool(s_md.get("has_ident", False)),
                    "md_has_desc_attr": bool(s_md.get("has_desc_attr", False)),
                }
            elif ref == "sechighways":
                m_el = conn.find("macro")
                if m_el is None:
                    continue
                ep = m_el.find(".//connection[@ref='entrypoint']/macro")
                xp = m_el.find(".//connection[@ref='exitpoint']/macro")
                ep_path = (ep.get("path") or "").strip() if ep is not None else ""
                xp_path = (xp.get("path") or "").strip() if xp is not None else ""
                if ep_path and xp_path:
                    c_entry["sechighways"][(cname or f"sh_{len(c_entry['sechighways'])}").lower()] = {
                        "conn_name": cname,
                        "macro_ref": m_el.get("ref", ""),
                        "entry_path": ep_path,
                        "exit_path": xp_path,
                    }
            elif ref == "content":
                comp_el = conn.find(".//component")
                if comp_el is not None and comp_el.get("ref"):
                    c_entry["environment_ref"] = comp_el.get("ref").strip()

    for src_name, c_fp in cluster_files:
        try:
            c_root = ET.parse(c_fp).getroot()
        except Exception as e:
            print(f"WARNING: Error parsing cluster XML {c_fp}: {e}")
            continue

        c_vfs_rel = _compute_vfs_rel_path(src_name, src_dir_by_name.get(src_name, ""), c_fp, root_path=root_path)
        is_c_diff = (c_root.tag.lower() == "diff")

        for macro_el in c_root.findall(".//macro[@class='cluster']"):
            m_name = (macro_el.get("name") or "").strip()
            if not m_name:
                continue
            c_entry = cluster_macros.setdefault(m_name.lower(), {
                "macro_name": m_name,
                "source_ext": src_name,
                "xml_path": c_fp,
                "vfs_rel": c_vfs_rel or "maps/xu_ep2_universe/clusters.xml",
                "environment_ref": "",
                "sectors": OrderedDict(),
                "sechighways": OrderedDict(),
            })
            if not is_c_diff:
                c_entry["macro_name"] = m_name
                if c_vfs_rel:
                    c_entry["vfs_rel"] = c_vfs_rel
            _extract_cluster_children(macro_el, c_entry)

        if is_c_diff:
            for op in c_root:
                if not isinstance(op.tag, str):
                    continue
                op_tag = op.tag.lower()
                sel = op.get("sel", "")
                m_target = _extract_attr_name_from_sel(sel, "macro").lower()
                if op_tag == "replace" and m_target in cluster_macros and sel.endswith("/@ref") and "content" in sel:
                    if (op.text or "").strip():
                        cluster_macros[m_target]["environment_ref"] = op.text.strip()
                elif op_tag in ("add", "replace") and m_target in cluster_macros:
                    c_target = _extract_attr_name_from_sel(sel, "connection").lower()
                    pos_child = op.find(".//position")
                    if c_target and c_target in cluster_macros[m_target]["sectors"] and pos_child is not None and op.find(".//connection") is None:
                        sx, sy, sz = _parse_pos_xyz(op)
                        cluster_macros[m_target]["sectors"][c_target].update({
                            "x": sx,
                            "y": sy,
                            "z": sz,
                            "has_offset": True,
                        })
                    _extract_cluster_children(op, cluster_macros[m_target])
                elif op_tag == "remove" and m_target in cluster_macros:
                    c_target = _extract_attr_name_from_sel(sel, "connection").lower()
                    if c_target:
                        cluster_macros[m_target]["sectors"].pop(c_target, None)
                        cluster_macros[m_target]["sechighways"].pop(c_target, None)

    for cm in cluster_macros.values():
        for sec in cm["sectors"].values():
            idx_s = _resolve_indexed_xml(sec["macro_ref"])
            if idx_s:
                _add_unique(sector_files, seen_sector_fp, cm["source_ext"], idx_s)

    sector_macros = {}

    def _extract_sector_zones(parent_el, s_entry):
        for conn in parent_el.findall(".//connection[@ref='zones']"):
            z_m_el = conn.find(".//macro")
            if z_m_el is None or not z_m_el.get("ref"):
                continue
            z_mref = z_m_el.get("ref").strip()
            z_has_off = any(isinstance(ch.tag, str) and ch.tag.lower() == "offset" for ch in conn)
            zx, zy, zz = _parse_pos_xyz(conn)
            cname = (conn.get("name") or z_mref).strip()
            s_entry["zones"][cname.lower()] = {
                "conn_name": cname,
                "zone_id": re.sub(r"_connection$", "", cname, flags=re.IGNORECASE),
                "macro_ref": z_mref,
                "x": zx,
                "y": zy,
                "z": zz,
                "has_offset": bool(z_has_off),
            }

    for src_name, s_fp in sector_files:
        try:
            s_root = ET.parse(s_fp).getroot()
        except Exception:
            continue

        s_vfs_rel = _compute_vfs_rel_path(src_name, src_dir_by_name.get(src_name, ""), s_fp, root_path=root_path)
        is_s_diff = isinstance(s_root.tag, str) and s_root.tag.lower() == "diff"

        for macro_el in s_root.findall(".//macro[@class='sector']"):
            s_name = (macro_el.get("name") or "").strip()
            if not s_name:
                continue
            s_entry = sector_macros.setdefault(s_name.lower(), {
                "macro_name": s_name,
                "source_ext": src_name,
                "xml_path": s_fp,
                "vfs_rel": s_vfs_rel or "maps/xu_ep2_universe/sectors.xml",
                "zones": OrderedDict(),
            })
            if not is_s_diff:
                s_entry["macro_name"] = s_name
                s_entry["source_ext"] = src_name
                s_entry["xml_path"] = s_fp
                if s_vfs_rel:
                    s_entry["vfs_rel"] = s_vfs_rel
            _extract_sector_zones(macro_el, s_entry)

        if is_s_diff:
            for op in s_root:
                if not isinstance(op.tag, str):
                    continue
                op_tag = op.tag.lower()
                sel = op.get("sel", "")
                s_target = _extract_attr_name_from_sel(sel, "macro").lower()
                if op_tag in ("add", "replace") and s_target in sector_macros:
                    c_target = _extract_attr_name_from_sel(sel, "connection").lower()
                    if c_target and c_target in sector_macros[s_target]["zones"] and op.find(".//connection") is None:
                        pos_sub = op.find(".//position")
                        if pos_sub is not None or (isinstance(op.tag, str) and sel.strip().rstrip("/").lower().endswith("/offset/position")):
                            zx, zy, zz = _parse_pos_xyz(op)
                            sector_macros[s_target]["zones"][c_target].update({
                                "x": zx,
                                "y": zy,
                                "z": zz,
                                "has_offset": True,
                            })
                    _extract_sector_zones(op, sector_macros[s_target])
                elif op_tag == "remove" and s_target in sector_macros:
                    c_target = _extract_attr_name_from_sel(sel, "connection").lower()
                    if c_target:
                        sector_macros[s_target]["zones"].pop(c_target, None)

    for sm_entry in sector_macros.values():
        for z_inf in sm_entry["zones"].values():
            idx_z = _resolve_indexed_xml(z_inf["macro_ref"])
            if idx_z:
                _add_unique(zone_files, seen_zone_fp, sm_entry.get("source_ext", "basegame"), idx_z)

    zone_macros = {}

    def _extract_zone_children(parent_el, z_entry):
        for conn in parent_el.findall(".//connection"):
            ref = (conn.get("ref") or "").strip()
            ref_l = ref.lower()
            cname = (conn.get("name") or "").strip()
            if ref_l == "gates":
                g_has_off = any(isinstance(ch.tag, str) and ch.tag.lower() == "offset" for ch in conn)
                gx, gy, gz = _parse_pos_xyz(conn)
                (qw, qx, qy, qz), g_has_quat = _parse_quat_wxyz(conn)
                yaw = _compute_yaw_from_wxyz(qw, qx, qy, qz)
                m_el = conn.find("macro")
                g_macro = (m_el.get("ref") or "").strip() if m_el is not None else ""
                z_entry["gates"][(cname or f"gate_{len(z_entry['gates'])}").lower()] = {
                    "conn_name": cname,
                    "gate_id": re.sub(r"_connection$", "", cname, flags=re.IGNORECASE) if cname else "Gate",
                    "macro_ref": g_macro,
                    "x": gx,
                    "y": gy,
                    "z": gz,
                    "qw": qw,
                    "qx": qx,
                    "qy": qy,
                    "qz": qz,
                    "yaw": yaw,
                    "has_offset": bool(g_has_off),
                    "has_quat": bool(g_has_quat),
                }
            elif ref_l.endswith("_gate") and "shcon" in ref_l:
                gx, gy, gz = _parse_pos_xyz(conn)
                z_entry["sh_gates"][ref_l] = {
                    "ref": ref,
                    "x": gx,
                    "y": gy,
                    "z": gz,
                }

    for src_name, z_fp in zone_files:
        try:
            z_root = ET.parse(z_fp).getroot()
        except Exception:
            continue

        z_vfs_rel = _compute_vfs_rel_path(src_name, src_dir_by_name.get(src_name, ""), z_fp, root_path=root_path)
        is_z_diff = isinstance(z_root.tag, str) and z_root.tag.lower() == "diff"

        for macro_el in z_root.findall(".//macro[@class='zone']"):
            z_name = (macro_el.get("name") or "").strip()
            if not z_name:
                continue
            z_entry = zone_macros.setdefault(z_name.lower(), {
                "macro_name": z_name,
                "source_ext": src_name,
                "xml_path": z_fp,
                "vfs_rel": z_vfs_rel or "maps/xu_ep2_universe/zones.xml",
                "gates": OrderedDict(),
                "sh_gates": OrderedDict(),
            })
            if not is_z_diff:
                z_entry["macro_name"] = z_name
                z_entry["source_ext"] = src_name
                z_entry["xml_path"] = z_fp
                if z_vfs_rel:
                    z_entry["vfs_rel"] = z_vfs_rel
            _extract_zone_children(macro_el, z_entry)

        if is_z_diff:
            for op in z_root:
                if not isinstance(op.tag, str):
                    continue
                op_tag = op.tag.lower()
                sel = op.get("sel", "")
                z_target = _extract_attr_name_from_sel(sel, "macro").lower()
                if op_tag in ("add", "replace") and z_target in zone_macros:
                    c_target = _extract_attr_name_from_sel(sel, "connection").lower()
                    if c_target and c_target in zone_macros[z_target]["gates"] and op.find(".//connection") is None:
                        g_item = zone_macros[z_target]["gates"][c_target]
                        sel_clean = sel.strip().rstrip("/").lower()
                        if sel_clean.endswith("/macro/@ref") and (op.text or "").strip():
                            g_item["macro_ref"] = op.text.strip()
                        else:
                            has_off_el = op.find(".//offset") is not None or sel_clean.endswith("/offset")
                            pos_sub = op.find(".//position")
                            quat_sub = op.find(".//quaternion")
                            if pos_sub is not None:
                                gx, gy, gz = _parse_pos_xyz(op)
                                g_item.update({"x": gx, "y": gy, "z": gz, "has_offset": True})
                            elif has_off_el and quat_sub is None:
                                g_item.update({"x": 0.0, "y": 0.0, "z": 0.0, "has_offset": True})
                            if quat_sub is not None:
                                (qw, qx, qy, qz), _ = _parse_quat_wxyz(op)
                                g_item.update({
                                    "qw": qw, "qx": qx, "qy": qy, "qz": qz,
                                    "yaw": _compute_yaw_from_wxyz(qw, qx, qy, qz),
                                    "has_offset": True,
                                    "has_quat": True,
                                })
                            elif has_off_el and sel_clean.endswith("/offset") and quat_sub is None and pos_sub is not None:
                                g_item.update({
                                    "qw": 1.0, "qx": 0.0, "qy": 0.0, "qz": 0.0,
                                    "yaw": 0.0,
                                    "has_quat": False,
                                })
                    _extract_zone_children(op, zone_macros[z_target])
                elif op_tag == "remove" and z_target in zone_macros:
                    c_target = _extract_attr_name_from_sel(sel, "connection").lower()
                    if c_target:
                        zone_macros[z_target]["gates"].pop(c_target, None)

    _resolve_sector_and_cluster_owners(sources, factions, sector_macros, cluster_macros, clusters)

    occupied_cells = {}
    for c_info in clusters.values():
        occupied_cells[(c_info["col"], c_info["row"])] = c_info

    for c_info in clusters.values():
        m_low = c_info["macro_ref"].lower()
        cm = cluster_macros.get(m_low, {})
        md_c = mapdefaults.get(m_low, {})
        md_eff = md_c

        if not c_info["ingame_name"] and cm and cm.get("sectors"):
            first_sec = next(iter(cm["sectors"].values()))
            if first_sec.get("ingame_name"):
                c_info["ingame_name"] = first_sec["ingame_name"]
                sec_md = mapdefaults.get(first_sec["macro_ref"].lower(), {})
                if sec_md and not md_c.get("raw_name"):
                    md_eff = sec_md

        if not c_info.get("description") and md_eff.get("description"):
            c_info["description"] = md_eff["description"]

        n_pg, n_id = parse_first_tref(md_eff.get("raw_name", ""))
        d_pg, d_id = parse_first_tref(md_eff.get("raw_description", ""))

        c_info["environment_ref"] = cm.get("environment_ref", "") or c_info["cluster_id"]
        c_info["cluster_vfs_rel"] = cm.get("vfs_rel", "maps/xu_ep2_universe/clusters.xml")
        c_info["cluster_macro_exact"] = cm.get("macro_name") or c_info["macro_ref"]
        c_info["md_vfs_rel"] = md_eff.get("vfs_rel", "libraries/mapdefaults.xml")
        c_info["md_macro_exact"] = md_eff.get("macro_exact") or c_info["macro_ref"]
        c_info["md_has_ident"] = bool(md_eff.get("has_ident", False))
        c_info["md_has_desc_attr"] = bool(md_eff.get("has_desc_attr", False))
        c_info["t_name_page"] = n_pg
        c_info["t_name_id"] = n_id
        c_info["t_desc_page"] = d_pg
        c_info["t_desc_id"] = d_id

    data = {
        "root_path": root_path,
        "universe_rel_parts": rel_parts,
        "universe_macro": universe_macro,
        "universe_name": universe_name,
        "sources": sources,
        "clusters": clusters,
        "occupied_cells": occupied_cells,
        "gate_links": gate_links,
        "cluster_macros": cluster_macros,
        "sector_macros": sector_macros,
        "zone_macros": zone_macros,
        "mapdefaults": mapdefaults,
        "factions": factions,
        "t_pages": t_pages,
    }
    if not exclude_mod_dir:
        _UNIVERSE_CACHE["sig"] = sig
        _UNIVERSE_CACHE["data"] = data
    return data


def get_cached_or_scene_occupied_cells(context=None):
    cells = {}
    ctx = context or (bpy.context if bpy is not None else None)

    if bpy is not None and ctx is not None and getattr(ctx, "scene", None) is not None:
        scene_clusters = [
            obj for obj in ctx.scene.objects
            if obj.get("x4_type") == "cluster" or (obj.type == 'MESH' and obj.data and obj.data.name == "X4_Hex_Icon")
        ]
        if scene_clusters:
            for obj in scene_clusters:
                if "x4_hex_col" in obj and "x4_hex_row" in obj:
                    col = int(obj["x4_hex_col"])
                    row = int(obj["x4_hex_row"])
                else:
                    col, row = blender_xy_to_offset(obj.location.x, obj.location.y)
                x4_x, x4_z = offset_to_x4_xz(col, row)
                cells[(col, row)] = {
                    "conn_name": obj.get("x4_connection", f"{obj.name}_connection"),
                    "cluster_id": obj.get("x4_cluster_id", obj.name),
                    "macro_ref": obj.get("x4_macro", f"{obj.name}_macro"),
                    "x": x4_x,
                    "y": 0.0,
                    "z": x4_z,
                    "col": col,
                    "row": row,
                    "half_row": offset_to_half_row(col, row),
                    "source_ext": obj.get("x4_source_ext", "scene"),
                    "owner_faction": obj.get("x4_owner_faction", "ownerless"),
                    "owner_name": obj.get("x4_owner_name", "Neutral / Ownerless"),
                    "ingame_name": obj.get("x4_ingame_name", ""),
                    "obj_name": obj.name,
                }
            return cells

    u_data = _UNIVERSE_CACHE["data"]
    if u_data is not None:
        cells.update(u_data.get("occupied_cells", {}))
    return cells


def apply_map_object_color(obj, is_sector=False, color_mode="FACTION", factions_db=None):
    if obj is None:
        return
    mode = (color_mode or "FACTION").upper()
    owner_fac = obj.get("x4_owner_faction", "ownerless")
    src_ext = obj.get("x4_source_ext", "basegame")
    rgba = resolve_display_rgba(mode, owner_faction=owner_fac, source_ext=src_ext, factions_db=factions_db)
    mat_suffix = owner_fac if mode == "FACTION" else (src_ext if mode == "SOURCE" else "uniform")
    mat_suffix = re.sub(r"[^A-Za-z0-9_\-]", "_", str(mat_suffix).lower())

    if is_sector:
        sec_rgba = (rgba[0] * 0.65, rgba[1] * 0.65, rgba[2] * 0.65, 0.30)
        obj.color = sec_rgba
        mat = get_or_create_map_material(
            f"X4_SectorMat_{mode}_{mat_suffix}",
            sec_rgba,
            alpha=0.30,
            emission_strength=0.25,
        )
        assign_single_material(obj, mat)
    else:
        obj.color = rgba
        mat = get_or_create_map_material(
            f"X4_ClusterMat_{mode}_{mat_suffix}",
            rgba,
            alpha=1.0,
            emission_strength=0.95,
        )
        assign_single_material(obj, mat)


def recolor_scene_map_objects(scene, color_mode="FACTION"):
    if scene is None:
        return
    u_data = _UNIVERSE_CACHE.get("data")
    factions_db = u_data.get("factions") if u_data else None
    for obj in scene.objects:
        otype = obj.get("x4_type", "")
        if otype == "cluster":
            apply_map_object_color(obj, is_sector=False, color_mode=color_mode, factions_db=factions_db)
        elif otype == "sector":
            apply_map_object_color(obj, is_sector=True, color_mode=color_mode, factions_db=factions_db)


def normalize_source_collection_name(raw_source_ext):
    raw = (raw_source_ext or "basegame").strip()
    return "basegame" if raw.lower() in ("base_game", "basegame", "") else raw


def _find_or_create_collection_ci(desired_name):
    col = bpy.data.collections.get(desired_name)
    if col is not None:
        return col
    low = desired_name.lower()
    for existing in bpy.data.collections:
        if existing.name.lower() == low:
            existing.name = desired_name
            return existing
    return bpy.data.collections.new(desired_name)


def get_or_create_source_subcollections(master_col, raw_source_ext, create_clusters=True, create_connections=True):
    ext_name = normalize_source_collection_name(raw_source_ext)
    ext_col = _find_or_create_collection_ci(ext_name)
    if master_col is not None:
        if ext_col.name not in master_col.children:
            master_col.children.link(ext_col)
    elif bpy is not None and getattr(bpy, "context", None) and getattr(bpy.context, "scene", None):
        if ext_col.name not in bpy.context.scene.collection.children:
            bpy.context.scene.collection.children.link(ext_col)

    clusters_col = None
    connections_col = None

    if create_clusters:
        clusters_name = f"{ext_col.name}_clusters"
        clusters_col = _find_or_create_collection_ci(clusters_name)
        if clusters_col.name not in ext_col.children:
            ext_col.children.link(clusters_col)

    if create_connections:
        connections_name = f"{ext_col.name}_connections"
        connections_col = _find_or_create_collection_ci(connections_name)
        if connections_col.name not in ext_col.children:
            ext_col.children.link(connections_col)

    return ext_col, clusters_col, connections_col


def get_or_create_cluster_hex_mesh():
    mesh_name = "X4_Hex_Icon"
    if mesh_name in bpy.data.meshes:
        existing = bpy.data.meshes[mesh_name]
        if existing.polygons and existing.polygons[0].normal.z > 0.0:
            return existing
        existing.clear_geometry()
        mesh = existing
    else:
        mesh = bpy.data.meshes.new(mesh_name)
    verts, faces = [], []
    size = CLUSTER_HEX_RADIUS
    inner = size * (1.0 - CLUSTER_HEX_THICKNESS)

    for i in range(6):
        ang = math.radians(i * 60.0)
        c, s = math.cos(ang), math.sin(ang)
        verts.append((c * size, s * size, 0.0))
        verts.append((c * inner, s * inner, 0.0))
        v1, v2 = i * 2, i * 2 + 1
        v3, v4 = ((i + 1) % 6) * 2 + 1, ((i + 1) % 6) * 2
        faces.append((v1, v4, v3, v2))

    mesh.from_pydata(verts, [], faces)
    mesh.update()
    return mesh


def get_or_create_sector_hex_mesh():
    mesh_name = "X4_Sector_Hex"
    if mesh_name in bpy.data.meshes:
        return bpy.data.meshes[mesh_name]

    mesh = bpy.data.meshes.new(mesh_name)
    verts = [(0.0, 0.0, -0.2)]
    for i in range(6):
        ang = math.radians(i * 60.0)
        verts.append((math.cos(ang) * SECTOR_HEX_RADIUS, math.sin(ang) * SECTOR_HEX_RADIUS, -0.2))

    faces = [(0, i + 1, (i + 1) % 6 + 1) for i in range(6)]
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    return mesh


def get_or_create_map_material(mat_name, rgba, alpha=1.0, emission_strength=0.45):
    mat = bpy.data.materials.get(mat_name)
    if mat is None:
        mat = bpy.data.materials.new(name=mat_name)
    mat.use_nodes = True
    r, g, b = rgba[0], rgba[1], rgba[2]
    mat.diffuse_color = (r, g, b, alpha)
    if hasattr(mat, "blend_method"):
        mat.blend_method = 'BLEND' if alpha < 0.999 else 'OPAQUE'

    nt = mat.node_tree
    if nt is not None:
        nt.nodes.clear()
        out_n = nt.nodes.new("ShaderNodeOutputMaterial")
        out_n.location = (300, 0)
        if alpha < 0.999:
            bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
            bsdf.location = (0, 0)
            bsdf.inputs["Base Color"].default_value = (r, g, b, 1.0)
            if "Emission" in bsdf.inputs:
                bsdf.inputs["Emission"].default_value = (r, g, b, 1.0)
            elif "Emission Color" in bsdf.inputs:
                bsdf.inputs["Emission Color"].default_value = (r, g, b, 1.0)
            if "Emission Strength" in bsdf.inputs:
                bsdf.inputs["Emission Strength"].default_value = emission_strength
            if "Roughness" in bsdf.inputs:
                bsdf.inputs["Roughness"].default_value = 0.85
            if "Alpha" in bsdf.inputs:
                bsdf.inputs["Alpha"].default_value = alpha
            nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
        else:
            em = nt.nodes.new("ShaderNodeEmission")
            em.location = (0, 0)
            em.inputs["Color"].default_value = (r, g, b, 1.0)
            em.inputs["Strength"].default_value = max(0.8, emission_strength)
            nt.links.new(em.outputs["Emission"], out_n.inputs["Surface"])
    return mat


def assign_single_material(obj, mat):
    if obj is None or obj.data is None or not hasattr(obj.data, "materials"):
        return
    if len(obj.material_slots) == 0:
        if len(obj.data.materials) == 0:
            obj.data.materials.append(mat)
    obj.material_slots[0].link = 'OBJECT'
    obj.material_slots[0].material = mat


def set_blender_grid_visible(context, visible):
    if context is None or getattr(context, "screen", None) is None:
        return
    vis = bool(visible)
    for area in context.screen.areas:
        if area.type == 'VIEW_3D':
            for space in area.spaces:
                if space.type == 'VIEW_3D' and hasattr(space, "overlay"):
                    ov = space.overlay
                    if hasattr(ov, "show_ortho_grid"):
                        ov.show_ortho_grid = vis
                    if hasattr(ov, "show_floor"):
                        ov.show_floor = vis
                    if hasattr(ov, "show_axis_x"):
                        ov.show_axis_x = vis
                    if hasattr(ov, "show_axis_y"):
                        ov.show_axis_y = vis
                    if hasattr(ov, "show_axis_z"):
                        ov.show_axis_z = False if not vis else False


def frame_galaxy_viewport(context, hide_native_grid=True):
    if context is None or getattr(context, "screen", None) is None:
        return
    xs, ys = [], []
    for obj in context.scene.objects:
        if obj.get("x4_type") == "cluster" or (obj.type == 'MESH' and obj.data and obj.data.name == "X4_Hex_Icon"):
            xs.append(obj.location.x)
            ys.append(obj.location.y)

    if xs and ys:
        cx = (min(xs) + max(xs)) * 0.5
        cy = (min(ys) + max(ys)) * 0.5
        span = max(max(xs) - min(xs), max(ys) - min(ys), 10000.0)
        dist = max(25000.0, span * 0.95)
    else:
        cx, cy, dist = 0.0, 2598.0, 40000.0

    for area in context.screen.areas:
        if area.type == 'VIEW_3D':
            for space in area.spaces:
                if space.type == 'VIEW_3D':
                    rv3d = space.region_3d
                    space.clip_start = 10.0
                    space.clip_end = 300000.0
                    rv3d.view_perspective = 'ORTHO'
                    rv3d.view_location = (cx, cy, 0.0)
                    rv3d.view_rotation = (1.0, 0.0, 0.0, 0.0)
                    rv3d.view_distance = dist

    if hide_native_grid:
        set_blender_grid_visible(context, False)


def _indent_xml(elem, level=0):
    i = "\n" + level * "  "
    if len(elem):
        if not elem.text or not elem.text.strip():
            elem.text = i + "  "
        if not elem.tail or not elem.tail.strip():
            elem.tail = i
        for child in elem:
            _indent_xml(child, level + 1)
        if not elem[-1].tail or not elem[-1].tail.strip():
            elem[-1].tail = i
    else:
        if level and (not elem.tail or not elem.tail.strip()):
            elem.tail = i


def _parse_xml_preserving_comments(filepath):
    try:
        parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    except TypeError:
        parser = ET.XMLParser()
    return ET.parse(filepath, parser=parser)


ET.register_namespace("xsi", "http://www.w3.org/2001/XMLSchema-instance")


def _write_xml_file(root_elem, filepath):
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    _indent_xml(root_elem)
    xml_bytes = ET.tostring(root_elem, encoding="utf-8")
    with open(filepath, "wb") as f:
        f.write(b'<?xml version="1.0" encoding="utf-8"?>\n')
        f.write(xml_bytes)
        if not xml_bytes.endswith(b"\n"):
            f.write(b"\n")


def get_mod_extension_id(mod_dir):
    norm = os.path.normpath(mod_dir)
    content_fp = os.path.join(norm, "content.xml")
    if os.path.isfile(content_fp):
        try:
            cid = (ET.parse(content_fp).getroot().get("id") or "").strip()
            if cid:
                return cid
        except Exception:
            pass
    return os.path.basename(norm)


def _iter_tfile_pages(root_elem):
    if root_elem is None or not isinstance(root_elem.tag, str):
        return
    rtag = root_elem.tag.lower()
    if rtag == "language":
        for ch in root_elem:
            if isinstance(ch.tag, str) and ch.tag.lower() == "page":
                yield ch
    elif rtag == "diff":
        for op in root_elem:
            if isinstance(op.tag, str) and op.tag.lower() == "add":
                for ch in op:
                    if isinstance(ch.tag, str) and ch.tag.lower() == "page":
                        yield ch


def _list_mod_tfiles(mod_dir):
    if not mod_dir or not os.path.isdir(mod_dir):
        return []
    t_dir = _find_case_insensitive_subdir(mod_dir, ("t",))
    if not t_dir or not os.path.isdir(t_dir):
        return []
    try:
        entries = {fn.lower(): fn for fn in os.listdir(t_dir) if fn.lower().startswith("0001") and fn.lower().endswith(".xml")}
    except OSError:
        return []
    ordered = []
    seen = set()
    for pref in ("0001-l049.xml", "0001-l044.xml", "0001.xml"):
        if pref in entries:
            ordered.append(os.path.join(t_dir, entries[pref]))
            seen.add(pref)
    for fn_l in sorted(entries.keys()):
        if fn_l not in seen:
            ordered.append(os.path.join(t_dir, entries[fn_l]))
    return ordered


def inspect_mod_tfile_ids(mod_dir, preferred_page=0):
    t_files = _list_mod_tfiles(mod_dir)
    page_counts = {}
    local_pages = {}

    for fp in reversed(t_files):
        try:
            root = ET.parse(fp).getroot()
            for page_el in _iter_tfile_pages(root):
                pid_str = (page_el.get("id") or "").strip()
                if not pid_str.isdigit():
                    continue
                pid = int(pid_str)
                p_entries = local_pages.setdefault(pid, {})
                cnt = 0
                for t_el in page_el:
                    if not isinstance(t_el.tag, str) or t_el.tag.lower() != "t":
                        continue
                    tid_str = (t_el.get("id") or "").strip()
                    if tid_str.isdigit():
                        p_entries[int(tid_str)] = t_el.text or ""
                        cnt += 1
                page_counts[pid] = max(page_counts.get(pid, 0), cnt)
        except Exception:
            pass

    page_id = int(preferred_page) if preferred_page and int(preferred_page) > 0 else 0
    if page_id <= 0:
        if page_counts:
            custom_pages = [p for p in page_counts.keys() if p >= 100000]
            pool = custom_pages if custom_pages else list(page_counts.keys())
            page_id = max(pool, key=lambda p: (page_counts.get(p, 0), p))
        else:
            sibling_page = 0
            if mod_dir and os.path.isdir(mod_dir):
                norm_md = os.path.normpath(mod_dir)
                parent_dir = os.path.dirname(norm_md)
                base_prefix = os.path.basename(norm_md).split("_")[0].lower()
                if base_prefix and len(base_prefix) >= 3 and os.path.isdir(parent_dir):
                    try:
                        for sib in sorted(os.listdir(parent_dir)):
                            if sib.lower().startswith(base_prefix):
                                sib_tfiles = _list_mod_tfiles(os.path.join(parent_dir, sib))
                                for sfp in sib_tfiles:
                                    sroot = ET.parse(sfp).getroot()
                                    for spg in _iter_tfile_pages(sroot):
                                        spid = (spg.get("id") or "").strip()
                                        if spid.isdigit() and int(spid) >= 100000:
                                            sibling_page = int(spid)
                                            break
                                    if sibling_page:
                                        break
                            if sibling_page:
                                break
                    except Exception:
                        pass
            page_id = sibling_page or 990001

    local_entries = dict(local_pages.get(page_id, {}))
    used_ids = set(local_entries.keys())

    u_data = _UNIVERSE_CACHE.get("data")
    if u_data and u_data.get("t_pages"):
        global_page = u_data["t_pages"].get(str(page_id), {})
        for k_str in global_page.keys():
            if str(k_str).isdigit():
                used_ids.add(int(k_str))

    ids_20k = [i for i in used_ids if 20000 <= i < 30000]
    if ids_20k:
        cand = ((max(ids_20k) // 10) + 1) * 10
    else:
        cand = 20000

    while cand in used_ids or (cand + 1) in used_ids:
        cand += 10

    return {
        "page_id": page_id,
        "next_name_id": cand,
        "next_desc_id": cand + 1,
        "used_ids": used_ids,
        "local_entries": local_entries,
        "t_files": t_files,
    }


def _resolve_expected_mod_tfiles(mod_dir):
    t_dir = _find_case_insensitive_subdir(mod_dir, ("t",)) or os.path.join(os.path.normpath(mod_dir), "t")
    existing = _list_mod_tfiles(mod_dir)
    if not existing:
        return [
            os.path.join(t_dir, "0001-l049.xml"),
            os.path.join(t_dir, "0001.xml"),
        ]
    basenames_low = {os.path.basename(fp).lower() for fp in existing}
    result = list(existing)
    if not any(bn.startswith("0001-l") for bn in basenames_low):
        result.insert(0, os.path.join(t_dir, "0001-l049.xml"))
    if "0001.xml" not in basenames_low:
        result.append(os.path.join(t_dir, "0001.xml"))
    return result


def upsert_mod_tfile_entries(mod_dir, page_id, entries_to_write):
    if not mod_dir or int(page_id) <= 0 or not entries_to_write:
        return []

    page_id_str = str(int(page_id))
    t_files = _resolve_expected_mod_tfiles(mod_dir)

    written_t = []
    for idx_fp, fp in enumerate(t_files):
        is_primary = (idx_fp == 0)
        if os.path.isfile(fp):
            t_root = _parse_xml_preserving_comments(fp).getroot()
        else:
            t_root = ET.Element(
                "diff",
                {
                    "{http://www.w3.org/2001/XMLSchema-instance}noNamespaceSchemaLocation": "../../xmllib/diff.xsd",
                },
            )

        page_el = None
        for pg in _iter_tfile_pages(t_root):
            if (pg.get("id") or "").strip() == page_id_str:
                page_el = pg
                break

        if page_el is None:
            if t_root.tag.lower() == "language":
                page_el = ET.SubElement(t_root, "page", {"id": page_id_str, "voice": "yes"})
            else:
                add_lang = None
                for op in t_root:
                    if isinstance(op.tag, str) and op.tag.lower() == "add" and "language" in (op.get("sel") or ""):
                        add_lang = op
                        break
                if add_lang is None:
                    add_lang = ET.SubElement(t_root, "add", {"sel": "/language"})
                page_el = ET.SubElement(add_lang, "page", {"id": page_id_str, "voice": "yes"})

        for tid_int, text_val in entries_to_write:
            tid_int = int(tid_int)
            tid_str = str(tid_int)
            existing_el = None
            insert_pos = None

            children_list = list(page_el)
            last_smaller_idx = None
            first_larger_idx = None

            for c_idx, ch in enumerate(children_list):
                if not isinstance(ch.tag, str) or ch.tag.lower() != "t":
                    continue
                ch_id_str = (ch.get("id") or "").strip()
                if not ch_id_str.isdigit():
                    continue
                ch_id = int(ch_id_str)
                if ch_id == tid_int:
                    existing_el = ch
                    break
                elif ch_id < tid_int:
                    last_smaller_idx = c_idx
                elif first_larger_idx is None and ch_id > tid_int:
                    first_larger_idx = c_idx

            if existing_el is not None:
                if is_primary or not (existing_el.text or "").strip() or os.path.basename(fp).lower() == "0001.xml":
                    existing_el.text = text_val
            else:
                new_t = ET.Element("t", {"id": tid_str})
                new_t.text = text_val
                if last_smaller_idx is not None:
                    insert_pos = last_smaller_idx + 1
                elif first_larger_idx is not None:
                    insert_pos = first_larger_idx
                else:
                    insert_pos = len(children_list)
                page_el.insert(insert_pos, new_t)

        _write_xml_file(t_root, fp)
        written_t.append(fp)

    return written_t


def generate_mod_cluster_files(
    mod_dir,
    cluster_id,
    col,
    row,
    sector_count=1,
    two_sector_axis="SW_NE",
    three_sector_pattern="PAT_A",
    file_prefix="",
    environment_ref="",
    universe_macro="XU_EP2_universe_macro",
    write_index=True,
    write_mapdefaults=True,
    ingame_name="",
    description="",
    t_page_id=0,
    t_name_page=0,
    t_name_id=0,
    t_desc_page=0,
    t_desc_id=0,
    write_tfile=True,
    sunlight=1.0,
    economy=0.5,
    security=0.5,
):
    mod_dir = os.path.normpath(mod_dir)
    ext_folder_name = os.path.basename(mod_dir)
    prefix = (file_prefix or ext_folder_name).strip()
    prefix = re.sub(r"[^A-Za-z0-9_\-]", "_", prefix) or "custom"

    clean_cid = re.sub(r"(_macro|_connection)$", "", cluster_id.strip(), flags=re.IGNORECASE)
    if not clean_cid:
        return False, "Cluster ID must not be empty.", []

    c_conn_name = f"{clean_cid}_connection"
    c_macro_name = f"{clean_cid}_macro"
    env_comp_ref = (environment_ref or clean_cid).strip()
    x4_x, x4_z = offset_to_x4_xz(col, row)

    map_dir = _find_case_insensitive_subdir(mod_dir, ("maps", "xu_ep2_universe"))
    if not map_dir:
        map_dir = os.path.join(mod_dir, "maps", "xu_ep2_universe")

    written = []

    galaxy_fp = os.path.join(map_dir, "galaxy.xml")
    sel_target = f"/macros/macro[@name='{universe_macro}']/connections"
    if os.path.isfile(galaxy_fp):
        g_tree = _parse_xml_preserving_comments(galaxy_fp)
        g_root = g_tree.getroot()
    else:
        g_root = ET.Element("diff")

    parent_for_cluster = None
    replace_insert_idx = None

    if g_root.tag.lower() == "diff":
        for ch in list(g_root):
            if not _is_xml_elem(ch) or ch.tag.lower() != "add":
                continue
            for idx_c, existing in enumerate(list(ch)):
                if _is_xml_elem(existing) and existing.tag.lower() == "connection" and (existing.get("name") or "").strip().lower() == c_conn_name.lower():
                    if parent_for_cluster is None:
                        parent_for_cluster = ch
                        replace_insert_idx = idx_c
                    ch.remove(existing)
        if parent_for_cluster is None:
            for ch in g_root:
                if _is_xml_elem(ch) and ch.tag.lower() == "add" and "connections" in (ch.get("sel") or ""):
                    parent_for_cluster = ch
                    break
        if parent_for_cluster is None:
            parent_for_cluster = ET.SubElement(g_root, "add", {"sel": sel_target})
    else:
        parent_for_cluster = g_root.find(".//connections")
        if parent_for_cluster is None:
            m_el = g_root.find(".//macro[@class='galaxy']")
            if m_el is None:
                m_el = ET.SubElement(g_root, "macro", {"name": universe_macro, "class": "galaxy"})
            parent_for_cluster = ET.SubElement(m_el, "connections")
        for idx_c, existing in enumerate(list(parent_for_cluster)):
            if _is_xml_elem(existing) and existing.tag.lower() == "connection" and (existing.get("name") or "").strip().lower() == c_conn_name.lower():
                if replace_insert_idx is None:
                    replace_insert_idx = idx_c
                parent_for_cluster.remove(existing)

    c_conn_el = ET.Element("connection", {"name": c_conn_name, "ref": "clusters"})
    off_el = ET.SubElement(c_conn_el, "offset")
    ET.SubElement(off_el, "position", {"x": str(x4_x), "y": "0", "z": str(x4_z)})
    ET.SubElement(c_conn_el, "macro", {"ref": c_macro_name, "connection": "galaxy"})

    if replace_insert_idx is not None and 0 <= replace_insert_idx <= len(parent_for_cluster):
        insert_idx = replace_insert_idx
    else:
        insert_idx = len(parent_for_cluster)
        for idx, ch in enumerate(list(parent_for_cluster)):
            if _is_xml_elem(ch) and ch.tag.lower() == "connection" and (ch.get("ref") or "").lower() == "destination":
                insert_idx = idx
                break
    parent_for_cluster.insert(insert_idx, c_conn_el)
    _write_xml_file(g_root, galaxy_fp)
    written.append(galaxy_fp)

    sector_count = max(1, min(3, int(sector_count)))
    if sector_count == 1:
        sec_offsets_m = [(0, 0)]
    elif sector_count == 2:
        axis_map = {
            "SW_NE": [(0, 0), (50000000, 0)],
            "NW_SE": [(0, 0), (25000000, -50000000)],
        }
        sec_offsets_m = axis_map.get(two_sector_axis, axis_map["SW_NE"])
    else:
        if three_sector_pattern == "PAT_B":
            sec_offsets_m = [(25000000, 0), (-12500000, 21650000), (-12500000, -21650000)]
        else:
            sec_offsets_m = [(-25000000, 0), (12500000, 21650000), (12500000, -21650000)]

    clusters_fp = os.path.join(map_dir, f"{prefix}_clusters.xml")
    sectors_fp = os.path.join(map_dir, f"{prefix}_sectors.xml")
    zones_fp = os.path.join(map_dir, f"{prefix}_zones.xml")

    def _load_or_new_macros(fp):
        if os.path.isfile(fp):
            r = _parse_xml_preserving_comments(fp).getroot()
            if r.tag.lower() == "macros":
                return r
        return ET.Element("macros")

    c_macros_root = _load_or_new_macros(clusters_fp)
    s_macros_root = _load_or_new_macros(sectors_fp)
    z_macros_root = _load_or_new_macros(zones_fp)

    for ch in list(c_macros_root):
        if isinstance(ch.tag, str) and ch.tag == "macro" and (ch.get("name") or "").lower() == c_macro_name.lower():
            c_macros_root.remove(ch)

    c_macro_el = ET.SubElement(c_macros_root, "macro", {"name": c_macro_name, "class": "cluster"})
    ET.SubElement(c_macro_el, "component", {"ref": "standardcluster"})
    c_conns_el = ET.SubElement(c_macro_el, "connections")

    sector_macros_created = []
    zone_macros_created = []

    for s_idx in range(1, sector_count + 1):
        sec_base = f"{clean_cid}_Sector{s_idx:03d}"
        sec_conn_name = f"{sec_base}_connection"
        sec_macro_name = f"{sec_base}_macro"
        sector_macros_created.append((sec_base, sec_macro_name))

        s_conn_el = ET.SubElement(c_conns_el, "connection", {"name": sec_conn_name, "ref": "sectors"})
        sx_m, sz_m = sec_offsets_m[s_idx - 1]
        if sx_m != 0 or sz_m != 0:
            s_off = ET.SubElement(s_conn_el, "offset")
            ET.SubElement(s_off, "position", {"x": str(sx_m), "y": "0", "z": str(sz_m)})
        ET.SubElement(s_conn_el, "macro", {"ref": sec_macro_name, "connection": "cluster"})

        for ch in list(s_macros_root):
            if isinstance(ch.tag, str) and ch.tag == "macro" and (ch.get("name") or "").lower() == sec_macro_name.lower():
                s_macros_root.remove(ch)

        s_macro_el = ET.SubElement(s_macros_root, "macro", {"name": sec_macro_name, "class": "sector"})
        ET.SubElement(s_macro_el, "component", {"ref": "standardsector"})
        s_conns_el = ET.SubElement(s_macro_el, "connections")

        z_base = f"Zone001_{sec_base}"
        z_conn_name = f"{z_base}_connection"
        z_macro_name = f"{z_base}_macro"
        zone_macros_created.append(z_macro_name)

        z_conn_el = ET.SubElement(s_conns_el, "connection", {"name": z_conn_name, "ref": "zones"})
        z_off = ET.SubElement(z_conn_el, "offset")
        ET.SubElement(z_off, "position", {"x": "0", "y": "0", "z": "0"})
        ET.SubElement(z_conn_el, "macro", {"ref": z_macro_name, "connection": "sector"})

        for ch in list(z_macros_root):
            if isinstance(ch.tag, str) and ch.tag == "macro" and (ch.get("name") or "").lower() == z_macro_name.lower():
                z_macros_root.remove(ch)

        z_macro_el = ET.SubElement(z_macros_root, "macro", {"name": z_macro_name, "class": "zone"})
        ET.SubElement(z_macro_el, "component", {"ref": "standardzone"})
        ET.SubElement(z_macro_el, "connections")

    if env_comp_ref:
        content_conn = ET.SubElement(c_conns_el, "connection", {"ref": "content"})
        content_macro = ET.SubElement(content_conn, "macro")
        ET.SubElement(content_macro, "component", {"connection": "space", "ref": env_comp_ref})

    _write_xml_file(c_macros_root, clusters_fp)
    _write_xml_file(s_macros_root, sectors_fp)
    _write_xml_file(z_macros_root, zones_fp)
    written.extend([clusters_fp, sectors_fp, zones_fp])

    if write_index:
        rel_map_win = f"extensions\\{ext_folder_name}\\maps\\xu_ep2_universe"
        idx_macros_fp = os.path.join(mod_dir, "index", "macros.xml")
        if os.path.isfile(idx_macros_fp):
            im_root = _parse_xml_preserving_comments(idx_macros_fp).getroot()
        else:
            im_root = ET.Element("diff")

        if im_root.tag.lower() == "diff":
            im_container = next(
                (ch for ch in im_root if _is_xml_elem(ch) and ch.tag.lower() == "add"),
                None,
            )
            if im_container is None:
                im_container = ET.SubElement(im_root, "add", {"sel": "/index"})
        else:
            im_container = im_root

        existing_im_names = {
            (el.get("name") or "").lower()
            for el in im_root.findall(".//entry")
        }

        desired_macro_entries = [
            (c_macro_name, f"{rel_map_win}\\{prefix}_clusters"),
            (f"{clean_cid}_Sector*", f"{rel_map_win}\\{prefix}_sectors"),
        ]
        for zm in zone_macros_created:
            desired_macro_entries.append((zm, f"{rel_map_win}\\{prefix}_zones"))

        im_changed = False
        for parent_el in im_root.iter():
            if _is_xml_elem(parent_el):
                for ch_e in list(parent_el):
                    if _is_xml_elem(ch_e) and ch_e.tag.lower() == "entry":
                        en_l = (ch_e.get("name") or "").strip().lower()
                        if en_l == "zone*" or (en_l.startswith("zone*") and len(en_l) > 5):
                            parent_el.remove(ch_e)
                            existing_im_names.discard(en_l)
                            im_changed = True
        for e_name, e_val in desired_macro_entries:
            if e_name.lower() not in existing_im_names:
                ET.SubElement(im_container, "entry", {"name": e_name, "value": e_val})
                existing_im_names.add(e_name.lower())
                im_changed = True
        if im_changed or not os.path.isfile(idx_macros_fp):
            _write_xml_file(im_root, idx_macros_fp)
            written.append(idx_macros_fp)

        if env_comp_ref and env_comp_ref.lower() == clean_cid.lower():
            idx_comp_fp = os.path.join(mod_dir, "index", "components.xml")
            if os.path.isfile(idx_comp_fp):
                ic_root = _parse_xml_preserving_comments(idx_comp_fp).getroot()
            else:
                ic_root = ET.Element("diff")
            if ic_root.tag.lower() == "diff":
                ic_container = next(
                    (ch for ch in ic_root if _is_xml_elem(ch) and ch.tag.lower() == "add"),
                    None,
                )
                if ic_container is None:
                    ic_container = ET.SubElement(ic_root, "add", {"sel": "/index"})
            else:
                ic_container = ic_root

            covered_comp = False
            for el in ic_root.findall(".//entry"):
                pat = (el.get("name") or "").lower()
                if pat == env_comp_ref.lower() or (("*" in pat or "?" in pat) and fnmatch.fnmatch(env_comp_ref.lower(), pat)):
                    covered_comp = True
                    break
            if not covered_comp:
                comp_val = f"extensions\\{ext_folder_name}\\assets\\environments\\clusters\\{env_comp_ref}"
                ET.SubElement(ic_container, "entry", {"name": env_comp_ref, "value": comp_val})
                _write_xml_file(ic_root, idx_comp_fp)
                written.append(idx_comp_fp)

    base_page_int = int(t_page_id) if t_page_id and int(t_page_id) > 0 else 0
    name_page_int = int(t_name_page) if t_name_page and int(t_name_page) > 0 else base_page_int
    desc_page_int = int(t_desc_page) if t_desc_page and int(t_desc_page) > 0 else base_page_int
    t_name_int = int(t_name_id) if t_name_id and int(t_name_id) > 0 else 0
    t_desc_int = int(t_desc_id) if t_desc_id and int(t_desc_id) > 0 else 0

    raw_name_input = (ingame_name or "").strip()
    raw_desc_input = (description or "").strip()
    plain_cluster_name = raw_name_input or clean_cid

    u_data_cached = _UNIVERSE_CACHE.get("data")
    global_t_pages = u_data_cached.get("t_pages", {}) if u_data_cached else {}

    t_entries_by_page = {}
    sector_t_refs = []

    if name_page_int > 0 and t_name_int > 0:
        n_info = inspect_mod_tfile_ids(mod_dir, preferred_page=name_page_int)
        n_local = n_info["local_entries"]
        n_reserved = set(n_info["used_ids"])
        n_global = global_t_pages.get(str(name_page_int), {})
        md_cluster_name = f"{{{name_page_int},{t_name_int}}}"

        if raw_name_input and raw_name_input != md_cluster_name:
            t_entries_by_page.setdefault(name_page_int, []).append((t_name_int, raw_name_input))
        elif t_name_int in n_local:
            plain_cluster_name = re.sub(r"\\?\([^()]*\\?\)", "", n_local[t_name_int]).strip() or clean_cid
        elif str(t_name_int) in n_global:
            plain_cluster_name = resolve_x4_text(md_cluster_name, global_t_pages) or clean_cid
        else:
            t_entries_by_page.setdefault(name_page_int, []).append((t_name_int, clean_cid))
        n_reserved.add(t_name_int)
    else:
        n_reserved = set()
        md_cluster_name = plain_cluster_name

    if desc_page_int > 0 and t_desc_int > 0:
        d_info = inspect_mod_tfile_ids(mod_dir, preferred_page=desc_page_int)
        d_local = d_info["local_entries"]
        d_global = global_t_pages.get(str(desc_page_int), {})
        ref_desc_str = f"{{{desc_page_int},{t_desc_int}}}"

        if raw_desc_input and raw_desc_input != ref_desc_str:
            t_entries_by_page.setdefault(desc_page_int, []).append((t_desc_int, raw_desc_input))
            md_cluster_desc = ref_desc_str
            if desc_page_int == name_page_int:
                n_reserved.add(t_desc_int)
        elif t_desc_int in d_local or str(t_desc_int) in d_global or (desc_page_int != name_page_int and name_page_int > 0):
            md_cluster_desc = ref_desc_str
            if desc_page_int == name_page_int:
                n_reserved.add(t_desc_int)
        else:
            md_cluster_desc = ""
    else:
        md_cluster_desc = raw_desc_input

    roman = ("I", "II", "III")
    if name_page_int > 0 and t_name_int > 0:
        if sector_count == 1:
            sector_t_refs.append((md_cluster_name, md_cluster_desc))
        else:
            base_max = max(t_name_int, t_desc_int if desc_page_int == name_page_int else t_name_int)
            sec_cand = ((base_max // 10) + 1) * 10
            for idx in range(sector_count):
                while sec_cand in n_reserved:
                    sec_cand += 10
                n_reserved.add(sec_cand)
                sec_t_text = f"({plain_cluster_name} {roman[idx]}){{{name_page_int},{t_name_int}}} {{20402,{idx + 1}}}"
                t_entries_by_page.setdefault(name_page_int, []).append((sec_cand, sec_t_text))
                sector_t_refs.append((f"{{{name_page_int},{sec_cand}}}", md_cluster_desc))
                sec_cand += 10
    else:
        for idx in range(sector_count):
            s_disp = md_cluster_name if sector_count == 1 else f"{md_cluster_name} {roman[idx]}"
            sector_t_refs.append((s_disp, md_cluster_desc))

    if write_tfile and t_entries_by_page:
        for pg_int, pg_entries in t_entries_by_page.items():
            if pg_entries:
                written.extend(upsert_mod_tfile_entries(mod_dir, pg_int, pg_entries))
                if u_data_cached and isinstance(u_data_cached.get("t_pages"), dict):
                    pdict = u_data_cached["t_pages"].setdefault(str(pg_int), {})
                    for tid_w, txt_w in pg_entries:
                        pdict[str(tid_w)] = txt_w

    if write_mapdefaults:
        md_fp = os.path.join(mod_dir, "libraries", "mapdefaults.xml")
        if os.path.isfile(md_fp):
            md_root = _parse_xml_preserving_comments(md_fp).getroot()
        else:
            md_root = ET.Element("diff")

        if md_root.tag.lower() == "diff":
            md_container = next(
                (ch for ch in md_root if _is_xml_elem(ch) and ch.tag.lower() == "add"),
                None,
            )
            if md_container is None:
                md_container = ET.SubElement(md_root, "add", {"sel": "/defaults"})
        else:
            md_container = md_root

        def _upsert_dataset_in_container(m_name_exact, name_val, desc_val, area_vals=None):
            existing_ds = None
            for ds_cand in md_root.findall(".//dataset"):
                if (ds_cand.get("macro") or "").strip().lower() == m_name_exact.lower():
                    existing_ds = ds_cand
                    break
            if existing_ds is None:
                existing_ds = ET.SubElement(md_container, "dataset", {"macro": m_name_exact})
            props_node = _ensure_child_ci(existing_ds, "properties", dedup=True)
            ident_node = _ensure_child_ci(props_node, "identification", insert_index=0, dedup=True)
            ident_node.set("name", name_val)
            if desc_val:
                ident_node.set("description", desc_val)
            elif "description" in ident_node.attrib and not desc_val:
                del ident_node.attrib["description"]
            if area_vals is not None:
                area_node = _find_child_ci(props_node, "area")
                if area_node is None:
                    area_node = ET.SubElement(props_node, "area", area_vals)
                else:
                    for k_a, v_a in area_vals.items():
                        area_node.set(k_a, v_a)

        _upsert_dataset_in_container(
            c_macro_name,
            md_cluster_name,
            md_cluster_desc,
            area_vals={
                "sunlight": f"{sunlight:.2f}".rstrip("0").rstrip(".") or "0",
                "economy": f"{economy:.2f}".rstrip("0").rstrip(".") or "0",
                "security": f"{security:.2f}".rstrip("0").rstrip(".") or "0",
            },
        )

        for idx, (_, sec_m_name) in enumerate(sector_macros_created):
            s_disp, s_desc = sector_t_refs[idx]
            _upsert_dataset_in_container(sec_m_name, s_disp, s_desc, area_vals=None)

        _write_xml_file(md_root, md_fp)
        written.append(md_fp)

    invalidate_universe_cache(clear_data=False)
    return True, f"Cluster '{clean_cid}' written to {len(written)} XML file(s) in '{ext_folder_name}'.", written


def _is_xml_elem(node):
    return node is not None and isinstance(getattr(node, "tag", None), str)


def _find_child_ci(parent, tag_name):
    if parent is None:
        return None
    t_low = tag_name.lower()
    for ch in parent:
        if _is_xml_elem(ch) and ch.tag.lower() == t_low:
            return ch
    return None


def _ensure_child_ci(parent, tag_name, attrib=None, insert_index=None, dedup=False):
    t_low = tag_name.lower()
    matches = [ch for ch in list(parent) if _is_xml_elem(ch) and ch.tag.lower() == t_low]
    if matches:
        primary = matches[0]
        if dedup and len(matches) > 1:
            for extra in matches[1:]:
                parent.remove(extra)
        if attrib:
            for k, v in attrib.items():
                primary.set(k, v)
        return primary

    new_el = ET.Element(tag_name, dict(attrib) if attrib else {})
    if insert_index is not None and 0 <= insert_index <= len(parent):
        parent.insert(insert_index, new_el)
    else:
        parent.append(new_el)
    return new_el


def is_same_mod_target(mod_dir, source_ext, source_dir=""):
    if not mod_dir:
        return False
    mod_norm = os.path.normcase(os.path.abspath(os.path.normpath(mod_dir)))
    if source_dir:
        src_norm = os.path.normcase(os.path.abspath(os.path.normpath(source_dir)))
        if mod_norm == src_norm:
            return True

    ext_clean = (source_ext or "").strip().lower()
    if not ext_clean or ext_clean in ("basegame", "base_game") or ext_clean.startswith("ego_dlc_"):
        return False

    target_ids = x4_mod_paths.get_extension_ids(mod_dir)
    if ext_clean in target_ids:
        return True
    if source_dir and os.path.isdir(source_dir):
        src_ids = x4_mod_paths.get_extension_ids(source_dir)
        if src_ids & target_ids:
            return True
    return False


def _resolve_mod_target_vfs_file(mod_dir, vfs_rel, default_rel):
    mod_dir = os.path.normpath(mod_dir)
    rel_clean = (vfs_rel or default_rel).replace("\\", "/").lstrip("/")
    if rel_clean.lower().startswith("extensions/"):
        parts = rel_clean.split("/", 2)
        if len(parts) == 3:
            ext_seg, inner_rel = parts[1], parts[2]
            own_names = x4_mod_paths.get_extension_ids(mod_dir) | {
                os.path.basename(mod_dir).lower(),
                get_mod_extension_id(mod_dir).lower(),
            }
            if ext_seg.lower() in own_names:
                rel_clean = inner_rel
    return os.path.join(mod_dir, *rel_clean.split("/"))


def _upsert_diff_op(diff_root, tag_name, sel_value, text_value=None, child_elem=None, extra_attrs=None, match_fn=None):
    attrs = {"sel": sel_value}
    if extra_attrs:
        attrs.update(extra_attrs)

    matched_ops = []
    for ch in list(diff_root):
        if not _is_xml_elem(ch) or ch.tag.lower() != tag_name.lower():
            continue
        if match_fn is not None:
            if match_fn(ch):
                matched_ops.append(ch)
        else:
            if (ch.get("sel") or "").strip() == sel_value and (ch.get("type") or "").strip() == attrs.get("type", ""):
                matched_ops.append(ch)

    if not matched_ops:
        existing_op = ET.SubElement(diff_root, tag_name, attrs)
    else:
        existing_op = matched_ops[0]
        for dup in matched_ops[1:]:
            diff_root.remove(dup)
        for old_child in list(existing_op):
            existing_op.remove(old_child)
        if extra_attrs:
            for k, v in extra_attrs.items():
                existing_op.set(k, v)

    if child_elem is not None:
        existing_op.text = None
        existing_op.append(child_elem)
    else:
        existing_op.text = text_value if text_value is not None else ""
    return existing_op


def upsert_mod_tfile_replaces(mod_dir, replace_entries):
    if not mod_dir or not replace_entries:
        return []

    t_files = _resolve_expected_mod_tfiles(mod_dir)

    written_t = []
    for fp in t_files:
        if os.path.isfile(fp):
            t_root = _parse_xml_preserving_comments(fp).getroot()
        else:
            t_root = ET.Element(
                "diff",
                {
                    "{http://www.w3.org/2001/XMLSchema-instance}noNamespaceSchemaLocation": "../../xmllib/diff.xsd",
                },
            )

        if t_root.tag.lower() != "diff":
            for pg_int, tid_int, txt_val in replace_entries:
                pg_str, tid_str = str(int(pg_int)), str(int(tid_int))
                pg_el = next((p for p in _iter_tfile_pages(t_root) if (p.get("id") or "").strip() == pg_str), None)
                if pg_el is None:
                    pg_el = ET.SubElement(t_root, "page", {"id": pg_str, "voice": "yes"})
                t_el = next(
                    (c for c in pg_el if _is_xml_elem(c) and c.tag.lower() == "t" and (c.get("id") or "").strip() == tid_str),
                    None,
                )
                if t_el is None:
                    t_el = ET.SubElement(pg_el, "t", {"id": tid_str})
                t_el.text = txt_val
        else:
            for pg_int, tid_int, txt_val in replace_entries:
                p_s, t_s = str(int(pg_int)), str(int(tid_int))
                sel = f"/language/page[@id='{p_s}']/t[@id='{t_s}']"
                t_re = re.compile(
                    rf"page\[@id=['\"]0*{re.escape(p_s)}['\"]\]/t\[@id=['\"]0*{re.escape(t_s)}['\"]\](/text\(\)\[\d+\])?$",
                    re.IGNORECASE,
                )
                _upsert_diff_op(
                    t_root,
                    "replace",
                    sel,
                    text_value=txt_val,
                    match_fn=lambda op, rx=t_re: bool(rx.search((op.get("sel") or "").strip())),
                )

        _write_xml_file(t_root, fp)
        written_t.append(fp)

    return written_t


def _sel_targets_cluster_conn_pos(sel, conn_name):
    if not sel or not conn_name:
        return None
    s = sel.strip().rstrip("/")
    m = re.search(rf"connection\[@name=['\"]([^'\"]+)['\"]\](.*)$", s, re.IGNORECASE)
    if not m:
        return None
    if m.group(1).strip().lower() != conn_name.strip().lower():
        return None
    tail = m.group(2).strip().lower()
    if tail == "":
        return "conn_elem"
    if tail == "/offset/position":
        return "pos_elem"
    if tail == "/offset":
        return "offset_elem"
    if re.match(r"^/offset/position/@[xyz]$", tail):
        return "pos_attr"
    return None


def export_modified_cluster_diff(
    mod_dir,
    cluster_id,
    conn_name,
    cluster_macro_exact,
    cluster_vfs_rel,
    md_macro_exact,
    md_vfs_rel,
    md_has_ident,
    md_has_desc_attr,
    col,
    row,
    orig_col,
    orig_row,
    ingame_name,
    orig_ingame_name,
    t_name_page,
    t_name_id,
    orig_name_page,
    orig_name_id,
    description,
    orig_description,
    t_desc_page,
    t_desc_id,
    orig_desc_page,
    orig_desc_id,
    environment_ref,
    orig_environment_ref,
    source_ext="basegame",
    source_dir="",
    orig_has_offset=True,
    universe_macro="XU_EP2_universe_macro",
):
    mod_dir = os.path.normpath(mod_dir)
    ext_folder_name = os.path.basename(mod_dir)
    same_mod = is_same_mod_target(mod_dir, source_ext, source_dir=source_dir)
    written = []

    conn_name = (conn_name or f"{cluster_id}_connection").strip()
    conn_low = conn_name.lower()

    pos_changed = (int(col) != int(orig_col)) or (int(row) != int(orig_row))
    env_clean = (environment_ref or "").strip()
    orig_env_clean = (orig_environment_ref or "").strip()
    env_changed = bool(env_clean) and (env_clean != orig_env_clean)

    name_clean = (ingame_name or "").strip()
    orig_name_clean = (orig_ingame_name or "").strip()
    n_pg, n_id = int(t_name_page or 0), int(t_name_id or 0)
    on_pg, on_id = int(orig_name_page or 0), int(orig_name_id or 0)
    name_ref_changed = (n_pg, n_id) != (on_pg, on_id)
    name_text_changed = name_clean != orig_name_clean

    desc_clean = (description or "").strip()
    orig_desc_clean = (orig_description or "").strip()
    d_pg, d_id = int(t_desc_page or 0), int(t_desc_id or 0)
    od_pg, od_id = int(orig_desc_page or 0), int(orig_desc_id or 0)
    desc_ref_changed = (d_pg, d_id) != (od_pg, od_id)
    desc_text_changed = desc_clean != orig_desc_clean

    if pos_changed:
        x4_x, x4_z = offset_to_x4_xz(int(col), int(row))
        map_dir = _find_case_insensitive_subdir(mod_dir, ("maps", "xu_ep2_universe")) or os.path.join(mod_dir, "maps", "xu_ep2_universe")
        galaxy_fp = os.path.join(map_dir, "galaxy.xml")
        g_root = _parse_xml_preserving_comments(galaxy_fp).getroot() if os.path.isfile(galaxy_fp) else ET.Element("diff")

        owned_conns = [
            c for c in g_root.findall(".//connection")
            if _is_xml_elem(c) and (c.get("name") or "").strip().lower() == conn_low
        ]

        if owned_conns:
            primary_conn = owned_conns[0]
            if len(owned_conns) > 1:
                for parent_cand in g_root.iter():
                    if _is_xml_elem(parent_cand):
                        for extra_c in owned_conns[1:]:
                            if extra_c in list(parent_cand):
                                parent_cand.remove(extra_c)

            off_el = _ensure_child_ci(primary_conn, "offset", insert_index=0, dedup=True)
            pos_el = _ensure_child_ci(off_el, "position", dedup=True)
            pos_el.set("x", str(x4_x))
            pos_el.set("y", "0")
            pos_el.set("z", str(x4_z))

            if g_root.tag.lower() == "diff":
                for op in list(g_root):
                    if _is_xml_elem(op) and op.tag.lower() in ("replace", "add"):
                        kind = _sel_targets_cluster_conn_pos(op.get("sel", ""), conn_name)
                        if kind in ("pos_elem", "offset_elem", "pos_attr") or (kind == "conn_elem" and _find_child_ci(op, "offset") is not None):
                            g_root.remove(op)
        else:
            if g_root.tag.lower() != "diff":
                g_root = ET.Element("diff")

            elem_ops = []
            for op in list(g_root):
                if not _is_xml_elem(op) or op.tag.lower() not in ("replace", "add"):
                    continue
                kind = _sel_targets_cluster_conn_pos(op.get("sel", ""), conn_name)
                if kind == "pos_attr":
                    g_root.remove(op)
                elif kind in ("pos_elem", "offset_elem") and op.tag.lower() == "replace":
                    elem_ops.append((kind, op))
                elif kind == "conn_elem" and op.tag.lower() == "add" and _find_child_ci(op, "offset") is not None:
                    elem_ops.append(("conn_add_offset", op))

            if elem_ops:
                primary_kind, primary_op = elem_ops[0]
                for _, dup_op in elem_ops[1:]:
                    g_root.remove(dup_op)

                if primary_kind == "pos_elem":
                    for ch_old in list(primary_op):
                        primary_op.remove(ch_old)
                    primary_op.text = None
                    primary_op.append(ET.Element("position", {"x": str(x4_x), "y": "0", "z": str(x4_z)}))
                else:
                    off_el = _ensure_child_ci(primary_op, "offset", insert_index=0, dedup=True)
                    pos_el = _ensure_child_ci(off_el, "position", dedup=True)
                    pos_el.set("x", str(x4_x))
                    pos_el.set("y", "0")
                    pos_el.set("z", str(x4_z))
            else:
                if orig_has_offset:
                    sel_pos = f"/macros/macro[@name='{universe_macro}']/connections/connection[@name='{conn_name}']/offset/position"
                    pos_node = ET.Element("position", {"x": str(x4_x), "y": "0", "z": str(x4_z)})
                    _upsert_diff_op(g_root, "replace", sel_pos, child_elem=pos_node)
                else:
                    sel_conn = f"/macros/macro[@name='{universe_macro}']/connections/connection[@name='{conn_name}']"
                    off_node = ET.Element("offset")
                    ET.SubElement(off_node, "position", {"x": str(x4_x), "y": "0", "z": str(x4_z)})
                    _upsert_diff_op(g_root, "add", sel_conn, child_elem=off_node, extra_attrs={"pos": "prepend"})

        _write_xml_file(g_root, galaxy_fp)
        written.append(galaxy_fp)

    if env_changed:
        c_fp = _resolve_mod_target_vfs_file(mod_dir, cluster_vfs_rel, "maps/xu_ep2_universe/clusters.xml")
        if same_mod and not os.path.isfile(c_fp):
            map_dir_c = _find_case_insensitive_subdir(mod_dir, ("maps", "xu_ep2_universe"))
            if map_dir_c and os.path.isdir(map_dir_c):
                for fn_c in sorted(os.listdir(map_dir_c)):
                    if "cluster" in fn_c.lower() and fn_c.lower().endswith(".xml"):
                        cand_c_fp = os.path.join(map_dir_c, fn_c)
                        try:
                            r_tmp = ET.parse(cand_c_fp).getroot()
                            if any((m.get("name") or "").strip().lower() == cluster_macro_exact.lower() for m in r_tmp.findall(".//macro[@class='cluster']")):
                                c_fp = cand_c_fp
                                break
                        except Exception:
                            pass

        c_root = _parse_xml_preserving_comments(c_fp).getroot() if os.path.isfile(c_fp) else ET.Element("diff")

        updated_env_in_place = False
        for m_el in c_root.findall(".//macro[@class='cluster']"):
            if (m_el.get("name") or "").strip().lower() == cluster_macro_exact.lower():
                conns_el = _ensure_child_ci(m_el, "connections", dedup=True)
                cnt_conn = next(
                    (c for c in conns_el if _is_xml_elem(c) and c.tag.lower() == "connection" and (c.get("ref") or "").strip().lower() == "content"),
                    None,
                )
                if cnt_conn is None:
                    cnt_conn = ET.SubElement(conns_el, "connection", {"ref": "content"})
                cnt_m = _ensure_child_ci(cnt_conn, "macro", dedup=True)
                cnt_comp = _ensure_child_ci(cnt_m, "component", attrib={"connection": "space"}, dedup=True)
                cnt_comp.set("ref", env_clean)
                updated_env_in_place = True
                break

        if not updated_env_in_place:
            if c_root.tag.lower() != "diff":
                c_root = ET.Element("diff")
            sel_env = f"/macros/macro[@name='{cluster_macro_exact}']/connections/connection[@ref='content']/macro/component/@ref"
            env_re = re.compile(
                rf"macro\[@name=['\"]{re.escape(cluster_macro_exact)}['\"]\].*connection\[@ref=['\"]content['\"]\]/macro/component/@ref$",
                re.IGNORECASE,
            )
            _upsert_diff_op(
                c_root,
                "replace",
                sel_env,
                text_value=env_clean,
                match_fn=lambda op, rx=env_re: bool(rx.search((op.get("sel") or "").strip())),
            )

        _write_xml_file(c_root, c_fp)
        written.append(c_fp)

        if not re.match(r"^Cluster_\d+$", env_clean, re.IGNORECASE):
            idx_comp_fp = os.path.join(mod_dir, "index", "components.xml")
            ic_root = _parse_xml_preserving_comments(idx_comp_fp).getroot() if os.path.isfile(idx_comp_fp) else ET.Element("diff")
            covered = any(
                (el.get("name") or "").lower() == env_clean.lower()
                or (("*" in (el.get("name") or "") or "?" in (el.get("name") or "")) and fnmatch.fnmatch(env_clean.lower(), (el.get("name") or "").lower()))
                for el in ic_root.findall(".//entry")
            )
            if not covered:
                if ic_root.tag.lower() == "diff":
                    ic_cont = next((ch for ch in ic_root if _is_xml_elem(ch) and ch.tag.lower() == "add"), None)
                    if ic_cont is None:
                        ic_cont = ET.SubElement(ic_root, "add", {"sel": "/index"})
                else:
                    ic_cont = ic_root
                ET.SubElement(ic_cont, "entry", {
                    "name": env_clean,
                    "value": f"extensions\\{ext_folder_name}\\assets\\environments\\clusters\\{env_clean}",
                })
                _write_xml_file(ic_root, idx_comp_fp)
                written.append(idx_comp_fp)

    t_adds_by_page = {}
    t_replaces = []
    new_md_name_attr = None
    new_md_desc_attr = None

    u_data_cached = _UNIVERSE_CACHE.get("data")
    global_t_pages = u_data_cached.get("t_pages", {}) if u_data_cached else {}

    def _queue_t_entry(pg_val, tid_val, text_val):
        p_inf = inspect_mod_tfile_ids(mod_dir, preferred_page=pg_val)
        local_map = p_inf["local_entries"]
        glob_map = global_t_pages.get(str(pg_val), {})
        if tid_val in local_map:
            t_adds_by_page.setdefault(pg_val, []).append((tid_val, text_val))
        elif str(tid_val) in glob_map and not same_mod:
            t_replaces.append((pg_val, tid_val, text_val))
        elif pg_val < 100000 and str(tid_val) in glob_map:
            t_replaces.append((pg_val, tid_val, text_val))
        else:
            t_adds_by_page.setdefault(pg_val, []).append((tid_val, text_val))

    if name_ref_changed or name_text_changed:
        if n_pg > 0 and n_id > 0:
            ref_n = f"{{{n_pg},{n_id}}}"
            if name_ref_changed:
                new_md_name_attr = ref_n
                if name_clean and name_clean != ref_n:
                    n_inf = inspect_mod_tfile_ids(mod_dir, preferred_page=n_pg)
                    if name_text_changed or (n_id not in n_inf["local_entries"] and str(n_id) not in global_t_pages.get(str(n_pg), {})):
                        _queue_t_entry(n_pg, n_id, name_clean)
            elif name_text_changed and name_clean:
                _queue_t_entry(n_pg, n_id, name_clean)
        elif name_clean:
            new_md_name_attr = name_clean

    if desc_ref_changed or desc_text_changed:
        if d_pg > 0 and d_id > 0:
            ref_d = f"{{{d_pg},{d_id}}}"
            if desc_ref_changed:
                new_md_desc_attr = ref_d
                if desc_clean and desc_clean != ref_d:
                    d_inf = inspect_mod_tfile_ids(mod_dir, preferred_page=d_pg)
                    if desc_text_changed or (d_id not in d_inf["local_entries"] and str(d_id) not in global_t_pages.get(str(d_pg), {})):
                        _queue_t_entry(d_pg, d_id, desc_clean)
            elif desc_text_changed and desc_clean:
                _queue_t_entry(d_pg, d_id, desc_clean)
                if not md_has_desc_attr:
                    new_md_desc_attr = ref_d
        elif desc_text_changed:
            new_md_desc_attr = desc_clean

    for pg_int, entries_l in t_adds_by_page.items():
        if entries_l:
            written.extend(upsert_mod_tfile_entries(mod_dir, pg_int, entries_l))
            if u_data_cached and isinstance(u_data_cached.get("t_pages"), dict):
                pdict = u_data_cached["t_pages"].setdefault(str(pg_int), {})
                for tid_w, txt_w in entries_l:
                    pdict[str(tid_w)] = txt_w

    if t_replaces:
        written.extend(upsert_mod_tfile_replaces(mod_dir, t_replaces))
        if u_data_cached and isinstance(u_data_cached.get("t_pages"), dict):
            for pg_int, tid_int, txt_w in t_replaces:
                u_data_cached["t_pages"].setdefault(str(pg_int), {})[str(tid_int)] = txt_w

    if new_md_name_attr is not None or new_md_desc_attr is not None:
        eff_md_rel = "libraries/mapdefaults.xml" if same_mod else md_vfs_rel
        md_fp = _resolve_mod_target_vfs_file(mod_dir, eff_md_rel, "libraries/mapdefaults.xml")
        md_root = _parse_xml_preserving_comments(md_fp).getroot() if os.path.isfile(md_fp) else ET.Element("diff")

        updated_md_in_place = False
        prev_c_name_attr = None
        prev_c_desc_attr = None
        for ds_el in md_root.findall(".//dataset"):
            if (ds_el.get("macro") or "").strip().lower() == md_macro_exact.lower():
                props_el = _ensure_child_ci(ds_el, "properties", dedup=True)
                ident_el = _ensure_child_ci(props_el, "identification", insert_index=0, dedup=True)
                prev_c_name_attr = ident_el.get("name")
                prev_c_desc_attr = ident_el.get("description")
                if new_md_name_attr is not None:
                    ident_el.set("name", new_md_name_attr)
                if new_md_desc_attr is not None:
                    if new_md_desc_attr:
                        ident_el.set("description", new_md_desc_attr)
                    elif "description" in ident_el.attrib:
                        del ident_el.attrib["description"]
                updated_md_in_place = True
                break

        if updated_md_in_place and same_mod:
            sec1_macro_low = f"{cluster_id}_sector001_macro".lower()
            sec2_macro_low = f"{cluster_id}_sector002_macro".lower()
            has_sec2 = any((d.get("macro") or "").strip().lower() == sec2_macro_low for d in md_root.findall(".//dataset"))
            if not has_sec2:
                for ds_s in md_root.findall(".//dataset"):
                    if (ds_s.get("macro") or "").strip().lower() == sec1_macro_low:
                        p_s = _find_child_ci(ds_s, "properties")
                        id_s = _find_child_ci(p_s, "identification") if p_s is not None else None
                        if id_s is not None:
                            if new_md_name_attr is not None and (prev_c_name_attr is None or id_s.get("name") == prev_c_name_attr):
                                id_s.set("name", new_md_name_attr)
                            if new_md_desc_attr is not None and new_md_desc_attr and (prev_c_desc_attr is None or id_s.get("description") == prev_c_desc_attr):
                                id_s.set("description", new_md_desc_attr)
                        break

        if not updated_md_in_place:
            if md_root.tag.lower() != "diff":
                md_root = ET.Element("diff")
            mac_esc = re.escape(md_macro_exact)
            if md_has_ident:
                if new_md_name_attr is not None:
                    sel_nm = f"/defaults/dataset[@macro='{md_macro_exact}']/properties/identification/@name"
                    nm_re = re.compile(rf"dataset\[@macro=['\"]{mac_esc}['\"]\]/properties/identification/@name$", re.IGNORECASE)
                    _upsert_diff_op(
                        md_root,
                        "replace",
                        sel_nm,
                        text_value=new_md_name_attr,
                        match_fn=lambda op, rx=nm_re: bool(rx.search((op.get("sel") or "").strip())),
                    )
                if new_md_desc_attr is not None and new_md_desc_attr != "":
                    desc_rep_re = re.compile(rf"dataset\[@macro=['\"]{mac_esc}['\"]\]/properties/identification/@description$", re.IGNORECASE)
                    desc_add_re = re.compile(rf"dataset\[@macro=['\"]{mac_esc}['\"]\]/properties/identification$", re.IGNORECASE)
                    has_existing_rep = any(
                        _is_xml_elem(op) and op.tag.lower() == "replace" and desc_rep_re.search((op.get("sel") or "").strip())
                        for op in md_root
                    )
                    if md_has_desc_attr or has_existing_rep:
                        sel_ds = f"/defaults/dataset[@macro='{md_macro_exact}']/properties/identification/@description"
                        _upsert_diff_op(
                            md_root,
                            "replace",
                            sel_ds,
                            text_value=new_md_desc_attr,
                            match_fn=lambda op, rx=desc_rep_re: bool(rx.search((op.get("sel") or "").strip())),
                        )
                    else:
                        sel_id = f"/defaults/dataset[@macro='{md_macro_exact}']/properties/identification"
                        _upsert_diff_op(
                            md_root,
                            "add",
                            sel_id,
                            text_value=new_md_desc_attr,
                            extra_attrs={"type": "@description"},
                            match_fn=lambda op, rx=desc_add_re: bool(rx.search((op.get("sel") or "").strip())) and (op.get("type") or "").strip() == "@description",
                        )
            else:
                ident_attrs = {}
                if new_md_name_attr:
                    ident_attrs["name"] = new_md_name_attr
                if new_md_desc_attr:
                    ident_attrs["description"] = new_md_desc_attr
                if ident_attrs:
                    sel_pr = f"/defaults/dataset[@macro='{md_macro_exact}']/properties"
                    pr_re = re.compile(rf"dataset\[@macro=['\"]{mac_esc}['\"]\]/properties$", re.IGNORECASE)
                    _upsert_diff_op(
                        md_root,
                        "add",
                        sel_pr,
                        child_elem=ET.Element("identification", ident_attrs),
                        match_fn=lambda op, rx=pr_re: bool(rx.search((op.get("sel") or "").strip())) and _find_child_ci(op, "identification") is not None,
                    )

        _write_xml_file(md_root, md_fp)
        written.append(md_fp)

    if written:
        invalidate_universe_cache(clear_data=False)
    return True, written


def _detect_mod_cluster_file_prefix(map_dir, fallback_prefix):
    if map_dir and os.path.isdir(map_dir):
        try:
            for pat in (r"^(.+)_clusters\.xml$", r"^(.+)_sectors\.xml$", r"^(.+)_zones\.xml$"):
                for fn in sorted(os.listdir(map_dir)):
                    m = re.match(pat, fn, re.IGNORECASE)
                    if m and m.group(1).lower() not in ("dlc_boron", "dlc_pirate", "dlc_terran", "dlc_timelines", "dlc4", "dlc_mini_01", "dlc_mini_02"):
                        return m.group(1)
        except OSError:
            pass
    return fallback_prefix


def _macro_covered_in_index(idx_root, macro_name):
    m_low = (macro_name or "").strip().lower()
    if not m_low or idx_root is None:
        return False
    for el in idx_root.findall(".//entry"):
        pat = (el.get("name") or "").strip().lower()
        if not pat:
            continue
        if pat == m_low or (("*" in pat or "?" in pat) and fnmatch.fnmatch(m_low, pat)):
            return True
    return False


def _fmt_map_coord(val, decimals=4):
    v = float(val)
    if abs(v) < 1e-6:
        return "0"
    if abs(v - round(v)) < 1e-4:
        return str(int(round(v)))
    s = f"{v:.{decimals}f}".rstrip("0").rstrip(".")
    return s if s and s != "-0" else "0"


def _fmt_map_quat(val):
    v = float(val)
    if abs(v) < 1e-7:
        return "0"
    if abs(v - 1.0) < 1e-7:
        return "1"
    if abs(v + 1.0) < 1e-7:
        return "-1"
    s = f"{v:.7f}".rstrip("0").rstrip(".")
    return s if s and s != "-0" else "0"


def _quat_x4_is_identity(quat_x4):
    if not quat_x4:
        return True
    qw = float(quat_x4[0])
    return abs(abs(qw) - 1.0) <= 1e-5


def _quats_x4_match(q1, q2, dot_tol=0.99995):
    w1, x1, y1, z1 = float(q1[0]), float(q1[1]), float(q1[2]), float(q1[3])
    w2, x2, y2, z2 = float(q2[0]), float(q2[1]), float(q2[2]), float(q2[3])
    n1 = math.sqrt(w1 * w1 + x1 * x1 + y1 * y1 + z1 * z1) or 1.0
    n2 = math.sqrt(w2 * w2 + x2 * x2 + y2 * y2 + z2 * z2) or 1.0
    dot = abs((w1 * w2 + x1 * x2 + y1 * y2 + z1 * z2) / (n1 * n2))
    return dot >= dot_tol


def _pos_x4_match(p1, p2, tol_m=1.0):
    return (
        abs(float(p1[0]) - float(p2[0])) <= tol_m
        and abs(float(p1[1]) - float(p2[1])) <= tol_m
        and abs(float(p1[2]) - float(p2[2])) <= tol_m
    )


def _build_map_offset_elem(pos_x4, quat_x4=None, always_write_pos=True, force_write_quat=False):
    off_el = ET.Element("offset")
    has_p = not _pos_x4_match(pos_x4, (0.0, 0.0, 0.0), tol_m=1e-4)
    if always_write_pos or has_p:
        ET.SubElement(off_el, "position", {
            "x": _fmt_map_coord(pos_x4[0]),
            "y": _fmt_map_coord(pos_x4[1]),
            "z": _fmt_map_coord(pos_x4[2]),
        })
    if quat_x4 is not None and (force_write_quat or not _quat_x4_is_identity(quat_x4)):
        qw, qx, qy, qz = quat_x4
        ET.SubElement(off_el, "quaternion", {
            "qx": _fmt_map_quat(qx),
            "qy": _fmt_map_quat(qy),
            "qz": _fmt_map_quat(qz),
            "qw": _fmt_map_quat(qw),
        })
    return off_el


def _set_conn_offset_pos_quat(conn_el, pos_x4, quat_x4=None, always_write_pos=True, force_write_quat=False):
    off_el = _ensure_child_ci(conn_el, "offset", insert_index=0, dedup=True)
    for ch in list(off_el):
        if _is_xml_elem(ch) and ch.tag.lower() in ("position", "quaternion"):
            off_el.remove(ch)
    has_p = not _pos_x4_match(pos_x4, (0.0, 0.0, 0.0), tol_m=1e-4)
    if always_write_pos or has_p:
        ET.SubElement(off_el, "position", {
            "x": _fmt_map_coord(pos_x4[0]),
            "y": _fmt_map_coord(pos_x4[1]),
            "z": _fmt_map_coord(pos_x4[2]),
        })
    if quat_x4 is not None and (force_write_quat or not _quat_x4_is_identity(quat_x4)):
        qw, qx, qy, qz = quat_x4
        ET.SubElement(off_el, "quaternion", {
            "qx": _fmt_map_quat(qx),
            "qy": _fmt_map_quat(qy),
            "qz": _fmt_map_quat(qz),
            "qw": _fmt_map_quat(qw),
        })
    return off_el


def _is_macro_conn_offset_diff_op(op_el, macro_name, conn_name):
    if not _is_xml_elem(op_el) or op_el.tag.lower() not in ("replace", "add"):
        return False
    sel = (op_el.get("sel") or "").strip().rstrip("/")
    m_mac = re.search(r"macro\[@name=['\"]([^'\"]+)['\"]\]", sel, re.IGNORECASE)
    if m_mac and m_mac.group(1).strip().lower() != macro_name.strip().lower():
        return False
    m_con = re.search(r"connection\[@name=['\"]([^'\"]+)['\"]\](.*)$", sel, re.IGNORECASE)
    if not m_con or m_con.group(1).strip().lower() != conn_name.strip().lower():
        return False
    tail = m_con.group(2).strip().lower()
    if tail in ("/offset", "/offset/position", "/offset/quaternion"):
        return True
    if tail == "" and op_el.tag.lower() == "add" and _find_child_ci(op_el, "offset") is not None:
        return True
    return False


def _sel_targets_sector_conn_pos(sel, cluster_macro, sec_conn_name):
    if not sel or not sec_conn_name:
        return None
    s = sel.strip().rstrip("/")
    if cluster_macro:
        m_cl = re.search(r"macro\[@name=['\"]([^'\"]+)['\"]\]", s, re.IGNORECASE)
        if m_cl and m_cl.group(1).strip().lower() != cluster_macro.strip().lower():
            return None
    m = re.search(rf"connection\[@name=['\"]([^'\"]+)['\"]\](.*)$", s, re.IGNORECASE)
    if not m or m.group(1).strip().lower() != sec_conn_name.strip().lower():
        return None
    tail = m.group(2).strip().lower()
    if tail == "":
        return "conn_elem"
    if tail == "/offset/position":
        return "pos_elem"
    if tail == "/offset":
        return "offset_elem"
    return None


def reconcile_galaxy_scene_to_mod(mod_dir, root_path, scene_clusters_spec, file_prefix="", context=None):
    mod_dir = os.path.normpath(mod_dir)
    if not root_path or not os.path.isdir(root_path):
        return False, "Valid unpacked X4 Root Path is required for Galaxy export.", [], {}

    os.makedirs(mod_dir, exist_ok=True)
    ext_folder_name = os.path.basename(mod_dir)
    raw_pref = (file_prefix or "").strip()
    fallback_pref = re.sub(r"[^A-Za-z0-9_\-]", "_", raw_pref or ext_folder_name) or "custom"

    map_dir = _find_case_insensitive_subdir(mod_dir, ("maps", "xu_ep2_universe")) or os.path.join(mod_dir, "maps", "xu_ep2_universe")
    eff_prefix = re.sub(r"[^A-Za-z0-9_\-]", "_", raw_pref) if raw_pref else _detect_mod_cluster_file_prefix(map_dir, fallback_pref)

    up_data = load_universe_data(
        root_path=root_path,
        context=context,
        force_reload=True,
        exclude_mod_dir=mod_dir,
    )
    if up_data is None:
        return False, "Failed to read X4 upstream universe baseline from disk.", [], {}

    up_clusters = up_data["clusters"]
    up_clusters_by_macro = {c["macro_ref"].lower(): c for c in up_clusters.values() if c.get("macro_ref")}
    up_cluster_macros = up_data["cluster_macros"]
    up_sector_macros = up_data["sector_macros"]
    up_zone_macros = up_data["zone_macros"]
    up_t_pages = up_data["t_pages"]
    universe_macro = up_data["universe_macro"] or "XU_EP2_universe_macro"

    written_set = set()
    stats = {"owned_synced": 0, "diff_synced": 0}
    diff_doc_cache = {}
    mod_zone_xml_cache = {}

    def _get_cached_diff_doc(fp):
        key = os.path.normcase(os.path.abspath(fp))
        entry = diff_doc_cache.get(key)
        if entry is None:
            existed = os.path.isfile(fp)
            root = _parse_xml_preserving_comments(fp).getroot() if existed else ET.Element("diff")
            if not isinstance(root.tag, str) or root.tag.lower() != "diff":
                root = ET.Element("diff")
                existed = False
            entry = {"fp": fp, "root": root, "existed": existed, "dirty": False}
            diff_doc_cache[key] = entry
        return entry

    def _get_mod_zone_macro_docs():
        if not mod_zone_xml_cache and os.path.isdir(map_dir):
            for fn in sorted(os.listdir(map_dir)):
                fn_l = fn.lower()
                if not fn_l.endswith(".xml") or "zone" not in fn_l or "highway" in fn_l:
                    continue
                fp_cand = os.path.join(map_dir, fn)
                if os.path.normcase(os.path.abspath(fp_cand)) in diff_doc_cache:
                    continue
                try:
                    rt_cand = _parse_xml_preserving_comments(fp_cand).getroot()
                except Exception:
                    continue
                if isinstance(rt_cand.tag, str) and rt_cand.tag.lower() == "macros":
                    mod_zone_xml_cache[os.path.normcase(os.path.abspath(fp_cand))] = {
                        "fp": fp_cand,
                        "root": rt_cand,
                        "dirty": False,
                    }
        return mod_zone_xml_cache

    def _t_add_needed_on_disk(pg_int, tid_int, desired_txt):
        if not desired_txt:
            return False
        expected_tfiles = _resolve_expected_mod_tfiles(mod_dir)
        p_s, t_s = str(int(pg_int)), str(int(tid_int))
        for idx_tf, tfp in enumerate(expected_tfiles):
            if not os.path.isfile(tfp):
                return True
            try:
                tr = ET.parse(tfp).getroot()
            except Exception:
                return True
            pg_el = next((p for p in _iter_tfile_pages(tr) if (p.get("id") or "").strip() == p_s), None)
            if pg_el is None:
                return True
            t_el = next(
                (c for c in pg_el if _is_xml_elem(c) and c.tag.lower() == "t" and (c.get("id") or "").strip() == t_s),
                None,
            )
            if t_el is None:
                return True
            if idx_tf == 0 or os.path.basename(tfp).lower() == "0001.xml":
                raw_disk = t_el.text or ""
                if raw_disk.strip() == desired_txt.strip():
                    continue
                merged_pages = dict(up_t_pages)
                p_copy = dict(merged_pages.get(p_s, {}))
                p_copy[t_s] = raw_disk
                merged_pages[p_s] = p_copy
                if resolve_x4_text(raw_disk, merged_pages).strip() == desired_txt.strip():
                    continue
                return True
        return False

    def _t_replace_needed_on_disk(pg_int, tid_int, desired_txt):
        if not desired_txt:
            return False
        expected_tfiles = _resolve_expected_mod_tfiles(mod_dir)
        p_s, t_s = str(int(pg_int)), str(int(tid_int))
        rx = re.compile(
            rf"page\[@id=['\"]0*{re.escape(p_s)}['\"]\]/t\[@id=['\"]0*{re.escape(t_s)}['\"]\](/text\(\)\[\d+\])?$",
            re.IGNORECASE,
        )
        for tfp in expected_tfiles:
            if not os.path.isfile(tfp):
                return True
            try:
                tr = ET.parse(tfp).getroot()
            except Exception:
                return True
            if tr.tag.lower() == "diff":
                found = next((op for op in tr if _is_xml_elem(op) and op.tag.lower() == "replace" and rx.search((op.get("sel") or "").strip())), None)
                if found is None:
                    return True
                raw_disk = (found.text or "").strip()
                if raw_disk != desired_txt.strip() and resolve_x4_text(raw_disk, up_t_pages).strip() != desired_txt.strip():
                    return True
            else:
                pg_el = next((p for p in _iter_tfile_pages(tr) if (p.get("id") or "").strip() == p_s), None)
                t_el = next((c for c in (pg_el or ()) if _is_xml_elem(c) and c.tag.lower() == "t" and (c.get("id") or "").strip() == t_s), None)
                if t_el is None or (t_el.text or "").strip() != desired_txt.strip():
                    return True
        return False

    t_adds_by_page = {}
    t_replaces = []

    def _schedule_t_sync(pg_val, tid_val, txt_val, is_owned_entity):
        pg_val, tid_val = int(pg_val or 0), int(tid_val or 0)
        txt_clean = (txt_val or "").strip()
        if pg_val <= 0 or tid_val <= 0 or not txt_clean or txt_clean == f"{{{pg_val},{tid_val}}}":
            return
        p_inf = inspect_mod_tfile_ids(mod_dir, preferred_page=pg_val)
        local_map = p_inf["local_entries"]
        glob_map = up_t_pages.get(str(pg_val), {})

        if tid_val in local_map:
            if _t_add_needed_on_disk(pg_val, tid_val, txt_clean):
                t_adds_by_page.setdefault(pg_val, []).append((tid_val, txt_clean))
        elif str(tid_val) in glob_map and (not is_owned_entity or pg_val < 100000):
            glob_raw = glob_map.get(str(tid_val), "")
            glob_res = resolve_x4_text(glob_raw, up_t_pages).strip()
            if txt_clean != glob_res and txt_clean != glob_raw.strip():
                if _t_replace_needed_on_disk(pg_val, tid_val, txt_clean):
                    t_replaces.append((pg_val, tid_val, txt_clean))
        else:
            if str(tid_val) in glob_map:
                glob_raw = glob_map.get(str(tid_val), "")
                glob_res = resolve_x4_text(glob_raw, up_t_pages).strip()
                if txt_clean == glob_res or txt_clean == glob_raw.strip():
                    return
            if _t_add_needed_on_disk(pg_val, tid_val, txt_clean):
                t_adds_by_page.setdefault(pg_val, []).append((tid_val, txt_clean))

    def _ensure_sector_and_zone_macros_on_disk(c_pref_local, clean_cid_local, sec_specs_list):
        sectors_fp = os.path.join(map_dir, f"{c_pref_local}_sectors.xml")
        zones_fp = os.path.join(map_dir, f"{c_pref_local}_zones.xml")

        sec_docs_by_key = {}
        zone_docs_by_key = {}
        existing_sec_macros = {}
        existing_zone_macros = {}

        if os.path.isdir(map_dir):
            for fn in sorted(os.listdir(map_dir)):
                fn_l = fn.lower()
                if not fn_l.endswith(".xml"):
                    continue
                fp_cand = os.path.join(map_dir, fn)
                k_cand = os.path.normcase(os.path.abspath(fp_cand))
                try:
                    rt_cand = _parse_xml_preserving_comments(fp_cand).getroot()
                except Exception:
                    continue
                if "sector" in fn_l and isinstance(rt_cand.tag, str) and rt_cand.tag.lower() == "macros":
                    doc_s = {"fp": fp_cand, "root": rt_cand, "dirty": False}
                    sec_docs_by_key[k_cand] = doc_s
                    for m_s in rt_cand.findall(".//macro[@class='sector']"):
                        mn = (m_s.get("name") or "").strip()
                        if mn:
                            existing_sec_macros[mn.lower()] = (doc_s, m_s)
                elif "zone" in fn_l and "highway" not in fn_l and isinstance(rt_cand.tag, str) and rt_cand.tag.lower() == "macros":
                    doc_z = {"fp": fp_cand, "root": rt_cand, "dirty": False}
                    zone_docs_by_key[k_cand] = doc_z
                    for m_z in rt_cand.findall(".//macro[@class='zone']"):
                        zn = (m_z.get("name") or "").strip()
                        if zn:
                            existing_zone_macros[zn.lower()] = (doc_z, m_z)

        def _get_or_create_sec_doc():
            ks = os.path.normcase(os.path.abspath(sectors_fp))
            if ks not in sec_docs_by_key:
                rt = _parse_xml_preserving_comments(sectors_fp).getroot() if os.path.isfile(sectors_fp) else ET.Element("macros")
                if not isinstance(rt.tag, str) or rt.tag.lower() != "macros":
                    rt = ET.Element("macros")
                sec_docs_by_key[ks] = {"fp": sectors_fp, "root": rt, "dirty": False}
            return sec_docs_by_key[ks]

        def _get_or_create_zone_doc():
            kz = os.path.normcase(os.path.abspath(zones_fp))
            if kz not in zone_docs_by_key:
                rt = _parse_xml_preserving_comments(zones_fp).getroot() if os.path.isfile(zones_fp) else ET.Element("macros")
                if not isinstance(rt.tag, str) or rt.tag.lower() != "macros":
                    rt = ET.Element("macros")
                zone_docs_by_key[kz] = {"fp": zones_fp, "root": rt, "dirty": False}
            return zone_docs_by_key[kz]

        needed_zone_macros = []

        for s_sp in sec_specs_list:
            s_id = s_sp["sector_id"]
            s_mac = s_sp["macro_exact"]
            z_specs = s_sp.get("zones") or []
            z_base = f"Zone001_{s_id}"
            z_conn = f"{z_base}_connection"
            z_mac = f"{z_base}_macro"

            if s_mac.lower() not in existing_sec_macros:
                doc_s = _get_or_create_sec_doc()
                s_el = ET.SubElement(doc_s["root"], "macro", {"name": s_mac, "class": "sector"})
                ET.SubElement(s_el, "component", {"ref": "standardsector"})
                s_conns = ET.SubElement(s_el, "connections")
                if z_specs:
                    for z_sp in z_specs:
                        zc_el = ET.SubElement(s_conns, "connection", {"name": z_sp["conn_name"], "ref": "zones"})
                        _set_conn_offset_pos_quat(zc_el, z_sp["pos_x4"], always_write_pos=True)
                        ET.SubElement(zc_el, "macro", {"ref": z_sp["macro_exact"], "connection": "sector"})
                        if not z_sp["macro_exact"].lower().startswith("tzone"):
                            needed_zone_macros.append(z_sp["macro_exact"])
                else:
                    zc_el = ET.SubElement(s_conns, "connection", {"name": z_conn, "ref": "zones"})
                    zo_el = ET.SubElement(zc_el, "offset")
                    ET.SubElement(zo_el, "position", {"x": "0", "y": "0", "z": "0"})
                    ET.SubElement(zc_el, "macro", {"ref": z_mac, "connection": "sector"})
                    needed_zone_macros.append(z_mac)
                existing_sec_macros[s_mac.lower()] = (doc_s, s_el)
                doc_s["dirty"] = True
            else:
                doc_s, s_el_existing = existing_sec_macros[s_mac.lower()]
                s_conns_el = _ensure_child_ci(s_el_existing, "connections", dedup=True)
                for z_sp in z_specs:
                    zc_match = next(
                        (
                            c for c in s_conns_el.findall("./connection[@ref='zones']")
                            if (c.get("name") or "").strip().lower() == z_sp["conn_name"].lower()
                            or (c.find("macro") is not None and (c.find("macro").get("ref") or "").strip().lower() == z_sp["macro_exact"].lower())
                        ),
                        None,
                    )
                    if zc_match is not None:
                        cur_zx, cur_zy, cur_zz = _parse_pos_xyz(zc_match)
                        if not _pos_x4_match((cur_zx, cur_zy, cur_zz), z_sp["pos_x4"], tol_m=1.0):
                            _set_conn_offset_pos_quat(zc_match, z_sp["pos_x4"], always_write_pos=True)
                            doc_s["dirty"] = True

                z_refs_in_sec = [
                    (zm_el.get("ref") or "").strip()
                    for zm_el in s_el_existing.findall(".//connection[@ref='zones']/macro")
                    if (zm_el.get("ref") or "").strip()
                ]
                for zr in z_refs_in_sec:
                    if not zr.lower().startswith("tzone") and zr.lower() not in existing_zone_macros:
                        needed_zone_macros.append(zr)

        for z_mac_need in needed_zone_macros:
            if z_mac_need.lower() not in existing_zone_macros:
                doc_z = _get_or_create_zone_doc()
                z_el = ET.SubElement(doc_z["root"], "macro", {"name": z_mac_need, "class": "zone"})
                ET.SubElement(z_el, "component", {"ref": "standardzone"})
                ET.SubElement(z_el, "connections")
                existing_zone_macros[z_mac_need.lower()] = (doc_z, z_el)
                doc_z["dirty"] = True

        for s_sp in sec_specs_list:
            for z_sp in s_sp.get("zones") or []:
                z_hit = existing_zone_macros.get(z_sp["macro_exact"].lower())
                if z_hit is None:
                    continue
                doc_z, z_el_owned = z_hit
                z_conns_el = _ensure_child_ci(z_el_owned, "connections", dedup=True)
                for g_sp in z_sp.get("gates") or []:
                    gc_match = next(
                        (
                            c for c in z_conns_el.findall("./connection[@ref='gates']")
                            if (c.get("name") or "").strip().lower() == g_sp["conn_name"].lower()
                        ),
                        None,
                    )
                    if gc_match is not None:
                        cur_gx, cur_gy, cur_gz = _parse_pos_xyz(gc_match)
                        cur_gq, cur_has_q = _parse_quat_wxyz(gc_match)
                        p_ok = _pos_x4_match((cur_gx, cur_gy, cur_gz), g_sp["pos_x4"], tol_m=1.0)
                        q_ok = _quats_x4_match(cur_gq, g_sp["quat_x4"])
                        if not (p_ok and q_ok):
                            _set_conn_offset_pos_quat(
                                gc_match,
                                g_sp["pos_x4"],
                                quat_x4=g_sp["quat_x4"],
                                always_write_pos=True,
                                force_write_quat=bool(cur_has_q or not _quat_x4_is_identity(g_sp["quat_x4"])),
                            )
                            doc_z["dirty"] = True

        for doc_s in sec_docs_by_key.values():
            if doc_s["dirty"]:
                _write_xml_file(doc_s["root"], doc_s["fp"])
                written_set.add(os.path.normcase(doc_s["fp"]))
        for doc_z in zone_docs_by_key.values():
            if doc_z["dirty"]:
                _write_xml_file(doc_z["root"], doc_z["fp"])
                written_set.add(os.path.normcase(doc_z["fp"]))

        idx_macros_fp = os.path.join(mod_dir, "index", "macros.xml")
        im_root = _parse_xml_preserving_comments(idx_macros_fp).getroot() if os.path.isfile(idx_macros_fp) else ET.Element("diff")
        if im_root.tag.lower() == "diff":
            im_cont = next((ch for ch in im_root if _is_xml_elem(ch) and ch.tag.lower() == "add"), None)
            if im_cont is None:
                im_cont = ET.SubElement(im_root, "add", {"sel": "/index"})
        else:
            im_cont = im_root

        rel_map_win = f"extensions\\{ext_folder_name}\\maps\\xu_ep2_universe"
        im_dirty = False
        for parent_el in im_root.iter():
            if _is_xml_elem(parent_el):
                for ch_e in list(parent_el):
                    if _is_xml_elem(ch_e) and ch_e.tag.lower() == "entry":
                        en_l = (ch_e.get("name") or "").strip().lower()
                        if en_l == "zone*" or (en_l.startswith("zone*") and len(en_l) > 5):
                            parent_el.remove(ch_e)
                            im_dirty = True

        existing_exact_im = {(el.get("name") or "").strip().lower() for el in im_root.findall(".//entry")}
        if any(not _macro_covered_in_index(im_root, sp["macro_exact"]) for sp in sec_specs_list):
            ET.SubElement(im_cont, "entry", {"name": f"{clean_cid_local}_Sector*", "value": f"{rel_map_win}\\{c_pref_local}_sectors"})
            im_dirty = True

        all_mod_zones_for_idx = list(needed_zone_macros)
        if os.path.isfile(zones_fp):
            try:
                zr_disk = ET.parse(zones_fp).getroot()
                for mz_d in zr_disk.findall(".//macro[@class='zone']"):
                    zn_d = (mz_d.get("name") or "").strip()
                    if zn_d and zn_d not in all_mod_zones_for_idx:
                        all_mod_zones_for_idx.append(zn_d)
            except Exception:
                pass
        for sp in sec_specs_list:
            z0 = f"Zone001_{sp['sector_id']}_macro"
            if z0 not in all_mod_zones_for_idx:
                all_mod_zones_for_idx.append(z0)

        for zm_exact in all_mod_zones_for_idx:
            if zm_exact.lower() not in existing_exact_im:
                ET.SubElement(im_cont, "entry", {"name": zm_exact, "value": f"{rel_map_win}\\{c_pref_local}_zones"})
                existing_exact_im.add(zm_exact.lower())
                im_dirty = True
        if im_dirty:
            _write_xml_file(im_root, idx_macros_fp)
            written_set.add(os.path.normcase(idx_macros_fp))

    def _ensure_custom_env_in_components_index(env_val):
        if not env_val or re.match(r"^Cluster_\d+$", env_val, re.IGNORECASE):
            return
        idx_comp_fp = os.path.join(mod_dir, "index", "components.xml")
        ic_root = _parse_xml_preserving_comments(idx_comp_fp).getroot() if os.path.isfile(idx_comp_fp) else ET.Element("diff")
        if _macro_covered_in_index(ic_root, env_val):
            return
        if any((cm.get("environment_ref") or "").lower() == env_val.lower() for cm in up_cluster_macros.values()):
            return
        if ic_root.tag.lower() == "diff":
            ic_cont = next((ch for ch in ic_root if _is_xml_elem(ch) and ch.tag.lower() == "add"), None)
            if ic_cont is None:
                ic_cont = ET.SubElement(ic_root, "add", {"sel": "/index"})
        else:
            ic_cont = ic_root
        ET.SubElement(ic_cont, "entry", {
            "name": env_val,
            "value": f"extensions\\{ext_folder_name}\\assets\\environments\\clusters\\{env_val}",
        })
        _write_xml_file(ic_root, idx_comp_fp)
        written_set.add(os.path.normcase(idx_comp_fp))

    def _format_ident_ref(pg_i, tid_i, fallback_txt):
        if int(pg_i or 0) > 0 and int(tid_i or 0) > 0:
            return f"{{{int(pg_i)},{int(tid_i)}}}"
        return (fallback_txt or "").strip()

    for c_spec in scene_clusters_spec:
        clean_cid = c_spec["cluster_id"]
        conn_name = c_spec["conn_name"]
        conn_low = conn_name.lower()
        c_macro = c_spec["macro_exact"]
        col, row = int(c_spec["col"]), int(c_spec["row"])
        x4_x, x4_z = offset_to_x4_xz(col, row)
        env_ref = (c_spec["environment_ref"] or clean_cid).strip()
        sec_specs = c_spec.get("sectors", [])

        up_c = up_clusters.get(conn_low) or up_clusters_by_macro.get(c_macro.lower())

        if up_c is None:
            stale_macro_low = ""
            if (
                re.match(r"^cluster_custom_?\d+_macro$", c_macro, re.IGNORECASE)
                and not re.match(r"^cluster_custom_?\d+$", clean_cid, re.IGNORECASE)
            ):
                stale_macro_low = c_macro.lower()
                c_macro = f"{clean_cid}_macro"

            if not sec_specs:
                fallback_sid = f"{clean_cid}_Sector001"
                sec_specs = [{
                    "sector_id": fallback_sid,
                    "conn_name": f"{fallback_sid}_connection",
                    "macro_exact": f"{fallback_sid}_macro",
                    "pos_x": 0,
                    "pos_y": 0,
                    "pos_z": 0,
                    "ingame_name": c_spec["ingame_name"] or clean_cid,
                    "t_name_page": int(c_spec["t_name_page"] or 0),
                    "t_name_id": int(c_spec["t_name_id"] or 0),
                    "description": c_spec["description"],
                    "t_desc_page": int(c_spec["t_desc_page"] or 0),
                    "t_desc_id": int(c_spec["t_desc_id"] or 0),
                }]
            cluster_touched = False

            galaxy_fp = os.path.join(map_dir, "galaxy.xml")
            g_exists = os.path.isfile(galaxy_fp)
            g_root = _parse_xml_preserving_comments(galaxy_fp).getroot() if g_exists else ET.Element("diff")
            g_dirty = not g_exists

            owned_conns = [
                c for c in g_root.findall(".//connection")
                if _is_xml_elem(c) and (c.get("name") or "").strip().lower() == conn_low
            ]
            if not owned_conns:
                g_dirty = True
                if g_root.tag.lower() == "diff":
                    parent_c = next(
                        (ch for ch in g_root if _is_xml_elem(ch) and ch.tag.lower() == "add" and "connections" in (ch.get("sel") or "")),
                        None,
                    )
                    if parent_c is None:
                        parent_c = ET.SubElement(g_root, "add", {"sel": f"/macros/macro[@name='{universe_macro}']/connections"})
                else:
                    parent_c = g_root.find(".//connections")
                    if parent_c is None:
                        m_gal = g_root.find(".//macro[@class='galaxy']")
                        if m_gal is None:
                            m_gal = ET.SubElement(g_root, "macro", {"name": universe_macro, "class": "galaxy"})
                        parent_c = ET.SubElement(m_gal, "connections")

                c_conn_el = ET.Element("connection", {"name": conn_name, "ref": "clusters"})
                off_el = ET.SubElement(c_conn_el, "offset")
                ET.SubElement(off_el, "position", {"x": str(x4_x), "y": "0", "z": str(x4_z)})
                ET.SubElement(c_conn_el, "macro", {"ref": c_macro, "connection": "galaxy"})

                ins_idx = len(parent_c)
                for idx_ch, ch_el in enumerate(list(parent_c)):
                    if _is_xml_elem(ch_el) and ch_el.tag.lower() == "connection" and (ch_el.get("ref") or "").lower() == "destination":
                        ins_idx = idx_ch
                        break
                parent_c.insert(ins_idx, c_conn_el)
            else:
                primary_conn = owned_conns[0]
                if len(owned_conns) > 1:
                    for p_cand in g_root.iter():
                        if _is_xml_elem(p_cand):
                            for dup_c in owned_conns[1:]:
                                if dup_c in list(p_cand):
                                    p_cand.remove(dup_c)
                                    g_dirty = True
                off_list = [ch for ch in primary_conn if _is_xml_elem(ch) and ch.tag.lower() == "offset"]
                mac_el = _find_child_ci(primary_conn, "macro")
                if mac_el is not None:
                    prev_mref = (mac_el.get("ref") or "").strip()
                    if prev_mref and prev_mref.lower() != c_macro.lower():
                        stale_macro_low = prev_mref.lower()
                elem_children = [ch for ch in primary_conn if _is_xml_elem(ch)]
                off_before_mac = (
                    len(off_list) == 1
                    and mac_el is not None
                    and elem_children.index(off_list[0]) < elem_children.index(mac_el)
                )
                pos_list = [ch for ch in off_list[0] if _is_xml_elem(ch) and ch.tag.lower() == "position"] if off_list else []
                pos_ok = (
                    off_before_mac
                    and len(pos_list) == 1
                    and int(round(float(pos_list[0].get("x", 0) or 0))) == int(x4_x)
                    and int(round(float(pos_list[0].get("z", 0) or 0))) == int(x4_z)
                    and (mac_el.get("ref") or "").strip().lower() == c_macro.lower()
                )
                if not pos_ok:
                    off_el = _ensure_child_ci(primary_conn, "offset", insert_index=0, dedup=True)
                    pos_el = _ensure_child_ci(off_el, "position", dedup=True)
                    pos_el.set("x", str(x4_x))
                    pos_el.set("y", "0")
                    pos_el.set("z", str(x4_z))
                    if mac_el is None:
                        ET.SubElement(primary_conn, "macro", {"ref": c_macro, "connection": "galaxy"})
                    else:
                        mac_el.set("ref", c_macro)
                    g_dirty = True

            if g_dirty:
                _write_xml_file(g_root, galaxy_fp)
                written_set.add(os.path.normcase(galaxy_fp))
                cluster_touched = True

            c_fp = None
            c_pref = eff_prefix
            if os.path.isdir(map_dir):
                for fn_c in sorted(os.listdir(map_dir)):
                    if "cluster" in fn_c.lower() and fn_c.lower().endswith(".xml"):
                        cand_fp = os.path.join(map_dir, fn_c)
                        try:
                            rt_c = ET.parse(cand_fp).getroot()
                            target_lows = {c_macro.lower()} | ({stale_macro_low} if stale_macro_low else set())
                            if any((m.get("name") or "").strip().lower() in target_lows for m in rt_c.findall(".//macro[@class='cluster']")):
                                c_fp = cand_fp
                                m_pr = re.match(r"^(.+)_clusters\.xml$", fn_c, re.IGNORECASE)
                                if m_pr:
                                    c_pref = m_pr.group(1)
                                break
                        except Exception:
                            pass
            if c_fp is None:
                c_fp = os.path.join(map_dir, f"{c_pref}_clusters.xml")

            c_exists = os.path.isfile(c_fp)
            c_root = _parse_xml_preserving_comments(c_fp).getroot() if c_exists else ET.Element("macros")
            if c_root.tag.lower() != "macros":
                c_root = ET.Element("macros")
                c_exists = False
            c_dirty = not c_exists

            m_el = next(
                (m for m in c_root.findall(".//macro[@class='cluster']") if (m.get("name") or "").strip().lower() == c_macro.lower()),
                None,
            )
            if stale_macro_low and stale_macro_low != c_macro.lower():
                stale_els = [
                    m for m in c_root.findall(".//macro[@class='cluster']")
                    if (m.get("name") or "").strip().lower() == stale_macro_low
                ]
                if m_el is None and stale_els:
                    m_el = stale_els[0]
                    m_el.set("name", c_macro)
                    stale_els = stale_els[1:]
                    c_dirty = True
                for st_m in stale_els:
                    for p_cand in c_root.iter():
                        if _is_xml_elem(p_cand) and st_m in list(p_cand):
                            p_cand.remove(st_m)
                            c_dirty = True
            if m_el is None:
                m_el = ET.SubElement(c_root, "macro", {"name": c_macro, "class": "cluster"})
                ET.SubElement(m_el, "component", {"ref": "standardcluster"})
                ET.SubElement(m_el, "connections")
                c_dirty = True

            conns_el = _ensure_child_ci(m_el, "connections", dedup=True)
            existing_sec_conns = [
                ch for ch in list(conns_el)
                if _is_xml_elem(ch) and ch.tag.lower() == "connection" and (ch.get("ref") or "").strip().lower() == "sectors"
            ]
            desired_sec_by_conn = {sp["conn_name"].lower(): sp for sp in sec_specs}
            existing_by_conn = {(sc.get("name") or "").strip().lower(): sc for sc in existing_sec_conns}

            for sc_old in existing_sec_conns:
                sc_nm = (sc_old.get("name") or "").strip().lower()
                if sc_nm not in desired_sec_by_conn:
                    conns_el.remove(sc_old)
                    c_dirty = True

            for sp in sec_specs:
                sc_low = sp["conn_name"].lower()
                sx, sy, sz = int(sp["pos_x"]), int(sp["pos_y"]), int(sp["pos_z"])
                sc_el = existing_by_conn.get(sc_low)
                if sc_el is None:
                    sc_el = ET.Element("connection", {"name": sp["conn_name"], "ref": "sectors"})
                    if sx != 0 or sy != 0 or sz != 0:
                        so_el = ET.SubElement(sc_el, "offset")
                        ET.SubElement(so_el, "position", {"x": str(sx), "y": str(sy), "z": str(sz)})
                    ET.SubElement(sc_el, "macro", {"ref": sp["macro_exact"], "connection": "cluster"})
                    ins_s = len(conns_el)
                    for idx_k, k_el in enumerate(list(conns_el)):
                        if _is_xml_elem(k_el) and k_el.tag.lower() == "connection" and (k_el.get("ref") or "").strip().lower() == "content":
                            ins_s = idx_k
                            break
                    conns_el.insert(ins_s, sc_el)
                    c_dirty = True
                else:
                    cur_x, cur_y, cur_z = _parse_pos_xyz(sc_el)
                    sm_el = _find_child_ci(sc_el, "macro")
                    coords_match = (
                        int(round(cur_x)) == sx
                        and int(round(cur_y)) == sy
                        and int(round(cur_z)) == sz
                        and sm_el is not None
                        and (sm_el.get("ref") or "").strip().lower() == sp["macro_exact"].lower()
                    )
                    if not coords_match:
                        if sx == 0 and sy == 0 and sz == 0:
                            old_off = _find_child_ci(sc_el, "offset")
                            if old_off is not None:
                                sc_el.remove(old_off)
                        else:
                            so_el = _ensure_child_ci(sc_el, "offset", insert_index=0, dedup=True)
                            sp_el = _ensure_child_ci(so_el, "position", dedup=True)
                            sp_el.set("x", str(sx))
                            sp_el.set("y", str(sy))
                            sp_el.set("z", str(sz))
                        if sm_el is None:
                            ET.SubElement(sc_el, "macro", {"ref": sp["macro_exact"], "connection": "cluster"})
                        else:
                            sm_el.set("ref", sp["macro_exact"])
                        c_dirty = True

            if env_ref:
                cnt_conn = next(
                    (ch for ch in conns_el if _is_xml_elem(ch) and ch.tag.lower() == "connection" and (ch.get("ref") or "").strip().lower() == "content"),
                    None,
                )
                cur_env = ""
                if cnt_conn is not None:
                    comp_n = cnt_conn.find(".//component")
                    if comp_n is not None:
                        cur_env = (comp_n.get("ref") or "").strip()
                if cur_env != env_ref:
                    if cnt_conn is None:
                        cnt_conn = ET.SubElement(conns_el, "connection", {"ref": "content"})
                    cnt_m = _ensure_child_ci(cnt_conn, "macro", dedup=True)
                    cnt_comp = _ensure_child_ci(cnt_m, "component", attrib={"connection": "space"}, dedup=True)
                    cnt_comp.set("ref", env_ref)
                    c_dirty = True

            if c_dirty:
                _write_xml_file(c_root, c_fp)
                written_set.add(os.path.normcase(c_fp))
                cluster_touched = True

            before_sz = len(written_set)
            _ensure_sector_and_zone_macros_on_disk(c_pref, clean_cid, sec_specs)

            idx_macros_fp = os.path.join(mod_dir, "index", "macros.xml")
            im_root = _parse_xml_preserving_comments(idx_macros_fp).getroot() if os.path.isfile(idx_macros_fp) else ET.Element("diff")
            im_c_dirty = False
            if stale_macro_low and stale_macro_low != c_macro.lower():
                for p_cand in im_root.iter():
                    if _is_xml_elem(p_cand):
                        for en_ch in list(p_cand):
                            if _is_xml_elem(en_ch) and en_ch.tag.lower() == "entry" and (en_ch.get("name") or "").strip().lower() == stale_macro_low:
                                p_cand.remove(en_ch)
                                im_c_dirty = True
            if not _macro_covered_in_index(im_root, c_macro):
                if im_root.tag.lower() == "diff":
                    im_cont = next((ch for ch in im_root if _is_xml_elem(ch) and ch.tag.lower() == "add"), None)
                    if im_cont is None:
                        im_cont = ET.SubElement(im_root, "add", {"sel": "/index"})
                else:
                    im_cont = im_root
                ET.SubElement(im_cont, "entry", {
                    "name": c_macro,
                    "value": f"extensions\\{ext_folder_name}\\maps\\xu_ep2_universe\\{c_pref}_clusters",
                })
                im_c_dirty = True
            if im_c_dirty:
                _write_xml_file(im_root, idx_macros_fp)
                written_set.add(os.path.normcase(idx_macros_fp))

            _ensure_custom_env_in_components_index(env_ref)
            if len(written_set) > before_sz:
                cluster_touched = True

            _schedule_t_sync(c_spec["t_name_page"], c_spec["t_name_id"], c_spec["ingame_name"], is_owned_entity=True)
            _schedule_t_sync(c_spec["t_desc_page"], c_spec["t_desc_id"], c_spec["description"], is_owned_entity=True)
            for sp in sec_specs:
                _schedule_t_sync(sp["t_name_page"], sp["t_name_id"], sp["ingame_name"], is_owned_entity=True)
                _schedule_t_sync(sp["t_desc_page"], sp["t_desc_id"], sp["description"], is_owned_entity=True)

            md_fp = os.path.join(mod_dir, "libraries", "mapdefaults.xml")
            md_exists = os.path.isfile(md_fp)
            md_root = _parse_xml_preserving_comments(md_fp).getroot() if md_exists else ET.Element("diff")
            md_dirty = not md_exists
            if md_root.tag.lower() == "diff":
                md_cont = next((ch for ch in md_root if _is_xml_elem(ch) and ch.tag.lower() == "add"), None)
                if md_cont is None:
                    md_cont = ET.SubElement(md_root, "add", {"sel": "/defaults"})
                    md_dirty = True
            else:
                md_cont = md_root

            def _sync_owned_dataset(m_exact, pg_n, id_n, txt_n, pg_d, id_d, txt_d, fallback_id, add_default_area=False):
                nonlocal md_dirty
                ds_el = next(
                    (d for d in md_root.findall(".//dataset") if (d.get("macro") or "").strip().lower() == m_exact.lower()),
                    None,
                )
                des_name = _format_ident_ref(pg_n, id_n, txt_n or fallback_id)
                has_d_ref = int(pg_d or 0) > 0 and int(tid_d_chk := int(id_d or 0)) > 0
                if has_d_ref:
                    d_inf_loc = inspect_mod_tfile_ids(mod_dir, preferred_page=int(pg_d))["local_entries"]
                    d_known = (
                        bool((txt_d or "").strip())
                        or tid_d_chk in d_inf_loc
                        or str(tid_d_chk) in up_t_pages.get(str(int(pg_d)), {})
                        or (ds_el is not None and ds_el.find(".//identification") is not None and ds_el.find(".//identification").get("description") == f"{{{int(pg_d)},{tid_d_chk}}}")
                    )
                    des_desc = f"{{{int(pg_d)},{tid_d_chk}}}" if d_known else ""
                else:
                    des_desc = (txt_d or "").strip()

                if ds_el is None:
                    ds_el = ET.SubElement(md_cont, "dataset", {"macro": m_exact})
                    pr_el = ET.SubElement(ds_el, "properties")
                    id_attrs = {"name": des_name}
                    if des_desc:
                        id_attrs["description"] = des_desc
                    ET.SubElement(pr_el, "identification", id_attrs)
                    if add_default_area:
                        ET.SubElement(pr_el, "area", {"sunlight": "1", "economy": "0.5", "security": "0.5"})
                    md_dirty = True
                else:
                    pr_el = _ensure_child_ci(ds_el, "properties", dedup=True)
                    id_els = [ch for ch in pr_el if _is_xml_elem(ch) and ch.tag.lower() == "identification"]
                    cur_nm = id_els[0].get("name", "") if len(id_els) == 1 else None
                    cur_ds = id_els[0].get("description", "") if len(id_els) == 1 else None
                    if len(id_els) != 1 or cur_nm != des_name or cur_ds != des_desc:
                        id_el = _ensure_child_ci(pr_el, "identification", insert_index=0, dedup=True)
                        id_el.set("name", des_name)
                        if des_desc:
                            id_el.set("description", des_desc)
                        elif "description" in id_el.attrib:
                            del id_el.attrib["description"]
                        md_dirty = True

            if stale_macro_low and stale_macro_low != c_macro.lower():
                existing_new_ds = next(
                    (d for d in md_root.findall(".//dataset") if (d.get("macro") or "").strip().lower() == c_macro.lower()),
                    None,
                )
                for p_cand in md_root.iter():
                    if not _is_xml_elem(p_cand):
                        continue
                    for ds_ch in list(p_cand):
                        if _is_xml_elem(ds_ch) and ds_ch.tag.lower() == "dataset" and (ds_ch.get("macro") or "").strip().lower() == stale_macro_low:
                            if existing_new_ds is None:
                                ds_ch.set("macro", c_macro)
                                existing_new_ds = ds_ch
                            else:
                                p_cand.remove(ds_ch)
                            md_dirty = True

            _sync_owned_dataset(
                c_macro,
                c_spec["t_name_page"], c_spec["t_name_id"], c_spec["ingame_name"],
                c_spec["t_desc_page"], c_spec["t_desc_id"], c_spec["description"],
                clean_cid,
                add_default_area=True,
            )
            for sp in sec_specs:
                _sync_owned_dataset(
                    sp["macro_exact"],
                    sp["t_name_page"], sp["t_name_id"], sp["ingame_name"],
                    sp["t_desc_page"], sp["t_desc_id"], sp["description"],
                    sp["sector_id"],
                    add_default_area=False,
                )

            valid_sec_macros_low = {sp["macro_exact"].lower() for sp in sec_specs}
            cid_sec_prefix_low = f"{clean_cid.lower()}_sector"
            for ds_parent in list(md_root.iter()):
                if not _is_xml_elem(ds_parent):
                    continue
                for ds_ch in list(ds_parent):
                    if _is_xml_elem(ds_ch) and ds_ch.tag.lower() == "dataset":
                        dm_low = (ds_ch.get("macro") or "").strip().lower()
                        if dm_low.startswith(cid_sec_prefix_low) and dm_low not in valid_sec_macros_low:
                            ds_parent.remove(ds_ch)
                            md_dirty = True

            if md_dirty:
                _write_xml_file(md_root, md_fp)
                written_set.add(os.path.normcase(md_fp))
                cluster_touched = True

            if cluster_touched:
                stats["owned_synced"] += 1
            continue

        diff_touched = False
        up_cm = up_cluster_macros.get(up_c["macro_ref"].lower(), {})
        up_secs = up_cm.get("sectors", {})
        up_secs_by_macro = {s["macro_ref"].lower(): s for s in up_secs.values() if s.get("macro_ref")}

        galaxy_fp = os.path.join(map_dir, "galaxy.xml")
        pos_differs = (col != int(up_c["col"])) or (row != int(up_c["row"]))
        if pos_differs:
            g_exists = os.path.isfile(galaxy_fp)
            g_root = _parse_xml_preserving_comments(galaxy_fp).getroot() if g_exists else ET.Element("diff")
            if g_root.tag.lower() != "diff":
                g_root = ET.Element("diff")
                g_exists = False
            g_dirty = not g_exists

            elem_ops = []
            for op in list(g_root):
                if not _is_xml_elem(op) or op.tag.lower() not in ("replace", "add"):
                    continue
                kind = _sel_targets_cluster_conn_pos(op.get("sel", ""), up_c["conn_name"])
                if kind == "pos_attr":
                    g_root.remove(op)
                    g_dirty = True
                elif kind in ("pos_elem", "offset_elem") and op.tag.lower() == "replace":
                    elem_ops.append((kind, op))
                elif kind == "conn_elem" and op.tag.lower() == "add" and _find_child_ci(op, "offset") is not None:
                    elem_ops.append(("conn_add_offset", op))

            if elem_ops:
                p_kind, p_op = elem_ops[0]
                for _, dup_op in elem_ops[1:]:
                    g_root.remove(dup_op)
                    g_dirty = True
                cur_px, _, cur_pz = _parse_pos_xyz(p_op)
                if int(round(cur_px)) != int(x4_x) or int(round(cur_pz)) != int(x4_z):
                    if p_kind == "pos_elem":
                        for ch_o in list(p_op):
                            p_op.remove(ch_o)
                        p_op.text = None
                        p_op.append(ET.Element("position", {"x": str(x4_x), "y": "0", "z": str(x4_z)}))
                    else:
                        off_el = _ensure_child_ci(p_op, "offset", insert_index=0, dedup=True)
                        pos_el = _ensure_child_ci(off_el, "position", dedup=True)
                        pos_el.set("x", str(x4_x))
                        pos_el.set("y", "0")
                        pos_el.set("z", str(x4_z))
                    g_dirty = True
            else:
                if up_c.get("has_offset", True):
                    sel_pos = f"/macros/macro[@name='{universe_macro}']/connections/connection[@name='{up_c['conn_name']}']/offset/position"
                    _upsert_diff_op(g_root, "replace", sel_pos, child_elem=ET.Element("position", {"x": str(x4_x), "y": "0", "z": str(x4_z)}))
                else:
                    sel_conn = f"/macros/macro[@name='{universe_macro}']/connections/connection[@name='{up_c['conn_name']}']"
                    off_n = ET.Element("offset")
                    ET.SubElement(off_n, "position", {"x": str(x4_x), "y": "0", "z": str(x4_z)})
                    _upsert_diff_op(g_root, "add", sel_conn, child_elem=off_n, extra_attrs={"pos": "prepend"})
                g_dirty = True

            if g_dirty:
                _write_xml_file(g_root, galaxy_fp)
                written_set.add(os.path.normcase(galaxy_fp))
                diff_touched = True
        elif os.path.isfile(galaxy_fp):
            g_root = _parse_xml_preserving_comments(galaxy_fp).getroot()
            if g_root.tag.lower() == "diff":
                removed_stale = False
                for op in list(g_root):
                    if _is_xml_elem(op) and op.tag.lower() in ("replace", "add"):
                        kind = _sel_targets_cluster_conn_pos(op.get("sel", ""), up_c["conn_name"])
                        if kind in ("pos_elem", "offset_elem", "pos_attr") or (kind == "conn_elem" and _find_child_ci(op, "offset") is not None):
                            g_root.remove(op)
                            removed_stale = True
                if removed_stale:
                    _write_xml_file(g_root, galaxy_fp)
                    written_set.add(os.path.normcase(galaxy_fp))
                    diff_touched = True

        c_vfs_rel = up_c.get("cluster_vfs_rel", "maps/xu_ep2_universe/clusters.xml")
        c_exact = up_c.get("cluster_macro_exact") or c_macro
        c_diff_fp = _resolve_mod_target_vfs_file(mod_dir, c_vfs_rel, "maps/xu_ep2_universe/clusters.xml")
        env_differs = bool(env_ref) and env_ref != (up_c.get("environment_ref") or "").strip()

        added_up_secs = []
        moved_up_secs = []
        unchanged_up_secs = []
        for sp in sec_specs:
            up_s = up_secs.get(sp["conn_name"].lower()) or up_secs_by_macro.get(sp["macro_exact"].lower())
            if up_s is None:
                added_up_secs.append(sp)
            else:
                sx, sy, sz = int(sp["pos_x"]), int(sp["pos_y"]), int(sp["pos_z"])
                ux, uy, uz = int(round(up_s["x"])), int(round(up_s["y"])), int(round(up_s["z"]))
                if (sx, sy, sz) != (ux, uy, uz):
                    moved_up_secs.append((sp, up_s))
                else:
                    unchanged_up_secs.append((sp, up_s))

        if env_differs or added_up_secs or moved_up_secs or os.path.isfile(c_diff_fp):
            cd_exists = os.path.isfile(c_diff_fp)
            cd_root = _parse_xml_preserving_comments(c_diff_fp).getroot() if cd_exists else ET.Element("diff")
            if cd_root.tag.lower() != "diff":
                cd_root = ET.Element("diff")
                cd_exists = False
            cd_dirty = False

            env_re = re.compile(
                rf"macro\[@name=['\"]{re.escape(c_exact)}['\"]\].*connection\[@ref=['\"]content['\"]\]/macro/component/@ref$",
                re.IGNORECASE,
            )
            existing_env_ops = [
                op for op in list(cd_root)
                if _is_xml_elem(op) and op.tag.lower() == "replace" and env_re.search((op.get("sel") or "").strip())
            ]
            if env_differs:
                if not existing_env_ops or len(existing_env_ops) > 1 or (existing_env_ops[0].text or "").strip() != env_ref:
                    sel_env = f"/macros/macro[@name='{c_exact}']/connections/connection[@ref='content']/macro/component/@ref"
                    _upsert_diff_op(cd_root, "replace", sel_env, text_value=env_ref, match_fn=lambda op, rx=env_re: bool(rx.search((op.get("sel") or "").strip())))
                    cd_dirty = True
                _ensure_custom_env_in_components_index(env_ref)
            elif existing_env_ops:
                for eo in existing_env_ops:
                    cd_root.remove(eo)
                cd_dirty = True

            for sp, up_s in moved_up_secs:
                sx, sy, sz = int(sp["pos_x"]), int(sp["pos_y"]), int(sp["pos_z"])
                s_conn_exact = up_s["conn_name"]
                s_ops = [
                    ( _sel_targets_sector_conn_pos(op.get("sel", ""), c_exact, s_conn_exact), op )
                    for op in list(cd_root)
                    if _is_xml_elem(op) and op.tag.lower() in ("replace", "add")
                ]
                s_ops = [(k, o) for k, o in s_ops if k in ("pos_elem", "offset_elem") or (k == "conn_elem" and o.tag.lower() == "add" and _find_child_ci(o, "offset") is not None)]
                if s_ops:
                    sk, so = s_ops[0]
                    for _, dup_so in s_ops[1:]:
                        cd_root.remove(dup_so)
                        cd_dirty = True
                    cpx, cpy, cpz = _parse_pos_xyz(so)
                    if (int(round(cpx)), int(round(cpy)), int(round(cpz))) != (sx, sy, sz):
                        if sk == "pos_elem":
                            for ch_k in list(so):
                                so.remove(ch_k)
                            so.text = None
                            so.append(ET.Element("position", {"x": str(sx), "y": str(sy), "z": str(sz)}))
                        else:
                            off_el = _ensure_child_ci(so, "offset", insert_index=0, dedup=True)
                            pos_el = _ensure_child_ci(off_el, "position", dedup=True)
                            pos_el.set("x", str(sx))
                            pos_el.set("y", str(sy))
                            pos_el.set("z", str(sz))
                        cd_dirty = True
                else:
                    if up_s.get("has_offset", False):
                        sel_sp = f"/macros/macro[@name='{c_exact}']/connections/connection[@name='{s_conn_exact}']/offset/position"
                        _upsert_diff_op(cd_root, "replace", sel_sp, child_elem=ET.Element("position", {"x": str(sx), "y": str(sy), "z": str(sz)}))
                    else:
                        sel_sc = f"/macros/macro[@name='{c_exact}']/connections/connection[@name='{s_conn_exact}']"
                        off_n = ET.Element("offset")
                        ET.SubElement(off_n, "position", {"x": str(sx), "y": str(sy), "z": str(sz)})
                        _upsert_diff_op(cd_root, "add", sel_sc, child_elem=off_n, extra_attrs={"pos": "prepend"})
                    cd_dirty = True

            for _, up_s in unchanged_up_secs:
                s_conn_exact = up_s["conn_name"]
                for op in list(cd_root):
                    if _is_xml_elem(op) and op.tag.lower() in ("replace", "add"):
                        sk = _sel_targets_sector_conn_pos(op.get("sel", ""), c_exact, s_conn_exact)
                        if sk in ("pos_elem", "offset_elem") or (sk == "conn_elem" and op.tag.lower() == "add" and _find_child_ci(op, "offset") is not None):
                            cd_root.remove(op)
                            cd_dirty = True

            if added_up_secs:
                sel_c_conns = f"/macros/macro[@name='{c_exact}']/connections"
                add_conns_op = next(
                    (op for op in cd_root if _is_xml_elem(op) and op.tag.lower() == "add" and (op.get("sel") or "").strip().rstrip("/") == sel_c_conns),
                    None,
                )
                if add_conns_op is None:
                    add_conns_op = ET.SubElement(cd_root, "add", {"sel": sel_c_conns})
                    cd_dirty = True

                for sp in added_up_secs:
                    sx, sy, sz = int(sp["pos_x"]), int(sp["pos_y"]), int(sp["pos_z"])
                    sc_el = next(
                        (ch for ch in add_conns_op if _is_xml_elem(ch) and ch.tag.lower() == "connection" and (ch.get("name") or "").strip().lower() == sp["conn_name"].lower()),
                        None,
                    )
                    if sc_el is None:
                        sc_el = ET.SubElement(add_conns_op, "connection", {"name": sp["conn_name"], "ref": "sectors"})
                        if sx != 0 or sy != 0 or sz != 0:
                            so_el = ET.SubElement(sc_el, "offset")
                            ET.SubElement(so_el, "position", {"x": str(sx), "y": str(sy), "z": str(sz)})
                        ET.SubElement(sc_el, "macro", {"ref": sp["macro_exact"], "connection": "cluster"})
                        cd_dirty = True
                    else:
                        cur_x, cur_y, cur_z = _parse_pos_xyz(sc_el)
                        if (int(round(cur_x)), int(round(cur_y)), int(round(cur_z))) != (sx, sy, sz):
                            if sx == 0 and sy == 0 and sz == 0:
                                old_off = _find_child_ci(sc_el, "offset")
                                if old_off is not None:
                                    sc_el.remove(old_off)
                            else:
                                so_el = _ensure_child_ci(sc_el, "offset", insert_index=0, dedup=True)
                                sp_el = _ensure_child_ci(so_el, "position", dedup=True)
                                sp_el.set("x", str(sx))
                                sp_el.set("y", str(sy))
                                sp_el.set("z", str(sz))
                            cd_dirty = True

                before_add_sz = len(written_set)
                _ensure_sector_and_zone_macros_on_disk(eff_prefix, clean_cid, added_up_secs)
                if len(written_set) > before_add_sz:
                    diff_touched = True

            if cd_dirty or (not cd_exists and (env_differs or added_up_secs or moved_up_secs)):
                _write_xml_file(cd_root, c_diff_fp)
                written_set.add(os.path.normcase(c_diff_fp))
                diff_touched = True

        def _sync_upstream_ident(
            target_md_vfs_rel,
            target_macro_exact,
            up_has_ident,
            up_has_desc_attr,
            up_n_pg, up_n_id, up_name_txt,
            up_d_pg, up_d_id, up_desc_txt,
            des_n_pg, des_n_id, des_name_txt,
            des_d_pg, des_d_id, des_desc_txt,
        ):
            nonlocal diff_touched
            n_pg, n_id = int(des_n_pg or 0), int(des_n_id or 0)
            un_pg, un_id = int(up_n_pg or 0), int(up_n_id or 0)
            d_pg, d_id = int(des_d_pg or 0), int(des_d_id or 0)
            ud_pg, ud_id = int(up_d_pg or 0), int(up_d_id or 0)

            n_ref_diff = (n_pg, n_id) != (un_pg, un_id)
            n_txt_diff = (des_name_txt or "").strip() != (up_name_txt or "").strip()
            d_ref_diff = (d_pg, d_id) != (ud_pg, ud_id)
            d_txt_diff = (des_desc_txt or "").strip() != (up_desc_txt or "").strip()

            if n_ref_diff or n_txt_diff:
                _schedule_t_sync(n_pg, n_id, des_name_txt, is_owned_entity=False)
            if d_ref_diff or d_txt_diff:
                _schedule_t_sync(d_pg, d_id, des_desc_txt, is_owned_entity=False)

            want_nm_attr = None
            if n_ref_diff:
                want_nm_attr = _format_ident_ref(n_pg, n_id, des_name_txt)
            elif n_txt_diff and n_pg == 0 and n_id == 0 and (des_name_txt or "").strip():
                want_nm_attr = des_name_txt.strip()

            want_ds_attr = None
            if d_ref_diff:
                want_ds_attr = _format_ident_ref(d_pg, d_id, des_desc_txt)
            elif d_txt_diff and (des_desc_txt or "").strip():
                if d_pg > 0 and d_id > 0 and not up_has_desc_attr:
                    want_ds_attr = f"{{{d_pg},{d_id}}}"
                elif d_pg == 0 and d_id == 0:
                    want_ds_attr = des_desc_txt.strip()

            if want_nm_attr is None and want_ds_attr is None:
                return

            md_diff_fp = _resolve_mod_target_vfs_file(mod_dir, target_md_vfs_rel, "libraries/mapdefaults.xml")
            mdd_exists = os.path.isfile(md_diff_fp)
            mdd_root = _parse_xml_preserving_comments(md_diff_fp).getroot() if mdd_exists else ET.Element("diff")
            if mdd_root.tag.lower() != "diff":
                mdd_root = ET.Element("diff")
                mdd_exists = False
            mdd_dirty = not mdd_exists
            mac_esc = re.escape(target_macro_exact)

            if up_has_ident:
                if want_nm_attr is not None:
                    nm_re = re.compile(rf"dataset\[@macro=['\"]{mac_esc}['\"]\]/properties/identification/@name$", re.IGNORECASE)
                    ex_nm = [op for op in mdd_root if _is_xml_elem(op) and op.tag.lower() == "replace" and nm_re.search((op.get("sel") or "").strip())]
                    if len(ex_nm) != 1 or (ex_nm[0].text or "").strip() != want_nm_attr:
                        sel_nm = f"/defaults/dataset[@macro='{target_macro_exact}']/properties/identification/@name"
                        _upsert_diff_op(mdd_root, "replace", sel_nm, text_value=want_nm_attr, match_fn=lambda op, rx=nm_re: bool(rx.search((op.get("sel") or "").strip())))
                        mdd_dirty = True
                if want_ds_attr is not None and want_ds_attr != "":
                    ds_rep_re = re.compile(rf"dataset\[@macro=['\"]{mac_esc}['\"]\]/properties/identification/@description$", re.IGNORECASE)
                    ds_add_re = re.compile(rf"dataset\[@macro=['\"]{mac_esc}['\"]\]/properties/identification$", re.IGNORECASE)
                    if up_has_desc_attr:
                        ex_ds = [op for op in mdd_root if _is_xml_elem(op) and op.tag.lower() == "replace" and ds_rep_re.search((op.get("sel") or "").strip())]
                        if len(ex_ds) != 1 or (ex_ds[0].text or "").strip() != want_ds_attr:
                            sel_ds = f"/defaults/dataset[@macro='{target_macro_exact}']/properties/identification/@description"
                            _upsert_diff_op(mdd_root, "replace", sel_ds, text_value=want_ds_attr, match_fn=lambda op, rx=ds_rep_re: bool(rx.search((op.get("sel") or "").strip())))
                            mdd_dirty = True
                    else:
                        ex_add = [op for op in mdd_root if _is_xml_elem(op) and op.tag.lower() == "add" and ds_add_re.search((op.get("sel") or "").strip()) and (op.get("type") or "").strip() == "@description"]
                        if len(ex_add) != 1 or (ex_add[0].text or "").strip() != want_ds_attr:
                            sel_id = f"/defaults/dataset[@macro='{target_macro_exact}']/properties/identification"
                            _upsert_diff_op(mdd_root, "add", sel_id, text_value=want_ds_attr, extra_attrs={"type": "@description"}, match_fn=lambda op, rx=ds_add_re: bool(rx.search((op.get("sel") or "").strip())) and (op.get("type") or "").strip() == "@description")
                            mdd_dirty = True
            else:
                id_attrs = {}
                if want_nm_attr:
                    id_attrs["name"] = want_nm_attr
                if want_ds_attr:
                    id_attrs["description"] = want_ds_attr
                if id_attrs:
                    pr_re = re.compile(rf"dataset\[@macro=['\"]{mac_esc}['\"]\]/properties$", re.IGNORECASE)
                    sel_pr = f"/defaults/dataset[@macro='{target_macro_exact}']/properties"
                    _upsert_diff_op(mdd_root, "add", sel_pr, child_elem=ET.Element("identification", id_attrs), match_fn=lambda op, rx=pr_re: bool(rx.search((op.get("sel") or "").strip())) and _find_child_ci(op, "identification") is not None)
                    mdd_dirty = True

            if mdd_dirty:
                _write_xml_file(mdd_root, md_diff_fp)
                written_set.add(os.path.normcase(md_diff_fp))
                diff_touched = True

        _sync_upstream_ident(
            up_c.get("md_vfs_rel", "libraries/mapdefaults.xml"),
            up_c.get("md_macro_exact") or c_macro,
            bool(up_c.get("md_has_ident", False)),
            bool(up_c.get("md_has_desc_attr", False)),
            up_c.get("t_name_page", 0), up_c.get("t_name_id", 0), up_c.get("ingame_name", ""),
            up_c.get("t_desc_page", 0), up_c.get("t_desc_id", 0), up_c.get("description", ""),
            c_spec["t_name_page"], c_spec["t_name_id"], c_spec["ingame_name"],
            c_spec["t_desc_page"], c_spec["t_desc_id"], c_spec["description"],
        )

        for sp in sec_specs:
            up_s = up_secs.get(sp["conn_name"].lower()) or up_secs_by_macro.get(sp["macro_exact"].lower())
            if up_s is not None:
                _sync_upstream_ident(
                    up_s.get("md_vfs_rel", "libraries/mapdefaults.xml"),
                    up_s.get("md_macro_exact") or sp["macro_exact"],
                    bool(up_s.get("md_has_ident", False)),
                    bool(up_s.get("md_has_desc_attr", False)),
                    up_s.get("t_name_page", 0), up_s.get("t_name_id", 0), up_s.get("ingame_name", ""),
                    up_s.get("t_desc_page", 0), up_s.get("t_desc_id", 0), up_s.get("description", ""),
                    sp["t_name_page"], sp["t_name_id"], sp["ingame_name"],
                    sp["t_desc_page"], sp["t_desc_id"], sp["description"],
                )
            else:
                _schedule_t_sync(sp["t_name_page"], sp["t_name_id"], sp["ingame_name"], is_owned_entity=True)
                _schedule_t_sync(sp["t_desc_page"], sp["t_desc_id"], sp["description"], is_owned_entity=True)
                md_local_fp = os.path.join(mod_dir, "libraries", "mapdefaults.xml")
                mdl_exists = os.path.isfile(md_local_fp)
                mdl_root = _parse_xml_preserving_comments(md_local_fp).getroot() if mdl_exists else ET.Element("diff")
                mdl_dirty = not mdl_exists
                if mdl_root.tag.lower() == "diff":
                    mdl_cont = next((ch for ch in mdl_root if _is_xml_elem(ch) and ch.tag.lower() == "add"), None)
                    if mdl_cont is None:
                        mdl_cont = ET.SubElement(mdl_root, "add", {"sel": "/defaults"})
                        mdl_dirty = True
                else:
                    mdl_cont = mdl_root
                ds_s_el = next((d for d in mdl_root.findall(".//dataset") if (d.get("macro") or "").strip().lower() == sp["macro_exact"].lower()), None)
                s_nm_ref = _format_ident_ref(sp["t_name_page"], sp["t_name_id"], sp["ingame_name"] or sp["sector_id"])
                s_ds_ref = _format_ident_ref(sp["t_desc_page"], sp["t_desc_id"], sp["description"]) if (sp["description"] or (int(sp["t_desc_page"] or 0) > 0 and int(sp["t_desc_id"] or 0) > 0)) else ""
                if ds_s_el is None:
                    ds_s_el = ET.SubElement(mdl_cont, "dataset", {"macro": sp["macro_exact"]})
                    pr_s_el = ET.SubElement(ds_s_el, "properties")
                    ia = {"name": s_nm_ref}
                    if s_ds_ref:
                        ia["description"] = s_ds_ref
                    ET.SubElement(pr_s_el, "identification", ia)
                    mdl_dirty = True
                else:
                    pr_s_el = _ensure_child_ci(ds_s_el, "properties", dedup=True)
                    id_s_el = _ensure_child_ci(pr_s_el, "identification", insert_index=0, dedup=True)
                    if id_s_el.get("name", "") != s_nm_ref or id_s_el.get("description", "") != s_ds_ref:
                        id_s_el.set("name", s_nm_ref)
                        if s_ds_ref:
                            id_s_el.set("description", s_ds_ref)
                        elif "description" in id_s_el.attrib:
                            del id_s_el.attrib["description"]
                        mdl_dirty = True
                if mdl_dirty:
                    _write_xml_file(mdl_root, md_local_fp)
                    written_set.add(os.path.normcase(md_local_fp))
                    diff_touched = True

        for sp in sec_specs:
            up_s = up_secs.get(sp["conn_name"].lower()) or up_secs_by_macro.get(sp["macro_exact"].lower())
            if up_s is None:
                continue
            z_specs_in_sec = sp.get("zones") or []
            if not z_specs_in_sec:
                continue

            up_sm = up_sector_macros.get(up_s["macro_ref"].lower(), {})
            up_s_zones = up_sm.get("zones", {})
            up_s_zones_by_macro = {z["macro_ref"].lower(): z for z in up_s_zones.values() if z.get("macro_ref")}
            s_vfs_rel = up_sm.get("vfs_rel") or "maps/xu_ep2_universe/sectors.xml"
            s_exact = up_sm.get("macro_name") or up_s["macro_ref"]
            s_diff_fp = _resolve_mod_target_vfs_file(mod_dir, s_vfs_rel, "maps/xu_ep2_universe/sectors.xml")
            s_diff_on_disk = os.path.isfile(s_diff_fp) or (os.path.normcase(os.path.abspath(s_diff_fp)) in diff_doc_cache)

            for z_sp in z_specs_in_sec:
                up_z = up_s_zones.get(z_sp["conn_name"].lower()) or up_s_zones_by_macro.get(z_sp["macro_exact"].lower())
                if up_z is None:
                    if z_sp.get("pos_modified") and s_diff_on_disk:
                        s_doc = _get_cached_diff_doc(s_diff_fp)
                        zc_added = next(
                            (
                                c for c in s_doc["root"].findall(".//connection[@ref='zones']")
                                if (c.get("name") or "").strip().lower() == z_sp["conn_name"].lower()
                                or (c.find("macro") is not None and (c.find("macro").get("ref") or "").strip().lower() == z_sp["macro_exact"].lower())
                            ),
                            None,
                        )
                        if zc_added is not None:
                            cur_x, cur_y, cur_z = _parse_pos_xyz(zc_added)
                            if not _pos_x4_match((cur_x, cur_y, cur_z), z_sp["pos_x4"], tol_m=1.0):
                                _set_conn_offset_pos_quat(zc_added, z_sp["pos_x4"], always_write_pos=True)
                                s_doc["dirty"] = True
                                diff_touched = True
                else:
                    up_z_pos = (float(up_z["x"]), float(up_z["y"]), float(up_z["z"]))
                    z_differs = not _pos_x4_match(z_sp["pos_x4"], up_z_pos, tol_m=1.0)
                    zconn_exact = up_z["conn_name"]
                    if z_differs:
                        s_doc = _get_cached_diff_doc(s_diff_fp)
                        s_diff_on_disk = True
                        sd_root = s_doc["root"]
                        want_tag = "replace" if up_z.get("has_offset", True) else "add"
                        for op_old in list(sd_root):
                            if _is_macro_conn_offset_diff_op(op_old, s_exact, zconn_exact) and op_old.tag.lower() != want_tag:
                                sd_root.remove(op_old)
                                s_doc["dirty"] = True
                        existing_z_ops = [
                            op for op in list(sd_root)
                            if _is_macro_conn_offset_diff_op(op, s_exact, zconn_exact) and op.tag.lower() == want_tag
                        ]
                        need_z_write = True
                        if len(existing_z_ops) == 1:
                            ex_x, ex_y, ex_z = _parse_pos_xyz(existing_z_ops[0])
                            if _pos_x4_match((ex_x, ex_y, ex_z), z_sp["pos_x4"], tol_m=1.0):
                                need_z_write = False
                        if need_z_write:
                            off_node = _build_map_offset_elem(z_sp["pos_x4"], always_write_pos=True)
                            if want_tag == "replace":
                                sel_zo = f"/macros/macro[@name='{s_exact}']/connections/connection[@name='{zconn_exact}']/offset"
                                _upsert_diff_op(
                                    sd_root, "replace", sel_zo, child_elem=off_node,
                                    match_fn=lambda op, sm=s_exact, zc=zconn_exact: _is_macro_conn_offset_diff_op(op, sm, zc),
                                )
                            else:
                                sel_zc = f"/macros/macro[@name='{s_exact}']/connections/connection[@name='{zconn_exact}']"
                                _upsert_diff_op(
                                    sd_root, "add", sel_zc, child_elem=off_node, extra_attrs={"pos": "prepend"},
                                    match_fn=lambda op, sm=s_exact, zc=zconn_exact: _is_macro_conn_offset_diff_op(op, sm, zc),
                                )
                            s_doc["dirty"] = True
                            diff_touched = True
                    elif s_diff_on_disk:
                        s_doc = _get_cached_diff_doc(s_diff_fp)
                        for op_old in list(s_doc["root"]):
                            if _is_macro_conn_offset_diff_op(op_old, s_exact, zconn_exact):
                                s_doc["root"].remove(op_old)
                                s_doc["dirty"] = True
                                diff_touched = True

                gates_in_zone = z_sp.get("gates") or []
                if not gates_in_zone:
                    continue

                up_zm = up_zone_macros.get(z_sp["macro_exact"].lower())
                default_z_vfs = re.sub(r"sectors\.xml$", "zones.xml", s_vfs_rel, flags=re.IGNORECASE)
                if default_z_vfs == s_vfs_rel:
                    default_z_vfs = "maps/xu_ep2_universe/zones.xml"
                z_vfs_rel = (up_zm.get("vfs_rel") if up_zm else None) or default_z_vfs
                z_exact = (up_zm.get("macro_name") if up_zm else None) or z_sp["macro_exact"]
                z_diff_fp = _resolve_mod_target_vfs_file(mod_dir, z_vfs_rel, "maps/xu_ep2_universe/zones.xml")
                z_diff_on_disk = os.path.isfile(z_diff_fp) or (os.path.normcase(os.path.abspath(z_diff_fp)) in diff_doc_cache)
                up_z_gates = up_zm.get("gates", {}) if up_zm else {}

                for g_sp in gates_in_zone:
                    up_g = up_z_gates.get(g_sp["conn_name"].lower())
                    if up_zm is None or up_g is None:
                        if g_sp.get("modified"):
                            updated_custom_gate = False
                            if z_diff_on_disk:
                                z_doc = _get_cached_diff_doc(z_diff_fp)
                                for cand_parent in z_doc["root"].iter():
                                    if not _is_xml_elem(cand_parent) or cand_parent.tag.lower() != "connection":
                                        continue
                                    if (cand_parent.get("ref") or "").strip().lower() == "gates" and (cand_parent.get("name") or "").strip().lower() == g_sp["conn_name"].lower():
                                        cur_gx, cur_gy, cur_gz = _parse_pos_xyz(cand_parent)
                                        cur_gq, cur_hq = _parse_quat_wxyz(cand_parent)
                                        if not (_pos_x4_match((cur_gx, cur_gy, cur_gz), g_sp["pos_x4"], tol_m=1.0) and _quats_x4_match(cur_gq, g_sp["quat_x4"])):
                                            _set_conn_offset_pos_quat(
                                                cand_parent,
                                                g_sp["pos_x4"],
                                                quat_x4=g_sp["quat_x4"],
                                                always_write_pos=True,
                                                force_write_quat=bool(cur_hq or not _quat_x4_is_identity(g_sp["quat_x4"])),
                                            )
                                            z_doc["dirty"] = True
                                            diff_touched = True
                                        updated_custom_gate = True
                                        break
                            if not updated_custom_gate:
                                for mz_doc in _get_mod_zone_macro_docs().values():
                                    for zm_el in mz_doc["root"].findall(".//macro[@class='zone']"):
                                        if (zm_el.get("name") or "").strip().lower() != z_sp["macro_exact"].lower():
                                            continue
                                        for gc_el in zm_el.findall(".//connection[@ref='gates']"):
                                            if (gc_el.get("name") or "").strip().lower() == g_sp["conn_name"].lower():
                                                cur_gx, cur_gy, cur_gz = _parse_pos_xyz(gc_el)
                                                cur_gq, cur_hq = _parse_quat_wxyz(gc_el)
                                                if not (_pos_x4_match((cur_gx, cur_gy, cur_gz), g_sp["pos_x4"], tol_m=1.0) and _quats_x4_match(cur_gq, g_sp["quat_x4"])):
                                                    _set_conn_offset_pos_quat(
                                                        gc_el,
                                                        g_sp["pos_x4"],
                                                        quat_x4=g_sp["quat_x4"],
                                                        always_write_pos=True,
                                                        force_write_quat=bool(cur_hq or not _quat_x4_is_identity(g_sp["quat_x4"])),
                                                    )
                                                    mz_doc["dirty"] = True
                                                    diff_touched = True
                                                updated_custom_gate = True
                                                break
                    else:
                        up_g_pos = (float(up_g["x"]), float(up_g["y"]), float(up_g["z"]))
                        up_g_quat = (
                            float(up_g.get("qw", 1.0)),
                            float(up_g.get("qx", 0.0)),
                            float(up_g.get("qy", 0.0)),
                            float(up_g.get("qz", 0.0)),
                        )
                        g_pos_same = _pos_x4_match(g_sp["pos_x4"], up_g_pos, tol_m=1.0)
                        g_quat_same = _quats_x4_match(g_sp["quat_x4"], up_g_quat)
                        gc_exact = up_g["conn_name"]

                        if not (g_pos_same and g_quat_same):
                            z_doc = _get_cached_diff_doc(z_diff_fp)
                            z_diff_on_disk = True
                            zd_root = z_doc["root"]
                            want_g_tag = "replace" if up_g.get("has_offset", True) else "add"
                            for op_old in list(zd_root):
                                if _is_macro_conn_offset_diff_op(op_old, z_exact, gc_exact) and op_old.tag.lower() != want_g_tag:
                                    zd_root.remove(op_old)
                                    z_doc["dirty"] = True
                            existing_g_ops = [
                                op for op in list(zd_root)
                                if _is_macro_conn_offset_diff_op(op, z_exact, gc_exact) and op.tag.lower() == want_g_tag
                            ]
                            need_g_write = True
                            if len(existing_g_ops) == 1:
                                ex_gx, ex_gy, ex_gz = _parse_pos_xyz(existing_g_ops[0])
                                ex_gq, _ = _parse_quat_wxyz(existing_g_ops[0])
                                if _pos_x4_match((ex_gx, ex_gy, ex_gz), g_sp["pos_x4"], tol_m=1.0) and _quats_x4_match(ex_gq, g_sp["quat_x4"]):
                                    need_g_write = False
                            if need_g_write:
                                force_q = bool(up_g.get("has_quat", False) or not _quat_x4_is_identity(g_sp["quat_x4"]))
                                off_node = _build_map_offset_elem(
                                    g_sp["pos_x4"],
                                    quat_x4=g_sp["quat_x4"],
                                    always_write_pos=True,
                                    force_write_quat=force_q,
                                )
                                if want_g_tag == "replace":
                                    sel_go = f"/macros/macro[@name='{z_exact}']/connections/connection[@name='{gc_exact}']/offset"
                                    _upsert_diff_op(
                                        zd_root, "replace", sel_go, child_elem=off_node,
                                        match_fn=lambda op, zm=z_exact, gc=gc_exact: _is_macro_conn_offset_diff_op(op, zm, gc),
                                    )
                                else:
                                    sel_gc = f"/macros/macro[@name='{z_exact}']/connections/connection[@name='{gc_exact}']"
                                    _upsert_diff_op(
                                        zd_root, "add", sel_gc, child_elem=off_node, extra_attrs={"pos": "prepend"},
                                        match_fn=lambda op, zm=z_exact, gc=gc_exact: _is_macro_conn_offset_diff_op(op, zm, gc),
                                    )
                                z_doc["dirty"] = True
                                diff_touched = True
                        elif z_diff_on_disk:
                            z_doc = _get_cached_diff_doc(z_diff_fp)
                            for op_old in list(z_doc["root"]):
                                if _is_macro_conn_offset_diff_op(op_old, z_exact, gc_exact):
                                    z_doc["root"].remove(op_old)
                                    z_doc["dirty"] = True
                                    diff_touched = True

        if diff_touched:
            stats["diff_synced"] += 1

    for d_entry in diff_doc_cache.values():
        if not d_entry["dirty"]:
            continue
        has_elem_children = any(_is_xml_elem(ch) for ch in d_entry["root"])
        if not has_elem_children:
            if d_entry["existed"] and os.path.isfile(d_entry["fp"]):
                try:
                    os.remove(d_entry["fp"])
                except OSError:
                    pass
        else:
            _write_xml_file(d_entry["root"], d_entry["fp"])
            written_set.add(os.path.normcase(d_entry["fp"]))

    for mz_doc in mod_zone_xml_cache.values():
        if mz_doc["dirty"]:
            _write_xml_file(mz_doc["root"], mz_doc["fp"])
            written_set.add(os.path.normcase(mz_doc["fp"]))

    u_data_cached = _UNIVERSE_CACHE.get("data")
    for pg_int, entries_l in t_adds_by_page.items():
        if entries_l:
            for w_fp in upsert_mod_tfile_entries(mod_dir, pg_int, entries_l):
                written_set.add(os.path.normcase(w_fp))
            if u_data_cached and isinstance(u_data_cached.get("t_pages"), dict):
                pdict = u_data_cached["t_pages"].setdefault(str(pg_int), {})
                for tid_w, txt_w in entries_l:
                    pdict[str(tid_w)] = txt_w

    if t_replaces:
        for w_fp in upsert_mod_tfile_replaces(mod_dir, t_replaces):
            written_set.add(os.path.normcase(w_fp))
        if u_data_cached and isinstance(u_data_cached.get("t_pages"), dict):
            for pg_int, tid_int, txt_w in t_replaces:
                u_data_cached["t_pages"].setdefault(str(pg_int), {})[str(tid_int)] = txt_w

    invalidate_universe_cache(clear_data=False)
    msg = (
        f"Galaxy synced to '{ext_folder_name}': "
        f"{stats['owned_synced']} mod cluster(s), {stats['diff_synced']} diff(s), "
        f"{len(written_set)} XML file(s) written."
    )
    return True, msg, sorted(written_set), stats

