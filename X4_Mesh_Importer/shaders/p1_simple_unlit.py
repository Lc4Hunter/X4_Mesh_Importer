from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_simple_unlit"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode, default_opaque=True, prefer_hashed=False)

    tiling = utils.get_tiling(props, "diffuse", 1.0)
    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=tiling,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-600, 150), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (1.0, 1.0, 1.0, 1.0))
    emissive_val = utils.get_color(props, ["color_emissive"], (1.0, 1.0, 1.0, 1.0))
    diff_str = utils.get_float(props, ['diffusestr'], 1.0)
    user_alpha_scale = utils.get_float(props, ['useralphascale'], 1.0)

    combined_tint = (
        diff_col[0] * emissive_val[0] * diff_str * user_alpha_scale,
        diff_col[1] * emissive_val[1] * diff_str * user_alpha_scale,
        diff_col[2] * emissive_val[2] * diff_str * user_alpha_scale,
        1.0
    )
    base_alpha_factor = diff_col[3] * emissive_val[3]

    if t_diff:
        m_tint = nodes.new('ShaderNodeMix')
        m_tint.data_type = 'RGBA'
        m_tint.blend_type = 'MULTIPLY'
        m_tint.inputs[0].default_value = 1.0
        m_tint.inputs[7].default_value = combined_tint
        m_tint.location = (-200, 150)
        links.new(t_diff.outputs['Color'], m_tint.inputs[6])
        curr_col = m_tint.outputs[2]

        if abs(base_alpha_factor - 1.0) > 1e-4:
            m_alp = nodes.new('ShaderNodeMath')
            m_alp.operation = 'MULTIPLY'
            m_alp.use_clamp = True
            m_alp.inputs[1].default_value = base_alpha_factor
            m_alp.location = (-200, -100)
            links.new(t_diff.outputs['Alpha'], m_alp.inputs[0])
            curr_alp = m_alp.outputs[0]
        else:
            curr_alp = t_diff.outputs['Alpha']
    else:
        fallback_node = nodes.new('ShaderNodeRGB')
        fallback_node.outputs[0].default_value = combined_tint
        fallback_node.location = (-200, 150)
        curr_col = fallback_node.outputs[0]

        fallback_alp = nodes.new('ShaderNodeValue')
        fallback_alp.outputs[0].default_value = base_alpha_factor
        fallback_alp.location = (-200, -100)
        curr_alp = fallback_alp.outputs[0]

    if utils.mat_has_vcol_layer(mat, "col"):
        a_col = nodes.new('ShaderNodeAttribute')
        a_col.attribute_name = "col"
        a_col.location = (-200, -250)

        m_vcol = nodes.new('ShaderNodeMix')
        m_vcol.data_type = 'RGBA'
        m_vcol.blend_type = 'MULTIPLY'
        m_vcol.inputs[0].default_value = 1.0
        m_vcol.location = (100, 150)
        links.new(curr_col, m_vcol.inputs[6])
        links.new(a_col.outputs['Color'], m_vcol.inputs[7])
        curr_col = m_vcol.outputs[2]

    utils.build_unlit_output(nodes, links, curr_col, curr_alp, mode_flags, location=(450, 100))
    return mat
