import bpy
from . import x4_shader_utils as utils
from .p1_planet_gas import (
    _new_math,
    _new_vmath,
    _link_mix_rgba,
    _link_mix_float,
    _get_sep_channel,
    _make_uv_transform,
    _make_tex_placeholder,
)


def _make_smoothstep(nodes, links, edge0, edge1, value_sock, loc=(0, 0)):
    mr = nodes.new('ShaderNodeMapRange')
    mr.interpolation_type = 'SMOOTHSTEP'
    mr.clamp = True
    mr.location = loc
    if isinstance(edge0, (int, float)):
        mr.inputs[1].default_value = float(edge0)
    else:
        links.new(edge0, mr.inputs[1])
    if isinstance(edge1, (int, float)):
        mr.inputs[2].default_value = float(edge1)
    else:
        links.new(edge1, mr.inputs[2])
    mr.inputs[3].default_value = 0.0
    mr.inputs[4].default_value = 1.0
    links.new(value_sock, mr.inputs[0])
    return mr.outputs['Result']


def _sample_tex_instance(nodes, base_tex_node, name, loc=(0, 0)):
    tex = nodes.new('ShaderNodeTexImage')
    tex.name = name
    tex.label = name
    tex.location = loc
    tex.extension = base_tex_node.extension
    if base_tex_node.image is not None:
        tex.image = base_tex_node.image
    return tex


def _make_blend_climate(nodes, links, col_a, col_b, loc=(0, 0)):
    x, y = loc
    sep_a = nodes.new('ShaderNodeSeparateColor'); sep_a.location = (x, y + 80)
    links.new(col_a, sep_a.inputs[0])
    min_rg = _new_math(nodes, 'MINIMUM', (x + 140, y + 80))
    links.new(_get_sep_channel(sep_a, 'Red'), min_rg.inputs[0])
    links.new(_get_sep_channel(sep_a, 'Green'), min_rg.inputs[1])
    min_rgb = _new_math(nodes, 'MINIMUM', (x + 280, y + 80))
    links.new(min_rg.outputs[0], min_rgb.inputs[0])
    links.new(_get_sep_channel(sep_a, 'Blue'), min_rgb.inputs[1])
    all_gt99 = _new_math(nodes, 'GREATER_THAN', (x + 420, y + 80))
    links.new(min_rgb.outputs[0], all_gt99.inputs[0])
    all_gt99.inputs[1].default_value = 0.99

    ab_mul = _new_vmath(nodes, 'MULTIPLY', (x + 140, y - 40))
    links.new(col_a, ab_mul.inputs[0]); links.new(col_b, ab_mul.inputs[1])
    ab_add = _new_vmath(nodes, 'ADD', (x + 140, y - 160))
    links.new(col_a, ab_add.inputs[0]); links.new(col_b, ab_add.inputs[1])
    ab_q = _new_vmath(nodes, 'SCALE', (x + 280, y - 160))
    links.new(ab_add.outputs['Vector'], ab_q.inputs[0]); ab_q.inputs['Scale'].default_value = 0.25
    clim = _new_vmath(nodes, 'ADD', (x + 420, y - 80))
    links.new(ab_mul.outputs['Vector'], clim.inputs[0]); links.new(ab_q.outputs['Vector'], clim.inputs[1])

    mix_hi = nodes.new('ShaderNodeMix'); mix_hi.location = (x + 580, y)
    return _link_mix_rgba(links, mix_hi, 'MIX', all_gt99.outputs[0], clim.outputs['Vector'], (1.0, 1.0, 1.0, 1.0))


def _make_blend_overlay_x4(nodes, links, col_a, col_b, loc=(0, 0)):
    x, y = loc
    lum = _new_vmath(nodes, 'DOT_PRODUCT', (x, y + 100))
    links.new(col_a, lum.inputs[0]); lum.inputs[1].default_value = (0.299, 0.587, 0.114)
    l_sub = _new_math(nodes, 'SUBTRACT', (x + 140, y + 100))
    links.new(lum.outputs['Value'], l_sub.inputs[0]); l_sub.inputs[1].default_value = 0.45
    l_fac = _new_math(nodes, 'MULTIPLY', (x + 280, y + 100), use_clamp=True)
    links.new(l_sub.outputs[0], l_fac.inputs[0]); l_fac.inputs[1].default_value = 10.0

    ab = _new_vmath(nodes, 'MULTIPLY', (x, y - 20))
    links.new(col_a, ab.inputs[0]); links.new(col_b, ab.inputs[1])
    res1 = _new_vmath(nodes, 'SCALE', (x + 160, y - 20))
    links.new(ab.outputs['Vector'], res1.inputs[0]); res1.inputs['Scale'].default_value = 2.0

    inv_a = _new_vmath(nodes, 'SUBTRACT', (x, y - 140)); inv_a.inputs[0].default_value = (1.0, 1.0, 1.0); links.new(col_a, inv_a.inputs[1])
    inv_b = _new_vmath(nodes, 'SUBTRACT', (x, y - 240)); inv_b.inputs[0].default_value = (1.0, 1.0, 1.0); links.new(col_b, inv_b.inputs[1])
    inv_ab = _new_vmath(nodes, 'MULTIPLY', (x + 140, y - 180)); links.new(inv_a.outputs['Vector'], inv_ab.inputs[0]); links.new(inv_b.outputs['Vector'], inv_ab.inputs[1])
    two_inv = _new_vmath(nodes, 'SCALE', (x + 280, y - 180)); links.new(inv_ab.outputs['Vector'], two_inv.inputs[0]); two_inv.inputs['Scale'].default_value = 2.0
    res2 = _new_vmath(nodes, 'SUBTRACT', (x + 420, y - 180)); res2.inputs[0].default_value = (1.0, 1.0, 1.0); links.new(two_inv.outputs['Vector'], res2.inputs[1])

    mix_ov = nodes.new('ShaderNodeMix'); mix_ov.location = (x + 580, y)
    return _link_mix_rgba(links, mix_ov, 'MIX', l_fac.outputs[0], res1.outputs['Vector'], res2.outputs['Vector'])


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    mat.use_nodes = True
    mat["x4_shader"] = "p1_planet_earthlike"
    mat["x4_blendmode"] = blend_mode or mat.get("x4_blendmode") or "NONE"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    mat.node_tree.animation_data_clear()
    nodes.clear()

    mat.blend_method = 'OPAQUE'
    if hasattr(mat, 'shadow_method'):
        mat.shadow_method = 'OPAQUE'

    def xf(names, default=0.0):
        return utils.get_float(props, names, default)

    def xc(names, default=(1.0, 1.0, 1.0, 1.0)):
        return utils.get_color(props, names, default)

    v3_marker = nodes.new('ShaderNodeValue')
    v3_marker.name = "X4_Earthlike_V4_Marker"
    v3_marker.label = "X4 Earthlike V4"
    v3_marker.outputs[0].default_value = 1.0
    v3_marker.location = (-2600, 1960)

    val_aniso_x = nodes.new('ShaderNodeValue'); val_aniso_x.name = "AnisoX_Value"; val_aniso_x.outputs[0].default_value = xf('anisox', 1.0)
    val_aniso_y = nodes.new('ShaderNodeValue'); val_aniso_y.name = "AnisoY_Value"; val_aniso_y.outputs[0].default_value = xf('anisoy', 1.0)

    val_diff_str = nodes.new('ShaderNodeValue'); val_diff_str.name = "diffuseStr_Value"; val_diff_str.outputs[0].default_value = xf('diffusestr', 1.0)
    val_diff_u = nodes.new('ShaderNodeValue'); val_diff_u.name = "DiffOffsetU_Value"; val_diff_u.outputs[0].default_value = xf('diffoffsetu', 0.0)

    val_det_str = nodes.new('ShaderNodeValue'); val_det_str.name = "diffuse_detailStr_Value"; val_det_str.outputs[0].default_value = xf('diffuse_detailstr', 1.0)
    val_det_til_u = nodes.new('ShaderNodeValue'); val_det_til_u.name = "diffuse_detail_tiling_Value"; val_det_til_u.outputs[0].default_value = xf('diffuse_detail_tiling', 3.0)
    val_det_til_v = nodes.new('ShaderNodeValue'); val_det_til_v.name = "diffuse_detail_tiling_v_Value"; val_det_til_v.outputs[0].default_value = xf('diffuse_detail_tiling_v', 3.0)
    val_det_u = nodes.new('ShaderNodeValue'); val_det_u.name = "DiffDetailOffsetU_Value"; val_det_u.outputs[0].default_value = xf('diffdetailoffsetu', 0.0)
    val_det_v = nodes.new('ShaderNodeValue'); val_det_v.name = "DiffDetailOffsetV_Value"; val_det_v.outputs[0].default_value = xf('diffdetailoffsetv', 0.0)

    val_polar_scale = nodes.new('ShaderNodeValue'); val_polar_scale.name = "PolarScale_Value"; val_polar_scale.outputs[0].default_value = xf('polarscale', 0.5)
    val_ice_col_scale = nodes.new('ShaderNodeValue'); val_ice_col_scale.name = "IceColScale_Value"; val_ice_col_scale.outputs[0].default_value = xf(['polarstr', 'icecolscale'], 1.0)

    col_water = nodes.new('ShaderNodeRGB'); col_water.name = "WaterColor_RGB"; col_water.outputs[0].default_value = xc('color_water', (0.5, 0.0, 0.0, 1.0))
    val_water = nodes.new('ShaderNodeValue'); val_water.name = "WaterLevel_Value"; val_water.outputs[0].default_value = xf('waterlevel', 0.15)

    val_height_str = nodes.new('ShaderNodeValue'); val_height_str.name = "color_heightstr_Value"; val_height_str.outputs[0].default_value = xf('color_heightstr', 1.0)
    val_climate_str = nodes.new('ShaderNodeValue'); val_climate_str.name = "color_climatestr_Value"; val_climate_str.outputs[0].default_value = xf('color_climatestr', 1.0)

    val_city_lvl = nodes.new('ShaderNodeValue'); val_city_lvl.name = "citylevel_Value"; val_city_lvl.outputs[0].default_value = xf('citylevel', 0.15)
    val_city_str = nodes.new('ShaderNodeValue'); val_city_str.name = "citymapStr_Value"; val_city_str.outputs[0].default_value = xf('citymapstr', 1.0)
    val_city_u = nodes.new('ShaderNodeValue'); val_city_u.name = "citymap_tiling_Value"; val_city_u.outputs[0].default_value = xf('citymap_tiling', 1.0)
    val_city_v = nodes.new('ShaderNodeValue'); val_city_v.name = "citymap_tiling_v_Value"; val_city_v.outputs[0].default_value = xf('citymap_tiling_v', 1.0)
    val_glow_str = nodes.new('ShaderNodeValue'); val_glow_str.name = "color_glowStr_Value"; val_glow_str.outputs[0].default_value = xf('color_glowstr', 1.0)

    val_eglow_lvl = nodes.new('ShaderNodeValue'); val_eglow_lvl.name = "extraglowlevel_Value"; val_eglow_lvl.outputs[0].default_value = xf('extraglowlevel', 0.0)
    val_eglow_str = nodes.new('ShaderNodeValue'); val_eglow_str.name = "color_extraglowStr_Value"; val_eglow_str.outputs[0].default_value = xf('color_extraglowstr', 1.0)
    val_eglow_u = nodes.new('ShaderNodeValue'); val_eglow_u.name = "color_extraglow_tiling_Value"; val_eglow_u.outputs[0].default_value = xf('color_extraglow_tiling', 1.0)
    val_eglow_v = nodes.new('ShaderNodeValue'); val_eglow_v.name = "color_extraglow_tiling_v_Value"; val_eglow_v.outputs[0].default_value = xf('color_extraglow_tiling_v', 1.0)

    val_norm_str = nodes.new('ShaderNodeValue'); val_norm_str.name = "NormalStr_Value"; val_norm_str.outputs[0].default_value = xf('normalstr', 1.0)
    val_norm_det_str = nodes.new('ShaderNodeValue'); val_norm_det_str.name = "NormalDetailStr_Value"; val_norm_det_str.outputs[0].default_value = xf('normal_detailstr', 1.0)
    val_norm_det_u = nodes.new('ShaderNodeValue'); val_norm_det_u.name = "NormalDetailTilingU_Value"; val_norm_det_u.outputs[0].default_value = xf('normal_detail_tiling', 3.0)
    val_norm_det_v = nodes.new('ShaderNodeValue'); val_norm_det_v.name = "NormalDetailTilingV_Value"; val_norm_det_v.outputs[0].default_value = xf('normal_detail_tiling_v', 3.0)

    val_hue = nodes.new('ShaderNodeValue'); val_hue.name = "base_hue_Value"; val_hue.outputs[0].default_value = xf('base_hue_shift', 0.0)
    val_sat = nodes.new('ShaderNodeValue'); val_sat.name = "base_sat_Value"; val_sat.outputs[0].default_value = xf('base_saturation_shift', 1.0)
    val_val = nodes.new('ShaderNodeValue'); val_val.name = "base_val_Value"; val_val.outputs[0].default_value = xf('base_brightness_shift', 1.0)
    val_contrast = nodes.new('ShaderNodeValue'); val_contrast.name = "base_contrast_Value"; val_contrast.outputs[0].default_value = xf('base_contrast_shift', 1.0)

    atmo_rgba = xc('color_atmo', (0.0, 0.0, 0.0, 1.0))
    col_atmo = nodes.new('ShaderNodeRGB'); col_atmo.name = "ColorAtmo_RGB"; col_atmo.outputs[0].default_value = atmo_rgba
    val_atmo_a = nodes.new('ShaderNodeValue'); val_atmo_a.name = "ColorAtmo_Alpha_Value"; val_atmo_a.outputs[0].default_value = atmo_rgba[3]

    val_density = nodes.new('ShaderNodeValue'); val_density.name = "fDensity_Value"; val_density.outputs[0].default_value = xf('fdensity', 1.0)
    val_outer_rad = nodes.new('ShaderNodeValue'); val_outer_rad.name = "fOuterRadius_Value"; val_outer_rad.outputs[0].default_value = xf('fouterradius', 1025.0)
    val_inner_rad = nodes.new('ShaderNodeValue'); val_inner_rad.name = "fInnerRadius_Value"; val_inner_rad.outputs[0].default_value = xf('finnerradius', 1000.0)
    val_scale_depth = nodes.new('ShaderNodeValue'); val_scale_depth.name = "fScaleDepth_Value"; val_scale_depth.outputs[0].default_value = xf('fscaledepth', 0.25)
    val_esun = nodes.new('ShaderNodeValue'); val_esun.name = "m_ESun_Value"; val_esun.outputs[0].default_value = xf('m_esun', 2.0)
    val_kr = nodes.new('ShaderNodeValue'); val_kr.name = "m_Kr_Value"; val_kr.outputs[0].default_value = xf('m_kr', 0.0025)
    val_km = nodes.new('ShaderNodeValue'); val_km.name = "m_Km_Value"; val_km.outputs[0].default_value = xf('m_km', 0.0010)
    val_wave_r = nodes.new('ShaderNodeValue'); val_wave_r.name = "wavelength_red_Value"; val_wave_r.outputs[0].default_value = xf('wavelength_red', 0.65)
    val_wave_g = nodes.new('ShaderNodeValue'); val_wave_g.name = "wavelength_green_Value"; val_wave_g.outputs[0].default_value = xf('wavelength_green', 0.57)
    val_wave_b = nodes.new('ShaderNodeValue'); val_wave_b.name = "wavelength_blue_Value"; val_wave_b.outputs[0].default_value = xf('wavelength_blue', 0.475)
    val_rim_sharp = nodes.new('ShaderNodeValue'); val_rim_sharp.name = "Rim_Sharpness"; val_rim_sharp.outputs[0].default_value = 3.5

    val_cloud_str = nodes.new('ShaderNodeValue'); val_cloud_str.name = "cloudmapStr_Value"; val_cloud_str.outputs[0].default_value = xf('cloudmapstr', 1.3)
    val_cloud_col_fac = nodes.new('ShaderNodeValue'); val_cloud_col_fac.name = "cloud_colorfactor_Value"; val_cloud_col_fac.outputs[0].default_value = xf('cloud_colorfactor', 0.0)
    val_cloud_cutoff = nodes.new('ShaderNodeValue'); val_cloud_cutoff.name = "cloudCutOff_Value"; val_cloud_cutoff.outputs[0].default_value = xf('cloudcutoff', 0.2)
    val_dense_cutoff = nodes.new('ShaderNodeValue'); val_dense_cutoff.name = "denseCutOff_Value"; val_dense_cutoff.outputs[0].default_value = xf('densecutoff', 0.5)
    val_cloud_speed = nodes.new('ShaderNodeValue'); val_cloud_speed.name = "cloud_speed_Value"; val_cloud_speed.outputs[0].default_value = xf('cloud_speed', 0.0012)
    val_cloud_mask_str = nodes.new('ShaderNodeValue'); val_cloud_mask_str.name = "CloudsMaskStr_Value"; val_cloud_mask_str.outputs[0].default_value = xf('clouds_maskstr', 1.0)
    val_cloud_off_u = nodes.new('ShaderNodeValue'); val_cloud_off_u.name = "CloudsDiffOffsetU_Value"; val_cloud_off_u.outputs[0].default_value = xf('cloudsdiffoffsetu', 0.0)
    val_cloud_det_str = nodes.new('ShaderNodeValue'); val_cloud_det_str.name = "CloudsDetailStr_Value"; val_cloud_det_str.outputs[0].default_value = xf('clouds_detail_maskstr', 1.3)
    val_cloud_det_u = nodes.new('ShaderNodeValue'); val_cloud_det_u.name = "CloudsDetailTilingU_Value"; val_cloud_det_u.outputs[0].default_value = xf('clouds_detail_mask_tiling', 3.0)
    val_cloud_det_v = nodes.new('ShaderNodeValue'); val_cloud_det_v.name = "CloudsDetailTilingV_Value"; val_cloud_det_v.outputs[0].default_value = xf('clouds_detail_mask_tiling_v', 3.0)
    val_cloud_det_off_u = nodes.new('ShaderNodeValue'); val_cloud_det_off_u.name = "CloudsDetailOffsetU_Value"; val_cloud_det_off_u.outputs[0].default_value = xf('cloudsdiffdetailoffsetu', 0.0)
    val_cloud_det_off_v = nodes.new('ShaderNodeValue'); val_cloud_det_off_v.name = "CloudsDetailOffsetV_Value"; val_cloud_det_off_v.outputs[0].default_value = xf('cloudsdiffdetailoffsetv', 0.0)

    ui_nodes = [
        val_aniso_x, val_aniso_y,
        val_diff_str, val_diff_u, val_det_str, val_det_til_u, val_det_til_v, val_det_u, val_det_v,
        val_polar_scale, val_ice_col_scale, col_water, val_water, val_height_str, val_climate_str,
        val_city_lvl, val_city_str, val_city_u, val_city_v, val_glow_str,
        val_eglow_lvl, val_eglow_str, val_eglow_u, val_eglow_v,
        val_norm_str, val_norm_det_str, val_norm_det_u, val_norm_det_v,
        val_hue, val_sat, val_val, val_contrast,
        col_atmo, val_atmo_a,
        val_density, val_outer_rad, val_inner_rad, val_scale_depth, val_esun, val_kr, val_km,
        val_wave_r, val_wave_g, val_wave_b, val_rim_sharp,
        val_cloud_str, val_cloud_col_fac, val_cloud_cutoff, val_dense_cutoff, val_cloud_speed,
        val_cloud_mask_str, val_cloud_off_u, val_cloud_det_str, val_cloud_det_u, val_cloud_det_v,
        val_cloud_det_off_u, val_cloud_det_off_v,
    ]
    for i, n in enumerate(ui_nodes):
        n.location = (-2600, 1800 - i * 40)

    time_node = nodes.new('ShaderNodeValue')
    time_node.name = "Time_Frame"
    time_node.label = "Time (Frame)"
    time_node.location = (-2600, 1900)
    time_node.outputs[0].default_value = 0.0

    t_diff = _make_tex_placeholder(nodes, props, root_path, "diffuse_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(-1200, 900))
    t_det = _make_tex_placeholder(nodes, props, root_path, "diffuse_detail_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(-1200, 520))
    t_polar = _make_tex_placeholder(nodes, props, root_path, "polar_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(-1200, 140))
    t_height = _make_tex_placeholder(nodes, props, root_path, "color_height_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(0, 820))
    t_height.extension = 'EXTEND'
    t_climate = _make_tex_placeholder(nodes, props, root_path, "color_climate_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(0, 460))
    t_climate.extension = 'REPEAT'

    t_city = _make_tex_placeholder(nodes, props, root_path, "citymap_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(400, -100))
    t_glow = _make_tex_placeholder(nodes, props, root_path, "color_glow_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(400, -450))
    t_eglow = _make_tex_placeholder(nodes, props, root_path, "color_extraglow_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(400, -680))

    t_norm = _make_tex_placeholder(nodes, props, root_path, "normal_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(400, -950))
    t_norm_det = _make_tex_placeholder(nodes, props, root_path, "normal_detail_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(400, -1250))
    for _tn in (t_norm, t_norm_det):
        if _tn.image and not _tn.image.packed_file and (_tn.image.filepath or "").lower().endswith(".dds"):
            try:
                _tn.image.pack()
            except Exception:
                pass

    t_cloudmap = _make_tex_placeholder(nodes, props, root_path, "cloudmap_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(1100, -1050))
    t_cmask = _make_tex_placeholder(nodes, props, root_path, "clouds_mask_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(1100, -1400))
    t_cdet = _make_tex_placeholder(nodes, props, root_path, "clouds_detail_mask_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(1100, -1680))
    t_dense = _make_tex_placeholder(nodes, props, root_path, "densecloudmap_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(1100, -1980))

    has_flags = {
        "Has_Diff_Value": t_diff,
        "Has_DiffDetail_Value": t_det,
        "Has_Polar_Value": t_polar,
        "Has_Height_Value": t_height,
        "Has_Climate_Value": t_climate,
        "Has_City_Value": t_city,
        "Has_Glow_Value": t_glow,
        "Has_ExtraGlow_Value": t_eglow,
        "Has_CloudMap_Value": t_cloudmap,
        "Has_CloudMask_Value": t_cmask,
        "Has_CloudDetMask_Value": t_cdet,
        "Has_DenseCloud_Value": t_dense,
    }
    flag_nodes = {}
    for idx, (fname, tex_n) in enumerate(has_flags.items()):
        fn = nodes.new('ShaderNodeValue')
        fn.name = fname
        fn.outputs[0].default_value = 1.0 if tex_n.image is not None else 0.0
        fn.location = (-2600, -800 - idx * 38)
        flag_nodes[fname] = fn

    uv_node = nodes.new('ShaderNodeTexCoord'); uv_node.location = (-2200, 620)
    raw_uv0 = uv_node.outputs['UV']
    sep_uv0_raw = nodes.new('ShaderNodeSeparateXYZ'); sep_uv0_raw.location = (-2040, 620)
    links.new(raw_uv0, sep_uv0_raw.inputs[0])

    surf_rot_speed = _new_math(nodes, 'MULTIPLY', (-2200, 460))
    links.new(val_cloud_speed.outputs[0], surf_rot_speed.inputs[0])
    surf_rot_speed.inputs[1].default_value = 0.5
    surf_u_anim = _new_math(nodes, 'MULTIPLY', (-2040, 460))
    links.new(time_node.outputs[0], surf_u_anim.inputs[0])
    links.new(surf_rot_speed.outputs[0], surf_u_anim.inputs[1])

    u0 = _new_math(nodes, 'ADD', (-1880, 620))
    links.new(sep_uv0_raw.outputs[0], u0.inputs[0])
    links.new(surf_u_anim.outputs[0], u0.inputs[1])
    v0 = sep_uv0_raw.outputs[1]

    comb_uv0 = nodes.new('ShaderNodeCombineXYZ'); comb_uv0.location = (-1720, 620)
    links.new(u0.outputs[0], comb_uv0.inputs[0])
    links.new(v0, comb_uv0.inputs[1])
    io_uv0 = comb_uv0.outputs['Vector']

    if utils.mat_has_uv_layer(mat, "uv2"):
        uv2_node = nodes.new('ShaderNodeUVMap')
        uv2_node.uv_map = "uv2"
        uv2_node.location = (-2200, -1200)
        io_uv1 = uv2_node.outputs['UV']
    else:
        io_uv1 = raw_uv0

    sep_uv1 = nodes.new('ShaderNodeSeparateXYZ'); sep_uv1.location = (-2000, -1200)
    links.new(io_uv1, sep_uv1.inputs[0])
    u1_raw = sep_uv1.outputs[0]
    v1_raw = sep_uv1.outputs[1]

    if utils.mat_has_vcol_layer(mat, "col"):
        attr_col = nodes.new('ShaderNodeAttribute')
        attr_col.attribute_name = "col"
        attr_col.location = (-2200, 220)
        sep_vcol = nodes.new('ShaderNodeSeparateColor')
        sep_vcol.location = (-2020, 220)
        links.new(attr_col.outputs['Color'], sep_vcol.inputs[0])
        vcol_r = _get_sep_channel(sep_vcol, 'Red')
    else:
        vcol_fb = nodes.new('ShaderNodeValue')
        vcol_fb.name = "VCol_Fallback"
        vcol_fb.outputs[0].default_value = 1.0
        vcol_fb.location = (-2020, 220)
        vcol_r = vcol_fb.outputs[0]

    uv_diff = _make_uv_transform(nodes, links, u0.outputs[0], v0, 1.0, 1.0, val_diff_u.outputs[0], 0.0, loc=(-1560, 900))
    links.new(uv_diff, t_diff.inputs['Vector'])

    diff_scaled = _new_vmath(nodes, 'SCALE', (-900, 900))
    links.new(t_diff.outputs['Color'], diff_scaled.inputs[0])
    links.new(val_diff_str.outputs[0], diff_scaled.inputs['Scale'])

    mix_has_diff = nodes.new('ShaderNodeMix'); mix_has_diff.location = (-740, 900)
    base_diff_vec = _link_mix_rgba(
        links, mix_has_diff, 'MIX', flag_nodes["Has_Diff_Value"].outputs[0],
        (0.5, 0.5, 0.5, 1.0), diff_scaled.outputs['Vector']
    )

    uv_det = _make_uv_transform(
        nodes, links, u0.outputs[0], v0,
        val_det_til_u.outputs[0], val_det_til_v.outputs[0],
        val_det_u.outputs[0], val_det_v.outputs[0], loc=(-1560, 520)
    )
    links.new(uv_det, t_det.inputs['Vector'])

    det_str2 = _new_math(nodes, 'MULTIPLY', (-1400, 360))
    links.new(val_det_str.outputs[0], det_str2.inputs[0])
    links.new(vcol_r, det_str2.inputs[1])

    det_scaled = _new_vmath(nodes, 'SCALE', (-900, 520))
    links.new(t_det.outputs['Color'], det_scaled.inputs[0])
    links.new(det_str2.outputs[0], det_scaled.inputs['Scale'])

    det_cstr_raw = _new_math(nodes, 'ADD', (-900, 360))
    links.new(val_diff_str.outputs[0], det_cstr_raw.inputs[0])
    links.new(det_str2.outputs[0], det_cstr_raw.inputs[1])
    det_cstr = _new_math(nodes, 'MAXIMUM', (-740, 360))
    links.new(det_cstr_raw.outputs[0], det_cstr.inputs[0])
    det_cstr.inputs[1].default_value = 0.0001

    det_sum = _new_vmath(nodes, 'ADD', (-740, 520))
    links.new(base_diff_vec, det_sum.inputs[0])
    links.new(det_scaled.outputs['Vector'], det_sum.inputs[1])

    det_inv = _new_math(nodes, 'DIVIDE', (-580, 360))
    det_inv.inputs[0].default_value = 1.0
    links.new(det_cstr.outputs[0], det_inv.inputs[1])

    det_normed = _new_vmath(nodes, 'SCALE', (-580, 520))
    links.new(det_sum.outputs['Vector'], det_normed.inputs[0])
    links.new(det_inv.outputs[0], det_normed.inputs['Scale'])

    mix_det = nodes.new('ShaderNodeMix'); mix_det.location = (-400, 700)
    diff_raw = _link_mix_rgba(
        links, mix_det, 'MIX', flag_nodes["Has_DiffDetail_Value"].outputs[0],
        base_diff_vec, det_normed.outputs['Vector']
    )

    sat_lo = _new_vmath(nodes, 'MAXIMUM', (-240, 700)); links.new(diff_raw, sat_lo.inputs[0]); sat_lo.inputs[1].default_value = (0.0, 0.0, 0.0)
    sat_hi = _new_vmath(nodes, 'MINIMUM', (-100, 700)); links.new(sat_lo.outputs['Vector'], sat_hi.inputs[0]); sat_hi.inputs[1].default_value = (1.0, 1.0, 1.0)
    color_base_diff = sat_hi.outputs['Vector']

    sep_diff = nodes.new('ShaderNodeSeparateColor'); sep_diff.location = (60, 700)
    links.new(color_base_diff, sep_diff.inputs[0])
    diff_r = _get_sep_channel(sep_diff, 'Red')

    links.new(io_uv0, t_polar.inputs['Vector'])
    polar_rgb = _new_vmath(nodes, 'SCALE', (-900, 180))
    links.new(t_polar.outputs['Color'], polar_rgb.inputs[0])
    links.new(val_ice_col_scale.outputs[0], polar_rgb.inputs['Scale'])

    ps_sign = _new_math(nodes, 'SIGN', (-900, 40)); links.new(val_polar_scale.outputs[0], ps_sign.inputs[0])
    r_p02 = _new_math(nodes, 'ADD', (-900, -60)); links.new(diff_r, r_p02.inputs[0]); r_p02.inputs[1].default_value = 0.2
    r_p02_sc = _new_math(nodes, 'MULTIPLY', (-740, -60)); links.new(r_p02.outputs[0], r_p02_sc.inputs[0]); r_p02_sc.inputs[1].default_value = 0.2
    p_bias = _new_math(nodes, 'MULTIPLY', (-580, -20)); links.new(r_p02_sc.outputs[0], p_bias.inputs[0]); links.new(ps_sign.outputs[0], p_bias.inputs[1])

    p_metric = _new_math(nodes, 'ADD', (-420, 60))
    links.new(t_polar.outputs['Alpha'], p_metric.inputs[0])
    links.new(p_bias.outputs[0], p_metric.inputs[1])

    ps_e0 = _new_math(nodes, 'SUBTRACT', (-580, 140)); links.new(val_polar_scale.outputs[0], ps_e0.inputs[0]); ps_e0.inputs[1].default_value = 0.01
    ice_sm = _make_smoothstep(nodes, links, ps_e0.outputs[0], val_polar_scale.outputs[0], p_metric.outputs[0], loc=(-240, 60))
    ps_lt1 = _new_math(nodes, 'LESS_THAN', (-420, 200)); links.new(val_polar_scale.outputs[0], ps_lt1.inputs[0]); ps_lt1.inputs[1].default_value = 0.9999
    ice_p1 = _new_math(nodes, 'MULTIPLY', (-60, 80), use_clamp=True); links.new(ice_sm, ice_p1.inputs[0]); links.new(ps_lt1.outputs[0], ice_p1.inputs[1])
    ice_polar = _new_math(nodes, 'MULTIPLY', (100, 80), use_clamp=True); links.new(ice_p1.outputs[0], ice_polar.inputs[0]); links.new(flag_nodes["Has_Polar_Value"].outputs[0], ice_polar.inputs[1])

    polar_init_15 = _new_math(nodes, 'MULTIPLY', (260, 80)); links.new(ice_polar.outputs[0], polar_init_15.inputs[0]); polar_init_15.inputs[1].default_value = 1.5
    polar_init_col = _new_vmath(nodes, 'SCALE', (420, 120))
    links.new(polar_rgb.outputs['Vector'], polar_init_col.inputs[0])
    links.new(polar_init_15.outputs[0], polar_init_col.inputs['Scale'])

    is_water = _new_math(nodes, 'LESS_THAN', (260, 700)); links.new(diff_r, is_water.inputs[0]); links.new(val_water.outputs[0], is_water.inputs[1])
    is_land = _new_math(nodes, 'SUBTRACT', (420, 700), use_clamp=True); is_land.inputs[0].default_value = 1.0; links.new(is_water.outputs[0], is_land.inputs[1])

    r_152 = _new_math(nodes, 'MULTIPLY', (600, 1060)); links.new(diff_r, r_152.inputs[0]); r_152.inputs[1].default_value = 1.52
    wl_201 = _new_math(nodes, 'SUBTRACT', (600, 960)); wl_201.inputs[0].default_value = 2.01; links.new(val_water.outputs[0], wl_201.inputs[1])
    w_fac_raw = _new_math(nodes, 'ADD', (760, 1020)); links.new(wl_201.outputs[0], w_fac_raw.inputs[0]); links.new(r_152.outputs[0], w_fac_raw.inputs[1])
    w_fac = _new_math(nodes, 'MAXIMUM', (900, 1020)); links.new(w_fac_raw.outputs[0], w_fac.inputs[0]); w_fac.inputs[1].default_value = 1.0
    w_deep = _new_vmath(nodes, 'SCALE', (1060, 1040)); links.new(col_water.outputs[0], w_deep.inputs[0]); links.new(w_fac.outputs[0], w_deep.inputs['Scale'])

    wl_085 = _new_math(nodes, 'MULTIPLY', (760, 880)); links.new(val_water.outputs[0], wl_085.inputs[0]); wl_085.inputs[1].default_value = 0.85
    sh_diff = _new_math(nodes, 'SUBTRACT', (900, 880)); links.new(diff_r, sh_diff.inputs[0]); links.new(wl_085.outputs[0], sh_diff.inputs[1])
    sh_pos = _new_math(nodes, 'MAXIMUM', (1040, 880)); links.new(sh_diff.outputs[0], sh_pos.inputs[0]); sh_pos.inputs[1].default_value = 0.0
    sh_col = _new_vmath(nodes, 'SCALE', (1200, 880)); sh_col.inputs[0].default_value = (1.0, 1.0, 0.5); links.new(sh_pos.outputs[0], sh_col.inputs['Scale'])

    w_sum1 = _new_vmath(nodes, 'ADD', (1360, 980)); links.new(w_deep.outputs['Vector'], w_sum1.inputs[0]); links.new(sh_col.outputs['Vector'], w_sum1.inputs[1])
    water_out = _new_vmath(nodes, 'ADD', (1520, 980)); links.new(polar_init_col.outputs['Vector'], water_out.inputs[0]); links.new(w_sum1.outputs['Vector'], water_out.inputs[1])

    land_init = _new_vmath(nodes, 'ADD', (580, 620))
    links.new(polar_init_col.outputs['Vector'], land_init.inputs[0])
    links.new(color_base_diff, land_init.inputs[1])

    h_num = _new_math(nodes, 'SUBTRACT', (-320, 860)); links.new(diff_r, h_num.inputs[0]); links.new(val_water.outputs[0], h_num.inputs[1])
    h_den_r = _new_math(nodes, 'SUBTRACT', (-320, 760)); h_den_r.inputs[0].default_value = 1.0; links.new(val_water.outputs[0], h_den_r.inputs[1])
    h_den = _new_math(nodes, 'MAXIMUM', (-180, 760)); links.new(h_den_r.outputs[0], h_den.inputs[0]); h_den.inputs[1].default_value = 0.0001
    h_u = _new_math(nodes, 'DIVIDE', (-40, 820), use_clamp=True); links.new(h_num.outputs[0], h_u.inputs[0]); links.new(h_den.outputs[0], h_u.inputs[1])
    comb_h = nodes.new('ShaderNodeCombineXYZ'); comb_h.location = (-160, 920)
    links.new(h_u.outputs[0], comb_h.inputs[0]); comb_h.inputs[1].default_value = 0.5
    links.new(comb_h.outputs['Vector'], t_height.inputs['Vector'])

    h_mul = _new_vmath(nodes, 'MULTIPLY', (760, 680))
    links.new(land_init.outputs['Vector'], h_mul.inputs[0])
    links.new(t_height.outputs['Color'], h_mul.inputs[1])
    h_fac = _new_math(nodes, 'MULTIPLY', (600, 780), use_clamp=True)
    links.new(val_height_str.outputs[0], h_fac.inputs[0])
    links.new(flag_nodes["Has_Height_Value"].outputs[0], h_fac.inputs[1])
    mix_h = nodes.new('ShaderNodeMix'); mix_h.location = (940, 680)
    land_after_h = _link_mix_rgba(links, mix_h, 'MIX', h_fac.outputs[0], land_init.outputs['Vector'], h_mul.outputs['Vector'])

    clim_u = _new_math(nodes, 'MULTIPLY', (-320, 480)); links.new(u0.outputs[0], clim_u.inputs[0]); clim_u.inputs[1].default_value = 2.0
    v_sub = _new_math(nodes, 'SUBTRACT', (-560, 380)); links.new(v0, v_sub.inputs[0]); v_sub.inputs[1].default_value = 0.5
    v_sgn = _new_math(nodes, 'SIGN', (-420, 380)); links.new(v_sub.outputs[0], v_sgn.inputs[0])
    ps_h = _new_math(nodes, 'MULTIPLY', (-560, 280)); links.new(val_polar_scale.outputs[0], ps_h.inputs[0]); ps_h.inputs[1].default_value = 0.5
    ps_sh = _new_math(nodes, 'SUBTRACT', (-420, 280)); ps_sh.inputs[0].default_value = 0.5; links.new(ps_h.outputs[0], ps_sh.inputs[1])
    v_del = _new_math(nodes, 'MULTIPLY', (-280, 340)); links.new(v_sgn.outputs[0], v_del.inputs[0]); links.new(ps_sh.outputs[0], v_del.inputs[1])
    clim_v = _new_math(nodes, 'ADD', (-140, 380)); links.new(v0, clim_v.inputs[0]); links.new(v_del.outputs[0], clim_v.inputs[1])
    comb_clim = nodes.new('ShaderNodeCombineXYZ'); comb_clim.location = (-160, 520)
    links.new(clim_u.outputs[0], comb_clim.inputs[0]); links.new(clim_v.outputs[0], comb_clim.inputs[1])
    links.new(comb_clim.outputs['Vector'], t_climate.inputs['Vector'])

    bc_col = _make_blend_climate(nodes, links, land_after_h, t_climate.outputs['Color'], loc=(1160, 560))

    c_fac = _new_math(nodes, 'MULTIPLY', (1860, 680), use_clamp=True)
    links.new(val_climate_str.outputs[0], c_fac.inputs[0])
    links.new(flag_nodes["Has_Climate_Value"].outputs[0], c_fac.inputs[1])
    mix_clim = nodes.new('ShaderNodeMix'); mix_clim.location = (2040, 600)
    land_after_clim = _link_mix_rgba(links, mix_clim, 'MIX', c_fac.outputs[0], land_after_h, bc_col)

    uv_city = _make_uv_transform(
        nodes, links, u0.outputs[0], v0,
        val_city_u.outputs[0], val_city_v.outputs[0],
        val_det_u.outputs[0], val_det_v.outputs[0], loc=(0, -140)
    )
    uv_c1000 = _new_vmath(nodes, 'SCALE', (200, -60)); links.new(uv_city, uv_c1000.inputs[0]); uv_c1000.inputs['Scale'].default_value = 1000.0
    links.new(uv_c1000.outputs['Vector'], t_city.inputs['Vector'])

    t_city_100 = _sample_tex_instance(nodes, t_city, "TEX_citymap_map_100", loc=(400, -220))
    uv_c100 = _new_vmath(nodes, 'SCALE', (200, -180)); links.new(uv_city, uv_c100.inputs[0]); uv_c100.inputs['Scale'].default_value = 100.0
    links.new(uv_c100.outputs['Vector'], t_city_100.inputs['Vector'])

    t_city_25 = _sample_tex_instance(nodes, t_city, "TEX_citymap_map_25", loc=(400, -320))
    uv_c25 = _new_vmath(nodes, 'SCALE', (200, -280)); links.new(uv_city, uv_c25.inputs[0]); uv_c25.inputs['Scale'].default_value = 25.0
    links.new(uv_c25.outputs['Vector'], t_city_25.inputs['Vector'])

    t_city_35 = _sample_tex_instance(nodes, t_city, "TEX_citymap_map_35", loc=(400, -400))
    uv_c35 = _new_vmath(nodes, 'SCALE', (200, -360)); links.new(uv_city, uv_c35.inputs[0]); uv_c35.inputs['Scale'].default_value = 35.0
    links.new(uv_c35.outputs['Vector'], t_city_35.inputs['Vector'])

    links.new(uv_city, t_glow.inputs['Vector'])

    city_sum = _new_vmath(nodes, 'ADD', (680, -140)); links.new(t_city.outputs['Color'], city_sum.inputs[0]); links.new(t_city_100.outputs['Color'], city_sum.inputs[1])
    city_half = _new_math(nodes, 'MULTIPLY', (680, -220)); links.new(val_city_str.outputs[0], city_half.inputs[0]); city_half.inputs[1].default_value = 0.5
    city_rgb = _new_vmath(nodes, 'SCALE', (840, -140)); links.new(city_sum.outputs['Vector'], city_rgb.inputs[0]); links.new(city_half.outputs[0], city_rgb.inputs['Scale'])

    city_a = _new_math(nodes, 'MULTIPLY', (680, -320)); links.new(t_city_25.outputs['Alpha'], city_a.inputs[0]); links.new(t_city_35.outputs['Alpha'], city_a.inputs[1])

    glow_thresh = _new_math(nodes, 'SUBTRACT', (680, -460)); glow_thresh.inputs[0].default_value = 1.0; links.new(val_city_lvl.outputs[0], glow_thresh.inputs[1])
    glow_pop = _new_math(nodes, 'GREATER_THAN', (840, -460)); links.new(t_glow.outputs['Alpha'], glow_pop.inputs[0]); links.new(glow_thresh.outputs[0], glow_pop.inputs[1])
    city_pop_a = _new_math(nodes, 'MULTIPLY', (980, -340)); links.new(glow_pop.outputs[0], city_pop_a.inputs[0]); links.new(city_a.outputs[0], city_pop_a.inputs[1])
    city_gt04 = _new_math(nodes, 'GREATER_THAN', (1120, -340)); links.new(city_pop_a.outputs[0], city_gt04.inputs[0]); city_gt04.inputs[1].default_value = 0.04
    city_day_mask = _new_math(nodes, 'MULTIPLY', (1260, -340)); links.new(city_gt04.outputs[0], city_day_mask.inputs[0]); links.new(flag_nodes["Has_City_Value"].outputs[0], city_day_mask.inputs[1])

    city_over = _make_blend_overlay_x4(nodes, links, land_after_clim, city_rgb.outputs['Vector'], loc=(1640, 380))
    mix_land_city = nodes.new('ShaderNodeMix'); mix_land_city.location = (2380, 560)
    land_col = _link_mix_rgba(links, mix_land_city, 'MIX', city_day_mask.outputs[0], land_after_clim, city_over)

    glow_m1 = _new_math(nodes, 'MULTIPLY', (980, -500)); links.new(glow_pop.outputs[0], glow_m1.inputs[0]); links.new(flag_nodes["Has_City_Value"].outputs[0], glow_m1.inputs[1])
    glow_m2 = _new_math(nodes, 'MULTIPLY', (1120, -500)); links.new(glow_m1.outputs[0], glow_m2.inputs[0]); links.new(flag_nodes["Has_Glow_Value"].outputs[0], glow_m2.inputs[1])
    glow_m3 = _new_math(nodes, 'MULTIPLY', (1260, -500)); links.new(glow_m2.outputs[0], glow_m3.inputs[0]); links.new(val_glow_str.outputs[0], glow_m3.inputs[1])
    glow_city_rgb = _new_vmath(nodes, 'SCALE', (1420, -500)); links.new(t_glow.outputs['Color'], glow_city_rgb.inputs[0]); links.new(glow_m3.outputs[0], glow_city_rgb.inputs['Scale'])

    uv_eglow = _make_uv_transform(
        nodes, links, u0.outputs[0], v0,
        val_eglow_u.outputs[0], val_eglow_v.outputs[0],
        val_det_u.outputs[0], val_det_v.outputs[0], loc=(0, -680)
    )
    links.new(uv_eglow, t_eglow.inputs['Vector'])
    eg_thresh = _new_math(nodes, 'SUBTRACT', (680, -680)); eg_thresh.inputs[0].default_value = 1.0; links.new(val_eglow_lvl.outputs[0], eg_thresh.inputs[1])
    eg_gate = _new_math(nodes, 'GREATER_THAN', (840, -680)); links.new(t_eglow.outputs['Alpha'], eg_gate.inputs[0]); links.new(eg_thresh.outputs[0], eg_gate.inputs[1])
    eg_m1 = _new_math(nodes, 'MULTIPLY', (980, -680)); links.new(eg_gate.outputs[0], eg_m1.inputs[0]); links.new(flag_nodes["Has_ExtraGlow_Value"].outputs[0], eg_m1.inputs[1])
    eg_m2 = _new_math(nodes, 'MULTIPLY', (1120, -680)); links.new(eg_m1.outputs[0], eg_m2.inputs[0]); links.new(val_eglow_str.outputs[0], eg_m2.inputs[1])
    eg_rgb = _new_vmath(nodes, 'SCALE', (1420, -680)); links.new(t_eglow.outputs['Color'], eg_rgb.inputs[0]); links.new(eg_m2.outputs[0], eg_rgb.inputs['Scale'])

    glow_land_sum = _new_vmath(nodes, 'ADD', (1600, -580)); links.new(glow_city_rgb.outputs['Vector'], glow_land_sum.inputs[0]); links.new(eg_rgb.outputs['Vector'], glow_land_sum.inputs[1])
    glow_land = _new_vmath(nodes, 'SCALE', (1760, -580)); links.new(glow_land_sum.outputs['Vector'], glow_land.inputs[0]); links.new(is_land.outputs[0], glow_land.inputs['Scale'])

    mix_wl = nodes.new('ShaderNodeMix'); mix_wl.location = (2560, 720)
    surf_pre_ice = _link_mix_rgba(links, mix_wl, 'MIX', is_water.outputs[0], land_col, water_out.outputs['Vector'])

    sep_hcol = nodes.new('ShaderNodeSeparateColor'); sep_hcol.location = (260, 880)
    links.new(t_height.outputs['Color'], sep_hcol.inputs[0])
    mtn_sm = _make_smoothstep(nodes, links, 0.80, 0.99, _get_sep_channel(sep_hcol, 'Blue'), loc=(440, 880))
    mtn_h = _new_math(nodes, 'MULTIPLY', (620, 880)); links.new(mtn_sm, mtn_h.inputs[0]); links.new(flag_nodes["Has_Height_Value"].outputs[0], mtn_h.inputs[1])
    mtn_land = _new_math(nodes, 'MULTIPLY', (760, 880)); links.new(mtn_h.outputs[0], mtn_land.inputs[0]); links.new(is_land.outputs[0], mtn_land.inputs[1])
    mtn_ice = _new_math(nodes, 'MULTIPLY', (900, 880)); links.new(mtn_land.outputs[0], mtn_ice.inputs[0]); links.new(flag_nodes["Has_Polar_Value"].outputs[0], mtn_ice.inputs[1])

    ice_final = _new_math(nodes, 'ADD', (2560, 200), use_clamp=True)
    links.new(ice_polar.outputs[0], ice_final.inputs[0])
    links.new(mtn_ice.outputs[0], ice_final.inputs[1])

    inv_ice = _new_math(nodes, 'SUBTRACT', (2720, 200), use_clamp=True)
    inv_ice.inputs[0].default_value = 1.0
    links.new(ice_final.outputs[0], inv_ice.inputs[1])

    surf_inv = _new_vmath(nodes, 'SCALE', (2740, 620)); links.new(surf_pre_ice, surf_inv.inputs[0]); links.new(inv_ice.outputs[0], surf_inv.inputs['Scale'])
    ice_15 = _new_math(nodes, 'MULTIPLY', (2740, 340)); links.new(ice_final.outputs[0], ice_15.inputs[0]); ice_15.inputs[1].default_value = 1.5
    polar_final = _new_vmath(nodes, 'SCALE', (2900, 340)); links.new(polar_rgb.outputs['Vector'], polar_final.inputs[0]); links.new(ice_15.outputs[0], polar_final.inputs['Scale'])
    output_color = _new_vmath(nodes, 'ADD', (2900, 560)); links.new(surf_inv.outputs['Vector'], output_color.inputs[0]); links.new(polar_final.outputs['Vector'], output_color.inputs[1])

    c_bright = _new_vmath(nodes, 'SCALE', (3000, 560)); links.new(output_color.outputs['Vector'], c_bright.inputs[0]); links.new(val_val.outputs[0], c_bright.inputs['Scale'])
    c_sub = _new_vmath(nodes, 'SUBTRACT', (3120, 560)); links.new(c_bright.outputs['Vector'], c_sub.inputs[0]); c_sub.inputs[1].default_value = (0.5, 0.5, 0.5)
    c_mul_c = _new_vmath(nodes, 'SCALE', (3240, 560)); links.new(c_sub.outputs['Vector'], c_mul_c.inputs[0]); links.new(val_contrast.outputs[0], c_mul_c.inputs['Scale'])
    c_add_c = _new_vmath(nodes, 'ADD', (3380, 560)); links.new(c_mul_c.outputs['Vector'], c_add_c.inputs[0]); c_add_c.inputs[1].default_value = (0.5, 0.5, 0.5)

    hue_rad = _new_math(nodes, 'RADIANS', (3220, 720)); links.new(val_hue.outputs[0], hue_rad.inputs[0])
    hue_neg = _new_math(nodes, 'MULTIPLY', (3360, 720)); links.new(hue_rad.outputs[0], hue_neg.inputs[0]); hue_neg.inputs[1].default_value = -1.0

    cm_node = nodes.new('ShaderNodeGroup')
    cm_node.node_tree = utils._get_or_create_colormatrix_group()
    cm_node.name = "X4_Surface_ColorMatrix"
    cm_node.location = (3520, 560)
    links.new(c_add_c.outputs['Vector'], cm_node.inputs['Color'])
    cm_node.inputs['Brightness'].default_value = 1.0
    links.new(val_sat.outputs[0], cm_node.inputs['Saturation'])
    links.new(hue_neg.outputs[0], cm_node.inputs['HueRad'])

    sundir_grp = utils.create_planet_sundir_probe(nodes, links, mat, location=(2400, -140))

    rayleigh_grp = nodes.new('ShaderNodeGroup')
    rayleigh_grp.node_tree = utils.get_or_create_planet_rayleigh_group()
    rayleigh_grp.name = "X4_Rayleigh_Atmo"
    rayleigh_grp.location = (2680, -140)
    links.new(sundir_grp.outputs['SunDir'], rayleigh_grp.inputs['SunDir'])
    links.new(val_wave_r.outputs[0], rayleigh_grp.inputs['WavelengthR'])
    links.new(val_wave_g.outputs[0], rayleigh_grp.inputs['WavelengthG'])
    links.new(val_wave_b.outputs[0], rayleigh_grp.inputs['WavelengthB'])
    links.new(val_inner_rad.outputs[0], rayleigh_grp.inputs['InnerRadius'])
    links.new(val_outer_rad.outputs[0], rayleigh_grp.inputs['OuterRadius'])
    links.new(val_scale_depth.outputs[0], rayleigh_grp.inputs['ScaleDepth'])
    links.new(val_kr.outputs[0], rayleigh_grp.inputs['Kr'])
    links.new(val_km.outputs[0], rayleigh_grp.inputs['Km'])
    links.new(val_esun.outputs[0], rayleigh_grp.inputs['ESun'])

    atmo_col = rayleigh_grp.outputs['Col']
    atmo_col_b = rayleigh_grp.outputs['ColBlue']
    ndotl = rayleigh_grp.outputs['NdotL']
    fresnel6 = rayleigh_grp.outputs['Fresnel6']
    fresnel02 = rayleigh_grp.outputs['Fresnel02']

    uv_cmask_slot = _make_uv_transform(nodes, links, u1_raw, v1_raw, 1.0, 1.0, val_cloud_off_u.outputs[0], 0.0, loc=(840, -1400))
    links.new(uv_cmask_slot, t_cmask.inputs['Vector'])

    c_time = _new_math(nodes, 'MULTIPLY', (200, -1350))
    links.new(time_node.outputs[0], c_time.inputs[0])
    links.new(val_cloud_speed.outputs[0], c_time.inputs[1])

    c_time_half = _new_math(nodes, 'MULTIPLY', (360, -1420))
    links.new(c_time.outputs[0], c_time_half.inputs[0]); c_time_half.inputs[1].default_value = 0.5

    t_cloud_mask_src = _sample_tex_instance(nodes, t_cloudmap, "TEX_cloudmap_map_MASK", loc=(1100, -1220))
    uv_cm_base = _make_uv_transform(
        nodes, links, u1_raw, v1_raw, 1.0, 1.0,
        val_cloud_off_u.outputs[0], c_time_half.outputs[0],
        u_speed_delta=c_time.outputs[0], loc=(840, -1220)
    )
    links.new(uv_cm_base, t_cloud_mask_src.inputs['Vector'])

    cm_base_sc = _new_vmath(nodes, 'SCALE', (1360, -1220))
    links.new(t_cloud_mask_src.outputs['Color'], cm_base_sc.inputs[0])
    links.new(val_cloud_str.outputs[0], cm_base_sc.inputs['Scale'])
    mix_has_cm = nodes.new('ShaderNodeMix'); mix_has_cm.location = (1520, -1220)
    cm_base_vec = _link_mix_rgba(
        links, mix_has_cm, 'MIX', flag_nodes["Has_CloudMap_Value"].outputs[0],
        (0.5, 0.5, 0.5, 1.0), cm_base_sc.outputs['Vector']
    )

    cdet_str2 = _new_math(nodes, 'MULTIPLY', (600, -1680))
    links.new(val_cloud_det_str.outputs[0], cdet_str2.inputs[0])
    links.new(vcol_r, cdet_str2.inputs[1])
    cdet_str2_sq = _new_math(nodes, 'MULTIPLY', (760, -1680))
    links.new(cdet_str2.outputs[0], cdet_str2_sq.inputs[0])
    links.new(cdet_str2.outputs[0], cdet_str2_sq.inputs[1])

    cdet_du_t = _new_math(nodes, 'MULTIPLY', (520, -1560)); links.new(c_time.outputs[0], cdet_du_t.inputs[0]); cdet_du_t.inputs[1].default_value = 1.3
    cdet_du = _new_math(nodes, 'MULTIPLY', (660, -1560)); links.new(cdet_du_t.outputs[0], cdet_du.inputs[0]); links.new(val_cloud_det_u.outputs[0], cdet_du.inputs[1])
    cdet_off_u_tot = _new_math(nodes, 'ADD', (800, -1560)); links.new(val_cloud_off_u.outputs[0], cdet_off_u_tot.inputs[0]); links.new(cdet_du.outputs[0], cdet_off_u_tot.inputs[1])

    cdet_dv_t = _new_math(nodes, 'MULTIPLY', (520, -1780)); links.new(c_time.outputs[0], cdet_dv_t.inputs[0]); cdet_dv_t.inputs[1].default_value = -0.125
    cdet_dv = _new_math(nodes, 'MULTIPLY', (660, -1780)); links.new(cdet_dv_t.outputs[0], cdet_dv.inputs[0]); links.new(val_cloud_det_v.outputs[0], cdet_dv.inputs[1])
    cdet_off_v_tot = _new_math(nodes, 'ADD', (800, -1780)); links.new(val_cloud_det_off_v.outputs[0], cdet_off_v_tot.inputs[0]); links.new(cdet_dv.outputs[0], cdet_off_v_tot.inputs[1])

    uv_cdet = _make_uv_transform(
        nodes, links, u1_raw, v1_raw,
        val_cloud_det_u.outputs[0], val_cloud_det_v.outputs[0],
        cdet_off_u_tot.outputs[0], cdet_off_v_tot.outputs[0], loc=(940, -1680)
    )
    links.new(uv_cdet, t_cdet.inputs['Vector'])

    cdet_v = _new_vmath(nodes, 'SCALE', (1360, -1680))
    links.new(t_cdet.outputs['Color'], cdet_v.inputs[0])
    links.new(cdet_str2_sq.outputs[0], cdet_v.inputs['Scale'])

    cm_cstr_r = _new_math(nodes, 'ADD', (1360, -1540))
    links.new(val_cloud_str.outputs[0], cm_cstr_r.inputs[0])
    links.new(cdet_str2.outputs[0], cm_cstr_r.inputs[1])
    cm_cstr = _new_math(nodes, 'MAXIMUM', (1500, -1540))
    links.new(cm_cstr_r.outputs[0], cm_cstr.inputs[0]); cm_cstr.inputs[1].default_value = 0.0001
    cm_inv = _new_math(nodes, 'DIVIDE', (1640, -1540))
    cm_inv.inputs[0].default_value = 1.0; links.new(cm_cstr.outputs[0], cm_inv.inputs[1])

    cm_sum = _new_vmath(nodes, 'ADD', (1640, -1680))
    links.new(cm_base_vec, cm_sum.inputs[0]); links.new(cdet_v.outputs['Vector'], cm_sum.inputs[1])
    cm_div = _new_vmath(nodes, 'SCALE', (1780, -1680))
    links.new(cm_sum.outputs['Vector'], cm_div.inputs[0]); links.new(cm_inv.outputs[0], cm_div.inputs['Scale'])

    mix_cm_det = nodes.new('ShaderNodeMix'); mix_cm_det.location = (1940, -1420)
    cm_vec = _link_mix_rgba(
        links, mix_cm_det, 'MIX', flag_nodes["Has_CloudDetMask_Value"].outputs[0],
        cm_base_vec, cm_div.outputs['Vector']
    )
    sep_cm = nodes.new('ShaderNodeSeparateColor'); sep_cm.location = (2120, -1420)
    links.new(cm_vec, sep_cm.inputs[0])
    cm_r = _new_math(nodes, 'MINIMUM', (2280, -1420), use_clamp=True)
    links.new(_get_sep_channel(sep_cm, 'Red'), cm_r.inputs[0]); cm_r.inputs[1].default_value = 1.0

    atmo_a_pos = _new_math(nodes, 'MAXIMUM', (2940, -520)); links.new(val_atmo_a.outputs[0], atmo_a_pos.inputs[0]); atmo_a_pos.inputs[1].default_value = 0.0
    atmo_a_p03 = _new_math(nodes, 'POWER', (3080, -520)); links.new(atmo_a_pos.outputs[0], atmo_a_p03.inputs[0]); atmo_a_p03.inputs[1].default_value = 0.3
    f6_term = _new_math(nodes, 'MULTIPLY', (3220, -520)); links.new(fresnel6, f6_term.inputs[0]); links.new(atmo_a_p03.outputs[0], f6_term.inputs[1])

    inv_f02 = _new_math(nodes, 'SUBTRACT', (3080, -620), use_clamp=True); inv_f02.inputs[0].default_value = 1.0; links.new(fresnel02, inv_f02.inputs[1])
    atmo_a_half = _new_math(nodes, 'MULTIPLY', (3080, -700)); links.new(val_atmo_a.outputs[0], atmo_a_half.inputs[0]); atmo_a_half.inputs[1].default_value = 0.5
    f02_term = _new_math(nodes, 'MULTIPLY', (3220, -660)); links.new(inv_f02.outputs[0], f02_term.inputs[0]); links.new(atmo_a_half.outputs[0], f02_term.inputs[1])

    na_1 = _new_math(nodes, 'ADD', (3360, -560)); links.new(val_atmo_a.outputs[0], na_1.inputs[0]); links.new(f6_term.outputs[0], na_1.inputs[1])
    new_atmo_a = _new_math(nodes, 'SUBTRACT', (3500, -560), use_clamp=True); links.new(na_1.outputs[0], new_atmo_a.inputs[0]); links.new(f02_term.outputs[0], new_atmo_a.inputs[1])

    cc_e0 = _new_math(nodes, 'SUBTRACT', (2280, -1260)); links.new(val_cloud_cutoff.outputs[0], cc_e0.inputs[0]); cc_e0.inputs[1].default_value = 0.4
    cc_sm = _make_smoothstep(nodes, links, cc_e0.outputs[0], val_cloud_cutoff.outputs[0], cm_r.outputs[0], loc=(2440, -1260))
    cloud_fac = _new_math(nodes, 'MULTIPLY', (2620, -1260), use_clamp=True)
    links.new(cc_sm, cloud_fac.inputs[0]); links.new(flag_nodes["Has_CloudMap_Value"].outputs[0], cloud_fac.inputs[1])

    dc_e0 = _new_math(nodes, 'SUBTRACT', (2280, -1580)); links.new(val_dense_cutoff.outputs[0], dc_e0.inputs[0]); dc_e0.inputs[1].default_value = 0.4
    dc_sm = _make_smoothstep(nodes, links, dc_e0.outputs[0], val_dense_cutoff.outputs[0], cm_r.outputs[0], loc=(2440, -1580))
    dense_fac = _new_math(nodes, 'MULTIPLY', (2620, -1580), use_clamp=True)
    links.new(dc_sm, dense_fac.inputs[0]); links.new(flag_nodes["Has_DenseCloud_Value"].outputs[0], dense_fac.inputs[1])

    cmap_time = _new_math(nodes, 'MULTIPLY', (360, -1050)); links.new(c_time.outputs[0], cmap_time.inputs[0]); cmap_time.inputs[1].default_value = 0.75
    cmap_tv = _new_math(nodes, 'MULTIPLY', (520, -1050)); links.new(cmap_time.outputs[0], cmap_tv.inputs[0]); cmap_tv.inputs[1].default_value = -0.1

    uv_ct1 = _make_uv_transform(
        nodes, links, u1_raw, v1_raw, 1.0, 1.0,
        val_cloud_off_u.outputs[0], cmap_tv.outputs[0],
        u_speed_delta=cmap_time.outputs[0], loc=(840, -1050)
    )
    links.new(uv_ct1, t_cloudmap.inputs['Vector'])

    t_cloud_t2 = _sample_tex_instance(nodes, t_cloudmap, "TEX_cloudmap_map_TAP2", loc=(1100, -900))
    uv_ct2 = _new_vmath(nodes, 'ADD', (940, -900))
    links.new(uv_ct1, uv_ct2.inputs[0]); uv_ct2.inputs[1].default_value = (0.25, -0.15, 0.0)
    links.new(uv_ct2.outputs['Vector'], t_cloud_t2.inputs['Vector'])

    t_cloud_t3 = _sample_tex_instance(nodes, t_cloudmap, "TEX_cloudmap_map_TAP3", loc=(1100, -750))
    ct3_tu = _new_math(nodes, 'MULTIPLY', (520, -750)); links.new(cmap_time.outputs[0], ct3_tu.inputs[0]); ct3_tu.inputs[1].default_value = 0.9
    ct3_du = _new_math(nodes, 'MULTIPLY', (660, -750)); links.new(ct3_tu.outputs[0], ct3_du.inputs[0]); links.new(val_cloud_det_u.outputs[0], ct3_du.inputs[1])
    ct3_ou = _new_math(nodes, 'ADD', (800, -750)); links.new(val_cloud_off_u.outputs[0], ct3_ou.inputs[0]); links.new(ct3_du.outputs[0], ct3_ou.inputs[1])
    ct3_tv = _new_math(nodes, 'MULTIPLY', (520, -830)); links.new(cmap_time.outputs[0], ct3_tv.inputs[0]); ct3_tv.inputs[1].default_value = 0.1
    ct3_dv = _new_math(nodes, 'MULTIPLY', (660, -830)); links.new(ct3_tv.outputs[0], ct3_dv.inputs[0]); links.new(val_cloud_det_v.outputs[0], ct3_dv.inputs[1])
    ct3_ov = _new_math(nodes, 'ADD', (800, -830)); links.new(val_cloud_det_off_v.outputs[0], ct3_ov.inputs[0]); links.new(ct3_dv.outputs[0], ct3_ov.inputs[1])
    uv_ct3 = _make_uv_transform(
        nodes, links, u1_raw, v1_raw,
        val_cloud_det_u.outputs[0], val_cloud_det_v.outputs[0],
        ct3_ou.outputs[0], ct3_ov.outputs[0], loc=(940, -750)
    )
    links.new(uv_ct3, t_cloud_t3.inputs['Vector'])

    uv_dt_base = _make_uv_transform(
        nodes, links, u1_raw, v1_raw, 1.0, 1.0,
        val_cloud_off_u.outputs[0], 0.0,
        u_speed_delta=cmap_time.outputs[0], loc=(840, -1980)
    )
    uv_dt1 = _new_vmath(nodes, 'ADD', (960, -1980)); links.new(uv_dt_base, uv_dt1.inputs[0]); uv_dt1.inputs[1].default_value = (0.5, -0.125, 0.0)
    links.new(uv_dt1.outputs['Vector'], t_dense.inputs['Vector'])

    t_dense_t2 = _sample_tex_instance(nodes, t_dense, "TEX_densecloudmap_map_TAP2", loc=(1100, -2120))
    uv_dt2 = _new_vmath(nodes, 'ADD', (960, -2120)); links.new(uv_dt_base, uv_dt2.inputs[0]); uv_dt2.inputs[1].default_value = (-0.15, 0.25, 0.0)
    links.new(uv_dt2.outputs['Vector'], t_dense_t2.inputs['Vector'])

    t_dense_t3 = _sample_tex_instance(nodes, t_dense, "TEX_densecloudmap_map_TAP3", loc=(1100, -2260))
    uv_dt3 = _new_vmath(nodes, 'ADD', (960, -2260)); links.new(uv_dt_base, uv_dt3.inputs[0]); uv_dt3.inputs[1].default_value = (0.25, 0.0, 0.0)
    links.new(uv_dt3.outputs['Vector'], t_dense_t3.inputs['Vector'])

    tap3_fac = _new_math(nodes, 'MULTIPLY', (2780, -1260))
    links.new(cloud_fac.outputs[0], tap3_fac.inputs[0]); links.new(cdet_str2.outputs[0], tap3_fac.inputs[1])

    cur_rgb = col_atmo.outputs[0]
    cur_a = new_atmo_a.outputs[0]

    cloud_taps = [
        (t_cloudmap, cloud_fac.outputs[0], -1000),
        (t_cloud_t2, cloud_fac.outputs[0], -1140),
        (t_cloud_t3, tap3_fac.outputs[0], -1280),
        (t_dense, dense_fac.outputs[0], -1420),
        (t_dense_t2, dense_fac.outputs[0], -1560),
        (t_dense_t3, dense_fac.outputs[0], -1700),
    ]
    for idx, (tn, fac_s, ty) in enumerate(cloud_taps):
        trgb = _new_vmath(nodes, 'SCALE', (3000 + idx * 110, ty))
        links.new(tn.outputs['Color'], trgb.inputs[0])
        links.new(fac_s, trgb.inputs['Scale'])

        ta = _new_math(nodes, 'MULTIPLY', (3000 + idx * 110, ty - 70))
        links.new(tn.outputs['Alpha'], ta.inputs[0])
        links.new(fac_s, ta.inputs[1])

        m_rgb = _new_vmath(nodes, 'MAXIMUM', (3140 + idx * 110, ty))
        links.new(cur_rgb, m_rgb.inputs[0])
        links.new(trgb.outputs['Vector'], m_rgb.inputs[1])

        m_a = _new_math(nodes, 'MAXIMUM', (3140 + idx * 110, ty - 70))
        links.new(cur_a, m_a.inputs[0])
        links.new(ta.outputs[0], m_a.inputs[1])

        cur_rgb = m_rgb.outputs['Vector']
        cur_a = m_a.outputs[0]

    cloud_alpha = _new_math(nodes, 'MINIMUM', (3860, -1500), use_clamp=True)
    links.new(cur_a, cloud_alpha.inputs[0]); cloud_alpha.inputs[1].default_value = 1.0

    mix_c_screen = nodes.new('ShaderNodeMix'); mix_c_screen.location = (3860, -1200)
    cloud_screened = _link_mix_rgba(links, mix_c_screen, 'SCREEN', 1.0, cur_rgb, col_atmo.outputs[0], clamp_result=True)

    mix_c_cfac = nodes.new('ShaderNodeMix'); mix_c_cfac.location = (4040, -1200)
    cloud_rgb_final = _link_mix_rgba(
        links, mix_c_cfac, 'MIX', val_cloud_col_fac.outputs[0],
        cloud_screened, col_atmo.outputs[0], clamp_result=True
    )

    geom_sh = nodes.new('ShaderNodeNewGeometry'); geom_sh.location = (520, -2420)
    sh_dir_sum = _new_vmath(nodes, 'ADD', (680, -2420))
    links.new(geom_sh.outputs['Normal'], sh_dir_sum.inputs[0])
    links.new(sundir_grp.outputs['SunDir'], sh_dir_sum.inputs[1])
    sh_dir_n = _new_vmath(nodes, 'NORMALIZE', (820, -2420)); links.new(sh_dir_sum.outputs['Vector'], sh_dir_n.inputs[0])
    sep_sh_d = nodes.new('ShaderNodeSeparateXYZ'); sep_sh_d.location = (940, -2420); links.new(sh_dir_n.outputs['Vector'], sep_sh_d.inputs[0])
    comb_sh_d = nodes.new('ShaderNodeCombineXYZ'); comb_sh_d.location = (1060, -2420)
    links.new(sep_sh_d.outputs[0], comb_sh_d.inputs[0]); links.new(sep_sh_d.outputs[2], comb_sh_d.inputs[1])
    sh_uv_del = _new_vmath(nodes, 'MULTIPLY', (1180, -2420)); links.new(comb_sh_d.outputs[0], sh_uv_del.inputs[0]); sh_uv_del.inputs[1].default_value = (0.001, -0.001, 0.0)

    t_cloud_shad = _sample_tex_instance(nodes, t_cloudmap, "TEX_cloudmap_map_SHAD", loc=(1360, -2420))
    uv_c_shad = _new_vmath(nodes, 'ADD', (1200, -2420)); links.new(uv_ct1, uv_c_shad.inputs[0]); links.new(sh_uv_del.outputs['Vector'], uv_c_shad.inputs[1])
    links.new(uv_c_shad.outputs['Vector'], t_cloud_shad.inputs['Vector'])

    t_dense_shad = _sample_tex_instance(nodes, t_dense, "TEX_densecloudmap_map_SHAD", loc=(1360, -2580))
    uv_d_shad = _new_vmath(nodes, 'ADD', (1200, -2580)); links.new(uv_dt1.outputs['Vector'], uv_d_shad.inputs[0]); links.new(sh_uv_del.outputs['Vector'], uv_d_shad.inputs[1])
    links.new(uv_d_shad.outputs['Vector'], t_dense_shad.inputs['Vector'])

    sh_a1 = _new_math(nodes, 'MULTIPLY', (1640, -2420)); links.new(t_cloud_shad.outputs['Alpha'], sh_a1.inputs[0]); links.new(cloud_fac.outputs[0], sh_a1.inputs[1])
    sh_a2 = _new_math(nodes, 'MULTIPLY', (1640, -2580)); links.new(t_dense_shad.outputs['Alpha'], sh_a2.inputs[0]); links.new(dense_fac.outputs[0], sh_a2.inputs[1])
    sh_nb_a = _new_math(nodes, 'MAXIMUM', (1800, -2500)); links.new(sh_a1.outputs[0], sh_nb_a.inputs[0]); links.new(sh_a2.outputs[0], sh_nb_a.inputs[1])
    sh_nb_gt = _make_smoothstep(nodes, links, 0.22, 0.30, sh_nb_a.outputs[0], loc=(1960, -2500))
    sh_nb_str = _new_math(nodes, 'MULTIPLY', (2140, -2500)); links.new(sh_nb_gt, sh_nb_str.inputs[0]); links.new(sh_nb_a.outputs[0], sh_nb_str.inputs[1])

    ndotl_cl = _new_math(nodes, 'MAXIMUM', (3700, 260), use_clamp=True); links.new(ndotl, ndotl_cl.inputs[0]); ndotl_cl.inputs[1].default_value = 0.0
    mix_sh_ang = nodes.new('ShaderNodeMix'); mix_sh_ang.location = (3860, 260)
    sh_ang = _link_mix_float(links, mix_sh_ang, ndotl_cl.outputs[0], 1.0, 0.05)

    sh_self_gt = _make_smoothstep(nodes, links, 0.80, 0.88, cloud_alpha.outputs[0], loc=(3860, 120))
    sh_self_1 = _new_math(nodes, 'MULTIPLY', (4040, 120)); links.new(sh_self_gt, sh_self_1.inputs[0]); links.new(cloud_alpha.outputs[0], sh_self_1.inputs[1])
    sh_self_2 = _new_math(nodes, 'MULTIPLY', (4180, 120)); links.new(sh_self_1.outputs[0], sh_self_2.inputs[0]); sh_self_2.inputs[1].default_value = 0.65

    sh_off_2 = _new_math(nodes, 'MULTIPLY', (4040, 260)); links.new(sh_nb_str.outputs[0], sh_off_2.inputs[0]); sh_off_2.inputs[1].default_value = 0.75
    sh_tot_raw = _new_math(nodes, 'ADD', (4320, 200)); links.new(sh_self_2.outputs[0], sh_tot_raw.inputs[0]); links.new(sh_off_2.outputs[0], sh_tot_raw.inputs[1])
    sh_tot = _new_math(nodes, 'MULTIPLY', (4460, 200), use_clamp=True); links.new(sh_tot_raw.outputs[0], sh_tot.inputs[0]); links.new(sh_ang, sh_tot.inputs[1])
    cloud_shadow_col = _new_math(nodes, 'SUBTRACT', (4600, 200), use_clamp=True); cloud_shadow_col.inputs[0].default_value = 1.0; links.new(sh_tot.outputs[0], cloud_shadow_col.inputs[1])

    uv_norm = _make_uv_transform(nodes, links, u0.outputs[0], v0, 1.0, 1.0, val_diff_u.outputs[0], 0.0, loc=(0, -950))
    links.new(uv_norm, t_norm.inputs['Vector'])

    t_norm_det_o1 = _sample_tex_instance(nodes, t_norm_det, "TEX_normal_detail_map_OCT1", loc=(400, -1100))
    links.new(uv_det, t_norm_det_o1.inputs['Vector'])

    uv_ndet2 = _make_uv_transform(
        nodes, links, u0.outputs[0], v0,
        val_norm_det_u.outputs[0], val_norm_det_v.outputs[0],
        val_det_u.outputs[0], val_det_v.outputs[0], loc=(0, -1250)
    )
    links.new(uv_ndet2, t_norm_det.inputs['Vector'])

    bump_mask = _new_math(nodes, 'MULTIPLY', (680, -860), use_clamp=True)
    links.new(is_land.outputs[0], bump_mask.inputs[0])
    links.new(inv_ice.outputs[0], bump_mask.inputs[1])

    n_len = _new_vmath(nodes, 'LENGTH', (680, -960)); links.new(t_norm.outputs['Color'], n_len.inputs[0])
    n_act = _new_math(nodes, 'GREATER_THAN', (820, -960)); links.new(n_len.outputs['Value'], n_act.inputs[0]); n_act.inputs[1].default_value = 0.05
    n_s1 = _new_math(nodes, 'MULTIPLY', (960, -960)); links.new(val_norm_str.outputs[0], n_s1.inputs[0]); links.new(n_act.outputs[0], n_s1.inputs[1])
    n_eff = _new_math(nodes, 'MULTIPLY', (1100, -960)); links.new(n_s1.outputs[0], n_eff.inputs[0]); links.new(bump_mask.outputs[0], n_eff.inputs[1])
    nmap = nodes.new('ShaderNodeNormalMap'); nmap.location = (1260, -960)
    links.new(t_norm.outputs['Color'], nmap.inputs['Color']); links.new(n_eff.outputs[0], nmap.inputs['Strength'])

    nd_len = _new_vmath(nodes, 'LENGTH', (680, -1240)); links.new(t_norm_det.outputs['Color'], nd_len.inputs[0])
    nd_act = _new_math(nodes, 'GREATER_THAN', (820, -1240)); links.new(nd_len.outputs['Value'], nd_act.inputs[0]); nd_act.inputs[1].default_value = 0.05
    nd_base = _new_math(nodes, 'MULTIPLY', (960, -1240)); links.new(val_norm_det_str.outputs[0], nd_base.inputs[0]); links.new(nd_act.outputs[0], nd_base.inputs[1])
    nd_masked = _new_math(nodes, 'MULTIPLY', (1100, -1240)); links.new(nd_base.outputs[0], nd_masked.inputs[0]); links.new(bump_mask.outputs[0], nd_masked.inputs[1])

    nd_o1_str = _new_math(nodes, 'MULTIPLY', (1100, -1100)); links.new(nd_masked.outputs[0], nd_o1_str.inputs[0]); links.new(val_norm_str.outputs[0], nd_o1_str.inputs[1])
    nmap_o1 = nodes.new('ShaderNodeNormalMap'); nmap_o1.location = (1260, -1100)
    links.new(t_norm_det_o1.outputs['Color'], nmap_o1.inputs['Color']); links.new(nd_o1_str.outputs[0], nmap_o1.inputs['Strength'])

    nd_o2_str = _new_math(nodes, 'MULTIPLY', (1100, -1340)); links.new(nd_masked.outputs[0], nd_o2_str.inputs[0]); nd_o2_str.inputs[1].default_value = 0.75
    nmap_o2 = nodes.new('ShaderNodeNormalMap'); nmap_o2.location = (1260, -1300)
    links.new(t_norm_det.outputs['Color'], nmap_o2.inputs['Color']); links.new(nd_o2_str.outputs[0], nmap_o2.inputs['Strength'])

    geom_n = nodes.new('ShaderNodeNewGeometry'); geom_n.location = (1260, -1480)
    d1 = _new_vmath(nodes, 'SUBTRACT', (1460, -1100)); links.new(nmap_o1.outputs['Normal'], d1.inputs[0]); links.new(geom_n.outputs['Normal'], d1.inputs[1])
    d2 = _new_vmath(nodes, 'SUBTRACT', (1460, -1300)); links.new(nmap_o2.outputs['Normal'], d2.inputs[0]); links.new(geom_n.outputs['Normal'], d2.inputs[1])
    n_sum1 = _new_vmath(nodes, 'ADD', (1620, -1040)); links.new(nmap.outputs['Normal'], n_sum1.inputs[0]); links.new(d1.outputs['Vector'], n_sum1.inputs[1])
    n_sum2 = _new_vmath(nodes, 'ADD', (1760, -1140)); links.new(n_sum1.outputs['Vector'], n_sum2.inputs[0]); links.new(d2.outputs['Vector'], n_sum2.inputs[1])
    n_final = _new_vmath(nodes, 'NORMALIZE', (1920, -1140)); links.new(n_sum2.outputs['Vector'], n_final.inputs[0])

    mix_sm = nodes.new('ShaderNodeMix'); mix_sm.location = (4740, 740)
    sm_base = _link_mix_float(links, mix_sm, is_water.outputs[0], 0.1, 0.5)
    sm_val = _new_math(nodes, 'MULTIPLY', (4920, 740), use_clamp=True)
    links.new(sm_base, sm_val.inputs[0]); links.new(inv_ice.outputs[0], sm_val.inputs[1])

    glow_inv_ice = _new_vmath(nodes, 'SCALE', (4740, -320))
    links.new(glow_land.outputs['Vector'], glow_inv_ice.inputs[0])
    links.new(inv_ice.outputs[0], glow_inv_ice.inputs['Scale'])

    strauss_grp = nodes.new('ShaderNodeGroup')
    strauss_grp.node_tree = utils.get_or_create_planet_strauss_compositor_group()
    strauss_grp.name = "X4_Strauss_Compositor"
    strauss_grp.location = (5200, 220)
    links.new(cm_node.outputs['Color'], strauss_grp.inputs['OutputColor'])
    links.new(n_final.outputs['Vector'], strauss_grp.inputs['Normal'])
    links.new(sundir_grp.outputs['SunDir'], strauss_grp.inputs['SunDir'])
    links.new(sundir_grp.outputs['LightColor'], strauss_grp.inputs['LightColor'])
    links.new(sm_val.outputs[0], strauss_grp.inputs['Smoothness'])
    strauss_grp.inputs['Metalness'].default_value = 0.0
    links.new(val_aniso_x.outputs[0], strauss_grp.inputs['AnisoX'])
    links.new(val_aniso_y.outputs[0], strauss_grp.inputs['AnisoY'])
    links.new(atmo_col, strauss_grp.inputs['AtmoCol'])
    links.new(atmo_col_b, strauss_grp.inputs['AtmoColBlue'])
    links.new(val_density.outputs[0], strauss_grp.inputs['fDensity'])
    links.new(glow_inv_ice.outputs['Vector'], strauss_grp.inputs['NightGlow'])
    links.new(cloud_shadow_col.outputs[0], strauss_grp.inputs['CloudShadow'])
    links.new(cloud_rgb_final, strauss_grp.inputs['CloudRGB'])
    links.new(cloud_alpha.outputs[0], strauss_grp.inputs['CloudAlpha'])

    out_emit = nodes.new('ShaderNodeEmission'); out_emit.location = (5540, 220)
    links.new(strauss_grp.outputs['LinearColor'], out_emit.inputs['Color'])
    out_emit.inputs['Strength'].default_value = 1.0

    node_out = nodes.new('ShaderNodeOutputMaterial'); node_out.location = (5780, 220)
    links.new(out_emit.outputs['Emission'], node_out.inputs['Surface'])

    return mat
