from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ALPHA8", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p2_complex_water"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ALPHA8", default_opaque=False, prefer_hashed=False)
    try:
        mat.use_screen_refraction = True
    except AttributeError:
        pass

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (2200, 0)

    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (1800, 0)
    node_bsdf.inputs['IOR'].default_value = 1.333
    if 'Transmission Weight' in node_bsdf.inputs:
        node_bsdf.inputs['Transmission Weight'].default_value = 0.35
    elif 'Transmission' in node_bsdf.inputs:
        node_bsdf.inputs['Transmission'].default_value = 0.35

    uv_coord = nodes.new('ShaderNodeTexCoord')
    uv_coord.location = (-1600, 350)

    map_neg2 = nodes.new('ShaderNodeMapping')
    map_neg2.inputs['Scale'].default_value = (-2.0, -2.0, 1.0)
    map_neg2.location = (-1380, 120)
    links.new(uv_coord.outputs['UV'], map_neg2.inputs['Vector'])

    t_diff_a = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_socket=uv_coord.outputs['UV'],
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1100, 420), mat=mat
    )
    t_diff_b = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, uv_socket=map_neg2.outputs['Vector'],
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1100, 120), mat=mat
    )
    t_det = utils.add_tex(
        nodes, links, props, root_path, "diffuse_detail_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse_detail", 4.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1100, -180), mat=mat
    )
    t_smooth = utils.add_tex(
        nodes, links, props, root_path, ["smooth_map", "specular_map"],
        is_data=True, tiling=utils.get_tiling(props, "smooth", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1100, -480), mat=mat
    )
    t_metal = utils.add_tex(
        nodes, links, props, root_path, "metal_map",
        is_data=True, tiling=utils.get_tiling(props, "metal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1100, -760), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(200, -550), mat=mat
    )
    t_norm_det = utils.add_tex(
        nodes, links, props, root_path, "normal_detail_map",
        is_data=True, tiling=utils.get_tiling(props, "normal_detail", 4.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(200, -850), mat=mat
    )
    t_glow = utils.add_tex(
        nodes, links, props, root_path, "color_glow_map",
        is_data=False, tiling=utils.get_tiling(props, "color_glow", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(700, -300), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (0.06, 0.22, 0.30, 0.8))
    diff_str = utils.get_float(props, ["diffusestr"], 1.0)

    if t_diff_a and t_diff_b:
        m_avg = nodes.new('ShaderNodeMix')
        m_avg.data_type = 'RGBA'
        m_avg.blend_type = 'MIX'
        m_avg.inputs[0].default_value = 0.5
        m_avg.location = (-750, 300)
        links.new(t_diff_a.outputs['Color'], m_avg.inputs[6])
        links.new(t_diff_b.outputs['Color'], m_avg.inputs[7])

        m_str = nodes.new('ShaderNodeMix')
        m_str.data_type = 'RGBA'
        m_str.blend_type = 'MULTIPLY'
        m_str.inputs[0].default_value = 1.0
        m_str.inputs[7].default_value = (diff_str, diff_str, diff_str, 1.0)
        m_str.location = (-520, 300)
        links.new(m_avg.outputs[2], m_str.inputs[6])
        curr_col = m_str.outputs[2]
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_col
        rgb_n.location = (-750, 300)
        curr_col = rgb_n.outputs[0]

    if t_det:
        det_str = min(1.0, max(0.0, utils.get_float(props, ["diffuse_detailstr"], 0.35) * 0.25))
        m_foam = nodes.new('ShaderNodeMix')
        m_foam.data_type = 'RGBA'
        m_foam.blend_type = 'ADD'
        m_foam.inputs[0].default_value = det_str
        m_foam.location = (-250, 250)
        links.new(curr_col, m_foam.inputs[6])
        links.new(t_det.outputs['Color'], m_foam.inputs[7])
        curr_col = m_foam.outputs[2]

    if utils.mat_has_vcol_layer(mat, "col"):
        a_col = nodes.new('ShaderNodeAttribute')
        a_col.attribute_name = "col"
        a_col.location = (-250, 0)

        m_vcol = nodes.new('ShaderNodeMix')
        m_vcol.data_type = 'RGBA'
        m_vcol.blend_type = 'MULTIPLY'
        m_vcol.inputs[0].default_value = 1.0
        m_vcol.location = (0, 220)
        links.new(curr_col, m_vcol.inputs[6])
        links.new(a_col.outputs['Color'], m_vcol.inputs[7])
        curr_col = m_vcol.outputs[2]

    smooth_sock, metal_sock = utils.build_smooth_metal_sockets(
        nodes, links, props, t_smooth, t_metal,
        default_smooth=0.92, default_metal=0.05, location=(-650, -550)
    )

    glow_sock = utils.build_glow_chain(nodes, links, props, t_glow, is_p2=True, location=(1100, -250))
    if glow_sock is not None:
        utils.link_emission(links, node_bsdf, glow_sock, strength=1.0)

    min_tr = utils.get_float(props, ["min_transparency"], 0.65)
    max_tr = utils.get_float(props, ["max_transparency"], 0.95)
    water_alpha = min(1.0, max(0.15, 0.5 * (min_tr + max_tr)))
    if mode_flags["is_alpha"]:
        node_bsdf.inputs['Alpha'].default_value = water_alpha

    norm_str = utils.get_float(props, ["normalstr"], 1.0)
    norm_det_str = utils.get_float(props, ["normal_detailstr"], 0.75)
    normal_out = utils.build_normal_map(
        nodes, links, t_norm, norm_str=norm_str,
        t_norm_det=t_norm_det, norm_det_str=norm_det_str, location=(900, -600)
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    utils.connect_smooth_metal_to_bsdf(
        nodes, links, node_bsdf, smooth_sock, metal_sock, props=props, location=(1400, -150)
    )
    links.new(curr_col, node_bsdf.inputs['Base Color'])
    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
