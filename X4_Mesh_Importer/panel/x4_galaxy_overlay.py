import math
import bpy
import gpu
import blf
from gpu_extras.batch import batch_for_shader
from bpy_extras import view3d_utils

from .. import x4_universe_core as ucore
from .. import x4_gateconnection_import


_DRAW_HANDLER_3D = None
_DRAW_HANDLER_2D = None

_GRID_BATCH_CACHE = {
    "key": None,
    "lattice_batch": None,
    "cells": [],
    "bounds": (0, 0, 0, 0),
}

PICKER_STATE = {
    "active": False,
    "target_cluster_name": "",
    "hover_col": None,
    "hover_row": None,
    "mouse_x": 0,
    "mouse_y": 0,
}

WATCHER_STATE = {
    "active": False,
    "starting": False,
    "stop": False,
}


def find_parent_cluster_obj(obj):
    cur = obj
    while cur is not None:
        if cur.get("x4_type") == "cluster" or (cur.type == 'MESH' and cur.data and cur.data.name == "X4_Hex_Icon"):
            return cur
        cur = cur.parent
    return None


def get_selected_cluster(context):
    if context is None:
        return None
    act = getattr(context, "active_object", None)
    try:
        if act is not None and act.select_get():
            c_obj = find_parent_cluster_obj(act)
            if c_obj is not None:
                return c_obj
    except Exception:
        pass

    for obj in getattr(context, "selected_objects", ()) or ():
        c_obj = find_parent_cluster_obj(obj)
        if c_obj is not None:
            return c_obj
    return None


def mark_hex_grid_dirty():
    _GRID_BATCH_CACHE["key"] = None
    _GRID_BATCH_CACHE["lattice_batch"] = None


def tag_redraw_all_view3d():
    if bpy.app.background:
        return
    for wm in getattr(bpy.data, "window_managers", []):
        for win in getattr(wm, "windows", []):
            scr = getattr(win, "screen", None)
            if scr is None:
                continue
            for area in scr.areas:
                if area.type == 'VIEW_3D':
                    area.tag_redraw()
                    for reg in area.regions:
                        reg.tag_redraw()


def _get_shader_3d_uniform():
    for name in ("3D_UNIFORM_COLOR", "UNIFORM_COLOR"):
        try:
            return gpu.shader.from_builtin(name)
        except Exception:
            continue
    return None


def _get_shader_2d_uniform():
    for name in ("2D_UNIFORM_COLOR", "UNIFORM_COLOR"):
        try:
            return gpu.shader.from_builtin(name)
        except Exception:
            continue
    return None


def _blf_set_size(font_id, size_px):
    try:
        blf.size(font_id, int(size_px))
    except TypeError:
        blf.size(font_id, int(size_px), 72)


def region_mouse_to_galaxy_xy(region, rv3d, mx, my):
    try:
        ray_origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, (mx, my))
        ray_dir = view3d_utils.region_2d_to_vector_3d(region, rv3d, (mx, my))
    except Exception:
        return None
    if abs(ray_dir.z) < 1e-7:
        return None
    t = -ray_origin.z / ray_dir.z
    if rv3d.is_perspective and t < 0.0:
        return None
    hit = ray_origin + ray_dir * t
    return float(hit.x), float(hit.y)


def _build_single_hex_line_verts(cx, cy, z, radius):
    pts = ucore.hex_ring_vertices_2d(cx, cy, radius)
    out = []
    for i in range(6):
        p1 = pts[i]
        p2 = pts[(i + 1) % 6]
        out.append((p1[0], p1[1], z))
        out.append((p2[0], p2[1], z))
    return out


def _build_single_hex_fill_tris(cx, cy, z, radius):
    pts = ucore.hex_ring_vertices_2d(cx, cy, radius)
    tris = []
    center = (cx, cy, z)
    for i in range(6):
        p1 = pts[i]
        p2 = pts[(i + 1) % 6]
        tris.append(center)
        tris.append((p1[0], p1[1], z))
        tris.append((p2[0], p2[1], z))
    return tris


def _scene_has_galaxy_objects(scene):
    if scene is None:
        return False
    if "X4_Hex_Icon" in bpy.data.meshes:
        for obj in scene.objects:
            if obj.get("x4_type") == "cluster" or (obj.type == 'MESH' and obj.data and obj.data.name == "X4_Hex_Icon"):
                return True
    else:
        for obj in scene.objects:
            if obj.get("x4_type") == "cluster":
                return True
    return False


def _is_galaxy_context_active(scene):
    if scene is None:
        return False
    if getattr(scene, "x4_galaxy_props", None) is None:
        return False
    cls_attr = (getattr(scene, "classAttr", "") or scene.get("x4_class_attr", "")).lower()
    if cls_attr == "celestialbody":
        return False
    if PICKER_STATE["active"]:
        return True
    if getattr(scene, "x4_current_macro_class", "").lower() == "galaxy":
        return True
    return _scene_has_galaxy_objects(scene)


def _ensure_grid_batches(scene, shader, occupied_cells):
    g_props = scene.x4_galaxy_props
    margin = max(1, int(g_props.grid_margin))

    if occupied_cells:
        cols = [k[0] for k in occupied_cells.keys()]
        rows = [k[1] for k in occupied_cells.keys()]
        min_c, max_c = min(cols) - margin, max(cols) + margin
        min_r, max_r = min(rows) - margin, max(rows) + margin
    else:
        min_c, max_c = -12 - margin, 12 + margin
        min_r, max_r = -9 - margin, 9 + margin

    if getattr(g_props, "has_free_hex_selection", False):
        fc, fr = int(g_props.free_hex_col), int(g_props.free_hex_row)
        min_c = min(min_c, fc - 2)
        max_c = max(max_c, fc + 2)
        min_r = min(min_r, fr - 2)
        max_r = max(max_r, fr + 2)

    cache_key = (min_c, max_c, min_r, max_r)
    if _GRID_BATCH_CACHE["key"] == cache_key and _GRID_BATCH_CACHE["lattice_batch"] is not None:
        return

    edge_set = set()
    lattice_verts = []
    cells_list = []
    z_lattice = -2.0

    for c in range(min_c, max_c + 1):
        for r in range(min_r, max_r + 1):
            bx, by = ucore.offset_to_blender_xy(c, r)
            cells_list.append((c, r, bx, by))

            pts_outer = ucore.hex_ring_vertices_2d(bx, by, ucore.BL_HEX_GRID_RADIUS)
            for i in range(6):
                p1 = pts_outer[i]
                p2 = pts_outer[(i + 1) % 6]
                k1 = (round(p1[0], 1), round(p1[1], 1))
                k2 = (round(p2[0], 1), round(p2[1], 1))
                ekey = (k1, k2) if k1 <= k2 else (k2, k1)
                if ekey not in edge_set:
                    edge_set.add(ekey)
                    lattice_verts.append((p1[0], p1[1], z_lattice))
                    lattice_verts.append((p2[0], p2[1], z_lattice))

    _GRID_BATCH_CACHE["key"] = cache_key
    _GRID_BATCH_CACHE["cells"] = cells_list
    _GRID_BATCH_CACHE["bounds"] = (min_c, max_c, min_r, max_r)
    _GRID_BATCH_CACHE["lattice_batch"] = batch_for_shader(shader, 'LINES', {"pos": lattice_verts}) if lattice_verts else None


def _draw_highlighted_hex_3d(shader, col, row, rgba_line, rgba_fill, z_level=2.0, line_width=2.0):
    bx, by = ucore.offset_to_blender_xy(col, row)
    fill_tris = _build_single_hex_fill_tris(bx, by, z_level - 0.2, ucore.CLUSTER_HEX_RADIUS)
    line_verts = _build_single_hex_line_verts(bx, by, z_level, ucore.CLUSTER_HEX_RADIUS)

    if rgba_fill[3] > 0.001:
        fill_batch = batch_for_shader(shader, 'TRIS', {"pos": fill_tris})
        shader.bind()
        shader.uniform_float("color", rgba_fill)
        fill_batch.draw(shader)

    gpu.state.line_width_set(line_width)
    line_batch = batch_for_shader(shader, 'LINES', {"pos": line_verts})
    shader.bind()
    shader.uniform_float("color", rgba_line)
    line_batch.draw(shader)
    gpu.state.line_width_set(1.0)


def _auto_start_hex_click_watcher():
    WATCHER_STATE["starting"] = False
    if bpy.app.background or WATCHER_STATE["active"] or WATCHER_STATE["stop"]:
        return None
    for wm in getattr(bpy.data, "window_managers", []):
        for win in getattr(wm, "windows", []):
            scene = getattr(win, "scene", None)
            if not _is_galaxy_context_active(scene):
                continue
            scr = getattr(win, "screen", None)
            if scr is None:
                continue
            for area in scr.areas:
                if area.type == 'VIEW_3D':
                    win_reg = next((r for r in area.regions if r.type == 'WINDOW'), None)
                    if win_reg is not None:
                        try:
                            with bpy.context.temp_override(window=win, screen=scr, area=area, region=win_reg):
                                bpy.ops.x4.galaxy_watch_hex_clicks('INVOKE_DEFAULT')
                            return None
                        except Exception:
                            pass
    return None


def ensure_hex_click_watcher():
    if bpy.app.background or WATCHER_STATE["active"] or WATCHER_STATE["starting"]:
        return
    WATCHER_STATE["stop"] = False
    WATCHER_STATE["starting"] = True
    bpy.app.timers.register(_auto_start_hex_click_watcher, first_interval=0.05)


def _draw_callback_3d():
    context = bpy.context
    scene = getattr(context, "scene", None)
    if not _is_galaxy_context_active(scene):
        return

    if not WATCHER_STATE["active"] and not WATCHER_STATE["starting"] and not WATCHER_STATE["stop"]:
        ensure_hex_click_watcher()

    g_props = scene.x4_galaxy_props
    sel_cluster = get_selected_cluster(context)
    show_free_sel = bool(getattr(g_props, "has_free_hex_selection", False)) and sel_cluster is None

    if not g_props.show_hex_grid and not PICKER_STATE["active"] and not show_free_sel:
        return

    shader = _get_shader_3d_uniform()
    if shader is None:
        return

    try:
        occupied = ucore.get_cached_or_scene_occupied_cells(context)
        _ensure_grid_batches(scene, shader, occupied)

        gpu.state.blend_set('ALPHA')
        gpu.state.depth_test_set('LESS_EQUAL')

        if g_props.show_hex_grid and _GRID_BATCH_CACHE["lattice_batch"] is not None:
            opacity = float(g_props.grid_opacity)
            gc = g_props.grid_color
            gpu.state.line_width_set(1.0)
            shader.bind()
            shader.uniform_float("color", (gc[0], gc[1], gc[2], opacity))
            _GRID_BATCH_CACHE["lattice_batch"].draw(shader)

        if show_free_sel and not PICKER_STATE["active"]:
            fc, fr = int(g_props.free_hex_col), int(g_props.free_hex_row)
            if (fc, fr) not in occupied:
                _draw_highlighted_hex_3d(
                    shader, fc, fr,
                    rgba_line=(0.35, 0.92, 0.58, 0.90),
                    rgba_fill=(0.25, 0.88, 0.50, 0.10),
                    z_level=2.4,
                    line_width=2.0,
                )

        if PICKER_STATE["active"] and PICKER_STATE["hover_col"] is not None:
            hc, hr = PICKER_STATE["hover_col"], PICKER_STATE["hover_row"]
            occ_here = occupied.get((hc, hr))
            is_self = occ_here and occ_here.get("obj_name") == PICKER_STATE.get("target_cluster_name")
            if occ_here and not is_self:
                _draw_highlighted_hex_3d(
                    shader, hc, hr,
                    rgba_line=(0.95, 0.32, 0.25, 0.95),
                    rgba_fill=(0.95, 0.22, 0.15, 0.16),
                    z_level=3.2,
                    line_width=2.4,
                )
            else:
                _draw_highlighted_hex_3d(
                    shader, hc, hr,
                    rgba_line=(0.35, 0.95, 0.60, 0.95),
                    rgba_fill=(0.25, 0.95, 0.55, 0.14),
                    z_level=3.2,
                    line_width=2.4,
                )
    except Exception:
        pass
    finally:
        gpu.state.line_width_set(1.0)
        gpu.state.depth_test_set('NONE')
        gpu.state.blend_set('NONE')


def _draw_2d_rect(shader_2d, x, y, w, h, rgba):
    if shader_2d is None:
        return
    verts = [
        (x, y), (x + w, y), (x + w, y + h),
        (x, y), (x + w, y + h), (x, y + h),
    ]
    batch = batch_for_shader(shader_2d, 'TRIS', {"pos": verts})
    shader_2d.bind()
    shader_2d.uniform_float("color", rgba)
    batch.draw(shader_2d)


def _draw_centered_shadowed_text(font_id, cx, cy, text, rgba=(1.0, 1.0, 1.0, 0.90)):
    tw, th = blf.dimensions(font_id, text)
    tx = cx - tw * 0.5
    ty = cy - th * 0.5
    blf.color(font_id, 0.0, 0.0, 0.0, rgba[3] * 0.85)
    blf.position(font_id, tx + 1.0, ty - 1.0, 0.0)
    blf.draw(font_id, text)
    blf.color(font_id, rgba[0], rgba[1], rgba[2], rgba[3])
    blf.position(font_id, tx, ty, 0.0)
    blf.draw(font_id, text)


def _draw_callback_2d():
    context = bpy.context
    scene = getattr(context, "scene", None)
    region = getattr(context, "region", None)
    rv3d = getattr(context, "region_data", None)
    if region is None or rv3d is None or not _is_galaxy_context_active(scene):
        return

    g_props = scene.x4_galaxy_props
    label_mode = g_props.label_mode
    if label_mode == 'OFF' and not PICKER_STATE["active"]:
        return

    occupied = ucore.get_cached_or_scene_occupied_cells(context)
    font_id = 0

    p0 = view3d_utils.location_3d_to_region_2d(region, rv3d, (0.0, 0.0, 0.0))
    p1 = view3d_utils.location_3d_to_region_2d(region, rv3d, (ucore.BL_HEX_STEP_X, 0.0, 0.0))
    if p0 is not None and p1 is not None:
        hex_px = math.hypot(p1.x - p0.x, p1.y - p0.y)
    else:
        hex_px = 50.0

    rw, rh = region.width, region.height
    margin_px = 40.0

    if label_mode != 'OFF' and hex_px >= 20.0:
        font_sz = max(9, min(13, int(hex_px * 0.15)))
        _blf_set_size(font_id, font_sz)

        if label_mode in ('INGAME_NAMES', 'CLUSTER_IDS', 'NAMES_AND_COORDS'):
            for (c, r), info in occupied.items():
                obj_name = info.get("obj_name") or info.get("cluster_id", "")
                c_obj = bpy.data.objects.get(obj_name) if obj_name else None
                if c_obj is not None and not c_obj.visible_get():
                    continue
                bx, by = ucore.offset_to_blender_xy(c, r)
                s2d = view3d_utils.location_3d_to_region_2d(region, rv3d, (bx, by, 0.0))
                if s2d is None or not (-margin_px <= s2d.x <= rw + margin_px and -margin_px <= s2d.y <= rh + margin_px):
                    continue

                if label_mode == 'CLUSTER_IDS':
                    title = info["cluster_id"]
                else:
                    title = info.get("ingame_name") or info["cluster_id"]

                if label_mode == 'NAMES_AND_COORDS' and hex_px >= 34.0:
                    _draw_centered_shadowed_text(font_id, s2d.x, s2d.y + font_sz * 0.55, title, (0.90, 0.92, 0.95, 0.88))
                    _blf_set_size(font_id, max(8, font_sz - 2))
                    _draw_centered_shadowed_text(font_id, s2d.x, s2d.y - font_sz * 0.65, f"({c}, {r})", (0.65, 0.68, 0.72, 0.78))
                    _blf_set_size(font_id, font_sz)
                else:
                    _draw_centered_shadowed_text(font_id, s2d.x, s2d.y, title, (0.90, 0.92, 0.95, 0.88))

        elif label_mode == 'HEX_COORDS_ALL' and hex_px >= 30.0:
            cells = _GRID_BATCH_CACHE["cells"]
            for c, r, bx, by in cells:
                s2d = view3d_utils.location_3d_to_region_2d(region, rv3d, (bx, by, 0.0))
                if s2d is None or not (0.0 <= s2d.x <= rw and 0.0 <= s2d.y <= rh):
                    continue
                is_occ = (c, r) in occupied
                col_rgba = (0.85, 0.85, 0.88, 0.82) if is_occ else (0.58, 0.58, 0.62, 0.55)
                _draw_centered_shadowed_text(font_id, s2d.x, s2d.y, f"{c}, {r}", col_rgba)

    if PICKER_STATE["active"]:
        shader_2d = _get_shader_2d_uniform()
        gpu.state.blend_set('ALPHA')

        _blf_set_size(font_id, 12)
        t_nm = PICKER_STATE.get("target_cluster_name") or "Cluster"
        banner = f"MOVE {t_nm}  —  LMB: Set New Hex Position  |  MMB / Wheel: Pan & Zoom  |  RMB / ESC: Cancel"
        bw, bh = blf.dimensions(font_id, banner)
        bx_bar = (rw - bw) * 0.5 - 14.0
        by_bar = rh - 44.0
        _draw_2d_rect(shader_2d, bx_bar, by_bar, bw + 28.0, bh + 14.0, (0.10, 0.11, 0.13, 0.88))
        blf.color(font_id, 0.85, 0.88, 0.92, 1.0)
        blf.position(font_id, bx_bar + 14.0, by_bar + 7.0, 0.0)
        blf.draw(font_id, banner)

        if PICKER_STATE["hover_col"] is not None:
            hc, hr = PICKER_STATE["hover_col"], PICKER_STATE["hover_row"]
            occ_info = occupied.get((hc, hr))
            is_self = occ_info and occ_info.get("obj_name") == PICKER_STATE.get("target_cluster_name")

            if occ_info and not is_self:
                nm = occ_info.get("ingame_name") or occ_info["cluster_id"]
                line1 = f"Occupied: {occ_info['cluster_id']} ({nm})"
                accent = (0.95, 0.38, 0.30, 1.0)
            else:
                line1 = "Free Hex — Click to place Cluster here"
                accent = (0.35, 0.95, 0.60, 1.0)

            _blf_set_size(font_id, 11)
            w1, h1 = blf.dimensions(font_id, line1)
            box_w = w1 + 22.0
            box_h = h1 + 14.0
            mx = min(PICKER_STATE["mouse_x"] + 18.0, rw - box_w - 10.0)
            my = max(PICKER_STATE["mouse_y"] - box_h - 14.0, 12.0)

            _draw_2d_rect(shader_2d, mx, my, box_w, box_h, (0.08, 0.09, 0.11, 0.90))
            blf.color(font_id, accent[0], accent[1], accent[2], accent[3])
            blf.position(font_id, mx + 11.0, my + 7.0, 0.0)
            blf.draw(font_id, line1)

        gpu.state.blend_set('NONE')


def ensure_hex_grid_draw_handler():
    global _DRAW_HANDLER_3D, _DRAW_HANDLER_2D
    if bpy.app.background:
        return
    if _DRAW_HANDLER_3D is None:
        _DRAW_HANDLER_3D = bpy.types.SpaceView3D.draw_handler_add(
            _draw_callback_3d, (), 'WINDOW', 'POST_VIEW'
        )
    if _DRAW_HANDLER_2D is None:
        _DRAW_HANDLER_2D = bpy.types.SpaceView3D.draw_handler_add(
            _draw_callback_2d, (), 'WINDOW', 'POST_PIXEL'
        )
    tag_redraw_all_view3d()


def remove_hex_grid_draw_handler():
    global _DRAW_HANDLER_3D, _DRAW_HANDLER_2D
    WATCHER_STATE["stop"] = True
    if _DRAW_HANDLER_3D is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(_DRAW_HANDLER_3D, 'WINDOW')
        except Exception:
            pass
        _DRAW_HANDLER_3D = None
    if _DRAW_HANDLER_2D is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(_DRAW_HANDLER_2D, 'WINDOW')
        except Exception:
            pass
        _DRAW_HANDLER_2D = None


def _find_view3d_window_at_mouse(screen, mouse_x, mouse_y):
    if screen is None:
        return None, None, None
    for area in screen.areas:
        if area.type != 'VIEW_3D':
            continue
        if not (area.x <= mouse_x <= area.x + area.width and area.y <= mouse_y <= area.y + area.height):
            continue
        over_subpanel = False
        win_reg = None
        for reg in area.regions:
            if reg.width <= 1 or reg.height <= 1:
                continue
            inside = (reg.x <= mouse_x <= reg.x + reg.width and reg.y <= mouse_y <= reg.y + reg.height)
            if reg.type == 'WINDOW':
                if inside:
                    win_reg = reg
            elif inside:
                over_subpanel = True
                break
        if over_subpanel or win_reg is None:
            return None, None, None
        rv3d = next((sp.region_3d for sp in area.spaces if sp.type == 'VIEW_3D'), None)
        return area, win_reg, rv3d
    return None, None, None


class X4_OT_GalaxyWatchHexClicks(bpy.types.Operator):
    bl_idname = "x4.galaxy_watch_hex_clicks"
    bl_label = "Watch Galaxy Hex Clicks"
    bl_options = {'INTERNAL'}

    def _process_hex_click(self, hc, hr):
        ctx = bpy.context
        scene = getattr(ctx, "scene", None)
        if not _is_galaxy_context_active(scene):
            return None

        g_props = scene.x4_galaxy_props
        occupied = ucore.get_cached_or_scene_occupied_cells(ctx)
        occ_info = occupied.get((hc, hr))

        if occ_info is not None:
            g_props.has_free_hex_selection = False
            if get_selected_cluster(ctx) is None:
                obj_name = occ_info.get("obj_name") or occ_info.get("cluster_id", "")
                c_obj = bpy.data.objects.get(obj_name) if obj_name else None
                if c_obj is not None and c_obj.visible_get():
                    try:
                        c_obj.select_set(True)
                        ctx.view_layer.objects.active = c_obj
                    except Exception:
                        pass
            tag_redraw_all_view3d()
            return None

        if get_selected_cluster(ctx) is not None:
            g_props.has_free_hex_selection = False
            tag_redraw_all_view3d()
            return None

        b_min_c, b_max_c, b_min_r, b_max_r = _GRID_BATCH_CACHE.get("bounds", (-30, 30, -30, 30))
        if b_min_c == b_max_c == 0 and occupied:
            cols = [c for c, _ in occupied.keys()]
            rows = [r for _, r in occupied.keys()]
            margin = max(6, int(getattr(g_props, "grid_margin", 4)) + 4)
            b_min_c, b_max_c = min(cols) - margin, max(cols) + margin
            b_min_r, b_max_r = min(rows) - margin, max(rows) + margin
        else:
            b_min_c -= 4
            b_max_c += 4
            b_min_r -= 4
            b_max_r += 4

        if b_min_c <= hc <= b_max_c and b_min_r <= hr <= b_max_r:
            for sel_o in list(getattr(ctx, "selected_objects", ()) or ()):
                try:
                    sel_o.select_set(False)
                except Exception:
                    pass
            g_props.free_hex_col = int(hc)
            g_props.free_hex_row = int(hr)
            g_props.has_free_hex_selection = True
        else:
            g_props.has_free_hex_selection = False

        tag_redraw_all_view3d()
        return None

    def modal(self, context, event):
        if WATCHER_STATE["stop"] or context.scene is None or not _is_galaxy_context_active(context.scene):
            WATCHER_STATE["active"] = False
            return {'CANCELLED'}

        if PICKER_STATE["active"]:
            self._press_xy = None
            return {'PASS_THROUGH'}

        if event.type == 'LEFTMOUSE':
            if event.value == 'PRESS':
                if event.alt or event.shift or event.ctrl:
                    self._press_xy = None
                else:
                    area, win_reg, rv3d = _find_view3d_window_at_mouse(context.screen, event.mouse_x, event.mouse_y)
                    self._press_xy = (event.mouse_x, event.mouse_y) if (area and win_reg and rv3d) else None
            elif event.value == 'RELEASE' and getattr(self, "_press_xy", None) is not None:
                px, py = self._press_xy
                self._press_xy = None
                if math.hypot(event.mouse_x - px, event.mouse_y - py) <= 6.0:
                    area, win_reg, rv3d = _find_view3d_window_at_mouse(context.screen, event.mouse_x, event.mouse_y)
                    if area is not None and win_reg is not None and rv3d is not None:
                        mx = event.mouse_x - win_reg.x
                        my = event.mouse_y - win_reg.y
                        hit_xy = region_mouse_to_galaxy_xy(win_reg, rv3d, mx, my)
                        if hit_xy is not None:
                            hc, hr = ucore.blender_xy_to_offset(hit_xy[0], hit_xy[1])
                            bpy.app.timers.register(
                                lambda c=int(hc), r=int(hr): self._process_hex_click(c, r),
                                first_interval=0.015,
                            )

        return {'PASS_THROUGH'}

    def invoke(self, context, event):
        if bpy.app.background or WATCHER_STATE["active"]:
            return {'CANCELLED'}
        self._press_xy = None
        WATCHER_STATE["active"] = True
        WATCHER_STATE["starting"] = False
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}


class X4_OT_GalaxyPickHexSlot(bpy.types.Operator):
    bl_idname = "x4.galaxy_pick_hex_slot"
    bl_label = "Select Cluster Position"
    bl_description = "Click any free Hex Cell on the Galaxy Map to move the selected Cluster there"
    bl_options = {'REGISTER', 'UNDO'}

    def modal(self, context, event):
        if context.area and context.area.type == 'VIEW_3D':
            context.area.tag_redraw()

        if event.type in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'TRACKPADPAN', 'TRACKPADZOOM'}:
            return {'PASS_THROUGH'}

        if event.type in {'RIGHTMOUSE', 'ESC'}:
            self._finish(context)
            return {'CANCELLED'}

        _, region, rv3d = _find_view3d_window_at_mouse(context.screen, event.mouse_x, event.mouse_y)
        if region is None and context.area and context.area.type == 'VIEW_3D':
            region = next((r for r in context.area.regions if r.type == 'WINDOW'), None)
            rv3d = context.space_data.region_3d if context.space_data else None

        if event.type == 'MOUSEMOVE' and region is not None and rv3d is not None:
            mx = event.mouse_x - region.x
            my = event.mouse_y - region.y
            PICKER_STATE["mouse_x"] = mx
            PICKER_STATE["mouse_y"] = my
            if 0 <= mx <= region.width and 0 <= my <= region.height:
                hit_xy = region_mouse_to_galaxy_xy(region, rv3d, mx, my)
                if hit_xy is not None:
                    hc, hr = ucore.blender_xy_to_offset(hit_xy[0], hit_xy[1])
                    PICKER_STATE["hover_col"] = hc
                    PICKER_STATE["hover_row"] = hr
            return {'RUNNING_MODAL'}

        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            if region is not None:
                mx = event.mouse_x - region.x
                my = event.mouse_y - region.y
                if not (0 <= mx <= region.width and 0 <= my <= region.height):
                    self._finish(context)
                    return {'CANCELLED'}

            hc = PICKER_STATE["hover_col"]
            hr = PICKER_STATE["hover_row"]
            if hc is not None and hr is not None:
                target_obj = bpy.data.objects.get(PICKER_STATE.get("target_cluster_name", ""))
                if target_obj is None:
                    target_obj = get_selected_cluster(context)
                if target_obj is None:
                    self._finish(context)
                    return {'CANCELLED'}

                occupied = ucore.get_cached_or_scene_occupied_cells(context)
                occ_info = occupied.get((hc, hr))
                if occ_info is not None and occ_info.get("obj_name") != target_obj.name:
                    self.report({'WARNING'}, f"Hex is already occupied by {occ_info['cluster_id']}!")
                    return {'RUNNING_MODAL'}

                bx, by = ucore.offset_to_blender_xy(hc, hr)
                x4_x, x4_z = ucore.offset_to_x4_xz(hc, hr)
                half_r = ucore.offset_to_half_row(hc, hr)

                target_obj.location = (bx, by, float(target_obj.location.z))
                target_obj["x4_hex_col"] = int(hc)
                target_obj["x4_hex_row"] = int(hr)
                target_obj["x4_hex_half_row"] = int(half_r)
                target_obj["x4_pos_x"] = int(x4_x)
                target_obj["x4_pos_z"] = int(x4_z)

                cdata = getattr(target_obj, "x4_cluster_data", None)
                if cdata is not None and cdata.is_initialized:
                    from . import x4_galaxy_panel as gpanel
                    gpanel._recompute_cluster_modified_flag(target_obj, cdata)

                x4_gateconnection_import.refresh_link_curves_for_cluster(context, target_obj)
                mark_hex_grid_dirty()
                self._finish(context)
                self.report({'INFO'}, f"Moved '{target_obj.name}' to new Hex position.")
                return {'FINISHED'}

        return {'RUNNING_MODAL'}

    def invoke(self, context, event):
        target_obj = get_selected_cluster(context)
        if target_obj is None:
            self.report({'WARNING'}, "Select a Cluster on the Galaxy Map first.")
            return {'CANCELLED'}

        ensure_hex_grid_draw_handler()
        context.scene.x4_galaxy_props.show_hex_grid = True
        PICKER_STATE["active"] = True
        PICKER_STATE["target_cluster_name"] = target_obj.name
        PICKER_STATE["hover_col"] = None
        PICKER_STATE["hover_row"] = None
        if context.window:
            context.window.cursor_modal_set('EYEDROPPER')
        context.window_manager.modal_handler_add(self)
        tag_redraw_all_view3d()
        return {'RUNNING_MODAL'}

    def _finish(self, context):
        PICKER_STATE["active"] = False
        PICKER_STATE["target_cluster_name"] = ""
        PICKER_STATE["hover_col"] = None
        PICKER_STATE["hover_row"] = None
        if context and getattr(context, "window", None):
            try:
                context.window.cursor_modal_restore()
            except Exception:
                pass
        tag_redraw_all_view3d()

