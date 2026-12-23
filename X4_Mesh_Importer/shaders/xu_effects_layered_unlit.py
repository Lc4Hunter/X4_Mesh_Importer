from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="SCREEN", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "xu_effects_layered_unlit"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "SCREEN", default_opaque=False, prefer_hashed=False)

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1100, 300), mat=mat
    )
    t_a1 = utils.add_tex(
        nodes, links, props, root_path, "alpha1_map",
        is_data=True, tiling=utils.get_tiling(props, "alpha1", 1.0),
        uv_name="uv2", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1100, -50), mat=mat
    )
    t_a2 = utils.add_tex(
        nodes, links, props, root_path, "alpha2_map",
        is_data=True, tiling=utils.get_tiling(props, "alpha2", 1.0),
        uv_name="uv3", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1100, -350), mat=mat
    )
    t_a3 = utils.add_tex(
        nodes, links, props, root_path, "alpha3_map",
        is_data=True, tiling=utils.get_tiling(props, "alpha3", 1.0),
        uv_name="uv4", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1100, -650), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (0.5, 0.5, 0.5, 1.0))
    emis_col = utils.get_color(props, ["color_emissive"], (1.0, 1.0, 1.0, 1.0))
    diff_str = utils.get_float(props, ["diffusestr"], 1.0)

    if t_diff:
        m_d1 = nodes.new('ShaderNodeMix')
        m_d1.data_type = 'RGBA'
        m_d1.blend_type = 'MULTIPLY'
        m_d1.inputs[0].default_value = 1.0
        m_d1.inputs[7].default_value = (
            emis_col[0] * diff_str,
            emis_col[1] * diff_str,
            emis_col[2] * diff_str,
            1.0
        )
        m_d1.location = (-700, 300)
        links.new(t_diff.outputs['Color'], m_d1.inputs[6])
        curr_col = m_d1.outputs[2]
        curr_alp = t_diff.outputs['Alpha']
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = (
            diff_col[0] * emis_col[0],
            diff_col[1] * emis_col[1],
            diff_col[2] * emis_col[2],
            1.0
        )
        rgb_n.location = (-700, 300)
        curr_col = rgb_n.outputs[0]

        val_a = nodes.new('ShaderNodeValue')
        val_a.outputs[0].default_value = diff_col[3]
        val_a.location = (-700, 100)
        curr_alp = val_a.outputs[0]

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-600, -50)

    m_vcol = nodes.new('ShaderNodeMix')
    m_vcol.data_type = 'RGBA'
    m_vcol.blend_type = 'MULTIPLY'
    m_vcol.inputs[0].default_value = 1.0
    m_vcol.location = (-350, 250)
    links.new(curr_col, m_vcol.inputs[6])
    links.new(a_col.outputs['Color'], m_vcol.inputs[7])
    curr_col = m_vcol.outputs[2]

    a1_sock = None
    if t_a1:
        a1_str = utils.get_float(props, ['alpha1str'], 1.0)
        sep1 = nodes.new('ShaderNodeSeparateColor')
        sep1.location = (-700, -100)
        links.new(t_a1.outputs['Color'], sep1.inputs['Color'])

        m1 = nodes.new('ShaderNodeMath')
        m1.operation = 'MULTIPLY'
        m1.inputs[1].default_value = a1_str
        m1.location = (-500, -100)
        links.new(sep1.outputs['Green'], m1.inputs[0])
        a1_sock = m1.outputs[0]

    a23_sock = None
    for i, (t_a, p_name) in enumerate([(t_a2, 'alpha2str'), (t_a3, 'alpha3str')]):
        if t_a:
            a_str = utils.get_float(props, [p_name], 1.0)
            sep = nodes.new('ShaderNodeSeparateColor')
            sep.location = (-700, -350 - i * 280)
            links.new(t_a.outputs['Color'], sep.inputs['Color'])

            m_a = nodes.new('ShaderNodeMath')
            m_a.operation = 'MULTIPLY'
            m_a.inputs[1].default_value = a_str
            m_a.location = (-500, -350 - i * 280)
            links.new(sep.outputs['Green'], m_a.inputs[0])

            if a23_sock is None:
                a23_sock = m_a.outputs[0]
            else:
                m_mul = nodes.new('ShaderNodeMath')
                m_mul.operation = 'MULTIPLY'
                m_mul.location = (-300, -480)
                links.new(a23_sock, m_mul.inputs[0])
                links.new(m_a.outputs[0], m_mul.inputs[1])
                a23_sock = m_mul.outputs[0]

    rgb_mask = a1_sock
    if a23_sock is not None:
        curr_alp = a23_sock
        if rgb_mask is None:
            rgb_mask = a23_sock
        else:
            m_tot = nodes.new('ShaderNodeMath')
            m_tot.operation = 'MULTIPLY'
            m_tot.location = (-100, -250)
            links.new(rgb_mask, m_tot.inputs[0])
            links.new(a23_sock, m_tot.inputs[1])
            rgb_mask = m_tot.outputs[0]

    if rgb_mask is not None:
        m_pre = nodes.new('ShaderNodeMix')
        m_pre.data_type = 'RGBA'
        m_pre.blend_type = 'MULTIPLY'
        m_pre.inputs[0].default_value = 1.0
        m_pre.location = (50, 250)
        links.new(curr_col, m_pre.inputs[6])
        links.new(rgb_mask, m_pre.inputs[7])
        curr_col = m_pre.outputs[2]

    b_shift = utils.get_float(props, ['base_brightness_shift'], 1.0)
    c_shift = utils.get_float(props, ['base_contrast_shift'], 1.0)
    s_shift = utils.get_float(props, ['base_saturation_shift'], 1.0)
    h_shift = utils.get_float(props, ['base_hue_shift'], 0.0)
    curr_col = utils.apply_color_matrix_nodes(
        nodes, links, curr_col,
        brightness=b_shift, contrast=c_shift, saturation=s_shift, hue=h_shift,
        location=(280, 250)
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

    utils.build_unlit_output(nodes, links, curr_col, curr_alp, mode_flags, location=(900, 150))
    return mat
