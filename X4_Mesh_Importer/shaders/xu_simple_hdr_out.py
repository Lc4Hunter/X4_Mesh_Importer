from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "xu_simple_hdr_out"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ADDITIVE", default_opaque=True, prefer_hashed=False)

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-600, 150), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (1.0, 1.0, 1.0, 1.0))
    diff_str = utils.get_float(props, ["diffusestr"], 1.0)
    user_alpha = utils.get_float(props, ["useralphascale"], 1.0)

    if t_diff:
        scale_rgb = diff_str * user_alpha
        m_str = nodes.new('ShaderNodeMix')
        m_str.data_type = 'RGBA'
        m_str.blend_type = 'MULTIPLY'
        m_str.inputs[0].default_value = 1.0
        m_str.inputs[7].default_value = (scale_rgb, scale_rgb, scale_rgb, 1.0)
        m_str.location = (-250, 150)
        links.new(t_diff.outputs['Color'], m_str.inputs[6])
        curr_col = m_str.outputs[2]

        m_alp = nodes.new('ShaderNodeMath')
        m_alp.operation = 'MULTIPLY'
        m_alp.use_clamp = True
        m_alp.inputs[1].default_value = diff_str
        m_alp.location = (-250, -80)
        links.new(t_diff.outputs['Alpha'], m_alp.inputs[0])
        curr_alp = m_alp.outputs[0]
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = (
            diff_col[0] * user_alpha,
            diff_col[1] * user_alpha,
            diff_col[2] * user_alpha,
            1.0
        )
        rgb_n.location = (-250, 150)
        curr_col = rgb_n.outputs[0]

        val_a = nodes.new('ShaderNodeValue')
        val_a.outputs[0].default_value = diff_col[3]
        val_a.location = (-250, -80)
        curr_alp = val_a.outputs[0]

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-250, -250)

    m_vcol = nodes.new('ShaderNodeMix')
    m_vcol.data_type = 'RGBA'
    m_vcol.blend_type = 'MULTIPLY'
    m_vcol.inputs[0].default_value = 1.0
    m_vcol.location = (50, 150)
    links.new(curr_col, m_vcol.inputs[6])
    links.new(a_col.outputs['Color'], m_vcol.inputs[7])
    curr_col = m_vcol.outputs[2]

    utils.build_unlit_output(nodes, links, curr_col, curr_alp, mode_flags, location=(400, 100))
    return mat
