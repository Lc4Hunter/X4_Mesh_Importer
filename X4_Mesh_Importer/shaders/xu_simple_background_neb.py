from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "xu_simple_background_neb"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ADDITIVE", default_opaque=False, prefer_hashed=False)

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1000, 350), mat=mat
    )
    t_det1 = utils.add_tex(
        nodes, links, props, root_path, "diffuse_detail_map",
        is_data=False, tiling=(-8.0, -8.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1000, 50), mat=mat
    )
    t_det2 = utils.add_tex(
        nodes, links, props, root_path, "diffuse_detail_map",
        is_data=False, tiling=(19.0, 19.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1000, -250), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (0.3, 0.35, 0.5, 1.0))
    diff_str = utils.get_float(props, ["diffusestr"], 1.0)

    if t_diff:
        curr_col = t_diff.outputs['Color']
        curr_alp = t_diff.outputs['Alpha']
        if t_det1 and t_det2:
            m_davg = nodes.new('ShaderNodeMix')
            m_davg.data_type = 'RGBA'
            m_davg.blend_type = 'MIX'
            m_davg.inputs[0].default_value = 0.5
            m_davg.location = (-620, -80)
            links.new(t_det1.outputs['Color'], m_davg.inputs[6])
            links.new(t_det2.outputs['Color'], m_davg.inputs[7])

            m_dmul = nodes.new('ShaderNodeMix')
            m_dmul.data_type = 'RGBA'
            m_dmul.blend_type = 'MULTIPLY'
            m_dmul.inputs[0].default_value = 1.0
            m_dmul.location = (-400, 120)
            links.new(curr_col, m_dmul.inputs[6])
            links.new(m_davg.outputs[2], m_dmul.inputs[7])

            m_comb = nodes.new('ShaderNodeMix')
            m_comb.data_type = 'RGBA'
            m_comb.blend_type = 'MIX'
            m_comb.inputs[0].default_value = 2.0 / 3.0
            m_comb.location = (-180, 250)
            links.new(curr_col, m_comb.inputs[6])
            links.new(m_dmul.outputs[2], m_comb.inputs[7])
            curr_col = m_comb.outputs[2]
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_col
        rgb_n.location = (-400, 250)
        curr_col = rgb_n.outputs[0]

        val_a = nodes.new('ShaderNodeValue')
        val_a.outputs[0].default_value = diff_col[3]
        val_a.location = (-400, 60)
        curr_alp = val_a.outputs[0]

    if abs(diff_str - 1.0) > 1e-4:
        m_s = nodes.new('ShaderNodeMix')
        m_s.data_type = 'RGBA'
        m_s.blend_type = 'MULTIPLY'
        m_s.inputs[0].default_value = 1.0
        m_s.inputs[7].default_value = (diff_str, diff_str, diff_str, 1.0)
        m_s.location = (60, 250)
        links.new(curr_col, m_s.inputs[6])
        curr_col = m_s.outputs[2]

    utils.build_unlit_output(nodes, links, curr_col, curr_alp, mode_flags, location=(350, 150))
    return mat
