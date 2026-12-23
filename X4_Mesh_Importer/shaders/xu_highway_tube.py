from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "xu_highway_tube"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ADDITIVE", default_opaque=False, prefer_hashed=False)
    mat.use_backface_culling = False

    d_til = utils.get_tiling(props, "diffuse", 1.0)
    a_til = utils.get_tiling(props, "alpha", 1.0)

    t_d1 = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=d_til, uv_name="uv1",
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-950, 380), mat=mat
    )
    t_d2 = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=(-d_til[0], -d_til[1]), uv_name="uv1",
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-950, 80), mat=mat
    )
    t_a1 = utils.add_tex(
        nodes, links, props, root_path, ["alpha_map", "alpha1_map"],
        is_data=True, tiling=a_til, uv_name="uv2",
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-950, -250), mat=mat
    )
    t_a2 = utils.add_tex(
        nodes, links, props, root_path, ["alpha_map", "alpha1_map"],
        is_data=True, tiling=(-a_til[0], -a_til[1]), uv_name="uv2",
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-950, -550), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (0.3, 0.7, 1.0, 1.0))
    tint_col = utils.get_color(props, ["color_tint", "color_emissive"], (1.0, 1.0, 1.0, 1.0))
    diff_str = utils.get_float(props, ["diffusestr"], 1.0)

    if t_d1 and t_d2:
        m_avg = nodes.new('ShaderNodeMix')
        m_avg.data_type = 'RGBA'
        m_avg.blend_type = 'MIX'
        m_avg.inputs[0].default_value = 0.5
        m_avg.location = (-580, 260)
        links.new(t_d1.outputs['Color'], m_avg.inputs[6])
        links.new(t_d2.outputs['Color'], m_avg.inputs[7])

        m_tint = nodes.new('ShaderNodeMix')
        m_tint.data_type = 'RGBA'
        m_tint.blend_type = 'MULTIPLY'
        m_tint.inputs[0].default_value = 1.0
        m_tint.inputs[7].default_value = (
            tint_col[0] * diff_str,
            tint_col[1] * diff_str,
            tint_col[2] * diff_str,
            1.0,
        )
        m_tint.location = (-340, 260)
        links.new(m_avg.outputs[2], m_tint.inputs[6])
        curr_col = m_tint.outputs[2]
        curr_alp = t_d1.outputs['Alpha']
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = (
            diff_col[0] * tint_col[0] * diff_str,
            diff_col[1] * tint_col[1] * diff_str,
            diff_col[2] * tint_col[2] * diff_str,
            1.0,
        )
        rgb_n.location = (-580, 260)
        curr_col = rgb_n.outputs[0]

        val_a = nodes.new('ShaderNodeValue')
        val_a.outputs[0].default_value = diff_col[3]
        val_a.location = (-580, 60)
        curr_alp = val_a.outputs[0]

    if t_a1 and t_a2:
        sep1 = nodes.new('ShaderNodeSeparateColor')
        sep1.location = (-600, -250)
        links.new(t_a1.outputs['Color'], sep1.inputs['Color'])

        sep2 = nodes.new('ShaderNodeSeparateColor')
        sep2.location = (-600, -550)
        links.new(t_a2.outputs['Color'], sep2.inputs['Color'])

        add_a = nodes.new('ShaderNodeMath')
        add_a.operation = 'ADD'
        add_a.location = (-400, -380)
        links.new(sep1.outputs['Green'], add_a.inputs[0])
        links.new(sep2.outputs['Green'], add_a.inputs[1])

        mul_a = nodes.new('ShaderNodeMath')
        mul_a.operation = 'MULTIPLY'
        mul_a.inputs[1].default_value = 0.5 * utils.get_float(props, ["alphastr", "alpha1str"], 1.0)
        mul_a.location = (-220, -380)
        links.new(add_a.outputs[0], mul_a.inputs[0])

        m_pre = nodes.new('ShaderNodeMix')
        m_pre.data_type = 'RGBA'
        m_pre.blend_type = 'MULTIPLY'
        m_pre.inputs[0].default_value = 1.0
        m_pre.location = (-40, 220)
        links.new(curr_col, m_pre.inputs[6])
        links.new(mul_a.outputs[0], m_pre.inputs[7])
        curr_col = m_pre.outputs[2]

    lw = nodes.new('ShaderNodeLayerWeight')
    lw.location = (-220, -100)

    sub_f = nodes.new('ShaderNodeMath')
    sub_f.operation = 'SUBTRACT'
    sub_f.use_clamp = True
    sub_f.inputs[1].default_value = 0.051
    sub_f.location = (-20, -100)
    links.new(lw.outputs['Facing'], sub_f.inputs[0])

    m_face = nodes.new('ShaderNodeMix')
    m_face.data_type = 'RGBA'
    m_face.blend_type = 'MULTIPLY'
    m_face.inputs[0].default_value = 1.0
    m_face.location = (200, 200)
    links.new(curr_col, m_face.inputs[6])
    links.new(sub_f.outputs[0], m_face.inputs[7])
    curr_col = m_face.outputs[2]

    utils.build_unlit_output(nodes, links, curr_col, curr_alp, mode_flags, location=(520, 140))
    return mat
