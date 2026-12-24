import math
import time
import bpy
import bmesh
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from . import x4_ao_occluders as ao_occluders
from .shaders import x4_shader_utils


_BAKE_CACHE = {}


def clear_bake_cache(mesh_names=None):
    if mesh_names is None:
        _BAKE_CACHE.clear()
        return
    for name in list(_BAKE_CACHE.keys()):
        if name in mesh_names:
            _BAKE_CACHE.pop(name, None)


def has_valid_cache_for_objects(objs, target_channels='AO'):
    if not objs:
        return False
    need_ao = target_channels in {'AO', 'BOTH'}
    need_dirt = target_channels in {'DIRT', 'BOTH'}
    for obj in objs:
        mesh = getattr(obj, "data", None)
        if mesh is None:
            continue
        entry = _BAKE_CACHE.get(mesh.name)
        if entry is None or entry.get("n_loops") != len(mesh.loops):
            return False
        if need_ao and entry.get("raw_ao_loop") is None:
            return False
        if need_dirt and entry.get("raw_tight_loop") is None:
            return False
    return True


def is_cache_ray_params_stale(objs, params, target_channels='BOTH'):
    need_ao = target_channels in {'AO', 'BOTH'}
    need_dirt = target_channels in {'DIRT', 'BOTH'}
    sig_ao = make_ray_signature(params, for_channel='AO')
    sig_dirt = make_ray_signature(params, for_channel='DIRT')
    for obj in objs:
        mesh = getattr(obj, "data", None)
        if mesh is None:
            continue
        entry = _BAKE_CACHE.get(mesh.name)
        if entry is None:
            continue
        if need_ao and entry.get("ray_sig_ao") != sig_ao:
            return True
        if need_dirt and entry.get("ray_sig_dirt") != sig_dirt:
            return True
    return False


def srgb_to_linear_np(arr):
    c = np.clip(arr, 0.0, 1.0)
    return np.where(c <= 0.04045, c / 12.92, np.power((c + 0.055) / 1.055, 2.4))


def linear_to_srgb_np(arr):
    c = np.clip(arr, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1.0 / 2.4) - 0.055)


def read_color_attr_gray_srgb(mesh, layer_name, default_val=1.0):
    n_loops = len(mesh.loops)
    if n_loops == 0 or not hasattr(mesh, "color_attributes"):
        return None
    ca = mesh.color_attributes.get(layer_name)
    if ca is None or len(ca.data) == 0:
        return None

    use_srgb = hasattr(ca.data[0], "color_srgb")
    if ca.domain == 'CORNER' and len(ca.data) == n_loops:
        flat = np.empty(n_loops * 4, dtype=np.float32)
        if use_srgb:
            ca.data.foreach_get("color_srgb", flat)
            rgba = flat.reshape((n_loops, 4))
        else:
            ca.data.foreach_get("color", flat)
            rgba = flat.reshape((n_loops, 4))
            rgba[:, :3] = linear_to_srgb_np(rgba[:, :3])
        return np.clip(rgba[:, 1], 0.0, 1.0).astype(np.float32)

    if ca.domain == 'POINT' and len(ca.data) == len(mesh.vertices):
        n_verts = len(mesh.vertices)
        flat = np.empty(n_verts * 4, dtype=np.float32)
        if use_srgb:
            ca.data.foreach_get("color_srgb", flat)
            v_rgba = flat.reshape((n_verts, 4))
        else:
            ca.data.foreach_get("color", flat)
            v_rgba = flat.reshape((n_verts, 4))
            v_rgba[:, :3] = linear_to_srgb_np(v_rgba[:, :3])
        loop_v = np.empty(n_loops, dtype=np.int32)
        mesh.loops.foreach_get("vertex_index", loop_v)
        return np.clip(v_rgba[loop_v, 1], 0.0, 1.0).astype(np.float32)

    return np.full(n_loops, float(default_val), dtype=np.float32)


def write_color_attr_gray_srgb_object_mode(mesh, layer_name, gray_srgb, make_active=False):
    n_loops = len(mesh.loops)
    if n_loops == 0:
        return

    prev_active_name = (
        mesh.color_attributes.active_color.name
        if mesh.color_attributes.active_color is not None
        else None
    )
    prev_render_idx = getattr(mesh.color_attributes, "render_color_index", 0)

    ca = mesh.color_attributes.get(layer_name)
    if ca is not None and (ca.domain != 'CORNER' or ca.data_type != 'BYTE_COLOR'):
        mesh.color_attributes.remove(ca)
        ca = None

    created = False
    if ca is None:
        ca = mesh.color_attributes.new(name=layer_name, type='BYTE_COLOR', domain='CORNER')
        created = True

    g = np.clip(np.asarray(gray_srgb, dtype=np.float32), 0.0, 1.0)
    rgba = np.ones((n_loops, 4), dtype=np.float32)
    if hasattr(ca.data[0], "color_srgb"):
        rgba[:, 0] = g
        rgba[:, 1] = g
        rgba[:, 2] = g
        ca.data.foreach_set("color_srgb", rgba.ravel())
    else:
        g_lin = srgb_to_linear_np(g)
        rgba[:, 0] = g_lin
        rgba[:, 1] = g_lin
        rgba[:, 2] = g_lin
        ca.data.foreach_set("color", rgba.ravel())

    if make_active:
        mesh.color_attributes.active_color = ca
    elif created and prev_active_name and prev_active_name in mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[prev_active_name]
        try:
            mesh.color_attributes.render_color_index = prev_render_idx
        except Exception:
            pass

    mesh.update()
    mesh.update_tag()


def read_bmesh_gray_srgb_and_selection(mesh, layer_name):
    bm = bmesh.from_edit_mesh(mesh)
    has_sel_face = any(f.select for f in bm.faces)
    sel_list = []
    for f in bm.faces:
        fs = f.select
        for l in f.loops:
            sel_list.append(fs if has_sel_face else l.vert.select)
    sel_mask = np.array(sel_list, dtype=bool)

    lay = None
    is_float_lin = False
    domain = 'CORNER'
    if layer_name in bm.loops.layers.color:
        lay = bm.loops.layers.color[layer_name]
    elif layer_name in bm.loops.layers.float_color:
        lay = bm.loops.layers.float_color[layer_name]
        is_float_lin = True
    elif layer_name in bm.verts.layers.color:
        lay = bm.verts.layers.color[layer_name]
        domain = 'POINT'
    elif layer_name in bm.verts.layers.float_color:
        lay = bm.verts.layers.float_color[layer_name]
        domain = 'POINT'
        is_float_lin = True

    if lay is None:
        return None, sel_mask

    vals = []
    if domain == 'CORNER':
        for f in bm.faces:
            for l in f.loops:
                vals.append(float(l[lay][1]))
    else:
        for f in bm.faces:
            for l in f.loops:
                vals.append(float(l.vert[lay][1]))

    arr = np.array(vals, dtype=np.float32)
    if is_float_lin:
        arr = linear_to_srgb_np(arr)
    return np.clip(arr, 0.0, 1.0), sel_mask


def write_bmesh_gray_srgb(mesh, layer_name, gray_srgb, default_init=1.0):
    bm = bmesh.from_edit_mesh(mesh)
    is_float_lin = False
    if layer_name in bm.loops.layers.color:
        lay = bm.loops.layers.color[layer_name]
    elif layer_name in bm.loops.layers.float_color:
        lay = bm.loops.layers.float_color[layer_name]
        is_float_lin = True
    else:
        if layer_name in bm.verts.layers.color:
            bm.verts.layers.color.remove(bm.verts.layers.color[layer_name])
        if layer_name in bm.verts.layers.float_color:
            bm.verts.layers.float_color.remove(bm.verts.layers.float_color[layer_name])
        lay = bm.loops.layers.color.new(layer_name)
        init_c = (float(default_init), float(default_init), float(default_init), 1.0)
        for f in bm.faces:
            for l in f.loops:
                l[lay] = init_c

    arr = np.clip(np.asarray(gray_srgb, dtype=np.float32), 0.0, 1.0)
    if is_float_lin:
        arr = srgb_to_linear_np(arr)

    idx = 0
    vals_list = arr.tolist()
    n_vals = len(vals_list)
    for f in bm.faces:
        for l in f.loops:
            if idx < n_vals:
                v = vals_list[idx]
                l[lay] = (v, v, v, 1.0)
            idx += 1

    bmesh.update_edit_mesh(mesh, loop_triangles=False, destructive=False)
    mesh.update_tag()


def refresh_x4_material_ao_nodes(target_objs):
    mats_to_check = set()
    for obj in target_objs:
        mesh = getattr(obj, "data", None)
        if mesh is None:
            continue
        for mat in mesh.materials:
            if mat is not None:
                mats_to_check.add(mat)

    for mat in mats_to_check:
        try:
            x4_shader_utils.refresh_material_ao_factor(mat)
        except Exception:
            pass


def _spatial_weld_positions_np(coords, weld_tol):
    n = len(coords)
    if n == 0:
        return np.zeros(0, dtype=np.int32), 0

    cell = max(float(weld_tol) * 2.0, 1e-5)
    inv_cell = 1.0 / cell

    g0 = np.floor(coords * inv_cell).astype(np.int64)
    order0 = np.lexsort((g0[:, 2], g0[:, 1], g0[:, 0]))
    sg0 = g0[order0]
    diff0 = (
        (sg0[1:, 0] != sg0[:-1, 0])
        | (sg0[1:, 1] != sg0[:-1, 1])
        | (sg0[1:, 2] != sg0[:-1, 2])
    )
    cid = np.empty(n, dtype=np.int32)
    cid[order0] = np.concatenate(([0], np.cumsum(diff0, dtype=np.int32)))
    n_c = int(cid[order0[-1]]) + 1

    parent = list(range(n_c))

    def _find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for axis in (0, 1, 2):
        shifted = coords.copy()
        shifted[:, axis] += 0.5 * cell
        gs = np.floor(shifted * inv_cell).astype(np.int64)
        orders = np.lexsort((gs[:, 2], gs[:, 1], gs[:, 0]))
        sgs = gs[orders]
        same = (
            (sgs[1:, 0] == sgs[:-1, 0])
            & (sgs[1:, 1] == sgs[:-1, 1])
            & (sgs[1:, 2] == sgs[:-1, 2])
        )
        if np.any(same):
            ca = cid[orders[:-1][same]]
            cb = cid[orders[1:][same]]
            diff_c = ca != cb
            if np.any(diff_c):
                for a, b in zip(ca[diff_c].tolist(), cb[diff_c].tolist()):
                    ra = _find(a)
                    rb = _find(b)
                    if ra != rb:
                        if ra < rb:
                            parent[rb] = ra
                        else:
                            parent[ra] = rb

    roots = np.array([_find(i) for i in range(n_c)], dtype=np.int32)
    uniq_roots, compact_map = np.unique(roots, return_inverse=True)
    weld_id = compact_map[cid].astype(np.int32)
    return weld_id, len(uniq_roots)


def build_mesh_welded_features(obj, mesh):
    n_loops = len(mesh.loops)
    n_verts = len(mesh.vertices)
    n_polys = len(mesh.polygons)

    if n_loops == 0 or n_verts == 0 or n_polys == 0:
        empty_f = np.zeros(0, dtype=np.float32)
        empty_i = np.zeros(0, dtype=np.int32)
        return {
            "n_weld": 0,
            "loop_weld_id": empty_i,
            "loop_poly_area": empty_f,
            "weld_wpos": np.zeros((0, 3), dtype=np.float32),
            "weld_wnorm": np.zeros((0, 3), dtype=np.float32),
            "weld_lpos_norm": np.zeros((0, 3), dtype=np.float32),
            "weld_lpos_metric": np.zeros((0, 3), dtype=np.float32),
            "weld_concave": empty_f,
            "weld_convex": empty_f,
            "weld_edge_u": empty_i,
            "weld_edge_v": empty_i,
            "weld_edge_w": empty_f,
            "weld_wdeg": empty_f,
            "median_edge_len": 1.0,
        }

    v_co = np.empty(n_verts * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", v_co)
    v_co = v_co.reshape((n_verts, 3))

    mw = np.array(obj.matrix_world, dtype=np.float32)
    m3 = mw[:3, :3]
    w_verts = v_co @ m3.T + mw[:3, 3][None, :]

    scale_vec = np.array([
        np.linalg.norm(m3[:, 0]),
        np.linalg.norm(m3[:, 1]),
        np.linalg.norm(m3[:, 2]),
    ], dtype=np.float32)
    scale_vec = np.where(scale_vec > 1e-6, scale_vec, 1.0)
    v_metric = v_co * scale_vec[None, :]

    n_edges = len(mesh.edges)
    if n_edges > 0:
        ev = np.empty(n_edges * 2, dtype=np.int32)
        mesh.edges.foreach_get("vertices", ev)
        ev = ev.reshape((n_edges, 2))
        elens = np.linalg.norm(w_verts[ev[:, 0]] - w_verts[ev[:, 1]], axis=1)
        pos_elens = elens[elens > 1e-5]
        med_elen = float(np.median(pos_elens)) if len(pos_elens) > 0 else 1.0
    else:
        med_elen = 1.0

    weld_tol = max(2e-4, min(0.025, med_elen * 0.0025))
    vert_weld_id, n_weld = _spatial_weld_positions_np(w_verts, weld_tol=weld_tol)

    loop_v = np.empty(n_loops, dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", loop_v)
    loop_weld_id = vert_weld_id[loop_v]

    weld_cnt = np.zeros(n_weld, dtype=np.float32)
    np.add.at(weld_cnt, vert_weld_id, 1.0)
    weld_cnt = np.maximum(weld_cnt, 1.0)

    weld_wpos = np.zeros((n_weld, 3), dtype=np.float32)
    weld_lpos_metric = np.zeros((n_weld, 3), dtype=np.float32)
    for ax in range(3):
        np.add.at(weld_wpos[:, ax], vert_weld_id, w_verts[:, ax])
        np.add.at(weld_lpos_metric[:, ax], vert_weld_id, v_metric[:, ax])
    weld_wpos /= weld_cnt[:, None]
    weld_lpos_metric /= weld_cnt[:, None]

    lmin = weld_lpos_metric.min(axis=0)
    lmax = weld_lpos_metric.max(axis=0)
    lspan = np.maximum(lmax - lmin, 1e-4)
    weld_lpos_norm = (weld_lpos_metric - lmin[None, :]) / lspan[None, :]

    p_starts = np.empty(n_polys, dtype=np.int32)
    p_totals = np.empty(n_polys, dtype=np.int32)
    mesh.polygons.foreach_get("loop_start", p_starts)
    mesh.polygons.foreach_get("loop_total", p_totals)
    loop_poly_idx = np.repeat(np.arange(n_polys, dtype=np.int32), p_totals)

    p_norm_loc = np.empty(n_polys * 3, dtype=np.float32)
    mesh.polygons.foreach_get("normal", p_norm_loc)
    p_norm_loc = p_norm_loc.reshape((n_polys, 3))

    try:
        n_mat = np.linalg.inv(m3).T
    except np.linalg.LinAlgError:
        n_mat = m3
    poly_wn = p_norm_loc @ n_mat.T
    pwn_len = np.linalg.norm(poly_wn, axis=1, keepdims=True)
    poly_wn = np.where(pwn_len > 1e-8, poly_wn / np.maximum(pwn_len, 1e-8), np.array([[0.0, 0.0, 1.0]], dtype=np.float32))

    p_cent_loc = np.empty(n_polys * 3, dtype=np.float32)
    mesh.polygons.foreach_get("center", p_cent_loc)
    poly_wc = p_cent_loc.reshape((n_polys, 3)) @ m3.T + mw[:3, 3][None, :]

    p_area = np.empty(n_polys, dtype=np.float32)
    mesh.polygons.foreach_get("area", p_area)
    area_scale = float(abs(np.linalg.det(m3))) ** (2.0 / 3.0) if abs(np.linalg.det(m3)) > 1e-9 else 1.0
    poly_area = np.maximum(p_area * area_scale, 1e-6)
    loop_poly_area = poly_area[loop_poly_idx]

    weld_wnorm = np.zeros((n_weld, 3), dtype=np.float32)
    loop_weighted_wn = poly_wn[loop_poly_idx] * loop_poly_area[:, None]
    for ax in range(3):
        np.add.at(weld_wnorm[:, ax], loop_weld_id, loop_weighted_wn[:, ax])
    wwn_len = np.linalg.norm(weld_wnorm, axis=1, keepdims=True)
    fallback_n = np.zeros((n_weld, 3), dtype=np.float32)
    fallback_n[loop_weld_id] = poly_wn[loop_poly_idx]
    fb_len = np.linalg.norm(fallback_n, axis=1, keepdims=True)
    fallback_n = np.where(fb_len > 1e-8, fallback_n / np.maximum(fb_len, 1e-8), np.array([[0.0, 0.0, 1.0]], dtype=np.float32))
    weld_wnorm = np.where(wwn_len > 1e-7, weld_wnorm / np.maximum(wwn_len, 1e-7), fallback_n)

    all_loops = np.arange(n_loops, dtype=np.int32)
    next_loops = all_loops + 1
    next_loops[p_starts + p_totals - 1] = p_starts

    hu = loop_weld_id
    hv = loop_weld_id[next_loops]
    non_deg = hu != hv
    hu = hu[non_deg]
    hv = hv[non_deg]
    hpoly = loop_poly_idx[non_deg]

    emin = np.minimum(hu, hv)
    emax = np.maximum(hu, hv)

    weld_concave = np.zeros(n_weld, dtype=np.float32)
    weld_convex = np.zeros(n_weld, dtype=np.float32)

    if len(emin) > 0:
        e_order = np.lexsort((emax, emin))
        s_min = emin[e_order]
        s_max = emax[e_order]
        s_poly = hpoly[e_order]

        same_edge = (s_min[1:] == s_min[:-1]) & (s_max[1:] == s_max[:-1])

        uniq_mask = np.concatenate(([True], ~same_edge))
        u_uniq = s_min[uniq_mask]
        v_uniq = s_max[uniq_mask]

        edge_vecs = weld_wpos[v_uniq] - weld_wpos[u_uniq]
        edge_lens = np.linalg.norm(edge_vecs, axis=1)
        w_uniq = 1.0 / np.sqrt(edge_lens + 0.15 * max(med_elen, 1e-3))

        weld_edge_u = np.concatenate((u_uniq, v_uniq)).astype(np.int32)
        weld_edge_v = np.concatenate((v_uniq, u_uniq)).astype(np.int32)
        weld_edge_w = np.concatenate((w_uniq, w_uniq)).astype(np.float32)

        weld_wdeg = np.zeros(n_weld, dtype=np.float32)
        np.add.at(weld_wdeg, weld_edge_u, weld_edge_w)
        weld_wdeg = np.maximum(weld_wdeg, 1e-6)

        if np.any(same_edge):
            p1 = s_poly[:-1][same_edge]
            p2 = s_poly[1:][same_edge]
            diff_poly = p1 != p2
            if np.any(diff_poly):
                p1 = p1[diff_poly]
                p2 = p2[diff_poly]
                eu = s_min[:-1][same_edge][diff_poly]
                ev_idx = s_max[:-1][same_edge][diff_poly]

                n1 = poly_wn[p1]
                n2 = poly_wn[p2]
                dots = np.clip(np.sum(n1 * n2, axis=1), -1.0, 1.0)
                angles = np.arccos(dots)

                dc = poly_wc[p2] - poly_wc[p1]
                dc_len = np.linalg.norm(dc, axis=1, keepdims=True)
                dc_dir = np.where(dc_len > 1e-7, dc / np.maximum(dc_len, 1e-7), 0.0)

                orient = np.sum((n1 - n2) * dc_dir, axis=1)
                strength = np.clip((angles / (0.55 * math.pi)) ** 0.85, 0.0, 1.0)

                cc_str = np.where((angles > 1e-3) & (orient > 1e-4), strength, 0.0).astype(np.float32)
                cv_str = np.where((angles > 1e-3) & (orient < -1e-4), strength, 0.0).astype(np.float32)

                v_deg_cnt = np.zeros(n_weld, dtype=np.float32)
                np.add.at(v_deg_cnt, eu, 1.0)
                np.add.at(v_deg_cnt, ev_idx, 1.0)

                np.add.at(weld_concave, eu, cc_str)
                np.add.at(weld_concave, ev_idx, cc_str)
                np.add.at(weld_convex, eu, cv_str)
                np.add.at(weld_convex, ev_idx, cv_str)

                norm_div = np.maximum(v_deg_cnt * 0.45, 1.0)
                weld_concave = np.clip(weld_concave / norm_div, 0.0, 1.0)
                weld_convex = np.clip(weld_convex / norm_div, 0.0, 1.0)

                weld_concave = smooth_welded_scalar(
                    weld_concave, weld_edge_u, weld_edge_v, weld_edge_w, weld_wdeg, iterations=3, blend=0.50
                )
                weld_convex = smooth_welded_scalar(
                    weld_convex, weld_edge_u, weld_edge_v, weld_edge_w, weld_wdeg, iterations=3, blend=0.50
                )
    else:
        weld_edge_u = np.zeros(0, dtype=np.int32)
        weld_edge_v = np.zeros(0, dtype=np.int32)
        weld_edge_w = np.zeros(0, dtype=np.float32)
        weld_wdeg = np.ones(n_weld, dtype=np.float32)

    return {
        "n_weld": n_weld,
        "loop_weld_id": loop_weld_id,
        "loop_poly_area": loop_poly_area,
        "weld_wpos": weld_wpos,
        "weld_wnorm": weld_wnorm,
        "weld_lpos_norm": weld_lpos_norm,
        "weld_lpos_metric": weld_lpos_metric,
        "weld_concave": weld_concave,
        "weld_convex": weld_convex,
        "weld_edge_u": weld_edge_u,
        "weld_edge_v": weld_edge_v,
        "weld_edge_w": weld_edge_w,
        "weld_wdeg": weld_wdeg,
        "median_edge_len": med_elen,
    }


def consolidate_loop_to_welded(loop_vals, loop_weld_id, loop_poly_area, n_weld):
    if n_weld == 0 or len(loop_vals) == 0:
        return np.zeros(n_weld, dtype=np.float32)
    w_sum = np.zeros(n_weld, dtype=np.float32)
    w_tot = np.zeros(n_weld, dtype=np.float32)
    np.add.at(w_sum, loop_weld_id, loop_vals * loop_poly_area)
    np.add.at(w_tot, loop_weld_id, loop_poly_area)
    return (w_sum / np.maximum(w_tot, 1e-8)).astype(np.float32)


def smooth_welded_scalar(weld_vals, edge_u, edge_v, edge_w, wdeg, iterations=3, blend=0.55):
    steps = int(max(0, iterations))
    if steps == 0 or len(weld_vals) == 0 or len(edge_u) == 0:
        return weld_vals

    cur = weld_vals.astype(np.float32, copy=True)
    n = len(cur)
    keep = 1.0 - float(blend)
    mix = float(blend)

    for _ in range(steps):
        acc = np.zeros(n, dtype=np.float32)
        np.add.at(acc, edge_u, cur[edge_v] * edge_w)
        cur = keep * cur + mix * (acc / wdeg)
    return cur


def _hash3d_np(ix, iy, iz, seed):
    s_u32 = np.uint32((int(seed) * 2654435761 + 1442695041) & 0xFFFFFFFF)
    with np.errstate(over='ignore'):
        h = (
            ix * np.uint32(374761393)
            + iy * np.uint32(668265263)
            + iz * np.uint32(2246822519)
            + s_u32
        )
        h = (h ^ (h >> np.uint32(13))) * np.uint32(1274126177)
        h = h ^ (h >> np.uint32(16))
    return h.astype(np.float32) * np.float32(1.0 / 4294967295.0)


def _value_noise_3d_np(pts, seed):
    fl = np.floor(pts)
    fx = pts[:, 0] - fl[:, 0]
    fy = pts[:, 1] - fl[:, 1]
    fz = pts[:, 2] - fl[:, 2]

    ux = fx * fx * fx * (fx * (fx * 6.0 - 15.0) + 10.0)
    uy = fy * fy * fy * (fy * (fy * 6.0 - 15.0) + 10.0)
    uz = fz * fz * fz * (fz * (fz * 6.0 - 15.0) + 10.0)

    ix = fl[:, 0].astype(np.int64).astype(np.uint32)
    iy = fl[:, 1].astype(np.int64).astype(np.uint32)
    iz = fl[:, 2].astype(np.int64).astype(np.uint32)
    one = np.uint32(1)

    c000 = _hash3d_np(ix, iy, iz, seed)
    c100 = _hash3d_np(ix + one, iy, iz, seed)
    c010 = _hash3d_np(ix, iy + one, iz, seed)
    c110 = _hash3d_np(ix + one, iy + one, iz, seed)
    c001 = _hash3d_np(ix, iy, iz + one, seed)
    c101 = _hash3d_np(ix + one, iy, iz + one, seed)
    c011 = _hash3d_np(ix, iy + one, iz + one, seed)
    c111 = _hash3d_np(ix + one, iy + one, iz + one, seed)

    x00 = c000 + ux * (c100 - c000)
    x10 = c010 + ux * (c110 - c010)
    x01 = c001 + ux * (c101 - c001)
    x11 = c011 + ux * (c111 - c011)

    y0 = x00 + uy * (x10 - x00)
    y1 = x01 + uy * (x11 - x01)
    return y0 + uz * (y1 - y0)


def eval_3d_fbm_noise_np(coords_metric, cell_size_m=2.0, octaves=3, seed=42):
    if len(coords_metric) == 0:
        return np.zeros(0, dtype=np.float32)

    freq = 1.0 / max(float(cell_size_m), 0.05)
    total = np.zeros(len(coords_metric), dtype=np.float32)
    amp = 1.0
    amp_sum = 0.0

    for oct_idx in range(max(1, int(octaves))):
        p = coords_metric * (freq * (2.07 ** oct_idx))
        total += amp * _value_noise_3d_np(p, seed + oct_idx * 97)
        amp_sum += amp
        amp *= 0.5

    n = total / max(amp_sum, 1e-6)
    return np.clip((n - 0.5) * 1.85 + 0.5, 0.0, 1.0)


def _build_cosine_hemisphere_dirs(num_samples):
    n = max(4, int(num_samples))
    golden_angle = math.pi * (3.0 - math.sqrt(5.0))
    dirs = []
    for i in range(n):
        u = (i + 0.5) / n
        r = math.sqrt(u)
        z = math.sqrt(max(0.0, 1.0 - u))
        theta = i * golden_angle
        dirs.append((r * math.cos(theta), r * math.sin(theta), z))
    return dirs


def _build_combined_world_bvh(context, occluder_objs):
    depsgraph = context.evaluated_depsgraph_get()
    all_verts = []
    all_tris = []
    v_offset = 0

    for obj in occluder_objs:
        if obj is None or obj.type != 'MESH':
            continue
        try:
            eval_obj = obj.evaluated_get(depsgraph)
            me = eval_obj.to_mesh()
        except Exception:
            me = None
        if me is None:
            continue

        try:
            n_v = len(me.vertices)
            if n_v == 0:
                continue
            me.calc_loop_triangles()
            n_t = len(me.loop_triangles)
            if n_t == 0:
                continue

            v_arr = np.empty(n_v * 3, dtype=np.float32)
            me.vertices.foreach_get("co", v_arr)
            v_arr = v_arr.reshape((n_v, 3))

            mw = np.array(eval_obj.matrix_world, dtype=np.float32)
            w_arr = v_arr @ mw[:3, :3].T + mw[:3, 3][None, :]
            all_verts.extend(w_arr.tolist())

            t_arr = np.empty(n_t * 3, dtype=np.int32)
            me.loop_triangles.foreach_get("vertices", t_arr)
            if v_offset > 0:
                t_arr += v_offset
            all_tris.extend(t_arr.reshape((n_t, 3)).tolist())
            v_offset += n_v
        finally:
            try:
                eval_obj.to_mesh_clear()
            except Exception:
                pass

    if not all_verts or not all_tris:
        return None
    return BVHTree.FromPolygons(all_verts, all_tris, all_triangles=True)


def bake_raw_occlusion_bvh(
    context,
    target_objs,
    occluder_objs,
    feats_map,
    ao_distance=20.0,
    dirt_distance=6.0,
    samples=24,
    scope='SMART_SCENE',
    sel_masks=None,
):
    max_dist = max(float(ao_distance), float(dirt_distance), 0.05)
    inv_ao_d = 1.0 / max(float(ao_distance), 0.02)
    inv_tight_d = 1.0 / max(float(dirt_distance), 0.01)

    hemi_dirs = _build_cosine_hemisphere_dirs(samples)
    n_rays = float(len(hemi_dirs))

    shared_bvh = None
    if scope != 'SELF_ONLY':
        shared_bvh = _build_combined_world_bvh(context, occluder_objs)

    results = {}

    for obj in target_objs:
        mesh = obj.data
        n_loops = len(mesh.loops)
        feats = feats_map[mesh.name]
        n_weld = feats["n_weld"]
        if n_loops == 0 or n_weld == 0:
            results[mesh.name] = (np.ones(0, dtype=np.float32), np.ones(0, dtype=np.float32))
            continue

        bvh = shared_bvh if scope != 'SELF_ONLY' else _build_combined_world_bvh(context, [obj])
        if bvh is None:
            results[mesh.name] = (
                np.ones(n_loops, dtype=np.float32),
                np.ones(n_loops, dtype=np.float32),
            )
            continue

        weld_wpos = feats["weld_wpos"]
        weld_wnorm = feats["weld_wnorm"]
        loop_weld_id = feats["loop_weld_id"]
        med_elen = feats["median_edge_len"]

        eps_n = max(1e-3, min(med_elen * 0.015, float(ao_distance) * 0.002))
        origins = weld_wpos + weld_wnorm * eps_n

        weld_ao = np.ones(n_weld, dtype=np.float32)
        weld_tight = np.ones(n_weld, dtype=np.float32)

        mask = sel_masks.get(mesh.name) if sel_masks else None
        if mask is not None:
            active_weld_ids = np.unique(loop_weld_id[mask])
        else:
            active_weld_ids = np.arange(n_weld, dtype=np.int32)

        ray_cast = bvh.ray_cast
        orig_list = origins.tolist()
        wn_list = weld_wnorm.tolist()

        for wid in active_weld_ids.tolist():
            ox, oy, oz = orig_list[wid]
            nx, ny, nz = wn_list[wid]

            if nz >= 0.0:
                a = 1.0 / (1.0 + nz)
                b = -nx * ny * a
                tx, ty, tz = 1.0 - nx * nx * a, b, -nx
                bx, by, bz = b, 1.0 - ny * ny * a, -ny
            else:
                a = 1.0 / (1.0 - nz)
                b = nx * ny * a
                tx, ty, tz = 1.0 - nx * nx * a, b, nx
                bx, by, bz = b, 1.0 - ny * ny * a, ny

            orig_vec = Vector((ox, oy, oz))
            occ_ao = 0.0
            occ_tight = 0.0

            for dx, dy, dz in hemi_dirs:
                rx = tx * dx + bx * dy + nx * dz
                ry = ty * dx + by * dy + ny * dz
                rz = tz * dx + bz * dy + nz * dz
                hit_loc, _, _, hit_dist = ray_cast(orig_vec, (rx, ry, rz), max_dist)
                if hit_loc is not None and hit_dist is not None:
                    if hit_dist < ao_distance:
                        f_ao = 1.0 - hit_dist * inv_ao_d
                        occ_ao += f_ao ** 0.65
                    if hit_dist < dirt_distance:
                        f_dt = 1.0 - hit_dist * inv_tight_d
                        occ_tight += f_dt ** 0.85

            weld_ao[wid] = max(0.0, min(1.0, 1.0 - (occ_ao / n_rays)))
            weld_tight[wid] = max(0.0, min(1.0, 1.0 - (occ_tight / n_rays)))

        results[mesh.name] = (weld_ao[loop_weld_id], weld_tight[loop_weld_id])

    return results


def _configure_cycles_device(scene, device_pref='AUTO'):
    if device_pref == 'CPU':
        scene.cycles.device = 'CPU'
        return

    has_gpu = False
    try:
        cyc_addon = bpy.context.preferences.addons.get("cycles")
        if cyc_addon is not None:
            cprefs = cyc_addon.preferences
            if getattr(cprefs, "compute_device_type", "NONE") not in {"NONE", ""}:
                for dev in getattr(cprefs, "devices", []):
                    if getattr(dev, "use", False) and getattr(dev, "type", "CPU") != "CPU":
                        has_gpu = True
                        break
    except Exception:
        has_gpu = False

    if device_pref == 'GPU' or (device_pref == 'AUTO' and has_gpu):
        scene.cycles.device = 'GPU'
    else:
        scene.cycles.device = 'CPU'


def bake_raw_occlusion_cycles(
    context,
    target_objs,
    occluder_objs,
    ao_distance=20.0,
    dirt_distance=6.0,
    samples=32,
    scope='SMART_SCENE',
    device_pref='AUTO',
    seamless_normals=True,
    need_ao=True,
    need_dirt=False,
):
    scene = context.scene
    view_layer = context.view_layer

    prev_engine = scene.render.engine
    prev_bake_target = scene.render.bake.target
    prev_cycles_device = getattr(scene.cycles, "device", "CPU")
    prev_cycles_samples = getattr(scene.cycles, "samples", 32)
    prev_use_adaptive = getattr(scene.cycles, "use_adaptive_sampling", True)

    prev_world = scene.world
    temp_world = None
    if scene.world is None:
        temp_world = bpy.data.worlds.new("_X4_AOGen_TempWorld")
        scene.world = temp_world

    prev_world_dist = scene.world.light_settings.distance
    prev_world_ao_fac = scene.world.light_settings.ao_factor

    prev_active_obj = view_layer.objects.active
    prev_selected = [o for o in view_layer.objects if o.select_get()]
    prev_obj_vis = {
        o: (o.hide_render, o.hide_viewport, o.hide_get())
        for o in scene.objects
    }
    prev_col_hide_render = {
        col: col.hide_render
        for col in bpy.data.collections
    }

    TMP_ATTR = "_x4_aogen_bake_tmp"
    prev_mesh_state = {}
    results = {}

    try:
        scene.render.engine = 'CYCLES'
        _configure_cycles_device(scene, device_pref=device_pref)
        scene.cycles.samples = max(4, int(samples))
        if hasattr(scene.cycles, "use_adaptive_sampling"):
            scene.cycles.use_adaptive_sampling = True
        scene.render.bake.target = 'VERTEX_COLORS'
        scene.world.light_settings.ao_factor = 1.0

        active_set = set(target_objs) | set(occluder_objs)
        for obj in active_set:
            for col in getattr(obj, "users_collection", ()):
                if col is not None:
                    col.hide_render = False

        for obj in target_objs:
            me = obj.data
            prev_act = me.color_attributes.active_color.name if me.color_attributes.active_color else None
            prev_ren = getattr(me.color_attributes, "render_color_index", 0)
            prev_as = getattr(me, "use_auto_smooth", False)
            n_p = len(me.polygons)
            prev_poly_smooth = np.empty(n_p, dtype=bool)
            if n_p > 0:
                me.polygons.foreach_get("use_smooth", prev_poly_smooth)

            has_auto_smooth = hasattr(me, "use_auto_smooth")
            prev_edge_sharp = None
            prev_custom_normals = None
            if seamless_normals and not has_auto_smooth:
                n_e = len(me.edges)
                if n_e > 0:
                    prev_edge_sharp = np.empty(n_e, dtype=bool)
                    me.edges.foreach_get("use_edge_sharp", prev_edge_sharp)
                if getattr(me, "has_custom_normals", False) and hasattr(me, "corner_normals") and len(me.loops) > 0:
                    prev_custom_normals = [tuple(cn.vector) for cn in me.corner_normals]

            prev_mesh_state[me] = (prev_act, prev_ren, prev_as, prev_poly_smooth, prev_edge_sharp, prev_custom_normals)

            if seamless_normals:
                if has_auto_smooth:
                    me.use_auto_smooth = False
                else:
                    if prev_edge_sharp is not None and np.any(prev_edge_sharp):
                        me.edges.foreach_set("use_edge_sharp", np.zeros(len(me.edges), dtype=bool))
                    if prev_custom_normals is not None and len(me.vertices) > 0:
                        me.normals_split_custom_set_from_vertices([(0.0, 0.0, 0.0)] * len(me.vertices))
                if n_p > 0 and not np.all(prev_poly_smooth):
                    me.polygons.foreach_set("use_smooth", np.ones(n_p, dtype=bool))
                me.update()

            old_tmp = me.color_attributes.get(TMP_ATTR)
            if old_tmp is not None:
                me.color_attributes.remove(old_tmp)
            ca_tmp = me.color_attributes.new(name=TMP_ATTR, type='FLOAT_COLOR', domain='CORNER')
            me.color_attributes.active_color = ca_tmp

            obj.hide_viewport = False
            obj.hide_set(False)
            obj.hide_render = False

        def _run_pass(dist_val, pass_samples):
            scene.world.light_settings.distance = max(0.01, float(dist_val))
            scene.cycles.samples = max(4, int(pass_samples))
            out_map = {}

            if scope == 'SELF_ONLY':
                for obj in scene.objects:
                    obj.hide_render = True
                    obj.select_set(False)

                for t_obj in target_objs:
                    me = t_obj.data
                    n_loops = len(me.loops)
                    if n_loops == 0:
                        out_map[me.name] = np.ones(0, dtype=np.float32)
                        continue
                    me.color_attributes.active_color = me.color_attributes[TMP_ATTR]
                    t_obj.hide_render = False
                    t_obj.select_set(True)
                    view_layer.objects.active = t_obj

                    bpy.ops.object.bake(type='AO')

                    flat = np.empty(n_loops * 4, dtype=np.float32)
                    me.color_attributes[TMP_ATTR].data.foreach_get("color", flat)
                    out_map[me.name] = np.clip(flat.reshape((n_loops, 4))[:, 0], 0.0, 1.0).copy()

                    t_obj.select_set(False)
                    t_obj.hide_render = True
            else:
                occ_set = set(occluder_objs) | set(target_objs)
                for obj in scene.objects:
                    obj.hide_render = (obj not in occ_set)
                    obj.select_set(False)

                valid_targets = [o for o in target_objs if len(o.data.loops) > 0]
                if valid_targets:
                    for t_obj in valid_targets:
                        t_obj.data.color_attributes.active_color = t_obj.data.color_attributes[TMP_ATTR]
                        t_obj.select_set(True)
                    view_layer.objects.active = valid_targets[0]

                    bpy.ops.object.bake(type='AO')

                for t_obj in target_objs:
                    me = t_obj.data
                    n_loops = len(me.loops)
                    if n_loops == 0:
                        out_map[me.name] = np.ones(0, dtype=np.float32)
                        continue
                    flat = np.empty(n_loops * 4, dtype=np.float32)
                    me.color_attributes[TMP_ATTR].data.foreach_get("color", flat)
                    out_map[me.name] = np.clip(flat.reshape((n_loops, 4))[:, 0], 0.0, 1.0).copy()

            return out_map

        ao_map = _run_pass(ao_distance, samples) if need_ao else {}
        dirt_samples = max(8, int(round(samples * 0.65)))
        tight_map = _run_pass(dirt_distance, dirt_samples) if need_dirt else {}

        for t_obj in target_objs:
            mname = t_obj.data.name
            n_l = len(t_obj.data.loops)
            r_ao = ao_map.get(mname) if need_ao else None
            r_dt = tight_map.get(mname) if need_dirt else None
            if need_ao and r_ao is None:
                r_ao = np.ones(n_l, dtype=np.float32)
            if need_dirt and r_dt is None:
                r_dt = np.ones(n_l, dtype=np.float32)
            results[mname] = (r_ao, r_dt)

    finally:
        for me, (prev_act, prev_ren, prev_as, prev_poly_smooth, prev_edge_sharp, prev_custom_normals) in prev_mesh_state.items():
            tmp_ca = me.color_attributes.get(TMP_ATTR)
            if tmp_ca is not None:
                me.color_attributes.remove(tmp_ca)
            if len(prev_poly_smooth) == len(me.polygons) and not np.all(prev_poly_smooth):
                me.polygons.foreach_set("use_smooth", prev_poly_smooth)
            if hasattr(me, "use_auto_smooth"):
                me.use_auto_smooth = prev_as
            else:
                if prev_edge_sharp is not None and len(prev_edge_sharp) == len(me.edges):
                    me.edges.foreach_set("use_edge_sharp", prev_edge_sharp)
                if prev_custom_normals is not None and len(prev_custom_normals) == len(me.loops):
                    me.normals_split_custom_set(prev_custom_normals)
            if prev_act and prev_act in me.color_attributes:
                me.color_attributes.active_color = me.color_attributes[prev_act]
            try:
                if 0 <= prev_ren < len(me.color_attributes):
                    me.color_attributes.render_color_index = prev_ren
            except Exception:
                pass
            me.update()

        for col, hr in prev_col_hide_render.items():
            try:
                col.hide_render = hr
            except Exception:
                pass

        for obj, (hr, hv, hg) in prev_obj_vis.items():
            try:
                obj.hide_render = hr
                obj.hide_viewport = hv
                obj.hide_set(hg)
                obj.select_set(False)
            except Exception:
                pass

        for obj in prev_selected:
            try:
                obj.select_set(True)
            except Exception:
                pass
        try:
            view_layer.objects.active = prev_active_obj
        except Exception:
            pass

        if scene.world is not None:
            scene.world.light_settings.distance = prev_world_dist
            scene.world.light_settings.ao_factor = prev_world_ao_fac
        if temp_world is not None:
            scene.world = prev_world
            bpy.data.worlds.remove(temp_world)

        scene.cycles.device = prev_cycles_device
        scene.cycles.samples = prev_cycles_samples
        if hasattr(scene.cycles, "use_adaptive_sampling"):
            scene.cycles.use_adaptive_sampling = prev_use_adaptive
        scene.render.bake.target = prev_bake_target
        scene.render.engine = prev_engine

    return results


def synthesize_ao_srgb(cache_entry, params, orig_srgb=None):
    raw_ao_loop = cache_entry.get("raw_ao_loop")
    if raw_ao_loop is None or len(raw_ao_loop) == 0:
        return np.ones(0, dtype=np.float32)

    seamless = bool(params.get("seamless_transitions", True))
    loop_weld_id = cache_entry["loop_weld_id"]
    cav_boost = max(0.0, min(1.5, float(params.get("ao_cavity_boost", 0.12))))
    smooth_steps = int(params.get("ao_smooth_steps", 3))

    if seamless and cache_entry["n_weld"] > 0:
        weld_ao_lin = cache_entry.get("raw_ao_weld")
        if weld_ao_lin is None:
            weld_ao_lin = consolidate_loop_to_welded(
                raw_ao_loop, loop_weld_id, cache_entry["loop_poly_area"], cache_entry["n_weld"]
            )

        if cav_boost > 1e-4:
            weld_ao_lin = weld_ao_lin * np.clip(1.0 - cav_boost * cache_entry["weld_concave"], 0.0, 1.0)
        else:
            weld_ao_lin = weld_ao_lin.copy()

        if smooth_steps > 0:
            weld_ao_lin = smooth_welded_scalar(
                weld_ao_lin,
                cache_entry["weld_edge_u"],
                cache_entry["weld_edge_v"],
                cache_entry["weld_edge_w"],
                cache_entry["weld_wdeg"],
                iterations=smooth_steps,
                blend=0.55,
            )

        combined_lin = weld_ao_lin[loop_weld_id]
    else:
        concave_loop = cache_entry["weld_concave"][loop_weld_id]
        combined_lin = raw_ao_loop * np.clip(1.0 - cav_boost * concave_loop, 0.0, 1.0)

    ao_srgb = linear_to_srgb_np(combined_lin)

    white_clip = max(0.25, min(1.0, float(params.get("ao_white_clip", 0.99))))
    if white_clip < 0.999:
        ao_srgb = np.clip(ao_srgb / white_clip, 0.0, 1.0)

    gamma = max(0.2, min(4.0, float(params.get("ao_gamma", 1.00))))
    if abs(gamma - 1.0) > 1e-3:
        ao_srgb = np.power(np.clip(ao_srgb, 0.0, 1.0), gamma)

    min_floor = max(0.0, min(0.95, float(params.get("ao_min_floor", 0.02))))
    if min_floor > 1e-4:
        ao_srgb = min_floor + (1.0 - min_floor) * ao_srgb

    strength = max(0.0, min(2.0, float(params.get("ao_strength", 100.0)) / 100.0))
    ao_srgb = np.clip(1.0 - strength * (1.0 - ao_srgb), 0.0, 1.0)

    blend_mode = params.get("ao_blend_mode", 'REPLACE')
    if orig_srgb is not None and len(orig_srgb) == len(ao_srgb):
        if blend_mode == 'MULTIPLY':
            ao_srgb = np.clip(orig_srgb * ao_srgb, 0.0, 1.0)
        elif blend_mode == 'DARKEN':
            ao_srgb = np.minimum(orig_srgb, ao_srgb)

    return ao_srgb.astype(np.float32)


def synthesize_dirt_srgb(cache_entry, params, orig_srgb=None):
    raw_tight_loop = cache_entry.get("raw_tight_loop")
    if raw_tight_loop is None:
        raw_tight_loop = cache_entry.get("raw_ao_loop")
    if raw_tight_loop is None or len(raw_tight_loop) == 0:
        return np.zeros(0, dtype=np.float32)

    n_weld = cache_entry["n_weld"]
    if n_weld == 0:
        return np.zeros(0, dtype=np.float32)

    loop_weld_id = cache_entry["loop_weld_id"]

    weld_tight_lin = cache_entry.get("raw_tight_weld")
    if weld_tight_lin is None:
        weld_tight_lin = consolidate_loop_to_welded(
            raw_tight_loop, loop_weld_id, cache_entry["loop_poly_area"], n_weld
        )

    weld_macro_lin = cache_entry.get("raw_ao_weld")
    if weld_macro_lin is None and cache_entry.get("raw_ao_loop") is not None:
        weld_macro_lin = consolidate_loop_to_welded(
            cache_entry["raw_ao_loop"], loop_weld_id, cache_entry["loop_poly_area"], n_weld
        )

    tight_occ = np.clip(1.0 - weld_tight_lin, 0.0, 1.0)
    if weld_macro_lin is not None:
        macro_occ = np.clip(1.0 - weld_macro_lin, 0.0, 1.0)
        pocket_lin = 0.70 * tight_occ + 0.30 * macro_occ
    else:
        pocket_lin = tight_occ

    concave = cache_entry["weld_concave"]
    convex = cache_entry["weld_convex"]
    wn = cache_entry["weld_wnorm"]
    lpos_norm = cache_entry["weld_lpos_norm"]
    lpos_metric = cache_entry["weld_lpos_metric"]

    cav_weight = max(0.0, min(1.0, float(params.get("dirt_cavity_weight", 0.40))))
    grime_lin = (1.0 - cav_weight * 0.45) * pocket_lin + (cav_weight * 0.75) * concave

    edge_wipe = float(params.get("dirt_edge_wipe", 0.35))
    if edge_wipe >= 0.0:
        grime_lin = grime_lin * np.clip(1.0 - edge_wipe * convex, 0.0, 1.0)
    else:
        grime_lin = grime_lin + (-edge_wipe) * 0.55 * convex

    underside_bias = float(params.get("dirt_underside_bias", 0.12))
    if abs(underside_bias) > 1e-4:
        down_fac = 0.65 * np.clip(-wn[:, 2], 0.0, 1.0) + 0.35 * (1.0 - lpos_norm[:, 2])
        grime_lin = grime_lin + underside_bias * 0.35 * down_fac * (0.25 + 0.75 * grime_lin)

    aft_bias = float(params.get("dirt_aft_bias", 0.12))
    if abs(aft_bias) > 1e-4:
        aft_fac = np.power(np.clip(1.0 - lpos_norm[:, 1], 0.0, 1.0), 1.4)
        grime_lin = grime_lin + aft_bias * 0.35 * aft_fac * (0.25 + 0.75 * grime_lin)

    noise_amt = max(0.0, min(1.0, float(params.get("dirt_noise_amount", 0.30))))
    if noise_amt > 1e-4:
        noise_scale = max(0.05, float(params.get("dirt_noise_scale", 5.0)))
        noise_seed = int(params.get("dirt_noise_seed", 42))
        fbm = eval_3d_fbm_noise_np(lpos_metric, cell_size_m=noise_scale, octaves=3, seed=noise_seed)
        modulator = (1.0 - 0.60 * noise_amt) + (1.20 * noise_amt) * fbm
        grime_lin = grime_lin * modulator + (0.14 * noise_amt) * (fbm - 0.45) * np.clip(grime_lin * 2.5, 0.0, 1.0)

    threshold = max(0.0, min(0.85, float(params.get("dirt_threshold", 0.08))))
    if threshold > 1e-4:
        grime_lin = np.clip((grime_lin - threshold) / max(1.0 - threshold, 0.05), 0.0, 1.0)
    else:
        grime_lin = np.clip(grime_lin, 0.0, 1.0)

    smooth_steps = int(params.get("dirt_smooth_steps", 3))
    if smooth_steps > 0:
        grime_lin = smooth_welded_scalar(
            grime_lin,
            cache_entry["weld_edge_u"],
            cache_entry["weld_edge_v"],
            cache_entry["weld_edge_w"],
            cache_entry["weld_wdeg"],
            iterations=smooth_steps,
            blend=0.55,
        )

    contrast = max(0.25, min(4.0, float(params.get("dirt_contrast", 1.05))))
    if abs(contrast - 1.0) > 1e-3:
        grime_lin = np.power(np.clip(grime_lin, 0.0, 1.0), contrast)

    strength = max(0.0, min(2.0, float(params.get("dirt_strength", 100.0)) / 100.0))
    grime_lin = np.clip(grime_lin * strength, 0.0, 1.0)

    max_cap = max(0.05, min(1.0, float(params.get("dirt_max_cap", 0.96))))
    dirt_weld_srgb = np.clip(linear_to_srgb_np(grime_lin), 0.0, max_cap)
    dirt_srgb = dirt_weld_srgb[loop_weld_id]

    blend_mode = params.get("dirt_blend_mode", 'REPLACE')
    if orig_srgb is not None and len(orig_srgb) == len(dirt_srgb):
        if blend_mode == 'MAX':
            dirt_srgb = np.maximum(orig_srgb, dirt_srgb)
        elif blend_mode == 'ADD':
            dirt_srgb = np.clip(orig_srgb + dirt_srgb, 0.0, 1.0)
        elif blend_mode == 'MULTIPLY':
            dirt_srgb = np.clip(orig_srgb * dirt_srgb, 0.0, 1.0)

    return dirt_srgb.astype(np.float32)


def extract_scene_params(scene, target_objs=None):
    use_auto_dist = bool(getattr(scene, "x4_aogen_auto_scale", True))
    if use_auto_dist and target_objs:
        ao_dist = ao_occluders.estimate_auto_ao_distance(target_objs)
        noise_scale = ao_occluders.estimate_auto_noise_scale(target_objs)
    else:
        ao_dist = float(scene.x4_aogen_distance)
        noise_scale = float(scene.x4_aogen_dirt_noise_scale)

    dirt_ratio = float(scene.x4_aogen_dirt_radius_ratio)
    dirt_dist = max(0.03, ao_dist * dirt_ratio)

    view_mode = getattr(scene, "x4_aogen_view_mode", 'SHADER')
    if view_mode == 'AO':
        target_channels = 'AO'
    elif view_mode == 'DIRT':
        target_channels = 'DIRT'
    else:
        target_channels = 'BOTH'

    return {
        "target_channels": target_channels,
        "engine": scene.x4_aogen_engine,
        "cycles_device": scene.x4_aogen_cycles_device,
        "samples": int(scene.x4_aogen_samples),
        "auto_scale": use_auto_dist,
        "ao_distance": ao_dist,
        "dirt_distance": dirt_dist,
        "occluder_scope": scene.x4_aogen_occluder_scope,
        "ignore_x4_helpers": True,
        "ignore_glass_fx": True,
        "seamless_transitions": bool(scene.x4_aogen_seamless_transitions),
        "edit_selected_only": bool(scene.x4_aogen_edit_selected_only),
        "ao_strength": float(scene.x4_aogen_ao_strength),
        "ao_gamma": float(scene.x4_aogen_ao_gamma),
        "ao_min_floor": float(scene.x4_aogen_ao_min_floor),
        "ao_white_clip": float(scene.x4_aogen_ao_white_clip),
        "ao_cavity_boost": float(scene.x4_aogen_ao_cavity_boost),
        "ao_smooth_steps": int(scene.x4_aogen_ao_smooth_steps),
        "ao_blend_mode": scene.x4_aogen_ao_blend_mode,
        "dirt_strength": float(scene.x4_aogen_dirt_strength),
        "dirt_threshold": float(scene.x4_aogen_dirt_threshold),
        "dirt_cavity_weight": float(scene.x4_aogen_dirt_cavity_weight),
        "dirt_edge_wipe": float(scene.x4_aogen_dirt_edge_wipe),
        "dirt_noise_amount": float(scene.x4_aogen_dirt_noise_amount),
        "dirt_noise_scale": noise_scale,
        "dirt_noise_seed": int(scene.x4_aogen_dirt_noise_seed),
        "dirt_underside_bias": float(scene.x4_aogen_dirt_underside_bias),
        "dirt_aft_bias": float(scene.x4_aogen_dirt_aft_bias),
        "dirt_contrast": float(scene.x4_aogen_dirt_contrast),
        "dirt_max_cap": float(scene.x4_aogen_dirt_max_cap),
        "dirt_smooth_steps": int(scene.x4_aogen_dirt_smooth_steps),
        "dirt_blend_mode": scene.x4_aogen_dirt_blend_mode,
    }


def make_ray_signature(params, for_channel='BOTH'):
    need_dirt = for_channel in {'DIRT', 'BOTH'}
    return (
        params["engine"],
        params["cycles_device"] if params["engine"] == 'CYCLES' else 'BVH',
        params["samples"],
        round(params["ao_distance"], 3),
        round(params["dirt_distance"], 3) if need_dirt else 0.0,
        params["occluder_scope"],
        params["seamless_transitions"],
    )


def apply_cached_shaping_to_targets(context, target_objs=None, in_edit_mode=None, commit=False):
    if target_objs is None or in_edit_mode is None:
        target_objs, in_edit_mode = ao_occluders.get_target_mesh_objects(context)
    if not target_objs:
        return 0, "No Mesh object selected."

    params = extract_scene_params(context.scene, target_objs=target_objs)
    target_ch = params["target_channels"]
    do_ao = target_ch in {'AO', 'BOTH'}
    do_dirt = target_ch in {'DIRT', 'BOTH'}
    inspect_mode = getattr(context.scene, "x4_aogen_view_mode", 'SHADER')

    updated = 0
    wrote_ao_objs = []

    for obj in target_objs:
        mesh = obj.data
        entry = _BAKE_CACHE.get(mesh.name)
        if entry is None or entry.get("n_loops") != len(mesh.loops):
            continue

        sel_mask = entry.get("sel_mask") if (in_edit_mode and params["edit_selected_only"]) else None

        if do_ao and entry.get("raw_ao_loop") is not None:
            orig_ao = entry.get("orig_ao")
            base_ao = orig_ao if orig_ao is not None else np.ones(len(mesh.loops), dtype=np.float32)
            new_ao = synthesize_ao_srgb(entry, params, orig_srgb=base_ao)
            if sel_mask is not None:
                merged_ao = base_ao.copy()
                merged_ao[sel_mask] = new_ao[sel_mask]
                new_ao = merged_ao

            if in_edit_mode:
                write_bmesh_gray_srgb(mesh, "ao", new_ao, default_init=1.0)
            else:
                write_color_attr_gray_srgb_object_mode(
                    mesh, "ao", new_ao, make_active=(inspect_mode == 'AO')
                )
            wrote_ao_objs.append(obj)

        if do_dirt and (entry.get("raw_tight_loop") is not None or entry.get("raw_ao_loop") is not None):
            orig_dirt = entry.get("orig_dirt")
            base_dirt = orig_dirt if orig_dirt is not None else np.zeros(len(mesh.loops), dtype=np.float32)
            new_dirt = synthesize_dirt_srgb(entry, params, orig_srgb=base_dirt)
            if sel_mask is not None:
                merged_dirt = base_dirt.copy()
                merged_dirt[sel_mask] = new_dirt[sel_mask]
                new_dirt = merged_dirt

            if in_edit_mode:
                write_bmesh_gray_srgb(mesh, "dirt", new_dirt, default_init=0.0)
            else:
                write_color_attr_gray_srgb_object_mode(
                    mesh, "dirt", new_dirt, make_active=(inspect_mode == 'DIRT')
                )

        obj.update_tag()
        if commit:
            if in_edit_mode:
                ao_cur, _ = read_bmesh_gray_srgb_and_selection(mesh, "ao")
                dt_cur, _ = read_bmesh_gray_srgb_and_selection(mesh, "dirt")
            else:
                ao_cur = read_color_attr_gray_srgb(mesh, "ao")
                dt_cur = read_color_attr_gray_srgb(mesh, "dirt")
            entry["orig_ao"] = ao_cur
            entry["orig_dirt"] = dt_cur
            entry["uncommitted"] = False
        else:
            entry["uncommitted"] = True

        updated += 1

    if wrote_ao_objs:
        refresh_x4_material_ao_nodes(wrote_ao_objs)

    _tag_redraw_all(context)
    return updated, ""


def run_full_ao_dirt_generation(context, commit=False):
    t0 = time.perf_counter()
    target_objs, was_edit_mode = ao_occluders.get_target_mesh_objects(context)
    if not target_objs:
        return 0, 0, 0, 0.0, "No editable Mesh object selected."

    params = extract_scene_params(context.scene, target_objs=target_objs)
    target_ch = params["target_channels"]
    need_ao = target_ch in {'AO', 'BOTH'}
    need_dirt = target_ch in {'DIRT', 'BOTH'}

    orig_ao_map = {}
    orig_dirt_map = {}
    had_ao_map = {}
    had_dirt_map = {}
    sel_masks = {}

    if was_edit_mode:
        any_selected = False
        for obj in target_objs:
            me = obj.data
            prev_entry = _BAKE_CACHE.get(me.name)
            cur_ao, smask = read_bmesh_gray_srgb_and_selection(me, "ao")
            cur_dt, _ = read_bmesh_gray_srgb_and_selection(me, "dirt")

            if params["edit_selected_only"]:
                sel_masks[me.name] = smask
                if np.any(smask):
                    any_selected = True
            else:
                any_selected = True

            if prev_entry is not None and prev_entry.get("uncommitted") and prev_entry.get("n_loops") == len(smask):
                orig_ao_map[me.name] = prev_entry.get("orig_ao")
                orig_dirt_map[me.name] = prev_entry.get("orig_dirt")
                had_ao_map[me.name] = prev_entry.get("had_ao", cur_ao is not None)
                had_dirt_map[me.name] = prev_entry.get("had_dirt", cur_dt is not None)
            else:
                orig_ao_map[me.name] = cur_ao
                orig_dirt_map[me.name] = cur_dt
                had_ao_map[me.name] = cur_ao is not None
                had_dirt_map[me.name] = cur_dt is not None

        if params["edit_selected_only"] and not any_selected:
            return 0, 0, 0, 0.0, "No faces or vertices selected in Edit Mode."

        bpy.ops.object.mode_set(mode='OBJECT')

    try:
        if not was_edit_mode:
            for obj in target_objs:
                me = obj.data
                prev_entry = _BAKE_CACHE.get(me.name)
                cur_ao = read_color_attr_gray_srgb(me, "ao")
                cur_dt = read_color_attr_gray_srgb(me, "dirt")
                if prev_entry is not None and prev_entry.get("uncommitted") and prev_entry.get("n_loops") == len(me.loops):
                    orig_ao_map[me.name] = prev_entry.get("orig_ao")
                    orig_dirt_map[me.name] = prev_entry.get("orig_dirt")
                    had_ao_map[me.name] = prev_entry.get("had_ao", cur_ao is not None)
                    had_dirt_map[me.name] = prev_entry.get("had_dirt", cur_dt is not None)
                else:
                    orig_ao_map[me.name] = cur_ao
                    orig_dirt_map[me.name] = cur_dt
                    had_ao_map[me.name] = cur_ao is not None
                    had_dirt_map[me.name] = cur_dt is not None

        if params["auto_scale"]:
            context.scene["x4_aogen_distance"] = params["ao_distance"]
            context.scene["x4_aogen_dirt_noise_scale"] = params["dirt_noise_scale"]

        feats_map = {obj.data.name: build_mesh_welded_features(obj, obj.data) for obj in target_objs}

        occluder_objs, skipped_occ = ao_occluders.resolve_occluder_objects(
            context,
            target_objs,
            scope=params["occluder_scope"],
            ignore_x4_helpers=True,
            ignore_glass_fx=True,
        )

        if params["engine"] == 'CYCLES':
            raw_map = bake_raw_occlusion_cycles(
                context,
                target_objs=target_objs,
                occluder_objs=occluder_objs,
                ao_distance=params["ao_distance"],
                dirt_distance=params["dirt_distance"],
                samples=params["samples"],
                scope=params["occluder_scope"],
                device_pref=params["cycles_device"],
                seamless_normals=params["seamless_transitions"],
                need_ao=need_ao,
                need_dirt=need_dirt,
            )
        else:
            raw_map = bake_raw_occlusion_bvh(
                context,
                target_objs=target_objs,
                occluder_objs=occluder_objs,
                feats_map=feats_map,
                ao_distance=params["ao_distance"],
                dirt_distance=params["dirt_distance"],
                samples=params["samples"],
                scope=params["occluder_scope"],
                sel_masks=sel_masks if (was_edit_mode and params["edit_selected_only"]) else None,
            )

        sig_ao = make_ray_signature(params, for_channel='AO')
        sig_dirt = make_ray_signature(params, for_channel='DIRT')
        total_loops = 0

        for obj in target_objs:
            me = obj.data
            n_loops = len(me.loops)
            if n_loops == 0:
                continue

            feats = feats_map[me.name]
            r_ao_loop, r_tight_loop = raw_map.get(me.name, (None, None))

            old_entry = _BAKE_CACHE.get(me.name)
            prev_sig_ao = None
            prev_sig_dirt = None
            if old_entry is not None and old_entry.get("n_loops") == n_loops:
                prev_sig_ao = old_entry.get("ray_sig_ao")
                prev_sig_dirt = old_entry.get("ray_sig_dirt")
                if r_ao_loop is None:
                    r_ao_loop = old_entry.get("raw_ao_loop")
                if r_tight_loop is None:
                    r_tight_loop = old_entry.get("raw_tight_loop")

            r_ao_weld = (
                consolidate_loop_to_welded(r_ao_loop, feats["loop_weld_id"], feats["loop_poly_area"], feats["n_weld"])
                if r_ao_loop is not None
                else None
            )
            r_tight_weld = (
                consolidate_loop_to_welded(r_tight_loop, feats["loop_weld_id"], feats["loop_poly_area"], feats["n_weld"])
                if r_tight_loop is not None
                else None
            )

            entry = dict(feats)
            entry.update({
                "n_loops": n_loops,
                "ray_sig_ao": sig_ao if need_ao else prev_sig_ao,
                "ray_sig_dirt": sig_dirt if need_dirt else (sig_dirt if r_tight_loop is not None and params["engine"] == 'BVH' else prev_sig_dirt),
                "raw_ao_loop": r_ao_loop,
                "raw_tight_loop": r_tight_loop,
                "raw_ao_weld": r_ao_weld,
                "raw_tight_weld": r_tight_weld,
                "orig_ao": orig_ao_map.get(me.name),
                "orig_dirt": orig_dirt_map.get(me.name),
                "had_ao": had_ao_map.get(me.name, False),
                "had_dirt": had_dirt_map.get(me.name, False),
                "sel_mask": sel_masks.get(me.name),
                "uncommitted": True,
            })
            _BAKE_CACHE[me.name] = entry
            total_loops += n_loops

    finally:
        if was_edit_mode:
            try:
                bpy.ops.object.mode_set(mode='EDIT')
            except Exception:
                pass

    n_updated, err = apply_cached_shaping_to_targets(
        context, target_objs=target_objs, in_edit_mode=was_edit_mode, commit=commit
    )
    elapsed = time.perf_counter() - t0
    return n_updated, total_loops, skipped_occ, elapsed, err


def restore_original_channels(context):
    target_objs, in_edit_mode = ao_occluders.get_target_mesh_objects(context)
    if not target_objs:
        return 0

    restored = 0
    touched_objs = []

    for obj in target_objs:
        me = obj.data
        entry = _BAKE_CACHE.pop(me.name, None)
        if entry is None:
            continue

        orig_ao = entry.get("orig_ao")
        orig_dirt = entry.get("orig_dirt")
        had_ao = entry.get("had_ao", orig_ao is not None)
        had_dirt = entry.get("had_dirt", orig_dirt is not None)

        if in_edit_mode:
            bm = bmesh.from_edit_mesh(me)
            if had_ao and orig_ao is not None and len(orig_ao) == len(me.loops):
                write_bmesh_gray_srgb(me, "ao", orig_ao, default_init=1.0)
            elif not had_ao and "ao" in bm.loops.layers.color:
                bm.loops.layers.color.remove(bm.loops.layers.color["ao"])
                bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)

            bm = bmesh.from_edit_mesh(me)
            if had_dirt and orig_dirt is not None and len(orig_dirt) == len(me.loops):
                write_bmesh_gray_srgb(me, "dirt", orig_dirt, default_init=0.0)
            elif not had_dirt and "dirt" in bm.loops.layers.color:
                bm.loops.layers.color.remove(bm.loops.layers.color["dirt"])
                bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)
        else:
            if had_ao and orig_ao is not None and len(orig_ao) == len(me.loops):
                write_color_attr_gray_srgb_object_mode(me, "ao", orig_ao)
            elif not had_ao and "ao" in me.color_attributes:
                me.color_attributes.remove(me.color_attributes["ao"])

            if had_dirt and orig_dirt is not None and len(orig_dirt) == len(me.loops):
                write_color_attr_gray_srgb_object_mode(me, "dirt", orig_dirt)
            elif not had_dirt and "dirt" in me.color_attributes:
                me.color_attributes.remove(me.color_attributes["dirt"])
            me.update()

        obj.update_tag()
        touched_objs.append(obj)
        restored += 1

    if touched_objs:
        refresh_x4_material_ao_nodes(touched_objs)
    _tag_redraw_all(context)
    return restored


def _tag_redraw_all(context):
    if context is None or getattr(context, "screen", None) is None:
        return
    for area in context.screen.areas:
        if area.type in {'VIEW_3D', 'PROPERTIES'}:
            area.tag_redraw()

