import math
import bpy


_FALLOFF_PRESETS = {
    'TAPERED': (
        [(0.0, 0.0), (0.1, 1.0), (0.5, 1.0), (0.9, 1.0), (1.0, 0.0)],
        [(0.0, 1.0), (0.5, 1.0), (0.75, 0.85), (1.0, 0.0)],
    ),
    'UNIFORM_SOFT': (
        [(0.0, 1.0), (0.5, 1.0), (1.0, 1.0)],
        [(0.0, 1.0), (0.65, 0.9), (1.0, 0.0)],
    ),
    'SHARP': (
        [(0.0, 1.0), (0.5, 1.0), (1.0, 1.0)],
        [(0.0, 1.0), (0.99, 1.0), (1.0, 0.0)],
    ),
}

P1_40KM_LATERAL_STEPS = "0.0:0.0, 0.1:1.0, 0.9:1.0, 1.0:0.0"
P1_40KM_RADIAL_STEPS = "0.0:1.0, 0.3:1.0, 0.5:0.9, 0.9:0.4, 1.0:0.0"

_MOD_NAME = "X4SC_RegionField"


def parse_falloff_steps(raw_text, fallback):
    txt = (raw_text or "").strip()
    if not txt:
        return list(fallback)

    parsed = []
    for token in txt.replace(";", ",").split(","):
        token = token.strip()
        if not token or ":" not in token:
            continue
        p_s, v_s = token.split(":", 1)
        try:
            pos = max(0.0, min(1.0, float(p_s.strip())))
            val = max(0.0, min(1.0, float(v_s.strip())))
            parsed.append((pos, val))
        except ValueError:
            continue

    if len(parsed) < 2:
        return list(fallback)

    parsed.sort(key=lambda pair: pair[0])
    return parsed


def get_falloff_steps(sp):
    lat_fb, rad_fb = _FALLOFF_PRESETS.get(sp.falloff_preset, _FALLOFF_PRESETS['TAPERED'])
    lat = parse_falloff_steps(getattr(sp, "falloff_lateral_steps", ""), lat_fb)
    rad = parse_falloff_steps(getattr(sp, "falloff_radial_steps", ""), rad_fb)
    return lat, rad


def populate_float_curve(mapping, steps):
    curve = mapping.curves[0]
    pts = curve.points
    while len(pts) > 2:
        pts.remove(pts[-1])

    pts[0].location = steps[0]
    pts[0].handle_type = 'VECTOR'
    pts[1].location = steps[-1]
    pts[1].handle_type = 'VECTOR'

    for pos, val in steps[1:-1]:
        pt = pts.new(pos, val)
        pt.handle_type = 'VECTOR'

    for pt in curve.points:
        pt.handle_type = 'VECTOR'

    mapping.use_clip = True
    mapping.clip_min_x = 0.0
    mapping.clip_max_x = 1.0
    mapping.clip_min_y = 0.0
    mapping.clip_max_y = 1.0
    mapping.update()


def _first_enabled_input(node, name):
    for sock in node.inputs:
        if sock.name == name and sock.enabled:
            return sock
    for sock in node.inputs:
        if sock.name == name:
            return sock
    return None


def _first_enabled_output(node, name):
    for sock in node.outputs:
        if sock.name == name and sock.enabled:
            return sock
    for sock in node.outputs:
        if sock.name == name:
            return sock
    return None


def _math_node(nodes, op, loc, a=None, b=None, clamp=False):
    nd = nodes.new('ShaderNodeMath')
    nd.operation = op
    nd.use_clamp = clamp
    nd.location = loc
    if a is not None:
        nd.inputs[0].default_value = a
    if b is not None:
        nd.inputs[1].default_value = b
    return nd


def _vec_math(nodes, op, loc):
    nd = nodes.new('ShaderNodeVectorMath')
    nd.operation = op
    nd.location = loc
    return nd


def _store_float_attr(nodes, links, geo_sock, attr_name, val_sock_or_float, loc, domain='POINT'):
    st = nodes.new('GeometryNodeStoreNamedAttribute')
    st.data_type = 'FLOAT'
    st.domain = domain
    st.location = loc
    st.inputs['Name'].default_value = attr_name
    links.new(geo_sock, st.inputs['Geometry'])
    val_in = _first_enabled_input(st, 'Value')
    if isinstance(val_sock_or_float, (int, float)):
        val_in.default_value = float(val_sock_or_float)
    else:
        links.new(val_sock_or_float, val_in)
    return st.outputs['Geometry']


def _rand_float(nodes, links, id_out, loc, rmin, rmax, seed_val):
    r = nodes.new('FunctionNodeRandomValue')
    r.data_type = 'FLOAT'
    r.location = loc
    _first_enabled_input(r, 'Min').default_value = rmin
    _first_enabled_input(r, 'Max').default_value = rmax
    _first_enabled_input(r, 'Seed').default_value = seed_val % 100000
    links.new(id_out, _first_enabled_input(r, 'ID'))
    return _first_enabled_output(r, 'Value')


def _get_or_create_rock_material(kind):
    specs = {
        'ORE': ("X4SC_Rock_Ore", (0.36, 0.23, 0.14, 1.0), 0.12, 0.14),
        'SILICON': ("X4SC_Rock_Silicon", (0.30, 0.40, 0.50, 1.0), 0.28, 0.16),
        'NIVIDIUM': ("X4SC_Rock_Nividium", (0.86, 0.70, 0.22, 1.0), 0.55, 0.42),
        'ICE': ("X4SC_Rock_Ice", (0.60, 0.82, 0.98, 1.0), 0.10, 0.26),
    }
    mat_name, base_col, metallic, em_str = specs[kind]
    mat = bpy.data.materials.get(mat_name)
    if mat is not None and mat.use_nodes and mat.node_tree and len(mat.node_tree.nodes) >= 4:
        return mat
    if mat is None:
        mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    mat.diffuse_color = base_col

    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new('ShaderNodeOutputMaterial')
    out.location = (300, 0)

    bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    bsdf.location = (40, 0)
    bsdf.inputs['Base Color'].default_value = base_col
    if 'Metallic' in bsdf.inputs:
        bsdf.inputs['Metallic'].default_value = metallic
    bsdf.inputs['Roughness'].default_value = 0.72 if kind not in ('NIVIDIUM', 'ICE') else 0.32
    if 'Emission Color' in bsdf.inputs:
        bsdf.inputs['Emission Color'].default_value = base_col
    elif 'Emission' in bsdf.inputs:
        bsdf.inputs['Emission'].default_value = base_col
    if 'Emission Strength' in bsdf.inputs:
        bsdf.inputs['Emission Strength'].default_value = em_str

    tex_coord = nodes.new('ShaderNodeTexCoord')
    tex_coord.location = (-460, 0)
    noise = nodes.new('ShaderNodeTexNoise')
    noise.location = (-280, 0)
    noise.inputs['Scale'].default_value = 2.8
    noise.inputs['Detail'].default_value = 3.0

    ramp = nodes.new('ShaderNodeValToRGB')
    ramp.location = (-120, 0)
    ramp.color_ramp.elements[0].position = 0.28
    ramp.color_ramp.elements[0].color = (
        base_col[0] * 0.45,
        base_col[1] * 0.45,
        base_col[2] * 0.45,
        1.0,
    )
    ramp.color_ramp.elements[1].position = 0.78
    ramp.color_ramp.elements[1].color = base_col

    links.new(tex_coord.outputs['Object'], noise.inputs['Vector'])
    links.new(noise.outputs['Fac'], ramp.inputs['Fac'])
    links.new(ramp.outputs['Color'], bsdf.inputs['Base Color'])
    links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
    return mat


def _clear_ng_sockets(ng):
    if hasattr(ng, "interface"):
        ng.interface.clear()
    else:
        ng.inputs.clear()
        ng.outputs.clear()


def _add_ng_socket(ng, is_output, socket_type, name):
    if hasattr(ng, "interface"):
        in_out = 'OUTPUT' if is_output else 'INPUT'
        return ng.interface.new_socket(name=name, in_out=in_out, socket_type=socket_type)
    coll = ng.outputs if is_output else ng.inputs
    return coll.new(socket_type, name)


def _ng_output_count(ng):
    if hasattr(ng, "interface"):
        return sum(
            1 for item in ng.interface.items_tree
            if getattr(item, "item_type", "") == 'SOCKET' and getattr(item, "in_out", "") == 'OUTPUT'
        )
    return len(ng.outputs)


def _get_or_create_shared_rock_group(kind, subdiv=1):
    grp_name = f"X4SC_SharedRock_{kind}_s{subdiv}"
    ng = bpy.data.node_groups.get(grp_name)
    if ng is not None and ng.bl_idname == 'GeometryNodeTree' and _ng_output_count(ng) == 1 and len(ng.nodes) >= 6:
        return ng
    if ng is None or ng.bl_idname != 'GeometryNodeTree':
        ng = bpy.data.node_groups.new(grp_name, 'GeometryNodeTree')

    ng.nodes.clear()
    _clear_ng_sockets(ng)
    _add_ng_socket(ng, True, 'NodeSocketGeometry', 'Geometry')

    nodes = ng.nodes
    links = ng.links

    g_out = nodes.new('NodeGroupOutput')
    g_out.location = (620, 0)

    seed_offsets = {'ORE': 3.7, 'SILICON': 14.3, 'NIVIDIUM': 29.1, 'ICE': 43.9}
    off_v = seed_offsets.get(kind, 3.7)

    ico = nodes.new('GeometryNodeMeshIcoSphere')
    ico.location = (-420, 40)
    ico.inputs['Radius'].default_value = 1.0
    ico.inputs['Subdivisions'].default_value = subdiv

    pos = nodes.new('GeometryNodeInputPosition')
    pos.location = (-820, -120)
    v_off = _vec_math(nodes, 'ADD', (-640, -120))
    v_off.inputs[1].default_value = (off_v, off_v * 1.7, off_v * 0.6)
    links.new(pos.outputs['Position'], v_off.inputs[0])

    nrm = nodes.new('GeometryNodeInputNormal')
    nrm.location = (-560, -260)

    noise = nodes.new('ShaderNodeTexNoise')
    noise.noise_dimensions = '3D'
    noise.location = (-460, -120)
    noise.inputs['Scale'].default_value = 1.45
    noise.inputs['Detail'].default_value = 2.0
    noise.inputs['Roughness'].default_value = 0.55
    links.new(v_off.outputs['Vector'], noise.inputs['Vector'])

    sub = _math_node(nodes, 'SUBTRACT', (-280, -120), b=0.48)
    mul = _math_node(nodes, 'MULTIPLY', (-120, -120), b=0.82)
    vmul = _vec_math(nodes, 'SCALE', (40, -160))

    set_pos = nodes.new('GeometryNodeSetPosition')
    set_pos.location = (200, 0)
    shade = nodes.new('GeometryNodeSetShadeSmooth')
    shade.location = (340, 0)
    shade.inputs['Shade Smooth'].default_value = False
    set_mat = nodes.new('GeometryNodeSetMaterial')
    set_mat.location = (480, 0)
    set_mat.inputs['Material'].default_value = _get_or_create_rock_material(kind)

    links.new(noise.outputs['Fac'], sub.inputs[0])
    links.new(sub.outputs['Value'], mul.inputs[0])
    links.new(nrm.outputs['Normal'], vmul.inputs[0])
    links.new(mul.outputs['Value'], vmul.inputs['Scale'])

    links.new(ico.outputs['Mesh'], set_pos.inputs['Geometry'])
    links.new(vmul.outputs['Vector'], set_pos.inputs['Offset'])
    links.new(set_pos.outputs['Geometry'], shade.inputs['Geometry'])
    links.new(shade.outputs['Geometry'], set_mat.inputs['Geometry'])
    links.new(set_mat.outputs['Geometry'], g_out.inputs['Geometry'])
    return ng


def _build_cloud_puff_prototype(nodes, links, loc_y, puff_mat):
    ico = nodes.new('GeometryNodeMeshIcoSphere')
    ico.location = (110, loc_y)
    ico.inputs['Radius'].default_value = 1.0
    ico.inputs['Subdivisions'].default_value = 2

    shade = nodes.new('GeometryNodeSetShadeSmooth')
    shade.location = (270, loc_y)
    shade.inputs['Shade Smooth'].default_value = True

    set_mat = nodes.new('GeometryNodeSetMaterial')
    set_mat.location = (430, loc_y)
    set_mat.inputs['Material'].default_value = puff_mat

    links.new(ico.outputs['Mesh'], shade.inputs['Geometry'])
    links.new(shade.outputs['Geometry'], set_mat.inputs['Geometry'])
    return set_mat.outputs['Geometry']


def _build_spline_guide_and_shells(nodes, links, curve_in, obj, sp, lat_steps, quality, wants_clouds):
    from . import nebula_shader

    tube_r = max(100.0, float(sp.tube_radius))
    noisescale = max(1500.0, float(sp.noisescale))
    seed_f = float(int(sp.seed) % 9973)
    guide_mat = nebula_shader.get_or_create_guide_material(obj)
    region_mat = obj.data.materials[0] if (obj.data.materials and obj.data.materials[0]) else None

    outputs = []

    sp_param = nodes.new('GeometryNodeSplineParameter')
    sp_param.location = (-1560, 760)
    curve_lat = _store_float_attr(
        nodes, links, curve_in, "x4_lat", sp_param.outputs['Factor'], (-1340, 780), domain='POINT'
    )

    min_lat_val = min(v for _, v in lat_steps) if lat_steps else 1.0
    has_end_taper = (not sp.invert_boundary) and (min_lat_val < 0.45)
    if has_end_taper:
        lat_c = nodes.new('ShaderNodeFloatCurve')
        lat_c.location = (-1340, 560)
        populate_float_curve(lat_c.mapping, lat_steps)
        links.new(sp_param.outputs['Factor'], lat_c.inputs['Value'])

        sqrt_lat = _math_node(nodes, 'SQRT', (-1080, 560), clamp=True)
        links.new(lat_c.outputs['Value'], sqrt_lat.inputs[0])
        taper_fac_node = _math_node(nodes, 'MULTIPLY_ADD', (-900, 560), clamp=True)
        taper_fac_node.inputs[1].default_value = 0.78
        taper_fac_node.inputs[2].default_value = 0.22
        links.new(sqrt_lat.outputs['Value'], taper_fac_node.inputs[0])
        taper_fac_sock = taper_fac_node.outputs['Value']
    else:
        val_one = nodes.new('ShaderNodeValue')
        val_one.location = (-1080, 560)
        val_one.outputs[0].default_value = 1.0
        taper_fac_sock = val_one.outputs[0]

    spine_r = max(180.0, min(920.0, tube_r * 0.018))
    set_spine_r = nodes.new('GeometryNodeSetCurveRadius')
    set_spine_r.location = (-880, 960)
    set_spine_r.inputs['Radius'].default_value = spine_r
    links.new(curve_lat, set_spine_r.inputs['Curve'])

    spine_prof = nodes.new('GeometryNodeCurvePrimitiveCircle')
    spine_prof.location = (-880, 820)
    spine_prof.inputs['Resolution'].default_value = 4
    spine_prof.inputs['Radius'].default_value = 1.0

    spine_c2m = nodes.new('GeometryNodeCurveToMesh')
    spine_c2m.location = (-680, 920)
    spine_c2m.inputs['Fill Caps'].default_value = False
    links.new(set_spine_r.outputs['Curve'], spine_c2m.inputs['Curve'])
    links.new(spine_prof.outputs['Curve'], spine_c2m.inputs['Profile Curve'])

    spine_sm = nodes.new('GeometryNodeSetMaterial')
    spine_sm.location = (-480, 920)
    spine_sm.inputs['Material'].default_value = guide_mat
    links.new(spine_c2m.outputs['Mesh'], spine_sm.inputs['Geometry'])
    outputs.append(spine_sm.outputs['Geometry'])

    rib_spacing = max(24000.0, min(75000.0, tube_r * 2.4))
    c2p_rib = nodes.new('GeometryNodeCurveToPoints')
    c2p_rib.mode = 'LENGTH'
    c2p_rib.location = (-880, 1220)
    c2p_rib.inputs['Length'].default_value = rib_spacing
    links.new(curve_lat, c2p_rib.inputs['Curve'])

    if quality == 'WIRE_ONLY' or sp.invert_boundary or not wants_clouds:
        rib_circle = nodes.new('GeometryNodeCurvePrimitiveCircle')
        rib_circle.location = (-880, 1420)
        rib_circle.inputs['Resolution'].default_value = 24
        rib_circle.inputs['Radius'].default_value = 1.0

        rib_wire_r = max(0.0045, min(0.020, (spine_r * 0.72) / tube_r))
        rib_prof = nodes.new('GeometryNodeCurvePrimitiveCircle')
        rib_prof.location = (-880, 1560)
        rib_prof.inputs['Resolution'].default_value = 3
        rib_prof.inputs['Radius'].default_value = rib_wire_r

        rib_c2m = nodes.new('GeometryNodeCurveToMesh')
        rib_c2m.location = (-680, 1480)
        rib_c2m.inputs['Fill Caps'].default_value = False
        links.new(rib_circle.outputs['Curve'], rib_c2m.inputs['Curve'])
        links.new(rib_prof.outputs['Curve'], rib_c2m.inputs['Profile Curve'])

        rib_sm = nodes.new('GeometryNodeSetMaterial')
        rib_sm.location = (-480, 1480)
        rib_sm.inputs['Material'].default_value = guide_mat
        links.new(rib_c2m.outputs['Mesh'], rib_sm.inputs['Geometry'])

        rib_lat_in = nodes.new('GeometryNodeInputNamedAttribute')
        rib_lat_in.data_type = 'FLOAT'
        rib_lat_in.location = (-880, 1080)
        rib_lat_in.inputs['Name'].default_value = "x4_lat"
        rib_lat_val = _first_enabled_output(rib_lat_in, 'Attribute')

        if has_end_taper:
            rib_lc = nodes.new('ShaderNodeFloatCurve')
            rib_lc.location = (-680, 1140)
            populate_float_curve(rib_lc.mapping, lat_steps)
            links.new(rib_lat_val, rib_lc.inputs['Value'])
            rib_sq = _math_node(nodes, 'SQRT', (-440, 1140), clamp=True)
            links.new(rib_lc.outputs['Value'], rib_sq.inputs[0])
            rib_tf = _math_node(nodes, 'MULTIPLY_ADD', (-280, 1140), clamp=True)
            rib_tf.inputs[1].default_value = 0.78
            rib_tf.inputs[2].default_value = 0.22
            links.new(rib_sq.outputs['Value'], rib_tf.inputs[0])
            rib_r_m = _math_node(nodes, 'MULTIPLY', (-120, 1140), b=tube_r)
            links.new(rib_tf.outputs['Value'], rib_r_m.inputs[0])
            rib_rad_sock = rib_r_m.outputs['Value']
        else:
            rib_val = nodes.new('ShaderNodeValue')
            rib_val.location = (-280, 1140)
            rib_val.outputs[0].default_value = tube_r
            rib_rad_sock = rib_val.outputs[0]

        rib_scale_vec = nodes.new('ShaderNodeCombineXYZ')
        rib_scale_vec.location = (40, 1140)
        links.new(rib_rad_sock, rib_scale_vec.inputs['X'])
        links.new(rib_rad_sock, rib_scale_vec.inputs['Y'])
        links.new(rib_rad_sock, rib_scale_vec.inputs['Z'])

        inst_rib = nodes.new('GeometryNodeInstanceOnPoints')
        inst_rib.location = (240, 1340)
        links.new(c2p_rib.outputs['Points'], inst_rib.inputs['Points'])
        links.new(rib_sm.outputs['Geometry'], inst_rib.inputs['Instance'])
        links.new(c2p_rib.outputs['Rotation'], inst_rib.inputs['Rotation'])
        links.new(rib_scale_vec.outputs['Vector'], inst_rib.inputs['Scale'])
        outputs.append(inst_rib.outputs['Instances'])

    cone = nodes.new('GeometryNodeMeshCone')
    cone.location = (-480, 1660)
    cone.inputs['Vertices'].default_value = 6
    cone.inputs['Radius Top'].default_value = 0.0
    cone.inputs['Radius Bottom'].default_value = spine_r * 3.4
    cone.inputs['Depth'].default_value = spine_r * 9.5

    cone_sm = nodes.new('GeometryNodeSetMaterial')
    cone_sm.location = (-260, 1660)
    cone_sm.inputs['Material'].default_value = guide_mat
    links.new(cone.outputs['Mesh'], cone_sm.inputs['Geometry'])

    inst_cone = nodes.new('GeometryNodeInstanceOnPoints')
    inst_cone.location = (240, 1580)
    links.new(c2p_rib.outputs['Points'], inst_cone.inputs['Points'])
    links.new(cone_sm.outputs['Geometry'], inst_cone.inputs['Instance'])
    links.new(c2p_rib.outputs['Rotation'], inst_cone.inputs['Rotation'])
    outputs.append(inst_cone.outputs['Instances'])

    if quality == 'WIRE_ONLY':
        return outputs

    if sp.invert_boundary or (sp.region_kind == 'ASTEROIDS' and not wants_clouds):
        shell_fracs = [0.99]
    elif quality == 'PERFORMANCE':
        shell_fracs = [0.98, 0.56]
    elif quality == 'BALANCED':
        shell_fracs = [0.98, 0.68, 0.36]
    else:
        shell_fracs = [0.99, 0.76, 0.52, 0.28]

    prof_res = 14 if quality == 'PERFORMANCE' else (18 if quality == 'BALANCED' else 22)
    shell_prof = nodes.new('GeometryNodeCurvePrimitiveCircle')
    shell_prof.location = (-880, 380)
    shell_prof.inputs['Resolution'].default_value = prof_res
    shell_prof.inputs['Radius'].default_value = 1.0

    for idx_s, s_frac in enumerate(shell_fracs):
        sy = 420 - idx_s * 240
        r_mult = _math_node(nodes, 'MULTIPLY', (-700, sy), b=tube_r * s_frac)
        links.new(taper_fac_sock, r_mult.inputs[0])

        set_cr = nodes.new('GeometryNodeSetCurveRadius')
        set_cr.location = (-520, sy)
        links.new(curve_lat, set_cr.inputs['Curve'])
        links.new(r_mult.outputs['Value'], set_cr.inputs['Radius'])

        c2m = nodes.new('GeometryNodeCurveToMesh')
        c2m.location = (-340, sy)
        c2m.inputs['Fill Caps'].default_value = bool(sp.invert_boundary)
        links.new(set_cr.outputs['Curve'], c2m.inputs['Curve'])
        links.new(shell_prof.outputs['Curve'], c2m.inputs['Profile Curve'])
        shell_geo = c2m.outputs['Mesh']

        if wants_clouds and not sp.invert_boundary:
            p_in = nodes.new('GeometryNodeInputPosition')
            p_in.location = (-340, sy - 110)
            p_off = _vec_math(nodes, 'ADD', (-180, sy - 110))
            p_off.inputs[1].default_value = (
                (seed_f * 5.1 + idx_s * 37.0) % 500.0,
                (seed_f * 9.3 + idx_s * 19.0) % 500.0,
                (seed_f * 2.7 + idx_s * 53.0) % 500.0,
            )
            links.new(p_in.outputs['Position'], p_off.inputs[0])

            disp_noise = nodes.new('ShaderNodeTexNoise')
            disp_noise.noise_dimensions = '3D'
            disp_noise.location = (-20, sy - 110)
            disp_noise.inputs['Scale'].default_value = 1.25 / max(4500.0, noisescale)
            disp_noise.inputs['Detail'].default_value = 2.0
            links.new(p_off.outputs['Vector'], disp_noise.inputs['Vector'])

            disp_centered = _math_node(nodes, 'SUBTRACT', (150, sy - 110), b=0.5)
            links.new(disp_noise.outputs['Fac'], disp_centered.inputs[0])
            disp_amp = _math_node(nodes, 'MULTIPLY', (310, sy - 110), b=tube_r * s_frac * 0.28)
            links.new(disp_centered.outputs['Value'], disp_amp.inputs[0])

            n_in = nodes.new('GeometryNodeInputNormal')
            n_in.location = (150, sy - 200)
            disp_vec = _vec_math(nodes, 'SCALE', (470, sy - 140))
            links.new(n_in.outputs['Normal'], disp_vec.inputs[0])
            links.new(disp_amp.outputs['Value'], disp_vec.inputs['Scale'])

            sp_disp = nodes.new('GeometryNodeSetPosition')
            sp_disp.location = (630, sy)
            links.new(shell_geo, sp_disp.inputs['Geometry'])
            links.new(disp_vec.outputs['Vector'], sp_disp.inputs['Offset'])
            shell_geo = sp_disp.outputs['Geometry']

        shell_geo = _store_float_attr(nodes, links, shell_geo, "x4_rad", s_frac, (790, sy), domain='POINT')

        sh_sm = nodes.new('GeometryNodeSetShadeSmooth')
        sh_sm.location = (950, sy)
        sh_sm.inputs['Shade Smooth'].default_value = True
        links.new(shell_geo, sh_sm.inputs['Geometry'])
        shell_geo = sh_sm.outputs['Geometry']

        if region_mat is not None:
            sm_node = nodes.new('GeometryNodeSetMaterial')
            sm_node.location = (1080, sy)
            sm_node.inputs['Material'].default_value = region_mat
            links.new(shell_geo, sm_node.inputs['Geometry'])
            shell_geo = sm_node.outputs['Geometry']

        outputs.append(shell_geo)

    return outputs


def _build_volume_shells(nodes, links, mesh_in, obj, sp, quality, wants_clouds):
    radius = max(100.0, float(sp.volume_radius))
    height = max(100.0, float(sp.volume_height))
    bx, by, bz = [max(100.0, float(v)) for v in sp.volume_box_size]
    noisescale = max(1500.0, float(sp.noisescale))
    seed_f = float(int(sp.seed) % 9973)
    region_mat = obj.data.materials[0] if (obj.data.materials and obj.data.materials[0]) else None

    extent_m = radius if sp.boundary_shape in ('SPHERE', 'CYLINDER') else max(bx, by) * 0.5
    is_giant_ambient = extent_m >= 165000.0

    if sp.invert_boundary or is_giant_ambient or (sp.region_kind == 'ASTEROIDS' and not wants_clouds):
        shell_fracs = [0.99]
    elif quality == 'PERFORMANCE':
        shell_fracs = [0.98, 0.58]
    elif quality == 'BALANCED':
        shell_fracs = [0.98, 0.68, 0.38]
    else:
        shell_fracs = [0.99, 0.76, 0.52, 0.28]

    outputs = []
    for idx_s, s_frac in enumerate(shell_fracs):
        sy = 420 - idx_s * 240
        if abs(s_frac - 1.0) > 1e-3:
            tr = nodes.new('GeometryNodeTransform')
            tr.location = (-520, sy)
            tr.inputs['Scale'].default_value = (s_frac, s_frac, s_frac)
            links.new(mesh_in, tr.inputs['Geometry'])
            shell_geo = tr.outputs['Geometry']
        else:
            shell_geo = mesh_in

        pos_in = nodes.new('GeometryNodeInputPosition')
        pos_in.location = (-720, sy - 110)
        sep_p = nodes.new('ShaderNodeSeparateXYZ')
        sep_p.location = (-560, sy - 110)
        links.new(pos_in.outputs['Position'], sep_p.inputs['Vector'])

        if sp.boundary_shape == 'SPHERE':
            lat_sock = 0.5
            rad_sock = s_frac
        elif sp.boundary_shape == 'CYLINDER':
            h_eff = max(100.0, height * s_frac)
            r_eff = max(100.0, radius)
            z_div = _math_node(nodes, 'DIVIDE', (-380, sy - 90), b=h_eff)
            links.new(sep_p.outputs['Z'], z_div.inputs[0])
            z_lat = _math_node(nodes, 'ADD', (-220, sy - 90), b=0.5, clamp=True)
            links.new(z_div.outputs['Value'], z_lat.inputs[0])
            lat_sock = z_lat.outputs['Value']

            v_xy = nodes.new('ShaderNodeCombineXYZ')
            v_xy.location = (-380, sy - 180)
            links.new(sep_p.outputs['X'], v_xy.inputs['X'])
            links.new(sep_p.outputs['Y'], v_xy.inputs['Y'])
            len_xy = _vec_math(nodes, 'LENGTH', (-220, sy - 180))
            links.new(v_xy.outputs['Vector'], len_xy.inputs[0])
            r_div = _math_node(nodes, 'DIVIDE', (-60, sy - 180), b=r_eff, clamp=True)
            links.new(len_xy.outputs['Value'], r_div.inputs[0])
            rad_sock = r_div.outputs['Value']
        else:
            z_eff = max(100.0, bz * s_frac)
            z_div = _math_node(nodes, 'DIVIDE', (-380, sy - 90), b=z_eff)
            links.new(sep_p.outputs['Z'], z_div.inputs[0])
            z_lat = _math_node(nodes, 'ADD', (-220, sy - 90), b=0.5, clamp=True)
            links.new(z_div.outputs['Value'], z_lat.inputs[0])
            lat_sock = z_lat.outputs['Value']
            rad_sock = s_frac * 0.85

        shell_geo = _store_float_attr(nodes, links, shell_geo, "x4_lat", lat_sock, (140, sy), domain='POINT')
        shell_geo = _store_float_attr(nodes, links, shell_geo, "x4_rad", rad_sock, (320, sy), domain='POINT')

        if wants_clouds and not sp.invert_boundary and not is_giant_ambient and sp.boundary_shape != 'BOX':
            p_off = _vec_math(nodes, 'ADD', (320, sy - 120))
            p_off.inputs[1].default_value = (
                (seed_f * 4.3 + idx_s * 31.0) % 500.0,
                (seed_f * 8.1 + idx_s * 17.0) % 500.0,
                (seed_f * 3.9 + idx_s * 43.0) % 500.0,
            )
            links.new(pos_in.outputs['Position'], p_off.inputs[0])

            dn = nodes.new('ShaderNodeTexNoise')
            dn.noise_dimensions = '3D'
            dn.location = (480, sy - 120)
            dn.inputs['Scale'].default_value = 1.4 / max(4000.0, noisescale)
            dn.inputs['Detail'].default_value = 2.0
            links.new(p_off.outputs['Vector'], dn.inputs['Vector'])

            dc = _math_node(nodes, 'SUBTRACT', (640, sy - 120), b=0.5)
            links.new(dn.outputs['Fac'], dc.inputs[0])
            damp = _math_node(nodes, 'MULTIPLY', (780, sy - 120), b=min(radius, height if sp.boundary_shape == 'CYLINDER' else radius) * s_frac * 0.22)
            links.new(dc.outputs['Value'], damp.inputs[0])

            n_in = nodes.new('GeometryNodeInputNormal')
            n_in.location = (640, sy - 210)
            dvec = _vec_math(nodes, 'SCALE', (900, sy - 140))
            links.new(n_in.outputs['Normal'], dvec.inputs[0])
            links.new(damp.outputs['Value'], dvec.inputs['Scale'])

            sp_disp = nodes.new('GeometryNodeSetPosition')
            sp_disp.location = (960, sy)
            links.new(shell_geo, sp_disp.inputs['Geometry'])
            links.new(dvec.outputs['Vector'], sp_disp.inputs['Offset'])
            shell_geo = sp_disp.outputs['Geometry']

        if region_mat is not None:
            sm_node = nodes.new('GeometryNodeSetMaterial')
            sm_node.location = (1100, sy)
            sm_node.inputs['Material'].default_value = region_mat
            links.new(shell_geo, sm_node.inputs['Geometry'])
            shell_geo = sm_node.outputs['Geometry']

        outputs.append(shell_geo)

    return outputs


def _sample_region_points(nodes, links, g_in_geo, sp, count, seed_base, y_off):
    radius = max(100.0, float(sp.volume_radius))
    height = max(100.0, float(sp.volume_height))
    tube_r = max(100.0, float(sp.tube_radius))
    box_x, box_y, box_z = [max(100.0, float(v)) for v in sp.volume_box_size]

    pt_id = nodes.new('GeometryNodeInputID')
    pt_id.location = (-1680, y_off - 220)

    if sp.boundary_shape == 'SPLINETUBE':
        c2p = nodes.new('GeometryNodeCurveToPoints')
        c2p.mode = 'COUNT'
        c2p.location = (-1380, y_off)
        c2p.inputs['Count'].default_value = count
        links.new(g_in_geo, c2p.inputs['Curve'])

        u_rad = _rand_float(nodes, links, pt_id.outputs['ID'], (-1380, y_off - 180), 0.0, 1.0, seed_base + 11)
        theta_out = _rand_float(nodes, links, pt_id.outputs['ID'], (-1380, y_off - 340), 0.0, math.tau, seed_base + 23)

        r_norm = _math_node(nodes, 'SQRT', (-1180, y_off - 180))
        links.new(u_rad, r_norm.inputs[0])

        r_m = _math_node(nodes, 'MULTIPLY', (-980, y_off - 180), b=tube_r * 0.90)
        links.new(r_norm.outputs['Value'], r_m.inputs[0])

        cos_t = _math_node(nodes, 'COSINE', (-1180, y_off - 320))
        links.new(theta_out, cos_t.inputs[0])
        sin_t = _math_node(nodes, 'SINE', (-1180, y_off - 440))
        links.new(theta_out, sin_t.inputs[0])

        binorm = _vec_math(nodes, 'CROSS_PRODUCT', (-1180, y_off - 580))
        links.new(c2p.outputs['Tangent'], binorm.inputs[0])
        links.new(c2p.outputs['Normal'], binorm.inputs[1])

        s_cos = _math_node(nodes, 'MULTIPLY', (-980, y_off - 320))
        links.new(r_m.outputs['Value'], s_cos.inputs[0])
        links.new(cos_t.outputs['Value'], s_cos.inputs[1])

        s_sin = _math_node(nodes, 'MULTIPLY', (-980, y_off - 440))
        links.new(r_m.outputs['Value'], s_sin.inputs[0])
        links.new(sin_t.outputs['Value'], s_sin.inputs[1])

        v_n = _vec_math(nodes, 'SCALE', (-780, y_off - 320))
        links.new(c2p.outputs['Normal'], v_n.inputs[0])
        links.new(s_cos.outputs['Value'], v_n.inputs['Scale'])

        v_b = _vec_math(nodes, 'SCALE', (-780, y_off - 460))
        links.new(binorm.outputs['Vector'], v_b.inputs[0])
        links.new(s_sin.outputs['Value'], v_b.inputs['Scale'])

        v_off = _vec_math(nodes, 'ADD', (-580, y_off - 360))
        links.new(v_n.outputs['Vector'], v_off.inputs[0])
        links.new(v_b.outputs['Vector'], v_off.inputs[1])

        set_pt_pos = nodes.new('GeometryNodeSetPosition')
        set_pt_pos.location = (-360, y_off)
        links.new(c2p.outputs['Points'], set_pt_pos.inputs['Geometry'])
        links.new(v_off.outputs['Vector'], set_pt_pos.inputs['Offset'])

        idx_node = nodes.new('GeometryNodeInputIndex')
        idx_node.location = (-780, y_off - 620)
        z_norm = _math_node(nodes, 'DIVIDE', (-580, y_off - 620), b=float(max(1, count - 1)), clamp=True)
        links.new(idx_node.outputs['Index'], z_norm.inputs[0])
        return set_pt_pos.outputs['Geometry'], r_norm.outputs['Value'], z_norm.outputs['Value'], pt_id.outputs['ID']

    pts_node = nodes.new('GeometryNodePoints')
    pts_node.location = (-1380, y_off)
    pts_node.inputs['Count'].default_value = count

    if sp.boundary_shape == 'CYLINDER':
        u_rad = _rand_float(nodes, links, pt_id.outputs['ID'], (-1380, y_off - 180), 0.0, 1.0, seed_base + 11)
        theta_out = _rand_float(nodes, links, pt_id.outputs['ID'], (-1380, y_off - 340), 0.0, math.tau, seed_base + 23)
        z_norm_out = _rand_float(nodes, links, pt_id.outputs['ID'], (-1380, y_off - 500), 0.0, 1.0, seed_base + 37)

        r_norm = _math_node(nodes, 'SQRT', (-1180, y_off - 180))
        links.new(u_rad, r_norm.inputs[0])
        r_m = _math_node(nodes, 'MULTIPLY', (-980, y_off - 180), b=radius)
        links.new(r_norm.outputs['Value'], r_m.inputs[0])

        cos_t = _math_node(nodes, 'COSINE', (-1180, y_off - 320))
        links.new(theta_out, cos_t.inputs[0])
        sin_t = _math_node(nodes, 'SINE', (-1180, y_off - 440))
        links.new(theta_out, sin_t.inputs[0])

        x_m = _math_node(nodes, 'MULTIPLY', (-780, y_off - 180))
        links.new(r_m.outputs['Value'], x_m.inputs[0])
        links.new(cos_t.outputs['Value'], x_m.inputs[1])

        y_m = _math_node(nodes, 'MULTIPLY', (-780, y_off - 320))
        links.new(r_m.outputs['Value'], y_m.inputs[0])
        links.new(sin_t.outputs['Value'], y_m.inputs[1])

        z_c = _math_node(nodes, 'SUBTRACT', (-1180, y_off - 560), b=0.5)
        links.new(z_norm_out, z_c.inputs[0])
        z_m = _math_node(nodes, 'MULTIPLY', (-780, y_off - 560), b=height)
        links.new(z_c.outputs['Value'], z_m.inputs[0])
        r_norm_out = r_norm.outputs['Value']
    elif sp.boundary_shape == 'SPHERE':
        u_rad = _rand_float(nodes, links, pt_id.outputs['ID'], (-1380, y_off - 180), 0.0, 1.0, seed_base + 11)
        theta_out = _rand_float(nodes, links, pt_id.outputs['ID'], (-1380, y_off - 340), 0.0, math.tau, seed_base + 23)
        cos_phi = _rand_float(nodes, links, pt_id.outputs['ID'], (-1380, y_off - 500), -1.0, 1.0, seed_base + 37)

        r_norm = _math_node(nodes, 'POWER', (-1180, y_off - 180), b=1.0 / 3.0)
        links.new(u_rad, r_norm.inputs[0])
        r_m = _math_node(nodes, 'MULTIPLY', (-980, y_off - 180), b=radius)
        links.new(r_norm.outputs['Value'], r_m.inputs[0])

        c2 = _math_node(nodes, 'MULTIPLY', (-1180, y_off - 480))
        links.new(cos_phi, c2.inputs[0])
        links.new(cos_phi, c2.inputs[1])
        one_minus = _math_node(nodes, 'SUBTRACT', (-1020, y_off - 480), a=1.0, clamp=True)
        links.new(c2.outputs['Value'], one_minus.inputs[1])
        sin_phi = _math_node(nodes, 'SQRT', (-880, y_off - 480))
        links.new(one_minus.outputs['Value'], sin_phi.inputs[0])

        rho = _math_node(nodes, 'MULTIPLY', (-760, y_off - 240))
        links.new(r_m.outputs['Value'], rho.inputs[0])
        links.new(sin_phi.outputs['Value'], rho.inputs[1])

        cos_t = _math_node(nodes, 'COSINE', (-980, y_off - 320))
        links.new(theta_out, cos_t.inputs[0])
        sin_t = _math_node(nodes, 'SINE', (-980, y_off - 400))
        links.new(theta_out, sin_t.inputs[0])

        x_m = _math_node(nodes, 'MULTIPLY', (-620, y_off - 180))
        links.new(rho.outputs['Value'], x_m.inputs[0])
        links.new(cos_t.outputs['Value'], x_m.inputs[1])

        y_m = _math_node(nodes, 'MULTIPLY', (-620, y_off - 320))
        links.new(rho.outputs['Value'], y_m.inputs[0])
        links.new(sin_t.outputs['Value'], y_m.inputs[1])

        z_m = _math_node(nodes, 'MULTIPLY', (-620, y_off - 480))
        links.new(r_m.outputs['Value'], z_m.inputs[0])
        links.new(cos_phi, z_m.inputs[1])

        z_norm_half = _math_node(nodes, 'MULTIPLY_ADD', (-620, y_off - 600))
        z_norm_half.inputs[1].default_value = 0.5
        z_norm_half.inputs[2].default_value = 0.5
        links.new(cos_phi, z_norm_half.inputs[0])
        z_norm_out = z_norm_half.outputs['Value']
        r_norm_out = r_norm.outputs['Value']
    else:
        ux = _rand_float(nodes, links, pt_id.outputs['ID'], (-1380, y_off - 180), -0.5, 0.5, seed_base + 11)
        uy = _rand_float(nodes, links, pt_id.outputs['ID'], (-1380, y_off - 340), -0.5, 0.5, seed_base + 23)
        z_norm_out = _rand_float(nodes, links, pt_id.outputs['ID'], (-1380, y_off - 500), 0.0, 1.0, seed_base + 37)

        x_m = _math_node(nodes, 'MULTIPLY', (-780, y_off - 180), b=box_x)
        links.new(ux, x_m.inputs[0])
        y_m = _math_node(nodes, 'MULTIPLY', (-780, y_off - 320), b=box_y)
        links.new(uy, y_m.inputs[0])
        zc = _math_node(nodes, 'SUBTRACT', (-1000, y_off - 500), b=0.5)
        links.new(z_norm_out, zc.inputs[0])
        z_m = _math_node(nodes, 'MULTIPLY', (-780, y_off - 500), b=box_z)
        links.new(zc.outputs['Value'], z_m.inputs[0])

        ax = _math_node(nodes, 'ABSOLUTE', (-1020, y_off - 180))
        links.new(ux, ax.inputs[0])
        ay = _math_node(nodes, 'ABSOLUTE', (-1020, y_off - 340))
        links.new(uy, ay.inputs[0])
        mxy = _math_node(nodes, 'MAXIMUM', (-880, y_off - 240))
        links.new(ax.outputs['Value'], mxy.inputs[0])
        links.new(ay.outputs['Value'], mxy.inputs[1])
        rn = _math_node(nodes, 'MULTIPLY', (-740, y_off - 240), b=2.0, clamp=True)
        links.new(mxy.outputs['Value'], rn.inputs[0])
        r_norm_out = rn.outputs['Value']

    comb_pos = nodes.new('ShaderNodeCombineXYZ')
    comb_pos.location = (-500, y_off - 220)
    links.new(x_m.outputs['Value'], comb_pos.inputs['X'])
    links.new(y_m.outputs['Value'], comb_pos.inputs['Y'])
    links.new(z_m.outputs['Value'], comb_pos.inputs['Z'])

    set_pt_pos = nodes.new('GeometryNodeSetPosition')
    set_pt_pos.location = (-320, y_off)
    links.new(pts_node.outputs['Geometry'], set_pt_pos.inputs['Geometry'])
    links.new(comb_pos.outputs['Vector'], set_pt_pos.inputs['Position'])
    return set_pt_pos.outputs['Geometry'], r_norm_out, z_norm_out, pt_id.outputs['ID']


def _filter_by_falloff_and_noise(nodes, links, pts_geo, r_norm_out, z_norm_out, id_out,
                                  lat_steps, rad_steps, noisescale, seed_val,
                                  min_noise, max_noise, y_off):
    rad_curve = nodes.new('ShaderNodeFloatCurve')
    rad_curve.location = (-320, y_off - 260)
    populate_float_curve(rad_curve.mapping, rad_steps)
    links.new(r_norm_out, rad_curve.inputs['Value'])

    lat_curve = nodes.new('ShaderNodeFloatCurve')
    lat_curve.location = (-320, y_off - 520)
    populate_float_curve(lat_curve.mapping, lat_steps)
    links.new(z_norm_out, lat_curve.inputs['Value'])

    falloff_mul = _math_node(nodes, 'MULTIPLY', (-40, y_off - 340), clamp=True)
    links.new(rad_curve.outputs['Value'], falloff_mul.inputs[0])
    links.new(lat_curve.outputs['Value'], falloff_mul.inputs[1])

    u_falloff = _rand_float(nodes, links, id_out, (-320, y_off - 760), 0.0, 1.0, seed_val + 53)
    cmp_falloff = nodes.new('FunctionNodeCompare')
    cmp_falloff.data_type = 'FLOAT'
    cmp_falloff.operation = 'LESS_EQUAL'
    cmp_falloff.location = (140, y_off - 360)
    links.new(u_falloff, _first_enabled_input(cmp_falloff, 'A'))
    links.new(falloff_mul.outputs['Value'], _first_enabled_input(cmp_falloff, 'B'))

    pos_eval = nodes.new('GeometryNodeInputPosition')
    pos_eval.location = (-680, y_off - 900)
    p_off = _vec_math(nodes, 'ADD', (-500, y_off - 900))
    seed_f = float(seed_val % 9973)
    p_off.inputs[1].default_value = (
        (seed_f * 11.3) % 800.0,
        (seed_f * 6.7) % 800.0,
        (seed_f * 3.1) % 800.0,
    )
    links.new(pos_eval.outputs['Position'], p_off.inputs[0])

    tex_noise = nodes.new('ShaderNodeTexNoise')
    tex_noise.noise_dimensions = '3D'
    tex_noise.location = (-320, y_off - 920)
    tex_noise.inputs['Scale'].default_value = 1.65 / noisescale
    tex_noise.inputs['Detail'].default_value = 2.0
    tex_noise.inputs['Roughness'].default_value = 0.5
    links.new(p_off.outputs['Vector'], tex_noise.inputs['Vector'])

    norm_sub = _math_node(nodes, 'SUBTRACT', (-120, y_off - 920), b=0.24)
    links.new(tex_noise.outputs['Fac'], norm_sub.inputs[0])
    norm_div = _math_node(nodes, 'DIVIDE', (40, y_off - 920), b=0.52, clamp=True)
    links.new(norm_sub.outputs['Value'], norm_div.inputs[0])

    cmp_n_min = nodes.new('FunctionNodeCompare')
    cmp_n_min.data_type = 'FLOAT'
    cmp_n_min.operation = 'GREATER_EQUAL'
    cmp_n_min.location = (220, y_off - 820)
    links.new(norm_div.outputs['Value'], _first_enabled_input(cmp_n_min, 'A'))
    _first_enabled_input(cmp_n_min, 'B').default_value = min_noise

    cmp_n_max = nodes.new('FunctionNodeCompare')
    cmp_n_max.data_type = 'FLOAT'
    cmp_n_max.operation = 'LESS_EQUAL'
    cmp_n_max.location = (220, y_off - 1000)
    links.new(norm_div.outputs['Value'], _first_enabled_input(cmp_n_max, 'A'))
    _first_enabled_input(cmp_n_max, 'B').default_value = max_noise

    b_noise_ok = nodes.new('FunctionNodeBooleanMath')
    b_noise_ok.operation = 'AND'
    b_noise_ok.location = (400, y_off - 900)
    links.new(cmp_n_min.outputs['Result'], b_noise_ok.inputs[0])
    links.new(cmp_n_max.outputs['Result'], b_noise_ok.inputs[1])

    b_keep = nodes.new('FunctionNodeBooleanMath')
    b_keep.operation = 'AND'
    b_keep.location = (560, y_off - 560)
    links.new(cmp_falloff.outputs['Result'], b_keep.inputs[0])
    links.new(b_noise_ok.outputs['Boolean'], b_keep.inputs[1])

    b_delete = nodes.new('FunctionNodeBooleanMath')
    b_delete.operation = 'NOT'
    b_delete.location = (720, y_off - 560)
    links.new(b_keep.outputs['Boolean'], b_delete.inputs[0])

    del_geo = nodes.new('GeometryNodeDeleteGeometry')
    del_geo.domain = 'POINT'
    del_geo.location = (720, y_off - 80)
    links.new(pts_geo, del_geo.inputs['Geometry'])
    links.new(b_delete.outputs['Boolean'], del_geo.inputs['Selection'])

    return del_geo.outputs['Geometry'], norm_div.outputs['Value']


def _build_region_field_nodegroup(obj, wants_asteroids, wants_clouds, quality='BALANCED'):
    from . import nebula_shader

    sp = obj.x4sc_spline
    ng_name = f"X4SC_Field_{obj.name}"
    ng = bpy.data.node_groups.get(ng_name)
    if ng is None or ng.bl_idname != 'GeometryNodeTree':
        ng = bpy.data.node_groups.new(ng_name, 'GeometryNodeTree')

    ng.nodes.clear()
    _clear_ng_sockets(ng)

    _add_ng_socket(ng, False, 'NodeSocketGeometry', 'Geometry')
    _add_ng_socket(ng, True, 'NodeSocketGeometry', 'Geometry')

    nodes = ng.nodes
    links = ng.links

    g_in = nodes.new('NodeGroupInput')
    g_in.location = (-1850, 320)
    g_out = nodes.new('NodeGroupOutput')
    g_out.location = (1520, 120)

    radius = max(100.0, float(sp.volume_radius))
    height = max(100.0, float(sp.volume_height))
    tube_r = max(100.0, float(sp.tube_radius))
    bx, by, _ = [max(100.0, float(v)) for v in sp.volume_box_size]
    seed = max(1, int(sp.seed))
    noisescale = max(100.0, float(sp.noisescale))
    min_noise = max(0.0, min(0.98, float(sp.minnoisevalue)))
    max_noise = max(min_noise + 0.01, min(1.0, float(sp.maxnoisevalue)))
    ast_scale_mult = max(0.1, float(getattr(sp, "preview_asteroid_scale", 1.0)))
    lat_steps, rad_steps = get_falloff_steps(sp)

    extent_m = tube_r if sp.boundary_shape == 'SPLINETUBE' else (radius if sp.boundary_shape in ('SPHERE', 'CYLINDER') else max(bx, by) * 0.5)
    is_giant_ambient = (sp.boundary_shape != 'SPLINETUBE') and (extent_m >= 165000.0)

    join_geo = nodes.new('GeometryNodeJoinGeometry')
    join_geo.location = (1320, 120)

    if obj.type == 'CURVE':
        shell_outs = _build_spline_guide_and_shells(
            nodes, links, g_in.outputs['Geometry'], obj, sp, lat_steps, quality, wants_clouds
        )
    else:
        shell_outs = _build_volume_shells(
            nodes, links, g_in.outputs['Geometry'], obj, sp, quality, wants_clouds
        )

    for s_out in shell_outs:
        links.new(s_out, join_geo.inputs['Geometry'])

    if quality == 'WIRE_ONLY':
        links.new(join_geo.outputs['Geometry'], g_out.inputs['Geometry'])
        return ng

    if wants_clouds and not is_giant_ambient and quality in ('BALANCED', 'HIGH'):
        puff_mat = nebula_shader.get_or_create_nebula_puff_material(obj)
        raw_puffs = max(8, int(getattr(sp, "preview_cloud_count", 65)))
        if obj.type == 'CURVE' and obj.data and obj.data.splines:
            n_ctrl = max(2, sum(len(s.bezier_points) + len(s.points) for s in obj.data.splines))
            base_puffs = max(raw_puffs, n_ctrl * 3)
        else:
            base_puffs = raw_puffs
        cloud_count = max(12, min(48, int(base_puffs * 0.50))) if quality == 'BALANCED' else max(16, min(110, base_puffs))

        pts_c, rn_c, zn_c, id_c = _sample_region_points(
            nodes, links, g_in.outputs['Geometry'], sp, cloud_count, seed + 500, 2200,
        )
        cloud_min = min(min_noise, 0.22)
        kept_c, noise_c = _filter_by_falloff_and_noise(
            nodes, links, pts_c, rn_c, zn_c, id_c,
            lat_steps, rad_steps, max(2000.0, noisescale), seed + 500,
            cloud_min, max_noise, 2200,
        )

        puff_proto = _build_cloud_puff_prototype(nodes, links, 1820, puff_mat)
        g2i_c = nodes.new('GeometryNodeGeometryToInstance')
        g2i_c.location = (640, 1820)
        links.new(puff_proto, g2i_c.inputs['Geometry'])

        rnd_crot = nodes.new('FunctionNodeRandomValue')
        rnd_crot.data_type = 'FLOAT_VECTOR'
        rnd_crot.location = (560, 2040)
        _first_enabled_input(rnd_crot, 'Min').default_value = (0.0, 0.0, 0.0)
        _first_enabled_input(rnd_crot, 'Max').default_value = (math.tau, math.tau, math.tau)
        _first_enabled_input(rnd_crot, 'Seed').default_value = (seed + 601) % 100000
        links.new(id_c, _first_enabled_input(rnd_crot, 'ID'))

        if sp.boundary_shape == 'SPLINETUBE':
            puff_base = max(3400.0, tube_r * 0.90)
        elif sp.boundary_shape == 'CYLINDER':
            puff_base = max(1800.0, min(radius * 0.42, max(height * 0.95, radius * 0.24)))
        else:
            puff_base = max(3000.0, radius * 0.36)

        rnd_cscale = nodes.new('FunctionNodeRandomValue')
        rnd_cscale.data_type = 'FLOAT_VECTOR'
        rnd_cscale.location = (560, 1900)
        _first_enabled_input(rnd_cscale, 'Min').default_value = (0.85, 0.85, 0.60)
        _first_enabled_input(rnd_cscale, 'Max').default_value = (1.75, 1.75, 1.20)
        _first_enabled_input(rnd_cscale, 'Seed').default_value = (seed + 631) % 100000
        links.new(id_c, _first_enabled_input(rnd_cscale, 'ID'))

        csize_boost = _math_node(nodes, 'MULTIPLY_ADD', (720, 1700))
        csize_boost.inputs[1].default_value = puff_base * 0.65
        csize_boost.inputs[2].default_value = puff_base * 0.55
        links.new(noise_c, csize_boost.inputs[0])

        cv_scale = _vec_math(nodes, 'SCALE', (820, 1880))
        links.new(_first_enabled_output(rnd_cscale, 'Value'), cv_scale.inputs[0])
        links.new(csize_boost.outputs['Value'], cv_scale.inputs['Scale'])

        inst_c = nodes.new('GeometryNodeInstanceOnPoints')
        inst_c.location = (980, 2060)
        links.new(kept_c, inst_c.inputs['Points'])
        links.new(g2i_c.outputs['Instances'], inst_c.inputs['Instance'])
        links.new(_first_enabled_output(rnd_crot, 'Value'), inst_c.inputs['Rotation'])
        links.new(cv_scale.outputs['Vector'], inst_c.inputs['Scale'])
        links.new(inst_c.outputs['Instances'], join_geo.inputs['Geometry'])

    if wants_asteroids:
        q_mult = 0.32 if quality == 'PERFORMANCE' else (0.58 if quality == 'BALANCED' else 1.0)
        ast_count = max(40, int(sp.preview_asteroid_count * q_mult))
        rock_subdiv = 2 if quality == 'HIGH' else 1

        pts_a, rn_a, zn_a, id_a = _sample_region_points(
            nodes, links, g_in.outputs['Geometry'], sp, ast_count, seed, -700,
        )
        kept_a, noise_a = _filter_by_falloff_and_noise(
            nodes, links, pts_a, rn_a, zn_a, id_a,
            lat_steps, rad_steps, noisescale, seed,
            min_noise, max_noise, -700,
        )

        primary_rock = 'ICE' if sp.asteroid_group == 'asteroid_ice_l' else 'ORE'
        grp_ore = nodes.new('GeometryNodeGroup')
        grp_ore.node_tree = _get_or_create_shared_rock_group(primary_rock, rock_subdiv)
        grp_ore.location = (380, -1750)

        grp_sil = nodes.new('GeometryNodeGroup')
        grp_sil.node_tree = _get_or_create_shared_rock_group('SILICON', rock_subdiv)
        grp_sil.location = (380, -1900)

        grp_niv = nodes.new('GeometryNodeGroup')
        grp_niv.node_tree = _get_or_create_shared_rock_group('NIVIDIUM', rock_subdiv)
        grp_niv.location = (380, -2050)

        g2i = nodes.new('GeometryNodeGeometryToInstance')
        g2i.location = (640, -1900)
        links.new(grp_niv.outputs['Geometry'], g2i.inputs['Geometry'])
        links.new(grp_sil.outputs['Geometry'], g2i.inputs['Geometry'])
        links.new(grp_ore.outputs['Geometry'], g2i.inputs['Geometry'])

        mineral_roll = _rand_float(nodes, links, id_a, (220, -1350), 0.0, 1.0, seed + 71)
        niv_roll = _rand_float(nodes, links, id_a, (220, -1520), 0.0, 1.0, seed + 89)

        cmp_sil = nodes.new('FunctionNodeCompare')
        cmp_sil.data_type = 'FLOAT'
        cmp_sil.operation = 'GREATER_EQUAL'
        cmp_sil.location = (420, -1350)
        links.new(mineral_roll, _first_enabled_input(cmp_sil, 'A'))
        _first_enabled_input(cmp_sil, 'B').default_value = 0.72 if primary_rock == 'ICE' else 0.54

        cmp_niv_n = nodes.new('FunctionNodeCompare')
        cmp_niv_n.data_type = 'FLOAT'
        cmp_niv_n.operation = 'GREATER_EQUAL'
        cmp_niv_n.location = (420, -1520)
        links.new(noise_a, _first_enabled_input(cmp_niv_n, 'A'))
        _first_enabled_input(cmp_niv_n, 'B').default_value = 0.80

        cmp_niv_r = nodes.new('FunctionNodeCompare')
        cmp_niv_r.data_type = 'FLOAT'
        cmp_niv_r.operation = 'GREATER_EQUAL'
        cmp_niv_r.location = (420, -1660)
        links.new(niv_roll, _first_enabled_input(cmp_niv_r, 'A'))
        _first_enabled_input(cmp_niv_r, 'B').default_value = 0.65

        b_is_niv = nodes.new('FunctionNodeBooleanMath')
        b_is_niv.operation = 'AND'
        b_is_niv.location = (600, -1540)
        links.new(cmp_niv_n.outputs['Result'], b_is_niv.inputs[0])
        links.new(cmp_niv_r.outputs['Result'], b_is_niv.inputs[1])

        sw_niv = nodes.new('GeometryNodeSwitch')
        sw_niv.input_type = 'INT'
        sw_niv.location = (760, -1400)
        links.new(b_is_niv.outputs['Boolean'], _first_enabled_input(sw_niv, 'Switch'))
        links.new(cmp_sil.outputs['Result'], _first_enabled_input(sw_niv, 'False'))
        _first_enabled_input(sw_niv, 'True').default_value = 2

        rnd_rot = nodes.new('FunctionNodeRandomValue')
        rnd_rot.data_type = 'FLOAT_VECTOR'
        rnd_rot.location = (560, -900)
        _first_enabled_input(rnd_rot, 'Min').default_value = (0.0, 0.0, 0.0)
        _first_enabled_input(rnd_rot, 'Max').default_value = (math.tau, math.tau, math.tau)
        _first_enabled_input(rnd_rot, 'Seed').default_value = (seed + 101) % 100000
        links.new(id_a, _first_enabled_input(rnd_rot, 'ID'))

        eff_r = tube_r if sp.boundary_shape == 'SPLINETUBE' else radius
        base_rock_m = max(65.0, min(460.0, eff_r * 0.0095)) * ast_scale_mult
        rnd_scale = nodes.new('FunctionNodeRandomValue')
        rnd_scale.data_type = 'FLOAT_VECTOR'
        rnd_scale.location = (560, -1060)
        _first_enabled_input(rnd_scale, 'Min').default_value = (0.48, 0.48, 0.40)
        _first_enabled_input(rnd_scale, 'Max').default_value = (1.40, 1.40, 1.18)
        _first_enabled_input(rnd_scale, 'Seed').default_value = (seed + 131) % 100000
        links.new(id_a, _first_enabled_input(rnd_scale, 'ID'))

        size_boost = _math_node(nodes, 'MULTIPLY_ADD', (560, -1220))
        size_boost.inputs[1].default_value = base_rock_m * 1.45
        size_boost.inputs[2].default_value = base_rock_m * 0.38
        links.new(noise_a, size_boost.inputs[0])

        v_scale = _vec_math(nodes, 'SCALE', (760, -1060))
        links.new(_first_enabled_output(rnd_scale, 'Value'), v_scale.inputs[0])
        links.new(size_boost.outputs['Value'], v_scale.inputs['Scale'])

        inst = nodes.new('GeometryNodeInstanceOnPoints')
        inst.location = (960, -820)
        inst.inputs['Pick Instance'].default_value = True
        links.new(kept_a, inst.inputs['Points'])
        links.new(g2i.outputs['Instances'], inst.inputs['Instance'])
        links.new(_first_enabled_output(sw_niv, 'Output'), inst.inputs['Instance Index'])
        links.new(_first_enabled_output(rnd_rot, 'Value'), inst.inputs['Rotation'])
        links.new(v_scale.outputs['Vector'], inst.inputs['Scale'])
        links.new(inst.outputs['Instances'], join_geo.inputs['Geometry'])

    links.new(join_geo.outputs['Geometry'], g_out.inputs['Geometry'])
    return ng


def sync_region_geometry_nodes(obj):
    if obj is None or obj.type not in ('MESH', 'CURVE') or not hasattr(obj, "x4sc_spline"):
        return None
    sp = obj.x4sc_spline
    if not sp.is_x4_spline:
        return None

    scene = getattr(bpy.context, "scene", None)
    quality = getattr(scene.x4sc_props, "region_preview_quality", "BALANCED") if (scene and hasattr(scene, "x4sc_props")) else "BALANCED"

    wants_asteroids = (
        quality != 'WIRE_ONLY'
        and not sp.invert_boundary
        and getattr(sp, "show_asteroid_preview", True)
        and (sp.region_kind in ('ASTEROIDS', 'MIXED') or sp.asteroid_group != 'NONE')
    )
    wants_clouds = (
        quality != 'WIRE_ONLY'
        and not sp.invert_boundary
        and getattr(sp, "show_cloud_preview", True)
        and (
            sp.region_kind in ('NEBULA', 'MIXED', 'HAZARD')
            or sp.include_nebula
            or sp.include_volumetric
        )
    )

    mod = obj.modifiers.get(_MOD_NAME)
    if obj.type == 'MESH' and quality == 'WIRE_ONLY':
        if mod is not None:
            obj.modifiers.remove(mod)
        return None

    if obj.type == 'CURVE' and obj.data is not None:
        obj.data.bevel_depth = 0.0

    if mod is None or mod.type != 'NODES':
        if mod is not None:
            obj.modifiers.remove(mod)
        mod = obj.modifiers.new(name=_MOD_NAME, type='NODES')

    ng = _build_region_field_nodegroup(
        obj, wants_asteroids=wants_asteroids, wants_clouds=wants_clouds, quality=quality
    )
    mod.node_group = ng
    return mod

