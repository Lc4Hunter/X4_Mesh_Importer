import glob
import os
import re
import xml.etree.ElementTree as ET
import bpy
from .. import x4_mod_paths

_INDEX_CACHE = {}
_REGION_DEF_CACHE = {}
_MEDIUM_COLOR_CACHE = {}
_COMPONENT_INDEX_CACHE = {}
_ENUM_REF_CACHE = {}

_PAGE_RE = re.compile(r'<page\s+id="(20003|20004)"[^>]*>(.*?)</page>', re.S)
_T_RE = re.compile(r'<t\s+id="(\d+)"[^>]*>(.*?)</t>', re.S)
_REF_ID_RE = re.compile(r'\{(\d+),(\d+)\}')
_MACRO_SEL_RE = re.compile(r"macro\[@name='([^']+)'\]")


def clear_cache():
    _INDEX_CACHE.clear()
    _REGION_DEF_CACHE.clear()
    _MEDIUM_COLOR_CACHE.clear()
    _COMPONENT_INDEX_CACHE.clear()
    _ENUM_REF_CACHE.clear()


def _natural_sort_key(text):
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", text or "")]


def _strip_macro_suffix(name):
    if name.endswith("_macro"):
        return name[:-6]
    return name


def _collect_universe_xml_files(game_root, mod_roots):
    xml_entries = []
    mapdefault_files = []
    t_files = []
    seen_xml = set()

    def _add_xml(path, source_label):
        norm = os.path.normpath(path)
        key = os.path.normcase(norm)
        if os.path.isfile(norm) and key not in seen_xml:
            seen_xml.add(key)
            xml_entries.append((norm, source_label))

    def _add_unique(lst, path):
        norm = os.path.normpath(path)
        if os.path.isfile(norm) and norm not in lst:
            lst.append(norm)

    if game_root and os.path.isdir(game_root):
        for fp in sorted(glob.glob(os.path.join(game_root, "maps", "xu_ep2_universe", "*.xml"))):
            _add_xml(fp, "Base/DLC")
        for fp in sorted(glob.glob(os.path.join(game_root, "extensions", "ego_dlc_*", "maps", "xu_ep2_universe", "*.xml"))):
            _add_xml(fp, "Base/DLC")

        _add_unique(mapdefault_files, os.path.join(game_root, "libraries", "mapdefaults.xml"))
        for fp in sorted(glob.glob(os.path.join(game_root, "extensions", "ego_dlc_*", "libraries", "mapdefaults.xml"))):
            _add_unique(mapdefault_files, fp)

        for lang in ("0001-l049.xml", "0001-l044.xml"):
            p = os.path.join(game_root, "t", lang)
            if os.path.isfile(p):
                _add_unique(t_files, p)
                break
        for dlc_dir in sorted(glob.glob(os.path.join(game_root, "extensions", "ego_dlc_*"))):
            for lang in ("0001-l049.xml", "0001-l044.xml"):
                p = os.path.join(dlc_dir, "t", lang)
                if os.path.isfile(p):
                    _add_unique(t_files, p)
                    break

    for mod_root in mod_roots:
        if not mod_root or not os.path.isdir(mod_root):
            continue
        mod_universe = sorted(glob.glob(os.path.join(mod_root, "maps", "xu_ep2_universe", "*.xml")))
        mod_ext_universe = sorted(glob.glob(os.path.join(mod_root, "extensions", "*", "maps", "xu_ep2_universe", "*.xml")))
        mod_sub_universe = sorted(glob.glob(os.path.join(mod_root, "*", "maps", "xu_ep2_universe", "*.xml")))
        for fp in mod_universe + mod_ext_universe + mod_sub_universe:
            if os.sep + "backup" + os.sep not in fp.lower():
                _add_xml(fp, "Mod")

        if not (mod_universe or mod_ext_universe or mod_sub_universe):
            for fp in sorted(glob.glob(os.path.join(mod_root, "maps", "*", "*.xml"))):
                if os.sep + "backup" + os.sep not in fp.lower():
                    _add_xml(fp, "Mod")

        _add_unique(mapdefault_files, os.path.join(mod_root, "libraries", "mapdefaults.xml"))
        for fp in sorted(glob.glob(os.path.join(mod_root, "extensions", "*", "libraries", "mapdefaults.xml"))):
            _add_unique(mapdefault_files, fp)
        for fp in sorted(glob.glob(os.path.join(mod_root, "*", "libraries", "mapdefaults.xml"))):
            _add_unique(mapdefault_files, fp)

        for base_dir in [mod_root] + sorted(glob.glob(os.path.join(mod_root, "*"))):
            if not os.path.isdir(base_dir):
                continue
            for lang in ("0001-l049.xml", "0001-l044.xml", "0001.xml"):
                p = os.path.join(base_dir, "t", lang)
                if os.path.isfile(p):
                    _add_unique(t_files, p)
                    break

    return xml_entries, mapdefault_files, t_files


def _collect_region_definition_files(game_root, mod_roots):
    files = []
    seen = set()

    def _add(path):
        norm = os.path.normpath(path)
        key = os.path.normcase(norm)
        if os.path.isfile(norm) and key not in seen:
            seen.add(key)
            files.append(norm)

    if game_root and os.path.isdir(game_root):
        for fp in sorted(glob.glob(os.path.join(game_root, "libraries", "region_definitions*.xml"))):
            _add(fp)
        for fp in sorted(glob.glob(os.path.join(game_root, "extensions", "ego_dlc_*", "libraries", "region_definitions*.xml"))):
            _add(fp)

    for mod_root in mod_roots:
        if not mod_root or not os.path.isdir(mod_root):
            continue
        for fp in sorted(glob.glob(os.path.join(mod_root, "libraries", "region_definitions*.xml"))):
            _add(fp)
        for fp in sorted(glob.glob(os.path.join(mod_root, "extensions", "*", "libraries", "region_definitions*.xml"))):
            _add(fp)
        for fp in sorted(glob.glob(os.path.join(mod_root, "*", "libraries", "region_definitions*.xml"))):
            _add(fp)

    return files


def _load_region_definitions(game_root, mod_roots):
    key = (game_root, tuple(mod_roots))
    cached = _REGION_DEF_CACHE.get(key)
    if cached is not None:
        return cached

    defs = {}
    aliases = {}
    _REG_SEL_RE = re.compile(r"region\[@name=['\"]([^'\"]+)['\"]\]")

    for fp in _collect_region_definition_files(game_root, mod_roots):
        try:
            root = ET.parse(fp).getroot()
        except Exception:
            continue

        if root.tag == "diff":
            for add_el in root.findall(".//add"):
                for reg_el in add_el.findall("./region"):
                    rname = reg_el.get("name", "").strip()
                    if rname:
                        defs[rname] = reg_el
                for al_el in add_el.findall("./alias"):
                    aname = al_el.get("name", "").strip()
                    aref = al_el.get("ref", "").strip()
                    if aname and aref:
                        aliases[aname] = aref
            for rep_el in root.findall(".//replace"):
                sel = rep_el.get("sel", "")
                for reg_el in rep_el.findall("./region"):
                    rname = reg_el.get("name", "").strip()
                    if rname:
                        defs[rname] = reg_el
                rm = _REG_SEL_RE.search(sel)
                if rm and rep_el.find("./region") is None:
                    pass
        else:
            for reg_el in root.findall(".//region"):
                rname = reg_el.get("name", "").strip()
                if rname:
                    defs[rname] = reg_el
            for al_el in root.findall(".//alias"):
                aname = al_el.get("name", "").strip()
                aref = al_el.get("ref", "").strip()
                if aname and aref:
                    aliases[aname] = aref

    res = (defs, aliases)
    _REGION_DEF_CACHE[key] = res
    return res


def _resolve_region_def(region_ref, defs, aliases):
    cur = (region_ref or "").strip()
    seen = set()
    while cur in aliases and cur not in seen:
        seen.add(cur)
        cur = aliases[cur]
    return cur, defs.get(cur)


def _strip_outer_parens(text):
    val = (text or "").strip()
    while len(val) >= 2 and val.startswith("(") and val.endswith(")"):
        val = val[1:-1].strip()
    return val


def _load_display_names(mapdefault_files, t_files):
    tmap = {}
    for tf in t_files:
        try:
            txt = open(tf, "r", encoding="utf-8", errors="ignore").read()
        except Exception:
            continue
        for pm in _PAGE_RE.finditer(txt):
            pid = pm.group(1)
            for tm in _T_RE.finditer(pm.group(2)):
                val = _strip_outer_parens(re.sub(r"\{[^}]+\}", "", tm.group(2)))
                if val:
                    tmap[(pid, tm.group(1))] = val

    names = {}
    for mf in mapdefault_files:
        try:
            root = ET.parse(mf).getroot()
        except Exception:
            continue
        for ds in root.findall(".//dataset"):
            mac = ds.get("macro", "")
            ident = ds.find(".//identification")
            if not mac or ident is None:
                continue
            raw = (ident.get("name") or "").strip()
            if not raw:
                continue
            m = _REF_ID_RE.search(raw)
            if m and (m.group(1), m.group(2)) in tmap:
                names[mac.lower()] = tmap[(m.group(1), m.group(2))]
            elif not raw.startswith("{"):
                clean = _strip_outer_parens(raw)
                if clean:
                    names[mac.lower()] = clean
    return names


def _parse_sh_endpoint_path(path_str):
    parts = [p for p in (path_str or "").split("/") if p and p not in (".", "..")]
    if len(parts) < 2:
        return "", ""
    return parts[-2], parts[-1]


def _ingest_cluster_connections(clusters_map, cluster_macro, conn_elements, sh_links=None, source_label="Base/DLC"):
    entry = clusters_map.setdefault(cluster_macro, {"sectors": []})
    existing = {(c, s) for c, s in entry["sectors"]}
    for c in conn_elements:
        cref = c.get("ref")
        if cref == "sectors":
            mc = c.find("macro")
            if mc is not None and mc.get("ref"):
                pair = (c.get("name", f"{_strip_macro_suffix(mc.get('ref'))}_connection"), mc.get("ref"))
                if pair not in existing:
                    entry["sectors"].append(pair)
                    existing.add(pair)
        elif cref == "sechighways" and sh_links is not None:
            mc = c.find("macro")
            if mc is None or not mc.get("ref"):
                continue
            sh_macro = mc.get("ref")
            sh_conn = c.get("name", "")
            conns_el = mc.find("connections")
            if conns_el is None:
                continue
            ep_in = None
            ep_out = None
            for sub in conns_el.findall("connection"):
                sref = sub.get("ref")
                smc = sub.find("macro")
                if smc is None or not smc.get("ref"):
                    continue
                sc, zc = _parse_sh_endpoint_path(smc.get("path", ""))
                item = (smc.get("ref"), sc, zc)
                if sref == "entrypoint":
                    ep_in = item
                elif sref == "exitpoint":
                    ep_out = item
            if ep_in and ep_out:
                sh_links[ep_in[0]] = {
                    "sh_macro": sh_macro,
                    "sh_conn": sh_conn,
                    "role": "SH_ENTRY",
                    "cluster_macro": cluster_macro,
                    "zone_conn": ep_in[2],
                    "other_sector_conn": ep_out[1],
                    "other_zone_conn": ep_out[2],
                    "other_zone_macro": ep_out[0],
                    "source": source_label,
                }
                sh_links[ep_out[0]] = {
                    "sh_macro": sh_macro,
                    "sh_conn": sh_conn,
                    "role": "SH_EXIT",
                    "cluster_macro": cluster_macro,
                    "zone_conn": ep_out[2],
                    "other_sector_conn": ep_in[1],
                    "other_zone_conn": ep_in[2],
                    "other_zone_macro": ep_in[0],
                    "source": source_label,
                }


def _ingest_sector_connections(sectors_map, sector_macro, conn_elements):
    entry = sectors_map.setdefault(sector_macro, {"zones": []})
    existing = {(c, z) for c, z in entry["zones"]}
    for c in conn_elements:
        if c.get("ref") != "zones":
            continue
        mc = c.find("macro")
        if mc is not None and mc.get("ref"):
            pair = (c.get("name", f"{_strip_macro_suffix(mc.get('ref'))}_connection"), mc.get("ref"))
            if pair not in existing:
                entry["zones"].append(pair)
                existing.add(pair)


def _ingest_zone_connections(zones_gates_map, zone_macro, conn_elements, zone_sh_conns=None):
    glist = zones_gates_map.setdefault(zone_macro, [])
    existing = {g[0] for g in glist}
    for c in conn_elements:
        cref = c.get("ref", "")
        if cref == "gates":
            cname = c.get("name", "")
            mc = c.find("macro")
            gmacro = mc.get("ref", "") if mc is not None else ""
            if cname and cname not in existing:
                glist.append((cname, gmacro))
                existing.add(cname)
        elif zone_sh_conns is not None and cref.lower().startswith("shcon"):
            zone_sh_conns[zone_macro] = cref


_CONN_NAME_SEL_RE = re.compile(r"connection\[@name='([^']+)'\]")


def _parse_galaxy_endpoint(path_str):
    parts = [p for p in (path_str or "").split("/") if p and p not in (".", "..")]
    if len(parts) < 4:
        return None
    return parts[-4], parts[-3], parts[-2], parts[-1]


def _ingest_galaxy_destination_links(gate_links, conn_elements, source_label):
    for c in conn_elements:
        if c.get("ref") != "destination":
            continue
        ep_a = _parse_galaxy_endpoint(c.get("path", ""))
        mc = c.find("macro")
        ep_b = _parse_galaxy_endpoint(mc.get("path", "")) if mc is not None else None
        if ep_a is None or ep_b is None:
            continue
        link_name = c.get("name", "")
        gate_links[(ep_a[2].lower(), ep_a[3].lower())] = {
            "other_cluster_conn": ep_b[0],
            "other_sector_conn": ep_b[1],
            "other_zone_conn": ep_b[2],
            "other_gate_conn": ep_b[3],
            "link_name": link_name,
            "source": source_label,
        }
        gate_links[(ep_b[2].lower(), ep_b[3].lower())] = {
            "other_cluster_conn": ep_a[0],
            "other_sector_conn": ep_a[1],
            "other_zone_conn": ep_a[2],
            "other_gate_conn": ep_a[3],
            "link_name": link_name,
            "source": source_label,
        }


def _build_index(game_root, mod_roots):
    xml_entries, mapdefault_files, t_files = _collect_universe_xml_files(game_root, mod_roots)
    display_names = _load_display_names(mapdefault_files, t_files)

    cluster_conns = {}
    clusters_map = {}
    sectors_map = {}
    zones_gates_map = {}
    gate_links = {}
    sh_links = {}
    sh_splines = {}
    zone_sh_conns = {}

    for fp, source_label in xml_entries:
        try:
            root = ET.parse(fp).getroot()
        except Exception:
            continue

        for m in root.findall(".//macro"):
            cls = m.get("class", "")
            mname = m.get("name", "")
            if not mname:
                continue
            conns_el = m.find("connections")
            conn_list = conns_el.findall("connection") if conns_el is not None else []
            if cls == "galaxy":
                for c in conn_list:
                    if c.get("ref") == "clusters":
                        mc = c.find("macro")
                        if mc is not None and mc.get("ref"):
                            cluster_conns[mc.get("ref")] = c.get("name", "")
                            clusters_map.setdefault(mc.get("ref"), {"sectors": []})
                _ingest_galaxy_destination_links(gate_links, conn_list, source_label)
            elif cls == "cluster":
                _ingest_cluster_connections(clusters_map, mname, conn_list, sh_links=sh_links, source_label=source_label)
            elif cls == "sector":
                _ingest_sector_connections(sectors_map, mname, conn_list)
            elif cls == "zone":
                _ingest_zone_connections(zones_gates_map, mname, conn_list, zone_sh_conns=zone_sh_conns)
            elif cls == "highway":
                pts = m.findall(".//boundary[@class='splinetube']/splineposition")
                if pts:
                    t0 = (_safe_float(pts[0].get("tx"), 0.0), _safe_float(pts[0].get("ty"), 0.0), _safe_float(pts[0].get("tz"), 1.0))
                    t1 = (_safe_float(pts[-1].get("tx"), 0.0), _safe_float(pts[-1].get("ty"), 0.0), _safe_float(pts[-1].get("tz"), 1.0))
                    sh_splines[mname] = (t0, t1)

        if root.tag == "diff":
            for remove_el in root.findall(".//remove"):
                sel = remove_el.get("sel", "")
                cm = _CONN_NAME_SEL_RE.search(sel)
                if cm:
                    rm_name = cm.group(1)
                    for k in [k for k, v in gate_links.items() if v.get("link_name") == rm_name]:
                        del gate_links[k]
            for add_el in root.findall(".//add"):
                sel = add_el.get("sel", "")
                if "XU_EP2_universe_macro" in sel and "connections" in sel:
                    added = add_el.findall("connection")
                    for c in added:
                        if c.get("ref") == "clusters":
                            mc = c.find("macro")
                            if mc is not None and mc.get("ref"):
                                cluster_conns[mc.get("ref")] = c.get("name", "")
                                clusters_map.setdefault(mc.get("ref"), {"sectors": []})
                    _ingest_galaxy_destination_links(gate_links, added, source_label)
                    continue

                mm = _MACRO_SEL_RE.search(sel)
                if mm:
                    target_macro = mm.group(1)
                    added_conns = add_el.findall("connection") if "connections" in sel else []
                    if not added_conns and add_el.find("connections") is not None:
                        added_conns = add_el.find("connections").findall("connection")
                    if added_conns:
                        if target_macro in clusters_map or any(c.get("ref") in ("sectors", "sechighways") for c in added_conns):
                            _ingest_cluster_connections(clusters_map, target_macro, added_conns, sh_links=sh_links, source_label=source_label)
                        elif target_macro in sectors_map or any(c.get("ref") == "zones" for c in added_conns):
                            _ingest_sector_connections(sectors_map, target_macro, added_conns)
                        elif any(c.get("ref") == "gates" or c.get("ref", "").lower().startswith("shcon") for c in added_conns):
                            _ingest_zone_connections(zones_gates_map, target_macro, added_conns, zone_sh_conns=zone_sh_conns)

    for zm, info in sh_links.items():
        tpair = sh_splines.get(info["sh_macro"])
        if tpair:
            info["tangent_x4"] = tpair[0] if info["role"] == "SH_ENTRY" else tpair[1]
        else:
            info["tangent_x4"] = (0.0, 0.0, 1.0)
        info["gate_conn_name"] = zone_sh_conns.get(zm, "connection_SuperHighwayGate")

    zones_with_gates = {zk: gv for zk, gv in zones_gates_map.items() if gv}

    cluster_conn_to_macro = {cc.lower(): cm for cm, cc in cluster_conns.items() if cc}
    sector_conn_to_macro = {}
    for _cm, cdata in clusters_map.items():
        for sc, sm in cdata.get("sectors", []):
            if sc:
                sector_conn_to_macro[sc.lower()] = sm
    zone_conn_to_macro = {}
    for _sm, sdata in sectors_map.items():
        for zc, zm in sdata.get("zones", []):
            if zc:
                zone_conn_to_macro[zc.lower()] = zm

    return {
        "cluster_conns": cluster_conns,
        "cluster_conn_to_macro": cluster_conn_to_macro,
        "clusters": clusters_map,
        "sectors": sectors_map,
        "zones_with_gates": zones_with_gates,
        "gate_links": gate_links,
        "sh_links": sh_links,
        "sector_conn_to_macro": sector_conn_to_macro,
        "zone_conn_to_macro": zone_conn_to_macro,
        "display_names": display_names,
    }


def _resolve_scene_data_roots(scene):
    props = getattr(scene, "x4sc_props", None) if scene else None
    g_raw = (getattr(props, "x4_game_root", "") or "").strip() if props else ""
    if not g_raw and scene is not None:
        g_raw = (getattr(scene, "x4_current_root_path", "") or "").strip()
    if not g_raw:
        g_raw = x4_mod_paths.get_remembered_unpacked_x4_root() or x4_mod_paths.get_saved_cluster_root_path()
    g_dir = os.path.normpath(bpy.path.abspath(g_raw).strip()) if g_raw else ""
    if g_dir and not os.path.isdir(g_dir):
        g_dir = ""

    mod_roots = []
    seen = set()

    def _add_mod(raw_p):
        if not raw_p or not str(raw_p).strip():
            return
        norm_p = os.path.normpath(bpy.path.abspath(str(raw_p).strip()))
        if not os.path.isdir(norm_p):
            return
        k = os.path.normcase(os.path.abspath(norm_p))
        if g_dir and k == os.path.normcase(os.path.abspath(g_dir)):
            return
        if k not in seen:
            seen.add(k)
            mod_roots.append(norm_p)

    for ml in x4_mod_paths.get_mod_locations(existing_only=True):
        _add_mod(ml)
    if props is not None:
        _add_mod(getattr(props, "x4_mod_root", ""))
        _add_mod(getattr(props, "x4_target_mod_root", ""))

    return g_dir, tuple(mod_roots)


def has_configured_data_roots(scene):
    g_dir, mod_roots = _resolve_scene_data_roots(scene)
    return bool(g_dir or mod_roots)


def get_universe_index(scene):
    g_dir, mod_roots = _resolve_scene_data_roots(scene)
    key = (g_dir, mod_roots)
    if key not in _INDEX_CACHE:
        _INDEX_CACHE[key] = _build_index(g_dir, list(mod_roots))
    return _INDEX_CACHE[key]


def get_cluster_enum_items(scene):
    idx = get_universe_index(scene)
    dnames = idx["display_names"]
    items = [("__NONE__", "No cluster selected", "No target cluster selected")]
    for cmacro in sorted(idx["clusters"].keys(), key=_natural_sort_key):
        short = _strip_macro_suffix(cmacro)
        friendly = _strip_outer_parens(dnames.get(cmacro.lower(), ""))
        label = f"{short} ({friendly})" if friendly else short
        items.append((cmacro, label, f"Cluster macro: {cmacro}"))
    _ENUM_REF_CACHE["clusters"] = items
    return items


def get_sector_enum_items(scene, cluster_macro):
    if not cluster_macro or cluster_macro == "__NONE__":
        items = [("__NONE__", "No sector selected", "")]
        _ENUM_REF_CACHE["sectors"] = items
        return items

    idx = get_universe_index(scene)
    dnames = idx["display_names"]
    c_entry = idx["clusters"].get(cluster_macro, {})
    secs = c_entry.get("sectors", [])
    if not secs:
        items = [("__NONE__", "No sector selected", "")]
        _ENUM_REF_CACHE["sectors"] = items
        return items

    items = [("__NONE__", "No sector selected", "Select a Sector in this Cluster")]
    for _sconn, smacro in sorted(secs, key=lambda pair: _natural_sort_key(pair[1])):
        short = _strip_macro_suffix(smacro)
        friendly = _strip_outer_parens(dnames.get(smacro.lower(), ""))
        label = f"{short} ({friendly})" if friendly else short
        items.append((smacro, label, f"Sector macro: {smacro}"))
    _ENUM_REF_CACHE["sectors"] = items
    return items


def get_zones_with_gates(scene, sector_macro):
    if not sector_macro or sector_macro == "__NONE__":
        return []
    idx = get_universe_index(scene)
    s_entry = idx["sectors"].get(sector_macro, {})
    zg_map = idx["zones_with_gates"]
    result = []
    for zconn, zmacro in s_entry.get("zones", []):
        if zmacro in zg_map:
            result.append((zconn, zmacro, zg_map[zmacro]))
    result.sort(key=lambda item: _natural_sort_key(item[1]))
    return result


def get_existing_gate_connection(scene, zone_conn, gate_conn):
    if not zone_conn or not gate_conn:
        return None
    idx = get_universe_index(scene)
    link = idx["gate_links"].get((zone_conn.lower(), gate_conn.lower()))
    if link is None:
        return None
    other_sconn = link["other_sector_conn"]
    other_smacro = idx["sector_conn_to_macro"].get(other_sconn.lower(), "")
    short_sec = _strip_macro_suffix(other_smacro) if other_smacro else other_sconn.replace("_connection", "")
    friendly = _strip_outer_parens(idx["display_names"].get(other_smacro.lower(), "")) if other_smacro else ""
    other_sector_label = f"{short_sec} ({friendly})" if friendly else short_sec
    result = dict(link)
    result["other_sector_label"] = other_sector_label
    return result


def is_existing_link_for_connection(conn_obj, link_info):
    if conn_obj is None or link_info is None:
        return False
    if (link_info.get("other_gate_conn") or "").lower() != conn_obj.name.lower():
        return False
    p = conn_obj.parent
    zone_obj = None
    while p is not None:
        if p.get("x4sc_zone"):
            zone_obj = p
            break
        p = p.parent
    if zone_obj is None:
        return True
    expected_zconn = (zone_obj.get("x4sc_zone_conn") or f"{zone_obj.name}_connection").lower()
    other_zconn = (link_info.get("other_zone_conn") or "").lower()
    return (not other_zconn) or other_zconn == expected_zconn


def get_zones_with_sh(scene, sector_macro):
    if not sector_macro or sector_macro == "__NONE__":
        return []
    idx = get_universe_index(scene)
    s_entry = idx["sectors"].get(sector_macro, {})
    sh_map = idx["sh_links"]
    result = []
    for zconn, zmacro in s_entry.get("zones", []):
        if zmacro in sh_map:
            result.append((zconn, zmacro, sh_map[zmacro]))
    result.sort(key=lambda item: _natural_sort_key(item[1]))
    return result


def get_sh_zone_enum_items(scene, sector_macro):
    zs_list = get_zones_with_sh(scene, sector_macro)
    if not zs_list:
        items = [("__NONE__", "no Zones with Superhighways found", "")]
        _ENUM_REF_CACHE["sh_zones"] = items
        return items

    items = [("__NONE__", "No zone selected", "Select a Zone with a Superhighway")]
    for _zconn, zmacro, info in zs_list:
        short = _strip_macro_suffix(zmacro)
        role_txt = "Entry" if info["role"] == "SH_ENTRY" else "Exit"
        items.append((zmacro, f"{short} [{role_txt}, Connected]", f"Zone macro: {zmacro}"))
    _ENUM_REF_CACHE["sh_zones"] = items
    return items


def get_sh_endpoint_info(scene, zone_macro):
    if not zone_macro or zone_macro == "__NONE__":
        return None
    idx = get_universe_index(scene)
    info = idx["sh_links"].get(zone_macro)
    if info is None:
        return None
    other_sconn = info["other_sector_conn"]
    other_smacro = idx["sector_conn_to_macro"].get(other_sconn.lower(), "")
    short_sec = _strip_macro_suffix(other_smacro) if other_smacro else other_sconn.replace("_connection", "")
    friendly = _strip_outer_parens(idx["display_names"].get(other_smacro.lower(), "")) if other_smacro else ""
    other_sector_label = f"{short_sec} ({friendly})" if friendly else short_sec
    res = dict(info)
    res["other_sector_label"] = other_sector_label
    return res


def is_existing_sh_link_for_connection(conn_obj, sh_info):
    if conn_obj is None or sh_info is None:
        return False
    p = conn_obj.parent
    zone_obj = None
    while p is not None:
        if p.get("x4sc_zone"):
            zone_obj = p
            break
        p = p.parent
    if zone_obj is None:
        return False
    expected_zconn = (zone_obj.get("x4sc_zone_conn") or f"{zone_obj.name}_connection").lower()
    return (sh_info.get("other_zone_conn") or "").lower() == expected_zconn


def get_zone_enum_items(scene, sector_macro):
    zg_list = get_zones_with_gates(scene, sector_macro)
    if not zg_list:
        items = [("__NONE__", "no Zones with Gates found", "")]
        _ENUM_REF_CACHE["zones"] = items
        return items

    idx = get_universe_index(scene)
    items = [("__NONE__", "No zone selected", "Select a Zone with a Gate")]
    for zconn, zmacro, gates in zg_list:
        short = _strip_macro_suffix(zmacro)
        gconn = gates[0][0] if gates else ""
        is_linked = (zconn.lower(), gconn.lower()) in idx["gate_links"]
        label = f"{short} [Connected]" if is_linked else short
        items.append((zmacro, label, f"Zone macro: {zmacro}"))
    _ENUM_REF_CACHE["zones"] = items
    return items


def get_zone_gate(scene, zone_macro):
    if not zone_macro or zone_macro == "__NONE__":
        return "", ""
    idx = get_universe_index(scene)
    gates = idx["zones_with_gates"].get(zone_macro, [])
    if not gates:
        return "", ""
    if len(gates) > 1:
        zconn = f"{_strip_macro_suffix(zone_macro)}_connection"
        for _sm, sdata in idx["sectors"].items():
            for zc, zm in sdata.get("zones", []):
                if zm == zone_macro:
                    zconn = zc
                    break
        for gc, gm in gates:
            if (zconn.lower(), gc.lower()) not in idx["gate_links"]:
                return gc, gm
    return gates[0]


def resolve_connection_names(scene, cluster_macro, sector_macro, zone_macro, gate_conn):
    idx = get_universe_index(scene)
    c_conn = idx["cluster_conns"].get(cluster_macro, f"{_strip_macro_suffix(cluster_macro)}_connection" if cluster_macro and cluster_macro != "__NONE__" else "")

    s_conn = ""
    if cluster_macro and sector_macro and sector_macro != "__NONE__":
        for sc, sm in idx["clusters"].get(cluster_macro, {}).get("sectors", []):
            if sm == sector_macro:
                s_conn = sc
                break
        if not s_conn:
            s_conn = f"{_strip_macro_suffix(sector_macro)}_connection"

    z_conn = ""
    if sector_macro and zone_macro and zone_macro != "__NONE__":
        for zc, zm in idx["sectors"].get(sector_macro, {}).get("zones", []):
            if zm == zone_macro:
                z_conn = zc
                break
        if not z_conn:
            z_conn = f"{_strip_macro_suffix(zone_macro)}_connection"

    g_macro = ""
    if zone_macro and gate_conn and gate_conn != "__NONE__":
        for gc, gm in idx["zones_with_gates"].get(zone_macro, []):
            if gc == gate_conn:
                g_macro = gm
                break

    return {
        "cluster_conn": c_conn,
        "sector_conn": s_conn,
        "zone_conn": z_conn,
        "gate_conn": "" if gate_conn == "__NONE__" else gate_conn,
        "gate_macro": g_macro,
    }


def _safe_float(val, default=0.0):
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _parse_offset_transform(conn_el):
    pos_b = (0.0, 0.0, 0.0)
    quat_x4 = (1.0, 0.0, 0.0, 0.0)
    offset = conn_el.find("offset")
    if offset is not None:
        p = offset.find("position")
        if p is not None:
            pos_b = (
                _safe_float(p.get("x"), 0.0),
                _safe_float(p.get("z"), 0.0),
                _safe_float(p.get("y"), 0.0),
            )
        q = offset.find("quaternion")
        if q is not None:
            quat_x4 = (
                _safe_float(q.get("qw"), 1.0),
                _safe_float(q.get("qx"), 0.0),
                _safe_float(q.get("qy"), 0.0),
                _safe_float(q.get("qz"), 0.0),
            )
    return pos_b, quat_x4


def get_sector_import_data(scene, sector_macro):
    if not sector_macro or sector_macro == "__NONE__":
        return {"zones": []}

    g_dir, mod_roots_t = _resolve_scene_data_roots(scene)
    mod_roots = list(mod_roots_t)
    xml_entries, _, _ = _collect_universe_xml_files(g_dir, mod_roots)

    idx = get_universe_index(scene)
    zones_by_macro = {}
    zone_order = []

    def _collect_zone_conns(conn_list):
        for c in conn_list:
            if c.get("ref") != "zones":
                continue
            mc = c.find("macro")
            if mc is None or not mc.get("ref"):
                continue
            zmacro = mc.get("ref")
            zconn = c.get("name", f"{_strip_macro_suffix(zmacro)}_connection")
            pos_b, quat_x4 = _parse_offset_transform(c)
            if zmacro not in zones_by_macro:
                zones_by_macro[zmacro] = {
                    "zone_conn": zconn,
                    "zone_macro": zmacro,
                    "pos_b": pos_b,
                    "quat_x4": quat_x4,
                    "gates": [],
                }
                zone_order.append(zmacro)
            else:
                zones_by_macro[zmacro]["zone_conn"] = zconn
                zones_by_macro[zmacro]["pos_b"] = pos_b
                zones_by_macro[zmacro]["quat_x4"] = quat_x4

    def _collect_gate_conns(zmacro, conn_list):
        zdata = zones_by_macro.get(zmacro)
        if zdata is None:
            return
        existing = {g["gate_conn"] for g in zdata["gates"]}
        for c in conn_list:
            if c.get("ref") != "gates":
                continue
            gconn = c.get("name", "")
            mc = c.find("macro")
            gmacro = mc.get("ref", "") if mc is not None else ""
            if not gconn or gconn in existing:
                continue
            pos_b, quat_x4 = _parse_offset_transform(c)
            zdata["gates"].append({
                "gate_conn": gconn,
                "gate_macro": gmacro or "props_gates_anc_gate_macro",
                "pos_b": pos_b,
                "quat_x4": quat_x4,
            })
            existing.add(gconn)

    parsed_roots = []
    for fp, _src in xml_entries:
        try:
            root = ET.parse(fp).getroot()
        except Exception:
            continue
        parsed_roots.append(root)
        for m in root.findall(".//macro"):
            if m.get("class") == "sector" and m.get("name") == sector_macro:
                conns_el = m.find("connections")
                if conns_el is not None:
                    _collect_zone_conns(conns_el.findall("connection"))
        if root.tag == "diff":
            for add_el in root.findall(".//add"):
                sel = add_el.get("sel", "")
                mm = _MACRO_SEL_RE.search(sel)
                if mm and mm.group(1) == sector_macro and "connections" in sel:
                    _collect_zone_conns(add_el.findall("connection"))
            for rep_el in root.findall(".//replace") + root.findall(".//add"):
                sel = (rep_el.get("sel") or "").strip().rstrip("/")
                mm = _MACRO_SEL_RE.search(sel)
                if not mm or mm.group(1) != sector_macro:
                    continue
                cm = _CONN_NAME_SEL_RE.search(sel)
                if not cm:
                    continue
                target_zconn_low = cm.group(1).lower()
                z_entry = next((v for v in zones_by_macro.values() if v["zone_conn"].lower() == target_zconn_low), None)
                if z_entry is None:
                    continue
                if sel.endswith("/offset") or rep_el.find("offset") is not None:
                    off_src = rep_el.find("offset") if rep_el.find("offset") is not None else rep_el
                    fake_conn = ET.Element("connection")
                    fake_conn.append(off_src)
                    pb, qx4 = _parse_offset_transform(fake_conn)
                    if off_src.find("position") is not None:
                        z_entry["pos_b"] = pb
                    if off_src.find("quaternion") is not None:
                        z_entry["quat_x4"] = qx4
                elif sel.endswith("/offset/position"):
                    p_el = rep_el.find("position")
                    if p_el is not None:
                        z_entry["pos_b"] = (
                            _safe_float(p_el.get("x"), 0.0),
                            _safe_float(p_el.get("z"), 0.0),
                            _safe_float(p_el.get("y"), 0.0),
                        )
                elif sel.endswith("/offset/quaternion"):
                    q_el = rep_el.find("quaternion")
                    if q_el is not None:
                        z_entry["quat_x4"] = (
                            _safe_float(q_el.get("qw"), 1.0),
                            _safe_float(q_el.get("qx"), 0.0),
                            _safe_float(q_el.get("qy"), 0.0),
                            _safe_float(q_el.get("qz"), 0.0),
                        )

    for root in parsed_roots:
        for m in root.findall(".//macro"):
            if m.get("class") == "zone" and m.get("name") in zones_by_macro:
                conns_el = m.find("connections")
                if conns_el is not None:
                    _collect_gate_conns(m.get("name"), conns_el.findall("connection"))
        if root.tag == "diff":
            for add_el in root.findall(".//add"):
                sel = add_el.get("sel", "")
                mm = _MACRO_SEL_RE.search(sel)
                if mm and mm.group(1) in zones_by_macro:
                    if "connections" in sel:
                        _collect_gate_conns(mm.group(1), add_el.findall("connection"))
                    elif add_el.find("connections") is not None:
                        _collect_gate_conns(mm.group(1), add_el.find("connections").findall("connection"))
            for rep_el in root.findall(".//replace") + root.findall(".//add"):
                sel = (rep_el.get("sel") or "").strip().rstrip("/")
                mm = _MACRO_SEL_RE.search(sel)
                if not mm or mm.group(1) not in zones_by_macro:
                    continue
                cm = _CONN_NAME_SEL_RE.search(sel)
                if not cm:
                    continue
                gconn_low = cm.group(1).lower()
                z_entry = zones_by_macro[mm.group(1)]
                g_entry = next((g for g in z_entry["gates"] if g["gate_conn"].lower() == gconn_low), None)
                if g_entry is None:
                    continue
                if sel.endswith("/offset") or rep_el.find("offset") is not None:
                    off_src = rep_el.find("offset") if rep_el.find("offset") is not None else rep_el
                    fake_conn = ET.Element("connection")
                    fake_conn.append(off_src)
                    pb, qx4 = _parse_offset_transform(fake_conn)
                    if off_src.find("position") is not None:
                        g_entry["pos_b"] = pb
                    if off_src.find("quaternion") is not None:
                        g_entry["quat_x4"] = qx4
                elif sel.endswith("/offset/position"):
                    p_el = rep_el.find("position")
                    if p_el is not None:
                        g_entry["pos_b"] = (
                            _safe_float(p_el.get("x"), 0.0),
                            _safe_float(p_el.get("z"), 0.0),
                            _safe_float(p_el.get("y"), 0.0),
                        )
                elif sel.endswith("/offset/quaternion"):
                    q_el = rep_el.find("quaternion")
                    if q_el is not None:
                        g_entry["quat_x4"] = (
                            _safe_float(q_el.get("qw"), 1.0),
                            _safe_float(q_el.get("qx"), 0.0),
                            _safe_float(q_el.get("qy"), 0.0),
                            _safe_float(q_el.get("qz"), 0.0),
                        )
                elif sel.endswith("/macro/@ref") and (rep_el.text or "").strip():
                    g_entry["gate_macro"] = rep_el.text.strip()

    sh_links = idx["sh_links"]
    filtered_zones = []
    for zm in zone_order:
        zd = zones_by_macro[zm]
        sh_info = sh_links.get(zm)
        zd["sh_endpoints"] = []
        if sh_info is not None:
            other_sm = idx["sector_conn_to_macro"].get(sh_info["other_sector_conn"].lower(), "")
            other_cm = sh_info["cluster_macro"]
            zd["sh_endpoints"].append({
                "kind": sh_info["role"],
                "gate_conn": sh_info["gate_conn_name"],
                "gate_macro": "he_gen_superhighway_entrance_01_macro" if sh_info["role"] == "SH_ENTRY" else "he_gen_superhighway_exit_01_macro",
                "tangent_x4": sh_info.get("tangent_x4", (0.0, 0.0, 1.0)),
                "existing_link": {
                    "target_cluster_macro": other_cm,
                    "target_sector_macro": other_sm,
                    "target_zone_macro": sh_info["other_zone_macro"],
                    "target_cluster_conn": idx["cluster_conns"].get(other_cm, f"{_strip_macro_suffix(other_cm)}_connection"),
                    "target_sector_conn": sh_info["other_sector_conn"],
                    "target_zone_conn": sh_info["other_zone_conn"],
                    "target_gate_conn": sh_info["sh_macro"],
                },
            })
        if zm.lower().startswith("tzone") and not zd["gates"] and not zd["sh_endpoints"]:
            continue
        for gd in zd["gates"]:
            link = idx["gate_links"].get((zd["zone_conn"].lower(), gd["gate_conn"].lower()))
            if link:
                other_cc = link["other_cluster_conn"]
                other_sc = link["other_sector_conn"]
                other_zc = link["other_zone_conn"]
                other_cm = idx["cluster_conn_to_macro"].get(other_cc.lower(), f"{other_cc.replace('_connection', '')}_macro")
                other_sm = idx["sector_conn_to_macro"].get(other_sc.lower(), f"{other_sc.replace('_connection', '')}_macro")
                other_zm = idx["zone_conn_to_macro"].get(other_zc.lower(), f"{other_zc.replace('_connection', '')}_macro")
                gd["existing_link"] = {
                    "target_cluster_macro": other_cm,
                    "target_sector_macro": other_sm,
                    "target_zone_macro": other_zm,
                    "target_cluster_conn": other_cc,
                    "target_sector_conn": other_sc,
                    "target_zone_conn": other_zc,
                    "target_gate_conn": link["other_gate_conn"],
                }
        filtered_zones.append(zd)

    cluster_macro = ""
    for cm, cdata in idx["clusters"].items():
        if any(sm == sector_macro for _sc, sm in cdata.get("sectors", [])):
            cluster_macro = cm
            break

    sector_regions = []
    if cluster_macro:
        cluster_sectors = {}
        cluster_regions = []
        seen_rconns = set()

        def _collect_cluster_items(conn_list):
            for c in conn_list:
                cref = c.get("ref")
                if cref == "sectors":
                    mc = c.find("macro")
                    if mc is not None and mc.get("ref"):
                        s_pos, s_quat = _parse_offset_transform(c)
                        cluster_sectors[mc.get("ref")] = (s_pos, s_quat)
                elif cref == "regions":
                    rconn = c.get("name", "").strip()
                    mc = c.find("macro")
                    reg_el = mc.find("./properties/region") if mc is not None else None
                    rref = reg_el.get("ref", "").strip() if reg_el is not None else ""
                    if not rref:
                        continue
                    r_pos, r_quat = _parse_offset_transform(c)
                    rkey = rconn or f"{rref}_{len(cluster_regions)}"
                    if rkey in seen_rconns:
                        continue
                    seen_rconns.add(rkey)
                    cluster_regions.append((rkey, rref, r_pos, r_quat))

        for root in parsed_roots:
            for m in root.findall(".//macro"):
                if m.get("class") == "cluster" and m.get("name") == cluster_macro:
                    conns_el = m.find("connections")
                    if conns_el is not None:
                        _collect_cluster_items(conns_el.findall("connection"))
            if root.tag == "diff":
                for add_el in root.findall(".//add"):
                    sel = add_el.get("sel", "")
                    mm = _MACRO_SEL_RE.search(sel)
                    if mm and mm.group(1) == cluster_macro and "connections" in sel:
                        _collect_cluster_items(add_el.findall("connection"))

        if sector_macro in cluster_sectors and cluster_regions:
            reg_defs, reg_aliases = _load_region_definitions(g_dir, mod_roots)
            sec_pos, sec_quat = cluster_sectors[sector_macro]

            for rconn, rref, r_pos, r_quat in cluster_regions:
                nearest_sm = sector_macro
                best_d2 = None
                for cand_sm, (cand_pos, _cand_q) in cluster_sectors.items():
                    dx = r_pos[0] - cand_pos[0]
                    dy = r_pos[1] - cand_pos[1]
                    dz = r_pos[2] - cand_pos[2]
                    d2 = dx * dx + dy * dy + dz * dz
                    if best_d2 is None or d2 < best_d2:
                        best_d2 = d2
                        nearest_sm = cand_sm

                if nearest_sm != sector_macro:
                    continue

                resolved_name, def_el = _resolve_region_def(rref, reg_defs, reg_aliases)
                if def_el is None:
                    continue

                rel_pos_b = (
                    r_pos[0] - sec_pos[0],
                    r_pos[1] - sec_pos[1],
                    r_pos[2] - sec_pos[2],
                )
                sector_regions.append({
                    "conn_name": rconn,
                    "region_ref": resolved_name,
                    "region_el": def_el,
                    "pos_b": rel_pos_b,
                    "quat_x4": r_quat,
                    "sec_quat_x4": sec_quat,
                })

    return {"zones": filtered_zones, "regions": sector_regions}


_FALLBACK_MEDIUM_COLORS = {
    "fog_whiteblue": (0.64, 0.82, 1.00),
    "fog_purplethin": (0.76, 0.36, 1.00),
    "fog_asteroidbelt": (0.78, 0.66, 0.50),
    "fog_asteroidbelt2": (0.76, 0.64, 0.50),
    "fog_wreckfield": (0.48, 0.72, 0.96),
    "fog_greystructure": (0.72, 0.75, 0.82),
    "fog_grey": (0.70, 0.73, 0.78),
    "fog_dangerregion": (1.00, 0.24, 0.10),
    "fog_dangerregion2": (0.62, 0.40, 0.96),
    "fog_brown": (0.94, 0.50, 0.20),
    "fog_saturnbelt": (0.96, 0.80, 0.50),
    "fog_burgundy": (0.84, 0.48, 0.96),
    "fog_red": (0.98, 0.42, 0.38),
    "fog_sm_bor": (0.48, 0.62, 1.00),
    "hydrogen": (0.96, 0.64, 0.54),
    "helium": (0.68, 0.82, 1.00),
}


def _collect_medium_library_files(game_root, mod_roots):
    files = []
    seen = set()

    def _add(path):
        norm = os.path.normpath(path)
        key = os.path.normcase(norm)
        if os.path.isfile(norm) and key not in seen:
            seen.add(key)
            files.append(norm)

    if game_root and os.path.isdir(game_root):
        for fp in sorted(glob.glob(os.path.join(game_root, "libraries", "medium_library*.xml"))):
            _add(fp)
        for fp in sorted(glob.glob(os.path.join(game_root, "extensions", "ego_dlc_*", "libraries", "medium_library*.xml"))):
            _add(fp)

    for mod_root in mod_roots:
        if not mod_root or not os.path.isdir(mod_root):
            continue
        for fp in sorted(glob.glob(os.path.join(mod_root, "libraries", "medium_library*.xml"))):
            _add(fp)
        for fp in sorted(glob.glob(os.path.join(mod_root, "*", "libraries", "medium_library*.xml"))):
            _add(fp)
    return files


def _parse_medium_element_color(med_el):
    name = (med_el.get("name") or "").strip().lower()
    phases = med_el.findall("phase")
    wr = wg = wb = wsum = 0.0
    for ph in phases:
        sc = max(0.0, _safe_float(ph.get("scale"), 1.0))
        if sc <= 1e-6:
            continue
        r = max(0.0, _safe_float(ph.get("r"), 1.0))
        g = max(0.0, _safe_float(ph.get("g"), 1.0))
        b = max(0.0, _safe_float(ph.get("b"), 1.0))
        wr += r * sc
        wg += g * sc
        wb += b * sc
        wsum += sc

    if wsum > 1e-6:
        cr, cg, cb = wr / wsum, wg / wsum, wb / wsum
        mmax = max(cr, cg, cb, 1e-4)
        cr, cg, cb = cr / mmax, cg / mmax, cb / mmax
        if (max(cr, cg, cb) - min(cr, cg, cb)) < 0.04 and name in _FALLBACK_MEDIUM_COLORS:
            return _FALLBACK_MEDIUM_COLORS[name]
        return (
            max(0.08, min(1.0, cr)),
            max(0.08, min(1.0, cg)),
            max(0.08, min(1.0, cb)),
        )
    return _FALLBACK_MEDIUM_COLORS.get(name)


def get_medium_color(scene, medium_name):
    mkey = (medium_name or "").strip().lower()
    if not mkey:
        return (0.52, 0.76, 0.98)

    g_dir, mod_roots = _resolve_scene_data_roots(scene)
    ckey = (g_dir, mod_roots)
    cmap = _MEDIUM_COLOR_CACHE.get(ckey)
    if cmap is None:
        cmap = dict(_FALLBACK_MEDIUM_COLORS)
        for fp in _collect_medium_library_files(g_dir, mod_roots):
            try:
                rt = ET.parse(fp).getroot()
            except Exception:
                continue
            for med_el in rt.findall(".//medium"):
                nm = (med_el.get("name") or "").strip().lower()
                if nm:
                    col = _parse_medium_element_color(med_el)
                    if col is not None:
                        cmap[nm] = col
        _MEDIUM_COLOR_CACHE[ckey] = cmap
    return cmap.get(mkey, _FALLBACK_MEDIUM_COLORS.get(mkey, (0.52, 0.76, 0.98)))


def _load_component_index(game_root, mod_roots):
    ckey = (game_root, tuple(mod_roots))
    cached = _COMPONENT_INDEX_CACHE.get(ckey)
    if cached is not None:
        return cached

    roots_in_priority = []
    if game_root and os.path.isdir(game_root):
        roots_in_priority.append(game_root)
        for dlc_dir in sorted(glob.glob(os.path.join(game_root, "extensions", "*"))):
            if os.path.isdir(dlc_dir):
                roots_in_priority.append(dlc_dir)
    for mr in mod_roots:
        if mr and os.path.isdir(mr):
            roots_in_priority.append(mr)
            for sub in sorted(glob.glob(os.path.join(mr, "*"))):
                if os.path.isdir(sub) and os.path.isdir(os.path.join(sub, "index")):
                    roots_in_priority.append(sub)

    comp_map = {}
    for rdir in roots_in_priority:
        idx_fp = os.path.join(rdir, "index", "components.xml")
        if not os.path.isfile(idx_fp):
            continue
        try:
            rt = ET.parse(idx_fp).getroot()
        except Exception:
            continue
        for entry in rt.findall(".//entry"):
            ename = (entry.get("name") or "").strip().lower()
            eval_p = (entry.get("value") or "").strip().replace("\\", "/")
            if ename and eval_p:
                comp_map[ename] = eval_p

    res = (comp_map, roots_in_priority)
    _COMPONENT_INDEX_CACHE[ckey] = res
    return res


def get_cluster_environment_info(scene, cluster_macro, sector_macro=None):
    if not cluster_macro or cluster_macro == "__NONE__":
        return None
    if not cluster_macro.lower().endswith("_macro"):
        cluster_macro_full = f"{cluster_macro}_macro"
    else:
        cluster_macro_full = cluster_macro

    g_dir, mod_roots_t = _resolve_scene_data_roots(scene)
    mod_roots = list(mod_roots_t)
    xml_entries, _, _ = _collect_universe_xml_files(g_dir, mod_roots)

    comp_ref = ""
    cluster_sectors = {}

    def _scan_cluster_conns(conn_list):
        nonlocal comp_ref
        for c in conn_list:
            cref = (c.get("ref") or "").lower()
            if cref == "content":
                comp_el = c.find(".//component")
                if comp_el is not None and comp_el.get("ref"):
                    comp_ref = comp_el.get("ref").strip()
            elif cref == "sectors":
                mc = c.find("macro")
                if mc is not None and mc.get("ref"):
                    sm = mc.get("ref").strip()
                    s_pos, s_quat = _parse_offset_transform(c)
                    cluster_sectors[sm.lower()] = (sm, s_pos, s_quat)

    target_cm_low = cluster_macro_full.lower()
    actual_cm = cluster_macro_full
    for fp, _src in xml_entries:
        try:
            rt = ET.parse(fp).getroot()
        except Exception:
            continue
        for m in rt.findall(".//macro"):
            if m.get("class") == "cluster" and (m.get("name") or "").lower() == target_cm_low:
                actual_cm = m.get("name")
                conns_el = m.find("connections")
                if conns_el is not None:
                    _scan_cluster_conns(conns_el.findall("connection"))
        if rt.tag == "diff":
            for op_el in rt.findall(".//add") + rt.findall(".//replace"):
                sel = op_el.get("sel", "")
                mm = _MACRO_SEL_RE.search(sel)
                if mm and mm.group(1).lower() == target_cm_low:
                    _scan_cluster_conns(op_el.findall("connection"))
                    comp_el = op_el.find(".//component")
                    if comp_el is not None and comp_el.get("ref") and "content" in sel:
                        comp_ref = comp_el.get("ref").strip()

    if not comp_ref:
        comp_ref = _strip_macro_suffix(actual_cm)

    comp_map, roots_in_priority = _load_component_index(g_dir, mod_roots)
    rel_val = comp_map.get(comp_ref.lower(), f"assets/environments/cluster/{comp_ref}")
    if not rel_val.lower().endswith(".xml"):
        rel_xml = rel_val + ".xml"
    else:
        rel_xml = rel_val

    found_xml = ""
    cand_rels = [rel_xml, f"assets/environments/cluster/{comp_ref}.xml"]
    for rdir in reversed(roots_in_priority):
        for cr in cand_rels:
            full_cand = os.path.normpath(os.path.join(rdir, cr.lstrip("/\\")))
            if os.path.isfile(full_cand):
                found_xml = full_cand
                break
            parent_d = os.path.dirname(full_cand)
            target_fn = os.path.basename(full_cand).lower()
            if os.path.isdir(parent_d):
                for fn in os.listdir(parent_d):
                    if fn.lower() == target_fn:
                        found_xml = os.path.join(parent_d, fn)
                        break
            if found_xml:
                break
        if found_xml:
            break

    sec_pos_b = (0.0, 0.0, 0.0)
    sec_quat_x4 = (1.0, 0.0, 0.0, 0.0)
    if sector_macro and sector_macro != "__NONE__":
        sm_low = sector_macro.lower() if sector_macro.lower().endswith("_macro") else f"{sector_macro}_macro".lower()
        if sm_low in cluster_sectors:
            _, sec_pos_b, sec_quat_x4 = cluster_sectors[sm_low]

    return {
        "cluster_macro": actual_cm,
        "component_ref": comp_ref,
        "xml_filepath": found_xml,
        "root_dir": g_dir or (mod_roots[0] if mod_roots else ""),
        "sector_pos_b": sec_pos_b,
        "sector_quat_x4": sec_quat_x4,
        "all_sectors": list(cluster_sectors.values()),
    }

