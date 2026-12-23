import json
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path

try:
    import bpy
except ImportError:
    bpy = None


CONFIG_FILENAME = "x4_mod_locations.json"
CLUSTER_CONFIG_FILENAME = "x4_cluster_setup_config.json"

MESH_UI_CATEGORY = "X4 Mesh Tools"
GALAXY_UI_CATEGORY = "X4 Galaxy Tools"
CLUSTER_UI_CATEGORY = "X4 Cluster Tools"
SECTOR_UI_CATEGORY = "X4 Sector Tools"

_CONTENT_ID_CACHE = {}
_EXT_PREFIX_RE = re.compile(r"^extensions[\\/]([^\\/]+)[\\/](.+)$", re.IGNORECASE)
_SECTOR_STEM_RE = re.compile(r"^.+_sector\d+$", re.IGNORECASE)


def _get_config_dir():
    if bpy is not None:
        try:
            cfg = bpy.utils.user_resource('CONFIG')
            if cfg:
                return cfg
        except Exception:
            pass
    return os.path.dirname(os.path.realpath(__file__))


def _get_config_filepath():
    return os.path.join(_get_config_dir(), CONFIG_FILENAME)


def get_saved_cluster_root_path():
    cfg_path = os.path.join(_get_config_dir(), CLUSTER_CONFIG_FILENAME)
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                p = data.get("root_path", "")
                if p and os.path.isdir(p):
                    return os.path.normpath(p)
        except Exception:
            pass
    return ""


def normalize_mod_dir(raw_path):
    if not raw_path:
        return ""
    p = str(raw_path).strip()
    if not p:
        return ""
    if bpy is not None and p.startswith("//"):
        try:
            p = bpy.path.abspath(p)
        except Exception:
            pass
    return os.path.normpath(p)


def load_saved_mod_locations():
    cfg_path = _get_config_filepath()
    if not os.path.exists(cfg_path):
        return []
    try:
        with open(cfg_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        raw = data.get("mod_locations", [])
        if isinstance(raw, list):
            return [str(p).strip() for p in raw if isinstance(p, str) and str(p).strip()]
    except Exception as e:
        print(f"WARNING: Could not load {CONFIG_FILENAME}: {e}")
    return []


def remember_unpacked_x4_root(root_path):
    norm = normalize_mod_dir(root_path)
    if not norm or not _has_unpacked_base_libraries(norm):
        return
    cfg_path = _get_config_filepath()
    data = {}
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            data = {}
    if data.get("last_unpacked_x4_root") == norm:
        return
    data["last_unpacked_x4_root"] = norm
    if "mod_locations" not in data:
        data["mod_locations"] = []
    try:
        os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)
    except Exception:
        pass


def get_remembered_unpacked_x4_root():
    cfg_path = _get_config_filepath()
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            p = data.get("last_unpacked_x4_root", "")
            if p and _has_unpacked_base_libraries(p):
                return os.path.normpath(p)
        except Exception:
            pass
    return ""


def save_mod_locations(paths):
    cfg_path = _get_config_filepath()
    os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
    clean = [str(p).strip() for p in paths if isinstance(p, str) and str(p).strip()]
    prev_root = get_remembered_unpacked_x4_root()
    payload = {"mod_locations": clean}
    if prev_root:
        payload["last_unpacked_x4_root"] = prev_root
    try:
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=4)
    except Exception as e:
        print(f"WARNING: Could not save {CONFIG_FILENAME}: {e}")


def get_mod_locations(context=None, existing_only=True):
    raw_list = None
    wm = None
    if context is not None:
        wm = getattr(context, "window_manager", None)
    if wm is None and bpy is not None:
        wm = getattr(bpy.context, "window_manager", None)
        if wm is None and getattr(bpy.data, "window_managers", None):
            wm = bpy.data.window_managers[0] if len(bpy.data.window_managers) > 0 else None

    if wm is not None and hasattr(wm, "x4_mod_locations") and len(wm.x4_mod_locations) > 0:
        raw_list = [item.path for item in wm.x4_mod_locations if getattr(item, "path", "").strip()]
    else:
        raw_list = load_saved_mod_locations()

    result = []
    seen = set()
    for raw in raw_list:
        norm = normalize_mod_dir(raw)
        if not norm:
            continue
        if existing_only and not os.path.isdir(norm):
            continue
        key = os.path.normcase(os.path.abspath(norm))
        if key not in seen:
            seen.add(key)
            result.append(norm)
    return result


def get_extension_ids(ext_dir):
    if not ext_dir:
        return set()
    norm = os.path.normpath(ext_dir)
    ids = {os.path.basename(norm).lower()}
    content_xml = os.path.join(norm, "content.xml")
    if os.path.isfile(content_xml):
        try:
            mtime = os.path.getmtime(content_xml)
        except OSError:
            mtime = 0
        cached = _CONTENT_ID_CACHE.get(content_xml)
        if cached and cached[0] == mtime:
            cid = cached[1]
        else:
            cid = ""
            try:
                root = ET.parse(content_xml).getroot()
                if root is not None:
                    cid = (root.get("id") or "").strip().lower()
            except Exception:
                cid = ""
            _CONTENT_ID_CACHE[content_xml] = (mtime, cid)
        if cid:
            ids.add(cid)
    return ids


def find_extension_dir_for_path(filepath):
    if not filepath:
        return ""
    try:
        target = Path(os.path.abspath(filepath))
    except Exception:
        return ""
    for p in (target,) + tuple(target.parents):
        try:
            if p.parent and p.parent != p and p.parent.name.lower() == "extensions" and os.path.isdir(str(p)):
                return os.path.normpath(str(p))
        except Exception:
            continue
    return ""


def get_extension_dirs(root_path="", context=None, xml_path=""):
    dirs = []
    seen = set()

    def _add(name, dpath):
        if not dpath or not os.path.isdir(dpath):
            return
        key = os.path.normcase(os.path.abspath(dpath))
        if key not in seen:
            seen.add(key)
            dirs.append((name or os.path.basename(dpath), os.path.normpath(dpath)))

    if root_path and os.path.isdir(root_path):
        ext_root = os.path.join(root_path, "extensions")
        if os.path.isdir(ext_root):
            try:
                for entry in sorted(os.listdir(ext_root)):
                    full_ext = os.path.join(ext_root, entry)
                    if os.path.isdir(full_ext):
                        _add(entry, full_ext)
            except OSError:
                pass

    for mod_dir in get_mod_locations(context=context, existing_only=True):
        _add(os.path.basename(mod_dir), mod_dir)

    if not xml_path and bpy is not None:
        scene = getattr(context, "scene", None) if context else getattr(bpy.context, "scene", None)
        if scene is not None:
            xml_path = getattr(scene, "x4_current_xml_path", "")
        if not xml_path:
            xml_path = getattr(bpy.data, "filepath", "") or ""

    xml_ext_dir = find_extension_dir_for_path(xml_path)
    if xml_ext_dir:
        ext_parent = os.path.dirname(xml_ext_dir)
        if os.path.isdir(ext_parent):
            try:
                for entry in sorted(os.listdir(ext_parent)):
                    full_sib = os.path.join(ext_parent, entry)
                    if os.path.isdir(full_sib) and os.path.normcase(full_sib) != os.path.normcase(xml_ext_dir):
                        _add(entry, full_sib)
            except OSError:
                pass
        _add(os.path.basename(xml_ext_dir), xml_ext_dir)

    return dirs


def find_mod_dir_for_path(filepath, context=None):
    if not filepath:
        return ""
    try:
        target = Path(os.path.abspath(filepath))
    except Exception:
        return ""
    for mod_dir in get_mod_locations(context=context, existing_only=True):
        try:
            mod_p = Path(os.path.abspath(mod_dir))
            if target == mod_p or mod_p in target.parents:
                return mod_dir
        except Exception:
            continue
    return ""


def _has_unpacked_base_libraries(path_str):
    if not path_str or not os.path.isdir(path_str):
        return False
    return os.path.isfile(os.path.join(path_str, "libraries", "material_library.xml"))


def _is_valid_x4_root(path_str):
    if not path_str or not os.path.isdir(path_str):
        return False
    return (
        _has_unpacked_base_libraries(path_str)
        or os.path.isdir(os.path.join(path_str, "extensions"))
    )


def _find_fallback_unpacked_x4_root(current_root_path="", context=None):
    candidates = [current_root_path, get_remembered_unpacked_x4_root(), get_saved_cluster_root_path()]
    if bpy is not None:
        ctx = context or getattr(bpy, "context", None)
        scene = getattr(ctx, "scene", None) if ctx else None
        if scene is not None:
            for attr in ("x4_root_dir", "x4_current_root_path"):
                candidates.append(getattr(scene, attr, ""))
            cs_props = getattr(scene, "x4cs_props", None)
            if cs_props is not None:
                candidates.append(getattr(cs_props, "root_path", ""))
        try:
            pkg_name = __package__.split(".")[0] if __package__ else "X4_Mesh_Importer"
            prefs_addons = getattr(getattr(ctx, "preferences", None), "addons", {})
            if pkg_name in prefs_addons:
                prefs = prefs_addons[pkg_name].preferences
                for attr in ("x4_Data_folder", "p1_assets_path", "p1_data_path"):
                    candidates.append(getattr(prefs, attr, ""))
        except Exception:
            pass

    for c in candidates:
        norm = normalize_mod_dir(c)
        if norm and _has_unpacked_base_libraries(norm):
            return norm
    return ""


def infer_x4_root_path(xml_filepath, source_geom_path=None, current_root_path="", context=None):
    mod_dir = find_mod_dir_for_path(xml_filepath, context=context) or find_extension_dir_for_path(xml_filepath)
    if mod_dir:
        unpacked_fb = _find_fallback_unpacked_x4_root(current_root_path=current_root_path, context=context)
        if unpacked_fb and os.path.normcase(os.path.abspath(unpacked_fb)) != os.path.normcase(os.path.abspath(mod_dir)):
            return unpacked_fb
        if current_root_path and os.path.normcase(os.path.abspath(current_root_path)) != os.path.normcase(os.path.abspath(mod_dir)):
            if _is_valid_x4_root(current_root_path):
                return os.path.normpath(current_root_path)

    xml_path = Path(xml_filepath)
    if source_geom_path:
        parts = Path(source_geom_path.replace("\\", "/")).parts
        num_up = max(0, len(parts) - 1)
        root_dir = xml_path.parent
        for _ in range(num_up):
            if root_dir.parent == root_dir:
                break
            root_dir = root_dir.parent
        cand = str(root_dir)
        if not _has_unpacked_base_libraries(cand):
            unpacked_fb = _find_fallback_unpacked_x4_root(current_root_path=current_root_path, context=context)
            if unpacked_fb:
                return unpacked_fb
        if mod_dir and os.path.normcase(os.path.abspath(cand)) != os.path.normcase(os.path.abspath(mod_dir)):
            return mod_dir if not _is_valid_x4_root(current_root_path) else os.path.normpath(current_root_path)
        return cand

    current = xml_path.parent
    for _ in range(10):
        if (current / "index").exists() or (current / "extensions").exists() or (current / "libraries").exists():
            cand = str(current)
            if not _has_unpacked_base_libraries(cand):
                unpacked_fb = _find_fallback_unpacked_x4_root(current_root_path=current_root_path, context=context)
                if unpacked_fb:
                    return unpacked_fb
            return cand
        if current.parent == current:
            break
        current = current.parent

    unpacked_fb = _find_fallback_unpacked_x4_root(current_root_path=current_root_path, context=context)
    if unpacked_fb:
        return unpacked_fb
    if mod_dir:
        return mod_dir
    return str(xml_path.parent.parent)


def _iter_asset_base_candidates(rel_path, root_path="", xml_path="", context=None):
    if not rel_path:
        return
    clean_rel = rel_path.replace("\\", os.sep).replace("/", os.sep).lstrip(os.sep)
    seen = set()

    def _emit(base_dir, sub_rel):
        if not base_dir or not sub_rel:
            return None
        cand = os.path.normpath(os.path.join(base_dir, sub_rel))
        key = os.path.normcase(cand)
        if key not in seen:
            seen.add(key)
            return cand
        return None

    m = _EXT_PREFIX_RE.match(clean_rel)
    mod_dirs = get_mod_locations(context=context, existing_only=True)

    if not xml_path and bpy is not None:
        scene = getattr(context, "scene", None) if context else getattr(bpy.context, "scene", None)
        if scene is not None:
            xml_path = getattr(scene, "x4_current_xml_path", "")
        if not xml_path:
            xml_path = getattr(bpy.data, "filepath", "") or ""
    xml_mod_dir = find_mod_dir_for_path(xml_path, context=context) or find_extension_dir_for_path(xml_path)

    if m:
        ext_id = m.group(1).lower()
        sub_rel = m.group(2)

        for md in mod_dirs:
            if ext_id in get_extension_ids(md):
                c = _emit(md, sub_rel)
                if c:
                    yield c

        for md in mod_dirs:
            for rel_try in (sub_rel, clean_rel):
                c = _emit(md, rel_try)
                if c:
                    yield c

        c = _emit(root_path, clean_rel)
        if c:
            yield c

        if xml_mod_dir:
            c = _emit(xml_mod_dir, sub_rel)
            if c:
                yield c
    else:
        if xml_mod_dir:
            c = _emit(xml_mod_dir, clean_rel)
            if c:
                yield c
        for md in mod_dirs:
            c = _emit(md, clean_rel)
            if c:
                yield c
        c = _emit(root_path, clean_rel)
        if c:
            yield c
        if root_path and os.path.isdir(root_path):
            ext_root = os.path.join(root_path, "extensions")
            if os.path.isdir(ext_root):
                try:
                    for entry in sorted(os.listdir(ext_root)):
                        c = _emit(os.path.join(ext_root, entry), clean_rel)
                        if c:
                            yield c
                except OSError:
                    pass


def resolve_geometry_dir(source_geom_path, xml_filepath="", root_path="", context=None):
    if not source_geom_path:
        return ""
    clean_rel = source_geom_path.replace("\\", os.sep).replace("/", os.sep).lstrip(os.sep)

    for cand in _iter_asset_base_candidates(clean_rel, root_path=root_path, xml_path=xml_filepath, context=context):
        if os.path.isdir(cand):
            return cand

    if xml_filepath:
        xml_p = Path(xml_filepath)
        parts = Path(source_geom_path.replace("\\", "/")).parts
        num_up = max(0, len(parts) - 1)
        root_dir = xml_p.parent
        for _ in range(num_up):
            if root_dir.parent == root_dir:
                break
            root_dir = root_dir.parent
        fallback = os.path.normpath(os.path.join(str(root_dir), clean_rel))
        if os.path.isdir(fallback):
            return fallback

        m = _EXT_PREFIX_RE.match(clean_rel)
        if m:
            sub_rel = m.group(2)
            sub_parts = Path(sub_rel.replace("\\", "/")).parts
            sub_up = max(0, len(sub_parts) - 1)
            mod_guess = xml_p.parent
            for _ in range(sub_up):
                if mod_guess.parent == mod_guess:
                    break
                mod_guess = mod_guess.parent
            alt = os.path.normpath(os.path.join(str(mod_guess), sub_rel))
            if os.path.isdir(alt):
                return alt

        return fallback
    return ""


def resolve_existing_file(rel_path, root_path="", extensions=("",), xml_path="", context=None):
    for base_cand in _iter_asset_base_candidates(rel_path, root_path=root_path, xml_path=xml_path, context=context):
        for ext in extensions:
            cand = base_cand + ext if ext and not base_cand.lower().endswith(ext.lower()) else base_cand
            if os.path.isfile(cand):
                return cand
    return ""


def resolve_texture_source(rel_path, root_path="", extensions=(".dds",), unpack_gz=False, xml_path="", context=None):
    if not rel_path:
        return None, None

    clean_rel = rel_path.replace("\\", os.sep).replace("/", os.sep).lstrip(os.sep)
    has_ext = bool(os.path.splitext(clean_rel)[1])

    for base_cand in _iter_asset_base_candidates(clean_rel, root_path=root_path, xml_path=xml_path, context=context):
        stem_cand = os.path.splitext(base_cand)[0] if has_ext else base_cand
        if has_ext:
            try_paths = [base_cand]
            for ext in extensions:
                alt_p = stem_cand + ext
                if os.path.normcase(alt_p) != os.path.normcase(base_cand):
                    try_paths.append(alt_p)
        else:
            try_paths = [base_cand + ext for ext in extensions]

        for p in try_paths:
            if os.path.isfile(p):
                return p, None

        if unpack_gz:
            target_dds = stem_cand + ".dds"
            gz_candidates = [
                target_dds + ".gz",
                stem_cand + ".gz",
            ]
            if has_ext and os.path.normcase(base_cand + ".gz") not in [os.path.normcase(g) for g in gz_candidates]:
                gz_candidates.append(base_cand + ".gz")
            for gz_p in gz_candidates:
                if os.path.isfile(gz_p):
                    return target_dds, gz_p

    return None, None


def is_celestialbody_scene(scene):
    if scene is None:
        return False
    if str(scene.get("x4_scene_type", "")).strip().lower() == "sector":
        return False
    cls_attr = str(getattr(scene, "classAttr", "") or scene.get("x4_class_attr", "")).strip().lower()
    if cls_attr == "celestialbody":
        return True
    return str(getattr(scene, "x4_current_macro_class", "")).strip().lower() == "celestialbody"


def is_cluster_scene_context(context):
    if context is None:
        return False
    return is_celestialbody_scene(getattr(context, "scene", None))


def is_galaxy_scene(scene):
    if scene is None:
        return False
    if is_celestialbody_scene(scene):
        return False
    if str(scene.get("x4_scene_type", "")).strip().lower() == "sector":
        return False
    cls_attr = str(getattr(scene, "classAttr", "") or scene.get("x4_class_attr", "")).strip().lower()
    if cls_attr == "galaxy" or str(getattr(scene, "x4_current_macro_class", "")).strip().lower() == "galaxy":
        return True
    if bpy is not None and "X4_Hex_Icon" in bpy.data.meshes:
        for obj in scene.objects:
            if obj.get("x4_type") == "cluster":
                return True
    return False


def is_galaxy_scene_context(context):
    if context is None:
        return False
    return is_galaxy_scene(getattr(context, "scene", None))


def is_sector_scene(scene):
    if scene is None:
        return False
    if is_celestialbody_scene(scene) or is_galaxy_scene(scene):
        return False

    scene_type = str(scene.get("x4_scene_type", "")).strip().lower()
    if scene_type == "sector":
        return True

    macro_cls = str(getattr(scene, "x4_current_macro_class", "")).strip().lower()
    if macro_cls == "sector":
        return True
    if macro_cls and macro_cls != "sector":
        return False

    explicit_cls = str(scene.get("x4_class_attr", "")).strip().lower()
    if explicit_cls == "sector":
        return True
    if explicit_cls and explicit_cls != "sector":
        return False

    for obj in getattr(scene, "objects", ()):
        if obj.get("x4sc_sector_border"):
            return True

    if bpy is not None:
        blend_fp = getattr(bpy.data, "filepath", "") or ""
        if blend_fp:
            stem = os.path.splitext(os.path.basename(blend_fp))[0]
            if _SECTOR_STEM_RE.match(stem):
                return True

    return False


def is_sector_scene_context(context):
    if context is None:
        return False
    return is_sector_scene(getattr(context, "scene", None))


def is_universe_scene_context(context):
    if context is None:
        return False
    scene = getattr(context, "scene", None)
    return is_galaxy_scene(scene) or is_celestialbody_scene(scene) or is_sector_scene(scene)

