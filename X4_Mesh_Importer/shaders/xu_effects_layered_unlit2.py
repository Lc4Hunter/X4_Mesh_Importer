from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "xu_effects_layered_unlit2"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ADDITIVE", default_opaque=False, prefer_hashed=False)

    t_diff1 = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, 350), mat=mat
    )
    t_diff2 = utils.add_tex(
        nodes, links, props, root_path, "diffuse2_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse2", 1.0),
        uv_name="uv2", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, 50), mat=mat
    )
    t_a1 = utils.add_tex(
        nodes, links, props, root_path, ["alpha_map", "alpha1_map"],
        is_data=True, tiling=utils.get_tiling(props, "alpha", 1.0),
        uv_name="uv3", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, -300), mat=mat
    )
    t_a2 = utils.add_tex(
        nodes, links, props, root_path, "alpha2_map",
        is_data=True, tiling=utils.get_tiling(props, "alpha2", 1.0),
        uv_name="uv4", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, -600), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (0.5, 0.5, 0.5, 1.0))
    diff_str = utils.get_float(props, ["diffusestr"], 1.0)

    if t_diff1:
        m_d1 = nodes.new('ShaderNodeMix')
        m_d1.data_type = 'RGBA'
        m_d1.blend_type = 'MULTIPLY'
        m_d1.inputs[0].default_value = 1.0
        m_d1.inputs[7].default_value = (diff_str, diff_str, diff_str, 1.0)
        m_d1.location = (-800, 350)
        links.new(t_diff1.outputs['Color'], m_d1.inputs[6])
        curr_col = m_d1.outputs[2]
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_col
        rgb_n.location = (-800, 350)
        curr_col = rgb_n.outputs[0]

    if t_diff2:
        d2_str = utils.get_float(props, ["diffuse2str"], 1.0)
        m_d2_str = nodes.new('ShaderNodeMix')
        m_d2_str.data_type = 'RGBA'
        m_d2_str.blend_type = 'MULTIPLY'
        m_d2_str.inputs[0].default_value = 1.0
        m_d2_str.inputs[7].default_value = (d2_str, d2_str, d2_str, 1.0)
        m_d2_str.location = (-800, 50)
        links.new(t_diff2.outputs['Color'], m_d2_str.inputs[6])

        m_d2_add = nodes.new('ShaderNodeMix')
        m_d2_add.data_type = 'RGBA'
        m_d2_add.blend_type = 'ADD'
        m_d2_add.inputs[0].default_value = 1.0
        m_d2_add.location = (-550, 250)
        links.new(curr_col, m_d2_add.inputs[6])
        links.new(m_d2_str.outputs[2], m_d2_add.inputs[7])
        curr_col = m_d2_add.outputs[2]

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-500, 0)

    m_vcol = nodes.new('ShaderNodeMix')
    m_vcol.data_type = 'RGBA'
    m_vcol.blend_type = 'MULTIPLY'
    m_vcol.inputs[0].default_value = 1.0
    m_vcol.location = (-250, 250)
    links.new(curr_col, m_vcol.inputs[6])
    links.new(a_col.outputs['Color'], m_vcol.inputs[7])
    curr_col = m_vcol.outputs[2]

    premul_sock = None
    for i, (t_a, prop_names) in enumerate([(t_a1, ['alphastr', 'alpha1str']), (t_a2, ['alpha2str'])]):
        if t_a:
            a_str = utils.get_float(props, prop_names, 1.0)
            sep_g = nodes.new('ShaderNodeSeparateColor')
            sep_g.location = (-800, -300 - i * 280)
            links.new(t_a.outputs['Color'], sep_g.inputs['Color'])

            m_a = nodes.new('ShaderNodeMath')
            m_a.operation = 'MULTIPLY'
            m_a.inputs[1].default_value = a_str
            m_a.location = (-600, -300 - i * 280)
            links.new(sep_g.outputs['Green'], m_a.inputs[0])

            if premul_sock is None:
                premul_sock = m_a.outputs[0]
            else:
                m_mul = nodes.new('ShaderNodeMath')
                m_mul.operation = 'MULTIPLY'
                m_mul.location = (-380, -420)
                links.new(premul_sock, m_mul.inputs[0])
                links.new(m_a.outputs[0], m_mul.inputs[1])
                premul_sock = m_mul.outputs[0]

    if premul_sock is not None:
        m_pre = nodes.new('ShaderNodeMix')
        m_pre.data_type = 'RGBA'
        m_pre.blend_type = 'MULTIPLY'
        m_pre.inputs[0].default_value = 1.0
        m_pre.location = (0, 250)
        links.new(curr_col, m_pre.inputs[6])
        links.new(premul_sock, m_pre.inputs[7])
        curr_col = m_pre.outputs[2]

    b_shift = utils.get_float(props, ['base_brightness_shift'], 1.0)
    c_shift = utils.get_float(props, ['base_contrast_shift'], 1.0)
    s_shift = utils.get_float(props, ['base_saturation_shift'], 1.0)
    h_shift = utils.get_float(props, ['base_hue_shift'], 0.0)
    curr_col = utils.apply_color_matrix_nodes(
        nodes, links, curr_col,
        brightness=b_shift, contrast=c_shift, saturation=s_shift, hue=h_shift,
        location=(250, 250)
    )

    user_alpha = utils.get_float(props, ['useralphascale'], 1.0)
    if abs(user_alpha - 1.0) > 1e-4:
        m_usr = nodes.new('ShaderNodeMix')
        m_usr.data_type = 'RGBA'
        m_usr.blend_type = 'MULTIPLY'
        m_usr.inputs[0].default_value = 1.0
        m_usr.inputs[7].default_value = (user_alpha, user_alpha, user_alpha, 1.0)
        m_usr.location = (600, 250)
        links.new(curr_col, m_usr.inputs[6])
        curr_col = m_usr.outputs[2]

    utils.build_unlit_output(nodes, links, curr_col, premul_sock, mode_flags, location=(900, 150))
    return mat
