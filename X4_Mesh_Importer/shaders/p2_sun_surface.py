from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p2_sun_surface"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode, default_opaque=True, prefer_hashed=False)

    uv_c = nodes.new('ShaderNodeTexCoord')
    uv_c.location = (-1650, 300)

    t_d1 = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=4.0, uv_socket=uv_c.outputs['UV'],
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1150, 480), mat=mat
    )
    t_d2 = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=0.8, uv_socket=uv_c.outputs['UV'],
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1150, 180), mat=mat
    )
    t_d3 = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=(-1.6, -1.6), uv_socket=uv_c.outputs['UV'],
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1150, -120), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color", "color_glow"], (1.0, 0.55, 0.12, 1.0))
    diff_str = utils.get_float(props, ["diffusestr"], 1.0)

    if t_d1 and t_d2 and t_d3:
        m12 = nodes.new('ShaderNodeMix')
        m12.data_type = 'RGBA'
        m12.blend_type = 'ADD'
        m12.inputs[0].default_value = 1.0
        m12.location = (-780, 320)
        links.new(t_d1.outputs['Color'], m12.inputs[6])
        links.new(t_d2.outputs['Color'], m12.inputs[7])

        m123 = nodes.new('ShaderNodeMix')
        m123.data_type = 'RGBA'
        m123.blend_type = 'ADD'
        m123.inputs[0].default_value = 1.0
        m123.location = (-580, 220)
        links.new(m12.outputs[2], m123.inputs[6])
        links.new(t_d3.outputs['Color'], m123.inputs[7])

        scale_third = diff_str / 3.0
        m_norm = nodes.new('ShaderNodeMix')
        m_norm.data_type = 'RGBA'
        m_norm.blend_type = 'MULTIPLY'
        m_norm.inputs[0].default_value = 1.0
        m_norm.inputs[7].default_value = (scale_third, scale_third, scale_third, 1.0)
        m_norm.location = (-380, 220)
        links.new(m123.outputs[2], m_norm.inputs[6])
        curr_col = m_norm.outputs[2]

        sep_idx = nodes.new('ShaderNodeSeparateColor')
        sep_idx.location = (-180, -40)
        links.new(curr_col, sep_idx.inputs['Color'])

        comb_pal = nodes.new('ShaderNodeCombineXYZ')
        comb_pal.inputs['Y'].default_value = 0.5
        comb_pal.location = (20, -40)
        links.new(sep_idx.outputs['Red'], comb_pal.inputs['X'])

        t_pal = utils.add_tex(
            nodes, links, props, root_path, "diffuse_detail_map",
            is_data=False, uv_socket=comb_pal.outputs['Vector'],
            unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(220, -40), mat=mat
        )
        if t_pal is not None:
            curr_col = t_pal.outputs['Color']
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_col
        rgb_n.location = (-580, 220)
        curr_col = rgb_n.outputs[0]

    t_glow = utils.add_tex(
        nodes, links, props, root_path, "color_glow_map",
        is_data=False, tiling=4.0, uv_socket=uv_c.outputs['UV'],
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(220, -340), mat=mat
    )
    if t_glow is not None:
        g_str = utils.get_float(props, ["color_glowstr"], 1.0)
        m_g = nodes.new('ShaderNodeMix')
        m_g.data_type = 'RGBA'
        m_g.blend_type = 'ADD'
        m_g.inputs[0].default_value = min(1.0, max(0.0, g_str))
        m_g.location = (580, 180)
        links.new(curr_col, m_g.inputs[6])
        links.new(t_glow.outputs['Color'], m_g.inputs[7])
        curr_col = m_g.outputs[2]

    val_a = nodes.new('ShaderNodeValue')
    val_a.outputs[0].default_value = 1.0
    val_a.location = (580, -80)
    utils.build_unlit_output(nodes, links, curr_col, val_a.outputs[0], mode_flags, location=(850, 120))
    return mat
