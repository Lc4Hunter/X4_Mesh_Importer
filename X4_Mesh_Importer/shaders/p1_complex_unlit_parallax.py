from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_complex_unlit_parallax"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode, default_opaque=True, prefer_hashed=False)

    off_x = utils.get_float(props, ["offset_x"], 0.05)
    off_y = utils.get_float(props, ["offset_y"], 0.05)

    geo = nodes.new('ShaderNodeNewGeometry')
    geo.location = (-2100, 200)

    vtrans = nodes.new('ShaderNodeVectorTransform')
    vtrans.vector_type = 'NORMAL'
    vtrans.convert_from = 'WORLD'
    vtrans.convert_to = 'CAMERA'
    vtrans.location = (-1900, 200)
    links.new(geo.outputs['Normal'], vtrans.inputs['Vector'])

    uv_base = nodes.new('ShaderNodeTexCoord')
    uv_base.location = (-1900, 480)

    mul_pos = nodes.new('ShaderNodeVectorMath')
    mul_pos.operation = 'MULTIPLY'
    mul_pos.inputs[1].default_value = (off_x, off_y, 0.0)
    mul_pos.location = (-1680, 320)
    links.new(vtrans.outputs['Vector'], mul_pos.inputs[0])

    uv_plus = nodes.new('ShaderNodeVectorMath')
    uv_plus.operation = 'ADD'
    uv_plus.location = (-1480, 450)
    links.new(uv_base.outputs['UV'], uv_plus.inputs[0])
    links.new(mul_pos.outputs['Vector'], uv_plus.inputs[1])

    uv_minus = nodes.new('ShaderNodeVectorMath')
    uv_minus.operation = 'SUBTRACT'
    uv_minus.location = (-1480, -150)
    links.new(uv_base.outputs['UV'], uv_minus.inputs[0])
    links.new(mul_pos.outputs['Vector'], uv_minus.inputs[1])

    t_diff1 = utils.add_tex(
        nodes, links, props, root_path, ["diffuse_map", "diffuse1_map"],
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_socket=uv_plus.outputs['Vector'],
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1150, 450), mat=mat
    )
    t_diff2 = utils.add_tex(
        nodes, links, props, root_path, "diffuse2_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse2", 1.0),
        uv_socket=uv_base.outputs['UV'],
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1150, 150), mat=mat
    )
    t_diff3 = utils.add_tex(
        nodes, links, props, root_path, "diffuse3_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse3", 1.0),
        uv_socket=uv_minus.outputs['Vector'],
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1150, -150), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (1.0, 1.0, 1.0, 1.0))
    if t_diff1:
        d1_str = utils.get_float(props, ["diffusestr", "diffuse1str"], 1.0)
        m1 = nodes.new('ShaderNodeMix')
        m1.data_type = 'RGBA'
        m1.blend_type = 'MULTIPLY'
        m1.inputs[0].default_value = 1.0
        m1.inputs[7].default_value = (d1_str, d1_str, d1_str, 1.0)
        m1.location = (-800, 450)
        links.new(t_diff1.outputs['Color'], m1.inputs[6])
        curr_col = m1.outputs[2]
        curr_alp = t_diff1.outputs['Alpha']
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_col
        rgb_n.location = (-800, 450)
        curr_col = rgb_n.outputs[0]

        val_a = nodes.new('ShaderNodeValue')
        val_a.outputs[0].default_value = diff_col[3]
        val_a.location = (-800, 260)
        curr_alp = val_a.outputs[0]

    for idx, (t_layer, str_key) in enumerate(((t_diff2, "diffuse2str"), (t_diff3, "diffuse3str"))):
        if t_layer is not None:
            l_str = utils.get_float(props, [str_key], 1.0)
            m_str = nodes.new('ShaderNodeMix')
            m_str.data_type = 'RGBA'
            m_str.blend_type = 'MULTIPLY'
            m_str.inputs[0].default_value = 1.0
            m_str.inputs[7].default_value = (l_str, l_str, l_str, 1.0)
            m_str.location = (-750 + idx * 350, 120 - idx * 240)
            links.new(t_layer.outputs['Color'], m_str.inputs[6])

            m_alp = nodes.new('ShaderNodeMath')
            m_alp.operation = 'MULTIPLY'
            m_alp.use_clamp = True
            m_alp.inputs[1].default_value = l_str
            m_alp.location = (-750 + idx * 350, -40 - idx * 240)
            links.new(t_layer.outputs['Alpha'], m_alp.inputs[0])

            m_over = nodes.new('ShaderNodeMix')
            m_over.data_type = 'RGBA'
            m_over.blend_type = 'MIX'
            m_over.location = (-520 + idx * 350, 250 - idx * 140)
            links.new(m_alp.outputs[0], m_over.inputs[0])
            links.new(curr_col, m_over.inputs[6])
            links.new(m_str.outputs[2], m_over.inputs[7])
            curr_col = m_over.outputs[2]

    if utils.mat_has_vcol_layer(mat, "col"):
        a_col = nodes.new('ShaderNodeAttribute')
        a_col.attribute_name = "col"
        a_col.location = (-120, -100)

        m_vcol = nodes.new('ShaderNodeMix')
        m_vcol.data_type = 'RGBA'
        m_vcol.blend_type = 'MULTIPLY'
        m_vcol.inputs[0].default_value = 1.0
        m_vcol.location = (80, 200)
        links.new(curr_col, m_vcol.inputs[6])
        links.new(a_col.outputs['Color'], m_vcol.inputs[7])
        curr_col = m_vcol.outputs[2]

    emis_col = utils.get_color(props, ["color_emissive"], (1.0, 1.0, 1.0, 1.0))
    if emis_col[:3] != (1.0, 1.0, 1.0):
        m_emis = nodes.new('ShaderNodeMix')
        m_emis.data_type = 'RGBA'
        m_emis.blend_type = 'MULTIPLY'
        m_emis.inputs[0].default_value = 1.0
        m_emis.inputs[7].default_value = emis_col
        m_emis.location = (280, 200)
        links.new(curr_col, m_emis.inputs[6])
        curr_col = m_emis.outputs[2]

    b_shift = utils.get_float(props, ['base_brightness_shift'], 1.0)
    c_shift = utils.get_float(props, ['base_contrast_shift'], 1.0)
    s_shift = utils.get_float(props, ['base_saturation_shift'], 1.0)
    h_shift = utils.get_float(props, ['base_hue_shift'], 0.0)
    curr_col = utils.apply_color_matrix_nodes(
        nodes, links, curr_col,
        brightness=b_shift, contrast=c_shift, saturation=s_shift, hue=h_shift,
        location=(500, 200)
    )

    utils.build_unlit_output(nodes, links, curr_col, curr_alp, mode_flags, location=(900, 150))
    return mat

