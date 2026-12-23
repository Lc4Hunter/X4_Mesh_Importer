from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_complex_surface"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode, default_opaque=True, prefer_hashed=True)

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (2500, 0)
    node_out.location = (2800, 0)

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, 300), mat=mat
    )
    t_diff_det = utils.add_tex(
        nodes, links, props, root_path, "diffuse_detail_map",
        is_data=True, tiling=utils.get_float(props, ["diffuse_detail_tiling"], 3.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, 0), mat=mat
    )
    t_paint = None
    if utils.mat_has_uv_layer(mat, "uv3"):
        t_paint = utils.add_tex(
            nodes, links, props, root_path, "diffuse_paint_map",
            is_data=False, tiling=1.0,
            uv_name="uv3", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(400, 600), mat=mat
        )

    t_smooth = utils.add_tex(
        nodes, links, props, root_path, ["smooth_map", "specular_map"],
        is_data=True, tiling=utils.get_tiling(props, "smooth", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, -350), mat=mat
    )
    t_metal = utils.add_tex(
        nodes, links, props, root_path, "metal_map",
        is_data=True, tiling=utils.get_tiling(props, "metal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, -650), mat=mat
    )
    t_dirt = utils.add_tex(
        nodes, links, props, root_path, ["color_dirt_map", "color_age_map"],
        is_data=False, tiling=utils.get_float(props, ["color_dirt_tiling", "color_age_tiling"], 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(900, -50), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(600, -600), mat=mat
    )
    t_norm_det = utils.add_tex(
        nodes, links, props, root_path, ["normal_detail_map", "normal_detailmap"],
        is_data=True, tiling=utils.get_float(props, ["normal_detail_tiling"], 3.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(600, -900), mat=mat
    )
    t_glow = utils.add_tex(
        nodes, links, props, root_path, "color_glow_map",
        is_data=False, tiling=utils.get_tiling(props, "color_glow", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(1200, -350), mat=mat
    )
    t_glow_det = utils.add_tex(
        nodes, links, props, root_path, "glow_detail_map",
        is_data=True, tiling=utils.get_tiling(props, "glow_detail", 3.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(1200, -650), mat=mat
    )

    smooth_sock, metal_sock = utils.build_smooth_metal_sockets(
        nodes, links, props, t_smooth, t_metal,
        default_smooth=0.0, default_metal=0.0, location=(-800, -400)
    )

    diff_color = utils.get_color(props, ["diffuse_color", "diffcolor"], (1.0, 1.0, 1.0, 1.0))
    if t_diff:
        diff_base_socket = t_diff.outputs['Color']
        if mode_flags["is_alpha"] or mode_flags["is_additive"]:
            links.new(t_diff.outputs['Alpha'], node_bsdf.inputs['Alpha'])
    else:
        fallback_node = nodes.new('ShaderNodeRGB')
        fallback_node.outputs[0].default_value = diff_color if diff_color[:3] != (1.0, 1.0, 1.0) else (0.5, 0.5, 0.5, 1.0)
        fallback_node.location = (-850, 300)
        diff_base_socket = fallback_node.outputs[0]

    det_str = utils.get_float(props, ["diffuse_detailstr"], 1.0)
    diff_base_socket, smooth_sock, metal_sock = utils.apply_diffuse_detail(
        nodes, links, t_diff_det, det_str, diff_base_socket, smooth_sock, metal_sock, location=(-600, 100)
    )

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-200, -100)

    m_orig = nodes.new('ShaderNodeMix')
    m_orig.data_type = 'RGBA'
    m_orig.blend_type = 'MULTIPLY'
    m_orig.inputs[0].default_value = 1.0
    m_orig.location = (50, 150)
    links.new(diff_base_socket, m_orig.inputs[6])
    links.new(a_col.outputs['Color'], m_orig.inputs[7])
    after_vcol_sock = m_orig.outputs[2]

    post_paint_sock, smooth_sock, metal_sock, _ = utils.build_paintmod_nodes(
        nodes, links, after_vcol_sock, smooth_sock, metal_sock, location=(500, 200)
    )

    paint_str = utils.get_float(props, ["diffuse_paintstr"], 1.0)
    post_paint_sock, smooth_sock, metal_sock, _ = utils.apply_diffuse_paint_layer(
        nodes, links, t_paint, paint_str, post_paint_sock, smooth_sock, metal_sock, is_p2=False, location=(900, 500)
    )

    dirt_str = utils.get_float(props, ["color_dirtstr", "color_agestr"], 1.0)
    final_raw_color_socket, smooth_sock, _ = utils.apply_p1_dirt_layer(
        nodes, links, t_dirt, dirt_str, post_paint_sock, smooth_sock, location=(1300, 150)
    )

    glow_socket = utils.build_glow_chain(
        nodes, links, props, t_glow, t_glow_det=t_glow_det, is_p2=False, location=(1700, -250)
    )
    if glow_socket is not None:
        utils.link_emission(links, node_bsdf, glow_socket, strength=1.0)

    final_color_sock = utils.add_global_color_tweaks(
        nodes, links, final_raw_color_socket, gamma_val=0.85, sat_val=0.95, location=(1800, 150)
    )
    links.new(final_color_sock, node_bsdf.inputs['Base Color'])

    norm_str = utils.get_float(props, ["normalstr", "normal_mapstr"], 1.0)
    norm_det_str = utils.get_float(props, ["normal_detailstr"], 1.0)
    normal_out = utils.build_normal_map(
        nodes, links, t_norm, norm_str=norm_str,
        t_norm_det=t_norm_det, norm_det_str=norm_det_str, location=(1400, -650)
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    utils.connect_smooth_metal_to_bsdf(
        nodes, links, node_bsdf, smooth_sock, metal_sock, props=props, location=(2100, -150)
    )

    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
