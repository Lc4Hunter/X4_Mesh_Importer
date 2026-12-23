from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "xu_simple_map"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ADDITIVE", default_opaque=False, prefer_hashed=False)

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-700, 220), mat=mat
    )
    t_alpha = utils.add_tex(
        nodes, links, props, root_path, ["alpha_map", "alpha1_map"],
        is_data=True, tiling=utils.get_tiling(props, "alpha", 1.0),
        uv_name="uv2", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-700, -100), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (1.0, 1.0, 1.0, 1.0))
    emis_col = utils.get_color(props, ["color_emissive"], (1.0, 1.0, 1.0, 1.0))
    diff_str = utils.get_float(props, ["diffusestr"], 1.0) * utils.get_float(props, ["useralphascale"], 1.0)
    tint = (
        diff_col[0] * emis_col[0] * diff_str,
        diff_col[1] * emis_col[1] * diff_str,
        diff_col[2] * emis_col[2] * diff_str,
        1.0,
    )

    if t_diff:
        m_t = nodes.new('ShaderNodeMix')
        m_t.data_type = 'RGBA'
        m_t.blend_type = 'MULTIPLY'
        m_t.inputs[0].default_value = 1.0
        m_t.inputs[7].default_value = tint
        m_t.location = (-320, 220)
        links.new(t_diff.outputs['Color'], m_t.inputs[6])
        curr_col = m_t.outputs[2]
        curr_alp = t_diff.outputs['Alpha']
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = tint
        rgb_n.location = (-320, 220)
        curr_col = rgb_n.outputs[0]

        val_a = nodes.new('ShaderNodeValue')
        val_a.outputs[0].default_value = diff_col[3]
        val_a.location = (-320, 40)
        curr_alp = val_a.outputs[0]

    if t_alpha:
        sep_g = nodes.new('ShaderNodeSeparateColor')
        sep_g.location = (-360, -100)
        links.new(t_alpha.outputs['Color'], sep_g.inputs['Color'])

        m_a = nodes.new('ShaderNodeMath')
        m_a.operation = 'MULTIPLY'
        m_a.use_clamp = True
        m_a.inputs[1].default_value = utils.get_float(props, ["alphastr", "alpha1str"], 1.0)
        m_a.location = (-160, -100)
        links.new(sep_g.outputs['Green'], m_a.inputs[0])

        m_comb = nodes.new('ShaderNodeMath')
        m_comb.operation = 'MULTIPLY'
        m_comb.use_clamp = True
        m_comb.location = (40, -60)
        links.new(curr_alp, m_comb.inputs[0])
        links.new(m_a.outputs[0], m_comb.inputs[1])
        curr_alp = m_comb.outputs[0]

    if utils.mat_has_vcol_layer(mat, "col"):
        a_col = nodes.new('ShaderNodeAttribute')
        a_col.attribute_name = "col"
        a_col.location = (-120, 380)

        m_vc = nodes.new('ShaderNodeMix')
        m_vc.data_type = 'RGBA'
        m_vc.blend_type = 'MULTIPLY'
        m_vc.inputs[0].default_value = 1.0
        m_vc.location = (80, 220)
        links.new(curr_col, m_vc.inputs[6])
        links.new(a_col.outputs['Color'], m_vc.inputs[7])
        curr_col = m_vc.outputs[2]

    utils.build_unlit_output(nodes, links, curr_col, curr_alp, mode_flags, location=(340, 140))
    return mat
