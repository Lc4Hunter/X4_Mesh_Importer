from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ALPHA1NOG", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p2_complex_projection"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    eff_bm = blend_mode or "ALPHA1NOG"
    mode_flags = utils.setup_blend_mode(mat, eff_bm, default_opaque=False, prefer_hashed=False)

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (2000, 0)
    node_out.location = (2300, 0)

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-900, 300), mat=mat
    )
    t_paint = None
    if utils.mat_has_uv_layer(mat, "uv3"):
        t_paint = utils.add_tex(
            nodes, links, props, root_path, "diffuse_paint_map",
            is_data=False, tiling=1.0,
            uv_name="uv3", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(200, 500), mat=mat
        )

    t_height = utils.add_tex(
        nodes, links, props, root_path, "height_map",
        is_data=True, tiling=utils.get_tiling(props, "height", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-900, 0), mat=mat
    )
    t_smooth = utils.add_tex(
        nodes, links, props, root_path, ["smooth_map", "specular_map"],
        is_data=True, tiling=utils.get_tiling(props, "smooth", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-900, -250), mat=mat
    )
    t_metal = utils.add_tex(
        nodes, links, props, root_path, "metal_map",
        is_data=True, tiling=utils.get_tiling(props, "metal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-900, -550), mat=mat
    )
    t_dirt = utils.add_tex(
        nodes, links, props, root_path, ["color_dirt_map", "color_age_map"],
        is_data=False, tiling=utils.get_float(props, ["color_dirt_tiling", "color_age_tiling"], 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(600, 0), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(300, -550), mat=mat
    )
    t_glow = utils.add_tex(
        nodes, links, props, root_path, "color_glow_map",
        is_data=False, tiling=utils.get_tiling(props, "color_glow", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(900, -300), mat=mat
    )

    smooth_sock, metal_sock = utils.build_smooth_metal_sockets(
        nodes, links, props, t_smooth, t_metal,
        default_smooth=0.2, default_metal=0.0, location=(-500, -300)
    )

    diff_color = utils.get_color(props, ["diffuse_color"], (0.5, 0.5, 0.5, 1.0))
    if t_diff:
        diff_base_socket = t_diff.outputs['Color']
        utils.link_alpha_to_bsdf(
            nodes, links, node_bsdf, t_diff.outputs['Alpha'],
            is_alpha_clip=mode_flags["is_alpha_clip"], location=(1750, -320)
        )
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_color
        rgb_n.location = (-500, 300)
        diff_base_socket = rgb_n.outputs[0]

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-350, 50)

    m_vcol = nodes.new('ShaderNodeMix')
    m_vcol.data_type = 'RGBA'
    m_vcol.blend_type = 'MULTIPLY'
    m_vcol.inputs[0].default_value = 1.0
    m_vcol.location = (-100, 200)
    links.new(diff_base_socket, m_vcol.inputs[6])
    links.new(a_col.outputs['Color'], m_vcol.inputs[7])
    curr_col = m_vcol.outputs[2]

    paint_str = utils.get_float(props, ["diffuse_paintstr"], 1.0)
    curr_col, smooth_sock, metal_sock, _ = utils.apply_diffuse_paint_layer(
        nodes, links, t_paint, paint_str, curr_col, smooth_sock, metal_sock, is_p2=False, location=(350, 450)
    )

    dirt_str = utils.get_float(props, ["color_dirtstr"], 1.0)
    curr_col, smooth_sock, _ = utils.apply_p1_dirt_layer(
        nodes, links, t_dirt, dirt_str, curr_col, smooth_sock, location=(850, 150)
    )

    glow_sock = utils.build_glow_chain(nodes, links, props, t_glow, is_p2=False, location=(1300, -300))
    if glow_sock is not None:
        utils.link_emission(links, node_bsdf, glow_sock, strength=1.0)

    proj_gamma = 1.0 if mode_flags["is_alpha_clip"] else 0.85
    final_color_sock = utils.add_global_color_tweaks(
        nodes, links, curr_col, gamma_val=proj_gamma, sat_val=1.0, location=(1450, 150)
    )
    links.new(final_color_sock, node_bsdf.inputs['Base Color'])

    norm_str = utils.get_float(props, ["normalstr"], 1.0)
    height_str = utils.get_float(props, ["heightstr"], 1.0)
    normal_out = utils.build_normal_map(
        nodes, links, t_norm, norm_str=norm_str,
        t_height=t_height, height_str=height_str,
        location=(900, -550)
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    utils.connect_smooth_metal_to_bsdf(
        nodes, links, node_bsdf, smooth_sock, metal_sock, props=props, location=(1750, -150)
    )

    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
