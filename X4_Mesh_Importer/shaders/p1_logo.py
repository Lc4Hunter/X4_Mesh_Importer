import os
from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ALPHA8_GBLEND", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_logo"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    utils.setup_blend_mode(mat, blend_mode or "ALPHA8_GBLEND", default_opaque=False, prefer_hashed=False)

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (1200, 0)

    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (850, 0)

    dummy_rel_path = os.path.join("assets", "textures", "ui", "player_logos", "playerlogo_01.dds")
    rel_path = utils.get_prop(props, "diffuse_map", dummy_rel_path)

    img = utils.resolve_texture_image(
        rel_path, root_path, is_data=False, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked
    )
    t_diff = nodes.new('ShaderNodeTexImage')
    t_diff.location = (-600, 200)
    if img:
        t_diff.image = img

    t_smooth = utils.add_tex(
        nodes, links, props, root_path, "smooth_map",
        is_data=True, tiling=utils.get_tiling(props, "smooth", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-600, -150), mat=mat
    )
    t_metal = utils.add_tex(
        nodes, links, props, root_path, "metal_map",
        is_data=True, tiling=utils.get_tiling(props, "metal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-600, -420), mat=mat
    )
    t_norm = utils.add_tex(
        nodes, links, props, root_path, "normal_map",
        is_data=True, tiling=utils.get_tiling(props, "normal", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(-600, -700), mat=mat
    )
    t_glow = utils.add_tex(
        nodes, links, props, root_path, "color_glow_map",
        is_data=False, tiling=utils.get_tiling(props, "color_glow", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(100, -350), mat=mat
    )
    t_dirt = utils.add_tex(
        nodes, links, props, root_path, "color_dirt_map",
        is_data=False, tiling=utils.get_tiling(props, "color_dirt", 1.0),
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(100, -50), mat=mat
    )

    smooth_sock, metal_sock = utils.build_smooth_metal_sockets(
        nodes, links, props, t_smooth, t_metal,
        default_smooth=0.2, default_metal=0.0, location=(-250, -250)
    )

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.attribute_name = "col"
    a_col.location = (-300, 50)

    m_vcol = nodes.new('ShaderNodeMix')
    m_vcol.data_type = 'RGBA'
    m_vcol.blend_type = 'MULTIPLY'
    m_vcol.inputs[0].default_value = 1.0
    m_vcol.location = (-50, 200)
    links.new(t_diff.outputs['Color'], m_vcol.inputs[6])
    links.new(a_col.outputs['Color'], m_vcol.inputs[7])
    diff_sock = m_vcol.outputs[2]

    dirt_str = utils.get_float(props, ["color_dirtstr"], 1.0)
    diff_sock, smooth_sock, _ = utils.apply_p1_dirt_layer(
        nodes, links, t_dirt, dirt_str, diff_sock, smooth_sock, location=(350, 150)
    )

    final_color_sock = utils.add_global_color_tweaks(
        nodes, links, diff_sock, gamma_val=0.85, sat_val=0.95, location=(550, 150)
    )
    links.new(final_color_sock, node_bsdf.inputs['Base Color'])
    links.new(t_diff.outputs['Alpha'], node_bsdf.inputs['Alpha'])

    diff_str = utils.get_float(props, ["diffusestr"], 1.0)
    if t_glow is not None:
        glow_sock = utils.build_glow_chain(nodes, links, props, t_glow, is_p2=False, location=(450, -350))
        if glow_sock is not None:
            utils.link_emission(links, node_bsdf, glow_sock, strength=1.0)
    elif diff_str > 2.0:
        utils.link_emission(links, node_bsdf, diff_sock, strength=1.0)

    norm_str = utils.get_float(props, ["normalstr"], 1.0)
    normal_out = utils.build_normal_map(nodes, links, t_norm, norm_str=norm_str, location=(100, -700))
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    utils.connect_smooth_metal_to_bsdf(
        nodes, links, node_bsdf, smooth_sock, metal_sock, props=props, location=(600, -200)
    )

    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat
