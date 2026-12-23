import bpy
from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_complex_unlit"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode, default_opaque=True, prefer_hashed=False)

    t_diff1 = utils.add_tex(
        nodes, links, props, root_path, ["diffuse_map", "diffuse1_map"],
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1400, 400), mat=mat
    )
    t_diff2 = utils.add_tex(
        nodes, links, props, root_path, "diffuse2_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse2", 1.0),
        uv_name="uv2", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1400, 100), mat=mat
    )
    t_diff3 = utils.add_tex(
        nodes, links, props, root_path, "diffuse3_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse3", 1.0),
        uv_name="uv3", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1400, -200), mat=mat
    )

    t_a1 = utils.add_tex(
        nodes, links, props, root_path, ["alpha1_map", "alpha_map"],
        is_data=True, tiling=utils.get_tiling(props, "alpha1", 1.0),
        uv_name="uv3", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1400, -550), mat=mat
    )
    t_a2 = utils.add_tex(
        nodes, links, props, root_path, "alpha2_map",
        is_data=True, tiling=utils.get_tiling(props, "alpha2", 1.0),
        uv_name="uv3", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1400, -850), mat=mat
    )
    t_a3 = utils.add_tex(
        nodes, links, props, root_path, "alpha3_map",
        is_data=True, tiling=utils.get_tiling(props, "alpha3", 1.0),
        uv_name="uv4", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1400, -1150), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (1.0, 1.0, 1.0, 1.0))
    if t_diff1:
        diff_str = utils.get_float(props, ['diffusestr', 'diffuse1str'], 1.0)
        m_diff1_col = nodes.new('ShaderNodeMix')
        m_diff1_col.data_type = 'RGBA'
        m_diff1_col.blend_type = 'MULTIPLY'
        m_diff1_col.inputs[0].default_value = 1.0
        m_diff1_col.inputs[7].default_value = (diff_str, diff_str, diff_str, 1.0)
        m_diff1_col.location = (-1050, 400)
        links.new(t_diff1.outputs['Color'], m_diff1_col.inputs[6])
        curr_col = m_diff1_col.outputs[2]

        m_diff1_a = nodes.new('ShaderNodeMath')
        m_diff1_a.operation = 'MULTIPLY'
        m_diff1_a.inputs[1].default_value = diff_str
        m_diff1_a.location = (-1050, 220)
        links.new(t_diff1.outputs['Alpha'], m_diff1_a.inputs[0])
        curr_alp = m_diff1_a.outputs[0]
    else:
        fallback_col = nodes.new('ShaderNodeRGB')
        fallback_col.outputs[0].default_value = diff_col
        fallback_col.location = (-1050, 400)
        curr_col = fallback_col.outputs[0]

        fallback_alp = nodes.new('ShaderNodeValue')
        fallback_alp.outputs[0].default_value = diff_col[3]
        fallback_alp.location = (-1050, 220)
        curr_alp = fallback_alp.outputs[0]

    if t_diff2:
        d2_str = utils.get_float(props, ['diffuse2str'], 1.0)
        d2_blend = utils.get_int(props, ['dblend1'], 1)
        curr_col, curr_alp = utils.build_dblend_mix(
            nodes, links, curr_col, curr_alp, t_diff2, d2_str, d2_blend, location=(-800, 100)
        )

    if t_diff3:
        d3_str = utils.get_float(props, ['diffuse3str'], 1.0)
        d3_blend = utils.get_int(props, ['dblend2'], 1)
        curr_col, curr_alp = utils.build_dblend_mix(
            nodes, links, curr_col, curr_alp, t_diff3, d3_str, d3_blend, location=(-350, -100)
        )

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-100, 350)

    m_vcol = nodes.new('ShaderNodeMix')
    m_vcol.data_type = 'RGBA'
    m_vcol.blend_type = 'MULTIPLY'
    m_vcol.inputs[0].default_value = 1.0
    m_vcol.location = (120, 250)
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
        m_emis.location = (320, 250)
        links.new(curr_col, m_emis.inputs[6])
        curr_col = m_emis.outputs[2]

    premul_a1_sock = None
    if t_a1:
        a1_str = utils.get_float(props, ['alpha1str', 'alphastr'], 1.0)
        sep_g1 = nodes.new('ShaderNodeSeparateColor')
        sep_g1.location = (-600, -550)
        links.new(t_a1.outputs['Color'], sep_g1.inputs['Color'])

        m_a1 = nodes.new('ShaderNodeMath')
        m_a1.operation = 'MULTIPLY'
        m_a1.inputs[1].default_value = a1_str
        m_a1.location = (-400, -550)
        links.new(sep_g1.outputs['Green'], m_a1.inputs[0])
        premul_a1_sock = m_a1.outputs[0]

    extra_a23_sock = None
    for i, (t_a, prop_n) in enumerate([(t_a2, 'alpha2str'), (t_a3, 'alpha3str')]):
        if t_a:
            a_str = utils.get_float(props, [prop_n], 1.0)
            sep_g = nodes.new('ShaderNodeSeparateColor')
            sep_g.location = (-600, -850 - i * 250)
            links.new(t_a.outputs['Color'], sep_g.inputs['Color'])

            m_a_str = nodes.new('ShaderNodeMath')
            m_a_str.operation = 'MULTIPLY'
            m_a_str.inputs[1].default_value = a_str
            m_a_str.location = (-400, -850 - i * 250)
            links.new(sep_g.outputs['Green'], m_a_str.inputs[0])

            if extra_a23_sock is None:
                extra_a23_sock = m_a_str.outputs[0]
            else:
                m_a_mul = nodes.new('ShaderNodeMath')
                m_a_mul.operation = 'MULTIPLY'
                m_a_mul.location = (-200, -950)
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
            m_rgb_a.location = (0, -700)
            links.new(rgb_alpha_factor_sock, m_rgb_a.inputs[0])
            links.new(extra_a23_sock, m_rgb_a.inputs[1])
            rgb_alpha_factor_sock = m_rgb_a.outputs[0]

    if rgb_alpha_factor_sock is not None:
        m_col_extra = nodes.new('ShaderNodeMix')
        m_col_extra.data_type = 'RGBA'
        m_col_extra.blend_type = 'MULTIPLY'
        m_col_extra.inputs[0].default_value = 1.0
        m_col_extra.location = (520, 250)
        links.new(curr_col, m_col_extra.inputs[6])
        links.new(rgb_alpha_factor_sock, m_col_extra.inputs[7])
        curr_col = m_col_extra.outputs[2]

    if extra_a23_sock is not None:
        m_alp_extra = nodes.new('ShaderNodeMath')
        m_alp_extra.operation = 'MULTIPLY'
        m_alp_extra.use_clamp = True
        m_alp_extra.location = (520, -100)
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
        location=(750, 250)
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

    utils.build_unlit_output(nodes, links, curr_col, curr_alp, mode_flags, location=(1450, 100))
    return mat
