from . import x4_shader_utils as utils


def build_xu_ui_common(
    mat,
    props,
    root_path,
    shader_name="xu_ui_unlit",
    blend_mode="ALPHA8",
    is_sdf=False,
    unpack_gz=False,
    keep_unpacked=True,
):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = shader_name
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    eff_bm = "ALPHA8" if "ANARK" in (blend_mode or "").upper() else (blend_mode or "ALPHA8")
    mode_flags = utils.setup_blend_mode(mat, eff_bm, default_opaque=False, prefer_hashed=False)
    mat.use_backface_culling = False

    t_d1 = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=is_sdf, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-750, 260), mat=mat
    )
    t_d2 = utils.add_tex(
        nodes, links, props, root_path, "diffuse2_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse2", 1.0),
        uv_name="uv2", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-750, -60), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color", "color_emissive"], (1.0, 1.0, 1.0, 1.0))

    if t_d1 is not None:
        if is_sdf:
            rgb_n = nodes.new('ShaderNodeRGB')
            rgb_n.outputs[0].default_value = diff_col
            rgb_n.location = (-400, 280)
            curr_col = rgb_n.outputs[0]

            ramp = nodes.new('ShaderNodeValToRGB')
            ramp.location = (-400, 40)
            ramp.color_ramp.elements[0].position = 0.45
            ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
            ramp.color_ramp.elements[1].position = 0.55
            ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
            links.new(t_d1.outputs['Alpha'], ramp.inputs['Fac'])

            sep_sdf = nodes.new('ShaderNodeSeparateColor')
            sep_sdf.location = (-120, 40)
            links.new(ramp.outputs['Color'], sep_sdf.inputs['Color'])
            curr_alp = sep_sdf.outputs['Red']
        else:
            curr_col = t_d1.outputs['Color']
            curr_alp = t_d1.outputs['Alpha']
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_col
        rgb_n.location = (-400, 260)
        curr_col = rgb_n.outputs[0]

        val_a = nodes.new('ShaderNodeValue')
        val_a.outputs[0].default_value = diff_col[3]
        val_a.location = (-400, 60)
        curr_alp = val_a.outputs[0]

    if t_d2 is not None and not is_sdf:
        m_d2 = nodes.new('ShaderNodeMix')
        m_d2.data_type = 'RGBA'
        m_d2.blend_type = 'MULTIPLY'
        m_d2.inputs[0].default_value = 1.0
        m_d2.location = (-120, 220)
        links.new(curr_col, m_d2.inputs[6])
        links.new(t_d2.outputs['Color'], m_d2.inputs[7])
        curr_col = m_d2.outputs[2]

    if utils.mat_has_vcol_layer(mat, "col"):
        a_col = nodes.new('ShaderNodeAttribute')
        a_col.attribute_name = "col"
        a_col.location = (-120, -140)

        m_vc = nodes.new('ShaderNodeMix')
        m_vc.data_type = 'RGBA'
        m_vc.blend_type = 'MULTIPLY'
        m_vc.inputs[0].default_value = 1.0
        m_vc.location = (100, 220)
        links.new(curr_col, m_vc.inputs[6])
        links.new(a_col.outputs['Color'], m_vc.inputs[7])
        curr_col = m_vc.outputs[2]

    utils.build_unlit_output(nodes, links, curr_col, curr_alp, mode_flags, location=(360, 140))
    return mat


def build_shader(mat, props, root_path, blend_mode="ALPHA8_ANARK", unpack_gz=False, keep_unpacked=True, **kwargs):
    return build_xu_ui_common(
        mat, props, root_path,
        shader_name="xu_ui_unlit",
        blend_mode=blend_mode,
        is_sdf=False,
        unpack_gz=unpack_gz,
        keep_unpacked=keep_unpacked,
    )
