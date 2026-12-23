from . import x4_shader_utils as utils


def build_surface_layered_common(
    mat,
    props,
    root_path,
    shader_name="xu_surface_layered",
    blend_mode="NONE",
    is_unlit=False,
    unpack_gz=False,
    keep_unpacked=True,
):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = shader_name
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode, default_opaque=True, prefer_hashed=not is_unlit)

    t_d1 = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1150, 420), mat=mat
    )
    t_d2 = utils.add_tex(
        nodes, links, props, root_path, "diffuse2_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse2", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1150, 140), mat=mat
    )
    t_d3 = utils.add_tex(
        nodes, links, props, root_path, "diffuse3_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse3", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1150, -140), mat=mat
    )

    has_blend_vcol = utils.mat_has_vcol_layer(mat, "blend")
    w_socks = [None, None, None]
    if has_blend_vcol:
        a_bl = nodes.new('ShaderNodeAttribute')
        a_bl.attribute_name = "blend"
        a_bl.location = (-1150, 700)
        sep_bl = nodes.new('ShaderNodeSeparateColor')
        sep_bl.location = (-950, 700)
        links.new(a_bl.outputs['Color'], sep_bl.inputs['Color'])
        w_socks = [sep_bl.outputs['Red'], sep_bl.outputs['Green'], sep_bl.outputs['Blue']]

    present_diffs = [(idx, t_n, sk) for idx, (t_n, sk) in enumerate(((t_d1, "diffusestr"), (t_d2, "diffuse2str"), (t_d3, "diffuse3str"))) if t_n is not None]
    default_w = (1.0 / len(present_diffs)) if present_diffs else 1.0

    curr_col = None
    for idx, t_n, sk in present_diffs:
        l_str = utils.get_float(props, [sk], 1.0)
        if w_socks[idx] is not None:
            mul_w = nodes.new('ShaderNodeMath')
            mul_w.operation = 'MULTIPLY'
            mul_w.inputs[1].default_value = l_str
            mul_w.location = (-750, 500 - idx * 240)
            links.new(w_socks[idx], mul_w.inputs[0])
            fac_sock = mul_w.outputs[0]
        else:
            v_w = nodes.new('ShaderNodeValue')
            v_w.outputs[0].default_value = l_str * default_w
            v_w.location = (-750, 500 - idx * 240)
            fac_sock = v_w.outputs[0]

        m_sc = nodes.new('ShaderNodeMix')
        m_sc.data_type = 'RGBA'
        m_sc.blend_type = 'MULTIPLY'
        m_sc.inputs[0].default_value = 1.0
        m_sc.location = (-550, 420 - idx * 240)
        links.new(t_n.outputs['Color'], m_sc.inputs[6])
        links.new(fac_sock, m_sc.inputs[7])

        if curr_col is None:
            curr_col = m_sc.outputs[2]
        else:
            m_add = nodes.new('ShaderNodeMix')
            m_add.data_type = 'RGBA'
            m_add.blend_type = 'ADD'
            m_add.clamp_result = True
            m_add.inputs[0].default_value = 1.0
            m_add.location = (-280 + idx * 120, 320 - idx * 100)
            links.new(curr_col, m_add.inputs[6])
            links.new(m_sc.outputs[2], m_add.inputs[7])
            curr_col = m_add.outputs[2]

    if curr_col is None:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = utils.get_color(props, ["diffuse_color"], (0.5, 0.5, 0.5, 1.0))
        rgb_n.location = (-550, 300)
        curr_col = rgb_n.outputs[0]

    if utils.mat_has_vcol_layer(mat, "col"):
        a_col = nodes.new('ShaderNodeAttribute')
        a_col.attribute_name = "col"
        a_col.location = (-100, 0)

        m_vc = nodes.new('ShaderNodeMix')
        m_vc.data_type = 'RGBA'
        m_vc.blend_type = 'OVERLAY' if not is_unlit else 'MULTIPLY'
        m_vc.inputs[0].default_value = 0.5 if not is_unlit else 1.0
        m_vc.location = (140, 250)
        links.new(curr_col, m_vc.inputs[6])
        links.new(a_col.outputs['Color'], m_vc.inputs[7])
        curr_col = m_vc.outputs[2]

    if is_unlit:
        val_a = nodes.new('ShaderNodeValue')
        val_a.outputs[0].default_value = 1.0
        val_a.location = (140, 60)
        utils.build_unlit_output(nodes, links, curr_col, val_a.outputs[0], mode_flags, location=(450, 180))
        return mat

    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-400, -520), mat=mat
    )
    t_norm2 = utils.add_tex(
        nodes, links, props, root_path, "normal2_map",
        is_data=True, tiling=utils.get_tiling(props, "normal2", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-400, -800), mat=mat
    )

    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (650, 150)
    node_bsdf.inputs['Roughness'].default_value = 0.72
    links.new(curr_col, node_bsdf.inputs['Base Color'])

    normal_out = utils.build_normal_map(
        nodes, links, t_norm, norm_str=utils.get_float(props, ["normalstr"], 1.0),
        t_norm_det=t_norm2, norm_det_str=utils.get_float(props, ["normal2str"], 0.5),
        location=(180, -550),
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (980, 150)
    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    return build_surface_layered_common(
        mat, props, root_path,
        shader_name="xu_surface_layered",
        blend_mode=blend_mode,
        is_unlit=False,
        unpack_gz=unpack_gz,
        keep_unpacked=keep_unpacked,
    )
