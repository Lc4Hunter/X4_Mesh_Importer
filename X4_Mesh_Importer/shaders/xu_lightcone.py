from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "xu_lightcone"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ADDITIVE", default_opaque=False, prefer_hashed=False)
    mat.use_backface_culling = False

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-700, 150), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (0.5, 0.5, 0.5, 1.0))
    emis_col = utils.get_color(props, ["color_emissive"], (1.0, 1.0, 1.0, 1.0))
    diff_str = utils.get_float(props, ["diffusestr", "dsiffusestr"], 1.0)
    user_alpha = utils.get_float(props, ["useralphascale"], 1.0)

    scale_val = diff_str * user_alpha
    if t_diff:
        m_str = nodes.new('ShaderNodeMix')
        m_str.data_type = 'RGBA'
        m_str.blend_type = 'MULTIPLY'
        m_str.inputs[0].default_value = 1.0
        m_str.inputs[7].default_value = (
            emis_col[0] * scale_val,
            emis_col[1] * scale_val,
            emis_col[2] * scale_val,
            1.0
        )
        m_str.location = (-300, 150)
        links.new(t_diff.outputs['Color'], m_str.inputs[6])
        curr_col = m_str.outputs[2]
        curr_alp = t_diff.outputs['Alpha']
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = (
            diff_col[0] * emis_col[0] * scale_val,
            diff_col[1] * emis_col[1] * scale_val,
            diff_col[2] * emis_col[2] * scale_val,
            1.0
        )
        rgb_n.location = (-300, 150)
        curr_col = rgb_n.outputs[0]

        val_a = nodes.new('ShaderNodeValue')
        val_a.outputs[0].default_value = diff_col[3]
        val_a.location = (-300, -50)
        curr_alp = val_a.outputs[0]

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-300, -220)

    m_vcol = nodes.new('ShaderNodeMix')
    m_vcol.data_type = 'RGBA'
    m_vcol.blend_type = 'MULTIPLY'
    m_vcol.inputs[0].default_value = 1.0
    m_vcol.location = (0, 150)
    links.new(curr_col, m_vcol.inputs[6])
    links.new(a_col.outputs['Color'], m_vcol.inputs[7])
    curr_col = m_vcol.outputs[2]

    angle_speed = utils.get_float(props, ["angle_fade_speed"], 3.0)
    if angle_speed > 0.0:
        lw = nodes.new('ShaderNodeLayerWeight')
        lw.location = (-200, -420)

        inv_f = nodes.new('ShaderNodeMath')
        inv_f.operation = 'SUBTRACT'
        inv_f.use_clamp = True
        inv_f.inputs[0].default_value = 1.0
        inv_f.location = (-20, -420)
        links.new(lw.outputs['Facing'], inv_f.inputs[1])

        pow_f = nodes.new('ShaderNodeMath')
        pow_f.operation = 'POWER'
        pow_f.use_clamp = True
        pow_f.inputs[1].default_value = min(6.0, max(0.5, angle_speed * 0.5))
        pow_f.location = (160, -420)
        links.new(inv_f.outputs[0], pow_f.inputs[0])

        m_fade = nodes.new('ShaderNodeMath')
        m_fade.operation = 'MULTIPLY'
        m_fade.use_clamp = True
        m_fade.location = (350, -100)
        links.new(curr_alp, m_fade.inputs[0])
        links.new(pow_f.outputs[0], m_fade.inputs[1])
        curr_alp = m_fade.outputs[0]

    utils.build_unlit_output(nodes, links, curr_col, curr_alp, mode_flags, location=(600, 100))
    return mat
