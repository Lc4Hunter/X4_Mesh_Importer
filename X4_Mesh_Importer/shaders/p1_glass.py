from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ALPHA8", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_glass"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    utils.setup_blend_mode(mat, blend_mode or "ALPHA8", default_opaque=False, prefer_hashed=False)
    try:
        mat.use_screen_refraction = True
    except AttributeError:
        pass

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (2750, 0)

    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (2150, 0)

    if 'Transmission Weight' in node_bsdf.inputs:
        node_bsdf.inputs['Transmission Weight'].default_value = 0.0
    elif 'Transmission' in node_bsdf.inputs:
        node_bsdf.inputs['Transmission'].default_value = 0.0

    node_bsdf.inputs['IOR'].default_value = 1.45

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, 400), mat=mat
    )
    t_diff_det = utils.add_tex(
        nodes, links, props, root_path, "diffuse_detail_map",
        is_data=True, tiling=utils.get_float(props, ["diffuse_detail_tiling"], 3.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, 100), mat=mat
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
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, -300), mat=mat
    )
    t_metal = utils.add_tex(
        nodes, links, props, root_path, "metal_map",
        is_data=True, tiling=utils.get_tiling(props, "metal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1200, -600), mat=mat
    )
    t_dirt = utils.add_tex(
        nodes, links, props, root_path, ["color_dirt_map", "color_age_map"],
        is_data=False, tiling=utils.get_float(props, ["color_dirt_tiling", "color_age_tiling"], 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(800, 0), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(600, -550), mat=mat
    )
    t_norm_det = utils.add_tex(
        nodes, links, props, root_path, ["normal_detail_map", "normal_detailmap"],
        is_data=True, tiling=utils.get_float(props, ["normal_detail_tiling"], 3.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(600, -850), mat=mat
    )
    t_glow = utils.add_tex(
        nodes, links, props, root_path, "color_glow_map",
        is_data=False, tiling=utils.get_tiling(props, "color_glow", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(1200, -350), mat=mat
    )

    smooth_sock, metal_sock = utils.build_smooth_metal_sockets(
        nodes, links, props, t_smooth, t_metal,
        default_smooth=0.9, default_metal=0.1, location=(-800, -400)
    )

    diff_color = utils.get_color(props, ["diffuse_color", "diffcolor"], (1.0, 1.0, 1.0, 1.0))
    if t_diff:
        if diff_color[:3] != (1.0, 1.0, 1.0):
            m_xml = nodes.new('ShaderNodeMix')
            m_xml.data_type = 'RGBA'
            m_xml.blend_type = 'MULTIPLY'
            m_xml.inputs[0].default_value = 1.0
            m_xml.inputs[7].default_value = diff_color
            m_xml.location = (-800, 400)
            links.new(t_diff.outputs['Color'], m_xml.inputs[6])
            diff_base_socket = m_xml.outputs[2]
        else:
            diff_base_socket = t_diff.outputs['Color']
        current_alpha_socket = t_diff.outputs['Alpha']
    else:
        fallback_node = nodes.new('ShaderNodeRGB')
        fallback_node.outputs[0].default_value = diff_color if diff_color[:3] != (1.0, 1.0, 1.0) else (0.5, 0.5, 0.5, 1.0)
        fallback_node.location = (-800, 400)
        diff_base_socket = fallback_node.outputs[0]

        fallback_alpha = nodes.new('ShaderNodeValue')
        fallback_alpha.outputs[0].default_value = diff_color[3] if diff_color[3] < 1.0 else 0.35
        fallback_alpha.location = (-800, 220)
        current_alpha_socket = fallback_alpha.outputs[0]

    det_str = utils.get_float(props, ['diffuse_detailstr'], 1.0)
    diff_base_socket, smooth_sock, metal_sock = utils.apply_diffuse_detail(
        nodes, links, t_diff_det, det_str, diff_base_socket, smooth_sock, metal_sock, location=(-500, 150)
    )

    if diff_color[:3] == (1.0, 1.0, 1.0):
        a_col = nodes.new('ShaderNodeAttribute')
        a_col.attribute_name = "col"
        a_col.location = (-100, -50)

        m_vcol = nodes.new('ShaderNodeMix')
        m_vcol.data_type = 'RGBA'
        m_vcol.blend_type = 'MULTIPLY'
        m_vcol.inputs[0].default_value = 1.0
        m_vcol.location = (150, 200)
        links.new(diff_base_socket, m_vcol.inputs[6])
        links.new(a_col.outputs['Color'], m_vcol.inputs[7])
        diff_base_socket = m_vcol.outputs[2]

    paint_str = utils.get_float(props, ['diffuse_paintstr'], 1.0)
    diff_base_socket, smooth_sock, metal_sock, current_alpha_socket = utils.apply_diffuse_paint_layer(
        nodes, links, t_paint, paint_str, diff_base_socket, smooth_sock, metal_sock,
        is_p2=False, alpha_sock=current_alpha_socket, location=(500, 500)
    )

    dirt_str = utils.get_float(props, ['color_dirtstr'], 1.0)
    diff_base_socket, smooth_sock, current_alpha_socket = utils.apply_p1_dirt_layer(
        nodes, links, t_dirt, dirt_str, diff_base_socket, smooth_sock,
        alpha_sock=current_alpha_socket, location=(1100, 200)
    )

    glow_socket = utils.build_glow_chain(
        nodes, links, props, t_glow, is_p2=False, location=(1550, -250)
    )
    if glow_socket is not None:
        utils.link_emission(links, node_bsdf, glow_socket, strength=1.0)

    final_color_sock = utils.add_global_color_tweaks(
        nodes, links, diff_base_socket, gamma_val=1.0, sat_val=1.0, location=(1700, 200)
    )
    links.new(final_color_sock, node_bsdf.inputs['Base Color'])

    is_inside_glass = "inside" in mat.name.lower() or diff_color[3] < 0.25
    base_glass_opac = min(max(diff_color[3], 0.04), 0.08) if is_inside_glass else 0.18

    mul_base_a = nodes.new('ShaderNodeMath')
    mul_base_a.operation = 'MULTIPLY'
    mul_base_a.use_clamp = True
    mul_base_a.inputs[1].default_value = base_glass_opac
    mul_base_a.location = (1820, 90)
    links.new(current_alpha_socket, mul_base_a.inputs[0])

    lw_node = nodes.new('ShaderNodeLayerWeight')
    lw_node.inputs['Blend'].default_value = 0.35
    lw_node.location = (1820, -60)

    fresnel_mul = nodes.new('ShaderNodeMath')
    fresnel_mul.operation = 'MULTIPLY'
    fresnel_mul.inputs[1].default_value = 0.08 if is_inside_glass else 0.45
    fresnel_mul.location = (1980, -60)
    links.new(lw_node.outputs['Fresnel'], fresnel_mul.inputs[0])

    glass_alpha = nodes.new('ShaderNodeMath')
    glass_alpha.operation = 'ADD'
    glass_alpha.use_clamp = True
    glass_alpha.location = (1980, 90)
    links.new(mul_base_a.outputs[0], glass_alpha.inputs[0])
    links.new(fresnel_mul.outputs[0], glass_alpha.inputs[1])
    links.new(glass_alpha.outputs[0], node_bsdf.inputs['Alpha'])

    norm_str = utils.get_float(props, ['normalstr'], 1.0)
    norm_det_str = utils.get_float(props, ['normal_detailstr'], 1.0)
    normal_out = utils.build_normal_map(
        nodes, links, t_norm, norm_str=norm_str,
        t_norm_det=t_norm_det, norm_det_str=norm_det_str, location=(1300, -600)
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    utils.connect_smooth_metal_to_bsdf(
        nodes, links, node_bsdf, smooth_sock, metal_sock, props=props,
        smooth_scale=1.0, metal_scale=1.0, specular_val=0.65, location=(1900, -230)
    )

    lp_glass = nodes.new('ShaderNodeLightPath')
    lp_glass.location = (2320, 220)
    transp_glass = nodes.new('ShaderNodeBsdfTransparent')
    transp_glass.location = (2320, -140)
    mix_glass = nodes.new('ShaderNodeMixShader')
    mix_glass.name = "X4_Glass_Transparent_Mix"
    mix_glass.location = (2540, 0)

    if mat.use_backface_culling:
        geom_glass = nodes.new('ShaderNodeNewGeometry')
        geom_glass.location = (2150, 280)
        cull_or_shadow = nodes.new('ShaderNodeMath')
        cull_or_shadow.operation = 'MAXIMUM'
        cull_or_shadow.use_clamp = True
        cull_or_shadow.location = (2350, 260)
        links.new(geom_glass.outputs['Backfacing'], cull_or_shadow.inputs[0])
        links.new(lp_glass.outputs['Is Shadow Ray'], cull_or_shadow.inputs[1])
        links.new(cull_or_shadow.outputs[0], mix_glass.inputs['Fac'])
    else:
        links.new(lp_glass.outputs['Is Shadow Ray'], mix_glass.inputs['Fac'])

    links.new(node_bsdf.outputs['BSDF'], mix_glass.inputs[1])
    links.new(transp_glass.outputs['BSDF'], mix_glass.inputs[2])
    links.new(mix_glass.outputs['Shader'], node_out.inputs['Surface'])
    return mat
