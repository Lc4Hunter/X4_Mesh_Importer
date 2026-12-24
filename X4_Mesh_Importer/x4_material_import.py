import bpy
import os
import re
import gzip
import shutil
import xml.etree.ElementTree as ET
import importlib

P1_TO_P2_MAPPING = {
    "p1.multimat": "p2multimat.p2_multimat_01",
}


def ensure_multimat_mesh_attributes(mat):
    from .shaders import p2_multimat
    p2_multimat.ensure_multimat_mesh_attributes(mat)


def refresh_material_ao_factor(mat):
    from .shaders import x4_shader_utils
    x4_shader_utils.refresh_material_ao_factor(mat)


def load_or_unpack_texture(filepath, unpack_gz=True, keep_unpacked=False):
    target_dds = filepath if filepath.endswith(".dds") else filepath + ".dds"

    if os.path.exists(target_dds):
        return bpy.data.images.load(target_dds, check_existing=True)

    if unpack_gz:
        gz_candidates = [
            target_dds + ".gz",
            os.path.splitext(target_dds)[0] + ".gz"
        ]

        gz_path = None
        for cand in gz_candidates:
            if os.path.exists(cand):
                gz_path = cand
                break

        if gz_path:
            try:
                print(f"INFO: Unpacking compressed texture '{gz_path}' -> '{target_dds}'")
                with gzip.open(gz_path, 'rb') as f_in:
                    with open(target_dds, 'wb') as f_out:
                        shutil.copyfileobj(f_in, f_out)

                img = bpy.data.images.load(target_dds, check_existing=True)

                if not keep_unpacked:
                    img.pack()
                    try:
                        os.remove(target_dds)
                        print(f"DEBUG: Packed texture into blend and removed temp file '{target_dds}'")
                    except Exception as e_del:
                        print(f"WARNING: Could not remove temporary unpacked file '{target_dds}': {e_del}")

                return img
            except Exception as e:
                print(f"ERROR: Failed to unpack or load gz texture '{gz_path}': {e}")

    return None


_SEL_COL_RE = re.compile(r"collection\[@name=['\"]([^'\"]+)['\"]\]")
_SEL_MAT_RE = re.compile(r"material\[@name=['\"]([^'\"]+)['\"]\]")
_SEL_PROP_RE = re.compile(r"property\[@name=['\"]([^'\"]+)['\"]\]")


def _extract_prop_value(p):
    p_type = (p.get("type") or "").lower()
    r_attr, g_attr, b_attr = p.get("r"), p.get("g"), p.get("b")
    if (p_type == "color" or r_attr is not None) and r_attr is not None and g_attr is not None and b_attr is not None:
        a_attr = p.get("a")
        if a_attr is not None:
            return f"(color {r_attr} {g_attr} {b_attr} {a_attr})"
        return f"(color {r_attr} {g_attr} {b_attr})"
    return p.get("value")


def _extract_mat_props(node):
    raw_props = {p.get("name"): _extract_prop_value(p) for p in node.findall(".//property") if p.get("name")}
    props = dict(raw_props)
    for pk, pv in raw_props.items():
        kl = pk.lower()
        if kl not in props:
            props[kl] = pv
    return props


def _store_material(xml_cache, col_name, mat_node, override_name=None):
    m_name = override_name or mat_node.get("name")
    if not col_name or not m_name:
        return
    if col_name not in xml_cache:
        xml_cache[col_name] = {}
    xml_cache[col_name][m_name] = {
        "props": _extract_mat_props(mat_node),
        "shader": mat_node.get("shader"),
        "blendmode": mat_node.get("blendmode", "NONE"),
        "priority": mat_node.get("priority"),
    }


def _parse_material_selector(sel):
    if not sel:
        return None, None, None, False
    col_m = _SEL_COL_RE.search(sel)
    mat_m = _SEL_MAT_RE.search(sel)
    prop_m = _SEL_PROP_RE.search(sel)
    has_props = bool(re.search(r"/properties(?:/|$)", sel))
    return (
        col_m.group(1) if col_m else None,
        mat_m.group(1) if mat_m else None,
        prop_m.group(1) if prop_m else None,
        has_props,
    )


def _apply_material_diff_op(op_node, xml_cache):
    tag = op_node.tag.lower()
    col_name, mat_name, prop_name, has_props = _parse_material_selector(op_node.get("sel", ""))

    if tag == "add":
        if col_name and not mat_name:
            for mat_node in op_node.findall("material"):
                _store_material(xml_cache, col_name, mat_node)
        elif col_name and mat_name:
            entry = xml_cache.get(col_name, {}).get(mat_name)
            if entry is not None:
                entry["props"].update(_extract_mat_props(op_node))
        else:
            for col in op_node.findall(".//collection"):
                c_name = col.get("name")
                if not c_name:
                    continue
                for mat_node in col.findall("material"):
                    _store_material(xml_cache, c_name, mat_node)

    elif tag == "replace":
        if col_name and mat_name:
            if prop_name:
                entry = xml_cache.get(col_name, {}).get(mat_name)
                p_node = op_node.find("property") or op_node
                if entry is not None and p_node.get("name"):
                    val = p_node.get("value")
                    entry["props"][p_node.get("name")] = val
                    entry["props"][p_node.get("name").lower()] = val
            else:
                mat_node = op_node.find("material")
                if mat_node is not None:
                    _store_material(xml_cache, col_name, mat_node, override_name=mat_node.get("name") or mat_name)
                elif has_props or op_node.find("properties") is not None:
                    entry = xml_cache.get(col_name, {}).get(mat_name)
                    props_node = op_node.find("properties") or op_node
                    if entry is not None:
                        entry["props"] = _extract_mat_props(props_node)

    elif tag == "remove":
        if col_name and mat_name and not has_props and not prop_name:
            if col_name in xml_cache:
                xml_cache[col_name].pop(mat_name, None)


def _parse_material_library_file(lib_full_path, xml_cache):
    tree = ET.parse(lib_full_path)
    root = tree.getroot()
    if root.tag.lower() == "diff":
        for child in root:
            if child.tag.lower() in ("add", "replace", "remove"):
                _apply_material_diff_op(child, xml_cache)
    else:
        for col in root.findall(".//collection"):
            c_name = col.get("name")
            if not c_name:
                continue
            for mat_node in col.findall("material"):
                _store_material(xml_cache, c_name, mat_node)


def load_material_library_cache(context=None, root_path=""):
    from . import x4_mod_paths

    scene = getattr(context, "scene", None) if context else getattr(bpy.context, "scene", None)
    xml_p_scene = getattr(scene, "x4_current_xml_path", "") if scene else ""
    blend_fp = getattr(bpy.data, "filepath", "") or ""
    ref_doc_path = xml_p_scene or blend_fp

    eff_root = root_path or (getattr(scene, "x4_current_root_path", "") if scene else "")
    if not x4_mod_paths._has_unpacked_base_libraries(eff_root):
        fb_root = x4_mod_paths._find_fallback_unpacked_x4_root(current_root_path=eff_root, context=context)
        if fb_root:
            if eff_root:
                print(f"INFO: Base material_library.xml not unpacked in '{eff_root}', using unpacked X4 root '{fb_root}'.")
            eff_root = fb_root
        elif ref_doc_path:
            inferred = x4_mod_paths.infer_x4_root_path(ref_doc_path, current_root_path=eff_root, context=context)
            if x4_mod_paths._is_valid_x4_root(inferred):
                eff_root = inferred

    if eff_root and x4_mod_paths._has_unpacked_base_libraries(eff_root):
        x4_mod_paths.remember_unpacked_x4_root(eff_root)

    ext_dirs = x4_mod_paths.get_extension_dirs(eff_root, context=context, xml_path=ref_doc_path)
    xml_cache = {}
    search_dirs = []
    seen_dirs = set()

    def _add_lib_dir(dpath):
        if not dpath or not os.path.isdir(dpath):
            return
        key = os.path.normcase(os.path.abspath(dpath))
        if key not in seen_dirs:
            seen_dirs.add(key)
            search_dirs.append(dpath)

    if eff_root and os.path.exists(eff_root):
        _add_lib_dir(os.path.join(eff_root, "libraries"))
    if root_path and os.path.exists(root_path):
        _add_lib_dir(os.path.join(root_path, "libraries"))
    for _, ext_dir in ext_dirs:
        _add_lib_dir(os.path.join(ext_dir, "libraries"))

    if blend_fp:
        cur_dir = os.path.dirname(os.path.abspath(blend_fp))
        for _ in range(8):
            if not cur_dir:
                break
            cand_lib = os.path.join(cur_dir, "libraries")
            if os.path.isdir(cand_lib):
                _add_lib_dir(cand_lib)
                break
            parent_dir = os.path.dirname(cur_dir)
            if parent_dir == cur_dir:
                break
            cur_dir = parent_dir

    for lib_path in search_dirs:
        print(f"INFO: Scanning material libraries in '{lib_path}'")
        for filename in sorted(os.listdir(lib_path)):
            if filename.startswith("material_library") and filename.endswith(".xml"):
                try:
                    lib_full_path = os.path.join(lib_path, filename)
                    _parse_material_library_file(lib_full_path, xml_cache)
                except Exception as e:
                    print(f"ERROR: Failed to parse '{filename}': {e}")

    return eff_root, xml_cache


def _find_col_mat_in_cache(col_t, mat_t, xml_cache):
    if not col_t or not mat_t:
        return None, None
    canon_col = col_t
    col_dict = xml_cache.get(col_t)
    if col_dict is None:
        col_low = col_t.lower()
        for k, v in xml_cache.items():
            if k.lower() == col_low:
                canon_col = k
                col_dict = v
                break
    if col_dict is None:
        return None, None

    canon_mat = mat_t
    data = col_dict.get(mat_t)
    if data is None:
        mat_low = mat_t.lower()
        for k, v in col_dict.items():
            if k.lower() == mat_low:
                canon_mat = k
                data = v
                break
    if data is None:
        return None, None
    return f"{canon_col}.{canon_mat}", data


def _lookup_material_in_cache(mat_name, xml_cache):
    if not mat_name:
        return None, None, False

    if "." in mat_name:
        col_t, mat_t = mat_name.split(".", 1)
        canon_name, data = _find_col_mat_in_cache(col_t, mat_t, xml_cache)
        if data is not None:
            return canon_name, data, False

    stripped = re.sub(r'\.\d{3}$', '', mat_name)
    if stripped != mat_name and "." in stripped:
        col_t, mat_t = stripped.split(".", 1)
        canon_name, data = _find_col_mat_in_cache(col_t, mat_t, xml_cache)
        if data is not None:
            return canon_name, data, False

    if "." not in stripped and "X" in stripped:
        col_t, mat_t = stripped.split("X", 1)
        canon_name, data = _find_col_mat_in_cache(col_t, mat_t, xml_cache)
        if data is not None:
            return canon_name, data, True

    return None, None, False


def apply_x4_material_data(
    b_mat,
    data,
    eff_root,
    context=None,
    create_shader_mats=True,
    unpack_gz=True,
    keep_unpacked=False,
):
    from . import x4_mod_paths

    props = data["props"]
    shader = data["shader"].split('.')[0].lower() if data["shader"] else None
    blend_mode = data.get("blendmode") or "NONE"
    priority_val = data.get("priority")

    b_mat["x4_blendmode"] = blend_mode
    if priority_val is not None and str(priority_val).strip() != "":
        b_mat["x4_priority"] = str(priority_val).strip()
    elif "x4_priority" in b_mat:
        del b_mat["x4_priority"]

    for stale_key in ("_x4_orig_gamma", "_x4_orig_sat"):
        if stale_key in b_mat:
            del b_mat[stale_key]

    if create_shader_mats and shader:
        module_name = f"{__package__}.shaders.{shader}"
        try:
            utils_mod = importlib.import_module(f"{__package__}.shaders.x4_shader_utils")
            importlib.reload(utils_mod)
            if shader in ("p1_multimat", "p2_multimat"):
                p2_mm_mod = importlib.import_module(f"{__package__}.shaders.p2_multimat")
                importlib.reload(p2_mm_mod)
            shader_module = importlib.import_module(module_name)
            importlib.reload(shader_module)

            if hasattr(shader_module, 'build_shader'):
                print(f"DEBUG: Building material '{b_mat.name}' using '{shader}.py'")
                try:
                    shader_module.build_shader(
                        b_mat, props, eff_root, blend_mode,
                        unpack_gz=unpack_gz,
                        keep_unpacked=keep_unpacked
                    )
                except TypeError:
                    shader_module.build_shader(b_mat, props, eff_root, blend_mode)
                refresh_material_ao_factor(b_mat)
                return "shader"
            else:
                print(f"WARNING: Script '{shader}.py' found, but missing 'build_shader' function!")
        except ModuleNotFoundError:
            pass

    if "diffuse_map" in props:
        rel_p = props["diffuse_map"]
        scene = getattr(context, "scene", None) if context else getattr(bpy.context, "scene", None)
        xml_p = getattr(scene, "x4_current_xml_path", "") if scene else ""
        cand_p, gz_p = x4_mod_paths.resolve_texture_source(
            rel_p, root_path=eff_root, extensions=(".dds",),
            unpack_gz=False, xml_path=xml_p, context=context
        )
        if not cand_p:
            if "/" in str(eff_root) and "\\" not in str(eff_root):
                rel_p = rel_p.replace('\\', '/')
            cand_p = os.path.normpath(os.path.join(eff_root, rel_p)) if eff_root else rel_p
            if not os.path.splitext(cand_p)[1]:
                cand_p += ".dds"

        img = load_or_unpack_texture(
            cand_p,
            unpack_gz=unpack_gz,
            keep_unpacked=keep_unpacked
        )

        if img:
            print(f"DEBUG: Assigning fallback texture '{img.name}' to material '{b_mat.name}'")
            if "x4_shader" in b_mat:
                del b_mat["x4_shader"]
            b_mat.use_nodes = True
            nodes, links = b_mat.node_tree.nodes, b_mat.node_tree.links
            nodes.clear()

            out = nodes.new('ShaderNodeOutputMaterial')
            bsdf = nodes.new('ShaderNodeBsdfPrincipled')
            tex = nodes.new('ShaderNodeTexImage')

            bm_up = blend_mode.upper()
            b_mat.use_backface_culling = (
                "TWOSIDED" not in bm_up
                and "ADDITIVE" not in bm_up
                and "SCREEN" not in bm_up
            )
            if "ALPHA" in bm_up or "ADDITIVE" in bm_up:
                if hasattr(b_mat, "blend_method"):
                    b_mat.blend_method = 'BLEND'
                if hasattr(b_mat, "shadow_method"):
                    b_mat.shadow_method = 'NONE'

            try:
                tex.image = img
                if shader and ("unlit" in shader.lower() or "ADDITIVE" in blend_mode.upper()):
                    if 'Emission Color' in bsdf.inputs:
                        links.new(tex.outputs[0], bsdf.inputs['Emission Color'])
                    elif 'Emission' in bsdf.inputs:
                        links.new(tex.outputs[0], bsdf.inputs['Emission'])
                    bsdf.inputs['Base Color'].default_value = (0, 0, 0, 1)
                else:
                    links.new(tex.outputs[0], bsdf.inputs['Base Color'])

                if "ALPHA" in blend_mode.upper() or "ADDITIVE" in blend_mode.upper():
                    links.new(tex.outputs[1], bsdf.inputs['Alpha'])

                links.new(bsdf.outputs[0], out.inputs[0])
            except Exception as e:
                print(f"ERROR: Image loading error for '{b_mat.name}': {e}")
            return "fallback"

    return "unchanged"


def convert_existing_materials_to_shaders(context=None, root_path="", unpack_gz=None, keep_unpacked=None):
    ctx = context or bpy.context
    scene = getattr(ctx, "scene", None)

    if unpack_gz is None or keep_unpacked is None:
        prefs = None
        try:
            prefs_addons = getattr(getattr(ctx, "preferences", None), "addons", {})
            if __package__ in prefs_addons:
                prefs = prefs_addons[__package__].preferences
        except Exception:
            prefs = None

        if unpack_gz is None:
            if prefs is not None and hasattr(prefs, "unpack_gz_textures"):
                unpack_gz = bool(prefs.unpack_gz_textures)
            elif scene is not None and hasattr(scene, "x4_unpack_gz_textures"):
                unpack_gz = bool(scene.x4_unpack_gz_textures)
            else:
                unpack_gz = True

        if keep_unpacked is None:
            if prefs is not None and hasattr(prefs, "keep_unpacked_textures"):
                keep_unpacked = bool(prefs.keep_unpacked_textures)
            elif scene is not None and hasattr(scene, "x4_keep_unpacked_textures"):
                keep_unpacked = bool(scene.x4_keep_unpacked_textures)
            else:
                keep_unpacked = False

    eff_root, xml_cache = load_material_library_cache(context=ctx, root_path=root_path)
    if scene is not None and eff_root and not getattr(scene, "x4_current_root_path", ""):
        scene.x4_current_root_path = eff_root

    if not xml_cache:
        return {
            "ok": False,
            "error": "No X4 material_library.xml found. Please configure Mod Locations or import an X4 mesh once.",
            "shader_count": 0,
            "fallback_count": 0,
            "unchanged_count": 0,
            "unmatched": [],
        }

    linked_replacements = {}

    def _get_or_create_local_for_linked(linked_mat):
        if linked_mat in linked_replacements:
            return linked_replacements[linked_mat]
        canon_name, data, _ = _lookup_material_in_cache(linked_mat.name, xml_cache)
        if canon_name is None or data is None:
            linked_replacements[linked_mat] = None
            return None
        local_mat = bpy.data.materials.get((canon_name, None))
        if local_mat is None:
            local_mat = bpy.data.materials.new(name=canon_name)
        linked_replacements[linked_mat] = local_mat
        return local_mat

    for mesh in bpy.data.meshes:
        if mesh.library is not None:
            continue
        for idx, m in enumerate(mesh.materials):
            if m is not None and m.library is not None:
                rep = _get_or_create_local_for_linked(m)
                if rep is not None:
                    mesh.materials[idx] = rep

    for obj in bpy.data.objects:
        if obj.library is not None:
            continue
        for slot in getattr(obj, "material_slots", ()):
            if slot.link == 'OBJECT' and slot.material is not None and slot.material.library is not None:
                rep = _get_or_create_local_for_linked(slot.material)
                if rep is not None:
                    slot.material = rep

    has_any_used_local = any(
        m.library is None
        and not getattr(m, "is_grease_pencil", False)
        and not m.get("x4_is_preview_mat")
        and not m.name.startswith("Default OBJ")
        and (m.users > 0 or m.use_fake_user)
        for m in bpy.data.materials
    )

    shader_count = 0
    fallback_count = 0
    unchanged_count = 0
    unmatched = []
    processed_mats = set()

    for b_mat in list(bpy.data.materials):
        if b_mat not in bpy.data.materials.values():
            continue
        if b_mat.library is not None:
            continue
        if getattr(b_mat, "is_grease_pencil", False):
            continue
        if b_mat.get("x4_is_preview_mat"):
            continue
        if b_mat.name.startswith("Default OBJ"):
            continue
        if has_any_used_local and b_mat.users == 0 and not b_mat.use_fake_user:
            continue
        if b_mat in processed_mats:
            continue

        canon_name, data, used_legacy_x = _lookup_material_in_cache(b_mat.name, xml_cache)
        if data is None:
            unmatched.append(b_mat.name)
            continue

        if used_legacy_x:
            existing_canon = bpy.data.materials.get((canon_name, None))
            if existing_canon is not None and existing_canon != b_mat:
                print(f"INFO: Deduplicating '{b_mat.name}' -> '{canon_name}'")
                b_mat.user_remap(existing_canon)
                bpy.data.materials.remove(b_mat)
                refresh_material_ao_factor(existing_canon)
                if existing_canon in processed_mats:
                    continue
                b_mat = existing_canon
            else:
                b_mat.name = canon_name
        elif b_mat.name != canon_name and bpy.data.materials.get((canon_name, None)) is None:
            b_mat.name = canon_name

        processed_mats.add(b_mat)
        result = apply_x4_material_data(
            b_mat,
            data,
            eff_root,
            context=ctx,
            create_shader_mats=True,
            unpack_gz=unpack_gz,
            keep_unpacked=keep_unpacked,
        )
        if result == "shader":
            shader_count += 1
        elif result == "fallback":
            fallback_count += 1
        else:
            unchanged_count += 1

    try:
        from .panel import x4_planet_crafter
        x4_planet_crafter.refresh_all_scene_planet_sun_probes(
            scene=scene, allow_topology_edit=True, redraw=True
        )
    except Exception:
        pass

    return {
        "ok": True,
        "shader_count": shader_count,
        "fallback_count": fallback_count,
        "unchanged_count": unchanged_count,
        "unmatched": unmatched,
    }


class IMPORT_OT_x4_materials(bpy.types.Operator):
    bl_idname = "import_scene.x4_material_import"
    bl_label = "X4 Material & Texture Import"
    bl_options = {'REGISTER', 'UNDO'}

    root_path: bpy.props.StringProperty(name="Root Path", default="")
    create_shader_mats: bpy.props.BoolProperty(name="Create Shader Materials", default=True)
    unpack_gz_textures: bpy.props.BoolProperty(name="Unpack missing textures", default=True)
    keep_unpacked_textures: bpy.props.BoolProperty(name="Keep unpacked textures", default=False)

    def execute(self, context):
        print(f"INFO: Root path set to '{self.root_path}'")

        eff_root, xml_cache = load_material_library_cache(context=context, root_path=self.root_path)
        if xml_cache:
            processed_clean_names = set()
            for b_mat in list(bpy.data.materials):
                if b_mat not in bpy.data.materials.values():
                    continue
                if b_mat.users == 0 and not b_mat.use_fake_user:
                    continue
                if b_mat.library is not None:
                    continue
                if getattr(b_mat, "is_grease_pencil", False):
                    continue
                if b_mat.get("x4_is_preview_mat"):
                    continue
                if b_mat.name.startswith("Default OBJ"):
                    continue

                orig_name = b_mat.name
                stripped_name = re.sub(r'\.\d{3}$', '', orig_name)
                if "." in stripped_name:
                    clean_name = stripped_name
                elif "X" in stripped_name:
                    clean_name = stripped_name.replace('X', '.', 1)
                else:
                    clean_name = stripped_name

                if clean_name in P1_TO_P2_MAPPING:
                    target_name = P1_TO_P2_MAPPING[clean_name]
                    print(f"DEBUG: Mapping P1 material '{clean_name}' to P2 '{target_name}'")
                    clean_name = target_name

                existing_clean = bpy.data.materials.get((clean_name, None))
                if existing_clean is not None and existing_clean != b_mat:
                    print(f"INFO: Deduplicating '{orig_name}' -> '{clean_name}'")
                    b_mat.user_remap(existing_clean)
                    bpy.data.materials.remove(b_mat)
                    if clean_name == "p2multimat.p2_multimat_01":
                        from .shaders import p2_multimat
                        p2_multimat.ensure_multimat_mesh_attributes(existing_clean)
                        p2_multimat.refresh_multimat_ao_factor(existing_clean)
                    refresh_material_ao_factor(existing_clean)
                    if clean_name in processed_clean_names:
                        continue
                    b_mat = existing_clean
                else:
                    if clean_name != orig_name:
                        print(f"DEBUG: Renaming material '{orig_name}' to '{clean_name}'")
                    b_mat.name = clean_name

                processed_clean_names.add(clean_name)

                if "." not in b_mat.name:
                    continue
                col_t, mat_t = b_mat.name.split('.', 1)
                _, data = _find_col_mat_in_cache(col_t, mat_t, xml_cache)

                if data is not None:
                    apply_x4_material_data(
                        b_mat,
                        data,
                        eff_root,
                        context=context,
                        create_shader_mats=self.create_shader_mats,
                        unpack_gz=self.unpack_gz_textures,
                        keep_unpacked=self.keep_unpacked_textures,
                    )

        print("INFO: Material import finished.")
        return {'FINISHED'}


def register():
    bpy.utils.register_class(IMPORT_OT_x4_materials)


def unregister():
    bpy.utils.unregister_class(IMPORT_OT_x4_materials)

