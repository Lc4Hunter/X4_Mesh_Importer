from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_starfield"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ADDITIVE", default_opaque=False, prefer_hashed=False)

    d1_til = utils.get_tiling(props, "diffuse", 1.0)
    t_diff1 = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=True, tiling=d1_til,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-900, 400), mat=mat
    )

    d2_til = utils.get_tiling(props, "diffuse2", 1.0)
    t_diff2 = utils.add_tex(
        nodes, links, props, root_path, "diffuse2_map",
        is_data=True, tiling=d2_til,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-900, 0), mat=mat
    )

    d3_til = utils.get_tiling(props, "diffuse3", 1.0)
    t_diff3_base = utils.add_tex(
        nodes, links, props, root_path, "diffuse3_map",
        is_data=True, tiling=d3_til,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-600, 700), mat=mat
    )
    t_diff3_mask = utils.add_tex(
        nodes, links, props, root_path, "diffuse3_map",
        is_data=True, tiling=(d3_til[0] * 8.0, d3_til[1] * 8.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-600, -300), mat=mat
    )

    diff_str = utils.get_float(props, ['diffusestr'], 1.0)
    diff2_str = utils.get_float(props, ['diffuse2str'], 1.0)
    diff3_str = utils.get_float(props, ['diffuse3str'], 1.0)

    l1_bmin = utils.get_float(props, ['layer1_boostmin'], 0.25)
    l1_bmax = utils.get_float(props, ['layer1_boostmax'], 0.8)
    l1_boost = l1_bmin + 0.35 * max(0.0, l1_bmax - l1_bmin)

    l2_bmin = utils.get_float(props, ['layer2_boostmin'], 0.0)
    l2_bmax = utils.get_float(props, ['layer2_boostmax'], 1.0)
    l2_boost = l2_bmin + 0.12 * max(0.0, l2_bmax - l2_bmin)

    emis_col = utils.get_color(props, ['color_emissive'], (1.0, 1.0, 1.0, 1.0))
    diff_col = utils.get_color(props, ['diffuse_color'], (1.0, 1.0, 1.0, 1.0))

    l1_mult = (
        diff_col[0] * emis_col[0] * diff_str * l1_boost,
        diff_col[1] * emis_col[1] * diff_str * l1_boost,
        diff_col[2] * emis_col[2] * diff_str * l1_boost,
        1.0
    )

    if t_diff1:
        m_d1 = nodes.new('ShaderNodeMix')
        m_d1.data_type = 'RGBA'
        m_d1.blend_type = 'MULTIPLY'
        m_d1.inputs[0].default_value = 1.0
        m_d1.inputs[7].default_value = l1_mult
        m_d1.location = (-300, 400)
        links.new(t_diff1.outputs['Color'], m_d1.inputs[6])
        curr_col = m_d1.outputs[2]
        curr_alp = None if mode_flags["is_additive"] else t_diff1.outputs['Alpha']
    else:
        val_col = nodes.new('ShaderNodeRGB')
        val_col.outputs[0].default_value = l1_mult
        val_col.location = (-300, 400)
        curr_col = val_col.outputs[0]
        curr_alp = None

    if t_diff3_base:
        m_d3_base_str = nodes.new('ShaderNodeMix')
        m_d3_base_str.data_type = 'RGBA'
        m_d3_base_str.blend_type = 'MULTIPLY'
        m_d3_base_str.inputs[0].default_value = 1.0
        m_d3_base_str.inputs[7].default_value = (diff3_str, diff3_str, diff3_str, 1.0)
        m_d3_base_str.location = (0, 700)
        links.new(t_diff3_base.outputs['Color'], m_d3_base_str.inputs[6])

        m_d1_mask = nodes.new('ShaderNodeMix')
        m_d1_mask.data_type = 'RGBA'
        m_d1_mask.blend_type = 'MULTIPLY'
        m_d1_mask.inputs[0].default_value = 1.0
        m_d1_mask.location = (300, 400)
        links.new(curr_col, m_d1_mask.inputs[6])
        links.new(m_d3_base_str.outputs[2], m_d1_mask.inputs[7])
        curr_col = m_d1_mask.outputs[2]

    if t_diff2 and l2_boost > 0.0:
        l2_val = diff2_str * l2_boost
        m_d2_str = nodes.new('ShaderNodeMix')
        m_d2_str.data_type = 'RGBA'
        m_d2_str.blend_type = 'MULTIPLY'
        m_d2_str.inputs[0].default_value = 1.0
        m_d2_str.inputs[7].default_value = (l2_val, l2_val, l2_val * 2.0, 1.0)
        m_d2_str.location = (-300, 0)
        links.new(t_diff2.outputs['Color'], m_d2_str.inputs[6])
        d2_layer = m_d2_str.outputs[2]

        if t_diff3_mask:
            m_d3_mask_str = nodes.new('ShaderNodeMix')
            m_d3_mask_str.data_type = 'RGBA'
            m_d3_mask_str.blend_type = 'MULTIPLY'
            m_d3_mask_str.inputs[0].default_value = 1.0
            m_d3_mask_str.inputs[7].default_value = (diff3_str, diff3_str, diff3_str, 1.0)
            m_d3_mask_str.location = (0, -300)
            links.new(t_diff3_mask.outputs['Color'], m_d3_mask_str.inputs[6])

            m_d2_mask = nodes.new('ShaderNodeMix')
            m_d2_mask.data_type = 'RGBA'
            m_d2_mask.blend_type = 'MULTIPLY'
            m_d2_mask.inputs[0].default_value = 1.0
            m_d2_mask.location = (300, 0)
            links.new(d2_layer, m_d2_mask.inputs[6])
            links.new(m_d3_mask_str.outputs[2], m_d2_mask.inputs[7])
            d2_layer = m_d2_mask.outputs[2]

        m_d2_add = nodes.new('ShaderNodeMix')
        m_d2_add.data_type = 'RGBA'
        m_d2_add.blend_type = 'ADD'
        m_d2_add.inputs[0].default_value = 1.0
        m_d2_add.location = (600, 300)
        links.new(curr_col, m_d2_add.inputs[6])
        links.new(d2_layer, m_d2_add.inputs[7])
        curr_col = m_d2_add.outputs[2]

    has_vcol = utils.mat_has_vcol_layer(mat, "col")
    a_col = None
    if has_vcol:
        a_col = nodes.new('ShaderNodeAttribute')
        a_col.attribute_name = "col"
        a_col.location = (400, -100)

        m_vcol = nodes.new('ShaderNodeMix')
        m_vcol.data_type = 'RGBA'
        m_vcol.blend_type = 'MULTIPLY'
        m_vcol.inputs[0].default_value = 1.0
        m_vcol.location = (800, 200)
        links.new(curr_col, m_vcol.inputs[6])
        links.new(a_col.outputs['Color'], m_vcol.inputs[7])
        curr_col = m_vcol.outputs[2]

    geom = nodes.new('ShaderNodeNewGeometry')
    geom.location = (400, -550)
    dir_inv = nodes.new('ShaderNodeVectorMath')
    dir_inv.operation = 'SCALE'
    dir_inv.inputs['Scale'].default_value = -1.0
    dir_inv.location = (560, -550)
    links.new(geom.outputs['Incoming'], dir_inv.inputs[0])

    vor = nodes.new('ShaderNodeTexVoronoi')
    vor.voronoi_dimensions = '3D'
    vor.feature = 'F1'
    vor.inputs['Scale'].default_value = 260.0
    vor.inputs['Randomness'].default_value = 1.0
    vor.location = (740, -550)
    links.new(dir_inv.outputs['Vector'], vor.inputs['Vector'])

    sep_hash = nodes.new('ShaderNodeSeparateColor')
    sep_hash.location = (920, -680)
    links.new(vor.outputs['Color'], sep_hash.inputs['Color'])

    gate = nodes.new('ShaderNodeMath')
    gate.operation = 'LESS_THAN'
    gate.inputs[1].default_value = 0.12
    gate.location = (1100, -680)
    links.new(sep_hash.outputs['Red'], gate.inputs[0])

    disc = nodes.new('ShaderNodeMapRange')
    disc.interpolation_type = 'SMOOTHSTEP'
    disc.clamp = True
    disc.inputs['From Min'].default_value = 0.0
    disc.inputs['From Max'].default_value = 0.085
    disc.inputs['To Min'].default_value = 1.0
    disc.inputs['To Max'].default_value = 0.0
    disc.location = (920, -480)
    links.new(vor.outputs['Distance'], disc.inputs['Value'])

    star_b = nodes.new('ShaderNodeMath')
    star_b.operation = 'POWER'
    star_b.inputs[1].default_value = 2.5
    star_b.location = (1100, -820)
    links.new(sep_hash.outputs['Green'], star_b.inputs[0])

    star_amp1 = nodes.new('ShaderNodeMath')
    star_amp1.operation = 'MULTIPLY'
    star_amp1.location = (1280, -540)
    links.new(disc.outputs['Result'], star_amp1.inputs[0])
    links.new(gate.outputs[0], star_amp1.inputs[1])

    star_amp2 = nodes.new('ShaderNodeMath')
    star_amp2.operation = 'MULTIPLY'
    star_amp2.location = (1440, -580)
    links.new(star_amp1.outputs[0], star_amp2.inputs[0])
    links.new(star_b.outputs[0], star_amp2.inputs[1])

    star_tint = nodes.new('ShaderNodeVectorMath')
    star_tint.operation = 'SCALE'
    star_tint.inputs[0].default_value = (0.14, 0.133, 0.128)
    star_tint.location = (1600, -580)
    links.new(star_amp2.outputs[0], star_tint.inputs['Scale'])
    micro_star_sock = star_tint.outputs['Vector']

    if t_diff3_base is not None:
        m_ms_mask = nodes.new('ShaderNodeVectorMath')
        m_ms_mask.operation = 'MULTIPLY'
        m_ms_mask.location = (1760, -580)
        links.new(micro_star_sock, m_ms_mask.inputs[0])
        links.new(t_diff3_base.outputs['Color'], m_ms_mask.inputs[1])
        micro_star_sock = m_ms_mask.outputs['Vector']

    if a_col is not None:
        m_ms_vc = nodes.new('ShaderNodeVectorMath')
        m_ms_vc.operation = 'MULTIPLY'
        m_ms_vc.location = (1920, -580)
        links.new(micro_star_sock, m_ms_vc.inputs[0])
        links.new(a_col.outputs['Color'], m_ms_vc.inputs[1])
        micro_star_sock = m_ms_vc.outputs['Vector']

    user_alpha = utils.get_float(props, ['useralphascale'], 1.0)
    if abs(user_alpha - 1.0) > 1e-4:
        m_uscal = nodes.new('ShaderNodeMix')
        m_uscal.data_type = 'RGBA'
        m_uscal.blend_type = 'MULTIPLY'
        m_uscal.inputs[0].default_value = 1.0
        m_uscal.inputs[7].default_value = (user_alpha, user_alpha, user_alpha, 1.0)
        m_uscal.location = (1000, 200)
        links.new(curr_col, m_uscal.inputs[6])
        curr_col = m_uscal.outputs[2]

    m_micro_add = nodes.new('ShaderNodeMix')
    m_micro_add.data_type = 'RGBA'
    m_micro_add.blend_type = 'ADD'
    m_micro_add.inputs[0].default_value = 1.0
    m_micro_add.location = (2100, 120)
    links.new(curr_col, m_micro_add.inputs[6])
    links.new(micro_star_sock, m_micro_add.inputs[7])
    curr_col = m_micro_add.outputs[2]

    utils.build_unlit_output(nodes, links, curr_col, curr_alp, mode_flags, location=(2360, 0))
    return mat
