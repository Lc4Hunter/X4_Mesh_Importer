from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_trail"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ADDITIVE", default_opaque=False, prefer_hashed=False)
    mat.use_backface_culling = False

    t_diff1 = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, 400), mat=mat
    )
    t_diff2 = utils.add_tex(
        nodes, links, props, root_path, "diffuse2_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse2", 1.0),
        uv_name="uv2", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, 100), mat=mat
    )
    t_diff3 = utils.add_tex(
        nodes, links, props, root_path, "diffuse3_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse3", 1.0),
        uv_name="uv3", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, -200), mat=mat
    )

    t_a1 = utils.add_tex(
        nodes, links, props, root_path, ["alpha_map", "alpha1_map"],
        is_data=True, tiling=utils.get_tiling(props, "alpha", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, -550), mat=mat
    )
    t_a2 = utils.add_tex(
        nodes, links, props, root_path, "alpha2_map",
        is_data=True, tiling=utils.get_tiling(props, "alpha2", 1.0),
        uv_name="uv2", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, -850), mat=mat
    )
    t_a3 = utils.add_tex(
        nodes, links, props, root_path, "alpha3_map",
        is_data=True, tiling=utils.get_tiling(props, "alpha3", 1.0),
        uv_name="uv3", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, -1150), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (0.5, 0.5, 0.5, 1.0))
    diff_str = utils.get_float(props, ["diffusestr"], 1.0)

    if t_diff1:
        m_d1 = nodes.new('ShaderNodeMix')
        m_d1.data_type = 'RGBA'
        m_d1.blend_type = 'MULTIPLY'
        m_d1.inputs[0].default_value = 1.0
        m_d1.inputs[7].default_value = (diff_str, diff_str, diff_str, 1.0)
        m_d1.location = (-950, 400)
        links.new(t_diff1.outputs['Color'], m_d1.inputs[6])
        curr_col = m_d1.outputs[2]
        curr_alp = t_diff1.outputs['Alpha']
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_col
        rgb_n.location = (-950, 400)
        curr_col = rgb_n.outputs[0]

        val_a = nodes.new('ShaderNodeValue')
        val_a.outputs[0].default_value = 1.0
        val_a.location = (-950, 200)
        curr_alp = val_a.outputs[0]

    if t_diff2:
        d2_str = utils.get_float(props, ['diffuse2str'], 1.0)
        d2_blend = utils.get_int(props, ['dblend1'], 1)
        curr_col, _ = utils.build_dblend_mix(
            nodes, links, curr_col, None, t_diff2, d2_str, d2_blend, location=(-700, 100)
        )

    if t_diff3:
        d3_str = utils.get_float(props, ['diffuse3str'], 1.0)
        d3_blend = utils.get_int(props, ['dblend2'], 1)
        curr_col, _ = utils.build_dblend_mix(
            nodes, links, curr_col, None, t_diff3, d3_str, d3_blend, location=(-300, -100)
        )

    for i, (t_a, p_names, is_first) in enumerate([
        (t_a1, ['alphastr', 'alpha1str'], True),
        (t_a2, ['alpha2str'], False),
        (t_a3, ['alpha3str'], False),
    ]):
        if t_a:
            a_str = utils.get_float(props, p_names, 1.0)
            sep_r = nodes.new('ShaderNodeSeparateColor')
            sep_r.location = (-700, -550 - i * 250)
            links.new(t_a.outputs['Color'], sep_r.inputs['Color'])

            m_a = nodes.new('ShaderNodeMath')
            m_a.operation = 'MULTIPLY'
            m_a.inputs[1].default_value = a_str
            m_a.location = (-500, -550 - i * 250)
            links.new(sep_r.outputs['Red'], m_a.inputs[0])

            if is_first:
                curr_alp = m_a.outputs[0]
            else:
                m_mul = nodes.new('ShaderNodeMath')
                m_mul.operation = 'MULTIPLY'
                m_mul.location = (-280, -650 - i * 150)
                links.new(curr_alp, m_mul.inputs[0])
                links.new(m_a.outputs[0], m_mul.inputs[1])
                curr_alp = m_mul.outputs[0]

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-100, 350)

    m_vcol = nodes.new('ShaderNodeMix')
    m_vcol.data_type = 'RGBA'
    m_vcol.blend_type = 'MULTIPLY'
    m_vcol.inputs[0].default_value = 1.0
    m_vcol.location = (120, 250)
    links.new(curr_col, m_vcol.inputs[6])
    links.new(a_col.outputs['Color'], m_vcol.inputs[7])
    curr_col = m_vcol.outputs[2]

    m_valp = nodes.new('ShaderNodeMath')
    m_valp.operation = 'MULTIPLY'
    m_valp.location = (120, -100)
    links.new(curr_alp, m_valp.inputs[0])
    links.new(a_col.outputs['Alpha'], m_valp.inputs[1])
    curr_alp = m_valp.outputs[0]

    b_shift = utils.get_float(props, ['brightness_shift', 'base_brightness_shift'], 1.0)
    c_shift = utils.get_float(props, ['contrast_shift', 'base_contrast_shift'], 1.0)
    s_shift = utils.get_float(props, ['saturation_shift', 'base_saturation_shift'], 1.0)
    h_shift = utils.get_float(props, ['hue_shift', 'base_hue_shift'], 0.0)
    curr_col = utils.apply_color_matrix_nodes(
        nodes, links, curr_col,
        brightness=b_shift, contrast=c_shift, saturation=s_shift, hue=h_shift,
        location=(350, 250)
    )

    alpha_boost = utils.get_float(props, ['alpha_boost'], 1.0)
    user_alpha = utils.get_float(props, ['useralphascale'], 1.0)
    total_a_scale = alpha_boost * user_alpha
    if abs(total_a_scale - 1.0) > 1e-4:
        m_ab = nodes.new('ShaderNodeMath')
        m_ab.operation = 'MULTIPLY'
        m_ab.use_clamp = True
        m_ab.inputs[1].default_value = total_a_scale
        m_ab.location = (650, -100)
        links.new(curr_alp, m_ab.inputs[0])
        curr_alp = m_ab.outputs[0]

    utils.build_unlit_output(nodes, links, curr_col, curr_alp, mode_flags, location=(950, 100))
    return mat
