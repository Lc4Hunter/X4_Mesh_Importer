from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="TWOSIDED", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "flat_deferred"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    utils.setup_blend_mode(mat, blend_mode or "TWOSIDED", default_opaque=True, prefer_hashed=False)

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (550, 0)

    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (220, 0)
    node_bsdf.inputs['Roughness'].default_value = 0.75

    diff_col = utils.get_color(props, ["diffuse_color"], (0.65, 0.65, 0.65, 1.0))
    if utils.mat_has_vcol_layer(mat, "col"):
        a_col = nodes.new('ShaderNodeAttribute')
        a_col.attribute_name = "col"
        a_col.location = (-280, 0)
        m_c = nodes.new('ShaderNodeMix')
        m_c.data_type = 'RGBA'
        m_c.blend_type = 'MULTIPLY'
        m_c.inputs[0].default_value = 1.0
        m_c.inputs[7].default_value = diff_col
        m_c.location = (-40, 0)
        links.new(a_col.outputs['Color'], m_c.inputs[6])
        links.new(m_c.outputs[2], node_bsdf.inputs['Base Color'])
    else:
        node_bsdf.inputs['Base Color'].default_value = diff_col

    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
