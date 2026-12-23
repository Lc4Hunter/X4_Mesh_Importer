import math
import time
import re
import heapq
import bpy
import bmesh
import numpy as np
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree


_RAW_DIRS_13 = np.array([
    [1.0, 0.0, 0.0],
    [0.0, 1.0, 0.0],
    [0.0, 0.0, 1.0],
    [1.0, 1.0, 0.0],
    [1.0, -1.0, 0.0],
    [1.0, 0.0, 1.0],
    [1.0, 0.0, -1.0],
    [0.0, 1.0, 1.0],
    [0.0, 1.0, -1.0],
    [1.0, 1.0, 1.0],
    [1.0, 1.0, -1.0],
    [1.0, -1.0, 1.0],
    [-1.0, 1.0, 1.0],
], dtype=np.float64)
_DIRS_13 = (_RAW_DIRS_13 / np.linalg.norm(_RAW_DIRS_13, axis=1, keepdims=True)).T

_S2 = math.sqrt(0.5)
_FIXED_FRAMES = (
    np.eye(3, dtype=np.float64),
    np.array([[_S2, _S2, 0.0], [-_S2, _S2, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64),
    np.array([[_S2, 0.0, _S2], [0.0, 1.0, 0.0], [-_S2, 0.0, _S2]], dtype=np.float64),
    np.array([[1.0, 0.0, 0.0], [0.0, _S2, _S2], [0.0, -_S2, _S2]], dtype=np.float64),
)


def _sync_bm_indices(bm):
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    bm.verts.index_update()
    bm.edges.index_update()
    bm.faces.index_update()


def _extract_bm_arrays(bm):
    _sync_bm_indices(bm)

    n_v = len(bm.verts)
    if n_v == 0:
        return (
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0, 2), dtype=np.int32),
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0,), dtype=np.float64),
        )

    verts = np.array([v.co[:] for v in bm.verts], dtype=np.float64)
    edges = np.array([(e.verts[0].index, e.verts[1].index) for e in bm.edges], dtype=np.int32) if bm.edges else np.zeros((0, 2), dtype=np.int32)

    n_f = len(bm.faces)
    if n_f > 0:
        f_cent = np.array([f.calc_center_median()[:] for f in bm.faces], dtype=np.float64)
        f_norm = np.array([f.normal[:] for f in bm.faces], dtype=np.float64)
        f_area = np.array([f.calc_area() for f in bm.faces], dtype=np.float64)
    else:
        f_cent = np.zeros((0, 3), dtype=np.float64)
        f_norm = np.zeros((0, 3), dtype=np.float64)
        f_area = np.zeros((0,), dtype=np.float64)

    return verts, edges, f_cent, f_norm, f_area


def _ensure_3d_points(pts, min_thickness=0.04):
    if len(pts) == 0:
        return pts
    min_t = max(1e-5, float(min_thickness))

    if len(pts) == 1:
        p = pts[0]
        h = 0.5 * min_t
        offs = np.array([
            [-h, -h, -h], [h, -h, -h], [-h, h, -h], [h, h, -h],
            [-h, -h, h], [h, -h, h], [-h, h, h], [h, h, h],
        ], dtype=np.float64)
        return p[None, :] + offs

    mu = np.mean(pts, axis=0)
    centered = pts - mu
    cov = (centered.T @ centered) / max(1, len(pts))
    try:
        _, eigvecs = np.linalg.eigh(cov)
    except np.linalg.LinAlgError:
        eigvecs = np.eye(3, dtype=np.float64)

    proj = centered @ eigvecs
    spans = np.ptp(proj, axis=0)

    out = pts
    for axis_idx in range(3):
        if spans[axis_idx] < min_t:
            pad = 0.5 * (min_t - spans[axis_idx]) + 1e-4
            axis_v = eigvecs[:, axis_idx]
            out = np.vstack((out + pad * axis_v, out - pad * axis_v))
    return out


def _enforce_outward_convex_normals_bm(bm):
    if bm is None or len(bm.verts) < 4 or len(bm.faces) == 0:
        return
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()
    pts = np.array([v.co[:] for v in bm.verts], dtype=np.float64)
    cent = Vector(np.mean(pts, axis=0).tolist())
    flipped = False
    for f in bm.faces:
        if f.normal.length_squared > 1e-12 and f.normal.dot(f.calc_center_median() - cent) < 0.0:
            f.normal_flip()
            flipped = True
    if flipped:
        bm.normal_update()


def _finalize_jolt_float32_convex_bm(h_bm, min_thickness=0.04, triangulate_output=True):
    if h_bm is None or len(h_bm.verts) < 4:
        return h_bm

    pts32 = np.array([v.co[:] for v in h_bm.verts], dtype=np.float32).astype(np.float64)
    h_span = max(1e-3, float(np.linalg.norm(np.ptp(pts32, axis=0))))
    weld_tol = min(1.5e-3, 0.15 * max(1e-3, float(min_thickness)))
    seg_tol = min(0.20 * max(1e-3, float(min_thickness)), max(2.0e-3, 3.5e-5 * h_span))

    h_bm.free()
    clean = build_clean_convex_hull_bm(pts32, min_thickness=min(min_thickness, 1e-4), coplanar_angle_deg=0.0, weld_eps=weld_tol)
    if clean is None:
        return None

    c_pts = np.array([[float(np.float32(v.co.x)), float(np.float32(v.co.y)), float(np.float32(v.co.z))] for v in clean.verts], dtype=np.float64)
    n_c = len(c_pts)
    if n_c > 4:
        keep_mask = np.ones(n_c, dtype=bool)
        for j in range(n_c):
            if not keep_mask[j]:
                continue
            pj = c_pts[j]
            for k in range(j + 1, n_c):
                if not keep_mask[k]:
                    continue
                ab = c_pts[k] - pj
                ab_len2 = float(np.dot(ab, ab))
                if ab_len2 <= 4.0 * seg_tol * seg_tol:
                    continue
                rel = c_pts - pj[None, :]
                t = (rel @ ab) / ab_len2
                in_seg = keep_mask & (t > 1e-4) & (t < 1.0 - 1e-4)
                in_seg[j] = False
                in_seg[k] = False
                if np.any(in_seg):
                    idx_cand = np.nonzero(in_seg)[0]
                    diff = rel[idx_cand] - t[idx_cand, None] * ab[None, :]
                    d2 = np.einsum("ij,ij->i", diff, diff)
                    drop = idx_cand[d2 < seg_tol * seg_tol]
                    if len(drop):
                        keep_mask[drop] = False
        if 4 <= int(np.sum(keep_mask)) < n_c:
            nxt = build_clean_convex_hull_bm(
                c_pts[keep_mask],
                min_thickness=min(min_thickness, 1e-4),
                coplanar_angle_deg=0.0,
                weld_eps=0.0,
            )
            if nxt is not None and len(nxt.verts) >= 4:
                clean.free()
                clean = nxt

    for v in clean.verts:
        v.co.x = float(np.float32(v.co.x))
        v.co.y = float(np.float32(v.co.y))
        v.co.z = float(np.float32(v.co.z))

    if triangulate_output:
        bmesh.ops.triangulate(clean, faces=clean.faces[:], quad_method='BEAUTY', ngon_method='BEAUTY')
    _enforce_outward_convex_normals_bm(clean)
    return clean


def build_clean_convex_hull_bm(points_np, min_thickness=0.04, coplanar_angle_deg=0.0, weld_eps=1e-4):
    if points_np is None or len(points_np) < 1:
        return None

    pts = np.asarray(points_np, dtype=np.float64)
    if weld_eps > 0.0 and len(pts) > 8:
        keys = np.round(pts / weld_eps).astype(np.int64)
        _, uniq_idx = np.unique(keys, axis=0, return_index=True)
        pts = pts[np.sort(uniq_idx)]

    pts = _ensure_3d_points(pts, min_thickness=min_thickness)
    if len(pts) < 4:
        return None

    tmp = bmesh.new()
    for p in pts:
        tmp.verts.new((float(p[0]), float(p[1]), float(p[2])))

    try:
        ret = bmesh.ops.convex_hull(tmp, input=tmp.verts[:])
    except Exception:
        tmp.free()
        return None

    hull_faces = [el for el in ret.get("geom", ()) if isinstance(el, bmesh.types.BMFace) and el.is_valid]
    if len(hull_faces) < 4:
        tmp.free()
        return None

    _sync_bm_indices(tmp)
    clean = bmesh.new()
    vmap = {}
    for f in hull_faces:
        f_verts = []
        for v in f.verts:
            nv = vmap.get(v.index)
            if nv is None:
                nv = clean.verts.new(v.co)
                vmap[v.index] = nv
            f_verts.append(nv)
        try:
            clean.faces.new(f_verts)
        except ValueError:
            pass
    tmp.free()

    if len(clean.faces) < 4 or len(clean.verts) < 4:
        clean.free()
        return None

    _enforce_outward_convex_normals_bm(clean)

    if coplanar_angle_deg > 0.05 and len(clean.verts) > 6:
        prev_v = len(clean.verts)
        try:
            bmesh.ops.dissolve_limit(
                clean,
                angle_limit=math.radians(coplanar_angle_deg),
                use_dissolve_boundaries=False,
                verts=clean.verts[:],
                edges=clean.edges[:],
            )
        except Exception:
            pass
        if 4 <= len(clean.verts) < prev_v:
            new_pts = np.array([v.co[:] for v in clean.verts], dtype=np.float64)
            clean.free()
            return build_clean_convex_hull_bm(new_pts, min_thickness=min_thickness, coplanar_angle_deg=0.0, weld_eps=0.0)

    return clean


def limit_hull_vertices_bm(hull_bm, max_verts=64, min_thickness=0.04, coplanar_angle_deg=2.0):
    cap = max(8, min(256, int(max_verts)))
    if hull_bm is None:
        return None

    if coplanar_angle_deg > 0.05 and len(hull_bm.verts) > 6:
        pts0 = np.array([v.co[:] for v in hull_bm.verts], dtype=np.float64)
        rebuilt = build_clean_convex_hull_bm(pts0, min_thickness=min_thickness, coplanar_angle_deg=coplanar_angle_deg, weld_eps=1e-4)
        if rebuilt is not None:
            hull_bm.free()
            hull_bm = rebuilt

    _sync_bm_indices(hull_bm)
    n_v = len(hull_bm.verts)
    if n_v <= cap:
        return hull_bm

    pts = np.array([v.co[:] for v in hull_bm.verts], dtype=np.float64)

    sharpness = np.ones(n_v, dtype=np.float64)
    for idx, v in enumerate(hull_bm.verts):
        lf = v.link_faces
        if len(lf) >= 2:
            fn = np.array([f.normal[:] for f in lf], dtype=np.float64)
            fa = sum(f.calc_area() for f in lf)
            mean_n = np.mean(fn, axis=0)
            norm_len = np.linalg.norm(mean_n)
            sharpness[idx] = max(0.15, 1.30 - norm_len) * (1.0 + 0.15 * math.log1p(fa))

    proj = pts @ _DIRS_13
    extremes = set()
    for d_i in range(proj.shape[1]):
        extremes.add(int(np.argmin(proj[:, d_i])))
        extremes.add(int(np.argmax(proj[:, d_i])))

    selected = sorted(extremes)
    if len(selected) > cap:
        aabb_ext = set()
        for d_i in range(3):
            aabb_ext.add(int(np.argmin(pts[:, d_i])))
            aabb_ext.add(int(np.argmax(pts[:, d_i])))
        selected = sorted(aabb_ext)[:cap]

    chosen_mask = np.zeros(n_v, dtype=bool)
    for s_i in selected:
        chosen_mask[s_i] = True

    sel_pts = pts[selected]
    diff = pts[:, None, :] - sel_pts[None, :, :]
    min_d2 = np.min(np.sum(diff * diff, axis=2), axis=1)

    while len(selected) < cap:
        scores = np.sqrt(np.maximum(0.0, min_d2)) * (0.35 + sharpness)
        scores[chosen_mask] = -1.0
        nxt = int(np.argmax(scores))
        if scores[nxt] <= 0.0:
            break
        chosen_mask[nxt] = True
        selected.append(nxt)
        d2_new = np.sum((pts - pts[nxt]) ** 2, axis=1)
        min_d2 = np.minimum(min_d2, d2_new)

    sub_pts = pts[selected]
    hull_bm.free()
    decimated = build_clean_convex_hull_bm(sub_pts, min_thickness=min_thickness, coplanar_angle_deg=0.0, weld_eps=0.0)

    if decimated is not None and len(decimated.verts) > cap:
        pts2 = np.array([v.co[:] for v in decimated.verts], dtype=np.float64)
        proj2 = pts2 @ _DIRS_13
        ext2 = set()
        for d_i in range(proj2.shape[1]):
            ext2.add(int(np.argmin(proj2[:, d_i])))
            ext2.add(int(np.argmax(proj2[:, d_i])))
        sel2 = sorted(ext2)[:cap]
        mask2 = np.zeros(len(pts2), dtype=bool)
        for s_i in sel2:
            mask2[s_i] = True
        d2 = np.min(np.sum((pts2[:, None, :] - pts2[sel2][None, :, :]) ** 2, axis=2), axis=1)
        while len(sel2) < cap:
            d2_masked = np.where(mask2, -1.0, d2)
            nxt = int(np.argmax(d2_masked))
            if d2_masked[nxt] <= 0.0:
                break
            mask2[nxt] = True
            sel2.append(nxt)
            d2 = np.minimum(d2, np.sum((pts2 - pts2[nxt]) ** 2, axis=1))
        sub2 = pts2[sel2]
        decimated.free()
        decimated = build_clean_convex_hull_bm(sub2, min_thickness=1e-5, coplanar_angle_deg=0.0, weld_eps=0.0)

    return decimated


def clip_acute_jolt_spikes_bm(hull_bm, min_apex_deg=13.5, min_thickness=0.04, hard_vert_cap=256):
    if hull_bm is None or len(hull_bm.verts) < 4:
        return hull_bm

    cur_bm = hull_bm
    cos_thresh = -math.cos(math.radians(min_apex_deg))
    sin_half_thresh = math.sin(math.radians(0.5 * min_apex_deg))

    for _pass in range(2):
        _sync_bm_indices(cur_bm)
        cur_bm.normal_update()

        pts = np.array([v.co[:] for v in cur_bm.verts], dtype=np.float64)
        hull_diag = float(np.linalg.norm(np.ptp(pts, axis=0)))
        if hull_diag < 1e-3:
            break

        centroid = np.mean(pts, axis=0)
        max_clip = max(0.025, min(0.25, 0.004 * hull_diag))

        clip_planes = []
        for v in cur_bm.verts:
            lf = v.link_faces
            if len(lf) < 2:
                continue
            fn = np.array([f.normal[:] for f in lf if f.normal.length_squared > 1e-9], dtype=np.float64)
            if len(fn) < 2:
                continue

            dots = fn @ fn.T
            flat_min_idx = int(np.argmin(dots))
            ia, ib = divmod(flat_min_idx, len(fn))
            min_dot = float(dots[ia, ib])
            mean_n = np.mean(fn, axis=0)
            mean_n_len = float(np.linalg.norm(mean_n))

            if min_dot >= cos_thresh and mean_n_len >= sin_half_thresh:
                continue

            v_np = np.array(v.co[:], dtype=np.float64)
            nbrs = [(e.verts[1] if e.verts[0] == v else e.verts[0]) for e in v.link_edges]
            if not nbrs:
                continue
            nbr_pts = np.array([nv.co[:] for nv in nbrs], dtype=np.float64)

            bisec = fn[ia] + fn[ib]
            b_len = float(np.linalg.norm(bisec))
            if b_len > 1e-5:
                out_dir = bisec / b_len
            elif mean_n_len > 1e-5:
                out_dir = mean_n / mean_n_len
            else:
                out_dir = v_np - centroid
                out_len = float(np.linalg.norm(out_dir))
                if out_len < 1e-6:
                    continue
                out_dir /= out_len

            if float(np.dot(out_dir, v_np - centroid)) < 0.0:
                out_dir = -out_dir

            if float(np.max((pts - v_np[None, :]) @ out_dir)) > 1e-4:
                continue

            projs = (v_np[None, :] - nbr_pts) @ out_dir
            pos_projs = projs[projs > 1e-4]
            if len(pos_projs) == 0:
                continue
            depth = float(np.mean(pos_projs))
            inset = min(0.14 * depth, max_clip)
            if inset <= 1e-4:
                continue

            u_vec = Vector((float(out_dir[0]), float(out_dir[1]), float(out_dir[2])))
            p_co = Vector((float(v_np[0]), float(v_np[1]), float(v_np[2]))) - u_vec * inset
            clip_planes.append((p_co, u_vec))

        if not clip_planes:
            break

        vol_before = max(1e-9, abs(float(cur_bm.calc_volume())))
        work = cur_bm.copy()
        for p_co, p_no in clip_planes[:20]:
            geom = work.verts[:] + work.edges[:] + work.faces[:]
            if not geom:
                break
            bmesh.ops.bisect_plane(
                work,
                geom=geom,
                dist=1e-6,
                plane_co=p_co,
                plane_no=p_no,
                clear_outer=True,
                clear_inner=False,
            )

        if len(work.verts) >= 4:
            new_pts = np.array([v.co[:] for v in work.verts], dtype=np.float64)
            work.free()
            rebuilt = build_clean_convex_hull_bm(new_pts, min_thickness=min_thickness, coplanar_angle_deg=0.0, weld_eps=1e-4)
            if (
                rebuilt is not None
                and len(rebuilt.verts) <= hard_vert_cap
                and abs(float(rebuilt.calc_volume())) >= 0.95 * vol_before
            ):
                cur_bm.free()
                cur_bm = rebuilt
            else:
                if rebuilt is not None:
                    rebuilt.free()
                break
        else:
            work.free()
            break

    return cur_bm


def apply_hull_margin_bm(hull_bm, margin, min_thickness=0.04):
    if hull_bm is None or abs(margin) < 1e-5:
        return hull_bm

    _sync_bm_indices(hull_bm)
    hull_bm.normal_update()
    pts = np.array([v.co[:] for v in hull_bm.verts], dtype=np.float64)
    vnorms = np.array([v.normal[:] for v in hull_bm.verts], dtype=np.float64)

    span = np.ptp(pts, axis=0)
    min_span = float(np.min(span))
    eff_margin = float(margin)
    if eff_margin < 0.0:
        eff_margin = max(eff_margin, -0.35 * max(0.0, min_span - min_thickness))

    if abs(eff_margin) < 1e-5:
        return hull_bm

    shifted = pts + eff_margin * vnorms
    rebuilt = build_clean_convex_hull_bm(shifted, min_thickness=min_thickness, coplanar_angle_deg=0.0, weld_eps=1e-4)
    if rebuilt is not None:
        hull_bm.free()
        return rebuilt
    return hull_bm


def mirror_hull_bm(hull_bm, plane_co, plane_no):
    p0 = np.array(plane_co[:], dtype=np.float64)
    n0 = np.array(plane_no[:], dtype=np.float64)
    n0 = n0 / max(1e-12, np.linalg.norm(n0))

    _sync_bm_indices(hull_bm)

    mir = bmesh.new()
    new_verts = []
    for v in hull_bm.verts:
        co = np.array(v.co[:], dtype=np.float64)
        dist = float(np.dot(co - p0, n0))
        m_co = co - 2.0 * dist * n0
        new_verts.append(mir.verts.new((float(m_co[0]), float(m_co[1]), float(m_co[2]))))

    _sync_bm_indices(mir)
    for f in hull_bm.faces:
        f_vs = [new_verts[v.index] for v in reversed(f.verts)]
        try:
            mir.faces.new(f_vs)
        except ValueError:
            pass

    _enforce_outward_convex_normals_bm(mir)
    return mir


def _get_cut_cap_tol(ship_diag):
    return max(2e-3, min(0.12, 0.0003 * float(ship_diag)))


def _sample_hull_exterior_triangles(hull_bm, cut_planes, cut_tol, max_samples=220):
    tri_bm = hull_bm.copy()
    bmesh.ops.triangulate(tri_bm, faces=tri_bm.faces[:])
    tri_bm.faces.ensure_lookup_table()
    hull_vol = abs(float(tri_bm.calc_volume()))

    ext_tris = []
    ext_normals = []
    ext_areas = []

    for f in tri_bm.faces:
        area = f.calc_area()
        if area <= 1e-9:
            continue
        v0, v1, v2 = f.verts[0].co, f.verts[1].co, f.verts[2].co
        fn = f.normal

        is_cut_cap = False
        for p_no, p_c in cut_planes:
            if (
                fn.dot(p_no) > 0.92
                and abs(v0.dot(p_no) - p_c) <= cut_tol
                and abs(v1.dot(p_no) - p_c) <= cut_tol
                and abs(v2.dot(p_no) - p_c) <= cut_tol
            ):
                is_cut_cap = True
                break

        if not is_cut_cap:
            ext_tris.append((
                np.array(v0[:], dtype=np.float64),
                np.array(v1[:], dtype=np.float64),
                np.array(v2[:], dtype=np.float64),
            ))
            ext_normals.append(np.array(fn[:], dtype=np.float64))
            ext_areas.append(area)

    tri_bm.free()

    if not ext_tris:
        return (
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0,), dtype=np.float64),
            hull_vol,
        )

    areas_np = np.array(ext_areas, dtype=np.float64)
    total_area = float(np.sum(areas_np))
    if total_area <= 1e-9:
        return (
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0,), dtype=np.float64),
            hull_vol,
        )

    bary_1 = ((1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0),)
    bary_4 = (
        (1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0),
        (0.60, 0.20, 0.20),
        (0.20, 0.60, 0.20),
        (0.20, 0.20, 0.60),
    )
    bary_9 = bary_4 + (
        (0.10, 0.45, 0.45),
        (0.45, 0.10, 0.45),
        (0.45, 0.45, 0.10),
        (0.75, 0.125, 0.125),
        (0.125, 0.75, 0.125),
    )

    pts_list = []
    nrm_list = []
    w_list = []

    budget = max(40, int(max_samples))
    for (v0, v1, v2), fn, area in zip(ext_tris, ext_normals, ext_areas):
        expected = budget * (area / total_area)
        if expected >= 6.0:
            barys = bary_9
        elif expected >= 1.8:
            barys = bary_4
        else:
            barys = bary_1

        sub_w = area / len(barys)
        for b0, b1, b2 in barys:
            pts_list.append(b0 * v0 + b1 * v1 + b2 * v2)
            nrm_list.append(fn)
            w_list.append(sub_w)

    return (
        np.array(pts_list, dtype=np.float64),
        np.array(nrm_list, dtype=np.float64),
        np.array(w_list, dtype=np.float64),
        hull_vol,
    )


def _filter_exterior_surface_points(src_bm, full_bvh, ship_diag, max_points=4500):
    _sync_bm_indices(src_bm)
    n_f = len(src_bm.faces)
    if n_f == 0:
        return (
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0,), dtype=np.float64),
        )

    areas = np.array([f.calc_area() for f in src_bm.faces], dtype=np.float64)
    tot_a = float(np.sum(areas))
    if tot_a <= 1e-9:
        return (
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0,), dtype=np.float64),
        )

    if n_f > max_points:
        order = np.argsort(-areas)
        top_k = max_points // 2
        rem = order[top_k:]
        stride = max(1, len(rem) // max(1, max_points - top_k))
        indices = np.concatenate((order[:top_k], rem[::stride]))[:max_points]
        sampled_a = float(np.sum(areas[indices]))
        area_scale = tot_a / max(1e-9, sampled_a)
    else:
        indices = range(n_f)
        area_scale = 1.0

    ext_pts = []
    ext_nrms = []
    ext_areas = []
    eps = max(1e-4, 0.0004 * ship_diag)

    for fi in indices:
        idx_i = int(fi)
        f = src_bm.faces[idx_i]
        fn = f.normal
        fa = areas[idx_i] * area_scale
        if fn.length_squared < 1e-9 or fa <= 1e-9:
            continue
        c = f.calc_center_median()
        up = Vector((0.0, 0.0, 1.0)) if abs(fn.z) < 0.9 else Vector((1.0, 0.0, 0.0))
        t1 = fn.cross(up).normalized()
        t2 = fn.cross(t1).normalized()
        dirs = (
            fn,
            (fn * 0.75 + t1 * 0.66).normalized(),
            (fn * 0.75 - t1 * 0.66).normalized(),
            (fn * 0.75 + t2 * 0.66).normalized(),
            (fn * 0.75 - t2 * 0.66).normalized(),
        )
        orig = c + fn * eps
        is_exterior = False
        for d in dirs:
            hit_loc, hit_norm, _, _ = full_bvh.ray_cast(orig, d, ship_diag * 1.5)
            if hit_loc is None or hit_norm.dot(d) < -0.05:
                is_exterior = True
                break
        if is_exterior:
            ext_pts.append(c[:])
            ext_nrms.append(fn[:])
            ext_areas.append(fa)

    if not ext_pts:
        return (
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0,), dtype=np.float64),
        )
    return (
        np.array(ext_pts, dtype=np.float64),
        np.array(ext_nrms, dtype=np.float64),
        np.array(ext_areas, dtype=np.float64),
    )


def _compute_recess_depth_on_hull(hull_bm, piece_ext_pts, piece_ext_nrms, piece_ext_areas, cut_planes, cut_tol):
    if piece_ext_pts is None or len(piece_ext_pts) == 0:
        return 0.0, 0.0, 0.0, None, None

    ext_n = []
    ext_d = []
    for f in hull_bm.faces:
        if f.normal.length_squared < 1e-9 or len(f.verts) < 3:
            continue
        is_cut = False
        for p_no, p_c in cut_planes:
            if f.normal.dot(p_no) > 0.92 and all(abs(v.co.dot(p_no) - p_c) <= cut_tol for v in f.verts):
                is_cut = True
                break
        if not is_cut:
            fn = np.array(f.normal[:], dtype=np.float64)
            fd = float(np.dot(fn, f.verts[0].co[:]))
            ext_n.append(fn)
            ext_d.append(fd)

    if not ext_n:
        return 0.0, 0.0, 0.0, None, None

    mat_n = np.array(ext_n, dtype=np.float64)
    vec_d = np.array(ext_d, dtype=np.float64)
    slack = vec_d[None, :] - (piece_ext_pts @ mat_n.T)
    min_depth = np.maximum(0.0, np.min(slack, axis=1))
    if len(min_depth) == 0:
        return 0.0, 0.0, 0.0, None, None

    if piece_ext_areas is not None and len(piece_ext_areas) == len(min_depth):
        recess_vol = float(np.sum(min_depth * piece_ext_areas))
        mean_rec = recess_vol / max(1e-9, float(np.sum(piece_ext_areas)))
        weighted_depth = min_depth * np.power(np.maximum(1e-6, piece_ext_areas), 0.25)
        worst_idx = int(np.argmax(weighted_depth))
    else:
        recess_vol = 0.0
        mean_rec = float(np.mean(min_depth))
        worst_idx = int(np.argmax(min_depth))

    max_rec = float(min_depth[worst_idx])
    if max_rec <= 1e-4:
        return 0.0, 0.0, 0.0, None, None
    return max_rec, mean_rec, recess_vol, piece_ext_pts[worst_idx], piece_ext_nrms[worst_idx]


def evaluate_hull_concavity(
    hull_bm,
    piece_bvh,
    full_bvh,
    cut_planes,
    ship_diag,
    pocket_weight=0.75,
    max_samples=220,
    piece_ext_pts=None,
    piece_ext_nrms=None,
    piece_ext_areas=None,
):
    cut_tol = _get_cut_cap_tol(ship_diag)
    s_pts, s_nrms, s_weights, hull_vol = _sample_hull_exterior_triangles(
        hull_bm, cut_planes, cut_tol, max_samples=max_samples
    )

    if len(s_pts) == 0:
        return {
            "max_err": 0.0,
            "mean_err": 0.0,
            "error_vol": 0.0,
            "volume": hull_vol,
            "through_window_area": 0.0,
            "hotspots": [],
        }

    surf_eps = max(1e-4, 0.0005 * ship_diag)
    errs = np.zeros(len(s_pts), dtype=np.float64)
    through_window_area = 0.0
    hotspot_candidates = []

    h_n_list = []
    h_d_list = []
    for hf in hull_bm.faces:
        if hf.normal.length_squared > 1e-9 and len(hf.verts) >= 3:
            fn_np = np.array(hf.normal[:], dtype=np.float64)
            h_n_list.append(fn_np)
            h_d_list.append(float(np.dot(fn_np, hf.verts[0].co[:])))
    h_mat_n = np.array(h_n_list, dtype=np.float64) if h_n_list else np.zeros((0, 3), dtype=np.float64)
    h_vec_d = np.array(h_d_list, dtype=np.float64) if h_d_list else np.zeros((0,), dtype=np.float64)

    for i in range(len(s_pts)):
        pt = s_pts[i]
        nh = s_nrms[i]
        w_area = s_weights[i]
        pt_v = Vector((pt[0], pt[1], pt[2]))
        nh_v = Vector((nh[0], nh[1], nh[2]))

        loc, norm, _, dist = piece_bvh.find_nearest(pt_v)
        if loc is None or dist is None or dist <= surf_eps:
            continue

        if full_bvh is not None:
            loc_f, norm_f, _, dist_f = full_bvh.find_nearest(pt_v)
            if loc_f is not None and dist_f is not None:
                if dist_f <= surf_eps:
                    continue
                delta_f = pt_v - loc_f
                if delta_f.dot(norm_f) < -0.15 * dist_f:
                    hit_out, hit_n_out, _, _ = full_bvh.ray_cast(pt_v + nh_v * 1e-4, nh_v, ship_diag)
                    if hit_out is not None and hit_n_out.dot(nh_v) > 0.15:
                        continue

        eff_d = float(dist)
        pocket_hit_loc = None
        pocket_hit_norm = None

        if pocket_weight > 0.01 and dist > 2.0 * surf_eps:
            ray_orig = pt_v - nh_v * 1e-4
            hit_loc, hit_norm, _, hit_dist = piece_bvh.ray_cast(ray_orig, -nh_v, ship_diag)
            if hit_loc is not None and hit_dist is not None and hit_dist > dist:
                if hit_norm.dot(nh_v) > 0.05:
                    capped_depth = min(float(hit_dist), 0.45 * ship_diag)
                    eff_d = max(eff_d, float(dist) + float(pocket_weight) * (capped_depth - float(dist)))
                    pocket_hit_loc = np.array(hit_loc[:], dtype=np.float64)
                    pocket_hit_norm = np.array(hit_norm[:], dtype=np.float64)
            elif len(h_mat_n) >= 4:
                denom = -(h_mat_n @ nh)
                valid_exit = denom > 1e-5
                t_chord = 0.0
                exit_dot = 1.0
                if np.any(valid_exit):
                    valid_idx = np.nonzero(valid_exit)[0]
                    t_vals = (h_vec_d[valid_idx] - (h_mat_n[valid_idx] @ pt)) / denom[valid_idx]
                    pos_mask = t_vals > 1e-4
                    if np.any(pos_mask):
                        sub_t = t_vals[pos_mask]
                        best_k = int(np.argmin(sub_t))
                        t_chord = float(sub_t[best_k])
                        exit_face_idx = int(valid_idx[pos_mask][best_k])
                        exit_dot = float(np.dot(h_mat_n[exit_face_idx], nh))

                is_thick_tunnel = t_chord > max(3.0 * surf_eps, 0.35 * float(dist))
                is_thin_frame_window = (
                    t_chord > 1e-3
                    and exit_dot < -0.25
                    and dist > max(2.0 * surf_eps, 0.0015 * ship_diag)
                )
                if is_thick_tunnel or is_thin_frame_window:
                    check_bvh = full_bvh if full_bvh is not None else piece_bvh
                    t_hit, _, _, _ = check_bvh.ray_cast(ray_orig, -nh_v, max(1e-4, t_chord - 2e-4))
                    if t_hit is None:
                        tunnel_depth = min(0.55 * ship_diag, max(float(dist) + 0.85 * t_chord, 2.25 * float(dist)))
                        eff_d = max(eff_d, float(dist) + float(pocket_weight) * tunnel_depth)
                        through_window_area += float(w_area)
                        mid_tunnel = pt - 0.5 * t_chord * nh
                        rim_vec = np.array(loc[:], dtype=np.float64) - mid_tunnel
                        if is_thin_frame_window:
                            in_plane = rim_vec - float(np.dot(rim_vec, nh)) * nh
                            if np.linalg.norm(in_plane) > 1e-5:
                                rim_vec = in_plane
                        rim_len = np.linalg.norm(rim_vec)
                        if rim_len > 1e-5:
                            pocket_hit_loc = np.array(loc[:], dtype=np.float64)
                            pocket_hit_norm = rim_vec / rim_len

        errs[i] = eff_d
        hot_rank = eff_d * (max(1e-6, w_area) ** 0.25)
        hotspot_candidates.append((
            hot_rank,
            pt,
            nh,
            np.array(loc[:], dtype=np.float64),
            np.array(norm[:], dtype=np.float64),
            pocket_hit_loc,
            pocket_hit_norm,
        ))

    total_w = float(np.sum(s_weights))
    max_err = float(np.max(errs)) if len(errs) else 0.0
    overhang_vol = float(np.sum(errs * s_weights))
    mean_err = overhang_vol / max(1e-9, total_w)

    max_rec, mean_rec, recess_vol, rec_pt, rec_nrm = _compute_recess_depth_on_hull(
        hull_bm, piece_ext_pts, piece_ext_nrms, piece_ext_areas, cut_planes, cut_tol
    )
    error_vol = overhang_vol + 0.85 * recess_vol
    if max_rec > 0.0:
        max_err = max(max_err, max_rec)
        mean_err = max(mean_err, 0.5 * (mean_err + mean_rec))
        if rec_pt is not None and rec_nrm is not None:
            hot_rank_rec = max_rec * (max(1e-6, total_w / max(1, len(s_pts))) ** 0.25) * 1.15
            hotspot_candidates.append((
                hot_rank_rec,
                rec_pt + rec_nrm * max_rec,
                rec_nrm,
                rec_pt,
                rec_nrm,
                rec_pt,
                rec_nrm,
            ))

    hotspot_candidates.sort(key=lambda x: x[0], reverse=True)
    diverse_hotspots = []
    min_sep2 = (0.035 * ship_diag) ** 2
    for cand in hotspot_candidates:
        if len(diverse_hotspots) >= 7:
            break
        pt = cand[1]
        if all(np.sum((pt - h[1]) ** 2) > min_sep2 for h in diverse_hotspots):
            diverse_hotspots.append(cand)

    return {
        "max_err": max_err,
        "mean_err": mean_err,
        "error_vol": error_vol,
        "volume": hull_vol,
        "through_window_area": through_window_area,
        "hotspots": diverse_hotspots,
    }


def _find_concave_crease_planes(bm, max_creases=10):
    _sync_bm_indices(bm)
    creases = []
    for e in bm.edges:
        lf = e.link_faces
        if len(lf) != 2:
            continue
        f1, f2 = lf[0], lf[1]
        n1, n2 = f1.normal, f2.normal
        if n1.length_squared < 1e-9 or n2.length_squared < 1e-9:
            continue
        dot_nn = max(-1.0, min(1.0, n1.dot(n2)))
        if dot_nn > 0.975:
            continue
        c1 = f1.calc_center_median()
        c2 = f2.calc_center_median()
        if (c2 - c1).dot(n1) > 1e-5:
            elen = e.calc_length()
            if elen > 1e-5:
                adj_area = f1.calc_area() + f2.calc_area()
                weight = elen * (1.0 - dot_nn) * (1.0 + 0.25 * math.sqrt(max(0.0, adj_area)))
                mid = 0.5 * (e.verts[0].co + e.verts[1].co)
                creases.append((weight, mid, Vector(n1), Vector(n2), c1, c2))

    if not creases:
        return []

    creases.sort(key=lambda x: x[0], reverse=True)
    planes = []
    for _, mid, n1, n2, c1, c2 in creases[:max_creases]:
        m_np = np.array(mid[:], dtype=np.float64)

        n1_np = np.array(n1[:], dtype=np.float64)
        n1_np /= max(1e-12, np.linalg.norm(n1_np))
        planes.append((n1_np, float(np.dot(n1_np, m_np)), 1.30))

        n2_np = np.array(n2[:], dtype=np.float64)
        n2_np /= max(1e-12, np.linalg.norm(n2_np))
        planes.append((n2_np, float(np.dot(n2_np, m_np)), 1.30))

        sep = Vector(c2 - mid) - Vector(c1 - mid)
        if sep.length > 1e-6:
            sep.normalize()
            s_np = np.array(sep[:], dtype=np.float64)
            planes.append((s_np, float(np.dot(s_np, m_np)), 1.20))

    return planes


def _compute_pca_frame(f_cent, f_area):
    if len(f_cent) >= 4 and np.sum(f_area) > 1e-9:
        w = f_area / np.sum(f_area)
        mu = np.sum(f_cent * w[:, None], axis=0)
        dc = f_cent - mu
        cov = (dc * w[:, None]).T @ dc
        try:
            _, eigvecs = np.linalg.eigh(cov)
            return eigvecs
        except np.linalg.LinAlgError:
            pass
    return np.eye(3, dtype=np.float64)


def _min_obb_volume_proxy(pts, frames):
    if len(pts) < 4:
        return 0.0
    best_v = 1e30
    for R in frames:
        proj = pts @ R
        spans = np.maximum(1e-5, np.max(proj, axis=0) - np.min(proj, axis=0))
        vol = float(spans[0] * spans[1] * spans[2])
        if vol < best_v:
            best_v = vol
    return best_v


def _find_profile_concavity_step_planes(verts, pca_frame, max_steps_per_axis=2):
    if len(verts) < 28:
        return []

    n_bins = 24
    planes = []
    frames = (np.eye(3, dtype=np.float64), pca_frame)

    for R in frames:
        proj = verts @ R
        spans = np.ptp(proj, axis=0)
        for ax_i in range(3):
            sp = float(spans[ax_i])
            if sp < 1e-3:
                continue
            p_ax = proj[:, ax_i]
            p_min, p_max = float(np.min(p_ax)), float(np.max(p_ax))
            ax_1 = (ax_i + 1) % 3
            ax_2 = (ax_i + 2) % 3

            bin_idx = np.clip(((p_ax - p_min) / sp * n_bins).astype(np.int32), 0, n_bins - 1)
            widths = np.zeros(n_bins, dtype=np.float64)
            occupied = np.zeros(n_bins, dtype=bool)
            for b in range(n_bins):
                m = bin_idx == b
                if np.any(m):
                    occupied[b] = True
                    w1 = float(np.max(proj[m, ax_1]) - np.min(proj[m, ax_1]))
                    w2 = float(np.max(proj[m, ax_2]) - np.min(proj[m, ax_2]))
                    widths[b] = w1 + w2

            max_w = float(np.max(widths))
            if max_w < 1e-3:
                continue

            jumps = []
            for b in range(2, n_bins - 2):
                if occupied[b] and occupied[b - 1]:
                    diff = abs(widths[b] - widths[b - 1]) / max_w
                    if diff > 0.14:
                        c_local = p_min + (float(b) / float(n_bins)) * sp
                        jumps.append((diff, c_local))

            if jumps:
                jumps.sort(key=lambda x: x[0], reverse=True)
                n_world = R[:, ax_i] / max(1e-12, float(np.linalg.norm(R[:, ax_i])))
                for _, c_val in jumps[:max_steps_per_axis]:
                    planes.append((n_world, float(c_val), 1.26))

    return planes


def _generate_candidate_planes(piece_bm, verts, f_cent, f_area, hotspots, pca_frame, search_quality, cutout_boxes=None):
    if search_quality == 'FAST':
        n_quantiles = 6
        max_creases = 5
    elif search_quality == 'BALANCED':
        n_quantiles = 8
        max_creases = 8
    elif search_quality == 'HIGH':
        n_quantiles = 11
        max_creases = 12
    else:
        n_quantiles = 15
        max_creases = 18

    raw_planes = []

    if cutout_boxes:
        v_min = np.min(verts, axis=0) - 0.5
        v_max = np.max(verts, axis=0) + 0.5
        for box in cutout_boxes:
            planes_b, bmin_b, bmax_b, p_nos_b, p_ds_b, _, is_dock_b, top_idx_b = _unpack_cutout_box(box)
            if not np.all((v_min <= bmax_b) & (v_max >= bmin_b)):
                continue
            bot_idx_b = 4 if top_idx_b == 5 else -1
            has_lateral_straddle = False
            for k_idx in range(len(planes_b)):
                if k_idx in (top_idx_b, bot_idx_b):
                    continue
                v_proj = verts @ p_nos_b[k_idx] - float(p_ds_b[k_idx])
                if float(np.min(v_proj)) < -0.01 and float(np.max(v_proj)) > 0.01:
                    has_lateral_straddle = True
                    break
            for k_idx in range(len(planes_b)):
                if is_dock_b and k_idx == top_idx_b:
                    if float(np.max(verts @ p_nos_b[k_idx])) <= float(p_ds_b[k_idx]) + 0.25:
                        continue
                if is_dock_b and k_idx == bot_idx_b and has_lateral_straddle:
                    continue
                boost_k = 1.85 if k_idx not in (top_idx_b, bot_idx_b) else 1.55
                raw_planes.append((p_nos_b[k_idx].copy(), float(p_ds_b[k_idx]), boost_k))

    for _, y_pt, n_hull, p_near, n_near, p_pock, n_pock in hotspots:
        if np.linalg.norm(n_near) > 0.5:
            nn = n_near / np.linalg.norm(n_near)
            raw_planes.append((nn, float(np.dot(nn, p_near)), 1.40))
        delta = y_pt - p_near
        d_len = np.linalg.norm(delta)
        if d_len > 1e-5:
            nd = delta / d_len
            raw_planes.append((nd, float(np.dot(nd, p_near + 0.12 * delta)), 1.25))
            raw_planes.append((nd, float(np.dot(nd, p_near + 0.35 * delta)), 1.15))
            lat = np.cross(n_hull, nd)
            lat_len = np.linalg.norm(lat)
            if lat_len > 1e-5:
                lat /= lat_len
                side_n = np.cross(lat, n_hull)
                sn_len = np.linalg.norm(side_n)
                if sn_len > 1e-5:
                    side_n /= sn_len
                    raw_planes.append((side_n, float(np.dot(side_n, p_near)), 1.30))

        if p_pock is not None and n_pock is not None and np.linalg.norm(n_pock) > 0.5:
            npk = n_pock / np.linalg.norm(n_pock)
            raw_planes.append((npk, float(np.dot(npk, p_pock)), 1.38))
            raw_planes.append((npk, float(np.dot(npk, 0.5 * (y_pt + p_pock))), 1.32))
            raw_planes.append((n_hull, float(np.dot(n_hull, 0.5 * (y_pt + p_pock))), 1.20))

    raw_planes.extend(_find_concave_crease_planes(piece_bm, max_creases=max_creases))
    if search_quality != 'FAST':
        raw_planes.extend(_find_profile_concavity_step_planes(verts, pca_frame, max_steps_per_axis=2))

    axes = [
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, 1.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
        pca_frame[:, 0],
        pca_frame[:, 1],
        pca_frame[:, 2],
    ]
    if search_quality in ('BALANCED', 'HIGH', 'ULTRA'):
        axes.extend([
            np.array([_S2, 0.0, _S2]),
            np.array([_S2, 0.0, -_S2]),
            np.array([_S2, _S2, 0.0]),
            np.array([_S2, -_S2, 0.0]),
            np.array([0.0, _S2, _S2]),
            np.array([0.0, _S2, -_S2]),
        ])

    quantiles = np.linspace(0.10, 0.90, n_quantiles)
    for ax in axes:
        ax_n = ax / max(1e-12, np.linalg.norm(ax))
        proj = verts @ ax_n
        p_min, p_max = float(np.min(proj)), float(np.max(proj))
        span = p_max - p_min
        if span < 1e-4:
            continue
        qs = np.quantile(proj, quantiles)
        for q_val in qs:
            if (q_val - p_min) > 0.035 * span and (p_max - q_val) > 0.035 * span:
                raw_planes.append((ax_n, float(q_val), 1.0))
        for _, _, _, p_near, _, _, _ in hotspots[:4]:
            c_hot = float(np.dot(ax_n, p_near))
            if (c_hot - p_min) > 0.035 * span and (p_max - c_hot) > 0.035 * span:
                raw_planes.append((ax_n, c_hot, 1.20))

    bbox_span = float(np.linalg.norm(np.ptp(verts, axis=0)))
    c_quant = max(1e-4, 0.012 * bbox_span)
    dedup = {}
    for n, c, boost in raw_planes:
        for k in range(3):
            if abs(n[k]) > 1e-4:
                if n[k] < 0:
                    n = -n
                    c = -c
                break
        key = (int(round(n[0] * 28)), int(round(n[1] * 28)), int(round(n[2] * 28)), int(round(c / c_quant)))
        prev = dedup.get(key)
        if prev is None or boost > prev[2]:
            dedup[key] = (n, c, boost)

    return list(dedup.values())


def find_best_split_plane(
    piece_bm,
    parent_eval,
    piece_bvh,
    full_bvh,
    cut_planes,
    ship_diag,
    min_thickness,
    pocket_weight,
    search_quality,
    piece_ext_pts=None,
    piece_ext_nrms=None,
    piece_ext_areas=None,
    cutout_boxes=None,
):
    verts, edges, f_cent, _, f_area = _extract_bm_arrays(piece_bm)
    if len(verts) < 6 or len(f_cent) < 2:
        return None

    total_area = float(np.sum(f_area))
    if total_area <= 1e-9:
        return None

    pca_frame = _compute_pca_frame(f_cent, f_area)
    obb_frames = _FIXED_FRAMES + (pca_frame,)

    hotspots = parent_eval["hotspots"]
    candidates = _generate_candidate_planes(
        piece_bm, verts, f_cent, f_area, hotspots, pca_frame, search_quality, cutout_boxes=cutout_boxes
    )
    if not candidates:
        return None

    parent_obb = max(1e-9, _min_obb_volume_proxy(verts, obb_frames))
    e0 = edges[:, 0] if len(edges) else np.zeros((0,), dtype=np.int32)
    e1 = edges[:, 1] if len(edges) else np.zeros((0,), dtype=np.int32)
    piece_span = float(np.linalg.norm(np.ptp(verts, axis=0)))

    parent_pen_boxes = []
    if cutout_boxes and parent_eval.get("cutout_pen", False):
        v_min_p, v_max_p = np.min(verts, axis=0), np.max(verts, axis=0)
        for box in cutout_boxes:
            planes_b, bmin_b, bmax_b, p_nos_b, p_ds_b, _, is_dock_b, top_idx_b = _unpack_cutout_box(box)
            if np.all((v_min_p < bmax_b) & (v_max_p > bmin_b)):
                parent_pen_boxes.append((p_nos_b, p_ds_b, is_dock_b, top_idx_b))

    stage_a_ranked = []
    for n, c, boost in candidates:
        if parent_pen_boxes:
            horiz_cut_in_dock = False
            for p_nos_b, p_ds_b, is_dock_b, top_idx_b in parent_pen_boxes:
                if is_dock_b and 0 <= top_idx_b < len(p_nos_b):
                    fn_top_b = p_nos_b[top_idx_b]
                    dot_top = float(np.dot(n, fn_top_b))
                    if abs(dot_top) > 0.45:
                        c_aligned = c if dot_top > 0.0 else -c
                        if c_aligned < float(p_ds_b[top_idx_b]) - 0.5:
                            horiz_cut_in_dock = True
                            break
            if horiz_cut_in_dock:
                continue

        f_dist = f_cent @ n - c
        area_neg = float(np.sum(f_area[f_dist < 0.0]))
        area_pos = total_area - area_neg
        min_ratio = min(area_neg, area_pos) / total_area
        if min_ratio < 0.0012:
            continue

        v_dist = verts @ n - c
        v_neg = verts[v_dist <= 1e-6]
        v_pos = verts[v_dist >= -1e-6]

        has_edge_cross = False
        if len(edges) > 0:
            d0 = v_dist[e0]
            d1 = v_dist[e1]
            cross = (d0 * d1) < -1e-12
            if np.any(cross):
                has_edge_cross = True
                c_d0 = d0[cross]
                c_d1 = d1[cross]
                t = c_d0 / (c_d0 - c_d1)
                v_cut = verts[e0[cross]] + t[:, None] * (verts[e1[cross]] - verts[e0[cross]])
                pts_neg = np.vstack((v_neg, v_cut)) if len(v_neg) else v_cut
                pts_pos = np.vstack((v_pos, v_cut)) if len(v_pos) else v_cut
            else:
                pts_neg = v_neg
                pts_pos = v_pos
        else:
            pts_neg = v_neg
            pts_pos = v_pos

        if len(pts_neg) < 4 or len(pts_pos) < 4:
            continue

        if not has_edge_cross and full_bvh is not None:
            mid_skins = 0.5 * (np.mean(pts_neg, axis=0) + np.mean(pts_pos, axis=0))
            if _is_point_inside_solid_ship(mid_skins, full_bvh, ship_diag):
                continue

        if parent_pen_boxes:
            if _pts_enclosed_in_cutout_union(pts_neg, cutout_boxes) or _pts_enclosed_in_cutout_union(pts_pos, cutout_boxes):
                continue

        obb_sum = _min_obb_volume_proxy(pts_neg, obb_frames) + _min_obb_volume_proxy(pts_pos, obb_frames)
        vol_drop = max(0.0, parent_obb - obb_sum) / parent_obb

        hot_bonus = 1.0
        if hotspots:
            for h_idx, (_, y_h, _, p_near_h, _, _, _) in enumerate(hotspots[:3]):
                d_yh = float(np.dot(y_h, n) - c)
                d_ph = float(np.dot(p_near_h, n) - c)
                if d_yh * d_ph <= 0.0 or abs(d_ph) <= 0.025 * piece_span:
                    hot_bonus = max(hot_bonus, 1.40 - 0.10 * h_idx)

        balance = math.sqrt(min(1.0, min_ratio / 0.05))
        proxy_score = (vol_drop + 0.03) * boost * hot_bonus * (0.78 + 0.22 * balance)
        stage_a_ranked.append((proxy_score, n, c, pts_neg, pts_pos, balance))

    if not stage_a_ranked:
        return None

    stage_a_ranked.sort(key=lambda x: x[0], reverse=True)

    n_finalists = {'FAST': 6, 'BALANCED': 11, 'HIGH': 18, 'ULTRA': 26}.get(search_quality, 14)
    finalists = stage_a_ranked[:n_finalists]

    parent_vol = max(1e-9, parent_eval["volume"])
    parent_err_vol = max(1e-9, parent_eval["error_vol"])
    parent_max = max(1e-9, parent_eval["max_err"])

    solid_probes = None
    if full_bvh is not None:
        h_par_chk = build_clean_convex_hull_bm(verts, min_thickness=min_thickness)
        if h_par_chk is not None:
            par_pts = np.array([vt.co[:] for vt in h_par_chk.verts], dtype=np.float64)
            par_vf = [f for f in h_par_chk.faces if f.normal.length_squared > 1e-8]
            if len(par_vf) >= 4:
                par_nos = np.array([f.normal[:] for f in par_vf], dtype=np.float64)
                par_nos /= np.maximum(1e-12, np.linalg.norm(par_nos, axis=1, keepdims=True))
                par_ds = np.max(par_pts @ par_nos.T, axis=0)
                vmin_p, vmax_p = np.min(par_pts, axis=0), np.max(par_pts, axis=0)
                sp_p = vmax_p - vmin_p
                mu_p = np.mean(par_pts, axis=0)
                raw_probes = [
                    mu_p,
                    np.array([vmin_p[0] + 0.08 * sp_p[0], mu_p[1], mu_p[2]]),
                    np.array([vmax_p[0] - 0.08 * sp_p[0], mu_p[1], mu_p[2]]),
                    np.array([mu_p[0], vmin_p[1] + 0.20 * sp_p[1], mu_p[2]]),
                    np.array([mu_p[0], vmax_p[1] - 0.20 * sp_p[1], mu_p[2]]),
                    np.array([vmin_p[0] + 0.08 * sp_p[0], mu_p[1], 0.5 * (vmin_p[2] + vmax_p[2])]),
                ]
                kept_probes = []
                for rp in raw_probes:
                    if float(np.max(par_nos @ rp - par_ds)) > -1e-2:
                        continue
                    if cutout_boxes and _pts_enclosed_in_cutout_union(rp[None, :], cutout_boxes, tol=0.10):
                        continue
                    if _is_point_inside_solid_ship(rp, full_bvh, ship_diag):
                        kept_probes.append(rp)
                if kept_probes:
                    solid_probes = np.array(kept_probes, dtype=np.float64)
            h_par_chk.free()

    best_choice = None
    best_exact_score = -1e18
    best_fallback_choice = None
    best_fallback_score = -1e18

    for _, n, c, pts_neg, pts_pos, balance in finalists:
        h_neg = build_clean_convex_hull_bm(pts_neg, min_thickness=min_thickness)
        h_pos = build_clean_convex_hull_bm(pts_pos, min_thickness=min_thickness)
        if h_neg is None or h_pos is None:
            if h_neg is not None:
                h_neg.free()
            if h_pos is not None:
                h_pos.free()
            continue

        preserves_solid_core = True
        if solid_probes is not None:
            vf_n = [f for f in h_neg.faces if f.normal.length_squared > 1e-8]
            vf_p = [f for f in h_pos.faces if f.normal.length_squared > 1e-8]
            if len(vf_n) >= 4 and len(vf_p) >= 4:
                hp_n_chk = np.array([vt.co[:] for vt in h_neg.verts], dtype=np.float64)
                hp_p_chk = np.array([vt.co[:] for vt in h_pos.verts], dtype=np.float64)
                nn_arr = np.array([f.normal[:] for f in vf_n], dtype=np.float64)
                nn_arr /= np.maximum(1e-12, np.linalg.norm(nn_arr, axis=1, keepdims=True))
                dn_arr = np.max(hp_n_chk @ nn_arr.T, axis=0)
                np_arr = np.array([f.normal[:] for f in vf_p], dtype=np.float64)
                np_arr /= np.maximum(1e-12, np.linalg.norm(np_arr, axis=1, keepdims=True))
                dp_arr = np.max(hp_p_chk @ np_arr.T, axis=0)
                cov_n = np.max(solid_probes @ nn_arr.T - dn_arr[None, :], axis=1) <= 0.15
                cov_p = np.max(solid_probes @ np_arr.T - dp_arr[None, :], axis=1) <= 0.15
                if not bool(np.all(cov_n | cov_p)):
                    preserves_solid_core = False

        n_vec = Vector((float(n[0]), float(n[1]), float(n[2])))
        cuts_neg = cut_planes + [(n_vec, float(c))]
        cuts_pos = cut_planes + [(-n_vec, float(-c))]

        ext_neg_p = ext_neg_n = ext_neg_a = None
        ext_pos_p = ext_pos_n = ext_pos_a = None
        if piece_ext_pts is not None and len(piece_ext_pts) > 0:
            ed = piece_ext_pts @ n - c
            m_neg = ed <= 0.0
            m_pos = ~m_neg
            ext_neg_p, ext_neg_n = piece_ext_pts[m_neg], piece_ext_nrms[m_neg]
            ext_pos_p, ext_pos_n = piece_ext_pts[m_pos], piece_ext_nrms[m_pos]
            if piece_ext_areas is not None:
                ext_neg_a = piece_ext_areas[m_neg]
                ext_pos_a = piece_ext_areas[m_pos]

        eval_neg = evaluate_hull_concavity(
            h_neg, piece_bvh, full_bvh, cuts_neg, ship_diag, pocket_weight=pocket_weight, max_samples=96,
            piece_ext_pts=ext_neg_p, piece_ext_nrms=ext_neg_n, piece_ext_areas=ext_neg_a,
        )
        eval_pos = evaluate_hull_concavity(
            h_pos, piece_bvh, full_bvh, cuts_pos, ship_diag, pocket_weight=pocket_weight, max_samples=96,
            piece_ext_pts=ext_pos_p, piece_ext_nrms=ext_pos_n, piece_ext_areas=ext_pos_a,
        )

        cutout_bonus = 0.0
        if cutout_boxes and parent_eval.get("cutout_straddle", False):
            hp_neg = np.array([vt.co[:] for vt in h_neg.verts], dtype=np.float64)
            hp_pos = np.array([vt.co[:] for vt in h_pos.verts], dtype=np.float64)
            pen_neg = _hull_penetrates_any_cutout_fast(hp_neg, h_neg, cutout_boxes)
            pen_pos = _hull_penetrates_any_cutout_fast(hp_pos, h_pos, cutout_boxes)
            strad_neg = _hull_straddles_cutout_walls(pts_neg, h_neg, cutout_boxes) if pen_neg else False
            strad_pos = _hull_straddles_cutout_walls(pts_pos, h_pos, cutout_boxes) if pen_pos else False
            strad_cnt = int(strad_neg) + int(strad_pos)
            if strad_cnt == 0 and (not pen_neg or not pen_pos):
                cutout_bonus = 0.82
            elif not pen_neg or not pen_pos:
                cutout_bonus = 0.52
            elif strad_cnt <= 1:
                cutout_bonus = 0.34

        h_neg.free()
        h_pos.free()

        hull_vol_drop_m3 = max(0.0, parent_vol - (eval_neg["volume"] + eval_pos["volume"]))
        err_vol_drop_m3 = max(0.0, parent_err_vol - (eval_neg["error_vol"] + eval_pos["error_vol"]))

        vol_gain = hull_vol_drop_m3 / parent_vol
        err_vol_gain = err_vol_drop_m3 / parent_err_vol
        max_gain = (parent_max - max(eval_neg["max_err"], eval_pos["max_err"])) / parent_max

        window_bonus = 0.0
        parent_tw = float(parent_eval.get("through_window_area", 0.0))
        if parent_tw > 0.03 * total_area:
            tw_neg = float(eval_neg.get("through_window_area", 0.0))
            tw_pos = float(eval_pos.get("through_window_area", 0.0))
            tw_gain = max(0.0, parent_tw - (tw_neg + tw_pos)) / max(1e-6, parent_tw)
            window_bonus += 0.30 * tw_gain
            if min(tw_neg, tw_pos) <= 0.05 * parent_tw and min(eval_neg["max_err"], eval_pos["max_err"]) <= 0.38 * parent_max:
                window_bonus += 0.22

        exact_score = (0.48 * vol_gain + 0.40 * err_vol_gain + 0.12 * max_gain + window_bonus + cutout_bonus) * (0.82 + 0.18 * balance)
        if preserves_solid_core:
            if exact_score > best_exact_score:
                best_exact_score = exact_score
                best_choice = (n_vec, float(c))
        elif parent_eval.get("cutout_straddle", False) and exact_score > best_fallback_score:
            best_fallback_score = exact_score
            best_fallback_choice = (n_vec, float(c))

    return best_choice if best_choice is not None else best_fallback_choice


def bisect_piece_bm(piece_bm, plane_no_vec, plane_c):
    plane_co = plane_no_vec * plane_c

    bm_neg = piece_bm.copy()
    geom_neg = bm_neg.verts[:] + bm_neg.edges[:] + bm_neg.faces[:]
    bmesh.ops.bisect_plane(
        bm_neg,
        geom=geom_neg,
        dist=1e-6,
        plane_co=plane_co,
        plane_no=plane_no_vec,
        clear_outer=True,
        clear_inner=False,
    )

    bm_pos = piece_bm.copy()
    geom_pos = bm_pos.verts[:] + bm_pos.edges[:] + bm_pos.faces[:]
    bmesh.ops.bisect_plane(
        bm_pos,
        geom=geom_pos,
        dist=1e-6,
        plane_co=plane_co,
        plane_no=plane_no_vec,
        clear_outer=False,
        clear_inner=True,
    )

    for sub in (bm_neg, bm_pos):
        loose_v = [v for v in sub.verts if not v.link_faces and not v.link_edges]
        if loose_v:
            bmesh.ops.delete(sub, geom=loose_v, context='VERTS')
        _sync_bm_indices(sub)
        sub.normal_update()

    if len(bm_neg.verts) < 3 or len(bm_pos.verts) < 3 or len(bm_neg.faces) == 0 or len(bm_pos.faces) == 0:
        bm_neg.free()
        bm_pos.free()
        return None, None

    return bm_neg, bm_pos


def _find_connected_face_components(bm):
    _sync_bm_indices(bm)
    visited = [False] * len(bm.faces)
    comps = []
    for f in bm.faces:
        if visited[f.index]:
            continue
        stack = [f]
        visited[f.index] = True
        cur = []
        while stack:
            cf = stack.pop()
            cur.append(cf.index)
            for e in cf.edges:
                for nf in e.link_faces:
                    if not visited[nf.index]:
                        visited[nf.index] = True
                        stack.append(nf)
        comps.append(cur)
    return comps


def separate_macro_islands(bm, ship_diag, min_detail_pct=0.5, separate_islands=True, island_gap=0.10):
    _sync_bm_indices(bm)
    if len(bm.faces) == 0:
        return []

    comp_faces = _find_connected_face_components(bm)

    min_diag = (max(0.0, float(min_detail_pct)) / 100.0) * ship_diag
    kept_comps = []
    for f_indices in comp_faces:
        v_map = {}
        tris = []
        for fi in f_indices:
            f = bm.faces[fi]
            fv = f.verts
            if len(fv) < 3:
                continue
            loc_idx = []
            for v in fv:
                li = v_map.get(v.index)
                if li is None:
                    li = len(v_map)
                    v_map[v.index] = li
                loc_idx.append(li)
            for k in range(1, len(loc_idx) - 1):
                tris.append((loc_idx[0], loc_idx[k], loc_idx[k + 1]))
        if not v_map or not tris:
            continue
        verts_seq = [None] * len(v_map)
        for vi, li in v_map.items():
            verts_seq[li] = bm.verts[vi].co[:]
        pts = np.array(verts_seq, dtype=np.float64)
        bmin = np.min(pts, axis=0)
        bmax = np.max(pts, axis=0)
        cdiag = float(np.linalg.norm(bmax - bmin))
        if cdiag >= min_diag or len(comp_faces) == 1:
            proj_13 = pts @ _DIRS_13
            dop_min = np.min(proj_13, axis=0)
            dop_max = np.max(proj_13, axis=0)
            kept_comps.append((f_indices, dop_min, dop_max, verts_seq, tris))

    if not kept_comps:
        all_idx = [i for sub in comp_faces for i in sub]
        return [_extract_sub_bm_by_faces(bm, all_idx)]

    if not separate_islands or len(kept_comps) == 1:
        merged_idx = [i for f_indices, _, _, _, _ in kept_comps for i in f_indices]
        return [_extract_sub_bm_by_faces(bm, merged_idx)]

    eff_gap = max(float(island_gap), min(0.65, 0.00035 * ship_diag))
    half_gap = 0.5 * eff_gap
    n_c = len(kept_comps)
    parent = list(range(n_c))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    dmins = np.array([c[1] - half_gap for c in kept_comps], dtype=np.float64)
    dmaxs = np.array([c[2] + half_gap for c in kept_comps], dtype=np.float64)
    bvh_cache = [None] * n_c

    def get_comp_bvh(idx):
        b = bvh_cache[idx]
        if b is None:
            _, _, _, v_seq, t_seq = kept_comps[idx]
            b = BVHTree.FromPolygons(v_seq, t_seq, epsilon=half_gap)
            bvh_cache[idx] = b
        return b

    for i in range(n_c - 1):
        ov = np.all((dmins[i] <= dmaxs[i + 1:]) & (dmaxs[i] >= dmins[i + 1:]), axis=1)
        cand_offs = np.nonzero(ov)[0]
        if len(cand_offs) == 0:
            continue
        bvh_i = None
        for off in cand_offs:
            j = i + 1 + int(off)
            ri, rj = find(i), find(j)
            if ri == rj:
                continue
            if bvh_i is None:
                bvh_i = get_comp_bvh(i)
            bvh_j = get_comp_bvh(j)
            if bvh_i.overlap(bvh_j):
                parent[rj] = ri

    groups = {}
    for i, (f_indices, _, _, _, _) in enumerate(kept_comps):
        r = find(i)
        groups.setdefault(r, []).extend(f_indices)

    out_bms = []
    for f_list in groups.values():
        sub = _extract_sub_bm_by_faces(bm, f_list)
        if len(sub.faces) > 0:
            out_bms.append(sub)
        else:
            sub.free()
    return out_bms


def _extract_sub_bm_by_faces(src_bm, face_indices):
    _sync_bm_indices(src_bm)
    sub = bmesh.new()
    vmap = {}
    for fi in face_indices:
        f = src_bm.faces[fi]
        f_vs = []
        for v in f.verts:
            nv = vmap.get(v.index)
            if nv is None:
                nv = sub.verts.new(v.co)
                vmap[v.index] = nv
            f_vs.append(nv)
        try:
            sub.faces.new(f_vs)
        except ValueError:
            pass
    _sync_bm_indices(sub)
    sub.normal_update()
    return sub


def get_local_symmetry_plane(ob, symmetry_frame, symmetry_axis, bm_for_bbox=None):
    ax_map = {
        'X': Vector((1.0, 0.0, 0.0)),
        'Y': Vector((0.0, 1.0, 0.0)),
        'Z': Vector((0.0, 0.0, 1.0)),
    }
    axis_vec = ax_map.get(symmetry_axis, Vector((1.0, 0.0, 0.0)))

    if symmetry_frame == 'LOCAL':
        return Vector((0.0, 0.0, 0.0)), axis_vec

    if symmetry_frame == 'BBOX' and bm_for_bbox is not None and len(bm_for_bbox.verts) > 0:
        pts = np.array([v.co[:] for v in bm_for_bbox.verts], dtype=np.float64)
        center = 0.5 * (np.min(pts, axis=0) + np.max(pts, axis=0))
        return Vector((float(center[0]), float(center[1]), float(center[2]))), axis_vec

    mw = ob.matrix_world
    try:
        mw_inv = mw.inverted()
    except ValueError:
        return Vector((0.0, 0.0, 0.0)), axis_vec

    local_co = mw_inv @ Vector((0.0, 0.0, 0.0))
    m3_t = mw.to_3x3().transposed()
    local_no = m3_t @ axis_vec
    if local_no.length < 1e-8:
        local_no = axis_vec
    else:
        local_no.normalize()
    return local_co, local_no


def partition_mesh_for_symmetry(clean_bm, plane_co, plane_no, sym_mode, tolerance_pct, ship_diag):
    work = clean_bm.copy()
    geom = work.verts[:] + work.edges[:] + work.faces[:]
    bmesh.ops.bisect_plane(
        work,
        geom=geom,
        dist=1e-6,
        plane_co=plane_co,
        plane_no=plane_no,
        clear_outer=False,
        clear_inner=False,
    )
    _sync_bm_indices(work)

    pos_idx = []
    neg_idx = []
    for f in work.faces:
        s = (f.calc_center_median() - plane_co).dot(plane_no)
        if s >= 0.0:
            pos_idx.append(f.index)
        else:
            neg_idx.append(f.index)

    if sym_mode == 'STRICT_POS':
        sym_bm = _extract_sub_bm_by_faces(work, pos_idx)
        work.free()
        return {"sym_bm": sym_bm, "sym_plane": (plane_co, plane_no), "asym_pos_bm": None, "asym_neg_bm": None}

    if sym_mode == 'STRICT_NEG':
        sym_bm = _extract_sub_bm_by_faces(work, neg_idx)
        work.free()
        return {"sym_bm": sym_bm, "sym_plane": (plane_co, -plane_no), "asym_pos_bm": None, "asym_neg_bm": None}

    pos_bm = _extract_sub_bm_by_faces(work, pos_idx)
    neg_bm = _extract_sub_bm_by_faces(work, neg_idx)

    if len(pos_bm.faces) == 0 or len(neg_bm.faces) == 0:
        pos_bm.free()
        neg_bm.free()
        return {"sym_bm": None, "sym_plane": (plane_co, plane_no), "asym_pos_bm": work, "asym_neg_bm": None}

    bvh_pos = BVHTree.FromBMesh(pos_bm, epsilon=1e-5)
    bvh_neg = BVHTree.FromBMesh(neg_bm, epsilon=1e-5)
    pos_bm.free()
    neg_bm.free()

    tol = max(1e-3, (float(tolerance_pct) / 100.0) * ship_diag)
    p0, n0 = plane_co, plane_no

    def reflect_pt(v):
        return v - 2.0 * (v - p0).dot(n0) * n0

    sym_pos_faces = []
    asym_pos_faces = []
    total_ship_area = sum(f.calc_area() for f in work.faces)

    for fi in pos_idx:
        f = work.faces[fi]
        rc = reflect_pt(f.calc_center_median())
        _, _, _, dist = bvh_neg.find_nearest(rc)
        if dist is not None and dist <= tol:
            sym_pos_faces.append(fi)
        else:
            v_hits = 0
            for v in f.verts:
                _, _, _, vd = bvh_neg.find_nearest(reflect_pt(v.co))
                if vd is not None and vd <= tol:
                    v_hits += 1
            if v_hits >= max(1, len(f.verts) - 1):
                sym_pos_faces.append(fi)
            else:
                asym_pos_faces.append(fi)

    asym_neg_faces = []
    for fi in neg_idx:
        f = work.faces[fi]
        rc = reflect_pt(f.calc_center_median())
        _, _, _, dist = bvh_pos.find_nearest(rc)
        if dist is None or dist > tol:
            v_hits = 0
            for v in f.verts:
                _, _, _, vd = bvh_pos.find_nearest(reflect_pt(v.co))
                if vd is not None and vd <= tol:
                    v_hits += 1
            if v_hits < max(1, len(f.verts) - 1):
                asym_neg_faces.append(fi)

    min_asym_area = 0.001 * total_ship_area
    if sum(work.faces[fi].calc_area() for fi in asym_pos_faces) < min_asym_area:
        sym_pos_faces.extend(asym_pos_faces)
        asym_pos_faces = []
    if sum(work.faces[fi].calc_area() for fi in asym_neg_faces) < min_asym_area:
        asym_neg_faces = []

    sym_bm = _extract_sub_bm_by_faces(work, sym_pos_faces) if sym_pos_faces else None
    asym_p_bm = _extract_sub_bm_by_faces(work, asym_pos_faces) if asym_pos_faces else None
    asym_n_bm = _extract_sub_bm_by_faces(work, asym_neg_faces) if asym_neg_faces else None
    work.free()

    return {
        "sym_bm": sym_bm,
        "sym_plane": (plane_co, plane_no),
        "asym_pos_bm": asym_p_bm,
        "asym_neg_bm": asym_n_bm,
    }


class _PieceNode:
    __slots__ = ("uid", "bm", "bvh", "hull_bm", "cut_planes", "eval_info", "ext_pts", "ext_nrms", "ext_areas", "micro_bms", "island_ids")

    def __init__(self, uid, bm, hull_bm, bvh, cut_planes, eval_info, ext_pts=None, ext_nrms=None, ext_areas=None, micro_bms=None, island_ids=None):
        self.uid = uid
        self.bm = bm
        self.hull_bm = hull_bm
        self.bvh = bvh
        self.cut_planes = cut_planes
        self.eval_info = eval_info
        self.ext_pts = ext_pts
        self.ext_nrms = ext_nrms
        self.ext_areas = ext_areas
        self.micro_bms = micro_bms if micro_bms is not None else ([bm] if bm is not None else [])
        self.island_ids = island_ids if island_ids is not None else frozenset((uid,))

    def free(self, free_micro=True):
        freed_ids = set()
        if self.bm is not None:
            if free_micro:
                freed_ids.add(id(self.bm))
                self.bm.free()
            self.bm = None
        if free_micro and self.micro_bms:
            for mb in self.micro_bms:
                if mb is not None and id(mb) not in freed_ids:
                    freed_ids.add(id(mb))
                    try:
                        mb.free()
                    except ReferenceError:
                        pass
            self.micro_bms = []
        if self.hull_bm is not None:
            self.hull_bm.free()
            self.hull_bm = None


def _node_split_priority(ev):
    vol_linear_eq = (max(0.0, ev["error_vol"])) ** (1.0 / 3.0)
    return vol_linear_eq * (0.65 + 0.35 * ev["max_err"] / max(1e-4, vol_linear_eq + ev["max_err"]))


def _reassign_outlier_subpatches(nodes, min_thickness, ship_diag, cutout_boxes=None):
    if len(nodes) < 2:
        return nodes

    hull_pts_map = {}
    hull_vol_map = {}
    hull_bmin = {}
    hull_bmax = {}
    hull_pen_map = {}
    pad = 0.06 * ship_diag
    cluster_half_gap = 0.5 * max(1e-2, min(1.0, 0.0015 * ship_diag))

    for nd in nodes:
        pts = np.array([v.co[:] for v in nd.hull_bm.verts], dtype=np.float64)
        hull_pts_map[nd.uid] = pts
        hull_vol_map[nd.uid] = nd.eval_info["volume"]
        hull_bmin[nd.uid] = np.min(pts, axis=0) - pad
        hull_bmax[nd.uid] = np.max(pts, axis=0) + pad
        hull_pen_map[nd.uid] = _hull_penetrates_any_cutout_fast(pts, nd.hull_bm, cutout_boxes) if cutout_boxes else False

    node_by_uid = {nd.uid: nd for nd in nodes}

    for uid in list(node_by_uid.keys()):
        nd = node_by_uid[uid]
        if cutout_boxes and hull_pen_map.get(uid, False) and not nd.eval_info.get("cutout_straddle", False):
            continue
        raw_comps = _find_connected_face_components(nd.bm)
        if len(raw_comps) <= 1:
            continue

        n_rc = len(raw_comps)
        rc_dmin = np.zeros((n_rc, 13), dtype=np.float64)
        rc_dmax = np.zeros((n_rc, 13), dtype=np.float64)
        rc_areas = np.zeros(n_rc, dtype=np.float64)
        rc_pts_list = []

        for ci, f_list in enumerate(raw_comps):
            v_set = set()
            a_sum = 0.0
            for fi in f_list:
                f = nd.bm.faces[fi]
                a_sum += f.calc_area()
                for v in f.verts:
                    v_set.add(v.index)
            c_pts = np.array([nd.bm.verts[vi].co[:] for vi in v_set], dtype=np.float64)
            rc_pts_list.append(c_pts)
            proj_13 = c_pts @ _DIRS_13
            rc_dmin[ci] = np.min(proj_13, axis=0) - cluster_half_gap
            rc_dmax[ci] = np.max(proj_13, axis=0) + cluster_half_gap
            rc_areas[ci] = a_sum

        uf_p = list(range(n_rc))
        def uf_find(x):
            while uf_p[x] != x:
                uf_p[x] = uf_p[uf_p[x]]
                x = uf_p[x]
            return x

        for i in range(n_rc - 1):
            ov = np.all((rc_dmin[i] <= rc_dmax[i + 1:]) & (rc_dmax[i] >= rc_dmin[i + 1:]), axis=1)
            for off in np.nonzero(ov)[0]:
                ri, rj = uf_find(i), uf_find(i + 1 + int(off))
                if ri != rj:
                    uf_p[rj] = ri

        macro_groups = {}
        for ci in range(n_rc):
            r = uf_find(ci)
            macro_groups.setdefault(r, []).append(ci)

        if len(macro_groups) <= 1:
            continue

        clusters = []
        for g_cis in macro_groups.values():
            g_faces = [fi for ci in g_cis for fi in raw_comps[ci]]
            g_pts = np.vstack([rc_pts_list[ci] for ci in g_cis])
            g_area = float(sum(rc_areas[ci] for ci in g_cis))
            clusters.append((g_area, g_faces, g_pts))

        clusters.sort(key=lambda x: x[0], reverse=True)
        keep_flags = [True] + [True] * (len(clusters) - 1)
        moved_any = False

        for sub_i in range(1, min(len(clusters), 7)):
            _, sub_faces, sub_pts = clusters[sub_i]
            s_min, s_max = np.min(sub_pts, axis=0), np.max(sub_pts, axis=0)

            rem_pts_list = [clusters[k][2] for k in range(len(clusters)) if k != sub_i and keep_flags[k]]
            if not rem_pts_list:
                continue
            rem_pts = np.vstack(rem_pts_list)
            rem_hull = build_clean_convex_hull_bm(rem_pts, min_thickness=min_thickness, weld_eps=1e-4)
            if rem_hull is None:
                continue
            if cutout_boxes and not hull_pen_map[uid]:
                rem_h_pts = np.array([v.co[:] for v in rem_hull.verts], dtype=np.float64)
                if _hull_penetrates_any_cutout_fast(rem_h_pts, rem_hull, cutout_boxes):
                    rem_hull.free()
                    continue
            vol_rem = abs(float(rem_hull.calc_volume()))
            rem_hull.free()

            if clusters[sub_i][0] > 0.12 * clusters[0][0] and vol_rem < 0.12 * hull_vol_map[uid]:
                continue

            vol_saved_here = hull_vol_map[uid] - vol_rem
            if vol_saved_here <= 1e-3:
                continue

            best_target_uid = None
            best_net_saving = 0.0
            best_new_target_hull = None

            for t_uid in node_by_uid:
                if t_uid == uid:
                    continue
                if node_by_uid[t_uid].island_ids.isdisjoint(nd.island_ids):
                    continue
                if not np.all((s_min <= hull_bmax[t_uid]) & (s_max >= hull_bmin[t_uid])):
                    continue
                comb_t_pts = np.vstack((hull_pts_map[t_uid], sub_pts))
                new_t_hull = build_clean_convex_hull_bm(comb_t_pts, min_thickness=min_thickness, weld_eps=1e-4)
                if new_t_hull is None:
                    continue
                if cutout_boxes:
                    nt_pts = np.array([v.co[:] for v in new_t_hull.verts], dtype=np.float64)
                    nt_pen = _hull_penetrates_any_cutout_fast(nt_pts, new_t_hull, cutout_boxes)
                    if nt_pen and ((not hull_pen_map[t_uid]) or _hull_straddles_cutout_walls(nt_pts, new_t_hull, cutout_boxes)):
                        new_t_hull.free()
                        continue
                vol_added = abs(float(new_t_hull.calc_volume())) - hull_vol_map[t_uid]
                net_saving = vol_saved_here - vol_added
                if net_saving > best_net_saving + 1e-2:
                    if best_new_target_hull is not None:
                        best_new_target_hull.free()
                    best_net_saving = net_saving
                    best_target_uid = t_uid
                    best_new_target_hull = new_t_hull
                else:
                    new_t_hull.free()

            if best_target_uid is not None and best_new_target_hull is not None:
                t_nd = node_by_uid[best_target_uid]
                if t_nd.bm is not None and nd.bm is not None:
                    sub_bm = _extract_sub_bm_by_faces(nd.bm, sub_faces)
                    _sync_bm_indices(t_nd.bm)
                    _sync_bm_indices(sub_bm)
                    added_v = [t_nd.bm.verts.new(v.co) for v in sub_bm.verts]
                    for f in sub_bm.faces:
                        try:
                            t_nd.bm.faces.new([added_v[v.index] for v in f.verts])
                        except ValueError:
                            pass
                    _sync_bm_indices(t_nd.bm)
                    t_nd.bm.normal_update()
                    t_nd.micro_bms = [t_nd.bm]
                    t_nd.island_ids = t_nd.island_ids | nd.island_ids
                    sub_bm.free()
                t_nd.hull_bm.free()
                t_nd.hull_bm = best_new_target_hull
                t_pts_new = np.array([v.co[:] for v in best_new_target_hull.verts], dtype=np.float64)
                hull_pts_map[best_target_uid] = t_pts_new
                hull_vol_map[best_target_uid] = abs(float(best_new_target_hull.calc_volume()))
                t_nd.eval_info["volume"] = hull_vol_map[best_target_uid]
                hull_bmin[best_target_uid] = np.min(t_pts_new, axis=0) - pad
                hull_bmax[best_target_uid] = np.max(t_pts_new, axis=0) + pad
                keep_flags[sub_i] = False
                moved_any = True

        if moved_any:
            final_keep_faces = [fi for k in range(len(clusters)) if keep_flags[k] for fi in clusters[k][1]]
            final_keep_pts = np.vstack([clusters[k][2] for k in range(len(clusters)) if keep_flags[k]])
            new_src_hull = build_clean_convex_hull_bm(final_keep_pts, min_thickness=min_thickness, weld_eps=1e-4)
            if new_src_hull is not None:
                if nd.bm is not None:
                    new_src_bm = _extract_sub_bm_by_faces(nd.bm, final_keep_faces)
                    nd.bm.free()
                    nd.bm = new_src_bm
                    nd.micro_bms = [new_src_bm]
                nd.hull_bm.free()
                nd.hull_bm = new_src_hull
                h_pts_new = np.array([v.co[:] for v in new_src_hull.verts], dtype=np.float64)
                hull_pts_map[uid] = h_pts_new
                hull_vol_map[uid] = abs(float(new_src_hull.calc_volume()))
                nd.eval_info["volume"] = hull_vol_map[uid]
                hull_bmin[uid] = np.min(h_pts_new, axis=0) - pad
                hull_bmax[uid] = np.max(h_pts_new, axis=0) + pad

    return list(node_by_uid.values())


def decompose_macro_mesh(
    src_bm,
    full_bvh,
    target_hulls,
    threshold_m,
    ship_diag,
    min_thickness,
    pocket_weight,
    search_quality,
    separate_islands,
    island_gap,
    min_detail_pct,
    initial_cut_planes=None,
    all_ext_pts=None,
    all_ext_nrms=None,
    all_ext_areas=None,
    sym_budget_info=None,
    oversplit_factor=3.0,
    cutout_boxes=None,
):
    if src_bm is None or len(src_bm.faces) == 0 or target_hulls < 1:
        return []

    init_cuts = list(initial_cut_planes) if initial_cut_planes else []
    islands = separate_macro_islands(
        src_bm,
        ship_diag=ship_diag,
        min_detail_pct=min_detail_pct,
        separate_islands=separate_islands,
        island_gap=island_gap,
    )
    if not islands:
        return []

    uid_counter = 0
    heap = []
    finished = []

    oversplit_thresh_m = 0.55 * threshold_m

    def make_node(p_bm, cuts, p_ext_pts=None, p_ext_nrms=None, p_ext_areas=None, isl_ids=None):
        nonlocal uid_counter
        pts = np.array([v.co[:] for v in p_bm.verts], dtype=np.float64)
        h_bm = build_clean_convex_hull_bm(pts, min_thickness=min_thickness)
        if h_bm is None:
            p_bm.free()
            return None
        p_bvh = BVHTree.FromBMesh(p_bm, epsilon=1e-5)
        ev = evaluate_hull_concavity(
            h_bm, p_bvh, full_bvh, cuts, ship_diag, pocket_weight=pocket_weight, max_samples=160,
            piece_ext_pts=p_ext_pts, piece_ext_nrms=p_ext_nrms, piece_ext_areas=p_ext_areas,
        )
        pen = False
        straddles = False
        if cutout_boxes:
            h_pts_chk = np.array([v.co[:] for v in h_bm.verts], dtype=np.float64)
            pen = _hull_penetrates_any_cutout_fast(h_pts_chk, h_bm, cutout_boxes)
            if pen:
                straddles = _hull_straddles_cutout_walls(pts, h_bm, cutout_boxes)
                if straddles:
                    ev["max_err"] = max(ev["max_err"], threshold_m * 4.0 + 0.05 * ship_diag)
                    ev["error_vol"] = ev["error_vol"] + (0.045 * ship_diag) ** 3
        ev["cutout_pen"] = pen
        ev["cutout_straddle"] = straddles
        uid_counter += 1
        return _PieceNode(uid_counter, p_bm, h_bm, p_bvh, cuts, ev, p_ext_pts, p_ext_nrms, p_ext_areas, island_ids=isl_ids)

    for isl_idx, isl_bm in enumerate(islands):
        isl_ext_p = isl_ext_n = isl_ext_a = None
        if all_ext_pts is not None and len(all_ext_pts) > 0:
            ipts = np.array([v.co[:] for v in isl_bm.verts], dtype=np.float64)
            pad = max(1e-3, 0.005 * ship_diag)
            imin, imax = np.min(ipts, axis=0) - pad, np.max(ipts, axis=0) + pad
            msk = np.all((all_ext_pts >= imin) & (all_ext_pts <= imax), axis=1)
            isl_ext_p, isl_ext_n = all_ext_pts[msk], all_ext_nrms[msk]
            if all_ext_areas is not None:
                isl_ext_a = all_ext_areas[msk]
        node = make_node(isl_bm, list(init_cuts), isl_ext_p, isl_ext_n, isl_ext_a, isl_ids=frozenset((isl_idx,)))
        if node is not None:
            if node.eval_info["max_err"] <= oversplit_thresh_m:
                finished.append(node)
            else:
                heapq.heappush(heap, (-_node_split_priority(node.eval_info), node.uid, node))

    eff_mult = max(1.0, float(oversplit_factor))
    split_cap = min(280, len(islands) + max(int(math.ceil(target_hulls * eff_mult)), target_hulls + 10))

    while heap and (len(heap) + len(finished)) < split_cap:
        _, _, worst_node = heapq.heappop(heap)
        if worst_node.eval_info["max_err"] <= oversplit_thresh_m:
            finished.append(worst_node)
            continue

        split = find_best_split_plane(
            worst_node.bm,
            worst_node.eval_info,
            worst_node.bvh,
            full_bvh,
            worst_node.cut_planes,
            ship_diag=ship_diag,
            min_thickness=min_thickness,
            pocket_weight=pocket_weight,
            search_quality=search_quality,
            piece_ext_pts=worst_node.ext_pts,
            piece_ext_nrms=worst_node.ext_nrms,
            piece_ext_areas=worst_node.ext_areas,
            cutout_boxes=cutout_boxes,
        )
        if split is None:
            finished.append(worst_node)
            continue

        n_vec, c_val = split
        bm_neg, bm_pos = bisect_piece_bm(worst_node.bm, n_vec, c_val)
        if bm_neg is None or bm_pos is None:
            finished.append(worst_node)
            continue

        cuts_neg = worst_node.cut_planes + [(n_vec, c_val)]
        cuts_pos = worst_node.cut_planes + [(-n_vec, -c_val)]
        ext_neg_p = ext_neg_n = ext_neg_a = None
        ext_pos_p = ext_pos_n = ext_pos_a = None
        if worst_node.ext_pts is not None and len(worst_node.ext_pts) > 0:
            n_np = np.array(n_vec[:], dtype=np.float64)
            ed = worst_node.ext_pts @ n_np - c_val
            m_neg = ed <= 0.0
            ext_neg_p, ext_neg_n = worst_node.ext_pts[m_neg], worst_node.ext_nrms[m_neg]
            ext_pos_p, ext_pos_n = worst_node.ext_pts[~m_neg], worst_node.ext_nrms[~m_neg]
            if worst_node.ext_areas is not None:
                ext_neg_a = worst_node.ext_areas[m_neg]
                ext_pos_a = worst_node.ext_areas[~m_neg]
        parent_isl_ids = worst_node.island_ids
        cnode_neg = make_node(bm_neg, cuts_neg, ext_neg_p, ext_neg_n, ext_neg_a, isl_ids=parent_isl_ids)
        cnode_pos = make_node(bm_pos, cuts_pos, ext_pos_p, ext_pos_n, ext_pos_a, isl_ids=parent_isl_ids)
        if cnode_neg is None or cnode_pos is None:
            if cnode_neg is not None:
                cnode_neg.free()
            if cnode_pos is not None:
                cnode_pos.free()
            finished.append(worst_node)
            continue

        worst_node.free()
        for cnode in (cnode_neg, cnode_pos):
            if cnode.eval_info["max_err"] <= oversplit_thresh_m or len(cnode.bm.faces) < 3:
                finished.append(cnode)
            else:
                heapq.heappush(heap, (-_node_split_priority(cnode.eval_info), cnode.uid, cnode))

    while heap:
        _, _, rem = heapq.heappop(heap)
        finished.append(rem)

    nodes = finished

    if cutout_boxes:
        pen_queue = [nd for nd in nodes if nd.eval_info.get("cutout_straddle", False)]
        if pen_queue:
            clean_nodes = [nd for nd in nodes if not nd.eval_info.get("cutout_straddle", False)]
            extra_splits = 0
            while pen_queue and extra_splits < 24:
                wnd = pen_queue.pop(0)
                if len(wnd.bm.faces) < 3:
                    clean_nodes.append(wnd)
                    continue
                sp = find_best_split_plane(
                    wnd.bm,
                    wnd.eval_info,
                    wnd.bvh,
                    full_bvh,
                    wnd.cut_planes,
                    ship_diag=ship_diag,
                    min_thickness=min_thickness,
                    pocket_weight=pocket_weight,
                    search_quality=search_quality,
                    piece_ext_pts=wnd.ext_pts,
                    piece_ext_nrms=wnd.ext_nrms,
                    piece_ext_areas=wnd.ext_areas,
                    cutout_boxes=cutout_boxes,
                )
                if sp is None:
                    clean_nodes.append(wnd)
                    continue
                nv, cv = sp
                b_neg, b_pos = bisect_piece_bm(wnd.bm, nv, cv)
                if b_neg is None or b_pos is None:
                    clean_nodes.append(wnd)
                    continue
                c_neg = wnd.cut_planes + [(nv, cv)]
                c_pos = wnd.cut_planes + [(-nv, -cv)]
                en_p = en_n = en_a = ep_p = ep_n = ep_a = None
                if wnd.ext_pts is not None and len(wnd.ext_pts) > 0:
                    n_np = np.array(nv[:], dtype=np.float64)
                    ed = wnd.ext_pts @ n_np - cv
                    mn = ed <= 0.0
                    en_p, en_n = wnd.ext_pts[mn], wnd.ext_nrms[mn]
                    ep_p, ep_n = wnd.ext_pts[~mn], wnd.ext_nrms[~mn]
                    if wnd.ext_areas is not None:
                        en_a, ep_a = wnd.ext_areas[mn], wnd.ext_areas[~mn]
                p_isl = wnd.island_ids
                cn_neg = make_node(b_neg, c_neg, en_p, en_n, en_a, isl_ids=p_isl)
                cn_pos = make_node(b_pos, c_pos, ep_p, ep_n, ep_a, isl_ids=p_isl)
                if cn_neg is None or cn_pos is None:
                    if cn_neg is not None:
                        cn_neg.free()
                    if cn_pos is not None:
                        cn_pos.free()
                    clean_nodes.append(wnd)
                    continue
                wnd.free()
                extra_splits += 1
                for cn in (cn_neg, cn_pos):
                    if cn.eval_info.get("cutout_straddle", False) and len(cn.bm.faces) >= 3:
                        pen_queue.append(cn)
                    else:
                        clean_nodes.append(cn)
            clean_nodes.extend(pen_queue)
            nodes = clean_nodes

    if len(nodes) > 2:
        nodes = _reassign_outlier_subpatches(nodes, min_thickness=min_thickness, ship_diag=ship_diag, cutout_boxes=cutout_boxes)

    if len(nodes) > 1:
        nodes = _bottom_up_merge_nodes(
            nodes,
            full_bvh=full_bvh,
            target_hulls=target_hulls,
            threshold_m=threshold_m,
            ship_diag=ship_diag,
            min_thickness=min_thickness,
            pocket_weight=pocket_weight,
            sym_budget_info=sym_budget_info,
            cutout_boxes=cutout_boxes,
        )

    if len(nodes) > 1:
        nodes = _relax_final_hull_boundaries(
            nodes,
            full_bvh=full_bvh,
            min_thickness=min_thickness,
            ship_diag=ship_diag,
            pocket_weight=pocket_weight,
            sym_budget_info=sym_budget_info,
            cutout_boxes=cutout_boxes,
        )

    results = []
    for nd in nodes:
        pts = np.array([v.co[:] for v in nd.hull_bm.verts], dtype=np.float64)
        h_bm = nd.hull_bm
        nd.hull_bm = None
        cuts = nd.cut_planes
        nd.free()
        results.append((h_bm, pts, cuts))

    return results


def _can_piece_fuse_centerline(pts, hull_bm, h_cuts, sym_budget_info, min_thickness, ship_diag):
    if sym_budget_info is None:
        return False, []

    sym_co, sym_no, fuse_centerline, threshold_m = sym_budget_info[:4]
    full_bvh = sym_budget_info[5] if len(sym_budget_info) >= 6 else None
    pocket_weight = sym_budget_info[6] if len(sym_budget_info) >= 7 else 0.75
    cutout_boxes = sym_budget_info[7] if len(sym_budget_info) >= 8 else None

    if not fuse_centerline:
        return False, []

    center_tol = max(1e-3, 0.004 * ship_diag)
    p0 = np.array(sym_co[:], dtype=np.float64)
    n0 = np.array(sym_no[:], dtype=np.float64)
    signed_d = (pts - p0) @ n0
    if float(np.min(np.abs(signed_d))) > center_tol:
        return False, []

    mir_pts = pts - 2.0 * signed_d[:, None] * n0[None, :]
    fused_bm = build_clean_convex_hull_bm(np.vstack((pts, mir_pts)), min_thickness=min_thickness)
    if fused_bm is None:
        return False, []

    if cutout_boxes:
        half_pen = _hull_penetrates_any_cutout_fast(pts, hull_bm, cutout_boxes)
        fused_pts = np.array([vt.co[:] for vt in fused_bm.verts], dtype=np.float64)
        fused_pen = _hull_penetrates_any_cutout_fast(fused_pts, fused_bm, cutout_boxes)
        if fused_pen:
            fused_strad = _hull_straddles_cutout_walls(fused_pts, fused_bm, cutout_boxes)
            if (not half_pen) or fused_strad:
                fused_bm.free()
                return False, []

    fused_vol = abs(float(fused_bm.calc_volume()))
    half_vol = max(1e-6, abs(float(hull_bm.calc_volume())))
    if fused_vol > 2.15 * half_vol + 1e-4:
        fused_bm.free()
        return False, []

    sym_c = sym_co.dot(sym_no)
    non_sym_cuts = []
    for cn, cc in (h_cuts or ()):
        if cn.dot(-sym_no) > 0.99 and abs(cc - (-sym_c)) < 1e-2 * ship_diag:
            continue
        non_sym_cuts.append((cn, cc))
        rn = cn - 2.0 * cn.dot(sym_no) * sym_no
        rc = cc - 2.0 * cn.dot(sym_no) * sym_co.dot(sym_no)
        if rn.dot(cn) < 0.999 or abs(rc - cc) > 1e-4:
            non_sym_cuts.append((rn, rc))

    if full_bvh is not None:
        ev_half = evaluate_hull_concavity(
            hull_bm, full_bvh, full_bvh, h_cuts or [], ship_diag,
            pocket_weight=pocket_weight, max_samples=80
        )
        ev_fused = evaluate_hull_concavity(
            fused_bm, full_bvh, full_bvh, non_sym_cuts, ship_diag,
            pocket_weight=pocket_weight, max_samples=120
        )
        allowed_fused_err = max(threshold_m * 1.15, ev_half["max_err"] * 1.12, 0.005 * ship_diag)
        if ev_fused["max_err"] > allowed_fused_err:
            fused_bm.free()
            return False, []

    fused_bm.free()
    return True, non_sym_cuts


def _estimate_node_output_cost(pts, hull_bm, sym_budget_info, min_thickness, ship_diag, h_cuts=None):
    if sym_budget_info is None:
        return 1
    can_fuse, _ = _can_piece_fuse_centerline(pts, hull_bm, h_cuts, sym_budget_info, min_thickness, ship_diag)
    return 1 if can_fuse else 2


def _compute_merge_void_penalty(comb_pts, comb_vol, vol1, vol2, p1, p2, full_bvh, min_thickness, ship_diag):
    sum_vol = max(1e-6, float(vol1) + float(vol2))
    added_hull_vol = max(0.0, float(comb_vol) - sum_vol)
    bloat_ratio = float(comb_vol) / sum_vol

    best_obb_vol = 1e30
    best_spans = (1.0, 1.0, 1.0)
    best_thin_axis = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    for R in _FIXED_FRAMES:
        proj = comb_pts @ R
        sp = np.maximum(1e-4, np.max(proj, axis=0) - np.min(proj, axis=0))
        v_box = float(sp[0] * sp[1] * sp[2])
        if v_box < best_obb_vol:
            best_obb_vol = v_box
            order = np.argsort(sp)
            best_spans = (float(sp[order[0]]), float(sp[order[1]]), float(sp[order[2]]))
            best_thin_axis = R[:, int(order[0])]

    s0, s1, s2 = best_spans
    s0 = max(s0, float(min_thickness), 1e-4)

    rel_mult = 1.0 + 2.4 * (max(0.0, bloat_ratio - 1.20) ** 2)
    thin_mult = 1.0
    if bloat_ratio > 1.18:
        thin_mult = max(1.0, min(28.0, 0.55 * (s1 / s0)))

    bridges_void = False
    void_penalty_m3 = 0.0
    if full_bvh is not None and p1 is not None and p2 is not None and len(p1) > 0 and len(p2) > 0:
        c1 = np.mean(p1, axis=0)
        c2 = np.mean(p2, axis=0)
        mid_c = 0.5 * (c1 + c2)
        c_span = float(np.linalg.norm(c2 - c1))
        mid_v = Vector((float(mid_c[0]), float(mid_c[1]), float(mid_c[2])))
        _, _, _, dist_mid = full_bvh.find_nearest(mid_v)
        min_void_clear = max(2.5 * float(min_thickness), 0.0022 * float(ship_diag))
        if dist_mid is not None and float(dist_mid) > min_void_clear:
            ta_v = Vector((float(best_thin_axis[0]), float(best_thin_axis[1]), float(best_thin_axis[2])))
            ray_len = max(s0 * 1.5, float(dist_mid) * 1.25)
            h_pos, n_pos, _, _ = full_bvh.ray_cast(mid_v, ta_v, ray_len)
            h_neg, n_neg, _, _ = full_bvh.ray_cast(mid_v, -ta_v, ray_len)
            open_pos = (h_pos is None) or (n_pos.dot(ta_v) < 0.05)
            open_neg = (h_neg is None) or (n_neg.dot(-ta_v) < 0.05)
            if open_pos and open_neg:
                bridges_void = True
                if bloat_ratio > 1.12:
                    void_penalty_m3 = 3.5 * (2.0 * float(dist_mid)) * max(c_span, 0.35 * s2) * max(s1, c_span)

    eff_added_vol = added_hull_vol * rel_mult * thin_mult + void_penalty_m3
    return eff_added_vol, bloat_ratio, bridges_void


def _bottom_up_merge_nodes(
    nodes,
    full_bvh,
    target_hulls,
    threshold_m,
    ship_diag,
    min_thickness,
    pocket_weight,
    sym_budget_info=None,
    cutout_boxes=None,
):
    seam_half_gap = 0.5 * max(1e-2, 0.004 * ship_diag)
    cross_half_gap = 0.5 * max(1e-2, 0.025 * ship_diag)
    cut_tol = _get_cut_cap_tol(ship_diag)

    active = {nd.uid: nd for nd in nodes}
    cache_pts = {}
    cache_dmin = {}
    cache_dmax = {}
    cache_slot_cost = {}
    cache_pen = {}

    for uid, nd in active.items():
        pts = np.array([v.co[:] for v in nd.hull_bm.verts], dtype=np.float64)
        cache_pts[uid] = pts
        proj13 = pts @ _DIRS_13
        cache_dmin[uid] = np.min(proj13, axis=0)
        cache_dmax[uid] = np.max(proj13, axis=0)
        cache_slot_cost[uid] = _estimate_node_output_cost(
            pts, nd.hull_bm, sym_budget_info, min_thickness, ship_diag, h_cuts=nd.cut_planes
        )
        cache_pen[uid] = _hull_penetrates_any_cutout_fast(pts, nd.hull_bm, cutout_boxes) if cutout_boxes else False

    use_exact_slots = sym_budget_info is not None and len(sym_budget_info) >= 5
    max_total_slots = sym_budget_info[4] if use_exact_slots else target_hulls

    def current_budget_used():
        if use_exact_slots:
            return sum(cache_slot_cost.values())
        return len(active)

    pair_heap = []
    uids = list(active.keys())

    def try_queue_pair(u1, u2, stage_mode=0):
        if u1 >= u2 or u1 not in active or u2 not in active:
            return
        n1, n2 = active[u1], active[u2]
        same_island = not n1.island_ids.isdisjoint(n2.island_ids)
        if stage_mode == 0:
            if not same_island:
                return
            if not np.all((cache_dmin[u1] - seam_half_gap <= cache_dmax[u2] + seam_half_gap) & (cache_dmax[u1] + seam_half_gap >= cache_dmin[u2] - seam_half_gap)):
                return
        elif stage_mode == 1:
            if not np.all((cache_dmin[u1] - cross_half_gap <= cache_dmax[u2] + cross_half_gap) & (cache_dmax[u1] + cross_half_gap >= cache_dmin[u2] - cross_half_gap)):
                return

        p1, p2 = cache_pts[u1], cache_pts[u2]
        comb_pts = np.vstack((p1, p2))
        comb_hull = build_clean_convex_hull_bm(comb_pts, min_thickness=min_thickness, weld_eps=0.0)
        if comb_hull is None:
            return

        comb_vol = abs(float(comb_hull.calc_volume()))
        eff_added_vol, bloat_ratio, bridges_void = _compute_merge_void_penalty(
            comb_pts, comb_vol, n1.eval_info["volume"], n2.eval_info["volume"],
            p1, p2, full_bvh, min_thickness, ship_diag
        )
        if not same_island and (bridges_void or bloat_ratio > 1.30):
            eff_added_vol *= 3.0

        penetrates_cutout = False
        if cutout_boxes:
            ch_pts = np.array([vt.co[:] for vt in comb_hull.verts], dtype=np.float64)
            comb_pen = _hull_penetrates_any_cutout_fast(ch_pts, comb_hull, cutout_boxes)
            comb_strad = _hull_straddles_cutout_walls(ch_pts, comb_hull, cutout_boxes) if comb_pen else False
            if sym_budget_info is not None and not comb_strad:
                sym_co_m, sym_no_m = sym_budget_info[0], sym_budget_info[1]
                mir_pts_est = _mirror_points_np(ch_pts, sym_co_m, sym_no_m)
                if _points_aabb_overlaps_any_cutout(mir_pts_est, cutout_boxes):
                    mir_ch = mirror_hull_bm(comb_hull, sym_co_m, sym_no_m)
                    if _hull_penetrates_any_cutout_fast(mir_pts_est, mir_ch, cutout_boxes):
                        comb_pen = True
                        if _hull_straddles_cutout_walls(mir_pts_est, mir_ch, cutout_boxes):
                            comb_strad = True
                    mir_ch.free()
            if comb_pen and ((not cache_pen.get(u1, False)) or (not cache_pen.get(u2, False)) or comb_strad):
                penetrates_cutout = True
                bridges_void = True
                eff_added_vol += (0.60 * ship_diag) ** 3

        shared_cuts = []
        for p1_no, p1_c in n1.cut_planes:
            for p2_no, p2_c in n2.cut_planes:
                if p1_no.dot(p2_no) > 0.99 and abs(p1_c - p2_c) < 1e-3 * ship_diag:
                    shared_cuts.append((p1_no, p1_c))
                    break

        max_rec = 0.0
        rec_vol = 0.0
        if n1.ext_pts is not None and n2.ext_pts is not None:
            has1, has2 = len(n1.ext_pts) > 0, len(n2.ext_pts) > 0
            if has1 or has2:
                if has1 and has2:
                    comb_ext_p = np.vstack((n1.ext_pts, n2.ext_pts))
                    comb_ext_n = np.vstack((n1.ext_nrms, n2.ext_nrms))
                    comb_ext_a = np.concatenate((n1.ext_areas, n2.ext_areas)) if (n1.ext_areas is not None and n2.ext_areas is not None) else None
                elif has1:
                    comb_ext_p, comb_ext_n, comb_ext_a = n1.ext_pts, n1.ext_nrms, n1.ext_areas
                else:
                    comb_ext_p, comb_ext_n, comb_ext_a = n2.ext_pts, n2.ext_nrms, n2.ext_areas
                max_rec, _, rec_vol, _, _ = _compute_recess_depth_on_hull(
                    comb_hull, comb_ext_p, comb_ext_n, comb_ext_a, shared_cuts, cut_tol
                )
        comb_hull.free()

        est_max_err = max(n1.eval_info["max_err"], n2.eval_info["max_err"], max_rec)
        raw_cost_m3 = eff_added_vol + 0.75 * rec_vol
        est_slots_saved = 2 if (use_exact_slots and cache_slot_cost[u1] == 2 and cache_slot_cost[u2] == 2) else 1
        island_tier = 2 if penetrates_cutout else (0 if same_island else 1)
        rank_cost = raw_cost_m3 / float(est_slots_saved)
        heapq.heappush(pair_heap, (island_tier, rank_cost, raw_cost_m3, est_max_err, bloat_ratio, bridges_void, same_island, u1, u2, shared_cuts))

    for idx_i in range(len(uids)):
        for idx_j in range(idx_i + 1, len(uids)):
            try_queue_pair(uids[idx_i], uids[idx_j], stage_mode=0)

    next_uid = max(uids) + 1
    current_stage = 0

    while True:
        if not pair_heap:
            if current_budget_used() > max_total_slots and current_stage < 2 and len(active) > 1:
                current_stage += 1
                rem_uids = list(active.keys())
                for i in range(len(rem_uids)):
                    for j in range(i + 1, len(rem_uids)):
                        try_queue_pair(rem_uids[i], rem_uids[j], stage_mode=current_stage)
                continue
            else:
                break

        _, _, cost_m3, merged_max_err, bloat_ratio, bridges_void, same_island, u1, u2, shared_cuts = heapq.heappop(pair_heap)
        if u1 not in active or u2 not in active:
            continue

        need_budget_merge = current_budget_used() > max_total_slots
        tiny_bloat_limit = (0.006 * ship_diag) ** 3
        co_convex_merge = (
            same_island
            and (not bridges_void)
            and (bloat_ratio <= 1.16)
            and (merged_max_err <= 0.70 * threshold_m)
            and (cost_m3 <= tiny_bloat_limit)
        )
        if not (need_budget_merge or co_convex_merge):
            continue

        p1_prev, p2_prev = cache_pts[u1], cache_pts[u2]
        comb_pts = np.vstack((p1_prev, p2_prev))
        comb_hull = build_clean_convex_hull_bm(comb_pts, min_thickness=min_thickness, weld_eps=0.0)
        if comb_hull is None:
            continue

        new_pts = np.array([v.co[:] for v in comb_hull.verts], dtype=np.float64)
        new_slot_cost = _estimate_node_output_cost(
            new_pts, comb_hull, sym_budget_info, min_thickness, ship_diag, h_cuts=shared_cuts
        )
        if use_exact_slots and not co_convex_merge:
            slots_saved = (cache_slot_cost[u1] + cache_slot_cost[u2]) - new_slot_cost
            if slots_saved <= 0:
                comb_hull.free()
                continue

        n1 = active.pop(u1)
        n2 = active.pop(u2)
        cache_pts.pop(u1, None); cache_dmin.pop(u1, None); cache_dmax.pop(u1, None); cache_slot_cost.pop(u1, None); cache_pen.pop(u1, None)
        cache_pts.pop(u2, None); cache_dmin.pop(u2, None); cache_dmax.pop(u2, None); cache_slot_cost.pop(u2, None); cache_pen.pop(u2, None)

        comb_ext_p = comb_ext_n = comb_ext_a = None
        if n1.ext_pts is not None and n2.ext_pts is not None:
            has1, has2 = len(n1.ext_pts) > 0, len(n2.ext_pts) > 0
            if has1 and has2:
                comb_ext_p = np.vstack((n1.ext_pts, n2.ext_pts))
                comb_ext_n = np.vstack((n1.ext_nrms, n2.ext_nrms))
                if n1.ext_areas is not None and n2.ext_areas is not None:
                    comb_ext_a = np.concatenate((n1.ext_areas, n2.ext_areas))
            elif has1:
                comb_ext_p, comb_ext_n, comb_ext_a = n1.ext_pts, n1.ext_nrms, n1.ext_areas
            elif has2:
                comb_ext_p, comb_ext_n, comb_ext_a = n2.ext_pts, n2.ext_nrms, n2.ext_areas

        comb_vol = abs(float(comb_hull.calc_volume()))
        max_rec, mean_rec, rec_vol, _, _ = _compute_recess_depth_on_hull(
            comb_hull, comb_ext_p, comb_ext_n, comb_ext_a, shared_cuts, cut_tol
        )
        ev = {
            "volume": comb_vol,
            "max_err": max(merged_max_err, max_rec),
            "mean_err": mean_rec,
            "error_vol": rec_vol,
            "hotspots": [],
        }

        comb_micros = list(n1.micro_bms) + list(n2.micro_bms)
        comb_isl_ids = n1.island_ids | n2.island_ids
        n1.free(free_micro=False)
        n2.free(free_micro=False)

        new_nd = _PieceNode(
            next_uid, None, comb_hull, None, shared_cuts, ev,
            comb_ext_p, comb_ext_n, comb_ext_a, micro_bms=comb_micros, island_ids=comb_isl_ids
        )
        next_uid += 1
        active[new_nd.uid] = new_nd
        cache_pts[new_nd.uid] = new_pts
        proj13_new = new_pts @ _DIRS_13
        cache_dmin[new_nd.uid] = np.min(proj13_new, axis=0)
        cache_dmax[new_nd.uid] = np.max(proj13_new, axis=0)
        cache_slot_cost[new_nd.uid] = new_slot_cost
        cache_pen[new_nd.uid] = _hull_penetrates_any_cutout_fast(new_pts, comb_hull, cutout_boxes) if cutout_boxes else False

        for other_uid in list(active.keys()):
            if other_uid != new_nd.uid:
                u_a, u_b = (other_uid, new_nd.uid) if other_uid < new_nd.uid else (new_nd.uid, other_uid)
                try_queue_pair(u_a, u_b, stage_mode=current_stage)

    return list(active.values())


def _extract_combined_arrays_from_micros(micro_bms):
    v_parts = []
    e_parts = []
    fc_parts = []
    fa_parts = []
    v_offset = 0

    for mb in micro_bms:
        if mb is None or not mb.is_valid or len(mb.verts) == 0:
            continue
        v, e, fc, _, fa = _extract_bm_arrays(mb)
        if len(v) == 0:
            continue
        v_parts.append(v)
        if len(e) > 0:
            e_parts.append(e + v_offset)
        if len(fc) > 0:
            fc_parts.append(fc)
            fa_parts.append(fa)
        v_offset += len(v)

    if not v_parts:
        return (
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0, 2), dtype=np.int32),
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0,), dtype=np.float64),
        )

    verts = np.vstack(v_parts)
    edges = np.vstack(e_parts) if e_parts else np.zeros((0, 2), dtype=np.int32)
    f_cent = np.vstack(fc_parts) if fc_parts else np.zeros((0, 3), dtype=np.float64)
    f_area = np.concatenate(fa_parts) if fa_parts else np.zeros((0,), dtype=np.float64)
    return verts, edges, f_cent, f_area


def _split_arrays_by_plane(verts, edges, f_cent, f_area, n, c):
    v_dist = verts @ n - c
    neg_mask = v_dist <= 1e-6
    pos_mask = v_dist >= -1e-6

    if not np.any(neg_mask) or not np.any(pos_mask):
        return None, None

    neg_remap = np.full(len(verts), -1, dtype=np.int32)
    pos_remap = np.full(len(verts), -1, dtype=np.int32)
    v_neg_base = verts[neg_mask]
    v_pos_base = verts[pos_mask]
    neg_remap[neg_mask] = np.arange(len(v_neg_base), dtype=np.int32)
    pos_remap[pos_mask] = np.arange(len(v_pos_base), dtype=np.int32)

    if len(edges) > 0:
        e0 = edges[:, 0]
        e1 = edges[:, 1]
        d0 = v_dist[e0]
        d1 = v_dist[e1]

        e_neg_keep = edges[neg_mask[e0] & neg_mask[e1]]
        e_pos_keep = edges[pos_mask[e0] & pos_mask[e1]]
        e_neg_mapped = np.column_stack((neg_remap[e_neg_keep[:, 0]], neg_remap[e_neg_keep[:, 1]])) if len(e_neg_keep) else np.zeros((0, 2), dtype=np.int32)
        e_pos_mapped = np.column_stack((pos_remap[e_pos_keep[:, 0]], pos_remap[e_pos_keep[:, 1]])) if len(e_pos_keep) else np.zeros((0, 2), dtype=np.int32)

        cross = (d0 * d1) < -1e-12
        if np.any(cross):
            ce0 = e0[cross]
            ce1 = e1[cross]
            cd0 = d0[cross]
            cd1 = d1[cross]
            t = cd0 / (cd0 - cd1)
            v_cut = verts[ce0] + t[:, None] * (verts[ce1] - verts[ce0])
            n_cut = len(v_cut)

            cut_neg_idx = np.arange(len(v_neg_base), len(v_neg_base) + n_cut, dtype=np.int32)
            cut_pos_idx = np.arange(len(v_pos_base), len(v_pos_base) + n_cut, dtype=np.int32)
            v_neg = np.vstack((v_neg_base, v_cut))
            v_pos = np.vstack((v_pos_base, v_cut))

            neg_end = np.where(cd0 < 0.0, neg_remap[ce0], neg_remap[ce1])
            pos_end = np.where(cd0 > 0.0, pos_remap[ce0], pos_remap[ce1])
            e_neg_cut = np.column_stack((neg_end, cut_neg_idx))
            e_pos_cut = np.column_stack((pos_end, cut_pos_idx))

            edges_neg = np.vstack((e_neg_mapped, e_neg_cut)) if len(e_neg_mapped) else e_neg_cut
            edges_pos = np.vstack((e_pos_mapped, e_pos_cut)) if len(e_pos_mapped) else e_pos_cut
        else:
            v_neg, edges_neg = v_neg_base, e_neg_mapped
            v_pos, edges_pos = v_pos_base, e_pos_mapped
    else:
        v_neg, edges_neg = v_neg_base, np.zeros((0, 2), dtype=np.int32)
        v_pos, edges_pos = v_pos_base, np.zeros((0, 2), dtype=np.int32)

    if len(f_cent) > 0:
        f_dist = f_cent @ n - c
        fm_neg = f_dist <= 0.0
        fc_neg, fa_neg = f_cent[fm_neg], f_area[fm_neg]
        fc_pos, fa_pos = f_cent[~fm_neg], f_area[~fm_neg]
    else:
        fc_neg = fc_pos = np.zeros((0, 3), dtype=np.float64)
        fa_neg = fa_pos = np.zeros((0,), dtype=np.float64)

    return (v_neg, edges_neg, fc_neg, fa_neg), (v_pos, edges_pos, fc_pos, fa_pos)


def _merge_micro_bms_into_one(micro_bms):
    out = bmesh.new()
    for mb in micro_bms:
        if mb is None or not mb.is_valid or len(mb.faces) == 0:
            continue
        _sync_bm_indices(mb)
        added_v = [out.verts.new(v.co) for v in mb.verts]
        for f in mb.faces:
            try:
                out.faces.new([added_v[v.index] for v in f.verts])
            except ValueError:
                pass
    _sync_bm_indices(out)
    out.normal_update()
    return out


def _relax_final_hull_boundaries(nodes, full_bvh, min_thickness, ship_diag, pocket_weight=0.75, sym_budget_info=None, cutout_boxes=None):
    n_k = len(nodes)
    if n_k < 2:
        return nodes

    touch_pad = max(1e-2, 0.008 * ship_diag)
    use_exact_slots = sym_budget_info is not None and len(sym_budget_info) >= 5
    max_total_slots = sym_budget_info[4] if use_exact_slots else None

    cluster_bms = []
    geom_data = []
    h_pts_list = []
    bmins = []
    bmaxs = []
    vols = []
    err_vols = []
    slot_costs = []

    for nd in nodes:
        if nd.bm is not None and nd.bm.is_valid and len(nd.bm.faces) > 0:
            cbm = nd.bm.copy()
            _sync_bm_indices(cbm)
        elif nd.micro_bms:
            cbm = _merge_micro_bms_into_one(nd.micro_bms)
        else:
            cbm = nd.hull_bm.copy()
            _sync_bm_indices(cbm)
        cluster_bms.append(cbm)

        v, e, fc, _, fa = _extract_bm_arrays(cbm)
        geom_data.append((v, e, fc, fa))

        hp = np.array([vt.co[:] for vt in nd.hull_bm.verts], dtype=np.float64)
        h_pts_list.append(hp)
        bmins.append(np.min(hp, axis=0) - touch_pad)
        bmaxs.append(np.max(hp, axis=0) + touch_pad)

        cbvh = BVHTree.FromBMesh(cbm, epsilon=1e-5)
        ev0 = evaluate_hull_concavity(
            nd.hull_bm, cbvh, full_bvh, nd.cut_planes, ship_diag,
            pocket_weight=pocket_weight, max_samples=80,
            piece_ext_pts=nd.ext_pts, piece_ext_nrms=nd.ext_nrms, piece_ext_areas=nd.ext_areas,
        )
        vols.append(ev0["volume"])
        err_vols.append(ev0["error_vol"])
        slot_costs.append(
            _estimate_node_output_cost(hp, nd.hull_bm, sym_budget_info, min_thickness, ship_diag, h_cuts=nd.cut_planes)
        )

    for i in range(n_k):
        for j in range(i + 1, n_k):
            if nodes[i].island_ids.isdisjoint(nodes[j].island_ids):
                continue
            if not np.all((bmins[i] <= bmaxs[j]) & (bmaxs[i] >= bmins[j])):
                continue

            vi, ei, fci, fai = geom_data[i]
            vj, ej, fcj, faj = geom_data[j]
            if len(vi) < 4 or len(vj) < 4 or len(fci) == 0 or len(fcj) == 0:
                continue

            v_comb = np.vstack((vi, vj))
            e_comb = np.vstack((ei, ej + len(vi))) if (len(ei) and len(ej)) else (ei if len(ei) else (ej + len(vi) if len(ej) else np.zeros((0, 2), dtype=np.int32)))
            fc_comb = np.vstack((fci, fcj))
            fa_comb = np.concatenate((fai, faj))
            tot_a = float(np.sum(fa_comb))
            if tot_a <= 1e-9:
                continue

            ni, nj = nodes[i], nodes[j]
            has_ei = ni.ext_pts is not None and len(ni.ext_pts) > 0
            has_ej = nj.ext_pts is not None and len(nj.ext_pts) > 0
            if has_ei and has_ej:
                ext_p = np.vstack((ni.ext_pts, nj.ext_pts))
                ext_n = np.vstack((ni.ext_nrms, nj.ext_nrms))
                ext_a = np.concatenate((ni.ext_areas, nj.ext_areas)) if (ni.ext_areas is not None and nj.ext_areas is not None) else None
            elif has_ei:
                ext_p, ext_n, ext_a = ni.ext_pts, ni.ext_nrms, ni.ext_areas
            elif has_ej:
                ext_p, ext_n, ext_a = nj.ext_pts, nj.ext_nrms, nj.ext_areas
            else:
                ext_p = ext_n = ext_a = None

            shared_cuts = []
            for p1_no, p1_c in ni.cut_planes:
                for p2_no, p2_c in nj.cut_planes:
                    if p1_no.dot(p2_no) > 0.99 and abs(p1_c - p2_c) < 1e-3 * ship_diag:
                        shared_cuts.append((p1_no, p1_c))
                        break

            mu_i = np.mean(h_pts_list[i], axis=0)
            mu_j = np.mean(h_pts_list[j], axis=0)
            mu_i_solid = _is_point_inside_solid_ship(mu_i, full_bvh, ship_diag)
            mu_j_solid = _is_point_inside_solid_ship(mu_j, full_bvh, ship_diag)
            delta_mu = mu_j - mu_i
            d_len = float(np.linalg.norm(delta_mu))

            pca_f = _compute_pca_frame(fc_comb, fa_comb)
            obb_frames = _FIXED_FRAMES + (pca_f,)

            cand_axes = [
                np.array([1.0, 0.0, 0.0]),
                np.array([0.0, 1.0, 0.0]),
                np.array([0.0, 0.0, 1.0]),
                pca_f[:, 0], pca_f[:, 1], pca_f[:, 2],
                np.array([_S2, 0.0, _S2]), np.array([_S2, 0.0, -_S2]),
                np.array([_S2, _S2, 0.0]), np.array([_S2, -_S2, 0.0]),
                np.array([0.0, _S2, _S2]), np.array([0.0, _S2, -_S2]),
            ]
            if d_len > 1e-5:
                cand_axes.insert(0, delta_mu / d_len)

            quantiles = (0.22, 0.36, 0.46, 0.50, 0.54, 0.64, 0.78)
            screened = []
            for ax in cand_axes:
                ax_n = ax / max(1e-12, float(np.linalg.norm(ax)))
                proj = v_comb @ ax_n
                p_min, p_max = float(np.min(proj)), float(np.max(proj))
                if p_max - p_min < 1e-3:
                    continue
                for c_val in np.quantile(proj, quantiles):
                    c_f = float(c_val)
                    a_neg = float(np.sum(fa_comb[(fc_comb @ ax_n - c_f) < 0.0]))
                    if min(a_neg, tot_a - a_neg) < 0.05 * tot_a:
                        continue
                    sp_a, sp_b = _split_arrays_by_plane(v_comb, e_comb, fc_comb, fa_comb, ax_n, c_f)
                    if sp_a is None or sp_b is None or len(sp_a[0]) < 4 or len(sp_b[0]) < 4:
                        continue
                    obb_s = _min_obb_volume_proxy(sp_a[0], obb_frames) + _min_obb_volume_proxy(sp_b[0], obb_frames)
                    screened.append((obb_s, ax_n, c_f, sp_a[0], sp_b[0]))

            if not screened:
                continue
            screened.sort(key=lambda x: x[0])

            vol_before = vols[i] + vols[j]
            err_before = err_vols[i] + err_vols[j]
            score_before = vol_before + 1.25 * err_before
            best_score = score_before * 0.980
            best_plane = None

            vol_candidates = []
            for _, ax_n, c_f, pts_a_est, pts_b_est in screened[:5]:
                ha = build_clean_convex_hull_bm(pts_a_est, min_thickness=min_thickness, weld_eps=1e-4)
                hb = build_clean_convex_hull_bm(pts_b_est, min_thickness=min_thickness, weld_eps=1e-4)
                if ha is None or hb is None:
                    if ha is not None: ha.free()
                    if hb is not None: hb.free()
                    continue
                pa_chk = np.array([vt.co[:] for vt in ha.verts], dtype=np.float64)
                pb_chk = np.array([vt.co[:] for vt in hb.verts], dtype=np.float64)
                if cutout_boxes:
                    if _hull_penetrates_any_cutout_fast(pa_chk, ha, cutout_boxes) or _hull_penetrates_any_cutout_fast(pb_chk, hb, cutout_boxes):
                        ha.free(); hb.free()
                        continue
                if mu_i_solid or mu_j_solid:
                    ha_nos = np.array([f.normal[:] for f in ha.faces if f.normal.length_squared > 1e-8], dtype=np.float64)
                    hb_nos = np.array([f.normal[:] for f in hb.faces if f.normal.length_squared > 1e-8], dtype=np.float64)
                    if len(ha_nos) >= 4 and len(hb_nos) >= 4:
                        ha_ds = np.max(pa_chk @ ha_nos.T, axis=0)
                        hb_ds = np.max(pb_chk @ hb_nos.T, axis=0)
                        if mu_i_solid and (float(np.max(ha_nos @ mu_i - ha_ds)) > 5e-2 and float(np.max(hb_nos @ mu_i - hb_ds)) > 5e-2):
                            ha.free(); hb.free()
                            continue
                        if mu_j_solid and (float(np.max(ha_nos @ mu_j - ha_ds)) > 5e-2 and float(np.max(hb_nos @ mu_j - hb_ds)) > 5e-2):
                            ha.free(); hb.free()
                            continue
                va_est = abs(float(ha.calc_volume()))
                vb_est = abs(float(hb.calc_volume()))
                ha.free(); hb.free()
                if va_est + vb_est < vol_before * 0.995:
                    vol_candidates.append((va_est + vb_est, ax_n, c_f))

            if not vol_candidates:
                continue
            vol_candidates.sort(key=lambda x: x[0])

            comb_bm = _merge_micro_bms_into_one([cluster_bms[i], cluster_bms[j]])
            best_commit = None

            for _, ax_n, c_f in vol_candidates[:2]:
                n_vec = Vector((float(ax_n[0]), float(ax_n[1]), float(ax_n[2])))
                bm_a, bm_b = bisect_piece_bm(comb_bm, n_vec, c_f)
                if bm_a is None or bm_b is None:
                    continue
                hp_a_raw = np.array([vt.co[:] for vt in bm_a.verts], dtype=np.float64)
                hp_b_raw = np.array([vt.co[:] for vt in bm_b.verts], dtype=np.float64)
                ha = build_clean_convex_hull_bm(hp_a_raw, min_thickness=min_thickness, weld_eps=1e-4)
                hb = build_clean_convex_hull_bm(hp_b_raw, min_thickness=min_thickness, weld_eps=1e-4)
                if ha is None or hb is None:
                    bm_a.free(); bm_b.free()
                    if ha is not None: ha.free()
                    if hb is not None: hb.free()
                    continue

                cuts_a = shared_cuts + [(n_vec, c_f)]
                cuts_b = shared_cuts + [(-n_vec, -c_f)]

                hp_a = np.array([vt.co[:] for vt in ha.verts], dtype=np.float64)
                hp_b = np.array([vt.co[:] for vt in hb.verts], dtype=np.float64)
                if cutout_boxes:
                    pen_rel = (
                        _hull_penetrates_any_cutout_fast(hp_a, ha, cutout_boxes)
                        or _hull_penetrates_any_cutout_fast(hp_b, hb, cutout_boxes)
                    )
                    if not pen_rel and sym_budget_info is not None:
                        s_co, s_no = sym_budget_info[0], sym_budget_info[1]
                        mpa = _mirror_points_np(hp_a, s_co, s_no)
                        mpb = _mirror_points_np(hp_b, s_co, s_no)
                        if _points_aabb_overlaps_any_cutout(mpa, cutout_boxes) or _points_aabb_overlaps_any_cutout(mpb, cutout_boxes):
                            ma_m = mirror_hull_bm(ha, s_co, s_no)
                            mb_m = mirror_hull_bm(hb, s_co, s_no)
                            pen_rel = (
                                _hull_penetrates_any_cutout_fast(mpa, ma_m, cutout_boxes)
                                or _hull_penetrates_any_cutout_fast(mpb, mb_m, cutout_boxes)
                            )
                            ma_m.free(); mb_m.free()
                    if pen_rel:
                        bm_a.free(); bm_b.free(); ha.free(); hb.free()
                        continue
                sc_a = _estimate_node_output_cost(hp_a, ha, sym_budget_info, min_thickness, ship_diag, h_cuts=cuts_a)
                sc_b = _estimate_node_output_cost(hp_b, hb, sym_budget_info, min_thickness, ship_diag, h_cuts=cuts_b)
                if max_total_slots is not None:
                    if (sum(slot_costs) - slot_costs[i] - slot_costs[j] + sc_a + sc_b) > max_total_slots:
                        bm_a.free(); bm_b.free(); ha.free(); hb.free()
                        continue

                ea_p = ea_n = ea_a = eb_p = eb_n = eb_a = None
                if ext_p is not None and len(ext_p) > 0:
                    ed = ext_p @ ax_n - c_f
                    ma = ed <= 0.0
                    mb = ~ma
                    ea_p, ea_n = ext_p[ma], ext_n[ma]
                    eb_p, eb_n = ext_p[mb], ext_n[mb]
                    if ext_a is not None:
                        ea_a, eb_a = ext_a[ma], ext_a[mb]

                bvh_a = BVHTree.FromBMesh(bm_a, epsilon=1e-5)
                bvh_b = BVHTree.FromBMesh(bm_b, epsilon=1e-5)
                eva = evaluate_hull_concavity(
                    ha, bvh_a, full_bvh, cuts_a, ship_diag, pocket_weight=pocket_weight, max_samples=72,
                    piece_ext_pts=ea_p, piece_ext_nrms=ea_n, piece_ext_areas=ea_a,
                )
                evb = evaluate_hull_concavity(
                    hb, bvh_b, full_bvh, cuts_b, ship_diag, pocket_weight=pocket_weight, max_samples=72,
                    piece_ext_pts=eb_p, piece_ext_nrms=eb_n, piece_ext_areas=eb_a,
                )

                vol_after = eva["volume"] + evb["volume"]
                err_after = eva["error_vol"] + evb["error_vol"]
                score_after = vol_after + 1.25 * err_after

                if score_after < best_score and err_after <= err_before * 1.03 + 1e-2:
                    if best_commit is not None:
                        best_commit[0].free(); best_commit[1].free()
                        best_commit[2].free(); best_commit[3].free()
                    best_score = score_after
                    best_commit = (
                        bm_a, bm_b, ha, hb, hp_a, hp_b,
                        cuts_a, cuts_b, ea_p, ea_n, ea_a, eb_p, eb_n, eb_a,
                        eva["volume"], evb["volume"], eva["error_vol"], evb["error_vol"], sc_a, sc_b
                    )
                else:
                    bm_a.free(); bm_b.free(); ha.free(); hb.free()

            comb_bm.free()

            if best_commit is not None:
                (
                    bm_a, bm_b, ha, hb, hp_a, hp_b,
                    cuts_a, cuts_b, ea_p, ea_n, ea_a, eb_p, eb_n, eb_a,
                    va_v, vb_v, ea_err, eb_err, sc_a, sc_b
                ) = best_commit

                cluster_bms[i].free()
                cluster_bms[j].free()
                cluster_bms[i] = bm_a
                cluster_bms[j] = bm_b

                v_ai, e_ai, fc_ai, _, fa_ai = _extract_bm_arrays(bm_a)
                v_bj, e_bj, fc_bj, _, fa_bj = _extract_bm_arrays(bm_b)
                geom_data[i] = (v_ai, e_ai, fc_ai, fa_ai)
                geom_data[j] = (v_bj, e_bj, fc_bj, fa_bj)

                ni.hull_bm.free()
                nj.hull_bm.free()
                ni.hull_bm = ha
                nj.hull_bm = hb
                ni.cut_planes = cuts_a
                nj.cut_planes = cuts_b
                ni.ext_pts, ni.ext_nrms, ni.ext_areas = ea_p, ea_n, ea_a
                nj.ext_pts, nj.ext_nrms, nj.ext_areas = eb_p, eb_n, eb_a

                h_pts_list[i] = hp_a
                h_pts_list[j] = hp_b
                bmins[i] = np.min(hp_a, axis=0) - touch_pad
                bmaxs[i] = np.max(hp_a, axis=0) + touch_pad
                bmins[j] = np.min(hp_b, axis=0) - touch_pad
                bmaxs[j] = np.max(hp_b, axis=0) + touch_pad
                vols[i], vols[j] = va_v, vb_v
                err_vols[i], err_vols[j] = ea_err, eb_err
                slot_costs[i], slot_costs[j] = sc_a, sc_b

    for cbm in cluster_bms:
        cbm.free()

    return nodes


_BOX_FACE_DEFS = (
    (0, 1, 2, 3),
    (4, 7, 6, 5),
    (0, 4, 5, 1),
    (3, 2, 6, 7),
    (0, 3, 7, 4),
    (1, 5, 6, 2),
)


def _build_cutout_box_dict(l_bb, name="", is_dock=False, base_approach=0.0, top_face_idx=5):
    if len(l_bb) != 8:
        return None
    arr = np.array([v[:] for v in l_bb], dtype=np.float64)
    if np.linalg.norm(np.ptp(arr, axis=0)) < 1e-3:
        return None

    center = Vector(np.mean(arr, axis=0).tolist())
    planes = []
    face_quads = []
    for i0, i1, i2, i3 in _BOX_FACE_DEFS:
        p0, p1, p2, p3 = l_bb[i0], l_bb[i1], l_bb[i2], l_bb[i3]
        fc = 0.25 * (p0 + p1 + p2 + p3)
        fn = (p1 - p0).cross(p2 - p0)
        if fn.length < 1e-7:
            return None
        fn.normalize()
        if (fc - center).dot(fn) < 0.0:
            fn = -fn
        planes.append((fc, fn))
        face_quads.append((p0, p1, p2, p3))

    p_nos = np.array([fn[:] for _, fn in planes], dtype=np.float64)
    p_ds = np.array([float(fc.dot(fn)) for fc, fn in planes], dtype=np.float64)
    return {
        "name": name,
        "planes": planes,
        "face_quads": face_quads,
        "box_min": np.min(arr, axis=0),
        "box_max": np.max(arr, axis=0),
        "corners": arr,
        "l_bb": l_bb,
        "p_nos": p_nos,
        "p_ds": p_ds,
        "is_dock": bool(is_dock),
        "base_approach": float(base_approach),
        "top_face_idx": int(top_face_idx),
    }


def _unpack_cutout_box(box):
    if isinstance(box, dict):
        return (
            box["planes"],
            box["box_min"],
            box["box_max"],
            box["p_nos"],
            box["p_ds"],
            box["corners"],
            box["is_dock"],
            box["top_face_idx"],
        )
    planes, box_min, box_max = box
    p_nos = np.array([fn[:] for _, fn in planes], dtype=np.float64)
    p_ds = np.array([float(fc.dot(fn)) for fc, fn in planes], dtype=np.float64)
    corners = np.array([
        [box_min[0], box_min[1], box_min[2]],
        [box_min[0], box_min[1], box_max[2]],
        [box_min[0], box_max[1], box_max[2]],
        [box_min[0], box_max[1], box_min[2]],
        [box_max[0], box_min[1], box_min[2]],
        [box_max[0], box_min[1], box_max[2]],
        [box_max[0], box_max[1], box_max[2]],
        [box_max[0], box_max[1], box_min[2]],
    ], dtype=np.float64)
    return planes, box_min, box_max, p_nos, p_ds, corners, False, 5


def mark_cutout_box_skipexport(ob):
    if ob is None:
        return
    ob.hide_render = True
    layouts = getattr(bpy, "propertyGroupLayouts", None)
    if isinstance(layouts, dict):
        for group_name, attr_defs in layouts.items():
            grp = getattr(ob, group_name, None)
            if grp is not None and isinstance(attr_defs, (list, tuple)):
                for ad in attr_defs:
                    if isinstance(ad, dict) and ad.get("name") == "skipexport":
                        try:
                            setattr(grp, "skipexport", True)
                        except Exception:
                            pass
                        return


def _classify_dock_cutout_object(co_ob):
    tag = str(co_ob.get("x4_hull_cutout", "")).upper()
    if tag == "M_DOCK":
        return True, 115.0
    if tag == "S_DOCK":
        return True, 35.0
    if tag == "CUSTOM":
        return False, 0.0

    nl = co_ob.name.lower()
    if nl.startswith("m_dock") or ("dock" in nl and ("_m_" in nl or nl.endswith("_m"))):
        return True, 115.0
    if nl.startswith("s_dock") or ("dock" in nl and ("_s_" in nl or nl.endswith("_s"))):
        return True, 35.0
    if nl.startswith(("dockarea", "dockingbay")):
        return True, 80.0
    return False, 0.0


def collect_cutout_volumes_in_local_space(
    context,
    target_ob,
    protect_cutouts=True,
    protect_x4_docks=True,
    full_bvh=None,
    ship_pts=None,
    ship_diag=100.0,
):
    if not protect_cutouts and not protect_x4_docks:
        return [], []

    try:
        target_inv = target_ob.matrix_world.inverted()
    except ValueError:
        return [], []

    cutout_objs = set()
    if protect_cutouts:
        col = bpy.data.collections.get("Hull_Cutouts")
        if col is not None:
            for o in col.all_objects:
                if o != target_ob:
                    mark_cutout_box_skipexport(o)
                    cutout_objs.add(o)
        for o in context.scene.objects:
            if o != target_ob and ("_cutout" in o.name.lower() or "x4_hull_cutout" in o):
                mark_cutout_box_skipexport(o)
                cutout_objs.add(o)

    if protect_x4_docks:
        dock_prefixes = ("dockarea", "dockingbay", "launchtube")
        for o in context.scene.objects:
            if o == target_ob or o.type != 'MESH':
                continue
            nl = o.name.lower()
            if nl.startswith(dock_prefixes) and "_hull" not in nl and ".lod" not in nl and "wreck" not in nl:
                cutout_objs.add(o)

    candidates = []
    for co_ob in sorted(cutout_objs, key=lambda x: x.name.lower()):
        bb = [Vector(corner) for corner in co_ob.bound_box]
        if len(bb) != 8:
            continue
        xform = target_inv @ co_ob.matrix_world
        l_bb = [xform @ c for c in bb]
        is_dock, base_app = _classify_dock_cutout_object(co_ob)
        local_z_edge = (bb[1] - bb[0]).length
        z_scale = ((l_bb[1] - l_bb[0]).length / local_z_edge) if local_z_edge > 1e-5 else 1.0
        bdict = _build_cutout_box_dict(
            l_bb, name=co_ob.name, is_dock=is_dock, base_approach=base_app * z_scale, top_face_idx=5
        )
        if bdict is not None:
            vol_est = float(np.prod(np.maximum(1e-3, bdict["box_max"] - bdict["box_min"])))
            candidates.append((vol_est, bdict))

    candidates.sort(key=lambda x: (-x[0], x[1]["name"].lower()))

    raw_boxes = []
    for _, b_cur in candidates:
        enclosed = False
        for b_big in raw_boxes:
            signed_c = b_cur["corners"] @ b_big["p_nos"].T - b_big["p_ds"][None, :]
            if np.all(signed_c <= 1e-3):
                enclosed = True
                break
        if not enclosed:
            raw_boxes.append(b_cur)

    keepout_boxes = []
    for rbox in raw_boxes:
        if not rbox["is_dock"] or rbox["base_approach"] <= 0.0:
            keepout_boxes.append(rbox)
            continue

        top_idx = rbox["top_face_idx"]
        fc_top, fn_top = rbox["planes"][top_idx]
        p0, p1, p2, p3 = rbox["face_quads"][top_idx]

        eff_approach = rbox["base_approach"]
        if full_bvh is not None:
            probe_pts = [fc_top] + [fc_top.lerp(c, 0.70) for c in (p0, p1, p2, p3)]
            max_ray = max(250.0, 0.35 * float(ship_diag), eff_approach * 2.0)
            hit_dists = []
            for sp in probe_pts:
                loc, _, _, d = full_bvh.ray_cast(sp + fn_top * 2.5, fn_top, max_ray)
                if loc is not None and (d + 2.5) > 4.0:
                    hit_dists.append(float(d + 2.5))
            if hit_dists:
                eff_approach = max(0.0, min(hit_dists) - 1.5)
            elif ship_pts is not None and len(ship_pts) > 0:
                fn_np = np.array(fn_top[:], dtype=np.float64)
                ship_top_above_pad = float(np.max(ship_pts @ fn_np)) - float(fc_top.dot(fn_top))
                eff_approach = max(eff_approach, ship_top_above_pad + 12.0)

        if eff_approach > 0.05:
            ext_bb = [Vector(v) for v in rbox["l_bb"]]
            for ci in _BOX_FACE_DEFS[top_idx]:
                ext_bb[ci] = ext_bb[ci] + fn_top * eff_approach
            kbox = _build_cutout_box_dict(
                ext_bb,
                name=rbox["name"],
                is_dock=True,
                base_approach=eff_approach,
                top_face_idx=top_idx,
            )
            keepout_boxes.append(kbox if kbox is not None else rbox)
        else:
            keepout_boxes.append(rbox)

    keepout_boxes = _coalesce_touching_axis_boxes(keepout_boxes)
    return raw_boxes, keepout_boxes


def collect_cutout_boxes_in_local_space(context, target_ob, protect_cutouts=True, protect_x4_docks=True):
    raw_boxes, _ = collect_cutout_volumes_in_local_space(
        context, target_ob, protect_cutouts=protect_cutouts, protect_x4_docks=protect_x4_docks
    )
    return [(b["planes"], b["box_min"], b["box_max"]) for b in raw_boxes]


def _coalesce_touching_axis_boxes(boxes, tol=5e-2):
    if len(boxes) < 2:
        return boxes

    def is_axis_aligned(b):
        return bool(np.all(np.max(np.abs(b["p_nos"]), axis=1) > 0.999))

    work = list(boxes)
    merged_any = True
    while merged_any and len(work) >= 2:
        merged_any = False
        for i in range(len(work)):
            bi = work[i]
            if not is_axis_aligned(bi):
                continue
            for j in range(i + 1, len(work)):
                bj = work[j]
                if bi["is_dock"] != bj["is_dock"] or not is_axis_aligned(bj):
                    continue
                min_i, max_i = bi["box_min"], bi["box_max"]
                min_j, max_j = bj["box_min"], bj["box_max"]
                match_axes = [
                    ax for ax in range(3)
                    if abs(float(min_i[ax] - min_j[ax])) <= tol and abs(float(max_i[ax] - max_j[ax])) <= tol
                ]
                if len(match_axes) >= 2:
                    join_axes = [ax for ax in range(3) if ax not in match_axes]
                    ax_k = join_axes[0] if join_axes else 0
                    if max(float(min_i[ax_k]), float(min_j[ax_k])) <= min(float(max_i[ax_k]), float(max_j[ax_k])) + tol:
                        u_min = np.minimum(min_i, min_j)
                        u_max = np.maximum(max_i, max_j)
                        x0, y0, z0 = float(u_min[0]), float(u_min[1]), float(u_min[2])
                        x1, y1, z1 = float(u_max[0]), float(u_max[1]), float(u_max[2])
                        u_bb = [
                            Vector((x0, y0, z0)),
                            Vector((x0, y0, z1)),
                            Vector((x0, y1, z1)),
                            Vector((x0, y1, z0)),
                            Vector((x1, y0, z0)),
                            Vector((x1, y0, z1)),
                            Vector((x1, y1, z1)),
                            Vector((x1, y1, z0)),
                        ]
                        u_box = _build_cutout_box_dict(
                            u_bb,
                            name=f"{bi['name']}+{bj['name']}",
                            is_dock=bi["is_dock"],
                            base_approach=max(bi["base_approach"], bj["base_approach"]),
                            top_face_idx=5,
                        )
                        if u_box is not None:
                            work[i] = u_box
                            work.pop(j)
                            merged_any = True
                            break
            if merged_any:
                break
    return work


def _points_aabb_overlaps_any_cutout(pts, cutout_boxes, eps=2e-2):
    if not cutout_boxes or pts is None or len(pts) == 0:
        return False
    p_min = np.min(pts, axis=0)
    p_max = np.max(pts, axis=0)
    for box in cutout_boxes:
        _, bmin, bmax, _, _, _, _, _ = _unpack_cutout_box(box)
        if np.all((p_min < bmax - eps) & (p_max > bmin + eps)):
            return True
    return False


def _mirror_points_np(pts, sym_co, sym_no):
    p0 = np.array(sym_co[:], dtype=np.float64)
    n0 = np.array(sym_no[:], dtype=np.float64)
    n0 = n0 / max(1e-12, float(np.linalg.norm(n0)))
    sd = (pts - p0) @ n0
    return pts - 2.0 * sd[:, None] * n0[None, :]


_AXIS_RAY_DIRS = (
    Vector((1.0, 0.0, 0.0)),
    Vector((-1.0, 0.0, 0.0)),
    Vector((0.0, 1.0, 0.0)),
    Vector((0.0, -1.0, 0.0)),
    Vector((0.0, 0.0, 1.0)),
    Vector((0.0, 0.0, -1.0)),
)


def _is_point_inside_solid_ship(pt_np, full_bvh, ship_diag):
    if full_bvh is None:
        return False
    v = Vector((float(pt_np[0]), float(pt_np[1]), float(pt_np[2])))
    ray_max = max(500.0, float(ship_diag) * 2.5)
    bf_votes = 0
    miss_votes = 0
    for rd in _AXIS_RAY_DIRS:
        loc, nrm, _, _ = full_bvh.ray_cast(v, rd, ray_max)
        if loc is None:
            miss_votes += 1
            if miss_votes > 1:
                return False
        elif nrm.dot(rd) > 0.05:
            bf_votes += 1
    return bf_votes >= 4 and miss_votes <= 1


def _pts_enclosed_in_cutout_union(pts, cutout_boxes, tol=5e-2):
    if not cutout_boxes or pts is None or len(pts) == 0:
        return False
    outside_all = np.ones(len(pts), dtype=bool)
    for box in cutout_boxes:
        _, _, _, p_nos, p_ds, _, _, _ = _unpack_cutout_box(box)
        sub = pts[outside_all]
        in_this = np.all(sub @ p_nos.T - (p_ds + tol)[None, :] <= 0.0, axis=1)
        if np.any(in_this):
            rem_idx = np.nonzero(outside_all)[0]
            outside_all[rem_idx[in_this]] = False
            if not np.any(outside_all):
                return True
    return False


def _hull_penetrates_cutout_box(h_bm, planes, box_min, box_max, min_vol=1e-3):
    if h_bm is None or len(h_bm.verts) < 4:
        return False
    pts = np.array([v.co[:] for v in h_bm.verts], dtype=np.float64)
    h_min, h_max = np.min(pts, axis=0), np.max(pts, axis=0)
    if not np.all((h_min < box_max - 1e-3) & (h_max > box_min + 1e-3)):
        return False

    cur = h_bm.copy()
    for fc, fn in planes:
        geom = cur.verts[:] + cur.edges[:] + cur.faces[:]
        if not geom:
            cur.free()
            return False
        bmesh.ops.bisect_plane(
            cur,
            geom=geom,
            dist=1e-6,
            plane_co=fc,
            plane_no=fn,
            clear_outer=True,
            clear_inner=False,
        )
        if len(cur.verts) < 4:
            cur.free()
            return False
        c_pts = np.array([v.co[:] for v in cur.verts], dtype=np.float64)
        cur.free()
        centered = c_pts - np.mean(c_pts, axis=0)
        try:
            eigvals = np.linalg.eigvalsh((centered.T @ centered) / max(1, len(c_pts)))
            if float(eigvals[0]) < 1e-5:
                return False
        except np.linalg.LinAlgError:
            return False
        cur = build_clean_convex_hull_bm(c_pts, min_thickness=1e-5, weld_eps=0.0)
        if cur is None:
            return False

    vol_in = abs(float(cur.calc_volume()))
    cur.free()
    return vol_in > min_vol


def _hull_penetrates_any_cutout_fast(pts, h_bm, cutout_boxes, eps=2e-2):
    if not cutout_boxes or pts is None or len(pts) < 4:
        return False

    h_min = np.min(pts, axis=0)
    h_max = np.max(pts, axis=0)
    h_nos = None
    h_ds = None

    for box in cutout_boxes:
        planes, box_min, box_max, p_nos, p_ds, corners, _, _ = _unpack_cutout_box(box)
        if np.any(h_min >= box_max - eps) or np.any(h_max <= box_min + eps):
            continue

        signed = pts @ p_nos.T - (p_ds - eps)[None, :]
        if np.any(np.min(signed, axis=0) >= 0.0):
            continue
        if np.any(np.max(signed, axis=1) < 0.0):
            return True

        if h_bm is not None and len(h_bm.faces) >= 4:
            if h_nos is None:
                valid_f = [f for f in h_bm.faces if f.normal.length_squared > 1e-8]
                if not valid_f:
                    h_bm.normal_update()
                    valid_f = [f for f in h_bm.faces if f.normal.length_squared > 1e-8]
                if len(valid_f) >= 4:
                    h_nos = np.array([f.normal[:] for f in valid_f], dtype=np.float64)
                    n_norms = np.maximum(1e-12, np.linalg.norm(h_nos, axis=1, keepdims=True))
                    h_nos = h_nos / n_norms
                    h_ds = np.max(pts @ h_nos.T, axis=0)
                else:
                    h_nos = np.zeros((0, 3), dtype=np.float64)
            if len(h_nos) >= 4:
                b_cent = np.mean(corners, axis=0)
                d_vec = corners - b_cent[None, :]
                d_norm = np.maximum(1e-6, np.linalg.norm(d_vec, axis=1, keepdims=True))
                c_shrunk = corners - (eps * 0.8) * (d_vec / d_norm)
                c_signed = c_shrunk @ h_nos.T - h_ds[None, :]
                if np.any(np.min(c_signed, axis=0) >= -1e-4):
                    continue
                if np.any(np.max(c_signed, axis=1) < -1e-4):
                    return True

        if h_bm is not None:
            shrunk_planes = [(fc - fn * eps, fn) for fc, fn in planes]
            if _hull_penetrates_cutout_box(h_bm, shrunk_planes, box_min + eps, box_max - eps, min_vol=5e-2):
                return True

    return False


def _hull_penetrates_any_cutout(h_bm, cutout_boxes):
    if not cutout_boxes or h_bm is None or len(h_bm.verts) < 4:
        return False
    pts = np.array([v.co[:] for v in h_bm.verts], dtype=np.float64)
    return _hull_penetrates_any_cutout_fast(pts, h_bm, cutout_boxes, eps=2e-2)


def _hull_straddles_cutout_walls(pts, h_bm, cutout_boxes, wall_tol=0.12):
    if not cutout_boxes or pts is None or len(pts) < 4:
        return False
    for box in cutout_boxes:
        if not _hull_penetrates_any_cutout_fast(pts, h_bm, [box], eps=2e-2):
            continue
        planes_b, _, _, p_nos_b, p_ds_b, _, is_dock_b, top_idx_b = _unpack_cutout_box(box)
        bot_idx_b = 4 if (is_dock_b and top_idx_b == 5) else -1
        for k_idx in range(len(planes_b)):
            if k_idx == bot_idx_b:
                continue
            signed_k = pts @ p_nos_b[k_idx] - float(p_ds_b[k_idx])
            if float(np.max(signed_k)) > wall_tol and float(np.min(signed_k)) < -0.04:
                return True
    return False


def _bisect_solid_convex_bm(solid_bm, plane_no_vec, plane_c, min_thickness=0.04, out_clearance=0.0):
    plane_co_in = plane_no_vec * plane_c
    plane_co_out = plane_no_vec * (plane_c + out_clearance)

    bm_in = solid_bm.copy()
    geom_in = bm_in.verts[:] + bm_in.edges[:] + bm_in.faces[:]
    bmesh.ops.bisect_plane(
        bm_in,
        geom=geom_in,
        dist=1e-6,
        plane_co=plane_co_in,
        plane_no=plane_no_vec,
        clear_outer=True,
        clear_inner=False,
    )
    pts_in = np.array([v.co[:] for v in bm_in.verts], dtype=np.float64) if len(bm_in.verts) >= 4 else None
    bm_in.free()
    hull_in = build_clean_convex_hull_bm(pts_in, min_thickness=min_thickness) if pts_in is not None else None

    bm_out = solid_bm.copy()
    geom_out = bm_out.verts[:] + bm_out.edges[:] + bm_out.faces[:]
    bmesh.ops.bisect_plane(
        bm_out,
        geom=geom_out,
        dist=1e-6,
        plane_co=plane_co_out,
        plane_no=plane_no_vec,
        clear_outer=False,
        clear_inner=True,
    )
    pts_out = np.array([v.co[:] for v in bm_out.verts], dtype=np.float64) if len(bm_out.verts) >= 4 else None
    bm_out.free()
    hull_out = build_clean_convex_hull_bm(pts_out, min_thickness=min_thickness) if pts_out is not None else None

    return hull_in, hull_out


def clip_hulls_against_cutouts(hull_bms, cutout_boxes, min_thickness=0.04):
    if not cutout_boxes or not hull_bms:
        return hull_bms

    out_pad = 0.55 * float(min_thickness) + 5e-3
    current = list(hull_bms)
    for box in cutout_boxes:
        planes, box_min, box_max, p_nos, p_ds, _, is_dock, top_idx = _unpack_cutout_box(box)
        next_hulls = []
        for h_bm in current:
            pts = np.array([v.co[:] for v in h_bm.verts], dtype=np.float64) if len(h_bm.verts) >= 4 else None
            if pts is None or not _hull_penetrates_any_cutout_fast(pts, h_bm, [box], eps=2e-2):
                next_hulls.append(h_bm)
                continue

            signed = pts @ p_nos.T - p_ds[None, :]
            outside_depth = np.max(np.maximum(0.0, signed), axis=0)
            if is_dock and 0 <= top_idx < len(outside_depth):
                outside_depth = outside_depth.copy()
                outside_depth[top_idx] *= 0.05
            plane_order = np.argsort(-outside_depth)

            rem = h_bm
            for f_idx in plane_order:
                if rem is None or len(rem.verts) < 4:
                    break
                fc, fn = planes[int(f_idx)]
                c_val = fc.dot(fn)
                dists = [v.co.dot(fn) - c_val for v in rem.verts]
                if max(dists) <= out_pad + 1e-3:
                    continue
                if min(dists) >= -1e-2:
                    next_hulls.append(rem)
                    rem = None
                    break

                hull_in, hull_out = _bisect_solid_convex_bm(
                    rem, fn, c_val, min_thickness=min_thickness, out_clearance=out_pad
                )
                rem.free()
                if hull_out is not None:
                    next_hulls.append(hull_out)
                rem = hull_in

            if rem is not None:
                rem.free()

        current = next_hulls

    return current


HULL_BLOCK_PALETTE = (
    (0.18, 0.72, 0.98, 1.0),
    (0.28, 0.86, 0.48, 1.0),
    (0.98, 0.64, 0.18, 1.0),
    (0.92, 0.34, 0.58, 1.0),
    (0.60, 0.46, 0.98, 1.0),
    (0.94, 0.86, 0.24, 1.0),
    (0.20, 0.86, 0.82, 1.0),
    (0.94, 0.44, 0.30, 1.0),
)


def _enforce_final_hull_cap(
    tagged_list, max_hulls_total, sym_co, sym_no, min_thick, cutout_boxes=None, full_bvh=None, ship_diag=1.0
):
    units = []
    idx = 0
    while idx < len(tagged_list):
        bm, tag, cuts = tagged_list[idx]
        if tag == "SYM_R" and idx + 1 < len(tagged_list) and tagged_list[idx + 1][1] == "SYM_L":
            l_bm, _, l_cuts = tagged_list[idx + 1]
            units.append(["PAIR", bm, l_bm, cuts, l_cuts])
            idx += 2
        else:
            units.append(["SINGLE", bm, tag, cuts])
            idx += 1

    def total_slots():
        return sum(2 if u[0] == "PAIR" else 1 for u in units)

    while total_slots() > max_hulls_total and len(units) >= 1:
        best_cost = 1e30
        best_action = None

        pair_indices = [k for k, u in enumerate(units) if u[0] == "PAIR"]
        for ii in range(len(pair_indices)):
            for jj in range(ii + 1, len(pair_indices)):
                ki, kj = pair_indices[ii], pair_indices[jj]
                ui, uj = units[ki], units[kj]
                vi = abs(float(ui[1].calc_volume()))
                vj = abs(float(uj[1].calc_volume()))
                pi = np.array([v.co[:] for v in ui[1].verts], dtype=np.float64)
                pj = np.array([v.co[:] for v in uj[1].verts], dtype=np.float64)
                pts = np.vstack((pi, pj))
                mh = build_clean_convex_hull_bm(pts, min_thickness=min_thick)
                if mh is not None:
                    eff_v, _, _ = _compute_merge_void_penalty(
                        pts, abs(float(mh.calc_volume())), vi, vj, pi, pj, full_bvh, min_thick, ship_diag
                    )
                    cost = eff_v
                    if cutout_boxes:
                        mh_pts = np.array([v.co[:] for v in mh.verts], dtype=np.float64)
                        mir_mh = mirror_hull_bm(mh, sym_co, sym_no)
                        mir_pts = np.array([v.co[:] for v in mir_mh.verts], dtype=np.float64)
                        if (
                            _hull_penetrates_any_cutout_fast(mh_pts, mh, cutout_boxes)
                            or _hull_penetrates_any_cutout_fast(mir_pts, mir_mh, cutout_boxes)
                        ):
                            cost += 1e24
                        mir_mh.free()
                    mh.free()
                    if cost < best_cost:
                        best_cost = cost
                        best_action = ("MERGE_PAIRS", ki, kj)

        single_indices = [k for k, u in enumerate(units) if u[0] == "SINGLE"]
        for ii in range(len(single_indices)):
            for jj in range(ii + 1, len(single_indices)):
                ki, kj = single_indices[ii], single_indices[jj]
                ui, uj = units[ki], units[kj]
                if (ui[2] in ("CENTER", "CENTER_FULL")) != (uj[2] in ("CENTER", "CENTER_FULL")):
                    continue
                vi = abs(float(ui[1].calc_volume()))
                vj = abs(float(uj[1].calc_volume()))
                pi = np.array([v.co[:] for v in ui[1].verts], dtype=np.float64)
                pj = np.array([v.co[:] for v in uj[1].verts], dtype=np.float64)
                pts = np.vstack((pi, pj))
                mh = build_clean_convex_hull_bm(pts, min_thickness=min_thick)
                if mh is not None:
                    eff_v, _, _ = _compute_merge_void_penalty(
                        pts, abs(float(mh.calc_volume())), vi, vj, pi, pj, full_bvh, min_thick, ship_diag
                    )
                    cost = eff_v
                    if cutout_boxes:
                        mh_pts = np.array([v.co[:] for v in mh.verts], dtype=np.float64)
                        if _hull_penetrates_any_cutout_fast(mh_pts, mh, cutout_boxes):
                            cost += 1e24
                    mh.free()
                    if cost < best_cost:
                        best_cost = cost
                        best_action = ("MERGE_SINGLES", ki, kj)

        for ki in pair_indices:
            ui = units[ki]
            vi = abs(float(ui[1].calc_volume()))
            pi = np.array([v.co[:] for v in ui[1].verts], dtype=np.float64)
            pj = np.array([v.co[:] for v in ui[2].verts], dtype=np.float64)
            pts = np.vstack((pi, pj))
            mh = build_clean_convex_hull_bm(pts, min_thickness=min_thick)
            if mh is not None:
                eff_v, _, _ = _compute_merge_void_penalty(
                    pts, abs(float(mh.calc_volume())), vi, vi, pi, pj, full_bvh, min_thick, ship_diag
                )
                cost = eff_v
                if cutout_boxes:
                    mh_pts = np.array([v.co[:] for v in mh.verts], dtype=np.float64)
                    if _hull_penetrates_any_cutout_fast(mh_pts, mh, cutout_boxes):
                        cost += 1e24
                mh.free()
                if cost < best_cost:
                    best_cost = cost
                    best_action = ("FUSE_PAIR", ki, -1)

        if best_action is None:
            break

        act, ki, kj = best_action
        if act == "MERGE_PAIRS":
            ui, uj = units[ki], units[kj]
            pts = np.vstack((
                np.array([v.co[:] for v in ui[1].verts], dtype=np.float64),
                np.array([v.co[:] for v in uj[1].verts], dtype=np.float64),
            ))
            new_r = build_clean_convex_hull_bm(pts, min_thickness=min_thick)
            new_l = mirror_hull_bm(new_r, sym_co, sym_no)
            ui[1].free(); ui[2].free()
            uj[1].free(); uj[2].free()
            units[ki] = ["PAIR", new_r, new_l, [], []]
            units.pop(kj)
        elif act == "MERGE_SINGLES":
            ui, uj = units[ki], units[kj]
            pts = np.vstack((
                np.array([v.co[:] for v in ui[1].verts], dtype=np.float64),
                np.array([v.co[:] for v in uj[1].verts], dtype=np.float64),
            ))
            new_s = build_clean_convex_hull_bm(pts, min_thickness=min_thick)
            ui[1].free(); uj[1].free()
            out_tag = "CENTER_FULL" if ui[2] in ("CENTER", "CENTER_FULL") else ui[2]
            units[ki] = ["SINGLE", new_s, out_tag, []]
            units.pop(kj)
        elif act == "FUSE_PAIR":
            ui = units[ki]
            pts = np.vstack((
                np.array([v.co[:] for v in ui[1].verts], dtype=np.float64),
                np.array([v.co[:] for v in ui[2].verts], dtype=np.float64),
            ))
            new_c = build_clean_convex_hull_bm(pts, min_thickness=min_thick)
            ui[1].free(); ui[2].free()
            units[ki] = ["SINGLE", new_c, "CENTER_FULL", []]

    out = []
    for u in units:
        if u[0] == "PAIR":
            out.append((u[1], "SYM_R", u[3]))
            out.append((u[2], "SYM_L", u[4]))
        else:
            out.append((u[1], u[2], u[3]))
    return out


def get_or_create_hull_palette_material(color_idx=0):
    idx = int(color_idx) % len(HULL_BLOCK_PALETTE)
    rgba = HULL_BLOCK_PALETTE[idx]
    mat_name = "Default OBJ" if idx == 0 else f"Default OBJ.{idx:03d}"

    mat = bpy.data.materials.get(mat_name)
    if mat is None:
        mat = bpy.data.materials.new(name=mat_name)
    mat.diffuse_color = rgba
    mat.roughness = 0.55

    if not mat.use_nodes:
        mat.use_nodes = True
    if mat.node_tree is not None:
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf is not None and "Base Color" in bsdf.inputs:
            bsdf.inputs["Base Color"].default_value = rgba
    return mat


def assign_hull_block_color(h_ob, color_idx=0):
    idx = int(color_idx) % len(HULL_BLOCK_PALETTE)
    rgba = HULL_BLOCK_PALETTE[idx]
    h_ob["x4_hull_color_idx"] = idx
    h_ob.color = rgba

    me = h_ob.data
    if me is None:
        return

    mat = get_or_create_hull_palette_material(idx)
    if len(me.materials) == 0:
        me.materials.append(mat)
    else:
        me.materials[0] = mat

    if hasattr(me, "color_attributes"):
        ca = me.color_attributes.get("col")
        if ca is None:
            ca = me.color_attributes.new(name="col", type='BYTE_COLOR', domain='CORNER')
        n_loops = len(me.loops)
        if n_loops > 0:
            flat = np.tile(np.array(rgba, dtype=np.float32), n_loops)
            ca.data.foreach_set("color", flat)
        try:
            me.color_attributes.active_color = ca
            me.color_attributes.render_color_index = me.color_attributes.find("col")
        except Exception:
            pass


def find_existing_hulls_for_object(context, target_ob, name_template="?_hull_#"):
    tmpl = name_template if "?" in name_template else "?_hull_#"
    escaped = re.escape(tmpl)
    pattern_str = "^" + escaped.replace(r"\?", re.escape(target_ob.name), 1).replace(r"\#", r"\d+", 1) + r"(?:\.\d+)?$"
    rx = re.compile(pattern_str)

    matches = []
    for o in bpy.data.objects:
        if o != target_ob and o.type == 'MESH' and rx.match(o.name):
            matches.append(o)
    return matches


def delete_hull_objects(hull_objs):
    meshes_to_check = []
    for o in hull_objs:
        me = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if me is not None and me.users == 0:
            meshes_to_check.append(me)
    for me in meshes_to_check:
        try:
            bpy.data.meshes.remove(me)
        except ReferenceError:
            pass


def generate_hulls_for_object(context, target_ob, settings):
    t0 = time.perf_counter()

    if settings.replace_existing:
        old_hulls = find_existing_hulls_for_object(context, target_ob, settings.name_template)
        if old_hulls:
            delete_hull_objects(old_hulls)

    depsgraph = context.evaluated_depsgraph_get()
    src_bm = bmesh.new()
    if settings.apply_modifiers:
        eval_ob = target_ob.evaluated_get(depsgraph)
        eval_me = eval_ob.to_mesh()
        src_bm.from_mesh(eval_me)
        eval_ob.to_mesh_clear()
    else:
        src_bm.from_mesh(target_ob.data)

    bmesh.ops.triangulate(src_bm, faces=src_bm.faces[:])
    if len(src_bm.verts) < 3 or len(src_bm.faces) == 0:
        src_bm.free()
        return {"error": f"Object '{target_ob.name}' has no valid faces."}

    pts_all = np.array([v.co[:] for v in src_bm.verts], dtype=np.float64)
    ship_span = np.ptp(pts_all, axis=0)
    ship_diag = max(0.05, float(np.linalg.norm(ship_span)))

    weld_dist = max(1e-5, min(5e-4, 0.0001 * ship_diag))
    bmesh.ops.remove_doubles(src_bm, verts=src_bm.verts[:], dist=weld_dist)
    _sync_bm_indices(src_bm)
    src_bm.normal_update()

    full_bvh = BVHTree.FromBMesh(src_bm, epsilon=1e-5)
    _, keepout_boxes = collect_cutout_volumes_in_local_space(
        context,
        target_ob,
        protect_cutouts=settings.protect_cutouts,
        protect_x4_docks=settings.protect_x4_docks,
        full_bvh=full_bvh,
        ship_pts=pts_all,
        ship_diag=ship_diag,
    )

    all_ext_pts, all_ext_nrms, all_ext_areas = _filter_exterior_surface_points(
        src_bm, full_bvh, ship_diag, max_points=4500
    )

    if settings.error_mode == 'METERS':
        threshold_m = max(0.002, float(settings.concavity_meters))
    else:
        threshold_m = max(0.002, (float(settings.concavity_pct) / 100.0) * ship_diag)

    min_thick = max(0.005, float(settings.min_thickness))
    max_hulls_total = max(1, int(settings.max_hulls))

    sym_pairs_count = 0
    center_fused_count = 0
    asym_count = 0
    final_hulls_tagged = []

    if settings.symmetry_mode == 'OFF' or max_hulls_total == 1:
        raw_res = decompose_macro_mesh(
            src_bm,
            full_bvh=full_bvh,
            target_hulls=max_hulls_total,
            threshold_m=threshold_m,
            ship_diag=ship_diag,
            min_thickness=min_thick,
            pocket_weight=settings.pocket_weight,
            search_quality=settings.search_quality,
            separate_islands=settings.separate_islands,
            island_gap=settings.island_gap,
            min_detail_pct=settings.min_detail_pct,
            all_ext_pts=all_ext_pts,
            all_ext_nrms=all_ext_nrms,
            all_ext_areas=all_ext_areas,
            oversplit_factor=getattr(settings, "oversplit_factor", 3.0),
            cutout_boxes=keepout_boxes,
        )
        for h_bm, _, h_cuts in raw_res:
            final_hulls_tagged.append((h_bm, "STD", h_cuts))
    else:
        p_co, p_no = get_local_symmetry_plane(
            target_ob, settings.symmetry_frame, settings.symmetry_axis, bm_for_bbox=src_bm
        )
        part = partition_mesh_for_symmetry(
            src_bm,
            plane_co=p_co,
            plane_no=p_no,
            sym_mode=settings.symmetry_mode,
            tolerance_pct=settings.symmetry_tolerance_pct,
            ship_diag=ship_diag,
        )
        sym_bm = part["sym_bm"]
        sym_co, sym_no = part["sym_plane"]
        asym_p_bm = part["asym_pos_bm"]
        asym_n_bm = part["asym_neg_bm"]

        area_sym = sum(f.calc_area() for f in sym_bm.faces) if sym_bm else 0.0
        area_ap = sum(f.calc_area() for f in asym_p_bm.faces) if asym_p_bm else 0.0
        area_an = sum(f.calc_area() for f in asym_n_bm.faces) if asym_n_bm else 0.0

        weighted_total = max(1e-9, 2.0 * area_sym + area_ap + area_an)
        ap_budget = int(round(max_hulls_total * (area_ap / weighted_total))) if area_ap > 0 else 0
        an_budget = int(round(max_hulls_total * (area_an / weighted_total))) if area_an > 0 else 0
        if area_ap > 0 and ap_budget == 0 and max_hulls_total >= 4:
            ap_budget = 1
        if area_an > 0 and an_budget == 0 and max_hulls_total >= 4:
            an_budget = 1
        if ap_budget + an_budget >= max_hulls_total and area_sym > 0:
            excess = (ap_budget + an_budget) - max(0, max_hulls_total - 1)
            while excess > 0 and (ap_budget > 0 or an_budget > 0):
                if ap_budget >= an_budget and ap_budget > 0:
                    ap_budget -= 1
                elif an_budget > 0:
                    an_budget -= 1
                excess -= 1

        rem_for_sym = max(1, max_hulls_total - ap_budget - an_budget)
        sym_half_budget = max(1, (rem_for_sym + 1) // 2)

        if sym_bm is not None and len(sym_bm.faces) > 0:
            sym_c = sym_co.dot(sym_no)
            sym_init_cuts = [(-sym_no, -sym_c)]
            sym_ext_p = sym_ext_n = sym_ext_a = None
            if len(all_ext_pts) > 0:
                sd_ext = (all_ext_pts - np.array(sym_co[:], dtype=np.float64)) @ np.array(sym_no[:], dtype=np.float64)
                m_sym = sd_ext >= -1e-4
                sym_ext_p, sym_ext_n, sym_ext_a = all_ext_pts[m_sym], all_ext_nrms[m_sym], all_ext_areas[m_sym]

            sym_budget_info = (
                sym_co, sym_no, bool(settings.fuse_centerline), threshold_m,
                rem_for_sym, full_bvh, float(settings.pocket_weight), keepout_boxes
            )

            sym_res = decompose_macro_mesh(
                sym_bm,
                full_bvh=full_bvh,
                target_hulls=sym_half_budget,
                threshold_m=threshold_m,
                ship_diag=ship_diag,
                min_thickness=min_thick,
                pocket_weight=settings.pocket_weight,
                search_quality=settings.search_quality,
                separate_islands=settings.separate_islands,
                island_gap=settings.island_gap,
                min_detail_pct=settings.min_detail_pct,
                initial_cut_planes=sym_init_cuts,
                all_ext_pts=sym_ext_p,
                all_ext_nrms=sym_ext_n,
                all_ext_areas=sym_ext_a,
                sym_budget_info=sym_budget_info,
                oversplit_factor=getattr(settings, "oversplit_factor", 3.0),
                cutout_boxes=keepout_boxes,
            )

            for h_bm, h_pts, h_cuts in sym_res:
                can_fuse, non_sym_cuts = _can_piece_fuse_centerline(
                    h_pts, h_bm, h_cuts, sym_budget_info, min_thick, ship_diag
                )
                if can_fuse:
                    final_hulls_tagged.append((h_bm, "CENTER", non_sym_cuts))
                else:
                    mir_bm = mirror_hull_bm(h_bm, sym_co, sym_no)
                    mir_cuts = []
                    for cn, cc in h_cuts:
                        rn = cn - 2.0 * cn.dot(sym_no) * sym_no
                        rc = cc - 2.0 * cn.dot(sym_no) * sym_co.dot(sym_no)
                        mir_cuts.append((rn, rc))
                    final_hulls_tagged.append((h_bm, "SYM_R", h_cuts))
                    final_hulls_tagged.append((mir_bm, "SYM_L", mir_cuts))

        if sym_bm is not None:
            sym_bm.free()

        for asym_bm, budget in ((asym_p_bm, ap_budget), (asym_n_bm, an_budget)):
            if asym_bm is not None:
                if len(asym_bm.faces) > 0 and budget > 0:
                    a_res = decompose_macro_mesh(
                        asym_bm,
                        full_bvh=full_bvh,
                        target_hulls=budget,
                        threshold_m=threshold_m,
                        ship_diag=ship_diag,
                        min_thickness=min_thick,
                        pocket_weight=settings.pocket_weight,
                        search_quality=settings.search_quality,
                        separate_islands=settings.separate_islands,
                        island_gap=settings.island_gap,
                        min_detail_pct=settings.min_detail_pct,
                        all_ext_pts=all_ext_pts,
                        all_ext_nrms=all_ext_nrms,
                        all_ext_areas=all_ext_areas,
                        oversplit_factor=getattr(settings, "oversplit_factor", 3.0),
                        cutout_boxes=keepout_boxes,
                    )
                    for h_bm, _, h_cuts in a_res:
                        final_hulls_tagged.append((h_bm, "ASYM", h_cuts))
                        asym_count += 1
                asym_bm.free()

    if keepout_boxes:
        p_co_c, p_no_c = get_local_symmetry_plane(
            target_ob, settings.symmetry_frame, settings.symmetry_axis, bm_for_bbox=src_bm
        )
        clipped_list = []
        c_idx = 0
        while c_idx < len(final_hulls_tagged):
            h_bm, tag, h_cuts = final_hulls_tagged[c_idx]
            if (
                tag == "SYM_R"
                and c_idx + 1 < len(final_hulls_tagged)
                and final_hulls_tagged[c_idx + 1][1] == "SYM_L"
            ):
                l_bm, _, l_cuts = final_hulls_tagged[c_idx + 1]
                r_penetrated = _hull_penetrates_any_cutout(h_bm, keepout_boxes)
                l_penetrated = _hull_penetrates_any_cutout(l_bm, keepout_boxes)
                if not r_penetrated and not l_penetrated:
                    clipped_list.append((h_bm, "SYM_R", h_cuts))
                    clipped_list.append((l_bm, "SYM_L", l_cuts))
                else:
                    res_r = clip_hulls_against_cutouts([h_bm], keepout_boxes, min_thickness=min_thick) if r_penetrated else [h_bm]
                    mir_twins = [mirror_hull_bm(rb, p_co_c, p_no_c) for rb in res_r]
                    if r_penetrated == l_penetrated and all(not _hull_penetrates_any_cutout(mb, keepout_boxes) for mb in mir_twins):
                        l_bm.free()
                        for rb, mb in zip(res_r, mir_twins):
                            clipped_list.append((rb, "SYM_R", h_cuts))
                            clipped_list.append((mb, "SYM_L", l_cuts))
                    else:
                        for mb in mir_twins:
                            mb.free()
                        res_l = clip_hulls_against_cutouts([l_bm], keepout_boxes, min_thickness=min_thick) if l_penetrated else [l_bm]
                        for rb in res_r:
                            clipped_list.append((rb, "ASYM", h_cuts))
                        for lb in res_l:
                            clipped_list.append((lb, "ASYM", l_cuts))
                c_idx += 2
                continue

            if tag == "CENTER":
                mir_half = mirror_hull_bm(h_bm, p_co_c, p_no_c)
                u_pts = np.vstack((
                    np.array([v.co[:] for v in h_bm.verts], dtype=np.float64),
                    np.array([v.co[:] for v in mir_half.verts], dtype=np.float64),
                ))
                full_c = build_clean_convex_hull_bm(u_pts, min_thickness=min_thick)
                mir_half.free()
                if full_c is None:
                    h_bm.free()
                    c_idx += 1
                    continue
                if not _hull_penetrates_any_cutout(full_c, keepout_boxes):
                    full_c.free()
                    clipped_list.append((h_bm, "CENTER", h_cuts))
                    c_idx += 1
                    continue
                h_bm.free()
                h_bm = full_c
                tag = "CENTER_FULL"

            if not _hull_penetrates_any_cutout(h_bm, keepout_boxes):
                clipped_list.append((h_bm, tag, h_cuts))
            else:
                res_bms = clip_hulls_against_cutouts([h_bm], keepout_boxes, min_thickness=min_thick)
                out_t = "ASYM" if tag in ("CENTER", "CENTER_FULL") and len(res_bms) > 1 else tag
                for rb in res_bms:
                    clipped_list.append((rb, out_t, h_cuts))
            c_idx += 1
        final_hulls_tagged = clipped_list

    if len(final_hulls_tagged) > max_hulls_total:
        p_co_g, p_no_g = get_local_symmetry_plane(
            target_ob, settings.symmetry_frame, settings.symmetry_axis, bm_for_bbox=src_bm
        )
        final_hulls_tagged = _enforce_final_hull_cap(
            final_hulls_tagged,
            max_hulls_total,
            p_co_g,
            p_no_g,
            min_thick,
            cutout_boxes=keepout_boxes,
            full_bvh=full_bvh,
            ship_diag=ship_diag,
        )

    sym_pairs_count = sum(1 for _, t, _ in final_hulls_tagged if t == "SYM_R")
    center_fused_count = sum(1 for _, t, _ in final_hulls_tagged if t in ("CENTER", "CENTER_FULL"))
    asym_count = sum(1 for _, t, _ in final_hulls_tagged if t == "ASYM")

    col_name = settings.collection_name.strip() or "Hulls"
    hull_col = bpy.data.collections.get(col_name)
    if hull_col is None:
        hull_col = bpy.data.collections.new(col_name)
        context.scene.collection.children.link(hull_col)
    elif hull_col.name not in context.scene.collection.children:
        try:
            context.scene.collection.children.link(hull_col)
        except RuntimeError:
            pass

    tmpl = settings.name_template.strip() or "?_hull_#"

    created_objs = []
    vert_counts = []
    total_hull_vol = 0.0

    p_co_sym, p_no_sym = get_local_symmetry_plane(
        target_ob, settings.symmetry_frame, settings.symmetry_axis, bm_for_bbox=src_bm
    )
    idx_cursor = 0
    processed_bms = []
    while idx_cursor < len(final_hulls_tagged):
        h_bm, tag, h_cuts = final_hulls_tagged[idx_cursor]
        if (
            tag == "SYM_R"
            and idx_cursor + 1 < len(final_hulls_tagged)
            and final_hulls_tagged[idx_cursor + 1][1] == "SYM_L"
        ):
            twin_bm, _, twin_cuts = final_hulls_tagged[idx_cursor + 1]
            h_bm = apply_hull_margin_bm(h_bm, settings.hull_margin, min_thickness=min_thick)
            h_bm = limit_hull_vertices_bm(
                h_bm,
                max_verts=settings.max_verts_per_hull,
                min_thickness=min_thick,
                coplanar_angle_deg=settings.coplanar_angle_deg,
            )
            h_bm = clip_acute_jolt_spikes_bm(h_bm, min_apex_deg=13.5, min_thickness=min_thick, hard_vert_cap=min(256, int(settings.max_verts_per_hull)))
            h_bm = _finalize_jolt_float32_convex_bm(h_bm, min_thickness=min_thick, triangulate_output=settings.triangulate_output)
            if h_bm is not None:
                exact_twin = mirror_hull_bm(h_bm, p_co_sym, p_no_sym)
                pen_eps = 2e-2 + max(0.0, float(settings.hull_margin))
                et_pts = np.array([v.co[:] for v in exact_twin.verts], dtype=np.float64)
                if not keepout_boxes or not _hull_penetrates_any_cutout_fast(et_pts, exact_twin, keepout_boxes, eps=pen_eps):
                    twin_bm.free()
                    processed_bms.append((h_bm, "SYM_R", h_cuts))
                    processed_bms.append((exact_twin, "SYM_L", twin_cuts))
                else:
                    exact_twin.free()
                    twin_bm = apply_hull_margin_bm(twin_bm, settings.hull_margin, min_thickness=min_thick)
                    twin_bm = limit_hull_vertices_bm(
                        twin_bm,
                        max_verts=settings.max_verts_per_hull,
                        min_thickness=min_thick,
                        coplanar_angle_deg=settings.coplanar_angle_deg,
                    )
                    twin_bm = clip_acute_jolt_spikes_bm(twin_bm, min_apex_deg=13.5, min_thickness=min_thick, hard_vert_cap=min(256, int(settings.max_verts_per_hull)))
                    twin_bm = _finalize_jolt_float32_convex_bm(twin_bm, min_thickness=min_thick, triangulate_output=settings.triangulate_output)
                    processed_bms.append((h_bm, "SYM_R", h_cuts))
                    if twin_bm is not None:
                        processed_bms.append((twin_bm, "SYM_L", twin_cuts))
            else:
                twin_bm.free()
            idx_cursor += 2
        elif tag == "CENTER":
            half_cap = max(8, min(256, int(settings.max_verts_per_hull)) // 2)
            h_bm = apply_hull_margin_bm(h_bm, settings.hull_margin, min_thickness=min_thick)
            h_bm = limit_hull_vertices_bm(
                h_bm,
                max_verts=half_cap,
                min_thickness=min_thick,
                coplanar_angle_deg=settings.coplanar_angle_deg,
            )
            h_bm = clip_acute_jolt_spikes_bm(h_bm, min_apex_deg=13.5, min_thickness=min_thick, hard_vert_cap=half_cap)
            if h_bm is not None:
                mir_half = mirror_hull_bm(h_bm, p_co_sym, p_no_sym)
                u_pts = np.vstack((
                    np.array([v.co[:] for v in h_bm.verts], dtype=np.float64),
                    np.array([v.co[:] for v in mir_half.verts], dtype=np.float64),
                ))
                h_bm.free()
                mir_half.free()
                full_center = build_clean_convex_hull_bm(u_pts, min_thickness=1e-5)
                full_center = _finalize_jolt_float32_convex_bm(full_center, min_thickness=min_thick, triangulate_output=settings.triangulate_output)
                if full_center is not None:
                    processed_bms.append((full_center, "CENTER", h_cuts))
            idx_cursor += 1
        else:
            out_tag = "CENTER" if tag == "CENTER_FULL" else tag
            h_bm = apply_hull_margin_bm(h_bm, settings.hull_margin, min_thickness=min_thick)
            h_bm = limit_hull_vertices_bm(
                h_bm,
                max_verts=settings.max_verts_per_hull,
                min_thickness=min_thick,
                coplanar_angle_deg=settings.coplanar_angle_deg,
            )
            h_bm = clip_acute_jolt_spikes_bm(h_bm, min_apex_deg=13.5, min_thickness=min_thick, hard_vert_cap=min(256, int(settings.max_verts_per_hull)))
            h_bm = _finalize_jolt_float32_convex_bm(h_bm, min_thickness=min_thick, triangulate_output=settings.triangulate_output)
            if h_bm is not None:
                processed_bms.append((h_bm, out_tag, h_cuts))
            idx_cursor += 1

    union_max_err = 0.0
    weighted_err_num = 0.0
    weighted_err_den = 0.0
    pair_color_counter = 0

    for hull_idx, (h_bm, tag, h_cuts) in enumerate(processed_bms):
        ev_fin = evaluate_hull_concavity(
            h_bm, full_bvh, full_bvh, h_cuts, ship_diag, pocket_weight=0.0, max_samples=96
        )
        total_hull_vol += ev_fin["volume"]
        union_max_err = max(union_max_err, ev_fin["max_err"])
        w_vol = max(1e-6, ev_fin["volume"])
        weighted_err_num += ev_fin["mean_err"] * w_vol
        weighted_err_den += w_vol
        vert_counts.append(len(h_bm.verts))

        h_name = tmpl.replace("?", target_ob.name, 1).replace("#", str(hull_idx), 1)
        if h_name == tmpl:
            h_name = f"{target_ob.name}_hull_{hull_idx}"

        me = bpy.data.meshes.new(h_name)
        h_bm.to_mesh(me)
        h_bm.free()
        me.update()

        h_ob = bpy.data.objects.new(h_name, me)
        h_ob.matrix_world = target_ob.matrix_world.copy()
        h_ob["x4_hull_source"] = target_ob.name
        h_ob["x4_hull_role"] = tag

        if tag == "SYM_R":
            c_idx = pair_color_counter % len(HULL_BLOCK_PALETTE)
        elif tag == "SYM_L":
            c_idx = pair_color_counter % len(HULL_BLOCK_PALETTE)
            pair_color_counter += 1
        else:
            c_idx = pair_color_counter % len(HULL_BLOCK_PALETTE)
            pair_color_counter += 1

        assign_hull_block_color(h_ob, c_idx)
        apply_hull_object_display(h_ob, settings.viewport_display, fallback_idx=hull_idx)
        hull_col.objects.link(h_ob)
        created_objs.append(h_ob)

    union_mean_err = weighted_err_num / max(1e-9, weighted_err_den)

    src_bm.free()
    elapsed = time.perf_counter() - t0

    return {
        "error": None,
        "object_name": target_ob.name,
        "hull_count": len(created_objs),
        "sym_pairs": sym_pairs_count,
        "center_hulls": center_fused_count,
        "asym_hulls": asym_count,
        "min_verts": min(vert_counts) if vert_counts else 0,
        "max_verts": max(vert_counts) if vert_counts else 0,
        "avg_verts": (sum(vert_counts) / len(vert_counts)) if vert_counts else 0.0,
        "total_verts": sum(vert_counts),
        "max_overhang_m": union_max_err,
        "mean_overhang_m": union_mean_err,
        "ship_diag_m": ship_diag,
        "elapsed_s": elapsed,
        "created_objects": created_objs,
    }


def apply_hull_object_display(h_ob, display_mode, fallback_idx=0):
    h_ob.hide_set(False)
    if display_mode == 'SOLID_BLOCKS':
        c_idx = h_ob.get("x4_hull_color_idx", fallback_idx)
        me = h_ob.data
        if me is not None and hasattr(me, "color_attributes") and me.color_attributes.get("col") is None:
            assign_hull_block_color(h_ob, c_idx)
        h_ob.display_type = 'SOLID'
        h_ob.show_wire = False
        h_ob.show_all_edges = False
    else:
        h_ob.display_type = 'WIRE'
        h_ob.show_wire = False
        h_ob.show_all_edges = True

