from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "xu_surface_test"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode, default_opaque=True, prefer_hashed=True)

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (2200, 0)
    node_out.location = (2500, 0)

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, 350), mat=mat
    )
    t_diff_det = utils.add_tex(
        nodes, links, props, root_path, "diffuse_detail_map",
        is_data=True, tiling=utils.get_float(props, ["diffuse_detail_tiling"], 3.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, 50), mat=mat
    )
    t_paint = None
    if utils.mat_has_uv_layer(mat, "uv3"):
        t_paint = utils.add_tex(
            nodes, links, props, root_path, "diffuse_paint_map",
            is_data=False, tiling=1.0,
            uv_name="uv3", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(200, 550), mat=mat
        )

    t_spec = utils.add_tex(
        nodes, links, props, root_path, ["specular_map", "smooth_map"],
        is_data=True, tiling=utils.get_tiling(props, "specular", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, -300), mat=mat
    )
    t_age = utils.add_tex(
        nodes, links, props, root_path, ["color_age_map", "color_dirt_map"],
        is_data=False, tiling=utils.get_float(props, ["color_age_tiling", "color_dirt_tiling"], 3.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(700, 0), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(500, -550), mat=mat
    )
    t_norm_det = utils.add_tex(
        nodes, links, props, root_path, ["normal_detail_map", "normal_detailmap"],
        is_data=True, tiling=utils.get_float(props, ["normal_detail_tiling"], 6.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(500, -850), mat=mat
    )
    t_glow = utils.add_tex(
        nodes, links, props, root_path, "color_glow_map",
        is_data=False, tiling=utils.get_tiling(props, "color_glow", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(1000, -350), mat=mat
    )

    spec_str = utils.get_float(props, ["specularstr", "smoothness", "mat_smoothness"], 0.25 if t_spec is None else 1.0)
    u_metal = utils.get_float(props, ["mat_metallness", "metallness", "metalness"], 0.5)

    if t_spec is not None:
        sep_s = nodes.new('ShaderNodeSeparateColor')
        sep_s.location = (-800, -300)
        links.new(t_spec.outputs['Color'], sep_s.inputs['Color'])

        math_s = nodes.new('ShaderNodeMath')
        math_s.operation = 'MULTIPLY'
        math_s.use_clamp = True
        math_s.inputs[1].default_value = spec_str
        math_s.location = (-600, -300)
        links.new(sep_s.outputs['Red'], math_s.inputs[0])
        smooth_sock = math_s.outputs[0]
    else:
        val_s = nodes.new('ShaderNodeValue')
        val_s.outputs[0].default_value = min(1.0, max(0.0, spec_str))
        val_s.location = (-600, -300)
        smooth_sock = val_s.outputs[0]

    val_m = nodes.new('ShaderNodeValue')
    val_m.outputs[0].default_value = min(1.0, max(0.0, u_metal))
    val_m.location = (-600, -450)
    metal_sock = val_m.outputs[0]

    diff_color = utils.get_color(props, ["diffuse_color"], (0.5, 0.5, 0.5, 1.0))
    diff_str = utils.get_float(props, ["diffusestr"], 1.0)
    if t_diff:
        diff_base_socket = t_diff.outputs['Color']
        if abs(diff_str - 1.0) > 1e-4:
            m_d = nodes.new('ShaderNodeMix')
            m_d.data_type = 'RGBA'
            m_d.blend_type = 'MULTIPLY'
            m_d.inputs[0].default_value = 1.0
            m_d.inputs[7].default_value = (diff_str, diff_str, diff_str, 1.0)
            m_d.location = (-850, 350)
            links.new(diff_base_socket, m_d.inputs[6])
            diff_base_socket = m_d.outputs[2]
        if mode_flags["is_alpha"] or mode_flags["is_additive"]:
            links.new(t_diff.outputs['Alpha'], node_bsdf.inputs['Alpha'])
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_color
        rgb_n.location = (-850, 350)
        diff_base_socket = rgb_n.outputs[0]

    det_str = utils.get_float(props, ["diffuse_detailstr"], 1.0)
    diff_base_socket, smooth_sock, metal_sock = utils.apply_diffuse_detail(
        nodes, links, t_diff_det, det_str, diff_base_socket, smooth_sock, metal_sock, location=(-550, 100)
    )

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-200, -50)

    m_vcol = nodes.new('ShaderNodeMix')
    m_vcol.data_type = 'RGBA'
    m_vcol.blend_type = 'MULTIPLY'
    m_vcol.inputs[0].default_value = 1.0
    m_vcol.location = (50, 200)
    links.new(diff_base_socket, m_vcol.inputs[6])
    links.new(a_col.outputs['Color'], m_vcol.inputs[7])
    curr_col = m_vcol.outputs[2]

    paint_str = utils.get_float(props, ["diffuse_paintstr"], 1.0)
    curr_col, smooth_sock, metal_sock, _ = utils.apply_diffuse_paint_layer(
        nodes, links, t_paint, paint_str, curr_col, smooth_sock, metal_sock, is_p2=False, location=(500, 500)
    )

    age_str = utils.get_float(props, ["color_agestr", "color_dirtstr"], 1.0)
    curr_col, smooth_sock, _ = utils.apply_p1_dirt_layer(
        nodes, links, t_age, age_str, curr_col, smooth_sock, location=(1050, 150)
    )

    glow_sock = utils.build_glow_chain(nodes, links, props, t_glow, is_p2=False, location=(1450, -250))
    if glow_sock is not None:
        utils.link_emission(links, node_bsdf, glow_sock, strength=1.0)

    final_color_sock = utils.add_global_color_tweaks(
        nodes, links, curr_col, gamma_val=0.85, sat_val=0.95, location=(1600, 150)
    )
    links.new(final_color_sock, node_bsdf.inputs['Base Color'])

    norm_str = utils.get_float(props, ["normalstr"], 1.0)
    norm_det_str = utils.get_float(props, ["normal_detailstr"], 1.0)
    normal_out = utils.build_normal_map(
        nodes, links, t_norm, norm_str=norm_str,
        t_norm_det=t_norm_det, norm_det_str=norm_det_str, location=(1200, -550)
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    utils.connect_smooth_metal_to_bsdf(
        nodes, links, node_bsdf, smooth_sock, metal_sock, props=props, location=(1900, -150)
    )

    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
