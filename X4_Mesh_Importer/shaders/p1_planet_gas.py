import bpy
from . import x4_shader_utils as utils


def _new_math(nodes, op, loc=(0, 0), use_clamp=False):
    n = nodes.new('ShaderNodeMath')
    n.operation = op
    n.use_clamp = use_clamp
    n.location = loc
    return n


def _new_vmath(nodes, op, loc=(0, 0)):
    n = nodes.new('ShaderNodeVectorMath')
    n.operation = op
    n.location = loc
    return n


def _link_mix_rgba(links, mix_node, blend_type, fac, col_a, col_b, clamp_result=False):
    mix_node.data_type = 'RGBA'
    mix_node.blend_type = blend_type
    mix_node.clamp_result = clamp_result

    fac_sock = mix_node.inputs.get('Factor') or mix_node.inputs[0]
    if isinstance(fac, (int, float)):
        fac_sock.default_value = float(fac)
    elif fac is not None:
        links.new(fac, fac_sock)

    rgba_ins = [s for s in mix_node.inputs if s.type == 'RGBA']
    a_sock = rgba_ins[0] if len(rgba_ins) >= 1 else mix_node.inputs[6]
    b_sock = rgba_ins[1] if len(rgba_ins) >= 2 else mix_node.inputs[7]

    if isinstance(col_a, (tuple, list)):
        a_sock.default_value = tuple(col_a)
    elif col_a is not None:
        links.new(col_a, a_sock)

    if isinstance(col_b, (tuple, list)):
        b_sock.default_value = tuple(col_b)
    elif col_b is not None:
        links.new(col_b, b_sock)

    rgba_outs = [s for s in mix_node.outputs if s.type == 'RGBA']
    return rgba_outs[0] if rgba_outs else mix_node.outputs[2]


def _link_mix_float(links, mix_node, fac, val_a, val_b, clamp_factor=True):
    mix_node.data_type = 'FLOAT'
    mix_node.clamp_factor = clamp_factor

    fac_sock = mix_node.inputs.get('Factor') or mix_node.inputs[0]
    if isinstance(fac, (int, float)):
        fac_sock.default_value = float(fac)
    elif fac is not None:
        links.new(fac, fac_sock)

    val_ins = [s for s in mix_node.inputs if s.type == 'VALUE' and s != fac_sock]
    a_sock = val_ins[0] if len(val_ins) >= 1 else mix_node.inputs[2]
    b_sock = val_ins[1] if len(val_ins) >= 2 else mix_node.inputs[3]

    if isinstance(val_a, (int, float)):
        a_sock.default_value = float(val_a)
    elif val_a is not None:
        links.new(val_a, a_sock)

    if isinstance(val_b, (int, float)):
        b_sock.default_value = float(val_b)
    elif val_b is not None:
        links.new(val_b, b_sock)

    val_outs = [s for s in mix_node.outputs if s.type == 'VALUE']
    return val_outs[0] if val_outs else mix_node.outputs[0]


def _get_sep_channel(sep_node, channel='Red'):
    for out in sep_node.outputs:
        if channel in out.name:
            return out
    idx = {'Red': 0, 'Green': 1, 'Blue': 2}.get(channel, 0)
    return sep_node.outputs[idx]


def _make_uv_transform(nodes, links, u_sock, v_sock, u_scale, v_scale, u_off, v_off, u_speed_delta=None, loc=(0, 0)):
    x, y = loc
    mu = _new_math(nodes, 'MULTIPLY', (x, y))
    links.new(u_sock, mu.inputs[0])
    if isinstance(u_scale, (int, float)):
        mu.inputs[1].default_value = float(u_scale)
    else:
        links.new(u_scale, mu.inputs[1])

    au = _new_math(nodes, 'ADD', (x + 150, y))
    links.new(mu.outputs[0], au.inputs[0])
    if isinstance(u_off, (int, float)):
        au.inputs[1].default_value = float(u_off)
    else:
        links.new(u_off, au.inputs[1])

    u_out = au.outputs[0]
    if u_speed_delta is not None:
        as_ = _new_math(nodes, 'ADD', (x + 300, y))
        links.new(u_out, as_.inputs[0])
        links.new(u_speed_delta, as_.inputs[1])
        u_out = as_.outputs[0]

    mv = _new_math(nodes, 'MULTIPLY', (x, y - 140))
    links.new(v_sock, mv.inputs[0])
    if isinstance(v_scale, (int, float)):
        mv.inputs[1].default_value = float(v_scale)
    else:
        links.new(v_scale, mv.inputs[1])

    av = _new_math(nodes, 'ADD', (x + 300, y - 140))
    links.new(mv.outputs[0], av.inputs[0])
    vs_const = isinstance(v_scale, (int, float))
    vo_const = isinstance(v_off, (int, float))
    if vs_const and vo_const:
        av.inputs[1].default_value = 1.0 - float(v_scale) - float(v_off)
    elif vs_const and not vo_const:
        sv1 = _new_math(nodes, 'SUBTRACT', (x + 150, y - 240))
        sv1.inputs[0].default_value = 1.0 - float(v_scale)
        links.new(v_off, sv1.inputs[1])
        links.new(sv1.outputs[0], av.inputs[1])
    elif not vs_const and vo_const:
        sv1 = _new_math(nodes, 'SUBTRACT', (x + 150, y - 240))
        sv1.inputs[0].default_value = 1.0 - float(v_off)
        links.new(v_scale, sv1.inputs[1])
        links.new(sv1.outputs[0], av.inputs[1])
    else:
        sv1 = _new_math(nodes, 'SUBTRACT', (x, y - 240))
        sv1.inputs[0].default_value = 1.0
        links.new(v_scale, sv1.inputs[1])
        sv2 = _new_math(nodes, 'SUBTRACT', (x + 150, y - 240))
        links.new(sv1.outputs[0], sv2.inputs[0])
        links.new(v_off, sv2.inputs[1])
        links.new(sv2.outputs[0], av.inputs[1])

    comb = nodes.new('ShaderNodeCombineXYZ')
    comb.location = (x + 450, y - 60)
    links.new(u_out, comb.inputs[0])
    links.new(av.outputs[0], comb.inputs[1])
    return comb.outputs[0]


def _make_tex_placeholder(nodes, props, root_path, prop_name, is_data=False, unpack_gz=False, keep_unpacked=True, loc=(0, 0)):
    rel_path = utils.get_prop(props, prop_name, "")
    node = nodes.new('ShaderNodeTexImage')
    node.name = "TEX_" + prop_name
    node.label = node.name
    node.location = loc
    node.extension = 'REPEAT'

    if rel_path:
        img = utils.resolve_texture_image(
            rel_path, root_path, is_data=is_data,
            unpack_gz=unpack_gz, keep_unpacked=keep_unpacked
        )
        if img:
            node.image = img
    return node


def _clone_tex_node(nodes, base_tex, clone_name, loc=(0, 0)):
    n = nodes.new('ShaderNodeTexImage')
    n.name = clone_name
    n.label = clone_name
    n.location = loc
    n.extension = base_tex.extension
    n.interpolation = base_tex.interpolation
    if base_tex.image is not None:
        n.image = base_tex.image
    return n


def _blend_alpha_f(nodes, links, rgb_a, a_a, rgb_b, a_b, loc=(0, 0)):
    x, y = loc
    inv_a = _new_math(nodes, 'SUBTRACT', (x, y - 90), use_clamp=True)
    inv_a.inputs[0].default_value = 1.0
    links.new(a_a, inv_a.inputs[1])

    term_a = _new_vmath(nodes, 'SCALE', (x + 140, y))
    links.new(rgb_a, term_a.inputs[0])
    links.new(a_a, term_a.inputs['Scale'])

    term_b = _new_vmath(nodes, 'SCALE', (x + 140, y - 90))
    links.new(rgb_b, term_b.inputs[0])
    links.new(inv_a.outputs[0], term_b.inputs['Scale'])

    sum_rgb = _new_vmath(nodes, 'ADD', (x + 280, y - 30))
    links.new(term_a.outputs['Vector'], sum_rgb.inputs[0])
    links.new(term_b.outputs['Vector'], sum_rgb.inputs[1])

    sum_a = _new_math(nodes, 'ADD', (x + 280, y - 140), use_clamp=True)
    links.new(a_a, sum_a.inputs[0])
    links.new(a_b, sum_a.inputs[1])

    return sum_rgb.outputs['Vector'], sum_a.outputs[0]


def _build_detail_octaves(
    nodes, links, base_det_tex, u_sock, v_sock, time_sec_sock,
    val_det_til_u, val_det_til_v, val_det_scale_v, val_det_u, val_det_v,
    val_det_speed, val_samples, mv_mode_sock, mv_delta_vec, mv_parallax_vec,
    base_loc=(-500, 100)
):
    bx, by = base_loc
    max_octaves = 4

    non_mv_fac = _new_math(nodes, 'SUBTRACT', (bx - 680, by + 220), use_clamp=True)
    non_mv_fac.inputs[0].default_value = 1.0
    links.new(mv_mode_sock, non_mv_fac.inputs[1])

    det_speed_raw = _new_math(nodes, 'MULTIPLY', (bx - 680, by + 140))
    links.new(time_sec_sock, det_speed_raw.inputs[0])
    links.new(val_det_speed.outputs[0], det_speed_raw.inputs[1])
    det_speed_001 = _new_math(nodes, 'MULTIPLY', (bx - 540, by + 140))
    links.new(det_speed_raw.outputs[0], det_speed_001.inputs[0])
    det_speed_001.inputs[1].default_value = 0.01
    det_speed = _new_math(nodes, 'MULTIPLY', (bx - 400, by + 140))
    links.new(det_speed_001.outputs[0], det_speed.inputs[0])
    links.new(non_mv_fac.outputs[0], det_speed.inputs[1])

    det_v_mul = _new_math(nodes, 'MULTIPLY', (bx - 540, by))
    links.new(val_det_scale_v.outputs[0], det_v_mul.inputs[0])
    links.new(val_det_til_v.outputs[0], det_v_mul.inputs[1])

    mv_full_warp = _new_vmath(nodes, 'ADD', (bx - 220, by + 180))
    links.new(mv_delta_vec, mv_full_warp.inputs[0])
    links.new(mv_parallax_vec, mv_full_warp.inputs[1])

    accum_col = None
    weight_sum = None
    oct_norm_uvs = []

    for idx in range(max_octaves):
        oct_num = idx + 1
        oy = by - idx * 280

        flip_gas = 1.0 if (oct_num % 2 == 1) else -1.0
        tf_gas = float((2.66 ** oct_num) * flip_gas)
        tf_mv = float(2.0 ** oct_num)

        mix_tf = nodes.new('ShaderNodeMix')
        mix_tf.location = (bx - 520, oy - 80)
        tf_sock = _link_mix_float(links, mix_tf, mv_mode_sock, tf_gas, tf_mv)

        if oct_num == 1:
            tex_node = base_det_tex
            tex_node.location = (bx, oy)
        else:
            tex_node = _clone_tex_node(nodes, base_det_tex, f"TEX_diffuse_detail_map_OCT{oct_num}", loc=(bx, oy))

        u_fac = _new_math(nodes, 'MULTIPLY', (bx - 360, oy + 60))
        links.new(val_det_til_u.outputs[0], u_fac.inputs[0])
        links.new(tf_sock, u_fac.inputs[1])

        v_fac = _new_math(nodes, 'MULTIPLY', (bx - 360, oy - 40))
        links.new(det_v_mul.outputs[0], v_fac.inputs[0])
        links.new(tf_sock, v_fac.inputs[1])

        uv_oct = _make_uv_transform(
            nodes, links, u_sock, v_sock,
            u_fac.outputs[0], v_fac.outputs[0],
            val_det_u.outputs[0], val_det_v.outputs[0],
            u_speed_delta=det_speed.outputs[0],
            loc=(bx - 240, oy)
        )

        uv_oct_norm = _new_vmath(nodes, 'ADD', (bx - 90, oy - 120))
        links.new(uv_oct, uv_oct_norm.inputs[0])
        links.new(mv_delta_vec, uv_oct_norm.inputs[1])
        oct_norm_uvs.append((uv_oct_norm.outputs['Vector'], oct_num))

        uv_oct_diff = _new_vmath(nodes, 'ADD', (bx - 90, oy))
        links.new(uv_oct, uv_oct_diff.inputs[0])
        links.new(mv_full_warp.outputs['Vector'], uv_oct_diff.inputs[1])
        links.new(uv_oct_diff.outputs['Vector'], tex_node.inputs['Vector'])

        tap_gamma = nodes.new('ShaderNodeGamma')
        tap_gamma.inputs['Gamma'].default_value = 2.2
        tap_gamma.location = (bx + 260, oy + 40)
        links.new(tex_node.outputs['Color'], tap_gamma.inputs['Color'])

        mix_tap_space = nodes.new('ShaderNodeMix')
        mix_tap_space.location = (bx + 420, oy)
        tap_col = _link_mix_rgba(
            links, mix_tap_space, 'MIX', mv_mode_sock,
            tap_gamma.outputs['Color'], tex_node.outputs['Color']
        )

        active_w = _new_math(nodes, 'GREATER_THAN', (bx + 420, oy - 130))
        links.new(val_samples.outputs[0], active_w.inputs[0])
        active_w.inputs[1].default_value = float(oct_num) - 0.5

        scaled_oct = _new_vmath(nodes, 'SCALE', (bx + 580, oy))
        links.new(tap_col, scaled_oct.inputs[0])
        links.new(active_w.outputs[0], scaled_oct.inputs['Scale'])

        if accum_col is None:
            accum_col = scaled_oct.outputs['Vector']
            weight_sum = active_w.outputs[0]
        else:
            add_c = _new_vmath(nodes, 'ADD', (bx + 740, oy + 60))
            links.new(accum_col, add_c.inputs[0])
            links.new(scaled_oct.outputs['Vector'], add_c.inputs[1])
            accum_col = add_c.outputs['Vector']

            add_w = _new_math(nodes, 'ADD', (bx + 740, oy - 60))
            links.new(weight_sum, add_w.inputs[0])
            links.new(active_w.outputs[0], add_w.inputs[1])
            weight_sum = add_w.outputs[0]

    safe_w = _new_math(nodes, 'MAXIMUM', (bx + 900, by - 200))
    safe_w.inputs[1].default_value = 1.0
    links.new(weight_sum, safe_w.inputs[0])

    inv_w = _new_math(nodes, 'DIVIDE', (bx + 1040, by - 200))
    inv_w.inputs[0].default_value = 1.0
    links.new(safe_w.outputs[0], inv_w.inputs[1])

    avg_det = _new_vmath(nodes, 'SCALE', (bx + 1180, by - 120))
    links.new(accum_col, avg_det.inputs[0])
    links.new(inv_w.outputs[0], avg_det.inputs['Scale'])
    return avg_det.outputs['Vector'], oct_norm_uvs


def _build_mv_base_and_shadow(
    nodes, links, base_diff_tex, base_uvoff_tex,
    u_io0_sock, v_raw_sock, uv_uvoff_base,
    val_samples, val_uvoff_str, val_cloudoff_x, val_cloudoff_y, val_parallax,
    mv_delta_vec, has_diff_sock, has_uvoff_sock, mv_mode_sock,
    sun_dir_sock, loc=(-500, 900)
):
    lx, ly = loc

    uv_io0_bl = _make_uv_transform(nodes, links, u_io0_sock, v_raw_sock, 1.0, 1.0, 0.0, 0.0, loc=(lx - 420, ly))
    uv_lyr1 = _new_vmath(nodes, 'ADD', (lx - 180, ly))
    links.new(uv_io0_bl, uv_lyr1.inputs[0])
    links.new(mv_delta_vec, uv_lyr1.inputs[1])

    base_diff_tex.location = (lx, ly)
    links.new(uv_lyr1.outputs['Vector'], base_diff_tex.inputs['Vector'])

    samp1_gate = _new_math(nodes, 'GREATER_THAN', (lx + 260, ly - 100))
    links.new(val_samples.outputs[0], samp1_gate.inputs[0])
    samp1_gate.inputs[1].default_value = 0.5
    act1 = _new_math(nodes, 'MULTIPLY', (lx + 400, ly - 100))
    links.new(samp1_gate.outputs[0], act1.inputs[0])
    links.new(has_diff_sock, act1.inputs[1])

    rgb1_08 = _new_vmath(nodes, 'SCALE', (lx + 280, ly + 40))
    links.new(base_diff_tex.outputs['Color'], rgb1_08.inputs[0])
    rgb1_08.inputs['Scale'].default_value = 0.8

    acc_rgb_init = _new_vmath(nodes, 'SCALE', (lx + 440, ly + 40))
    links.new(rgb1_08.outputs['Vector'], acc_rgb_init.inputs[0])
    links.new(act1.outputs[0], acc_rgb_init.inputs['Scale'])

    acc_a_init = _new_math(nodes, 'MULTIPLY', (lx + 440, ly - 40))
    links.new(base_diff_tex.outputs['Alpha'], acc_a_init.inputs[0])
    links.new(act1.outputs[0], acc_a_init.inputs[1])

    one_m_a1 = _new_math(nodes, 'SUBTRACT', (lx + 280, ly - 180), use_clamp=True)
    one_m_a1.inputs[0].default_value = 1.0
    links.new(base_diff_tex.outputs['Alpha'], one_m_a1.inputs[1])
    curr_depth = _new_math(nodes, 'MULTIPLY', (lx + 440, ly - 180))
    links.new(one_m_a1.outputs[0], curr_depth.inputs[0])
    links.new(act1.outputs[0], curr_depth.inputs[1])

    geom = nodes.new('ShaderNodeNewGeometry')
    geom.location = (lx - 680, ly - 280)
    vtrans = nodes.new('ShaderNodeVectorTransform')
    vtrans.vector_type = 'NORMAL'
    vtrans.convert_from = 'WORLD'
    vtrans.convert_to = 'CAMERA'
    vtrans.location = (lx - 500, ly - 280)
    links.new(geom.outputs['Normal'], vtrans.inputs['Vector'])
    sep_nv = nodes.new('ShaderNodeSeparateXYZ')
    sep_nv.location = (lx - 340, ly - 280)
    links.new(vtrans.outputs['Vector'], sep_nv.inputs[0])

    par_k1 = _new_math(nodes, 'MULTIPLY', (lx - 340, ly - 420))
    links.new(curr_depth.outputs[0], par_k1.inputs[0])
    links.new(val_parallax.outputs[0], par_k1.inputs[1])
    par_k2 = _new_math(nodes, 'MULTIPLY', (lx - 200, ly - 420))
    links.new(par_k1.outputs[0], par_k2.inputs[0])
    par_k2.inputs[1].default_value = 0.01
    par_k = _new_math(nodes, 'MULTIPLY', (lx - 60, ly - 420))
    links.new(par_k2.outputs[0], par_k.inputs[0])
    links.new(mv_mode_sock, par_k.inputs[1])

    px_raw = _new_math(nodes, 'MULTIPLY', (lx - 180, ly - 260))
    links.new(sep_nv.outputs[0], px_raw.inputs[0])
    links.new(val_cloudoff_x.outputs[0], px_raw.inputs[1])
    px = _new_math(nodes, 'MULTIPLY', (lx - 40, ly - 260))
    links.new(px_raw.outputs[0], px.inputs[0])
    links.new(par_k.outputs[0], px.inputs[1])

    py_raw = _new_math(nodes, 'MULTIPLY', (lx - 180, ly - 340))
    links.new(sep_nv.outputs[1], py_raw.inputs[0])
    links.new(val_cloudoff_y.outputs[0], py_raw.inputs[1])
    py = _new_math(nodes, 'MULTIPLY', (lx - 40, ly - 340))
    links.new(py_raw.outputs[0], py.inputs[0])
    links.new(par_k.outputs[0], py.inputs[1])

    comb_par = nodes.new('ShaderNodeCombineXYZ')
    comb_par.location = (lx + 100, ly - 300)
    links.new(px.outputs[0], comb_par.inputs[0])
    links.new(py.outputs[0], comb_par.inputs[1])
    parallax_vec = comb_par.outputs['Vector']

    curr_rgb = acc_rgb_init.outputs['Vector']
    curr_a = acc_a_init.outputs[0]
    mv_norm_uvs = [uv_lyr1.outputs['Vector']]

    for lyr in range(1, 4):
        i_val = lyr + 1
        ly_y = ly + lyr * 260
        tex_lyr = _clone_tex_node(nodes, base_diff_tex, f"TEX_diffuse_map_LYR{lyr}", loc=(lx, ly_y))

        mix_sc = nodes.new('ShaderNodeMix')
        mix_sc.location = (lx - 580, ly_y)
        sc_sock = _link_mix_float(links, mix_sc, has_uvoff_sock, 1.0, float(i_val))

        uv_i_base = _make_uv_transform(nodes, links, u_io0_sock, v_raw_sock, sc_sock, sc_sock, 0.0, 0.0, loc=(lx - 420, ly_y))
        uv_i_mv = _new_vmath(nodes, 'ADD', (lx - 220, ly_y))
        links.new(uv_i_base, uv_i_mv.inputs[0])
        links.new(mv_delta_vec, uv_i_mv.inputs[1])
        if i_val <= 3:
            mv_norm_uvs.append(uv_i_mv.outputs['Vector'])

        uv_i_full = _new_vmath(nodes, 'ADD', (lx - 100, ly_y))
        links.new(uv_i_mv.outputs['Vector'], uv_i_full.inputs[0])
        links.new(parallax_vec, uv_i_full.inputs[1])
        links.new(uv_i_full.outputs['Vector'], tex_lyr.inputs['Vector'])

        s_gate = _new_math(nodes, 'GREATER_THAN', (lx + 260, ly_y - 110))
        links.new(val_samples.outputs[0], s_gate.inputs[0])
        s_gate.inputs[1].default_value = float(i_val) - 0.5
        act_i = _new_math(nodes, 'MULTIPLY', (lx + 400, ly_y - 110))
        links.new(s_gate.outputs[0], act_i.inputs[0])
        links.new(has_diff_sock, act_i.inputs[1])

        lyr_rgb_dim = _new_vmath(nodes, 'SCALE', (lx + 280, ly_y + 20))
        links.new(tex_lyr.outputs['Color'], lyr_rgb_dim.inputs[0])
        lyr_rgb_dim.inputs['Scale'].default_value = max(0.0, 1.0 - float(i_val) * 0.2)

        bl_rgb, bl_a = _blend_alpha_f(
            nodes, links, curr_rgb, curr_a,
            lyr_rgb_dim.outputs['Vector'], tex_lyr.outputs['Alpha'],
            loc=(lx + 540, ly_y)
        )

        mix_r = nodes.new('ShaderNodeMix')
        mix_r.location = (lx + 980, ly_y)
        curr_rgb = _link_mix_rgba(links, mix_r, 'MIX', act_i.outputs[0], curr_rgb, bl_rgb)

        mix_a = nodes.new('ShaderNodeMix')
        mix_a.location = (lx + 980, ly_y - 140)
        curr_a = _link_mix_float(links, mix_a, act_i.outputs[0], curr_a, bl_a)

    sun_n = _new_vmath(nodes, 'NORMALIZE', (lx + 520, ly - 320))
    links.new(sun_dir_sock, sun_n.inputs[0])
    sun_del = _new_vmath(nodes, 'SUBTRACT', (lx + 680, ly - 320))
    links.new(sun_n.outputs['Vector'], sun_del.inputs[0])
    links.new(geom.outputs['Normal'], sun_del.inputs[1])
    sep_sd = nodes.new('ShaderNodeSeparateXYZ')
    sep_sd.location = (lx + 840, ly - 320)
    links.new(sun_del.outputs['Vector'], sep_sd.inputs[0])

    sh_dx_base = _new_math(nodes, 'MULTIPLY', (lx + 1000, ly - 280))
    links.new(val_cloudoff_x.outputs[0], sh_dx_base.inputs[0])
    links.new(sep_sd.outputs[0], sh_dx_base.inputs[1])
    sh_dy_base = _new_math(nodes, 'MULTIPLY', (lx + 1000, ly - 360))
    links.new(val_cloudoff_y.outputs[0], sh_dy_base.inputs[0])
    links.new(sep_sd.outputs[1], sh_dy_base.inputs[1])

    sh_drop_sum = None
    for tap_idx, k_mult in ((1, 0.01), (2, 0.025)):
        ty = ly - 300 - tap_idx * 220
        dx_k = _new_math(nodes, 'MULTIPLY', (lx + 1160, ty + 40))
        links.new(sh_dx_base.outputs[0], dx_k.inputs[0])
        dx_k.inputs[1].default_value = k_mult
        dy_k = _new_math(nodes, 'MULTIPLY', (lx + 1160, ty - 40))
        links.new(sh_dy_base.outputs[0], dy_k.inputs[0])
        dy_k.inputs[1].default_value = k_mult

        comb_tmp = nodes.new('ShaderNodeCombineXYZ')
        comb_tmp.location = (lx + 1300, ty)
        links.new(dx_k.outputs[0], comb_tmp.inputs[0])
        links.new(dy_k.outputs[0], comb_tmp.inputs[1])

        uv_sh_off = _new_vmath(nodes, 'ADD', (lx + 1440, ty))
        links.new(uv_uvoff_base, uv_sh_off.inputs[0])
        links.new(comb_tmp.outputs['Vector'], uv_sh_off.inputs[1])

        t_uv_sh = _clone_tex_node(nodes, base_uvoff_tex, f"TEX_uvoffset_map_SH{tap_idx}", loc=(lx + 1580, ty))
        links.new(uv_sh_off.outputs['Vector'], t_uv_sh.inputs['Vector'])

        sh_sub = _new_vmath(nodes, 'SUBTRACT', (lx + 1840, ty))
        links.new(t_uv_sh.outputs['Color'], sh_sub.inputs[0])
        sh_sub.inputs[1].default_value = (0.5, 0.5, 0.5)
        sh_xy = _new_vmath(nodes, 'MULTIPLY', (lx + 1980, ty))
        links.new(sh_sub.outputs['Vector'], sh_xy.inputs[0])
        sh_xy.inputs[1].default_value = (2.0, 2.0, 0.0)
        sh_str = _new_math(nodes, 'MULTIPLY', (lx + 1980, ty - 100))
        links.new(val_uvoff_str.outputs[0], sh_str.inputs[0])
        links.new(has_uvoff_sock, sh_str.inputs[1])
        sh_warp = _new_vmath(nodes, 'SCALE', (lx + 2120, ty))
        links.new(sh_xy.outputs['Vector'], sh_warp.inputs[0])
        links.new(sh_str.outputs[0], sh_warp.inputs['Scale'])

        uv_diff_sh = _new_vmath(nodes, 'ADD', (lx + 2260, ty))
        links.new(uv_io0_bl, uv_diff_sh.inputs[0])
        links.new(sh_warp.outputs['Vector'], uv_diff_sh.inputs[1])

        t_d_sh = _clone_tex_node(nodes, base_diff_tex, f"TEX_diffuse_map_SH{tap_idx}", loc=(lx + 2400, ty))
        links.new(uv_diff_sh.outputs['Vector'], t_d_sh.inputs['Vector'])

        dens_acc = _new_math(nodes, 'SUBTRACT', (lx + 2660, ty), use_clamp=True)
        dens_acc.inputs[0].default_value = 1.0
        links.new(t_d_sh.outputs['Alpha'], dens_acc.inputs[1])
        dens_thr = _new_math(nodes, 'ADD', (lx + 2800, ty))
        links.new(dens_acc.outputs[0], dens_thr.inputs[0])
        dens_thr.inputs[1].default_value = 0.1
        is_deeper = _new_math(nodes, 'GREATER_THAN', (lx + 2940, ty))
        links.new(curr_depth.outputs[0], is_deeper.inputs[0])
        links.new(dens_thr.outputs[0], is_deeper.inputs[1])

        tap_drop = _new_math(nodes, 'MULTIPLY', (lx + 3080, ty))
        links.new(is_deeper.outputs[0], tap_drop.inputs[0])
        tap_drop.inputs[1].default_value = 0.0225

        if sh_drop_sum is None:
            sh_drop_sum = tap_drop.outputs[0]
        else:
            add_dr = _new_math(nodes, 'ADD', (lx + 3220, ty + 80))
            links.new(sh_drop_sum, add_dr.inputs[0])
            links.new(tap_drop.outputs[0], add_dr.inputs[1])
            sh_drop_sum = add_dr.outputs[0]

    sh_drop_gated = _new_math(nodes, 'MULTIPLY', (lx + 3360, ly - 520))
    links.new(sh_drop_sum, sh_drop_gated.inputs[0])
    links.new(act1.outputs[0], sh_drop_gated.inputs[1])

    sh_factor = _new_math(nodes, 'SUBTRACT', (lx + 3500, ly - 520), use_clamp=True)
    sh_factor.inputs[0].default_value = 1.0
    links.new(sh_drop_gated.outputs[0], sh_factor.inputs[1])

    return curr_rgb, parallax_vec, curr_depth.outputs[0], sh_factor.outputs[0], mv_norm_uvs


def build_gas_planet_shader(
    mat, props, root_path, blend_mode="NONE",
    unpack_gz=False, keep_unpacked=True, shader_variant="p1_planet_gas", **kwargs
):
    mat.use_nodes = True
    mat["x4_shader"] = shader_variant
    eff_bm_str = blend_mode or mat.get("x4_blendmode") or "NONE"
    mat["x4_blendmode"] = eff_bm_str
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    mat.node_tree.animation_data_clear()
    nodes.clear()

    is_mv = shader_variant in ("p1_planet_gas_mv", "p1_planet_gas_mv_un")
    is_bd = (shader_variant == "p1_planet_bd")
    use_alpha_blend = "ALPHA" in eff_bm_str.upper()

    if use_alpha_blend:
        mat.blend_method = 'BLEND'
        if hasattr(mat, 'shadow_method'):
            mat.shadow_method = 'NONE'
    else:
        mat.blend_method = 'OPAQUE'
        if hasattr(mat, 'shadow_method'):
            mat.shadow_method = 'OPAQUE'

    def xf(name, default=0.0):
        return utils.get_float(props, name, default)

    def xc(name, default=(1.0, 1.0, 1.0, 1.0)):
        return utils.get_color(props, name, default)

    val_gas_v2 = nodes.new('ShaderNodeValue'); val_gas_v2.name = "X4_Gas_V2_Marker"; val_gas_v2.outputs[0].default_value = 1.0
    val_mv_mode = nodes.new('ShaderNodeValue'); val_mv_mode.name = "MV_Mode_Value"; val_mv_mode.outputs[0].default_value = 1.0 if is_mv else 0.0
    val_bd_mode = nodes.new('ShaderNodeValue'); val_bd_mode.name = "BD_Mode_Value"; val_bd_mode.outputs[0].default_value = 1.0 if is_bd else 0.0
    val_glow_str = nodes.new('ShaderNodeValue'); val_glow_str.name = "color_glowStr_Value"; val_glow_str.outputs[0].default_value = xf('color_glowstr', 1.0)

    val_diff_str = nodes.new('ShaderNodeValue'); val_diff_str.name = "diffuseStr_Value"; val_diff_str.outputs[0].default_value = xf('diffusestr', 1.0)
    val_diff_u = nodes.new('ShaderNodeValue'); val_diff_u.name = "DiffOffsetU_Value"; val_diff_u.outputs[0].default_value = xf('diffoffsetu', 0.0)
    val_diff_v = nodes.new('ShaderNodeValue'); val_diff_v.name = "DiffOffsetV_Value"; val_diff_v.outputs[0].default_value = xf('diffoffsetv', 0.0)
    val_diff_scale_v = nodes.new('ShaderNodeValue'); val_diff_scale_v.name = "DiffScaleV_Value"; val_diff_scale_v.outputs[0].default_value = xf('diffscalev', 1.0)
    val_diff_speed = nodes.new('ShaderNodeValue'); val_diff_speed.name = "DiffSpeed_Value"; val_diff_speed.outputs[0].default_value = xf('diffspeed', 0.05)
    val_cloud_speed = nodes.new('ShaderNodeValue'); val_cloud_speed.name = "cloud_speed_Value"; val_cloud_speed.outputs[0].default_value = xf('cloud_speed', 0.0)

    val_det_str = nodes.new('ShaderNodeValue'); val_det_str.name = "diffuse_detailStr_Value"; val_det_str.outputs[0].default_value = xf('diffuse_detailstr', 1.0)
    val_det_til_u = nodes.new('ShaderNodeValue'); val_det_til_u.name = "diffuse_detail_tiling_Value"; val_det_til_u.outputs[0].default_value = xf('diffuse_detail_tiling', 3.0)
    val_det_til_v = nodes.new('ShaderNodeValue'); val_det_til_v.name = "diffuse_detail_tiling_v_Value"; val_det_til_v.outputs[0].default_value = xf('diffuse_detail_tiling_v', 3.0)
    val_det_u = nodes.new('ShaderNodeValue'); val_det_u.name = "DiffDetailOffsetU_Value"; val_det_u.outputs[0].default_value = xf('diffdetailoffsetu', 0.0)
    val_det_v = nodes.new('ShaderNodeValue'); val_det_v.name = "DiffDetailOffsetV_Value"; val_det_v.outputs[0].default_value = xf('diffdetailoffsetv', 0.0)
    val_det_scale_v = nodes.new('ShaderNodeValue'); val_det_scale_v.name = "DiffDetailScaleV_Value"; val_det_scale_v.outputs[0].default_value = xf('diffdetailscalev', 1.0)
    val_det_speed = nodes.new('ShaderNodeValue'); val_det_speed.name = "DiffDetailSpeed_Value"; val_det_speed.outputs[0].default_value = xf('diffdetailspeed', 0.05)
    val_det_cutoff = nodes.new('ShaderNodeValue'); val_det_cutoff.name = "DiffDetailCutOff_Value"; val_det_cutoff.outputs[0].default_value = xf('diffdetailcutoff', 0.05)
    val_samples = nodes.new('ShaderNodeValue'); val_samples.name = "Samples_Value"; val_samples.outputs[0].default_value = xf('samples', 1.0)

    val_uvoff_str = nodes.new('ShaderNodeValue'); val_uvoff_str.name = "uvoffsetStr_Value"; val_uvoff_str.outputs[0].default_value = xf('uvoffsetstr', 1.0)
    val_uvoff_til_u = nodes.new('ShaderNodeValue'); val_uvoff_til_u.name = "uvoffset_tiling_Value"; val_uvoff_til_u.outputs[0].default_value = xf('uvoffset_tiling', 1.0)
    val_uvoff_til_v = nodes.new('ShaderNodeValue'); val_uvoff_til_v.name = "uvoffset_tiling_v_Value"; val_uvoff_til_v.outputs[0].default_value = xf('uvoffset_tiling_v', 1.0)
    val_blur = nodes.new('ShaderNodeValue'); val_blur.name = "Blur_Value"; val_blur.outputs[0].default_value = xf('blur', 0.0)
    val_parallax = nodes.new('ShaderNodeValue'); val_parallax.name = "parallaxstr_Value"; val_parallax.outputs[0].default_value = xf('parallaxstr', 0.2)
    val_cloudoff_x = nodes.new('ShaderNodeValue'); val_cloudoff_x.name = "cloudoffsetx_Value"; val_cloudoff_x.outputs[0].default_value = xf('cloudoffsetx', 0.0)
    val_cloudoff_y = nodes.new('ShaderNodeValue'); val_cloudoff_y.name = "cloudoffsety_Value"; val_cloudoff_y.outputs[0].default_value = xf('cloudoffsety', 0.0)
    val_cloud_shadow = nodes.new('ShaderNodeValue'); val_cloud_shadow.name = "CloudShadowPower_Value"; val_cloud_shadow.outputs[0].default_value = xf('cloudshadowpower', 1.0)

    val_height_str = nodes.new('ShaderNodeValue'); val_height_str.name = "color_heightstr_Value"; val_height_str.outputs[0].default_value = xf('color_heightstr', 1.0)
    val_height_scale_v = nodes.new('ShaderNodeValue'); val_height_scale_v.name = "HeightScaleV_Value"; val_height_scale_v.outputs[0].default_value = xf('heightscalev', 1.0)
    val_height_off_u = nodes.new('ShaderNodeValue'); val_height_off_u.name = "HeightOffsetU_Value"; val_height_off_u.outputs[0].default_value = xf('heightoffsetu', 0.0)
    val_height_off_v = nodes.new('ShaderNodeValue'); val_height_off_v.name = "HeightOffsetV_Value"; val_height_off_v.outputs[0].default_value = xf('heightoffsetv', 0.0)
    val_color_factor = nodes.new('ShaderNodeValue'); val_color_factor.name = "colorFactor_Value"; val_color_factor.outputs[0].default_value = xf('colorfactor', 0.0)
    val_smoothness_max = nodes.new('ShaderNodeValue'); val_smoothness_max.name = "smoothnessMax_Value"; val_smoothness_max.outputs[0].default_value = xf('smoothnessmax', 0.0)

    val_norm_str = nodes.new('ShaderNodeValue'); val_norm_str.name = "NormalStr_Value"; val_norm_str.outputs[0].default_value = xf('normalstr', 1.0)
    val_norm_det_str = nodes.new('ShaderNodeValue'); val_norm_det_str.name = "NormalDetailStr_Value"; val_norm_det_str.outputs[0].default_value = xf('normal_detailstr', 1.0)
    val_norm_det_u = nodes.new('ShaderNodeValue'); val_norm_det_u.name = "NormalDetailTilingU_Value"; val_norm_det_u.outputs[0].default_value = xf('normal_detail_tiling', 3.0)
    val_norm_det_v = nodes.new('ShaderNodeValue'); val_norm_det_v.name = "NormalDetailTilingV_Value"; val_norm_det_v.outputs[0].default_value = xf('normal_detail_tiling_v', 3.0)
    val_aniso_x = nodes.new('ShaderNodeValue'); val_aniso_x.name = "AnisoX_Value"; val_aniso_x.outputs[0].default_value = xf('anisox', 0.0)
    val_aniso_y = nodes.new('ShaderNodeValue'); val_aniso_y.name = "AnisoY_Value"; val_aniso_y.outputs[0].default_value = xf('anisoy', 0.0)

    val_hue = nodes.new('ShaderNodeValue'); val_hue.name = "base_hue_Value"; val_hue.outputs[0].default_value = xf('base_hue_shift', 0.0)
    val_sat = nodes.new('ShaderNodeValue'); val_sat.name = "base_sat_Value"; val_sat.outputs[0].default_value = xf('base_saturation_shift', 1.0)
    val_val = nodes.new('ShaderNodeValue'); val_val.name = "base_val_Value"; val_val.outputs[0].default_value = xf('base_brightness_shift', 1.0)
    val_contrast = nodes.new('ShaderNodeValue'); val_contrast.name = "base_contrast_Value"; val_contrast.outputs[0].default_value = xf('base_contrast_shift', 1.0)

    col_atmo = nodes.new('ShaderNodeRGB'); col_atmo.name = "ColorAtmo_RGB"; col_atmo.outputs[0].default_value = xc('color_atmo', (1.0, 1.0, 1.0, 1.0))
    val_density = nodes.new('ShaderNodeValue'); val_density.name = "fDensity_Value"; val_density.outputs[0].default_value = xf('fdensity', 1.0)
    val_esun = nodes.new('ShaderNodeValue'); val_esun.name = "m_ESun_Value"; val_esun.outputs[0].default_value = xf('m_esun', 2.0)
    val_kr = nodes.new('ShaderNodeValue'); val_kr.name = "m_Kr_Value"; val_kr.outputs[0].default_value = xf('m_kr', 0.0025)
    val_km = nodes.new('ShaderNodeValue'); val_km.name = "m_Km_Value"; val_km.outputs[0].default_value = xf('m_km', 0.0010)
    val_scale_depth = nodes.new('ShaderNodeValue'); val_scale_depth.name = "fScaleDepth_Value"; val_scale_depth.outputs[0].default_value = xf('fscaledepth', 0.25)
    val_inner_rad = nodes.new('ShaderNodeValue'); val_inner_rad.name = "fInnerRadius_Value"; val_inner_rad.outputs[0].default_value = xf('finnerradius', 0.0)
    val_outer_rad = nodes.new('ShaderNodeValue'); val_outer_rad.name = "fOuterRadius_Value"; val_outer_rad.outputs[0].default_value = xf('fouterradius', 0.0)
    val_wave_r = nodes.new('ShaderNodeValue'); val_wave_r.name = "wavelength_red_Value"; val_wave_r.outputs[0].default_value = xf('wavelength_red', 0.65)
    val_wave_g = nodes.new('ShaderNodeValue'); val_wave_g.name = "wavelength_green_Value"; val_wave_g.outputs[0].default_value = xf('wavelength_green', 0.57)
    val_wave_b = nodes.new('ShaderNodeValue'); val_wave_b.name = "wavelength_blue_Value"; val_wave_b.outputs[0].default_value = xf('wavelength_blue', 0.475)
    val_rim_sharp = nodes.new('ShaderNodeValue'); val_rim_sharp.name = "Rim_Sharpness"; val_rim_sharp.outputs[0].default_value = 3.5

    ui_nodes = [
        val_gas_v2, val_mv_mode, val_bd_mode, val_glow_str,
        val_diff_str, val_diff_u, val_diff_v, val_diff_scale_v, val_diff_speed, val_cloud_speed,
        val_det_str, val_det_til_u, val_det_til_v, val_det_u, val_det_v, val_det_scale_v, val_det_speed, val_det_cutoff, val_samples,
        val_uvoff_str, val_uvoff_til_u, val_uvoff_til_v, val_blur, val_parallax, val_cloudoff_x, val_cloudoff_y, val_cloud_shadow,
        val_height_str, val_height_scale_v, val_height_off_u, val_height_off_v, val_color_factor, val_smoothness_max,
        val_norm_str, val_norm_det_str, val_norm_det_u, val_norm_det_v, val_aniso_x, val_aniso_y,
        val_hue, val_sat, val_val, val_contrast,
        col_atmo, val_density, val_esun, val_kr, val_km, val_scale_depth, val_inner_rad, val_outer_rad,
        val_wave_r, val_wave_g, val_wave_b, val_rim_sharp,
    ]
    for i, n in enumerate(ui_nodes):
        n.location = (-2400, 1700 - (i * 40))

    time_node = nodes.new('ShaderNodeValue')
    time_node.name = "Time_Frame"
    time_node.label = "Time (Frame)"
    time_node.location = (-2400, 1800)
    time_node.outputs[0].default_value = 0.0

    time_sec = _new_math(nodes, 'MULTIPLY', (-2050, 1400))
    links.new(time_node.outputs[0], time_sec.inputs[0])
    time_sec.inputs[1].default_value = 1.0 / 60.0

    t_diff = _make_tex_placeholder(nodes, props, root_path, "diffuse_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(-500, 900))
    t_diff_det = _make_tex_placeholder(nodes, props, root_path, "diffuse_detail_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(-500, 50))
    t_uvoff = _make_tex_placeholder(nodes, props, root_path, "uvoffset_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(-1350, 1150))
    t_uvoff.interpolation = 'Cubic'
    t_height = _make_tex_placeholder(nodes, props, root_path, "color_height_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(1650, 560))
    t_norm = _make_tex_placeholder(nodes, props, root_path, "normal_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(1400, -520))
    t_norm_det = _make_tex_placeholder(nodes, props, root_path, "normal_detail_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(1400, -900))
    t_glow = _make_tex_placeholder(nodes, props, root_path, "color_glow_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(1650, -180))

    for _tn in (t_norm, t_norm_det):
        if _tn.image and not _tn.image.packed_file and (_tn.image.filepath or "").lower().endswith(".dds"):
            try:
                _tn.image.pack()
            except Exception:
                pass

    has_flags = {
        "Has_Diff_Value": t_diff,
        "Has_DiffDetail_Value": t_diff_det,
        "Has_Height_Value": t_height,
        "Has_UvOffset_Value": t_uvoff,
        "Has_Glow_Value": t_glow,
        "Has_Norm_Value": t_norm,
        "Has_NormDet_Value": t_norm_det,
    }
    flag_nodes = {}
    for idx, (fname, tex_n) in enumerate(has_flags.items()):
        fn = nodes.new('ShaderNodeValue')
        fn.name = fname
        fn.outputs[0].default_value = 1.0 if tex_n.image is not None else 0.0
        fn.location = (-2400, -700 - idx * 40)
        flag_nodes[fname] = fn

    sundir_grp = utils.create_planet_sundir_probe(nodes, links, mat, location=(2800, -140))

    rayleigh_grp = nodes.new('ShaderNodeGroup')
    rayleigh_grp.node_tree = utils.get_or_create_planet_rayleigh_group()
    rayleigh_grp.name = "X4_Rayleigh_Atmo"
    rayleigh_grp.location = (3080, -140)
    links.new(sundir_grp.outputs['SunDir'], rayleigh_grp.inputs['SunDir'])
    links.new(val_wave_r.outputs[0], rayleigh_grp.inputs['WavelengthR'])
    links.new(val_wave_g.outputs[0], rayleigh_grp.inputs['WavelengthG'])
    links.new(val_wave_b.outputs[0], rayleigh_grp.inputs['WavelengthB'])
    links.new(val_inner_rad.outputs[0], rayleigh_grp.inputs['InnerRadius'])
    links.new(val_outer_rad.outputs[0], rayleigh_grp.inputs['OuterRadius'])
    links.new(val_scale_depth.outputs[0], rayleigh_grp.inputs['ScaleDepth'])
    links.new(val_kr.outputs[0], rayleigh_grp.inputs['Kr'])
    links.new(val_km.outputs[0], rayleigh_grp.inputs['Km'])
    links.new(val_esun.outputs[0], rayleigh_grp.inputs['ESun'])

    rad_diff = _new_math(nodes, 'SUBTRACT', (3080, -480))
    links.new(val_outer_rad.outputs[0], rad_diff.inputs[0])
    links.new(val_inner_rad.outputs[0], rad_diff.inputs[1])
    has_atmo_shell = _new_math(nodes, 'GREATER_THAN', (3220, -480))
    links.new(rad_diff.outputs[0], has_atmo_shell.inputs[0])
    has_atmo_shell.inputs[1].default_value = 0.001
    atmo_col_gated = _new_vmath(nodes, 'SCALE', (3380, -240))
    links.new(rayleigh_grp.outputs['Col'], atmo_col_gated.inputs[0])
    links.new(has_atmo_shell.outputs[0], atmo_col_gated.inputs['Scale'])

    uv_node = nodes.new('ShaderNodeTexCoord')
    uv_node.location = (-2050, 600)
    raw_uv = uv_node.outputs['UV']

    sep_uv = nodes.new('ShaderNodeSeparateXYZ')
    sep_uv.location = (-1880, 600)
    links.new(raw_uv, sep_uv.inputs[0])
    u_raw = sep_uv.outputs[0]
    v_raw = sep_uv.outputs[1]

    cs_half = _new_math(nodes, 'MULTIPLY', (-1880, 760))
    links.new(val_cloud_speed.outputs[0], cs_half.inputs[0])
    cs_half.inputs[1].default_value = 0.5
    cs_delta = _new_math(nodes, 'MULTIPLY', (-1720, 760))
    links.new(time_sec.outputs[0], cs_delta.inputs[0])
    links.new(cs_half.outputs[0], cs_delta.inputs[1])
    u_io0 = _new_math(nodes, 'ADD', (-1560, 660))
    links.new(u_raw, u_io0.inputs[0])
    links.new(cs_delta.outputs[0], u_io0.inputs[1])

    if utils.mat_has_uv_layer(mat, "uv2"):
        uv2_node = nodes.new('ShaderNodeUVMap')
        uv2_node.uv_map = "uv2"
        uv2_node.location = (-2050, 1150)
        uv_mv_src = uv2_node.outputs['UV']
    else:
        uv_mv_src = raw_uv

    sep_uv2 = nodes.new('ShaderNodeSeparateXYZ')
    sep_uv2.location = (-1880, 1150)
    links.new(uv_mv_src, sep_uv2.inputs[0])

    uv_mv_coords = _make_uv_transform(
        nodes, links, sep_uv2.outputs[0], sep_uv2.outputs[1],
        1.0, 1.0, 0.0, 0.0, loc=(-1720, 1150)
    )
    links.new(uv_mv_coords, t_uvoff.inputs['Vector'])

    blur_rad = _new_math(nodes, 'MULTIPLY', (-1680, 1340), use_clamp=True)
    links.new(val_blur.outputs[0], blur_rad.inputs[0])
    blur_rad.inputs[1].default_value = 0.002
    blur_cl = _new_math(nodes, 'MINIMUM', (-1540, 1340))
    links.new(blur_rad.outputs[0], blur_cl.inputs[0])
    blur_cl.inputs[1].default_value = 0.025
    blur_neg = _new_math(nodes, 'MULTIPLY', (-1400, 1340))
    links.new(blur_cl.outputs[0], blur_neg.inputs[0])
    blur_neg.inputs[1].default_value = -1.0

    uvoff_sum = t_uvoff.outputs['Color']
    blur_taps = [
        ("TEX_uvoffset_map_B1", blur_cl.outputs[0], blur_cl.outputs[0], 1480),
        ("TEX_uvoffset_map_B2", blur_neg.outputs[0], blur_cl.outputs[0], 1380),
        ("TEX_uvoffset_map_B3", blur_cl.outputs[0], blur_neg.outputs[0], 1020),
        ("TEX_uvoffset_map_B4", blur_neg.outputs[0], blur_neg.outputs[0], 920),
    ]
    for b_idx, (b_name, dx_s, dy_s, by_loc) in enumerate(blur_taps):
        cb = nodes.new('ShaderNodeCombineXYZ'); cb.location = (-1620, by_loc)
        links.new(dx_s, cb.inputs[0]); links.new(dy_s, cb.inputs[1])
        uv_b = _new_vmath(nodes, 'ADD', (-1480, by_loc))
        links.new(uv_mv_coords, uv_b.inputs[0]); links.new(cb.outputs['Vector'], uv_b.inputs[1])
        tb = _clone_tex_node(nodes, t_uvoff, b_name, loc=(-1350, by_loc))
        links.new(uv_b.outputs['Vector'], tb.inputs['Vector'])
        add_b = _new_vmath(nodes, 'ADD', (-1060, 1150 - b_idx * 60))
        links.new(uvoff_sum, add_b.inputs[0]); links.new(tb.outputs['Color'], add_b.inputs[1])
        uvoff_sum = add_b.outputs['Vector']

    uvoff_avg = _new_vmath(nodes, 'SCALE', (-920, 1150))
    links.new(uvoff_sum, uvoff_avg.inputs[0])
    uvoff_avg.inputs['Scale'].default_value = 0.2

    mv_center = _new_vmath(nodes, 'SUBTRACT', (-780, 1150))
    links.new(uvoff_avg.outputs['Vector'], mv_center.inputs[0])
    mv_center.inputs[1].default_value = (0.5, 0.5, 0.5)
    mv_two = _new_vmath(nodes, 'MULTIPLY', (-640, 1150))
    links.new(mv_center.outputs['Vector'], mv_two.inputs[0])
    mv_two.inputs[1].default_value = (2.0, 2.0, 0.0)

    mv_str_1 = _new_math(nodes, 'MULTIPLY', (-780, 980))
    links.new(val_uvoff_str.outputs[0], mv_str_1.inputs[0])
    links.new(val_mv_mode.outputs[0], mv_str_1.inputs[1])
    mv_str_2 = _new_math(nodes, 'MULTIPLY', (-640, 980))
    links.new(mv_str_1.outputs[0], mv_str_2.inputs[0])
    links.new(flag_nodes["Has_UvOffset_Value"].outputs[0], mv_str_2.inputs[1])

    mv_delta = _new_vmath(nodes, 'SCALE', (-500, 1150))
    links.new(mv_two.outputs['Vector'], mv_delta.inputs[0])
    links.new(mv_str_2.outputs[0], mv_delta.inputs['Scale'])

    diff_u_minus05 = _new_math(nodes, 'SUBTRACT', (-1280, 560))
    links.new(val_diff_u.outputs[0], diff_u_minus05.inputs[0])
    diff_u_minus05.inputs[1].default_value = 0.5

    diff_spd_1 = _new_math(nodes, 'MULTIPLY', (-1280, 680))
    links.new(time_sec.outputs[0], diff_spd_1.inputs[0])
    links.new(val_diff_speed.outputs[0], diff_spd_1.inputs[1])
    diff_spd_002 = _new_math(nodes, 'MULTIPLY', (-1140, 680))
    links.new(diff_spd_1.outputs[0], diff_spd_002.inputs[0])
    diff_spd_002.inputs[1].default_value = 0.02

    uv_nonmv = _make_uv_transform(
        nodes, links, u_io0.outputs[0], v_raw,
        1.0, val_diff_scale_v.outputs[0],
        diff_u_minus05.outputs[0], val_diff_v.outputs[0],
        u_speed_delta=diff_spd_002.outputs[0],
        loc=(-980, 580)
    )
    t_diff_nonmv = _clone_tex_node(nodes, t_diff, "TEX_diffuse_map_NONMV", loc=(-500, 560))
    links.new(uv_nonmv, t_diff_nonmv.inputs['Vector'])

    nonmv_lin = nodes.new('ShaderNodeGamma')
    nonmv_lin.inputs['Gamma'].default_value = 2.2
    nonmv_lin.location = (-220, 560)
    links.new(t_diff_nonmv.outputs['Color'], nonmv_lin.inputs['Color'])

    nonmv_gain_1 = _new_math(nodes, 'MULTIPLY', (-220, 440))
    links.new(val_diff_str.outputs[0], nonmv_gain_1.inputs[0])
    nonmv_gain_1.inputs[1].default_value = 2.0
    nonmv_gain = _new_math(nodes, 'MULTIPLY', (-80, 440))
    links.new(nonmv_gain_1.outputs[0], nonmv_gain.inputs[0])
    links.new(flag_nodes["Has_Diff_Value"].outputs[0], nonmv_gain.inputs[1])

    nonmv_base_rgb = _new_vmath(nodes, 'SCALE', (80, 560))
    links.new(nonmv_lin.outputs['Color'], nonmv_base_rgb.inputs[0])
    links.new(nonmv_gain.outputs[0], nonmv_base_rgb.inputs['Scale'])

    mv_base_rgb, mv_parallax_vec, curr_depth_sock, shadow_factor_sock, mv_norm_uvs = _build_mv_base_and_shadow(
        nodes, links, t_diff, t_uvoff,
        u_io0.outputs[0], v_raw, uv_mv_coords,
        val_samples, val_uvoff_str, val_cloudoff_x, val_cloudoff_y, val_parallax,
        mv_delta.outputs['Vector'],
        flag_nodes["Has_Diff_Value"].outputs[0],
        flag_nodes["Has_UvOffset_Value"].outputs[0],
        val_mv_mode.outputs[0],
        sundir_grp.outputs['SunDir'],
        loc=(-500, 900)
    )

    mix_base_mode = nodes.new('ShaderNodeMix')
    mix_base_mode.location = (700, 720)
    color_base_init = _link_mix_rgba(
        links, mix_base_mode, 'MIX', val_mv_mode.outputs[0],
        nonmv_base_rgb.outputs['Vector'], mv_base_rgb
    )

    if utils.mat_has_vcol_layer(mat, "col"):
        attr_col = nodes.new('ShaderNodeAttribute')
        attr_col.attribute_name = "col"
        attr_col.location = (-1350, 200)
        sep_vcol = nodes.new('ShaderNodeSeparateColor')
        sep_vcol.location = (-1180, 200)
        links.new(attr_col.outputs['Color'], sep_vcol.inputs[0])
        vcol_r_sock = _get_sep_channel(sep_vcol, 'Red')
    else:
        vcol_r_node = nodes.new('ShaderNodeValue')
        vcol_r_node.name = "VCol_Fallback"
        vcol_r_node.outputs[0].default_value = 1.0
        vcol_r_node.location = (-1180, 200)
        vcol_r_sock = vcol_r_node.outputs[0]

    avg_detail, oct_norm_uvs = _build_detail_octaves(
        nodes, links, t_diff_det, u_io0.outputs[0], v_raw, time_sec.outputs[0],
        val_det_til_u, val_det_til_v, val_det_scale_v, val_det_u, val_det_v,
        val_det_speed, val_samples, val_mv_mode.outputs[0],
        mv_delta.outputs['Vector'], mv_parallax_vec,
        base_loc=(-500, 50)
    )

    sep_det = nodes.new('ShaderNodeSeparateColor')
    sep_det.location = (820, 60)
    links.new(avg_detail, sep_det.inputs[0])
    det_r = _get_sep_channel(sep_det, 'Red')

    cut_low = _new_math(nodes, 'SUBTRACT', (820, -100))
    links.new(val_det_cutoff.outputs[0], cut_low.inputs[0])
    cut_low.inputs[1].default_value = 0.2

    det_smooth = nodes.new('ShaderNodeMapRange')
    det_smooth.interpolation_type = 'SMOOTHSTEP'
    det_smooth.clamp = True
    det_smooth.location = (980, -40)
    links.new(det_r, det_smooth.inputs[0])
    links.new(cut_low.outputs[0], det_smooth.inputs[1])
    links.new(val_det_cutoff.outputs[0], det_smooth.inputs[2])

    det_str_vcol = _new_math(nodes, 'MULTIPLY', (820, 200))
    links.new(val_det_str.outputs[0], det_str_vcol.inputs[0])
    links.new(vcol_r_sock, det_str_vcol.inputs[1])

    samples_active = _new_math(nodes, 'GREATER_THAN', (980, 200))
    links.new(val_samples.outputs[0], samples_active.inputs[0])
    samples_active.inputs[1].default_value = 0.5

    det_str_active = _new_math(nodes, 'MULTIPLY', (1120, 200))
    links.new(det_str_vcol.outputs[0], det_str_active.inputs[0])
    links.new(samples_active.outputs[0], det_str_active.inputs[1])

    det_fac = _new_math(nodes, 'MULTIPLY', (1260, 80))
    links.new(det_str_active.outputs[0], det_fac.inputs[0])
    links.new(det_smooth.outputs['Result'], det_fac.inputs[1])

    det_scaled = _new_vmath(nodes, 'SCALE', (1400, 160))
    links.new(avg_detail, det_scaled.inputs[0])
    links.new(det_fac.outputs[0], det_scaled.inputs['Scale'])

    det_max = _new_vmath(nodes, 'MAXIMUM', (1540, 320))
    links.new(color_base_init, det_max.inputs[0])
    links.new(det_scaled.outputs['Vector'], det_max.inputs[1])

    mix_has_det = nodes.new('ShaderNodeMix')
    mix_has_det.location = (1680, 400)
    color_after_det_raw = _link_mix_rgba(
        links, mix_has_det, 'MIX', flag_nodes["Has_DiffDetail_Value"].outputs[0],
        color_base_init, det_max.outputs['Vector']
    )

    sat_min = _new_vmath(nodes, 'MAXIMUM', (1840, 400))
    links.new(color_after_det_raw, sat_min.inputs[0])
    sat_min.inputs[1].default_value = (0.0, 0.0, 0.0)
    sat_max = _new_vmath(nodes, 'MINIMUM', (1980, 400))
    links.new(sat_min.outputs['Vector'], sat_max.inputs[0])
    sat_max.inputs[1].default_value = (1.0, 1.0, 1.0)
    color_after_detail = sat_max.outputs['Vector']

    sep_after_det = nodes.new('ShaderNodeSeparateColor')
    sep_after_det.location = (1200, 560)
    links.new(color_after_detail, sep_after_det.inputs[0])
    after_det_r = _get_sep_channel(sep_after_det, 'Red')
    after_det_b = _get_sep_channel(sep_after_det, 'Blue')

    h_u_mul = _new_math(nodes, 'MULTIPLY', (1200, 720))
    links.new(val_height_off_u.outputs[0], h_u_mul.inputs[0])
    h_u_mul.inputs[1].default_value = 0.03125
    h_u_final = _new_math(nodes, 'ADD', (1340, 720))
    h_u_final.inputs[0].default_value = 0.015625
    links.new(h_u_mul.outputs[0], h_u_final.inputs[1])

    r_safe_lo = _new_math(nodes, 'MAXIMUM', (1060, 440))
    links.new(after_det_r, r_safe_lo.inputs[0])
    r_safe_lo.inputs[1].default_value = 0.001
    r_safe = _new_math(nodes, 'MINIMUM', (1130, 440))
    links.new(r_safe_lo.outputs[0], r_safe.inputs[0])
    r_safe.inputs[1].default_value = 0.999

    h_v_mul = _new_math(nodes, 'MULTIPLY', (1200, 440))
    links.new(r_safe.outputs[0], h_v_mul.inputs[0])
    links.new(val_height_scale_v.outputs[0], h_v_mul.inputs[1])
    h_v_x4 = _new_math(nodes, 'ADD', (1340, 440))
    links.new(h_v_mul.outputs[0], h_v_x4.inputs[0])
    links.new(val_height_off_v.outputs[0], h_v_x4.inputs[1])
    h_v_bl = _new_math(nodes, 'SUBTRACT', (1480, 440))
    h_v_bl.inputs[0].default_value = 1.0
    links.new(h_v_x4.outputs[0], h_v_bl.inputs[1])

    comb_h_uv = nodes.new('ShaderNodeCombineXYZ')
    comb_h_uv.location = (1520, 600)
    links.new(h_u_final.outputs[0], comb_h_uv.inputs[0])
    links.new(h_v_bl.outputs[0], comb_h_uv.inputs[1])
    links.new(comb_h_uv.outputs[0], t_height.inputs['Vector'])

    height_col = _new_vmath(nodes, 'SCALE', (1940, 560))
    links.new(t_height.outputs['Color'], height_col.inputs[0])
    links.new(flag_nodes["Has_Height_Value"].outputs[0], height_col.inputs['Scale'])

    mix_screen = nodes.new('ShaderNodeMix')
    mix_screen.location = (2120, 480)
    screened_col = _link_mix_rgba(
        links, mix_screen, 'SCREEN', 1.0,
        color_after_detail, height_col.outputs['Vector'], clamp_result=True
    )

    add_h_avg = _new_vmath(nodes, 'ADD', (2280, 480))
    links.new(screened_col, add_h_avg.inputs[0])
    links.new(height_col.outputs['Vector'], add_h_avg.inputs[1])

    avg_h = _new_vmath(nodes, 'SCALE', (2420, 480))
    avg_h.inputs['Scale'].default_value = 0.5
    links.new(add_h_avg.outputs['Vector'], avg_h.inputs[0])

    mix_cf = nodes.new('ShaderNodeMix')
    mix_cf.location = (2580, 480)
    surface_color = _link_mix_rgba(
        links, mix_cf, 'MIX', val_color_factor.outputs[0],
        avg_h.outputs['Vector'], height_col.outputs['Vector']
    )

    sep_h = nodes.new('ShaderNodeSeparateColor')
    sep_h.location = (2120, 280)
    links.new(height_col.outputs['Vector'], sep_h.inputs[0])
    h_b = _get_sep_channel(sep_h, 'Blue')

    b_sum = _new_math(nodes, 'ADD', (2280, 240))
    links.new(after_det_b, b_sum.inputs[0])
    links.new(h_b, b_sum.inputs[1])
    b_half = _new_math(nodes, 'MULTIPLY', (2420, 240))
    links.new(b_sum.outputs[0], b_half.inputs[0])
    b_half.inputs[1].default_value = 0.5
    smooth_val = _new_math(nodes, 'MULTIPLY', (2580, 240), use_clamp=True)
    links.new(b_half.outputs[0], smooth_val.inputs[0])
    links.new(val_smoothness_max.outputs[0], smooth_val.inputs[1])

    shadow_pow = _new_math(nodes, 'POWER', (2420, 720))
    links.new(shadow_factor_sock, shadow_pow.inputs[0])
    links.new(val_cloud_shadow.outputs[0], shadow_pow.inputs[1])

    mix_sh_pow = nodes.new('ShaderNodeMix')
    mix_sh_pow.location = (2580, 720)
    eff_shadow = _link_mix_float(links, mix_sh_pow, val_mv_mode.outputs[0], 1.0, shadow_pow.outputs[0])

    eff_bright = _new_math(nodes, 'MULTIPLY', (2740, 720))
    links.new(val_val.outputs[0], eff_bright.inputs[0])
    links.new(eff_shadow, eff_bright.inputs[1])

    cm_bright = _new_vmath(nodes, 'SCALE', (2880, 480))
    links.new(surface_color, cm_bright.inputs[0])
    links.new(eff_bright.outputs[0], cm_bright.inputs['Scale'])

    c_sub = _new_vmath(nodes, 'SUBTRACT', (3020, 480))
    links.new(cm_bright.outputs['Vector'], c_sub.inputs[0])
    c_sub.inputs[1].default_value = (0.5, 0.5, 0.5)

    c_mul = _new_vmath(nodes, 'SCALE', (3160, 480))
    links.new(c_sub.outputs['Vector'], c_mul.inputs[0])
    links.new(val_contrast.outputs[0], c_mul.inputs['Scale'])

    c_add = _new_vmath(nodes, 'ADD', (3300, 480))
    links.new(c_mul.outputs['Vector'], c_add.inputs[0])
    c_add.inputs[1].default_value = (0.5, 0.5, 0.5)

    hue_rad = _new_math(nodes, 'RADIANS', (3160, 640))
    links.new(val_hue.outputs[0], hue_rad.inputs[0])
    hue_neg = _new_math(nodes, 'MULTIPLY', (3300, 640))
    links.new(hue_rad.outputs[0], hue_neg.inputs[0])
    hue_neg.inputs[1].default_value = -1.0

    cm_node = nodes.new('ShaderNodeGroup')
    cm_node.node_tree = utils._get_or_create_colormatrix_group()
    cm_node.name = "X4_Gas_ColorMatrix"
    cm_node.location = (3480, 480)
    links.new(c_add.outputs['Vector'], cm_node.inputs['Color'])
    cm_node.inputs['Brightness'].default_value = 1.0
    links.new(val_sat.outputs[0], cm_node.inputs['Saturation'])
    links.new(hue_neg.outputs[0], cm_node.inputs['HueRad'])

    mix_norm_uv1 = nodes.new('ShaderNodeMix')
    mix_norm_uv1.data_type = 'VECTOR'
    mix_norm_uv1.location = (1180, -520)
    links.new(val_mv_mode.outputs[0], mix_norm_uv1.inputs['Factor'])
    links.new(uv_nonmv, mix_norm_uv1.inputs[4])
    links.new(mv_norm_uvs[0], mix_norm_uv1.inputs[5])
    links.new(mix_norm_uv1.outputs[1], t_norm.inputs['Vector'])

    def _signed_xy(tex_out, lx_p, ly_p):
        m_add = _new_vmath(nodes, 'MULTIPLY_ADD', (lx_p, ly_p))
        links.new(tex_out, m_add.inputs[0])
        m_add.inputs[1].default_value = (2.0, 2.0, 0.0)
        m_add.inputs[2].default_value = (-1.0, -1.0, 0.0)
        return m_add.outputs['Vector']

    n1_xy = _signed_xy(t_norm.outputs['Color'], 1680, -480)

    t_norm_l2 = _clone_tex_node(nodes, t_norm, "TEX_normal_map_LYR2", loc=(1400, -680))
    links.new(mv_norm_uvs[1], t_norm_l2.inputs['Vector'])
    t_norm_l3 = _clone_tex_node(nodes, t_norm, "TEX_normal_map_LYR3", loc=(1400, -820))
    links.new(mv_norm_uvs[2], t_norm_l3.inputs['Vector'])

    n2_xy = _signed_xy(t_norm_l2.outputs['Color'], 1680, -640)
    n3_xy = _signed_xy(t_norm_l3.outputs['Color'], 1680, -780)

    g_l2 = _new_math(nodes, 'GREATER_THAN', (1680, -560)); links.new(val_samples.outputs[0], g_l2.inputs[0]); g_l2.inputs[1].default_value = 1.5
    w_l2 = _new_math(nodes, 'MULTIPLY', (1820, -560)); links.new(g_l2.outputs[0], w_l2.inputs[0]); links.new(val_mv_mode.outputs[0], w_l2.inputs[1])
    n2_sc = _new_vmath(nodes, 'SCALE', (1840, -640)); links.new(n2_xy, n2_sc.inputs[0]); links.new(w_l2.outputs[0], n2_sc.inputs['Scale'])

    g_l3 = _new_math(nodes, 'GREATER_THAN', (1680, -700)); links.new(val_samples.outputs[0], g_l3.inputs[0]); g_l3.inputs[1].default_value = 2.5
    w_l3 = _new_math(nodes, 'MULTIPLY', (1820, -700)); links.new(g_l3.outputs[0], w_l3.inputs[0]); links.new(val_mv_mode.outputs[0], w_l3.inputs[1])
    n3_sc = _new_vmath(nodes, 'SCALE', (1840, -780)); links.new(n3_xy, n3_sc.inputs[0]); links.new(w_l3.outputs[0], n3_sc.inputs['Scale'])

    nsum_12 = _new_vmath(nodes, 'ADD', (2000, -560)); links.new(n1_xy, nsum_12.inputs[0]); links.new(n2_sc.outputs['Vector'], nsum_12.inputs[1])
    nsum_123 = _new_vmath(nodes, 'ADD', (2140, -560)); links.new(nsum_12.outputs['Vector'], nsum_123.inputs[0]); links.new(n3_sc.outputs['Vector'], nsum_123.inputs[1])

    nw_12 = _new_math(nodes, 'ADD', (2000, -680)); nw_12.inputs[0].default_value = 1.0; links.new(w_l2.outputs[0], nw_12.inputs[1])
    nw_tot = _new_math(nodes, 'ADD', (2140, -680)); links.new(nw_12.outputs[0], nw_tot.inputs[0]); links.new(w_l3.outputs[0], nw_tot.inputs[1])
    nw_inv = _new_math(nodes, 'DIVIDE', (2280, -680)); nw_inv.inputs[0].default_value = 1.0; links.new(nw_tot.outputs[0], nw_inv.inputs[1])

    n_base_avg = _new_vmath(nodes, 'SCALE', (2280, -560))
    links.new(nsum_123.outputs['Vector'], n_base_avg.inputs[0])
    links.new(nw_inv.outputs[0], n_base_avg.inputs['Scale'])

    n_str_eff = _new_math(nodes, 'MULTIPLY', (2280, -440))
    links.new(val_norm_str.outputs[0], n_str_eff.inputs[0])
    links.new(flag_nodes["Has_Norm_Value"].outputs[0], n_str_eff.inputs[1])
    n_base_xy = _new_vmath(nodes, 'SCALE', (2440, -520))
    links.new(n_base_avg.outputs['Vector'], n_base_xy.inputs[0])
    links.new(n_str_eff.outputs[0], n_base_xy.inputs['Scale'])

    ndet_accum = None
    for o_uv, o_num in oct_norm_uvs:
        ny_loc = -960 - (o_num - 1) * 180
        if o_num == 1:
            tn_o = t_norm_det
            tn_o.location = (1400, ny_loc)
        else:
            tn_o = _clone_tex_node(nodes, t_norm_det, f"TEX_normal_detail_map_OCT{o_num}", loc=(1400, ny_loc))
        links.new(o_uv, tn_o.inputs['Vector'])

        nd_xy_i = _signed_xy(tn_o.outputs['Color'], 1680, ny_loc)
        nd_act_i = _new_math(nodes, 'GREATER_THAN', (1840, ny_loc - 60))
        links.new(val_samples.outputs[0], nd_act_i.inputs[0])
        nd_act_i.inputs[1].default_value = float(o_num) - 0.5
        nd_sc_i = _new_vmath(nodes, 'SCALE', (2000, ny_loc))
        links.new(nd_xy_i, nd_sc_i.inputs[0])
        links.new(nd_act_i.outputs[0], nd_sc_i.inputs['Scale'])

        if ndet_accum is None:
            ndet_accum = nd_sc_i.outputs['Vector']
        else:
            nd_add = _new_vmath(nodes, 'ADD', (2160, ny_loc + 40))
            links.new(ndet_accum, nd_add.inputs[0])
            links.new(nd_sc_i.outputs['Vector'], nd_add.inputs[1])
            ndet_accum = nd_add.outputs['Vector']

    nd_str_1 = _new_math(nodes, 'MULTIPLY', (2160, -900))
    links.new(val_norm_det_str.outputs[0], nd_str_1.inputs[0])
    links.new(flag_nodes["Has_NormDet_Value"].outputs[0], nd_str_1.inputs[1])
    nd_str_eff = _new_math(nodes, 'MULTIPLY', (2300, -900))
    links.new(nd_str_1.outputs[0], nd_str_eff.inputs[0])
    links.new(flag_nodes["Has_Norm_Value"].outputs[0], nd_str_eff.inputs[1])

    ndet_xy = _new_vmath(nodes, 'SCALE', (2440, -960))
    links.new(ndet_accum, ndet_xy.inputs[0])
    links.new(nd_str_eff.outputs[0], ndet_xy.inputs['Scale'])

    n_comb_xy_0 = _new_vmath(nodes, 'ADD', (2600, -680))
    links.new(n_base_xy.outputs['Vector'], n_comb_xy_0.inputs[0])
    links.new(ndet_xy.outputs['Vector'], n_comb_xy_0.inputs[1])

    geom_n = nodes.new('ShaderNodeNewGeometry')
    geom_n.location = (2160, -1580)
    sep_gn = nodes.new('ShaderNodeSeparateXYZ')
    sep_gn.location = (2320, -1580)
    links.new(geom_n.outputs['Normal'], sep_gn.inputs[0])
    sep_sc = nodes.new('ShaderNodeSeparateColor')
    sep_sc.location = (2320, -1440)
    links.new(surface_color, sep_sc.inputs[0])

    det_r_sm = _new_math(nodes, 'MULTIPLY', (2320, -1320))
    links.new(det_r, det_r_sm.inputs[0])
    links.new(det_smooth.outputs['Result'], det_r_sm.inputs[1])
    det_r_sm_g = _new_math(nodes, 'MULTIPLY', (2460, -1320))
    links.new(det_r_sm.outputs[0], det_r_sm_g.inputs[0])
    links.new(flag_nodes["Has_DiffDetail_Value"].outputs[0], det_r_sm_g.inputs[1])

    sh_sum_r = _new_math(nodes, 'ADD', (2600, -1380))
    links.new(_get_sep_channel(sep_sc, 'Red'), sh_sum_r.inputs[0])
    links.new(det_r_sm_g.outputs[0], sh_sum_r.inputs[1])

    non_mv_gate = _new_math(nodes, 'SUBTRACT', (2460, -1580), use_clamp=True)
    non_mv_gate.inputs[0].default_value = 1.0
    links.new(val_mv_mode.outputs[0], non_mv_gate.inputs[1])
    sh_gate = _new_math(nodes, 'MULTIPLY', (2600, -1580))
    links.new(non_mv_gate.outputs[0], sh_gate.inputs[0])
    links.new(flag_nodes["Has_Norm_Value"].outputs[0], sh_gate.inputs[1])

    sh_x_1 = _new_math(nodes, 'MULTIPLY', (2740, -1480))
    links.new(sep_gn.outputs[0], sh_x_1.inputs[0])
    sh_x_1.inputs[1].default_value = -0.25
    sh_x_2 = _new_math(nodes, 'MULTIPLY', (2880, -1440))
    links.new(sh_x_1.outputs[0], sh_x_2.inputs[0])
    links.new(sh_sum_r.outputs[0], sh_x_2.inputs[1])
    sh_x = _new_math(nodes, 'MULTIPLY', (3020, -1480))
    links.new(sh_x_2.outputs[0], sh_x.inputs[0])
    links.new(sh_gate.outputs[0], sh_x.inputs[1])

    comb_shear = nodes.new('ShaderNodeCombineXYZ')
    comb_shear.location = (3160, -1480)
    links.new(sh_x.outputs[0], comb_shear.inputs[0])

    n_xy_final = _new_vmath(nodes, 'ADD', (2800, -680))
    links.new(n_comb_xy_0.outputs['Vector'], n_xy_final.inputs[0])
    links.new(comb_shear.outputs['Vector'], n_xy_final.inputs[1])

    dot_nxy = _new_vmath(nodes, 'DOT_PRODUCT', (2960, -780))
    links.new(n_xy_final.outputs['Vector'], dot_nxy.inputs[0])
    links.new(n_xy_final.outputs['Vector'], dot_nxy.inputs[1])
    one_m_nxy = _new_math(nodes, 'SUBTRACT', (3100, -780), use_clamp=True)
    one_m_nxy.inputs[0].default_value = 1.0
    links.new(dot_nxy.outputs['Value'], one_m_nxy.inputs[1])
    nz_sqrt = _new_math(nodes, 'SQRT', (3240, -780))
    links.new(one_m_nxy.outputs[0], nz_sqrt.inputs[0])
    comb_nz = nodes.new('ShaderNodeCombineXYZ')
    comb_nz.location = (3380, -780)
    links.new(nz_sqrt.outputs[0], comb_nz.inputs['Z'])

    n_ts_raw = _new_vmath(nodes, 'ADD', (3520, -680))
    links.new(n_xy_final.outputs['Vector'], n_ts_raw.inputs[0])
    links.new(comb_nz.outputs['Vector'], n_ts_raw.inputs[1])
    n_ts_norm = _new_vmath(nodes, 'NORMALIZE', (3660, -680))
    links.new(n_ts_raw.outputs['Vector'], n_ts_norm.inputs[0])
    n_repack = _new_vmath(nodes, 'MULTIPLY_ADD', (3800, -680))
    links.new(n_ts_norm.outputs['Vector'], n_repack.inputs[0])
    n_repack.inputs[1].default_value = (0.5, 0.5, 0.5)
    n_repack.inputs[2].default_value = (0.5, 0.5, 0.5)

    nmap = nodes.new('ShaderNodeNormalMap')
    nmap.inputs['Strength'].default_value = 1.0
    nmap.location = (3980, -680)
    links.new(n_repack.outputs['Vector'], nmap.inputs['Color'])
    world_normal_sock = nmap.outputs['Normal']

    glow_uv = _make_uv_transform(
        nodes, links, u_io0.outputs[0], v_raw,
        1.0, 1.0,
        val_det_u.outputs[0], val_det_v.outputs[0],
        loc=(1280, -180)
    )
    links.new(glow_uv, t_glow.inputs['Vector'])

    g_scaled = _new_vmath(nodes, 'SCALE', (1960, -180))
    links.new(t_glow.outputs['Color'], g_scaled.inputs[0])
    links.new(val_glow_str.outputs[0], g_scaled.inputs['Scale'])

    g_br = _new_vmath(nodes, 'SCALE', (2120, -180))
    links.new(g_scaled.outputs['Vector'], g_br.inputs[0])
    links.new(val_val.outputs[0], g_br.inputs['Scale'])
    g_csub = _new_vmath(nodes, 'SUBTRACT', (2260, -180))
    links.new(g_br.outputs['Vector'], g_csub.inputs[0])
    g_csub.inputs[1].default_value = (0.5, 0.5, 0.5)
    g_cmul = _new_vmath(nodes, 'SCALE', (2400, -180))
    links.new(g_csub.outputs['Vector'], g_cmul.inputs[0])
    links.new(val_contrast.outputs[0], g_cmul.inputs['Scale'])
    g_cadd = _new_vmath(nodes, 'ADD', (2540, -180))
    links.new(g_cmul.outputs['Vector'], g_cadd.inputs[0])
    g_cadd.inputs[1].default_value = (0.5, 0.5, 0.5)

    cm_glow = nodes.new('ShaderNodeGroup')
    cm_glow.node_tree = utils._get_or_create_colormatrix_group()
    cm_glow.name = "X4_BD_Glow_ColorMatrix"
    cm_glow.location = (2700, -180)
    links.new(g_cadd.outputs['Vector'], cm_glow.inputs['Color'])
    cm_glow.inputs['Brightness'].default_value = 1.0
    links.new(val_sat.outputs[0], cm_glow.inputs['Saturation'])
    links.new(hue_neg.outputs[0], cm_glow.inputs['HueRad'])

    v_eye_norm = _new_vmath(nodes, 'NORMALIZE', (3800, -960))
    links.new(geom_n.outputs['Incoming'], v_eye_norm.inputs[0])
    bd_dot_vn = _new_vmath(nodes, 'DOT_PRODUCT', (3980, -960))
    links.new(v_eye_norm.outputs['Vector'], bd_dot_vn.inputs[0])
    links.new(world_normal_sock, bd_dot_vn.inputs[1])
    bd_ndotv = _new_math(nodes, 'ABSOLUTE', (4120, -960), use_clamp=True)
    links.new(bd_dot_vn.outputs['Value'], bd_ndotv.inputs[0])
    bd_one_m = _new_math(nodes, 'SUBTRACT', (4260, -960), use_clamp=True)
    bd_one_m.inputs[0].default_value = 1.0
    links.new(bd_ndotv.outputs[0], bd_one_m.inputs[1])

    bd_t1_k = _new_math(nodes, 'MULTIPLY', (4260, -840))
    links.new(bd_ndotv.outputs[0], bd_t1_k.inputs[0])
    bd_t1_k.inputs[1].default_value = 0.5
    bd_t1 = _new_vmath(nodes, 'SCALE', (4420, -840))
    links.new(cm_glow.outputs['Color'], bd_t1.inputs[0])
    links.new(bd_t1_k.outputs[0], bd_t1.inputs['Scale'])

    f_p015 = _new_math(nodes, 'POWER', (4420, -980), use_clamp=True)
    links.new(bd_one_m.outputs[0], f_p015.inputs[0]); f_p015.inputs[1].default_value = 0.15
    inv_f015 = _new_math(nodes, 'SUBTRACT', (4560, -980), use_clamp=True)
    inv_f015.inputs[0].default_value = 1.0; links.new(f_p015.outputs[0], inv_f015.inputs[1])
    k_f015 = _new_math(nodes, 'MULTIPLY', (4700, -980))
    links.new(inv_f015.outputs[0], k_f015.inputs[0]); k_f015.inputs[1].default_value = 6.0

    f_p005 = _new_math(nodes, 'POWER', (4420, -1100), use_clamp=True)
    links.new(bd_one_m.outputs[0], f_p005.inputs[0]); f_p005.inputs[1].default_value = 0.05
    inv_f005 = _new_math(nodes, 'SUBTRACT', (4560, -1100), use_clamp=True)
    inv_f005.inputs[0].default_value = 1.0; links.new(f_p005.outputs[0], inv_f005.inputs[1])
    k_f005 = _new_math(nodes, 'MULTIPLY', (4700, -1100))
    links.new(inv_f005.outputs[0], k_f005.inputs[0]); k_f005.inputs[1].default_value = 12.0

    k_hot_sum = _new_math(nodes, 'ADD', (4840, -1040))
    links.new(k_f015.outputs[0], k_hot_sum.inputs[0])
    links.new(k_f005.outputs[0], k_hot_sum.inputs[1])
    k_hot_a = _new_math(nodes, 'MULTIPLY', (4980, -1040))
    links.new(k_hot_sum.outputs[0], k_hot_a.inputs[0])
    links.new(t_glow.outputs['Alpha'], k_hot_a.inputs[1])
    k_hot_str = _new_math(nodes, 'MULTIPLY', (5120, -1040))
    links.new(k_hot_a.outputs[0], k_hot_str.inputs[0])
    links.new(val_glow_str.outputs[0], k_hot_str.inputs[1])

    bd_hot_rgb = _new_vmath(nodes, 'SCALE', (5260, -1040))
    links.new(t_glow.outputs['Color'], bd_hot_rgb.inputs[0])
    links.new(k_hot_str.outputs[0], bd_hot_rgb.inputs['Scale'])

    bd_glow_raw = _new_vmath(nodes, 'ADD', (5400, -900))
    links.new(bd_t1.outputs['Vector'], bd_glow_raw.inputs[0])
    links.new(bd_hot_rgb.outputs['Vector'], bd_glow_raw.inputs[1])

    bd_gate = _new_math(nodes, 'MULTIPLY', (5260, -760))
    links.new(val_bd_mode.outputs[0], bd_gate.inputs[0])
    links.new(flag_nodes["Has_Glow_Value"].outputs[0], bd_gate.inputs[1])

    bd_glow_final = _new_vmath(nodes, 'SCALE', (5560, -860))
    links.new(bd_glow_raw.outputs['Vector'], bd_glow_final.inputs[0])
    links.new(bd_gate.outputs[0], bd_glow_final.inputs['Scale'])

    strauss_grp = nodes.new('ShaderNodeGroup')
    strauss_grp.node_tree = utils.get_or_create_gas_strauss_compositor_group()
    strauss_grp.name = "X4_Gas_Strauss_Compositor"
    strauss_grp.location = (5800, 220)
    links.new(cm_node.outputs['Color'], strauss_grp.inputs['OutputColor'])
    links.new(world_normal_sock, strauss_grp.inputs['Normal'])
    links.new(sundir_grp.outputs['SunDir'], strauss_grp.inputs['SunDir'])
    links.new(sundir_grp.outputs['LightColor'], strauss_grp.inputs['LightColor'])
    links.new(smooth_val.outputs[0], strauss_grp.inputs['Smoothness'])
    strauss_grp.inputs['Metalness'].default_value = 0.1
    links.new(val_aniso_x.outputs[0], strauss_grp.inputs['AnisoX'])
    links.new(val_aniso_y.outputs[0], strauss_grp.inputs['AnisoY'])
    links.new(atmo_col_gated.outputs['Vector'], strauss_grp.inputs['AtmoCol'])
    links.new(val_density.outputs[0], strauss_grp.inputs['fDensity'])
    links.new(bd_glow_final.outputs['Vector'], strauss_grp.inputs['BDGlow'])

    out_emit = nodes.new('ShaderNodeEmission')
    out_emit.location = (6140, 220)
    links.new(strauss_grp.outputs['LinearColor'], out_emit.inputs['Color'])
    out_emit.inputs['Strength'].default_value = 1.0

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (6580, 220)

    if use_alpha_blend:
        dot_limb = _new_vmath(nodes, 'DOT_PRODUCT', (5800, -180))
        links.new(v_eye_norm.outputs['Vector'], dot_limb.inputs[0])
        links.new(geom_n.outputs['Normal'], dot_limb.inputs[1])
        ftemp = _new_math(nodes, 'ABSOLUTE', (5940, -180), use_clamp=True)
        links.new(dot_limb.outputs['Value'], ftemp.inputs[0])

        is_limb = _new_math(nodes, 'LESS_THAN', (6080, -100))
        links.new(ftemp.outputs[0], is_limb.inputs[0])
        is_limb.inputs[1].default_value = 0.075

        f_div_075 = _new_math(nodes, 'DIVIDE', (6080, -200))
        links.new(ftemp.outputs[0], f_div_075.inputs[0])
        f_div_075.inputs[1].default_value = 0.075

        cd_sub = _new_math(nodes, 'SUBTRACT', (5940, -320))
        links.new(curr_depth_sock, cd_sub.inputs[0])
        cd_sub.inputs[1].default_value = 0.75
        cd_sat = _new_math(nodes, 'MULTIPLY', (6080, -320), use_clamp=True)
        links.new(cd_sub.outputs[0], cd_sat.inputs[0])
        cd_sat.inputs[1].default_value = 10.0

        f_div_035 = _new_math(nodes, 'DIVIDE', (5940, -420), use_clamp=True)
        links.new(ftemp.outputs[0], f_div_035.inputs[0])
        f_div_035.inputs[1].default_value = 0.35
        f_pow07 = _new_math(nodes, 'POWER', (6080, -420))
        links.new(f_div_035.outputs[0], f_pow07.inputs[0])
        f_pow07.inputs[1].default_value = 0.7

        limb_sub_term = _new_math(nodes, 'MULTIPLY', (6220, -360))
        links.new(cd_sat.outputs[0], limb_sub_term.inputs[0])
        links.new(f_pow07.outputs[0], limb_sub_term.inputs[1])
        limb_a_raw = _new_math(nodes, 'SUBTRACT', (6220, -220), use_clamp=True)
        links.new(f_div_075.outputs[0], limb_a_raw.inputs[0])
        links.new(limb_sub_term.outputs[0], limb_a_raw.inputs[1])

        mix_limb = nodes.new('ShaderNodeMix')
        mix_limb.location = (6360, -180)
        limb_a = _link_mix_float(links, mix_limb, is_limb.outputs[0], 1.0, limb_a_raw.outputs[0])

        mix_mv_a = nodes.new('ShaderNodeMix')
        mix_mv_a.location = (6360, -40)
        final_alpha = _link_mix_float(links, mix_mv_a, val_mv_mode.outputs[0], 1.0, limb_a)

        transp_bsdf = nodes.new('ShaderNodeBsdfTransparent')
        transp_bsdf.location = (6140, 80)
        mix_sh = nodes.new('ShaderNodeMixShader')
        mix_sh.location = (6400, 220)
        links.new(final_alpha, mix_sh.inputs['Fac'])
        links.new(transp_bsdf.outputs['BSDF'], mix_sh.inputs[1])
        links.new(out_emit.outputs['Emission'], mix_sh.inputs[2])
        links.new(mix_sh.outputs['Shader'], node_out.inputs['Surface'])
    else:
        links.new(out_emit.outputs['Emission'], node_out.inputs['Surface'])

    return mat


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    return build_gas_planet_shader(
        mat, props, root_path, blend_mode=blend_mode,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked,
        shader_variant="p1_planet_gas", **kwargs
    )
