from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ALPHA1", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "xu_foliage"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    utils.setup_blend_mode(mat, blend_mode or "ALPHA1", default_opaque=False, prefer_hashed=False)
    mat.use_backface_culling = False

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (1100, 0)

    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (700, 0)
    node_bsdf.inputs['Roughness'].default_value = 0.65

    t_diff = utils.add_tex(
        nodes, links, props, root_path, "diffuse_map",
        is_data=False, tiling=utils.get_tiling(props, "diffuse", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-600, 250), mat=mat
    )
    t_spec = utils.add_tex(
        nodes, links, props, root_path, "specular_map",
        is_data=True, tiling=utils.get_tiling(props, "specular", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-600, -50), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-400, -380), mat=mat
    )

    diff_col = utils.get_color(props, ["diffuse_color"], (0.25, 0.45, 0.18, 1.0))
    if t_diff:
        curr_col = t_diff.outputs['Color']
        links.new(t_diff.outputs['Alpha'], node_bsdf.inputs['Alpha'])
    else:
        rgb_n = nodes.new('ShaderNodeRGB')
        rgb_n.outputs[0].default_value = diff_col
        rgb_n.location = (-250, 250)
        curr_col = rgb_n.outputs[0]

    if t_spec:
        sep_s = nodes.new('ShaderNodeSeparateColor')
        sep_s.location = (-250, -50)
        links.new(t_spec.outputs['Color'], sep_s.inputs['Color'])

        inv_r = nodes.new('ShaderNodeMath')
        inv_r.operation = 'SUBTRACT'
        inv_r.use_clamp = True
        inv_r.inputs[0].default_value = 1.0
        inv_r.location = (0, -50)
        links.new(sep_s.outputs['Red'], inv_r.inputs[1])
        links.new(inv_r.outputs[0], node_bsdf.inputs['Roughness'])

    normal_out = utils.build_normal_map(
        nodes, links, t_norm, norm_str=utils.get_float(props, ["normalstr"], 1.0), location=(100, -380)
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    links.new(curr_col, node_bsdf.inputs['Base Color'])
    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
