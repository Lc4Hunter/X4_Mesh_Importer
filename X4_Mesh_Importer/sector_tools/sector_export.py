import copy
import fnmatch
import glob
import os
import re
import xml.etree.ElementTree as ET

import bpy
from mathutils import Matrix, Quaternion, Vector

from .. import x4_mod_paths
from .. import x4_universe_core as ucore
from . import object_tools
from . import operators
from . import spline_tools
from . import universe_index


_MACRO_SEL_RE = re.compile(r"macro\[@name=['\"]([^'\"]+)['\"]\]", re.IGNORECASE)
_CONN_SEL_RE = re.compile(r"connection\[@name=['\"]([^'\"]+)['\"]\]", re.IGNORECASE)
_GENERIC_GATE_CONN_RE = re.compile(
    r"^connection_(ClusterGate|SectorGate|SuperHighwayGate)(\.\d+)?$",
    re.IGNORECASE,
)
_BLENDER_DUP_SUFFIX_RE = re.compile(r"\.\d+$")


def _fmt_num(val, decimals=4):
    v = float(val)
    if abs(v) < 1e-6:
        return "0"
    if abs(v - round(v)) < 1e-4:
        return str(int(round(v)))
    s = f"{v:.{decimals}f}".rstrip("0").rstrip(".")
    return s if s and s != "-0" else "0"


def _fmt_quat(val):
    v = float(val)
    if abs(v) < 1e-7:
        return "0"
    if abs(v - 1.0) < 1e-7:
        return "1"
    if abs(v + 1.0) < 1e-7:
        return "-1"
    s = f"{v:.7f}".rstrip("0").rstrip(".")
    return s if s and s != "-0" else "0"


def _safe_float(val, default=0.0):
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _clean_id(raw_text):
    txt = (raw_text or "").strip()
    txt = _BLENDER_DUP_SUFFIX_RE.sub("", txt)
    txt = re.sub(r"[^A-Za-z0-9_\-]", "_", txt)
    return txt.strip("_")


def _strip_macro_suffix(name):
    if (name or "").lower().endswith("_macro"):
        return name[:-6]
    return name or ""


def _quat_is_identity(quat_x4):
    qw, _qx, _qy, _qz = quat_x4
    return abs(abs(float(qw)) - 1.0) <= 1e-5


def _quats_match(q1, q2, dot_tol=0.99995):
    v1 = Quaternion((float(q1[0]), float(q1[1]), float(q1[2]), float(q1[3]))).normalized()
    v2 = Quaternion((float(q2[0]), float(q2[1]), float(q2[2]), float(q2[3]))).normalized()
    dot = abs(v1.w * v2.w + v1.x * v2.x + v1.y * v2.y + v1.z * v2.z)
    return dot >= dot_tol


def _pos_match(p1, p2, tol_m=1.0):
    return (
        abs(float(p1[0]) - float(p2[0])) <= tol_m
        and abs(float(p1[1]) - float(p2[1])) <= tol_m
        and abs(float(p1[2]) - float(p2[2])) <= tol_m
    )


def _blender_mat_to_x4_pos_quat(rel_mat):
    loc_b = rel_mat.to_translation()
    pos_x4 = (float(loc_b.x), float(loc_b.z), float(loc_b.y))
    q_b = rel_mat.to_3x3().normalized().to_quaternion().normalized()
    quat_x4 = (float(q_b.w), float(-q_b.x), float(-q_b.z), float(-q_b.y))
    return pos_x4, quat_x4


def _parse_x4_offset(conn_el):
    pos_x4 = (0.0, 0.0, 0.0)
    quat_x4 = (1.0, 0.0, 0.0, 0.0)
    has_offset = False
    has_quat = False
    off_el = ucore._find_child_ci(conn_el, "offset")
    if off_el is not None:
        has_offset = True
        p_el = ucore._find_child_ci(off_el, "position")
        if p_el is not None:
            pos_x4 = (
                _safe_float(p_el.get("x"), 0.0),
                _safe_float(p_el.get("y"), 0.0),
                _safe_float(p_el.get("z"), 0.0),
            )
        q_el = ucore._find_child_ci(off_el, "quaternion")
        if q_el is not None:
            has_quat = True
            quat_x4 = (
                _safe_float(q_el.get("qw"), 1.0),
                _safe_float(q_el.get("qx"), 0.0),
                _safe_float(q_el.get("qy"), 0.0),
                _safe_float(q_el.get("qz"), 0.0),
            )
    return pos_x4, quat_x4, has_offset, has_quat


def _set_offset_on_conn(conn_el, pos_x4, quat_x4, always_write_pos=True):
    need_pos = always_write_pos or not _pos_match(pos_x4, (0.0, 0.0, 0.0), tol_m=1e-3)
    need_quat = not _quat_is_identity(quat_x4)
    if not need_pos and not need_quat:
        old_off = ucore._find_child_ci(conn_el, "offset")
        if old_off is not None:
            conn_el.remove(old_off)
        return

    off_el = ucore._ensure_child_ci(conn_el, "offset", insert_index=0, dedup=True)
    if need_pos:
        p_el = ucore._ensure_child_ci(off_el, "position", insert_index=0, dedup=True)
        p_el.attrib.clear()
        p_el.set("x", _fmt_num(pos_x4[0]))
        p_el.set("y", _fmt_num(pos_x4[1]))
        p_el.set("z", _fmt_num(pos_x4[2]))
    else:
        old_p = ucore._find_child_ci(off_el, "position")
        if old_p is not None:
            off_el.remove(old_p)

    if need_quat:
        q_el = ucore._ensure_child_ci(off_el, "quaternion", dedup=True)
        q_el.attrib.clear()
        q_el.set("qx", _fmt_quat(quat_x4[1]))
        q_el.set("qy", _fmt_quat(quat_x4[2]))
        q_el.set("qz", _fmt_quat(quat_x4[3]))
        q_el.set("qw", _fmt_quat(quat_x4[0]))
    else:
        old_q = ucore._find_child_ci(off_el, "quaternion")
        if old_q is not None:
            off_el.remove(old_q)


def _build_offset_element(pos_x4, quat_x4, always_write_pos=True):
    off_el = ET.Element("offset")
    if always_write_pos or not _pos_match(pos_x4, (0.0, 0.0, 0.0), tol_m=1e-3):
        ET.SubElement(off_el, "position", {
            "x": _fmt_num(pos_x4[0]),
            "y": _fmt_num(pos_x4[1]),
            "z": _fmt_num(pos_x4[2]),
        })
    if not _quat_is_identity(quat_x4):
        ET.SubElement(off_el, "quaternion", {
            "qx": _fmt_quat(quat_x4[1]),
            "qy": _fmt_quat(quat_x4[2]),
            "qz": _fmt_quat(quat_x4[3]),
            "qw": _fmt_quat(quat_x4[0]),
        })
    return off_el


def _short_cluster_tag(cluster_id_or_macro):
    cid = _strip_macro_suffix(cluster_id_or_macro or "")
    m_num = re.match(r"^Cluster_(\d+)$", cid, re.IGNORECASE)
    if m_num:
        n = int(m_num.group(1))
        return f"{n:03d}" if n < 100 else str(n)
    if cid.lower().startswith("cluster_"):
        return cid[8:]
    return cid or "Custom"


def _resolve_clean_gate_conn_name(
    conn_obj,
    src_cluster_id,
    src_sector_id,
    target_cluster_macro,
    assigned_names_low,
    reserved_explicit_low,
):
    raw_name = (conn_obj.name or "").strip()
    is_generic = (
        not raw_name
        or bool(_GENERIC_GATE_CONN_RE.match(raw_name))
        or bool(_BLENDER_DUP_SUFFIX_RE.search(raw_name))
    )
    if not is_generic:
        clean_existing = re.sub(r"[^A-Za-z0-9_\-]", "_", raw_name)
        if clean_existing.lower() not in assigned_names_low:
            assigned_names_low.add(clean_existing.lower())
            if conn_obj.name != clean_existing and clean_existing not in bpy.data.objects:
                conn_obj.name = clean_existing
            return clean_existing

    src_tag = _short_cluster_tag(src_cluster_id)
    m_sec = re.search(r"Sector0*(\d+)$", src_sector_id or "", re.IGNORECASE)
    sec_num = int(m_sec.group(1)) if m_sec else 1

    if target_cluster_macro and target_cluster_macro != "__NONE__":
        dst_cid = _strip_macro_suffix(target_cluster_macro)
        dst_tag = _short_cluster_tag(dst_cid)
        if dst_cid.lower() == (src_cluster_id or "").lower():
            base = f"connection_SectorGate{src_tag}S{sec_num}"
        else:
            src_part = f"{src_tag}{sec_num}" if sec_num > 1 else src_tag
            base = f"connection_ClusterGate{src_part}To{dst_tag}"
    else:
        src_part = f"{src_tag}S{sec_num}" if sec_num > 1 else src_tag
        base = f"connection_ClusterGate{src_part}"

    cand = base
    idx = 1
    while (
        cand.lower() in assigned_names_low
        or cand.lower() in reserved_explicit_low
        or (cand in bpy.data.objects and bpy.data.objects.get(cand) != conn_obj)
    ):
        idx += 1
        cand = f"{base}_{idx:02d}"

    assigned_names_low.add(cand.lower())
    conn_obj.name = cand
    return cand


def _parse_galaxy_endpoint(path_str):
    parts = [p for p in (path_str or "").replace("\\", "/").split("/") if p and p not in (".", "..")]
    if len(parts) < 4:
        return None
    return parts[-4], parts[-3], parts[-2], parts[-1]


def detect_sector_mod_file_prefix(mod_dir, fallback_prefix=""):
    if not mod_dir:
        return fallback_prefix or "custom"
    norm_mod = os.path.normpath(mod_dir)
    ext_name = os.path.basename(norm_mod)
    fb = re.sub(r"[^A-Za-z0-9_\-]", "_", (fallback_prefix or "").strip() or ext_name) or "custom"
    map_dir = ucore._find_case_insensitive_subdir(norm_mod, ("maps", "xu_ep2_universe")) or os.path.join(norm_mod, "maps", "xu_ep2_universe")
    return ucore._detect_mod_cluster_file_prefix(map_dir, fb)


def _scan_upstream_universe_for_sector(root_path, mod_dir, scene=None, context=None):
    mod_norm = os.path.normcase(os.path.abspath(os.path.normpath(mod_dir))) if mod_dir else ""
    mod_ids = x4_mod_paths.get_extension_ids(mod_dir) if mod_dir and os.path.isdir(mod_dir) else set()

    def _is_excluded_mod(cand_dir):
        if not cand_dir or not os.path.isdir(cand_dir):
            return True
        c_norm = os.path.normcase(os.path.abspath(os.path.normpath(cand_dir)))
        if mod_norm and c_norm == mod_norm:
            return True
        base = os.path.basename(os.path.normpath(cand_dir)).lower()
        if base.startswith("ego_dlc_"):
            return False
        if mod_ids and (x4_mod_paths.get_extension_ids(cand_dir) & mod_ids):
            return True
        return False

    source_entries = []
    if root_path and os.path.isdir(root_path):
        source_entries.append((os.path.normpath(root_path), ""))
        ext_root = os.path.join(root_path, "extensions")
        if os.path.isdir(ext_root):
            for entry in sorted(os.listdir(ext_root)):
                full_e = os.path.join(ext_root, entry)
                if not os.path.isdir(full_e):
                    continue
                if entry.lower().startswith("ego_dlc_"):
                    source_entries.append((full_e, f"extensions/{entry}"))
                elif not _is_excluded_mod(full_e):
                    source_entries.append((full_e, f"extensions/{entry}"))

    seen_dirs = {os.path.normcase(os.path.abspath(d)) for d, _ in source_entries}
    extra_mods = list(x4_mod_paths.get_mod_locations(context=context, existing_only=True))
    if scene is not None and hasattr(scene, "x4sc_props"):
        src_mod = (scene.x4sc_props.x4_mod_root or "").strip()
        if src_mod:
            extra_mods.append(bpy.path.abspath(src_mod))
    for em in extra_mods:
        if not em or not os.path.isdir(em) or _is_excluded_mod(em):
            continue
        k = os.path.normcase(os.path.abspath(os.path.normpath(em)))
        if k not in seen_dirs:
            seen_dirs.add(k)
            source_entries.append((os.path.normpath(em), f"extensions/{os.path.basename(os.path.normpath(em))}"))

    universe_macro = "XU_EP2_universe_macro"
    cluster_conns = {}
    clusters = {}
    sectors = {}
    zones = {}
    galaxy_links_by_ep = {}
    galaxy_pairs = set()
    upstream_index_entries = []
    upstream_region_names = set()

    def _to_vfs_rel(base_dir, vfs_pref, full_fp):
        rel = os.path.relpath(full_fp, base_dir).replace("\\", "/").lstrip("/")
        if rel.lower().startswith("extensions/"):
            return rel
        return f"{vfs_pref}/{rel}".lstrip("/") if vfs_pref else rel

    def _ingest_galaxy_conns(conn_list):
        for c in conn_list:
            cref = (c.get("ref") or "").strip().lower()
            if cref == "clusters":
                mc = ucore._find_child_ci(c, "macro")
                mref = (mc.get("ref") or "").strip() if mc is not None else ""
                cname = (c.get("name") or "").strip()
                if mref and cname:
                    cluster_conns[mref.lower()] = (mref, cname)
            elif cref == "destination":
                ep_a = _parse_galaxy_endpoint(c.get("path", ""))
                mc = ucore._find_child_ci(c, "macro")
                ep_b = _parse_galaxy_endpoint(mc.get("path", "")) if mc is not None else None
                if ep_a and ep_b:
                    ea_low = tuple(x.lower() for x in ep_a)
                    eb_low = tuple(x.lower() for x in ep_b)
                    lname = (c.get("name") or "").strip()
                    galaxy_pairs.add(frozenset((ea_low, eb_low)))
                    rec = {"link_name": lname, "ep_a": ep_a, "ep_b": ep_b}
                    galaxy_links_by_ep[(ea_low[2], ea_low[3])] = rec
                    galaxy_links_by_ep[(eb_low[2], eb_low[3])] = rec

    def _ingest_cluster_macro(m_el, vfs_rel):
        mname = (m_el.get("name") or "").strip()
        if not mname:
            return
        centry = clusters.setdefault(mname.lower(), {
            "macro_exact": mname,
            "vfs_rel": vfs_rel,
            "sectors": {},
            "regions": {},
        })
        conns_el = ucore._find_child_ci(m_el, "connections")
        if conns_el is not None:
            _ingest_cluster_conns(centry, conns_el)

    def _ingest_cluster_conns(centry, conns_parent):
        for c in conns_parent:
            if not ucore._is_xml_elem(c) or c.tag.lower() != "connection":
                continue
            cref = (c.get("ref") or "").strip().lower()
            cname = (c.get("name") or "").strip()
            pos_x4, quat_x4, has_off, has_quat = _parse_x4_offset(c)
            mc = ucore._find_child_ci(c, "macro")
            if cref == "sectors" and mc is not None and (mc.get("ref") or "").strip():
                sref = mc.get("ref").strip()
                centry["sectors"][sref.lower()] = {
                    "conn_name": cname or f"{_strip_macro_suffix(sref)}_connection",
                    "macro_exact": sref,
                    "pos_x4": pos_x4,
                    "quat_x4": quat_x4,
                    "has_offset": has_off,
                }
            elif cref == "regions" and cname:
                reg_el = mc.find("./properties/region") if mc is not None else None
                rref = (reg_el.get("ref") or "").strip() if reg_el is not None else ""
                centry["regions"][cname.lower()] = {
                    "conn_name": cname,
                    "region_ref": rref,
                    "pos_x4": pos_x4,
                    "quat_x4": quat_x4,
                    "has_offset": has_off,
                    "has_quat": has_quat,
                }

    def _ingest_sector_conns(sentry, conns_parent):
        for c in conns_parent:
            if not ucore._is_xml_elem(c) or c.tag.lower() != "connection":
                continue
            if (c.get("ref") or "").strip().lower() != "zones":
                continue
            mc = ucore._find_child_ci(c, "macro")
            zref = (mc.get("ref") or "").strip() if mc is not None else ""
            if not zref:
                continue
            zconn = (c.get("name") or f"{_strip_macro_suffix(zref)}_connection").strip()
            pos_x4, quat_x4, has_off, has_quat = _parse_x4_offset(c)
            sentry["zones"][zref.lower()] = {
                "zone_conn": zconn,
                "zone_macro": zref,
                "pos_x4": pos_x4,
                "quat_x4": quat_x4,
                "has_offset": has_off,
                "has_quat": has_quat,
            }

    def _ingest_zone_conns(zentry, conns_parent):
        for c in conns_parent:
            if not ucore._is_xml_elem(c) or c.tag.lower() != "connection":
                continue
            cref = (c.get("ref") or "").strip().lower()
            cname = (c.get("name") or "").strip()
            if cref == "gates" and cname:
                mc = ucore._find_child_ci(c, "macro")
                gm = (mc.get("ref") or "props_gates_anc_gate_macro").strip() if mc is not None else "props_gates_anc_gate_macro"
                pos_x4, quat_x4, has_off, has_quat = _parse_x4_offset(c)
                zentry["gates"][cname.lower()] = {
                    "gate_conn": cname,
                    "gate_macro": gm,
                    "pos_x4": pos_x4,
                    "quat_x4": quat_x4,
                    "has_offset": has_off,
                    "has_quat": has_quat,
                }

    for base_dir, vfs_pref in source_entries:
        idx_fp = os.path.join(base_dir, "index", "macros.xml")
        if os.path.isfile(idx_fp):
            try:
                ir = ET.parse(idx_fp).getroot()
                for ent in ir.findall(".//entry"):
                    enm = (ent.get("name") or "").strip().lower()
                    evl = (ent.get("value") or "").strip()
                    if enm and evl:
                        upstream_index_entries.append((enm, evl))
            except Exception:
                pass

        reg_glob_list = (
            sorted(glob.glob(os.path.join(base_dir, "libraries", "region_definitions*.xml")))
            + sorted(glob.glob(os.path.join(base_dir, "extensions", "*", "libraries", "region_definitions*.xml")))
        )
        for rfp in reg_glob_list:
            if os.path.normcase(rfp).startswith(os.path.normcase(os.path.join(base_dir, "extensions", "ego_dlc_"))) and not vfs_pref:
                continue
            try:
                rr = ET.parse(rfp).getroot()
                for reg_el in rr.findall(".//region"):
                    rn = (reg_el.get("name") or "").strip().lower()
                    if rn:
                        upstream_region_names.add(rn)
            except Exception:
                pass

        map_globs = [sorted(glob.glob(os.path.join(base_dir, "maps", "xu_ep2_universe", "*.xml")))]
        if vfs_pref.startswith("extensions/") and not os.path.basename(base_dir).lower().startswith("ego_dlc_"):
            map_globs.append(sorted(glob.glob(os.path.join(base_dir, "extensions", "*", "maps", "xu_ep2_universe", "*.xml"))))

        for flist in map_globs:
            for fp in flist:
                if os.sep + "backup" + os.sep in fp.lower():
                    continue
                try:
                    rt = ET.parse(fp).getroot()
                except Exception:
                    continue
                vfs_rel = _to_vfs_rel(base_dir, vfs_pref, fp)

                for m in rt.findall(".//macro"):
                    mcls = (m.get("class") or "").strip().lower()
                    mname = (m.get("name") or "").strip()
                    if not mname:
                        continue
                    conns_el = ucore._find_child_ci(m, "connections")
                    if mcls == "galaxy":
                        universe_macro = mname
                        if conns_el is not None:
                            _ingest_galaxy_conns(list(conns_el))
                    elif mcls == "cluster":
                        _ingest_cluster_macro(m, vfs_rel)
                    elif mcls == "sector":
                        sentry = sectors.setdefault(mname.lower(), {
                            "macro_exact": mname,
                            "vfs_rel": vfs_rel,
                            "zones": {},
                        })
                        if conns_el is not None:
                            _ingest_sector_conns(sentry, conns_el)
                    elif mcls == "zone":
                        zentry = zones.setdefault(mname.lower(), {
                            "macro_exact": mname,
                            "vfs_rel": vfs_rel,
                            "has_connections_el": conns_el is not None,
                            "gates": {},
                        })
                        if conns_el is not None:
                            _ingest_zone_conns(zentry, conns_el)

                if rt.tag.lower() == "diff":
                    for add_el in rt.findall(".//add"):
                        sel = (add_el.get("sel") or "").strip()
                        if "xu_ep2_universe_macro" in sel.lower() and "connections" in sel.lower():
                            _ingest_galaxy_conns(list(add_el))
                            continue
                        mm = _MACRO_SEL_RE.search(sel)
                        if mm and "connections" in sel.lower():
                            tmac_low = mm.group(1).strip().lower()
                            if tmac_low in clusters:
                                _ingest_cluster_conns(clusters[tmac_low], add_el)
                            elif tmac_low in sectors:
                                _ingest_sector_conns(sectors[tmac_low], add_el)
                            elif tmac_low in zones:
                                zones[tmac_low]["has_connections_el"] = True
                                _ingest_zone_conns(zones[tmac_low], add_el)

    return {
        "universe_macro": universe_macro,
        "cluster_conns": cluster_conns,
        "clusters": clusters,
        "sectors": sectors,
        "zones": zones,
        "galaxy_links_by_ep": galaxy_links_by_ep,
        "galaxy_pairs": galaxy_pairs,
        "upstream_index_entries": upstream_index_entries,
        "upstream_region_names": upstream_region_names,
    }


def _resolve_sector_cluster_offset_x4(mod_dir, cluster_macro, sector_macro, up_baseline):
    cm_low = (cluster_macro or "").lower()
    sm_low = (sector_macro or "").lower()

    if mod_dir and os.path.isdir(mod_dir):
        cand_files = (
            sorted(glob.glob(os.path.join(mod_dir, "maps", "xu_ep2_universe", "*cluster*.xml")))
            + sorted(glob.glob(os.path.join(mod_dir, "extensions", "*", "maps", "xu_ep2_universe", "*cluster*.xml")))
        )
        for fp in cand_files:
            try:
                rt = ET.parse(fp).getroot()
            except Exception:
                continue
            for m in rt.findall(".//macro[@class='cluster']"):
                if (m.get("name") or "").strip().lower() == cm_low:
                    for c in m.findall(".//connection[@ref='sectors']"):
                        mc = ucore._find_child_ci(c, "macro")
                        if mc is not None and (mc.get("ref") or "").strip().lower() == sm_low:
                            pos_x4, _, _, _ = _parse_x4_offset(c)
                            return pos_x4
            if rt.tag.lower() == "diff":
                for op in rt.findall(".//add") + rt.findall(".//replace"):
                    sel = (op.get("sel") or "").strip()
                    mm = _MACRO_SEL_RE.search(sel)
                    if mm and mm.group(1).strip().lower() == cm_low:
                        for c in op.findall(".//connection[@ref='sectors']"):
                            mc = ucore._find_child_ci(c, "macro")
                            if mc is not None and (mc.get("ref") or "").strip().lower() == sm_low:
                                pos_x4, _, _, _ = _parse_x4_offset(c)
                                return pos_x4

    up_c = up_baseline["clusters"].get(cm_low)
    if up_c and sm_low in up_c["sectors"]:
        return up_c["sectors"][sm_low]["pos_x4"]
    return (0.0, 0.0, 0.0)


def _extract_scene_sector_state(context, scene, up_baseline):
    props = scene.x4sc_props
    sector_obj = operators.find_target_sector_object(context)
    if sector_obj is None:
        return None, "No Sector layout found in scene. Click 'Create Sector Layout' or 'Import Sector' first."

    raw_cid = _clean_id(props.cluster_name or sector_obj.get("x4sc_cluster_name") or scene.get("x4_cluster_id") or "")
    combined_sid = _clean_id(operators.get_combined_sector_name(props) or sector_obj.name)
    if not raw_cid:
        m_cl = re.match(r"^(Cluster_[A-Za-z0-9]+)_Sector", combined_sid, re.IGNORECASE)
        raw_cid = m_cl.group(1) if m_cl else "Cluster_01"

    cand_cm = f"{raw_cid}_macro"
    cand_sm = f"{combined_sid}_macro"

    up_c = up_baseline["clusters"].get(cand_cm.lower())
    if up_c is not None:
        cluster_macro = up_c["macro_exact"]
    elif cand_cm.lower() in up_baseline["cluster_conns"]:
        cluster_macro = up_baseline["cluster_conns"][cand_cm.lower()][0]
    else:
        cluster_macro = cand_cm

    if cluster_macro.lower() in up_baseline["cluster_conns"]:
        cluster_conn = up_baseline["cluster_conns"][cluster_macro.lower()][1]
    else:
        cluster_conn = f"{_strip_macro_suffix(cluster_macro)}_connection"

    up_s = up_baseline["sectors"].get(cand_sm.lower())
    sector_macro = up_s["macro_exact"] if up_s is not None else cand_sm
    if up_c is not None and sector_macro.lower() in up_c["sectors"]:
        sector_conn = up_c["sectors"][sector_macro.lower()]["conn_name"]
    else:
        sector_conn = f"{_strip_macro_suffix(sector_macro)}_connection"

    sector_id = _strip_macro_suffix(sector_macro)
    cluster_id = _strip_macro_suffix(cluster_macro)
    sec_inv = sector_obj.matrix_world.inverted()

    zone_objs = []
    seen_z_objs = set()
    for ch in sector_obj.children:
        if ch.get("x4sc_zone"):
            zone_objs.append(ch)
            seen_z_objs.add(ch.name)
    for obj in scene.objects:
        if obj.get("x4sc_zone") and obj.name not in seen_z_objs:
            zone_objs.append(obj)
            seen_z_objs.add(obj.name)

    assigned_gate_conns_low = set()
    reserved_explicit_low = set()
    for z_o in zone_objs:
        for ch_o in z_o.children:
            if hasattr(ch_o, "x4sc_gate") and ch_o.x4sc_gate.is_gate_connection:
                rn = (ch_o.name or "").strip()
                if rn and not _GENERIC_GATE_CONN_RE.match(rn) and not _BLENDER_DUP_SUFFIX_RE.search(rn):
                    reserved_explicit_low.add(re.sub(r"[^A-Za-z0-9_\-]", "_", rn).lower())

    up_sec_zones = up_s["zones"] if up_s is not None else {}
    up_sec_zones_by_conn = {zd["zone_conn"].lower(): zd for zd in up_sec_zones.values()}

    zones_spec = []
    zone_obj_map = {}

    for z_obj in zone_objs:
        clean_zname = _clean_id(z_obj.name) or f"Zone001_{sector_id}"
        saved_zmacro = (z_obj.get("x4sc_zone_macro") or "").strip()
        saved_zconn = (z_obj.get("x4sc_zone_conn") or "").strip()

        cand_zm_low = (saved_zmacro or f"{clean_zname}_macro").lower()
        up_zd = up_sec_zones.get(cand_zm_low) or (up_sec_zones_by_conn.get(saved_zconn.lower()) if saved_zconn else None)

        if up_zd is not None:
            z_macro = up_zd["zone_macro"]
            z_conn = up_zd["zone_conn"]
        else:
            z_macro = saved_zmacro if saved_zmacro and saved_zmacro.lower().startswith(clean_zname.lower()) else f"{clean_zname}_macro"
            z_conn = saved_zconn if (saved_zconn and _strip_macro_suffix(z_macro).lower() in saved_zconn.lower()) else f"{_strip_macro_suffix(z_macro)}_connection"
            z_obj["x4sc_zone_conn"] = z_conn
            z_obj["x4sc_zone_macro"] = z_macro

        z_rel_mat = sec_inv @ z_obj.matrix_world
        z_pos_x4, z_quat_x4 = _blender_mat_to_x4_pos_quat(z_rel_mat)
        z_inv = z_obj.matrix_world.inverted()

        gates_spec = []
        objects_spec = []

        for ch in z_obj.children:
            if hasattr(ch, "x4sc_gate") and ch.x4sc_gate.is_gate_connection:
                gate_mesh_obj = object_tools.find_active_gate_object(ch)
                if object_tools.is_superhighway_connection(ch, gate_mesh_obj):
                    continue

                xg = ch.x4sc_gate
                tgt_cm = xg.target_cluster if (xg.target_cluster and xg.target_cluster != "__NONE__") else xg.target_cluster_macro
                g_conn = _resolve_clean_gate_conn_name(
                    conn_obj=ch,
                    src_cluster_id=cluster_id,
                    src_sector_id=sector_id,
                    target_cluster_macro=tgt_cm,
                    assigned_names_low=assigned_gate_conns_low,
                    reserved_explicit_low=reserved_explicit_low,
                )

                raw_gmacro = (gate_mesh_obj.x4sc_asset.macro_ref if gate_mesh_obj is not None else "") or "props_gates_anc_gate_macro"
                g_macro = _BLENDER_DUP_SUFFIX_RE.sub("", raw_gmacro.strip()) or "props_gates_anc_gate_macro"

                pivot_mw = gate_mesh_obj.matrix_world if gate_mesh_obj is not None else ch.matrix_world
                g_rel_mat = z_inv @ pivot_mw
                g_pos_x4, g_quat_x4 = _blender_mat_to_x4_pos_quat(g_rel_mat)

                t_c_conn = (xg.target_cluster_conn or "").strip()
                t_s_conn = (xg.target_sector_conn or "").strip()
                t_z_conn = (xg.target_zone_conn or "").strip()
                t_g_conn = (xg.target_gate_conn or "").strip()

                if (
                    xg.target_cluster and xg.target_cluster != "__NONE__"
                    and xg.target_sector and xg.target_sector != "__NONE__"
                    and xg.target_zone and xg.target_zone != "__NONE__"
                ):
                    gconn_fresh, _gm_fresh = universe_index.get_zone_gate(scene, xg.target_zone)
                    eff_gc = gconn_fresh or t_g_conn
                    if eff_gc:
                        resolved = universe_index.resolve_connection_names(
                            scene, xg.target_cluster, xg.target_sector, xg.target_zone, eff_gc
                        )
                        t_c_conn = resolved["cluster_conn"] or t_c_conn
                        t_s_conn = resolved["sector_conn"] or t_s_conn
                        t_z_conn = resolved["zone_conn"] or t_z_conn
                        t_g_conn = resolved["gate_conn"] or t_g_conn
                elif xg.target_cluster == "__NONE__" and bool(ch.get("x4sc_had_imported_link", False)):
                    t_c_conn = t_s_conn = t_z_conn = t_g_conn = ""

                has_valid_target = bool(t_c_conn and t_s_conn and t_z_conn and t_g_conn)
                gates_spec.append({
                    "_conn_obj": ch,
                    "gate_conn": g_conn,
                    "orig_gate_conn": (ch.get("x4sc_orig_gate_conn") or "").strip(),
                    "had_imported_link": bool(ch.get("x4sc_had_imported_link", False)),
                    "explicitly_unlinked": bool(ch.get("x4sc_had_imported_link", False)) and not has_valid_target,
                    "gate_macro": g_macro,
                    "pos_x4": g_pos_x4,
                    "quat_x4": g_quat_x4,
                    "has_target": has_valid_target,
                    "target_endpoint": (t_c_conn, t_s_conn, t_z_conn, t_g_conn) if has_valid_target else None,
                })

            elif hasattr(ch, "x4sc_asset") and ch.x4sc_asset.is_x4_asset:
                ak = ch.x4sc_asset.asset_kind
                if ak in ('GATE', 'ACCELERATOR', 'ACCELERATOR_02', 'SH_ENTRY', 'SH_EXIT'):
                    continue
                o_rel_mat = z_inv @ ch.matrix_world
                o_pos_x4, o_quat_x4 = _blender_mat_to_x4_pos_quat(o_rel_mat)
                o_conn = f"{_clean_id(ch.name)}_connection"
                o_macro = _BLENDER_DUP_SUFFIX_RE.sub("", (ch.x4sc_asset.macro_ref or "custom_macro").strip())
                o_ref = "asteroids" if "ASTEROID" in ak else "objects"
                objects_spec.append({
                    "conn_name": o_conn,
                    "ref_type": o_ref,
                    "macro_ref": o_macro,
                    "pos_x4": o_pos_x4,
                    "quat_x4": o_quat_x4,
                })

        z_entry = {
            "_obj": z_obj,
            "zone_name": _strip_macro_suffix(z_macro),
            "zone_conn": z_conn,
            "zone_macro": z_macro,
            "pos_x4": z_pos_x4,
            "quat_x4": z_quat_x4,
            "gates": gates_spec,
            "objects": objects_spec,
        }
        zones_spec.append(z_entry)
        zone_obj_map[z_obj.name] = z_entry

    if zones_spec:
        for obj in scene.objects:
            if not (hasattr(obj, "x4sc_asset") and obj.x4sc_asset.is_x4_asset):
                continue
            ak = obj.x4sc_asset.asset_kind
            if ak in ('GATE', 'ACCELERATOR', 'ACCELERATOR_02', 'SH_ENTRY', 'SH_EXIT'):
                continue
            anc = obj.parent
            has_z_anc = False
            while anc is not None:
                if anc.get("x4sc_zone"):
                    has_z_anc = True
                    break
                anc = anc.parent
            if has_z_anc:
                continue

            obj_wpos = obj.matrix_world.to_translation()
            nearest_ze = min(
                zones_spec,
                key=lambda ze: (ze["_obj"].matrix_world.to_translation() - obj_wpos).length_squared,
            )
            o_rel_mat = nearest_ze["_obj"].matrix_world.inverted() @ obj.matrix_world
            o_pos_x4, o_quat_x4 = _blender_mat_to_x4_pos_quat(o_rel_mat)
            nearest_ze["objects"].append({
                "conn_name": f"{_clean_id(obj.name)}_connection",
                "ref_type": "asteroids" if "ASTEROID" in ak else "objects",
                "macro_ref": _BLENDER_DUP_SUFFIX_RE.sub("", (obj.x4sc_asset.macro_ref or "custom_macro").strip()),
                "pos_x4": o_pos_x4,
                "quat_x4": o_quat_x4,
            })

    all_region_objs = [
        o for o in scene.objects
        if o.type in ('CURVE', 'MESH') and hasattr(o, "x4sc_spline") and o.x4sc_spline.is_x4_spline
    ]
    built_regions = spline_tools.build_region_elements(all_region_objs, sector_obj=sector_obj)
    export_regions = []
    for rname, reg_el, gobjs in built_regions:
        cur_sig = spline_tools.compute_region_group_signature(reg_el)
        orig_sigs = [o.get("x4sc_orig_region_sig", "") for o in gobjs]
        is_untouched_upstream = (
            rname.lower() in up_baseline["upstream_region_names"]
            and all(bool(s) and s == cur_sig for s in orig_sigs)
        )
        if is_untouched_upstream:
            continue
        existing_rconn = next((o.get("x4sc_region_conn", "").strip() for o in gobjs if o.get("x4sc_region_conn", "").strip()), "")
        if not existing_rconn:
            existing_rconn = f"{_clean_id(sector_id)}_{_clean_id(rname)}_connection"
        rmacro = existing_rconn[:-len("_connection")] + "_macro" if existing_rconn.lower().endswith("_connection") else f"{existing_rconn}_macro"
        export_regions.append({
            "region_name": rname,
            "conn_name": existing_rconn,
            "macro_name": rmacro,
            "region_el": reg_el,
        })

    return {
        "sector_obj": sector_obj,
        "cluster_id": cluster_id,
        "cluster_macro": cluster_macro,
        "cluster_conn": cluster_conn,
        "sector_id": sector_id,
        "sector_macro": sector_macro,
        "sector_conn": sector_conn,
        "zones": zones_spec,
        "regions": export_regions,
    }, ""


def _sync_zone_macro_element(z_el, z_spec, is_owned_sector=True):
    ucore._ensure_child_ci(z_el, "component", attrib={"ref": "standardzone"}, insert_index=0, dedup=True)
    conns_el = ucore._ensure_child_ci(z_el, "connections", dedup=True)

    existing_gates = {}
    for ch in list(conns_el):
        if ucore._is_xml_elem(ch) and ch.tag.lower() == "connection" and (ch.get("ref") or "").strip().lower() == "gates":
            gn = (ch.get("name") or "").strip().lower()
            existing_gates[gn] = ch
            conns_el.remove(ch)

    desired_obj_names = {o["conn_name"].lower() for o in z_spec["objects"]}
    for ch in list(conns_el):
        if not ucore._is_xml_elem(ch) or ch.tag.lower() != "connection":
            continue
        cref = (ch.get("ref") or "").strip().lower()
        cname_low = (ch.get("name") or "").strip().lower()
        if cref in ("objects", "asteroids") and (is_owned_sector or cname_low in desired_obj_names):
            conns_el.remove(ch)

    for g_sp in z_spec["gates"]:
        prev_g = existing_gates.get(g_sp["gate_conn"].lower()) or (
            existing_gates.get(g_sp["orig_gate_conn"].lower()) if g_sp["orig_gate_conn"] else None
        )
        if prev_g is not None:
            g_conn_el = prev_g
            g_conn_el.set("name", g_sp["gate_conn"])
            g_conn_el.set("ref", "gates")
        else:
            g_conn_el = ET.Element("connection", {"name": g_sp["gate_conn"], "ref": "gates"})

        _set_offset_on_conn(g_conn_el, g_sp["pos_x4"], g_sp["quat_x4"], always_write_pos=True)
        mc_el = ucore._ensure_child_ci(g_conn_el, "macro", dedup=True)
        mc_el.set("ref", g_sp["gate_macro"])
        mc_el.set("connection", "space")
        conns_el.append(g_conn_el)

    for o_sp in z_spec["objects"]:
        o_conn_el = ET.SubElement(conns_el, "connection", {"name": o_sp["conn_name"], "ref": o_sp["ref_type"]})
        _set_offset_on_conn(o_conn_el, o_sp["pos_x4"], o_sp["quat_x4"], always_write_pos=True)
        ET.SubElement(o_conn_el, "macro", {"ref": o_sp["macro_ref"], "connection": "space"})


def _reconcile_galaxy_gate_links(mod_dir, map_dir, scene_state, up_baseline, written_set):
    galaxy_fp = os.path.join(map_dir, "galaxy.xml")
    g_exists = os.path.isfile(galaxy_fp)
    g_root = ucore._parse_xml_preserving_comments(galaxy_fp).getroot() if g_exists else ET.Element("diff")
    universe_macro = up_baseline["universe_macro"] or "XU_EP2_universe_macro"
    g_dirty = False

    c_conn_sec = scene_state["cluster_conn"]
    s_conn_sec = scene_state["sector_conn"]
    s_conn_sec_low = s_conn_sec.lower()

    current_sector_gates_low = set()
    gate_zone_by_gconn_low = {}
    desired_links = []
    upstream_removes_needed = set()

    for z_sp in scene_state["zones"]:
        z_conn = z_sp["zone_conn"]
        for g_sp in z_sp["gates"]:
            g_conn = g_sp["gate_conn"]
            g_low = g_conn.lower()
            current_sector_gates_low.add(g_low)
            gate_zone_by_gconn_low[g_low] = z_conn

            src_ep = (c_conn_sec, s_conn_sec, z_conn, g_conn)
            src_ep_low = tuple(x.lower() for x in src_ep)
            up_link = up_baseline["galaxy_links_by_ep"].get((z_conn.lower(), g_low))

            if g_sp["has_target"] and g_sp["target_endpoint"] is not None:
                dst_ep = g_sp["target_endpoint"]
                dst_ep_low = tuple(x.lower() for x in dst_ep)
                pair_key = frozenset((src_ep_low, dst_ep_low))
                if pair_key in up_baseline["galaxy_pairs"]:
                    continue
                if up_link is not None and up_link.get("link_name"):
                    upstream_removes_needed.add(up_link["link_name"])
                desired_links.append((src_ep, dst_ep))
            elif g_sp["explicitly_unlinked"] and up_link is not None and up_link.get("link_name"):
                upstream_removes_needed.add(up_link["link_name"])

    def _find_dest_container(create_if_missing=False):
        nonlocal g_dirty
        if g_root.tag.lower() == "diff":
            cont = next(
                (
                    ch for ch in g_root
                    if ucore._is_xml_elem(ch)
                    and ch.tag.lower() == "add"
                    and "connections" in (ch.get("sel") or "").lower()
                ),
                None,
            )
            if cont is None and create_if_missing:
                cont = ET.SubElement(g_root, "add", {"sel": f"/macros/macro[@name='{universe_macro}']/connections"})
                g_dirty = True
            return cont
        conns = g_root.find(".//connections")
        if conns is None and create_if_missing:
            mg = g_root.find(".//macro[@class='galaxy']")
            if mg is None:
                mg = ET.SubElement(g_root, "macro", {"name": universe_macro, "class": "galaxy"})
            conns = ET.SubElement(mg, "connections")
            g_dirty = True
        return conns

    if g_root.tag.lower() == "diff" and upstream_removes_needed:
        existing_removes = {
            _CONN_SEL_RE.search(op.get("sel") or "").group(1).lower()
            for op in g_root
            if ucore._is_xml_elem(op) and op.tag.lower() == "remove" and _CONN_SEL_RE.search(op.get("sel") or "")
        }
        for rm_name in sorted(upstream_removes_needed):
            if rm_name.lower() not in existing_removes:
                rm_el = ET.Element("remove", {
                    "sel": f"/macros/macro[@name='{universe_macro}']/connections/connection[@name='{rm_name}']"
                })
                g_root.insert(0, rm_el)
                g_dirty = True

    dest_cont = _find_dest_container(create_if_missing=bool(desired_links))
    if dest_cont is not None:
        existing_dest_conns = []
        for ch in list(dest_cont):
            if not ucore._is_xml_elem(ch) or ch.tag.lower() != "connection":
                continue
            if (ch.get("ref") or "").strip().lower() != "destination":
                continue
            ep_a = _parse_galaxy_endpoint(ch.get("path", ""))
            mc = ucore._find_child_ci(ch, "macro")
            ep_b = _parse_galaxy_endpoint(mc.get("path", "")) if mc is not None else None
            if ep_a and ep_b:
                existing_dest_conns.append((ch, ep_a, ep_b))

        explicitly_unlinked_gates = {
            g_sp["gate_conn"].lower()
            for z_sp in scene_state["zones"]
            for g_sp in z_sp["gates"]
            if g_sp["explicitly_unlinked"]
        }
        retargeted_gates = {src_ep[3].lower(): (src_ep, dst_ep) for src_ep, dst_ep in desired_links}

        kept_dest_conns = []
        for ch, ep_a, ep_b in existing_dest_conns:
            a_in_sec = ep_a[1].lower() == s_conn_sec_low
            b_in_sec = ep_b[1].lower() == s_conn_sec_low
            remove_this = False
            if a_in_sec and (ep_a[3].lower() not in current_sector_gates_low or ep_a[3].lower() in explicitly_unlinked_gates):
                remove_this = True
            if b_in_sec and (ep_b[3].lower() not in current_sector_gates_low or ep_b[3].lower() in explicitly_unlinked_gates):
                remove_this = True
            if remove_this:
                dest_cont.remove(ch)
                g_dirty = True
                continue

            if a_in_sec and ep_a[3].lower() in gate_zone_by_gconn_low and ep_a[3].lower() not in retargeted_gates:
                new_zc = gate_zone_by_gconn_low[ep_a[3].lower()]
                if new_zc != ep_a[2]:
                    ep_a = (c_conn_sec, s_conn_sec, new_zc, ep_a[3])
                    ch.set("path", f"../{ep_a[0]}/{ep_a[1]}/{ep_a[2]}/{ep_a[3]}")
                    g_dirty = True
            if b_in_sec and ep_b[3].lower() in gate_zone_by_gconn_low and ep_b[3].lower() not in retargeted_gates:
                new_zc = gate_zone_by_gconn_low[ep_b[3].lower()]
                if new_zc != ep_b[2]:
                    ep_b = (c_conn_sec, s_conn_sec, new_zc, ep_b[3])
                    mc = ucore._ensure_child_ci(ch, "macro", dedup=True)
                    mc.set("connection", "destination")
                    mc.set("path", f"../../../../../{ep_b[0]}/{ep_b[1]}/{ep_b[2]}/{ep_b[3]}")
                    g_dirty = True

            kept_dest_conns.append((ch, ep_a, ep_b))

        used_link_names_low = {
            (c.get("name") or "").strip().lower()
            for c in g_root.findall(".//connection")
            if ucore._is_xml_elem(c) and (c.get("name") or "").strip()
        }

        for src_ep, dst_ep in desired_links:
            src_low = tuple(x.lower() for x in src_ep)
            dst_low = tuple(x.lower() for x in dst_ep)
            want_pair = frozenset((src_low, dst_low))

            matched_idx = None
            matched_reversed = False
            for idx_k, (ch_k, ka, kb) in enumerate(kept_dest_conns):
                ka_low = tuple(x.lower() for x in ka)
                kb_low = tuple(x.lower() for x in kb)
                if frozenset((ka_low, kb_low)) == want_pair:
                    matched_idx = idx_k
                    matched_reversed = (kb_low[1] == src_low[1] and kb_low[3] == src_low[3])
                    break
                if (ka_low[1], ka_low[3]) == (src_low[1], src_low[3]):
                    matched_idx = idx_k
                    matched_reversed = False
                    break
                if (kb_low[1], kb_low[3]) == (src_low[1], src_low[3]):
                    matched_idx = idx_k
                    matched_reversed = True
                    break

            want_outer = dst_ep if matched_reversed else src_ep
            want_inner = src_ep if matched_reversed else dst_ep
            want_path_outer = f"../{want_outer[0]}/{want_outer[1]}/{want_outer[2]}/{want_outer[3]}"
            want_path_inner = f"../../../../../{want_inner[0]}/{want_inner[1]}/{want_inner[2]}/{want_inner[3]}"

            if matched_idx is not None:
                ch_m, _, _ = kept_dest_conns[matched_idx]
                mc_m = ucore._ensure_child_ci(ch_m, "macro", dedup=True)
                if (
                    ch_m.get("path") != want_path_outer
                    or mc_m.get("path") != want_path_inner
                    or mc_m.get("connection") != "destination"
                ):
                    ch_m.set("ref", "destination")
                    ch_m.set("path", want_path_outer)
                    mc_m.set("connection", "destination")
                    mc_m.set("path", want_path_inner)
                    g_dirty = True
                kept_dest_conns[matched_idx] = (ch_m, want_outer, want_inner)
            else:
                raw_lname = src_ep[3]
                if raw_lname.lower().startswith("connection_"):
                    raw_lname = raw_lname[len("connection_"):]
                if not raw_lname:
                    raw_lname = f"ClusterGate_{_short_cluster_tag(src_ep[0])}_To_{_short_cluster_tag(dst_ep[0])}"
                lname = raw_lname
                sfx = 1
                while lname.lower() in used_link_names_low:
                    sfx += 1
                    lname = f"{raw_lname}_{sfx:02d}"
                used_link_names_low.add(lname.lower())

                new_c = ET.SubElement(dest_cont, "connection", {
                    "name": lname,
                    "ref": "destination",
                    "path": want_path_outer,
                })
                ET.SubElement(new_c, "macro", {
                    "connection": "destination",
                    "path": want_path_inner,
                })
                kept_dest_conns.append((new_c, want_outer, want_inner))
                g_dirty = True

    if g_dirty:
        if g_root.tag.lower() == "diff":
            for ch in list(g_root):
                if ucore._is_xml_elem(ch) and ch.tag.lower() == "add" and len([x for x in ch if ucore._is_xml_elem(x)]) == 0:
                    g_root.remove(ch)
            if len([x for x in g_root if ucore._is_xml_elem(x)]) == 0:
                if g_exists:
                    try:
                        os.remove(galaxy_fp)
                    except OSError:
                        pass
                return
        ucore._write_xml_file(g_root, galaxy_fp)
        written_set.add(os.path.normcase(galaxy_fp))


def _reconcile_region_definitions(mod_dir, export_regions, written_set):
    if not export_regions:
        return
    reg_fp = os.path.join(mod_dir, "libraries", "region_definitions.xml")
    r_exists = os.path.isfile(reg_fp)
    if r_exists:
        r_root = ucore._parse_xml_preserving_comments(reg_fp).getroot()
    else:
        r_root = ET.Element("regions", {
            "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
            "xsi:noNamespaceSchemaLocation": "region_definitions.xsd",
        })

    if r_root.tag.lower() == "diff":
        reg_cont = next(
            (ch for ch in r_root if ucore._is_xml_elem(ch) and ch.tag.lower() == "add" and "regions" in (ch.get("sel") or "").lower()),
            None,
        )
        if reg_cont is None:
            reg_cont = ET.SubElement(r_root, "add", {"sel": "/regions"})
    else:
        reg_cont = r_root

    for r_item in export_regions:
        rname_low = r_item["region_name"].lower()
        new_rel = copy.deepcopy(r_item["region_el"])
        replaced = False
        for idx_ch, ch in enumerate(list(reg_cont)):
            if ucore._is_xml_elem(ch) and ch.tag.lower() == "region" and (ch.get("name") or "").strip().lower() == rname_low:
                reg_cont.remove(ch)
                reg_cont.insert(idx_ch, new_rel)
                replaced = True
                break
        if not replaced:
            reg_cont.append(new_rel)

    ucore._write_xml_file(r_root, reg_fp)
    written_set.add(os.path.normcase(reg_fp))


def _ensure_macro_index_entries(
    mod_dir,
    ext_folder_name,
    eff_prefix,
    entries_to_ensure,
    up_index_entries,
    written_set,
    owned_zones_root=None,
    owned_zones_val="",
    sector_zone_suffix_low="",
    desired_sector_zmacros_low=None,
):
    if not entries_to_ensure and owned_zones_root is None:
        return
    idx_fp = os.path.join(mod_dir, "index", "macros.xml")
    im_exists = os.path.isfile(idx_fp)
    im_root = ucore._parse_xml_preserving_comments(idx_fp).getroot() if im_exists else ET.Element("diff")
    if im_root.tag.lower() == "diff":
        im_cont = next((ch for ch in im_root if ucore._is_xml_elem(ch) and ch.tag.lower() == "add"), None)
        if im_cont is None:
            im_cont = ET.SubElement(im_root, "add", {"sel": "/index"})
    else:
        im_cont = im_root

    im_dirty = False

    for parent_el in im_root.iter():
        if not ucore._is_xml_elem(parent_el):
            continue
        for ch in list(parent_el):
            if not ucore._is_xml_elem(ch) or ch.tag.lower() != "entry":
                continue
            en_l = (ch.get("name") or "").strip().lower()
            if en_l == "zone*" or (en_l.startswith("zone*") and len(en_l) > 5):
                parent_el.remove(ch)
                im_dirty = True
            elif (
                sector_zone_suffix_low
                and desired_sector_zmacros_low is not None
                and en_l.endswith(sector_zone_suffix_low)
                and en_l not in desired_sector_zmacros_low
            ):
                parent_el.remove(ch)
                im_dirty = True

    all_entries = list(entries_to_ensure)
    if owned_zones_root is not None and owned_zones_val:
        for mz in owned_zones_root.findall(".//macro[@class='zone']"):
            zname = (mz.get("name") or "").strip()
            if zname:
                all_entries.append((zname, owned_zones_val, zname, False))

    for entry_name, value_str, test_macro, allow_wc in all_entries:
        en_low = entry_name.lower()
        val_norm = value_str.replace("/", "\\")
        exact_el = next(
            (el for el in im_root.findall(".//entry") if (el.get("name") or "").strip().lower() == en_low),
            None,
        )
        if exact_el is not None:
            if (exact_el.get("value") or "").replace("/", "\\").lower() != val_norm.lower():
                exact_el.set("value", val_norm)
                im_dirty = True
            continue

        if allow_wc and ucore._macro_covered_in_index(im_root, test_macro):
            continue

        ET.SubElement(im_cont, "entry", {"name": entry_name, "value": val_norm})
        im_dirty = True

    if im_dirty:
        ucore._write_xml_file(im_root, idx_fp)
        written_set.add(os.path.normcase(idx_fp))


def export_sector_scene_to_mod(context, mod_dir, root_path="", file_prefix=""):
    scene = getattr(context, "scene", None) or bpy.context.scene
    if scene is None or not hasattr(scene, "x4sc_props"):
        return False, "No active X4 Sector scene found.", [], {}

    mod_dir = x4_mod_paths.normalize_mod_dir(mod_dir)
    if not mod_dir:
        return False, "Please choose a valid Target Mod folder first.", [], {}

    if not root_path:
        root_path = x4_mod_paths.normalize_mod_dir(scene.x4sc_props.x4_game_root) or ucore.resolve_root_path(context=context)

    if root_path and os.path.isdir(root_path):
        if os.path.normcase(os.path.abspath(mod_dir)) == os.path.normcase(os.path.abspath(root_path)):
            return False, "Target Mod must not be the unpacked base game folder.", [], {}

    os.makedirs(mod_dir, exist_ok=True)
    ext_folder_name = os.path.basename(mod_dir)
    map_dir = ucore._find_case_insensitive_subdir(mod_dir, ("maps", "xu_ep2_universe")) or os.path.join(mod_dir, "maps", "xu_ep2_universe")

    raw_pref = (file_prefix or "").strip()
    eff_prefix = re.sub(r"[^A-Za-z0-9_\-]", "_", raw_pref) if raw_pref else detect_sector_mod_file_prefix(mod_dir, ext_folder_name)

    up_baseline = _scan_upstream_universe_for_sector(root_path, mod_dir, scene=scene, context=context)
    scene_state, err_msg = _extract_scene_sector_state(context, scene, up_baseline)
    if scene_state is None:
        return False, err_msg, [], {}

    sector_macro = scene_state["sector_macro"]
    sector_conn = scene_state["sector_conn"]
    sector_id = scene_state["sector_id"]
    cluster_macro = scene_state["cluster_macro"]
    cluster_id = scene_state["cluster_id"]
    zones_spec = scene_state["zones"]
    export_regions = scene_state["regions"]

    sec_cluster_pos_x4 = _resolve_sector_cluster_offset_x4(mod_dir, cluster_macro, sector_macro, up_baseline)
    up_sector = up_baseline["sectors"].get(sector_macro.lower())
    up_cluster = up_baseline["clusters"].get(cluster_macro.lower())

    written_set = set()
    rel_map_win = f"extensions\\{ext_folder_name}\\maps\\xu_ep2_universe"
    mode_label = "diff" if up_sector is not None else "owned"

    if up_sector is None:
        sectors_fp = os.path.join(map_dir, f"{eff_prefix}_sectors.xml")
        zones_fp = os.path.join(map_dir, f"{eff_prefix}_zones.xml")

        s_root = ucore._parse_xml_preserving_comments(sectors_fp).getroot() if os.path.isfile(sectors_fp) else ET.Element("macros")
        if s_root.tag.lower() != "macros":
            s_root = ET.Element("macros")

        s_macro_el = next(
            (m for m in s_root.findall(".//macro[@class='sector']") if (m.get("name") or "").strip().lower() == sector_macro.lower()),
            None,
        )
        if s_macro_el is None:
            s_macro_el = ET.SubElement(s_root, "macro", {"name": sector_macro, "class": "sector"})
        else:
            s_macro_el.set("name", sector_macro)

        ucore._ensure_child_ci(s_macro_el, "component", attrib={"ref": "standardsector"}, insert_index=0, dedup=True)
        s_conns_el = ucore._ensure_child_ci(s_macro_el, "connections", dedup=True)

        for ch in list(s_conns_el):
            if not ucore._is_xml_elem(ch) or ch.tag.lower() != "connection":
                continue
            if (ch.get("ref") or "").strip().lower() == "zones":
                mc = ucore._find_child_ci(ch, "macro")
                zref = (mc.get("ref") or "").strip() if mc is not None else ""
                if not zref.lower().startswith("tzone"):
                    s_conns_el.remove(ch)

        for z_sp in zones_spec:
            zc_el = ET.SubElement(s_conns_el, "connection", {"name": z_sp["zone_conn"], "ref": "zones"})
            _set_offset_on_conn(zc_el, z_sp["pos_x4"], z_sp["quat_x4"], always_write_pos=True)
            ET.SubElement(zc_el, "macro", {"ref": z_sp["zone_macro"], "connection": "sector"})

        ucore._write_xml_file(s_root, sectors_fp)
        written_set.add(os.path.normcase(sectors_fp))

        z_root = ucore._parse_xml_preserving_comments(zones_fp).getroot() if os.path.isfile(zones_fp) else ET.Element("macros")
        if z_root.tag.lower() != "macros":
            z_root = ET.Element("macros")

        desired_zmacros_low = {z_sp["zone_macro"].lower() for z_sp in zones_spec}
        sec_suffix_low = f"_{sector_id}_macro".lower()

        for m_z in list(z_root):
            if not ucore._is_xml_elem(m_z) or m_z.tag.lower() != "macro" or (m_z.get("class") or "").lower() != "zone":
                continue
            zn_low = (m_z.get("name") or "").strip().lower()
            if zn_low.endswith(sec_suffix_low) and zn_low not in desired_zmacros_low and not zn_low.startswith("tzone"):
                z_root.remove(m_z)

        for z_sp in zones_spec:
            zm_low = z_sp["zone_macro"].lower()
            z_el = next(
                (m for m in z_root.findall(".//macro[@class='zone']") if (m.get("name") or "").strip().lower() == zm_low),
                None,
            )
            if z_el is None:
                z_el = ET.SubElement(z_root, "macro", {"name": z_sp["zone_macro"], "class": "zone"})
            else:
                z_el.set("name", z_sp["zone_macro"])
            _sync_zone_macro_element(z_el, z_sp, is_owned_sector=True)

        ucore._write_xml_file(z_root, zones_fp)
        written_set.add(os.path.normcase(zones_fp))

        if up_cluster is None:
            clusters_fp = os.path.join(map_dir, f"{eff_prefix}_clusters.xml")
            c_exists = os.path.isfile(clusters_fp)
            c_root = ucore._parse_xml_preserving_comments(clusters_fp).getroot() if c_exists else ET.Element("macros")
            if c_root.tag.lower() != "macros":
                c_root = ET.Element("macros")
            c_dirty = not c_exists

            c_el = next(
                (m for m in c_root.findall(".//macro[@class='cluster']") if (m.get("name") or "").strip().lower() == cluster_macro.lower()),
                None,
            )
            if c_el is None:
                c_el = ET.SubElement(c_root, "macro", {"name": cluster_macro, "class": "cluster"})
                ET.SubElement(c_el, "component", {"ref": "standardcluster"})
                c_conns = ET.SubElement(c_el, "connections")
                cnt_c = ET.SubElement(c_conns, "connection", {"ref": "content"})
                cnt_m = ET.SubElement(cnt_c, "macro")
                ET.SubElement(cnt_m, "component", {"connection": "space", "ref": cluster_id})
                c_dirty = True
            else:
                c_conns = ucore._ensure_child_ci(c_el, "connections", dedup=True)

            has_sec_conn = any(
                ucore._is_xml_elem(ch)
                and ch.tag.lower() == "connection"
                and (ch.get("ref") or "").strip().lower() == "sectors"
                and ucore._find_child_ci(ch, "macro") is not None
                and (ucore._find_child_ci(ch, "macro").get("ref") or "").strip().lower() == sector_macro.lower()
                for ch in c_conns
            )
            if not has_sec_conn:
                sc_el = ET.SubElement(c_conns, "connection", {"name": sector_conn, "ref": "sectors"})
                if not _pos_match(sec_cluster_pos_x4, (0.0, 0.0, 0.0), tol_m=1e-3):
                    _set_offset_on_conn(sc_el, sec_cluster_pos_x4, (1.0, 0.0, 0.0, 0.0), always_write_pos=True)
                ET.SubElement(sc_el, "macro", {"ref": sector_macro, "connection": "cluster"})
                c_dirty = True

            if export_regions:
                for r_item in export_regions:
                    rc_low = r_item["conn_name"].lower()
                    rc_el = next(
                        (
                            ch for ch in c_conns
                            if ucore._is_xml_elem(ch)
                            and ch.tag.lower() == "connection"
                            and (ch.get("ref") or "").strip().lower() == "regions"
                            and (ch.get("name") or "").strip().lower() == rc_low
                        ),
                        None,
                    )
                    if rc_el is None:
                        rc_el = ET.SubElement(c_conns, "connection", {"name": r_item["conn_name"], "ref": "regions"})
                    _set_offset_on_conn(rc_el, sec_cluster_pos_x4, (1.0, 0.0, 0.0, 0.0), always_write_pos=True)
                    rm_el = ucore._ensure_child_ci(rc_el, "macro", attrib={"name": r_item["macro_name"]}, dedup=True)
                    ucore._ensure_child_ci(rm_el, "component", attrib={"connection": "cluster", "ref": "standardregion"}, insert_index=0, dedup=True)
                    rp_el = ucore._ensure_child_ci(rm_el, "properties", dedup=True)
                    rr_el = ucore._ensure_child_ci(rp_el, "region", dedup=True)
                    rr_el.set("ref", r_item["region_name"])
                    c_dirty = True

            if c_dirty:
                ucore._write_xml_file(c_root, clusters_fp)
                written_set.add(os.path.normcase(clusters_fp))
        else:
            c_diff_fp = ucore._resolve_mod_target_vfs_file(mod_dir, up_cluster["vfs_rel"], "maps/xu_ep2_universe/clusters.xml")
            cd_exists = os.path.isfile(c_diff_fp)
            cd_root = ucore._parse_xml_preserving_comments(c_diff_fp).getroot() if cd_exists else ET.Element("diff")
            if cd_root.tag.lower() != "diff":
                cd_root = ET.Element("diff")
                cd_exists = False
            cd_dirty = False

            sel_c_conns = f"/macros/macro[@name='{cluster_macro}']/connections"
            add_c_op = next(
                (
                    op for op in cd_root
                    if ucore._is_xml_elem(op)
                    and op.tag.lower() == "add"
                    and _MACRO_SEL_RE.search(op.get("sel") or "")
                    and _MACRO_SEL_RE.search(op.get("sel") or "").group(1).lower() == cluster_macro.lower()
                    and "connections" in (op.get("sel") or "").lower()
                ),
                None,
            )
            if add_c_op is None:
                add_c_op = ET.SubElement(cd_root, "add", {"sel": sel_c_conns})
                cd_dirty = True

            has_sec_in_diff = any(
                ucore._is_xml_elem(ch)
                and ch.tag.lower() == "connection"
                and (ch.get("ref") or "").strip().lower() == "sectors"
                and ucore._find_child_ci(ch, "macro") is not None
                and (ucore._find_child_ci(ch, "macro").get("ref") or "").strip().lower() == sector_macro.lower()
                for ch in add_c_op
            )
            if not has_sec_in_diff:
                sc_el = ET.SubElement(add_c_op, "connection", {"name": sector_conn, "ref": "sectors"})
                if not _pos_match(sec_cluster_pos_x4, (0.0, 0.0, 0.0), tol_m=1e-3):
                    _set_offset_on_conn(sc_el, sec_cluster_pos_x4, (1.0, 0.0, 0.0, 0.0), always_write_pos=True)
                ET.SubElement(sc_el, "macro", {"ref": sector_macro, "connection": "cluster"})
                cd_dirty = True

            for r_item in export_regions:
                rc_low = r_item["conn_name"].lower()
                rc_el = next(
                    (ch for ch in add_c_op if ucore._is_xml_elem(ch) and ch.tag.lower() == "connection" and (ch.get("name") or "").strip().lower() == rc_low),
                    None,
                )
                if rc_el is None:
                    rc_el = ET.SubElement(add_c_op, "connection", {"name": r_item["conn_name"], "ref": "regions"})
                _set_offset_on_conn(rc_el, sec_cluster_pos_x4, (1.0, 0.0, 0.0, 0.0), always_write_pos=True)
                rm_el = ucore._ensure_child_ci(rc_el, "macro", attrib={"name": r_item["macro_name"]}, dedup=True)
                ucore._ensure_child_ci(rm_el, "component", attrib={"connection": "cluster", "ref": "standardregion"}, insert_index=0, dedup=True)
                rp_el = ucore._ensure_child_ci(rm_el, "properties", dedup=True)
                rr_el = ucore._ensure_child_ci(rp_el, "region", dedup=True)
                rr_el.set("ref", r_item["region_name"])
                cd_dirty = True

            if cd_dirty:
                ucore._write_xml_file(cd_root, c_diff_fp)
                written_set.add(os.path.normcase(c_diff_fp))

        idx_entries = []
        if up_cluster is None:
            idx_entries.append((cluster_macro, f"{rel_map_win}\\{eff_prefix}_clusters", cluster_macro, True))
        sec_wc_pat = f"{cluster_id}_Sector*"
        shadowed_by_upstream_wc = any(
            ("*" in pat or "?" in pat)
            and len(pat.rstrip("*?")) >= len(sec_wc_pat.rstrip("*?"))
            and fnmatch.fnmatch(sector_macro.lower(), pat)
            for pat, _v in up_baseline["upstream_index_entries"]
        )
        if shadowed_by_upstream_wc or up_cluster is not None:
            idx_entries.append((sector_macro, f"{rel_map_win}\\{eff_prefix}_sectors", sector_macro, False))
        else:
            idx_entries.append((sec_wc_pat, f"{rel_map_win}\\{eff_prefix}_sectors", sector_macro, True))
        _ensure_macro_index_entries(
            mod_dir,
            ext_folder_name,
            eff_prefix,
            idx_entries,
            up_baseline["upstream_index_entries"],
            written_set,
            owned_zones_root=z_root,
            owned_zones_val=f"{rel_map_win}\\{eff_prefix}_zones",
            sector_zone_suffix_low=sec_suffix_low,
            desired_sector_zmacros_low=desired_zmacros_low,
        )

    else:
        up_sec_zones = up_sector["zones"]
        sector_vfs_rel = up_sector["vfs_rel"]

        default_zones_vfs_rel = "maps/xu_ep2_universe/zones.xml"
        for uz_low in up_sec_zones:
            if uz_low in up_baseline["zones"]:
                default_zones_vfs_rel = up_baseline["zones"][uz_low]["vfs_rel"]
                break
        else:
            if sector_vfs_rel.lower().endswith("_sectors.xml"):
                default_zones_vfs_rel = sector_vfs_rel[:-len("_sectors.xml")] + "_zones.xml"

        sec_diff_fp = ucore._resolve_mod_target_vfs_file(mod_dir, sector_vfs_rel, "maps/xu_ep2_universe/sectors.xml")
        sd_exists = os.path.isfile(sec_diff_fp)
        sd_root = ucore._parse_xml_preserving_comments(sec_diff_fp).getroot() if sd_exists else ET.Element("diff")
        if sd_root.tag.lower() != "diff":
            sd_root = ET.Element("diff")
            sd_exists = False
        sd_dirty = False

        added_custom_zones = []
        moved_upstream_zones = []
        unchanged_upstream_zones = []

        for z_sp in zones_spec:
            up_zd = up_sec_zones.get(z_sp["zone_macro"].lower())
            if up_zd is None:
                added_custom_zones.append(z_sp)
            else:
                pos_same = _pos_match(z_sp["pos_x4"], up_zd["pos_x4"], tol_m=1.0)
                quat_same = _quats_match(z_sp["quat_x4"], up_zd["quat_x4"])
                if pos_same and quat_same:
                    unchanged_upstream_zones.append((z_sp, up_zd))
                else:
                    moved_upstream_zones.append((z_sp, up_zd))

        def _is_sec_zone_offset_op(op_el, target_zconn):
            if not ucore._is_xml_elem(op_el) or op_el.tag.lower() not in ("replace", "add"):
                return False
            sel = (op_el.get("sel") or "").strip().rstrip("/")
            mm = _MACRO_SEL_RE.search(sel)
            if mm and mm.group(1).strip().lower() != sector_macro.lower():
                return False
            cm = _CONN_SEL_RE.search(sel)
            if not cm or cm.group(1).strip().lower() != target_zconn.lower():
                return False
            return sel.lower().endswith("/offset") or sel.lower().endswith("/offset/position") or ucore._find_child_ci(op_el, "offset") is not None

        for _z_sp, up_zd in unchanged_upstream_zones:
            for op in list(sd_root):
                if _is_sec_zone_offset_op(op, up_zd["zone_conn"]):
                    sd_root.remove(op)
                    sd_dirty = True

        for z_sp, up_zd in moved_upstream_zones:
            zconn_exact = up_zd["zone_conn"]
            off_node = _build_offset_element(z_sp["pos_x4"], z_sp["quat_x4"], always_write_pos=True)
            if up_zd["has_offset"]:
                sel_off = f"/macros/macro[@name='{sector_macro}']/connections/connection[@name='{zconn_exact}']/offset"
                ucore._upsert_diff_op(
                    sd_root,
                    "replace",
                    sel_off,
                    child_elem=off_node,
                    match_fn=lambda op, zc=zconn_exact: _is_sec_zone_offset_op(op, zc),
                )
            else:
                sel_zc = f"/macros/macro[@name='{sector_macro}']/connections/connection[@name='{zconn_exact}']"
                ucore._upsert_diff_op(
                    sd_root,
                    "add",
                    sel_zc,
                    child_elem=off_node,
                    extra_attrs={"pos": "prepend"},
                    match_fn=lambda op, zc=zconn_exact: _is_sec_zone_offset_op(op, zc),
                )
            sd_dirty = True

        sec_add_ops = [
            op for op in list(sd_root)
            if ucore._is_xml_elem(op)
            and op.tag.lower() == "add"
            and _MACRO_SEL_RE.search(op.get("sel") or "")
            and _MACRO_SEL_RE.search(op.get("sel") or "").group(1).strip().lower() == sector_macro.lower()
            and (op.get("sel") or "").strip().rstrip("/").lower().endswith("/connections")
        ]

        if added_custom_zones:
            if sec_add_ops:
                sec_add_el = sec_add_ops[0]
                for dup_op in sec_add_ops[1:]:
                    for sub_ch in list(dup_op):
                        sec_add_el.append(sub_ch)
                    sd_root.remove(dup_op)
                    sd_dirty = True
            else:
                sec_add_el = ET.SubElement(sd_root, "add", {
                    "sel": f"/macros/macro[@name='{sector_macro}']/connections"
                })
                sd_dirty = True

            want_custom_zmacros_low = {z_sp["zone_macro"].lower() for z_sp in added_custom_zones}
            for ch in list(sec_add_el):
                if ucore._is_xml_elem(ch) and ch.tag.lower() == "connection" and (ch.get("ref") or "").strip().lower() == "zones":
                    mc = ucore._find_child_ci(ch, "macro")
                    zm_ref = (mc.get("ref") or "").strip().lower() if mc is not None else ""
                    if zm_ref not in want_custom_zmacros_low:
                        sec_add_el.remove(ch)
                        sd_dirty = True

            for z_sp in added_custom_zones:
                zm_low = z_sp["zone_macro"].lower()
                zc_el = next(
                    (
                        ch for ch in sec_add_el
                        if ucore._is_xml_elem(ch)
                        and ch.tag.lower() == "connection"
                        and ucore._find_child_ci(ch, "macro") is not None
                        and (ucore._find_child_ci(ch, "macro").get("ref") or "").strip().lower() == zm_low
                    ),
                    None,
                )
                if zc_el is None:
                    zc_el = ET.SubElement(sec_add_el, "connection", {"name": z_sp["zone_conn"], "ref": "zones"})
                else:
                    zc_el.set("name", z_sp["zone_conn"])
                    zc_el.set("ref", "zones")
                _set_offset_on_conn(zc_el, z_sp["pos_x4"], z_sp["quat_x4"], always_write_pos=True)
                mc_z = ucore._ensure_child_ci(zc_el, "macro", dedup=True)
                mc_z.set("ref", z_sp["zone_macro"])
                mc_z.set("connection", "sector")
                sd_dirty = True
        elif sec_add_ops:
            for op in sec_add_ops:
                for ch in list(op):
                    if ucore._is_xml_elem(ch) and ch.tag.lower() == "connection" and (ch.get("ref") or "").strip().lower() == "zones":
                        op.remove(ch)
                        sd_dirty = True
                if len([x for x in op if ucore._is_xml_elem(x)]) == 0:
                    sd_root.remove(op)
                    sd_dirty = True

        if sd_dirty:
            if len([x for x in sd_root if ucore._is_xml_elem(x)]) == 0:
                if sd_exists:
                    try:
                        os.remove(sec_diff_fp)
                    except OSError:
                        pass
            else:
                ucore._write_xml_file(sd_root, sec_diff_fp)
                written_set.add(os.path.normcase(sec_diff_fp))

        zones_diff_fp = ucore._resolve_mod_target_vfs_file(mod_dir, default_zones_vfs_rel, "maps/xu_ep2_universe/zones.xml")
        zd_exists = os.path.isfile(zones_diff_fp)
        zd_root = ucore._parse_xml_preserving_comments(zones_diff_fp).getroot() if zd_exists else ET.Element("diff")
        if zd_root.tag.lower() != "diff":
            zd_root = ET.Element("diff")
            zd_exists = False
        zd_dirty = False

        macros_add_ops = [
            op for op in list(zd_root)
            if ucore._is_xml_elem(op)
            and op.tag.lower() == "add"
            and (op.get("sel") or "").strip().rstrip("/").lower() in ("/macros", "//macros")
        ]
        want_custom_zmacros_low = {z_sp["zone_macro"].lower() for z_sp in added_custom_zones}
        sec_suffix_low = f"_{sector_id}_macro".lower()

        if added_custom_zones:
            if macros_add_ops:
                macros_add_el = macros_add_ops[0]
            else:
                macros_add_el = ET.SubElement(zd_root, "add", {"sel": "/macros"})
                zd_dirty = True

            for m_op in macros_add_ops:
                for ch in list(m_op):
                    if ucore._is_xml_elem(ch) and ch.tag.lower() == "macro" and (ch.get("class") or "").lower() == "zone":
                        zn_l = (ch.get("name") or "").strip().lower()
                        if zn_l.endswith(sec_suffix_low) and zn_l not in want_custom_zmacros_low:
                            m_op.remove(ch)
                            zd_dirty = True

            for z_sp in added_custom_zones:
                zm_low = z_sp["zone_macro"].lower()
                z_el = next(
                    (
                        m for m_op in macros_add_ops for m in m_op
                        if ucore._is_xml_elem(m) and m.tag.lower() == "macro" and (m.get("name") or "").strip().lower() == zm_low
                    ),
                    None,
                )
                if z_el is None:
                    z_el = ET.SubElement(macros_add_el, "macro", {"name": z_sp["zone_macro"], "class": "zone"})
                else:
                    z_el.set("name", z_sp["zone_macro"])
                _sync_zone_macro_element(z_el, z_sp, is_owned_sector=True)
                zd_dirty = True

            norm_zvfs = default_zones_vfs_rel.replace("\\", "/").lstrip("/")
            val_no_ext = os.path.splitext(norm_zvfs)[0].replace("/", "\\")
            up_custom_idx_entries = [
                (z_sp["zone_macro"], val_no_ext, z_sp["zone_macro"], False)
                for z_sp in added_custom_zones
            ]
            _ensure_macro_index_entries(
                mod_dir,
                ext_folder_name,
                eff_prefix,
                up_custom_idx_entries,
                up_baseline["upstream_index_entries"],
                written_set,
                sector_zone_suffix_low=sec_suffix_low,
                desired_sector_zmacros_low=want_custom_zmacros_low | set(up_sec_zones.keys()),
            )
        else:
            if macros_add_ops:
                for m_op in macros_add_ops:
                    for ch in list(m_op):
                        if ucore._is_xml_elem(ch) and ch.tag.lower() == "macro" and (ch.get("class") or "").lower() == "zone":
                            zn_l = (ch.get("name") or "").strip().lower()
                            if zn_l.endswith(sec_suffix_low):
                                m_op.remove(ch)
                                zd_dirty = True
                    if len([x for x in m_op if ucore._is_xml_elem(x)]) == 0:
                        zd_root.remove(m_op)
                        zd_dirty = True
            if os.path.isfile(os.path.join(mod_dir, "index", "macros.xml")):
                _ensure_macro_index_entries(
                    mod_dir,
                    ext_folder_name,
                    eff_prefix,
                    [],
                    up_baseline["upstream_index_entries"],
                    written_set,
                    owned_zones_root=ET.Element("macros"),
                    sector_zone_suffix_low=sec_suffix_low,
                    desired_sector_zmacros_low=set(up_sec_zones.keys()),
                )

        for z_sp in zones_spec:
            zm_low = z_sp["zone_macro"].lower()
            if zm_low not in up_sec_zones:
                continue
            up_zinfo = up_baseline["zones"].get(zm_low, {
                "macro_exact": z_sp["zone_macro"],
                "vfs_rel": default_zones_vfs_rel,
                "has_connections_el": True,
                "gates": {},
            })
            z_exact = up_zinfo["macro_exact"]
            up_gates = up_zinfo["gates"]

            added_gates_in_uz = []
            moved_up_gates = []
            unchanged_up_gates = []

            for g_sp in z_sp["gates"]:
                up_g = up_gates.get(g_sp["gate_conn"].lower()) or (
                    up_gates.get(g_sp["orig_gate_conn"].lower()) if g_sp["orig_gate_conn"] else None
                )
                if up_g is None:
                    added_gates_in_uz.append(g_sp)
                else:
                    p_same = _pos_match(g_sp["pos_x4"], up_g["pos_x4"], tol_m=1.0)
                    q_same = _quats_match(g_sp["quat_x4"], up_g["quat_x4"])
                    m_same = g_sp["gate_macro"].lower() == up_g["gate_macro"].lower()
                    if p_same and q_same and m_same:
                        unchanged_up_gates.append((g_sp, up_g))
                    else:
                        moved_up_gates.append((g_sp, up_g))

            def _is_gate_offset_op(op_el, z_mac, g_conn_name):
                if not ucore._is_xml_elem(op_el) or op_el.tag.lower() not in ("replace", "add"):
                    return False
                sel = (op_el.get("sel") or "").strip().rstrip("/")
                mm = _MACRO_SEL_RE.search(sel)
                cm = _CONN_SEL_RE.search(sel)
                if not mm or not cm:
                    return False
                if mm.group(1).strip().lower() != z_mac.lower() or cm.group(1).strip().lower() != g_conn_name.lower():
                    return False
                return sel.lower().endswith("/offset") or ucore._find_child_ci(op_el, "offset") is not None

            for _g_sp, up_g in unchanged_up_gates:
                for op in list(zd_root):
                    if _is_gate_offset_op(op, z_exact, up_g["gate_conn"]):
                        zd_root.remove(op)
                        zd_dirty = True

            for g_sp, up_g in moved_up_gates:
                gc_exact = up_g["gate_conn"]
                off_node = _build_offset_element(g_sp["pos_x4"], g_sp["quat_x4"], always_write_pos=True)
                if up_g["has_offset"]:
                    sel_go = f"/macros/macro[@name='{z_exact}']/connections/connection[@name='{gc_exact}']/offset"
                    ucore._upsert_diff_op(
                        zd_root, "replace", sel_go, child_elem=off_node,
                        match_fn=lambda op, zm=z_exact, gc=gc_exact: _is_gate_offset_op(op, zm, gc),
                    )
                else:
                    sel_gc = f"/macros/macro[@name='{z_exact}']/connections/connection[@name='{gc_exact}']"
                    ucore._upsert_diff_op(
                        zd_root, "add", sel_gc, child_elem=off_node, extra_attrs={"pos": "prepend"},
                        match_fn=lambda op, zm=z_exact, gc=gc_exact: _is_gate_offset_op(op, zm, gc),
                    )
                if g_sp["gate_macro"].lower() != up_g["gate_macro"].lower():
                    sel_gm = f"/macros/macro[@name='{z_exact}']/connections/connection[@name='{gc_exact}']/macro/@ref"
                    ucore._upsert_diff_op(zd_root, "replace", sel_gm, text_value=g_sp["gate_macro"])
                zd_dirty = True

            uz_add_ops = [
                op for op in list(zd_root)
                if ucore._is_xml_elem(op)
                and op.tag.lower() == "add"
                and _MACRO_SEL_RE.search(op.get("sel") or "")
                and _MACRO_SEL_RE.search(op.get("sel") or "").group(1).strip().lower() == z_exact.lower()
                and not _CONN_SEL_RE.search(op.get("sel") or "")
            ]

            if added_gates_in_uz or z_sp["objects"]:
                if uz_add_ops:
                    uz_add = uz_add_ops[0]
                    uz_target_parent = ucore._find_child_ci(uz_add, "connections") if not up_zinfo["has_connections_el"] else uz_add
                    if uz_target_parent is None:
                        uz_target_parent = ET.SubElement(uz_add, "connections") if not up_zinfo["has_connections_el"] else uz_add
                else:
                    if up_zinfo["has_connections_el"]:
                        uz_add = ET.SubElement(zd_root, "add", {"sel": f"/macros/macro[@name='{z_exact}']/connections"})
                        uz_target_parent = uz_add
                    else:
                        uz_add = ET.SubElement(zd_root, "add", {"sel": f"/macros/macro[@name='{z_exact}']"})
                        uz_target_parent = ET.SubElement(uz_add, "connections")
                for ch_old in list(uz_target_parent):
                    uz_target_parent.remove(ch_old)
                for g_sp in added_gates_in_uz:
                    gc_el = ET.SubElement(uz_target_parent, "connection", {"name": g_sp["gate_conn"], "ref": "gates"})
                    _set_offset_on_conn(gc_el, g_sp["pos_x4"], g_sp["quat_x4"], always_write_pos=True)
                    ET.SubElement(gc_el, "macro", {"ref": g_sp["gate_macro"], "connection": "space"})
                for o_sp in z_sp["objects"]:
                    oc_el = ET.SubElement(uz_target_parent, "connection", {"name": o_sp["conn_name"], "ref": o_sp["ref_type"]})
                    _set_offset_on_conn(oc_el, o_sp["pos_x4"], o_sp["quat_x4"], always_write_pos=True)
                    ET.SubElement(oc_el, "macro", {"ref": o_sp["macro_ref"], "connection": "space"})
                zd_dirty = True
            elif uz_add_ops:
                for op in uz_add_ops:
                    zd_root.remove(op)
                zd_dirty = True

        if zd_dirty:
            if len([x for x in zd_root if ucore._is_xml_elem(x)]) == 0:
                if zd_exists:
                    try:
                        os.remove(zones_diff_fp)
                    except OSError:
                        pass
            else:
                ucore._write_xml_file(zd_root, zones_diff_fp)
                written_set.add(os.path.normcase(zones_diff_fp))

        if export_regions and up_cluster is not None:
            c_diff_fp = ucore._resolve_mod_target_vfs_file(mod_dir, up_cluster["vfs_rel"], "maps/xu_ep2_universe/clusters.xml")
            cd_exists = os.path.isfile(c_diff_fp)
            cd_root = ucore._parse_xml_preserving_comments(c_diff_fp).getroot() if cd_exists else ET.Element("diff")
            if cd_root.tag.lower() != "diff":
                cd_root = ET.Element("diff")
            sel_c_conns = f"/macros/macro[@name='{cluster_macro}']/connections"
            add_c_op = next(
                (
                    op for op in cd_root
                    if ucore._is_xml_elem(op)
                    and op.tag.lower() == "add"
                    and _MACRO_SEL_RE.search(op.get("sel") or "")
                    and _MACRO_SEL_RE.search(op.get("sel") or "").group(1).lower() == cluster_macro.lower()
                    and "connections" in (op.get("sel") or "").lower()
                ),
                None,
            )
            if add_c_op is None:
                add_c_op = ET.SubElement(cd_root, "add", {"sel": sel_c_conns})

            for r_item in export_regions:
                rc_low = r_item["conn_name"].lower()
                if rc_low in up_cluster["regions"]:
                    continue
                rc_el = next(
                    (ch for ch in add_c_op if ucore._is_xml_elem(ch) and ch.tag.lower() == "connection" and (ch.get("name") or "").strip().lower() == rc_low),
                    None,
                )
                if rc_el is None:
                    rc_el = ET.SubElement(add_c_op, "connection", {"name": r_item["conn_name"], "ref": "regions"})
                _set_offset_on_conn(rc_el, sec_cluster_pos_x4, (1.0, 0.0, 0.0, 0.0), always_write_pos=True)
                rm_el = ucore._ensure_child_ci(rc_el, "macro", attrib={"name": r_item["macro_name"]}, dedup=True)
                ucore._ensure_child_ci(rm_el, "component", attrib={"connection": "cluster", "ref": "standardregion"}, insert_index=0, dedup=True)
                rp_el = ucore._ensure_child_ci(rm_el, "properties", dedup=True)
                rr_el = ucore._ensure_child_ci(rp_el, "region", dedup=True)
                rr_el.set("ref", r_item["region_name"])

            if len([x for x in add_c_op if ucore._is_xml_elem(x)]) == 0 and add_c_op in list(cd_root):
                cd_root.remove(add_c_op)
            if len([x for x in cd_root if ucore._is_xml_elem(x)]) > 0:
                ucore._write_xml_file(cd_root, c_diff_fp)
                written_set.add(os.path.normcase(c_diff_fp))

    _reconcile_galaxy_gate_links(mod_dir, map_dir, scene_state, up_baseline, written_set)
    _reconcile_region_definitions(mod_dir, export_regions, written_set)

    universe_index.clear_cache()
    ucore.invalidate_universe_cache(clear_data=False)

    total_gates = sum(len(z["gates"]) for z in zones_spec)
    stats = {
        "mode": mode_label,
        "sector_id": sector_id,
        "zones": len(zones_spec),
        "gates": total_gates,
        "regions": len(export_regions),
        "files_written": len(written_set),
    }
    msg = (
        f"Sector '{sector_id}' exported ({'Diff' if mode_label == 'diff' else f'{eff_prefix}_*'}): "
        f"{len(zones_spec)} Zone(s), {total_gates} Gate(s), {len(export_regions)} Region(s) -> "
        f"{len(written_set)} XML file(s) synced in '{ext_folder_name}'."
    )
    return True, msg, sorted(written_set), stats


class X4SC_OT_ExportSectorToMod(bpy.types.Operator):
    bl_idname = "x4sc.export_sector_to_mod"
    bl_label = "Export Sector"
    bl_description = (
        "Re-checks all XML files on disk and exports/reconciles this Sector "
        "(Sectors, Zones, Gate Connections, and Regions — directly or as <diff> patches) into the Target Mod"
    )
    bl_options = {'REGISTER'}

    @classmethod
    def poll(cls, context):
        scene = getattr(context, "scene", None)
        props = getattr(scene, "x4sc_props", None) if scene else None
        if props is None:
            return False
        mod_dir = props.resolve_target_mod_dir() if hasattr(props, "resolve_target_mod_dir") else (props.x4_target_mod_root or "").strip()
        return bool(mod_dir) and not bool(props.target_mod_error)

    def execute(self, context):
        props = context.scene.x4sc_props
        mod_dir = props.resolve_target_mod_dir() if hasattr(props, "resolve_target_mod_dir") else (props.x4_target_mod_root or "").strip()
        if not mod_dir:
            self.report({'ERROR'}, "Please choose a valid Target Mod folder first.")
            return {'CANCELLED'}

        ok, msg, _wfiles, _stats = export_sector_scene_to_mod(
            context=context,
            mod_dir=mod_dir,
            root_path=bpy.path.abspath(props.x4_game_root).strip() if props.x4_game_root else "",
            file_prefix=getattr(props, "file_prefix", ""),
        )
        if not ok:
            self.report({'ERROR'}, msg)
            return {'CANCELLED'}
        self.report({'INFO'}, msg)
        return {'FINISHED'}


classes = (
    X4SC_OT_ExportSectorToMod,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

