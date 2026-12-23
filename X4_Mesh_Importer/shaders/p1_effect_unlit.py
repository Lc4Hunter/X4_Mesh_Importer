from . import x4_shader_utils as utils


def _uv_name_from_index(idx):
    if idx == 2:
        return "uv2"
    if idx == 3:
        return "uv3"
    return "uv1"


def _apply_value_controls_rgba(nodes, links, col_sock, invert, exp_val, strength, loc):
    curr = col_sock
    x, y = loc
    if invert > 0.0:
        inv_n = nodes.new('ShaderNodeInvert')
        inv_n.inputs['Fac'].default_value = 1.0
        inv_n.location = (x, y)
        links.new(curr, inv_n.inputs['Color'])
        curr = inv_n.outputs['Color']
        x += 160
    if exp_val > 0.0 and abs(exp_val - 1.0) > 1e-4:
        gam_n = nodes.new('ShaderNodeGamma')
        gam_n.inputs['Gamma'].default_value = exp_val
        gam_n.location = (x, y)
        links.new(curr, gam_n.inputs['Color'])
        curr = gam_n.outputs['Color']
        x += 160
    if abs(strength - 1.0) > 1e-4:
        mul_n = nodes.new('ShaderNodeMix')
        mul_n.data_type = 'RGBA'
        mul_n.blend_type = 'MULTIPLY'
        mul_n.inputs[0].default_value = 1.0
        mul_n.inputs[7].default_value = (strength, strength, strength, 1.0)
        mul_n.location = (x, y)
        links.new(curr, mul_n.inputs[6])
        curr = mul_n.outputs[2]
    return curr


def _apply_value_controls_float(nodes, links, val_sock, invert, exp_val, strength, loc):
    curr = val_sock
    x, y = loc
    if invert > 0.0:
        sub_n = nodes.new('ShaderNodeMath')
        sub_n.operation = 'SUBTRACT'
        sub_n.inputs[0].default_value = 1.0
        sub_n.location = (x, y)
        links.new(curr, sub_n.inputs[1])
        curr = sub_n.outputs[0]
        x += 150
    if exp_val > 0.0 and abs(exp_val - 1.0) > 1e-4:
        pow_n = nodes.new('ShaderNodeMath')
        pow_n.operation = 'POWER'
        pow_n.inputs[1].default_value = exp_val
        pow_n.location = (x, y)
        links.new(curr, pow_n.inputs[0])
        curr = pow_n.outputs[0]
        x += 150
    if abs(strength - 1.0) > 1e-4:
        mul_n = nodes.new('ShaderNodeMath')
        mul_n.operation = 'MULTIPLY'
        mul_n.inputs[1].default_value = strength
        mul_n.location = (x, y)
        links.new(curr, mul_n.inputs[0])
        curr = mul_n.outputs[0]
    return curr


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_effect_unlit"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ADDITIVE", default_opaque=False, prefer_hashed=False)

    base_col_val = utils.get_color(props, ["color_diffuse", "diffuse_color"], (0.0, 0.0, 0.0, 1.0))
    rgb_base = nodes.new('ShaderNodeRGB')
    rgb_base.outputs[0].default_value = base_col_val
    rgb_base.location = (-1400, 500)
    curr_col = rgb_base.outputs[0]

    b_map = {
        1: 'MULTIPLY',
        2: 'ADD',
        3: 'SUBTRACT',
        4: 'SCREEN',
        5: 'OVERLAY',
        6: 'MIX',
        7: 'DIFFERENCE',
    }

    diff_specs = (
        ("diffuse_map", "diffuse", "dblend1", 1, 350),
        ("diffuse2_map", "diffuse2", "dblend2", 1, 50),
        ("diffuse3_map", "diffuse3", "dblend3", 1, -250),
    )
    for map_key, prefix, blend_key, def_uv, y_pos in diff_specs:
        uv_idx = utils.get_int(props, [f"{prefix}_uv"], def_uv)
        t_node = utils.add_tex(
            nodes, links, props, root_path, map_key,
            is_data=False, tiling=utils.get_tiling(props, prefix, 1.0),
            uv_name=_uv_name_from_index(uv_idx),
            unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1400, y_pos), mat=mat
        )
        if t_node is not None:
            inv_v = utils.get_float(props, [f"{prefix}_invert"], 0.0)
            exp_v = utils.get_float(props, [f"{prefix}_exp"], 1.0)
            str_v = utils.get_float(props, [f"{prefix}_str", f"{prefix}str"], 1.0)
            b_mode = utils.get_int(props, [blend_key], 2 if prefix == "diffuse" else 1)

            lyr_col = _apply_value_controls_rgba(nodes, links, t_node.outputs['Color'], inv_v, exp_v, str_v, (-1050, y_pos))
            lyr_alp = _apply_value_controls_float(nodes, links, t_node.outputs['Alpha'], inv_v, exp_v, str_v, (-1050, y_pos - 140))

            clamp_a = nodes.new('ShaderNodeMath')
            clamp_a.operation = 'MINIMUM'
            clamp_a.use_clamp = True
            clamp_a.inputs[1].default_value = 1.0
            clamp_a.location = (-600, y_pos - 140)
            links.new(lyr_alp, clamp_a.inputs[0])

            m_blend = nodes.new('ShaderNodeMix')
            m_blend.data_type = 'RGBA'
            m_blend.blend_type = b_map.get(b_mode, 'MULTIPLY')
            m_blend.location = (-400, y_pos)
            if b_mode == 6:
                mul_half = nodes.new('ShaderNodeMath')
                mul_half.operation = 'MULTIPLY'
                mul_half.inputs[1].default_value = 0.5
                mul_half.location = (-500, y_pos - 140)
                links.new(clamp_a.outputs[0], mul_half.inputs[0])
                links.new(mul_half.outputs[0], m_blend.inputs[0])
            else:
                links.new(clamp_a.outputs[0], m_blend.inputs[0])
            links.new(curr_col, m_blend.inputs[6])
            links.new(lyr_col, m_blend.inputs[7])
            curr_col = m_blend.outputs[2]

    alpha_sock = None
    for idx, prefix in enumerate(("alpha1", "alpha2", "alpha3")):
        uv_idx = utils.get_int(props, [f"{prefix}_uv"], 1)
        t_a = utils.add_tex(
            nodes, links, props, root_path, f"{prefix}_map",
            is_data=True, tiling=utils.get_tiling(props, prefix, 1.0),
            uv_name=_uv_name_from_index(uv_idx),
            unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1400, -600 - idx * 240), mat=mat
        )
        if t_a is not None:
            sep_g = nodes.new('ShaderNodeSeparateColor')
            sep_g.location = (-1100, -600 - idx * 240)
            links.new(t_a.outputs['Color'], sep_g.inputs['Color'])

            inv_v = utils.get_float(props, [f"{prefix}_invert"], 0.0)
            exp_v = utils.get_float(props, [f"{prefix}_exp"], 1.0)
            str_v = utils.get_float(props, [f"{prefix}_str", f"{prefix}str"], 1.0)
            a_ctrl = _apply_value_controls_float(
                nodes, links, sep_g.outputs['Green'], inv_v, exp_v, str_v, (-900, -600 - idx * 240)
            )
            if alpha_sock is None:
                alpha_sock = a_ctrl
            else:
                m_amul = nodes.new('ShaderNodeMath')
                m_amul.operation = 'MULTIPLY'
                m_amul.use_clamp = True
                m_amul.location = (-350, -700 - idx * 120)
                links.new(alpha_sock, m_amul.inputs[0])
                links.new(a_ctrl, m_amul.inputs[1])
                alpha_sock = m_amul.outputs[0]

    if alpha_sock is None:
        v_one = nodes.new('ShaderNodeValue')
        v_one.outputs[0].default_value = 1.0
        v_one.location = (-350, -600)
        alpha_sock = v_one.outputs[0]

    glow_col = utils.get_color(props, ["color_glow"], (1.0, 1.0, 1.0, 1.0))
    glow_uv = utils.get_int(props, ["glow_uv"], 1)
    t_glow = utils.add_tex(
        nodes, links, props, root_path, "color_glow_map",
        is_data=False, tiling=utils.get_tiling(props, "color_glow", 1.0),
        uv_name=_uv_name_from_index(glow_uv),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-500, -350), mat=mat
    )
    use_grad = utils.get_float(props, ["use_glow_gradient"], 0.0) > 0.0
    t_grad = None
    if use_grad:
        grad_idx = utils.get_float(props, ["index"], 0.0)
        v_coord = (grad_idx + 0.5) / 16.0
        if t_glow is not None:
            sep_gl = nodes.new('ShaderNodeSeparateColor')
            sep_gl.location = (-220, -350)
            links.new(t_glow.outputs['Color'], sep_gl.inputs['Color'])
            g_val = _apply_value_controls_float(
                nodes, links, sep_gl.outputs['Red'],
                utils.get_float(props, ["glow_invert"], 0.0),
                utils.get_float(props, ["glow_exp"], 1.0),
                utils.get_float(props, ["glow_str", "color_glowstr"], 1.0),
                (-40, -350),
            )
            comb_grad = nodes.new('ShaderNodeCombineXYZ')
            comb_grad.inputs['Y'].default_value = v_coord
            comb_grad.location = (260, -350)
            links.new(g_val, comb_grad.inputs['X'])
            t_grad = utils.add_tex(
                nodes, links, props, root_path, "gradient_map",
                is_data=False, uv_socket=comb_grad.outputs['Vector'],
                unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(440, -350), mat=mat
            )

    if t_grad is not None:
        m_gl = nodes.new('ShaderNodeMix')
        m_gl.data_type = 'RGBA'
        m_gl.blend_type = 'MULTIPLY'
        m_gl.inputs[0].default_value = 1.0
        m_gl.inputs[7].default_value = glow_col
        m_gl.location = (720, -250)
        links.new(t_grad.outputs['Color'], m_gl.inputs[6])
        glow_sock = m_gl.outputs[2]
    elif t_glow is not None:
        g_rgb = _apply_value_controls_rgba(
            nodes, links, t_glow.outputs['Color'],
            utils.get_float(props, ["glow_invert"], 0.0),
            utils.get_float(props, ["glow_exp"], 1.0),
            utils.get_float(props, ["glow_str", "color_glowstr"], 1.0),
            (0, -350),
        )
        m_gl = nodes.new('ShaderNodeMix')
        m_gl.data_type = 'RGBA'
        m_gl.blend_type = 'MULTIPLY'
        m_gl.inputs[0].default_value = 1.0
        m_gl.inputs[7].default_value = glow_col
        m_gl.location = (520, -250)
        links.new(g_rgb, m_gl.inputs[6])
        glow_sock = m_gl.outputs[2]
    else:
        rgb_gl = nodes.new('ShaderNodeRGB')
        rgb_gl.outputs[0].default_value = glow_col
        rgb_gl.location = (520, -250)
        glow_sock = rgb_gl.outputs[0]

    m_apply_glow = nodes.new('ShaderNodeMix')
    m_apply_glow.data_type = 'RGBA'
    m_apply_glow.blend_type = 'MULTIPLY'
    m_apply_glow.inputs[0].default_value = 1.0
    m_apply_glow.location = (920, 100)
    links.new(curr_col, m_apply_glow.inputs[6])
    links.new(glow_sock, m_apply_glow.inputs[7])
    curr_col = m_apply_glow.outputs[2]

    if utils.mat_has_vcol_layer(mat, "col"):
        a_col = nodes.new('ShaderNodeAttribute')
        a_col.attribute_name = "col"
        a_col.location = (700, 320)

        m_vcol = nodes.new('ShaderNodeMix')
        m_vcol.data_type = 'RGBA'
        m_vcol.blend_type = 'MULTIPLY'
        m_vcol.inputs[0].default_value = 1.0
        m_vcol.location = (1120, 150)
        links.new(curr_col, m_vcol.inputs[6])
        links.new(a_col.outputs['Color'], m_vcol.inputs[7])
        curr_col = m_vcol.outputs[2]

    brightness = utils.get_float(props, ["brightness"], 1.0)
    user_alpha = utils.get_float(props, ["useralphascale"], 1.0)
    tot_scale = brightness * user_alpha
    if abs(tot_scale - 1.0) > 1e-4:
        m_br = nodes.new('ShaderNodeMix')
        m_br.data_type = 'RGBA'
        m_br.blend_type = 'MULTIPLY'
        m_br.inputs[0].default_value = 1.0
        m_br.inputs[7].default_value = (tot_scale, tot_scale, tot_scale, 1.0)
        m_br.location = (1320, 150)
        links.new(curr_col, m_br.inputs[6])
        curr_col = m_br.outputs[2]

    utils.build_unlit_output(nodes, links, curr_col, alpha_sock, mode_flags, location=(1580, 100))
    return mat
