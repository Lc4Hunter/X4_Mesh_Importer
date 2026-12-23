from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "xu_tinted_glass"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ADDITIVE", default_opaque=False, prefer_hashed=False)

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-400, 100), mat=mat
    )

    diff_str = utils.get_float(props, ['diffusestr'], 1.0)
    tint_col = utils.get_color(props, ["tintcolor"], (1.0, 1.0, 1.0, 1.0))
    diff_col = utils.get_color(props, ["diffuse_color"], (0.5, 0.5, 0.5, 1.0))

    if t_diff:
        m_tint = nodes.new('ShaderNodeMix')
        m_tint.data_type = 'RGBA'
        m_tint.blend_type = 'MULTIPLY'
        m_tint.inputs[0].default_value = 1.0
        m_tint.inputs[7].default_value = (
            tint_col[0] * diff_str,
            tint_col[1] * diff_str,
            tint_col[2] * diff_str,
            1.0
        )
        m_tint.location = (100, 100)
        links.new(t_diff.outputs['Color'], m_tint.inputs[6])
        curr_col = m_tint.outputs[2]

        m_alp = nodes.new('ShaderNodeMath')
        m_alp.operation = 'MULTIPLY'
        m_alp.use_clamp = True
        m_alp.inputs[1].default_value = diff_str
        m_alp.location = (100, -100)
        links.new(t_diff.outputs['Alpha'], m_alp.inputs[0])
        curr_alp = m_alp.outputs[0]
    else:
        val_col = nodes.new('ShaderNodeRGB')
        val_col.outputs[0].default_value = (
            diff_col[0] * tint_col[0],
            diff_col[1] * tint_col[1],
            diff_col[2] * tint_col[2],
            1.0
        )
        val_col.location = (100, 100)
        curr_col = val_col.outputs[0]

        val_alpha = nodes.new('ShaderNodeValue')
        val_alpha.outputs[0].default_value = diff_col[3]
        val_alpha.location = (100, -100)
        curr_alp = val_alpha.outputs[0]

    utils.build_unlit_output(nodes, links, curr_col, curr_alp, mode_flags, location=(500, 50))
    return mat
