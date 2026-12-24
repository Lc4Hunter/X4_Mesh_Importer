from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ALPHA8", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_hair"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    utils.setup_blend_mode(mat, blend_mode or "ALPHA8", default_opaque=False, prefer_hashed=True)
    mat.use_backface_culling = False

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (1900, 0)
    node_out.location = (2200, 0)

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1100, 350), mat=mat
    )
    t_diff_det = utils.add_tex(
        nodes, links, props, root_path, "diffuse_detail_map",
        is_data=True, tiling=utils.get_tiling(props, "diffuse_detail", 3.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1100, 50), mat=mat
    )
    t_occl = None
    if utils.mat_has_uv_layer(mat, "uv2"):
        t_occl = utils.add_tex(
            nodes, links, props, root_path, "occlusion_map",
            is_data=True, tiling=utils.get_tiling(props, "occlusion", 1.0),
            uv_name="uv2", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-300, 500), mat=mat
        )

    t_smooth = utils.add_tex(
        nodes, links, props, root_path, ["smooth_map", "specular_map"],
        is_data=True, tiling=utils.get_tiling(props, "smooth", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1100, -250), mat=mat
    )
    t_metal = utils.add_tex(
        nodes, links, props, root_path, "metal_map",
        is_data=True, tiling=utils.get_tiling(props, "metal", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1100, -550), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(200, -500), mat=mat
    )
    t_norm_det = utils.add_tex(
        nodes, links, props, root_path, "normal_detail_map",
        is_data=True, tiling=utils.get_tiling(props, "normal_detail", 3.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(200, -800), mat=mat
    )

    smooth_sock, metal_sock = utils.build_smooth_metal_sockets(
        nodes, links, props, t_smooth, t_metal,
        default_smooth=0.4, default_metal=0.0, location=(-650, -350)
    )

    diff_color = utils.get_color(props, ["diffuse_color"], (1.0, 1.0, 1.0, 1.0))
    if t_diff:
        if any(abs(c - 1.0) > 1e-4 for c in diff_color[:3]):
            m_dc = nodes.new('ShaderNodeMix')
            m_dc.data_type = 'RGBA'
            m_dc.blend_type = 'MULTIPLY'
            m_dc.inputs[0].default_value = 1.0
            m_dc.inputs[7].default_value = diff_color
            m_dc.location = (-750, 350)
            links.new(t_diff.outputs['Color'], m_dc.inputs[6])
            curr_col = m_dc.outputs[2]
        else:
            curr_col = t_diff.outputs['Color']

        if abs(diff_color[3] - 1.0) > 1e-4:
            m_da = nodes.new('ShaderNodeMath')
            m_da.operation = 'MULTIPLY'
            m_da.use_clamp = True
            m_da.inputs[1].default_value = diff_color[3]
            m_da.location = (-750, 180)
            links.new(t_diff.outputs['Alpha'], m_da.inputs[0])
            curr_alp = m_da.outputs[0]
        else:
            curr_alp = t_diff.outputs['Alpha']
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_color
        rgb_n.location = (-750, 350)
        curr_col = rgb_n.outputs[0]
        curr_alp = None

    b_bright = utils.get_float(props, ["base_brightness_shift"], 1.0)
    b_cont = utils.get_float(props, ["base_contrast_shift"], 1.0)
    b_sat = utils.get_float(props, ["base_saturation_shift"], 1.0)
    b_hue = utils.get_float(props, ["base_hue_shift"], 0.0)
    curr_col = utils.apply_color_matrix_nodes(
        nodes, links, curr_col, b_bright, b_cont, b_sat, b_hue, location=(-500, 350)
    )

    if t_diff_det:
        det_str = utils.get_float(props, ["diffuse_detailstr"], 1.0)
        sep_dd = nodes.new('ShaderNodeSeparateColor')
        sep_dd.location = (-500, 50)
        links.new(t_diff_det.outputs['Color'], sep_dd.inputs['Color'])

        m_ddr = nodes.new('ShaderNodeMath')
        m_ddr.operation = 'MULTIPLY'
        m_ddr.inputs[1].default_value = det_str
        m_ddr.location = (-320, 80)
        links.new(sep_dd.outputs['Red'], m_ddr.inputs[0])

        m_col_dd = nodes.new('ShaderNodeMix')
        m_col_dd.data_type = 'RGBA'
        m_col_dd.blend_type = 'MULTIPLY'
        m_col_dd.clamp_result = True
        m_col_dd.inputs[0].default_value = 1.0
        m_col_dd.location = (-120, 250)
        links.new(curr_col, m_col_dd.inputs[6])
        links.new(m_ddr.outputs[0], m_col_dd.inputs[7])
        curr_col = m_col_dd.outputs[2]

        m_dda = nodes.new('ShaderNodeMath')
        m_dda.operation = 'MULTIPLY'
        m_dda.inputs[1].default_value = det_str
        m_dda.location = (-320, -60)
        links.new(t_diff_det.outputs['Alpha'], m_dda.inputs[0])

        if curr_alp is not None:
            m_alp_dd = nodes.new('ShaderNodeMath')
            m_alp_dd.operation = 'MULTIPLY'
            m_alp_dd.use_clamp = True
            m_alp_dd.location = (-120, -60)
            links.new(curr_alp, m_alp_dd.inputs[0])
            links.new(m_dda.outputs[0], m_alp_dd.inputs[1])
            curr_alp = m_alp_dd.outputs[0]
        else:
            curr_alp = m_dda.outputs[0]

    if t_occl:
        occ_str = utils.get_float(props, ["occlusionstr"], 1.0)
        sep_occ = nodes.new('ShaderNodeSeparateColor')
        sep_occ.location = (50, 500)
        links.new(t_occl.outputs['Color'], sep_occ.inputs['Color'])

        pow_occ = nodes.new('ShaderNodeMath')
        pow_occ.operation = 'POWER'
        pow_occ.use_clamp = True
        pow_occ.inputs[1].default_value = occ_str
        pow_occ.location = (230, 500)
        links.new(sep_occ.outputs['Green'], pow_occ.inputs[0])

        m_occ = nodes.new('ShaderNodeMix')
        m_occ.data_type = 'RGBA'
        m_occ.blend_type = 'MULTIPLY'
        m_occ.inputs[0].default_value = 1.0
        m_occ.location = (430, 350)
        links.new(curr_col, m_occ.inputs[6])
        links.new(pow_occ.outputs[0], m_occ.inputs[7])
        curr_col = m_occ.outputs[2]

    final_color_sock = utils.add_global_color_tweaks(
        nodes, links, curr_col, gamma_val=1.0, sat_val=1.0, location=(1150, 250)
    )
    links.new(final_color_sock, node_bsdf.inputs['Base Color'])
    if curr_alp is not None:
        links.new(curr_alp, node_bsdf.inputs['Alpha'])

    norm_str = utils.get_float(props, ["normalstr"], 1.0)
    norm_det_str = utils.get_float(props, ["normal_detailstr"], 1.0)
    normal_out = utils.build_normal_map(
        nodes, links, t_norm, norm_str=norm_str,
        t_norm_det=t_norm_det, norm_det_str=norm_det_str,
        location=(800, -500)
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    utils.connect_smooth_metal_to_bsdf(
        nodes, links, node_bsdf, smooth_sock, metal_sock, props=props, location=(1600, -150)
    )

    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
