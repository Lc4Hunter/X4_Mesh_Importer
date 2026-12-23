from . import x4_shader_utils as utils


def build_planet_haze_common(
    mat,
    props,
    root_path,
    shader_name="xu_planet_haze_hdr",
    blend_mode="HAZEBLEND",
    unpack_gz=False,
    keep_unpacked=True,
):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = shader_name
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    eff_bm = "ADDITIVE" if "HAZE" in (blend_mode or "").upper() else (blend_mode or "ADDITIVE")
    mode_flags = utils.setup_blend_mode(mat, eff_bm, default_opaque=False, prefer_hashed=False)
    mat.use_backface_culling = True

    lw = nodes.new('ShaderNodeLayerWeight')
    lw.location = (-950, 220)

    inv_f = nodes.new('ShaderNodeMath')
    inv_f.operation = 'SUBTRACT'
    inv_f.use_clamp = True
    inv_f.inputs[0].default_value = 1.0
    inv_f.location = (-760, 220)
    links.new(lw.outputs['Facing'], inv_f.inputs[1])

    comb_uv = nodes.new('ShaderNodeCombineXYZ')
    comb_uv.inputs['Y'].default_value = 0.99
    comb_uv.location = (-580, 220)
    links.new(inv_f.outputs[0], comb_uv.inputs['X'])

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, uv_socket=comb_uv.outputs['Vector'],
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-380, 250), mat=mat
    )
    if t_diff is not None:
        t_diff.extension = 'EXTEND'

    diff_col = utils.get_color(props, ["diffuse_color", "color_emissive"], (0.35, 0.55, 0.95, 1.0))
    light_str = utils.get_float(props, ["mat_diff_light_str", "diffusestr"], 1.0)

    if t_diff is not None:
        m_str = nodes.new('ShaderNodeMix')
        m_str.data_type = 'RGBA'
        m_str.blend_type = 'MULTIPLY'
        m_str.inputs[0].default_value = 1.0
        m_str.inputs[7].default_value = (light_str, light_str, light_str, 1.0)
        m_str.location = (-50, 250)
        links.new(t_diff.outputs['Color'], m_str.inputs[6])
        curr_col = m_str.outputs[2]
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = (
            diff_col[0] * light_str,
            diff_col[1] * light_str,
            diff_col[2] * light_str,
            1.0,
        )
        rgb_n.location = (-50, 250)
        curr_col = rgb_n.outputs[0]

    if utils.mat_has_vcol_layer(mat, "col"):
        a_col = nodes.new('ShaderNodeAttribute')
        a_col.attribute_name = "col"
        a_col.location = (-50, 0)

        m_vcol = nodes.new('ShaderNodeMix')
        m_vcol.data_type = 'RGBA'
        m_vcol.blend_type = 'MULTIPLY'
        m_vcol.inputs[0].default_value = 1.0
        m_vcol.location = (180, 220)
        links.new(curr_col, m_vcol.inputs[6])
        links.new(a_col.outputs['Color'], m_vcol.inputs[7])
        curr_col = m_vcol.outputs[2]

    pow_rim = nodes.new('ShaderNodeMath')
    pow_rim.operation = 'POWER'
    pow_rim.use_clamp = True
    pow_rim.inputs[1].default_value = 2.2
    pow_rim.location = (180, -60)
    links.new(inv_f.outputs[0], pow_rim.inputs[0])

    utils.build_unlit_output(nodes, links, curr_col, pow_rim.outputs[0], mode_flags, location=(450, 140))
    return mat


def build_shader(mat, props, root_path, blend_mode="HAZEBLEND", unpack_gz=False, keep_unpacked=True, **kwargs):
    return build_planet_haze_common(
        mat, props, root_path,
        shader_name="xu_planet_haze_hdr",
        blend_mode=blend_mode,
        unpack_gz=unpack_gz,
        keep_unpacked=keep_unpacked,
    )
