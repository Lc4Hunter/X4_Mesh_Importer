from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p2_complex_surface"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode, default_opaque=True, prefer_hashed=True)

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (2600, 0)
    node_out.location = (2900, 0)

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1400, 350), mat=mat
    )
    t_diff_det = utils.add_tex(
        nodes, links, props, root_path, "diffuse_detail_map",
        is_data=True, tiling=utils.get_tiling(props, "diffuse_detail", 3.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1400, 50), mat=mat
    )
    t_height = utils.add_tex(
        nodes, links, props, root_path, "height_map",
        is_data=True, tiling=utils.get_tiling(props, "height", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1400, -250), mat=mat
    )
    t_paint = None
    if utils.mat_has_uv_layer(mat, "uv3"):
        t_paint = utils.add_tex(
            nodes, links, props, root_path, "diffuse_paint_map",
            is_data=False, tiling=1.0,
            uv_name="uv3", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(400, 650), mat=mat
        )

    t_smooth = utils.add_tex(
        nodes, links, props, root_path, ["smooth_map", "specular_map"],
        is_data=True, tiling=utils.get_tiling(props, "smooth", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1400, -550), mat=mat
    )
    t_metal = utils.add_tex(
        nodes, links, props, root_path, "metal_map",
        is_data=True, tiling=utils.get_tiling(props, "metal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1400, -850), mat=mat
    )
    dirt_u = utils.get_float(props, ["color_dirt_tiling", "color_age_tiling"], 1.0)
    dirt_v = utils.get_float(props, ["color_dirt_tiling_v", "color_dirt_tiling", "color_age_tiling"], dirt_u)
    t_dirt = utils.add_tex(
        nodes, links, props, root_path, ["color_dirt_map", "color_age_map"],
        is_data=False, tiling=(dirt_u, dirt_v),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(900, -50), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(600, -650), mat=mat
    )
    t_norm_det = utils.add_tex(
        nodes, links, props, root_path, ["normal_detail_map", "normal_detailmap"],
        is_data=True, tiling=utils.get_tiling(props, "normal_detail", 3.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(600, -950), mat=mat
    )
    t_glow = utils.add_tex(
        nodes, links, props, root_path, "color_glow_map",
        is_data=False, tiling=utils.get_tiling(props, "color_glow", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(1200, -350), mat=mat
    )
    t_glow_det = utils.add_tex(
        nodes, links, props, root_path, "glow_detail_map",
        is_data=False, tiling=utils.get_tiling(props, "glow_detail", 3.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(1200, -650), mat=mat
    )
    t_grad = None
    if utils.get_float(props, ["use_engineglow"], 0.0) > 0.0:
        t_grad = utils.add_tex(
            nodes, links, props, root_path, ["gradient_map", "diffuse2_map"],
            is_data=False, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(1200, -950), mat=mat
        )
        if t_grad:
            t_grad.extension = 'EXTEND'

    smooth_sock, metal_sock = utils.build_smooth_metal_sockets(
        nodes, links, props, t_smooth, t_metal,
        default_smooth=0.0, default_metal=0.0, location=(-950, -550)
    )

    diff_color = utils.get_color(props, ["diffuse_color", "diffcolor"], (1.0, 1.0, 1.0, 1.0))
    cbd_backup_r_sock = None

    if t_diff:
        diff_base_socket = t_diff.outputs['Color']
        sep_cbd = nodes.new('ShaderNodeSeparateColor')
        sep_cbd.location = (-1050, 200)
        links.new(t_diff.outputs['Color'], sep_cbd.inputs['Color'])
        cbd_backup_r_sock = sep_cbd.outputs['Red']

        if mode_flags["is_alpha"] or mode_flags["is_additive"]:
            utils.link_alpha_to_bsdf(
                nodes, links, node_bsdf, t_diff.outputs['Alpha'],
                is_alpha_clip=mode_flags["is_alpha_clip"], location=(2350, -320)
            )
    else:
        fallback_node = nodes.new('ShaderNodeRGB')
        fallback_node.outputs[0].default_value = diff_color if diff_color[:3] != (1.0, 1.0, 1.0) else (0.5, 0.5, 0.5, 1.0)
        fallback_node.location = (-1000, 350)
        diff_base_socket = fallback_node.outputs[0]

    height_r_sock = None
    if t_height:
        sep_h = nodes.new('ShaderNodeSeparateColor')
        sep_h.location = (-1050, -250)
        links.new(t_height.outputs['Color'], sep_h.inputs['Color'])
        height_r_sock = sep_h.outputs['Red']

    det_str = utils.get_float(props, ["diffuse_detailstr"], 1.0)
    diff_base_socket, smooth_sock, metal_sock = utils.apply_diffuse_detail(
        nodes, links, t_diff_det, det_str, diff_base_socket, smooth_sock, metal_sock, location=(-750, 100)
    )

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-500, -150)
    vcol_sock = a_col.outputs['Color']

    if height_r_sock is not None:
        cutoff = utils.get_float(props, ["color_height_cutoff"], 0.539)
        sub_cut = nodes.new('ShaderNodeMath')
        sub_cut.operation = 'SUBTRACT'
        sub_cut.use_clamp = True
        sub_cut.inputs[1].default_value = cutoff
        sub_cut.location = (-480, -300)
        links.new(height_r_sock, sub_cut.inputs[0])

        mul_cut = nodes.new('ShaderNodeMath')
        mul_cut.operation = 'MULTIPLY'
        mul_cut.use_clamp = True
        mul_cut.inputs[1].default_value = 2.16
        mul_cut.location = (-320, -300)
        links.new(sub_cut.outputs[0], mul_cut.inputs[0])

        cmb2 = nodes.new('ShaderNodeGroup')
        cmb2.name = "VCol_Height_Desat"
        cmb2.node_tree = utils._get_or_create_colormatrix_group()
        cmb2.inputs['Brightness'].default_value = 1.0
        cmb2.inputs['Saturation'].default_value = 0.0
        cmb2.inputs['HueRad'].default_value = 0.0
        cmb2.location = (-320, -120)
        links.new(a_col.outputs['Color'], cmb2.inputs['Color'])

        mix_vcol = nodes.new('ShaderNodeMix')
        mix_vcol.data_type = 'RGBA'
        mix_vcol.blend_type = 'MIX'
        mix_vcol.location = (-140, -150)
        links.new(mul_cut.outputs[0], mix_vcol.inputs[0])
        links.new(cmb2.outputs['Color'], mix_vcol.inputs[6])
        links.new(a_col.outputs['Color'], mix_vcol.inputs[7])
        vcol_sock = mix_vcol.outputs[2]

    m_orig = nodes.new('ShaderNodeMix')
    m_orig.data_type = 'RGBA'
    m_orig.blend_type = 'MULTIPLY'
    m_orig.inputs[0].default_value = 1.0
    m_orig.location = (60, 150)
    links.new(diff_base_socket, m_orig.inputs[6])
    links.new(vcol_sock, m_orig.inputs[7])
    after_vcol_sock = m_orig.outputs[2]

    post_paint_sock, smooth_sock, metal_sock, _ = utils.build_paintmod_nodes(
        nodes, links, after_vcol_sock, smooth_sock, metal_sock, location=(500, 200)
    )

    dirt_str = utils.get_float(props, ["color_dirtstr"], 1.0)
    h_or_diff_sock = height_r_sock if height_r_sock is not None else cbd_backup_r_sock
    after_dirt_sock, smooth_sock, metal_sock = utils.apply_p2_dirt_layer(
        nodes, links, t_dirt, dirt_str, post_paint_sock, smooth_sock, metal_sock,
        height_or_diff_r_sock=h_or_diff_sock, location=(1300, 150)
    )

    paint_str = utils.get_float(props, ["diffuse_paintstr"], 1.0)
    final_raw_color_socket, smooth_sock, metal_sock, _ = utils.apply_diffuse_paint_layer(
        nodes, links, t_paint, paint_str, after_dirt_sock, smooth_sock, metal_sock, is_p2=True, location=(900, 500)
    )

    has_all_ao = utils.mat_all_meshes_have_vcol_layer(mat, "ao")
    a_ao = nodes.new('ShaderNodeAttribute')
    a_ao.name = "X4_Vertex_AO"
    a_ao.attribute_name = "ao"
    a_ao.location = (1450, 380)

    pw_ao = nodes.new('ShaderNodeMath')
    pw_ao.operation = 'POWER'
    pw_ao.use_clamp = True
    pw_ao.inputs[1].default_value = 2.0
    pw_ao.location = (1620, 380)
    links.new(a_ao.outputs['Fac'], pw_ao.inputs[0])

    m_ao = nodes.new('ShaderNodeMix')
    m_ao.name = "X4_Vertex_AO_Mul"
    m_ao.data_type = 'RGBA'
    m_ao.blend_type = 'MULTIPLY'
    m_ao.inputs[0].default_value = 1.0 if has_all_ao else 0.0
    m_ao.location = (1760, 260)
    links.new(final_raw_color_socket, m_ao.inputs[6])
    links.new(pw_ao.outputs[0], m_ao.inputs[7])
    final_raw_color_socket = m_ao.outputs[2]

    glow_socket = utils.build_glow_chain(
        nodes, links, props, t_glow, t_glow_det=t_glow_det, t_gradient=t_grad, is_p2=True, location=(1750, -250)
    )
    if glow_socket is not None:
        utils.link_emission(links, node_bsdf, glow_socket, strength=1.0)

    final_color_sock = utils.add_global_color_tweaks(
        nodes, links, final_raw_color_socket, gamma_val=0.85, sat_val=0.95, location=(1900, 150)
    )
    links.new(final_color_sock, node_bsdf.inputs['Base Color'])

    norm_str = utils.get_float(props, ["normalstr"], 1.0)
    norm_det_str = utils.get_float(props, ["normal_detailstr"], 1.0)
    height_str = utils.get_float(props, ["heightstr"], 1.0)
    normal_out = utils.build_normal_map(
        nodes, links, t_norm, norm_str=norm_str,
        t_norm_det=t_norm_det, norm_det_str=norm_det_str,
        t_height=t_height, height_str=height_str, location=(1400, -650)
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    utils.connect_smooth_metal_to_bsdf(
        nodes, links, node_bsdf, smooth_sock, metal_sock, props=props, location=(2200, -150)
    )

    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
