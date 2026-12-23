import bpy
import os
import re
import xml.etree.ElementTree as ET
from ..shaders import x4_shader_utils as shader_utils

DEFAULT_CLASS_PAINT_SCALES = {
    "ship_s": 1.0,
    "ship_m": 4.0,
    "ship_l": 16.0,
    "ship_xl": 32.0,
}

_DEFAULTS_SCALE_CACHE = {}
_TFILE_NAME_CACHE = {}
_PAINTMOD_LIST_CACHE = {}


def _load_tfile_pages(root_path):
    try:
        locale = bpy.app.translations.locale.lower()
    except Exception:
        locale = ""

    preferred = ["0001-l049.xml", "0001-l044.xml"] if locale.startswith("de") else ["0001-l044.xml", "0001-l049.xml"]
    t_files = []
    target_name = preferred[0]

    t_dir = os.path.join(root_path, "t") if root_path else ""
    if t_dir and os.path.exists(t_dir):
        for cand in preferred:
            fp = os.path.join(t_dir, cand)
            if os.path.exists(fp):
                t_files.append(fp)
                target_name = cand
                break

        if not t_files:
            for fn in sorted(os.listdir(t_dir)):
                if fn.startswith("0001-") and fn.endswith(".xml"):
                    t_files.append(os.path.join(t_dir, fn))
                    target_name = fn
                    break

    from .. import x4_mod_paths
    for _, ext_path in x4_mod_paths.get_extension_dirs(root_path):
        ext_t_dir = os.path.join(ext_path, "t")
        if not os.path.isdir(ext_t_dir):
            continue
        ext_t = os.path.join(ext_t_dir, target_name)
        if os.path.exists(ext_t):
            t_files.append(ext_t)
            continue
        for cand in preferred:
            alt_t = os.path.join(ext_t_dir, cand)
            if os.path.exists(alt_t):
                t_files.append(alt_t)
                break

    pages = {}
    for fp in t_files:
        try:
            tree = ET.parse(fp)
            for page in tree.getroot().findall(".//page"):
                pid = page.get("id")
                if not pid:
                    continue
                if pid not in pages:
                    pages[pid] = {}
                for t_node in page.findall("t"):
                    tid = t_node.get("id")
                    if tid and t_node.text is not None:
                        pages[pid][tid] = t_node.text
        except Exception:
            pass
    return pages


def _resolve_tfile_text(raw, pages, depth=0):
    if not raw or depth > 4:
        return raw or ""

    def _repl(m):
        pg, tid = m.group(1), m.group(2)
        val = pages.get(pg, {}).get(tid)
        if val is not None:
            return _resolve_tfile_text(val, pages, depth + 1)
        return m.group(0)

    out = re.sub(r'\{(\d+),(\d+)\}', _repl, raw)
    out = re.sub(r'\\\(.*?\\\)', '', out)
    return out.strip()


def get_paintmod_tfile_names(root_path):
    from .. import x4_mod_paths
    mod_locs = tuple(x4_mod_paths.get_mod_locations())
    if not root_path and not mod_locs:
        return {}

    try:
        locale = bpy.app.translations.locale.lower()
    except Exception:
        locale = ""

    cache_key = (root_path, locale, mod_locs)
    if cache_key in _TFILE_NAME_CACHE:
        return _TFILE_NAME_CACHE[cache_key]

    pages = _load_tfile_pages(root_path)
    names = {}
    ware_files = []
    if root_path:
        base_wares = os.path.join(root_path, "libraries", "wares.xml")
        if os.path.exists(base_wares):
            ware_files.append(base_wares)
    for _, ext_path in x4_mod_paths.get_extension_dirs(root_path):
        ew = os.path.join(ext_path, "libraries", "wares.xml")
        if os.path.exists(ew):
            ware_files.append(ew)

    for wf in ware_files:
        try:
            tree = ET.parse(wf)
            for w in tree.getroot().findall(".//ware"):
                wid = w.get("id", "")
                if wid and "paintmod" in wid.lower():
                    raw_name = w.get("name", "")
                    resolved = _resolve_tfile_text(raw_name, pages)
                    if resolved and "{" not in resolved:
                        names[wid] = resolved
        except Exception:
            pass

    _TFILE_NAME_CACHE[cache_key] = names
    return names


def detect_scene_ship_class(context):
    scene = getattr(context, "scene", None)
    if scene is None:
        return ""

    macro_cls = getattr(scene, "x4_current_macro_class", "").lower().strip()
    if macro_cls in DEFAULT_CLASS_PAINT_SCALES:
        return macro_cls

    xml_path = getattr(scene, "x4_current_xml_path", "").lower()
    if xml_path:
        for token, cls_name in (
            ("size_xl", "ship_xl"), ("_xl_", "ship_xl"),
            ("size_l", "ship_l"), ("_l_", "ship_l"),
            ("size_m", "ship_m"), ("_m_", "ship_m"),
            ("size_s", "ship_s"), ("_s_", "ship_s"),
        ):
            if token in xml_path:
                return cls_name

    for obj in scene.objects:
        if obj.type == 'MESH':
            m = re.search(r'_(xl|l|m|s)_', obj.name.lower())
            if m:
                return f"ship_{m.group(1)}"

    return macro_cls


def get_class_paint_scale(context, root_path=""):
    scene = getattr(context, "scene", None)
    override = getattr(scene, "x4_paintmod_ship_class", "AUTO") if scene else "AUTO"
    ship_cls = detect_scene_ship_class(context) if override == "AUTO" else override

    if not ship_cls:
        return 1.0

    if root_path:
        defaults_path = os.path.join(root_path, "libraries", "defaults.xml")
        if os.path.exists(defaults_path):
            cached = _DEFAULTS_SCALE_CACHE.get(defaults_path)
            if cached is None:
                cached = {}
                try:
                    tree = ET.parse(defaults_path)
                    for ds in tree.getroot().findall("dataset"):
                        ds_cls = ds.get("class", "").lower().strip()
                        p_node = ds.find(".//modification/paint")
                        if ds_cls and p_node is not None and p_node.get("scale"):
                            cached[ds_cls] = float(p_node.get("scale"))
                    _DEFAULTS_SCALE_CACHE[defaults_path] = cached
                except Exception:
                    cached = {}
            if ship_cls in cached:
                return cached[ship_cls]

    return DEFAULT_CLASS_PAINT_SCALES.get(ship_cls, 1.0)

P1_TO_P2_MAPPING = {
    "p1.multimat": "p2multimat.p2_multimat_01",
    "generic.generic_p1_hulltexture_01_aged": "p2generic.gen_p2_hulltexture_01_aged",
    "p1effects.p1_gradient_colour": "p2fx.fx_p2_gradientcolour_01",
    "generic.generic_p1_alphatexture": "p2generic.gen_p2_alphatexture_01",
    "p1paint.paint_logo": "p2paint.pnt_p2_logo_01",
    "p1paint.paint_idcode": "p2paint.pnt_p2_tailnumber_01",
    "generic.generic_p1_fx": "p2generic.gen_p2_fx_01",
    "p1.cockpit_glass_outside_01": "p2generic.gen_p2_cockpitglassoutside_01",
    "arcp1.cp1_modes": "p2fx.fx_p2_modetrim_01",
    "p1effects.p1_window_trim_01": "p2fx.fx_p2_windowtrim_01",
    "p1paint.paint_p1_decal_01": "p2generic.gen_p2_decal_01",
    "p1.cockpit_glass_inside_01": "p2generic.gen_p2_cockpitglassinside_01",
    "generic.generic_p1_int_lights_01": "p2interior.int_p2_lights_01",
    "generic.generic_wreck": "p2generic.gen_p2_wreck_01",
    "p1effects.p1_lightcone_soft": "p2fx.fx_p2_lightcones_01",
    "p1teladi.tel_p1_fx": "p2generic.gen_p2_fx_01_c",
}

def _get_paintmod_xml_files(root_path):
    from .. import x4_mod_paths
    files = []
    if root_path:
        base_xml = os.path.join(root_path, "libraries", "paintmods.xml")
        if os.path.exists(base_xml):
            files.append(base_xml)
    for _, ext_path in x4_mod_paths.get_extension_dirs(root_path):
        ext_xml = os.path.join(ext_path, "libraries", "paintmods.xml")
        if os.path.exists(ext_xml):
            files.append(ext_xml)
    return files


def get_paintmods_callback(self, context):
    items = [("NONE", "No paintmod selected", "")]
    root_path = getattr(context.scene, "x4_current_root_path", "")
    xml_files = _get_paintmod_xml_files(root_path)
    if not xml_files:
        return items

    use_tfiles = getattr(context.scene, "x4_paintmod_use_tfile_names", False)
    cache_sig = []
    for xf in xml_files:
        try:
            cache_sig.append((xf, os.path.getmtime(xf)))
        except OSError:
            cache_sig.append((xf, 0))
    cache_key = tuple(cache_sig)

    raw_list = _PAINTMOD_LIST_CACHE.get(cache_key)
    if raw_list is None:
        paint_by_ware = {}
        for xf in xml_files:
            try:
                tree = ET.parse(xf)
                for paint in tree.getroot().findall(".//paint"):
                    ware = paint.get("ware")
                    if not ware:
                        continue
                    pat_path = paint.get("pattern")
                    desc = f"Pattern: {pat_path} (scale={paint.get('scale', '1')})" if pat_path else ""
                    paint_by_ware[ware] = desc
            except Exception:
                pass
        raw_list = sorted(paint_by_ware.items(), key=lambda x: x[0])
        _PAINTMOD_LIST_CACHE[cache_key] = raw_list

    if use_tfiles:
        t_names = get_paintmod_tfile_names(root_path)
        for ware, desc in raw_list:
            t_name = t_names.get(ware)
            label = f"{ware} - {t_name}" if t_name else ware
            items.append((ware, label, desc))
    else:
        for ware, desc in raw_list:
            items.append((ware, ware, desc))

    return items


def _set_paintmod_color_tweaks(mat, active):
    nodes = mat.node_tree.nodes
    gamma_node = nodes.get("Global_Gamma_Tweak")
    sat_node = nodes.get("Global_Sat_Tweak")
    if active:
        if gamma_node is not None and "Gamma" in gamma_node.inputs:
            if "_x4_orig_gamma" not in mat:
                mat["_x4_orig_gamma"] = float(gamma_node.inputs["Gamma"].default_value)
            gamma_node.inputs["Gamma"].default_value = 1.0
        if sat_node is not None and "Saturation" in sat_node.inputs:
            if "_x4_orig_sat" not in mat:
                mat["_x4_orig_sat"] = float(sat_node.inputs["Saturation"].default_value)
            sat_node.inputs["Saturation"].default_value = 1.0
    else:
        if gamma_node is not None and "Gamma" in gamma_node.inputs and "_x4_orig_gamma" in mat:
            gamma_node.inputs["Gamma"].default_value = float(mat["_x4_orig_gamma"])
            del mat["_x4_orig_gamma"]
        if sat_node is not None and "Saturation" in sat_node.inputs and "_x4_orig_sat" in mat:
            sat_node.inputs["Saturation"].default_value = float(mat["_x4_orig_sat"])
            del mat["_x4_orig_sat"]


class X4_OT_ApplyPaintmod(bpy.types.Operator):
    bl_idname = "x4.apply_paintmod"
    bl_label = "Apply Paintmod to Materials"
    bl_description = "Applies the selected paintmod to all compatible materials in the scene"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        selected_mod = getattr(context.scene, "x4_selected_paintmod", "NONE")

        if selected_mod == "NONE":
            count = 0
            for mat in bpy.data.materials:
                if not mat.use_nodes:
                    continue
                if "PM_Active" in mat.node_tree.nodes:
                    mat.node_tree.nodes["PM_Active"].outputs[0].default_value = 0.0
                    _set_paintmod_color_tweaks(mat, False)
                    count += 1
                shader_utils.remove_pattern_overlay_from_material(mat)
            self.report({'INFO'}, f"Paintmod disabled on {count} materials.")
            return {'FINISHED'}

        root_path = getattr(context.scene, "x4_current_root_path", "")
        xml_files = _get_paintmod_xml_files(root_path)
        if not xml_files:
            self.report({'ERROR'}, "No root path / paintmods.xml found.")
            return {'CANCELLED'}

        hue, sat, bright, metal, smooth = None, 0.0, 0.0, 0.0, 0.0
        pattern_path = None
        pat_scale, pat_strength, pat_sharpness, pat_invert = 1.0, 1.0, 10.0, False
        pat_color = (1.0, 1.0, 1.0, 1.0)
        pat_alpha = 1.0

        try:
            paint_node = None
            for xf in reversed(xml_files):
                tree = ET.parse(xf)
                paint_node = tree.getroot().find(f".//paint[@ware='{selected_mod}']")
                if paint_node is not None:
                    break
            if paint_node is not None:
                hue = float(paint_node.get("hue")) if paint_node.get("hue") is not None else None
                sat = float(paint_node.get("saturation", "0.0"))
                bright = float(paint_node.get("brightness", "0.0"))
                metal = float(paint_node.get("metal", "0.0"))
                smooth = float(paint_node.get("smooth", "0.0"))

                pattern_path = paint_node.get("pattern")
                if pattern_path:
                    pat_scale = float(paint_node.get("scale", "1.0"))
                    pat_strength = float(paint_node.get("strength", "1.0"))
                    pat_sharpness = float(paint_node.get("sharpness", "10.0"))
                    pat_invert = paint_node.get("invert", "0").lower() in ("1", "true")
                    r = float(paint_node.get("red", "255")) / 255.0
                    g = float(paint_node.get("green", "255")) / 255.0
                    b = float(paint_node.get("blue", "255")) / 255.0
                    pat_alpha = float(paint_node.get("alpha", "255")) / 255.0
                    pat_color = (
                        shader_utils.srgb_to_linear(r),
                        shader_utils.srgb_to_linear(g),
                        shader_utils.srgb_to_linear(b),
                        1.0
                    )
        except Exception as e:
            self.report({'ERROR'}, f"Error reading paintmod values: {e}")
            return {'CANCELLED'}

        pattern_img = None
        total_scale = pat_scale
        if pattern_path:
            class_scale = get_class_paint_scale(context, root_path)
            total_scale = pat_scale * class_scale
            unpack_gz = getattr(context.scene, "x4_unpack_gz_textures", True)
            keep_unpacked = getattr(context.scene, "x4_keep_unpacked_textures", False)
            pattern_img = shader_utils.resolve_texture_image(
                pattern_path, root_path, is_data=True,
                unpack_gz=unpack_gz, keep_unpacked=keep_unpacked
            )
            if pattern_img is None:
                self.report({'WARNING'}, f"Pattern texture not found: {pattern_path}")

        count = 0
        pat_count = 0
        for mat in bpy.data.materials:
            if not mat.use_nodes:
                continue

            nodes = mat.node_tree.nodes
            if "PM_Active" in nodes:
                nodes["PM_Active"].outputs[0].default_value = 1.0

                if hue is not None:
                    nodes["PM_Has_Hue"].outputs[0].default_value = 1.0
                    nodes["PM_Hue_XML"].outputs[0].default_value = hue
                else:
                    nodes["PM_Has_Hue"].outputs[0].default_value = 0.0
                    nodes["PM_Hue_XML"].outputs[0].default_value = 0.0

                nodes["PM_Sat_Shift"].outputs[0].default_value = sat
                nodes["PM_Val_Shift"].outputs[0].default_value = bright
                nodes["PM_Metalness"].outputs[0].default_value = metal
                if "PM_Smoothness" in nodes:
                    nodes["PM_Smoothness"].outputs[0].default_value = smooth
                _set_paintmod_color_tweaks(mat, True)

                if pattern_img is not None:
                    if shader_utils.apply_pattern_overlay_to_material(
                        mat, pattern_img,
                        total_scale=total_scale,
                        strength=pat_strength,
                        sharpness=pat_sharpness,
                        invert=pat_invert,
                        pattern_color=pat_color,
                        pattern_alpha=pat_alpha
                    ):
                        pat_count += 1
                else:
                    shader_utils.remove_pattern_overlay_from_material(mat)

                count += 1

        if pattern_img is not None:
            self.report({'INFO'}, f"Paintmod '{selected_mod}' (scale={total_scale:.2f}m) applied to {count} materials ({pat_count} patterned).")
        else:
            self.report({'INFO'}, f"Paintmod '{selected_mod}' applied to {count} materials.")
        return {'FINISHED'}

class X4_OT_CleanupMaterials(bpy.types.Operator):
    bl_idname = "x4.cleanup_materials"
    bl_label = "Remove cloned materials"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        cleaned_slots = 0
        for obj in bpy.data.objects:
            if obj.type == 'MESH':
                for slot in obj.material_slots:
                    if slot.material:
                        name = slot.material.name
                        if len(name) > 4 and name[-4] == "." and name[-3:].isdigit():
                            base_name = name[:-4]
                            if base_name in bpy.data.materials:
                                slot.material = bpy.data.materials[base_name]
                                cleaned_slots += 1

        for mat in list(bpy.data.materials):
            real_users = mat.users
            if mat.use_fake_user: real_users -= 1
            if real_users <= 0: bpy.data.materials.remove(mat)
        return {'FINISHED'}

class X4_OT_GetP1Materials(bpy.types.Operator):
    bl_idname = "x4.get_p1_materials"
    bl_label = "Get p1-materials"

    def execute(self, context):
        all_mats = [mat.name for mat in bpy.data.materials]
        def draw(self, context):
            layout = self.layout
            for name in all_mats:
                if name in P1_TO_P2_MAPPING:
                    layout.label(text=f"READY: {name} -> {P1_TO_P2_MAPPING[name]}", icon='CHECKMARK')
                elif "p1" in name.lower():
                    layout.label(text=f"MISSING: {name}", icon='QUESTION')
        context.window_manager.popup_menu(draw, title="P1 Analysis", icon='INFO')
        return {'FINISHED'}

class X4_OT_ConvertP1ToP2(bpy.types.Operator):
    bl_idname = "x4.convert_p1_to_p2"
    bl_label = "Convert materials"
    def execute(self, context):
        from .. import x4_material_import
        for mat in list(bpy.data.materials):
            if mat.name in P1_TO_P2_MAPPING:
                target_name = P1_TO_P2_MAPPING[mat.name]
                mat.name = target_name
                if target_name == "p2multimat.p2_multimat_01":
                    x4_material_import.ensure_multimat_mesh_attributes(mat)
        return {'FINISHED'}


class X4_OT_ConvertToShaderMaterials(bpy.types.Operator):
    bl_idname = "x4.convert_to_shader_materials"
    bl_label = "Convert to Shader Materials"
    bl_description = "Checks all current materials by name against X4 material libraries and replaces them with X4 Shader Materials"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .. import x4_material_import
        res = x4_material_import.convert_existing_materials_to_shaders(context=context)
        if not res.get("ok"):
            self.report({'ERROR'}, res.get("error", "Material conversion failed."))
            return {'CANCELLED'}

        s_cnt = res.get("shader_count", 0)
        fb_cnt = res.get("fallback_count", 0)
        unmatched = res.get("unmatched", [])
        total = s_cnt + fb_cnt

        wm = getattr(context, "window_manager", None)
        if wm is not None:
            for win in wm.windows:
                if win.screen:
                    for area in win.screen.areas:
                        if area.type in {'VIEW_3D', 'NODE_EDITOR', 'PROPERTIES'}:
                            area.tag_redraw()

        if total == 0:
            if unmatched:
                self.report({'WARNING'}, f"No matching X4 shader materials found ({len(unmatched)} non-X4/unmatched material(s)).")
            else:
                self.report({'WARNING'}, "No materials found to convert.")
            return {'FINISHED'}

        parts = [f"{s_cnt} shader material(s)"]
        if fb_cnt:
            parts.append(f"{fb_cnt} diffuse fallback(s)")
        msg = f"Converted {', '.join(parts)}."
        if unmatched:
            msg += f" ({len(unmatched)} non-X4/unmatched skipped)"
        self.report({'INFO'}, msg)
        return {'FINISHED'}


classes = (
    X4_OT_CleanupMaterials,
    X4_OT_GetP1Materials,
    X4_OT_ConvertP1ToP2,
    X4_OT_ConvertToShaderMaterials,
    X4_OT_ApplyPaintmod
)
