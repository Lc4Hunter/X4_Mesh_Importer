from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ALPHA8", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "xu_blackhole"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ALPHA8", default_opaque=False, prefer_hashed=False)

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (1350, 0)

    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (950, 0)
    node_bsdf.inputs['Roughness'].default_value = 0.7

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-900, 350), mat=mat
    )
    t_mask = utils.add_tex(
        nodes, links, props, root_path, "mask_map",
        is_data=False, tiling=utils.get_tiling(props, "mask", 1.0),
        uv_name="uv2", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-900, 30), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-400, -420), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (0.04, 0.03, 0.06, 1.0))
    diff_str = utils.get_float(props, ["diffusestr"], 1.0)

    if t_diff:
        curr_col = t_diff.outputs['Color']
        curr_alp = t_diff.outputs['Alpha']
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_col
        rgb_n.location = (-550, 350)
        curr_col = rgb_n.outputs[0]

        val_a = nodes.new('ShaderNodeValue')
        val_a.outputs[0].default_value = diff_col[3]
        val_a.location = (-550, 180)
        curr_alp = val_a.outputs[0]

    if t_mask:
        m_msk = nodes.new('ShaderNodeMix')
        m_msk.data_type = 'RGBA'
        m_msk.blend_type = 'MULTIPLY'
        m_msk.inputs[0].default_value = 1.0
        m_msk.location = (-500, 220)
        links.new(curr_col, m_msk.inputs[6])
        links.new(t_mask.outputs['Color'], m_msk.inputs[7])
        curr_col = m_msk.outputs[2]

        m_amsk = nodes.new('ShaderNodeMath')
        m_amsk.operation = 'MULTIPLY'
        m_amsk.use_clamp = True
        m_amsk.location = (-500, -50)
        links.new(curr_alp, m_amsk.inputs[0])
        links.new(t_mask.outputs['Alpha'], m_amsk.inputs[1])
        curr_alp = m_amsk.outputs[0]

        sep_b = nodes.new('ShaderNodeSeparateColor')
        sep_b.location = (-500, -220)
        links.new(t_mask.outputs['Color'], sep_b.inputs['Color'])

        sub_2 = nodes.new('ShaderNodeMath')
        sub_2.operation = 'SUBTRACT'
        sub_2.inputs[0].default_value = 2.0
        sub_2.location = (-320, -220)
        links.new(sep_b.outputs['Blue'], sub_2.inputs[1])

        pow_2 = nodes.new('ShaderNodeMath')
        pow_2.operation = 'POWER'
        pow_2.inputs[1].default_value = 2.0
        pow_2.location = (-140, -220)
        links.new(sub_2.outputs[0], pow_2.inputs[0])

        m_boost = nodes.new('ShaderNodeMix')
        m_boost.data_type = 'RGBA'
        m_boost.blend_type = 'MULTIPLY'
        m_boost.inputs[0].default_value = 1.0
        m_boost.location = (80, 220)
        links.new(curr_col, m_boost.inputs[6])
        links.new(pow_2.outputs[0], m_boost.inputs[7])
        curr_col = m_boost.outputs[2]

    if abs(diff_str - 1.0) > 1e-4:
        m_str = nodes.new('ShaderNodeMix')
        m_str.data_type = 'RGBA'
        m_str.blend_type = 'MULTIPLY'
        m_str.inputs[0].default_value = 1.0
        m_str.inputs[7].default_value = (diff_str, diff_str, diff_str, 1.0)
        m_str.location = (300, 220)
        links.new(curr_col, m_str.inputs[6])
        curr_col = m_str.outputs[2]

    normal_out = utils.build_normal_map(
        nodes, links, t_norm, norm_str=utils.get_float(props, ["normalstr"], 1.0), location=(250, -420)
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    links.new(curr_col, node_bsdf.inputs['Base Color'])
    utils.link_emission(links, node_bsdf, curr_col, strength=0.35)
    if mode_flags["is_alpha"] or mode_flags["is_additive"]:
        links.new(curr_alp, node_bsdf.inputs['Alpha'])

    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
