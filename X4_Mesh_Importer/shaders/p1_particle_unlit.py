from . import x4_shader_utils as utils


def build_p1_particle_common(
    mat,
    props,
    root_path,
    shader_name="p1_particle_unlit",
    blend_mode="ADDITIVE",
    unpack_gz=False,
    keep_unpacked=True,
):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = shader_name
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ADDITIVE", default_opaque=False, prefer_hashed=False)

    t_diff1 = utils.add_tex(
        nodes, links, props, root_path, ["diffuse_map", "diffuse1_map"],
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, 400), mat=mat
    )
    t_diff2 = utils.add_tex(
        nodes, links, props, root_path, "diffuse2_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse2", 1.0),
        uv_name="uv2", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, 100), mat=mat
    )
    t_diff3 = utils.add_tex(
        nodes, links, props, root_path, "diffuse3_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse3", 1.0),
        uv_name="uv3", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, -200), mat=mat
    )

    t_a1 = utils.add_tex(
        nodes, links, props, root_path, ["alpha_map", "alpha1_map"],
        is_data=True, tiling=utils.get_tiling(props, "alpha", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, -520), mat=mat
    )
    t_a2 = utils.add_tex(
        nodes, links, props, root_path, "alpha2_map",
        is_data=True, tiling=utils.get_tiling(props, "alpha2", 1.0),
        uv_name="uv2", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, -800), mat=mat
    )
    t_a3 = utils.add_tex(
        nodes, links, props, root_path, "alpha3_map",
        is_data=True, tiling=utils.get_tiling(props, "alpha3", 1.0),
        uv_name="uv3", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, -1080), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color", "color_emissive"], (1.0, 1.0, 1.0, 1.0))
    if t_diff1:
        d1_str = utils.get_float(props, ["diffusestr", "diffuse1str"], 1.0)
        m1 = nodes.new('ShaderNodeMix')
        m1.data_type = 'RGBA'
        m1.blend_type = 'MULTIPLY'
        m1.inputs[0].default_value = 1.0
        m1.inputs[7].default_value = (d1_str, d1_str, d1_str, 1.0)
        m1.location = (-850, 400)
        links.new(t_diff1.outputs['Color'], m1.inputs[6])
        curr_col = m1.outputs[2]
        curr_alp = t_diff1.outputs['Alpha']
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_col
        rgb_n.location = (-850, 400)
        curr_col = rgb_n.outputs[0]

        val_a = nodes.new('ShaderNodeValue')
        val_a.outputs[0].default_value = diff_col[3]
        val_a.location = (-850, 220)
        curr_alp = val_a.outputs[0]

    if t_diff2:
        curr_col, _ = utils.build_dblend_mix(
            nodes, links, curr_col, None, t_diff2,
            utils.get_float(props, ["diffuse2str"], 1.0),
            utils.get_int(props, ["dblend1"], 1),
            location=(-620, 100),
        )
    if t_diff3:
        curr_col, _ = utils.build_dblend_mix(
            nodes, links, curr_col, None, t_diff3,
            utils.get_float(props, ["diffuse3str"], 1.0),
            utils.get_int(props, ["dblend2"], 1),
            location=(-240, -100),
        )

    for idx, (t_a, sk, replace_base) in enumerate(((t_a1, ["alphastr", "alpha1str"], True), (t_a2, ["alpha2str"], False), (t_a3, ["alpha3str"], False))):
        if t_a is not None:
            a_str = utils.get_float(props, sk, 1.0)
            sep_r = nodes.new('ShaderNodeSeparateColor')
            sep_r.location = (-750, -520 - idx * 240)
            links.new(t_a.outputs['Color'], sep_r.inputs['Color'])

            m_as = nodes.new('ShaderNodeMath')
            m_as.operation = 'MULTIPLY'
            m_as.inputs[1].default_value = a_str
            m_as.location = (-550, -520 - idx * 240)
            links.new(sep_r.outputs['Red'], m_as.inputs[0])

            if replace_base:
                curr_alp = m_as.outputs[0]
            else:
                m_mul = nodes.new('ShaderNodeMath')
                m_mul.operation = 'MULTIPLY'
                m_mul.location = (-320, -600 - idx * 140)
                links.new(curr_alp, m_mul.inputs[0])
                links.new(m_as.outputs[0], m_mul.inputs[1])
                curr_alp = m_mul.outputs[0]

    if utils.mat_has_vcol_layer(mat, "col"):
        a_col = nodes.new('ShaderNodeAttribute')
        a_col.attribute_name = "col"
        a_col.location = (0, 320)

        m_vc = nodes.new('ShaderNodeMix')
        m_vc.data_type = 'RGBA'
        m_vc.blend_type = 'MULTIPLY'
        m_vc.inputs[0].default_value = 1.0
        m_vc.location = (220, 220)
        links.new(curr_col, m_vc.inputs[6])
        links.new(a_col.outputs['Color'], m_vc.inputs[7])
        curr_col = m_vc.outputs[2]

    alpha_boost = utils.get_float(props, ["alpha_boost"], 1.0)
    user_alpha = utils.get_float(props, ["useralphascale"], 1.0)
    tot_a_mul = alpha_boost * user_alpha
    if abs(tot_a_mul - 1.0) > 1e-4:
        m_ab = nodes.new('ShaderNodeMath')
        m_ab.operation = 'MULTIPLY'
        m_ab.use_clamp = True
        m_ab.inputs[1].default_value = tot_a_mul
        m_ab.location = (220, -120)
        links.new(curr_alp, m_ab.inputs[0])
        curr_alp = m_ab.outputs[0]

    utils.build_unlit_output(nodes, links, curr_col, curr_alp, mode_flags, location=(520, 140))
    return mat


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    return build_p1_particle_common(
        mat, props, root_path,
        shader_name="p1_particle_unlit",
        blend_mode=blend_mode,
        unpack_gz=unpack_gz,
        keep_unpacked=keep_unpacked,
    )

