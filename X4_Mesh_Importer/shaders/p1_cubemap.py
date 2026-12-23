from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_cubemap"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    utils.setup_blend_mode(mat, blend_mode, default_opaque=True, prefer_hashed=False)

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (900, 0)

    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (550, 0)
    node_bsdf.inputs['Metallic'].default_value = 1.0
    node_bsdf.inputs['Roughness'].default_value = 0.05

    tex_coord = nodes.new('ShaderNodeTexCoord')
    tex_coord.location = (-800, 200)

    t_env = utils.add_tex(
        nodes, links, props, root_path, ["envi_light_map", "environment_map", "diffuse_map"],
        is_data=False, uv_socket=tex_coord.outputs['Reflection'],
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-450, 200), mat=mat
    )
    if t_env is not None:
        t_env.projection = 'SPHERE'

    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-450, -250), mat=mat
    )

    env_col = utils.get_color(props, ["envi_light_color", "environment_color", "diffuse_color"], (0.6, 0.7, 0.85, 1.0))
    env_str = utils.get_float(props, ["envi_lightstr", "environmentstr"], 1.0)

    if t_env is not None:
        m_env = nodes.new('ShaderNodeMix')
        m_env.data_type = 'RGBA'
        m_env.blend_type = 'ADD'
        m_env.inputs[0].default_value = min(1.0, max(0.0, env_str))
        m_env.inputs[6].default_value = env_col
        m_env.location = (100, 200)
        links.new(t_env.outputs['Color'], m_env.inputs[7])
        links.new(m_env.outputs[2], node_bsdf.inputs['Base Color'])
        utils.link_emission(links, node_bsdf, t_env.outputs['Color'], strength=0.35 * env_str)
    else:
        node_bsdf.inputs['Base Color'].default_value = env_col

    normal_out = utils.build_normal_map(
        nodes, links, t_norm, norm_str=utils.get_float(props, ["normalstr"], 1.0), location=(50, -250)
    )
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
