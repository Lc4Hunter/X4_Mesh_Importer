from . import x4_shader_utils as utils


def build_xu_glass_common(
    mat,
    props,
    root_path,
    shader_name="xu_glass",
    blend_mode="ALPHA8_SINGLE",
    with_ambient_boost=False,
    unpack_gz=False,
    keep_unpacked=True,
):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = shader_name
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    utils.setup_blend_mode(mat, blend_mode or "ALPHA8", default_opaque=False, prefer_hashed=False)
    try:
        mat.use_screen_refraction = True
    except AttributeError:
        pass

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (1600, 0)

    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (1200, 0)
    node_bsdf.inputs['IOR'].default_value = 1.45
    if 'Transmission Weight' in node_bsdf.inputs:
        node_bsdf.inputs['Transmission Weight'].default_value = 0.25 if with_ambient_boost else 0.1
    elif 'Transmission' in node_bsdf.inputs:
        node_bsdf.inputs['Transmission'].default_value = 0.25 if with_ambient_boost else 0.1

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-900, 350), mat=mat
    )
    t_spec = utils.add_tex(
        nodes, links, props, root_path, ["specular_map", "smooth_map"],
        is_data=True, tiling=utils.get_tiling(props, "specular", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-900, 0), mat=mat
    )
    t_occ = utils.add_tex(
        nodes, links, props, root_path, "occlusion_map",
        is_data=True, tiling=utils.get_tiling(props, "occlusion", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-900, -300), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-400, -550), mat=mat
    )
    t_norm_noise = utils.add_tex(
        nodes, links, props, root_path, ["normal_noise_map", "normal_detail_map"],
        is_data=True, tiling=utils.get_tiling(props, "normal_noise", 3.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-400, -850), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (0.35, 0.4, 0.45, 0.25))
    diff_str = utils.get_float(props, ["diffusestr"], 1.0)
    diff_light_str = utils.get_float(props, ["mat_diff_light_str"], 1.0)
    tot_diff_mul = max(0.0, diff_str * (diff_light_str if not with_ambient_boost else max(1.0, diff_light_str)))

    if t_diff:
        if abs(tot_diff_mul - 1.0) > 1e-4:
            m_d = nodes.new('ShaderNodeMix')
            m_d.data_type = 'RGBA'
            m_d.blend_type = 'MULTIPLY'
            m_d.inputs[0].default_value = 1.0
            m_d.inputs[7].default_value = (tot_diff_mul, tot_diff_mul, tot_diff_mul, 1.0)
            m_d.location = (-450, 350)
            links.new(t_diff.outputs['Color'], m_d.inputs[6])
            curr_col = m_d.outputs[2]
        else:
            curr_col = t_diff.outputs['Color']
        curr_alp = t_diff.outputs['Alpha']
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = (
            diff_col[0] * tot_diff_mul,
            diff_col[1] * tot_diff_mul,
            diff_col[2] * tot_diff_mul,
            1.0,
        )
        rgb_n.location = (-450, 350)
        curr_col = rgb_n.outputs[0]

        val_a = nodes.new('ShaderNodeValue')
        val_a.outputs[0].default_value = diff_col[3] if diff_col[3] < 1.0 else 0.28
        val_a.location = (-450, 180)
        curr_alp = val_a.outputs[0]

    if t_occ is not None:
        occ_str = min(1.0, max(0.0, utils.get_float(props, ["occlusionstr"], 1.0)))
        m_occ = nodes.new('ShaderNodeMix')
        m_occ.data_type = 'RGBA'
        m_occ.blend_type = 'MULTIPLY'
        m_occ.inputs[0].default_value = occ_str
        m_occ.location = (-100, 300)
        links.new(curr_col, m_occ.inputs[6])
        links.new(t_occ.outputs['Color'], m_occ.inputs[7])
        curr_col = m_occ.outputs[2]

    spec_str = utils.get_float(props, ["specularstr"], 1.0)
    if t_spec is not None:
        sep_s = nodes.new('ShaderNodeSeparateColor')
        sep_s.location = (-450, 0)
        links.new(t_spec.outputs['Color'], sep_s.inputs['Color'])

        mul_s = nodes.new('ShaderNodeMath')
        mul_s.operation = 'MULTIPLY'
        mul_s.use_clamp = True
        mul_s.inputs[1].default_value = spec_str
        mul_s.location = (-220, 0)
        links.new(sep_s.outputs['Red'], mul_s.inputs[0])

        inv_r = nodes.new('ShaderNodeMath')
        inv_r.operation = 'SUBTRACT'
        inv_r.use_clamp = True
        inv_r.inputs[0].default_value = 1.0
        inv_r.location = (20, 0)
        links.new(mul_s.outputs[0], inv_r.inputs[1])
        links.new(inv_r.outputs[0], node_bsdf.inputs['Roughness'])
    else:
        node_bsdf.inputs['Roughness'].default_value = 0.08

    norm_str = utils.get_float(props, ["normalstr"], 1.0)
    noise_str = utils.get_float(props, ["normal_noisestr", "normal_detailstr"], 0.5)
    normal_out = utils.build_normal_map(
        nodes, links, t_norm, norm_str=norm_str,
        t_norm_det=t_norm_noise, norm_det_str=noise_str, location=(350, -550)
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    links.new(curr_col, node_bsdf.inputs['Base Color'])
    links.new(curr_alp, node_bsdf.inputs['Alpha'])
    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat


def build_shader(mat, props, root_path, blend_mode="ALPHA8_SINGLE", unpack_gz=False, keep_unpacked=True, **kwargs):
    return build_xu_glass_common(
        mat, props, root_path,
        shader_name="xu_glass",
        blend_mode=blend_mode,
        with_ambient_boost=False,
        unpack_gz=unpack_gz,
        keep_unpacked=keep_unpacked,
    )
