from . import x4_shader_utils as utils


def build_flags_common(mat, shader_name):
    mat.use_nodes = True
    mat["x4_shader"] = shader_name
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    mat.blend_method = 'BLEND'
    mat.shadow_method = 'NONE'
    mat.use_backface_culling = False
    mat.show_transparent_back = True

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (300, 0)
    node_trans = nodes.new('ShaderNodeBsdfTransparent')
    node_trans.location = (60, 0)
    links.new(node_trans.outputs['BSDF'], node_out.inputs['Surface'])
    return mat


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    return build_flags_common(mat, "flags_stationary")
