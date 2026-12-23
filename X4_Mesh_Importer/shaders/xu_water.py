from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "xu_water"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode, default_opaque=True, prefer_hashed=False)

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (1800, 0)

    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (1400, 0)
    node_bsdf.inputs['IOR'].default_value = 1.333
    node_bsdf.inputs['Roughness'].default_value = 0.08

    uv_c = nodes.new('ShaderNodeTexCoord')
    uv_c.location = (-1500, 250)

    sep_uv = nodes.new('ShaderNodeSeparateXYZ')
    sep_uv.location = (-1300, 50)
    links.new(uv_c.outputs['UV'], sep_uv.inputs['Vector'])

    comb_swap = nodes.new('ShaderNodeCombineXYZ')
    comb_swap.location = (-1120, 50)
    links.new(sep_uv.outputs['Y'], comb_swap.inputs['X'])
    links.new(sep_uv.outputs['X'], comb_swap.inputs['Y'])

    t_diff1 = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_socket=uv_c.outputs['UV'],
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-850, 350), mat=mat
    )
    t_diff2 = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, uv_socket=comb_swap.outputs['Vector'],
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-850, 50), mat=mat
    )
    t_norm1 = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, uv_socket=uv_c.outputs['UV'],
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-400, -450), mat=mat
    )
    t_norm2 = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, uv_socket=comb_swap.outputs['Vector'],
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-400, -750), mat=mat
    )
    t_glow = utils.add_tex(
        nodes, links, props, root_path, "color_glow_map",
        is_data=False, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(500, -250), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (0.08, 0.24, 0.32, 1.0))
    diff_str = utils.get_float(props, ["diffusestr"], 1.0)
    if t_diff1 and t_diff2:
        m_mul = nodes.new('ShaderNodeMix')
        m_mul.data_type = 'RGBA'
        m_mul.blend_type = 'MULTIPLY'
        m_mul.inputs[0].default_value = 1.0
        m_mul.location = (-500, 250)
        links.new(t_diff1.outputs['Color'], m_mul.inputs[6])
        links.new(t_diff2.outputs['Color'], m_mul.inputs[7])

        boost = 3.0 * diff_str
        m_boost = nodes.new('ShaderNodeMix')
        m_boost.data_type = 'RGBA'
        m_boost.blend_type = 'MULTIPLY'
        m_boost.inputs[0].default_value = 1.0
        m_boost.inputs[7].default_value = (boost, boost, boost, 1.0)
        m_boost.location = (-250, 250)
        links.new(m_mul.outputs[2], m_boost.inputs[6])
        curr_col = m_boost.outputs[2]
        if mode_flags["is_alpha"]:
            links.new(t_diff1.outputs['Alpha'], node_bsdf.inputs['Alpha'])
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_col
        rgb_n.location = (-500, 250)
        curr_col = rgb_n.outputs[0]

    glow_sock = utils.build_glow_chain(nodes, links, props, t_glow, is_p2=False, location=(900, -250))
    if glow_sock is not None:
        utils.link_emission(links, node_bsdf, glow_sock, strength=1.0)

    n_str = utils.get_float(props, ["normalstr"], 1.0)
    normal_out = utils.build_normal_map(
        nodes, links, t_norm1, norm_str=n_str,
        t_norm_det=t_norm2, norm_det_str=n_str, location=(400, -550)
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    links.new(curr_col, node_bsdf.inputs['Base Color'])
    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
