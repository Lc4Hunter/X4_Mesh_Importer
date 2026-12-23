from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_skin_blend"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    utils.setup_blend_mode(mat, blend_mode, default_opaque=True, prefer_hashed=True)

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (2200, 0)
    node_out.location = (2500, 0)

    t_diff1 = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=1.0, uv_name="uv1",
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1400, 500), mat=mat
    )
    t_diff2 = utils.add_tex(
        nodes, links, props, root_path, "diffuse2_map",
        is_data=False, tiling=1.0, uv_name="uv1",
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1400, 200), mat=mat
    )
    t_diff3 = utils.add_tex(
        nodes, links, props, root_path, "diffuse3_map",
        is_data=False, tiling=1.0, uv_name="uv1",
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1400, -100), mat=mat
    )
    t_diff4 = utils.add_tex(
        nodes, links, props, root_path, "diffuse4_map",
        is_data=False, tiling=1.0, uv_name="uv1",
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1400, -400), mat=mat
    )
    t_paint = utils.add_tex(
        nodes, links, props, root_path, "diffuse_paint_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse_paint", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(100, 550), mat=mat
    )

    t_smooth = utils.add_tex(
        nodes, links, props, root_path, ["smooth_map", "specular_map"],
        is_data=True, tiling=utils.get_tiling(props, "smooth", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-900, -700), mat=mat
    )
    t_metal = utils.add_tex(
        nodes, links, props, root_path, "metal_map",
        is_data=True, tiling=utils.get_tiling(props, "metal", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-900, -1000), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(200, -600), mat=mat
    )
    t_norm4 = utils.add_tex(
        nodes, links, props, root_path, "normal4_map",
        is_data=True, tiling=utils.get_tiling(props, "normal4", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(200, -900), mat=mat
    )

    smooth_sock, metal_sock = utils.build_smooth_metal_sockets(
        nodes, links, props, t_smooth, t_metal,
        default_smooth=0.35, default_metal=0.0, location=(-450, -800)
    )

    w_eur = max(0.0, utils.get_float(props, ["ethnicity_european"], 1.0))
    w_afr = max(0.0, utils.get_float(props, ["ethnicity_african"], 0.0))
    w_asi = max(0.0, utils.get_float(props, ["ethnicity_asian"], 0.0))
    w_sum = w_eur + w_afr + w_asi
    if w_sum <= 1e-5:
        w_eur, w_afr, w_asi, w_sum = 1.0, 0.0, 0.0, 1.0
    e_x, e_y, e_z = w_eur / w_sum, w_afr / w_sum, w_asi / w_sum

    diff_color = utils.get_color(props, ["diffuse_color"], (1.0, 1.0, 1.0, 1.0))
    if t_diff1:
        curr_col = t_diff1.outputs['Color']
        curr_alp = t_diff1.outputs['Alpha']

        if t_diff2 and e_y > 1e-4:
            fac_2 = e_y / max(e_x + e_y, 1e-5)
            m_12 = nodes.new('ShaderNodeMix')
            m_12.data_type = 'RGBA'
            m_12.blend_type = 'MIX'
            m_12.inputs[0].default_value = fac_2
            m_12.location = (-1000, 350)
            links.new(curr_col, m_12.inputs[6])
            links.new(t_diff2.outputs['Color'], m_12.inputs[7])
            curr_col = m_12.outputs[2]

        if t_diff3 and e_z > 1e-4:
            m_123 = nodes.new('ShaderNodeMix')
            m_123.data_type = 'RGBA'
            m_123.blend_type = 'MIX'
            m_123.inputs[0].default_value = e_z
            m_123.location = (-800, 250)
            links.new(curr_col, m_123.inputs[6])
            links.new(t_diff3.outputs['Color'], m_123.inputs[7])
            curr_col = m_123.outputs[2]

        age_val = min(1.0, max(0.0, utils.get_float(props, ["age"], 0.0)))
        if t_diff4 and age_val > 1e-4:
            m_age = nodes.new('ShaderNodeMix')
            m_age.data_type = 'RGBA'
            m_age.blend_type = 'MULTIPLY'
            m_age.inputs[0].default_value = age_val
            m_age.location = (-600, 200)
            links.new(curr_col, m_age.inputs[6])
            links.new(t_diff4.outputs['Color'], m_age.inputs[7])
            curr_col = m_age.outputs[2]

        b_bright = utils.get_float(props, ["base_brightness_shift"], 1.0)
        b_cont = utils.get_float(props, ["base_contrast_shift"], 1.0)
        b_sat = utils.get_float(props, ["base_saturation_shift"], 1.0)
        b_hue = utils.get_float(props, ["base_hue_shift"], 0.0)
        shifted_sock = utils.apply_color_matrix_nodes(
            nodes, links, curr_col, b_bright, b_cont, b_sat, b_hue, location=(-400, 200)
        )
        if shifted_sock != curr_col:
            m_shift = nodes.new('ShaderNodeMix')
            m_shift.data_type = 'RGBA'
            m_shift.blend_type = 'MIX'
            m_shift.location = (-100, 250)
            links.new(curr_alp, m_shift.inputs[0])
            links.new(curr_col, m_shift.inputs[6])
            links.new(shifted_sock, m_shift.inputs[7])
            curr_col = m_shift.outputs[2]
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_color
        rgb_n.location = (-800, 300)
        curr_col = rgb_n.outputs[0]

    if t_paint:
        paint_str = utils.get_float(props, ["diffuse_paintstr"], 1.0)
        p_bright = utils.get_float(props, ["paint_brightness_shift"], 1.0)
        p_cont = utils.get_float(props, ["paint_contrast_shift"], 1.0)
        p_sat = utils.get_float(props, ["paint_saturation_shift"], 1.0)
        p_hue = utils.get_float(props, ["paint_hue_shift"], 0.0)

        p_col_sock = utils.apply_color_matrix_nodes(
            nodes, links, t_paint.outputs['Color'], p_bright, p_cont, p_sat, p_hue, location=(380, 550)
        )
        m_pa = nodes.new('ShaderNodeMath')
        m_pa.operation = 'MULTIPLY'
        m_pa.use_clamp = True
        m_pa.inputs[1].default_value = paint_str
        m_pa.location = (580, 450)
        links.new(t_paint.outputs['Alpha'], m_pa.inputs[0])

        m_paint = nodes.new('ShaderNodeMix')
        m_paint.data_type = 'RGBA'
        m_paint.blend_type = 'MIX'
        m_paint.location = (780, 350)
        links.new(m_pa.outputs[0], m_paint.inputs[0])
        links.new(curr_col, m_paint.inputs[6])
        links.new(p_col_sock, m_paint.inputs[7])
        curr_col = m_paint.outputs[2]

    final_color_sock = utils.add_global_color_tweaks(
        nodes, links, curr_col, gamma_val=1.0, sat_val=1.0, location=(1400, 250)
    )
    links.new(final_color_sock, node_bsdf.inputs['Base Color'])
    if 'Subsurface Weight' in node_bsdf.inputs:
        node_bsdf.inputs['Subsurface Weight'].default_value = 0.05
    elif 'Subsurface' in node_bsdf.inputs:
        node_bsdf.inputs['Subsurface'].default_value = 0.05
        if 'Subsurface Color' in node_bsdf.inputs:
            links.new(final_color_sock, node_bsdf.inputs['Subsurface Color'])

    norm_str = utils.get_float(props, ["normalstr"], 1.0)
    age_norm_str = utils.get_float(props, ["normal4str"], 1.0) * min(1.0, max(0.0, utils.get_float(props, ["age"], 0.0)))
    normal_out = utils.build_normal_map(
        nodes, links, t_norm, norm_str=norm_str,
        t_norm_det=t_norm4 if age_norm_str > 1e-4 else None,
        norm_det_str=age_norm_str,
        location=(900, -600)
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    utils.connect_smooth_metal_to_bsdf(
        nodes, links, node_bsdf, smooth_sock, metal_sock, props=props, location=(1850, -150)
    )

    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
