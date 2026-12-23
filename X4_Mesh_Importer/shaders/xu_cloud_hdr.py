from . import x4_shader_utils as utils


def build_xu_cloud_common(
    mat,
    props,
    root_path,
    shader_name="xu_cloud_hdr",
    blend_mode="ALPHA8",
    unpack_gz=False,
    keep_unpacked=True,
):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = shader_name
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ALPHA8", default_opaque=False, prefer_hashed=False)

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (1150, 0)

    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (780, 0)
    node_bsdf.inputs['Roughness'].default_value = 0.85

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-850, 320), mat=mat
    )
    t_mask = utils.add_tex(
        nodes, links, props, root_path, "mask_map",
        is_data=False, tiling=utils.get_tiling(props, "mask", 1.0),
        uv_name="uv2", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-850, 20), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-400, -380), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (0.85, 0.88, 0.92, 0.8))
    diff_str = utils.get_float(props, ["diffusestr"], 1.0) * utils.get_float(props, ["mat_diff_light_str"], 1.0)

    if t_diff and t_mask:
        m_avg = nodes.new('ShaderNodeMix')
        m_avg.data_type = 'RGBA'
        m_avg.blend_type = 'MIX'
        m_avg.inputs[0].default_value = 0.5
        m_avg.location = (-450, 220)
        links.new(t_diff.outputs['Color'], m_avg.inputs[6])
        links.new(t_mask.outputs['Color'], m_avg.inputs[7])
        curr_col = m_avg.outputs[2]

        m_amax = nodes.new('ShaderNodeMath')
        m_amax.operation = 'MAXIMUM'
        m_amax.use_clamp = True
        m_amax.location = (-450, -20)
        links.new(t_diff.outputs['Alpha'], m_amax.inputs[0])
        links.new(t_mask.outputs['Alpha'], m_amax.inputs[1])
        curr_alp = m_amax.outputs[0]
    elif t_diff:
        curr_col = t_diff.outputs['Color']
        curr_alp = t_diff.outputs['Alpha']
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_col
        rgb_n.location = (-450, 220)
        curr_col = rgb_n.outputs[0]

        val_a = nodes.new('ShaderNodeValue')
        val_a.outputs[0].default_value = diff_col[3]
        val_a.location = (-450, 40)
        curr_alp = val_a.outputs[0]

    if abs(diff_str - 1.0) > 1e-4:
        m_s = nodes.new('ShaderNodeMix')
        m_s.data_type = 'RGBA'
        m_s.blend_type = 'MULTIPLY'
        m_s.inputs[0].default_value = 1.0
        m_s.inputs[7].default_value = (diff_str, diff_str, diff_str, 1.0)
        m_s.location = (-150, 220)
        links.new(curr_col, m_s.inputs[6])
        curr_col = m_s.outputs[2]

    normal_out = utils.build_normal_map(
        nodes, links, t_norm, norm_str=utils.get_float(props, ["normalstr"], 1.0), location=(150, -380)
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    links.new(curr_col, node_bsdf.inputs['Base Color'])
    if mode_flags["is_alpha"] or mode_flags["is_additive"]:
        links.new(curr_alp, node_bsdf.inputs['Alpha'])

    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat


def build_shader(mat, props, root_path, blend_mode="ALPHA8", unpack_gz=False, keep_unpacked=True, **kwargs):
    return build_xu_cloud_common(
        mat, props, root_path,
        shader_name="xu_cloud_hdr",
        blend_mode=blend_mode,
        unpack_gz=unpack_gz,
        keep_unpacked=keep_unpacked,
    )
