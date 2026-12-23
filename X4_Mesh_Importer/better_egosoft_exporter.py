import inspect
import os
import re
import sys
import textwrap
import time
import shutil
import xml.dom
import xml.dom.minidom
import xml.etree.ElementTree as ET
from datetime import datetime
from math import degrees, pow, sqrt
from pathlib import Path

import addon_utils
import bmesh
import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, StringProperty
from bpy.types import Operator
from mathutils import Quaternion, Vector

from . import x4_mod_paths
from . import x4_universe_core as ucore


projectid = "P1"
LightFac = 1.0

_ORIG_EGO_PANEL_DRAW = None
_HOOKED_PANEL_CLS = None

_ORIG_EGO_OP_EXECUTE = None
_HOOKED_OP_CLS = None

_ORIG_DAE35_EXPORT_EGO_ANIM = None
_HOOKED_DAE35_CLS = None

_HOOK_RETRY_COUNT = 0
_SYNCING_TARGET_MOD_PATH = False
_LIB_OBJECT_NAMES_CACHE = {}


def _get_addon_prefs(context=None):
    ctx = context or getattr(bpy, "context", None)
    pkg = __package__.split(".")[0] if __package__ else "X4_Mesh_Importer"
    try:
        addons = getattr(getattr(ctx, "preferences", None), "addons", None)
        if addons and pkg in addons:
            return addons[pkg].preferences
    except Exception:
        pass
    try:
        addons = bpy.context.preferences.addons
        if pkg in addons:
            return addons[pkg].preferences
    except Exception:
        pass
    return None


def is_panel_takeover_enabled(context=None):
    prefs = _get_addon_prefs(context)
    if prefs is None:
        return False
    return bool(getattr(prefs, "use_better_egosoft_exporter", False))


def is_better_exporter_enabled(context=None):
    prefs = _get_addon_prefs(context)
    if prefs is None:
        return False
    if not bool(getattr(prefs, "use_better_egosoft_exporter", False)):
        return False
    return getattr(prefs, "ego_export_mode", "BETTER") == "BETTER"


class EgoHelpers:
    @staticmethod
    def _scene_helpers():
        scn = getattr(bpy.context, "scene", None)
        return getattr(scn, "egohelpers", None) if scn is not None else None

    @staticmethod
    def print(text):
        print(text)

    @staticmethod
    def printVerbose(text):
        eh = EgoHelpers._scene_helpers()
        if eh is not None and bool(getattr(eh, "useVerboseOutput", False)):
            print(text)

    @staticmethod
    def printError(text):
        print(text)

    @staticmethod
    def printInfo(text):
        eh = EgoHelpers._scene_helpers()
        if eh is not None and bool(getattr(eh, "useInfoOutput", False)):
            print(text)

    @staticmethod
    def printDAE(text):
        eh = EgoHelpers._scene_helpers()
        if eh is not None and bool(getattr(eh, "useVerboseDAEOutput", False)):
            print(text)

    @staticmethod
    def getTag(obj, tagname):
        layouts = getattr(bpy, "propertyGroupLayouts", None)
        if not layouts:
            return False
        for groupname, attributeDefinitions in layouts.items():
            t = getattr(obj, groupname, None)
            if t:
                for attributeDefinition in attributeDefinitions:
                    if attributeDefinition.get("name") == tagname:
                        return bool(getattr(t, tagname, False))
        return False

    @staticmethod
    def setTag(obj, tagname):
        layouts = getattr(bpy, "propertyGroupLayouts", None)
        if not layouts:
            return False
        for groupname, attributeDefinitions in layouts.items():
            t = getattr(obj, groupname, None)
            if t:
                for attributeDefinition in attributeDefinitions:
                    if attributeDefinition.get("name") == tagname:
                        setattr(t, tagname, True)
                        return True
        return False

    @staticmethod
    def hasTags(obj):
        layouts = getattr(bpy, "propertyGroupLayouts", None)
        if not layouts:
            return False
        for groupName, attributeDefinitions in layouts.items():
            propertyGroup = getattr(obj, groupName, None)
            if not propertyGroup:
                continue
            for attributeDefinition in attributeDefinitions:
                if getattr(propertyGroup, attributeDefinition["name"], False) is True:
                    return True
        return False


def _is_subpath_of(child_path: str, parent_path: str) -> bool:
    if not child_path or not parent_path:
        return False
    try:
        c_abs = Path(os.path.normcase(os.path.abspath(child_path)))
        p_abs = Path(os.path.normcase(os.path.abspath(parent_path)))
        return c_abs == p_abs or p_abs in c_abs.parents
    except Exception:
        return False


def _resolve_target_path_against_mod(raw_target_path: str, mod_dir: str) -> str:
    raw = (raw_target_path or "").strip()
    if not raw or not mod_dir:
        return ""
    if raw.startswith("//") and getattr(bpy.data, "filepath", ""):
        try:
            raw = bpy.path.abspath(raw)
        except Exception:
            pass
    if os.path.isabs(raw):
        return os.path.normpath(raw)
    return os.path.normpath(os.path.join(mod_dir, raw.lstrip("\\/")))


def _on_target_mod_path_updated(self, context):
    global _SYNCING_TARGET_MOD_PATH
    if _SYNCING_TARGET_MOD_PATH:
        return

    _SYNCING_TARGET_MOD_PATH = True
    try:
        raw = (getattr(self, "x4_ego_target_mod_path", "") or "").strip()
        if not raw:
            return

        norm_mod = x4_mod_paths.normalize_mod_dir(raw)
        if norm_mod and self.x4_ego_target_mod_path != norm_mod:
            self.x4_ego_target_mod_path = norm_mod

        cur_target = (getattr(self, "x4_ego_target_path", "") or "").strip()
        if cur_target and norm_mod:
            resolved = _resolve_target_path_against_mod(cur_target, norm_mod)
            if not _is_subpath_of(resolved, norm_mod):
                self.x4_ego_target_path = ""
    finally:
        _SYNCING_TARGET_MOD_PATH = False


def resolve_scene_deployment_paths(scene):
    if scene is None:
        return "", "", "", ""
    mod_raw = (getattr(scene, "x4_ego_target_mod_path", "") or "").strip()
    if not mod_raw:
        return "", "", "", ""

    mod_dir = x4_mod_paths.normalize_mod_dir(mod_raw)
    if not os.path.isdir(mod_dir):
        return mod_dir, "", "", f"Target Mod directory not found: {mod_dir}"

    target_raw = (getattr(scene, "x4_ego_target_path", "") or "").strip()
    if not target_raw:
        return mod_dir, "", "", "Please select a Target Path inside the Target Mod."

    target_dir = _resolve_target_path_against_mod(target_raw, mod_dir)
    if not _is_subpath_of(target_dir, mod_dir):
        return mod_dir, target_dir, "", "Target Path must be inside the selected Target Mod."

    ext_folder = os.path.basename(mod_dir)
    rel_dir = os.path.relpath(target_dir, mod_dir)
    if rel_dir in (".", ""):
        vfs_dir = f"extensions\\{ext_folder}"
    else:
        rel_clean = rel_dir.replace("/", "\\").strip("\\")
        vfs_dir = f"extensions\\{ext_folder}\\{rel_clean}"

    return mod_dir, target_dir, vfs_dir, ""


class X4_OT_PickEgoExportTargetPath(Operator):
    bl_idname = "x4.pick_ego_export_target_path"
    bl_label = "Select Target Path"
    bl_description = "Choose the destination folder inside the selected Target Mod"
    bl_options = {'INTERNAL'}

    directory: StringProperty(
        name="Target Path",
        description="Destination directory inside the Target Mod",
        subtype='DIR_PATH',
        default="",
    )

    def invoke(self, context, event):
        scene = context.scene
        mod_raw = (getattr(scene, "x4_ego_target_mod_path", "") or "").strip()
        mod_dir = x4_mod_paths.normalize_mod_dir(mod_raw) if mod_raw else ""

        start_dir = ""
        cur_raw = (getattr(scene, "x4_ego_target_path", "") or "").strip()
        if cur_raw and mod_dir:
            resolved_cur = _resolve_target_path_against_mod(cur_raw, mod_dir)
            if _is_subpath_of(resolved_cur, mod_dir):
                probe = resolved_cur
                while probe and not os.path.isdir(probe) and _is_subpath_of(probe, mod_dir):
                    parent = os.path.dirname(probe)
                    if parent == probe:
                        break
                    probe = parent
                if probe and os.path.isdir(probe):
                    start_dir = probe

        if not start_dir and mod_dir and os.path.isdir(mod_dir):
            start_dir = mod_dir

        if start_dir:
            self.directory = os.path.join(os.path.normpath(start_dir), "")

        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        picked = (self.directory or "").strip()
        if not picked:
            return {'CANCELLED'}
        if picked.startswith("//") and getattr(bpy.data, "filepath", ""):
            picked = bpy.path.abspath(picked)
        norm_picked = os.path.normpath(picked)

        scene = context.scene
        mod_raw = (getattr(scene, "x4_ego_target_mod_path", "") or "").strip()
        mod_dir = x4_mod_paths.normalize_mod_dir(mod_raw) if mod_raw else ""
        if mod_dir and not _is_subpath_of(norm_picked, mod_dir):
            self.report({'WARNING'}, f"Selected folder is outside Target Mod '{os.path.basename(mod_dir)}'.")
        scene.x4_ego_target_path = norm_picked
        return {'FINISHED'}


def _resolve_converter_data_dir(blend_filepath: str, context=None) -> str:
    if not blend_filepath:
        return ""
    norm_fp = os.path.normpath(os.path.abspath(blend_filepath))
    blend_dir = os.path.dirname(norm_fp)

    prefs = _get_addon_prefs(context)
    custom_data_root = ""
    if prefs is not None:
        raw_pref = (getattr(prefs, "p1_data_path", "") or "").strip()
        if raw_pref:
            cand = x4_mod_paths.normalize_mod_dir(raw_pref)
            if os.path.isdir(cand):
                custom_data_root = cand

    parts = Path(blend_dir).parts
    assets_idx = -1
    for i, part in enumerate(parts):
        if "[assets]" in part.lower():
            assets_idx = i
            break

    if assets_idx != -1:
        rel_sub = Path(*parts[assets_idx + 1 :]) if (assets_idx + 1) < len(parts) else Path()
        if custom_data_root:
            return os.path.normpath(str(Path(custom_data_root) / rel_sub))
        data_folder_name = re.sub(r"\[assets\]", "[data]", parts[assets_idx], flags=re.IGNORECASE)
        data_root = Path(*parts[:assets_idx]) / data_folder_name
        return os.path.normpath(str(data_root / rel_sub))

    if custom_data_root:
        return custom_data_root
    return os.path.normpath(str(Path(blend_dir).parent / "p1[data]"))


def _extract_component_name_from_blend(blend_filepath: str) -> str:
    base = os.path.basename(blend_filepath)
    ind = base.find(".")
    comp_name = base[:ind] if ind != -1 else base
    m_ind = comp_name.rfind("_macro")
    if m_ind != -1:
        comp_name = comp_name[:m_ind]
    return comp_name


def _snapshot_converter_timestamps(conv_dir: str, comp_name: str) -> dict:
    xml_fp = os.path.join(conv_dir, f"{comp_name}.xml")
    ani_fp = os.path.join(conv_dir, f"{comp_name}_data.ani")
    data_dir = os.path.join(conv_dir, f"{comp_name}_data")

    def _mtime(p):
        try:
            return os.path.getmtime(p) if os.path.exists(p) else 0.0
        except OSError:
            return 0.0

    max_data_mt = 0.0
    if os.path.isdir(data_dir):
        try:
            for fn in os.listdir(data_dir):
                max_data_mt = max(max_data_mt, _mtime(os.path.join(data_dir, fn)))
        except OSError:
            pass

    return {
        "xml_fp": xml_fp,
        "ani_fp": ani_fp,
        "data_dir": data_dir,
        "xml_mtime": _mtime(xml_fp),
        "ani_mtime": _mtime(ani_fp),
        "data_mtime": max_data_mt,
    }


def _xml_file_is_complete(xml_fp: str) -> bool:
    if not os.path.isfile(xml_fp):
        return False
    try:
        sz = os.path.getsize(xml_fp)
        if sz < 60:
            return False
        with open(xml_fp, "rb") as fp:
            fp.seek(max(0, sz - 200))
            tail = fp.read().decode("utf-8", errors="ignore")
        return "</components>" in tail or "</component>" in tail
    except OSError:
        return False


def _wait_for_xuconverter_completion(
    snap: dict,
    dae_exported: bool,
    dae_start_time: float,
    startup_timeout: float = 18.0,
    max_total_timeout: float = 240.0,
    settle_seconds: float = 0.9,
):
    xml_fp = snap["xml_fp"]
    ani_fp = snap["ani_fp"]
    data_dir = snap["data_dir"]
    pre_xml_mt = snap["xml_mtime"]
    pre_ani_mt = snap["ani_mtime"]

    t0 = time.time()
    saw_any_activity = False
    last_change_ts = t0
    last_sig = None

    while True:
        now = time.time()
        elapsed = now - t0

        xml_mt = 0.0
        ani_mt = 0.0
        ani_sz = 0
        try:
            if os.path.isfile(xml_fp):
                xml_mt = os.path.getmtime(xml_fp)
        except OSError:
            pass
        try:
            if os.path.isfile(ani_fp):
                ani_mt = os.path.getmtime(ani_fp)
                ani_sz = os.path.getsize(ani_fp)
        except OSError:
            pass

        data_files_sig = []
        if os.path.isdir(data_dir):
            try:
                for fn in sorted(os.listdir(data_dir)):
                    fp = os.path.join(data_dir, fn)
                    if os.path.isfile(fp):
                        st = os.stat(fp)
                        data_files_sig.append((fn, st.st_mtime, st.st_size))
            except OSError:
                pass

        xml_updated = xml_mt > pre_xml_mt
        ani_updated = ani_mt > pre_ani_mt and ani_mt >= (dae_start_time - 1.0) and ani_sz >= 16
        any_new_data = any(mt >= (dae_start_time - 1.0) for _, mt, _ in data_files_sig)

        if xml_updated or ani_updated or any_new_data:
            saw_any_activity = True

        cur_sig = (xml_mt, ani_mt, ani_sz, tuple(data_files_sig))
        if cur_sig != last_sig:
            last_sig = cur_sig
            last_change_ts = now

        xml_ready = xml_updated and _xml_file_is_complete(xml_fp)
        dae_ready = (not dae_exported) or ani_updated

        if xml_ready and dae_ready and (now - last_change_ts) >= settle_seconds:
            return True, ""

        if not saw_any_activity and elapsed >= startup_timeout:
            return (
                False,
                f"Timeout waiting for P1 Converter in '{os.path.dirname(xml_fp)}'. Is 'P1 Converter LOCAL' (XUConverter.exe) running?",
            )

        if elapsed >= max_total_timeout:
            return False, f"Converter timeout after {int(max_total_timeout)}s while converting '{os.path.basename(xml_fp)}'."

        time.sleep(0.25)


_SOURCE_GEOM_ATTR_RE = re.compile(r'(<source\b[^>]*?\bgeometry\s*=\s*")([^"]*)(")', re.IGNORECASE)


def _patch_xml_source_geometry(src_xml_fp: str, dst_xml_fp: str, vfs_geometry_path: str):
    with open(src_xml_fp, "rb") as fp:
        raw_bytes = fp.read()

    text = raw_bytes.decode("utf-8", errors="replace")
    norm_geom = vfs_geometry_path.replace("/", "\\")

    if _SOURCE_GEOM_ATTR_RE.search(text):
        patched = _SOURCE_GEOM_ATTR_RE.sub(
            lambda m: f'{m.group(1)}{norm_geom}{m.group(3)}',
            text,
            count=1,
        )
    else:
        comp_m = re.search(r"(<component\b[^>]*>)", text, flags=re.IGNORECASE)
        if comp_m:
            ins_pos = comp_m.end()
            patched = f'{text[:ins_pos]}\n    <source geometry="{norm_geom}" />{text[ins_pos:]}'
        else:
            patched = text

    os.makedirs(os.path.dirname(dst_xml_fp), exist_ok=True)
    with open(dst_xml_fp, "wb") as fp:
        fp.write(patched.encode("utf-8"))


def _upsert_mod_index_entry(index_xml_path: str, entry_name: str, entry_value: str) -> str:
    norm_val = entry_value.replace("/", "\\")
    os.makedirs(os.path.dirname(index_xml_path), exist_ok=True)

    if not os.path.isfile(index_xml_path):
        content = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<diff>\n'
            '\t<add sel="/index">\n'
            f'\t\t<entry name="{entry_name}" value="{norm_val}" />\n'
            '\t</add>\n'
            '</diff>\n'
        )
        with open(index_xml_path, "wb") as fp:
            fp.write(content.encode("utf-8"))
        return "added"

    with open(index_xml_path, "rb") as fp:
        raw = fp.read()
    text = raw.decode("utf-8", errors="replace")
    nl = "\r\n" if "\r\n" in text else "\n"

    entry_pat = re.compile(
        r'(<entry\b[^>]*?\bname\s*=\s*["\']'
        + re.escape(entry_name)
        + r'["\'][^>]*?>)',
        re.IGNORECASE,
    )

    comment_spans = [(m.start(), m.end()) for m in re.finditer(r"<!--[\s\S]*?-->", text)]

    def _in_comment(pos: int) -> bool:
        return any(s <= pos < e for s, e in comment_spans)

    for m in entry_pat.finditer(text):
        if _in_comment(m.start()):
            continue
        tag_str = m.group(1)
        val_m = re.search(r'(\bvalue\s*=\s*["\'])([^"\']*)(["\'])', tag_str, flags=re.IGNORECASE)
        if val_m:
            old_val = val_m.group(2).replace("/", "\\")
            if old_val.lower() == norm_val.lower() and old_val == norm_val:
                return "unchanged"
            new_tag = tag_str[: val_m.start(2)] + norm_val + tag_str[val_m.end(2) :]
            new_text = text[: m.start(1)] + new_tag + text[m.end(1) :]
            with open(index_xml_path, "wb") as fp:
                fp.write(new_text.encode("utf-8"))
            return "updated"

    indent = "\t\t"
    existing_indent_m = re.search(r"^([ \t]*)<entry\b", text, flags=re.IGNORECASE | re.MULTILINE)
    if existing_indent_m:
        indent = existing_indent_m.group(1)

    new_line = f'{indent}<entry name="{entry_name}" value="{norm_val}" />{nl}'

    close_add_m = None
    for cm in re.finditer(r"^[ \t]*</add\s*>", text, flags=re.IGNORECASE | re.MULTILINE):
        if not _in_comment(cm.start()):
            close_add_m = cm
    if close_add_m is not None:
        ins = close_add_m.start()
        new_text = text[:ins] + new_line + text[ins:]
        with open(index_xml_path, "wb") as fp:
            fp.write(new_text.encode("utf-8"))
        return "added"

    close_idx_m = None
    for cm in re.finditer(r"^[ \t]*</index\s*>", text, flags=re.IGNORECASE | re.MULTILINE):
        if not _in_comment(cm.start()):
            close_idx_m = cm
    if close_idx_m is not None:
        ins = close_idx_m.start()
        new_text = text[:ins] + new_line + text[ins:]
        with open(index_xml_path, "wb") as fp:
            fp.write(new_text.encode("utf-8"))
        return "added"

    tree = ucore._parse_xml_preserving_comments(index_xml_path)
    root = tree.getroot()
    if root.tag.lower() == "diff":
        cont = next((ch for ch in root if ucore._is_xml_elem(ch) and ch.tag.lower() == "add"), None)
        if cont is None:
            cont = ET.SubElement(root, "add", {"sel": "/index"})
    else:
        cont = root
    ET.SubElement(cont, "entry", {"name": entry_name, "value": norm_val})
    ucore._write_xml_file(root, index_xml_path)
    return "added"


def _ensure_dummy_macro_xml_file(macro_xml_path: str, macro_name: str, component_name: str, class_attr: str) -> str:
    if os.path.isfile(macro_xml_path):
        return "exists"

    eff_class = "positional" if class_attr == "part" else (class_attr or "positional")
    os.makedirs(os.path.dirname(macro_xml_path), exist_ok=True)
    xml_content = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<macros>\n'
        f'  <macro name="{macro_name}" class="{eff_class}">\n'
        f'    <component ref="{component_name}" />\n'
        '    <properties>\n'
        '      <identification unique="0" />\n'
        '    </properties>\n'
        '  </macro>\n'
        '</macros>\n'
    )
    with open(macro_xml_path, "wb") as fp:
        fp.write(xml_content.encode("utf-8"))
    return "created"


def _deploy_converted_assets_to_mod(snap: dict, deploy_cfg: dict) -> tuple:
    comp_name = deploy_cfg["component_name"]
    mod_dir = deploy_cfg["mod_dir"]
    target_dir = deploy_cfg["target_dir"]
    vfs_dir = deploy_cfg["vfs_dir"]
    class_attr = deploy_cfg["class_attr"]

    src_xml = snap["xml_fp"]
    src_ani = snap["ani_fp"]
    src_data_dir = snap["data_dir"]

    if not os.path.isfile(src_xml):
        return False, f"Converted XML not found at '{src_xml}'."

    os.makedirs(target_dir, exist_ok=True)

    keep_comp_and_ani = bool(deploy_cfg.get("keep_component_and_ani", False))
    dst_xml = os.path.join(target_dir, f"{comp_name}.xml")
    dst_ani = os.path.join(target_dir, f"{comp_name}_data.ani")
    xml_existed_before = os.path.isfile(dst_xml)
    ani_existed_before = os.path.isfile(dst_ani)

    copied_items = []
    if keep_comp_and_ani and xml_existed_before:
        copied_items.append(f"{comp_name}.xml (kept)")
    else:
        vfs_geom = f"{vfs_dir}\\{comp_name}_data"
        _patch_xml_source_geometry(src_xml, dst_xml, vfs_geom)
        copied_items.append(f"{comp_name}.xml")

    if os.path.isdir(src_data_dir):
        dst_data_dir = os.path.join(target_dir, f"{comp_name}_data")
        src_norm = os.path.normcase(os.path.abspath(src_data_dir))
        dst_norm = os.path.normcase(os.path.abspath(dst_data_dir))
        if src_norm != dst_norm:
            if os.path.isdir(dst_data_dir):
                shutil.rmtree(dst_data_dir)
            os.makedirs(dst_data_dir, exist_ok=True)
            file_count = 0
            for fn in os.listdir(src_data_dir):
                s_fp = os.path.join(src_data_dir, fn)
                if os.path.isfile(s_fp) and not fn.lower().endswith(".dae"):
                    shutil.copy2(s_fp, os.path.join(dst_data_dir, fn))
                    file_count += 1
            copied_items.append(f"{comp_name}_data ({file_count} files)")

    if keep_comp_and_ani and (ani_existed_before or xml_existed_before):
        if ani_existed_before:
            copied_items.append(f"{comp_name}_data.ani (kept)")
    elif os.path.isfile(src_ani):
        if os.path.normcase(os.path.abspath(src_ani)) != os.path.normcase(os.path.abspath(dst_ani)):
            shutil.copy2(src_ani, dst_ani)
        copied_items.append(f"{comp_name}_data.ani")

    index_notes = []

    if deploy_cfg.get("add_components_entry"):
        comp_idx_fp = os.path.join(mod_dir, "index", "components.xml")
        comp_vfs_val = f"{vfs_dir}\\{comp_name}"
        st = _upsert_mod_index_entry(comp_idx_fp, comp_name, comp_vfs_val)
        index_notes.append(f"components.xml ({st})")

    macro_name = f"{comp_name}_macro"
    if os.path.basename(target_dir).lower() == "macros":
        macro_vfs_val = f"{vfs_dir}\\{macro_name}"
        macro_xml_fp = os.path.join(target_dir, f"{macro_name}.xml")
    else:
        macro_vfs_val = f"{vfs_dir}\\macros\\{macro_name}"
        macro_xml_fp = os.path.join(target_dir, "macros", f"{macro_name}.xml")

    if deploy_cfg.get("add_macros_entry"):
        macro_idx_fp = os.path.join(mod_dir, "index", "macros.xml")
        st = _upsert_mod_index_entry(macro_idx_fp, macro_name, macro_vfs_val)
        index_notes.append(f"macros.xml ({st})")

    if deploy_cfg.get("create_dummy_macro_file"):
        st = _ensure_dummy_macro_xml_file(macro_xml_fp, macro_name, comp_name, class_attr)
        index_notes.append(f"{macro_name}.xml ({st})")

    extra = f" | {', '.join(index_notes)}" if index_notes else ""
    summary = f"Deployed {', '.join(copied_items)} -> {vfs_dir}{extra}"
    EgoHelpers.print(f"BETTER EXPORTER: {summary}")
    return True, summary


def getSpaces(level=0, hierarchyLine=False):
    spaces = " "
    if level != 0:
        for _ in range(level - 1):
            spaces += "  "
        spaces += "|" if hierarchyLine else " "
    else:
        spaces = ""
    return spaces


def getRealName(name):
    ind = name.find(".")
    return name[:ind] if ind != -1 else name


def convert_to_string(obj, fmt="", epsilon=1e-10):
    if fmt == "":
        fmt = ".7g"
    num = float(obj)
    if abs(num) < epsilon:
        num = 0.0
    if num.is_integer():
        return format(int(num), "d")
    return format(num, fmt)


def add_space_after_last_attribute(xml_string):
    return re.sub(r"/>", r" />", xml_string.decode(encoding="UTF-8")).encode(encoding="utf-8")


def AddOffsetInfoXML(xmlnode, oPos, oRot):
    doc = xmlnode.ownerDocument
    testQ = Quaternion()
    if oPos.length > 0.0 or oRot != testQ:
        offset_node = doc.createElement("offset")
        xmlnode.appendChild(offset_node)
        if oPos.length > 0.0:
            pos_node = doc.createElement("position")
            pos_node.setAttribute("x", convert_to_string(oPos.x))
            pos_node.setAttribute("y", convert_to_string(oPos.z))
            pos_node.setAttribute("z", convert_to_string(oPos.y))
            offset_node.appendChild(pos_node)
        if oRot != testQ:
            rot_node = doc.createElement("quaternion")
            rot_node.setAttribute("qx", convert_to_string(oRot.x))
            rot_node.setAttribute("qy", convert_to_string(oRot.z))
            rot_node.setAttribute("qz", convert_to_string(oRot.y))
            rot_node.setAttribute("qw", convert_to_string(-oRot.w))
            offset_node.appendChild(rot_node)


def AddStandardEmitterInfo(xmlnode, listname, nodename, name, emitter_type, offsetPos, offsetRot):
    if xmlnode is not None:
        doc = xmlnode.ownerDocument
        emitters_node = xmlnode.getElementsByTagName(listname)
        if not emitters_node:
            emitters_node = doc.createElement(listname)
            xmlnode.appendChild(emitters_node)
        else:
            emitters_node = emitters_node[0]

        emitter_node = doc.createElement(nodename)
        emitter_node.setAttribute("name", str(name))
        emitter_node.setAttribute("type", str(emitter_type))
        emitters_node.appendChild(emitter_node)
        AddOffsetInfoXML(emitter_node, offsetPos, offsetRot)


def createCommaList(raw_list, animname):
    stringlist = ""
    for t in raw_list.split("|"):
        if t != "":
            u = t.split("#")
            if len(u) >= 2 and u[0] == animname:
                stringlist = stringlist + u[1] + ","
    return stringlist


def _parse_uv_channel_int(uvlayer_str: str) -> int:
    if not uvlayer_str:
        return 1
    low = uvlayer_str.lower()
    if "uv" in low:
        parts = low.split("uv", 1)
        tail = parts[1].strip(" _-")
        if tail.isdigit():
            return int(tail)
    m = re.search(r"(\d+)$", uvlayer_str)
    if m:
        return max(1, int(m.group(1)))
    return 1


def _resolve_uv_property_name(fc) -> str:
    if "offset" in fc.data_path:
        return "u_offset" if fc.array_index == 0 else "v_offset"
    if "scale" in fc.data_path:
        return "u_tile" if fc.array_index == 0 else "v_tile"
    if "rotation" in fc.data_path:
        return "rotation_angle"
    return ""


def _export_uv_fcurve_to_xml(doc, xmlnode, fc, object_ref):
    temp = fc.data_path.split('"')
    if len(temp) <= 2:
        return
    modname = temp[1]
    if modname not in object_ref.modifiers or "UVWarp" not in modname:
        return

    propertyname = _resolve_uv_property_name(fc)
    if not propertyname:
        EgoHelpers.printError("unknown uv animation property name! " + fc.data_path)
        return

    uvlayer = object_ref.modifiers[modname].uv_layer
    uvlayerint = _parse_uv_channel_int(uvlayer)
    EgoHelpers.printVerbose(f"{modname} -> {uvlayer} (channel {uvlayerint})")

    if xmlnode is None or doc is None:
        return

    parts_node = xmlnode.getElementsByTagName("parts")
    if not parts_node:
        return
    part_nodes = parts_node[0].getElementsByTagName("part")
    if not part_nodes:
        return
    part_node = part_nodes[0]

    uvanims_list = part_node.getElementsByTagName("uv_animations")
    if not uvanims_list:
        uvanims_node = doc.createElement("uv_animations")
        part_node.appendChild(uvanims_node)
    else:
        uvanims_node = uvanims_list[0]

    uvanimation_node = None
    for node in uvanims_node.getElementsByTagName("uv_animation"):
        if node.getAttribute("mapchannel") == str(uvlayerint):
            uvanimation_node = node
            break
    if uvanimation_node is None:
        uvanimation_node = doc.createElement("uv_animation")
        uvanimation_node.setAttribute("mapchannel", str(uvlayerint))
        uvanims_node.appendChild(uvanimation_node)

    interpolationMode = "linear_float"
    uvproperty_node = None
    for node in uvanimation_node.getElementsByTagName("uv_property"):
        if node.getAttribute("name") == propertyname:
            uvproperty_node = node
            break
    if uvproperty_node is None:
        uvproperty_node = doc.createElement("uv_property")
        uvproperty_node.setAttribute("name", propertyname)
        uvproperty_node.setAttribute("controller", interpolationMode)
        uvanimation_node.appendChild(uvproperty_node)

    existing_frames = {
        k.getAttribute("frame") for k in uvproperty_node.getElementsByTagName("key")
    }
    for key in fc.keyframe_points:
        frame_str = convert_to_string(key.co[0])
        EgoHelpers.printVerbose(f"{propertyname} frame:{key.co[0]} value:{key.co[1]}")
        if frame_str in existing_frames:
            continue
        existing_frames.add(frame_str)

        uvkey_node = doc.createElement("key")
        uvkey_node.setAttribute("frame", frame_str)
        if propertyname == "u_offset":
            uvkey_node.setAttribute("value", convert_to_string(key.co[1]))
        elif propertyname == "v_offset":
            uvkey_node.setAttribute("value", convert_to_string(-key.co[1]))
        elif propertyname == "rotation_angle":
            uvkey_node.setAttribute("value", convert_to_string(degrees(key.co[1])))
        else:
            uvkey_node.setAttribute("value", convert_to_string(key.co[1]))
        uvproperty_node.appendChild(uvkey_node)


def exportAnimationData(ID, object, level, xmlnode=None):
    spaces = getSpaces(level, True)
    if object.data and object.data.library is not None:
        return True

    if object.animation_data:
        if object.animation_data.nla_tracks and len(object.animation_data.nla_tracks) > 0:
            EgoHelpers.printInfo("exporting" + spaces + " animations for " + object.name)

            needToCheckUVs = any("UVWarp" in mod.name for mod in object.modifiers)
            if needToCheckUVs:
                EgoHelpers.printInfo("exporting" + spaces + "  uv animations for " + object.name)

            for track in object.animation_data.nla_tracks:
                trackname = track.name
                for strip in track.strips:
                    actionname = strip.name.split(".")[0]
                    EgoHelpers.printInfo("exporting" + spaces + "  animation " + trackname + "." + actionname)

                    lookupname = (trackname + "_" + actionname) if trackname != "generic" else actionname
                    starteffect = 0
                    startsound = 0
                    soundlist = ""
                    effectlist = ""

                    defname = "generic_" + lookupname if trackname == "generic" else "" + lookupname

                    if getattr(object, "soundstartanims", None) and ("|" + defname + "|") in object.soundstartanims:
                        startsound = 1
                        EgoHelpers.printVerbose("adding startsound")
                        if getattr(object, "soundstartlist", ""):
                            soundlist = createCommaList(object.soundstartlist, defname)
                            EgoHelpers.printVerbose("sounds " + soundlist)

                    if getattr(object, "effectstartanims", None) and ("|" + defname + "|") in object.effectstartanims:
                        starteffect = 1
                        EgoHelpers.printVerbose("adding starteffect")
                        if getattr(object, "effectstartlist", ""):
                            effectlist = createCommaList(object.effectstartlist, defname)
                            EgoHelpers.printVerbose("effects " + effectlist)

                    doc = xmlnode.ownerDocument if xmlnode is not None else None
                    if xmlnode is not None:
                        animations_node = xmlnode.getElementsByTagName("animations")
                        parts_node = xmlnode.getElementsByTagName("parts")
                        if parts_node:
                            parts_node = parts_node[0]
                        if not animations_node:
                            animations_node = doc.createElement("animations")
                            if parts_node:
                                xmlnode.insertBefore(animations_node, parts_node)
                            else:
                                xmlnode.appendChild(animations_node)
                        else:
                            animations_node = animations_node[0]

                        animation_node = doc.createElement("animation")
                        animation_node.setAttribute("name", lookupname)
                        animation_node.setAttribute("start", convert_to_string(strip.frame_start))
                        animation_node.setAttribute("end", convert_to_string(strip.frame_end))

                        if startsound > 0:
                            animation_node.setAttribute("startsound", str(startsound))
                            if soundlist != "":
                                sounds_node = doc.createElement("sounds")
                                animation_node.appendChild(sounds_node)
                                for s in soundlist.split(","):
                                    if s != "" and s != ",":
                                        sound_node = doc.createElement("sound")
                                        sound_node.setAttribute("ref", s)
                                        sounds_node.appendChild(sound_node)

                        if starteffect > 0:
                            animation_node.setAttribute("starteffect", str(starteffect))
                            if effectlist != "":
                                effects_node = doc.createElement("effects")
                                animation_node.appendChild(effects_node)
                                for s in effectlist.split(","):
                                    if s != "" and s != ",":
                                        effect_node = doc.createElement("effect")
                                        effect_node.setAttribute("ref", s)
                                        effects_node.appendChild(effect_node)

                        animations_node.appendChild(animation_node)

                    if needToCheckUVs and strip.action:
                        EgoHelpers.printVerbose("checking for UV anim...")
                        for fc in strip.action.fcurves:
                            _export_uv_fcurve_to_xml(doc, xmlnode, fc, object)
        else:
            if (
                object.animation_data.action
                and object.animation_data.action.fcurves
                and len(object.animation_data.action.fcurves) > 0
            ):
                needToCheckUVs = any("UVWarp" in mod.name for mod in object.modifiers)
                if needToCheckUVs:
                    EgoHelpers.printInfo("exporting" + spaces + "  uv animations for " + object.name)
                    doc = xmlnode.ownerDocument if xmlnode is not None else None
                    for fc in object.animation_data.action.fcurves:
                        _export_uv_fcurve_to_xml(doc, xmlnode, fc, object)

    return True


def VisibleDistance(light):
    remainingWattage = 0.01
    lightdistance = 1.0
    if light.data.energy > 0.0:
        lightdistance = pow(1.0 / (remainingWattage / light.data.energy), 0.5)
    return lightdistance


def _compute_x4_light_intensity_35(light_obj) -> float:
    energy = float(getattr(light_obj.data, "energy", 0.0) or 0.0)
    if energy <= 0.0:
        return 0.0
    tempDist = VisibleDistance(light_obj)
    distance = tempDist
    cutoff = float(getattr(light_obj.data, "cutoff_distance", 1.0) or 1.0)
    if cutoff < tempDist:
        distance = max(1e-6, cutoff)
    return pow((energy * 1.25) / (distance * distance), 0.25)


def getLightColorStrength(inLight):
    fff = 1.0 / 2.2
    lcolor_r = round(pow(max(0.0, inLight.data.color.r), fff) * 255.0)
    lcolor_g = round(pow(max(0.0, inLight.data.color.g), fff) * 255.0)
    lcolor_b = round(pow(max(0.0, inLight.data.color.b), fff) * 255.0)
    lInt = _compute_x4_light_intensity_35(inLight)
    return lcolor_r, lcolor_g, lcolor_b, lInt


def _resolve_light_extra_attrs(light_obj):
    cutoff = float(getattr(light_obj.data, "cutoff_distance", 0.0) or 0.0)

    shadow_range = cutoff
    if "x4_shadowrange" in light_obj:
        raw_sr = str(light_obj["x4_shadowrange"]).strip()
        if raw_sr:
            try:
                shadow_range = float(raw_sr)
            except ValueError:
                shadow_range = cutoff

    light_effect = 1
    if "x4_lighteffect" in light_obj:
        try:
            light_effect = int(float(light_obj["x4_lighteffect"]))
        except (ValueError, TypeError):
            light_effect = 1

    lens_effect = "none"
    if "x4_lenseffect" in light_obj:
        raw_le = str(light_obj["x4_lenseffect"] or "").strip()
        if raw_le:
            lens_effect = raw_le

    trigger_val = 0
    if "x4_trigger" in light_obj:
        try:
            trigger_val = int(float(light_obj["x4_trigger"]))
        except (ValueError, TypeError):
            trigger_val = 1 if lens_effect.lower() != "none" else 0
    elif lens_effect.lower() != "none":
        trigger_val = 1

    return shadow_range, light_effect, lens_effect, trigger_val


def exportLightAnimationXML(object, xmlnode, level):
    spaces = getSpaces(level, True)
    if xmlnode is not None:
        doc = xmlnode.ownerDocument
    else:
        return True

    def _map_light_fcurve_prop(valname: str) -> str:
        if "color" in valname:
            return "color"
        if "size_y" in valname:
            return "size_y"
        if "size" in valname:
            return "size_x"
        if "energy" in valname:
            return "intensity"
        if "cutoff_distance" in valname:
            return "range"
        if "spot_size" in valname:
            return "spotangle"
        return ""

    if (
        object.data.animation_data
        and object.data.animation_data.action
        and object.animation_data
        and object.animation_data.nla_tracks
        and len(object.animation_data.nla_tracks) > 0
    ):
        EgoHelpers.printInfo("exporting" + spaces + " animations for " + object.name)

        lightanimations_node = xmlnode.getElementsByTagName("lightanimations")
        if not lightanimations_node:
            lightanimations_node = doc.createElement("lightanimations")
            xmlnode.appendChild(lightanimations_node)
        else:
            lightanimations_node = lightanimations_node[0]

        for track in object.animation_data.nla_tracks:
            trackname = track.name
            for strip in track.strips:
                actionname = strip.name.split(".")[0]
                lookupname = (trackname + "_" + actionname) if trackname != "generic" else actionname

                animations_node = xmlnode.getElementsByTagName("animations")
                if not animations_node:
                    animations_node = doc.createElement("animations")
                    xmlnode.appendChild(animations_node)
                else:
                    animations_node = animations_node[0]

                animation_node = doc.createElement("animation")
                animations_node.appendChild(animation_node)
                animation_node.setAttribute("name", lookupname)
                animation_node.setAttribute("start", str(int(strip.frame_start)))
                animation_node.setAttribute("end", str(int(strip.frame_end)))

                for f in object.data.animation_data.action.fcurves:
                    valname = f.data_path
                    propertyname = _map_light_fcurve_prop(valname)
                    if not propertyname:
                        EgoHelpers.printError("unknown light animation property name!" + f.data_path)
                        continue

                    lnode = None
                    for k in lightanimations_node.getElementsByTagName("lightanimation"):
                        if k.getAttribute("name") == propertyname:
                            lnode = k
                            break
                    if lnode is None:
                        lnode = doc.createElement("lightanimation")
                        lightanimations_node.appendChild(lnode)
                        lnode.setAttribute("name", propertyname)
                        lnode.setAttribute("controller", "linear_float")

                    for kp in f.keyframe_points:
                        fr = int(kp.co[0])
                        if strip.frame_start <= fr <= strip.frame_end:
                            bpy.context.scene.frame_set(fr)
                            val = getattr(object.data, valname)
                            if propertyname == "color":
                                fff = 1.0 / 2.2
                                cr = round(pow(max(0.0, val.r), fff) * 255)
                                cg = round(pow(max(0.0, val.g), fff) * 255)
                                cb = round(pow(max(0.0, val.b), fff) * 255)
                            elif valname == "energy":
                                val = _compute_x4_light_intensity_35(object)

                            keyfound = any(
                                existing.getAttribute("frame") == str(fr)
                                for existing in lnode.getElementsByTagName("key")
                            )
                            if not keyfound:
                                key_node = doc.createElement("key")
                                lnode.appendChild(key_node)
                                key_node.setAttribute("frame", str(fr))
                                if propertyname == "color":
                                    key_node.setAttribute("r", str(cr))
                                    key_node.setAttribute("g", str(cg))
                                    key_node.setAttribute("b", str(cb))
                                else:
                                    key_node.setAttribute("value", str(val))

    elif object.data.animation_data and object.data.animation_data.action:
        EgoHelpers.printInfo("exporting" + spaces + " keys for " + object.name)

        lightanimations_node = xmlnode.getElementsByTagName("lightanimations")
        if not lightanimations_node:
            lightanimations_node = doc.createElement("lightanimations")
            xmlnode.appendChild(lightanimations_node)
        else:
            lightanimations_node = lightanimations_node[0]

        for f in object.data.animation_data.action.fcurves:
            valname = f.data_path
            propertyname = _map_light_fcurve_prop(valname)
            if not propertyname:
                EgoHelpers.printError("unknown light animation property name!" + f.data_path)
                continue

            lnode = None
            for k in lightanimations_node.getElementsByTagName("lightanimation"):
                if k.getAttribute("name") == propertyname:
                    lnode = k
                    break
            if lnode is None:
                lnode = doc.createElement("lightanimation")
                lightanimations_node.appendChild(lnode)
                lnode.setAttribute("name", propertyname)
                lnode.setAttribute("controller", "linear_float")

            for kp in f.keyframe_points:
                fr = int(kp.co[0])
                bpy.context.scene.frame_set(fr)
                val = getattr(object.data, valname)
                if propertyname == "color":
                    fff = 1.0 / 2.2
                    cr = round(pow(max(0.0, val.r), fff) * 255)
                    cg = round(pow(max(0.0, val.g), fff) * 255)
                    cb = round(pow(max(0.0, val.b), fff) * 255)
                elif valname == "energy":
                    val = _compute_x4_light_intensity_35(object)

                keyfound = any(
                    existing.getAttribute("frame") == str(fr)
                    for existing in lnode.getElementsByTagName("key")
                )
                if not keyfound:
                    key_node = doc.createElement("key")
                    lnode.appendChild(key_node)
                    key_node.setAttribute("frame", str(fr))
                    if propertyname == "color":
                        key_node.setAttribute("r", str(cr))
                        key_node.setAttribute("g", str(cg))
                        key_node.setAttribute("b", str(cb))
                    else:
                        key_node.setAttribute("value", str(val))

    bpy.context.scene.frame_set(0)
    return True


def AddStandardLightToXML(xmlnode, nodename, objectname, offsetPos, offsetRot, fieldvalues):
    if xmlnode is not None:
        doc = xmlnode.ownerDocument
        lights_node = xmlnode.getElementsByTagName("lights")
        if not lights_node:
            lights_node = doc.createElement("lights")
            uvanimsnode = xmlnode.getElementsByTagName("uv_animations")
            if uvanimsnode:
                xmlnode.insertBefore(lights_node, uvanimsnode[0])
            else:
                xmlnode.appendChild(lights_node)
        else:
            lights_node = lights_node[0]

        light_node = doc.createElement(nodename)
        light_node.setAttribute("name", str(objectname))

        if nodename == "spot":
            light_node.setAttribute("angle", str(fieldvalues[21]))
            light_node.setAttribute("gradientindex", str(fieldvalues[23]))
        elif nodename == "arealight":
            light_node.setAttribute("areax", convert_to_string(fieldvalues[18]))
            light_node.setAttribute("areay", convert_to_string(fieldvalues[19]))
            light_node.setAttribute("radius", convert_to_string(fieldvalues[20]))
            light_node.setAttribute("spotattenuation", convert_to_string(fieldvalues[21]))
        elif nodename == "box":
            size_node = doc.createElement("size")
            size_node.setAttribute("x", convert_to_string(fieldvalues[18]))
            size_node.setAttribute("y", convert_to_string(fieldvalues[19]))
            size_node.setAttribute("z", convert_to_string(fieldvalues[20]))
            light_node.appendChild(size_node)

        light_node.setAttribute("shadow", str(int(fieldvalues[8])))
        light_node.setAttribute("r", str(fieldvalues[9]))
        light_node.setAttribute("g", str(fieldvalues[10]))
        light_node.setAttribute("b", str(fieldvalues[11]))

        light_node.setAttribute("intensity", convert_to_string(fieldvalues[17]))
        light_node.setAttribute("specularintensity", convert_to_string(fieldvalues[22]))

        light_node.setAttribute("range", convert_to_string(fieldvalues[12]))
        light_node.setAttribute("shadowrange", convert_to_string(fieldvalues[13]))

        light_node.setAttribute("lighteffect", str(fieldvalues[14]))
        light_node.setAttribute("lenseffect", str(fieldvalues[15]))
        light_node.setAttribute("trigger", str(fieldvalues[16]))

        sibnames = []
        if nodename == "omni":
            sibnames = ["box", "spot", "arealight"]
        elif nodename == "box":
            sibnames = ["spot", "arealight"]
        elif nodename == "spot":
            sibnames = ["arealight"]

        sibelement = None
        for name in sibnames:
            elements = lights_node.getElementsByTagName(name)
            if elements:
                sibelement = elements[0]
                break

        if sibelement:
            lights_node.insertBefore(light_node, sibelement)
        else:
            lights_node.appendChild(light_node)

        AddOffsetInfoXML(light_node, offsetPos, offsetRot)
        return light_node


def exportLightData(ID, object, level, xmlnode=None):
    spaces = getSpaces(level, True)
    offsetPos = object.matrix_local.to_translation()
    offsetRot = object.matrix_local.to_quaternion()

    lightcolor_r, lightcolor_g, lightcolor_b, light_intensity = getLightColorStrength(object)
    shadow_range, light_effect, lens_effect, trigger_val = _resolve_light_extra_attrs(object)

    gi = 1
    if "gradient_index" in object.data:
        gi = object.data["gradient_index"]

    if object.data.type == "POINT":
        EgoHelpers.printInfo("exporting" + spaces + " Point Light " + object.name)
        fieldvalues = [
            "point", offsetPos.x, offsetPos.z, offsetPos.y,
            offsetRot.x, offsetRot.z, offsetRot.y, -offsetRot.w,
            object.data.use_shadow, lightcolor_r, lightcolor_g, lightcolor_b,
            object.data.cutoff_distance, shadow_range, light_effect, lens_effect, trigger_val,
            light_intensity, 0, 0, 0, 0, object.data.specular_factor, gi,
        ]
        if xmlnode is not None:
            light_node = AddStandardLightToXML(xmlnode, "omni", object.name, offsetPos, offsetRot, fieldvalues)
            exportLightAnimationXML(object, light_node, level)

    elif object.data.type == "SPOT":
        EgoHelpers.printInfo("exporting" + spaces + " Spot Light " + object.name)
        fieldvalues = [
            "spot", offsetPos.x, offsetPos.z, offsetPos.y,
            offsetRot.x, offsetRot.z, offsetRot.y, -offsetRot.w,
            object.data.use_shadow, lightcolor_r, lightcolor_g, lightcolor_b,
            object.data.cutoff_distance, shadow_range, light_effect, lens_effect, trigger_val,
            light_intensity, 0, 0, 0, round(object.data.spot_size / 3.14159 * 180.0, 2),
            object.data.specular_factor, gi,
        ]
        if xmlnode is not None:
            light_node = AddStandardLightToXML(xmlnode, "spot", object.name, offsetPos, offsetRot, fieldvalues)
            exportLightAnimationXML(object, light_node, level)

    elif (
        object.data.type == "AREA"
        and object.data.get("attenuation") is not None
        and object.data.get("linear") is not None
        and object.data.get("linear") == False
    ):
        EgoHelpers.printInfo("exporting" + spaces + " Area Light " + object.name)
        atten_val = float(object.data.get("attenuation", 0.0))
        fieldvalues = [
            "area", offsetPos.x, offsetPos.z, offsetPos.y,
            offsetRot.x, offsetRot.z, offsetRot.y, -offsetRot.w,
            object.data.use_shadow, lightcolor_r, lightcolor_g, lightcolor_b,
            object.data.cutoff_distance, shadow_range, light_effect, lens_effect, trigger_val,
            light_intensity, object.data.size, object.data.size_y, 0,
            atten_val, object.data.specular_factor, gi,
        ]
        if xmlnode is not None:
            light_node = AddStandardLightToXML(xmlnode, "arealight", object.name, offsetPos, offsetRot, fieldvalues)
            exportLightAnimationXML(object, light_node, level)

    elif (
        object.data.type == "AREA"
        and object.data.get("attenuation") is not None
        and object.data.get("linear") is not None
        and object.data.get("linear") == True
    ):
        EgoHelpers.printInfo("exporting" + spaces + " Linear Light " + object.name)
        fieldvalues = [
            "box", offsetPos.x, offsetPos.z, offsetPos.y,
            offsetRot.x, offsetRot.z, offsetRot.y, -offsetRot.w,
            object.data.use_shadow, lightcolor_r, lightcolor_g, lightcolor_b,
            object.data.cutoff_distance, shadow_range, light_effect, lens_effect, trigger_val,
            light_intensity, object.data.size, object.data.cutoff_distance, object.data.cutoff_distance,
            0, object.data.specular_factor, gi,
        ]
        if xmlnode is not None:
            light_node = AddStandardLightToXML(xmlnode, "box", object.name, offsetPos, offsetRot, fieldvalues)
            exportLightAnimationXML(object, light_node, level)
    else:
        EgoHelpers.printError("          " + spaces + "unsupported Light Type " + object.type + " with name " + object.name)
        return False

    return True


def exportSoundEmitterData(ID, object, level, xmlnode=None):
    spaces = getSpaces(level, True)
    EgoHelpers.printInfo("exporting" + spaces + " Sound Emitter " + object.name)
    offsetPos = object.matrix_local.to_translation()
    offsetRot = object.matrix_local.to_quaternion()

    soundEffectName = ""
    if object.data.get("soundeffect") is not None:
        soundEffectName = object.data.get("soundeffect")
    else:
        EgoHelpers.printError("         " + spaces + " Sound Emitter " + object.name + " is missing a soundeffect property!")

    if xmlnode is not None:
        AddStandardEmitterInfo(xmlnode, "sounds", "sound", object.name, soundEffectName, offsetPos, offsetRot)
    return True


def exportCameraData(ID, object, level, xmlnode=None):
    spaces = getSpaces(level, True)
    EgoHelpers.printInfo("exporting" + spaces + " Camera " + object.name)

    offsetPos = object.matrix_local.to_translation()
    offsetRot = object.matrix_local.to_quaternion()

    fov_str = "90"
    if getattr(object, "data", None) is not None and hasattr(object.data, "angle"):
        fov_str = convert_to_string(round(degrees(float(object.data.angle)), 4))

    if xmlnode is not None:
        doc = xmlnode.ownerDocument

        if (
            object.animation_data
            and object.animation_data.nla_tracks
            and len(object.animation_data.nla_tracks) > 0
        ):
            cur_tags = xmlnode.getAttribute("tags") or ""
            tag_tokens = [t for t in cur_tags.split() if t]
            if "animation" not in tag_tokens:
                tag_tokens.insert(0, "animation")
                xmlnode.setAttribute("tags", " ".join(tag_tokens) + " ")

            anims_list = xmlnode.getElementsByTagName("animations")
            if not anims_list:
                animations_node = doc.createElement("animations")
                parts_list = xmlnode.getElementsByTagName("parts")
                if parts_list:
                    xmlnode.insertBefore(animations_node, parts_list[0])
                else:
                    xmlnode.appendChild(animations_node)
            else:
                animations_node = anims_list[0]

            existing_names = {
                a.getAttribute("name")
                for a in animations_node.getElementsByTagName("animation")
            }
            for track in object.animation_data.nla_tracks:
                trackname = track.name
                for strip in track.strips:
                    actionname = strip.name.split(".")[0]
                    lookupname = (trackname + "_" + actionname) if trackname != "generic" else actionname
                    if lookupname not in existing_names:
                        existing_names.add(lookupname)
                        anim_el = doc.createElement("animation")
                        anim_el.setAttribute("name", lookupname)
                        anim_el.setAttribute("start", convert_to_string(strip.frame_start))
                        anim_el.setAttribute("end", convert_to_string(strip.frame_end))
                        animations_node.appendChild(anim_el)

        camera_node = doc.createElement("camera")
        camera_node.setAttribute("name", str(object.name))
        camera_node.setAttribute("fov", fov_str)
        xmlnode.appendChild(camera_node)
        AddOffsetInfoXML(camera_node, offsetPos, offsetRot)

    return True


def exportEffectEmitterData(ID, object, level, xmlnode=None):
    spaces = getSpaces(level, True)
    EgoHelpers.printInfo("exporting" + spaces + " Effect Emitter " + object.name)
    offsetPos = object.matrix_local.to_translation()
    offsetRot = object.matrix_local.to_quaternion()

    EffectName = object.get("effectname") or ""
    if object.get("effectname") is None:
        EgoHelpers.printError("         " + spaces + " Effect Emitter " + object.name + " is missing an effectname property!")

    if xmlnode is not None:
        AddStandardEmitterInfo(xmlnode, "effectemitters", "emitter", object.name, EffectName, offsetPos, offsetRot)
    return True


def exportParticleEmitterData(ID, object, level, xmlnode=None):
    spaces = getSpaces(level, True)
    EgoHelpers.printInfo("exporting" + spaces + " Particle Emitter " + object.name)
    offsetPos = object.matrix_local.to_translation()
    offsetRot = object.matrix_local.to_quaternion()

    EffectName = object.get("particleeffect") or ""
    if object.get("particleeffect") is None:
        EgoHelpers.printError("         " + spaces + " Particle Emitter " + object.name + " is missing a particleeffect property!")

    if xmlnode is not None:
        AddStandardEmitterInfo(xmlnode, "particleemitters", "emitter", object.name, EffectName, offsetPos, offsetRot)
    return True


def exportTrailEmitterData(ID, object, level, xmlnode=None):
    spaces = getSpaces(level, True)
    EgoHelpers.printInfo("exporting" + spaces + " Trail Emitter " + object.name)
    offsetPos = object.matrix_local.to_translation()
    offsetRot = object.matrix_local.to_quaternion()

    EffectName = object.get("traileffect") or ""
    if object.get("traileffect") is None:
        EgoHelpers.printError("         " + spaces + " Trail Emitter " + object.name + " is missing a traileffect property!")

    if xmlnode is not None:
        AddStandardEmitterInfo(xmlnode, "trailemitters", "emitter", object.name, EffectName, offsetPos, offsetRot)
    return True


def exportWaypointData(ID, object, level, xmlnode=None):
    spaces = getSpaces(level, True)
    EgoHelpers.printInfo("exporting" + spaces + " Waypoint " + object.name)
    offsetPos = object.matrix_local.to_translation()
    offsetRot = object.matrix_local.to_quaternion()

    tags = extractTags(object)
    linklist = object["list"].split(" ") if "list" in object else []

    if xmlnode is not None:
        doc = xmlnode.ownerDocument
        waypoints_node = xmlnode.getElementsByTagName("waypoints")
        if not waypoints_node:
            waypoints_node = doc.createElement("waypoints")
            xmlnode.appendChild(waypoints_node)
        else:
            waypoints_node = waypoints_node[0]

        waypoint_node = doc.createElement("waypoint")
        waypoint_node.setAttribute("name", str(object.name))
        waypoint_node.setAttribute("tags", str(tags))
        waypoint_node.setAttribute("x", convert_to_string(offsetPos.x))
        waypoint_node.setAttribute("y", convert_to_string(offsetPos.z))
        waypoint_node.setAttribute("z", convert_to_string(offsetPos.y))
        waypoint_node.setAttribute("qx", convert_to_string(offsetRot.x))
        waypoint_node.setAttribute("qy", convert_to_string(offsetRot.z))
        waypoint_node.setAttribute("qz", convert_to_string(offsetRot.y))
        waypoint_node.setAttribute("qw", convert_to_string(-offsetRot.w))

        links_node = doc.createElement("links")
        waypoint_node.appendChild(links_node)

        for entry in linklist:
            if entry != " ":
                link_node = doc.createElement("link")
                link_node.setAttribute("ref", str(entry))
                links_node.appendChild(link_node)

        waypoints_node.appendChild(waypoint_node)
    return True


def exportEnvProbeData(ID, object, level, xmlnode=None):
    spaces = getSpaces(level, True)
    EgoHelpers.printInfo("exporting" + spaces + " EnvProbe " + object.name)
    offsetPos = object.matrix_local.to_translation()
    offsetRot = object.matrix_local.to_quaternion()

    size = object["size"]
    offset = object["offset"]
    preset = object["preset"]
    mode = object["mode"]
    importance = object["importance"]
    blendrange = object["blendrange"]

    if xmlnode is not None:
        doc = xmlnode.ownerDocument
        envprobes_node = xmlnode.getElementsByTagName("envprobes")
        if not envprobes_node:
            envprobes_node = doc.createElement("envprobes")
            xmlnode.appendChild(envprobes_node)
        else:
            envprobes_node = envprobes_node[0]

        envprobe_node = doc.createElement("envprobe")
        envprobe_node.setAttribute("name", str(object.name))
        envprobe_node.setAttribute("mode", str(mode))
        envprobe_node.setAttribute("preset", str(preset))
        envprobe_node.setAttribute("importance", str(importance))
        envprobe_node.setAttribute("blendrange", str(blendrange))
        envprobes_node.appendChild(envprobe_node)

        AddOffsetInfoXML(envprobe_node, offsetPos, offsetRot)

        size_node = doc.createElement("size")
        size_node.setAttribute("x", str(size[0]))
        size_node.setAttribute("y", str(size[2]))
        size_node.setAttribute("z", str(size[1]))
        envprobe_node.appendChild(size_node)

        pivotoffset_node = doc.createElement("offset")
        pivotoffset_node.setAttribute("x", convert_to_string(offset[0]))
        pivotoffset_node.setAttribute("y", convert_to_string(offset[2]))
        pivotoffset_node.setAttribute("z", convert_to_string(offset[1]))
        envprobe_node.appendChild(pivotoffset_node)

    return True


def needsAnimBoundingBox(object):
    if object.animation_data:
        return True
    temp = object.parent
    while temp is not None:
        if temp.animation_data:
            return True
        temp = temp.parent
    return False


def calculateAnimatedBoundingBox(object):
    BBx, BBy, BBz = [], [], []
    fr_end = -1
    fr_start = 100000000000000

    if object.animation_data and object.animation_data.nla_tracks and len(object.animation_data.nla_tracks) > 0:
        for track in object.animation_data.nla_tracks:
            for strip in track.strips:
                if int(strip.frame_start) < fr_start:
                    fr_start = int(strip.frame_start)
                if int(strip.frame_end) > fr_end:
                    fr_end = int(strip.frame_end)

    if fr_end == -1 or fr_start == 100000000000000 or fr_end <= fr_start:
        EgoHelpers.printError("could not get the animated keys for " + object.name + ", using scene anim range")
        fr_start = int(bpy.context.scene.frame_start)
        fr_end = int(bpy.context.scene.frame_end)

    if fr_end == -1 or fr_start == 100000000000000 or fr_end <= fr_start:
        EgoHelpers.printError("ERROR getting the animated Bounding Box for " + object.name)
        return Vector(), Vector()

    scn = bpy.context.scene
    span = max(1, fr_end - fr_start)
    step = min(30, max(1, span // 4))
    sample_frames = list(range(fr_start, fr_end, step))
    if not sample_frames or sample_frames[-1] != fr_end:
        sample_frames.append(fr_end)

    for fr in sample_frames:
        scn.frame_set(fr)
        bpy.context.view_layer.update()
        trans = object.matrix_world.to_translation()
        for i in range(8):
            BBx.append(object.bound_box[i][0] * object.scale[0] + trans.x)
            BBy.append(object.bound_box[i][1] * object.scale[1] + trans.y)
            BBz.append(object.bound_box[i][2] * object.scale[2] + trans.z)

    minXYZ = Vector((min(BBx), min(BBy), min(BBz)))
    maxXYZ = Vector((max(BBx), max(BBy), max(BBz)))
    dimensions = Vector((maxXYZ.x - minXYZ.x, maxXYZ.y - minXYZ.y, maxXYZ.z - minXYZ.z))

    scn.frame_set(1)
    bpy.context.view_layer.update()
    center = (
        Vector((minXYZ.x + dimensions.x / 2, minXYZ.y + dimensions.y / 2, minXYZ.z + dimensions.z / 2))
        - object.matrix_world.to_translation()
    )
    return dimensions, center


def addRestrictionData(ID, object, tags, level, xmlnode=None):
    if type(object) != bpy.types.Object:
        EgoHelpers.printError("Part passed into AddRestrictionData which is not class Object!")
        return

    if len(object.constraints) > 0:
        spaces = " " + ("  " * level)
        EgoHelpers.printInfo("exporting Restrictions " + spaces + "|" + object.name)

        doc = None
        restrictions_node = None
        if xmlnode is not None:
            doc = xmlnode.ownerDocument
            restrictions_node = xmlnode.getElementsByTagName("restrictions")
            if not restrictions_node:
                restrictions_node = doc.createElement("restrictions")
                xmlnode.appendChild(restrictions_node)
            else:
                restrictions_node = restrictions_node[0]

        for c in object.constraints:
            if c.type == "LIMIT_ROTATION":
                for use_attr, min_attr, max_attr, rtype in (
                    ("use_limit_x", "min_x", "max_x", "rotation_x"),
                    ("use_limit_y", "min_y", "max_y", "rotation_z"),
                    ("use_limit_z", "min_z", "max_z", "rotation_y"),
                ):
                    use_lim = getattr(c, use_attr)
                    cmin = getattr(c, min_attr)
                    cmax = getattr(c, max_attr)
                    doExport = (use_lim == False) or (cmin != 0.0 and cmax != 0.0)
                    if doExport and xmlnode is not None:
                        restriction_node = doc.createElement("restriction")
                        restriction_node.setAttribute("type", rtype)
                        restrictions_node.appendChild(restriction_node)
                        if cmin != 0.0 and cmax != 0.0:
                            limits_node = doc.createElement("limits")
                            restriction_node.appendChild(limits_node)
                            limitmin_node = doc.createElement("min")
                            limitmin_node.setAttribute("value", str(degrees(cmin)))
                            limits_node.appendChild(limitmin_node)
                            limitmax_node = doc.createElement("max")
                            limitmax_node.setAttribute("value", str(degrees(cmax)))
                            limits_node.appendChild(limitmax_node)


def _extract_library_component_name(library) -> str:
    if library is None:
        return ""
    fp = getattr(library, "filepath", "") or ""
    if fp:
        base = os.path.basename(fp.replace("\\", "/"))
        stem, _ = os.path.splitext(base)
        if stem:
            m_ind = stem.rfind("_macro")
            if m_ind != -1:
                stem = stem[:m_ind]
            return stem
    lib_name = getattr(library, "name", "") or ""
    ind = lib_name.find(".")
    return lib_name[:ind] if ind != -1 else lib_name


def _get_library_object_names(library) -> set:
    if library is None:
        return set()
    cache_key = getattr(library, "filepath", "") or getattr(library, "name", "")
    if cache_key in _LIB_OBJECT_NAMES_CACHE:
        return _LIB_OBJECT_NAMES_CACHE[cache_key]

    names = set()
    candidates = []
    raw_fp = getattr(library, "filepath", "") or ""
    if raw_fp:
        try:
            candidates.append(bpy.path.abspath(raw_fp, library=library))
        except Exception:
            pass
        try:
            candidates.append(bpy.path.abspath(raw_fp))
        except Exception:
            pass
        candidates.append(raw_fp)

    for cand in candidates:
        if cand and os.path.isfile(cand):
            try:
                with bpy.data.libraries.load(cand, link=False) as (data_from, _):
                    names = set(data_from.objects)
                break
            except Exception:
                pass

    _LIB_OBJECT_NAMES_CACHE[cache_key] = names
    return names


def _resolve_linked_xref_part_name(obj, orig_obj_name: str = "") -> str:
    if obj is None or obj.data is None or obj.data.library is None:
        return ""

    explicit = obj.get("x4_xref_part")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()

    lib = obj.data.library
    for linked_obj in bpy.data.objects:
        if linked_obj.library == lib and linked_obj.data == obj.data:
            return linked_obj.name

    mesh_name = obj.data.name
    lib_obj_names = _get_library_object_names(lib)
    if lib_obj_names:
        if mesh_name in lib_obj_names:
            return mesh_name
        clean_mesh_name = re.sub(r"\.\d+$", "", mesh_name)
        if clean_mesh_name in lib_obj_names:
            return clean_mesh_name

        raw_name = orig_obj_name or obj.name
        base_dot = raw_name.split(".", 1)[0]
        strip_2 = re.sub(r"(_2)+$", "", base_dot)
        strip_3digits = re.sub(r"\d{3}$", "", strip_2)
        for cand in (raw_name, base_dot, strip_2, strip_3digits):
            if cand and cand in lib_obj_names:
                return cand

    return mesh_name


def addPartData(ID, object, level, xmlnode=None, export_as_xref=False):
    libName = ""
    if object.instance_type == "COLLECTION":
        EgoHelpers.printInfo("Skipping instance collection dummy in AddPartData!! " + object.name)
        return
    if object.data and object.data.library:
        libName = _extract_library_component_name(object.data.library)
        EgoHelpers.printInfo("adding xref/collection object from " + libName)
    if type(object) != bpy.types.Object:
        EgoHelpers.printError("Part passed in which is not class Object! " + object.name)
        return

    spaces = " " + ("  " * level)
    EgoHelpers.printInfo("exporting" + spaces + "|" + object.name)

    needsABB = needsAnimBoundingBox(object)
    if needsABB:
        sizeBox, sizeCenter = calculateAnimatedBoundingBox(object)
        sizeRawBox = object.dimensions
        sizeRawCenter = 0.125 * sum((Vector(b) for b in object.bound_box), Vector())
    else:
        sizeBox = object.dimensions
        sizeCenter = 0.125 * sum((Vector(b) for b in object.bound_box), Vector())
        sizeRawBox = Vector()
        sizeRawCenter = Vector()

    wreckName = (object.name + "_wreck") if (object.name + ".wreck" in bpy.data.objects) else ""

    partRef = ""
    if libName != "":
        if "refname" in object and str(object["refname"]).strip():
            partRef = libName + "." + str(object["refname"]).strip()
        else:
            partRef = libName + "." + _resolve_linked_xref_part_name(object, object.name)
        EgoHelpers.printVerbose("set " + object.name + " to part ref " + partRef + "\n")

    partvisibility = 0 if EgoHelpers.getTag(object, "hidden") is True else 1

    part_node = None
    doc = None
    lods_node = None
    if xmlnode is not None:
        doc = xmlnode.ownerDocument
        if partvisibility == 0:
            xmlnode.setAttribute("hidden", "true")

        parts_node = xmlnode.getElementsByTagName("parts")
        if not parts_node:
            parts_node = doc.createElement("parts")
            xmlnode.appendChild(parts_node)
        else:
            parts_node = parts_node[0]

        part_node = doc.createElement("part")
        part_node.setAttribute("name", object.name)
        if wreckName != "":
            part_node.setAttribute("wreck", wreckName)
        if partRef != "":
            part_node.setAttribute("ref", partRef)
        parts_node.appendChild(part_node)

        lods_node = doc.createElement("lods")
        part_node.appendChild(lods_node)

        size_node = doc.createElement("size")
        part_node.appendChild(size_node)

        max_node = doc.createElement("max")
        max_node.setAttribute("x", convert_to_string(sizeBox.x / 2))
        max_node.setAttribute("y", convert_to_string(sizeBox.z / 2))
        max_node.setAttribute("z", convert_to_string(sizeBox.y / 2))
        size_node.appendChild(max_node)

        center_node = doc.createElement("center")
        center_node.setAttribute("x", convert_to_string(sizeCenter.x))
        center_node.setAttribute("y", convert_to_string(sizeCenter.z))
        center_node.setAttribute("z", convert_to_string(sizeCenter.y))
        size_node.appendChild(center_node)

        if needsABB:
            rawsize_node = doc.createElement("size_raw")
            part_node.appendChild(rawsize_node)
            rawmax_node = doc.createElement("max")
            rawmax_node.setAttribute("x", convert_to_string(sizeRawBox.x / 2))
            rawmax_node.setAttribute("y", convert_to_string(sizeRawBox.z / 2))
            rawmax_node.setAttribute("z", convert_to_string(sizeRawBox.y / 2))
            rawsize_node.appendChild(rawmax_node)
            rawcenter_node = doc.createElement("center")
            rawcenter_node.setAttribute("x", convert_to_string(sizeRawCenter.x))
            rawcenter_node.setAttribute("y", convert_to_string(sizeRawCenter.z))
            rawcenter_node.setAttribute("z", convert_to_string(sizeRawCenter.y))
            rawsize_node.appendChild(rawcenter_node)

    for i in range(0, 5):
        if i == 0:
            tempobject = object
        elif object.name + ".lod" + str(i) in bpy.data.objects:
            tempobject = bpy.data.objects[object.name + ".lod" + str(i)]
        elif object.name + ".LOD" + str(i) in bpy.data.objects:
            tempobject = bpy.data.objects[object.name + ".LOD" + str(i)]
        else:
            break

        if xmlnode is not None:
            lod_node = doc.createElement("lod")
            lod_node.setAttribute("index", str(i))
            lods_node.appendChild(lod_node)
            materials_node = doc.createElement("materials")
            lod_node.appendChild(materials_node)

            for index, material in enumerate(tempobject.material_slots, start=1):
                material_node = doc.createElement("material")
                material_node.setAttribute("id", str(index))
                material_node.setAttribute("ref", str(material.name))
                materials_node.appendChild(material_node)

    exportAnimationData(ID, object, level + 1, xmlnode)

    if not export_as_xref and object.children:
        for obj in object.children:
            if obj.type == "EMPTY" and obj.get("effectname") is not None:
                exportEffectEmitterData(ID, obj, level + 1, part_node)
            elif obj.type == "EMPTY" and obj.get("particleeffect") is not None:
                exportParticleEmitterData(ID, obj, level + 1, part_node)
            elif obj.type == "EMPTY" and obj.get("traileffect") is not None:
                exportTrailEmitterData(ID, obj, level + 1, part_node)
            elif obj.type == "EMPTY" and obj.get("waypoint") is not None:
                exportWaypointData(ID, obj, level + 1, part_node)
            elif obj.type == "EMPTY" and obj.get("subtype") == 16:
                exportEnvProbeData(ID, obj, level + 1, part_node)
            elif obj.type == "LIGHT":
                exportLightData(ID, obj, level + 1, part_node)
            elif obj.type == "SPEAKER":
                exportSoundEmitterData(ID, obj, level + 1, part_node)
            elif obj.type == "CAMERA":
                exportCameraData(ID, obj, level + 1, xmlnode)

    return True


def extractTags(object):
    tags = ""
    layouts = getattr(bpy, "propertyGroupLayouts", None) or {}
    for groupName, attributeDefinitions in layouts.items():
        if groupName != "Stuff" and groupName != "Meshflags":
            propertyGroup = getattr(object, groupName, None)
            if not propertyGroup:
                continue
            for attributeDefinition in attributeDefinitions:
                if getattr(propertyGroup, attributeDefinition["name"], False) is True:
                    tags += attributeDefinition["name"] + " "
    return tags


def _is_xref_diff_removed(obj) -> bool:
    if obj is None or not hasattr(obj, "x4_diff"):
        return False
    return getattr(obj.x4_diff, "action", "NONE") == "REMOVE"


def _collect_xref_removed_mesh_bases() -> set:
    bases = set()
    for o in bpy.data.objects:
        if o.type == "MESH" and _is_xref_diff_removed(o):
            low = o.name.lower()
            bases.add(low)
            cleaned = re.sub(r"\.\d+$", "", low)
            if cleaned:
                bases.add(cleaned)
    return bases


def _is_xref_removed_mesh_or_helper(obj, removed_bases=None) -> bool:
    if obj is None:
        return False
    if _is_xref_diff_removed(obj):
        return True
    if obj.type != "MESH" or not removed_bases:
        return False
    if obj.parent is not None and _is_xref_diff_removed(obj.parent):
        low_n = obj.name.lower()
        if ".lod" in low_n or ".col" in low_n or ".wreck" in low_n or "_wreck" in low_n:
            return True
    low = obj.name.lower()
    for rb in removed_bases:
        if (
            low == rb
            or low.startswith(rb + ".lod")
            or low.startswith(rb + ".col")
            or low.startswith(rb + ".wreck")
            or low.startswith(rb + "_wreck")
            or low.startswith(rb + ".hull")
            or low.startswith(rb + "_hull")
        ):
            return True
    return False


def _has_valid_xref_mesh_part(self, conn_obj) -> bool:
    if conn_obj is None or conn_obj.type != "EMPTY":
        return False
    if _is_xref_diff_removed(conn_obj):
        return False
    if conn_obj.instance_type == "COLLECTION":
        return False
    if (
        conn_obj.get("effectname") is not None
        or conn_obj.get("particleeffect") is not None
        or conn_obj.get("traileffect") is not None
        or conn_obj.get("waypoint") is not None
        or conn_obj.get("subtype") == 16
        or isMapDummy(conn_obj.get("subtype"))
    ):
        return False
    if len(conn_obj.children) == 0:
        return False
    part_obj = conn_obj.children[0]
    if part_obj.type != "MESH":
        return False
    if _is_xref_diff_removed(part_obj):
        return False
    if not needsXMLExport(part_obj):
        return False
    if isComponentOrMacro(self, part_obj.name):
        return False
    return True


def exportHierarchy(self, ID, object, level, xmlnode=None, export_as_xref=False):
    if export_as_xref and not _has_valid_xref_mesh_part(self, object):
        return True

    tags = extractTags(object)
    if object.get("extratags") is not None:
        tags = tags + " " + object.get("extratags")

    offsetPos = object.matrix_local.to_translation()
    offsetRot = object.matrix_local.to_quaternion()
    value = getattr(object, "value", 0)
    groups = "" + getattr(object, "groups", "")

    connection_node = None
    if xmlnode is not None:
        doc = xmlnode.ownerDocument
        connections_node = xmlnode.getElementsByTagName("connections")
        if not connections_node:
            connections_node = doc.createElement("connections")
            xmlnode.appendChild(connections_node)
        else:
            connections_node = connections_node[0]

        connection_node = doc.createElement("connection")
        connection_node.setAttribute("name", object.name)
        if groups != "":
            connection_node.setAttribute("group", groups)
        connection_node.setAttribute("tags", tags)
        if value != 0:
            connection_node.setAttribute("value", str(value))
        if object.parent:
            connection_node.setAttribute("parent", str(object.parent.name))
        connections_node.appendChild(connection_node)

        AddOffsetInfoXML(connection_node, offsetPos, offsetRot)

    if object.children:
        if not export_as_xref and object.children[0].type == "CAMERA":
            exportCameraData(ID, object.children[0], level + 1, connection_node)
        elif isComponentOrMacro(self, object.children[0].name) == False:
            addRestrictionData(ID, object.children[0], tags, level, connection_node)
            addPartData(ID, object.children[0], level, connection_node, export_as_xref=export_as_xref)

    spaces = "  " * level
    if object.children:
        for obj in object.children[0].children:
            if (
                obj.type == "EMPTY"
                and obj.get("effectname") is None
                and obj.get("particleeffect") is None
                and obj.get("traileffect") is None
                and isMapDummy(obj.get("subtype")) == False
            ):
                if export_as_xref and not _has_valid_xref_mesh_part(self, obj):
                    continue
                EgoHelpers.printInfo("exporting" + spaces + " -" + obj.name)
                exportHierarchy(self, ID, obj, level + 1, xmlnode, export_as_xref=export_as_xref)

    return True


def addConnection(ID=-1, conName="", tags="", value=0, optional=1, xmlnode=None, force_write_value=False):
    if xmlnode is not None:
        doc = xmlnode.ownerDocument
        connections_node = xmlnode.getElementsByTagName("connections")
        if not connections_node:
            connections_node = doc.createElement("connections")
            xmlnode.appendChild(connections_node)
        else:
            connections_node = connections_node[0]

        connection_node = doc.createElement("connection")
        connection_node.setAttribute("name", conName)
        connection_node.setAttribute("tags", tags)
        if force_write_value or value != 0:
            connection_node.setAttribute("value", str(value))
        connections_node.appendChild(connection_node)
        return connections_node
    return None


def getGeometry(self, export_as_xref=False):
    removed_bases = _collect_xref_removed_mesh_bases() if export_as_xref else set()
    for obj in bpy.data.objects:
        if export_as_xref and _is_xref_removed_mesh_or_helper(obj, removed_bases):
            continue
        if obj.data and obj.data.library is None:
            if obj.users_scene != ():
                for mod in list(obj.modifiers):
                    if "UVWarp" not in mod.name:
                        bpy.context.view_layer.objects.active = None
                        bpy.context.view_layer.objects.active = obj
                        bpy.ops.object.modifier_apply(modifier=mod.name)

                if obj.name.find(".wreck") != -1:
                    obj.name = obj.name.replace(".wreck", "_wreck")
                    obj.data.name = obj.name

    bpy.ops.object.select_all(action="DESELECT")
    bpy.ops.object.select_by_type(type="MESH")

    for obj in list(bpy.context.selected_objects):
        if obj.data and obj.data.library is not None:
            obj.select_set(False)
        elif EgoHelpers.getTag(obj, "skipexport") == True:
            obj.select_set(False)
        elif isComponentOrMacro(self, obj.name) == True:
            obj.select_set(False)
        elif export_as_xref and _is_xref_removed_mesh_or_helper(obj, removed_bases):
            obj.select_set(False)

    if not export_as_xref:
        bpy.ops.object.select_by_type(extend=True, type="CAMERA")
        for obj in list(bpy.context.selected_objects):
            if obj.type == "CAMERA" and EgoHelpers.getTag(obj, "skipexport") == True:
                obj.select_set(False)
    return True


def isMapDummy(dummy_type):
    return dummy_type in (
        "MAPDUMMYUNIVERSE",
        "MAPDUMMYCLUSTER",
        "MAPDUMMYSECTOR",
        "MAPDUMMYZONE",
        "MAPDUMMYHIGHWAY",
        "MAPDUMMYSECTORHIGHWAY",
        "MAPDUMMYREGION",
        "MAPDUMMYGATE",
    )


def drawFilePathError(self, context):
    self.layout.label(text="File not inside an [assets] folder! Aborting...")


def DoesComponentConExist():
    for obj in bpy.data.objects:
        if obj.type == "EMPTY" and EgoHelpers.getTag(obj, "component") == True:
            return True
    return False


def _install_dae35_camera_anim_patch():
    global _ORIG_DAE35_EXPORT_EGO_ANIM, _HOOKED_DAE35_CLS
    if bpy.app.version >= (4, 0, 0):
        return False

    edae = sys.modules.get("io_scene_dae.export_dae")
    if edae is None:
        try:
            import io_scene_dae.export_dae as edae
        except Exception:
            return False

    dae_cls = getattr(edae, "DaeExporter", None)
    if dae_cls is None:
        return False

    cur_fn = getattr(dae_cls, "export_ego_animation", None)
    if cur_fn is None or getattr(cur_fn, "_x4_better_dae35_hooked", False):
        return cur_fn is not None

    try:
        src = inspect.getsource(cur_fn)
    except Exception:
        return False

    target_guard = 'if (node.type != "MESH" or node.animation_data == None):'
    if target_guard not in src:
        return False

    patched_src = "if True:\n" + src.replace(
        target_guard,
        'if ((node.type != "MESH" and node.type != "CAMERA") or node.animation_data == None):',
        1,
    )
    patched_src = re.sub(
        r"(animValue\s*=\s*oRot\.x[\s\S]{0,220}?)khandle_left\.y\s*-=\s*k\.co\[1\]-oRot\.z(\s+)khandle_right\.y\s*-=\s*k\.co\[1\]-oRot\.z",
        r"\1khandle_left.y -= k.co[1]-oRot.x\2khandle_right.y -= k.co[1]-oRot.x",
        patched_src,
        count=1,
    )
    patched_src = re.sub(
        r"(animValue\s*=\s*oRot\.y[\s\S]{0,220}?)khandle_left\.y\s*-=\s*k\.co\[1\]-oRot\.z(\s+)khandle_right\.y\s*-=\s*k\.co\[1\]-oRot\.z",
        r"\1khandle_left.y -= k.co[1]-oRot.y\2khandle_right.y -= k.co[1]-oRot.y",
        patched_src,
        count=1,
    )

    try:
        ns = {}
        exec(compile(patched_src, getattr(edae, "__file__", "<dae35_camera_patch>"), "exec"), edae.__dict__, ns)
        patched_fn = ns["export_ego_animation"]
    except Exception as exc:
        EgoHelpers.printError(f"Failed to install Blender 3.5 DAE camera animation patch: {exc}")
        return False

    _ORIG_DAE35_EXPORT_EGO_ANIM = cur_fn
    _HOOKED_DAE35_CLS = dae_cls

    def _dae35_anim_dispatch(self, start, end, allowed=None):
        if is_better_exporter_enabled():
            return patched_fn(self, start, end, allowed)
        return _ORIG_DAE35_EXPORT_EGO_ANIM(self, start, end, allowed)

    _dae35_anim_dispatch._x4_better_dae35_hooked = True
    dae_cls.export_ego_animation = _dae35_anim_dispatch
    return True


def _uninstall_dae35_camera_anim_patch():
    global _ORIG_DAE35_EXPORT_EGO_ANIM, _HOOKED_DAE35_CLS
    if _HOOKED_DAE35_CLS is not None and _ORIG_DAE35_EXPORT_EGO_ANIM is not None:
        try:
            if getattr(_HOOKED_DAE35_CLS.export_ego_animation, "_x4_better_dae35_hooked", False):
                _HOOKED_DAE35_CLS.export_ego_animation = _ORIG_DAE35_EXPORT_EGO_ANIM
        except Exception:
            pass
    _ORIG_DAE35_EXPORT_EGO_ANIM = None
    _HOOKED_DAE35_CLS = None


def _ensure_dae_exporter_enabled():
    ok = hasattr(bpy.ops, "export_scene") and hasattr(bpy.ops.export_scene, "dae")
    if not ok:
        for cand_mod in (
            "io_scene_dae",
            "bl_ext.user_default.BetterColladaExporterEgosoft",
            "BetterColladaExporterEgosoft",
        ):
            try:
                if not addon_utils.check(cand_mod)[0]:
                    addon_utils.enable(cand_mod, default_set=True)
                if hasattr(bpy.ops, "export_scene") and hasattr(bpy.ops.export_scene, "dae"):
                    EgoHelpers.printInfo(f"Enabled Collada exporter addon: {cand_mod}")
                    ok = True
                    break
            except Exception:
                continue
    if ok and bpy.app.version < (4, 0, 0):
        _install_dae35_camera_anim_patch()
    return ok


def exportComponent(self, context, projectid, writeXML=False, export_as_xref=False):
    EgoHelpers.printInfo("")
    EgoHelpers.printInfo("--exportComponent-----------------------")
    EgoHelpers.printInfo("")
    classAttr = bpy.context.scene.classAttr

    referenceable = 0
    if export_as_xref or classAttr == "part":
        classAttr = "positional"
        referenceable = 1

    componentName = bpy.path.basename(bpy.data.filepath)
    ind = componentName.find(".")
    componentName = componentName[:ind] if ind != -1 else componentName

    ind = componentName.rfind("_macro")
    if ind != -1:
        componentName = componentName[:ind]

    componentPath = bpy.data.filepath
    ind = componentPath.rfind(componentName)
    componentPath = componentPath[:ind]

    ind = componentPath.lower().find("[assets]")
    if ind == -1:
        bpy.context.window_manager.popup_menu(drawFilePathError, title="Error", icon="INFO")
        self.report({"ERROR"}, "EGOTOOL ERROR: .blend file is not in an [assets] folder!")
        return {"CANCELLED"}

    after_assets = componentPath[ind + len("[assets]") :]
    if after_assets.startswith(("\\", "/")):
        after_assets = after_assets[1:]
    componentPath = after_assets.replace("\\", "\\\\")

    ind = componentPath.find("macros")
    if ind == -1:
        self.report({"INFO"}, "EGOTOOL : direct component export")
    else:
        self.report({"INFO"}, "EGOTOOL : macro component export")
        componentPath = componentPath.split("macros")[0]

    EgoHelpers.printInfo("Name: " + componentName)
    EgoHelpers.printInfo("Path: " + componentPath)
    EgoHelpers.printInfo("")

    doc = None
    component_node = None
    layer_node = None

    if writeXML:
        EgoHelpers.printInfo("XML Creating at: " + componentPath + componentName + ".xml")
        doc = xml.dom.minidom.Document()
        comment_node = doc.createComment("Exported on " + (str(datetime.now()).split(".")[0]) + " from Blender")
        doc.appendChild(comment_node)
        components_node = doc.createElement("components")
        doc.appendChild(components_node)

        component_node = doc.createElement("component")
        component_node.setAttribute("name", componentName)
        if referenceable == 1:
            component_node.setAttribute("referenceable", "1")
        component_node.setAttribute("class", classAttr)
        components_node.appendChild(component_node)

        source_node = doc.createElement("source")
        componentPath2 = componentPath.replace("\\\\", "\\")
        source_node.setAttribute("geometry", componentPath2 + componentName + "_data")
        component_node.appendChild(source_node)

        if not export_as_xref:
            layers_node = doc.createElement("layers")
            component_node.appendChild(layers_node)
            layer_node = doc.createElement("layer")
            layers_node.appendChild(layer_node)

    currentID = -1
    if export_as_xref:
        addConnection(currentID, "container", "contents", 0, 1, component_node, force_write_value=True)
        addConnection(currentID, "position", "position", 1, 1, component_node)
        conns_node = addConnection(currentID, "space", "positional", 0, 1, component_node)
        if conns_node is not None and doc is not None:
            conns_node.appendChild(doc.createComment(" xref parts "))
        for obj in bpy.data.objects:
            if not obj.parent and _has_valid_xref_mesh_part(self, obj):
                EgoHelpers.printInfo("exporting xref part " + obj.name)
                exportHierarchy(self, currentID, obj, 1, component_node, export_as_xref=True)
    else:
        tmpClassAttr = classAttr
        if classAttr in ("ship_s", "ship_m", "ship_l", "ship_xl", "ship_xs"):
            tmpClassAttr = tmpClassAttr + " ship"
        if not DoesComponentConExist():
            EgoHelpers.printInfo("Adding SPACE connection to: " + componentPath + componentName + ".xml")
            addConnection(currentID, "space", tmpClassAttr, 0, 1, component_node)
        addConnection(currentID, "position", "position", 1, 1, component_node)

        for obj in bpy.data.objects:
            if not obj.parent:
                if obj.type == "EMPTY" and obj.get("effectname") is not None:
                    exportEffectEmitterData(currentID, obj, 0, layer_node)
                elif obj.type == "EMPTY" and obj.get("particleeffect") is not None:
                    exportParticleEmitterData(currentID, obj, 0, layer_node)
                elif obj.type == "EMPTY" and obj.get("traileffect") is not None:
                    exportTrailEmitterData(currentID, obj, 0, layer_node)
                elif obj.type == "EMPTY" and obj.get("waypoint") is not None:
                    exportWaypointData(currentID, obj, 0, layer_node)
                elif obj.type == "EMPTY" and obj.get("subtype") == 16:
                    exportEnvProbeData(currentID, obj, 0, layer_node)
                elif obj.type == "EMPTY" and not isMapDummy(getattr(obj, "subtype", None)) and obj.instance_type == "COLLECTION":
                    EgoHelpers.printVerbose("skipping exporting XREF COLLECTION " + obj.name)
                elif obj.type == "EMPTY" and not isMapDummy(getattr(obj, "subtype", None)):
                    EgoHelpers.printInfo("exporting " + obj.name)
                    exportHierarchy(self, currentID, obj, 1, component_node)
                elif obj.type == "LIGHT":
                    exportLightData(currentID, obj, 0, layer_node)
                elif obj.type == "SPEAKER":
                    exportSoundEmitterData(currentID, obj, 0, layer_node)
                elif obj.type == "CAMERA" and EgoHelpers.getTag(obj, "skipexport") == False:
                    if component_node is not None:
                        conns_list = component_node.getElementsByTagName("connections")
                        if not conns_list:
                            conns_el = doc.createElement("connections")
                            component_node.appendChild(conns_el)
                        else:
                            conns_el = conns_list[0]
                        cam_conn = doc.createElement("connection")
                        cam_conn.setAttribute("name", "ConnectionFor" + obj.name)
                        cam_tags = extractTags(obj)
                        cam_conn.setAttribute("tags", cam_tags if cam_tags else "camera ")
                        conns_el.appendChild(cam_conn)
                        exportCameraData(currentID, obj, 1, cam_conn)

    if writeXML:
        xml_str = doc.toprettyxml(indent="  ", encoding="UTF-8")
        xml_str = add_space_after_last_attribute(xml_str)
        file_path = bpy.data.filepath.rsplit(".", 1)[0] + ".xml"
        EgoHelpers.printInfo("XML saving to: " + file_path)
        with open(file_path, "wb") as xml_file:
            xml_file.write(xml_str)
        EgoHelpers.printInfo("XML file created successfully!")

    EgoHelpers.printInfo("")
    EgoHelpers.printInfo("--exporting Geometry--------------------")
    EgoHelpers.printInfo("")
    getGeometry(self, export_as_xref=export_as_xref)

    filepath = bpy.data.filepath
    geometrypath = filepath.rsplit(".", 1)
    if geometrypath[0].find("macros") != -1:
        geometrypath[0] = geometrypath[0].replace("\\macros", "")
    if geometrypath[0].find("_macro") != -1:
        geometrypath[0] = geometrypath[0].replace("_macro", "")

    geometrypath = geometrypath[0] + "_data.dae"
    EgoHelpers.printVerbose("geometry path : " + geometrypath)

    if not _ensure_dae_exporter_enabled():
        raise RuntimeError(
            "Better Collada Exporter Egosoft (export_scene.dae) is not enabled in Blender!"
        )

    had_selected_geom = len(bpy.context.selected_objects) > 0
    dae_export_ts = time.time()
    bpy.ops.export_scene.dae(
        check_existing=False,
        filepath=geometrypath,
        filter_glob="*.dae",
        use_export_selected=True,
        use_tangent_arrays=True,
        use_triangles=True,
        use_copy_images=False,
        use_anim=True,
        use_metadata=True,
        use_anim_optimize=False,
    )
    return ("FINISHED", had_selected_geom, dae_export_ts)


def createPartConnection(parent, object):
    libName = ""
    if object.data and object.data.library:
        libName = object.data.library.name
        ind = libName.find(".")
        if ind != -1:
            libName = libName[:ind]

    tempMatrix = object.matrix_world.copy()
    bpy.ops.object.empty_add(type="CUBE", location=(0, 0, 0))
    tdummy = bpy.context.active_object
    tdummy.name = "ConnectionFor" + object.name
    if object.data and object.data.library:
        tdummy.name = tdummy.name + str(id(object))
    tdummy.matrix_basis = object.matrix_basis.copy()

    if parent:
        tdummy.parent = parent
        tdummy.matrix_parent_inverse = parent.matrix_world.inverted()
    bpy.context.view_layer.update()

    bpy.ops.object.select_all(action="DESELECT")
    object.select_set(True)
    tdummy.select_set(True)
    bpy.context.view_layer.objects.active = tdummy

    bpy.ops.object.parent_set(type="OBJECT", xmirror=False, keep_transform=False)
    tdummy.matrix_world = tempMatrix.copy()
    bpy.context.view_layer.update()

    layouts = getattr(bpy, "propertyGroupLayouts", None) or {}
    for groupName, attributeDefinitions in layouts.items():
        if groupName != "Stuff" and groupName != "Meshflags":
            propertyGroup = getattr(object, groupName)
            propertyGroupOverride = getattr(bpy.data.objects[object.name], groupName) if libName != "" else None
            for attributeDefinition in attributeDefinitions:
                if getattr(propertyGroup, attributeDefinition["name"]) == True:
                    setattr(getattr(tdummy, "" + groupName), attributeDefinition["name"], True)
                if libName != "" and getattr(propertyGroupOverride, attributeDefinition["name"]) == True:
                    setattr(getattr(tdummy, "" + groupName), attributeDefinition["name"], True)

    EgoHelpers.setTag(tdummy, "part")

    groups = getattr(object, "groups", "")
    if libName != "":
        groups = " " + getattr(bpy.data.objects[object.name], "groups", "")
    setattr(tdummy, "groups", groups)
    return True


def createComponentOrMacroConnection(self, parent, object):
    if object.name.find(".") != -1:
        parts = object.name.split(".")
        usename = parts[0] + "#" + parts[1]
    else:
        usename = object.name

    tempMatrix = object.matrix_world.copy()
    bpy.ops.object.empty_add(type="CUBE", location=(0, 0, 0))
    tdummy = bpy.context.active_object
    tdummy.name = "ConnectionFor" + usename
    tdummy.matrix_basis = object.matrix_basis.copy()
    tdummy.parent = parent
    if parent:
        tdummy.matrix_parent_inverse = parent.matrix_world.inverted()
    bpy.context.view_layer.update()

    bpy.ops.object.select_all(action="DESELECT")
    object.select_set(True)
    tdummy.select_set(True)
    bpy.context.view_layer.objects.active = tdummy

    bpy.ops.object.parent_set(type="OBJECT", xmirror=False, keep_transform=False)
    tdummy.matrix_world = tempMatrix.copy()

    groups = getattr(object, "groups", "")
    setattr(tdummy, "groups", groups)

    theclass = getComponentOrMacroClass(self, usename)
    tdummy["extratags"] = "" + theclass
    bpy.connectionPairs.append([tdummy, object])
    return True


def needsXMLExport(object):
    name_low = object.name.lower()
    if ".wreck" in name_low or "_wreck" in object.name:
        return False
    if ".lod" in name_low or ".col" in name_low:
        return False
    if len(object.users_collection) > 0 and object.users_collection[0].name.lower() == "hulls":
        return False
    if len(object.users_collection) == 0:
        return False
    if EgoHelpers.getTag(object, "skipexport") == True:
        return False
    return True


def doesVDataChannelExist(obj, channelname):
    mesh = obj.data
    for i in range(len(mesh.vertex_colors)):
        if channelname == mesh.vertex_colors[i].name:
            return True
    return False


def copyChannel(obj, cname, targetname, targetChannelName):
    if obj is None:
        return
    mesh = obj.data
    names = [vc.name for vc in mesh.vertex_colors]
    if cname not in names or targetname not in names:
        EgoHelpers.printError("not all needed channels present for copyChannel!")
        return

    bm = bmesh.new()
    bm.from_mesh(mesh)
    source_layer = bm.loops.layers.color.get(cname)
    target_layer = bm.loops.layers.color.get(targetname)

    for face in bm.faces:
        for loop in face.loops:
            if targetChannelName == "red":
                loop[target_layer].x = loop[source_layer].x
            elif targetChannelName == "green":
                loop[target_layer].y = loop[source_layer].x
            elif targetChannelName == "blue":
                loop[target_layer].z = loop[source_layer].x

    if bm.is_wrapped:
        bmesh.update_mesh(mesh, False, False)
    else:
        bm.to_mesh(mesh)
        mesh.update()
    bm.free()


def moveVCdata(obj, dataname, channelSource, channelTarget):
    if channelSource == channelTarget or obj is None:
        return
    mesh = obj.data
    if all(vc.name != dataname for vc in mesh.vertex_colors):
        EgoHelpers.printError("channel not found for moveVCdata!")
        return

    bm = bmesh.new()
    bm.from_mesh(mesh)
    source_layer = bm.loops.layers.color.get(dataname)

    for face in bm.faces:
        for loop in face.loops:
            val = 0.0
            if channelSource == "red":
                val = loop[source_layer].x
            elif channelSource == "green":
                val = loop[source_layer].y
            elif channelSource == "blue":
                val = loop[source_layer].z

            if channelTarget == "red":
                loop[source_layer].x = val
            elif channelTarget == "green":
                loop[source_layer].y = val
            elif channelTarget == "blue":
                loop[source_layer].z = val

    if bm.is_wrapped:
        bmesh.update_mesh(mesh, False, False)
    else:
        bm.to_mesh(mesh)
        mesh.update()
    bm.free()


def packVertexData(self, obj):
    if obj.data is None or obj.data.library is not None:
        return
    if isComponentOrMacro(self, obj.name) == True:
        return
    EgoHelpers.printInfo("packing VertexData " + str(obj.name))
    VData0Names = ["col"]
    VData0ANames = ["idcode"]
    VData1Names = ["paintmodmask", "ao", "unused"]
    VData1ANames = ["dirt"]
    VData2Names = ["multimatsmooth", "multimatmetal", "multimatid"]
    VData2ANames = ["unused"]
    VDataNames = ["vdata0", "vdata0a", "vdata1", "vdata1a", "vdata2", "vdata2a"]

    mesh = obj.data
    for ci in range(len(mesh.vertex_colors)):
        cname = mesh.vertex_colors[ci].name
        if cname in VData0Names and cname != "unused":
            mesh.vertex_colors[ci].name = "vdata0"
        elif cname in VData0ANames and cname != "unused":
            mesh.vertex_colors[ci].name = "vdata0a"
        elif cname in VData1Names and cname != "unused":
            if not doesVDataChannelExist(obj, "vdata1"):
                mesh.vertex_colors[ci].name = "vdata1"
                if cname == VData1Names[0]:
                    moveVCdata(obj, "vdata1", "red", "red")
                elif cname == VData1Names[1]:
                    moveVCdata(obj, "vdata1", "red", "green")
                elif cname == VData1Names[2]:
                    moveVCdata(obj, "vdata1", "red", "blue")
            else:
                if cname == VData1Names[0]:
                    copyChannel(obj, cname, "vdata1", "red")
                elif cname == VData1Names[1]:
                    copyChannel(obj, cname, "vdata1", "green")
                elif cname == VData1Names[2]:
                    copyChannel(obj, cname, "vdata1", "blue")
        elif cname in VData1ANames and cname != "unused":
            mesh.vertex_colors[ci].name = "vdata1a"
        elif cname in VData2Names and cname != "unused":
            if not doesVDataChannelExist(obj, "vdata2"):
                mesh.vertex_colors[ci].name = "vdata2"
                if cname == VData2Names[0]:
                    moveVCdata(obj, "vdata2", "red", "red")
                elif cname == VData2Names[1]:
                    moveVCdata(obj, "vdata2", "red", "green")
                elif cname == VData2Names[2]:
                    moveVCdata(obj, "vdata2", "red", "blue")
            else:
                if cname == VData2Names[0]:
                    copyChannel(obj, cname, "vdata2", "red")
                elif cname == VData2Names[1]:
                    copyChannel(obj, cname, "vdata2", "green")
                elif cname == VData2Names[2]:
                    copyChannel(obj, cname, "vdata2", "blue")
        elif cname in VData2ANames and cname != "unused":
            mesh.vertex_colors[ci].name = "vdata2a"
        elif cname != "unused" and cname not in VDataNames:
            EgoHelpers.printError("found unknown channel named " + cname + " in " + str(obj.name))

    toremove = [
        temp.name
        for temp in mesh.vertex_colors
        if (
            temp.name in VData0Names
            or temp.name in VData0ANames
            or temp.name in VData1Names
            or temp.name in VData1ANames
            or temp.name in VData2Names
            or temp.name in VData2ANames
        )
    ]
    for rname in toremove:
        for temp in list(mesh.vertex_colors):
            if temp.name == rname:
                mesh.vertex_colors.remove(temp)
                break


def createExportableHierarchy(self, object, level, export_as_xref=False, removed_bases=None):
    if export_as_xref and _is_xref_removed_mesh_or_helper(object, removed_bases):
        return True
    checkChildren = True
    if object.hide_get() == True:
        object.hide_set(False)
    if object.hide_viewport == True:
        object.hide_viewport = False

    orig_obj_name = object.name
    if object.name.find(".") != -1 and needsXMLExport(object) == True and object.name.find("_macro") == -1:
        parts = object.name.split(".")
        usename = parts[0] + parts[1]
    else:
        usename = object.name

    if object.name != usename:
        while bpy.data.objects.find(usename) != -1:
            usename = usename + "_2"

    is_linked_data = object.data is not None and object.data.library is not None
    xref = False
    object.name = usename
    if object.data is not None:
        if not is_linked_data:
            object.data.name = usename
        else:
            object["refname"] = _resolve_linked_xref_part_name(object, orig_obj_name)
            xref = True

    if (
        object.type not in ("EMPTY", "CAMERA", "LIGHT", "SPEAKER")
        and needsXMLExport(object)
        and EgoHelpers.getTag(object, "skipexport") == False
    ):
        if isComponentOrMacro(self, object.name) == False:
            if object.data and not is_linked_data and object.data.users > 1:
                object.data = object.data.copy()
            if not xref:
                for mod in list(object.modifiers):
                    if "UVWarp" not in mod.name:
                        bpy.context.view_layer.objects.active = None
                        bpy.context.view_layer.objects.active = object
                        bpy.ops.object.modifier_apply(modifier=mod.name)

            if object.users_collection[0].name.lower() != "hulls":
                createPartConnection(object.parent, object)
        else:
            createComponentOrMacroConnection(self, object.parent, object)
            checkChildren = False

        if checkChildren:
            spaces = "  " * level
            for obj in list(object.children):
                if export_as_xref and _is_xref_removed_mesh_or_helper(obj, removed_bases):
                    continue
                EgoHelpers.printInfo(spaces + "-" + obj.name)
                createExportableHierarchy(
                    self, obj, level + 1, export_as_xref=export_as_xref, removed_bases=removed_bases
                )

    elif (
        object.type == "EMPTY"
        and len(object.children) == 1
        and object.children[0].type != "CAMERA"
        and EgoHelpers.hasTags(object) == False
    ):
        libName = ""
        if object.children[0].data and object.children[0].data.library:
            libName = _extract_library_component_name(object.children[0].data.library)

        layouts = getattr(bpy, "propertyGroupLayouts", None) or {}
        for groupName, attributeDefinitions in layouts.items():
            if groupName != "Stuff" and groupName != "Meshflags":
                propertyGroup = getattr(object.children[0], groupName)
                propertyGroupOverride = (
                    getattr(bpy.data.objects.get(object.children[0].name, object.children[0]), groupName)
                    if libName != ""
                    else None
                )
                for attributeDefinition in attributeDefinitions:
                    if getattr(propertyGroup, attributeDefinition["name"]) == True:
                        setattr(getattr(object, "" + groupName), attributeDefinition["name"], True)
                    if libName != "" and getattr(propertyGroupOverride, attributeDefinition["name"]) == True:
                        setattr(getattr(object, "" + groupName), attributeDefinition["name"], True)

        EgoHelpers.setTag(object, "part")
        spaces = "  " * level
        for obj in list(object.children):
            orig_child_name = obj.name
            if obj.name.find(".") != -1 and needsXMLExport(obj) == True and obj.name.find("_macro") == -1:
                parts = obj.name.split(".")
                c_usename = parts[0] + parts[1]
            else:
                c_usename = obj.name
            if obj.name != c_usename:
                while bpy.data.objects.find(c_usename) != -1:
                    c_usename = c_usename + "_2"
            obj.name = c_usename
            if obj.data is not None:
                if obj.data.library is None:
                    obj.data.name = c_usename
                else:
                    obj["refname"] = _resolve_linked_xref_part_name(obj, orig_child_name)

            for obj2 in list(obj.children):
                if export_as_xref and _is_xref_removed_mesh_or_helper(obj2, removed_bases):
                    continue
                EgoHelpers.printInfo(spaces + "-" + obj2.name)
                createExportableHierarchy(
                    self, obj2, level + 1, export_as_xref=export_as_xref, removed_bases=removed_bases
                )

    elif object.type == "EMPTY" and len(object.children) == 1:
        spaces = "  " * level
        for obj in list(object.children):
            orig_child_name = obj.name
            if obj.name.find(".") != -1 and needsXMLExport(obj) == True and obj.name.find("_macro") == -1:
                parts = obj.name.split(".")
                usename = parts[0] + parts[1]
            else:
                usename = obj.name

            if obj.name != usename:
                while bpy.data.objects.find(usename) != -1:
                    usename = usename + "_2"

            obj.name = usename
            if obj.data is not None:
                if obj.data.library is None:
                    obj.data.name = usename
                else:
                    obj["refname"] = _resolve_linked_xref_part_name(obj, orig_child_name)

            for obj2 in list(obj.children):
                if export_as_xref and _is_xref_removed_mesh_or_helper(obj2, removed_bases):
                    continue
                EgoHelpers.printInfo(spaces + "-" + obj2.name)
                createExportableHierarchy(
                    self, obj2, level + 1, export_as_xref=export_as_xref, removed_bases=removed_bases
                )

    return True


def _prepare_scene_meshes_for_xref():
    layouts = getattr(bpy, "propertyGroupLayouts", None) or {}
    for obj in list(bpy.data.objects):
        if obj.type != "MESH" or _is_xref_diff_removed(obj) or obj.parent is None:
            continue
        if obj.parent.type != "EMPTY" and not _is_xref_diff_removed(obj.parent):
            continue

        parent_obj = obj.parent
        if parent_obj.type == "EMPTY" and len(parent_obj.children) == 1 and not EgoHelpers.hasTags(obj):
            for groupName, attributeDefinitions in layouts.items():
                if groupName != "Stuff" and groupName != "Meshflags":
                    src_grp = getattr(parent_obj, groupName, None)
                    dst_grp = getattr(obj, groupName, None)
                    if src_grp and dst_grp:
                        for attr_def in attributeDefinitions:
                            aname = attr_def["name"]
                            if aname != "part" and getattr(src_grp, aname, False) == True:
                                setattr(dst_grp, aname, True)
            p_groups = getattr(parent_obj, "groups", "")
            if p_groups and not getattr(obj, "groups", ""):
                setattr(obj, "groups", p_groups)

        anc = parent_obj.parent
        while anc is not None and (anc.type != "MESH" or _is_xref_diff_removed(anc)):
            anc = anc.parent

        wmat = obj.matrix_world.copy()
        obj.parent = anc
        if anc is not None:
            obj.matrix_parent_inverse = anc.matrix_world.inverted()
        obj.matrix_world = wmat
    bpy.context.view_layer.update()


def createExportable(self, export_as_xref=False):
    EgoHelpers.printInfo("")
    EgoHelpers.printInfo("--creating exportable structure---------")
    EgoHelpers.printInfo("")
    _LIB_OBJECT_NAMES_CACHE.clear()
    removed_bases = _collect_xref_removed_mesh_bases() if export_as_xref else set()
    if export_as_xref:
        _prepare_scene_meshes_for_xref()

    for obj in list(bpy.data.objects):
        if export_as_xref and _is_xref_removed_mesh_or_helper(obj, removed_bases):
            continue
        if (
            not obj.parent
            and isMapDummy(getattr(obj, "subtype", None)) == False
            and len(obj.users_collection) > 0
            and obj.users_collection[0].name.lower() != "hulls"
        ):
            if export_as_xref and obj.type != "MESH":
                continue
            EgoHelpers.printInfo(" " + obj.name)
            createExportableHierarchy(
                self, obj, 1, export_as_xref=export_as_xref, removed_bases=removed_bases
            )
        if obj.type == "MESH":
            packVertexData(self, obj)
    return True


def exportMacro(self, projectid):
    EgoHelpers.printInfo("")
    EgoHelpers.printInfo("--MACRO upload-------------------------------------------------")
    EgoHelpers.printInfo("")
    componentName = _extract_component_name_from_blend(bpy.data.filepath)
    macroName = componentName + "_macro"
    EgoHelpers.printInfo("Macro Name: " + macroName)
    return True


def getComponentOrMacroClass(self, name):
    return "component"


def isComponentOrMacro(self, name):
    checkname = getRealName(name) if name.find(".") != -1 else name
    return checkname.find("_macro") > -1


def isMacro(self):
    for obj in bpy.data.objects:
        if not needsXMLExport(obj):
            continue
        if not isMapDummy(getattr(obj, "subtype", None)):
            checkname = getRealName(obj.name) if obj.name.find(".") != -1 else obj.name
            if checkname.find("_macro") > -1:
                return True
    return False


def drawExportGuardError(self, context):
    self.layout.label(text="Export stopped! Trying to export a previously failed file?")


def _is_inside_universe_export_wrapper() -> bool:
    try:
        from .panel import x4_universe_export
        return bool(getattr(x4_universe_export, "_IN_UNIVERSE_EXPORT_WRAPPER", False))
    except Exception:
        return False


def run_better_egosoft_export(op_self, context, write_xml=True):
    start = datetime.now()
    scene = getattr(context, "scene", None) or bpy.context.scene
    blend_fp = getattr(bpy.data, "filepath", "") or ""

    if not blend_fp:
        op_self.report({"ERROR"}, "Please save your .blend file inside an [assets] folder before exporting.")
        return {"CANCELLED"}

    if "[assets]" not in blend_fp.lower():
        bpy.context.window_manager.popup_menu(drawFilePathError, title="Error", icon="INFO")
        op_self.report({"ERROR"}, "EGOTOOL ERROR: .blend file must be inside an [assets] folder!")
        return {"CANCELLED"}

    if hasattr(scene, "exporting") and scene.exporting == True:
        EgoHelpers.printError("Export stopped. Trying to export a previously failed file?")
        bpy.context.window_manager.popup_menu(drawExportGuardError, title="Error", icon="ERROR")
        return {"CANCELLED"}

    in_universe_wrapper = _is_inside_universe_export_wrapper()
    is_cluster_scene = x4_mod_paths.is_celestialbody_scene(scene)
    mod_dir, target_dir, vfs_dir, deploy_err = ("", "", "", "")
    if write_xml and not in_universe_wrapper and not is_cluster_scene:
        mod_dir, target_dir, vfs_dir, deploy_err = resolve_scene_deployment_paths(scene)
        if deploy_err:
            op_self.report({"ERROR"}, deploy_err)
            return {"CANCELLED"}

    comp_name = _extract_component_name_from_blend(blend_fp)
    export_as_xref = bool(getattr(scene, "x4_ego_export_as_xref", False))
    class_attr = "positional" if export_as_xref else str(getattr(scene, "classAttr", "positional") or "positional")
    deploy_enabled = bool(mod_dir and target_dir and vfs_dir)

    xref_diff_target_fp = ""
    xref_diff_payload = None
    xref_diff_op_count = 0
    if write_xml and not in_universe_wrapper and not is_cluster_scene and export_as_xref:
        try:
            from .panel import x4_diff_tools
            xref_diff_target_fp = x4_diff_tools.resolve_xref_target_filepath(scene)
        except Exception as diff_imp_err:
            op_self.report({"ERROR"}, f"Diff-File Tools unavailable: {diff_imp_err}")
            return {"CANCELLED"}
        if xref_diff_target_fp:
            diff_ok, diff_res, xref_diff_op_count = x4_diff_tools.generate_diff_xml_bytes(scene)
            if not diff_ok:
                op_self.report({"ERROR"}, f"Failed to build Diff XML: {diff_res}")
                return {"CANCELLED"}
            xref_diff_payload = diff_res

    deploy_cfg = {
        "enabled": deploy_enabled,
        "mod_dir": mod_dir,
        "target_dir": target_dir,
        "vfs_dir": vfs_dir,
        "component_name": comp_name,
        "class_attr": class_attr,
        "export_as_xref": export_as_xref,
        "keep_component_and_ani": bool(getattr(scene, "x4_ego_keep_component_and_ani", False)),
        "add_components_entry": bool(getattr(scene, "x4_ego_add_components_entry", False)),
        "add_macros_entry": (not export_as_xref) and bool(getattr(scene, "x4_ego_add_macros_entry", False)),
        "create_dummy_macro_file": (
            (not export_as_xref)
            and bool(getattr(scene, "x4_ego_add_macros_entry", False))
            and bool(getattr(scene, "x4_ego_create_dummy_macro_file", False))
        ),
    }

    conv_dir = _resolve_converter_data_dir(blend_fp, context=context) if deploy_enabled else ""
    pre_snap = _snapshot_converter_timestamps(conv_dir, comp_name) if deploy_enabled else None

    if getattr(context, "window", None):
        context.window.cursor_set("WAIT")

    export_ok = False
    had_selected_geom = True
    dae_start_time = time.time()

    try:
        EgoHelpers.print("----------------------------------------------")
        EgoHelpers.print("BETTER EGOSOFT EXPORT STARTED")
        EgoHelpers.print("--------------------")

        try:
            from . import x4_mesh_import_master
            x4_mesh_import_master.ensure_scene_30_fps(scene, operator=op_self)
        except Exception:
            pass

        if not bpy.data.is_saved or bpy.data.is_dirty == True:
            bpy.ops.wm.save_as_mainfile(filepath=blend_fp)

        if not hasattr(bpy.types.Scene, "exporting"):
            setattr(bpy.types.Scene, "exporting", bpy.props.BoolProperty(default=False))
        bpy.context.scene.exporting = True
        bpy.context.scene.frame_set(1)

        global projectid
        projectid = "P1"
        dae_start_time = time.time()

        if export_as_xref or not isMacro(op_self):
            createExportable(op_self, export_as_xref=export_as_xref)
            res = exportComponent(op_self, context, projectid, write_xml, export_as_xref=export_as_xref)
        else:
            bpy.connectionPairs = []
            createExportable(op_self, export_as_xref=False)
            res = exportComponent(op_self, context, projectid, write_xml, export_as_xref=False)
            exportMacro(op_self, projectid)

        if isinstance(res, tuple) and len(res) == 3 and res[0] == "FINISHED":
            export_ok = True
            had_selected_geom = bool(res[1])
            dae_start_time = float(res[2])
        elif res == {"FINISHED"}:
            export_ok = True
    except Exception as e:
        EgoHelpers.printError(f"An error occurred during Better Egosoft Export: {e}")
        op_self.report({"ERROR"}, f"Export failed: {e}")
        EgoHelpers.print("EXPORT FAILED !!!")
        export_ok = False
    finally:
        if blend_fp and os.path.isfile(blend_fp):
            bpy.ops.wm.open_mainfile(filepath=blend_fp)

        EgoHelpers.print("--------------------")
        EgoHelpers.print("BLENDER SCENE EXPORT FINISHED")

    if not export_ok:
        if getattr(bpy.context, "window", None):
            bpy.context.window.cursor_set("DEFAULT")
        return {"CANCELLED"}

    deploy_summary = ""
    if deploy_enabled and pre_snap is not None:
        EgoHelpers.print(f"Waiting for XUConverter output in '{conv_dir}' for '{comp_name}'...")
        conv_ok, conv_err = _wait_for_xuconverter_completion(
            pre_snap,
            dae_exported=had_selected_geom,
            dae_start_time=dae_start_time,
        )
        if not conv_ok:
            if getattr(bpy.context, "window", None):
                bpy.context.window.cursor_set("DEFAULT")
            EgoHelpers.printError(conv_err)
            op_self.report({"ERROR"}, conv_err)
            return {"CANCELLED"}

        dep_ok, deploy_summary = _deploy_converted_assets_to_mod(pre_snap, deploy_cfg)
        if not dep_ok:
            if getattr(bpy.context, "window", None):
                bpy.context.window.cursor_set("DEFAULT")
            EgoHelpers.printError(deploy_summary)
            op_self.report({"ERROR"}, deploy_summary)
            return {"CANCELLED"}

    diff_summary = ""
    if xref_diff_target_fp and xref_diff_payload is not None:
        try:
            diff_parent = os.path.dirname(xref_diff_target_fp)
            if diff_parent:
                os.makedirs(diff_parent, exist_ok=True)
            with open(xref_diff_target_fp, "wb") as dfp:
                dfp.write(xref_diff_payload)
            diff_summary = f"Diff XML ({xref_diff_op_count} ops) -> {os.path.basename(xref_diff_target_fp)}"
            EgoHelpers.print(f"Wrote Target Diff XML: {xref_diff_target_fp} ({xref_diff_op_count} operation(s))")
        except OSError as diff_exc:
            if getattr(bpy.context, "window", None):
                bpy.context.window.cursor_set("DEFAULT")
            err_m = f"Failed to write Target File '{xref_diff_target_fp}': {diff_exc}"
            EgoHelpers.printError(err_m)
            op_self.report({"ERROR"}, err_m)
            return {"CANCELLED"}

    if getattr(bpy.context, "window", None):
        bpy.context.window.cursor_set("DEFAULT")

    duration = (datetime.now() - start).total_seconds()
    EgoHelpers.print(f"The total export took {duration:.2f} seconds.")
    EgoHelpers.print("----------------------------------------------")

    summaries = [s for s in (deploy_summary, diff_summary) if s]
    if summaries:
        op_self.report({"INFO"}, f"Better Export ({duration:.1f}s): {' | '.join(summaries)}")
    else:
        op_self.report({"INFO"}, f"Better Egosoft Export done ({duration:.1f}s)!")
    return {"FINISHED"}


def _find_ego_classes():
    panel_cls = getattr(bpy.types, "SCENE_PT_EGOexport", None)
    op_cls = None

    for mod in list(sys.modules.values()):
        mname = getattr(mod, "__name__", "") or ""
        if not mname:
            continue
        if panel_cls is None and mname.endswith("ego_exporter_panel") and hasattr(mod, "EgoExporterPanel"):
            panel_cls = getattr(mod, "EgoExporterPanel")
        if op_cls is None and mname.endswith("ego_exporter_op") and hasattr(mod, "EgoExportData"):
            op_cls = getattr(mod, "EgoExportData")
        if panel_cls is not None and op_cls is not None:
            break

    return panel_cls, op_cls


def _draw_better_ego_export_panel(panel_self, context):
    layout = panel_self.layout
    scene = context.scene
    prefs = _get_addon_prefs(context)

    if prefs is not None and hasattr(prefs, "ego_export_mode"):
        mode_row = layout.row(align=True)
        mode_row.prop(prefs, "ego_export_mode", expand=True)
        layout.separator(factor=0.5)
        if prefs.ego_export_mode == "CLASSIC" and _ORIG_EGO_PANEL_DRAW is not None:
            return _ORIG_EGO_PANEL_DRAW(panel_self, context)

    export_as_xref = bool(getattr(scene, "x4_ego_export_as_xref", False))

    row = layout.row(align=True)
    row.enabled = not export_as_xref
    split = row.split(factor=0.28, align=True)
    split.label(text="Class:")
    if hasattr(scene, "classAttr"):
        split.prop(scene, "classAttr", text="")
    else:
        split.label(text="N/A", icon="ERROR")

    if not x4_mod_paths.is_celestialbody_scene(scene):
        row_xref = layout.row(align=True)
        row_xref.prop(scene, "x4_ego_export_as_xref")

    if not x4_mod_paths.is_celestialbody_scene(scene):
        mod_box = layout.box()

        row_mod = mod_box.row(align=True)
        sp_mod = row_mod.split(factor=0.32, align=True)
        sp_mod.label(text="Target Mod:")
        sp_mod.prop(scene, "x4_ego_target_mod_path", text="")

        has_mod = bool((getattr(scene, "x4_ego_target_mod_path", "") or "").strip())
        has_target_path = bool((getattr(scene, "x4_ego_target_path", "") or "").strip())

        row_path = mod_box.row(align=True)
        row_path.enabled = has_mod
        sp_path = row_path.split(factor=0.32, align=True)
        sp_path.label(text="Target Path:")
        sub_path = sp_path.row(align=True)
        sub_path.prop(scene, "x4_ego_target_path", text="")
        sub_path.operator("x4.pick_ego_export_target_path", text="", icon="FILE_FOLDER")

        if has_mod:
            _, _, _, err_msg = resolve_scene_deployment_paths(scene)
            if err_msg and (has_target_path or "Target Mod" in err_msg):
                err_row = mod_box.row()
                err_row.alert = True
                err_row.label(text=err_msg, icon="ERROR")

        col_opts = mod_box.column(align=True)
        col_opts.enabled = has_mod
        col_opts.prop(scene, "x4_ego_keep_component_and_ani")
        col_opts.prop(scene, "x4_ego_add_components_entry")
        if not export_as_xref:
            col_opts.prop(scene, "x4_ego_add_macros_entry")
            sub_dummy = col_opts.row(align=True)
            sub_dummy.enabled = bool(getattr(scene, "x4_ego_add_macros_entry", False))
            sub_dummy.separator()
            sub_dummy.prop(scene, "x4_ego_create_dummy_macro_file")

        if export_as_xref:
            try:
                from .panel import x4_diff_tools
                x4_diff_tools.draw_diff_tools_in_export_panel(layout, context)
            except Exception as exc:
                err_b = layout.box()
                err_b.alert = True
                err_b.label(text=f"Diff UI error: {exc}", icon="ERROR")

    layout.label(text="Exporter:")
    row_btn = layout.row()
    row_btn.scale_y = 2.0
    op_props = row_btn.operator("ego_tools.export_data", text="Export (Better XML)", icon="EXPORT")
    op_props.write_xml = True

    egohelpers = getattr(scene, "egohelpers", None)
    if egohelpers is not None:
        row_sep = layout.row(align=True)
        row_sep.separator()
        b = layout.box()
        col = b.column()
        col.scale_y = 0.75
        col.prop(
            egohelpers,
            "show_advanced_options",
            icon="TRIA_DOWN" if egohelpers.show_advanced_options else "TRIA_RIGHT",
            emboss=False,
        )
        if egohelpers.show_advanced_options:
            col.prop(egohelpers, "useInfoOutput")
            col.prop(egohelpers, "useVerboseOutput")
            col.prop(egohelpers, "useVerboseDAEOutput")


def install_better_exporter_hooks():
    global _ORIG_EGO_PANEL_DRAW, _HOOKED_PANEL_CLS
    global _ORIG_EGO_OP_EXECUTE, _HOOKED_OP_CLS

    panel_cls, op_cls = _find_ego_classes()

    if panel_cls is not None and not getattr(panel_cls.draw, "_x4_better_panel_hooked", False):
        _ORIG_EGO_PANEL_DRAW = panel_cls.draw
        _HOOKED_PANEL_CLS = panel_cls

        def _panel_draw_wrapper(self, context):
            if is_panel_takeover_enabled(context):
                return _draw_better_ego_export_panel(self, context)
            return _ORIG_EGO_PANEL_DRAW(self, context)

        _panel_draw_wrapper._x4_better_panel_hooked = True
        panel_cls.draw = _panel_draw_wrapper

    if op_cls is not None:
        cur_exec = op_cls.execute
        if getattr(cur_exec, "_x4_better_op_hooked", False):
            return True

        try:
            from .panel import x4_universe_export as uexp
        except Exception:
            uexp = None

        if uexp is not None and getattr(cur_exec, "_x4_cluster_hooked", False) and uexp._ORIG_EGO_EXPORT_EXECUTE is not None:
            true_orig = uexp._ORIG_EGO_EXPORT_EXECUTE
            if not getattr(true_orig, "_x4_better_op_hooked", False):
                _ORIG_EGO_OP_EXECUTE = true_orig
                _HOOKED_OP_CLS = op_cls

                def _op_exec_dispatch(self, context):
                    if is_better_exporter_enabled(context):
                        return run_better_egosoft_export(self, context, write_xml=bool(getattr(self, "write_xml", False)))
                    return _ORIG_EGO_OP_EXECUTE(self, context)

                _op_exec_dispatch._x4_better_op_hooked = True
                uexp._ORIG_EGO_EXPORT_EXECUTE = _op_exec_dispatch
        else:
            _ORIG_EGO_OP_EXECUTE = cur_exec
            _HOOKED_OP_CLS = op_cls

            def _op_exec_dispatch(self, context):
                if is_better_exporter_enabled(context):
                    return run_better_egosoft_export(self, context, write_xml=bool(getattr(self, "write_xml", False)))
                return _ORIG_EGO_OP_EXECUTE(self, context)

            _op_exec_dispatch._x4_better_op_hooked = True
            op_cls.execute = _op_exec_dispatch

    if bpy.app.version < (4, 0, 0) and hasattr(bpy.ops, "export_scene") and hasattr(bpy.ops.export_scene, "dae"):
        _install_dae35_camera_anim_patch()

    return (panel_cls is not None) and (op_cls is not None)


def uninstall_better_exporter_hooks():
    global _ORIG_EGO_PANEL_DRAW, _HOOKED_PANEL_CLS
    global _ORIG_EGO_OP_EXECUTE, _HOOKED_OP_CLS

    _uninstall_dae35_camera_anim_patch()

    if _HOOKED_PANEL_CLS is not None and _ORIG_EGO_PANEL_DRAW is not None:
        try:
            if getattr(_HOOKED_PANEL_CLS.draw, "_x4_better_panel_hooked", False):
                _HOOKED_PANEL_CLS.draw = _ORIG_EGO_PANEL_DRAW
        except Exception:
            pass
    _ORIG_EGO_PANEL_DRAW = None
    _HOOKED_PANEL_CLS = None

    if _HOOKED_OP_CLS is not None and _ORIG_EGO_OP_EXECUTE is not None:
        try:
            from .panel import x4_universe_export as uexp
        except Exception:
            uexp = None

        try:
            if (
                uexp is not None
                and getattr(_HOOKED_OP_CLS.execute, "_x4_cluster_hooked", False)
                and getattr(uexp._ORIG_EGO_EXPORT_EXECUTE, "_x4_better_op_hooked", False)
            ):
                uexp._ORIG_EGO_EXPORT_EXECUTE = _ORIG_EGO_OP_EXECUTE
            elif getattr(_HOOKED_OP_CLS.execute, "_x4_better_op_hooked", False):
                _HOOKED_OP_CLS.execute = _ORIG_EGO_OP_EXECUTE
        except Exception:
            pass
    _ORIG_EGO_OP_EXECUTE = None
    _HOOKED_OP_CLS = None


def refresh_ego_panel_ui():
    wm = getattr(bpy.context, "window_manager", None)
    if wm is None:
        return
    for win in wm.windows:
        scr = win.screen
        if scr is None:
            continue
        for area in scr.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def on_better_exporter_pref_updated(prefs_self, context):
    install_better_exporter_hooks()
    refresh_ego_panel_ui()


def _deferred_hook_timer():
    global _HOOK_RETRY_COUNT
    if install_better_exporter_hooks():
        refresh_ego_panel_ui()
        return None
    _HOOK_RETRY_COUNT += 1
    if _HOOK_RETRY_COUNT < 25:
        return 0.4
    return None


@persistent
def _on_load_post(_dummy):
    install_better_exporter_hooks()


classes = (
    X4_OT_PickEgoExportTargetPath,
)

_SCENE_PROPS = (
    "x4_ego_export_as_xref",
    "x4_ego_target_mod_path",
    "x4_ego_target_path",
    "x4_ego_keep_component_and_ani",
    "x4_ego_add_components_entry",
    "x4_ego_add_macros_entry",
    "x4_ego_create_dummy_macro_file",
)


def _on_export_as_xref_updated(self, context):
    if getattr(self, "x4_ego_export_as_xref", False):
        if getattr(self, "x4_ego_add_macros_entry", False):
            self.x4_ego_add_macros_entry = False
        if getattr(self, "x4_ego_create_dummy_macro_file", False):
            self.x4_ego_create_dummy_macro_file = False


def _on_add_macros_entry_updated(self, context):
    if not getattr(self, "x4_ego_add_macros_entry", False):
        if getattr(self, "x4_ego_create_dummy_macro_file", False):
            self.x4_ego_create_dummy_macro_file = False


def register():
    global _HOOK_RETRY_COUNT
    for cls in classes:
        bpy.utils.register_class(cls)

    bpy.types.Scene.x4_ego_export_as_xref = BoolProperty(
        name="Export as xref",
        description=(
            "Export component in XRef format (referenceable='1' class='positional', "
            "container/position/space header, mesh objects only without lights or empties)"
        ),
        default=False,
        update=_on_export_as_xref_updated,
    )
    bpy.types.Scene.x4_ego_target_mod_path = StringProperty(
        name="Target Mod",
        description="Root folder of the Target Mod (leave empty for local p1[data] export only)",
        subtype="DIR_PATH",
        default="",
        update=_on_target_mod_path_updated,
    )
    bpy.types.Scene.x4_ego_target_path = StringProperty(
        name="Target Path",
        description="Destination folder inside the selected Target Mod (e.g. assets\\units\\size_xl)",
        default="",
    )
    bpy.types.Scene.x4_ego_keep_component_and_ani = BoolProperty(
        name="Keep component and ani file",
        description="Do not overwrite an already existing component XML and .ani file in Target Path (only update _data geometry/collisions)",
        default=False,
    )
    bpy.types.Scene.x4_ego_add_components_entry = BoolProperty(
        name="Add components entry",
        description="Automatically add/update this component in <Target Mod>\\index\\components.xml",
        default=False,
    )
    bpy.types.Scene.x4_ego_add_macros_entry = BoolProperty(
        name="Add macros entry",
        description="Automatically add/update <component>_macro in <Target Mod>\\index\\macros.xml",
        default=False,
        update=_on_add_macros_entry_updated,
    )
    bpy.types.Scene.x4_ego_create_dummy_macro_file = BoolProperty(
        name="Create dummy macro file",
        description="Create a dummy macros\\<component>_macro.xml file if none exists yet",
        default=False,
    )

    _HOOK_RETRY_COUNT = 0
    if not install_better_exporter_hooks():
        if not bpy.app.timers.is_registered(_deferred_hook_timer):
            bpy.app.timers.register(_deferred_hook_timer, first_interval=0.3)

    if _on_load_post not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load_post)


def unregister():
    if _on_load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load_post)

    if bpy.app.timers.is_registered(_deferred_hook_timer):
        try:
            bpy.app.timers.unregister(_deferred_hook_timer)
        except Exception:
            pass

    uninstall_better_exporter_hooks()

    for prop in _SCENE_PROPS:
        if hasattr(bpy.types.Scene, prop):
            delattr(bpy.types.Scene, prop)

    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass

