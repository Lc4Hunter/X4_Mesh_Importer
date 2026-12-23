import bmesh
import bpy
import math
import os
import re
import xml.etree.ElementTree as ET
from bpy.props import EnumProperty, StringProperty
from bpy_extras.io_utils import ExportHelper, ImportHelper
from mathutils import Euler, Matrix, Quaternion, Vector
from . import nebula_shader
from . import properties
from . import region_visualizer
from . import universe_index

SPLINE_COLLECTION_NAME = "X4_Sector_Splines"
REGION_VOL_COLLECTION_NAME = "X4_Sector_Regions"
_AXIS_SWAP_4 = Matrix(((1.0, 0.0, 0.0, 0.0), (0.0, 0.0, 1.0, 0.0), (0.0, 1.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)))


def _get_or_create_collection(scene, name):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
    if col.name not in scene.collection.children:
        scene.collection.children.link(col)
    return col


def rebuild_volume_mesh(obj):
    if obj is None or obj.type != 'MESH' or obj.data is None:
        return
    sp = obj.x4sc_spline
    bm = bmesh.new()

    if sp.boundary_shape == 'SPHERE':
        r = max(100.0, float(sp.volume_radius))
        bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=r)
    elif sp.boundary_shape == 'CYLINDER':
        r = max(100.0, float(sp.volume_radius))
        h = max(100.0, float(sp.volume_height))
        bmesh.ops.create_cone(
            bm,
            cap_ends=True,
            cap_tris=False,
            segments=64,
            radius1=r,
            radius2=r,
            depth=h,
        )
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        rim_edges = [
            e for e in bm.edges
            if len(e.link_faces) == 2 and e.link_faces[0].normal.dot(e.link_faces[1].normal) < 0.5
        ]
        if rim_edges:
            bmesh.ops.split_edges(bm, edges=rim_edges)
    elif sp.boundary_shape == 'BOX':
        sx, sy, sz = [max(100.0, float(v)) for v in sp.volume_box_size]
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=(sx, sy, sz), verts=bm.verts)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()
    for poly in obj.data.polygons:
        poly.use_smooth = (sp.boundary_shape != 'BOX')
    obj.data.update()


def _create_volume_object(scene, name, region_name, shape, kind='NEBULA', radius=40000.0,
                          height=25000.0, box_size=(60000.0, 60000.0, 25000.0),
                          invert=False, falloff='UNIFORM_SOFT', color=(0.35, 0.65, 0.98),
                          medium='fog_whiteblue', asteroid_group='NONE',
                          location=Vector((0.0, 0.0, 0.0)), rotation_euler=(0.0, 0.0, 0.0),
                          collection_name=REGION_VOL_COLLECTION_NAME,
                          density=None, noisescale=None, seed=None,
                          minnoisevalue=None, maxnoisevalue=None,
                          lateral_steps=None, radial_steps=None,
                          apply_shader=True):
    col = _get_or_create_collection(scene, collection_name)
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    obj.location = Vector(location)
    obj.rotation_euler = rotation_euler

    sp = obj.x4sc_spline
    with properties.suspend_region_updates():
        sp.is_x4_spline = True
        sp.boundary_shape = shape
        sp.region_kind = kind
        sp.region_name = region_name
        sp.volume_radius = radius
        sp.volume_height = height
        sp.volume_box_size = box_size
        sp.invert_boundary = invert
        sp.falloff_preset = falloff
        if lateral_steps is not None:
            sp.falloff_lateral_steps = lateral_steps
        if radial_steps is not None:
            sp.falloff_radial_steps = radial_steps
        if density is not None:
            sp.region_density = density
        if noisescale is not None:
            sp.noisescale = noisescale
        if seed is not None:
            sp.seed = seed
        if minnoisevalue is not None:
            sp.minnoisevalue = minnoisevalue
        if maxnoisevalue is not None:
            sp.maxnoisevalue = maxnoisevalue
        sp.nebula_color = color
        sp.volumetric_medium = medium
        sp.asteroid_group = asteroid_group
        if kind == 'ASTEROIDS':
            sp.include_nebula = False
            sp.include_volumetric = False
        elif invert:
            sp.include_nebula = False
            sp.include_volumetric = False

    if hasattr(scene, "x4sc_props") and scene.x4sc_props.lock_region_selection:
        obj.hide_select = True

    rebuild_volume_mesh(obj)
    if apply_shader:
        nebula_shader.apply_region_preview_shader(obj)
    return obj


def _apply_smooth_handles(spline, handle_factor=0.35):
    pts = spline.bezier_points
    count = len(pts)
    if count < 2:
        return

    coords = [p.co.copy() for p in pts]
    cyclic = spline.use_cyclic_u

    for i, pt in enumerate(pts):
        pt.handle_left_type = 'FREE'
        pt.handle_right_type = 'FREE'
        prev_co = coords[(i - 1) % count] if cyclic else (coords[i - 1] if i > 0 else None)
        next_co = coords[(i + 1) % count] if cyclic else (coords[i + 1] if i < count - 1 else None)

        if prev_co is not None and next_co is not None:
            tangent = next_co - prev_co
            if tangent.length < 1e-4:
                tangent = Vector((1.0, 0.0, 0.0))
            else:
                tangent.normalize()
            in_len = (coords[i] - prev_co).length * handle_factor
            out_len = (next_co - coords[i]).length * handle_factor
        elif next_co is not None:
            tangent = next_co - coords[i]
            seg_len = tangent.length
            tangent = tangent.normalized() if seg_len > 1e-4 else Vector((1.0, 0.0, 0.0))
            in_len = seg_len * handle_factor
            out_len = seg_len * handle_factor
        else:
            tangent = coords[i] - prev_co
            seg_len = tangent.length
            tangent = tangent.normalized() if seg_len > 1e-4 else Vector((1.0, 0.0, 0.0))
            in_len = seg_len * handle_factor
            out_len = seg_len * handle_factor

        pt.handle_left = coords[i] - tangent * in_len
        pt.handle_right = coords[i] + tangent * out_len
        pt.handle_left_type = 'ALIGNED'
        pt.handle_right_type = 'ALIGNED'


def _unique_region_name(base_name):
    existing = {
        o.x4sc_spline.region_name
        for o in bpy.data.objects
        if o.type in ('CURVE', 'MESH') and o.x4sc_spline.is_x4_spline
    }
    if base_name not in existing:
        return base_name
    idx = 2
    while f"{base_name}_{idx:02d}" in existing:
        idx += 1
    return f"{base_name}_{idx:02d}"


def _create_spline_object(scene, name, region_name, tube_radius, points_with_handles, cyclic=False,
                          invert=False, falloff='TAPERED', color=(0.35, 0.65, 0.98),
                          medium='fog_whiteblue', texture='assets/textures/environments/fog_maskrnd_06_gui',
                          offset=Vector((0.0, 0.0, 0.0)), collection_name=SPLINE_COLLECTION_NAME,
                          apply_shader=True):
    col = _get_or_create_collection(scene, collection_name)
    curve_data = bpy.data.curves.new(name=f"{name}_Curve", type='CURVE')
    curve_data.dimensions = '3D'
    curve_data.fill_mode = 'FULL'
    pt_cnt = len(points_with_handles)
    curve_data.resolution_u = 28 if pt_cnt <= 6 else (22 if pt_cnt <= 16 else 14)
    curve_data.bevel_depth = max(100.0, tube_radius)
    curve_data.bevel_resolution = 4
    curve_data.use_fill_caps = True

    spline = curve_data.splines.new('BEZIER')
    spline.use_cyclic_u = cyclic
    if len(points_with_handles) > 1:
        spline.bezier_points.add(len(points_with_handles) - 1)

    has_explicit_handles = (
        bool(points_with_handles)
        and isinstance(points_with_handles[0][0], (tuple, list, Vector))
    )
    for idx, item in enumerate(points_with_handles):
        pt = spline.bezier_points[idx]
        if has_explicit_handles:
            co, hl, hr = item
            pt.co = Vector(co) + offset
            pt.handle_left_type = 'FREE'
            pt.handle_right_type = 'FREE'
            pt.handle_left = Vector(hl) + offset
            pt.handle_right = Vector(hr) + offset
            if (pt.co - pt.handle_left).length > 1e-3 and (pt.handle_right - pt.co).length > 1e-3:
                v_in = (pt.co - pt.handle_left).normalized()
                v_out = (pt.handle_right - pt.co).normalized()
                if v_in.dot(v_out) > 0.999:
                    pt.handle_left_type = 'ALIGNED'
                    pt.handle_right_type = 'ALIGNED'
        else:
            pt.co = Vector(item) + offset

    if not has_explicit_handles:
        _apply_smooth_handles(spline)

    obj = bpy.data.objects.new(name, curve_data)
    col.objects.link(obj)

    sp = obj.x4sc_spline
    with properties.suspend_region_updates():
        sp.is_x4_spline = True
        sp.boundary_shape = 'SPLINETUBE'
        sp.region_name = region_name
        sp.tube_radius = tube_radius
        sp.invert_boundary = invert
        sp.falloff_preset = falloff
        sp.nebula_color = color
        sp.volumetric_medium = medium
        sp.volumetric_texture = texture
        sp.volumetric_size = max(12000.0, round(tube_radius * 1.4, -2))

    if hasattr(scene, "x4sc_props") and scene.x4sc_props.lock_region_selection:
        obj.hide_select = True

    if apply_shader:
        nebula_shader.apply_region_preview_shader(obj)
    return obj


def _make_sample_presets(sector_radius_m):
    r = sector_radius_m
    ring_r = 0.52 * r
    k = 0.55228475 * ring_r
    return {
        'CURVED_ARC': {
            'region': 'custom_nebula_arc',
            'items': [{
                'name': 'X4_Spline_Arc',
                'radius': round(0.11 * r, -2),
                'points': [
                    (-0.62 * r, -0.35 * r, -0.04 * r),
                    (-0.25 * r, 0.25 * r, 0.02 * r),
                    (0.30 * r, 0.42 * r, 0.04 * r),
                    (0.68 * r, 0.05 * r, -0.02 * r),
                ],
                'cyclic': False,
                'invert': False,
                'falloff': 'TAPERED',
                'color': (0.35, 0.65, 0.98),
                'medium': 'fog_whiteblue',
                'texture': 'assets/textures/environments/fog_maskrnd_06_gui',
            }],
        },
        'S_BELT': {
            'region': 'custom_nebula_sbelt',
            'items': [{
                'name': 'X4_Spline_SBelt',
                'radius': round(0.09 * r, -2),
                'points': [
                    (-0.72 * r, -0.45 * r, 0.03 * r),
                    (-0.32 * r, 0.15 * r, 0.01 * r),
                    (0.0, 0.0, -0.01 * r),
                    (0.34 * r, -0.18 * r, -0.02 * r),
                    (0.74 * r, 0.42 * r, 0.03 * r),
                ],
                'cyclic': False,
                'invert': False,
                'falloff': 'TAPERED',
                'color': (0.22, 0.80, 0.72),
                'medium': 'fog_whiteblue',
                'texture': 'assets/textures/environments/fog_maskrnd_07',
            }],
        },
        'RING_LOOP': {
            'region': 'custom_nebula_ring',
            'items': [{
                'name': 'X4_Spline_Ring',
                'radius': round(0.08 * r, -2),
                'points': [
                    ((ring_r, 0.0, 0.0), (ring_r, -k, 0.0), (ring_r, k, 0.0)),
                    ((0.0, ring_r, 0.0), (k, ring_r, 0.0), (-k, ring_r, 0.0)),
                    ((-ring_r, 0.0, 0.0), (-ring_r, k, 0.0), (-ring_r, -k, 0.0)),
                    ((0.0, -ring_r, 0.0), (-k, -ring_r, 0.0), (k, -ring_r, 0.0)),
                ],
                'cyclic': True,
                'invert': False,
                'falloff': 'UNIFORM_SOFT',
                'color': (0.62, 0.34, 0.90),
                'medium': 'fog_purplethin',
                'texture': 'assets/textures/environments/fog_smoothclouds_03',
            }],
        },
        'SPIRAL_ARM': {
            'region': 'custom_nebula_spiral',
            'items': [{
                'name': 'X4_Spline_Spiral',
                'radius': round(0.12 * r, -2),
                'points': [
                    (0.15 * r, 0.02 * r, -0.07 * r),
                    (0.05 * r, 0.34 * r, -0.03 * r),
                    (-0.34 * r, 0.36 * r, 0.01 * r),
                    (-0.62 * r, -0.04 * r, 0.05 * r),
                    (-0.42 * r, -0.54 * r, 0.08 * r),
                    (0.12 * r, -0.74 * r, 0.04 * r),
                ],
                'cyclic': False,
                'invert': False,
                'falloff': 'TAPERED',
                'color': (0.95, 0.65, 0.25),
                'medium': 'fog_wreckfield',
                'texture': 'assets/textures/environments/fog_pattern_01_gui',
            }],
        },
        'DOUBLE_CUTOUT': {
            'region': 'custom_nebula_corridor',
            'items': [
                {
                    'name': 'X4_Spline_MainFog',
                    'radius': round(0.225 * r, -2),
                    'points': [
                        (-0.68 * r, -0.10 * r, 0.0),
                        (0.0, 0.12 * r, 0.0),
                        (0.68 * r, -0.08 * r, 0.0),
                    ],
                    'cyclic': False,
                    'invert': False,
                    'falloff': 'UNIFORM_SOFT',
                    'color': (0.74, 0.24, 0.45),
                    'medium': 'fog_purplethin',
                    'texture': 'assets/textures/environments/fog_smoothclouds_03',
                },
                {
                    'name': 'X4_Spline_TunnelCutout',
                    'radius': round(0.075 * r, -2),
                    'points': [
                        (-0.78 * r, 0.08 * r, 0.0),
                        (-0.15 * r, 0.04 * r, 0.0),
                        (0.78 * r, -0.02 * r, 0.0),
                    ],
                    'cyclic': False,
                    'invert': True,
                    'falloff': 'SHARP',
                    'color': (0.74, 0.24, 0.45),
                    'medium': 'fog_purplethin',
                    'texture': 'assets/textures/environments/fog_smoothclouds_03',
                },
            ],
        },
    }


def _to_x4_pos(v):
    return (v.x, v.z, v.y)


def _from_x4_pos(x, y, z):
    return Vector((float(x), float(z), float(y)))


def _fmt(val):
    if abs(val) < 1e-6:
        return "0.0"
    return f"{val:.4f}".rstrip('0').rstrip('.') if '.' in f"{val:.4f}" else f"{val:.4f}"


def _extract_spline_positions(obj, spline, override_mw=None):
    mw = override_mw if override_mw is not None else obj.matrix_world
    records = []

    if spline.type == 'BEZIER':
        pts = list(spline.bezier_points)
        if len(pts) < 2:
            return []
        world_pts = [(mw @ p.co, mw @ p.handle_left, mw @ p.handle_right) for p in pts]
        if spline.use_cyclic_u:
            world_pts.append(world_pts[0])

        total = len(world_pts)
        for idx, (co, hl, hr) in enumerate(world_pts):
            v_in = co - hl
            v_out = hr - co
            in_len = v_in.length
            out_len = v_out.length

            if idx == 0:
                if out_len > 1e-4:
                    tan_b = v_out.normalized()
                else:
                    chord = world_pts[1][0] - co
                    tan_b = chord.normalized() if chord.length > 1e-4 else Vector((1.0, 0.0, 0.0))
                exp_in = 0.0
                exp_out = out_len
            elif idx == total - 1:
                if in_len > 1e-4:
                    tan_b = v_in.normalized()
                else:
                    chord = co - world_pts[-2][0]
                    tan_b = chord.normalized() if chord.length > 1e-4 else Vector((1.0, 0.0, 0.0))
                exp_in = in_len
                exp_out = 0.0
            else:
                if out_len > 1e-4 and in_len > 1e-4:
                    t_avg = v_in.normalized() + v_out.normalized()
                    tan_b = t_avg.normalized() if t_avg.length > 1e-4 else v_out.normalized()
                elif out_len > 1e-4:
                    tan_b = v_out.normalized()
                elif in_len > 1e-4:
                    tan_b = v_in.normalized()
                else:
                    chord = world_pts[idx + 1][0] - world_pts[idx - 1][0]
                    tan_b = chord.normalized() if chord.length > 1e-4 else Vector((1.0, 0.0, 0.0))
                exp_in = in_len
                exp_out = out_len

            x4_p = _to_x4_pos(co)
            x4_t = Vector(_to_x4_pos(tan_b))
            if x4_t.length > 1e-6:
                x4_t.normalize()
            else:
                x4_t = Vector((1.0, 0.0, 0.0))

            records.append({
                'x': x4_p[0], 'y': x4_p[1], 'z': x4_p[2],
                'tx': x4_t.x, 'ty': x4_t.y, 'tz': x4_t.z,
                'inlength': exp_in, 'outlength': exp_out,
            })
        return records

    raw_pts = [mw @ Vector(p.co[:3]) for p in spline.points]
    if len(raw_pts) < 2:
        return []
    if spline.use_cyclic_u:
        raw_pts.append(raw_pts[0])
    total = len(raw_pts)
    for idx, co in enumerate(raw_pts):
        prev_co = raw_pts[idx - 1] if idx > 0 else None
        next_co = raw_pts[idx + 1] if idx < total - 1 else None
        if prev_co is not None and next_co is not None:
            tan_b = (next_co - prev_co).normalized() if (next_co - prev_co).length > 1e-4 else Vector((1.0, 0.0, 0.0))
            exp_in = (co - prev_co).length / 3.0
            exp_out = (next_co - co).length / 3.0
        elif next_co is not None:
            tan_b = (next_co - co).normalized() if (next_co - co).length > 1e-4 else Vector((1.0, 0.0, 0.0))
            exp_in = 0.0
            exp_out = (next_co - co).length / 3.0
        else:
            tan_b = (co - prev_co).normalized() if (co - prev_co).length > 1e-4 else Vector((1.0, 0.0, 0.0))
            exp_in = (co - prev_co).length / 3.0
            exp_out = 0.0
        x4_p = _to_x4_pos(co)
        x4_t = Vector(_to_x4_pos(tan_b)).normalized()
        records.append({
            'x': x4_p[0], 'y': x4_p[1], 'z': x4_p[2],
            'tx': x4_t.x, 'ty': x4_t.y, 'tz': x4_t.z,
            'inlength': exp_in, 'outlength': exp_out,
        })
    return records


def _indent_xml(elem, level=0):
    i = "\n" + level * "  "
    if len(elem):
        if not elem.text or not elem.text.strip():
            elem.text = i + "  "
        if not elem.tail or not elem.tail.strip():
            elem.tail = i
        for child in elem:
            _indent_xml(child, level + 1)
        if not child.tail or not child.tail.strip():
            child.tail = i
    else:
        if level and (not elem.tail or not elem.tail.strip()):
            elem.tail = i


def _append_volume_boundary(boundaries_el, obj, sector_inv_mat=None):
    sp = obj.x4sc_spline
    cls_map = {'SPHERE': 'sphere', 'CYLINDER': 'cylinder', 'BOX': 'box'}
    b_cls = cls_map.get(sp.boundary_shape)
    if not b_cls:
        return False

    b_attrs = {"class": b_cls}
    if sp.invert_boundary:
        b_attrs["invert"] = "true"
    b_el = ET.SubElement(boundaries_el, "boundary", b_attrs)

    eff_mw = (sector_inv_mat @ obj.matrix_world) if sector_inv_mat is not None else obj.matrix_world
    loc = eff_mw.to_translation()
    if loc.length > 1e-2:
        x4_p = _to_x4_pos(loc)
        ET.SubElement(b_el, "position", {"x": _fmt(x4_p[0]), "y": _fmt(x4_p[1]), "z": _fmt(x4_p[2])})

    rot_mat_b = eff_mw.to_3x3().normalized().to_4x4()
    rot_x4 = (_AXIS_SWAP_4 @ rot_mat_b @ _AXIS_SWAP_4).to_quaternion()
    if abs(abs(rot_x4.w) - 1.0) > 1e-5:
        ET.SubElement(b_el, "quaternion", {
            "qw": _fmt(rot_x4.w),
            "qx": _fmt(rot_x4.x),
            "qy": _fmt(rot_x4.y),
            "qz": _fmt(rot_x4.z),
        })

    scale_vec = eff_mw.to_scale()
    avg_scale = (abs(scale_vec.x) + abs(scale_vec.y) + abs(scale_vec.z)) / 3.0
    if b_cls == 'sphere':
        ET.SubElement(b_el, "size", {"r": _fmt(max(100.0, sp.volume_radius * avg_scale))})
    elif b_cls == 'cylinder':
        r_xy = (abs(scale_vec.x) + abs(scale_vec.y)) * 0.5
        ET.SubElement(b_el, "size", {
            "r": _fmt(max(100.0, sp.volume_radius * r_xy)),
            "linear": _fmt(max(100.0, sp.volume_height * abs(scale_vec.z))),
        })
    else:
        bx, by, bz = sp.volume_box_size
        ET.SubElement(b_el, "size", {
            "x": _fmt(max(100.0, bx * abs(scale_vec.x))),
            "y": _fmt(max(100.0, bz * abs(scale_vec.z))),
            "z": _fmt(max(100.0, by * abs(scale_vec.y))),
        })
    return True


def build_region_elements(region_objects, sector_obj=None):
    sector_inv_mat = sector_obj.matrix_world.inverted() if sector_obj is not None else None
    grouped = {}
    for obj in region_objects:
        if obj.type not in ('CURVE', 'MESH') or not obj.data:
            continue
        sp = obj.x4sc_spline
        if not sp.is_x4_spline:
            continue
        rname = re.sub(r"[^A-Za-z0-9_\-]", "_", (sp.region_name or obj.name).strip()) or "custom_sector_nebula"
        grouped.setdefault(rname, []).append(obj)

    results = []
    for rname, objs in grouped.items():
        primary = next((o for o in objs if not o.x4sc_spline.invert_boundary), objs[0])
        psp = primary.x4sc_spline

        region_el = ET.Element("region", {
            "name": rname,
            "density": _fmt(psp.region_density),
            "rotation": "0",
            "noisescale": _fmt(psp.noisescale),
            "seed": str(max(1, int(psp.seed))),
            "minnoisevalue": _fmt(psp.minnoisevalue),
            "maxnoisevalue": _fmt(psp.maxnoisevalue),
        })

        boundaries_el = ET.SubElement(region_el, "boundaries")
        has_boundary = False
        for obj in objs:
            osp = obj.x4sc_spline
            if obj.type == 'CURVE' and obj.data.splines:
                eff_mw = (sector_inv_mat @ obj.matrix_world) if sector_inv_mat is not None else obj.matrix_world
                scale_vec = eff_mw.to_scale()
                avg_scale = (abs(scale_vec.x) + abs(scale_vec.y) + abs(scale_vec.z)) / 3.0
                tube_r = max(100.0, osp.tube_radius * avg_scale)

                for spline in obj.data.splines:
                    pts = _extract_spline_positions(obj, spline, override_mw=eff_mw)
                    if len(pts) < 2:
                        continue
                    b_attrs = {"class": "splinetube"}
                    if osp.invert_boundary:
                        b_attrs["invert"] = "true"
                    b_el = ET.SubElement(boundaries_el, "boundary", b_attrs)
                    ET.SubElement(b_el, "size", {"r": _fmt(tube_r)})
                    for p in pts:
                        ET.SubElement(b_el, "splineposition", {
                            "x": _fmt(p['x']),
                            "y": _fmt(p['y']),
                            "z": _fmt(p['z']),
                            "tx": _fmt(p['tx']),
                            "ty": _fmt(p['ty']),
                            "tz": _fmt(p['tz']),
                            "inlength": _fmt(p['inlength']),
                            "outlength": _fmt(p['outlength']),
                        })
                    has_boundary = True
            elif obj.type == 'MESH' and osp.boundary_shape in ('SPHERE', 'CYLINDER', 'BOX'):
                if _append_volume_boundary(boundaries_el, obj, sector_inv_mat=sector_inv_mat):
                    has_boundary = True

        if not has_boundary:
            continue

        falloff_el = ET.SubElement(region_el, "falloff")
        lat_el = ET.SubElement(falloff_el, "lateral")
        rad_el = ET.SubElement(falloff_el, "radial")
        lat_steps, rad_steps = region_visualizer.get_falloff_steps(psp)

        for pos_f, val_f in lat_steps:
            ET.SubElement(lat_el, "step", {"position": _fmt(pos_f), "value": _fmt(val_f)})
        for pos_f, val_f in rad_steps:
            ET.SubElement(rad_el, "step", {"position": _fmt(pos_f), "value": _fmt(val_f)})

        fields_el = ET.SubElement(region_el, "fields")
        if psp.include_nebula:
            c = psp.nebula_color
            cr = str(max(0, min(255, int(round(c[0] * 255)))))
            cg = str(max(0, min(255, int(round(c[1] * 255)))))
            cb = str(max(0, min(255, int(round(c[2] * 255)))))
            neb_attrs = {
                "ref": "fogpattern_v2_macro",
                "localred": cr,
                "localgreen": cg,
                "localblue": cb,
                "localdensity": _fmt(psp.local_density),
                "uniformred": cr,
                "uniformgreen": cg,
                "uniformblue": cb,
                "uniformdensity": _fmt(psp.uniform_density),
                "fogdistance": _fmt(psp.fog_distance),
                "backgroundfog": "true" if psp.background_fog else "false",
            }
            if psp.resources != 'NONE':
                neb_attrs["resources"] = psp.resources
            ET.SubElement(fields_el, "nebula", neb_attrs)

        if psp.include_volumetric:
            exp_med = (psp.volumetric_medium_custom or "").strip() or psp.volumetric_medium
            exp_tex = (psp.volumetric_texture_custom or "").strip() or psp.volumetric_texture
            ET.SubElement(fields_el, "volumetricfog", {
                "multiplier": _fmt(psp.volumetric_multiplier),
                "medium": exp_med,
                "texture": exp_tex,
                "lodrule": "nebulafar",
                "size": _fmt(psp.volumetric_size),
                "sizevariation": _fmt(psp.volumetric_sizevariation),
                "densityfactor": _fmt(psp.volumetric_density),
                "rotation": "360",
                "rotationvariation": "0.5",
                "noisescale": _fmt(psp.noisescale),
                "seed": str(max(1, int(psp.seed))),
                "minnoisevalue": _fmt(psp.minnoisevalue),
                "maxnoisevalue": _fmt(psp.maxnoisevalue),
                "distancefactor": "0.0",
            })

        if psp.asteroid_group != 'NONE':
            base_g = psp.asteroid_group
            sub_groups = (
                [base_g, base_g.replace("_l", "_m"), base_g.replace("_l", "_s")]
                if base_g.endswith("_l") else [base_g, "asteroid_silicon_m", "asteroid_ore_s"]
            )
            for idx_g, gname in enumerate(sub_groups):
                ET.SubElement(fields_el, "asteroid", {
                    "groupref": gname,
                    "densityfactor": _fmt(0.4 * (idx_g + 1)),
                    "rotation": "360",
                    "rotationvariation": str(4 * (idx_g + 1)),
                    "noisescale": _fmt(psp.noisescale),
                    "seed": str(max(1, int(psp.seed))),
                    "minnoisevalue": _fmt(min(0.85, psp.minnoisevalue + 0.35)),
                    "maxnoisevalue": _fmt(psp.maxnoisevalue),
                })

        if psp.region_kind == 'HAZARD':
            dmg_el = ET.SubElement(fields_el, "damagefield")
            ET.SubElement(dmg_el, "damage", {"noshield": "150", "shield": "750"})
            ET.SubElement(dmg_el, "effects", {
                "hull": "dmgfx_cockpit_radiation_01",
                "shield": "dmgfx_cockpit_shielddamage_01",
                "mindelay": "0.5",
                "maxdelay": "1.5",
            })

        results.append((rname, region_el, objs))
    return results


def compute_region_group_signature(region_el):
    return ET.tostring(region_el, encoding="utf-8").decode("utf-8")


def build_regions_xml_string(region_objects):
    root = ET.Element("regions", {
        "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
        "xsi:noNamespaceSchemaLocation": "region_definitions.xsd",
    })

    exported_names = []
    for rname, region_el, _objs in build_region_elements(region_objects):
        root.append(region_el)
        exported_names.append(rname)

    _indent_xml(root)
    xml_body = ET.tostring(root, encoding="utf-8").decode("utf-8")

    snippets = []
    for idx, rname in enumerate(exported_names, start=1):
        snippets.append(
            f'  <connection name="Custom_Region_{idx:02d}_connection" ref="regions">\n'
            f'    <offset><position x="0" y="0" z="0" /></offset>\n'
            f'    <macro name="Custom_Region_{idx:02d}_macro">\n'
            f'      <component connection="cluster" ref="standardregion" />\n'
            f'      <properties><region ref="{rname}" /></properties>\n'
            f'    </macro>\n'
            f'  </connection>'
        )
    comment_block = (
        "\n<!-- Example clusters.xml / sector connection snippets for these regions:\n"
        + "\n".join(snippets)
        + "\n-->\n"
    ) if snippets else ""

    return '<?xml version="1.0" encoding="utf-8"?>\n' + xml_body + comment_block


class X4SC_OT_CreateSampleSpline(bpy.types.Operator):
    bl_idname = "x4sc.create_sample_spline"
    bl_label = "Create Sample Spline"
    bl_description = "Creates a prebuilt X4 spline nebula inside the sector that can be moved, edited, and exported"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        props = scene.x4sc_props
        sector_radius_m = props.sector_size_km * 1000.0
        presets = _make_sample_presets(sector_radius_m)
        preset = presets[props.spline_sample_type]
        region_name = _unique_region_name(preset['region'])

        offset = scene.cursor.location.copy() if props.spline_spawn_at_cursor else Vector((0.0, 0.0, 0.0))

        bpy.ops.object.select_all(action='DESELECT')
        created = []
        for item in preset['items']:
            obj = _create_spline_object(
                scene=scene,
                name=item['name'],
                region_name=region_name,
                tube_radius=item['radius'],
                points_with_handles=item['points'],
                cyclic=item['cyclic'],
                invert=item['invert'],
                falloff=item['falloff'],
                color=item['color'],
                medium=item['medium'],
                texture=item['texture'],
                offset=offset,
            )
            obj.select_set(True)
            created.append(obj)

        if created:
            context.view_layer.objects.active = created[0]

        self.report({'INFO'}, f"Created {len(created)} X4 spline object(s) for region '{region_name}'.")
        return {'FINISHED'}


class X4SC_OT_ConvertCurveToX4Spline(bpy.types.Operator):
    bl_idname = "x4sc.convert_to_x4_spline"
    bl_label = "Setup Active Curve as X4 Spline"
    bl_description = "Tags the active Blender Curve with X4 splinetube nebula settings and 3D tube preview"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'CURVE' and not obj.x4sc_spline.is_x4_spline

    def execute(self, context):
        obj = context.active_object
        sp = obj.x4sc_spline
        sp.is_x4_spline = True
        sp.boundary_shape = 'SPLINETUBE'
        sp.region_name = _unique_region_name(re.sub(r"[^A-Za-z0-9_\-]", "_", obj.name.lower()))
        obj.data.dimensions = '3D'
        obj.data.fill_mode = 'FULL'
        obj.data.bevel_depth = max(100.0, sp.tube_radius)
        obj.data.bevel_resolution = 4
        obj.data.use_fill_caps = True
        nebula_shader.apply_region_preview_shader(obj)
        self.report({'INFO'}, f"'{obj.name}' is now configured as an X4 Spline Region.")
        return {'FINISHED'}


class X4SC_OT_CreateRegionVolume(bpy.types.Operator):
    bl_idname = "x4sc.create_region_volume"
    bl_label = "Create Region Volume"
    bl_description = "Creates a Sphere, Cylinder, or Box X4 region volume inside the sector"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        props = scene.x4sc_props
        r = props.sector_size_km * 1000.0
        loc = scene.cursor.location.copy() if props.spline_spawn_at_cursor else Vector((0.0, 0.0, 0.0))

        choice = props.region_sample_shape
        if choice == 'P1_40KM_ASTEROID_FIELD':
            rname = _unique_region_name("p1_40km_asteroid_field")
            obj = _create_volume_object(
                scene, "X4_Region_p1_40km_asteroid_field", rname, shape='CYLINDER', kind='ASTEROIDS',
                radius=25000.0, height=5000.0, falloff='TAPERED',
                color=(0.86, 0.56, 0.24), medium='fog_asteroidbelt',
                asteroid_group='asteroid_ore_xl', location=loc,
                density=4.5, noisescale=1500.0, seed=2001,
                minnoisevalue=0.35, maxnoisevalue=1.0,
                lateral_steps=region_visualizer.P1_40KM_LATERAL_STEPS,
                radial_steps=region_visualizer.P1_40KM_RADIAL_STEPS,
            )
        elif choice == 'SPHERE_NEBULA':
            rname = _unique_region_name("custom_nebula_sphere")
            obj = _create_volume_object(
                scene, "X4_Region_Sphere", rname, shape='SPHERE', kind='NEBULA',
                radius=round(0.22 * r, -2), color=(0.35, 0.68, 0.98), medium='fog_whiteblue', location=loc,
            )
        elif choice == 'CYL_ASTEROID':
            rname = _unique_region_name("custom_asteroid_belt")
            obj = _create_volume_object(
                scene, "X4_Region_Cylinder", rname, shape='CYLINDER', kind='ASTEROIDS',
                radius=round(0.25 * r, -2), height=round(0.10 * r, -2),
                color=(0.88, 0.56, 0.24), medium='fog_asteroidbelt',
                asteroid_group='asteroid_ore_l', location=loc,
            )
        elif choice == 'BOX_HAZARD':
            rname = _unique_region_name("custom_hazard_box")
            obj = _create_volume_object(
                scene, "X4_Region_Box", rname, shape='BOX', kind='HAZARD',
                box_size=(round(0.35 * r, -2), round(0.25 * r, -2), round(0.12 * r, -2)),
                color=(1.0, 0.35, 0.12), medium='fog_dangerregion', location=loc,
            )
        else:
            rname = _unique_region_name("custom_cutout_sphere")
            obj = _create_volume_object(
                scene, "X4_Region_Cutout", rname, shape='SPHERE', kind='NEBULA',
                radius=round(0.12 * r, -2), invert=True, location=loc,
            )

        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        context.view_layer.objects.active = obj
        self.report({'INFO'}, f"Created {obj.x4sc_spline.boundary_shape} region '{obj.name}' ({rname}).")
        return {'FINISHED'}


class X4SC_OT_FlipSplineDirection(bpy.types.Operator):
    bl_idname = "x4sc.flip_spline_direction"
    bl_label = "Reverse Spline Direction"
    bl_description = "Flips start/end direction of the active curve (affects lateral falloff direction)"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'CURVE'

    def execute(self, context):
        obj = context.active_object
        prev_mode = obj.mode
        if prev_mode != 'EDIT':
            bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.curve.select_all(action='SELECT')
        bpy.ops.curve.switch_direction()
        if prev_mode != 'EDIT':
            bpy.ops.object.mode_set(mode=prev_mode)
        self.report({'INFO'}, f"Reversed spline direction on '{obj.name}'.")
        return {'FINISHED'}


class X4SC_OT_ExportSplineRegions(bpy.types.Operator, ExportHelper):
    bl_idname = "x4sc.export_spline_regions"
    bl_label = "Export X4 Region XML"
    bl_description = "Exports all (or selected) X4 spline and volume regions to a region_definitions.xml file"
    filename_ext = ".xml"
    filter_glob: StringProperty(default="*.xml", options={'HIDDEN'})

    def invoke(self, context, event):
        if not self.filepath:
            self.filepath = "region_definitions_custom.xml"
        return super().invoke(context, event)

    def execute(self, context):
        props = context.scene.x4sc_props
        candidates = context.selected_objects if props.spline_export_selected_only else bpy.data.objects
        regions = [o for o in candidates if o.type in ('CURVE', 'MESH') and o.x4sc_spline.is_x4_spline]

        if not regions:
            self.report({'WARNING'}, "No X4 Region objects found to export.")
            return {'CANCELLED'}

        xml_text = build_regions_xml_string(regions)
        os.makedirs(os.path.dirname(os.path.abspath(self.filepath)), exist_ok=True)
        with open(self.filepath, "w", encoding="utf-8") as f:
            f.write(xml_text)

        self.report({'INFO'}, f"Exported {len(regions)} region object(s) to {os.path.basename(self.filepath)}.")
        return {'FINISHED'}


def _parse_xml_root_with_comments(filepath):
    try:
        parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
        tree = ET.parse(filepath, parser=parser)
        return tree.getroot()
    except TypeError:
        return ET.parse(filepath).getroot()


_SHAPE_SHORT = {'splinetube': 'Spline', 'sphere': 'Sphere', 'cylinder': 'Cyl', 'box': 'Box'}


def _iter_region_entries(root, splines_only=True):
    pending_hint = ""
    allowed = ('splinetube',) if splines_only else ('splinetube', 'sphere', 'cylinder', 'box')
    for child in root:
        if child.tag == ET.Comment:
            txt = " ".join((child.text or "").split())
            if txt and len(txt) <= 64 and not txt.startswith("Example"):
                pending_hint = txt
            continue
        if child.tag == "region":
            raw_bounds = child.findall("./boundary") + child.findall("./boundaries/boundary")
            boundaries = [b for b in raw_bounds if b.get("class", "").lower() in allowed]
            if boundaries:
                yield child, pending_hint, boundaries
            pending_hint = ""
        else:
            pending_hint = ""


def scan_xml_spline_regions(scene, filepath):
    props = scene.x4sc_props
    props.xml_spline_items.clear()
    props.xml_spline_index = 0

    abs_path = bpy.path.abspath(filepath).strip()
    if not abs_path or not os.path.isfile(abs_path):
        return 0

    root = _parse_xml_root_with_comments(abs_path)
    for region_el, hint, boundaries in _iter_region_entries(root, splines_only=props.xml_splines_only):
        item = props.xml_spline_items.add()
        rname = region_el.get("name", "unnamed_region")
        primary_cls = boundaries[0].get("class", "splinetube").lower()
        item.shape_label = _SHAPE_SHORT.get(primary_cls, primary_cls)
        item.name = f"{rname} {hint} {item.shape_label}".strip()
        item.region_name = rname
        item.comment_hint = hint
        item.boundary_count = len(boundaries)
        item.invert_count = sum(1 for b in boundaries if b.get("invert", "false").lower() == "true")
        item.point_count = sum(len(b.findall("splineposition")) for b in boundaries)
        size_el = boundaries[0].find("size")
        if size_el is not None:
            item.radius_m = float(size_el.get("r", size_el.get("x", 18000.0)))
        else:
            item.radius_m = 18000.0
        item.has_nebula = region_el.find("./fields/nebula") is not None
        item.has_volumetric = region_el.find("./fields/volumetricfog") is not None

    return len(props.xml_spline_items)


def _detect_falloff_preset(region_el):
    lat_steps = region_el.findall("./falloff/lateral/step")
    if lat_steps:
        vals = [float(s.get("value", 1.0)) for s in lat_steps]
        if vals[0] < 0.25 or vals[-1] < 0.25:
            return 'TAPERED'
    rad_steps = region_el.findall("./falloff/radial/step")
    if len(rad_steps) >= 2 and float(rad_steps[-2].get("position", 0.5)) >= 0.95:
        return 'SHARP'
    return 'UNIFORM_SOFT'


def _extract_step_string(step_els):
    pairs = []
    for s in step_els:
        pos_s = s.get("position")
        val_s = s.get("value")
        if pos_s is None or val_s is None:
            continue
        pairs.append(f"{pos_s}:{val_s}")
    return ", ".join(pairs)


def _apply_region_field_props(obj, region_el, neb_el, vfog_el, ast_el):
    osp = obj.x4sc_spline
    ast_els = region_el.findall("./fields/asteroid")
    neb_els = region_el.findall("./fields/nebula")

    with properties.suspend_region_updates():
        osp.region_density = float(region_el.get("density", 1.0))

        lat_str = _extract_step_string(region_el.findall("./falloff/lateral/step"))
        rad_str = _extract_step_string(region_el.findall("./falloff/radial/step"))
        if lat_str:
            osp.falloff_lateral_steps = lat_str
        if rad_str:
            osp.falloff_radial_steps = rad_str

        def _first_attr(attr, default_val):
            if region_el.get(attr) is not None:
                return region_el.get(attr)
            for a in ast_els:
                if a.get(attr) is not None:
                    return a.get(attr)
            if vfog_el is not None and vfog_el.get(attr) is not None:
                return vfog_el.get(attr)
            return default_val

        osp.noisescale = max(100.0, float(_first_attr("noisescale", 10000.0)))
        osp.seed = max(1, int(float(_first_attr("seed", 8888))))

        if region_el.get("minnoisevalue") is not None:
            osp.minnoisevalue = float(region_el.get("minnoisevalue"))
        elif ast_els:
            min_vals = [float(a.get("minnoisevalue")) for a in ast_els if a.get("minnoisevalue") is not None]
            osp.minnoisevalue = min(min_vals) if min_vals else 0.35
        elif vfog_el is not None and vfog_el.get("minnoisevalue") is not None:
            osp.minnoisevalue = float(vfog_el.get("minnoisevalue"))
        else:
            osp.minnoisevalue = 0.15

        if region_el.get("maxnoisevalue") is not None:
            osp.maxnoisevalue = float(region_el.get("maxnoisevalue"))
        elif ast_els:
            max_vals = [float(a.get("maxnoisevalue")) for a in ast_els if a.get("maxnoisevalue") is not None]
            osp.maxnoisevalue = max(max_vals) if max_vals else 1.0
        elif vfog_el is not None and vfog_el.get("maxnoisevalue") is not None:
            osp.maxnoisevalue = float(vfog_el.get("maxnoisevalue"))
        else:
            osp.maxnoisevalue = 1.0

        if ast_els:
            grefs = " ".join((a.get("groupref", "") or "").lower() for a in ast_els)
            if "nividium" in grefs or ("ore" in grefs and "silicon" in grefs):
                osp.asteroid_group = 'asteroid_ore_xl'
            elif "ice" in grefs:
                osp.asteroid_group = 'asteroid_ice_l'
            elif "silicon" in grefs:
                osp.asteroid_group = 'asteroid_silicon_l'
            else:
                osp.asteroid_group = 'asteroid_ore_l'
        else:
            osp.asteroid_group = 'NONE'

        active_neb_el = next(
            (n for n in neb_els if float(n.get("localdensity", 0.0)) > 1e-4 or float(n.get("uniformdensity", 0.0)) > 1e-4),
            None,
        )
        ref_neb = active_neb_el or neb_el
        if ref_neb is not None:
            osp.include_nebula = active_neb_el is not None or vfog_el is None
            osp.local_density = float(ref_neb.get("localdensity", 0.075))
            osp.uniform_density = float(ref_neb.get("uniformdensity", 0.30))
            osp.fog_distance = float(ref_neb.get("fogdistance", 15000.0))
            osp.background_fog = ref_neb.get("backgroundfog", "false").lower() == "true"
            res_val = ref_neb.get("resources", "NONE")
            if res_val in ('hydrogen', 'helium', 'methane'):
                osp.resources = res_val
        else:
            osp.include_nebula = False

        if vfog_el is not None:
            osp.include_volumetric = True
            med = (vfog_el.get("medium") or "fog_whiteblue").strip()
            preset_meds = {
                'fog_whiteblue', 'fog_purplethin', 'fog_asteroidbelt', 'fog_wreckfield',
                'fog_greystructure', 'fog_dangerregion', 'hydrogen', 'helium',
            }
            if med in preset_meds:
                osp.volumetric_medium = med
                osp.volumetric_medium_custom = ""
            else:
                osp.volumetric_medium_custom = med
            tex = (vfog_el.get("texture") or "").strip().replace("\\", "/")
            preset_texs = {
                'assets/textures/environments/fog_maskrnd_06_gui',
                'assets/textures/environments/fog_maskrnd_07',
                'assets/textures/environments/fog_smoothclouds_03',
                'assets/textures/environments/fog_pattern_01_gui',
            }
            if tex in preset_texs:
                osp.volumetric_texture = tex
                osp.volumetric_texture_custom = ""
            elif tex:
                osp.volumetric_texture_custom = tex
            osp.volumetric_size = float(vfog_el.get("size", 32000.0))
            osp.volumetric_sizevariation = float(vfog_el.get("sizevariation", 0.5))
            osp.volumetric_density = float(vfog_el.get("densityfactor", 0.025))
            osp.volumetric_multiplier = float(vfog_el.get("multiplier", 1.5))
        else:
            osp.include_volumetric = False

        has_dmg = region_el.find("./fields/damagefield") is not None
        has_any_fog = (active_neb_el is not None) or (vfog_el is not None)
        if has_dmg:
            osp.region_kind = 'HAZARD'
        elif ast_el is not None and not has_any_fog:
            osp.region_kind = 'ASTEROIDS'
        elif ast_el is not None:
            osp.region_kind = 'MIXED'
        else:
            osp.region_kind = 'NEBULA'

    nebula_shader.apply_region_preview_shader(obj)


def _resolve_region_visual_color(scene, region_el, neb_el, vfog_el, ast_el):
    neb_els = region_el.findall("./fields/nebula")
    active_neb = next(
        (n for n in neb_els if float(n.get("localdensity", 0.0)) > 1e-4 or float(n.get("uniformdensity", 0.0)) > 1e-4),
        None,
    )
    med_col = None
    if vfog_el is not None and vfog_el.get("medium"):
        med_col = universe_index.get_medium_color(scene, vfog_el.get("medium"))

    if active_neb is not None:
        ld = float(active_neb.get("localdensity", 0.0))
        ud = float(active_neb.get("uniformdensity", 0.0))
        if ld > 1e-4 and active_neb.get("localred") is not None:
            nr = float(active_neb.get("localred", 90))
            ng = float(active_neb.get("localgreen", 165))
            nb = float(active_neb.get("localblue", 250))
        else:
            nr = float(active_neb.get("uniformred", active_neb.get("localred", 90)))
            ng = float(active_neb.get("uniformgreen", active_neb.get("localgreen", 165)))
            nb = float(active_neb.get("uniformblue", active_neb.get("localblue", 250)))

        is_neutral = (max(nr, ng, nb) - min(nr, ng, nb)) < 6.0
        if is_neutral and med_col is not None:
            return med_col
        res_attr = (active_neb.get("resources") or "").lower()
        if is_neutral and res_attr in ('hydrogen', 'helium', 'methane'):
            gas_tints = {
                'hydrogen': (0.94, 0.62, 0.52),
                'helium': (0.64, 0.82, 1.00),
                'methane': (0.36, 0.86, 0.72),
            }
            return gas_tints[res_attr]

        c_max = max(nr, ng, nb)
        if c_max > 1e-3:
            boost = 1.0 if c_max >= 70.0 else min(3.5, 95.0 / c_max)
            neb_col = (
                max(0.05, min(1.0, (nr / 255.0) * boost)),
                max(0.05, min(1.0, (ng / 255.0) * boost)),
                max(0.05, min(1.0, (nb / 255.0) * boost)),
            )
            if med_col is not None:
                return (
                    neb_col[0] * 0.45 + med_col[0] * 0.55,
                    neb_col[1] * 0.45 + med_col[1] * 0.55,
                    neb_col[2] * 0.45 + med_col[2] * 0.55,
                )
            return neb_col

    if med_col is not None:
        return med_col
    if ast_el is not None:
        grefs = " ".join((a.get("groupref", "") or "").lower() for a in region_el.findall("./fields/asteroid"))
        if "ice" in grefs:
            return (0.56, 0.80, 0.98)
        if "silicon" in grefs and "ore" not in grefs:
            return (0.52, 0.64, 0.78)
        return (0.86, 0.56, 0.26)
    return (0.38, 0.68, 0.98)


def _import_region_element(scene, region_el, boundaries, col_name, base_name=None,
                           offset_loc=None, offset_quat_x4=None, conn_name=None):
    rname = region_el.get("name", "imported_region")
    name_prefix = base_name or rname
    neb_el = region_el.find("./fields/nebula")
    vfog_el = region_el.find("./fields/volumetricfog")
    ast_el = region_el.find("./fields/asteroid")
    falloff_preset = _detect_falloff_preset(region_el)
    color = _resolve_region_visual_color(scene, region_el, neb_el, vfog_el, ast_el)

    off_loc_v = Vector(offset_loc) if offset_loc is not None else Vector((0.0, 0.0, 0.0))
    if offset_quat_x4 is not None:
        oq_x4 = Quaternion(offset_quat_x4)
        off_rot_m4 = _AXIS_SWAP_4 @ oq_x4.to_matrix().to_4x4() @ _AXIS_SWAP_4
    else:
        off_rot_m4 = Matrix.Identity(4)
    off_mat = Matrix.Translation(off_loc_v) @ off_rot_m4

    created = []
    for b_idx, b_el in enumerate(boundaries, start=1):
        b_cls = b_el.get("class", "").lower()
        size_el = b_el.find("size")
        invert = b_el.get("invert", "false").lower() == "true"
        obj_name = name_prefix if len(boundaries) == 1 else f"{name_prefix}_b{b_idx}"

        if b_cls == 'splinetube':
            tube_r = float(size_el.get("r", 18000.0)) if size_el is not None else 18000.0
            sp_els = b_el.findall("splineposition")
            if len(sp_els) < 2:
                continue

            pts_handles = []
            for sp_el in sp_els:
                co = _from_x4_pos(sp_el.get("x", 0), sp_el.get("y", 0), sp_el.get("z", 0))
                tan = _from_x4_pos(sp_el.get("tx", 1), sp_el.get("ty", 0), sp_el.get("tz", 0))
                if tan.length > 1e-6:
                    tan.normalize()
                else:
                    tan = Vector((1.0, 0.0, 0.0))
                in_len = float(sp_el.get("inlength", 0.0))
                out_len = float(sp_el.get("outlength", 0.0))
                pts_handles.append((co, co - tan * in_len, co + tan * out_len))

            cyclic = False
            if len(pts_handles) >= 3 and (pts_handles[0][0] - pts_handles[-1][0]).length < 1.0:
                first_co, _, first_hr = pts_handles[0]
                _, last_hl, _ = pts_handles[-1]
                pts_handles[0] = (first_co, last_hl, first_hr)
                pts_handles.pop()
                cyclic = True

            obj = _create_spline_object(
                scene=scene,
                name=obj_name,
                region_name=rname,
                tube_radius=tube_r,
                points_with_handles=pts_handles,
                cyclic=cyclic,
                invert=invert,
                falloff=falloff_preset,
                color=color,
                collection_name=col_name,
                apply_shader=False,
            )
            obj.matrix_world = off_mat
            if conn_name:
                obj["x4sc_region_conn"] = conn_name
            _apply_region_field_props(obj, region_el, neb_el, vfog_el, ast_el)
            created.append(obj)

        elif b_cls in ('sphere', 'cylinder', 'box'):
            pos_el = b_el.find("position")
            loc = _from_x4_pos(pos_el.get("x", 0), pos_el.get("y", 0), pos_el.get("z", 0)) if pos_el is not None else Vector((0.0, 0.0, 0.0))

            b_rot_m4 = Matrix.Identity(4)
            quat_el = b_el.find("quaternion")
            if quat_el is not None:
                q_x4 = Quaternion((
                    float(quat_el.get("qw", 1.0)),
                    float(quat_el.get("qx", 0.0)),
                    float(quat_el.get("qy", 0.0)),
                    float(quat_el.get("qz", 0.0)),
                ))
                b_rot_m4 = _AXIS_SWAP_4 @ q_x4.to_matrix().to_4x4() @ _AXIS_SWAP_4

            combined_m4 = off_mat @ Matrix.Translation(loc) @ b_rot_m4
            final_loc = combined_m4.to_translation()
            final_rot = combined_m4.to_euler()

            r_val = float(size_el.get("r", 40000.0)) if size_el is not None else 40000.0
            h_val = float(size_el.get("linear", 25000.0)) if size_el is not None else 25000.0
            bx = float(size_el.get("x", 60000.0)) if size_el is not None else 60000.0
            by_h = float(size_el.get("y", 25000.0)) if size_el is not None else 25000.0
            bz_d = float(size_el.get("z", 60000.0)) if size_el is not None else 60000.0

            obj = _create_volume_object(
                scene=scene,
                name=obj_name,
                region_name=rname,
                shape=b_cls.upper(),
                radius=r_val,
                height=h_val,
                box_size=(bx, bz_d, by_h),
                invert=invert,
                falloff=falloff_preset,
                color=color,
                location=final_loc,
                rotation_euler=(final_rot.x, final_rot.y, final_rot.z),
                collection_name=col_name,
                apply_shader=False,
            )
            if conn_name:
                obj["x4sc_region_conn"] = conn_name
            _apply_region_field_props(obj, region_el, neb_el, vfog_el, ast_el)
            created.append(obj)

    return created


def import_sector_regions(scene, sector_obj, region_entries):
    if not region_entries:
        return 0

    existing_conns = {
        obj.get("x4sc_region_conn")
        for obj in bpy.data.objects
        if obj.get("x4sc_region_conn")
    }

    sec_world = sector_obj.matrix_world if sector_obj is not None else Matrix.Identity(4)
    sec_loc = sec_world.to_translation()
    sec_rot = sec_world.to_quaternion()

    imported_count = 0
    for entry in region_entries:
        conn_name = entry["conn_name"]
        if conn_name in existing_conns:
            continue

        region_el = entry["region_el"]
        boundaries = region_el.findall("./boundary") or region_el.findall("./boundaries/boundary")
        if not boundaries:
            continue

        has_visual = (
            region_el.find("./fields/nebula") is not None
            or region_el.find("./fields/volumetricfog") is not None
            or region_el.find("./fields/asteroid") is not None
            or region_el.find("./fields/damagefield") is not None
            or region_el.find("./fields/positional") is not None
            or region_el.find("./fields/debris") is not None
        )
        if not has_visual:
            continue

        sq_x4 = Quaternion(entry.get("sec_quat_x4", (1.0, 0.0, 0.0, 0.0)))
        sec_inv_rot_b = (_AXIS_SWAP_4 @ sq_x4.to_matrix().to_4x4() @ _AXIS_SWAP_4).to_3x3().inverted()
        rel_pos = sec_inv_rot_b @ Vector(entry["pos_b"])
        world_loc = sec_loc + (sec_rot @ rel_pos)

        base_name = conn_name[:-len("_connection")] if conn_name.endswith("_connection") else conn_name
        first_cls = (boundaries[0].get("class", "") or "").lower()
        col_name = SPLINE_COLLECTION_NAME if first_cls == 'splinetube' else REGION_VOL_COLLECTION_NAME

        created = _import_region_element(
            scene=scene,
            region_el=region_el,
            boundaries=boundaries,
            col_name=col_name,
            base_name=base_name,
            offset_loc=world_loc,
            offset_quat_x4=entry.get("quat_x4"),
            conn_name=conn_name,
        )
        if created:
            for _rn, _rel_el, _gobjs in build_region_elements(created, sector_obj=sector_obj):
                sig = compute_region_group_signature(_rel_el)
                for _go in _gobjs:
                    _go["x4sc_orig_region_sig"] = sig
            imported_count += len(created)
            existing_conns.add(conn_name)

    return imported_count


class X4SC_OT_BrowseRegionXml(bpy.types.Operator, ImportHelper):
    bl_idname = "x4sc.browse_region_xml"
    bl_label = "Load Region XML..."
    bl_description = "Selects a region_definitions.xml file and lists matching regions found inside"
    filename_ext = ".xml"
    filter_glob: StringProperty(default="*.xml", options={'HIDDEN'})

    def execute(self, context):
        props = context.scene.x4sc_props
        props.spline_xml_path = self.filepath
        count = len(props.xml_spline_items)
        if count == 0:
            self.report({'WARNING'}, f"No matching regions found in {os.path.basename(self.filepath)}.")
        else:
            self.report({'INFO'}, f"Found {count} region(s) in {os.path.basename(self.filepath)}.")
        return {'FINISHED'}


class X4SC_OT_ScanRegionXml(bpy.types.Operator):
    bl_idname = "x4sc.scan_region_xml"
    bl_label = "Rescan Region XML"
    bl_description = "Re-reads the selected region_definitions.xml and updates the list"

    def execute(self, context):
        props = context.scene.x4sc_props
        abs_path = bpy.path.abspath(props.spline_xml_path).strip()
        if not abs_path or not os.path.isfile(abs_path):
            self.report({'WARNING'}, "Selected Region XML file does not exist.")
            return {'CANCELLED'}
        try:
            count = scan_xml_spline_regions(context.scene, abs_path)
        except Exception as exc:
            self.report({'ERROR'}, f"Failed to parse XML: {exc}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Listed {count} region(s).")
        return {'FINISHED'}


class X4SC_OT_ToggleXmlSplineSelection(bpy.types.Operator):
    bl_idname = "x4sc.toggle_xml_spline_selection"
    bl_label = "Toggle XML Region Selection"
    bl_description = "Checks or unchecks all listed XML regions"

    mode: EnumProperty(
        items=[('ALL', "All", ""), ('NONE', "None", "")],
        default='ALL',
    )

    def execute(self, context):
        val = (self.mode == 'ALL')
        for item in context.scene.x4sc_props.xml_spline_items:
            item.selected = val
        return {'FINISHED'}


class X4SC_OT_ImportSelectedXmlSplines(bpy.types.Operator):
    bl_idname = "x4sc.import_selected_xml_splines"
    bl_label = "Import Selected Regions"
    bl_description = "Imports all checked regions (or the highlighted list entry if none are checked)"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return len(context.scene.x4sc_props.xml_spline_items) > 0

    def execute(self, context):
        scene = context.scene
        props = scene.x4sc_props
        abs_path = bpy.path.abspath(props.spline_xml_path).strip()
        if not abs_path or not os.path.isfile(abs_path):
            self.report({'ERROR'}, "Region XML path is missing or invalid.")
            return {'CANCELLED'}

        target_names = [it.region_name for it in props.xml_spline_items if it.selected]
        if not target_names and 0 <= props.xml_spline_index < len(props.xml_spline_items):
            target_names = [props.xml_spline_items[props.xml_spline_index].region_name]

        target_set = set(target_names)
        if not target_set:
            self.report({'WARNING'}, "No regions selected.")
            return {'CANCELLED'}

        try:
            root = _parse_xml_root_with_comments(abs_path)
        except Exception as exc:
            self.report({'ERROR'}, f"Failed to parse XML: {exc}")
            return {'CANCELLED'}

        col_name = f"X4_Imported_{os.path.splitext(os.path.basename(abs_path))[0]}"
        bpy.ops.object.select_all(action='DESELECT')
        created_all = []
        for region_el, _, boundaries in _iter_region_entries(root, splines_only=props.xml_splines_only):
            if region_el.get("name", "") in target_set:
                created_all.extend(_import_region_element(scene, region_el, boundaries, col_name))

        for obj in created_all:
            obj.select_set(True)
        if created_all:
            context.view_layer.objects.active = created_all[0]

        self.report({'INFO'}, f"Imported {len(created_all)} region object(s) from {os.path.basename(abs_path)}.")
        return {'FINISHED'}


class X4SC_OT_ImportSplineRegions(bpy.types.Operator, ImportHelper):
    bl_idname = "x4sc.import_spline_regions"
    bl_label = "Import All from Region XML"
    bl_description = "Imports all <boundary class='splinetube'> regions from an X4 region_definitions.xml file"
    filename_ext = ".xml"
    filter_glob: StringProperty(default="*.xml", options={'HIDDEN'})

    def execute(self, context):
        scene = context.scene
        try:
            root = _parse_xml_root_with_comments(self.filepath)
        except Exception as exc:
            self.report({'ERROR'}, f"Failed to parse XML: {exc}")
            return {'CANCELLED'}

        col_name = f"X4_Imported_{os.path.splitext(os.path.basename(self.filepath))[0]}"
        imported_count = 0
        for region_el, _, boundaries in _iter_region_entries(root, splines_only=True):
            imported_count += len(_import_region_element(scene, region_el, boundaries, col_name))

        if imported_count == 0:
            self.report({'WARNING'}, "No <boundary class='splinetube'> regions found in XML.")
            return {'CANCELLED'}

        self.report({'INFO'}, f"Imported {imported_count} splinetube boundary object(s) from {os.path.basename(self.filepath)}.")
        return {'FINISHED'}


classes = (
    X4SC_OT_CreateSampleSpline,
    X4SC_OT_ConvertCurveToX4Spline,
    X4SC_OT_CreateRegionVolume,
    X4SC_OT_FlipSplineDirection,
    X4SC_OT_BrowseRegionXml,
    X4SC_OT_ScanRegionXml,
    X4SC_OT_ToggleXmlSplineSelection,
    X4SC_OT_ImportSelectedXmlSplines,
    X4SC_OT_ExportSplineRegions,
    X4SC_OT_ImportSplineRegions,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

