from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_skin"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    utils.setup_blend_mode(mat, blend_mode, default_opaque=True, prefer_hashed=True)

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (1800, 0)
    node_out.location = (2100, 0)

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-900, 300), mat=mat
    )
    t_paint = utils.add_tex(
        nodes, links, props, root_path, "diffuse_paint_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse_paint", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-300, 500), mat=mat
    )
    t_smooth = utils.add_tex(
        nodes, links, props, root_path, ["smooth_map", "specular_map"],
        is_data=True, tiling=utils.get_tiling(props, "smooth", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-900, -150), mat=mat
    )
    t_metal = utils.add_tex(
        nodes, links, props, root_path, "metal_map",
        is_data=True, tiling=utils.get_tiling(props, "metal", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-900, -450), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(200, -500), mat=mat
    )

    smooth_sock, metal_sock = utils.build_smooth_metal_sockets(
        nodes, links, props, t_smooth, t_metal,
        default_smooth=0.35, default_metal=0.0, location=(-500, -250)
    )

    diff_color = utils.get_color(props, ["diffuse_color"], (1.0, 1.0, 1.0, 1.0))
    if t_diff:
        base_col_sock = t_diff.outputs['Color']
        b_bright = utils.get_float(props, ["base_brightness_shift"], 1.0)
        b_cont = utils.get_float(props, ["base_contrast_shift"], 1.0)
        b_sat = utils.get_float(props, ["base_saturation_shift"], 1.0)
        b_hue = utils.get_float(props, ["base_hue_shift"], 0.0)
        shifted_sock = utils.apply_color_matrix_nodes(
            nodes, links, base_col_sock, b_bright, b_cont, b_sat, b_hue, location=(-500, 250)
        )
        if shifted_sock != base_col_sock:
            m_shift = nodes.new('ShaderNodeMix')
            m_shift.data_type = 'RGBA'
            m_shift.blend_type = 'MIX'
            m_shift.location = (-150, 300)
            links.new(t_diff.outputs['Alpha'], m_shift.inputs[0])
            links.new(base_col_sock, m_shift.inputs[6])
            links.new(shifted_sock, m_shift.inputs[7])
            curr_col = m_shift.outputs[2]
        else:
            curr_col = base_col_sock
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_color
        rgb_n.location = (-500, 300)
        curr_col = rgb_n.outputs[0]

    if t_paint:
        paint_str = utils.get_float(props, ["diffuse_paintstr"], 1.0)
        p_bright = utils.get_float(props, ["paint_brightness_shift"], 1.0)
        p_cont = utils.get_float(props, ["paint_contrast_shift"], 1.0)
        p_sat = utils.get_float(props, ["paint_saturation_shift"], 1.0)
        p_hue = utils.get_float(props, ["paint_hue_shift"], 0.0)

        p_col_sock = utils.apply_color_matrix_nodes(
            nodes, links, t_paint.outputs['Color'], p_bright, p_cont, p_sat, p_hue, location=(50, 500)
        )
        m_pa = nodes.new('ShaderNodeMath')
        m_pa.operation = 'MULTIPLY'
        m_pa.use_clamp = True
        m_pa.inputs[1].default_value = paint_str
        m_pa.location = (250, 420)
        links.new(t_paint.outputs['Alpha'], m_pa.inputs[0])

        m_paint = nodes.new('ShaderNodeMix')
        m_paint.data_type = 'RGBA'
        m_paint.blend_type = 'MIX'
        m_paint.location = (450, 350)
        links.new(m_pa.outputs[0], m_paint.inputs[0])
        links.new(curr_col, m_paint.inputs[6])
        links.new(p_col_sock, m_paint.inputs[7])
        curr_col = m_paint.outputs[2]

    final_color_sock = utils.add_global_color_tweaks(
        nodes, links, curr_col, gamma_val=1.0, sat_val=1.0, location=(1100, 200)
    )
    links.new(final_color_sock, node_bsdf.inputs['Base Color'])
    if 'Subsurface Weight' in node_bsdf.inputs:
        node_bsdf.inputs['Subsurface Weight'].default_value = 0.05
    elif 'Subsurface' in node_bsdf.inputs:
        node_bsdf.inputs['Subsurface'].default_value = 0.05
        if 'Subsurface Color' in node_bsdf.inputs:
            links.new(final_color_sock, node_bsdf.inputs['Subsurface Color'])

    norm_str = utils.get_float(props, ["normalstr"], 1.0)
    normal_out = utils.build_normal_map(nodes, links, t_norm, norm_str=norm_str, location=(800, -500))
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    utils.connect_smooth_metal_to_bsdf(
        nodes, links, node_bsdf, smooth_sock, metal_sock, props=props, location=(1500, -150)
    )

    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
