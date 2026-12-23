import hashlib
import math
import os
import re
import subprocess
import bpy
from bpy.app.handlers import persistent
from mathutils import Matrix, Quaternion, Vector

BACKDROP_COLLECTION_NAME = "X4_Cluster_Backdrop (No Export)"
BACKDROP_ROOT_NAME = "X4_Cluster_Backdrop_Root"
BACKDROP_OFFSET_NAME = "X4_Cluster_Origin_Offset"

_AXIS_SWAP_4 = Matrix((
    (1.0, 0.0, 0.0, 0.0),
    (0.0, 0.0, 1.0, 0.0),
    (0.0, 1.0, 0.0, 0.0),
    (0.0, 0.0, 0.0, 1.0),
))


def _mark_no_export(obj):
    obj["x4sc_is_backdrop"] = True
    obj["x4_is_preview"] = True
    obj["skipexport"] = True
    if hasattr(obj, "Meshflags"):
        try:
            obj.Meshflags.skipexport = True
        except Exception:
            pass


def _is_sector_customizer_object(obj, sector_cols=None):
    if obj is None:
        return False
    if obj.get("x4sc_sector_border") or obj.get("x4sc_zone") or obj.get("x4sc_is_backdrop"):
        return True
    if hasattr(obj, "x4sc_spline") and obj.x4sc_spline.is_x4_spline:
        return True
    if hasattr(obj, "x4sc_asset") and obj.x4sc_asset.is_x4_asset:
        return True
    if hasattr(obj, "x4sc_gate") and obj.x4sc_gate.is_gate_connection:
        return True
    if obj.get("x4sc_real_instance"):
        return True
    if sector_cols:
        for uc in obj.users_collection:
            if uc.name in sector_cols:
                return True
    p = obj.parent
    while p is not None:
        if p.get("x4sc_sector_border") or p.get("x4sc_zone") or (hasattr(p, "x4sc_asset") and p.x4sc_asset.is_x4_asset):
            return True
        p = p.parent
    return False


def has_loaded_backdrop(scene=None):
    col = bpy.data.collections.get(BACKDROP_COLLECTION_NAME)
    root = bpy.data.objects.get(BACKDROP_ROOT_NAME)
    if col is None or root is None:
        return False
    if scene is not None and col.name not in scene.collection.children:
        return False
    return True


def find_existing_native_cluster_objects(scene):
    if scene is None:
        return []
    sector_cols = {"X4_Sector_Splines", "X4_Sector_Regions", "X4_Sector_Objects", BACKDROP_COLLECTION_NAME}
    for o in scene.objects:
        if o.get("x4sc_sector_border"):
            for uc in o.users_collection:
                sector_cols.add(uc.name)

    native = []
    has_distant_celestial = False
    for obj in scene.objects:
        if _is_sector_customizer_object(obj, sector_cols):
            continue
        native.append(obj)
        if obj.get("x4sc_anticlip_orig_mat"):
            has_distant_celestial = True
        elif obj.type in ('MESH', 'LIGHT'):
            dist = obj.matrix_world.to_translation().length
            max_dim = max(obj.dimensions) if obj.type == 'MESH' else 0.0
            if dist > 4000000.0 or max_dim > 4000000.0:
                has_distant_celestial = True
    return native if has_distant_celestial else []


def is_native_cluster_anticlip_active(scene):
    return bool(scene and scene.get("x4sc_native_anticlip_active"))


def _orient_backdrop_sun_previews(scene, sector_center):
    col = bpy.data.collections.get(BACKDROP_COLLECTION_NAME)
    if col is None:
        return
    piv = sector_center if sector_center is not None else Vector((0.0, 0.0, 0.0))
    for s_obj in col.objects:
        if not s_obj.name.startswith("X4_Sun_Preview_"):
            continue
        mw = s_obj.matrix_world
        w_pos = mw.to_translation()
        w_scale = mw.to_scale()
        to_sec = piv - w_pos
        if to_sec.length <= 1.0:
            continue
        rot_m4 = to_sec.normalized().to_track_quat('-Y', 'Z').to_matrix().to_4x4()
        scale_m4 = Matrix.Diagonal((w_scale.x, w_scale.y, w_scale.z, 1.0))
        s_obj.matrix_world = Matrix.Translation(w_pos) @ rot_m4 @ scale_m4


def _refresh_x4_sun_and_planet_shaders(scene, sector_center=None, allow_topology_edit=True):
    try:
        if bpy.context.view_layer:
            bpy.context.view_layer.update()
    except Exception:
        pass
    try:
        from ..panel import x4_planet_crafter, x4_star_tools
        x4_planet_crafter.refresh_all_scene_planet_sun_probes(
            scene=scene, allow_topology_edit=allow_topology_edit, redraw=True
        )
        x4_star_tools.sync_sun_preview_orientations(scene=scene)
        _orient_backdrop_sun_previews(scene, sector_center)
    except Exception:
        pass


def _scale_light_for_factor(light_obj, k, sector_center=None):
    if light_obj is None or light_obj.type != 'LIGHT' or light_obj.data is None:
        return
    ldata = light_obj.data
    if ldata.type not in ('POINT', 'SPOT', 'AREA'):
        return
    if "x4sc_orig_energy" not in ldata:
        ldata["x4sc_orig_energy"] = float(ldata.energy)
    if "x4sc_orig_cutoff" not in ldata and hasattr(ldata, "cutoff_distance"):
        ldata["x4sc_orig_cutoff"] = float(ldata.cutoff_distance)
    if "x4sc_orig_use_custom_dist" not in ldata and hasattr(ldata, "use_custom_distance"):
        ldata["x4sc_orig_use_custom_dist"] = int(bool(ldata.use_custom_distance))

    if ldata.animation_data and ldata.animation_data.action:
        for fcu in ldata.animation_data.action.fcurves:
            if fcu.data_path == "energy":
                fcu.mute = True

    lname = light_obj.name.lower()
    is_amb = bool(int(light_obj["x4_is_ambient"])) if ("x4_is_ambient" in light_obj) else ("ambient" in lname)
    orig_energy = float(ldata.get("x4sc_orig_energy", 0.0) or 0.0)
    if is_amb or orig_energy <= 1e-5:
        ldata.energy = 0.0
        return

    orig_cutoff = float(ldata.get("x4sc_orig_cutoff", 1.0e11) or 1.0e11)
    orig_use_cd = bool(ldata.get("x4sc_orig_use_custom_dist", True))
    if orig_use_cd and orig_cutoff > 100.0 and orig_energy > 1e4:
        try:
            x4_int = (orig_energy / (0.8 * (orig_cutoff ** 2))) ** 0.25
        except Exception:
            x4_int = 1.3
    else:
        x4_int = 1.3

    if x4_int <= 1e-4:
        ldata.energy = 0.0
        return

    piv = sector_center if sector_center is not None else Vector((0.0, 0.0, 0.0))
    dist = max(10000.0, (light_obj.matrix_world.to_translation() - piv).length)
    irrad = 2.4 * max(0.05, min(2.5, float(x4_int) / 1.3))
    ldata.energy = 4.0 * math.pi * irrad * (dist * dist)
    if hasattr(ldata, "use_custom_distance"):
        ldata.use_custom_distance = False


def _restore_light_scale(light_obj):
    if light_obj is None or light_obj.type != 'LIGHT' or light_obj.data is None:
        return
    ldata = light_obj.data
    if ldata.animation_data and ldata.animation_data.action:
        for fcu in ldata.animation_data.action.fcurves:
            if fcu.data_path == "energy":
                fcu.mute = False
    if "x4sc_orig_energy" in ldata:
        ldata.energy = float(ldata["x4sc_orig_energy"])
    if "x4sc_orig_cutoff" in ldata and hasattr(ldata, "cutoff_distance"):
        ldata.cutoff_distance = float(ldata["x4sc_orig_cutoff"])
    if hasattr(ldata, "use_custom_distance"):
        ldata.use_custom_distance = bool(ldata.get("x4sc_orig_use_custom_dist", True))


def _apply_anticlip_viewport(context, scene, clip_start_m=15.0, clip_end_m=30000000.0):
    props = getattr(scene, "x4sc_props", None) if scene else None
    if props is not None:
        props.viewport_clip_start = clip_start_m
        props.viewport_clip_end = min(100000000.0, clip_end_m)

    screens = []
    wm = getattr(context, "window_manager", None) or getattr(bpy.context, "window_manager", None)
    if wm:
        for win in wm.windows:
            if win.screen and win.screen not in screens:
                screens.append(win.screen)
    if getattr(context, "screen", None) and context.screen not in screens:
        screens.append(context.screen)

    for screen in screens:
        for area in screen.areas:
            if area.type != 'VIEW_3D':
                continue
            for space in area.spaces:
                if space.type != 'VIEW_3D':
                    continue
                space.clip_start = clip_start_m
                space.clip_end = clip_end_m

    if scene and scene.camera and scene.camera.data:
        scene.camera.data.clip_start = clip_start_m
        scene.camera.data.clip_end = clip_end_m


def _compute_optimal_k(objects_1to1, sector_center_1to1, sector_radius_m=200000.0):
    max_far_1to1 = 10000000.0
    min_planet_surf_1to1 = None

    for obj in objects_1to1:
        if obj.type != 'MESH' or obj.data is None:
            continue
        mw = obj.matrix_world
        corners = [mw @ Vector(c) for c in obj.bound_box]
        dists = [(c - sector_center_1to1).length for c in corners]
        if not dists:
            continue
        d_max = max(dists)
        if d_max > max_far_1to1:
            max_far_1to1 = d_max

        lname = obj.name.lower()
        is_sky_or_neb = (
            "background" in lname
            or lname.endswith("_bg")
            or "_bg_" in lname
            or lname.startswith("nebula")
            or obj.get("x4_is_preview")
        )
        center_w = sum(corners, Vector((0.0, 0.0, 0.0))) / len(corners)
        c_dist = (center_w - sector_center_1to1).length
        approx_r = max((c - center_w).length for c in corners)
        surf_dist = c_dist - approx_r
        if not is_sky_or_neb and c_dist > 2000000.0 and surf_dist > 500000.0:
            if min_planet_surf_1to1 is None or surf_dist < min_planet_surf_1to1:
                min_planet_surf_1to1 = surf_dist

    k_upper = 18000000.0 / max(1.0, max_far_1to1)
    k = min(0.025, max(0.004, k_upper))

    if min_planet_surf_1to1 is not None and min_planet_surf_1to1 > 1.0:
        min_clearance = max(900000.0, sector_radius_m * 3.8)
        k_lower = min_clearance / min_planet_surf_1to1
        k = max(k, min(0.20, k_lower))

    return round(max(0.002, min(0.25, k)), 4), max_far_1to1


def _ensure_cluster_cache_blend(xml_filepath, root_dir):
    here_dir = os.path.dirname(os.path.abspath(__file__))
    cache_dir = os.path.join(here_dir, "_cache")
    legacy_cache_dir = os.path.join(os.path.dirname(os.path.dirname(here_dir)), "X4_Sector_Customizer", "_cache")
    os.makedirs(cache_dir, exist_ok=True)

    try:
        mtime = int(os.path.getmtime(xml_filepath))
    except OSError:
        mtime = 0
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", os.path.splitext(os.path.basename(xml_filepath))[0])[:40]
    h = hashlib.md5(f"{os.path.normcase(xml_filepath)}|{mtime}|v4".encode("utf-8")).hexdigest()[:10]
    cache_fn = f"cluster_{stem}_{h}.blend"
    cache_blend = os.path.join(cache_dir, cache_fn)

    if os.path.isfile(cache_blend) and os.path.getsize(cache_blend) > 1024:
        return cache_blend, ""
    legacy_blend = os.path.join(legacy_cache_dir, cache_fn)
    if os.path.isfile(legacy_blend) and os.path.getsize(legacy_blend) > 1024:
        return legacy_blend, ""

    worker_script = os.path.join(cache_dir, "_build_cluster_cache_worker.py")
    with open(worker_script, "w", encoding="utf-8") as wf:
        wf.write(
            "import bpy, addon_utils\n"
            "bpy.ops.wm.read_factory_settings(use_empty=True)\n"
            "addon_utils.enable('X4_Mesh_Importer', default_set=True, persistent=False)\n"
            "prefs = bpy.context.preferences.addons['X4_Mesh_Importer'].preferences\n"
            f"prefs.p1_assets_path = {root_dir!r}\n"
            "prefs.create_shader_mats = True\n"
            "prefs.unpack_gz_textures = True\n"
            "prefs.keep_unpacked_textures = False\n"
            f"bpy.context.scene.x4_current_root_path = {root_dir!r}\n"
            f"bpy.ops.import_scene.x4_mesh_master(filepath={xml_filepath!r})\n"
            "# Prune hundreds of non-visual smallstar_* point lights & collision/waypoint helpers so EEVEE stays fast & within 128-light limit\n"
            "prune = [o for o in bpy.data.objects if o.name.lower().startswith('smallstar_') or o.name.lower().endswith('_collision')]\n"
            "if prune:\n"
            "    bpy.data.batch_remove(prune)\n"
            "prune_empty = [o for o in bpy.data.objects if o.type == 'EMPTY' and len(o.children) == 0]\n"
            "if prune_empty:\n"
            "    bpy.data.batch_remove(prune_empty)\n"
            "col = bpy.data.collections.new('X4SC_CachedCluster')\n"
            "bpy.context.scene.collection.children.link(col)\n"
            "for o in list(bpy.context.scene.objects):\n"
            "    if o.name not in col.objects:\n"
            "        col.objects.link(o)\n"
            f"bpy.ops.wm.save_as_mainfile(filepath={cache_blend!r}, compress=False)\n"
        )

    proc = subprocess.run(
        [bpy.app.binary_path, "-b", "--factory-startup", "-P", worker_script],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0 or not os.path.isfile(cache_blend):
        err_tail = (proc.stderr or proc.stdout or "")[-400:]
        return "", f"Cluster import worker failed (code {proc.returncode}): {err_tail}"

    return cache_blend, ""


def remove_cluster_backdrop(scene=None):
    col = bpy.data.collections.get(BACKDROP_COLLECTION_NAME)
    to_delete = [o for o in list(bpy.data.objects) if o.get("x4sc_is_backdrop")]
    if col is not None:
        seen = {id(o) for o in to_delete}
        for o in list(col.objects):
            if id(o) not in seen:
                to_delete.append(o)
                seen.add(id(o))

    count = len(to_delete)
    meshes_to_check = [o.data for o in to_delete if o.type == 'MESH' and o.data is not None]
    lights_to_check = [o.data for o in to_delete if o.type == 'LIGHT' and o.data is not None]

    if to_delete:
        bpy.data.batch_remove(to_delete)
    if col is not None:
        bpy.data.collections.remove(col)

    unused_meshes = [m for m in set(meshes_to_check) if m.users == 0]
    if unused_meshes:
        bpy.data.batch_remove(unused_meshes)
    unused_lights = [ld for ld in set(lights_to_check) if ld.users == 0]
    if unused_lights:
        bpy.data.batch_remove(unused_lights)

    return count


def sync_backdrop_lock(scene, locked):
    for obj in (scene.objects if scene else bpy.data.objects):
        if obj.get("x4sc_is_backdrop"):
            obj.hide_select = bool(locked)


def sync_backdrop_scale(scene, context=None):
    if scene is None or not hasattr(scene, "x4sc_props"):
        return
    props = scene.x4sc_props
    k = max(0.001, min(1.0, float(props.backdrop_scale)))

    root = bpy.data.objects.get(BACKDROP_ROOT_NAME)
    if root is not None and has_loaded_backdrop(scene):
        from . import operators
        sec_obj = operators.find_target_sector_object(context or bpy.context)
        if sec_obj is not None:
            root.location = sec_obj.matrix_world.to_translation()
            root.rotation_euler = sec_obj.matrix_world.to_euler()
        root.scale = (k, k, k)

        if bpy.context.view_layer:
            bpy.context.view_layer.update()

        sec_center = root.location.copy()
        col = bpy.data.collections.get(BACKDROP_COLLECTION_NAME)
        if col is not None:
            for obj in col.objects:
                if obj.type == 'LIGHT':
                    _scale_light_for_factor(obj, k, sector_center=sec_center)

        _refresh_x4_sun_and_planet_shaders(scene, sector_center=sec_center, allow_topology_edit=True)

        max_far_1to1 = float(root.get("x4sc_max_far_1to1", 500000000.0))
        clip_end = max(12000000.0, min(100000000.0, max_far_1to1 * k * 2.4))
        _apply_anticlip_viewport(context or bpy.context, scene, clip_start_m=15.0, clip_end_m=clip_end)
        return

    if is_native_cluster_anticlip_active(scene):
        apply_native_cluster_anticlip(scene, k, context=context)


def load_cluster_backdrop_for_sector(context, cluster_macro=None, sector_macro=None):
    from . import operators, universe_index

    scene = context.scene
    props = scene.x4sc_props

    c_macro = cluster_macro
    if not c_macro or c_macro == "__NONE__":
        c_macro = props.import_cluster if (props.import_cluster and props.import_cluster != "__NONE__") else props.cluster_name
    s_macro = sector_macro
    if not s_macro or s_macro == "__NONE__":
        s_macro = props.import_sector if (props.import_sector and props.import_sector != "__NONE__") else operators.get_combined_sector_name(props)

    info = universe_index.get_cluster_environment_info(scene, c_macro, s_macro)
    if info is None or not info.get("xml_filepath") or not os.path.isfile(info["xml_filepath"]):
        return False, f"Could not find visual Cluster XML for '{c_macro}'."

    cache_blend, err = _ensure_cluster_cache_blend(info["xml_filepath"], info["root_dir"])
    if not cache_blend:
        return False, err or "Failed to prepare Cluster cache."

    remove_cluster_backdrop(scene)

    with bpy.data.libraries.load(cache_blend, link=False) as (data_from, data_to):
        if "X4SC_CachedCluster" in data_from.collections:
            data_to.collections = ["X4SC_CachedCluster"]
        elif data_from.collections:
            data_to.collections = [data_from.collections[0]]

    loaded_col = data_to.collections[0] if data_to.collections else None
    if loaded_col is None or not loaded_col.objects:
        return False, f"No visual objects found in {os.path.basename(info['xml_filepath'])}."

    backdrop_col = bpy.data.collections.new(BACKDROP_COLLECTION_NAME)
    backdrop_col["x4_is_preview"] = True
    scene.collection.children.link(backdrop_col)

    imported_objs = list(loaded_col.objects)
    for o in imported_objs:
        if o.name not in backdrop_col.objects:
            backdrop_col.objects.link(o)
        if o.name in loaded_col.objects:
            loaded_col.objects.unlink(o)
    bpy.data.collections.remove(loaded_col)

    sec_obj = operators.find_target_sector_object(context)
    sec_world_loc = sec_obj.matrix_world.to_translation() if sec_obj is not None else Vector((0.0, 0.0, 0.0))
    sec_world_rot = sec_obj.matrix_world.to_euler() if sec_obj is not None else Vector((0.0, 0.0, 0.0))
    sec_radius_m = float(sec_obj.get("x4sc_sector_radius_m", props.sector_size_km * 1000.0)) if sec_obj else props.sector_size_km * 1000.0

    sec_pos_b = Vector(info["sector_pos_b"])
    sq_x4 = Quaternion(info["sector_quat_x4"])
    sec_rot_m4 = _AXIS_SWAP_4 @ sq_x4.to_matrix().to_4x4() @ _AXIS_SWAP_4
    sec_in_cluster_m4 = Matrix.Translation(sec_pos_b) @ sec_rot_m4
    cluster_in_sec_m4 = sec_in_cluster_m4.inverted()

    if context.view_layer:
        context.view_layer.update()
    auto_k, max_far_1to1 = _compute_optimal_k(imported_objs, sec_pos_b, sector_radius_m=sec_radius_m)

    root_empty = bpy.data.objects.new(BACKDROP_ROOT_NAME, None)
    root_empty.empty_display_type = 'SPHERE'
    root_empty.empty_display_size = 2000.0
    root_empty.location = sec_world_loc
    root_empty.rotation_euler = sec_world_rot
    root_empty["x4sc_max_far_1to1"] = float(max_far_1to1)
    root_empty["x4sc_cluster_xml"] = info["xml_filepath"]
    root_empty["x4sc_cluster_ref"] = info["component_ref"]
    _mark_no_export(root_empty)
    backdrop_col.objects.link(root_empty)

    offset_empty = bpy.data.objects.new(BACKDROP_OFFSET_NAME, None)
    offset_empty.empty_display_type = 'PLAIN_AXES'
    offset_empty.empty_display_size = 1000.0
    _mark_no_export(offset_empty)
    backdrop_col.objects.link(offset_empty)
    offset_empty.parent = root_empty
    offset_empty.matrix_local = cluster_in_sec_m4

    imported_set = set(imported_objs)
    for o in imported_objs:
        _mark_no_export(o)
        o.hide_select = bool(props.lock_backdrop_selection)
        if o.parent is None or o.parent not in imported_set:
            orig_local = o.matrix_world.copy()
            o.parent = offset_empty
            o.matrix_local = orig_local

    root_empty.hide_select = bool(props.lock_backdrop_selection)
    offset_empty.hide_select = bool(props.lock_backdrop_selection)

    props.backdrop_scale = auto_k
    sync_backdrop_scale(scene, context=context)

    return True, f"Loaded Cluster Backdrop '{info['component_ref']}' ({len(imported_objs)} objects, optical scale {auto_k:.4f}x, zero clipping)."


def apply_native_cluster_anticlip(scene, k, context=None):
    from . import operators
    native_objs = find_existing_native_cluster_objects(scene)
    if not native_objs:
        return 0

    sec_obj = operators.find_target_sector_object(context or bpy.context)
    pivot = sec_obj.matrix_world.to_translation() if sec_obj is not None else Vector((0.0, 0.0, 0.0))

    native_set = set(native_objs)
    root_natives = [o for o in native_objs if o.parent is None or o.parent not in native_set]

    for o in root_natives:
        if "x4sc_anticlip_orig_mat" not in o:
            flat = [float(o.matrix_world[r][c]) for r in range(4) for c in range(4)]
            o["x4sc_anticlip_orig_mat"] = flat

    t_pivot = Matrix.Translation(pivot)
    t_inv = Matrix.Translation(-pivot)
    s_mat = Matrix.Diagonal((k, k, k, 1.0))
    sim_m4 = t_pivot @ s_mat @ t_inv

    max_far_1to1 = 50000000.0
    for o in root_natives:
        flat = list(o["x4sc_anticlip_orig_mat"])
        orig_mw = Matrix((flat[0:4], flat[4:8], flat[8:12], flat[12:16]))
        d_orig = (orig_mw.to_translation() - pivot).length
        if d_orig > max_far_1to1:
            max_far_1to1 = d_orig
        o.matrix_world = sim_m4 @ orig_mw

    if bpy.context.view_layer:
        bpy.context.view_layer.update()
    for o in native_objs:
        if o.type == 'LIGHT':
            _scale_light_for_factor(o, k, sector_center=pivot)

    scene["x4sc_native_anticlip_active"] = True
    _refresh_x4_sun_and_planet_shaders(scene, sector_center=pivot, allow_topology_edit=True)

    clip_end = max(15000000.0, min(100000000.0, max_far_1to1 * k * 2.5))
    _apply_anticlip_viewport(context or bpy.context, scene, clip_start_m=15.0, clip_end_m=clip_end)
    return len(native_objs)


def restore_native_cluster_1to1(scene, context=None):
    if scene is None:
        return 0
    restored = 0
    for o in scene.objects:
        if "x4sc_anticlip_orig_mat" in o:
            flat = list(o["x4sc_anticlip_orig_mat"])
            o.matrix_world = Matrix((flat[0:4], flat[4:8], flat[8:12], flat[12:16]))
            del o["x4sc_anticlip_orig_mat"]
            restored += 1
        if o.type == 'LIGHT':
            _restore_light_scale(o)

    if "x4sc_native_anticlip_active" in scene:
        del scene["x4sc_native_anticlip_active"]

    if bpy.context.view_layer:
        bpy.context.view_layer.update()
    _refresh_x4_sun_and_planet_shaders(scene, allow_topology_edit=True)
    return restored


class X4SC_OT_LoadClusterBackdrop(bpy.types.Operator):
    bl_idname = "x4sc.load_cluster_backdrop"
    bl_label = "Load Cluster Backdrop (No Clipping)"
    bl_description = "Imports the Cluster's planets, atmospheres, stars, and nebulae at an optical perspective scale around the Sector with zero viewport clipping"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if context.window:
            context.window.cursor_set("WAIT")
        try:
            ok, msg = load_cluster_backdrop_for_sector(context)
        finally:
            if context.window:
                context.window.cursor_set("DEFAULT")
        if not ok:
            self.report({'ERROR'}, msg)
            return {'CANCELLED'}
        self.report({'INFO'}, msg)
        return {'FINISHED'}


class X4SC_OT_RemoveClusterBackdrop(bpy.types.Operator):
    bl_idname = "x4sc.remove_cluster_backdrop"
    bl_label = "Remove Cluster Backdrop"
    bl_description = "Removes the non-exported Cluster Backdrop collection from the scene"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return has_loaded_backdrop(getattr(context, "scene", None))

    def execute(self, context):
        removed = remove_cluster_backdrop(context.scene)
        self.report({'INFO'}, f"Removed Cluster Backdrop ({removed} objects).")
        return {'FINISHED'}


class X4SC_OT_ToggleNativeClusterAntiClip(bpy.types.Operator):
    bl_idname = "x4sc.toggle_cluster_anticlip"
    bl_label = "Toggle Anti-Clip Cluster Scale"
    bl_description = "Non-destructively toggles already-loaded Cluster planets/stars between optical Anti-Clip Scale and exact 1:1 Export Scale"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        props = scene.x4sc_props
        if is_native_cluster_anticlip_active(scene):
            cnt = restore_native_cluster_1to1(scene, context=context)
            _apply_anticlip_viewport(context, scene, clip_start_m=100000.0, clip_end_m=10000000000.0)
            self.report({'INFO'}, f"Restored {cnt} Cluster root object(s) to exact 1:1 scale.")
        else:
            native_objs = find_existing_native_cluster_objects(scene)
            if not native_objs:
                self.report({'WARNING'}, "No native distant Cluster objects found in scene (use 'Load Cluster Backdrop' instead).")
                return {'CANCELLED'}
            from . import operators
            sec_obj = operators.find_target_sector_object(context)
            pivot = sec_obj.matrix_world.to_translation() if sec_obj is not None else Vector((0.0, 0.0, 0.0))
            sec_r = float(sec_obj.get("x4sc_sector_radius_m", props.sector_size_km * 1000.0)) if sec_obj else props.sector_size_km * 1000.0
            auto_k, _ = _compute_optimal_k(native_objs, pivot, sector_radius_m=sec_r)
            props.backdrop_scale = auto_k
            cnt = apply_native_cluster_anticlip(scene, auto_k, context=context)
            self.report({'INFO'}, f"Enabled Anti-Clip Cluster View on {cnt} object(s) (optical scale {auto_k:.4f}x).")
        return {'FINISHED'}


classes = (
    X4SC_OT_LoadClusterBackdrop,
    X4SC_OT_RemoveClusterBackdrop,
    X4SC_OT_ToggleNativeClusterAntiClip,
)


@persistent
def _on_load_post_backdrop(_dummy=None):
    try:
        scene = getattr(getattr(bpy, "context", None), "scene", None)
        if scene is not None and (has_loaded_backdrop(scene) or is_native_cluster_anticlip_active(scene)):
            sync_backdrop_scale(scene, context=bpy.context)
    except Exception:
        pass


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    if _on_load_post_backdrop not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load_post_backdrop)


def unregister():
    while _on_load_post_backdrop in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load_post_backdrop)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

