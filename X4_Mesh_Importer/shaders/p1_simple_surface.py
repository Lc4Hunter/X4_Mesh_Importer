from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_simple_surface"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode, default_opaque=True, prefer_hashed=True)

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (1600, 0)
    node_out.location = (1900, 0)

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1000, 300), mat=mat
    )
    t_paint = None
    if utils.mat_has_uv_layer(mat, "uv3"):
        t_paint = utils.add_tex(
            nodes, links, props, root_path, "diffuse_paint_map",
            is_data=False, tiling=1.0, uv_name="uv3",
            unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(100, 500), mat=mat
        )
    t_smooth = utils.add_tex(
        nodes, links, props, root_path, ["smooth_map", "specular_map"],
        is_data=True, tiling=utils.get_tiling(props, "smooth", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1000, -150), mat=mat
    )
    t_metal = utils.add_tex(
        nodes, links, props, root_path, "metal_map",
        is_data=True, tiling=utils.get_tiling(props, "metal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1000, -450), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(200, -500), mat=mat
    )

    smooth_sock, metal_sock = utils.build_smooth_metal_sockets(
        nodes, links, props, t_smooth, t_metal,
        default_smooth=0.0, default_metal=0.0, location=(-600, -250)
    )

    diff_color = utils.get_color(props, ["diffuse_color", "diffcolor"], (0.5, 0.5, 0.5, 1.0))
    if t_diff:
        curr_col = t_diff.outputs['Color']
        if mode_flags["is_alpha"] or mode_flags["is_additive"]:
            links.new(t_diff.outputs['Alpha'], node_bsdf.inputs['Alpha'])
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_color
        rgb_n.location = (-600, 300)
        curr_col = rgb_n.outputs[0]

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-350, 50)

    m_vcol = nodes.new('ShaderNodeMix')
    m_vcol.data_type = 'RGBA'
    m_vcol.blend_type = 'MULTIPLY'
    m_vcol.inputs[0].default_value = 1.0
    m_vcol.location = (-100, 200)
    links.new(curr_col, m_vcol.inputs[6])
    links.new(a_col.outputs['Color'], m_vcol.inputs[7])
    curr_col = m_vcol.outputs[2]

    paint_str = utils.get_float(props, ["diffuse_paintstr"], 1.0)
    curr_col, smooth_sock, metal_sock, _ = utils.apply_diffuse_paint_layer(
        nodes, links, t_paint, paint_str, curr_col, smooth_sock, metal_sock, is_p2=False, location=(350, 350)
    )

    final_color_sock = utils.add_global_color_tweaks(
        nodes, links, curr_col, gamma_val=0.85, sat_val=0.95, location=(900, 200)
    )
    links.new(final_color_sock, node_bsdf.inputs['Base Color'])

    norm_str = utils.get_float(props, ["normalstr"], 1.0)
    normal_out = utils.build_normal_map(nodes, links, t_norm, norm_str=norm_str, location=(700, -500))
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    utils.connect_smooth_metal_to_bsdf(
        nodes, links, node_bsdf, smooth_sock, metal_sock, props=props, location=(1200, -150)
    )
    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
