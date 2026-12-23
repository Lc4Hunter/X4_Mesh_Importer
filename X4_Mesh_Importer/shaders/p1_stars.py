from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_stars"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ADDITIVE", default_opaque=True, prefer_hashed=False)
    mat.use_backface_culling = False

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-800, 200), mat=mat
    )
    t_diff2 = None
    if utils.get_prop(props, "diffuse2_map", ""):
        uv2_tiling = utils.get_tiling(props, "diffuse2", 1.0)
        uv2_node = nodes.new('ShaderNodeUVMap')
        uv2_node.uv_map = "uv2"
        uv2_node.location = (-1380, -150)

        uv2_len = nodes.new('ShaderNodeVectorMath')
        uv2_len.operation = 'LENGTH'
        uv2_len.location = (-1200, -260)
        links.new(uv2_node.outputs['UV'], uv2_len.inputs[0])

        uv2_missing = nodes.new('ShaderNodeMath')
        uv2_missing.operation = 'LESS_THAN'
        uv2_missing.inputs[1].default_value = 1e-6
        uv2_missing.location = (-1040, -260)
        links.new(uv2_len.outputs['Value'], uv2_missing.inputs[0])

        uv2_safe = nodes.new('ShaderNodeMix')
        uv2_safe.data_type = 'VECTOR'
        uv2_safe.location = (-980, -130)
        uv2_safe.inputs[5].default_value = (0.002, 0.998, 0.0)
        links.new(uv2_missing.outputs[0], uv2_safe.inputs[0])
        links.new(uv2_node.outputs['UV'], uv2_safe.inputs[4])

        t_diff2 = utils.add_tex(
            nodes, links, props, root_path, "diffuse2_map",
            is_data=False, tiling=uv2_tiling,
            uv_name="uv2", uv_socket=uv2_safe.outputs[1],
            unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-760, -150), mat=mat
        )

    emis_col = utils.get_color(props, ["color_emissive"], (1.0, 1.0, 1.0, 1.0))
    diff_str = utils.get_float(props, ["diffusestr"], 1.0)
    diff2_str = utils.get_float(props, ["diffuse2str"], 1.0)

    if t_diff:
        m_d1 = nodes.new('ShaderNodeMix')
        m_d1.data_type = 'RGBA'
        m_d1.blend_type = 'MULTIPLY'
        m_d1.inputs[0].default_value = 1.0
        m_d1.inputs[7].default_value = (diff_str, diff_str, diff_str, 1.0)
        m_d1.location = (-400, 200)
        links.new(t_diff.outputs['Color'], m_d1.inputs[6])
        curr_col = m_d1.outputs[2]

        m_a1 = nodes.new('ShaderNodeMath')
        m_a1.operation = 'MULTIPLY'
        m_a1.use_clamp = True
        m_a1.inputs[1].default_value = diff_str
        m_a1.location = (-400, 20)
        links.new(t_diff.outputs['Alpha'], m_a1.inputs[0])
        curr_alp = m_a1.outputs[0]
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = emis_col
        rgb_n.location = (-400, 200)
        curr_col = rgb_n.outputs[0]

        val_a = nodes.new('ShaderNodeValue')
        val_a.outputs[0].default_value = 1.0
        val_a.location = (-400, 20)
        curr_alp = val_a.outputs[0]

    if t_diff2:
        m_d2_str = nodes.new('ShaderNodeMix')
        m_d2_str.data_type = 'RGBA'
        m_d2_str.blend_type = 'MULTIPLY'
        m_d2_str.inputs[0].default_value = 1.0
        m_d2_str.inputs[7].default_value = (diff2_str, diff2_str, diff2_str, 1.0)
        m_d2_str.location = (-400, -150)
        links.new(t_diff2.outputs['Color'], m_d2_str.inputs[6])

        m_d2 = nodes.new('ShaderNodeMix')
        m_d2.data_type = 'RGBA'
        m_d2.blend_type = 'MULTIPLY'
        m_d2.inputs[0].default_value = 1.0
        m_d2.location = (-150, 150)
        links.new(curr_col, m_d2.inputs[6])
        links.new(m_d2_str.outputs[2], m_d2.inputs[7])
        curr_col = m_d2.outputs[2]

        m_a2 = nodes.new('ShaderNodeMath')
        m_a2.operation = 'MULTIPLY'
        m_a2.use_clamp = True
        m_a2.location = (-150, -50)
        links.new(curr_alp, m_a2.inputs[0])
        links.new(t_diff2.outputs['Alpha'], m_a2.inputs[1])
        curr_alp = m_a2.outputs[0]

    if utils.mat_has_vcol_layer(mat, "col"):
        a_col = nodes.new('ShaderNodeAttribute')
        a_col.attribute_name = "col"
        a_col.location = (-100, -250)

        m_col = nodes.new('ShaderNodeMix')
        m_col.data_type = 'RGBA'
        m_col.blend_type = 'MULTIPLY'
        m_col.inputs[0].default_value = 1.0
        m_col.location = (150, 150)
        links.new(curr_col, m_col.inputs[6])
        links.new(a_col.outputs['Color'], m_col.inputs[7])
        curr_col = m_col.outputs[2]

    b_shift = utils.get_float(props, ['base_brightness_shift'], 1.0)
    c_shift = utils.get_float(props, ['base_contrast_shift'], 1.0)
    s_shift = utils.get_float(props, ['base_saturation_shift'], 1.0)
    h_shift = utils.get_float(props, ['base_hue_shift'], 0.0)
    curr_col = utils.apply_color_matrix_nodes(
        nodes, links, curr_col,
        brightness=b_shift, contrast=c_shift, saturation=s_shift, hue=h_shift,
        location=(380, 150)
    )

    utils.build_unlit_output(nodes, links, curr_col, curr_alp, mode_flags, location=(750, 50))
    return mat
