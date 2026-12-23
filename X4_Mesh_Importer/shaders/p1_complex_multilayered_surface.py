from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_complex_multilayered_surface"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode, default_opaque=True, prefer_hashed=True)

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (2600, 0)
    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (2250, 0)

    t_diff1 = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1900, 500), mat=mat
    )
    t_diff2 = utils.add_tex(
        nodes, links, props, root_path, "diffuse2_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse2", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1900, 220), mat=mat
    )
    t_diff3 = utils.add_tex(
        nodes, links, props, root_path, "diffuse3_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse3", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1900, -60), mat=mat
    )

    t_paint = None
    if utils.mat_has_uv_layer(mat, "uv3"):
        t_paint = utils.add_tex(
            nodes, links, props, root_path, "diffuse_paint_map",
            is_data=False, tiling=1.0,
            uv_name="uv3", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(400, 650), mat=mat
        )

    t_smooth = utils.add_tex(
        nodes, links, props, root_path, ["smooth_map", "specular_map"],
        is_data=True, tiling=utils.get_tiling(props, "smooth", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1900, -400), mat=mat
    )
    t_metal = utils.add_tex(
        nodes, links, props, root_path, "metal_map",
        is_data=True, tiling=utils.get_tiling(props, "metal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1900, -700), mat=mat
    )
    t_dirt = utils.add_tex(
        nodes, links, props, root_path, ["color_dirt_map", "color_age_map"],
        is_data=False, tiling=utils.get_float(props, ["color_dirt_tiling", "color_age_tiling"], 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(1000, -50), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(700, -600), mat=mat
    )
    t_flakes = utils.add_tex(
        nodes, links, props, root_path, "flakes_map",
        is_data=False, tiling=utils.get_tiling(props, "flakes", 1.0),
        uv_name="uv2", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1900, -1000), mat=mat
    )
    t_flakes_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_flakes_map",
        is_data=True, tiling=utils.get_tiling(props, "normal_flakes", 1.0),
        uv_name="uv2", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(700, -900), mat=mat
    )

    smooth_sock, metal_sock = utils.build_smooth_metal_sockets(
        nodes, links, props, t_smooth, t_metal,
        default_smooth=0.9, default_metal=0.1, location=(-1400, -550)
    )

    col1 = utils.get_color(props, ["diffcolor", "diffuse_color"], (0.5, 0.0, 0.0, 1.0))
    col2 = utils.get_color(props, ["diff2color", "diffuse2_color"], (0.7, 0.2, 0.0, 1.0))
    col3 = utils.get_color(props, ["diff3color", "diffuse3_color"], (1.0, 0.7, 0.0, 1.0))

    s1 = utils.get_float(props, ["diffusestr"], 1.0)
    s2 = utils.get_float(props, ["diffuse2str"], 1.0)
    s3 = utils.get_float(props, ["diffuse3str"], 1.0)

    c1_scaled = (col1[0] * s1, col1[1] * s1, col1[2] * s1, 1.0)
    c2_scaled = (col2[0] * s2, col2[1] * s2, col2[2] * s2, 1.0)
    c3_scaled = (col3[0] * s3, col3[1] * s3, col3[2] * s3, 1.0)

    if t_diff1:
        m_c1 = nodes.new('ShaderNodeMix')
        m_c1.data_type = 'RGBA'
        m_c1.blend_type = 'MULTIPLY'
        m_c1.inputs[0].default_value = 1.0
        m_c1.inputs[7].default_value = c1_scaled
        m_c1.location = (-1500, 500)
        links.new(t_diff1.outputs['Color'], m_c1.inputs[6])
        diff1_sock = m_c1.outputs[2]
        if mode_flags["is_alpha"]:
            links.new(t_diff1.outputs['Alpha'], node_bsdf.inputs['Alpha'])
    else:
        n_c1 = nodes.new('ShaderNodeRGB')
        n_c1.outputs[0].default_value = c1_scaled
        n_c1.location = (-1500, 500)
        diff1_sock = n_c1.outputs[0]

    if t_diff2:
        m_c2 = nodes.new('ShaderNodeMix')
        m_c2.data_type = 'RGBA'
        m_c2.blend_type = 'MULTIPLY'
        m_c2.inputs[0].default_value = 1.0
        m_c2.inputs[7].default_value = c2_scaled
        m_c2.location = (-1500, 220)
        links.new(t_diff2.outputs['Color'], m_c2.inputs[6])
        diff2_sock = m_c2.outputs[2]
    else:
        n_c2 = nodes.new('ShaderNodeRGB')
        n_c2.outputs[0].default_value = c2_scaled
        n_c2.location = (-1500, 220)
        diff2_sock = n_c2.outputs[0]

    if t_diff3:
        m_c3 = nodes.new('ShaderNodeMix')
        m_c3.data_type = 'RGBA'
        m_c3.blend_type = 'MULTIPLY'
        m_c3.inputs[0].default_value = 1.0
        m_c3.inputs[7].default_value = c3_scaled
        m_c3.location = (-1500, -60)
        links.new(t_diff3.outputs['Color'], m_c3.inputs[6])
        diff3_sock = m_c3.outputs[2]
    else:
        n_c3 = nodes.new('ShaderNodeRGB')
        n_c3.outputs[0].default_value = c3_scaled
        n_c3.location = (-1500, -60)
        diff3_sock = n_c3.outputs[0]

    d2_power = utils.get_float(props, ['diff2power'], 2.0)
    d3_power = utils.get_float(props, ['diff3power'], 6.0)

    lw_node = nodes.new('ShaderNodeLayerWeight')
    lw_node.location = (-1350, -300)

    inv_facing = nodes.new('ShaderNodeMath')
    inv_facing.operation = 'SUBTRACT'
    inv_facing.use_clamp = True
    inv_facing.inputs[0].default_value = 1.0
    inv_facing.location = (-1180, -300)
    links.new(lw_node.outputs['Facing'], inv_facing.inputs[1])
    ndotv_sock = inv_facing.outputs[0]

    math_pow2 = nodes.new('ShaderNodeMath')
    math_pow2.operation = 'POWER'
    math_pow2.use_clamp = True
    math_pow2.inputs[1].default_value = d2_power
    math_pow2.location = (-1000, -220)
    links.new(ndotv_sock, math_pow2.inputs[0])

    math_pow3 = nodes.new('ShaderNodeMath')
    math_pow3.operation = 'POWER'
    math_pow3.use_clamp = True
    math_pow3.inputs[1].default_value = d3_power
    math_pow3.location = (-1000, -400)
    links.new(ndotv_sock, math_pow3.inputs[0])

    mix_diff1_2 = nodes.new('ShaderNodeMix')
    mix_diff1_2.data_type = 'RGBA'
    mix_diff1_2.blend_type = 'MIX'
    mix_diff1_2.location = (-800, 260)
    links.new(math_pow2.outputs[0], mix_diff1_2.inputs[0])
    links.new(diff1_sock, mix_diff1_2.inputs[6])
    links.new(diff2_sock, mix_diff1_2.inputs[7])

    mix_final_diff = nodes.new('ShaderNodeMix')
    mix_final_diff.data_type = 'RGBA'
    mix_final_diff.blend_type = 'MIX'
    mix_final_diff.location = (-550, 260)
    links.new(math_pow3.outputs[0], mix_final_diff.inputs[0])
    links.new(mix_diff1_2.outputs[2], mix_final_diff.inputs[6])
    links.new(diff3_sock, mix_final_diff.inputs[7])
    diff_base_socket = mix_final_diff.outputs[2]

    f_power = utils.get_float(props, ['flakespower'], 6.0)
    f_col = utils.get_color(props, ["flakescolor", "flakes_color"], (0.75, 0.0, 1.0, 1.0))
    f_str = utils.get_float(props, ['flakesstr'], 1.0)
    if t_flakes is not None:
        m_f_col = nodes.new('ShaderNodeMix')
        m_f_col.data_type = 'RGBA'
        m_f_col.blend_type = 'MULTIPLY'
        m_f_col.inputs[0].default_value = 1.0
        m_f_col.inputs[7].default_value = (f_col[0] * f_str, f_col[1] * f_str, f_col[2] * f_str, 1.0)
        m_f_col.location = (-1000, -900)
        links.new(t_flakes.outputs['Color'], m_f_col.inputs[6])

        math_powF = nodes.new('ShaderNodeMath')
        math_powF.operation = 'POWER'
        math_powF.use_clamp = True
        math_powF.inputs[1].default_value = f_power
        math_powF.location = (-1000, -680)
        links.new(ndotv_sock, math_powF.inputs[0])

        m_f_int = nodes.new('ShaderNodeMix')
        m_f_int.data_type = 'RGBA'
        m_f_int.blend_type = 'MULTIPLY'
        m_f_int.inputs[0].default_value = 1.0
        m_f_int.location = (-750, -800)
        links.new(m_f_col.outputs[2], m_f_int.inputs[6])
        links.new(math_powF.outputs[0], m_f_int.inputs[7])

        mix_add_flakes = nodes.new('ShaderNodeMix')
        mix_add_flakes.data_type = 'RGBA'
        mix_add_flakes.blend_type = 'ADD'
        mix_add_flakes.inputs[0].default_value = 1.0
        mix_add_flakes.location = (-320, 260)
        links.new(diff_base_socket, mix_add_flakes.inputs[6])
        links.new(m_f_int.outputs[2], mix_add_flakes.inputs[7])
        diff_base_socket = mix_add_flakes.outputs[2]

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-150, 0)

    m_vcol = nodes.new('ShaderNodeMix')
    m_vcol.data_type = 'RGBA'
    m_vcol.blend_type = 'MULTIPLY'
    m_vcol.inputs[0].default_value = 1.0
    m_vcol.location = (80, 200)
    links.new(diff_base_socket, m_vcol.inputs[6])
    links.new(a_col.outputs['Color'], m_vcol.inputs[7])
    after_vcol_sock = m_vcol.outputs[2]

    post_paint_sock, smooth_sock, metal_sock, _ = utils.build_paintmod_nodes(
        nodes, links, after_vcol_sock, smooth_sock, metal_sock, location=(500, 200)
    )

    paint_str = utils.get_float(props, ["diffuse_paintstr"], 1.0)
    post_paint_sock, smooth_sock, metal_sock, _ = utils.apply_diffuse_paint_layer(
        nodes, links, t_paint, paint_str, post_paint_sock, smooth_sock, metal_sock, is_p2=False, location=(900, 500)
    )

    dirt_str = utils.get_float(props, ["color_dirtstr"], 1.0)
    final_raw_color_socket, smooth_sock, _ = utils.apply_p1_dirt_layer(
        nodes, links, t_dirt, dirt_str, post_paint_sock, smooth_sock, location=(1350, 150)
    )

    final_color_sock = utils.add_global_color_tweaks(
        nodes, links, final_raw_color_socket, gamma_val=0.85, sat_val=0.95, location=(1750, 150)
    )
    links.new(final_color_sock, node_bsdf.inputs['Base Color'])

    norm_str = utils.get_float(props, ['normalstr'], 1.0)
    nf_str = utils.get_float(props, ['normal_flakesstr'], 1.0) * utils.get_float(props, ['parama'], 0.25)
    normal_out = utils.build_normal_map(
        nodes, links, t_norm if t_norm else t_flakes_norm,
        norm_str=norm_str if t_norm else nf_str,
        t_norm_det=t_flakes_norm if t_norm else None,
        norm_det_str=nf_str,
        location=(1400, -650)
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    utils.connect_smooth_metal_to_bsdf(
        nodes, links, node_bsdf, smooth_sock, metal_sock, props=props, location=(1950, -150)
    )

    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
