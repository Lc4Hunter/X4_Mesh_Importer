from . import x4_shader_utils as utils


def build_fogging_unlit_common(
    mat,
    props,
    root_path,
    shader_name="xu_effects_fogging_unlit",
    blend_mode="ALPHA8_OVERLAY",
    max_layers=4,
    darken=False,
    unpack_gz=False,
    keep_unpacked=True,
):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = shader_name
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ALPHA8", default_opaque=False, prefer_hashed=False)
    mat.use_backface_culling = False

    layer_defs = (
        ("diffuse_map", "diffuse", "diffusestr", "uv1", 400),
        ("diffuse2_map", "diffuse2", "diffuse2str", "uv2", 120),
        ("diffuse3_map", "diffuse3", "diffuse3str", "uv3", -160),
        ("diffuse4_map", "diffuse4", "diffuse4str", "uv4", -440),
    )[:max_layers]

    diff_col = utils.get_color(props, ["diffuse_color"], (0.6, 0.65, 0.75, 1.0))
    dyn_col = utils.get_color(props, ["dynamic_base_color", "color_emissive"], (0.5, 0.55, 0.65, 1.0))
    user_alpha = utils.get_float(props, ["useralphascale"], 1.0)

    curr_col = None
    curr_alp = None

    for idx, (map_key, til_base, str_key, uv_nm, y_pos) in enumerate(layer_defs):
        t_node = utils.add_tex(
            nodes, links, props, root_path, map_key,
            is_data=False, tiling=utils.get_tiling(props, til_base, 1.0),
            uv_name=uv_nm, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1100, y_pos), mat=mat
        )
        if t_node is None:
            continue
        l_str = utils.get_float(props, [str_key], 1.0)
        if abs(l_str - 1.0) > 1e-4:
            m_s = nodes.new('ShaderNodeMix')
            m_s.data_type = 'RGBA'
            m_s.blend_type = 'MULTIPLY'
            m_s.inputs[0].default_value = 1.0
            m_s.inputs[7].default_value = (l_str, l_str, l_str, 1.0)
            m_s.location = (-780, y_pos)
            links.new(t_node.outputs['Color'], m_s.inputs[6])
            l_col = m_s.outputs[2]
        else:
            l_col = t_node.outputs['Color']

        if curr_col is None:
            curr_col = l_col
            curr_alp = t_node.outputs['Alpha']
        else:
            m_mul = nodes.new('ShaderNodeMix')
            m_mul.data_type = 'RGBA'
            m_mul.blend_type = 'MULTIPLY'
            m_mul.inputs[0].default_value = 1.0
            m_mul.location = (-500 + idx * 140, y_pos + 120)
            links.new(curr_col, m_mul.inputs[6])
            links.new(l_col, m_mul.inputs[7])
            curr_col = m_mul.outputs[2]

            m_am = nodes.new('ShaderNodeMath')
            m_am.operation = 'MULTIPLY'
            m_am.use_clamp = True
            m_am.location = (-500 + idx * 140, y_pos - 40)
            links.new(curr_alp, m_am.inputs[0])
            links.new(t_node.outputs['Alpha'], m_am.inputs[1])
            curr_alp = m_am.outputs[0]

    if curr_col is None:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_col
        rgb_n.location = (-500, 250)
        curr_col = rgb_n.outputs[0]

        val_a = nodes.new('ShaderNodeValue')
        val_a.outputs[0].default_value = diff_col[3]
        val_a.location = (-500, 80)
        curr_alp = val_a.outputs[0]

    rgb2bw = nodes.new('ShaderNodeRGBToBW')
    rgb2bw.location = (60, -80)
    links.new(curr_col, rgb2bw.inputs['Color'])

    mul_lum = nodes.new('ShaderNodeMath')
    mul_lum.operation = 'MULTIPLY'
    mul_lum.use_clamp = True
    mul_lum.inputs[1].default_value = 2.0 * user_alpha * (0.5 if not darken else 0.7)
    mul_lum.location = (240, -80)
    links.new(rgb2bw.outputs['Val'], mul_lum.inputs[0])

    mul_fa = nodes.new('ShaderNodeMath')
    mul_fa.operation = 'MULTIPLY'
    mul_fa.use_clamp = True
    mul_fa.location = (420, -80)
    links.new(curr_alp, mul_fa.inputs[0])
    links.new(mul_lum.outputs[0], mul_fa.inputs[1])
    final_alp = mul_fa.outputs[0]

    m_tint = nodes.new('ShaderNodeMix')
    m_tint.data_type = 'RGBA'
    m_tint.blend_type = 'MIX'
    m_tint.inputs[0].default_value = 0.35 if not darken else 0.65
    m_tint.inputs[6].default_value = (
        dyn_col[0] * (0.35 if darken else 1.0),
        dyn_col[1] * (0.35 if darken else 1.0),
        dyn_col[2] * (0.35 if darken else 1.0),
        1.0,
    )
    m_tint.location = (240, 220)
    links.new(curr_col, m_tint.inputs[7])

    m_dyn = nodes.new('ShaderNodeMix')
    m_dyn.data_type = 'RGBA'
    m_dyn.blend_type = 'MULTIPLY'
    m_dyn.inputs[0].default_value = 1.0
    m_dyn.inputs[7].default_value = dyn_col
    m_dyn.location = (440, 220)
    links.new(m_tint.outputs[2], m_dyn.inputs[6])

    utils.build_unlit_output(nodes, links, m_dyn.outputs[2], final_alp, mode_flags, location=(700, 140))
    return mat


def build_shader(mat, props, root_path, blend_mode="ALPHA8_OVERLAY", unpack_gz=False, keep_unpacked=True, **kwargs):
    return build_fogging_unlit_common(
        mat, props, root_path,
        shader_name="xu_effects_fogging_unlit",
        blend_mode=blend_mode,
        max_layers=4,
        darken=False,
        unpack_gz=unpack_gz,
        keep_unpacked=keep_unpacked,
    )

