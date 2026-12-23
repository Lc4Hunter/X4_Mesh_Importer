import bpy
from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_complex_unlit_uvdistort"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode, default_opaque=True, prefer_hashed=False)

    uv_til = utils.get_tiling(props, "uvoffset", 1.0)
    uv_str = utils.get_float(props, ['uvoffsetstr'], 1.0)

    t_uvoff1 = utils.add_tex(
        nodes, links, props, root_path, "uvoffset_map",
        is_data=True, tiling=uv_til, uv_name="uv1",
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-2100, 600), mat=mat
    )

    def make_distorted_uv(t_off_node, uv_layer_name, loc):
        if t_off_node is None:
            return None
        vec_mad = nodes.new('ShaderNodeVectorMath')
        vec_mad.operation = 'MULTIPLY_ADD'
        vec_mad.inputs[1].default_value = (2.0 * uv_str, 2.0 * uv_str, 0.0)
        vec_mad.inputs[2].default_value = (-uv_str, -uv_str, 0.0)
        vec_mad.location = (loc[0], loc[1])
        links.new(t_off_node.outputs['Color'], vec_mad.inputs[0])

        if uv_layer_name != "uv1" and utils.mat_has_uv_layer(mat, uv_layer_name):
            uv_c = nodes.new('ShaderNodeUVMap')
            uv_c.uv_map = uv_layer_name
            uv_c.location = (loc[0], loc[1] - 180)
            base_uv = uv_c.outputs['UV']
        else:
            uv_c = nodes.new('ShaderNodeTexCoord')
            uv_c.location = (loc[0], loc[1] - 180)
            base_uv = uv_c.outputs['UV']

        vec_add = nodes.new('ShaderNodeVectorMath')
        vec_add.operation = 'ADD'
        vec_add.location = (loc[0] + 200, loc[1])
        links.new(base_uv, vec_add.inputs[0])
        links.new(vec_mad.outputs['Vector'], vec_add.inputs[1])
        return vec_add.outputs['Vector']

    dist_uv1 = make_distorted_uv(t_uvoff1, "uv1", (-1800, 600))
    dist_uv2 = dist_uv1
    if t_uvoff1 is not None and utils.mat_has_uv_layer(mat, "uv2"):
        t_uvoff2 = utils.add_tex(
            nodes, links, props, root_path, "uvoffset_map",
            is_data=True, tiling=uv_til, uv_name="uv2",
            unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-2100, 200), mat=mat
        )
        dist_uv2 = make_distorted_uv(t_uvoff2, "uv2", (-1800, 200))

    t_diff1 = utils.add_tex(
        nodes, links, props, root_path, ["diffuse_map", "diffuse1_map"],
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_name="uv1", uv_socket=dist_uv1,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, 450), mat=mat
    )
    t_diff2 = utils.add_tex(
        nodes, links, props, root_path, "diffuse2_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse2", 1.0),
        uv_name="uv2", uv_socket=dist_uv2,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, 120), mat=mat
    )
    t_diff3 = utils.add_tex(
        nodes, links, props, root_path, "diffuse3_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse3", 1.0),
        uv_name="uv3", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, -200), mat=mat
    )

    t_a1 = utils.add_tex(
        nodes, links, props, root_path, ["alpha1_map", "alpha_map"],
        is_data=True, tiling=utils.get_tiling(props, "alpha1", 1.0),
        uv_name="uv3", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, -550), mat=mat
    )
    t_a2 = utils.add_tex(
        nodes, links, props, root_path, "alpha2_map",
        is_data=True, tiling=utils.get_tiling(props, "alpha2", 1.0),
        uv_name="uv3", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, -850), mat=mat
    )
    t_a3 = utils.add_tex(
        nodes, links, props, root_path, "alpha3_map",
        is_data=True, tiling=utils.get_tiling(props, "alpha3", 1.0),
        uv_name="uv4", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, -1150), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (1.0, 1.0, 1.0, 1.0))
    if t_diff1:
        diff_str = utils.get_float(props, ['diffusestr', 'diffuse1str'], 1.0)
        m_diff1_col = nodes.new('ShaderNodeMix')
        m_diff1_col.data_type = 'RGBA'
        m_diff1_col.blend_type = 'MULTIPLY'
        m_diff1_col.inputs[0].default_value = 1.0
        m_diff1_col.inputs[7].default_value = (diff_str, diff_str, diff_str, 1.0)
        m_diff1_col.location = (-950, 450)
        links.new(t_diff1.outputs['Color'], m_diff1_col.inputs[6])
        curr_col = m_diff1_col.outputs[2]

        m_diff1_a = nodes.new('ShaderNodeMath')
        m_diff1_a.operation = 'MULTIPLY'
        m_diff1_a.inputs[1].default_value = diff_str
        m_diff1_a.location = (-950, 260)
        links.new(t_diff1.outputs['Alpha'], m_diff1_a.inputs[0])
        curr_alp = m_diff1_a.outputs[0]
    else:
        fallback_col = nodes.new('ShaderNodeRGB')
        fallback_col.outputs[0].default_value = diff_col
        fallback_col.location = (-950, 450)
        curr_col = fallback_col.outputs[0]

        fallback_alp = nodes.new('ShaderNodeValue')
        fallback_alp.outputs[0].default_value = diff_col[3]
        fallback_alp.location = (-950, 260)
        curr_alp = fallback_alp.outputs[0]

    if t_diff2:
        d2_str = utils.get_float(props, ['diffuse2str'], 1.0)
        d2_blend = utils.get_int(props, ['dblend1'], 1)
        curr_col, curr_alp = utils.build_dblend_mix(
            nodes, links, curr_col, curr_alp, t_diff2, d2_str, d2_blend, location=(-700, 120)
        )

    if t_diff3:
        d3_str = utils.get_float(props, ['diffuse3str'], 1.0)
        d3_blend = utils.get_int(props, ['dblend2'], 1)
        curr_col, curr_alp = utils.build_dblend_mix(
            nodes, links, curr_col, curr_alp, t_diff3, d3_str, d3_blend, location=(-280, -80)
        )

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-50, 350)

    m_vcol = nodes.new('ShaderNodeMix')
    m_vcol.data_type = 'RGBA'
    m_vcol.blend_type = 'MULTIPLY'
    m_vcol.inputs[0].default_value = 1.0
    m_vcol.location = (150, 250)
    links.new(curr_col, m_vcol.inputs[6])
    links.new(a_col.outputs['Color'], m_vcol.inputs[7])
    curr_col = m_vcol.outputs[2]

    emis_col = utils.get_color(props, ['color_emissive'], (1.0, 1.0, 1.0, 1.0))
    if emis_col[:3] != (1.0, 1.0, 1.0):
        m_emis = nodes.new('ShaderNodeMix')
        m_emis.data_type = 'RGBA'
        m_emis.blend_type = 'MULTIPLY'
        m_emis.inputs[0].default_value = 1.0
        m_emis.inputs[7].default_value = emis_col
        m_emis.location = (350, 250)
        links.new(curr_col, m_emis.inputs[6])
        curr_col = m_emis.outputs[2]

    premul_a1_sock = None
    if t_a1:
        a1_str = utils.get_float(props, ['alpha1str', 'alphastr'], 1.0)
        sep_g1 = nodes.new('ShaderNodeSeparateColor')
        sep_g1.location = (-550, -550)
        links.new(t_a1.outputs['Color'], sep_g1.inputs['Color'])

        m_a1 = nodes.new('ShaderNodeMath')
        m_a1.operation = 'MULTIPLY'
        m_a1.inputs[1].default_value = a1_str
        m_a1.location = (-350, -550)
        links.new(sep_g1.outputs['Green'], m_a1.inputs[0])
        premul_a1_sock = m_a1.outputs[0]

    extra_a23_sock = None
    for i, (t_a, prop_n) in enumerate([(t_a2, 'alpha2str'), (t_a3, 'alpha3str')]):
        if t_a:
            a_str = utils.get_float(props, [prop_n], 1.0)
            sep_g = nodes.new('ShaderNodeSeparateColor')
            sep_g.location = (-550, -850 - i * 250)
            links.new(t_a.outputs['Color'], sep_g.inputs['Color'])

            m_a_str = nodes.new('ShaderNodeMath')
            m_a_str.operation = 'MULTIPLY'
            m_a_str.inputs[1].default_value = a_str
            m_a_str.location = (-350, -850 - i * 250)
            links.new(sep_g.outputs['Green'], m_a_str.inputs[0])

            if extra_a23_sock is None:
                extra_a23_sock = m_a_str.outputs[0]
            else:
                m_a_mul = nodes.new('ShaderNodeMath')
                m_a_mul.operation = 'MULTIPLY'
                m_a_mul.location = (-150, -950)
                links.new(extra_a23_sock, m_a_mul.inputs[0])
                links.new(m_a_str.outputs[0], m_a_mul.inputs[1])
                extra_a23_sock = m_a_mul.outputs[0]

    rgb_alpha_factor_sock = premul_a1_sock
    if extra_a23_sock is not None:
        if rgb_alpha_factor_sock is None:
            rgb_alpha_factor_sock = extra_a23_sock
        else:
            m_rgb_a = nodes.new('ShaderNodeMath')
            m_rgb_a.operation = 'MULTIPLY'
            m_rgb_a.location = (50, -700)
            links.new(rgb_alpha_factor_sock, m_rgb_a.inputs[0])
            links.new(extra_a23_sock, m_rgb_a.inputs[1])
            rgb_alpha_factor_sock = m_rgb_a.outputs[0]

    if rgb_alpha_factor_sock is not None:
        m_col_extra = nodes.new('ShaderNodeMix')
        m_col_extra.data_type = 'RGBA'
        m_col_extra.blend_type = 'MULTIPLY'
        m_col_extra.inputs[0].default_value = 1.0
        m_col_extra.location = (550, 250)
        links.new(curr_col, m_col_extra.inputs[6])
        links.new(rgb_alpha_factor_sock, m_col_extra.inputs[7])
        curr_col = m_col_extra.outputs[2]

    if extra_a23_sock is not None:
        m_alp_extra = nodes.new('ShaderNodeMath')
        m_alp_extra.operation = 'MULTIPLY'
        m_alp_extra.use_clamp = True
        m_alp_extra.location = (550, -100)
        links.new(curr_alp, m_alp_extra.inputs[0])
        links.new(extra_a23_sock, m_alp_extra.inputs[1])
        curr_alp = m_alp_extra.outputs[0]

    b_shift = utils.get_float(props, ['base_brightness_shift'], 1.0)
    c_shift = utils.get_float(props, ['base_contrast_shift'], 1.0)
    s_shift = utils.get_float(props, ['base_saturation_shift'], 1.0)
    h_shift = utils.get_float(props, ['base_hue_shift'], 0.0)
    curr_col = utils.apply_color_matrix_nodes(
        nodes, links, curr_col,
        brightness=b_shift, contrast=c_shift, saturation=s_shift, hue=h_shift,
        location=(780, 250)
    )

    user_alpha_scale = utils.get_float(props, ['useralphascale'], 1.0)
    if abs(user_alpha_scale - 1.0) > 1e-4:
        m_col_usr = nodes.new('ShaderNodeMix')
        m_col_usr.data_type = 'RGBA'
        m_col_usr.blend_type = 'MULTIPLY'
        m_col_usr.inputs[0].default_value = 1.0
        m_col_usr.inputs[7].default_value = (user_alpha_scale, user_alpha_scale, user_alpha_scale, 1.0)
        m_col_usr.location = (1150, 250)
        links.new(curr_col, m_col_usr.inputs[6])
        curr_col = m_col_usr.outputs[2]

        m_alp_usr = nodes.new('ShaderNodeMath')
        m_alp_usr.operation = 'MULTIPLY'
        m_alp_usr.use_clamp = True
        m_alp_usr.inputs[1].default_value = user_alpha_scale
        m_alp_usr.location = (1150, -100)
        links.new(curr_alp, m_alp_usr.inputs[0])
        curr_alp = m_alp_usr.outputs[0]

    fresnel_power = utils.get_float(props, ['fresnel_power'], 0.0)
    fresnel_min = utils.get_float(props, ['fresnel_min'], 0.0)
    fresnel_boost = utils.get_float(props, ['fresnel_boost'], 1.0)

    if fresnel_power > 0.0:
        geo = nodes.new('ShaderNodeNewGeometry')
        geo.location = (600, -450)

        vec_dot = nodes.new('ShaderNodeVectorMath')
        vec_dot.operation = 'DOT_PRODUCT'
        vec_dot.location = (780, -450)
        links.new(geo.outputs['Normal'], vec_dot.inputs[0])
        links.new(geo.outputs['Incoming'], vec_dot.inputs[1])

        math_max0 = nodes.new('ShaderNodeMath')
        math_max0.operation = 'MAXIMUM'
        math_max0.inputs[1].default_value = 0.0
        math_max0.location = (940, -450)
        links.new(vec_dot.outputs['Value'], math_max0.inputs[0])

        math_pow = nodes.new('ShaderNodeMath')
        math_pow.operation = 'POWER'
        math_pow.use_clamp = True
        math_pow.inputs[1].default_value = fresnel_power
        math_pow.location = (1100, -450)
        links.new(math_max0.outputs[0], math_pow.inputs[0])

        math_max_min = nodes.new('ShaderNodeMath')
        math_max_min.operation = 'MAXIMUM'
        math_max_min.inputs[1].default_value = fresnel_min
        math_max_min.location = (1260, -450)
        links.new(math_pow.outputs[0], math_max_min.inputs[0])

        math_mul_boost = nodes.new('ShaderNodeMath')
        math_mul_boost.operation = 'MULTIPLY'
        math_mul_boost.inputs[1].default_value = fresnel_boost
        math_mul_boost.location = (1420, -450)
        links.new(math_max_min.outputs[0], math_mul_boost.inputs[0])

        math_sub = nodes.new('ShaderNodeMath')
        math_sub.operation = 'SUBTRACT'
        math_sub.use_clamp = True
        math_sub.inputs[0].default_value = fresnel_boost
        math_sub.location = (1580, -450)
        links.new(math_mul_boost.outputs[0], math_sub.inputs[1])

        m_fres_col = nodes.new('ShaderNodeMix')
        m_fres_col.data_type = 'RGBA'
        m_fres_col.blend_type = 'MULTIPLY'
        m_fres_col.inputs[0].default_value = 1.0
        m_fres_col.location = (1400, 250)
        links.new(curr_col, m_fres_col.inputs[6])
        links.new(math_sub.outputs[0], m_fres_col.inputs[7])
        curr_col = m_fres_col.outputs[2]

        m_fres_alp = nodes.new('ShaderNodeMath')
        m_fres_alp.operation = 'MULTIPLY'
        m_fres_alp.use_clamp = True
        m_fres_alp.location = (1400, -100)
        links.new(curr_alp, m_fres_alp.inputs[0])
        links.new(math_sub.outputs[0], m_fres_alp.inputs[1])
        curr_alp = m_fres_alp.outputs[0]

    utils.build_unlit_output(nodes, links, curr_col, curr_alp, mode_flags, location=(1750, 100))
    return mat
