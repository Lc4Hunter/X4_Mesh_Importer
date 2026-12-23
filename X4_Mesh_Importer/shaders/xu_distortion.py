from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="DISTORTION", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "xu_distortion"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mat.blend_method = 'BLEND'
    mat.shadow_method = 'NONE'
    try:
        mat.use_screen_refraction = True
    except AttributeError:
        pass

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (1600, 0)

    node_trans = nodes.new('ShaderNodeBsdfTransparent')
    node_trans.location = (1000, 150)

    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (1000, -150)
    node_bsdf.inputs['Base Color'].default_value = (1.0, 1.0, 1.0, 1.0)
    node_bsdf.inputs['Roughness'].default_value = 0.0

    if 'Transmission Weight' in node_bsdf.inputs:
        node_bsdf.inputs['Transmission Weight'].default_value = 1.0
    elif 'Transmission' in node_bsdf.inputs:
        node_bsdf.inputs['Transmission'].default_value = 1.0

    m_str = utils.get_float(props, ['mat_strength'], 2.0)
    ior_val = max(1.01, 1.0 + (abs(m_str) * 0.08))
    node_bsdf.inputs['IOR'].default_value = ior_val

    node_mix = nodes.new('ShaderNodeMixShader')
    node_mix.location = (1350, 0)
    links.new(node_trans.outputs[0], node_mix.inputs[1])
    links.new(node_bsdf.outputs[0], node_mix.inputs[2])
    links.new(node_mix.outputs[0], node_out.inputs['Surface'])

    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-400, -350), mat=mat
    )
    t_mask = utils.add_tex(
        nodes, links, props, root_path, "mask_map",
        is_data=True, tiling=utils.get_tiling(props, "mask", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-400, 150), mat=mat
    )

    n_str = utils.get_float(props, ['normalstr'], 1.0)
    normal_out = utils.build_normal_map(
        nodes, links, t_norm, norm_str=n_str * min(2.0, abs(m_str)), location=(50, -350)
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    mask_str = utils.get_float(props, ['maskstr'], 1.0)
    user_alpha = utils.get_float(props, ['useralphascale'], 1.0)
    total_mask_str = min(1.0, max(0.0, mask_str * user_alpha))

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (0, 350)

    sep_vcol = nodes.new('ShaderNodeSeparateColor')
    sep_vcol.location = (200, 350)
    links.new(a_col.outputs['Color'], sep_vcol.inputs['Color'])

    math_vcol = nodes.new('ShaderNodeMath')
    math_vcol.operation = 'MULTIPLY'
    math_vcol.use_clamp = True
    math_vcol.inputs[1].default_value = total_mask_str
    math_vcol.location = (400, 350)
    links.new(sep_vcol.outputs['Red'], math_vcol.inputs[0])
    fac_sock = math_vcol.outputs[0]

    if t_mask:
        sep_col = nodes.new('ShaderNodeSeparateColor')
        sep_col.location = (200, 150)
        links.new(t_mask.outputs['Color'], sep_col.inputs['Color'])

        math_mask = nodes.new('ShaderNodeMath')
        math_mask.operation = 'MULTIPLY'
        math_mask.use_clamp = True
        math_mask.location = (600, 200)
        links.new(sep_col.outputs['Red'], math_mask.inputs[0])
        links.new(fac_sock, math_mask.inputs[1])
        fac_sock = math_mask.outputs[0]

    links.new(fac_sock, node_mix.inputs[0])
    return mat
