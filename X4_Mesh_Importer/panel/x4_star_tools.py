import bpy
import bmesh
import colorsys
import math
import os
import random
import re
import struct
import xml.etree.ElementTree as ET
import zlib
import numpy as np
from mathutils import Vector, Matrix, Quaternion
from bpy_extras import view3d_utils


STAR_PREVIEW_COL_NAME = "Star Preview (No Export)"
LEGACY_STAR_PREVIEW_COL_NAME = "Star Preview"
STAR_PREVIEW_OBJ_NAME = "X4_Starfield_Preview"
STAR_PREVIEW_MAT_NAME = "X4_Star_Preview_Mat"

_LENS_EFFECTS_FILE_CACHE = {"sig": None, "catalog": {}, "all": [], "sun": []}
_LENS_ENUM_ITEMS_CACHE = [("none", "none", "No lens flare / star effect")]
_LENSFLARE_PARTS_CACHE = {"sig": None, "parts": {}}
_LENSFLARE_XMF_CACHE = {}
_LENSFLARE_MATLIB_CACHE = {"sig": None, "xml_cache": {}}

_XMF_TYPE_MAPPING = {
    0: (4, 'f'),
    1: (8, 'ff'),
    2: (12, 'fff'),
    3: (16, 'ffff'),
    4: (4, '4B'),
    5: (4, '4B'),
    6: (4, '2h'),
    7: (8, '4h'),
    15: (4, '2e'),
    16: (8, '4e'),
}

_CAMERA_GHOST_PREFIXES = ("msec", "asec", "sec", "dot", "ring", "special")


def _natural_str_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', str(s))]


def _srgb_to_linear(c):
    if c <= 0.04045:
        return max(0.0, c / 12.92)
    return ((c + 0.055) / 1.055) ** 2.4


def _shift_rgb_hue_deg(r, g, b, hue_deg):
    if abs(hue_deg) < 1e-4:
        return r, g, b
    mx = max(r, g, b, 1.0)
    rn, gn, bn = r / mx, g / mx, b / mx
    h, s, v = colorsys.rgb_to_hsv(max(0.0, rn), max(0.0, gn), max(0.0, bn))
    h = (h + (hue_deg / 360.0)) % 1.0
    ro, go, bo = colorsys.hsv_to_rgb(h, s, v)
    return ro * mx, go * mx, bo * mx


def _resolve_root_path(context=None):
    ctx = context or bpy.context
    scene = getattr(ctx, "scene", None) if ctx else None
    from .. import x4_mod_paths

    candidates = []
    if scene is not None:
        for attr in ("x4_root_dir", "x4_current_root_path"):
            val = getattr(scene, attr, "")
            if val:
                candidates.append(val)
        cs_props = getattr(scene, "x4cs_props", None)
        if cs_props and getattr(cs_props, "root_path", ""):
            candidates.append(cs_props.root_path)

    saved_cluster_root = x4_mod_paths.get_saved_cluster_root_path()
    if saved_cluster_root:
        candidates.append(saved_cluster_root)

    try:
        pkg_name = __package__.split(".")[0] if __package__ else "X4_Mesh_Importer"
        prefs_addons = getattr(getattr(ctx, "preferences", None), "addons", {})
        if pkg_name in prefs_addons:
            prefs = prefs_addons[pkg_name].preferences
            for attr in ("x4_Data_folder", "p1_assets_path", "p1_data_path"):
                val = getattr(prefs, attr, "")
                if val:
                    candidates.append(val)
    except Exception:
        pass

    fb = x4_mod_paths._find_fallback_unpacked_x4_root(context=ctx)
    if fb:
        candidates.append(fb)

    for cand in candidates:
        if cand and os.path.isfile(os.path.join(cand, "libraries", "lens_effects.xml")):
            return cand
    for cand in candidates:
        if cand and os.path.isfile(os.path.join(cand, "libraries", "material_library.xml")):
            return cand
    for cand in candidates:
        if cand and os.path.isdir(cand):
            return cand
    return ""


def apply_egosoft_skipexport(obj):
    if obj is None:
        return False
    obj["x4_is_preview"] = True
    applied = False
    for grp_name in ("Meshflags", "GeometryTags", "ConnectionTags", "Stuff"):
        if hasattr(obj, grp_name):
            grp = getattr(obj, grp_name)
            if hasattr(grp, "skipexport"):
                try:
                    setattr(grp, "skipexport", True)
                    applied = True
                except Exception:
                    try:
                        grp["skipexport"] = True
                        applied = True
                    except Exception:
                        pass
                break
    obj["skipexport"] = True
    return applied


def _parse_float_attr(elem, key, default=0.0):
    val = elem.get(key)
    if val is None:
        return float(default)
    try:
        return float(val)
    except (ValueError, TypeError):
        return float(default)


def _extract_lenseffect_def(le_node):
    name = (le_node.get("name") or "").strip()
    if not name:
        return None
    par_node = le_node.find("parameters")
    params = dict(par_node.attrib) if par_node is not None else {}
    elements = []
    for el in le_node.findall(".//element"):
        if (el.get("active") or "1").strip() == "0":
            continue
        part = (el.get("part") or "").strip()
        if not part:
            continue
        min_sz = _parse_float_attr(el, "minsize", 0.0)
        max_sz = _parse_float_attr(el, "maxsize", min_sz)
        elements.append({
            "name": (el.get("name") or "").strip(),
            "part": part,
            "position": _parse_float_attr(el, "position", 1.0),
            "minsize": min_sz,
            "maxsize": max_sz,
            "glow": (el.get("glow") or "0").strip() == "1",
            "rotation": _parse_float_attr(el, "rotation", 0.0),
            "facecamera": (el.get("facecamera") or "1").strip() != "0",
        })
    return {"name": name, "params": params, "elements": elements}


def _parse_lens_effects_xml_into_catalog(filepath, catalog):
    try:
        root = ET.parse(filepath).getroot()
    except Exception:
        return
    if root.tag.lower() == "diff":
        for op in root:
            tag = op.tag.lower()
            if tag in ("add", "replace"):
                for le in op.findall(".//lenseffect"):
                    d = _extract_lenseffect_def(le)
                    if d:
                        catalog[d["name"]] = d
            elif tag == "remove":
                sel = op.get("sel") or ""
                m = re.search(r"lenseffect\[@name=['\"]([^'\"]+)['\"]\]", sel)
                if m:
                    catalog.pop(m.group(1), None)
    else:
        for le in root.findall(".//lenseffect"):
            d = _extract_lenseffect_def(le)
            if d:
                catalog[d["name"]] = d


def get_lens_effects_catalog(context=None):
    from .. import x4_mod_paths
    ctx = context or bpy.context
    scene = getattr(ctx, "scene", None) if ctx else None
    xml_path = getattr(scene, "x4_current_xml_path", "") if scene else ""
    root_path = _resolve_root_path(ctx)

    files_to_read = []
    seen_files = set()

    def _add_file(fp):
        if fp and os.path.isfile(fp):
            norm = os.path.normcase(os.path.abspath(fp))
            if norm not in seen_files:
                seen_files.add(norm)
                try:
                    mtime = os.path.getmtime(fp)
                except OSError:
                    mtime = 0
                files_to_read.append((fp, mtime))

    if root_path:
        _add_file(os.path.join(root_path, "libraries", "lens_effects.xml"))
    for _, ext_dir in x4_mod_paths.get_extension_dirs(root_path, context=ctx, xml_path=xml_path):
        _add_file(os.path.join(ext_dir, "libraries", "lens_effects.xml"))

    sig = tuple((os.path.normcase(fp), mt) for fp, mt in files_to_read)
    if sig and _LENS_EFFECTS_FILE_CACHE["sig"] == sig and _LENS_EFFECTS_FILE_CACHE["all"]:
        return _LENS_EFFECTS_FILE_CACHE["catalog"]

    catalog = {"none": {"name": "none", "params": {}, "elements": []}}
    for fp, _ in files_to_read:
        _parse_lens_effects_xml_into_catalog(fp, catalog)

    if len(catalog) <= 1:
        for fallback_name in (
            "sun_a", "sun_albion", "sun_b", "sun_c",
            "sun_c_01", "sun_c_08", "sun_c_9", "sun_c_10", "sun_c_11",
            "sun_c_12", "sun_c_13", "sun_c_14", "sun_c_17", "sun_c_18",
            "sun_c_19", "sun_c_21", "sun_c_22", "sun_c_24", "sun_c_27",
            "sun_c_28", "sun_c_29", "sun_c_30", "sun_c_31", "sun_c_400",
            "sun_c_402", "sun_c_404", "sun_c_409", "sun_c_410", "sun_c_412",
            "sun_c_413", "sun_c_423", "sun_corona_v1", "sun_corona_v2",
            "sun_corona_v2blue", "sun_corona_v4", "sun_dragonfyre",
            "sun_maelstrom", "sun_ol", "sun_ol2", "sun_t",
        ):
            catalog[fallback_name] = {"name": fallback_name, "params": {}, "elements": []}

    others = sorted((k for k in catalog.keys() if k.lower() != "none"), key=_natural_str_key)
    all_list = ["none"] + others
    sun_list = ["none"] + [
        k for k in others
        if any(tok in k.lower() for tok in ("sun", "star", "corona", "dwarf", "giant", "pulsar", "nova", "mercury"))
        and (bool(catalog[k]["elements"]) or not files_to_read)
    ]

    _LENS_EFFECTS_FILE_CACHE["sig"] = sig
    _LENS_EFFECTS_FILE_CACHE["catalog"] = catalog
    _LENS_EFFECTS_FILE_CACHE["all"] = all_list
    _LENS_EFFECTS_FILE_CACHE["sun"] = sun_list
    return catalog


def get_available_lens_effects(context=None):
    get_lens_effects_catalog(context)
    return _LENS_EFFECTS_FILE_CACHE["all"], _LENS_EFFECTS_FILE_CACHE["sun"]


def _parse_lensflare_component_xml(comp_xml_path, root_path, ext_dirs, parts_dict):
    try:
        root = ET.parse(comp_xml_path).getroot()
    except Exception:
        return

    geom_rel = ""
    src_node = root.find(".//source[@geometry]")
    if src_node is not None:
        geom_rel = (src_node.get("geometry") or "").strip().replace("/", os.sep).replace("\\", os.sep)

    data_dirs = []
    comp_dir = os.path.dirname(comp_xml_path)
    comp_stem = os.path.splitext(os.path.basename(comp_xml_path))[0]
    local_data = os.path.join(comp_dir, f"{comp_stem}_data")
    if os.path.isdir(local_data):
        data_dirs.append(local_data)

    if geom_rel:
        low_rel = geom_rel.lower()
        if low_rel.startswith("extensions" + os.sep):
            parts_rel = geom_rel.split(os.sep)
            if len(parts_rel) >= 3:
                ext_id = parts_rel[1].lower()
                sub_rel = os.sep.join(parts_rel[2:])
                for eid, edir in ext_dirs:
                    if eid.lower() == ext_id:
                        cand = os.path.join(edir, sub_rel)
                        if os.path.isdir(cand):
                            data_dirs.append(cand)
            if root_path:
                cand_root = os.path.join(root_path, geom_rel)
                if os.path.isdir(cand_root):
                    data_dirs.append(cand_root)
        else:
            for _, edir in reversed(ext_dirs):
                cand = os.path.join(edir, geom_rel)
                if os.path.isdir(cand):
                    data_dirs.append(cand)
            if root_path:
                cand = os.path.join(root_path, geom_rel)
                if os.path.isdir(cand):
                    data_dirs.append(cand)

    if not data_dirs and root_path:
        fb_data = os.path.join(root_path, "assets", "fx", "lensflares", "lensflares_data")
        if os.path.isdir(fb_data):
            data_dirs.append(fb_data)

    for p_node in root.findall(".//part"):
        pname = (p_node.get("name") or "").strip()
        if not pname:
            continue
        mat_node = p_node.find(".//material[@ref]")
        mat_ref = (mat_node.get("ref") or "").strip() if mat_node is not None else ""
        xmf_path = ""
        for dd in data_dirs:
            cand_xmf = os.path.join(dd, f"{pname}-lod0.xmf")
            if os.path.isfile(cand_xmf):
                xmf_path = cand_xmf
                break
        entry = {"name": pname, "mat_ref": mat_ref, "xmf_path": xmf_path}
        parts_dict[pname.lower()] = entry
        if pname.lower().startswith("part_"):
            short_key = pname[5:].lower()
            if short_key not in parts_dict:
                parts_dict[short_key] = entry


def _get_lensflare_parts_catalog(root_path, context=None):
    from .. import x4_mod_paths
    ctx = context or bpy.context
    scene = getattr(ctx, "scene", None) if ctx else None
    xml_path = getattr(scene, "x4_current_xml_path", "") if scene else ""
    ext_dirs = x4_mod_paths.get_extension_dirs(root_path, context=ctx, xml_path=xml_path)

    comp_files = []
    seen = set()

    def _add_comp(fp):
        if fp and os.path.isfile(fp):
            norm = os.path.normcase(os.path.abspath(fp))
            if norm not in seen:
                seen.add(norm)
                try:
                    mt = os.path.getmtime(fp)
                except OSError:
                    mt = 0
                comp_files.append((fp, mt))

    if root_path:
        _add_comp(os.path.join(root_path, "assets", "fx", "lensflares", "lensflares.xml"))

    for _, edir in ext_dirs:
        _add_comp(os.path.join(edir, "assets", "fx", "lensflares", "lensflares.xml"))
        idx_comp = os.path.join(edir, "index", "components.xml")
        if os.path.isfile(idx_comp):
            try:
                for entry in ET.parse(idx_comp).getroot().findall(".//entry"):
                    ename = (entry.get("name") or "").lower()
                    eval_p = (entry.get("value") or "").strip().replace("/", os.sep).replace("\\", os.sep)
                    if "lensflare" in ename or "lensflare" in eval_p.lower():
                        if not eval_p.lower().endswith(".xml"):
                            eval_p += ".xml"
                        if eval_p.lower().startswith("extensions" + os.sep):
                            sub_parts = eval_p.split(os.sep)
                            if len(sub_parts) >= 3:
                                _add_comp(os.path.join(edir, *sub_parts[2:]))
                        else:
                            _add_comp(os.path.join(edir, eval_p))
            except Exception:
                pass

    sig = tuple((os.path.normcase(fp), mt) for fp, mt in comp_files)
    if sig and _LENSFLARE_PARTS_CACHE["sig"] == sig and _LENSFLARE_PARTS_CACHE["parts"]:
        return _LENSFLARE_PARTS_CACHE["parts"]

    parts_dict = {}
    for fp, _ in comp_files:
        _parse_lensflare_component_xml(fp, root_path, ext_dirs, parts_dict)

    _LENSFLARE_PARTS_CACHE["sig"] = sig
    _LENSFLARE_PARTS_CACHE["parts"] = parts_dict
    return parts_dict


def _load_lensflare_part_xmf(xmf_path):
    if not xmf_path or not os.path.isfile(xmf_path):
        return None
    norm = os.path.normcase(os.path.abspath(xmf_path))
    if norm in _LENSFLARE_XMF_CACHE:
        return _LENSFLARE_XMF_CACHE[norm]

    try:
        with open(xmf_path, "rb") as f:
            file_data = f.read()
        if len(file_data) < 64:
            return None
        magic, _, _, desc_offset, _, num_buffers, desc_size, num_materials, _, _, _ = struct.unpack(
            "<4sBBBBBBBB10sI", file_data[:26]
        )
        if magic[:4] != b"XUMF":
            return None

        buffers = []
        offset = desc_offset
        for _ in range(num_buffers):
            buf_desc = file_data[offset:offset + 60]
            (
                b_type, b_usage_idx, b_data_offset, b_compressed, _,
                b_format, b_comp_size, b_num_items, b_item_size, _, _, b_num_v_elems
            ) = struct.unpack("<IIII4sIIIII16sI", buf_desc)
            v_elems = []
            elem_offset = offset + 60
            for _ in range(16):
                e_type, e_usage, e_usage_idx, _ = struct.unpack("<IBB2s", file_data[elem_offset:elem_offset + 8])
                if b_num_v_elems > 0 and e_type != 0xFFFFFFFF and len(v_elems) < b_num_v_elems:
                    v_elems.append((e_type, e_usage, e_usage_idx))
                elem_offset += 8
            if b_num_v_elems == 0 and b_type != 30:
                if b_type in (0, 1):
                    e_usage = 0
                elif b_type in (2, 3):
                    e_usage = 3
                elif b_type == 4:
                    e_usage = 6
                elif b_type == 8:
                    e_usage = 10
                else:
                    e_usage = 5
                v_elems.append((b_format, e_usage, b_usage_idx))
            buffers.append({
                "type": b_type,
                "data_offset": b_data_offset,
                "compressed": b_compressed,
                "comp_size": b_comp_size,
                "num_items": b_num_items,
                "item_size": b_item_size,
                "v_elems": v_elems,
            })
            offset += desc_size

        base_file_offset = offset + num_materials * 136
        vertex_buffers = []
        index_buffer = None
        for buf in buffers:
            raw = file_data[base_file_offset + buf["data_offset"]:base_file_offset + buf["data_offset"] + buf["comp_size"]]
            data = zlib.decompress(raw) if buf["compressed"] != 0 else raw
            buf["data"] = data
            if buf["type"] == 30:
                index_buffer = buf
            else:
                vertex_buffers.append(buf)

        if not index_buffer or not vertex_buffers:
            return None

        if index_buffer["item_size"] == 2:
            indices = struct.unpack(f"<{index_buffer['num_items']}H", index_buffer["data"])
        else:
            indices = struct.unpack(f"<{index_buffer['num_items']}I", index_buffer["data"])

        num_verts = max(vb["num_items"] for vb in vertex_buffers)
        verts = [(0.0, 0.0, 0.0)] * num_verts
        uvs = [(0.5, 0.5)] * num_verts
        vcols = [(1.0, 1.0, 1.0, 1.0)] * num_verts

        for vbuf in vertex_buffers:
            stride = vbuf["item_size"]
            vdata = vbuf["data"]
            cur_off = 0
            metas = []
            for e_type, e_usage, e_uidx in vbuf["v_elems"]:
                sz, fmt = _XMF_TYPE_MAPPING.get(e_type, (4, '4B'))
                metas.append((e_usage, e_uidx, cur_off, sz, fmt))
                cur_off += sz
            for i in range(vbuf["num_items"]):
                base_i = i * stride
                for e_usage, e_uidx, m_off, m_sz, m_fmt in metas:
                    chunk = vdata[base_i + m_off:base_i + m_off + m_sz]
                    if len(chunk) < m_sz:
                        continue
                    val = struct.unpack(f"<{m_fmt}", chunk)
                    if e_usage == 0:
                        verts[i] = (float(val[0]), float(val[2]), float(val[1]))
                    elif e_usage == 5 and e_uidx == 0:
                        uvs[i] = (float(val[0]), 1.0 - float(val[1]))
                    elif e_usage == 10 and e_uidx == 0:
                        if 'B' in m_fmt:
                            r_s, g_s, b_s = val[2] / 255.0, val[1] / 255.0, val[0] / 255.0
                        else:
                            r_s = val[0] if len(val) >= 1 else 1.0
                            g_s = val[1] if len(val) >= 2 else 1.0
                            b_s = val[2] if len(val) >= 3 else 1.0
                        vcols[i] = (_srgb_to_linear(r_s), _srgb_to_linear(g_s), _srgb_to_linear(b_s), 1.0)

        faces = []
        for idx_pos in range(0, len(indices) - 2, 3):
            i0, i1, i2 = indices[idx_pos], indices[idx_pos + 1], indices[idx_pos + 2]
            if i0 < num_verts and i1 < num_verts and i2 < num_verts and len({i0, i1, i2}) == 3:
                faces.append((i0, i1, i2))

        if not faces:
            return None

        parsed = (verts, faces, uvs, vcols)
        _LENSFLARE_XMF_CACHE[norm] = parsed
        return parsed
    except Exception:
        return None


def _get_material_library_cache(root_path, context=None):
    from .. import x4_mod_paths, x4_material_import
    ctx = context or bpy.context
    scene = getattr(ctx, "scene", None) if ctx else None
    xml_path = getattr(scene, "x4_current_xml_path", "") if scene else ""
    ext_dirs = x4_mod_paths.get_extension_dirs(root_path, context=ctx, xml_path=xml_path)

    lib_files = []
    seen = set()

    def _scan_dir(lib_dir):
        if not lib_dir or not os.path.isdir(lib_dir):
            return
        for fn in sorted(os.listdir(lib_dir)):
            if fn.startswith("material_library") and fn.endswith(".xml"):
                fp = os.path.join(lib_dir, fn)
                norm = os.path.normcase(os.path.abspath(fp))
                if norm not in seen:
                    seen.add(norm)
                    try:
                        mt = os.path.getmtime(fp)
                    except OSError:
                        mt = 0
                    lib_files.append((fp, mt))

    if root_path:
        _scan_dir(os.path.join(root_path, "libraries"))
    for _, edir in ext_dirs:
        _scan_dir(os.path.join(edir, "libraries"))

    sig = tuple((os.path.normcase(fp), mt) for fp, mt in lib_files)
    if sig and _LENSFLARE_MATLIB_CACHE["sig"] == sig and _LENSFLARE_MATLIB_CACHE["xml_cache"]:
        return _LENSFLARE_MATLIB_CACHE["xml_cache"]

    xml_cache = {}
    for fp, _ in lib_files:
        try:
            x4_material_import._parse_material_library_file(fp, xml_cache)
        except Exception:
            pass

    _LENSFLARE_MATLIB_CACHE["sig"] = sig
    _LENSFLARE_MATLIB_CACHE["xml_cache"] = xml_cache
    return xml_cache


def _lookup_material_entry(xml_cache, mat_ref):
    if not mat_ref or "." not in mat_ref:
        return None
    col_name, mat_name = mat_ref.split(".", 1)
    col_dict = xml_cache.get(col_name)
    if col_dict is None:
        col_low = col_name.lower()
        for k, v in xml_cache.items():
            if k.lower() == col_low:
                col_dict = v
                break
    if not col_dict:
        return None
    if mat_name in col_dict:
        return col_dict[mat_name]
    mat_low = mat_name.lower()
    for k, v in col_dict.items():
        if k.lower() == mat_low:
            return v
    return None


def _get_or_build_lensflare_material(mat_ref, root_path, sun_brightness=1.0, context=None):
    from ..shaders import x4_shader_utils as utils
    safe_name = f"X4_Lens_Mat_{mat_ref}"
    mat = bpy.data.materials.get(safe_name)
    if (
        mat is not None
        and mat.use_nodes
        and mat.node_tree is not None
        and mat.node_tree.nodes.get("Sun_Preview_Brightness") is not None
    ):
        bn = mat.node_tree.nodes.get("Sun_Preview_Brightness")
        if bn and bn.outputs:
            bn.outputs[0].default_value = float(sun_brightness)
        return mat

    xml_cache = _get_material_library_cache(root_path, context=context)
    entry = _lookup_material_entry(xml_cache, mat_ref) or {"props": {}, "shader": "p1_simple_unlit", "blendmode": "ADDITIVE"}
    props = utils.normalize_props(entry.get("props") or {})

    if mat is None:
        mat = bpy.data.materials.new(name=safe_name)
    mat.use_nodes = True
    mat["x4_is_preview_mat"] = True
    mat.blend_method = 'BLEND'
    mat.shadow_method = 'NONE'
    mat.use_backface_culling = False

    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    mat.node_tree.animation_data_clear()
    nodes.clear()

    uv_node = nodes.new('ShaderNodeUVMap')
    uv_node.uv_map = "uv1"
    uv_node.location = (-1100, 180)

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_name="uv1", uv_socket=uv_node.outputs['UV'],
        unpack_gz=True, keep_unpacked=False, location=(-820, 220), mat=None
    )
    if t_diff is not None:
        t_diff.extension = 'EXTEND'

    diff_col = utils.get_color(props, ["diffuse_color"], (1.0, 1.0, 1.0, 1.0))
    emis_col = utils.get_color(props, ["color_emissive"], (1.0, 1.0, 1.0, 1.0))
    diff_str = utils.get_float(props, ["diffusestr", "dsiffusestr"], 1.0)
    user_alp = utils.get_float(props, ["useralphascale"], 1.0)

    tint_r = _srgb_to_linear(diff_col[0]) * _srgb_to_linear(emis_col[0]) * diff_str * user_alp
    tint_g = _srgb_to_linear(diff_col[1]) * _srgb_to_linear(emis_col[1]) * diff_str * user_alp
    tint_b = _srgb_to_linear(diff_col[2]) * _srgb_to_linear(emis_col[2]) * diff_str * user_alp

    if t_diff is not None:
        m_tint = nodes.new('ShaderNodeMix')
        m_tint.data_type = 'RGBA'
        m_tint.blend_type = 'MULTIPLY'
        m_tint.inputs[0].default_value = 1.0
        m_tint.inputs[7].default_value = (tint_r, tint_g, tint_b, 1.0)
        m_tint.location = (-480, 200)
        links.new(t_diff.outputs['Color'], m_tint.inputs[6])
        curr_col = m_tint.outputs[2]
    else:
        rgb_fb = nodes.new('ShaderNodeRGB')
        rgb_fb.outputs[0].default_value = (tint_r, tint_g, tint_b, 1.0)
        rgb_fb.location = (-480, 200)
        curr_col = rgb_fb.outputs[0]

    if utils.get_prop(props, "alpha_map", ""):
        t_alp = utils.add_tex(
            nodes, links, props, root_path, "alpha_map",
            is_data=False, tiling=utils.get_tiling(props, "alpha", 1.0),
            uv_name="uv1", uv_socket=uv_node.outputs['UV'],
            unpack_gz=True, keep_unpacked=False, location=(-820, -120), mat=None
        )
        if t_alp is not None:
            t_alp.extension = 'EXTEND'
            alp_str = utils.get_float(props, ["alphastr"], 1.0)
            m_am = nodes.new('ShaderNodeMix')
            m_am.data_type = 'RGBA'
            m_am.blend_type = 'MULTIPLY'
            m_am.inputs[0].default_value = 1.0
            m_am.location = (-280, 80)
            links.new(curr_col, m_am.inputs[6])
            links.new(t_alp.outputs['Color'], m_am.inputs[7])
            if abs(alp_str - 1.0) > 1e-4:
                m_as = nodes.new('ShaderNodeVectorMath')
                m_as.operation = 'SCALE'
                m_as.inputs['Scale'].default_value = alp_str
                m_as.location = (-120, 80)
                links.new(m_am.outputs[2], m_as.inputs[0])
                curr_col = m_as.outputs['Vector']
            else:
                curr_col = m_am.outputs[2]

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-320, -220)

    m_vcol = nodes.new('ShaderNodeMix')
    m_vcol.data_type = 'RGBA'
    m_vcol.blend_type = 'MULTIPLY'
    m_vcol.inputs[0].default_value = 1.0
    m_vcol.location = (-60, 180)
    links.new(curr_col, m_vcol.inputs[6])
    links.new(a_col.outputs['Color'], m_vcol.inputs[7])
    curr_col = m_vcol.outputs[2]

    b_shift = utils.get_float(props, ['base_brightness_shift'], 1.0)
    c_shift = utils.get_float(props, ['base_contrast_shift'], 1.0)
    s_shift = utils.get_float(props, ['base_saturation_shift'], 1.0)
    h_shift = utils.get_float(props, ['base_hue_shift'], 0.0)
    curr_col = utils.apply_color_matrix_nodes(
        nodes, links, curr_col,
        brightness=b_shift, contrast=c_shift, saturation=s_shift, hue=h_shift,
        location=(160, 180)
    )

    b_val = nodes.new('ShaderNodeValue')
    b_val.name = "Sun_Preview_Brightness"
    b_val.outputs[0].default_value = float(sun_brightness)
    b_val.location = (380, -40)

    v_scale = nodes.new('ShaderNodeVectorMath')
    v_scale.operation = 'SCALE'
    v_scale.location = (560, 140)
    links.new(curr_col, v_scale.inputs[0])
    links.new(b_val.outputs[0], v_scale.inputs['Scale'])

    emis = nodes.new('ShaderNodeEmission')
    emis.location = (760, 80)
    links.new(v_scale.outputs['Vector'], emis.inputs['Color'])

    trans = nodes.new('ShaderNodeBsdfTransparent')
    trans.location = (760, 220)

    add_sh = nodes.new('ShaderNodeAddShader')
    add_sh.location = (960, 150)
    links.new(trans.outputs[0], add_sh.inputs[0])
    links.new(emis.outputs[0], add_sh.inputs[1])

    out = nodes.new('ShaderNodeOutputMaterial')
    out.location = (1160, 150)
    links.new(add_sh.outputs[0], out.inputs['Surface'])
    return mat


def _build_procedural_fallback_sun_material(mat_name, tint_rgb=(1.3, 1.25, 1.15), sun_brightness=1.0):
    mat = bpy.data.materials.get(mat_name) or bpy.data.materials.new(name=mat_name)
    mat.use_nodes = True
    mat["x4_is_preview_mat"] = True
    mat.blend_method = 'BLEND'
    mat.shadow_method = 'NONE'
    mat.use_backface_culling = True

    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    mat.node_tree.animation_data_clear()
    nodes.clear()

    geom = nodes.new('ShaderNodeNewGeometry')
    geom.location = (-1000, 120)

    ndotv_raw = nodes.new('ShaderNodeVectorMath')
    ndotv_raw.operation = 'DOT_PRODUCT'
    ndotv_raw.location = (-820, 120)
    links.new(geom.outputs['Normal'], ndotv_raw.inputs[0])
    links.new(geom.outputs['Incoming'], ndotv_raw.inputs[1])

    ndotv = nodes.new('ShaderNodeClamp')
    ndotv.location = (-660, 120)
    links.new(ndotv_raw.outputs['Value'], ndotv.inputs['Value'])

    f_sq = nodes.new('ShaderNodeMath')
    f_sq.operation = 'MULTIPLY'
    f_sq.location = (-500, 120)
    links.new(ndotv.outputs['Result'], f_sq.inputs[0])
    links.new(ndotv.outputs['Result'], f_sq.inputs[1])

    one_m = nodes.new('ShaderNodeMath')
    one_m.operation = 'SUBTRACT'
    one_m.use_clamp = True
    one_m.inputs[0].default_value = 1.0
    one_m.location = (-340, 120)
    links.new(f_sq.outputs[0], one_m.inputs[1])

    rad_u = nodes.new('ShaderNodeMath')
    rad_u.operation = 'SQRT'
    rad_u.location = (-180, 120)
    links.new(one_m.outputs[0], rad_u.inputs[0])

    inv_u = nodes.new('ShaderNodeMath')
    inv_u.operation = 'SUBTRACT'
    inv_u.use_clamp = True
    inv_u.inputs[0].default_value = 1.0
    inv_u.location = (0, 20)
    links.new(rad_u.outputs[0], inv_u.inputs[1])

    falloff = nodes.new('ShaderNodeMath')
    falloff.operation = 'POWER'
    falloff.inputs[1].default_value = 8.0
    falloff.location = (180, 20)
    links.new(inv_u.outputs[0], falloff.inputs[0])

    b_val = nodes.new('ShaderNodeValue')
    b_val.name = "Sun_Preview_Brightness"
    b_val.outputs[0].default_value = float(sun_brightness)
    b_val.location = (180, -140)

    mul_b = nodes.new('ShaderNodeMath')
    mul_b.operation = 'MULTIPLY'
    mul_b.location = (360, -40)
    links.new(falloff.outputs[0], mul_b.inputs[0])
    links.new(b_val.outputs[0], mul_b.inputs[1])

    col_scale = nodes.new('ShaderNodeVectorMath')
    col_scale.operation = 'SCALE'
    col_scale.inputs[0].default_value = (float(tint_rgb[0]), float(tint_rgb[1]), float(tint_rgb[2]))
    col_scale.location = (540, 60)
    links.new(mul_b.outputs[0], col_scale.inputs['Scale'])

    emis = nodes.new('ShaderNodeEmission')
    emis.location = (720, 40)
    links.new(col_scale.outputs['Vector'], emis.inputs['Color'])

    trans = nodes.new('ShaderNodeBsdfTransparent')
    trans.location = (720, 180)

    add_sh = nodes.new('ShaderNodeAddShader')
    add_sh.location = (900, 110)
    links.new(trans.outputs[0], add_sh.inputs[0])
    links.new(emis.outputs[0], add_sh.inputs[1])

    out = nodes.new('ShaderNodeOutputMaterial')
    out.location = (1080, 110)
    links.new(add_sh.outputs[0], out.inputs['Surface'])
    return mat


def get_true_world_matrix(obj):
    if obj is None:
        return Matrix.Identity(4)

    try:
        if hasattr(obj, "visible_get") and obj.visible_get() and len(obj.constraints) > 0:
            return obj.matrix_world.copy()
    except Exception:
        pass

    loc = Vector((
        float(obj.location.x + obj.delta_location.x),
        float(obj.location.y + obj.delta_location.y),
        float(obj.location.z + obj.delta_location.z),
    ))
    rmode = getattr(obj, "rotation_mode", "XYZ")
    if rmode == 'QUATERNION':
        q = obj.rotation_quaternion.normalized()
        dq = obj.delta_rotation_quaternion.normalized()
    elif rmode == 'AXIS_ANGLE':
        ang, ax, ay, az = obj.rotation_axis_angle
        q = Quaternion((ax, ay, az), ang).normalized()
        dq = obj.delta_rotation_quaternion.normalized()
    else:
        q = obj.rotation_euler.to_quaternion()
        dq = obj.delta_rotation_euler.to_quaternion()
    rot_mat = (q @ dq).to_matrix().to_4x4()
    sca_mat = Matrix.Diagonal((
        float(obj.scale.x * obj.delta_scale.x),
        float(obj.scale.y * obj.delta_scale.y),
        float(obj.scale.z * obj.delta_scale.z),
        1.0,
    ))
    local_mat = Matrix.Translation(loc) @ rot_mat @ sca_mat

    if obj.parent is not None and obj.parent_type == 'OBJECT':
        return get_true_world_matrix(obj.parent) @ obj.matrix_parent_inverse @ local_mat
    return local_mat


def get_true_world_position(obj):
    if obj is None:
        return Vector((0.0, 0.0, 0.0))
    if obj.parent is None and len(obj.constraints) == 0:
        return Vector((
            float(obj.location.x + obj.delta_location.x),
            float(obj.location.y + obj.delta_location.y),
            float(obj.location.z + obj.delta_location.z),
        ))
    return get_true_world_matrix(obj).to_translation()


def _orient_sun_preview_toward_origin(s_obj, world_pos):
    look_dir = (-world_pos).normalized() if world_pos.length > 1.0 else Vector((0.0, -1.0, 0.0))
    quat = look_dir.to_track_quat('-Y', 'Z')
    s_obj.rotation_mode = 'QUATERNION'
    s_obj.rotation_quaternion = quat
    s_obj.rotation_mode = 'XYZ'


def sync_sun_preview_orientations(scene=None):
    col = bpy.data.collections.get(STAR_PREVIEW_COL_NAME)
    if col is None:
        return
    for s_obj in col.objects:
        if not s_obj.name.startswith("X4_Sun_Preview_"):
            continue
        target_name = s_obj.get("x4_source_omni", "")
        light_obj = bpy.data.objects.get(target_name) if target_name else None
        pos = get_true_world_position(light_obj) if light_obj is not None else get_true_world_position(s_obj)
        _orient_sun_preview_toward_origin(s_obj, pos)


def is_cluster_omni_light(obj):
    if obj is None or obj.type != 'LIGHT' or not obj.data:
        return False
    lname = obj.name.lower()
    if lname.startswith("smallstar_"):
        return False
    return obj.data.type == 'POINT'


def is_cluster_ambient_light(obj):
    if not is_cluster_omni_light(obj):
        return False
    if "x4_is_ambient" in obj:
        try:
            return bool(int(obj["x4_is_ambient"]))
        except (ValueError, TypeError):
            return bool(obj["x4_is_ambient"])
    return "ambient" in obj.name.lower()


def ensure_ambient_custom_prop(obj):
    if is_cluster_omni_light(obj) and "x4_is_ambient" not in obj and "ambient" in obj.name.lower():
        try:
            obj["x4_is_ambient"] = 1
        except Exception:
            pass


def get_scene_cluster_omnis(scene=None):
    from ..shaders import x4_shader_utils as utils
    if scene is None:
        scene = getattr(bpy.context, "scene", None)
    lights = []
    for obj in utils._iter_non_star_scene_objects(scene):
        if is_cluster_omni_light(obj):
            lights.append(obj)
    lights.sort(key=lambda o: (1 if is_cluster_ambient_light(o) else 0, natural_sort_key(o)))
    return lights


def _enum_omni_lenseffect_items(self, context):
    global _LENS_ENUM_ITEMS_CACHE
    all_list, sun_list = get_available_lens_effects(context)
    scene = getattr(context, "scene", None) if context else getattr(bpy.context, "scene", None)
    only_sun = True
    if scene and hasattr(scene, "x4_star_props"):
        only_sun = bool(scene.x4_star_props.filter_sun_lenseffects)

    names = list(sun_list if only_sun else all_list)
    cur = ""
    if self is not None and hasattr(self, "get"):
        cur = str(self.get("x4_lenseffect", "") or "").strip()
    if cur and cur not in names:
        names.insert(1 if names and names[0] == "none" else 0, cur)

    _LENS_ENUM_ITEMS_CACHE = [(n, n, f"X4 lens_effects.xml entry '{n}'") for n in names]
    return _LENS_ENUM_ITEMS_CACHE


def _get_omni_lenseffect_enum(self):
    items = _enum_omni_lenseffect_items(self, bpy.context)
    cur = str(self.get("x4_lenseffect", "none") or "none").strip()
    for idx, (ident, _, _) in enumerate(items):
        if ident == cur:
            return idx
    for idx, (ident, _, _) in enumerate(items):
        if ident.lower() == cur.lower():
            return idx
    return 0


def _set_omni_lenseffect_enum(self, value):
    items = _LENS_ENUM_ITEMS_CACHE
    if 0 <= value < len(items):
        chosen = items[value][0]
    else:
        chosen = "none"
    self["x4_lenseffect"] = chosen
    if chosen.lower() == "none":
        self["x4_trigger"] = 0
    else:
        self["x4_trigger"] = 1
        if "x4_lighteffect" not in self:
            self["x4_lighteffect"] = 1
        if getattr(self, "data", None) is not None:
            if float(getattr(self.data, "cutoff_distance", 40.0)) < 1.0e6:
                self.data.use_custom_distance = True
                self.data.cutoff_distance = 1.0e11
                if hasattr(self.data, "distance"):
                    self.data.distance = 1.0e11
    try:
        ctx = bpy.context
        build_or_update_sun_previews(getattr(ctx, "scene", None), context=ctx)
        wm = getattr(ctx, "window_manager", None)
        if wm:
            for win in wm.windows:
                if win.screen:
                    for area in win.screen.areas:
                        if area.type == 'VIEW_3D':
                            area.tag_redraw()
    except Exception:
        pass


def _get_omni_trigger(self):
    if "x4_trigger" in self:
        return bool(int(self["x4_trigger"]))
    le = str(self.get("x4_lenseffect", "none") or "none").strip().lower()
    return le != "none"


def _set_omni_trigger(self, value):
    self["x4_trigger"] = 1 if value else 0


def _get_omni_lighteffect(self):
    if "x4_lighteffect" in self:
        return bool(int(self["x4_lighteffect"]))
    return True


def _set_omni_lighteffect(self, value):
    self["x4_lighteffect"] = 1 if value else 0


def _get_omni_is_ambient(self):
    return is_cluster_ambient_light(self)


def _set_omni_is_ambient(self, value):
    is_amb = bool(value)
    cur_int = compute_x4_omni_intensity_from_blender_light(getattr(self, "data", None))
    self["x4_is_ambient"] = 1 if is_amb else 0

    if getattr(self, "data", None) is not None:
        if is_amb:
            prev_rng = float(getattr(self.data, "cutoff_distance", 1.0) or 1.0)
            if prev_rng >= 1.0e6 and "x4_ambient_range" not in self:
                self["x4_ambient_range"] = format_x4_coord(prev_rng)
            self["x4_lenseffect"] = "none"
            self["x4_trigger"] = 0
            self.data.use_shadow = False
            self.data.use_custom_distance = True
            self.data.cutoff_distance = 1.0
            if hasattr(self.data, "distance"):
                self.data.distance = 1.0
            self.data.energy = 0.8 * (cur_int ** 4) if cur_int > 1.0e-5 else 0.0
        else:
            rng = 1.0e11
            self.data.use_custom_distance = True
            self.data.cutoff_distance = rng
            if hasattr(self.data, "distance"):
                self.data.distance = rng
            self.data.energy = (0.8 * (cur_int ** 4) * (rng ** 2)) if cur_int > 1.0e-5 else 0.0

    try:
        ctx = bpy.context
        scn = getattr(ctx, "scene", None)
        build_or_update_sun_previews(scn, context=ctx)
        from . import x4_planet_crafter
        x4_planet_crafter.refresh_all_scene_planet_sun_probes(scene=scn, allow_topology_edit=True, redraw=True)
    except Exception:
        pass


def compute_x4_omni_intensity_from_blender_light(light_data):
    if light_data is None:
        return 0.0
    energy = float(getattr(light_data, "energy", 0.0) or 0.0)
    if energy <= 0.0:
        return 0.0
    rng = float(getattr(light_data, "cutoff_distance", 1.0) or 1.0)
    if rng < 1.0:
        rng = 1.0
    val = ((energy * 1.25) / (rng * rng)) ** 0.25
    return 0.0 if val < 1.0e-4 else float(val)


def _get_omni_x4_intensity(self):
    if getattr(self, "data", None) is None:
        return 0.0
    return compute_x4_omni_intensity_from_blender_light(self.data)


def _set_omni_x4_intensity(self, value):
    if getattr(self, "data", None) is None:
        return
    val = max(0.0, float(value))
    if val <= 1.0e-5:
        self.data.energy = 0.0
    elif is_cluster_ambient_light(self):
        self.data.use_custom_distance = True
        self.data.cutoff_distance = 1.0
        if hasattr(self.data, "distance"):
            self.data.distance = 1.0
        self.data.energy = 0.8 * (val ** 4)
    else:
        rng = float(getattr(self.data, "cutoff_distance", 40.0) or 40.0)
        if rng < 1.0e6:
            rng = 1.0e11
            self.data.use_custom_distance = True
            self.data.cutoff_distance = rng
            if hasattr(self.data, "distance"):
                self.data.distance = rng
        self.data.energy = 0.8 * (val ** 4) * (rng ** 2)
    try:
        ctx = bpy.context
        build_or_update_sun_previews(getattr(ctx, "scene", None), context=ctx)
    except Exception:
        pass


def get_star_count():
    return len([obj for obj in bpy.data.objects if obj.name.startswith("smallstar_")])


def format_x4_coord(val):
    abs_val = abs(val)
    if abs_val >= 10000000:
        s = "{:.6E}".format(val)
        base, exp = s.split("E")
        base = base.rstrip('0').rstrip('.')
        if base == "" or base == "-":
            base += "0"
        return f"{base}E{exp}"
    prec = 6
    if abs_val >= 100000:
        prec = 1
    elif abs_val >= 10000:
        prec = 2
    elif abs_val >= 1000:
        prec = 3
    elif abs_val >= 100:
        prec = 4
    elif abs_val >= 10:
        prec = 5
    return ("{:.%df}" % prec).format(val).rstrip('0').rstrip('.')


def format_x4_value(val):
    return "{:.7f}".format(val).rstrip('0').rstrip('.')


def indent(elem, level=0):
    i = "\n" + level * " "
    if len(elem):
        if not elem.text or not elem.text.strip():
            elem.text = i + " "
        if not elem.tail or not elem.tail.strip():
            elem.tail = i
        for subelem in elem:
            indent(subelem, level + 1)
        if not subelem.tail or not subelem.tail.strip():
            elem.tail = i
    else:
        if level and (not elem.tail or not elem.tail.strip()):
            elem.tail = i


def natural_sort_key(obj):
    return [int(text) if text.isdigit() else text.lower() for text in re.split('([0-9]+)', obj.name)]


def _get_or_create_preview_collection(scene):
    leg_col = bpy.data.collections.get(LEGACY_STAR_PREVIEW_COL_NAME)
    col = bpy.data.collections.get(STAR_PREVIEW_COL_NAME)
    if leg_col is not None and col is None:
        leg_col.name = STAR_PREVIEW_COL_NAME
        col = leg_col
    elif leg_col is not None and col is not None and leg_col != col:
        for o in list(leg_col.objects):
            leg_col.objects.unlink(o)
            if o.name not in col.objects:
                col.objects.link(o)
        bpy.data.collections.remove(leg_col)

    if col is None:
        col = bpy.data.collections.new(STAR_PREVIEW_COL_NAME)
    col["x4_is_preview"] = True
    if scene is not None and col.name not in scene.collection.children:
        scene.collection.children.link(col)
    return col


def _get_or_create_star_preview_material(root_path="", brightness=1.0):
    from ..shaders import p1_star
    mat = bpy.data.materials.get(STAR_PREVIEW_MAT_NAME)
    needs_build = (
        mat is None
        or not mat.use_nodes
        or mat.node_tree is None
        or mat.node_tree.nodes.get("Star_Brightness_Value") is None
    )
    if mat is None:
        mat = bpy.data.materials.new(name=STAR_PREVIEW_MAT_NAME)
    mat["x4_is_preview_mat"] = True

    if needs_build:
        props = {
            "diffuse_map": r"assets\textures\environments\star_sprites_01_diffhq",
            "diffusestr": "1.0",
            "base_brightness_shift": str(float(brightness)),
        }
        p1_star.build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=True, keep_unpacked=False)
        mat["x4_is_preview_mat"] = True
    else:
        tex_n = mat.node_tree.nodes.get("TEX_diffuse_map")
        if tex_n and (tex_n.image is None or tex_n.image.name == "X4_Fallback_Star_Sprites_8x1") and root_path:
            from ..shaders import x4_shader_utils as utils
            real_img = utils.resolve_texture_image(
                r"assets\textures\environments\star_sprites_01_diffhq",
                root_path, is_data=True, unpack_gz=True, keep_unpacked=False
            )
            if real_img is not None:
                real_img.colorspace_settings.name = 'Non-Color'
                tex_n.image = real_img
        b_node = mat.node_tree.nodes.get("Star_Brightness_Value")
        if b_node and b_node.outputs:
            b_node.outputs[0].default_value = float(brightness)

    return mat


def _select_sun_elements_for_lenseffect(le_def):
    if not le_def:
        return []
    elems = le_def.get("elements") or []
    if not elems:
        return []

    primary = [
        el for el in elems
        if 0.94 <= el["position"] <= 1.06
        and not el["name"].lower().startswith(_CAMERA_GHOST_PREFIXES)
    ]
    if primary:
        return primary

    near_sun = [el for el in elems if 0.85 <= el["position"] <= 1.15]
    return near_sun if near_sun else elems


def _build_lenseffect_mesh_for_omni(light_obj, pos, le_name, root_path, sun_brightness=1.0, sun_size_scale=1.0, context=None):
    catalog = get_lens_effects_catalog(context)
    le_def = catalog.get(le_name)
    if le_def is None:
        le_low = le_name.lower()
        for k, v in catalog.items():
            if k.lower() == le_low:
                le_def = v
                break

    elems = _select_sun_elements_for_lenseffect(le_def)
    parts_catalog = _get_lensflare_parts_catalog(root_path, context=context) if root_path else {}

    dist = max(float(pos.length), 1000.0)
    params = (le_def.get("params") if le_def else None) or {}
    try:
        global_scale = max(0.01, float(params.get("scale", 100.0)) / 100.0)
    except (ValueError, TypeError):
        global_scale = 1.0
    try:
        length_scale = max(0.01, float(params.get("lengthscale", 100.0)) / 100.0)
    except (ValueError, TypeError):
        length_scale = 1.0
    try:
        hue_shift_deg = float(params.get("hueshift", 0.0))
    except (ValueError, TypeError):
        hue_shift_deg = 0.0

    combined_verts = []
    combined_faces = []
    combined_mat_indices = []
    combined_loop_uvs = []
    combined_loop_cols = []
    mat_list = []
    mat_to_slot = {}

    for el_idx, el in enumerate(elems):
        part_key = el["part"].lower()
        part_info = parts_catalog.get(part_key) or parts_catalog.get(f"part_{part_key}")
        if not part_info or not part_info.get("xmf_path"):
            continue

        geom = _load_lensflare_part_xmf(part_info["xmf_path"])
        if geom is None:
            continue
        p_verts, p_faces, p_uvs, p_vcols = geom
        mat_ref = part_info.get("mat_ref") or "p1lensflares.glow_v1"

        if mat_ref not in mat_to_slot:
            b_mat = _get_or_build_lensflare_material(
                mat_ref, root_path, sun_brightness=sun_brightness, context=context
            )
            mat_to_slot[mat_ref] = len(mat_list)
            mat_list.append(b_mat)
        slot_idx = mat_to_slot[mat_ref]

        raw_sz = (0.35 * el["minsize"] + 0.65 * el["maxsize"]) * global_scale
        if raw_sz <= 0.0:
            continue

        if el["glow"] and raw_sz >= 1.0e5:
            world_scale = min(raw_sz, dist * 2.8) * sun_size_scale
        else:
            world_scale = max(raw_sz, raw_sz * 0.0042 * dist) * sun_size_scale

        is_streak = ("streak" in el["name"].lower()) or ("streak" in part_key)
        sx = world_scale * (length_scale if is_streak else 1.0)
        sy = world_scale
        sz = world_scale

        rot_val = el["rotation"]
        angle_rad = math.radians(rot_val if abs(rot_val) >= 10.0 else (rot_val * 37.0))
        cos_a = math.cos(angle_rad)
        sin_a = math.sin(angle_rad)

        y_off = (1.0 - el["position"]) * 0.015 * dist - el_idx * (1.2e-4 * dist)

        v_base = len(combined_verts)
        for vx, vy, vz in p_verts:
            lx = vx * sx
            ly = vy * sy + y_off
            lz = vz * sz
            rx = lx * cos_a - lz * sin_a
            rz = lx * sin_a + lz * cos_a
            combined_verts.append((rx, ly, rz))

        for i0, i1, i2 in p_faces:
            combined_faces.append((v_base + i0, v_base + i1, v_base + i2))
            combined_mat_indices.append(slot_idx)
            for vi in (i0, i1, i2):
                combined_loop_uvs.extend(p_uvs[vi])
                cr, cg, cb, ca = p_vcols[vi]
                if abs(hue_shift_deg) > 1e-4:
                    cr, cg, cb = _shift_rgb_hue_deg(cr, cg, cb, hue_shift_deg)
                combined_loop_cols.extend((cr, cg, cb, ca))

    if not combined_faces:
        return None

    me = bpy.data.meshes.new(f"X4_Sun_Preview_Mesh_{light_obj.name}")
    me.from_pydata(combined_verts, [], combined_faces)
    for m in mat_list:
        me.materials.append(m)
    me.polygons.foreach_set("material_index", combined_mat_indices)
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))

    uv_layer = me.uv_layers.new(name="uv1")
    uv_layer.data.foreach_set("uv", combined_loop_uvs)
    uv_layer.active = True
    uv_layer.active_render = True

    ca = me.color_attributes.new(name="col", type='FLOAT_COLOR', domain='CORNER')
    ca.data.foreach_set("color", combined_loop_cols)
    me.color_attributes.active_color = ca

    me.update()
    return me


def _fallback_tint_from_lenseffect_name(le_name):
    ln = (le_name or "").lower()
    if "red" in ln or ln in ("sun_c_17", "sun_c_22", "sun_c_24"):
        return (1.6, 0.55, 0.35)
    if "blue" in ln or ln in ("sun_c_01", "sun_corona_v2blue", "sun_corona_v4", "sun_maelstrom"):
        return (0.75, 1.15, 1.85)
    if "albion" in ln or "green" in ln:
        return (0.85, 1.45, 0.75)
    if "yellow" in ln or ln in ("sun_c_08", "sun_c_18", "sun_c_21", "sun_ol", "sun_dragonfyre", "sun_corona_v1"):
        return (1.65, 1.25, 0.55)
    return (1.45, 1.45, 1.55)


def build_or_update_sun_previews(scene=None, context=None):
    ctx = context or bpy.context
    if scene is None:
        scene = getattr(ctx, "scene", None) if ctx else None
    if scene is None:
        return

    props = getattr(scene, "x4_star_props", None)
    show_sun = bool(getattr(props, "show_sun_preview", True)) if props else True
    sun_brightness = float(getattr(props, "sun_preview_brightness", 1.0)) if props else 1.0
    sun_size_scale = float(getattr(props, "sun_preview_size_scale", 1.0)) if props else 1.0

    preview_col = _get_or_create_preview_collection(scene)
    for obj in list(preview_col.objects):
        if obj.name.startswith("X4_Sun_Preview_"):
            old_me = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if old_me and old_me.users == 0:
                bpy.data.meshes.remove(old_me)

    if not show_sun:
        return

    root_path = _resolve_root_path(ctx)
    from ..shaders import x4_shader_utils as utils

    sun_meshes = []
    omni_lights = []
    for obj in utils._iter_non_star_scene_objects(scene):
        if obj.type == 'MESH' and obj.data:
            if any(
                m and m.get("x4_shader") in ("p1_planet_sun", "p2_sun_surface", "xu_sun_surface", "xu_sun_surface2")
                for m in obj.data.materials
            ):
                sun_meshes.append(get_true_world_position(obj))
        elif is_cluster_omni_light(obj):
            ensure_ambient_custom_prop(obj)
            if is_cluster_ambient_light(obj) or "fill" in obj.name.lower():
                continue
            raw_le = str(obj.get("x4_lenseffect", "") or "").strip()
            if raw_le.lower() == "none":
                continue
            if not raw_le and float(getattr(obj.data, "energy", 0.0)) <= 0.0:
                continue
            pos = get_true_world_position(obj)
            if pos.length > 1.0e5 or raw_le:
                omni_lights.append((obj, pos, raw_le))

    for light_obj, pos, raw_le in omni_lights:
        dist = max(pos.length, 1.0e6)
        le_name = raw_le
        if not le_name:
            if any((sm - pos).length < 0.20 * dist for sm in sun_meshes):
                continue
            le_name = "sun_c_14"

        me = _build_lenseffect_mesh_for_omni(
            light_obj, pos, le_name, root_path,
            sun_brightness=sun_brightness, sun_size_scale=sun_size_scale, context=ctx
        )

        if me is None:
            tint = _fallback_tint_from_lenseffect_name(le_name)
            mat = _build_procedural_fallback_sun_material(
                f"X4_Sun_Fallback_Mat_{le_name}", tint_rgb=tint, sun_brightness=sun_brightness
            )
            radius = max(1.0e6, dist * 0.18 * sun_size_scale)
            bm = bmesh.new()
            bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=radius)
            me = bpy.data.meshes.new(f"X4_Sun_Preview_Mesh_{light_obj.name}")
            bm.to_mesh(me)
            bm.free()
            me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
            me.materials.append(mat)
            me.update()

        s_obj = bpy.data.objects.new(f"X4_Sun_Preview_{light_obj.name}", me)
        apply_egosoft_skipexport(s_obj)
        s_obj["x4_source_omni"] = light_obj.name
        s_obj["x4_preview_lenseffect"] = le_name
        s_obj.location = pos
        _orient_sun_preview_toward_origin(s_obj, pos)
        con = s_obj.constraints.new('COPY_LOCATION')
        con.target = light_obj
        preview_col.objects.link(s_obj)


def build_star_preview_from_records(star_records, scene=None, root_path=None):
    if scene is None:
        scene = getattr(bpy.context, "scene", None)
    if scene is None:
        return None

    if not root_path:
        root_path = _resolve_root_path()

    props = getattr(scene, "x4_star_props", None)
    show_preview = bool(getattr(props, "show_star_preview", True)) if props else True
    show_gizmos = bool(getattr(props, "show_light_gizmos", False)) if props else False
    brightness = float(getattr(props, "preview_brightness", 1.0)) if props else 1.0
    size_scale = float(getattr(props, "preview_size_scale", 1.0)) if props else 1.0

    small_col = bpy.data.collections.get("Small Stars")
    if small_col is not None:
        small_col.hide_viewport = not show_gizmos
        small_col.hide_render = True

    preview_col = _get_or_create_preview_collection(scene)
    preview_col.hide_viewport = False
    preview_col.hide_render = False

    old_obj = bpy.data.objects.get(STAR_PREVIEW_OBJ_NAME)
    if old_obj is not None:
        old_me = old_obj.data
        bpy.data.objects.remove(old_obj, do_unlink=True)
        if old_me and old_me.users == 0:
            bpy.data.meshes.remove(old_me)

    n_stars = len(star_records) if star_records else 0
    if n_stars == 0:
        build_or_update_sun_previews(scene)
        return None

    arr = np.asarray(star_records, dtype=np.float64)
    pos = arr[:, 0:3]
    rgb_srgb = np.clip(arr[:, 3:6], 0.0, 1.0)
    energies = np.clip(arr[:, 6], 0.02, 10.0)
    ranges = np.clip(arr[:, 7], 0.25, 4.0)
    specs = np.clip(arr[:, 8], 0.0, 0.875)

    dist = np.linalg.norm(pos, axis=1, keepdims=True)
    dist_safe = np.maximum(dist, 1.0)
    fwd = -pos / dist_safe

    up_z = np.zeros_like(fwd)
    up_z[:, 2] = 1.0
    up_y = np.zeros_like(fwd)
    up_y[:, 1] = 1.0
    up_ref = np.where(np.abs(fwd[:, 2:3]) > 0.95, up_y, up_z)

    right = np.cross(up_ref, fwd)
    right /= np.maximum(np.linalg.norm(right, axis=1, keepdims=True), 1e-9)
    up = np.cross(fwd, right)

    half_ext = (dist_safe[:, 0] * (0.0038 * size_scale) * ranges)[:, None]
    rx = right * half_ext
    uy = up * half_ext

    verts = np.empty((n_stars, 4, 3), dtype=np.float32)
    verts[:, 0, :] = pos - rx - uy
    verts[:, 1, :] = pos + rx - uy
    verts[:, 2, :] = pos + rx + uy
    verts[:, 3, :] = pos - rx + uy

    mesh = bpy.data.meshes.new(STAR_PREVIEW_OBJ_NAME)
    mesh.vertices.add(4 * n_stars)
    mesh.loops.add(4 * n_stars)
    mesh.polygons.add(n_stars)

    mesh.vertices.foreach_set("co", verts.ravel())
    mesh.loops.foreach_set("vertex_index", np.arange(4 * n_stars, dtype=np.int32))
    mesh.polygons.foreach_set("loop_start", np.arange(0, 4 * n_stars, 4, dtype=np.int32))
    mesh.polygons.foreach_set("loop_total", np.full(n_stars, 4, dtype=np.int32))

    tile_idx = np.clip(np.round(specs * 8.0), 0.0, 7.0).astype(np.float32)
    u0 = (tile_idx + (0.5 / 128.0)) / 8.0
    u1 = (tile_idx + (127.5 / 128.0)) / 8.0
    v0 = np.float32(0.5 / 128.0)
    v1 = np.float32(127.5 / 128.0)

    uvs = np.empty((n_stars, 4, 2), dtype=np.float32)
    uvs[:, 0, 0] = u0; uvs[:, 0, 1] = v0
    uvs[:, 1, 0] = u1; uvs[:, 1, 1] = v0
    uvs[:, 2, 0] = u1; uvs[:, 2, 1] = v1
    uvs[:, 3, 0] = u0; uvs[:, 3, 1] = v1

    uv_layer = mesh.uv_layers.new(name="uv1")
    uv_layer.data.foreach_set("uv", uvs.ravel())
    uv_layer.active = True
    uv_layer.active_render = True

    lin_rgb = ((rgb_srgb ** 2.2) * energies[:, None]).astype(np.float32)
    cols = np.ones((n_stars, 4, 4), dtype=np.float32)
    cols[:, :, 0:3] = lin_rgb[:, None, :]

    ca = mesh.color_attributes.new(name="col", type='FLOAT_COLOR', domain='CORNER')
    ca.data.foreach_set("color", cols.ravel())
    mesh.color_attributes.active_color = ca

    mat = _get_or_create_star_preview_material(root_path=root_path, brightness=brightness)
    mesh.materials.append(mat)
    mesh.update()

    preview_obj = bpy.data.objects.new(STAR_PREVIEW_OBJ_NAME, mesh)
    apply_egosoft_skipexport(preview_obj)
    preview_obj.hide_viewport = not show_preview
    preview_obj.hide_render = not show_preview
    preview_col.objects.link(preview_obj)

    build_or_update_sun_previews(scene)
    return preview_obj


def rebuild_star_preview_from_scene(scene=None, root_path=None):
    if scene is None:
        scene = getattr(bpy.context, "scene", None)
    records = []
    for obj in bpy.data.objects:
        if obj.name.startswith("smallstar_") and obj.type == 'LIGHT' and obj.data:
            l = obj.data
            loc = get_true_world_position(obj)
            c = l.color
            records.append((
                float(loc.x), float(loc.y), float(loc.z),
                float(c[0]), float(c[1]), float(c[2]),
                float(l.energy),
                float(getattr(l, "cutoff_distance", 1.0)),
                float(getattr(l, "specular_factor", 0.5)),
            ))
    return build_star_preview_from_records(records, scene=scene, root_path=root_path)


def _on_toggle_star_preview(self, context):
    star_obj = bpy.data.objects.get(STAR_PREVIEW_OBJ_NAME)
    if star_obj is not None:
        star_obj.hide_viewport = not self.show_star_preview
        star_obj.hide_render = not self.show_star_preview
    elif self.show_star_preview:
        rebuild_star_preview_from_scene(scene=context.scene)


def _on_toggle_sun_preview(self, context):
    build_or_update_sun_previews(scene=context.scene, context=context)


def _on_toggle_light_gizmos(self, context):
    small_col = bpy.data.collections.get("Small Stars")
    if small_col is not None:
        small_col.hide_viewport = not self.show_light_gizmos


def _on_update_preview_brightness(self, context):
    mat = bpy.data.materials.get(STAR_PREVIEW_MAT_NAME)
    if mat and mat.use_nodes and mat.node_tree:
        b_node = mat.node_tree.nodes.get("Star_Brightness_Value")
        if b_node and b_node.outputs:
            b_node.outputs[0].default_value = float(self.preview_brightness)


def _on_update_preview_size(self, context):
    rebuild_star_preview_from_scene(scene=context.scene)


def _on_update_sun_preview_brightness(self, context):
    val = float(self.sun_preview_brightness)
    for mat in bpy.data.materials:
        if mat and mat.get("x4_is_preview_mat") and mat.use_nodes and mat.node_tree:
            bn = mat.node_tree.nodes.get("Sun_Preview_Brightness")
            if bn and bn.outputs:
                bn.outputs[0].default_value = val


def _on_update_sun_preview_size(self, context):
    build_or_update_sun_previews(scene=context.scene, context=context)


def update_orbit_ranges(self, context):
    self.min_dist = self.orbit_radius - self.orbit_buffer
    self.max_dist = self.orbit_radius + self.orbit_buffer


def update_count_base(self, context):
    if not context.scene.get("x4_is_varying", False):
        self.count_base = self.count


class X4_Star_Properties(bpy.types.PropertyGroup):
    count: bpy.props.IntProperty(name="Count", default=5000, min=1, update=update_count_base)
    count_base: bpy.props.IntProperty(name="Count Base", default=5000)
    orbit_radius: bpy.props.FloatProperty(name="Orbit Radius", default=450000000.0, update=update_orbit_ranges)
    orbit_buffer: bpy.props.FloatProperty(name="Orbit Buffer", default=25000000.0, update=update_orbit_ranges)
    min_dist: bpy.props.FloatProperty(name="Min Orbit", default=425000000.0)
    max_dist: bpy.props.FloatProperty(name="Max Orbit", default=475000000.0)
    energy_min: bpy.props.FloatProperty(name="Min Energy", default=0.2, min=0.0)
    energy_max: bpy.props.FloatProperty(name="Max Energy", default=1.0, min=0.0)
    spec_min: bpy.props.FloatProperty(name="Min Specular", default=0.0, min=0.0, max=0.875)
    spec_max: bpy.props.FloatProperty(name="Max Specular", default=0.875, min=0.0, max=0.875)
    range_min: bpy.props.FloatProperty(name="Min Range", default=0.5, min=0.1)
    range_max: bpy.props.FloatProperty(name="Max Range", default=2.0, min=0.1)
    color_start: bpy.props.FloatVectorProperty(name="Color A", subtype='COLOR', default=(1.0, 0.9, 0.8), min=0.0, max=1.0)
    color_end: bpy.props.FloatVectorProperty(name="Color B", subtype='COLOR', default=(0.8, 0.9, 1.0), min=0.0, max=1.0)
    seed: bpy.props.IntProperty(name="Seed", default=42)

    show_star_preview: bpy.props.BoolProperty(
        name="Show Star Sprites",
        description="Displays X4-accurate star_sprites_01_diffhq billboards for all Small Stars in the 3D Viewport",
        default=True,
        update=_on_toggle_star_preview,
    )
    show_sun_preview: bpy.props.BoolProperty(
        name="Show Sun Lens Effect",
        description="Displays the authentic X4 lens_effects.xml star/corona/rays visual on cluster Omni lights",
        default=True,
        update=_on_toggle_sun_preview,
    )
    show_light_gizmos: bpy.props.BoolProperty(
        name="Show Light Gizmos",
        description="Unhides the Small Stars point light objects in the viewport for manual selection/editing",
        default=False,
        update=_on_toggle_light_gizmos,
    )
    preview_brightness: bpy.props.FloatProperty(
        name="Star Brightness",
        description="Adjusts the visual brightness of X4 small star sprites in Blender",
        default=1.0,
        min=0.0,
        soft_max=5.0,
        max=20.0,
        update=_on_update_preview_brightness,
    )
    preview_size_scale: bpy.props.FloatProperty(
        name="Star Size",
        description="Scales the apparent sprite size of small stars in Blender",
        default=1.0,
        min=0.1,
        soft_max=4.0,
        max=10.0,
        update=_on_update_preview_size,
    )
    sun_preview_brightness: bpy.props.FloatProperty(
        name="Sun Brightness",
        description="Adjusts the viewport brightness multiplier of the X4 lens_effects.xml Sun preview",
        default=1.0,
        min=0.05,
        soft_max=5.0,
        max=20.0,
        update=_on_update_sun_preview_brightness,
    )
    sun_preview_size_scale: bpy.props.FloatProperty(
        name="Sun Scale",
        description="Adjusts the viewport scale multiplier of the X4 lens_effects.xml Sun preview",
        default=1.0,
        min=0.1,
        soft_max=3.0,
        max=10.0,
        update=_on_update_sun_preview_size,
    )
    filter_sun_lenseffects: bpy.props.BoolProperty(
        name="Only Sun / Star Effects",
        description="Filters the lens_effects.xml dropdown to sun/star/corona effects (disable to list all lens effects)",
        default=True,
    )


class X4_OT_SelectClusterOmni(bpy.types.Operator):
    bl_idname = "x4.select_cluster_omni"
    bl_label = "Select Omni Light"
    bl_description = "Selects this cluster Omni light so you can edit its Lens Effect / Star Type"
    bl_options = {'REGISTER', 'UNDO'}

    target_name: bpy.props.StringProperty(default="")

    def execute(self, context):
        obj = bpy.data.objects.get(self.target_name)
        if obj is None:
            return {'CANCELLED'}
        try:
            bpy.ops.object.select_all(action='DESELECT')
        except Exception:
            pass
        obj.hide_viewport = False
        try:
            obj.select_set(True)
            context.view_layer.objects.active = obj
        except Exception:
            pass
        return {'FINISHED'}


class X4_OT_RollSeed(bpy.types.Operator):
    bl_idname = "x4.roll_seed"
    bl_label = "Roll"
    bl_description = "Rolls a new random seed"

    def execute(self, context):
        context.scene.x4_star_props.seed = random.randint(0, 999999)
        return {'FINISHED'}


class X4_OT_Random_Count(bpy.types.Operator):
    bl_idname = "x4.random_count"
    bl_label = "Vary Count"

    def execute(self, context):
        props = context.scene.x4_star_props
        context.scene["x4_is_varying"] = True
        props.count = max(1, props.count_base + random.randint(-500, 500))
        context.scene["x4_is_varying"] = False
        return {'FINISHED'}


class X4_OT_Get_Orbit_Picker(bpy.types.Operator):
    bl_idname = "x4.get_orbit_picker"
    bl_label = "Pick Object for Orbit"

    def modal(self, context, event):
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            coord = event.mouse_region_x, event.mouse_region_y
            region, rv3d = context.region, context.region_data
            view_vector = view3d_utils.region_2d_to_vector_3d(region, rv3d, coord)
            ray_origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, coord)
            result, location, normal, index, hit_obj, matrix = context.scene.ray_cast(
                context.view_layer.depsgraph, ray_origin, view_vector
            )
            if result and hit_obj:
                props = context.scene.x4_star_props
                avg_dim_radius = (hit_obj.dimensions.x + hit_obj.dimensions.y + hit_obj.dimensions.z) / 6.0
                props.orbit_radius = hit_obj.location.length + avg_dim_radius
                context.window.cursor_modal_restore()
                context.area.tag_redraw()
                return {'FINISHED'}
            context.window.cursor_modal_restore()
            return {'CANCELLED'}
        elif event.type in {'RIGHTMOUSE', 'ESC'}:
            context.window.cursor_modal_restore()
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}

    def invoke(self, context, event):
        if context.space_data.type == 'VIEW_3D':
            context.window_manager.modal_handler_add(self)
            context.window.cursor_modal_set('EYEDROPPER')
            return {'RUNNING_MODAL'}
        return {'CANCELLED'}


class X4_OT_Generator(bpy.types.Operator):
    bl_idname = "x4.star_generator"
    bl_label = "Generate Stars"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        props = context.scene.x4_star_props
        random.seed(props.seed)
        col_name = "Small Stars"
        col = bpy.data.collections.get(col_name) or bpy.data.collections.new(col_name)
        if col.name not in context.scene.collection.children:
            context.scene.collection.children.link(col)
        for obj in list(col.objects):
            old_data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if old_data and old_data.users == 0:
                bpy.data.lights.remove(old_data)

        records = []
        for i in range(1, props.count + 1):
            radius = random.uniform(props.min_dist, props.max_dist)
            phi, theta = random.uniform(0, 2 * math.pi), math.acos(random.uniform(-1, 1))
            light_data = bpy.data.lights.new(name=f"smallstar_data_{i}", type='POINT')
            energy = random.uniform(props.energy_min, props.energy_max)
            spec = round(random.uniform(props.spec_min, props.spec_max) * 8.0) / 8.0
            spec = min(0.875, max(0.0, spec))
            r_val = random.uniform(props.range_min, props.range_max)

            light_data.energy = energy
            light_data.specular_factor = spec
            light_data.use_custom_distance = True
            light_data.cutoff_distance = r_val
            f = random.random()
            col_rgb = [props.color_start[c] * (1 - f) + props.color_end[c] * f for c in range(3)]
            light_data.color = col_rgb
            light_data.use_shadow = False

            obj = bpy.data.objects.new(name=f"smallstar_{i}", object_data=light_data)
            col.objects.link(obj)
            bx = radius * math.sin(theta) * math.cos(phi)
            by = radius * math.sin(theta) * math.sin(phi)
            bz = radius * math.cos(theta)
            obj.location = (bx, by, bz)
            records.append((bx, by, bz, col_rgb[0], col_rgb[1], col_rgb[2], energy, r_val, spec))

        build_star_preview_from_records(records, scene=context.scene, root_path=_resolve_root_path(context))
        return {'FINISHED'}


class X4_OT_RefreshStarPreview(bpy.types.Operator):
    bl_idname = "x4.refresh_star_preview"
    bl_label = "Refresh Star Preview"
    bl_description = "Rebuilds the visual X4 star sprite mesh and lens_effects.xml sun previews"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        _LENS_EFFECTS_FILE_CACHE["sig"] = None
        _LENSFLARE_PARTS_CACHE["sig"] = None
        _LENSFLARE_MATLIB_CACHE["sig"] = None
        rebuild_star_preview_from_scene(scene=context.scene, root_path=_resolve_root_path(context))
        return {'FINISHED'}


class X4_OT_Clear(bpy.types.Operator):
    bl_idname = "x4.clear_stars"
    bl_label = "Clear All"

    def execute(self, context):
        col = bpy.data.collections.get("Small Stars")
        if col:
            for obj in list(col.objects):
                old_data = obj.data
                bpy.data.objects.remove(obj, do_unlink=True)
                if old_data and old_data.users == 0:
                    bpy.data.lights.remove(old_data)
        preview_obj = bpy.data.objects.get(STAR_PREVIEW_OBJ_NAME)
        if preview_obj:
            old_me = preview_obj.data
            bpy.data.objects.remove(preview_obj, do_unlink=True)
            if old_me and old_me.users == 0:
                bpy.data.meshes.remove(old_me)
        return {'FINISHED'}


classes = (
    X4_OT_SelectClusterOmni,
    X4_OT_RollSeed,
    X4_Star_Properties,
    X4_OT_Random_Count,
    X4_OT_Get_Orbit_Picker,
    X4_OT_Generator,
    X4_OT_RefreshStarPreview,
    X4_OT_Clear,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.x4_star_props = bpy.props.PointerProperty(type=X4_Star_Properties)

    bpy.types.Object.x4_omni_lenseffect_enum = bpy.props.EnumProperty(
        name="Lens Effect",
        description="X4 Star / Lens Flare Effect from libraries/lens_effects.xml (controls the visual star appearance and exports to <omni lenseffect='...'/>)",
        items=_enum_omni_lenseffect_items,
        get=_get_omni_lenseffect_enum,
        set=_set_omni_lenseffect_enum,
    )
    bpy.types.Object.x4_omni_trigger = bpy.props.BoolProperty(
        name="Trigger",
        description="Exports trigger='1' on the <omni> element (required in X4 for active sun lens flares)",
        get=_get_omni_trigger,
        set=_set_omni_trigger,
    )
    bpy.types.Object.x4_omni_lighteffect = bpy.props.BoolProperty(
        name="Light Effect",
        description="Exports lighteffect='1' on the <omni> element",
        get=_get_omni_lighteffect,
        set=_set_omni_lighteffect,
    )
    bpy.types.Object.x4_omni_is_ambient = bpy.props.BoolProperty(
        name="Ambient Light",
        description="Marks this light via custom property 'x4_is_ambient' so it exports cleanly as an X4 <ambient> cluster light instead of <omni>",
        get=_get_omni_is_ambient,
        set=_set_omni_is_ambient,
    )
    bpy.types.Object.x4_omni_intensity = bpy.props.FloatProperty(
        name="X4 Light Intensity",
        description="Direct X4 <omni>/<ambient> intensity='...' lighting strength (0.0 = pure visual star/lensflare without illuminating ships)",
        min=0.0,
        soft_max=5.0,
        max=50.0,
        step=5,
        precision=3,
        get=_get_omni_x4_intensity,
        set=_set_omni_x4_intensity,
    )


def unregister():
    for attr in ("x4_omni_lenseffect_enum", "x4_omni_trigger", "x4_omni_lighteffect", "x4_omni_is_ambient", "x4_omni_intensity"):
        if hasattr(bpy.types.Object, attr):
            delattr(bpy.types.Object, attr)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    if hasattr(bpy.types.Scene, "x4_star_props"):
        del bpy.types.Scene.x4_star_props

