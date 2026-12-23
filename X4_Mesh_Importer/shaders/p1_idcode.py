from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ALPHA8_GBLEND", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_idcode"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    utils.setup_blend_mode(mat, blend_mode or "ALPHA8_GBLEND", default_opaque=False, prefer_hashed=False)
    mat.alpha_threshold = 0.2

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (1800, 0)
    node_out.location = (2100, 0)

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-600, 300), mat=mat
    )

    t_smooth = utils.add_tex(
        nodes, links, props, root_path, ["smooth_map", "specular_map"],
        is_data=True, tiling=utils.get_tiling(props, "smooth", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-600, -100), mat=mat
    )
    t_metal = utils.add_tex(
        nodes, links, props, root_path, "metal_map",
        is_data=True, tiling=utils.get_tiling(props, "metal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-600, -400), mat=mat
    )
    t_dirt = utils.add_tex(
        nodes, links, props, root_path, ["color_dirt_map", "color_age_map"],
        is_data=False, tiling=utils.get_tiling(props, "color_dirt", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(400, 0), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(200, -500), mat=mat
    )
    t_glow = utils.add_tex(
        nodes, links, props, root_path, "color_glow_map",
        is_data=False, tiling=utils.get_tiling(props, "color_glow", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(800, -300), mat=mat
    )

    smooth_sock, metal_sock = utils.build_smooth_metal_sockets(
        nodes, links, props, t_smooth, t_metal,
        default_smooth=0.2, default_metal=0.0, location=(-250, -250)
    )

    if t_diff:
        diff_base_socket = t_diff.outputs['Color']
        links.new(t_diff.outputs['Alpha'], node_bsdf.inputs['Alpha'])
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = (1.0, 1.0, 1.0, 1.0)
        rgb_n.location = (-300, 300)
        diff_base_socket = rgb_n.outputs[0]

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-250, 50)

    m_vcol = nodes.new('ShaderNodeMix')
    m_vcol.data_type = 'RGBA'
    m_vcol.blend_type = 'MULTIPLY'
    m_vcol.inputs[0].default_value = 1.0
    m_vcol.location = (0, 200)
    links.new(diff_base_socket, m_vcol.inputs[6])
    links.new(a_col.outputs['Color'], m_vcol.inputs[7])
    curr_col = m_vcol.outputs[2]

    dirt_str = utils.get_float(props, ["color_dirtstr"], 1.0)
    curr_col, smooth_sock, _ = utils.apply_p1_dirt_layer(
        nodes, links, t_dirt, dirt_str, curr_col, smooth_sock, location=(650, 150)
    )

    glow_sock = utils.build_glow_chain(nodes, links, props, t_glow, is_p2=False, location=(1150, -300))
    if glow_sock is not None:
        utils.link_emission(links, node_bsdf, glow_sock, strength=1.0)

    final_color_sock = utils.add_global_color_tweaks(
        nodes, links, curr_col, gamma_val=0.85, sat_val=0.95, location=(1300, 150)
    )
    links.new(final_color_sock, node_bsdf.inputs['Base Color'])

    norm_str = utils.get_float(props, ["normalstr"], 1.0)
    normal_out = utils.build_normal_map(nodes, links, t_norm, norm_str=norm_str, location=(800, -500))
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    utils.connect_smooth_metal_to_bsdf(
        nodes, links, node_bsdf, smooth_sock, metal_sock, props=props, location=(1550, -150)
    )

    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
