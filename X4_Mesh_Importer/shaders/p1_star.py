import bpy
import math
import numpy as np
from . import x4_shader_utils as utils


def get_or_create_fallback_star_sprites_image():
    img_name = "X4_Fallback_Star_Sprites_8x1"
    existing = bpy.data.images.get(img_name)
    if existing is not None and existing.size[0] == 1024 and existing.size[1] == 128:
        return existing

    w, h = 1024, 128
    tile_w = 128
    pixels = np.zeros((h, w, 4), dtype=np.float32)

    yy, xx = np.mgrid[0:h, 0:tile_w].astype(np.float32)
    nx = (xx + 0.5) / tile_w * 2.0 - 1.0
    ny = (yy + 0.5) / h * 2.0 - 1.0
    r = np.sqrt(nx * nx + ny * ny)

    core_sigmas = [0.055, 0.065, 0.075, 0.050, 0.085, 0.060, 0.070, 0.095]
    halo_weights = [0.22, 0.28, 0.35, 0.18, 0.42, 0.25, 0.32, 0.48]
    spike_weights = [0.0, 0.12, 0.0, 0.22, 0.08, 0.28, 0.15, 0.35]

    edge_fade = np.clip(1.0 - r, 0.0, 1.0) ** 2.0
    for idx in range(8):
        sig = core_sigmas[idx]
        core = np.exp(-(r * r) / (2.0 * sig * sig))
        halo = halo_weights[idx] * np.exp(-r * 5.2) * edge_fade
        spikes = 0.0
        if spike_weights[idx] > 0.0:
            sx = np.exp(-np.abs(ny) * 28.0) * np.exp(-np.abs(nx) * 4.2)
            sy = np.exp(-np.abs(nx) * 28.0) * np.exp(-np.abs(ny) * 4.2)
            spikes = spike_weights[idx] * (sx + sy) * edge_fade
        lum = np.clip(core + halo + spikes, 0.0, 1.0)
        x0 = idx * tile_w
        pixels[:, x0:x0 + tile_w, 0] = lum
        pixels[:, x0:x0 + tile_w, 1] = lum
        pixels[:, x0:x0 + tile_w, 2] = lum
        pixels[:, x0:x0 + tile_w, 3] = 1.0

    img = bpy.data.images.new(img_name, width=w, height=h, alpha=True, float_buffer=False)
    img.colorspace_settings.name = 'Non-Color'
    img.pixels.foreach_set(pixels.ravel())
    img.pack()
    return img


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_star"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    mat.node_tree.animation_data_clear()
    nodes.clear()

    mode_flags = utils.setup_blend_mode(mat, blend_mode or "ADDITIVE", default_opaque=False, prefer_hashed=False)
    mat.use_backface_culling = False

    rel_sprite = utils.get_prop(props, ["diffuse_map"], r"assets\textures\environments\star_sprites_01_diffhq")
    sprite_img = None
    if rel_sprite:
        sprite_img = utils.resolve_texture_image(
            rel_sprite, root_path, is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked
        )
    if sprite_img is None:
        sprite_img = get_or_create_fallback_star_sprites_image()
    else:
        sprite_img.colorspace_settings.name = 'Non-Color'

    uv_node = nodes.new('ShaderNodeUVMap')
    uv_node.name = "Star_UVMap"
    uv_node.uv_map = "uv1"
    uv_node.location = (-900, 200)

    tex_sprite = nodes.new('ShaderNodeTexImage')
    tex_sprite.name = "TEX_diffuse_map"
    tex_sprite.image = sprite_img
    tex_sprite.extension = 'CLIP'
    tex_sprite.interpolation = 'Linear'
    tex_sprite.location = (-650, 200)
    links.new(uv_node.outputs['UV'], tex_sprite.inputs['Vector'])

    sep_uv = nodes.new('ShaderNodeSeparateXYZ')
    sep_uv.location = (-650, 460)
    links.new(uv_node.outputs['UV'], sep_uv.inputs['Vector'])

    u_times8 = nodes.new('ShaderNodeMath')
    u_times8.operation = 'MULTIPLY'
    u_times8.inputs[1].default_value = 8.0
    u_times8.location = (-480, 500)
    links.new(sep_uv.outputs['X'], u_times8.inputs[0])

    u_fract = nodes.new('ShaderNodeMath')
    u_fract.operation = 'FRACT'
    u_fract.location = (-320, 500)
    links.new(u_times8.outputs[0], u_fract.inputs[0])

    comb_tile_uv = nodes.new('ShaderNodeCombineXYZ')
    comb_tile_uv.location = (-160, 460)
    links.new(u_fract.outputs[0], comb_tile_uv.inputs['X'])
    links.new(sep_uv.outputs['Y'], comb_tile_uv.inputs['Y'])

    tile_centered = nodes.new('ShaderNodeVectorMath')
    tile_centered.operation = 'MULTIPLY_ADD'
    tile_centered.inputs[1].default_value = (2.0, 2.0, 0.0)
    tile_centered.inputs[2].default_value = (-1.0, -1.0, 0.0)
    tile_centered.location = (0, 460)
    links.new(comb_tile_uv.outputs['Vector'], tile_centered.inputs[0])

    tile_rad = nodes.new('ShaderNodeVectorMath')
    tile_rad.operation = 'LENGTH'
    tile_rad.location = (180, 460)
    links.new(tile_centered.outputs['Vector'], tile_rad.inputs[0])

    rad_mask = nodes.new('ShaderNodeMapRange')
    rad_mask.interpolation_type = 'SMOOTHSTEP'
    rad_mask.clamp = True
    rad_mask.inputs['From Min'].default_value = 0.42
    rad_mask.inputs['From Max'].default_value = 0.94
    rad_mask.inputs['To Min'].default_value = 1.0
    rad_mask.inputs['To Max'].default_value = 0.0
    rad_mask.location = (340, 460)
    links.new(tile_rad.outputs['Value'], rad_mask.inputs['Value'])

    sprite_masked = nodes.new('ShaderNodeVectorMath')
    sprite_masked.operation = 'SCALE'
    sprite_masked.location = (-460, 180)
    links.new(tex_sprite.outputs['Color'], sprite_masked.inputs[0])
    links.new(rad_mask.outputs['Result'], sprite_masked.inputs['Scale'])

    a_col = nodes.new('ShaderNodeAttribute')
    a_col.name = "Star_Color_Attr"
    a_col.attribute_name = "col"
    a_col.location = (-650, -120)

    m_col = nodes.new('ShaderNodeVectorMath')
    m_col.operation = 'MULTIPLY'
    m_col.location = (-280, 120)
    links.new(sprite_masked.outputs['Vector'], m_col.inputs[0])
    links.new(a_col.outputs['Color'], m_col.inputs[1])

    diff_str = utils.get_float(props, ["diffusestr"], 1.0)
    b_shift = utils.get_float(props, ["base_brightness_shift"], 1.0)
    c_shift = utils.get_float(props, ["base_contrast_shift"], 1.0)
    s_shift = utils.get_float(props, ["base_saturation_shift"], 1.0)
    h_shift = utils.get_float(props, ["base_hue_shift"], 0.0)

    val_bright = nodes.new('ShaderNodeValue')
    val_bright.name = "Star_Brightness_Value"
    val_bright.label = "Star Brightness"
    val_bright.outputs[0].default_value = float(diff_str * b_shift)
    val_bright.location = (-320, -120)

    v_scaled = nodes.new('ShaderNodeVectorMath')
    v_scaled.operation = 'SCALE'
    v_scaled.location = (-80, 120)
    links.new(m_col.outputs['Vector'], v_scaled.inputs[0])
    links.new(val_bright.outputs[0], v_scaled.inputs['Scale'])

    curr_col = utils.apply_color_matrix_nodes(
        nodes, links, v_scaled.outputs['Vector'],
        brightness=1.0, contrast=c_shift, saturation=s_shift, hue=h_shift,
        location=(160, 120)
    )

    utils.build_unlit_output(nodes, links, curr_col, None, mode_flags, location=(520, 80))
    return mat
