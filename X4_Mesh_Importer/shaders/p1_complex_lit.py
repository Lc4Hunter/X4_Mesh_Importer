from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ALPHA8_SINGLE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_complex_lit"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ALPHA8_SINGLE", default_opaque=False, prefer_hashed=False)

    t_diff1 = utils.add_tex(
        nodes, links, props, root_path, ["diffuse_map", "diffuse1_map"],
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, 400), mat=mat
    )
    t_diff2 = utils.add_tex(
        nodes, links, props, root_path, "diffuse2_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse2", 1.0),
        uv_name="uv2", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-1300, 100), mat=mat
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

    diff_col = utils.get_color(props, ["diffuse_color"], (0.8, 0.8, 0.8, 1.0))
    if t_diff1:
        diff_str = utils.get_float(props, ['diffusestr', 'diffuse1str'], 1.0)
        m1 = nodes.new('ShaderNodeMix')
        m1.data_type = 'RGBA'
        m1.blend_type = 'MULTIPLY'
        m1.inputs[0].default_value = 1.0
        m1.inputs[7].default_value = (diff_str, diff_str, diff_str, 1.0)
        m1.location = (-950, 400)
        links.new(t_diff1.outputs['Color'], m1.inputs[6])
        curr_col = m1.outputs[2]
        curr_alp = t_diff1.outputs['Alpha']
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_col
        rgb_n.location = (-950, 400)
        curr_col = rgb_n.outputs[0]

        val_a = nodes.new('ShaderNodeValue')
        val_a.outputs[0].default_value = diff_col[3]
        val_a.location = (-950, 220)
        curr_alp = val_a.outputs[0]

    if t_diff2:
        curr_col, curr_alp = utils.build_dblend_mix(
            nodes, links, curr_col, curr_alp, t_diff2,
            utils.get_float(props, ['diffuse2str'], 1.0),
            utils.get_int(props, ['dblend1'], 1),
            location=(-700, 100),
        )
    if t_diff3:
        curr_col, curr_alp = utils.build_dblend_mix(
            nodes, links, curr_col, curr_alp, t_diff3,
            utils.get_float(props, ['diffuse3str'], 1.0),
            utils.get_int(props, ['dblend2'], 1),
            location=(-300, -100),
        )

    for i, (t_a, prop_n) in enumerate(((t_a1, 'alpha1str'), (t_a2, 'alpha2str'), (t_a3, 'alpha3str'))):
        if t_a:
            a_str = utils.get_float(props, [prop_n, 'alphastr'], 1.0)
            sep_g = nodes.new('ShaderNodeSeparateColor')
            sep_g.location = (-500, -550 - i * 240)
            links.new(t_a.outputs['Color'], sep_g.inputs['Color'])

            m_a = nodes.new('ShaderNodeMath')
            m_a.operation = 'MULTIPLY'
            m_a.use_clamp = True
            m_a.inputs[1].default_value = a_str
            m_a.location = (-300, -550 - i * 240)
            links.new(sep_g.outputs['Green'], m_a.inputs[0])

            m_comb = nodes.new('ShaderNodeMath')
            m_comb.operation = 'MULTIPLY'
            m_comb.use_clamp = True
            m_comb.location = (-80, -450 - i * 180)
            links.new(curr_alp, m_comb.inputs[0])
            links.new(m_a.outputs[0], m_comb.inputs[1])
            curr_alp = m_comb.outputs[0]

    if utils.mat_has_vcol_layer(mat, "col"):
        a_col = nodes.new('ShaderNodeAttribute')
        a_col.attribute_name = "col"
        a_col.location = (-50, 280)

        m_vcol = nodes.new('ShaderNodeMix')
        m_vcol.data_type = 'RGBA'
        m_vcol.blend_type = 'MULTIPLY'
        m_vcol.inputs[0].default_value = 1.0
        m_vcol.location = (150, 200)
        links.new(curr_col, m_vcol.inputs[6])
        links.new(a_col.outputs['Color'], m_vcol.inputs[7])
        curr_col = m_vcol.outputs[2]

    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (550, 150)
    node_bsdf.inputs['Roughness'].default_value = 0.5
    links.new(curr_col, node_bsdf.inputs['Base Color'])
    if mode_flags["is_alpha"] or mode_flags["is_additive"]:
        links.new(curr_alp, node_bsdf.inputs['Alpha'])

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (880, 150)
    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
