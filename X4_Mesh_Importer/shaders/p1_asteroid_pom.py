from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_asteroid_pom"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode, default_opaque=True, prefer_hashed=True)

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (2400, 0)
    node_out.location = (2700, 0)

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, 350), mat=mat
    )
    t_diff_det = utils.add_tex(
        nodes, links, props, root_path, "diffuse_detail_map",
        is_data=True, tiling=utils.get_tiling(props, "diffuse_detail", 3.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, 50), mat=mat
    )
    t_height = utils.add_tex(
        nodes, links, props, root_path, "height_map",
        is_data=True, tiling=utils.get_tiling(props, "height", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, -250), mat=mat
    )
    t_smooth = utils.add_tex(
        nodes, links, props, root_path, ["smooth_map", "specular_map"],
        is_data=True, tiling=utils.get_tiling(props, "smooth", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, -550), mat=mat
    )
    t_metal = utils.add_tex(
        nodes, links, props, root_path, "metal_map",
        is_data=True, tiling=utils.get_tiling(props, "metal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, -850), mat=mat
    )
    t_dirt = utils.add_tex(
        nodes, links, props, root_path, ["color_dirt_map", "color_age_map"],
        is_data=False, tiling=utils.get_tiling(props, "color_dirt", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(800, 0), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(500, -600), mat=mat
    )
    t_norm_det = utils.add_tex(
        nodes, links, props, root_path, ["normal_detail_map", "normal_detailmap"],
        is_data=True, tiling=utils.get_tiling(props, "normal_detail", 3.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(500, -900), mat=mat
    )
    t_glow = utils.add_tex(
        nodes, links, props, root_path, "color_glow_map",
        is_data=False, tiling=utils.get_tiling(props, "color_glow", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(1100, -350), mat=mat
    )

    smooth_sock, metal_sock = utils.build_smooth_metal_sockets(
        nodes, links, props, t_smooth, t_metal,
        default_smooth=0.2, default_metal=0.0, location=(-900, -550)
    )

    diff_color = utils.get_color(props, ["diffuse_color"], (1.0, 1.0, 1.0, 1.0))
    diff_str = utils.get_float(props, ["diffusestr"], 1.0)
    if t_diff:
        diff_base_socket = t_diff.outputs['Color']
        if diff_color[:3] != (1.0, 1.0, 1.0) or abs(diff_str - 1.0) > 1e-4:
            m_d = nodes.new('ShaderNodeMix')
            m_d.data_type = 'RGBA'
            m_d.blend_type = 'MULTIPLY'
            m_d.inputs[0].default_value = 1.0
            m_d.inputs[7].default_value = (
                diff_color[0] * diff_str,
                diff_color[1] * diff_str,
                diff_color[2] * diff_str,
                1.0
            )
            m_d.location = (-900, 350)
            links.new(diff_base_socket, m_d.inputs[6])
            diff_base_socket = m_d.outputs[2]
        if mode_flags["is_alpha"]:
            links.new(t_diff.outputs['Alpha'], node_bsdf.inputs['Alpha'])
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_color
        rgb_n.location = (-900, 350)
        diff_base_socket = rgb_n.outputs[0]

    det_str = utils.get_float(props, ["diffuse_detailstr"], 1.0)
    diff_base_socket, smooth_sock, metal_sock = utils.apply_diffuse_detail(
        nodes, links, t_diff_det, det_str, diff_base_socket, smooth_sock, metal_sock, location=(-600, 100)
    )

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-200, -50)

    m_vcol = nodes.new('ShaderNodeMix')
    m_vcol.data_type = 'RGBA'
    m_vcol.blend_type = 'MULTIPLY'
    m_vcol.inputs[0].default_value = 1.0
    m_vcol.location = (50, 200)
    links.new(diff_base_socket, m_vcol.inputs[6])
    links.new(a_col.outputs['Color'], m_vcol.inputs[7])
    curr_col = m_vcol.outputs[2]

    dirt_str = utils.get_float(props, ["color_dirtstr"], 1.0)
    curr_col, smooth_sock, _ = utils.apply_p1_dirt_layer(
        nodes, links, t_dirt, dirt_str, curr_col, smooth_sock, location=(1100, 150)
    )

    trans_val = utils.get_float(props, ["translucency"], 0.0)
    if trans_val > 0.01:
        t_trans = utils.add_tex(
            nodes, links, props, root_path, "translucency_map",
            is_data=True, tiling=utils.get_tiling(props, "translucency", 1.0),
            uv_name="uv2", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(1100, 450), mat=mat
        )
        trans_col = utils.get_color(props, ["translucency_color"], (1.0, 1.0, 1.0, 1.0))
        if 'Subsurface Weight' in node_bsdf.inputs:
            if t_trans:
                m_tr = nodes.new('ShaderNodeMath')
                m_tr.operation = 'MULTIPLY'
                m_tr.use_clamp = True
                m_tr.inputs[1].default_value = min(1.0, trans_val)
                m_tr.location = (1500, 450)
                links.new(t_trans.outputs['Color'], m_tr.inputs[0])
                links.new(m_tr.outputs[0], node_bsdf.inputs['Subsurface Weight'])
            else:
                node_bsdf.inputs['Subsurface Weight'].default_value = min(1.0, trans_val)
        elif 'Subsurface' in node_bsdf.inputs:
            if t_trans:
                m_tr = nodes.new('ShaderNodeMath')
                m_tr.operation = 'MULTIPLY'
                m_tr.use_clamp = True
                m_tr.inputs[1].default_value = min(1.0, trans_val)
                m_tr.location = (1500, 450)
                links.new(t_trans.outputs['Color'], m_tr.inputs[0])
                links.new(m_tr.outputs[0], node_bsdf.inputs['Subsurface'])
            else:
                node_bsdf.inputs['Subsurface'].default_value = min(1.0, trans_val)
            if 'Subsurface Color' in node_bsdf.inputs:
                node_bsdf.inputs['Subsurface Color'].default_value = trans_col

    glow_sock = utils.build_glow_chain(nodes, links, props, t_glow, is_p2=False, location=(1550, -250))
    if glow_sock is not None:
        utils.link_emission(links, node_bsdf, glow_sock, strength=1.0)

    final_color_sock = utils.add_global_color_tweaks(
        nodes, links, curr_col, gamma_val=0.85, sat_val=0.95, location=(1750, 150)
    )
    links.new(final_color_sock, node_bsdf.inputs['Base Color'])

    norm_str = utils.get_float(props, ["normalstr"], 1.0)
    norm_det_str = utils.get_float(props, ["normal_detailstr"], 1.0)
    height_str = utils.get_float(props, ["heightstr"], 1.0)
    normal_out = utils.build_normal_map(
        nodes, links, t_norm, norm_str=norm_str,
        t_norm_det=t_norm_det, norm_det_str=norm_det_str,
        t_height=t_height, height_str=height_str, location=(1300, -600)
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    utils.connect_smooth_metal_to_bsdf(
        nodes, links, node_bsdf, smooth_sock, metal_sock, props=props, location=(2050, -150)
    )

    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
