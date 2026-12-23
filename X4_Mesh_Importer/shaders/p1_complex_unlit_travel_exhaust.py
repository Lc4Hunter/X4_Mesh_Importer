from . import x4_shader_utils as utils


def _make_panned_uv(nodes, links, mat, uv_name, random_sock, time_sock, speed_u, speed_v, location=(0, 0)):
    lx, ly = location
    if uv_name and uv_name != "uv1" and utils.mat_has_uv_layer(mat, uv_name):
        uv_src = nodes.new('ShaderNodeUVMap')
        uv_src.uv_map = uv_name
        uv_src.location = (lx, ly)
        base_uv = uv_src.outputs['UV']
    else:
        uv_src = nodes.new('ShaderNodeTexCoord')
        uv_src.location = (lx, ly)
        base_uv = uv_src.outputs['UV']

    mul_u = nodes.new('ShaderNodeMath')
    mul_u.operation = 'MULTIPLY'
    mul_u.inputs[1].default_value = speed_u
    mul_u.location = (lx + 180, ly - 140)
    links.new(time_sock, mul_u.inputs[0])

    add_u = nodes.new('ShaderNodeMath')
    add_u.operation = 'ADD'
    add_u.location = (lx + 360, ly - 140)
    links.new(random_sock, add_u.inputs[0])
    links.new(mul_u.outputs[0], add_u.inputs[1])

    mul_v = nodes.new('ShaderNodeMath')
    mul_v.operation = 'MULTIPLY'
    mul_v.inputs[1].default_value = speed_v
    mul_v.location = (lx + 180, ly - 300)
    links.new(time_sock, mul_v.inputs[0])

    sub_v = nodes.new('ShaderNodeMath')
    sub_v.operation = 'SUBTRACT'
    sub_v.location = (lx + 360, ly - 300)
    links.new(random_sock, sub_v.inputs[0])
    links.new(mul_v.outputs[0], sub_v.inputs[1])

    comb_off = nodes.new('ShaderNodeCombineXYZ')
    comb_off.location = (lx + 540, ly - 200)
    links.new(add_u.outputs[0], comb_off.inputs['X'])
    links.new(sub_v.outputs[0], comb_off.inputs['Y'])

    vec_add = nodes.new('ShaderNodeVectorMath')
    vec_add.operation = 'ADD'
    vec_add.location = (lx + 720, ly)
    links.new(base_uv, vec_add.inputs[0])
    links.new(comb_off.outputs['Vector'], vec_add.inputs[1])
    return vec_add.outputs['Vector']


def _build_texture_layer(nodes, links, tex_node, color, invert, strength, power, location=(0, 0)):
    lx, ly = location
    curr = tex_node.outputs['Color']

    if abs(color[0] - 1.0) > 1e-4 or abs(color[1] - 1.0) > 1e-4 or abs(color[2] - 1.0) > 1e-4:
        m_col = nodes.new('ShaderNodeMix')
        m_col.data_type = 'RGBA'
        m_col.blend_type = 'MULTIPLY'
        m_col.inputs[0].default_value = 1.0
        m_col.inputs[7].default_value = color
        m_col.location = (lx, ly)
        links.new(curr, m_col.inputs[6])
        curr = m_col.outputs[2]
        lx += 180

    if invert > 0.0:
        inv_n = nodes.new('ShaderNodeVectorMath')
        inv_n.operation = 'SUBTRACT'
        inv_n.inputs[0].default_value = (1.0, 1.0, 1.0)
        inv_n.location = (lx, ly)
        links.new(curr, inv_n.inputs[1])
        curr = inv_n.outputs['Vector']
        lx += 180

    if abs(power - 1.0) > 1e-4:
        gam = nodes.new('ShaderNodeGamma')
        gam.inputs['Gamma'].default_value = max(0.001, power)
        gam.location = (lx, ly)
        links.new(curr, gam.inputs['Color'])
        curr = gam.outputs['Color']
        lx += 180

    scale_n = nodes.new('ShaderNodeVectorMath')
    scale_n.operation = 'SCALE'
    scale_n.inputs['Scale'].default_value = strength
    scale_n.location = (lx, ly)
    links.new(curr, scale_n.inputs[0])
    return scale_n.outputs['Vector']


def _build_fresnel_term(nodes, links, fresnel_base_sock, power, power_fade, invert, min_val, density_sock, location=(0, 0)):
    if power <= 0.0:
        return None

    lx, ly = location
    x_sock = fresnel_base_sock
    if invert > 0.0:
        inv_sub = nodes.new('ShaderNodeMath')
        inv_sub.operation = 'SUBTRACT'
        inv_sub.inputs[0].default_value = 1.0
        inv_sub.location = (lx, ly - 150)
        links.new(fresnel_base_sock, inv_sub.inputs[1])

        inv_mix = nodes.new('ShaderNodeMix')
        inv_mix.data_type = 'FLOAT'
        inv_mix.clamp_factor = True
        inv_mix.location = (lx + 180, ly)
        links.new(density_sock, inv_mix.inputs[0])
        links.new(fresnel_base_sock, inv_mix.inputs[2])
        links.new(inv_sub.outputs[0], inv_mix.inputs[3])
        x_sock = inv_mix.outputs[0]
        lx += 360

    pow_mix = nodes.new('ShaderNodeMix')
    pow_mix.data_type = 'FLOAT'
    pow_mix.clamp_factor = True
    pow_mix.inputs[2].default_value = power_fade
    pow_mix.inputs[3].default_value = power
    pow_mix.location = (lx, ly - 150)
    links.new(density_sock, pow_mix.inputs[0])

    math_pow = nodes.new('ShaderNodeMath')
    math_pow.operation = 'POWER'
    math_pow.use_clamp = True
    math_pow.location = (lx + 180, ly)
    links.new(x_sock, math_pow.inputs[0])
    links.new(pow_mix.outputs[0], math_pow.inputs[1])

    out_sock = math_pow.outputs[0]
    if abs(min_val) > 1e-5:
        m_add = nodes.new('ShaderNodeMath')
        m_add.operation = 'MULTIPLY_ADD'
        m_add.inputs[1].default_value = 1.0 - min_val
        m_add.inputs[2].default_value = min_val
        m_add.location = (lx + 360, ly)
        links.new(out_sock, m_add.inputs[0])
        out_sock = m_add.outputs[0]

    return out_sock


def _build_speed_fade(nodes, links, fwd_speed_sock, max_speed_sock, speed_min, speed_fadein, speed_max, location=(0, 0)):
    lx, ly = location

    div_int = nodes.new('ShaderNodeMath')
    div_int.operation = 'DIVIDE'
    div_int.inputs[1].default_value = 600.0
    div_int.location = (lx, ly)
    links.new(fwd_speed_sock, div_int.inputs[0])

    max_zero = nodes.new('ShaderNodeMath')
    max_zero.operation = 'MAXIMUM'
    max_zero.inputs[1].default_value = 0.0
    max_zero.location = (lx + 160, ly)
    links.new(div_int.outputs[0], max_zero.inputs[0])

    sqrt_spd = nodes.new('ShaderNodeMath')
    sqrt_spd.operation = 'POWER'
    sqrt_spd.inputs[1].default_value = 0.5
    sqrt_spd.location = (lx + 320, ly)
    links.new(max_zero.outputs[0], sqrt_spd.inputs[0])

    max_cap = nodes.new('ShaderNodeMath')
    max_cap.operation = 'MAXIMUM'
    max_cap.inputs[1].default_value = 1000.0
    max_cap.location = (lx, ly - 180)
    links.new(max_speed_sock, max_cap.inputs[0])

    div_norm = nodes.new('ShaderNodeMath')
    div_norm.operation = 'DIVIDE'
    div_norm.location = (lx + 160, ly - 180)
    links.new(fwd_speed_sock, div_norm.inputs[0])
    links.new(max_cap.outputs[0], div_norm.inputs[1])

    smooth_r = nodes.new('ShaderNodeMapRange')
    smooth_r.interpolation_type = 'SMOOTHSTEP'
    smooth_r.clamp = True
    smooth_r.inputs['From Min'].default_value = speed_min
    smooth_r.inputs['From Max'].default_value = max(speed_fadein, speed_min + 1e-4)
    smooth_r.inputs['To Min'].default_value = 0.0
    smooth_r.inputs['To Max'].default_value = 1.0
    smooth_r.location = (lx + 320, ly - 180)
    links.new(div_norm.outputs[0], smooth_r.inputs['Value'])

    mul_spd = nodes.new('ShaderNodeMath')
    mul_spd.operation = 'MULTIPLY'
    mul_spd.location = (lx + 520, ly - 80)
    links.new(sqrt_spd.outputs[0], mul_spd.inputs[0])
    links.new(smooth_r.outputs['Result'], mul_spd.inputs[1])

    clamp_max = nodes.new('ShaderNodeMath')
    clamp_max.operation = 'MINIMUM'
    clamp_max.inputs[1].default_value = max(0.0, speed_max)
    clamp_max.location = (lx + 700, ly - 80)
    links.new(mul_spd.outputs[0], clamp_max.inputs[0])

    return clamp_max.outputs[0]


def _setup_extended_clamp(tex_node, is_data=True):
    if tex_node is None:
        return
    tex_node.extension = 'EXTEND'
    if is_data and tex_node.image:
        tex_node.image.colorspace_settings.name = 'Non-Color'


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_complex_unlit_travel_exhaust"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ADDITIVE", default_opaque=False, prefer_hashed=False)
    mat.use_backface_culling = False

    time_node = nodes.new('ShaderNodeValue')
    time_node.name = "Time_Sec"
    time_node.label = "Time (Seconds)"
    time_node.outputs[0].default_value = 0.0
    time_node.location = (-2800, 600)
    try:
        drv = time_node.outputs[0].driver_add("default_value").driver
        drv.expression = "(frame - 1) / 24.0"
    except Exception:
        pass

    val_rand = nodes.new('ShaderNodeValue')
    val_rand.name = "Random_Value"
    val_rand.label = "Random Value"
    val_rand.outputs[0].default_value = utils.get_float(props, ['randomvalue'], 0.0)
    val_rand.location = (-2800, 440)

    val_fwd = nodes.new('ShaderNodeValue')
    val_fwd.name = "Forward_Speed"
    val_fwd.label = "Forward Speed (m/s)"
    val_fwd.outputs[0].default_value = utils.get_float(props, ['forwardspeed'], 3000.0)
    val_fwd.location = (-1200, -1050)

    val_max_fwd = nodes.new('ShaderNodeValue')
    val_max_fwd.name = "Max_Forward_Speed"
    val_max_fwd.label = "Max Forward Speed (m/s)"
    val_max_fwd.outputs[0].default_value = utils.get_float(props, ['maxforwardspeed'], 3000.0)
    val_max_fwd.location = (-1200, -1210)

    val_race_idx = nodes.new('ShaderNodeValue')
    val_race_idx.name = "Race_Index"
    val_race_idx.label = "Race Index (0-15)"
    val_race_idx.outputs[0].default_value = utils.get_float(props, ['index'], 0.0)
    val_race_idx.location = (-1400, -680)

    val_brightness = nodes.new('ShaderNodeValue')
    val_brightness.name = "Brightness_Value"
    val_brightness.label = "Brightness"
    val_brightness.outputs[0].default_value = utils.get_float(props, ['brightness'], 1.0)
    val_brightness.location = (500, 500)

    uv1_pan = _make_panned_uv(
        nodes, links, mat, "uv1",
        val_rand.outputs[0], time_node.outputs[0],
        utils.get_float(props, ['diffuse_speed_u'], 0.0),
        utils.get_float(props, ['diffuse_speed_v'], 0.0),
        location=(-2500, 500)
    )
    t_diff1 = utils.add_tex(
        nodes, links, props, root_path, ["diffuse_map", "diffuse1_map"],
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_name="uv1", uv_socket=uv1_pan,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked,
        location=(-1650, 500), mat=mat
    )

    uv2_pan = _make_panned_uv(
        nodes, links, mat, "uv2",
        val_rand.outputs[0], time_node.outputs[0],
        utils.get_float(props, ['diffuse2_speed_u'], 0.0),
        utils.get_float(props, ['diffuse2_speed_v'], 0.0),
        location=(-2500, 120)
    )
    t_diff2 = utils.add_tex(
        nodes, links, props, root_path, "diffuse2_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse2", 1.0),
        uv_name="uv2", uv_socket=uv2_pan,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked,
        location=(-1650, 120), mat=mat
    )

    if t_diff1:
        curr_col = _build_texture_layer(
            nodes, links, t_diff1,
            color=utils.get_color(props, ['diffuse_color'], (1.0, 1.0, 1.0, 1.0)),
            invert=utils.get_float(props, ['diffuse_invert'], 0.0),
            strength=utils.get_float(props, ['diffusestr', 'diffuse1str'], 1.0),
            power=utils.get_float(props, ['diffusepow'], 1.0),
            location=(-1250, 500)
        )
    else:
        default_col = nodes.new('ShaderNodeRGB')
        default_col.outputs[0].default_value = (1.0, 1.0, 1.0, 1.0)
        default_col.location = (-1250, 500)
        curr_col = default_col.outputs[0]

    if t_diff2:
        layer2_col = _build_texture_layer(
            nodes, links, t_diff2,
            color=utils.get_color(props, ['diffuse2_color'], (1.0, 1.0, 1.0, 1.0)),
            invert=utils.get_float(props, ['diffuse2_invert'], 0.0),
            strength=utils.get_float(props, ['diffuse2str'], 1.0),
            power=utils.get_float(props, ['diffuse2pow'], 1.0),
            location=(-1250, 120)
        )
        add_l2 = nodes.new('ShaderNodeVectorMath')
        add_l2.operation = 'ADD'
        add_l2.location = (-600, 340)
        links.new(curr_col, add_l2.inputs[0])
        links.new(layer2_col, add_l2.inputs[1])
        curr_col = add_l2.outputs['Vector']

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-2050, -320)

    pow_a_vert = nodes.new('ShaderNodeMath')
    pow_a_vert.operation = 'POWER'
    pow_a_vert.use_clamp = True
    pow_a_vert.inputs[1].default_value = 2.2
    pow_a_vert.location = (-1850, -380)
    links.new(a_col.outputs['Alpha'], pow_a_vert.inputs[0])

    pow_a_frag = nodes.new('ShaderNodeMath')
    pow_a_frag.operation = 'POWER'
    pow_a_frag.use_clamp = True
    pow_a_frag.inputs[1].default_value = 2.2
    pow_a_frag.location = (-1680, -380)
    links.new(pow_a_vert.outputs[0], pow_a_frag.inputs[0])
    coord_x_sock = pow_a_frag.outputs[0]

    density_sock = None
    has_grad2_prop = bool(utils.get_prop(props, ['gradient2_map'], ""))
    if has_grad2_prop:
        comb_g2 = nodes.new('ShaderNodeCombineXYZ')
        comb_g2.inputs['Y'].default_value = 0.5
        comb_g2.location = (-1450, -320)
        links.new(coord_x_sock, comb_g2.inputs['X'])

        t_grad2 = utils.add_tex(
            nodes, links, props, root_path, "gradient2_map",
            is_data=True, uv_socket=comb_g2.outputs['Vector'],
            unpack_gz=unpack_gz, keep_unpacked=keep_unpacked,
            location=(-1200, -320), mat=mat
        )
        _setup_extended_clamp(t_grad2, is_data=True)

        if t_grad2:
            sep_g2 = nodes.new('ShaderNodeSeparateColor')
            sep_g2.location = (-900, -320)
            links.new(t_grad2.outputs['Color'], sep_g2.inputs['Color'])
            density_sock = t_grad2.outputs['Alpha']

            max_dens_val = utils.get_float(props, ['max_density'], 0.5)
            max_lift = nodes.new('ShaderNodeVectorMath')
            max_lift.operation = 'MAXIMUM'
            max_lift.inputs[1].default_value = (max_dens_val, max_dens_val, max_dens_val)
            max_lift.location = (-600, 120)
            links.new(curr_col, max_lift.inputs[0])

            mix_lift = nodes.new('ShaderNodeMix')
            mix_lift.data_type = 'VECTOR'
            mix_lift.clamp_factor = True
            mix_lift.location = (-400, 260)
            links.new(sep_g2.outputs['Blue'], mix_lift.inputs[0])
            links.new(curr_col, mix_lift.inputs[4])
            links.new(max_lift.outputs['Vector'], mix_lift.inputs[5])

            comb_r = nodes.new('ShaderNodeCombineXYZ')
            comb_r.location = (-400, 40)
            links.new(sep_g2.outputs['Red'], comb_r.inputs['X'])
            links.new(sep_g2.outputs['Red'], comb_r.inputs['Y'])
            links.new(sep_g2.outputs['Red'], comb_r.inputs['Z'])

            sub_r = nodes.new('ShaderNodeVectorMath')
            sub_r.operation = 'SUBTRACT'
            sub_r.location = (-200, 240)
            links.new(mix_lift.outputs[1], sub_r.inputs[0])
            links.new(comb_r.outputs['Vector'], sub_r.inputs[1])

            mul_g = nodes.new('ShaderNodeVectorMath')
            mul_g.operation = 'SCALE'
            mul_g.location = (-20, 240)
            links.new(sub_r.outputs['Vector'], mul_g.inputs[0])
            links.new(sep_g2.outputs['Green'], mul_g.inputs['Scale'])

            sat_min = nodes.new('ShaderNodeVectorMath')
            sat_min.operation = 'MAXIMUM'
            sat_min.inputs[1].default_value = (0.0, 0.0, 0.0)
            sat_min.location = (160, 240)
            links.new(mul_g.outputs['Vector'], sat_min.inputs[0])

            sat_max = nodes.new('ShaderNodeVectorMath')
            sat_max.operation = 'MINIMUM'
            sat_max.inputs[1].default_value = (1.0, 1.0, 1.0)
            sat_max.location = (320, 240)
            links.new(sat_min.outputs['Vector'], sat_max.inputs[0])
            curr_col = sat_max.outputs['Vector']

    if density_sock is None:
        val_dens = nodes.new('ShaderNodeValue')
        val_dens.outputs[0].default_value = 1.0
        val_dens.location = (-900, -450)
        density_sock = val_dens.outputs[0]

    if utils.get_prop(props, ['gradient_map'], ""):
        sep_col = nodes.new('ShaderNodeSeparateColor')
        sep_col.location = (-1450, -560)
        links.new(a_col.outputs['Color'], sep_col.inputs['Color'])

        sub_race_u = nodes.new('ShaderNodeMath')
        sub_race_u.operation = 'SUBTRACT'
        sub_race_u.inputs[0].default_value = 1.0
        sub_race_u.location = (-1250, -560)
        links.new(coord_x_sock, sub_race_u.inputs[1])

        add_race_u = nodes.new('ShaderNodeMath')
        add_race_u.operation = 'ADD'
        add_race_u.location = (-1080, -560)
        links.new(sub_race_u.outputs[0], add_race_u.inputs[0])
        links.new(sep_col.outputs['Red'], add_race_u.inputs[1])

        half_race_u = nodes.new('ShaderNodeMath')
        half_race_u.operation = 'MULTIPLY'
        half_race_u.use_clamp = True
        half_race_u.inputs[1].default_value = 0.5
        half_race_u.location = (-910, -560)
        links.new(add_race_u.outputs[0], half_race_u.inputs[0])

        pow_race_u = nodes.new('ShaderNodeMath')
        pow_race_u.operation = 'POWER'
        pow_race_u.use_clamp = True
        pow_race_u.inputs[1].default_value = 0.75
        pow_race_u.location = (-740, -560)
        links.new(half_race_u.outputs[0], pow_race_u.inputs[0])

        add_idx = nodes.new('ShaderNodeMath')
        add_idx.operation = 'ADD'
        add_idx.inputs[1].default_value = 0.5
        add_idx.location = (-1200, -700)
        links.new(val_race_idx.outputs[0], add_idx.inputs[0])

        div_idx = nodes.new('ShaderNodeMath')
        div_idx.operation = 'DIVIDE'
        div_idx.inputs[1].default_value = 16.0
        div_idx.location = (-1020, -700)
        links.new(add_idx.outputs[0], div_idx.inputs[0])

        flip_y = nodes.new('ShaderNodeMath')
        flip_y.operation = 'SUBTRACT'
        flip_y.use_clamp = True
        flip_y.inputs[0].default_value = 1.0
        flip_y.location = (-840, -700)
        links.new(div_idx.outputs[0], flip_y.inputs[1])

        comb_race = nodes.new('ShaderNodeCombineXYZ')
        comb_race.location = (-560, -620)
        links.new(pow_race_u.outputs[0], comb_race.inputs['X'])
        links.new(flip_y.outputs[0], comb_race.inputs['Y'])

        t_race = utils.add_tex(
            nodes, links, props, root_path, "gradient_map",
            is_data=False, uv_socket=comb_race.outputs['Vector'],
            unpack_gz=unpack_gz, keep_unpacked=keep_unpacked,
            location=(-360, -620), mat=mat
        )
        _setup_extended_clamp(t_race, is_data=False)

        if t_race:
            m_race = nodes.new('ShaderNodeMix')
            m_race.data_type = 'RGBA'
            m_race.blend_type = 'MULTIPLY'
            m_race.inputs[0].default_value = 1.0
            m_race.location = (500, 240)
            links.new(curr_col, m_race.inputs[6])
            links.new(t_race.outputs['Color'], m_race.inputs[7])
            curr_col = m_race.outputs[2]

    has_vcol = utils.mat_has_vcol_layer(mat, "col")
    if has_vcol:
        div_tint = nodes.new('ShaderNodeMath')
        div_tint.operation = 'DIVIDE'
        div_tint.use_clamp = True
        div_tint.inputs[1].default_value = 10000.0
        div_tint.location = (-900, -900)
        links.new(val_fwd.outputs[0], div_tint.inputs[0])

        mix_tint = nodes.new('ShaderNodeMix')
        mix_tint.data_type = 'RGBA'
        mix_tint.clamp_factor = True
        mix_tint.inputs[6].default_value = (1.0, 0.8, 0.6, 1.0)
        mix_tint.inputs[7].default_value = (1.0, 1.1, 1.2, 1.0)
        mix_tint.location = (-700, -900)
        links.new(div_tint.outputs[0], mix_tint.inputs[0])

        m_vcol = nodes.new('ShaderNodeMix')
        m_vcol.data_type = 'RGBA'
        m_vcol.blend_type = 'MULTIPLY'
        m_vcol.inputs[0].default_value = 1.0
        m_vcol.location = (700, 240)
        links.new(curr_col, m_vcol.inputs[6])
        links.new(a_col.outputs['Color'], m_vcol.inputs[7])

        m_vtint = nodes.new('ShaderNodeMix')
        m_vtint.data_type = 'RGBA'
        m_vtint.blend_type = 'MULTIPLY'
        m_vtint.inputs[0].default_value = 1.0
        m_vtint.location = (880, 240)
        links.new(m_vcol.outputs[2], m_vtint.inputs[6])
        links.new(mix_tint.outputs[2], m_vtint.inputs[7])
        curr_col = m_vtint.outputs[2]

    mul_bright = nodes.new('ShaderNodeVectorMath')
    mul_bright.operation = 'SCALE'
    mul_bright.location = (1060, 240)
    links.new(curr_col, mul_bright.inputs[0])
    links.new(val_brightness.outputs[0], mul_bright.inputs['Scale'])
    curr_col = mul_bright.outputs['Vector']

    emis_col = utils.get_color(props, ['color_emissive'], (1.0, 1.0, 1.0, 1.0))
    if abs(emis_col[0] - 1.0) > 1e-4 or abs(emis_col[1] - 1.0) > 1e-4 or abs(emis_col[2] - 1.0) > 1e-4:
        m_emis = nodes.new('ShaderNodeMix')
        m_emis.data_type = 'RGBA'
        m_emis.blend_type = 'MULTIPLY'
        m_emis.inputs[0].default_value = 1.0
        m_emis.inputs[7].default_value = emis_col
        m_emis.location = (1240, 240)
        links.new(curr_col, m_emis.inputs[6])
        curr_col = m_emis.outputs[2]

    speed_fade_sock = _build_speed_fade(
        nodes, links,
        val_fwd.outputs[0], val_max_fwd.outputs[0],
        utils.get_float(props, ['speedscale_min'], 1.0),
        utils.get_float(props, ['speedscale_fadein'], 2.0),
        utils.get_float(props, ['speedscale_max'], 15.0),
        location=(-800, -1100)
    )
    fade_sock = speed_fade_sock

    user_alpha_scale = utils.get_float(props, ['useralphascale'], 1.0)
    if abs(user_alpha_scale - 1.0) > 1e-4:
        mul_u = nodes.new('ShaderNodeMath')
        mul_u.operation = 'MULTIPLY'
        mul_u.inputs[1].default_value = user_alpha_scale
        mul_u.location = (100, -1100)
        links.new(fade_sock, mul_u.inputs[0])
        fade_sock = mul_u.outputs[0]

    fres_str = utils.get_float(props, ['fresnel_strength'], 0.0)
    f1_pow = utils.get_float(props, ['fresnel1_power'], 0.0)
    f2_pow = utils.get_float(props, ['fresnel2_power'], 0.0)
    if fres_str > 0.0 and (f1_pow > 0.0 or f2_pow > 0.0):
        geo = nodes.new('ShaderNodeNewGeometry')
        geo.location = (-700, -1480)

        xf_norm = nodes.new('ShaderNodeVectorTransform')
        xf_norm.vector_type = 'NORMAL'
        xf_norm.convert_from = 'WORLD'
        xf_norm.convert_to = 'OBJECT'
        xf_norm.location = (-500, -1420)
        links.new(geo.outputs['Normal'], xf_norm.inputs['Vector'])

        n_norm = nodes.new('ShaderNodeVectorMath')
        n_norm.operation = 'NORMALIZE'
        n_norm.location = (-320, -1420)
        links.new(xf_norm.outputs['Vector'], n_norm.inputs[0])

        xf_eye = nodes.new('ShaderNodeVectorTransform')
        xf_eye.vector_type = 'VECTOR'
        xf_eye.convert_from = 'WORLD'
        xf_eye.convert_to = 'OBJECT'
        xf_eye.location = (-500, -1580)
        links.new(geo.outputs['Incoming'], xf_eye.inputs['Vector'])

        n_eye = nodes.new('ShaderNodeVectorMath')
        n_eye.operation = 'NORMALIZE'
        n_eye.location = (-320, -1580)
        links.new(xf_eye.outputs['Vector'], n_eye.inputs[0])

        dot_vn = nodes.new('ShaderNodeVectorMath')
        dot_vn.operation = 'DOT_PRODUCT'
        dot_vn.location = (-120, -1480)
        links.new(n_eye.outputs['Vector'], dot_vn.inputs[0])
        links.new(n_norm.outputs['Vector'], dot_vn.inputs[1])

        abs_dot = nodes.new('ShaderNodeMath')
        abs_dot.operation = 'ABSOLUTE'
        abs_dot.use_clamp = True
        abs_dot.location = (60, -1480)
        links.new(dot_vn.outputs['Value'], abs_dot.inputs[0])
        fres_base_sock = abs_dot.outputs[0]

        fres_aniso = utils.get_float(props, ['fresnel_anisotropy'], 0.0)
        if fres_aniso > 0.0:
            sep_eye = nodes.new('ShaderNodeSeparateXYZ')
            sep_eye.location = (-120, -1680)
            links.new(n_eye.outputs['Vector'], sep_eye.inputs['Vector'])

            abs_z = nodes.new('ShaderNodeMath')
            abs_z.operation = 'ABSOLUTE'
            abs_z.location = (60, -1680)
            links.new(sep_eye.outputs['Y'], abs_z.inputs[0])

            pow_w = nodes.new('ShaderNodeMath')
            pow_w.operation = 'POWER'
            pow_w.inputs[1].default_value = 2.0
            pow_w.location = (220, -1680)
            links.new(abs_z.outputs[0], pow_w.inputs[0])

            aniso_fac = nodes.new('ShaderNodeMath')
            aniso_fac.operation = 'MULTIPLY_ADD'
            aniso_fac.inputs[1].default_value = fres_aniso
            aniso_fac.inputs[2].default_value = 1.0
            aniso_fac.location = (380, -1680)
            links.new(pow_w.outputs[0], aniso_fac.inputs[0])

            inv_aniso = nodes.new('ShaderNodeMath')
            inv_aniso.operation = 'DIVIDE'
            inv_aniso.inputs[0].default_value = 1.0
            inv_aniso.location = (540, -1680)
            links.new(aniso_fac.outputs[0], inv_aniso.inputs[1])

            pow_aniso = nodes.new('ShaderNodeMath')
            pow_aniso.operation = 'POWER'
            pow_aniso.use_clamp = True
            pow_aniso.location = (700, -1480)
            links.new(fres_base_sock, pow_aniso.inputs[0])
            links.new(inv_aniso.outputs[0], pow_aniso.inputs[1])
            fres_base_sock = pow_aniso.outputs[0]

        f1_sock = _build_fresnel_term(
            nodes, links, fres_base_sock,
            power=f1_pow,
            power_fade=utils.get_float(props, ['fresnel1_powerfade'], 0.0),
            invert=utils.get_float(props, ['fresnel1_invert'], 0.0),
            min_val=utils.get_float(props, ['fresnel1_min'], 0.0),
            density_sock=density_sock,
            location=(900, -1380)
        )
        f2_sock = _build_fresnel_term(
            nodes, links, fres_base_sock,
            power=f2_pow,
            power_fade=utils.get_float(props, ['fresnel2_powerfade'], 0.0),
            invert=utils.get_float(props, ['fresnel2_invert'], 0.0),
            min_val=utils.get_float(props, ['fresnel2_min'], 0.0),
            density_sock=density_sock,
            location=(900, -1640)
        )

        fres_total_sock = f1_sock if f1_sock is not None else f2_sock
        if f1_sock is not None and f2_sock is not None:
            mul_f12 = nodes.new('ShaderNodeMath')
            mul_f12.operation = 'MULTIPLY'
            mul_f12.location = (1500, -1480)
            links.new(f1_sock, mul_f12.inputs[0])
            links.new(f2_sock, mul_f12.inputs[1])
            fres_total_sock = mul_f12.outputs[0]

        if abs(fres_str - 1.0) > 1e-4:
            mul_fstr = nodes.new('ShaderNodeMath')
            mul_fstr.operation = 'MULTIPLY'
            mul_fstr.inputs[1].default_value = fres_str
            mul_fstr.location = (1680, -1480)
            links.new(fres_total_sock, mul_fstr.inputs[0])
            fres_total_sock = mul_fstr.outputs[0]

        mul_fade_fres = nodes.new('ShaderNodeMath')
        mul_fade_fres.operation = 'MULTIPLY'
        mul_fade_fres.location = (1860, -1100)
        links.new(fade_sock, mul_fade_fres.inputs[0])
        links.new(fres_total_sock, mul_fade_fres.inputs[1])
        fade_sock = mul_fade_fres.outputs[0]

    mul_final_fade = nodes.new('ShaderNodeVectorMath')
    mul_final_fade.operation = 'SCALE'
    mul_final_fade.location = (1450, 240)
    links.new(curr_col, mul_final_fade.inputs[0])
    links.new(fade_sock, mul_final_fade.inputs['Scale'])

    utils.build_unlit_output(nodes, links, mul_final_fade.outputs['Vector'], None, mode_flags, location=(1750, 150))
    return mat
