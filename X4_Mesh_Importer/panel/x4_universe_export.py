import bpy
import os
import xml.etree.ElementTree as ET
import re
from pathlib import Path
from bpy_extras.io_utils import ExportHelper
from .. import x4_mod_paths
from .. import x4_material_import
from . import x4_star_tools
from . import x4_planet_crafter

UI_CATEGORY = x4_mod_paths.CLUSTER_UI_CATEGORY
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
ET.register_namespace("xsi", XSI_NS)

_BASEGAME_MAT_CACHE = {
    "sig": None,
    "pairs": set(),
}

_BUILTIN_FALLBACK_BASEGAME_MATS = frozenset({
    ("p1", "staratlas_additive"),
    ("p1", "staratlas_additive_02"),
    ("p1", "backgroundstars_v2"),
    ("p1", "p1_env_bg_vertexcolor"),
    ("p1", "multimat"),
    ("p2multimat", "p2_multimat_01"),
})

_COL_SEL_EXTRACT_RE = re.compile(r"collection\[@name=['\"]([^'\"]+)['\"]\]", re.IGNORECASE)
_MAT_SEL_EXTRACT_RE = re.compile(r"material\[@name=['\"]([^'\"]+)['\"]\]", re.IGNORECASE)

_IN_UNIVERSE_EXPORT_WRAPPER = False
_ORIG_EGO_EXPORT_EXECUTE = None


def _get_assets_xml_path_from_blend(blend_filepath: str):
    if not blend_filepath:
        return None
    p = Path(blend_filepath)
    return str(p.with_suffix(".xml"))


def _natural_xml_light_sort_key(elem):
    tag = (elem.tag or "").lower()
    name = (elem.get("name") or "").strip()
    lname = name.lower()
    if tag == "ambient":
        group = 0
    elif tag == "omni" and not lname.startswith("smallstar_"):
        group = 1
    elif tag in ("box", "spot", "arealight"):
        group = 2
    elif tag == "star":
        group = 3
    else:
        group = 2
    nat_parts = [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]
    return (group, nat_parts)


def _schedule_deferred_data_xml_sync(data_xml_path: str, pre_mtime: float, export_stars: bool, max_seconds: float = 45.0):
    import time
    start_t = time.time()

    def _poll_timer():
        if (time.time() - start_t) > max_seconds:
            return None
        if os.path.isfile(data_xml_path):
            try:
                mt = os.path.getmtime(data_xml_path)
                if mt > pre_mtime:
                    with open(data_xml_path, "rb") as fp:
                        fp.seek(0, os.SEEK_END)
                        sz = fp.tell()
                        if sz > 100:
                            fp.seek(max(0, sz - 160))
                            tail = fp.read().decode("utf-8", errors="ignore")
                            if "</components>" in tail or "</component>" in tail:
                                ok, msg = sync_cluster_xml_logic(
                                    data_xml_path, context=bpy.context, export_stars=export_stars
                                )
                                print(f"INFO: Auto-synced converted Cluster XML '{data_xml_path}': {msg}")
                                return None
            except OSError:
                pass
        return 0.5

    try:
        bpy.app.timers.register(_poll_timer, first_interval=0.5)
    except Exception:
        pass

def get_default_export_path(context):
    blend_filepath = bpy.data.filepath
    if not blend_filepath:
        return None

    blend_path = Path(blend_filepath)
    blend_dir = blend_path.parent
    file_name = blend_path.stem

    addon_id = __package__.split('.')[0]
    prefs = context.preferences.addons[addon_id].preferences

    if hasattr(prefs, "p1_data_path") and prefs.p1_data_path and os.path.exists(prefs.p1_data_path):
        target_dir = Path(prefs.p1_data_path)
    else:
        if blend_dir.name == "p1[assets]":
            target_dir = blend_dir.parent / "p1[data]"
        else:
            target_dir = blend_dir.parent / "p1[data]"

    if not target_dir.exists():
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
        except:
            pass

    return str(target_dir / f"{file_name}.xml")

class X4_OT_UniverseExportWrapper(bpy.types.Operator):
    bl_idname = "x4.universe_export_wrapper"
    bl_label = "Export Cluster (XML)"
    bl_description = "Runs Egosoft export and synchronizes stars and omni lens effects"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        global _IN_UNIVERSE_EXPORT_WRAPPER
        import time

        blend_fp = bpy.data.filepath
        export_path = get_default_export_path(context)
        if not blend_fp or not export_path:
            self.report({'ERROR'}, "File not saved!")
            return {'CANCELLED'}

        assets_xml_path = _get_assets_xml_path_from_blend(blend_fp)
        export_stars_flag = bool(getattr(context.scene, "x4_export_stars_toggle", True))
        pre_export_time = os.path.getmtime(export_path) if os.path.exists(export_path) else 0

        if getattr(context, "window", None):
            context.window.cursor_set("WAIT")

        try:
            from . import x4_cluster_bakery
            repaired_uv2 = x4_cluster_bakery.repair_missing_nebula_uv2_in_scene(context.scene)
            if repaired_uv2:
                print(f"INFO: Auto-added missing 'uv2' layer to {repaired_uv2} nebula mesh(es) before Universe Export.")
        except Exception:
            pass

        if context.scene.get("x4sc_native_anticlip_active"):
            try:
                from ..sector_tools import cluster_backdrop as _x4sc_bd
                _x4sc_bd.restore_native_cluster_1to1(context.scene, context=context)
            except Exception:
                pass

        no_export_col_names = (
            "X4_Cluster_Backdrop (No Export)",
            x4_star_tools.STAR_PREVIEW_COL_NAME,
            "Nebula Spline (No Export)",
        )
        unlinked_col_names = []
        for cname in no_export_col_names:
            c_obj = bpy.data.collections.get(cname)
            if c_obj is not None:
                for p_obj in c_obj.objects:
                    x4_star_tools.apply_egosoft_skipexport(p_obj)
                if c_obj.name in context.scene.collection.children:
                    context.scene.collection.children.unlink(c_obj)
                    unlinked_col_names.append(cname)

        _IN_UNIVERSE_EXPORT_WRAPPER = True
        try:
            bpy.ops.ego_tools.export_data(write_xml=True)
        finally:
            _IN_UNIVERSE_EXPORT_WRAPPER = False
            fresh_scene = getattr(bpy.context, "scene", None)
            if fresh_scene is not None:
                for cname in unlinked_col_names:
                    fresh_col = bpy.data.collections.get(cname)
                    if fresh_col is not None and fresh_col.name not in fresh_scene.collection.children:
                        fresh_scene.collection.children.link(fresh_col)

        assets_synced = False
        assets_msg = ""
        if assets_xml_path and os.path.isfile(assets_xml_path):
            assets_synced, assets_msg = sync_cluster_xml_logic(
                assets_xml_path, context=bpy.context, export_stars=export_stars_flag
            )

        same_target = (
            assets_xml_path is not None
            and os.path.normcase(os.path.abspath(assets_xml_path)) == os.path.normcase(os.path.abspath(export_path))
        )
        if same_target:
            if getattr(bpy.context, "window", None):
                bpy.context.window.cursor_set("DEFAULT")
            self.report({'INFO'} if assets_synced else {'ERROR'}, assets_msg or "Export finished.")
            return {'FINISHED'} if assets_synced else {'CANCELLED'}

        max_wait = 30.0
        start_wait = time.time()
        ready = False

        while (time.time() - start_wait) < max_wait:
            if os.path.exists(export_path):
                try:
                    current_mtime = os.path.getmtime(export_path)
                    if current_mtime > pre_export_time:
                        with open(export_path, 'rb') as f:
                            f.seek(0, os.SEEK_END)
                            size = f.tell()
                            if size > 100:
                                f.seek(max(0, size - 160))
                                last_bytes = f.read().decode(errors='ignore')
                                if "</components>" in last_bytes or "</component>" in last_bytes:
                                    ready = True
                                    break
                except (IOError, OSError):
                    pass
            time.sleep(0.4)

        if getattr(bpy.context, "window", None):
            bpy.context.window.cursor_set("DEFAULT")

        if not ready:
            _schedule_deferred_data_xml_sync(export_path, pre_export_time, export_stars_flag, max_seconds=60.0)
            if assets_synced:
                self.report(
                    {'WARNING'},
                    f"Synced '{os.path.basename(assets_xml_path)}', waiting for P1 Converter to update p1[data] ({assets_msg})",
                )
                return {'FINISHED'}
            self.report({'ERROR'}, "Converter Timeout! Is 'P1 Converter LOCAL' running?")
            return {'CANCELLED'}

        time.sleep(0.2)
        ok, msg = sync_cluster_xml_logic(
            export_path, context=bpy.context, export_stars=export_stars_flag
        )
        self.report({'INFO'} if ok else {'ERROR'}, msg)
        return {'FINISHED'}


def _find_blender_light_for_xml_omni(omni_name):
    if not omni_name:
        return None
    direct = bpy.data.objects.get(omni_name)
    if direct is not None and direct.type == 'LIGHT':
        return direct
    clean_target = re.sub(r'\.\d+$', '', omni_name).lower()
    for obj in bpy.data.objects:
        if obj.type == 'LIGHT' and not obj.name.startswith("smallstar_"):
            if re.sub(r'\.\d+$', '', obj.name).lower() == clean_target:
                return obj
    return None


def _apply_blender_omni_to_xml_element(omni, b_light_obj):
    l_data = b_light_obj.data
    if l_data is None:
        return

    x4_star_tools.ensure_ambient_custom_prop(b_light_obj)
    is_ambient = x4_star_tools.is_cluster_ambient_light(b_light_obj)
    world_pos = x4_star_tools.get_true_world_position(b_light_obj)

    r_srgb = str(int(round(max(0.0, min(1.0, float(l_data.color[0]))) ** (1.0 / 2.2) * 255.0)))
    g_srgb = str(int(round(max(0.0, min(1.0, float(l_data.color[1]))) ** (1.0 / 2.2) * 255.0)))
    b_srgb = str(int(round(max(0.0, min(1.0, float(l_data.color[2]))) ** (1.0 / 2.2) * 255.0)))

    raw_rng = float(getattr(l_data, "cutoff_distance", 40.0) or 40.0)
    eff_int = x4_star_tools.compute_x4_omni_intensity_from_blender_light(l_data)
    int_str = "0" if eff_int <= 1.0e-4 else x4_star_tools.format_x4_value(eff_int)
    name_val = omni.get("name") or re.sub(r"\.\d+$", "", b_light_obj.name)

    if is_ambient:
        omni.tag = "ambient"
        saved_amb_rng = str(b_light_obj.get("x4_ambient_range") or "").strip()
        if saved_amb_rng:
            range_str = saved_amb_rng
        elif raw_rng >= 1.0e6:
            range_str = x4_star_tools.format_x4_coord(raw_rng)
        else:
            range_str = "1E+11"

        omni.attrib.clear()
        omni.set("name", name_val)
        omni.set("r", r_srgb)
        omni.set("g", g_srgb)
        omni.set("b", b_srgb)
        omni.set("range", range_str)
        omni.set("intensity", int_str)

        la_el = omni.find("lightanimations")
        if la_el is None:
            la_el = ET.Element("lightanimations")
            omni.insert(0, la_el)

        off_el = omni.find("offset")
        if world_pos.length > 1.0e-4:
            if off_el is None:
                off_el = ET.SubElement(omni, "offset")
            for q_ch in list(off_el.findall("quaternion")) + list(off_el.findall("rotation")):
                off_el.remove(q_ch)
            pos_el = off_el.find("position")
            if pos_el is None:
                pos_el = ET.SubElement(off_el, "position")
            pos_el.set("x", x4_star_tools.format_x4_coord(world_pos.x))
            pos_el.set("y", x4_star_tools.format_x4_coord(world_pos.z))
            pos_el.set("z", x4_star_tools.format_x4_coord(world_pos.y))
        elif off_el is not None:
            omni.remove(off_el)
        return

    omni.tag = "omni"
    shadow_str = "1" if getattr(l_data, "use_shadow", False) else "0"
    spec_str = x4_star_tools.format_x4_value(float(getattr(l_data, "specular_factor", 1.0)))
    le_str = str(b_light_obj.get("x4_lenseffect", "") or "").strip() or omni.get("lenseffect") or "none"

    if "x4_lighteffect" in b_light_obj:
        lighteff_str = "1" if int(b_light_obj["x4_lighteffect"]) else "0"
    else:
        lighteff_str = omni.get("lighteffect", "1")

    if "x4_trigger" in b_light_obj:
        trig_str = "1" if int(b_light_obj["x4_trigger"]) else "0"
    else:
        trig_str = "0" if le_str.lower() == "none" else "1"

    is_far_sun = world_pos.length > 1.0e5 or le_str.lower() != "none"
    if is_far_sun and raw_rng < 1.0e5:
        range_str = "1E+11"
    else:
        prev_rng = omni.get("range", "")
        try:
            prev_rng_f = float(prev_rng)
        except (ValueError, TypeError):
            prev_rng_f = -1.0
        if prev_rng and prev_rng_f > 0 and abs(prev_rng_f - raw_rng) / max(1.0, raw_rng) < 1.0e-4:
            range_str = prev_rng
        else:
            range_str = x4_star_tools.format_x4_coord(raw_rng) if raw_rng >= 1.0e7 else x4_star_tools.format_x4_value(raw_rng)

    sh_rng_str = str(b_light_obj.get("x4_shadowrange", "") or "").strip()
    if not sh_rng_str:
        prev_sh = omni.get("shadowrange", "")
        sh_rng_str = prev_sh if (prev_sh and not (is_far_sun and raw_rng < 1.0e5)) else range_str

    extra_attribs = {
        k: v for k, v in omni.attrib.items()
        if k not in {
            "name", "shadow", "r", "g", "b", "intensity", "specularintensity",
            "range", "shadowrange", "lighteffect", "lenseffect", "trigger"
        }
    }
    omni.attrib.clear()
    omni.set("name", name_val)
    omni.set("shadow", shadow_str)
    omni.set("r", r_srgb)
    omni.set("g", g_srgb)
    omni.set("b", b_srgb)
    omni.set("intensity", int_str)
    omni.set("specularintensity", spec_str)
    omni.set("range", range_str)
    omni.set("shadowrange", sh_rng_str)
    omni.set("lighteffect", lighteff_str)
    omni.set("lenseffect", le_str)
    omni.set("trigger", trig_str)
    for k, v in extra_attribs.items():
        omni.set(k, v)

    if world_pos.length > 1.0e-4:
        off_el = omni.find("offset")
        if off_el is None:
            off_el = ET.SubElement(omni, "offset")
        pos_el = off_el.find("position")
        if pos_el is None:
            pos_el = ET.SubElement(off_el, "position")
        pos_el.set("x", x4_star_tools.format_x4_coord(world_pos.x))
        pos_el.set("y", x4_star_tools.format_x4_coord(world_pos.z))
        pos_el.set("z", x4_star_tools.format_x4_coord(world_pos.y))


def sync_cluster_xml_logic(filepath, context=None, export_stars=True):
    try:
        ctx_eff = context or bpy.context
        if ctx_eff and getattr(ctx_eff, "view_layer", None):
            ctx_eff.view_layer.update()
    except Exception:
        pass
    star_objects = []
    if export_stars:
        star_objects = sorted(
            [obj for obj in bpy.data.objects if obj.name.startswith("smallstar_") and obj.type == 'LIGHT'],
            key=x4_star_tools.natural_sort_key,
        )

    try:
        tree = ET.parse(filepath)
        root = tree.getroot()

        lights_node = root.find(".//lights")
        if lights_node is None:
            comp_node = root.find("component")
            if comp_node is None:
                return False, "No <component> element found in exported XML."
            layers = comp_node.find("layers") or ET.SubElement(comp_node, "layers")
            layer = layers.find("layer") or ET.SubElement(layers, "layer")
            lights_node = ET.SubElement(layer, "lights")

        synced_omnis = 0
        synced_ambients = 0
        matched_blender_objs = set()

        for light_el in list(lights_node):
            if not isinstance(light_el.tag, str) or light_el.tag.lower() not in ("omni", "ambient"):
                continue
            omni_name = light_el.get("name", "")
            if omni_name.startswith("smallstar_"):
                lights_node.remove(light_el)
                continue

            b_light_obj = _find_blender_light_for_xml_omni(omni_name)
            if b_light_obj is not None:
                if b_light_obj.name in matched_blender_objs:
                    lights_node.remove(light_el)
                    continue
                matched_blender_objs.add(b_light_obj.name)
                _apply_blender_omni_to_xml_element(light_el, b_light_obj)
                if light_el.tag == "ambient":
                    synced_ambients += 1
                else:
                    synced_omnis += 1

        scene_point_lights = sorted(
            [
                obj for obj in bpy.data.objects
                if obj.type == 'LIGHT'
                and obj.data is not None
                and obj.data.type == 'POINT'
                and not obj.name.startswith("smallstar_")
                and not obj.get("x4_is_preview")
                and not obj.get("skipexport")
            ],
            key=x4_star_tools.natural_sort_key,
        )
        for b_light_obj in scene_point_lights:
            if b_light_obj.name not in matched_blender_objs:
                clean_nm = re.sub(r"\.\d+$", "", b_light_obj.name)
                if lights_node.find(f"omni[@name='{clean_nm}']") is None and lights_node.find(f"ambient[@name='{clean_nm}']") is None:
                    init_tag = "ambient" if x4_star_tools.is_cluster_ambient_light(b_light_obj) else "omni"
                    new_el = ET.SubElement(lights_node, init_tag, name=clean_nm)
                    _apply_blender_omni_to_xml_element(new_el, b_light_obj)
                    if new_el.tag == "ambient":
                        synced_ambients += 1
                    else:
                        synced_omnis += 1

        if export_stars:
            for old_star in list(lights_node.findall("star")):
                lights_node.remove(old_star)

            for obj in star_objects:
                l = obj.data
                world_pos = x4_star_tools.get_true_world_position(obj)
                star = ET.SubElement(lights_node, "star")

                star.set("x", x4_star_tools.format_x4_coord(world_pos.x))
                star.set("y", x4_star_tools.format_x4_coord(world_pos.z))
                star.set("z", x4_star_tools.format_x4_coord(world_pos.y))

                r, g, b = [str(int(round(c * 255))) for c in l.color]
                star.set("r", r)
                star.set("g", g)
                star.set("b", b)

                star.set("range", x4_star_tools.format_x4_value(l.cutoff_distance))
                star.set("intensity", x4_star_tools.format_x4_value(l.energy))
                star.set("specularintensity", x4_star_tools.format_x4_value(l.specular_factor))

        ordered_children = sorted(list(lights_node), key=_natural_xml_light_sort_key)
        lights_node[:] = ordered_children

        x4_star_tools.indent(root)
        xml_str = ET.tostring(root, encoding="utf-8").decode("utf-8")
        with open(filepath, 'w', encoding="utf-8") as f:
            f.write("<?xml version='1.0' encoding='utf-8'?>\n")
            f.write(xml_str)

        if export_stars:
            return True, f"Export successful: {synced_ambients} ambient(s), {synced_omnis} omni(s) and {len(star_objects)} smallstars synchronized."
        return True, f"Export successful: {synced_ambients} ambient(s) and {synced_omnis} omni(s) synchronized."
    except Exception as e:
        return False, f"Star/Omni XML Sync Error: {e}"


def split_collection_and_material_name(full_name, default_collection="planets"):
    raw = (full_name or "").strip()
    if not raw:
        return default_collection, "unnamed_material"

    if "." in raw:
        col_part, mat_part = raw.split(".", 1)
        if re.fullmatch(r"\d{3}", mat_part):
            return default_collection, col_part
        cleaned_mat = re.sub(r"\.\d{3}$", "", mat_part)
        if cleaned_mat:
            mat_part = cleaned_mat
        if col_part and mat_part:
            return col_part, mat_part

    return default_collection, raw


def _is_true_unpacked_x4_root(dir_path):
    if not dir_path or not os.path.isdir(dir_path):
        return False
    norm = os.path.normpath(dir_path)
    if os.path.isfile(os.path.join(norm, "content.xml")):
        return False
    parent_dir = os.path.dirname(norm)
    if parent_dir and parent_dir != norm and os.path.basename(parent_dir).lower() == "extensions":
        return False
    mat_lib = os.path.join(norm, "libraries", "material_library.xml")
    if not os.path.isfile(mat_lib):
        return False
    try:
        if os.path.getsize(mat_lib) > 100000:
            return True
    except OSError:
        pass
    return (
        os.path.isdir(os.path.join(norm, "maps"))
        or os.path.isfile(os.path.join(norm, "libraries", "wares.xml"))
    )


def _resolve_unpacked_basegame_root(context=None):
    ctx = context or getattr(bpy, "context", None)
    scene = getattr(ctx, "scene", None) if ctx else None

    raw_candidates = []
    if scene is not None:
        raw_candidates.append(getattr(scene, "x4_root_dir", ""))
        raw_candidates.append(getattr(scene, "x4_current_root_path", ""))
        cs_props = getattr(scene, "x4cs_props", None)
        if cs_props is not None:
            raw_candidates.append(getattr(cs_props, "root_path", ""))
        g_props = getattr(scene, "x4_galaxy_props", None)
        if g_props is not None:
            raw_candidates.append(getattr(g_props, "root_path", ""))
        raw_candidates.append(getattr(scene, "x4_current_xml_path", ""))

    raw_candidates.append(x4_mod_paths.get_remembered_unpacked_x4_root())
    raw_candidates.append(x4_mod_paths.get_saved_cluster_root_path())

    try:
        addon_id = __package__.split(".")[0]
        prefs_addons = getattr(getattr(ctx, "preferences", None), "addons", {})
        if addon_id in prefs_addons:
            prefs = prefs_addons[addon_id].preferences
            for attr in ("x4_Data_folder", "p1_assets_path", "p1_data_path"):
                raw_candidates.append(getattr(prefs, attr, ""))
    except Exception:
        pass

    seen = set()
    for raw in raw_candidates:
        norm = x4_mod_paths.normalize_mod_dir(raw)
        if not norm:
            continue
        p_obj = Path(norm)
        if p_obj.is_file():
            p_obj = p_obj.parent
        chain = (p_obj,) + tuple(p_obj.parents)[:4]
        for anc in chain:
            anc_str = os.path.normpath(str(anc))
            key = os.path.normcase(anc_str)
            if key in seen:
                continue
            seen.add(key)
            if _is_true_unpacked_x4_root(anc_str):
                return anc_str
    return ""


def _collect_library_material_pairs(lib_filepath, out_pairs):
    try:
        root = ET.parse(lib_filepath).getroot()
    except Exception:
        return
    if root is None or not isinstance(root.tag, str):
        return

    if root.tag.lower() == "diff":
        for op in root:
            if not isinstance(op.tag, str):
                continue
            op_tag = op.tag.lower()
            sel = op.get("sel", "") or ""
            col_m = _COL_SEL_EXTRACT_RE.search(sel)
            mat_m = _MAT_SEL_EXTRACT_RE.search(sel)
            col_sel = col_m.group(1).strip().lower() if col_m else ""
            mat_sel = mat_m.group(1).strip().lower() if mat_m else ""

            if op_tag in ("add", "replace"):
                for col_el in op.findall(".//collection"):
                    c_nm = (col_el.get("name") or "").strip().lower()
                    if c_nm:
                        for m_el in col_el.findall("material"):
                            m_nm = (m_el.get("name") or "").strip().lower()
                            if m_nm:
                                out_pairs.add((c_nm, m_nm))
                if col_sel:
                    for m_el in op.findall("material"):
                        m_nm = ((m_el.get("name") or "").strip().lower()) or mat_sel
                        if m_nm:
                            out_pairs.add((col_sel, m_nm))
            elif op_tag == "remove":
                if col_sel and mat_sel and "/propert" not in sel.lower():
                    out_pairs.discard((col_sel, mat_sel))
    else:
        for col_el in root.findall(".//collection"):
            c_nm = (col_el.get("name") or "").strip().lower()
            if not c_nm:
                continue
            for m_el in col_el.findall("material"):
                m_nm = (m_el.get("name") or "").strip().lower()
                if m_nm:
                    out_pairs.add((c_nm, m_nm))


def get_basegame_material_set(context=None):
    base_root = _resolve_unpacked_basegame_root(context=context)
    if not base_root:
        return set(_BUILTIN_FALLBACK_BASEGAME_MATS)

    lib_files = []
    base_lib_dir = os.path.join(base_root, "libraries")
    if os.path.isdir(base_lib_dir):
        try:
            for fn in sorted(os.listdir(base_lib_dir)):
                if fn.lower().startswith("material_library") and fn.lower().endswith(".xml"):
                    fp = os.path.join(base_lib_dir, fn)
                    if os.path.isfile(fp):
                        lib_files.append(fp)
        except OSError:
            pass

    ext_root = os.path.join(base_root, "extensions")
    if os.path.isdir(ext_root):
        try:
            for d_entry in sorted(os.listdir(ext_root)):
                if not d_entry.lower().startswith("ego_dlc_"):
                    continue
                dlc_lib_dir = os.path.join(ext_root, d_entry, "libraries")
                if not os.path.isdir(dlc_lib_dir):
                    continue
                for fn in sorted(os.listdir(dlc_lib_dir)):
                    if fn.lower().startswith("material_library") and fn.lower().endswith(".xml"):
                        fp = os.path.join(dlc_lib_dir, fn)
                        if os.path.isfile(fp):
                            lib_files.append(fp)
        except OSError:
            pass

    sig_items = []
    for fp in lib_files:
        try:
            sig_items.append((os.path.normcase(fp), os.path.getmtime(fp)))
        except OSError:
            pass
    sig = (os.path.normcase(base_root), tuple(sig_items))

    if _BASEGAME_MAT_CACHE["sig"] == sig:
        return _BASEGAME_MAT_CACHE["pairs"]

    pairs = set(_BUILTIN_FALLBACK_BASEGAME_MATS)
    for fp in lib_files:
        _collect_library_material_pairs(fp, pairs)

    _BASEGAME_MAT_CACHE["sig"] = sig
    _BASEGAME_MAT_CACHE["pairs"] = pairs
    return pairs


def is_basegame_material(mat_or_name, context=None):
    if mat_or_name is None:
        return False
    raw_name = mat_or_name if isinstance(mat_or_name, str) else getattr(mat_or_name, "name", "")
    raw_name = (raw_name or "").strip()
    if not raw_name:
        return False

    base_pairs = get_basegame_material_set(context=context)
    cleaned = re.sub(r"\.\d{3,}$", "", raw_name)

    candidates = [cleaned]
    if "." not in cleaned and "X" in cleaned:
        candidates.append(cleaned.replace("X", "."))
    for c_str in list(candidates):
        mapped = x4_material_import.P1_TO_P2_MAPPING.get(c_str)
        if mapped:
            candidates.append(mapped)

    for cand in candidates:
        col_n, mat_n = split_collection_and_material_name(cand)
        if (col_n.lower(), mat_n.lower()) in base_pairs:
            return True
    return False


def _get_scene_materials(scene):
    return x4_planet_crafter._get_scene_materials(scene)


def _get_export_candidate_materials(scene, context=None):
    return [
        m for m in _get_scene_materials(scene)
        if not is_basegame_material(m, context=context)
    ]


def _is_exportable_planet_material(mat):
    if not mat or not getattr(mat, "use_nodes", False) or not mat.node_tree:
        return False
    shader_type = mat.get("x4_shader", "NONE")
    ui_mod = x4_planet_crafter._get_ui_module_for_shader(shader_type)
    return bool(ui_mod and hasattr(ui_mod, "export_material_properties"))


def build_material_export_entry(mat, root_dir="", context=None):
    if not mat or not getattr(mat, "use_nodes", False) or not mat.node_tree:
        return None, f"Material '{getattr(mat, 'name', '?')}' has no shader nodes."

    if is_basegame_material(mat, context=context):
        return None, f"Material '{mat.name}' already exists in the X4 basegame and cannot be exported."

    shader_type = mat.get("x4_shader", "NONE")
    ui_mod = x4_planet_crafter._get_ui_module_for_shader(shader_type)
    if not ui_mod or not hasattr(ui_mod, "export_material_properties"):
        return None, f"Material '{mat.name}' has no exportable X4 planet shader ('{shader_type}')."

    props_list = ui_mod.export_material_properties(mat.node_tree.nodes, root_dir=root_dir)
    col_name, mat_name = split_collection_and_material_name(mat.name)

    blendmode = x4_planet_crafter._effective_blendmode(mat)
    has_explicit_priority = "x4_priority" in mat
    raw_priority = str(mat.get("x4_priority", "") or "").strip()
    priority = raw_priority if raw_priority else None

    return {
        "collection": col_name,
        "name": mat_name,
        "shader": shader_type,
        "blendmode": blendmode,
        "priority": priority,
        "has_explicit_priority": has_explicit_priority,
        "properties": props_list,
    }, None


def _find_child_by_name(parent, tag_name, target_name):
    for ch in parent:
        if ch.tag == tag_name and ch.get("name") == target_name:
            return ch
    target_lower = target_name.lower()
    for ch in parent:
        if ch.tag == tag_name and (ch.get("name") or "").lower() == target_lower:
            return ch
    return None


def _populate_material_element(mat_elem, entry, is_update=False):
    mat_elem.set("name", entry["name"])
    mat_elem.set("shader", entry["shader"])
    mat_elem.set("blendmode", entry["blendmode"])
    if not is_update or "preview" not in mat_elem.attrib:
        mat_elem.set("preview", "none")

    if entry.get("priority") is not None:
        mat_elem.set("priority", entry["priority"])
    elif is_update:
        mat_elem.attrib.pop("priority", None)

    old_props_idx = None
    for idx, ch in enumerate(list(mat_elem)):
        if ch.tag == "properties":
            if old_props_idx is None:
                old_props_idx = idx
            mat_elem.remove(ch)

    props_elem = ET.Element("properties")
    for prop_dict in entry["properties"]:
        ET.SubElement(props_elem, "property", **prop_dict)

    if old_props_idx is not None:
        mat_elem.insert(old_props_idx, props_elem)
    else:
        mat_elem.insert(0, props_elem)


def _upsert_into_collection(col_elem, entry):
    existing_mat = _find_child_by_name(col_elem, "material", entry["name"])
    if existing_mat is not None:
        _populate_material_element(existing_mat, entry, is_update=True)
        return "updated"
    new_mat = ET.SubElement(col_elem, "material")
    _populate_material_element(new_mat, entry, is_update=False)
    return "added"


def upsert_materials_into_xml(filepath, entries):
    abs_fp = os.path.abspath(bpy.path.abspath(filepath))
    parent_dir = os.path.dirname(abs_fp)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)

    tree = None
    root = None
    if os.path.exists(abs_fp) and os.path.getsize(abs_fp) > 0:
        tree = ET.parse(abs_fp)
        root = tree.getroot()

    if root is None:
        root = ET.Element(
            "materiallibrary",
            {f"{{{XSI_NS}}}noNamespaceSchemaLocation": "material_library.xsd"},
        )
        tree = ET.ElementTree(root)
    elif root.tag.lower() == "materials":
        legacy_mats = [ch for ch in list(root) if ch.tag == "material"]
        for ch in legacy_mats:
            root.remove(ch)
        root.tag = "materiallibrary"
        if legacy_mats:
            first_col = entries[0]["collection"] if entries else "planets"
            col_el = _find_child_by_name(root, "collection", first_col)
            if col_el is None:
                col_el = ET.SubElement(root, "collection", name=first_col)
            for lm in legacy_mats:
                col_el.append(lm)

    added_count = 0
    updated_count = 0

    if root.tag.lower() == "diff":
        for entry in entries:
            col_name = entry["collection"]
            mat_name = entry["name"]

            target_col = None
            for col in root.findall(".//collection"):
                if col.get("name") == col_name or (col.get("name") or "").lower() == col_name.lower():
                    target_col = col
                    break

            if target_col is not None:
                res = _upsert_into_collection(target_col, entry)
                if res == "updated":
                    updated_count += 1
                else:
                    added_count += 1
                continue

            target_add_col = None
            col_sel_re = re.compile(rf"collection\[@name=['\"]{re.escape(col_name)}['\"]\]", re.IGNORECASE)
            for op_node in root:
                if op_node.tag.lower() in ("add", "replace") and col_sel_re.search(op_node.get("sel", "")):
                    existing_m = _find_child_by_name(op_node, "material", mat_name)
                    if existing_m is not None:
                        _populate_material_element(existing_m, entry, is_update=True)
                        updated_count += 1
                        target_add_col = True
                        break
                    if op_node.tag.lower() == "add" and "material" not in op_node.get("sel", "").lower():
                        target_add_col = op_node

            if target_add_col is True:
                continue
            if target_add_col is not None:
                new_mat = ET.SubElement(target_add_col, "material")
                _populate_material_element(new_mat, entry, is_update=False)
                added_count += 1
                continue

            lib_add = None
            for op_node in root:
                if op_node.tag.lower() == "add" and op_node.get("sel", "").strip() == "/materiallibrary":
                    lib_add = op_node
                    break
            if lib_add is None:
                lib_add = ET.SubElement(root, "add", sel="/materiallibrary")
            new_col = ET.SubElement(lib_add, "collection", name=col_name)
            new_mat = ET.SubElement(new_col, "material")
            _populate_material_element(new_mat, entry, is_update=False)
            added_count += 1
    else:
        for entry in entries:
            col_name = entry["collection"]
            col_elem = _find_child_by_name(root, "collection", col_name)
            if col_elem is None:
                col_elem = ET.SubElement(root, "collection", name=col_name)
            res = _upsert_into_collection(col_elem, entry)
            if res == "updated":
                updated_count += 1
            else:
                added_count += 1

    ET.indent(tree, space="  ")
    tree.write(abs_fp, encoding="utf-8", xml_declaration=True)
    return added_count, updated_count


def _default_mat_export_filepath(context):
    last_fp = getattr(context.scene, "x4_last_mat_lib_filepath", "")
    if last_fp:
        return last_fp
    root_dir = getattr(context.scene, "x4_root_dir", "")
    if root_dir and os.path.isdir(bpy.path.abspath(root_dir)):
        cand = os.path.join(bpy.path.abspath(root_dir), "libraries", "material_library.xml")
        return cand
    return "material_library.xml"


class X4_OT_ExportPlanetMaterial(bpy.types.Operator, ExportHelper):
    bl_idname = "x4.export_planet_material"
    bl_label = "Export Active Material (XML)"
    bl_description = "Exports or updates the active planet material (Collection.Materialname) in an X4 Material Library XML"

    filename_ext = ".xml"
    filter_glob: bpy.props.StringProperty(default="*.xml", options={'HIDDEN'})

    def invoke(self, context, event):
        obj = context.active_object
        mat = getattr(obj, "active_material", None) if obj else None
        if not mat or not getattr(mat, "use_nodes", False):
            self.report({'ERROR'}, "No active material with shader nodes found!")
            return {'CANCELLED'}
        if is_basegame_material(mat, context=context):
            self.report({'ERROR'}, f"Active material '{mat.name}' already exists in the X4 basegame and cannot be exported.")
            return {'CANCELLED'}
        if not _is_exportable_planet_material(mat):
            self.report({'ERROR'}, f"Active material '{mat.name}' has no exportable X4 planet shader.")
            return {'CANCELLED'}
        if not self.filepath:
            self.filepath = _default_mat_export_filepath(context)
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        obj = context.active_object
        mat = getattr(obj, "active_material", None) if obj else None
        if not mat or not getattr(mat, "use_nodes", False):
            self.report({'ERROR'}, "No active material with shader nodes found!")
            return {'CANCELLED'}

        root_dir = getattr(context.scene, "x4_root_dir", "")
        entry, err = build_material_export_entry(mat, root_dir=root_dir, context=context)
        if err or not entry:
            self.report({'ERROR'}, err or "Export failed.")
            return {'CANCELLED'}

        try:
            added, updated = upsert_materials_into_xml(self.filepath, [entry])
        except Exception as exc:
            self.report({'ERROR'}, f"Failed to write Material Library XML: {exc}")
            return {'CANCELLED'}

        context.scene.x4_last_mat_lib_filepath = self.filepath
        action_word = "updated" if updated else "added"
        self.report(
            {'INFO'},
            f"Material '{entry['collection']}.{entry['name']}' (blendmode={entry['blendmode']}) {action_word} in: {self.filepath}"
        )
        return {'FINISHED'}


class X4_OT_MarkScenePlanetMaterials(bpy.types.Operator):
    bl_idname = "x4.mark_scene_planet_materials"
    bl_label = "Mark Scene Materials"
    bl_description = "Quickly mark or unmark scene materials for batch export"
    bl_options = {'REGISTER', 'UNDO'}

    mode: bpy.props.EnumProperty(
        items=[
            ('PLANETS', "All Planet Materials", "Mark all exportable X4 planet materials in the scene"),
            ('ALL', "All Materials", "Mark all materials in the scene"),
            ('NONE', "Unmark All", "Unmark all materials in the scene"),
        ],
        default='PLANETS',
    )

    def execute(self, context):
        for mat in _get_scene_materials(context.scene):
            if is_basegame_material(mat, context=context):
                mat.x4_export_marked = False
                continue
            if self.mode == 'NONE':
                mat.x4_export_marked = False
            elif self.mode == 'ALL':
                mat.x4_export_marked = True
            elif self.mode == 'PLANETS':
                mat.x4_export_marked = _is_exportable_planet_material(mat)
        return {'FINISHED'}


class X4_OT_ExportMarkedPlanetMaterials(bpy.types.Operator, ExportHelper):
    bl_idname = "x4.export_marked_planet_materials"
    bl_label = "Export marked materials"
    bl_description = "Exports or updates all checked custom scene materials (Collection.Materialname) into the selected X4 Material Library XML"

    filename_ext = ".xml"
    filter_glob: bpy.props.StringProperty(default="*.xml", options={'HIDDEN'})

    def invoke(self, context, event):
        scene_mats = _get_export_candidate_materials(context.scene, context=context)
        marked = [m for m in scene_mats if getattr(m, "x4_export_marked", False)]
        if not marked:
            self.report({'WARNING'}, "No custom materials marked! Check at least one material in the Scene Materials list.")
            return {'CANCELLED'}
        exportable = [m for m in marked if _is_exportable_planet_material(m)]
        if not exportable:
            self.report({'ERROR'}, "None of the marked materials have an exportable X4 planet shader assigned.")
            return {'CANCELLED'}
        if not self.filepath:
            self.filepath = _default_mat_export_filepath(context)
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        root_dir = getattr(context.scene, "x4_root_dir", "")
        scene_mats = _get_export_candidate_materials(context.scene, context=context)
        marked = [m for m in scene_mats if getattr(m, "x4_export_marked", False)]
        if not marked:
            self.report({'WARNING'}, "No custom materials marked for export.")
            return {'CANCELLED'}

        entries = []
        skipped = []
        for mat in marked:
            entry, err = build_material_export_entry(mat, root_dir=root_dir, context=context)
            if entry is not None:
                entries.append(entry)
            else:
                skipped.append(mat.name)

        if not entries:
            self.report({'ERROR'}, "None of the marked materials have an exportable X4 planet shader assigned.")
            return {'CANCELLED'}

        try:
            added, updated = upsert_materials_into_xml(self.filepath, entries)
        except Exception as exc:
            self.report({'ERROR'}, f"Failed to write Material Library XML: {exc}")
            return {'CANCELLED'}

        context.scene.x4_last_mat_lib_filepath = self.filepath
        msg = f"Exported {len(entries)} material(s) ({added} added, {updated} updated) -> {self.filepath}"
        if skipped:
            msg += f" | Skipped {len(skipped)} non-planet material(s)"
        self.report({'INFO'}, msg)
        return {'FINISHED'}


def draw_material_export_section(layout, context):
    obj = context.active_object
    active_mat = getattr(obj, "active_material", None) if obj else None
    active_mat_exportable = (
        _is_exportable_planet_material(active_mat)
        and not is_basegame_material(active_mat, context=context)
    )

    box_exp = layout.box()
    box_exp.label(text="Material Export Options:", icon='MATERIAL')
    box_exp.prop(context.scene, "x4_root_dir", text="X4 Root / Mod Path")

    if active_mat_exportable:
        box_exp.operator("x4.export_planet_material", text="Export Active Material (XML)", icon='FILE_SCRIPT')

    scene_mats = _get_export_candidate_materials(context.scene, context=context)
    marked_count = sum(1 for m in scene_mats if getattr(m, "x4_export_marked", False))
    exportable_marked = sum(
        1 for m in scene_mats
        if getattr(m, "x4_export_marked", False) and _is_exportable_planet_material(m)
    )

    col_box = box_exp.box()
    row_hdr = col_box.row(align=True)
    is_open = getattr(context.scene, "x4_mat_export_list_expanded", False)
    tri_icon = 'TRIA_DOWN' if is_open else 'TRIA_RIGHT'
    row_hdr.prop(
        context.scene,
        "x4_mat_export_list_expanded",
        text=f"Scene Materials ({marked_count}/{len(scene_mats)} marked)",
        icon=tri_icon,
        emboss=False,
    )

    if is_open:
        if not scene_mats:
            col_box.label(text="No custom materials in scene.", icon='INFO')
        else:
            row_sel = col_box.row(align=True)
            op_p = row_sel.operator("x4.mark_scene_planet_materials", text="Planet Mats", icon='WORLD')
            op_p.mode = 'PLANETS'
            op_a = row_sel.operator("x4.mark_scene_planet_materials", text="All", icon='CHECKBOX_HLT')
            op_a.mode = 'ALL'
            op_n = row_sel.operator("x4.mark_scene_planet_materials", text="None", icon='CHECKBOX_DEHLT')
            op_n.mode = 'NONE'

            list_col = col_box.column(align=True)
            for m in scene_mats:
                row_m = list_col.row(align=True)
                is_exp = _is_exportable_planet_material(m)
                row_m.prop(m, "x4_export_marked", text=m.name)
                sh_tag = m.get("x4_shader", "")
                if is_exp:
                    short_sh = sh_tag.replace("p1_planet_", "").replace("atmosphere_scattering", "atmo")
                    bm_short = x4_planet_crafter._effective_blendmode(m).replace("PLANET_ATMOSPHERE", "PLANET_ATMO")
                    sub = row_m.row(align=True)
                    sub.alignment = 'RIGHT'
                    sub.enabled = False
                    sub.label(text=f"[{short_sh} | {bm_short}]")
                else:
                    sub = row_m.row(align=True)
                    sub.alignment = 'RIGHT'
                    sub.enabled = False
                    sub.label(text="[non-planet]")

    row_batch = box_exp.row()
    row_batch.scale_y = 1.25
    row_batch.enabled = exportable_marked > 0
    row_batch.operator("x4.export_marked_planet_materials", text="Export marked materials", icon='EXPORT')


class X4_OT_SyncClusterLightsOnly(bpy.types.Operator, ExportHelper):
    bl_idname = "x4.sync_cluster_lights_xml"
    bl_label = "Sync Suns & Stars Only (XML)"
    bl_description = "Updates <lights> (Omni suns with lenseffects placed above all smallstars) directly in an existing Cluster XML without re-exporting geometry"
    bl_options = {'REGISTER'}

    filename_ext = ".xml"
    filter_glob: bpy.props.StringProperty(default="*.xml", options={'HIDDEN'})

    def invoke(self, context, event):
        cur_xml = getattr(context.scene, "x4_current_xml_path", "")
        if cur_xml and os.path.isfile(cur_xml):
            self.filepath = cur_xml
        else:
            def_p = get_default_export_path(context)
            if def_p:
                self.filepath = def_p
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        if not self.filepath or not os.path.isfile(self.filepath):
            self.report({'ERROR'}, f"Target Cluster XML does not exist: {self.filepath}")
            return {'CANCELLED'}
        export_stars_flag = bool(getattr(context.scene, "x4_export_stars_toggle", True))
        ok, msg = sync_cluster_xml_logic(self.filepath, context=context, export_stars=export_stars_flag)
        self.report({'INFO'} if ok else {'ERROR'}, msg)
        return {'FINISHED'} if ok else {'CANCELLED'}


def _find_ego_export_data_cls():
    import sys
    try:
        from ego_tools.operators import ego_exporter_op
        return ego_exporter_op.EgoExportData
    except Exception:
        pass
    for mod in list(sys.modules.values()):
        mname = getattr(mod, "__name__", "") or ""
        if mname.endswith("ego_exporter_op") and hasattr(mod, "EgoExportData"):
            return getattr(mod, "EgoExportData")
    return None


def _install_ego_tools_export_hook():
    global _ORIG_EGO_EXPORT_EXECUTE
    try:
        cls = _find_ego_export_data_cls()
        if cls is None:
            return
        if getattr(cls.execute, "_x4_cluster_hooked", False):
            return
        _ORIG_EGO_EXPORT_EXECUTE = cls.execute

        def _hooked_ego_execute(self, context):
            if _IN_UNIVERSE_EXPORT_WRAPPER or not getattr(self, "write_xml", False):
                return _ORIG_EGO_EXPORT_EXECUTE(self, context)

            scn = getattr(context, "scene", None) or getattr(bpy.context, "scene", None)
            is_cluster = x4_mod_paths.is_celestialbody_scene(scn)
            if not is_cluster:
                return _ORIG_EGO_EXPORT_EXECUTE(self, context)

            blend_fp = bpy.data.filepath
            assets_xml_path = _get_assets_xml_path_from_blend(blend_fp)
            data_xml_path = get_default_export_path(context)
            export_stars_flag = bool(getattr(scn, "x4_export_stars_toggle", True))
            pre_data_mtime = os.path.getmtime(data_xml_path) if (data_xml_path and os.path.isfile(data_xml_path)) else 0.0

            res = _ORIG_EGO_EXPORT_EXECUTE(self, context)

            if assets_xml_path and os.path.isfile(assets_xml_path):
                ok, msg = sync_cluster_xml_logic(
                    assets_xml_path, context=bpy.context, export_stars=export_stars_flag
                )
                print(f"INFO: Auto-synced Cluster lights & stars in '{assets_xml_path}': {msg}")

            if data_xml_path and (
                not assets_xml_path
                or os.path.normcase(os.path.abspath(data_xml_path)) != os.path.normcase(os.path.abspath(assets_xml_path))
            ):
                _schedule_deferred_data_xml_sync(data_xml_path, pre_data_mtime, export_stars_flag, max_seconds=60.0)

            return res

        _hooked_ego_execute._x4_cluster_hooked = True
        cls.execute = _hooked_ego_execute
    except Exception as exc:
        print(f"DEBUG: Could not install ego_tools cluster export hook: {exc}")


def _uninstall_ego_tools_export_hook():
    global _ORIG_EGO_EXPORT_EXECUTE
    if _ORIG_EGO_EXPORT_EXECUTE is not None:
        try:
            cls = _find_ego_export_data_cls()
            if cls is not None:
                cls.execute = _ORIG_EGO_EXPORT_EXECUTE
        except Exception:
            pass
        _ORIG_EGO_EXPORT_EXECUTE = None


class X4_PT_UniverseExportPanel(bpy.types.Panel):
    bl_label = "X4 Universe Export"
    bl_idname = "X4_PT_universe_export_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 5
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return x4_mod_paths.is_cluster_scene_context(context)

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        export_path = get_default_export_path(context)

        box_cluster = layout.box()
        box_cluster.label(text="Cluster Export:", icon='WORLD')
        box_cluster.prop(scene, "x4_export_stars_toggle", text="Export Stars")

        row = box_cluster.row()
        row.scale_y = 2.0
        row.enabled = export_path is not None
        row.operator("x4.universe_export_wrapper", text="Export Cluster (XML)", icon='EXPORT')
        box_cluster.operator("x4.sync_cluster_lights_xml", text="Sync Suns & Stars Only (XML)", icon='LIGHT_SUN')

        layout.separator()
        draw_material_export_section(layout, context)


classes = (
    X4_OT_UniverseExportWrapper,
    X4_OT_SyncClusterLightsOnly,
    X4_OT_ExportPlanetMaterial,
    X4_OT_MarkScenePlanetMaterials,
    X4_OT_ExportMarkedPlanetMaterials,
    X4_PT_UniverseExportPanel,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    _install_ego_tools_export_hook()

    bpy.types.Scene.x4_export_stars_toggle = bpy.props.BoolProperty(
        name="Export Stars",
        description="Toggles exporting background stars into the XML file",
        default=True
    )
    bpy.types.Material.x4_export_marked = bpy.props.BoolProperty(
        name="Mark for Export",
        description="Select this material to be included when clicking 'Export marked materials'",
        default=False,
    )
    if not hasattr(bpy.types.Scene, "x4_root_dir"):
        bpy.types.Scene.x4_root_dir = bpy.props.StringProperty(
            name="X4 Root Directory",
            description="Root directory of X4 or your mod. Paths will be resolved relative to it.",
            subtype='DIR_PATH',
            default="",
        )
    bpy.types.Scene.x4_mat_export_list_expanded = bpy.props.BoolProperty(
        name="Scene Materials",
        description="Expand or collapse the list of scene materials to export",
        default=False,
    )
    bpy.types.Scene.x4_last_mat_lib_filepath = bpy.props.StringProperty(
        name="Last Material Library File",
        description="Last selected X4 Material Library XML file",
        subtype='FILE_PATH',
        default="",
    )


def unregister():
    _uninstall_ego_tools_export_hook()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

    if hasattr(bpy.types.Material, "x4_export_marked"):
        del bpy.types.Material.x4_export_marked
    for s_attr in ("x4_export_stars_toggle", "x4_mat_export_list_expanded", "x4_last_mat_lib_filepath"):
        if hasattr(bpy.types.Scene, s_attr):
            delattr(bpy.types.Scene, s_attr)


if __name__ == "__main__":
    register()

