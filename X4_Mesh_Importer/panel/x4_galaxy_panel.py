import math
import os
import re
import subprocess
import bpy
from bpy.app.handlers import persistent
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    FloatVectorProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from mathutils import Euler, Quaternion, Vector

from .. import x4_mod_paths
from .. import x4_universe_core as ucore
from .. import x4_galaxy_import
from .. import x4_cluster_import
from .. import x4_gateconnection_import
from . import x4_galaxy_overlay as goverlay


UI_CATEGORY = x4_mod_paths.GALAXY_UI_CATEGORY

_MOD_ENUM_CACHE = []
_SUPPRESS_CLUSTER_DATA_UPDATE = False
_WRAPPED_EXTERNAL_X4_MESH_PANELS = []


def _iter_all_panel_subclasses(base_cls):
    for sub in base_cls.__subclasses__():
        yield sub
        yield from _iter_all_panel_subclasses(sub)


def install_x4_mesh_galaxy_poll_wrappers():
    all_subs = list(_iter_all_panel_subclasses(bpy.types.Panel))
    child_map = {}
    targets = []
    own_prefix = __package__.split(".")[0] + "."

    for p_cls in all_subs:
        if not getattr(p_cls, "is_registered", False):
            continue
        parent_id = getattr(p_cls, "bl_parent_id", "")
        if parent_id:
            child_map.setdefault(parent_id, []).append(p_cls)
            continue
        if getattr(p_cls, "bl_space_type", "") != 'VIEW_3D':
            continue
        if getattr(p_cls, "bl_region_type", "") != 'UI':
            continue
        cat = getattr(p_cls, "bl_category", "")
        if cat not in ("X4 Mesh", x4_mod_paths.MESH_UI_CATEGORY, "X4 Universe"):
            continue
        if getattr(p_cls, "_x4_galaxy_poll_wrapped", False):
            continue
        if (getattr(p_cls, "__module__", "") or "").startswith(own_prefix):
            continue
        targets.append((p_cls, cat))

    for p_cls, orig_cat in targets:
        idname = getattr(p_cls, "bl_idname", "") or p_cls.__name__
        children = child_map.get(idname, []) + (child_map.get(p_cls.__name__, []) if p_cls.__name__ != idname else [])
        had_own_poll = "poll" in p_cls.__dict__
        orig_poll_desc = p_cls.__dict__.get("poll")
        orig_poll_fn = getattr(p_cls, "poll", None) if had_own_poll else None

        if orig_cat == "X4 Universe":
            def _make_poll(prev_fn):
                @classmethod
                def _wrapped_poll(cls, context):
                    if not x4_mod_paths.is_cluster_scene_context(context):
                        return False
                    if prev_fn is not None:
                        return bool(prev_fn(context))
                    return True
                return _wrapped_poll
            new_cat = x4_mod_paths.CLUSTER_UI_CATEGORY
        else:
            def _make_poll(prev_fn):
                @classmethod
                def _wrapped_poll(cls, context):
                    if x4_mod_paths.is_universe_scene_context(context):
                        return False
                    if prev_fn is not None:
                        return bool(prev_fn(context))
                    return True
                return _wrapped_poll
            new_cat = x4_mod_paths.MESH_UI_CATEGORY

        try:
            for ch_cls in reversed(children):
                if getattr(ch_cls, "is_registered", False):
                    bpy.utils.unregister_class(ch_cls)
            bpy.utils.unregister_class(p_cls)
            p_cls.bl_category = new_cat
            p_cls.poll = _make_poll(orig_poll_fn)
            p_cls._x4_galaxy_poll_wrapped = True
            bpy.utils.register_class(p_cls)
            for ch_cls in children:
                if not getattr(ch_cls, "is_registered", False):
                    bpy.utils.register_class(ch_cls)
            _WRAPPED_EXTERNAL_X4_MESH_PANELS.append((p_cls, orig_cat, had_own_poll, orig_poll_desc, children))
        except Exception:
            pass


def restore_x4_mesh_galaxy_poll_wrappers():
    while _WRAPPED_EXTERNAL_X4_MESH_PANELS:
        p_cls, orig_cat, had_own_poll, orig_poll_desc, children = _WRAPPED_EXTERNAL_X4_MESH_PANELS.pop()
        try:
            if getattr(p_cls, "is_registered", False):
                for ch_cls in reversed(children):
                    if getattr(ch_cls, "is_registered", False):
                        bpy.utils.unregister_class(ch_cls)
                bpy.utils.unregister_class(p_cls)
                p_cls.bl_category = orig_cat
                if had_own_poll and orig_poll_desc is not None:
                    p_cls.poll = orig_poll_desc
                elif "poll" in p_cls.__dict__:
                    delattr(p_cls, "poll")
                if "_x4_galaxy_poll_wrapped" in p_cls.__dict__:
                    delattr(p_cls, "_x4_galaxy_poll_wrapped")
                bpy.utils.register_class(p_cls)
                for ch_cls in children:
                    if not getattr(ch_cls, "is_registered", False):
                        bpy.utils.register_class(ch_cls)
        except Exception:
            pass


def _apply_universe_tab_focus():
    for wm in getattr(bpy.data, "window_managers", []):
        for win in getattr(wm, "windows", []):
            scr = getattr(win, "screen", None)
            if scr is None:
                continue
            for area in scr.areas:
                if area.type == 'VIEW_3D':
                    for space in area.spaces:
                        if space.type == 'VIEW_3D':
                            space.show_region_ui = True
                    for reg in area.regions:
                        if reg.type == 'UI':
                            try:
                                reg.active_panel_category = UI_CATEGORY
                            except Exception:
                                pass
                            reg.tag_redraw()
    return None


def focus_universe_sidebar_tab():
    if bpy.app.background:
        return
    _apply_universe_tab_focus()
    if not bpy.app.timers.is_registered(_apply_universe_tab_focus):
        bpy.app.timers.register(_apply_universe_tab_focus, first_interval=0.06)


def ensure_hex_grid_draw_handler():
    goverlay.ensure_hex_grid_draw_handler()


def mark_hex_grid_dirty():
    goverlay.mark_hex_grid_dirty()
    goverlay.tag_redraw_all_view3d()


def _clean_cluster_id(raw_id):
    cleaned = re.sub(r"(_macro|_connection)$", "", (raw_id or "").strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", cleaned).strip("_")
    return cleaned


def _clean_sector_id(raw_id):
    cleaned = re.sub(r"(_macro|_connection)$", "", (raw_id or "").strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", cleaned).strip("_")
    return cleaned


def _get_ordered_cluster_sectors(cluster_obj):
    if cluster_obj is None:
        return []
    secs = [ch for ch in cluster_obj.children if ch.get("x4_type") == "sector"]

    def _sort_key(s_obj):
        ord_val = s_obj.get("x4_sector_order", None)
        if ord_val is not None:
            return (0, int(ord_val), s_obj.name.lower())
        sid = s_obj.get("x4_sector_id") or s_obj.name
        m = re.search(r"(\d+)$", sid)
        return (1, int(m.group(1)) if m else 999, sid.lower())

    secs.sort(key=_sort_key)
    return secs


def _on_overlay_prop_update(self, context):
    goverlay.ensure_hex_grid_draw_handler()
    goverlay.tag_redraw_all_view3d()


def _on_grid_bounds_update(self, context):
    goverlay.ensure_hex_grid_draw_handler()
    goverlay.mark_hex_grid_dirty()
    goverlay.tag_redraw_all_view3d()


def _on_root_path_update(self, context):
    norm = x4_mod_paths.normalize_mod_dir(self.root_path)
    if norm and os.path.isdir(norm):
        if context and getattr(context, "scene", None):
            context.scene.x4_current_root_path = norm
        x4_mod_paths.remember_unpacked_x4_root(norm)
        ucore.invalidate_universe_cache(clear_data=True)
        goverlay.mark_hex_grid_dirty()
        goverlay.tag_redraw_all_view3d()


def _on_toggle_blender_names(self, context):
    if context is None or getattr(context, "scene", None) is None:
        return
    flag = bool(self.show_blender_obj_names)
    for obj in context.scene.objects:
        if obj.get("x4_type") in ("cluster", "sector"):
            obj.show_name = flag
    goverlay.tag_redraw_all_view3d()


def _on_toggle_hide_blender_grid(self, context):
    if context is None or getattr(context, "scene", None) is None:
        return
    ucore.set_blender_grid_visible(context, not bool(self.hide_blender_grid))
    goverlay.tag_redraw_all_view3d()


def _on_color_mode_update(self, context):
    if context is None or getattr(context, "scene", None) is None:
        return
    ucore.recolor_scene_map_objects(context.scene, color_mode=self.color_mode)
    goverlay.tag_redraw_all_view3d()


def _get_target_mod_items(self, context):
    global _MOD_ENUM_CACHE
    items = []
    seen = set()
    seen_mod_loc_ids = set()

    def _add_dir(dpath, tag_label, is_mod_loc=False):
        if not dpath or not os.path.isdir(dpath):
            return
        norm = os.path.normpath(dpath)
        key = os.path.normcase(os.path.abspath(norm))
        if key in seen:
            return
        base = os.path.basename(norm)
        if base.lower().startswith("ego_dlc_"):
            return
        dir_ids = x4_mod_paths.get_extension_ids(norm)
        if not is_mod_loc and (dir_ids & seen_mod_loc_ids):
            return
        seen.add(key)
        if is_mod_loc:
            seen_mod_loc_ids.update(dir_ids)
        ext_id = ucore.get_mod_extension_id(norm)
        disp = f"{base}" if ext_id.lower() == base.lower() else f"{base} ({ext_id})"
        items.append((norm, f"{disp} [{tag_label}]", norm))

    for md in x4_mod_paths.get_mod_locations(context=context, existing_only=True):
        _add_dir(md, "Mod Location", is_mod_loc=True)

    root_p = ""
    if context and getattr(context, "scene", None):
        g_props = getattr(context.scene, "x4_galaxy_props", None)
        root_p = (getattr(g_props, "root_path", "") if g_props else "") or getattr(context.scene, "x4_current_root_path", "")
    if not root_p:
        root_p = ucore.resolve_root_path(context=context)

    if root_p and os.path.isdir(root_p):
        ext_root = os.path.join(root_p, "extensions")
        if os.path.isdir(ext_root):
            try:
                for entry in sorted(os.listdir(ext_root)):
                    full_p = os.path.join(ext_root, entry)
                    if os.path.isdir(full_p):
                        _add_dir(full_p, "extensions/")
            except OSError:
                pass

    items.append(("__CUSTOM__", "Custom Mod Folder...", "Specify a custom target mod folder path"))
    _MOD_ENUM_CACHE = items
    return _MOD_ENUM_CACHE


def _resolve_selected_mod_dir(g_props):
    sel = g_props.target_mod_enum
    if sel == "__CUSTOM__":
        return x4_mod_paths.normalize_mod_dir(g_props.custom_mod_dir)
    if not sel or sel.startswith("__"):
        return ""
    return x4_mod_paths.normalize_mod_dir(sel)


def _compute_next_free_mod_tids(context, g_props, preferred_page=0, exclude_obj=None):
    mod_dir = _resolve_selected_mod_dir(g_props)
    info = ucore.inspect_mod_tfile_ids(mod_dir, preferred_page=preferred_page)
    pg = int(info["page_id"])
    used = set(info["used_ids"])

    if context and getattr(context, "scene", None):
        for obj in context.scene.objects:
            if obj == exclude_obj:
                continue
            otype = obj.get("x4_type")
            if otype == "cluster":
                cd = getattr(obj, "x4_cluster_data", None)
                if cd and cd.is_initialized:
                    if int(cd.t_name_page) == pg and int(cd.t_name_id) > 0:
                        used.add(int(cd.t_name_id))
                    if int(cd.t_desc_page) == pg and int(cd.t_desc_id) > 0:
                        used.add(int(cd.t_desc_id))
            elif otype == "sector":
                sd = getattr(obj, "x4_sector_data", None)
                if sd and sd.is_initialized:
                    if int(sd.t_name_page) == pg and int(sd.t_name_id) > 0:
                        used.add(int(sd.t_name_id))
                    if int(sd.t_desc_page) == pg and int(sd.t_desc_id) > 0:
                        used.add(int(sd.t_desc_id))

    ids_20k = [i for i in used if 20000 <= i < 30000]
    cand = (((max(ids_20k) // 10) + 1) * 10) if ids_20k else 20000
    while cand in used or (cand + 1) in used:
        cand += 10
    return pg, cand, cand + 1


def _compute_next_free_cluster_id(context):
    existing_lower = set()
    if context and getattr(context, "scene", None):
        for obj in context.scene.objects:
            if obj.get("x4_type") == "cluster":
                existing_lower.add((obj.get("x4_cluster_id") or obj.name).lower())
            existing_lower.add(obj.name.lower())
    u_data = ucore._UNIVERSE_CACHE.get("data")
    if u_data:
        for c_inf in u_data.get("clusters", {}).values():
            existing_lower.add(c_inf["cluster_id"].lower())

    idx = 1
    while True:
        cand = f"Cluster_Custom{idx:02d}"
        if cand.lower() not in existing_lower:
            return cand
        idx += 1


def _get_obj_local_quat(obj):
    rmode = getattr(obj, "rotation_mode", "XYZ")
    if rmode == 'QUATERNION':
        return obj.rotation_quaternion.normalized()
    if rmode == 'AXIS_ANGLE':
        ang, ax, ay, az = obj.rotation_axis_angle
        return Quaternion((ax, ay, az), ang).normalized()
    return obj.rotation_euler.to_quaternion().normalized()


def _set_obj_local_quat(obj, quat):
    qn = quat.normalized()
    rmode = getattr(obj, "rotation_mode", "XYZ")
    if rmode == 'QUATERNION':
        obj.rotation_quaternion = qn
    elif rmode == 'AXIS_ANGLE':
        axis, ang = qn.to_axis_angle()
        obj.rotation_axis_angle = (ang, axis.x, axis.y, axis.z)
    else:
        obj.rotation_euler = qn.to_euler(rmode)


def _blender_quat_to_x4_iso(q_b):
    qn = q_b.normalized()
    return Quaternion((float(qn.w), float(-qn.x), float(-qn.z), float(-qn.y))).normalized()


def _resolve_sector_map_normalization(sec_obj, u_data=None):
    if "x4_map_uniform_scale" in sec_obj:
        return (
            float(sec_obj.get("x4_map_center_x", 0.0)),
            float(sec_obj.get("x4_map_center_y", 0.0)),
            max(float(sec_obj.get("x4_map_uniform_scale", 0.00395)), 1e-9),
        )
    if u_data:
        s_mac_low = (sec_obj.get("x4_macro") or f"{sec_obj.name}_macro").lower()
        s_entry = u_data.get("sector_macros", {}).get(s_mac_low)
        if s_entry and s_entry.get("zones"):
            zm_db = u_data.get("zone_macros", {})
            sh_zone_keys = set()
            for cm in u_data.get("cluster_macros", {}).values():
                for sh in cm.get("sechighways", {}).values():
                    for raw_p in (sh.get("entry_path", ""), sh.get("exit_path", "")):
                        parts = [p for p in raw_p.replace("\\", "/").split("/") if p and p != ".."]
                        if parts:
                            sh_zone_keys.add(parts[-1].lower())
            core_pts = []
            all_pts = []
            for z in s_entry["zones"].values():
                zx, zy = float(z["x"]), float(z["z"])
                all_pts.append((zx, zy))
                zm = zm_db.get(z["macro_ref"].lower())
                has_gate = bool(zm and (zm.get("gates") or zm.get("sh_gates")))
                is_sh = z["conn_name"].lower() in sh_zone_keys
                if has_gate or is_sh or math.hypot(zx, zy) <= 350000.0:
                    core_pts.append((zx, zy))
                    if zm:
                        for g in zm.get("gates", {}).values():
                            core_pts.append((zx + float(g["x"]), zy + float(g["z"])))
                        for shg in zm.get("sh_gates", {}).values():
                            core_pts.append((zx + float(shg["x"]), zy + float(shg["z"])))
            ref_pts = core_pts if core_pts else all_pts
            mid_x = (min(p[0] for p in ref_pts) + max(p[0] for p in ref_pts)) * 0.5
            mid_y = (min(p[1] for p in ref_pts) + max(p[1] for p in ref_pts)) * 0.5
            cx, cy = (mid_x * 0.25, mid_y * 0.25) if math.hypot(mid_x, mid_y) < 250000.0 else (mid_x, mid_y)
            sqrt3 = 1.7320508075688772
            max_hd = 200000.0
            for px, py in ref_pts:
                dx, dy = px - cx, py - cy
                d = max((2.0 / sqrt3) * abs(dy), abs(dx) + (1.0 / sqrt3) * abs(dy))
                if d > max_hd:
                    max_hd = d
            return float(cx), float(cy), max(790.0 / max_hd, 1e-9)
    return 0.0, 0.0, 790.0 / 200000.0


def _obj_has_map_transform_edit(obj):
    orig_loc = obj.get("x4_orig_loc")
    if orig_loc is not None and len(orig_loc) == 3:
        if (Vector(obj.location) - Vector((float(orig_loc[0]), float(orig_loc[1]), float(orig_loc[2])))).length > 1e-3:
            return True
    orig_rot = obj.get("x4_orig_rot")
    if orig_rot is not None and len(orig_rot) == 3:
        q_orig = Euler((float(orig_rot[0]), float(orig_rot[1]), float(orig_rot[2])), 'XYZ').to_quaternion().normalized()
        q_cur = _get_obj_local_quat(obj)
        if abs((q_cur @ q_orig.inverted()).normalized().w) < 0.999995:
            return True
    return False


def _cluster_has_modified_zones_or_gates(cluster_obj):
    if cluster_obj is None:
        return False
    for sec_obj in cluster_obj.children:
        if sec_obj.get("x4_type") != "sector":
            continue
        for z_obj in sec_obj.children:
            if z_obj.get("x4_type") != "zone":
                continue
            if _obj_has_map_transform_edit(z_obj):
                return True
            for g_obj in z_obj.children:
                if g_obj.get("x4_type") == "gate" and _obj_has_map_transform_edit(g_obj):
                    return True
    return False


def _extract_sector_zones_and_gates_spec(sec_obj, u_data=None):
    center_x, center_y, u_scale = _resolve_sector_map_normalization(sec_obj, u_data=u_data)
    s_mac_low = (sec_obj.get("x4_macro") or f"{sec_obj.name}_macro").lower()
    s_cached = (u_data.get("sector_macros", {}).get(s_mac_low) if u_data else None) or {}
    s_zones_cached = s_cached.get("zones", {})
    zm_db = (u_data.get("zone_macros", {}) if u_data else None) or {}

    zone_objs = [ch for ch in sec_obj.children if ch.get("x4_type") == "zone"]
    zone_objs.sort(key=lambda o: (o.get("x4_connection") or o.name).lower())

    zone_specs = []
    for z_obj in zone_objs:
        z_conn = (z_obj.get("x4_connection") or f"{z_obj.name}_connection").strip()
        z_mac = (z_obj.get("x4_macro") or f"{z_obj.name}_macro").strip()
        z_inf = s_zones_cached.get(z_conn.lower()) or {}

        raw_orig_zloc = z_obj.get("x4_orig_loc")
        if raw_orig_zloc is not None and len(raw_orig_zloc) == 3:
            orig_z_loc = Vector((float(raw_orig_zloc[0]), float(raw_orig_zloc[1]), float(raw_orig_zloc[2])))
        else:
            orig_z_loc = Vector((float(z_obj.location.x), float(z_obj.location.y), float(z_obj.location.z)))

        raw_orig_zrot = z_obj.get("x4_orig_rot")
        orig_z_rot = (
            (float(raw_orig_zrot[0]), float(raw_orig_zrot[1]), float(raw_orig_zrot[2]))
            if (raw_orig_zrot is not None and len(raw_orig_zrot) == 3)
            else (0.0, 0.0, 0.0)
        )

        raw_orig_zpos = z_obj.get("x4_orig_x4_pos")
        if raw_orig_zpos is not None and len(raw_orig_zpos) == 3:
            orig_z_x4_pos = (float(raw_orig_zpos[0]), float(raw_orig_zpos[1]), float(raw_orig_zpos[2]))
        elif z_inf:
            orig_z_x4_pos = (float(z_inf.get("x", 0.0)), float(z_inf.get("y", 0.0)), float(z_inf.get("z", 0.0)))
        else:
            orig_z_x4_pos = (
                float(center_x + orig_z_loc.x / u_scale),
                float(orig_z_loc.z / (u_scale * 0.1)),
                float(center_y + orig_z_loc.y / u_scale),
            )

        cur_z_loc = Vector(z_obj.location)
        z_pos_mod = (cur_z_loc - orig_z_loc).length > 1e-3
        q_z_cur = _get_obj_local_quat(z_obj)
        q_z_orig = Euler(orig_z_rot, 'XYZ').to_quaternion().normalized()
        q_z_delta = (q_z_cur @ q_z_orig.inverted()).normalized()
        z_rot_mod = abs(q_z_delta.w) < 0.999995

        if not z_pos_mod:
            z_pos_x4 = orig_z_x4_pos
        elif bool(z_obj.get("x4_was_clamped", False)):
            z_pos_x4 = (
                float(center_x + cur_z_loc.x / u_scale),
                float(cur_z_loc.z / (u_scale * 0.1)),
                float(center_y + cur_z_loc.y / u_scale),
            )
        else:
            dz = cur_z_loc - orig_z_loc
            z_pos_x4 = (
                float(orig_z_x4_pos[0] + dz.x / u_scale),
                float(orig_z_x4_pos[1] + dz.z / (u_scale * 0.1)),
                float(orig_z_x4_pos[2] + dz.y / u_scale),
            )

        zm_cached = zm_db.get(z_mac.lower()) or {}
        gates_cached = zm_cached.get("gates", {})
        gate_objs = [ch for ch in z_obj.children if ch.get("x4_type") == "gate"]
        gate_objs.sort(key=lambda o: (o.get("x4_connection") or o.name).lower())

        gate_specs = []
        for g_obj in gate_objs:
            g_conn = (g_obj.get("x4_connection") or g_obj.name).strip()
            g_mac = (g_obj.get("x4_macro") or "props_gates_anc_gate_macro").strip()
            g_inf = gates_cached.get(g_conn.lower()) or {}

            raw_og_loc = g_obj.get("x4_orig_loc")
            if raw_og_loc is not None and len(raw_og_loc) == 3:
                orig_g_loc = Vector((float(raw_og_loc[0]), float(raw_og_loc[1]), float(raw_og_loc[2])))
            else:
                orig_g_loc = Vector((float(g_obj.location.x), float(g_obj.location.y), float(g_obj.location.z)))

            raw_og_rot = g_obj.get("x4_orig_rot")
            if raw_og_rot is not None and len(raw_og_rot) == 3:
                orig_g_rot = (float(raw_og_rot[0]), float(raw_og_rot[1]), float(raw_og_rot[2]))
            else:
                orig_g_rot = (0.0, 0.0, float(g_inf.get("yaw", 0.0)))

            raw_og_pos = g_obj.get("x4_orig_x4_pos")
            if raw_og_pos is not None and len(raw_og_pos) == 3:
                orig_g_x4_pos = (float(raw_og_pos[0]), float(raw_og_pos[1]), float(raw_og_pos[2]))
            elif g_inf:
                orig_g_x4_pos = (float(g_inf.get("x", 0.0)), float(g_inf.get("y", 0.0)), float(g_inf.get("z", 0.0)))
            else:
                orig_g_x4_pos = (
                    float(orig_g_loc.x / u_scale),
                    float(orig_g_loc.z / (u_scale * 0.1)),
                    float(orig_g_loc.y / u_scale),
                )

            raw_og_quat = g_obj.get("x4_orig_x4_quat")
            if raw_og_quat is not None and len(raw_og_quat) == 4:
                orig_g_x4_quat = (
                    float(raw_og_quat[0]),
                    float(raw_og_quat[1]),
                    float(raw_og_quat[2]),
                    float(raw_og_quat[3]),
                )
            elif g_inf and ("qw" in g_inf):
                orig_g_x4_quat = (
                    float(g_inf.get("qw", 1.0)),
                    float(g_inf.get("qx", 0.0)),
                    float(g_inf.get("qy", 0.0)),
                    float(g_inf.get("qz", 0.0)),
                )
            else:
                q_fb = _blender_quat_to_x4_iso(Euler(orig_g_rot, 'XYZ').to_quaternion())
                orig_g_x4_quat = (float(q_fb.w), float(q_fb.x), float(q_fb.y), float(q_fb.z))

            cur_g_loc = Vector(g_obj.location)
            cur_g_quat = _get_obj_local_quat(g_obj)
            eff_g_loc = (q_z_delta @ cur_g_loc) if z_rot_mod else cur_g_loc
            eff_g_quat = (q_z_delta @ cur_g_quat).normalized() if z_rot_mod else cur_g_quat

            q_g_orig_b = Euler(orig_g_rot, 'XYZ').to_quaternion().normalized()
            g_pos_mod = (eff_g_loc - orig_g_loc).length > 1e-3
            q_g_delta_b = (eff_g_quat @ q_g_orig_b.inverted()).normalized()
            g_rot_mod = abs(q_g_delta_b.w) < 0.999995

            if not g_pos_mod:
                g_pos_x4 = orig_g_x4_pos
            else:
                dg = eff_g_loc - orig_g_loc
                g_pos_x4 = (
                    float(orig_g_x4_pos[0] + dg.x / u_scale),
                    float(orig_g_x4_pos[1] + dg.z / (u_scale * 0.1)),
                    float(orig_g_x4_pos[2] + dg.y / u_scale),
                )

            if not g_rot_mod:
                g_quat_x4 = orig_g_x4_quat
            else:
                q_ox4 = Quaternion(orig_g_x4_quat).normalized()
                q_nx4 = (_blender_quat_to_x4_iso(q_g_delta_b) @ q_ox4).normalized()
                g_quat_x4 = (float(q_nx4.w), float(q_nx4.x), float(q_nx4.y), float(q_nx4.z))

            gate_specs.append({
                "_obj": g_obj,
                "conn_name": g_conn,
                "macro_exact": g_mac,
                "pos_x4": g_pos_x4,
                "quat_x4": g_quat_x4,
                "eff_loc_b": (float(eff_g_loc.x), float(eff_g_loc.y), float(eff_g_loc.z)),
                "eff_quat_b": (float(eff_g_quat.w), float(eff_g_quat.x), float(eff_g_quat.y), float(eff_g_quat.z)),
                "modified": bool(g_pos_mod or g_rot_mod),
            })

        zone_specs.append({
            "_obj": z_obj,
            "conn_name": z_conn,
            "macro_exact": z_mac,
            "pos_x4": z_pos_x4,
            "pos_modified": bool(z_pos_mod),
            "rot_baked_to_gates": bool(z_rot_mod and len(gate_specs) > 0),
            "gates": gate_specs,
        })

    return zone_specs


def _recompute_sector_modified_flag(sec_obj, sdata):
    if sdata.is_new:
        sdata.is_modified = True
        return
    is_mod = (
        int(round(sdata.pos_x)) != int(round(sdata.orig_pos_x))
        or int(round(sdata.pos_y)) != int(round(sdata.orig_pos_y))
        or int(round(sdata.pos_z)) != int(round(sdata.orig_pos_z))
        or sdata.ingame_name.strip() != sdata.orig_ingame_name.strip()
        or int(sdata.t_name_page) != int(sdata.orig_name_page)
        or int(sdata.t_name_id) != int(sdata.orig_name_id)
        or sdata.description.strip() != sdata.orig_description.strip()
        or int(sdata.t_desc_page) != int(sdata.orig_desc_page)
        or int(sdata.t_desc_id) != int(sdata.orig_desc_id)
    )
    sdata.is_modified = bool(is_mod)


def _recompute_cluster_modified_flag(obj, cdata):
    if cdata.is_new:
        cdata.is_modified = True
        return
    col_now = int(obj.get("x4_hex_col", cdata.orig_col))
    row_now = int(obj.get("x4_hex_row", cdata.orig_row))
    env_now = cdata.environment_ref.strip()
    orig_env = cdata.orig_environment_ref.strip()
    secs = _get_ordered_cluster_sectors(obj)
    orig_sec_cnt = int(obj.get("x4_orig_sector_count", len(secs)))
    any_sec_mod = len(secs) != orig_sec_cnt or any(
        getattr(s, "x4_sector_data", None) is not None
        and s.x4_sector_data.is_initialized
        and (s.x4_sector_data.is_new or s.x4_sector_data.is_modified)
        for s in secs
    )
    is_mod = (
        col_now != int(cdata.orig_col)
        or row_now != int(cdata.orig_row)
        or cdata.ingame_name.strip() != cdata.orig_ingame_name.strip()
        or int(cdata.t_name_page) != int(cdata.orig_name_page)
        or int(cdata.t_name_id) != int(cdata.orig_name_id)
        or cdata.description.strip() != cdata.orig_description.strip()
        or int(cdata.t_desc_page) != int(cdata.orig_desc_page)
        or int(cdata.t_desc_id) != int(cdata.orig_desc_id)
        or (bool(env_now) and env_now != orig_env)
        or any_sec_mod
        or _cluster_has_modified_zones_or_gates(obj)
    )
    cdata.is_modified = bool(is_mod)


def refresh_cluster_sector_layout(context, cluster_obj):
    if cluster_obj is None:
        return
    sec_list = _get_ordered_cluster_sectors(cluster_obj)
    if not sec_list:
        return
    raw_inputs = []
    for s_obj in sec_list:
        sd = getattr(s_obj, "x4_sector_data", None)
        if sd is not None and sd.is_initialized:
            rx, rz = float(sd.pos_x), float(sd.pos_z)
        else:
            rx = float(s_obj.get("x4_pos_x", 0.0) or 0.0)
            rz = float(s_obj.get("x4_pos_z", 0.0) or 0.0)
        raw_inputs.append({"raw_x": rx, "raw_y": rz})

    positions_2d, sec_scale = ucore.calculate_sector_hex_layout(raw_inputs)
    for idx, s_obj in enumerate(sec_list):
        px, py = positions_2d[idx]
        s_obj.location = (px, py, 0.0)
        s_obj.scale = (sec_scale, sec_scale, sec_scale)

    if context is not None:
        try:
            x4_gateconnection_import.refresh_link_curves_for_cluster(context, cluster_obj)
        except Exception:
            pass
    goverlay.tag_redraw_all_view3d()


def _on_sector_data_edited(self, context):
    global _SUPPRESS_CLUSTER_DATA_UPDATE
    if _SUPPRESS_CLUSTER_DATA_UPDATE:
        return
    sec_obj = self.id_data
    if sec_obj is None or not isinstance(sec_obj, bpy.types.Object):
        return

    _SUPPRESS_CLUSTER_DATA_UPDATE = True
    try:
        sec_obj["x4_pos_x"] = float(round(self.pos_x))
        sec_obj["x4_pos_y"] = float(round(self.pos_y))
        sec_obj["x4_pos_z"] = float(round(self.pos_z))
        disp_nm = self.ingame_name.strip() or sec_obj.get("x4_sector_id", sec_obj.name)
        sec_obj["x4_ingame_name"] = disp_nm
        sec_obj["x4_description"] = self.description.strip()
        _recompute_sector_modified_flag(sec_obj, self)

        parent_cluster = goverlay.find_parent_cluster_obj(sec_obj)
        if parent_cluster is not None:
            cd = getattr(parent_cluster, "x4_cluster_data", None)
            if cd is not None and cd.is_initialized:
                _recompute_cluster_modified_flag(parent_cluster, cd)
            refresh_cluster_sector_layout(context, parent_cluster)
    finally:
        _SUPPRESS_CLUSTER_DATA_UPDATE = False

    goverlay.tag_redraw_all_view3d()


def _on_cluster_data_edited(self, context):
    global _SUPPRESS_CLUSTER_DATA_UPDATE
    if _SUPPRESS_CLUSTER_DATA_UPDATE:
        return
    obj = self.id_data
    if obj is None or not isinstance(obj, bpy.types.Object):
        return

    _SUPPRESS_CLUSTER_DATA_UPDATE = True
    try:
        old_disp_nm = obj.get("x4_ingame_name", "")
        if self.is_new:
            old_cid = obj.get("x4_cluster_id", obj.name)
            new_cid = _clean_cluster_id(self.cluster_id)
            if not new_cid:
                self.cluster_id = old_cid
            elif new_cid != old_cid:
                conflict = bpy.data.objects.get(new_cid)
                scene_objs = getattr(getattr(context, "scene", None), "objects", None)
                if (
                    conflict is not None
                    and conflict != obj
                    and (scene_objs is None or conflict.name not in scene_objs)
                    and conflict.users == 0
                ):
                    bpy.data.objects.remove(conflict, do_unlink=True)
                    conflict = None
                if conflict is not None and conflict != obj:
                    self.cluster_id = old_cid
                else:
                    self.cluster_id = new_cid
                    self.cluster_macro_exact = f"{new_cid}_macro"
                    self.md_macro_exact = f"{new_cid}_macro"
                    obj.name = new_cid
                    obj["x4_cluster_id"] = new_cid
                    obj["x4_connection"] = f"{new_cid}_connection"
                    obj["x4_macro"] = f"{new_cid}_macro"
                    if self.environment_ref.strip() in ("", old_cid):
                        self.environment_ref = new_cid
                    if self.ingame_name.strip() == old_cid:
                        self.ingame_name = new_cid
                    for idx_s, sec_obj in enumerate(_get_ordered_cluster_sectors(obj), start=1):
                        old_sid = sec_obj.get("x4_sector_id", sec_obj.name)
                        m_num = re.search(r"_Sector(\d+)$", old_sid, re.IGNORECASE)
                        sec_num = int(m_num.group(1)) if m_num else idx_s
                        new_sid = f"{new_cid}_Sector{sec_num:03d}"
                        sec_obj.name = new_sid
                        sec_obj["x4_sector_id"] = new_sid
                        sec_obj["x4_connection"] = f"{new_sid}_connection"
                        sec_obj["x4_macro"] = f"{new_sid}_macro"
                        sec_obj["x4_cluster_conn"] = f"{new_cid}_connection"
                        sd = getattr(sec_obj, "x4_sector_data", None)
                        if sd is not None and sd.is_initialized:
                            sd.sector_id = new_sid
                            sd.sector_macro_exact = f"{new_sid}_macro"
                            sd.md_macro_exact = f"{new_sid}_macro"
                            if sd.ingame_name.strip() in (old_cid, old_sid):
                                sd.ingame_name = self.ingame_name.strip() or new_cid
                        for z_obj in sec_obj.children:
                            if z_obj.get("x4_type") == "zone":
                                new_zid = f"Zone001_{new_sid}"
                                z_obj.name = new_zid
                                z_obj["x4_connection"] = f"{new_zid}_connection"
                                z_obj["x4_macro"] = f"{new_zid}_macro"
                                z_obj["x4_hier_path"] = f"{new_cid}_connection/{new_sid}_connection/{new_zid}_connection".lower()
            elif self.cluster_id != new_cid:
                self.cluster_id = new_cid

        disp_nm = self.ingame_name.strip() or obj.get("x4_cluster_id", obj.name)
        obj["x4_ingame_name"] = disp_nm
        obj["x4_description"] = self.description.strip()
        obj["x4_environment_ref"] = (self.environment_ref or obj.get("x4_cluster_id", obj.name)).strip()

        sec_children = _get_ordered_cluster_sectors(obj)
        if self.is_new and len(sec_children) == 1:
            s0 = sec_children[0]
            sd0 = getattr(s0, "x4_sector_data", None)
            if sd0 is not None and sd0.is_initialized and sd0.ingame_name.strip() in ("", old_disp_nm, obj.name):
                sd0.ingame_name = disp_nm
            s0["x4_ingame_name"] = sd0.ingame_name.strip() if (sd0 and sd0.is_initialized and sd0.ingame_name.strip()) else disp_nm

        _recompute_cluster_modified_flag(obj, self)
    finally:
        _SUPPRESS_CLUSTER_DATA_UPDATE = False

    goverlay.tag_redraw_all_view3d()


def populate_cluster_object_data(obj, c_info, is_new=False):
    global _SUPPRESS_CLUSTER_DATA_UPDATE
    cdata = getattr(obj, "x4_cluster_data", None)
    if cdata is None:
        return

    _SUPPRESS_CLUSTER_DATA_UPDATE = True
    try:
        cid = c_info.get("cluster_id") or obj.get("x4_cluster_id") or obj.name
        nm = (c_info.get("ingame_name") or "").strip()
        ds = (c_info.get("description") or "").strip()
        env_r = (c_info.get("environment_ref") or cid).strip()
        n_pg = int(c_info.get("t_name_page", 0) or 0)
        n_id = int(c_info.get("t_name_id", 0) or 0)
        d_pg = int(c_info.get("t_desc_page", 0) or 0)
        d_id = int(c_info.get("t_desc_id", 0) or 0)
        col_i = int(c_info.get("col", obj.get("x4_hex_col", 0)))
        row_i = int(c_info.get("row", obj.get("x4_hex_row", 0)))

        cdata.is_initialized = True
        cdata.is_new = bool(is_new)
        cdata.is_modified = bool(is_new)
        cdata.source_ext = c_info.get("source_ext", "basegame")
        cdata.source_dir = c_info.get("source_dir", obj.get("x4_source_dir", ""))
        cdata.orig_has_offset = bool(c_info.get("has_offset", obj.get("x4_has_offset", True)))
        cdata.cluster_vfs_rel = c_info.get("cluster_vfs_rel", "maps/xu_ep2_universe/clusters.xml")
        cdata.cluster_macro_exact = c_info.get("cluster_macro_exact") or c_info.get("macro_ref") or f"{cid}_macro"
        cdata.md_vfs_rel = c_info.get("md_vfs_rel", "libraries/mapdefaults.xml")
        cdata.md_macro_exact = c_info.get("md_macro_exact") or c_info.get("macro_ref") or f"{cid}_macro"
        cdata.md_has_ident = bool(c_info.get("md_has_ident", False))
        cdata.md_has_desc_attr = bool(c_info.get("md_has_desc_attr", False))

        cdata.cluster_id = cid
        cdata.ingame_name = nm
        cdata.t_name_page = n_pg
        cdata.t_name_id = n_id
        cdata.description = ds
        cdata.t_desc_page = d_pg
        cdata.t_desc_id = d_id
        cdata.environment_ref = env_r

        cdata.orig_col = col_i
        cdata.orig_row = row_i
        cdata.orig_ingame_name = nm
        cdata.orig_name_page = n_pg
        cdata.orig_name_id = n_id
        cdata.orig_description = ds
        cdata.orig_desc_page = d_pg
        cdata.orig_desc_id = d_id
        cdata.orig_environment_ref = env_r
    finally:
        _SUPPRESS_CLUSTER_DATA_UPDATE = False


def populate_sector_object_data(sec_obj, s_info, is_new=False):
    global _SUPPRESS_CLUSTER_DATA_UPDATE
    sdata = getattr(sec_obj, "x4_sector_data", None)
    if sdata is None:
        return

    _SUPPRESS_CLUSTER_DATA_UPDATE = True
    try:
        sid = s_info.get("sector_id") or sec_obj.get("x4_sector_id") or sec_obj.name
        s_mac = s_info.get("macro_ref") or sec_obj.get("x4_macro") or f"{sid}_macro"
        nm = (s_info.get("ingame_name") or "").strip()
        ds = (s_info.get("description") or "").strip()
        n_pg = int(s_info.get("t_name_page", 0) or 0)
        n_id = int(s_info.get("t_name_id", 0) or 0)
        d_pg = int(s_info.get("t_desc_page", 0) or 0)
        d_id = int(s_info.get("t_desc_id", 0) or 0)
        px = int(round(float(s_info.get("x", sec_obj.get("x4_pos_x", 0.0)) or 0.0)))
        py = int(round(float(s_info.get("y", sec_obj.get("x4_pos_y", 0.0)) or 0.0)))
        pz = int(round(float(s_info.get("z", sec_obj.get("x4_pos_z", 0.0)) or 0.0)))

        sdata.is_initialized = True
        sdata.is_new = bool(is_new)
        sdata.is_modified = bool(is_new)
        sdata.sector_id = sid
        sdata.sector_macro_exact = s_mac
        sdata.md_vfs_rel = s_info.get("md_vfs_rel", "libraries/mapdefaults.xml")
        sdata.md_macro_exact = s_info.get("md_macro_exact") or s_mac
        sdata.md_has_ident = bool(s_info.get("md_has_ident", False))
        sdata.md_has_desc_attr = bool(s_info.get("md_has_desc_attr", False))
        sdata.orig_has_offset = bool(s_info.get("has_offset", sec_obj.get("x4_has_offset", False)))

        sdata.pos_x = px
        sdata.pos_y = py
        sdata.pos_z = pz
        sdata.ingame_name = nm
        sdata.t_name_page = n_pg
        sdata.t_name_id = n_id
        sdata.description = ds
        sdata.t_desc_page = d_pg
        sdata.t_desc_id = d_id

        sdata.orig_pos_x = px
        sdata.orig_pos_y = py
        sdata.orig_pos_z = pz
        sdata.orig_ingame_name = nm
        sdata.orig_name_page = n_pg
        sdata.orig_name_id = n_id
        sdata.orig_description = ds
        sdata.orig_desc_page = d_pg
        sdata.orig_desc_id = d_id

        parent_c = goverlay.find_parent_cluster_obj(sec_obj)
        if parent_c is not None and not is_new and "x4_orig_sector_count" not in parent_c:
            parent_c["x4_orig_sector_count"] = len(_get_ordered_cluster_sectors(parent_c))
        elif parent_c is not None and not is_new:
            parent_c["x4_orig_sector_count"] = len(
                [s for s in _get_ordered_cluster_sectors(parent_c) if not getattr(s.x4_sector_data, "is_new", False)]
            )
    finally:
        _SUPPRESS_CLUSTER_DATA_UPDATE = False


def resolve_cluster_blend_paths(context, g_props, cluster_id_str, environment_ref=""):
    clean_cid = _clean_cluster_id(cluster_id_str)
    if not clean_cid:
        return None, ""

    blend_filename = f"{clean_cid}.blend"
    clean_env = _clean_cluster_id(environment_ref) if environment_ref else ""
    search_filenames = [blend_filename]
    if clean_env and clean_env.lower() != clean_cid.lower():
        search_filenames.append(f"{clean_env}.blend")

    addon_id = __package__.split(".")[0]
    prefs = None
    if context and getattr(context, "preferences", None):
        addon_entry = context.preferences.addons.get(addon_id)
        if addon_entry:
            prefs = addon_entry.preferences

    p1_assets = (getattr(prefs, "p1_assets_path", "") or "").strip() if prefs else ""
    p1_data = (getattr(prefs, "p1_data_path", "") or "").strip() if prefs else ""

    mod_dir = _resolve_selected_mod_dir(g_props) if g_props else ""
    root_p = (
        x4_mod_paths.normalize_mod_dir(getattr(g_props, "root_path", "")) if g_props else ""
    ) or ucore.resolve_root_path(context=context)

    if p1_assets:
        primary_dir = os.path.normpath(p1_assets)
    elif p1_data:
        primary_dir = os.path.join(os.path.dirname(os.path.normpath(p1_data)), "p1[assets]")
    elif mod_dir:
        primary_dir = os.path.join(mod_dir, "assets", "environments", "clusters", "p1[assets]")
    elif root_p:
        primary_dir = os.path.join(root_p, "p1[assets]")
    else:
        primary_dir = os.path.join(os.path.expanduser("~"), "Documents", "Blender", "p1[assets]")

    candidate_dirs = [primary_dir]
    if mod_dir:
        for extra_d in (
            os.path.join(mod_dir, "assets", "environments", "clusters", "p1[assets]"),
            os.path.join(mod_dir, "assets", "environments", "clusters"),
        ):
            if os.path.normcase(extra_d) not in {os.path.normcase(d) for d in candidate_dirs}:
                candidate_dirs.append(extra_d)

    for target_fn in search_filenames:
        for c_dir in candidate_dirs:
            if not c_dir or not os.path.isdir(c_dir):
                continue
            cand_fp = os.path.join(c_dir, target_fn)
            if os.path.isfile(cand_fp):
                return cand_fp, os.path.join(primary_dir, blend_filename)
            try:
                for fn in os.listdir(c_dir):
                    if fn.lower() == target_fn.lower():
                        found_fp = os.path.join(c_dir, fn)
                        if os.path.isfile(found_fp):
                            return found_fp, os.path.join(primary_dir, blend_filename)
            except OSError:
                pass

    return None, os.path.join(primary_dir, blend_filename)


def resolve_sector_blend_paths(context, g_props, sector_id_str):
    clean_sid = _clean_sector_id(sector_id_str)
    if not clean_sid:
        return None, ""

    blend_filename = f"{clean_sid}.blend"

    addon_id = __package__.split(".")[0]
    prefs = None
    if context and getattr(context, "preferences", None):
        addon_entry = context.preferences.addons.get(addon_id)
        if addon_entry:
            prefs = addon_entry.preferences

    p1_assets = (getattr(prefs, "p1_assets_path", "") or "").strip() if prefs else ""
    p1_data = (getattr(prefs, "p1_data_path", "") or "").strip() if prefs else ""

    mod_dir = _resolve_selected_mod_dir(g_props) if g_props else ""
    root_p = (
        x4_mod_paths.normalize_mod_dir(getattr(g_props, "root_path", "")) if g_props else ""
    ) or ucore.resolve_root_path(context=context)

    if p1_assets:
        primary_dir = os.path.normpath(p1_assets)
    elif p1_data:
        primary_dir = os.path.join(os.path.dirname(os.path.normpath(p1_data)), "p1[assets]")
    elif mod_dir:
        primary_dir = os.path.join(mod_dir, "assets", "environments", "clusters", "p1[assets]")
    elif root_p:
        primary_dir = os.path.join(root_p, "p1[assets]")
    else:
        primary_dir = os.path.join(os.path.expanduser("~"), "Documents", "Blender", "p1[assets]")

    candidate_dirs = [primary_dir]
    if mod_dir:
        for extra_d in (
            os.path.join(mod_dir, "assets", "environments", "clusters", "p1[assets]"),
            os.path.join(mod_dir, "assets", "environments", "clusters"),
            os.path.join(mod_dir, "sectors"),
            mod_dir,
        ):
            if os.path.normcase(extra_d) not in {os.path.normcase(d) for d in candidate_dirs}:
                candidate_dirs.append(extra_d)

    for c_dir in candidate_dirs:
        if not c_dir or not os.path.isdir(c_dir):
            continue
        cand_fp = os.path.join(c_dir, blend_filename)
        if os.path.isfile(cand_fp):
            return cand_fp, os.path.join(primary_dir, blend_filename)
        try:
            for fn in os.listdir(c_dir):
                if fn.lower() == blend_filename.lower():
                    found_fp = os.path.join(c_dir, fn)
                    if os.path.isfile(found_fp):
                        return found_fp, os.path.join(primary_dir, blend_filename)
        except OSError:
            pass

    return None, os.path.join(primary_dir, blend_filename)


def is_cluster_blend_ready(context, g_props, cluster_obj):
    if cluster_obj is None or context is None or getattr(context, "scene", None) is None:
        return False, None, ""
    if cluster_obj.name not in context.scene.objects:
        return False, None, ""
    cdata = getattr(cluster_obj, "x4_cluster_data", None)
    raw_cid = (cdata.cluster_id if (cdata and cdata.is_initialized) else "") or cluster_obj.get("x4_cluster_id", cluster_obj.name)
    env_ref = (cdata.environment_ref if (cdata and cdata.is_initialized) else "") or cluster_obj.get("x4_environment_ref", "")
    existing_fp, target_fp = resolve_cluster_blend_paths(context, g_props, raw_cid, environment_ref=env_ref)
    return bool(existing_fp and os.path.isfile(existing_fp)), existing_fp, target_fp


def is_cluster_sector_data_ready(context, g_props, cluster_obj):
    if cluster_obj is None or context is None or getattr(context, "scene", None) is None:
        return False
    if cluster_obj.name not in context.scene.objects:
        return False
    cdata = getattr(cluster_obj, "x4_cluster_data", None)
    if cdata is not None and cdata.is_initialized and cdata.is_new:
        ready, _, _ = is_cluster_blend_ready(context, g_props, cluster_obj)
        return ready
    return True


class X4SectorObjectData(bpy.types.PropertyGroup):
    is_initialized: BoolProperty(default=False)
    is_new: BoolProperty(default=False)
    is_modified: BoolProperty(default=False)

    sector_id: StringProperty(name="Sector ID", default="")
    sector_macro_exact: StringProperty(default="")
    md_vfs_rel: StringProperty(default="libraries/mapdefaults.xml")
    md_macro_exact: StringProperty(default="")
    md_has_ident: BoolProperty(default=False)
    md_has_desc_attr: BoolProperty(default=False)
    orig_has_offset: BoolProperty(default=False)

    pos_x: IntProperty(
        name="X",
        description="Sector X coordinate inside the Cluster (X4 meters; updates map layout live)",
        default=0,
        step=1000000,
        update=_on_sector_data_edited,
    )
    pos_y: IntProperty(
        name="Y",
        description="Sector Y (vertical) coordinate inside the Cluster (X4 meters)",
        default=0,
        step=1000000,
        update=_on_sector_data_edited,
    )
    pos_z: IntProperty(
        name="Z",
        description="Sector Z (north/south) coordinate inside the Cluster (X4 meters; updates map layout live)",
        default=0,
        step=1000000,
        update=_on_sector_data_edited,
    )
    ingame_name: StringProperty(
        name="Sector Name",
        description="Localized sector name written to t/0001*.xml and referenced in mapdefaults.xml",
        default="",
        update=_on_sector_data_edited,
    )
    t_name_page: IntProperty(
        name="Page",
        description="Language Page ID for Sector Name (manually editable)",
        default=0,
        min=0,
        max=99999999,
        update=_on_sector_data_edited,
    )
    t_name_id: IntProperty(
        name="ID",
        description="Text ID (<t id='...'>) for Sector Name (manually editable)",
        default=0,
        min=0,
        max=99999999,
        update=_on_sector_data_edited,
    )
    description: StringProperty(
        name="Description",
        description="Localized sector description written to t/0001*.xml and referenced in mapdefaults.xml",
        default="",
        update=_on_sector_data_edited,
    )
    t_desc_page: IntProperty(
        name="Page",
        description="Language Page ID for Sector Description (manually editable)",
        default=0,
        min=0,
        max=99999999,
        update=_on_sector_data_edited,
    )
    t_desc_id: IntProperty(
        name="ID",
        description="Text ID (<t id='...'>) for Sector Description (manually editable)",
        default=0,
        min=0,
        max=99999999,
        update=_on_sector_data_edited,
    )

    orig_pos_x: IntProperty(default=0)
    orig_pos_y: IntProperty(default=0)
    orig_pos_z: IntProperty(default=0)
    orig_ingame_name: StringProperty(default="")
    orig_name_page: IntProperty(default=0)
    orig_name_id: IntProperty(default=0)
    orig_description: StringProperty(default="")
    orig_desc_page: IntProperty(default=0)
    orig_desc_id: IntProperty(default=0)


class X4ClusterObjectData(bpy.types.PropertyGroup):
    is_initialized: BoolProperty(default=False)
    is_new: BoolProperty(default=False)
    is_modified: BoolProperty(default=False)
    source_ext: StringProperty(default="basegame")
    source_dir: StringProperty(default="")
    orig_has_offset: BoolProperty(default=True)

    cluster_vfs_rel: StringProperty(default="maps/xu_ep2_universe/clusters.xml")
    cluster_macro_exact: StringProperty(default="")
    md_vfs_rel: StringProperty(default="libraries/mapdefaults.xml")
    md_macro_exact: StringProperty(default="")
    md_has_ident: BoolProperty(default=False)
    md_has_desc_attr: BoolProperty(default=False)

    cluster_id: StringProperty(
        name="Cluster ID",
        description="Technical identifier (e.g. Cluster_Custom01 -> _macro, _connection & .blend)",
        default="Cluster_Custom01",
        update=_on_cluster_data_edited,
    )
    ingame_name: StringProperty(
        name="Cluster Name",
        description="Localized cluster name written to t/0001*.xml and referenced in mapdefaults.xml",
        default="",
        update=_on_cluster_data_edited,
    )
    t_name_page: IntProperty(
        name="Page",
        description="Language Page ID for Cluster Name (from Target Mod or vanilla, manually editable)",
        default=0,
        min=0,
        max=99999999,
        update=_on_cluster_data_edited,
    )
    t_name_id: IntProperty(
        name="ID",
        description="Text ID (<t id='...'>) for Cluster Name (manually editable)",
        default=0,
        min=0,
        max=99999999,
        update=_on_cluster_data_edited,
    )
    description: StringProperty(
        name="Description",
        description="Localized cluster description written to t/0001*.xml and referenced in mapdefaults.xml",
        default="",
        update=_on_cluster_data_edited,
    )
    t_desc_page: IntProperty(
        name="Page",
        description="Language Page ID for Description (manually editable)",
        default=0,
        min=0,
        max=99999999,
        update=_on_cluster_data_edited,
    )
    t_desc_id: IntProperty(
        name="ID",
        description="Text ID (<t id='...'>) for Description (manually editable)",
        default=0,
        min=0,
        max=99999999,
        update=_on_cluster_data_edited,
    )
    environment_ref: StringProperty(
        name="Environment",
        description="Visual cluster component ref in <connection ref='content'> (e.g. Cluster_01 or Cluster_Custom01)",
        default="",
        update=_on_cluster_data_edited,
    )

    orig_col: IntProperty(default=0)
    orig_row: IntProperty(default=0)
    orig_ingame_name: StringProperty(default="")
    orig_name_page: IntProperty(default=0)
    orig_name_id: IntProperty(default=0)
    orig_description: StringProperty(default="")
    orig_desc_page: IntProperty(default=0)
    orig_desc_id: IntProperty(default=0)
    orig_environment_ref: StringProperty(default="")


class X4GalaxyMapProperties(bpy.types.PropertyGroup):
    root_path: StringProperty(
        name="X4 Root Path",
        description="Unpacked X4 Foundations root folder (containing maps/, index/, libraries/)",
        subtype='DIR_PATH',
        default="",
        update=_on_root_path_update,
    )
    color_mode: EnumProperty(
        name="Color Mode",
        description="Choose how Clusters and Sectors are colored on the Galaxy Map",
        items=[
            ('FACTION', "By Faction", "Color clusters and sectors by their owning X4 faction (god.xml + factions.xml)"),
            ('SOURCE', "By DLC / Mod", "Color clusters and sectors by Basegame, DLC, or Mod"),
            ('UNIFORM', "Uniform", "Use a single uniform color"),
        ],
        default='FACTION',
        update=_on_color_mode_update,
    )
    show_blender_obj_names: BoolProperty(
        name="Blender Object Names",
        description="Toggle native Blender object name labels on cluster/sector meshes",
        default=False,
        update=_on_toggle_blender_names,
    )

    show_hex_grid: BoolProperty(
        name="Show Hex Grid",
        description="Display the subtle non-mesh GPU hexagonal background grid in Galaxy Map scenes",
        default=True,
        update=_on_overlay_prop_update,
    )
    hide_blender_grid: BoolProperty(
        name="Hide Blender Grid",
        description="Hide Blender's native rectangular floor/ortho grid and XYZ axes in the Galaxy Map view",
        default=True,
        update=_on_toggle_hide_blender_grid,
    )
    grid_margin: IntProperty(
        name="Grid Margin",
        description="Number of extra empty hex rings drawn around the galaxy bounds",
        default=4,
        min=1,
        max=20,
        update=_on_grid_bounds_update,
    )
    grid_opacity: FloatProperty(
        name="Grid Opacity",
        description="Opacity of the GPU background hex grid lines",
        default=0.11,
        min=0.02,
        max=1.0,
        subtype='FACTOR',
        update=_on_overlay_prop_update,
    )
    grid_color: FloatVectorProperty(
        name="Grid Color",
        description="Line color of the background hex grid",
        subtype='COLOR',
        size=3,
        default=(0.45, 0.45, 0.47),
        min=0.0,
        max=1.0,
        update=_on_overlay_prop_update,
    )
    label_mode: EnumProperty(
        name="Map Labels",
        description="Choose what labels the GPU overlay draws on the Galaxy Map",
        items=[
            ('INGAME_NAMES', "In-Game Names", "Show localized cluster names from mapdefaults/t-files"),
            ('NAMES_AND_COORDS', "Names + (Col, Row)", "Show localized cluster names together with hex coordinates"),
            ('CLUSTER_IDS', "Cluster IDs", "Show technical IDs (e.g. Cluster_01)"),
            ('HEX_COORDS_ALL', "All Hex Coords", "Show (Col, Row) on every visible hex cell (zoom in)"),
            ('OFF', "Off", "Hide GPU viewport text labels"),
        ],
        default='INGAME_NAMES',
        update=_on_overlay_prop_update,
    )

    has_free_hex_selection: BoolProperty(default=False)
    free_hex_col: IntProperty(default=0)
    free_hex_row: IntProperty(default=0)

    target_mod_enum: EnumProperty(
        name="Target Mod",
        description="Select which mod receives new Cluster XMLs and <diff> patches on export",
        items=_get_target_mod_items,
    )
    custom_mod_dir: StringProperty(
        name="Mod Folder",
        description="Custom mod root directory (e.g. .../extensions/my_mod)",
        subtype='DIR_PATH',
        default="",
    )
    file_prefix: StringProperty(
        name="XML Prefix",
        description="Prefix for <prefix>_clusters.xml, _sectors.xml, _zones.xml when exporting new clusters (empty = mod folder name)",
        default="",
    )


class X4_OT_GalaxyImportFull(bpy.types.Operator):
    bl_idname = "x4.galaxy_import_full"
    bl_label = "Import / Reload Galaxy Map"
    bl_description = "Loads or reloads the complete X4 Galaxy Map (Basegame + DLCs + Mod Locations) into Blender"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        g_props = context.scene.x4_galaxy_props
        root_p = x4_mod_paths.normalize_mod_dir(g_props.root_path) or ucore.resolve_root_path(context=context)
        if not root_p or not os.path.isdir(root_p):
            self.report({'ERROR'}, "Please set a valid unpacked X4 Root Path first.")
            return {'CANCELLED'}

        was_galaxy = getattr(context.scene, "x4_current_macro_class", "").lower() == "galaxy"
        g_props.root_path = root_p
        g_props.has_free_hex_selection = False
        if not was_galaxy:
            g_props.show_hex_grid = True
        context.scene.x4_current_macro_class = "galaxy"
        context.scene.x4_current_root_path = root_p
        x4_mod_paths.remember_unpacked_x4_root(root_p)

        res = bpy.ops.import_scene.x4_galaxy_import(
            filepath="",
            clear_existing=True,
            color_mode=g_props.color_mode,
            force_reload_cache=True,
        )
        if 'FINISHED' not in res:
            return res

        bpy.ops.import_scene.x4_cluster_import(
            filepath="",
            color_mode=g_props.color_mode,
        )
        bpy.ops.import_scene.x4_sector_import(
            filepath="",
            only_connector_zones=False,
        )
        bpy.ops.import_scene.x4_gateconnection_import(
            filepath="",
            import_superhighways=True,
        )

        ensure_hex_grid_draw_handler()
        goverlay.ensure_hex_click_watcher()
        mark_hex_grid_dirty()
        return {'FINISHED'}


class X4_OT_GalaxyTopView(bpy.types.Operator):
    bl_idname = "x4.galaxy_top_view"
    bl_label = "Top Ortho Map View"
    bl_description = "Aligns the 3D Viewport to Top Orthographic view"
    bl_options = {'REGISTER'}

    focus_selected: BoolProperty(default=False)

    def execute(self, context):
        g_props = context.scene.x4_galaxy_props
        hide_nat_grid = bool(getattr(g_props, "hide_blender_grid", True))
        sel_cluster = goverlay.get_selected_cluster(context) if self.focus_selected else None

        if sel_cluster is not None:
            bx, by = float(sel_cluster.location.x), float(sel_cluster.location.y)
            for area in context.screen.areas:
                if area.type == 'VIEW_3D':
                    for space in area.spaces:
                        if space.type == 'VIEW_3D':
                            rv3d = space.region_3d
                            space.clip_start = 10.0
                            space.clip_end = 300000.0
                            rv3d.view_perspective = 'ORTHO'
                            rv3d.view_location = (bx, by, 0.0)
                            rv3d.view_rotation = (1.0, 0.0, 0.0, 0.0)
                            rv3d.view_distance = 14000.0
            if hide_nat_grid:
                ucore.set_blender_grid_visible(context, False)
        else:
            ucore.frame_galaxy_viewport(context, hide_native_grid=hide_nat_grid)
        goverlay.tag_redraw_all_view3d()
        return {'FINISHED'}


class X4_OT_GalaxyCreateNewCluster(bpy.types.Operator):
    bl_idname = "x4.galaxy_create_new_cluster"
    bl_label = "Create new cluster"
    bl_description = "Creates a new Cluster on the clicked free Hex Cell (can be repeated on further hex cells; exported via Export Galaxy)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        g_props = context.scene.x4_galaxy_props
        col = int(g_props.free_hex_col)
        row = int(g_props.free_hex_row)

        occupied = ucore.get_cached_or_scene_occupied_cells(context)
        if (col, row) in occupied:
            g_props.has_free_hex_selection = False
            self.report({'WARNING'}, "Selected Hex Cell is already occupied.")
            return {'CANCELLED'}

        clean_cid = _compute_next_free_cluster_id(context)
        t_pg, t_nid, t_did = _compute_next_free_mod_tids(context, g_props, preferred_page=0)
        hr = ucore.offset_to_half_row(col, row)
        x4_x, x4_z = ucore.offset_to_x4_xz(col, row)

        mod_dir = _resolve_selected_mod_dir(g_props)
        source_ext_name = os.path.basename(mod_dir) if mod_dir else "custom_mod"

        u_data = ucore._UNIVERSE_CACHE.get("data")
        universe_name = u_data["universe_name"] if u_data else "XU_EP2_universe"
        factions_db = u_data.get("factions") if u_data else None

        context.scene.x4_current_macro_class = "galaxy"

        master_col = bpy.data.collections.get(universe_name)
        if master_col is None:
            master_col = bpy.data.collections.new(universe_name)
            context.scene.collection.children.link(master_col)

        _, clusters_col, _ = ucore.get_or_create_source_subcollections(
            master_col,
            source_ext_name,
            create_clusters=True,
            create_connections=True,
        )

        c_info = {
            "conn_name": f"{clean_cid}_connection",
            "cluster_id": clean_cid,
            "macro_ref": f"{clean_cid}_macro",
            "x": float(x4_x),
            "y": 0.0,
            "z": float(x4_z),
            "col": col,
            "row": row,
            "half_row": hr,
            "has_offset": True,
            "source_ext": source_ext_name,
            "source_dir": mod_dir or "",
            "owner_faction": "ownerless",
            "owner_name": "Neutral / Ownerless",
            "ingame_name": clean_cid,
            "description": "",
            "environment_ref": clean_cid,
            "t_name_page": t_pg,
            "t_name_id": t_nid,
            "t_desc_page": t_pg,
            "t_desc_id": t_did,
            "is_new": True,
        }

        cluster_obj = x4_galaxy_import.create_cluster_object_in_collection(
            c_info,
            clusters_col,
            color_mode=g_props.color_mode,
            factions_db=factions_db,
            show_blender_names=g_props.show_blender_obj_names,
        )
        cluster_obj["x4_environment_ref"] = clean_cid

        s_pg, s_nid, s_did = _compute_next_free_mod_tids(context, g_props, preferred_page=t_pg)
        s_id = f"{clean_cid}_Sector001"
        sectors_dict = {
            f"{s_id}_connection".lower(): {
                "conn_name": f"{s_id}_connection",
                "sector_id": s_id,
                "macro_ref": f"{s_id}_macro",
                "x": 0.0,
                "y": 0.0,
                "z": 0.0,
                "has_offset": False,
                "owner_faction": "ownerless",
                "owner_name": "Neutral / Ownerless",
                "ingame_name": clean_cid,
                "description": "",
                "t_name_page": s_pg,
                "t_name_id": s_nid,
                "t_desc_page": s_pg,
                "t_desc_id": s_did,
                "is_new": True,
            }
        }
        x4_cluster_import.populate_cluster_sectors(
            cluster_obj,
            c_info,
            {"sectors": sectors_dict},
            color_mode=g_props.color_mode,
            factions_db=factions_db,
            show_blender_names=g_props.show_blender_obj_names,
        )
        cluster_obj["x4_orig_sector_count"] = 1

        for sec_obj in cluster_obj.children:
            if sec_obj.get("x4_type") != "sector":
                continue
            sec_obj["x4_map_center_x"] = 0.0
            sec_obj["x4_map_center_y"] = 0.0
            sec_obj["x4_map_uniform_scale"] = 790.0 / 200000.0
            z_id = f"Zone001_{s_id}"
            z_empty = bpy.data.objects.new(z_id, None)
            z_empty.empty_display_type = 'CIRCLE'
            z_empty.empty_display_size = 36.0
            z_empty.location = (0.0, 0.0, 0.0)
            z_empty.rotation_euler = (0.0, 0.0, 0.0)
            z_empty.parent = sec_obj
            z_empty["x4_type"] = "zone"
            z_empty["x4_connection"] = f"{z_id}_connection"
            z_empty["x4_macro"] = f"{z_id}_macro"
            z_empty["x4_hier_path"] = f"{c_info['conn_name']}/{sec_obj['x4_connection']}/{z_id}_connection".lower()
            z_empty["x4_was_clamped"] = False
            z_empty["x4_orig_loc"] = (0.0, 0.0, 0.0)
            z_empty["x4_orig_rot"] = (0.0, 0.0, 0.0)
            z_empty["x4_orig_x4_pos"] = (0.0, 0.0, 0.0)
            clusters_col.objects.link(z_empty)

        g_props.has_free_hex_selection = False
        for o in list(context.selected_objects):
            o.select_set(False)
        cluster_obj.select_set(True)
        context.view_layer.objects.active = cluster_obj

        ensure_hex_grid_draw_handler()
        mark_hex_grid_dirty()
        self.report({'INFO'}, f"Created new cluster '{clean_cid}' — edit details in Cluster Data or click another free Hex.")
        return {'FINISHED'}


class X4_OT_GalaxyAssignNextModTId(bpy.types.Operator):
    bl_idname = "x4.galaxy_assign_next_mod_tid"
    bl_label = "Assign Target Mod Page & Free IDs"
    bl_description = "Fills in the Target Mod's Page ID and the next free Name & Description IDs for the selected Cluster"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        cluster_obj = goverlay.get_selected_cluster(context)
        if cluster_obj is None:
            return {'CANCELLED'}
        cdata = cluster_obj.x4_cluster_data
        g_props = context.scene.x4_galaxy_props
        pg, nid, did = _compute_next_free_mod_tids(context, g_props, preferred_page=0, exclude_obj=cluster_obj)
        cdata.t_name_page = pg
        cdata.t_name_id = nid
        cdata.t_desc_page = pg
        cdata.t_desc_id = did
        self.report({'INFO'}, f"Assigned Page {pg}, Name ID {nid}, Description ID {did}.")
        return {'FINISHED'}


class X4_OT_GalaxyRevertClusterEdits(bpy.types.Operator):
    bl_idname = "x4.galaxy_revert_cluster_edits"
    bl_label = "Revert Cluster Edits"
    bl_description = "Restores the selected existing Cluster's position and properties back to its original XML values"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        global _SUPPRESS_CLUSTER_DATA_UPDATE
        cluster_obj = goverlay.get_selected_cluster(context)
        if cluster_obj is None:
            return {'CANCELLED'}
        cdata = cluster_obj.x4_cluster_data
        if cdata.is_new:
            return {'CANCELLED'}

        _SUPPRESS_CLUSTER_DATA_UPDATE = True
        try:
            col, row = int(cdata.orig_col), int(cdata.orig_row)
            bx, by = ucore.offset_to_blender_xy(col, row)
            x4_x, x4_z = ucore.offset_to_x4_xz(col, row)
            cluster_obj.location = (bx, by, float(cluster_obj.location.z))
            cluster_obj["x4_hex_col"] = col
            cluster_obj["x4_hex_row"] = row
            cluster_obj["x4_hex_half_row"] = ucore.offset_to_half_row(col, row)
            cluster_obj["x4_pos_x"] = int(x4_x)
            cluster_obj["x4_pos_z"] = int(x4_z)

            cdata.ingame_name = cdata.orig_ingame_name
            cdata.t_name_page = cdata.orig_name_page
            cdata.t_name_id = cdata.orig_name_id
            cdata.description = cdata.orig_description
            cdata.t_desc_page = cdata.orig_desc_page
            cdata.t_desc_id = cdata.orig_desc_id
            cdata.environment_ref = cdata.orig_environment_ref
            cdata.is_modified = False

            cluster_obj["x4_ingame_name"] = cdata.orig_ingame_name or cluster_obj.get("x4_cluster_id", cluster_obj.name)
            cluster_obj["x4_description"] = cdata.orig_description
            cluster_obj["x4_environment_ref"] = cdata.orig_environment_ref

            for sec_obj in list(_get_ordered_cluster_sectors(cluster_obj)):
                sd = getattr(sec_obj, "x4_sector_data", None)
                if sd is None or not sd.is_initialized:
                    continue
                if sd.is_new:
                    for z_ch in list(sec_obj.children):
                        bpy.data.objects.remove(z_ch, do_unlink=True)
                    bpy.data.objects.remove(sec_obj, do_unlink=True)
                else:
                    sd.pos_x = sd.orig_pos_x
                    sd.pos_y = sd.orig_pos_y
                    sd.pos_z = sd.orig_pos_z
                    sd.ingame_name = sd.orig_ingame_name
                    sd.t_name_page = sd.orig_name_page
                    sd.t_name_id = sd.orig_name_id
                    sd.description = sd.orig_description
                    sd.t_desc_page = sd.orig_desc_page
                    sd.t_desc_id = sd.orig_desc_id
                    sd.is_modified = False
                    sec_obj["x4_pos_x"] = float(round(sd.orig_pos_x))
                    sec_obj["x4_pos_y"] = float(round(sd.orig_pos_y))
                    sec_obj["x4_pos_z"] = float(round(sd.orig_pos_z))
                    sec_obj["x4_ingame_name"] = sd.orig_ingame_name or sec_obj.get("x4_sector_id", sec_obj.name)
                    sec_obj["x4_description"] = sd.orig_description

            for sec_obj in _get_ordered_cluster_sectors(cluster_obj):
                for z_obj in sec_obj.children:
                    if z_obj.get("x4_type") != "zone":
                        continue
                    oz_loc = z_obj.get("x4_orig_loc")
                    if oz_loc is not None and len(oz_loc) == 3:
                        z_obj.location = (float(oz_loc[0]), float(oz_loc[1]), float(oz_loc[2]))
                    oz_rot = z_obj.get("x4_orig_rot")
                    if oz_rot is not None and len(oz_rot) == 3:
                        _set_obj_local_quat(z_obj, Euler((float(oz_rot[0]), float(oz_rot[1]), float(oz_rot[2])), 'XYZ').to_quaternion())
                    for g_obj in z_obj.children:
                        if g_obj.get("x4_type") != "gate":
                            continue
                        og_loc = g_obj.get("x4_orig_loc")
                        if og_loc is not None and len(og_loc) == 3:
                            g_obj.location = (float(og_loc[0]), float(og_loc[1]), float(og_loc[2]))
                        og_rot = g_obj.get("x4_orig_rot")
                        if og_rot is not None and len(og_rot) == 3:
                            _set_obj_local_quat(g_obj, Euler((float(og_rot[0]), float(og_rot[1]), float(og_rot[2])), 'XYZ').to_quaternion())

            cluster_obj["x4_orig_sector_count"] = len(_get_ordered_cluster_sectors(cluster_obj))
        finally:
            _SUPPRESS_CLUSTER_DATA_UPDATE = False

        refresh_cluster_sector_layout(context, cluster_obj)
        x4_gateconnection_import.refresh_link_curves_for_cluster(context, cluster_obj)
        mark_hex_grid_dirty()
        self.report({'INFO'}, f"Reverted '{cluster_obj.name}' to original XML state.")
        return {'FINISHED'}


class X4_OT_GalaxyCreateOrOpenCluster(bpy.types.Operator):
    bl_idname = "x4.galaxy_create_or_open_cluster"
    bl_label = "Create / Open Cluster (.blend)"
    bl_description = (
        "Creates a new <Cluster_ID>.blend with scene type 'celestialbody' (if not yet present) "
        "and opens it in a new Blender window with all X4 Cluster tools visible"
    )
    bl_options = {'REGISTER'}

    launch_new_window: BoolProperty(default=True, options={'SKIP_SAVE'})

    def execute(self, context):
        g_props = context.scene.x4_galaxy_props
        sel_cluster = goverlay.get_selected_cluster(context)
        if sel_cluster is None:
            self.report({'ERROR'}, "Please select a Cluster on the Galaxy Map first.")
            return {'CANCELLED'}

        cdata = sel_cluster.x4_cluster_data
        raw_cid = cdata.cluster_id if cdata.is_initialized else sel_cluster.get("x4_cluster_id", sel_cluster.name)
        clean_cid = _clean_cluster_id(raw_cid)
        if not clean_cid:
            self.report({'ERROR'}, "Selected Cluster has no valid Cluster ID.")
            return {'CANCELLED'}

        env_ref_str = (cdata.environment_ref if cdata.is_initialized else sel_cluster.get("x4_environment_ref", "")) or ""
        existing_fp, target_fp = resolve_cluster_blend_paths(context, g_props, clean_cid, environment_ref=env_ref_str)
        root_p = x4_mod_paths.normalize_mod_dir(g_props.root_path) or ucore.resolve_root_path(context=context)
        blender_bin = bpy.app.binary_path

        if not blender_bin or not os.path.isfile(blender_bin):
            self.report({'ERROR'}, "Could not locate Blender executable (bpy.app.binary_path).")
            return {'CANCELLED'}

        open_ui_expr = "\n".join([
            "import bpy",
            "sc = bpy.context.scene",
            "sc['x4_class_attr'] = 'celestialbody'",
            "if hasattr(sc, 'classAttr'): sc.classAttr = 'celestialbody'",
            f"rp = {repr(root_p)}",
            "if rp and hasattr(sc, 'x4_current_root_path'): sc.x4_current_root_path = rp",
            "if rp and hasattr(sc, 'x4cs_props'): sc.x4cs_props.root_path = rp",
            "for scr in bpy.data.screens:",
            "    for a in scr.areas:",
            "        if a.type == 'VIEW_3D':",
            "            for sp in a.spaces:",
            "                if sp.type == 'VIEW_3D':",
            "                    sp.show_region_ui = True",
            "def _focus_x4_tab():",
            "    for wm in bpy.data.window_managers:",
            "        for win in wm.windows:",
            "            for a in win.screen.areas:",
            "                if a.type == 'VIEW_3D':",
            "                    for reg in a.regions:",
            "                        if reg.type == 'UI':",
            f"                            try: reg.active_panel_category = {repr(x4_mod_paths.CLUSTER_UI_CATEGORY)}",
            "                            except Exception: pass",
            "    return None",
            "bpy.app.timers.register(_focus_x4_tab, first_interval=0.15)",
        ])

        if existing_fp and os.path.isfile(existing_fp):
            if self.launch_new_window and not bpy.app.background:
                try:
                    subprocess.Popen([blender_bin, existing_fp, "--python-expr", open_ui_expr])
                except Exception as exc:
                    self.report({'ERROR'}, f"Failed to open new Blender window: {exc}")
                    return {'CANCELLED'}
            self.report({'INFO'}, f"Opened existing Cluster file: {existing_fp}")
            return {'FINISHED'}

        try:
            os.makedirs(os.path.dirname(target_fp), exist_ok=True)
        except OSError as exc:
            self.report({'ERROR'}, f"Cannot create directory '{os.path.dirname(target_fp)}': {exc}")
            return {'CANCELLED'}

        create_expr = "\n".join([
            "import bpy",
            "sc = bpy.context.scene",
            "for o in list(sc.objects): bpy.data.objects.remove(o, do_unlink=True)",
            "for m in list(bpy.data.meshes):",
            "    if m.users == 0: bpy.data.meshes.remove(m)",
            "for l in list(bpy.data.lights):",
            "    if l.users == 0: bpy.data.lights.remove(l)",
            "for c in list(bpy.data.cameras):",
            "    if c.users == 0: bpy.data.cameras.remove(c)",
            "sc.render.fps = 30",
            "sc.render.fps_base = 1.0",
            "sc['x4_class_attr'] = 'celestialbody'",
            "if hasattr(sc, 'classAttr'): sc.classAttr = 'celestialbody'",
            f"rp = {repr(root_p)}",
            "if rp and hasattr(sc, 'x4_current_root_path'): sc.x4_current_root_path = rp",
            "if rp and hasattr(sc, 'x4cs_props'): sc.x4cs_props.root_path = rp",
            "for scr in bpy.data.screens:",
            "    for a in scr.areas:",
            "        if a.type == 'VIEW_3D':",
            "            for sp in a.spaces:",
            "                if sp.type == 'VIEW_3D':",
            "                    sp.clip_start = 100000.0",
            "                    sp.clip_end = 10000000000.0",
            "                    sp.show_region_ui = True",
            f"bpy.ops.wm.save_as_mainfile(filepath={repr(target_fp)})",
        ])

        no_win_flag = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        try:
            proc = subprocess.run(
                [blender_bin, "--background", "--python-expr", create_expr],
                capture_output=True,
                text=True,
                timeout=30,
                creationflags=no_win_flag,
            )
        except Exception as exc:
            self.report({'ERROR'}, f"Failed to create '{os.path.basename(target_fp)}': {exc}")
            return {'CANCELLED'}

        if not os.path.isfile(target_fp):
            err_tail = (proc.stderr or proc.stdout or "").strip()[-240:]
            self.report({'ERROR'}, f"Failed to save '{target_fp}'. {err_tail}")
            return {'CANCELLED'}

        if self.launch_new_window and not bpy.app.background:
            try:
                subprocess.Popen([blender_bin, target_fp, "--python-expr", open_ui_expr])
            except Exception as exc:
                self.report({'WARNING'}, f"Created '{target_fp}', but could not open new window: {exc}")
                goverlay.tag_redraw_all_view3d()
                return {'FINISHED'}

        goverlay.tag_redraw_all_view3d()
        self.report({'INFO'}, f"Created and opened '{os.path.basename(target_fp)}' (celestialbody).")
        return {'FINISHED'}


class X4_OT_GalaxyAddSector(bpy.types.Operator):
    bl_idname = "x4.galaxy_add_sector"
    bl_label = "Add Sector"
    bl_description = "Creates a new Sector (maximum 3 per Cluster) inside the selected Cluster"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if not _poll_galaxy_panels(context):
            return False
        cluster_obj = goverlay.get_selected_cluster(context)
        g_props = getattr(context.scene, "x4_galaxy_props", None)
        if not is_cluster_sector_data_ready(context, g_props, cluster_obj):
            return False
        return len(_get_ordered_cluster_sectors(cluster_obj)) < 3

    def execute(self, context):
        g_props = context.scene.x4_galaxy_props
        cluster_obj = goverlay.get_selected_cluster(context)
        if not is_cluster_sector_data_ready(context, g_props, cluster_obj) or cluster_obj is None:
            self.report({'ERROR'}, "Please create the Cluster .blend file in Cluster Data first.")
            return {'CANCELLED'}

        sec_list = _get_ordered_cluster_sectors(cluster_obj)
        if len(sec_list) >= 3:
            self.report({'WARNING'}, "Maximum of 3 Sectors per Cluster reached.")
            return {'CANCELLED'}

        cdata = cluster_obj.x4_cluster_data
        raw_cid = (cdata.cluster_id if cdata.is_initialized else "") or cluster_obj.get("x4_cluster_id", cluster_obj.name)
        clean_cid = _clean_cluster_id(raw_cid) or cluster_obj.name

        used_nums = set()
        used_ids_low = {o.name.lower() for o in bpy.data.objects}
        for s_o in sec_list:
            sid_cur = s_o.get("x4_sector_id") or s_o.name
            used_ids_low.add(sid_cur.lower())
            m_n = re.search(r"(\d+)$", sid_cur)
            if m_n:
                used_nums.add(int(m_n.group(1)))

        next_num = 1
        while next_num in used_nums or f"{clean_cid}_Sector{next_num:03d}".lower() in used_ids_low:
            next_num += 1
        s_id = f"{clean_cid}_Sector{next_num:03d}"

        existing_xz = [
            (
                float(s_o.x4_sector_data.pos_x if s_o.x4_sector_data.is_initialized else s_o.get("x4_pos_x", 0.0)),
                float(s_o.x4_sector_data.pos_z if s_o.x4_sector_data.is_initialized else s_o.get("x4_pos_z", 0.0)),
            )
            for s_o in sec_list
        ]
        preset_coords = (
            [(0.0, 0.0, 0.0)]
            if not sec_list
            else [
                (50000000.0, 0.0, 50000000.0),
                (50000000.0, 0.0, -50000000.0),
                (-50000000.0, 0.0, -50000000.0),
                (-50000000.0, 0.0, 50000000.0),
                (0.0, 0.0, 0.0),
            ]
        )
        def_x, def_y, def_z = preset_coords[0]
        for cx, cy, cz in preset_coords:
            if all(abs(cx - ex) > 1000.0 or abs(cz - ez) > 1000.0 for ex, ez in existing_xz):
                def_x, def_y, def_z = cx, cy, cz
                break

        pref_pg = int(cdata.t_name_page) if (cdata.is_initialized and int(cdata.t_name_page) >= 100000) else 0
        s_pg, s_nid, s_did = _compute_next_free_mod_tids(context, g_props, preferred_page=pref_pg)

        base_nm = ((cdata.ingame_name if cdata.is_initialized else "") or cluster_obj.get("x4_ingame_name") or clean_cid).strip()
        roman_map = {1: "I", 2: "II", 3: "III"}
        default_sec_nm = f"{base_nm} {roman_map.get(next_num, str(next_num))}" if len(sec_list) >= 1 else base_nm

        u_data = ucore._UNIVERSE_CACHE.get("data")
        factions_db = u_data.get("factions") if u_data else None
        sector_mesh = ucore.get_or_create_sector_hex_mesh()
        target_col = cluster_obj.users_collection[0] if cluster_obj.users_collection else context.scene.collection
        src_ext = cluster_obj.get("x4_source_ext", "basegame")
        s_owner = cluster_obj.get("x4_owner_faction", "ownerless")
        s_owner_nm = cluster_obj.get("x4_owner_name") or ucore.get_faction_display_name(s_owner, factions_db=factions_db)
        next_order = max([int(s_o.get("x4_sector_order", i)) for i, s_o in enumerate(sec_list)] + [-1]) + 1

        sec_obj = bpy.data.objects.new(s_id, sector_mesh)
        sec_obj.parent = cluster_obj
        sec_obj.show_name = bool(g_props.show_blender_obj_names)
        sec_obj["x4_type"] = "sector"
        sec_obj["x4_sector_order"] = int(next_order)
        sec_obj["x4_sector_id"] = s_id
        sec_obj["x4_connection"] = f"{s_id}_connection"
        sec_obj["x4_macro"] = f"{s_id}_macro"
        sec_obj["x4_cluster_conn"] = cluster_obj.get("x4_connection") or f"{clean_cid}_connection"
        sec_obj["x4_source_ext"] = src_ext
        sec_obj["x4_owner_faction"] = s_owner
        sec_obj["x4_owner_name"] = s_owner_nm
        sec_obj["x4_ingame_name"] = default_sec_nm
        sec_obj["x4_description"] = ""
        sec_obj["x4_pos_x"] = float(def_x)
        sec_obj["x4_pos_y"] = float(def_y)
        sec_obj["x4_pos_z"] = float(def_z)
        sec_obj["x4_has_offset"] = bool(def_x != 0 or def_y != 0 or def_z != 0)

        ucore.apply_map_object_color(
            sec_obj,
            is_sector=True,
            color_mode=g_props.color_mode,
            factions_db=factions_db,
        )
        target_col.objects.link(sec_obj)

        populate_sector_object_data(
            sec_obj,
            {
                "sector_id": s_id,
                "macro_ref": f"{s_id}_macro",
                "x": def_x,
                "y": def_y,
                "z": def_z,
                "has_offset": bool(def_x != 0 or def_y != 0 or def_z != 0),
                "ingame_name": default_sec_nm,
                "description": "",
                "t_name_page": s_pg,
                "t_name_id": s_nid,
                "t_desc_page": s_pg,
                "t_desc_id": s_did,
            },
            is_new=True,
        )

        sec_obj["x4_map_center_x"] = 0.0
        sec_obj["x4_map_center_y"] = 0.0
        sec_obj["x4_map_uniform_scale"] = 790.0 / 200000.0
        z_id = f"Zone001_{s_id}"
        z_empty = bpy.data.objects.new(z_id, None)
        z_empty.empty_display_type = 'CIRCLE'
        z_empty.empty_display_size = 36.0
        z_empty.location = (0.0, 0.0, 0.0)
        z_empty.rotation_euler = (0.0, 0.0, 0.0)
        z_empty.parent = sec_obj
        z_empty["x4_type"] = "zone"
        z_empty["x4_connection"] = f"{z_id}_connection"
        z_empty["x4_macro"] = f"{z_id}_macro"
        z_empty["x4_hier_path"] = f"{sec_obj['x4_cluster_conn']}/{sec_obj['x4_connection']}/{z_id}_connection".lower()
        z_empty["x4_was_clamped"] = False
        z_empty["x4_orig_loc"] = (0.0, 0.0, 0.0)
        z_empty["x4_orig_rot"] = (0.0, 0.0, 0.0)
        z_empty["x4_orig_x4_pos"] = (0.0, 0.0, 0.0)
        target_col.objects.link(z_empty)

        refresh_cluster_sector_layout(context, cluster_obj)
        if cdata.is_initialized:
            _recompute_cluster_modified_flag(cluster_obj, cdata)

        self.report({'INFO'}, f"Added Sector '{s_id}' ({len(sec_list) + 1}/3).")
        return {'FINISHED'}


class X4_OT_GalaxyRemoveSector(bpy.types.Operator):
    bl_idname = "x4.galaxy_remove_sector"
    bl_label = "Remove Sector"
    bl_description = "Removes this newly added / mod Sector from the Cluster (at least 1 Sector must remain)"
    bl_options = {'REGISTER', 'UNDO'}

    sector_obj_name: StringProperty(default="", options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        if not _poll_galaxy_panels(context):
            return False
        cluster_obj = goverlay.get_selected_cluster(context)
        g_props = getattr(context.scene, "x4_galaxy_props", None)
        return is_cluster_sector_data_ready(context, g_props, cluster_obj) and len(_get_ordered_cluster_sectors(cluster_obj)) > 1

    def execute(self, context):
        g_props = context.scene.x4_galaxy_props
        cluster_obj = goverlay.get_selected_cluster(context)
        if not is_cluster_sector_data_ready(context, g_props, cluster_obj) or cluster_obj is None:
            return {'CANCELLED'}

        sec_obj = bpy.data.objects.get(self.sector_obj_name)
        if sec_obj is None or goverlay.find_parent_cluster_obj(sec_obj) != cluster_obj:
            return {'CANCELLED'}

        sec_list = _get_ordered_cluster_sectors(cluster_obj)
        if len(sec_list) <= 1:
            self.report({'WARNING'}, "A Cluster must contain at least 1 Sector.")
            return {'CANCELLED'}

        removed_name = sec_obj.get("x4_sector_id", sec_obj.name)
        for z_ch in list(sec_obj.children):
            bpy.data.objects.remove(z_ch, do_unlink=True)
        bpy.data.objects.remove(sec_obj, do_unlink=True)

        refresh_cluster_sector_layout(context, cluster_obj)
        cdata = cluster_obj.x4_cluster_data
        if cdata.is_initialized:
            _recompute_cluster_modified_flag(cluster_obj, cdata)

        if context.active_object is None and cluster_obj.name in context.scene.objects:
            cluster_obj.select_set(True)
            context.view_layer.objects.active = cluster_obj

        self.report({'INFO'}, f"Removed Sector '{removed_name}'.")
        return {'FINISHED'}


class X4_OT_GalaxyAssignSectorModTId(bpy.types.Operator):
    bl_idname = "x4.galaxy_assign_sector_mod_tid"
    bl_label = "Assign Target Mod Page & Free IDs"
    bl_description = "Fills in the Target Mod's Page ID and the next free Name & Description IDs for this Sector"
    bl_options = {'REGISTER', 'UNDO'}

    sector_obj_name: StringProperty(default="", options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        if not _poll_galaxy_panels(context):
            return False
        cluster_obj = goverlay.get_selected_cluster(context)
        g_props = getattr(context.scene, "x4_galaxy_props", None)
        return is_cluster_sector_data_ready(context, g_props, cluster_obj)

    def execute(self, context):
        sec_obj = bpy.data.objects.get(self.sector_obj_name)
        if sec_obj is None or sec_obj.get("x4_type") != "sector":
            return {'CANCELLED'}
        sdata = sec_obj.x4_sector_data
        g_props = context.scene.x4_galaxy_props
        pg, nid, did = _compute_next_free_mod_tids(context, g_props, preferred_page=0, exclude_obj=sec_obj)
        sdata.t_name_page = pg
        sdata.t_name_id = nid
        sdata.t_desc_page = pg
        sdata.t_desc_id = did
        self.report({'INFO'}, f"Sector '{sec_obj.name}': assigned Page {pg}, Name ID {nid}, Description ID {did}.")
        return {'FINISHED'}


class X4_OT_GalaxyCreateOrOpenSector(bpy.types.Operator):
    bl_idname = "x4.galaxy_create_or_open_sector"
    bl_label = "Create / Open Sector (.blend)"
    bl_description = (
        "Creates a new <Sector_ID>.blend configured as a Sector scene (if not yet present) "
        "and opens it in a new Blender window with all X4 Sector Tools visible"
    )
    bl_options = {'REGISTER'}

    sector_obj_name: StringProperty(default="", options={'SKIP_SAVE'})
    launch_new_window: BoolProperty(default=True, options={'SKIP_SAVE'})

    def execute(self, context):
        g_props = context.scene.x4_galaxy_props
        sec_obj = bpy.data.objects.get(self.sector_obj_name) if self.sector_obj_name else None
        if sec_obj is None and context.active_object is not None and context.active_object.get("x4_type") == "sector":
            sec_obj = context.active_object
        if sec_obj is None or sec_obj.get("x4_type") != "sector":
            self.report({'ERROR'}, "Please select a valid Sector in Sector Data first.")
            return {'CANCELLED'}

        cluster_obj = goverlay.find_parent_cluster_obj(sec_obj) or goverlay.get_selected_cluster(context)
        if cluster_obj is None:
            self.report({'ERROR'}, "Could not resolve parent Cluster for this Sector.")
            return {'CANCELLED'}

        cdata = cluster_obj.x4_cluster_data
        sdata = sec_obj.x4_sector_data

        raw_cid = (cdata.cluster_id if cdata.is_initialized else "") or cluster_obj.get("x4_cluster_id", cluster_obj.name)
        clean_cid = _clean_cluster_id(raw_cid) or _clean_cluster_id(cluster_obj.name)
        raw_sid = (sdata.sector_id if sdata.is_initialized else "") or sec_obj.get("x4_sector_id", sec_obj.name)
        clean_sid = _clean_sector_id(raw_sid) or _clean_sector_id(sec_obj.name)
        if not clean_sid:
            self.report({'ERROR'}, "Selected Sector has no valid Sector ID.")
            return {'CANCELLED'}

        if clean_cid and clean_sid.lower().startswith(clean_cid.lower() + "_"):
            sector_short = clean_sid[len(clean_cid) + 1:]
        else:
            sector_short = clean_sid

        cluster_macro = (
            (cdata.cluster_macro_exact if cdata.is_initialized else "")
            or cluster_obj.get("x4_macro")
            or f"{clean_cid}_macro"
        ).strip()
        sector_macro = (
            (sdata.sector_macro_exact if sdata.is_initialized else "")
            or sec_obj.get("x4_macro")
            or f"{clean_sid}_macro"
        ).strip()

        existing_fp, target_fp = resolve_sector_blend_paths(context, g_props, clean_sid)
        root_p = x4_mod_paths.normalize_mod_dir(g_props.root_path) or ucore.resolve_root_path(context=context)
        mod_dir = _resolve_selected_mod_dir(g_props) or ""
        f_pref = (getattr(g_props, "file_prefix", "") or "").strip()

        src_ext = (cdata.source_ext if cdata.is_initialized else "") or cluster_obj.get("x4_source_ext", "basegame")
        src_dir_raw = (cdata.source_dir if cdata.is_initialized else "") or cluster_obj.get("x4_source_dir", "")
        src_mod_dir = ""
        if src_dir_raw and src_ext.lower() != "basegame" and not src_ext.lower().startswith("ego_dlc_"):
            norm_sd = x4_mod_paths.normalize_mod_dir(src_dir_raw)
            if norm_sd and os.path.isdir(norm_sd):
                src_mod_dir = norm_sd

        blender_bin = bpy.app.binary_path
        if not blender_bin or not os.path.isfile(blender_bin):
            self.report({'ERROR'}, "Could not locate Blender executable (bpy.app.binary_path).")
            return {'CANCELLED'}

        addon_pkg = __package__.split(".")[0]
        sector_tab_name = x4_mod_paths.SECTOR_UI_CATEGORY

        open_sector_ui_expr = "\n".join([
            "import bpy, os",
            "sc = bpy.context.scene",
            "sc['x4_scene_type'] = 'sector'",
            f"sc['x4_cluster_id'] = {repr(clean_cid)}",
            f"sc['x4_sector_id'] = {repr(clean_sid)}",
            "if hasattr(sc, 'x4_current_macro_class'): sc.x4_current_macro_class = 'sector'",
            f"rp = {repr(root_p)}",
            f"md = {repr(mod_dir)}",
            f"smd = {repr(src_mod_dir)}",
            f"fp_pref = {repr(f_pref)}",
            "if rp and hasattr(sc, 'x4_current_root_path'): sc.x4_current_root_path = rp",
            "if hasattr(sc, 'x4sc_props'):",
            "    p = sc.x4sc_props",
            "    if rp and not p.x4_game_root.strip(): p.x4_game_root = rp",
            "    if smd and not p.x4_mod_root.strip(): p.x4_mod_root = smd",
            "    if md and not p.x4_target_mod_root.strip(): p.x4_target_mod_root = md",
            "    if fp_pref and not p.file_prefix.strip(): p.file_prefix = fp_pref",
            "for scr in bpy.data.screens:",
            "    for a in scr.areas:",
            "        if a.type == 'VIEW_3D':",
            "            for sp in a.spaces:",
            "                if sp.type == 'VIEW_3D':",
            "                    sp.show_region_ui = True",
            "def _focus_x4_sector_tab():",
            "    for wm in bpy.data.window_managers:",
            "        for win in wm.windows:",
            "            for a in win.screen.areas:",
            "                if a.type == 'VIEW_3D':",
            "                    for reg in a.regions:",
            "                        if reg.type == 'UI':",
            f"                            try: reg.active_panel_category = {repr(sector_tab_name)}",
            "                            except Exception: pass",
            "    return None",
            "bpy.app.timers.register(_focus_x4_sector_tab, first_interval=0.15)",
        ])

        if existing_fp and os.path.isfile(existing_fp):
            if self.launch_new_window and not bpy.app.background:
                try:
                    subprocess.Popen([blender_bin, existing_fp, "--python-expr", open_sector_ui_expr])
                except Exception as exc:
                    self.report({'ERROR'}, f"Failed to open new Blender window: {exc}")
                    return {'CANCELLED'}
            self.report({'INFO'}, f"Opened existing Sector file: {existing_fp}")
            return {'FINISHED'}

        try:
            os.makedirs(os.path.dirname(target_fp), exist_ok=True)
        except OSError as exc:
            self.report({'ERROR'}, f"Cannot create directory '{os.path.dirname(target_fp)}': {exc}")
            return {'CANCELLED'}

        create_sector_expr = "\n".join([
            "import bpy, os, addon_utils",
            f"addon_utils.enable({repr(addon_pkg)}, default_set=False, persistent=False)",
            "sc = bpy.context.scene",
            "for o in list(sc.objects): bpy.data.objects.remove(o, do_unlink=True)",
            "for m in list(bpy.data.meshes):",
            "    if m.users == 0: bpy.data.meshes.remove(m)",
            "for l in list(bpy.data.lights):",
            "    if l.users == 0: bpy.data.lights.remove(l)",
            "for c in list(bpy.data.cameras):",
            "    if c.users == 0: bpy.data.cameras.remove(c)",
            "sc.render.fps = 30",
            "sc.render.fps_base = 1.0",
            "sc['x4_scene_type'] = 'sector'",
            f"sc['x4_cluster_id'] = {repr(clean_cid)}",
            f"sc['x4_sector_id'] = {repr(clean_sid)}",
            "if hasattr(sc, 'x4_current_macro_class'): sc.x4_current_macro_class = 'sector'",
            f"rp = {repr(root_p)}",
            f"md = {repr(mod_dir)}",
            f"smd = {repr(src_mod_dir)}",
            f"fp_pref = {repr(f_pref)}",
            "if rp and hasattr(sc, 'x4_current_root_path'): sc.x4_current_root_path = rp",
            "p = sc.x4sc_props",
            "if rp: p.x4_game_root = rp",
            "if smd: p.x4_mod_root = smd",
            "if md: p.x4_target_mod_root = md",
            "if fp_pref: p.file_prefix = fp_pref",
            f"p.cluster_name = {repr(clean_cid)}",
            f"p.sector_name = {repr(sector_short)}",
            f"from {addon_pkg}.sector_tools import universe_index, operators",
            "universe_index.clear_cache()",
            "idx = universe_index.get_universe_index(sc)",
            f"want_cm = {repr(cluster_macro)}.lower()",
            f"want_sm = {repr(sector_macro)}.lower()",
            "matched_cm = next((cm for cm in idx['clusters'] if cm.lower() == want_cm), '')",
            "matched_sm = ''",
            "if matched_cm:",
            "    for _sc_nm, sm_nm in idx['clusters'][matched_cm].get('sectors', []):",
            "        if sm_nm.lower() == want_sm:",
            "            matched_sm = sm_nm",
            "            break",
            "if matched_cm and matched_sm:",
            "    try:",
            "        p.import_cluster = matched_cm",
            "        p.import_sector = matched_sm",
            "        bpy.ops.x4sc.import_sector()",
            "    except Exception as _ie:",
            "        print('Sector XML auto-import fallback:', _ie)",
            "sec_border = operators.find_target_sector_object(bpy.context)",
            "if sec_border is None or not operators.get_sector_zones(sec_border):",
            "    bpy.ops.x4sc.create_sector_layout()",
            "for scr in bpy.data.screens:",
            "    for a in scr.areas:",
            "        if a.type == 'VIEW_3D':",
            "            for sp in a.spaces:",
            "                if sp.type == 'VIEW_3D':",
            "                    sp.clip_start = 10.0",
            "                    sp.clip_end = 2000000.0",
            "                    sp.show_region_ui = True",
            "                    if hasattr(sp, 'overlay'): sp.overlay.show_relationship_lines = False",
            f"bpy.ops.wm.save_as_mainfile(filepath={repr(target_fp)})",
        ])

        no_win_flag = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        try:
            proc = subprocess.run(
                [blender_bin, "--background", "--python-expr", create_sector_expr],
                capture_output=True,
                text=True,
                timeout=45,
                creationflags=no_win_flag,
            )
        except Exception as exc:
            self.report({'ERROR'}, f"Failed to create '{os.path.basename(target_fp)}': {exc}")
            return {'CANCELLED'}

        if not os.path.isfile(target_fp):
            err_tail = (proc.stderr or proc.stdout or "").strip()[-240:]
            self.report({'ERROR'}, f"Failed to save '{target_fp}'. {err_tail}")
            return {'CANCELLED'}

        if self.launch_new_window and not bpy.app.background:
            try:
                subprocess.Popen([blender_bin, target_fp, "--python-expr", open_sector_ui_expr])
            except Exception as exc:
                self.report({'WARNING'}, f"Created '{target_fp}', but could not open new window: {exc}")
                goverlay.tag_redraw_all_view3d()
                return {'FINISHED'}

        goverlay.tag_redraw_all_view3d()
        self.report({'INFO'}, f"Created and opened '{os.path.basename(target_fp)}' (Sector).")
        return {'FINISHED'}


def _collect_pending_cluster_changes(scene):
    new_clusters = []
    mod_clusters = []
    if scene is None:
        return new_clusters, mod_clusters
    for obj in scene.objects:
        if obj.get("x4_type") != "cluster":
            continue
        cd = getattr(obj, "x4_cluster_data", None)
        if cd is not None and cd.is_initialized and cd.is_new:
            new_clusters.append(obj)
        elif (cd is not None and cd.is_initialized and cd.is_modified) or _cluster_has_modified_zones_or_gates(obj):
            mod_clusters.append(obj)
    return new_clusters, mod_clusters


def _build_scene_clusters_spec(scene):
    specs = []
    cluster_objs = [o for o in scene.objects if o.get("x4_type") == "cluster"]
    cluster_objs.sort(key=lambda o: (o.get("x4_cluster_id") or o.name).lower())

    u_data = ucore._UNIVERSE_CACHE.get("data")

    for obj in cluster_objs:
        cd = obj.x4_cluster_data
        if not cd.is_initialized:
            conn_low = (obj.get("x4_connection") or f"{obj.name}_connection").lower()
            cached_c = (u_data.get("clusters", {}).get(conn_low) if u_data else None) or {
                "cluster_id": obj.get("x4_cluster_id", obj.name),
                "macro_ref": obj.get("x4_macro", f"{obj.name}_macro"),
                "source_ext": obj.get("x4_source_ext", "basegame"),
                "source_dir": obj.get("x4_source_dir", ""),
                "has_offset": obj.get("x4_has_offset", True),
                "ingame_name": obj.get("x4_ingame_name", ""),
                "description": obj.get("x4_description", ""),
                "environment_ref": obj.get("x4_environment_ref", obj.name),
                "col": obj.get("x4_hex_col", 0),
                "row": obj.get("x4_hex_row", 0),
            }
            populate_cluster_object_data(obj, cached_c, is_new=False)

        clean_cid = _clean_cluster_id(cd.cluster_id or obj.get("x4_cluster_id", obj.name))
        if not clean_cid:
            continue

        obj_macro = (obj.get("x4_macro") or f"{clean_cid}_macro").strip()
        if cd.is_new:
            c_macro = f"{clean_cid}_macro"
            cd.cluster_macro_exact = c_macro
            cd.md_macro_exact = c_macro
            obj["x4_macro"] = c_macro
            obj["x4_connection"] = f"{clean_cid}_connection"
        elif not cd.cluster_macro_exact or cd.cluster_macro_exact.lower() != obj_macro.lower():
            c_macro = obj_macro
            cd.cluster_macro_exact = c_macro
        else:
            c_macro = cd.cluster_macro_exact

        cached_cm = (u_data.get("cluster_macros", {}).get(c_macro.lower()) if u_data else None) or {}
        cached_secs = cached_cm.get("sectors", {})

        sec_objs = _get_ordered_cluster_sectors(obj)
        sec_specs = []
        for s_obj in sec_objs:
            sd = s_obj.x4_sector_data
            if not sd.is_initialized:
                s_conn_low = (s_obj.get("x4_connection") or f"{s_obj.name}_connection").lower()
                cached_s = cached_secs.get(s_conn_low) or {
                    "sector_id": s_obj.get("x4_sector_id", s_obj.name),
                    "macro_ref": s_obj.get("x4_macro", f"{s_obj.name}_macro"),
                    "x": s_obj.get("x4_pos_x", 0.0),
                    "y": s_obj.get("x4_pos_y", 0.0),
                    "z": s_obj.get("x4_pos_z", 0.0),
                    "has_offset": s_obj.get("x4_has_offset", False),
                    "ingame_name": s_obj.get("x4_ingame_name", ""),
                    "description": s_obj.get("x4_description", ""),
                }
                populate_sector_object_data(s_obj, cached_s, is_new=False)

            clean_sid = _clean_sector_id(sd.sector_id or s_obj.get("x4_sector_id", s_obj.name))
            if not clean_sid:
                continue
            s_obj_macro = (s_obj.get("x4_macro") or f"{clean_sid}_macro").strip()
            if sd.is_new or not sd.sector_macro_exact or sd.sector_macro_exact.lower() != s_obj_macro.lower():
                s_macro_exact = f"{clean_sid}_macro" if sd.is_new else s_obj_macro
                sd.sector_macro_exact = s_macro_exact
                sd.md_macro_exact = s_macro_exact
            else:
                s_macro_exact = sd.sector_macro_exact
            sec_specs.append({
                "_obj": s_obj,
                "sector_id": clean_sid,
                "conn_name": (f"{clean_sid}_connection" if sd.is_new else (s_obj.get("x4_connection") or f"{clean_sid}_connection")),
                "macro_exact": s_macro_exact,
                "pos_x": int(round(sd.pos_x)),
                "pos_y": int(round(sd.pos_y)),
                "pos_z": int(round(sd.pos_z)),
                "ingame_name": sd.ingame_name,
                "t_name_page": int(sd.t_name_page),
                "t_name_id": int(sd.t_name_id),
                "description": sd.description,
                "t_desc_page": int(sd.t_desc_page),
                "t_desc_id": int(sd.t_desc_id),
                "zones": _extract_sector_zones_and_gates_spec(s_obj, u_data=u_data),
            })

        specs.append({
            "_obj": obj,
            "cluster_id": clean_cid,
            "conn_name": obj.get("x4_connection") or f"{clean_cid}_connection",
            "macro_exact": c_macro,
            "col": int(obj.get("x4_hex_col", cd.orig_col)),
            "row": int(obj.get("x4_hex_row", cd.orig_row)),
            "environment_ref": (cd.environment_ref or obj.get("x4_environment_ref") or clean_cid).strip(),
            "ingame_name": cd.ingame_name,
            "t_name_page": int(cd.t_name_page),
            "t_name_id": int(cd.t_name_id),
            "description": cd.description,
            "t_desc_page": int(cd.t_desc_page),
            "t_desc_id": int(cd.t_desc_id),
            "sectors": sec_specs,
        })
    return specs


class X4_OT_GalaxyExportChanges(bpy.types.Operator):
    bl_idname = "x4.galaxy_export_changes"
    bl_label = "Export Galaxy"
    bl_description = (
        "Re-checks all XML files on disk and reconciles the complete desired Galaxy state "
        "(new/owned Clusters, Sectors, and <diff> patches) into the Target Mod"
    )
    bl_options = {'REGISTER'}

    def execute(self, context):
        global _SUPPRESS_CLUSTER_DATA_UPDATE
        g_props = context.scene.x4_galaxy_props
        mod_dir = _resolve_selected_mod_dir(g_props)
        if not mod_dir:
            self.report({'ERROR'}, "Please choose a valid Target Mod folder first.")
            return {'CANCELLED'}

        root_p = x4_mod_paths.normalize_mod_dir(g_props.root_path) or ucore.resolve_root_path(context=context)
        if not root_p or not os.path.isdir(root_p):
            self.report({'ERROR'}, "Please set a valid unpacked X4 Root Path first.")
            return {'CANCELLED'}

        scene_specs = _build_scene_clusters_spec(context.scene)
        if not scene_specs:
            self.report({'WARNING'}, "No Clusters found in the current Blender scene.")
            return {'CANCELLED'}

        ok, msg, w_files, _stats = ucore.reconcile_galaxy_scene_to_mod(
            mod_dir=mod_dir,
            root_path=root_p,
            scene_clusters_spec=scene_specs,
            file_prefix=g_props.file_prefix,
            context=context,
        )
        if not ok:
            self.report({'ERROR'}, msg)
            return {'CANCELLED'}

        mod_ext_name = os.path.basename(mod_dir)
        u_data = ucore._UNIVERSE_CACHE.get("data")
        universe_name = u_data["universe_name"] if u_data else "XU_EP2_universe"
        master_col = bpy.data.collections.get(universe_name)

        def _move_tree_to_col(root_o, dest_c):
            if dest_c is not None and dest_c.name not in [c.name for c in root_o.users_collection]:
                for old_c in list(root_o.users_collection):
                    old_c.objects.unlink(root_o)
                dest_c.objects.link(root_o)
            for ch_o in root_o.children:
                _move_tree_to_col(ch_o, dest_c)

        recolor_needed = False
        _SUPPRESS_CLUSTER_DATA_UPDATE = True
        try:
            for c_sp in scene_specs:
                obj = c_sp["_obj"]
                cd = obj.x4_cluster_data
                was_new_cluster = bool(cd.is_new)

                if was_new_cluster:
                    _, target_clusters_col, _ = ucore.get_or_create_source_subcollections(
                        master_col,
                        mod_ext_name,
                        create_clusters=True,
                        create_connections=True,
                    )
                    _move_tree_to_col(obj, target_clusters_col)
                    cd.source_ext = mod_ext_name
                    cd.source_dir = mod_dir
                    obj["x4_source_ext"] = mod_ext_name
                    obj["x4_source_dir"] = mod_dir
                    for s_sp in c_sp["sectors"]:
                        if s_sp["_obj"] is not None:
                            s_sp["_obj"]["x4_source_ext"] = mod_ext_name
                    recolor_needed = True

                cd.is_new = False
                cd.is_modified = False
                cd.orig_col = int(c_sp["col"])
                cd.orig_row = int(c_sp["row"])
                cd.orig_ingame_name = cd.ingame_name
                cd.orig_name_page = int(cd.t_name_page)
                cd.orig_name_id = int(cd.t_name_id)
                cd.orig_description = cd.description
                cd.orig_desc_page = int(cd.t_desc_page)
                cd.orig_desc_id = int(cd.t_desc_id)
                if cd.environment_ref.strip():
                    cd.orig_environment_ref = cd.environment_ref.strip()

                for s_sp in c_sp["sectors"]:
                    s_obj = s_sp["_obj"]
                    if s_obj is None:
                        continue
                    sd = s_obj.x4_sector_data
                    sd.is_new = False
                    sd.is_modified = False
                    sd.orig_pos_x = sd.pos_x
                    sd.orig_pos_y = sd.pos_y
                    sd.orig_pos_z = sd.pos_z
                    sd.orig_ingame_name = sd.ingame_name
                    sd.orig_name_page = int(sd.t_name_page)
                    sd.orig_name_id = int(sd.t_name_id)
                    sd.orig_description = sd.description
                    sd.orig_desc_page = int(sd.t_desc_page)
                    sd.orig_desc_id = int(sd.t_desc_id)

                    for z_sp in s_sp.get("zones") or []:
                        z_obj = z_sp.get("_obj")
                        if z_obj is None:
                            continue
                        if z_sp.get("rot_baked_to_gates"):
                            _set_obj_local_quat(z_obj, Quaternion((1.0, 0.0, 0.0, 0.0)))
                            for g_sp in z_sp.get("gates") or []:
                                g_obj = g_sp.get("_obj")
                                if g_obj is not None:
                                    g_obj.location = g_sp["eff_loc_b"]
                                    _set_obj_local_quat(g_obj, Quaternion(g_sp["eff_quat_b"]))
                        z_obj["x4_orig_loc"] = (float(z_obj.location.x), float(z_obj.location.y), float(z_obj.location.z))
                        q_z_now = _get_obj_local_quat(z_obj).to_euler('XYZ')
                        z_obj["x4_orig_rot"] = (float(q_z_now.x), float(q_z_now.y), float(q_z_now.z))
                        z_obj["x4_orig_x4_pos"] = tuple(float(v) for v in z_sp["pos_x4"])
                        if z_sp.get("pos_modified"):
                            z_obj["x4_was_clamped"] = False

                        for g_sp in z_sp.get("gates") or []:
                            g_obj = g_sp.get("_obj")
                            if g_obj is None:
                                continue
                            g_obj["x4_orig_loc"] = (float(g_obj.location.x), float(g_obj.location.y), float(g_obj.location.z))
                            q_g_now = _get_obj_local_quat(g_obj).to_euler('XYZ')
                            g_obj["x4_orig_rot"] = (float(q_g_now.x), float(q_g_now.y), float(q_g_now.z))
                            g_obj["x4_orig_x4_pos"] = tuple(float(v) for v in g_sp["pos_x4"])
                            g_obj["x4_orig_x4_quat"] = tuple(float(v) for v in g_sp["quat_x4"])

                obj["x4_orig_sector_count"] = len(_get_ordered_cluster_sectors(obj))
                x4_gateconnection_import.refresh_link_curves_for_cluster(context, obj)
        finally:
            _SUPPRESS_CLUSTER_DATA_UPDATE = False

        if recolor_needed and g_props.color_mode == 'SOURCE':
            ucore.recolor_scene_map_objects(context.scene, color_mode=g_props.color_mode)

        goverlay.tag_redraw_all_view3d()
        self.report({'INFO'}, msg)
        return {'FINISHED'}


def _poll_galaxy_panels(context):
    return x4_mod_paths.is_galaxy_scene_context(context)


class X4_PT_GalaxyMapPanel(bpy.types.Panel):
    bl_label = "X4 Galaxy Map"
    bl_idname = "X4_PT_galaxy_map_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 1

    @classmethod
    def poll(cls, context):
        return _poll_galaxy_panels(context)

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        g_props = scene.x4_galaxy_props

        box_imp = layout.box()
        box_imp.label(text="Galaxy Map Loader:", icon='WORLD_DATA')
        box_imp.prop(g_props, "root_path", text="X4 Root")
        box_imp.prop(g_props, "color_mode", text="Colors")

        row_btn = box_imp.row(align=True)
        row_btn.scale_y = 1.35
        row_btn.operator("x4.galaxy_import_full", text="Import / Reload Galaxy", icon='IMPORT')
        op_tv = row_btn.operator("x4.galaxy_top_view", text="", icon='VIEW_ORTHO')
        op_tv.focus_selected = False

        box_grid = layout.box()
        hdr = box_grid.row(align=True)
        hdr.label(text="Hex Grid Overlay (GPU):", icon='GRID')
        hdr.prop(g_props, "show_hex_grid", text="Show Hex Grid", toggle=True)

        sub_g = box_grid.column(align=True)
        sub_g.enabled = g_props.show_hex_grid
        row_gc = sub_g.row(align=True)
        row_gc.prop(g_props, "grid_opacity", text="Opacity", slider=True)
        row_gc.prop(g_props, "grid_color", text="")
        sub_g.prop(g_props, "grid_margin", text="Margin Rings")

        box_grid.prop(g_props, "hide_blender_grid", text="Hide Native Blender Grid")
        box_grid.prop(g_props, "label_mode", text="Labels")
        box_grid.prop(g_props, "show_blender_obj_names", text="Show Native Object Names")

        sel_cluster = goverlay.get_selected_cluster(context)
        if g_props.has_free_hex_selection and sel_cluster is None:
            occupied = ucore.get_cached_or_scene_occupied_cells(context)
            if (int(g_props.free_hex_col), int(g_props.free_hex_row)) not in occupied:
                box_new = layout.box()
                box_new.label(text="Free Hex Selected:", icon='SNAP_GRID')
                row_new = box_new.row(align=True)
                row_new.scale_y = 1.45
                row_new.operator("x4.galaxy_create_new_cluster", text="Create new cluster", icon='ADD')

        box_exp = layout.box()
        box_exp.label(text="Target Mod & Export:", icon='EXPORT')
        box_exp.prop(g_props, "target_mod_enum", text="")
        if g_props.target_mod_enum == "__CUSTOM__":
            box_exp.prop(g_props, "custom_mod_dir", text="Folder")

        new_list, mod_list = _collect_pending_cluster_changes(scene)
        box_exp.prop(g_props, "file_prefix", text="XML Prefix")

        total_pending = len(new_list) + len(mod_list)
        if total_pending > 0:
            box_exp.label(
                text=f"Unsaved edits: {len(new_list)} new, {len(mod_list)} modified",
                icon='FILE_TICK',
            )

        row_exp = box_exp.row(align=True)
        row_exp.scale_y = 1.45
        row_exp.enabled = bool(_resolve_selected_mod_dir(g_props))
        row_exp.operator("x4.galaxy_export_changes", text="Export Galaxy", icon='EXPORT')


class X4_PT_GalaxyClusterDataPanel(bpy.types.Panel):
    bl_label = "Cluster Data"
    bl_idname = "X4_PT_galaxy_cluster_data_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 2

    @classmethod
    def poll(cls, context):
        return _poll_galaxy_panels(context)

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        g_props = scene.x4_galaxy_props

        cluster_obj = goverlay.get_selected_cluster(context)
        if cluster_obj is None:
            box_empty = layout.box()
            box_empty.label(text="No Cluster selected.", icon='INFO')
            box_empty.label(text="Click a Cluster on the map to")
            box_empty.label(text="view or edit its data.")
            return

        cdata = cluster_obj.x4_cluster_data
        if not cdata.is_initialized:
            def _deferred_init(o_name=cluster_obj.name):
                o = bpy.data.objects.get(o_name)
                if o is not None and not o.x4_cluster_data.is_initialized:
                    populate_cluster_object_data(
                        o,
                        {
                            "cluster_id": o.get("x4_cluster_id", o.name),
                            "macro_ref": o.get("x4_macro", f"{o.name}_macro"),
                            "source_ext": o.get("x4_source_ext", "basegame"),
                            "source_dir": o.get("x4_source_dir", ""),
                            "has_offset": o.get("x4_has_offset", True),
                            "ingame_name": o.get("x4_ingame_name", ""),
                            "description": o.get("x4_description", ""),
                            "environment_ref": o.get("x4_environment_ref", o.name),
                            "col": o.get("x4_hex_col", 0),
                            "row": o.get("x4_hex_row", 0),
                        },
                        is_new=False,
                    )
                    goverlay.tag_redraw_all_view3d()
                return None

            bpy.app.timers.register(_deferred_init, first_interval=0.01)

        box_pos = layout.box()
        box_pos.label(text="Hex Grid Position:", icon='SNAP_GRID')
        row_pick = box_pos.row(align=True)
        row_pick.scale_y = 1.35
        is_picking = goverlay.PICKER_STATE["active"]
        row_pick.operator(
            "x4.galaxy_pick_hex_slot",
            text="Selecting Position... (Click Map)" if is_picking else "Select Cluster Position",
            icon='EYEDROPPER',
            depress=is_picking,
        )
        op_foc = row_pick.operator("x4.galaxy_top_view", text="", icon='ZOOM_SELECTED')
        op_foc.focus_selected = True

        box_def = layout.box()
        hdr_row = box_def.row(align=True)
        if cdata.is_new:
            hdr_row.label(text="Clusterdata (New):", icon='ADD')
        elif cdata.is_modified or _cluster_has_modified_zones_or_gates(cluster_obj):
            hdr_row.label(text=f"Clusterdata [{cdata.source_ext} *]:", icon='GREASEPENCIL')
            hdr_row.operator("x4.galaxy_revert_cluster_edits", text="", icon='LOOP_BACK')
        else:
            hdr_row.label(text=f"Clusterdata [{cdata.source_ext}]:", icon='MESH_ICOSPHERE')

        row_cid = box_def.row(align=True)
        row_cid.enabled = bool(cdata.is_new)
        row_cid.prop(cdata, "cluster_id", text="Cluster ID")

        col_nm = box_def.column(align=True)
        hdr_nm = col_nm.row(align=True)
        hdr_nm.label(text="Cluster Name:")
        hdr_nm.operator("x4.galaxy_assign_next_mod_tid", text="", icon='FILE_REFRESH')
        col_nm.prop(cdata, "ingame_name", text="")
        row_n_pid = col_nm.row(align=True)
        row_n_pid.prop(cdata, "t_name_page", text="Page")
        row_n_pid.prop(cdata, "t_name_id", text="ID")

        col_ds = box_def.column(align=True)
        col_ds.label(text="Description:")
        col_ds.prop(cdata, "description", text="")
        row_d_pid = col_ds.row(align=True)
        row_d_pid.prop(cdata, "t_desc_page", text="Page")
        row_d_pid.prop(cdata, "t_desc_id", text="ID")

        box_def.prop(cdata, "environment_ref", text="Environment")

        eff_cid = _clean_cluster_id(cdata.cluster_id or cluster_obj.get("x4_cluster_id", cluster_obj.name))
        existing_blend, target_blend = resolve_cluster_blend_paths(
            context,
            g_props,
            eff_cid,
            environment_ref=cdata.environment_ref,
        )
        col_blend = box_def.column(align=True)
        row_blend = col_blend.row(align=True)
        row_blend.scale_y = 1.35
        row_blend.enabled = bool(eff_cid)
        if existing_blend:
            row_blend.operator("x4.galaxy_create_or_open_cluster", text="Open Cluster", icon='FILE_BLEND')
            col_blend.label(text=f"Found: {os.path.basename(existing_blend)}", icon='CHECKMARK')
        else:
            row_blend.operator("x4.galaxy_create_or_open_cluster", text="Create Cluster", icon='FILE_NEW')
            if target_blend:
                col_blend.label(text=f"New: {os.path.basename(target_blend)}", icon='INFO')


class X4_PT_GalaxySectorDataPanel(bpy.types.Panel):
    bl_label = "Sector Data"
    bl_idname = "X4_PT_galaxy_sector_data_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 3

    @classmethod
    def poll(cls, context):
        return _poll_galaxy_panels(context)

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        g_props = scene.x4_galaxy_props

        cluster_obj = goverlay.get_selected_cluster(context)
        if cluster_obj is None or cluster_obj.name not in scene.objects:
            return

        if not is_cluster_sector_data_ready(context, g_props, cluster_obj):
            box_req = layout.box()
            box_req.label(text="Cluster .blend file required.", icon='ERROR')
            box_req.label(text="Use 'Create Cluster' in Cluster Data first.")
            return

        cdata = cluster_obj.x4_cluster_data
        sec_list = _get_ordered_cluster_sectors(cluster_obj)
        mod_dir = _resolve_selected_mod_dir(g_props)
        cluster_is_mod_owned = bool(cdata.is_new) or (
            bool(mod_dir) and ucore.is_same_mod_target(mod_dir, cdata.source_ext, source_dir=cdata.source_dir)
        )

        box_act = layout.box()
        hdr_act = box_act.row(align=True)
        hdr_act.label(text=f"Cluster Sectors ({len(sec_list)} / {max(3, len(sec_list))}):", icon='SEQ_SPLITVIEW')
        row_add = box_act.row(align=True)
        row_add.scale_y = 1.3
        row_add.enabled = len(sec_list) < 3
        row_add.operator(
            "x4.galaxy_add_sector",
            text="Add Sector" if len(sec_list) < 3 else "Maximum 3 Sectors Reached",
            icon='ADD',
        )

        for idx, sec_obj in enumerate(sec_list, start=1):
            sdata = sec_obj.x4_sector_data
            if not sdata.is_initialized:
                def _deferred_sec_init(s_name=sec_obj.name, c_name=cluster_obj.name):
                    so = bpy.data.objects.get(s_name)
                    co = bpy.data.objects.get(c_name)
                    if so is not None and not so.x4_sector_data.is_initialized:
                        u_data = ucore._UNIVERSE_CACHE.get("data")
                        if u_data is None:
                            rp = ucore.resolve_root_path(context=bpy.context)
                            if rp:
                                u_data = ucore.load_universe_data(root_path=rp, context=bpy.context, force_reload=False)
                        c_mac = ((co.get("x4_macro") if co else "") or "").lower()
                        cm_cached = (u_data.get("cluster_macros", {}).get(c_mac) if u_data else None) or {}
                        s_conn_low = (so.get("x4_connection") or f"{so.name}_connection").lower()
                        s_cached = cm_cached.get("sectors", {}).get(s_conn_low) or {
                            "sector_id": so.get("x4_sector_id", so.name),
                            "macro_ref": so.get("x4_macro", f"{so.name}_macro"),
                            "x": so.get("x4_pos_x", 0.0),
                            "y": so.get("x4_pos_y", 0.0),
                            "z": so.get("x4_pos_z", 0.0),
                            "has_offset": so.get("x4_has_offset", False),
                            "ingame_name": so.get("x4_ingame_name", ""),
                            "description": so.get("x4_description", ""),
                        }
                        populate_sector_object_data(so, s_cached, is_new=False)
                        goverlay.tag_redraw_all_view3d()
                    return None

                bpy.app.timers.register(_deferred_sec_init, first_interval=0.01)

            box_sec = layout.box()
            hdr_s = box_sec.row(align=True)
            sec_title = sdata.sector_id or sec_obj.get("x4_sector_id", sec_obj.name)
            if sdata.is_new:
                hdr_s.label(text=f"Sector {idx}: {sec_title} (New)", icon='ADD')
            elif sdata.is_modified:
                hdr_s.label(text=f"Sector {idx}: {sec_title} *", icon='GREASEPENCIL')
            else:
                hdr_s.label(text=f"Sector {idx}: {sec_title}", icon='MESH_GRID')

            can_remove = len(sec_list) > 1 and (bool(sdata.is_new) or cluster_is_mod_owned)
            if can_remove:
                op_rem = hdr_s.operator("x4.galaxy_remove_sector", text="", icon='X')
                op_rem.sector_obj_name = sec_obj.name

            col_pos = box_sec.column(align=True)
            col_pos.label(text="Position in Cluster (m):", icon='EMPTY_AXIS')
            col_pos.prop(sdata, "pos_x", text="X")
            col_pos.prop(sdata, "pos_y", text="Y")
            col_pos.prop(sdata, "pos_z", text="Z")

            col_snm = box_sec.column(align=True)
            hdr_snm = col_snm.row(align=True)
            hdr_snm.label(text="Sector Name:")
            op_tid = hdr_snm.operator("x4.galaxy_assign_sector_mod_tid", text="", icon='FILE_REFRESH')
            op_tid.sector_obj_name = sec_obj.name
            col_snm.prop(sdata, "ingame_name", text="")
            row_sn_pid = col_snm.row(align=True)
            row_sn_pid.prop(sdata, "t_name_page", text="Page")
            row_sn_pid.prop(sdata, "t_name_id", text="ID")

            col_sds = box_sec.column(align=True)
            col_sds.label(text="Description:")
            col_sds.prop(sdata, "description", text="")
            row_sd_pid = col_sds.row(align=True)
            row_sd_pid.prop(sdata, "t_desc_page", text="Page")
            row_sd_pid.prop(sdata, "t_desc_id", text="ID")

            eff_sid = _clean_sector_id(sdata.sector_id or sec_obj.get("x4_sector_id", sec_obj.name))
            existing_sec_blend, target_sec_blend = resolve_sector_blend_paths(
                context,
                g_props,
                eff_sid,
            )
            col_sed = box_sec.column(align=True)
            row_sed = col_sed.row(align=True)
            row_sed.scale_y = 1.3
            row_sed.enabled = bool(eff_sid)
            if existing_sec_blend:
                op_sed = row_sed.operator("x4.galaxy_create_or_open_sector", text="Open Sector", icon='FILE_BLEND')
                op_sed.sector_obj_name = sec_obj.name
                col_sed.label(text=f"Found: {os.path.basename(existing_sec_blend)}", icon='CHECKMARK')
            else:
                op_sed = row_sed.operator("x4.galaxy_create_or_open_sector", text="Create Sector", icon='FILE_NEW')
                op_sed.sector_obj_name = sec_obj.name
                if target_sec_blend:
                    col_sed.label(text=f"New: {os.path.basename(target_sec_blend)}", icon='INFO')


@persistent
def _on_load_post(_dummy):
    install_x4_mesh_galaxy_poll_wrappers()
    goverlay.WATCHER_STATE["active"] = False
    goverlay.WATCHER_STATE["starting"] = False
    goverlay.mark_hex_grid_dirty()
    for scene in getattr(bpy.data, "scenes", []):
        g_props = getattr(scene, "x4_galaxy_props", None)
        if g_props is not None and not g_props.root_path:
            rem = x4_mod_paths.get_remembered_unpacked_x4_root() or x4_mod_paths.get_saved_cluster_root_path()
            if rem:
                g_props.root_path = rem
    ensure_hex_grid_draw_handler()
    goverlay.ensure_hex_click_watcher()


_WRAPPER_SYNC_PASS = 0


def _deferred_wrapper_resync():
    global _WRAPPER_SYNC_PASS
    install_x4_mesh_galaxy_poll_wrappers()
    _WRAPPER_SYNC_PASS += 1
    if _WRAPPER_SYNC_PASS < 3:
        return 0.8
    return None


def _init_default_scene_root():
    global _WRAPPER_SYNC_PASS
    _WRAPPER_SYNC_PASS = 0
    install_x4_mesh_galaxy_poll_wrappers()
    if not bpy.app.background and not bpy.app.timers.is_registered(_deferred_wrapper_resync):
        bpy.app.timers.register(_deferred_wrapper_resync, first_interval=0.8)
    if not hasattr(bpy.data, "scenes"):
        return None
    rem = x4_mod_paths.get_remembered_unpacked_x4_root() or x4_mod_paths.get_saved_cluster_root_path()
    for scene in bpy.data.scenes:
        g_props = getattr(scene, "x4_galaxy_props", None)
        if g_props is not None and rem and not g_props.root_path:
            g_props.root_path = rem
    return None


classes = (
    X4ClusterObjectData,
    X4SectorObjectData,
    X4GalaxyMapProperties,
    goverlay.X4_OT_GalaxyWatchHexClicks,
    goverlay.X4_OT_GalaxyPickHexSlot,
    X4_OT_GalaxyImportFull,
    X4_OT_GalaxyTopView,
    X4_OT_GalaxyCreateNewCluster,
    X4_OT_GalaxyAssignNextModTId,
    X4_OT_GalaxyRevertClusterEdits,
    X4_OT_GalaxyCreateOrOpenCluster,
    X4_OT_GalaxyAddSector,
    X4_OT_GalaxyRemoveSector,
    X4_OT_GalaxyAssignSectorModTId,
    X4_OT_GalaxyCreateOrOpenSector,
    X4_OT_GalaxyExportChanges,
    X4_PT_GalaxyMapPanel,
    X4_PT_GalaxyClusterDataPanel,
    X4_PT_GalaxySectorDataPanel,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Object.x4_cluster_data = PointerProperty(type=X4ClusterObjectData)
    bpy.types.Object.x4_sector_data = PointerProperty(type=X4SectorObjectData)
    bpy.types.Scene.x4_galaxy_props = PointerProperty(type=X4GalaxyMapProperties)
    install_x4_mesh_galaxy_poll_wrappers()
    ensure_hex_grid_draw_handler()
    if _on_load_post not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load_post)
    if not bpy.app.background and not bpy.app.timers.is_registered(_init_default_scene_root):
        bpy.app.timers.register(_init_default_scene_root, first_interval=0.2)


def unregister():
    restore_x4_mesh_galaxy_poll_wrappers()
    goverlay.remove_hex_grid_draw_handler()
    if _on_load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load_post)
    if hasattr(bpy.types.Scene, "x4_galaxy_props"):
        del bpy.types.Scene.x4_galaxy_props
    if hasattr(bpy.types.Object, "x4_sector_data"):
        del bpy.types.Object.x4_sector_data
    if hasattr(bpy.types.Object, "x4_cluster_data"):
        del bpy.types.Object.x4_cluster_data
    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass

