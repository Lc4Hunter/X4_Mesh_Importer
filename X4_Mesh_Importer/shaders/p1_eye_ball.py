from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_eye_ball"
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
    t_norm_det = utils.add_tex(
        nodes, links, props, root_path, "normal_detail_map",
        is_data=True, tiling=utils.get_tiling(props, "normal_detail", 3.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(200, -800), mat=mat
    )

    smooth_sock, metal_sock = utils.build_smooth_metal_sockets(
        nodes, links, props, t_smooth, t_metal,
        default_smooth=0.85, default_metal=0.0, location=(-500, -250)
    )

    diff_color = utils.get_color(props, ["diffuse_color"], (0.5, 0.5, 0.5, 1.0))
    diff_str = utils.get_float(props, ["diffusestr"], 1.0)
    if t_diff:
        curr_col = t_diff.outputs['Color']
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_color
        rgb_n.location = (-600, 300)
        curr_col = rgb_n.outputs[0]

    e_bright = utils.get_float(props, ["eyeball_brightness_shift"], 1.0) * diff_str
    e_cont = utils.get_float(props, ["eyeball_contrast_shift"], 1.0)
    e_sat = utils.get_float(props, ["eyeball_saturation_shift"], 1.0)
    e_hue = utils.get_float(props, ["eyeball_hue_shift"], 0.0)
    curr_col = utils.apply_color_matrix_nodes(
        nodes, links, curr_col, e_bright, e_cont, e_sat, e_hue, location=(-350, 300)
    )

    final_color_sock = utils.add_global_color_tweaks(
        nodes, links, curr_col, gamma_val=1.0, sat_val=1.0, location=(900, 250)
    )
    links.new(final_color_sock, node_bsdf.inputs['Base Color'])

    if 'Coat Weight' in node_bsdf.inputs:
        node_bsdf.inputs['Coat Weight'].default_value = 0.25
        node_bsdf.inputs['Coat Roughness'].default_value = 0.02
    elif 'Clearcoat' in node_bsdf.inputs:
        node_bsdf.inputs['Clearcoat'].default_value = 0.25
        node_bsdf.inputs['Clearcoat Roughness'].default_value = 0.02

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
        nodes, links, node_bsdf, smooth_sock, metal_sock, props=props,
        smooth_scale=1.0, metal_scale=1.0, specular_val=0.5, location=(1500, -150)
    )

    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
