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


def _make_blend_climate(nodes, links, a_sock, b_sock, loc=(0, 0)):
    ab_mul = _new_vmath(nodes, 'MULTIPLY', (loc[0], loc[1] + 80))
    links.new(a_sock, ab_mul.inputs[0]); links.new(b_sock, ab_mul.inputs[1])
    ab_add = _new_vmath(nodes, 'ADD', (loc[0], loc[1] - 40))
    links.new(a_sock, ab_add.inputs[0]); links.new(b_sock, ab_add.inputs[1])
    ab_q = _new_vmath(nodes, 'SCALE', (loc[0] + 140, loc[1] - 40))
    links.new(ab_add.outputs['Vector'], ab_q.inputs[0]); ab_q.inputs['Scale'].default_value = 0.25
    blended = _new_vmath(nodes, 'ADD', (loc[0] + 280, loc[1] + 40))
    links.new(ab_mul.outputs['Vector'], blended.inputs[0]); links.new(ab_q.outputs['Vector'], blended.inputs[1])

    sep_b = nodes.new('ShaderNodeSeparateColor'); sep_b.location = (loc[0], loc[1] - 180)
    links.new(b_sock, sep_b.inputs[0])
    gt_r = _new_math(nodes, 'GREATER_THAN', (loc[0] + 140, loc[1] - 140)); links.new(_get_sep_channel(sep_b, 'Red'), gt_r.inputs[0]); gt_r.inputs[1].default_value = 0.99
    gt_g = _new_math(nodes, 'GREATER_THAN', (loc[0] + 140, loc[1] - 200)); links.new(_get_sep_channel(sep_b, 'Green'), gt_g.inputs[0]); gt_g.inputs[1].default_value = 0.99
    gt_b = _new_math(nodes, 'GREATER_THAN', (loc[0] + 140, loc[1] - 260)); links.new(_get_sep_channel(sep_b, 'Blue'), gt_b.inputs[0]); gt_b.inputs[1].default_value = 0.99
    gt_rg = _new_math(nodes, 'MULTIPLY', (loc[0] + 280, loc[1] - 180)); links.new(gt_r.outputs[0], gt_rg.inputs[0]); links.new(gt_g.outputs[0], gt_rg.inputs[1])
    all_gt99 = _new_math(nodes, 'MULTIPLY', (loc[0] + 420, loc[1] - 200)); links.new(gt_rg.outputs[0], all_gt99.inputs[0]); links.new(gt_b.outputs[0], all_gt99.inputs[1])

    mix_out = nodes.new('ShaderNodeMix'); mix_out.location = (loc[0] + 560, loc[1])
    return _link_mix_rgba(links, mix_out, 'MIX', all_gt99.outputs[0], blended.outputs['Vector'], a_sock)


def _make_x4_blend_overlay(nodes, links, a_sock, b_sock, loc=(0, 0)):
    lum = _new_vmath(nodes, 'DOT_PRODUCT', (loc[0], loc[1] + 90))
    links.new(a_sock, lum.inputs[0]); lum.inputs[1].default_value = (0.299, 0.587, 0.114)
    lum_sub = _new_math(nodes, 'SUBTRACT', (loc[0] + 140, loc[1] + 90))
    links.new(lum.outputs['Value'], lum_sub.inputs[0]); lum_sub.inputs[1].default_value = 0.45
    l_fac = _new_math(nodes, 'MULTIPLY', (loc[0] + 280, loc[1] + 90), use_clamp=True)
    links.new(lum_sub.outputs[0], l_fac.inputs[0]); l_fac.inputs[1].default_value = 10.0

    ab = _new_vmath(nodes, 'MULTIPLY', (loc[0], loc[1])); links.new(a_sock, ab.inputs[0]); links.new(b_sock, ab.inputs[1])
    res1 = _new_vmath(nodes, 'SCALE', (loc[0] + 140, loc[1])); links.new(ab.outputs['Vector'], res1.inputs[0]); res1.inputs['Scale'].default_value = 2.0

    inv_a = _new_vmath(nodes, 'SUBTRACT', (loc[0], loc[1] - 90)); inv_a.inputs[0].default_value = (1.0, 1.0, 1.0); links.new(a_sock, inv_a.inputs[1])
    inv_b = _new_vmath(nodes, 'SUBTRACT', (loc[0], loc[1] - 170)); inv_b.inputs[0].default_value = (1.0, 1.0, 1.0); links.new(b_sock, inv_b.inputs[1])
    inv_ab = _new_vmath(nodes, 'MULTIPLY', (loc[0] + 140, loc[1] - 120)); links.new(inv_a.outputs['Vector'], inv_ab.inputs[0]); links.new(inv_b.outputs['Vector'], inv_ab.inputs[1])
    two_inv = _new_vmath(nodes, 'SCALE', (loc[0] + 280, loc[1] - 120)); links.new(inv_ab.outputs['Vector'], two_inv.inputs[0]); two_inv.inputs['Scale'].default_value = 2.0
    res2 = _new_vmath(nodes, 'SUBTRACT', (loc[0] + 420, loc[1] - 120)); res2.inputs[0].default_value = (1.0, 1.0, 1.0); links.new(two_inv.outputs['Vector'], res2.inputs[1])

    mix_ov = nodes.new('ShaderNodeMix'); mix_ov.location = (loc[0] + 580, loc[1])
    return _link_mix_rgba(links, mix_ov, 'MIX', l_fac.outputs[0], res1.outputs['Vector'], res2.outputs['Vector'], clamp_result=True)


def _blend_alpha_f_shared(nodes, links, rgb_a, a_a, rgb_b, a_b, loc_x, loc_y):
    inv_a = _new_math(nodes, 'SUBTRACT', (loc_x, loc_y - 100), use_clamp=True)
    inv_a.inputs[0].default_value = 1.0; links.new(a_a, inv_a.inputs[1])
    t_a = _new_vmath(nodes, 'SCALE', (loc_x + 140, loc_y)); links.new(rgb_a, t_a.inputs[0]); links.new(a_a, t_a.inputs['Scale'])
    t_b = _new_vmath(nodes, 'SCALE', (loc_x + 140, loc_y - 100)); links.new(rgb_b, t_b.inputs[0]); links.new(inv_a.outputs[0], t_b.inputs['Scale'])
    sum_rgb = _new_vmath(nodes, 'ADD', (loc_x + 300, loc_y - 40)); links.new(t_a.outputs['Vector'], sum_rgb.inputs[0]); links.new(t_b.outputs['Vector'], sum_rgb.inputs[1])
    sum_a = _new_math(nodes, 'ADD', (loc_x + 300, loc_y - 160), use_clamp=True); links.new(a_a, sum_a.inputs[0]); links.new(a_b, sum_a.inputs[1])
    return sum_rgb.outputs['Vector'], sum_a.outputs[0]


def build_earthlike_family_shader(
    mat, props, root_path, blend_mode="NONE",
    unpack_gz=False, keep_unpacked=True, shader_variant="p1_planet_earthlike_bor_mv", **kwargs
):
    if shader_variant == "p1_planet_earthlike_mv":
        return build_shader(
            mat, props, root_path, blend_mode=blend_mode,
            unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, **kwargs
        )

    mat.use_nodes = True
    mat["x4_shader"] = shader_variant
    mat["x4_blendmode"] = blend_mode or mat.get("x4_blendmode") or "NONE"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    mat.node_tree.animation_data_clear()
    nodes.clear()

    mat.blend_method = 'OPAQUE'
    if hasattr(mat, 'shadow_method'):
        mat.shadow_method = 'OPAQUE'

    is_moon = (shader_variant == "p1_planet_moon")
    is_xenon = (shader_variant == "p1_planet_xenon")
    is_mv_clouds = shader_variant in ("p1_planet_earthlike_mv", "p1_planet_earthlike_bor_mv", "p1_planet_earthlike_mv_un")
    is_bor_mv = (shader_variant == "p1_planet_earthlike_bor_mv")
    is_mv_un = (shader_variant == "p1_planet_earthlike_mv_un")

    def xf(names, default=0.0):
        return utils.get_float(props, names, default)

    def xc(names, default=(1.0, 1.0, 1.0, 1.0)):
        return utils.get_color(props, names, default)

    val_fam_marker = nodes.new('ShaderNodeValue'); val_fam_marker.name = "X4_Family_V4_Marker"; val_fam_marker.outputs[0].default_value = 1.0
    val_is_moon = nodes.new('ShaderNodeValue'); val_is_moon.name = "Is_Moon_Value"; val_is_moon.outputs[0].default_value = 1.0 if is_moon else 0.0
    val_is_xenon = nodes.new('ShaderNodeValue'); val_is_xenon.name = "Is_Xenon_Value"; val_is_xenon.outputs[0].default_value = 1.0 if is_xenon else 0.0
    val_mv_clouds = nodes.new('ShaderNodeValue'); val_mv_clouds.name = "MV_Clouds_Value"; val_mv_clouds.outputs[0].default_value = 1.0 if is_mv_clouds else 0.0
    val_is_bor = nodes.new('ShaderNodeValue'); val_is_bor.name = "Is_BorMV_Value"; val_is_bor.outputs[0].default_value = 1.0 if is_bor_mv else 0.0
    val_is_mvun = nodes.new('ShaderNodeValue'); val_is_mvun.name = "Is_MVUN_Value"; val_is_mvun.outputs[0].default_value = 1.0 if is_mv_un else 0.0

    col_plains = nodes.new('ShaderNodeRGB'); col_plains.name = "color_plains_RGB"; col_plains.outputs[0].default_value = xc('color_plains', (0.5, 0.0, 0.0, 1.0))
    col_water = nodes.new('ShaderNodeRGB'); col_water.name = "WaterColor_RGB"; col_water.outputs[0].default_value = xc('color_water', (0.5, 0.0, 0.0, 1.0))
    val_water = nodes.new('ShaderNodeValue'); val_water.name = "WaterLevel_Value"; val_water.outputs[0].default_value = xf('waterlevel', 0.15)
    val_polar_scale = nodes.new('ShaderNodeValue'); val_polar_scale.name = "PolarScale_Value"; val_polar_scale.outputs[0].default_value = xf('polarscale', 0.5)
    ice_default = 0.0 if is_moon else 1.0
    val_ice_col_scale = nodes.new('ShaderNodeValue'); val_ice_col_scale.name = "IceColScale_Value"; val_ice_col_scale.outputs[0].default_value = xf(['icecolscale', 'polarstr'], ice_default)

    val_is_lava = nodes.new('ShaderNodeValue'); val_is_lava.name = "is_lava_Value"; val_is_lava.outputs[0].default_value = xf('is_lava', 0.0)
    val_lavalevel = nodes.new('ShaderNodeValue'); val_lavalevel.name = "lavalevel_Value"; val_lavalevel.outputs[0].default_value = xf('lavalevel', 0.0)
    val_water_str = nodes.new('ShaderNodeValue'); val_water_str.name = "waterStr_Value"; val_water_str.outputs[0].default_value = xf('waterstr', 1.0)
    val_water_til_u = nodes.new('ShaderNodeValue'); val_water_til_u.name = "water_tiling_Value"; val_water_til_u.outputs[0].default_value = xf('water_tiling', 1.0)
    val_water_til_v = nodes.new('ShaderNodeValue'); val_water_til_v.name = "water_tiling_v_Value"; val_water_til_v.outputs[0].default_value = xf('water_tiling_v', 1.0)

    val_diff_str = nodes.new('ShaderNodeValue'); val_diff_str.name = "diffuseStr_Value"; val_diff_str.outputs[0].default_value = xf('diffusestr', 1.0)
    val_det_str = nodes.new('ShaderNodeValue'); val_det_str.name = "diffuse_detailStr_Value"; val_det_str.outputs[0].default_value = xf('diffuse_detailstr', 1.0)
    val_diff_u = nodes.new('ShaderNodeValue'); val_diff_u.name = "DiffOffsetU_Value"; val_diff_u.outputs[0].default_value = xf('diffoffsetu', 0.0)
    val_det_til_u = nodes.new('ShaderNodeValue'); val_det_til_u.name = "diffuse_detail_tiling_Value"; val_det_til_u.outputs[0].default_value = xf('diffuse_detail_tiling', 3.0)
    val_det_til_v = nodes.new('ShaderNodeValue'); val_det_til_v.name = "diffuse_detail_tiling_v_Value"; val_det_til_v.outputs[0].default_value = xf('diffuse_detail_tiling_v', 3.0)
    val_det_u = nodes.new('ShaderNodeValue'); val_det_u.name = "DiffDetailOffsetU_Value"; val_det_u.outputs[0].default_value = xf('diffdetailoffsetu', 0.0)
    val_det_v = nodes.new('ShaderNodeValue'); val_det_v.name = "DiffDetailOffsetV_Value"; val_det_v.outputs[0].default_value = xf('diffdetailoffsetv', 0.0)

    val_height_str = nodes.new('ShaderNodeValue'); val_height_str.name = "color_heightstr_Value"; val_height_str.outputs[0].default_value = xf('color_heightstr', 1.0)
    val_climate_str = nodes.new('ShaderNodeValue'); val_climate_str.name = "color_climatestr_Value"; val_climate_str.outputs[0].default_value = xf('color_climatestr', 1.0)

    val_norm_str = nodes.new('ShaderNodeValue'); val_norm_str.name = "NormalStr_Value"; val_norm_str.outputs[0].default_value = xf('normalstr', 1.0)
    val_norm_det_str = nodes.new('ShaderNodeValue'); val_norm_det_str.name = "NormalDetailStr_Value"; val_norm_det_str.outputs[0].default_value = xf('normal_detailstr', 1.0)
    val_norm_det_u = nodes.new('ShaderNodeValue'); val_norm_det_u.name = "NormalDetailTilingU_Value"; val_norm_det_u.outputs[0].default_value = xf('normal_detail_tiling', 3.0)
    val_norm_det_v = nodes.new('ShaderNodeValue'); val_norm_det_v.name = "NormalDetailTilingV_Value"; val_norm_det_v.outputs[0].default_value = xf('normal_detail_tiling_v', 3.0)
    val_aniso_x = nodes.new('ShaderNodeValue'); val_aniso_x.name = "AnisoX_Value"; val_aniso_x.outputs[0].default_value = xf('anisox', 1.0)
    val_aniso_y = nodes.new('ShaderNodeValue'); val_aniso_y.name = "AnisoY_Value"; val_aniso_y.outputs[0].default_value = xf('anisoy', 1.0)

    val_hue = nodes.new('ShaderNodeValue'); val_hue.name = "base_hue_Value"; val_hue.outputs[0].default_value = xf('base_hue_shift', 0.0)
    val_sat = nodes.new('ShaderNodeValue'); val_sat.name = "base_sat_Value"; val_sat.outputs[0].default_value = xf('base_saturation_shift', 1.0)
    val_val = nodes.new('ShaderNodeValue'); val_val.name = "base_val_Value"; val_val.outputs[0].default_value = xf('base_brightness_shift', 1.0)
    val_contrast = nodes.new('ShaderNodeValue'); val_contrast.name = "base_contrast_Value"; val_contrast.outputs[0].default_value = xf('base_contrast_shift', 1.0)

    val_city_lvl = nodes.new('ShaderNodeValue'); val_city_lvl.name = "citylevel_Value"; val_city_lvl.outputs[0].default_value = xf('citylevel', 0.15)
    val_city_str = nodes.new('ShaderNodeValue'); val_city_str.name = "citymapStr_Value"; val_city_str.outputs[0].default_value = xf('citymapstr', 1.0)
    val_city_u = nodes.new('ShaderNodeValue'); val_city_u.name = "citymap_tiling_Value"; val_city_u.outputs[0].default_value = xf('citymap_tiling', 1.0)
    val_city_v = nodes.new('ShaderNodeValue'); val_city_v.name = "citymap_tiling_v_Value"; val_city_v.outputs[0].default_value = xf('citymap_tiling_v', 1.0)
    val_glow_str = nodes.new('ShaderNodeValue'); val_glow_str.name = "color_glowStr_Value"; val_glow_str.outputs[0].default_value = xf('color_glowstr', 1.0)

    col_atmo = nodes.new('ShaderNodeRGB'); col_atmo.name = "ColorAtmo_RGB"; col_atmo.outputs[0].default_value = xc('color_atmo', (0.0, 0.0, 0.0, 1.0))
    val_atmo_a = nodes.new('ShaderNodeValue'); val_atmo_a.name = "ColorAtmo_Alpha_Value"; val_atmo_a.outputs[0].default_value = xc('color_atmo', (0.0, 0.0, 0.0, 1.0))[3]

    val_cloud_cutoff = nodes.new('ShaderNodeValue'); val_cloud_cutoff.name = "cloudCutOff_Value"; val_cloud_cutoff.outputs[0].default_value = xf('cloudcutoff', 0.2)
    val_dense_cutoff = nodes.new('ShaderNodeValue'); val_dense_cutoff.name = "denseCutOff_Value"; val_dense_cutoff.outputs[0].default_value = xf('densecutoff', 0.5)
    val_cloud_speed = nodes.new('ShaderNodeValue'); val_cloud_speed.name = "cloud_speed_Value"; val_cloud_speed.outputs[0].default_value = xf('cloud_speed', 0.0012)
    val_cloud_mask_str = nodes.new('ShaderNodeValue'); val_cloud_mask_str.name = "CloudsMaskStr_Value"; val_cloud_mask_str.outputs[0].default_value = xf('clouds_maskstr', 1.0)
    val_cloud_str = nodes.new('ShaderNodeValue'); val_cloud_str.name = "cloudmapStr_Value"; val_cloud_str.outputs[0].default_value = xf('cloudmapstr', 1.0 if is_mv_clouds else 1.3)
    val_cloud_det_str = nodes.new('ShaderNodeValue'); val_cloud_det_str.name = "CloudsDetailStr_Value"; val_cloud_det_str.outputs[0].default_value = xf('clouds_detail_maskstr', 1.3)
    val_cloud_det_u = nodes.new('ShaderNodeValue'); val_cloud_det_u.name = "CloudsDetailTilingU_Value"; val_cloud_det_u.outputs[0].default_value = xf('clouds_detail_mask_tiling', 3.0)
    val_cloud_det_v = nodes.new('ShaderNodeValue'); val_cloud_det_v.name = "CloudsDetailTilingV_Value"; val_cloud_det_v.outputs[0].default_value = xf('clouds_detail_mask_tiling_v', 3.0)
    val_cloud_col_fac = nodes.new('ShaderNodeValue'); val_cloud_col_fac.name = "cloud_colorfactor_Value"; val_cloud_col_fac.outputs[0].default_value = xf('cloud_colorfactor', 0.0)
    val_cloud_off_u = nodes.new('ShaderNodeValue'); val_cloud_off_u.name = "CloudsDiffOffsetU_Value"; val_cloud_off_u.outputs[0].default_value = xf('cloudsdiffoffsetu', 0.0)
    val_cloud_det_off_u = nodes.new('ShaderNodeValue'); val_cloud_det_off_u.name = "CloudsDetailOffsetU_Value"; val_cloud_det_off_u.outputs[0].default_value = xf('cloudsdiffdetailoffsetu', 0.0)
    val_cloud_det_off_v = nodes.new('ShaderNodeValue'); val_cloud_det_off_v.name = "CloudsDetailOffsetV_Value"; val_cloud_det_off_v.outputs[0].default_value = xf('cloudsdiffdetailoffsetv', 0.0)

    val_uvoff_str = nodes.new('ShaderNodeValue'); val_uvoff_str.name = "uvoffsetStr_Value"; val_uvoff_str.outputs[0].default_value = xf('uvoffsetstr', 1.0)
    val_uvoff_til_u = nodes.new('ShaderNodeValue'); val_uvoff_til_u.name = "uvoffset_tiling_Value"; val_uvoff_til_u.outputs[0].default_value = xf('uvoffset_tiling', 1.0)
    val_uvoff_til_v = nodes.new('ShaderNodeValue'); val_uvoff_til_v.name = "uvoffset_tiling_v_Value"; val_uvoff_til_v.outputs[0].default_value = xf('uvoffset_tiling_v', 1.0)
    val_blur = nodes.new('ShaderNodeValue'); val_blur.name = "Blur_Value"; val_blur.outputs[0].default_value = xf('blur', 0.0)
    val_moisture_str = nodes.new('ShaderNodeValue'); val_moisture_str.name = "moistureStr_Value"; val_moisture_str.outputs[0].default_value = xf('moisturestr', 1.0)
    val_moisture_til_u = nodes.new('ShaderNodeValue'); val_moisture_til_u.name = "moisture_tiling_Value"; val_moisture_til_u.outputs[0].default_value = xf('moisture_tiling', 1.0)
    val_moisture_til_v = nodes.new('ShaderNodeValue'); val_moisture_til_v.name = "moisture_tiling_v_Value"; val_moisture_til_v.outputs[0].default_value = xf('moisture_tiling_v', 1.0)
    val_cloudiness = nodes.new('ShaderNodeValue'); val_cloudiness.name = "Cloudiness_Value"; val_cloudiness.outputs[0].default_value = xf('cloudiness', 0.5)

    val_density = nodes.new('ShaderNodeValue'); val_density.name = "fDensity_Value"; val_density.outputs[0].default_value = xf('fdensity', 1.0)
    val_esun = nodes.new('ShaderNodeValue'); val_esun.name = "m_ESun_Value"; val_esun.outputs[0].default_value = xf('m_esun', 2.0)
    val_kr = nodes.new('ShaderNodeValue'); val_kr.name = "m_Kr_Value"; val_kr.outputs[0].default_value = xf('m_kr', 0.0025)
    val_km = nodes.new('ShaderNodeValue'); val_km.name = "m_Km_Value"; val_km.outputs[0].default_value = xf('m_km', 0.0010)
    val_scale_depth = nodes.new('ShaderNodeValue'); val_scale_depth.name = "fScaleDepth_Value"; val_scale_depth.outputs[0].default_value = xf('fscaledepth', 0.25)
    val_inner_rad = nodes.new('ShaderNodeValue'); val_inner_rad.name = "fInnerRadius_Value"; val_inner_rad.outputs[0].default_value = xf('finnerradius', 1000.0)
    val_outer_rad = nodes.new('ShaderNodeValue'); val_outer_rad.name = "fOuterRadius_Value"; val_outer_rad.outputs[0].default_value = xf('fouterradius', 1025.0)
    val_wave_r = nodes.new('ShaderNodeValue'); val_wave_r.name = "wavelength_red_Value"; val_wave_r.outputs[0].default_value = xf('wavelength_red', 0.65)
    val_wave_g = nodes.new('ShaderNodeValue'); val_wave_g.name = "wavelength_green_Value"; val_wave_g.outputs[0].default_value = xf('wavelength_green', 0.57)
    val_wave_b = nodes.new('ShaderNodeValue'); val_wave_b.name = "wavelength_blue_Value"; val_wave_b.outputs[0].default_value = xf('wavelength_blue', 0.475)
    val_rim_sharp = nodes.new('ShaderNodeValue'); val_rim_sharp.name = "Rim_Sharpness"; val_rim_sharp.outputs[0].default_value = 3.5

    ui_nodes = [
        val_fam_marker, val_is_moon, val_is_xenon, val_mv_clouds, val_is_bor, val_is_mvun,
        col_plains, col_water, val_water, val_polar_scale, val_ice_col_scale,
        val_is_lava, val_lavalevel, val_water_str, val_water_til_u, val_water_til_v,
        val_diff_str, val_det_str, val_diff_u, val_det_til_u, val_det_til_v, val_det_u, val_det_v,
        val_height_str, val_climate_str,
        val_norm_str, val_norm_det_str, val_norm_det_u, val_norm_det_v, val_aniso_x, val_aniso_y,
        val_hue, val_sat, val_val, val_contrast,
        val_city_lvl, val_city_str, val_city_u, val_city_v, val_glow_str,
        col_atmo, val_atmo_a,
        val_cloud_cutoff, val_dense_cutoff, val_cloud_speed, val_cloud_mask_str, val_cloud_str,
        val_cloud_det_str, val_cloud_det_u, val_cloud_det_v, val_cloud_col_fac,
        val_cloud_off_u, val_cloud_det_off_u, val_cloud_det_off_v,
        val_uvoff_str, val_uvoff_til_u, val_uvoff_til_v, val_blur,
        val_moisture_str, val_moisture_til_u, val_moisture_til_v, val_cloudiness,
        val_density, val_esun, val_kr, val_km, val_scale_depth, val_inner_rad, val_outer_rad,
        val_wave_r, val_wave_g, val_wave_b, val_rim_sharp,
    ]
    for i, n in enumerate(ui_nodes):
        n.location = (-2500, 1800 - (i * 40))

    time_node = nodes.new('ShaderNodeValue')
    time_node.name = "Time_Frame"
    time_node.label = "Time (Frame)"
    time_node.location = (-2500, 1900)
    time_node.outputs[0].default_value = 0.0

    t_diff = _make_tex_placeholder(nodes, props, root_path, "diffuse_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(-1200, 900))
    t_det = _make_tex_placeholder(nodes, props, root_path, "diffuse_detail_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(-1200, 500))
    t_polar = _make_tex_placeholder(nodes, props, root_path, "polar_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(-1200, 100))
    t_height = _make_tex_placeholder(nodes, props, root_path, "color_height_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(0, 800))
    t_height.extension = 'EXTEND'
    t_climate = _make_tex_placeholder(nodes, props, root_path, "color_climate_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(0, 450))
    t_climate.extension = 'REPEAT'
    t_water = _make_tex_placeholder(nodes, props, root_path, "water_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(0, 1100))
    t_city = _make_tex_placeholder(nodes, props, root_path, "citymap_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(400, -100))
    t_glow = _make_tex_placeholder(nodes, props, root_path, "color_glow_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(400, -450))
    t_norm = _make_tex_placeholder(nodes, props, root_path, "normal_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(400, -850))
    t_norm_det = _make_tex_placeholder(nodes, props, root_path, "normal_detail_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(400, -1150))
    for _tn in (t_norm, t_norm_det):
        if _tn.image and not _tn.image.packed_file and (_tn.image.filepath or "").lower().endswith(".dds"):
            try:
                _tn.image.pack()
            except Exception:
                pass

    t_uvoff = _make_tex_placeholder(nodes, props, root_path, "uvoffset_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(-600, -900))
    t_moist = _make_tex_placeholder(nodes, props, root_path, "moisture_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(-600, -1200))
    t_cloudmap = _make_tex_placeholder(nodes, props, root_path, "cloudmap_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(1200, -900))
    t_cmask = _make_tex_placeholder(nodes, props, root_path, "clouds_mask_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(1200, -1250))
    t_cdet = _make_tex_placeholder(nodes, props, root_path, "clouds_detail_mask_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(1200, -1550))
    t_dense = _make_tex_placeholder(nodes, props, root_path, "densecloudmap_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(1200, -1850))

    has_flags = {
        "Has_Diff_Value": t_diff,
        "Has_DiffDetail_Value": t_det,
        "Has_Polar_Value": t_polar,
        "Has_Height_Value": t_height,
        "Has_Climate_Value": t_climate,
        "Has_Water_Value": t_water,
        "Has_City_Value": t_city,
        "Has_Glow_Value": t_glow,
        "Has_UvOffset_Value": t_uvoff,
        "Has_Moisture_Value": t_moist,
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
        fn.location = (-2500, -1200 - idx * 38)
        flag_nodes[fname] = fn

    uv_node = nodes.new('ShaderNodeTexCoord')
    uv_node.location = (-2100, 600)
    raw_uv = uv_node.outputs['UV']

    sep_uv = nodes.new('ShaderNodeSeparateXYZ')
    sep_uv.location = (-1900, 600)
    links.new(raw_uv, sep_uv.inputs[0])
    u_raw = sep_uv.outputs[0]
    v_raw = sep_uv.outputs[1]

    if utils.mat_has_uv_layer(mat, "uv2"):
        uv2_node = nodes.new('ShaderNodeUVMap')
        uv2_node.uv_map = "uv2"
        uv2_node.location = (-2100, -900)
        uv1_raw = uv2_node.outputs['UV']
    else:
        uv1_raw = raw_uv

    sep_uv1 = nodes.new('ShaderNodeSeparateXYZ')
    sep_uv1.location = (-1900, -900)
    links.new(uv1_raw, sep_uv1.inputs[0])
    u1_raw = sep_uv1.outputs[0]
    v1_raw = sep_uv1.outputs[1]

    if utils.mat_has_vcol_layer(mat, "col"):
        attr_col = nodes.new('ShaderNodeAttribute')
        attr_col.attribute_name = "col"
        attr_col.location = (-2100, 200)
        sep_vcol = nodes.new('ShaderNodeSeparateColor')
        sep_vcol.location = (-1900, 200)
        links.new(attr_col.outputs['Color'], sep_vcol.inputs[0])
        vcol_r = _get_sep_channel(sep_vcol, 'Red')
    else:
        vcol_fallback = nodes.new('ShaderNodeValue')
        vcol_fallback.name = "VCol_Fallback"
        vcol_fallback.outputs[0].default_value = 1.0
        vcol_fallback.location = (-1900, 200)
        vcol_r = vcol_fallback.outputs[0]

    uv_diff = _make_uv_transform(nodes, links, u_raw, v_raw, 1.0, 1.0, val_diff_u.outputs[0], 0.0, loc=(-1600, 900))
    links.new(uv_diff, t_diff.inputs['Vector'])

    diff_scaled = _new_vmath(nodes, 'SCALE', (-900, 900))
    links.new(t_diff.outputs['Color'], diff_scaled.inputs[0])
    links.new(val_diff_str.outputs[0], diff_scaled.inputs['Scale'])

    mix_has_diff = nodes.new('ShaderNodeMix')
    mix_has_diff.location = (-740, 900)
    base_diff_vec = _link_mix_rgba(
        links, mix_has_diff, 'MIX', flag_nodes["Has_Diff_Value"].outputs[0],
        (0.5, 0.5, 0.5, 1.0), diff_scaled.outputs['Vector']
    )

    uv_det = _make_uv_transform(
        nodes, links, u_raw, v_raw,
        val_det_til_u.outputs[0], val_det_til_v.outputs[0],
        val_det_u.outputs[0], val_det_v.outputs[0],
        loc=(-1600, 500)
    )
    links.new(uv_det, t_det.inputs['Vector'])

    eff_det_str = _new_math(nodes, 'MULTIPLY', (-1400, 340))
    links.new(val_det_str.outputs[0], eff_det_str.inputs[0])
    links.new(vcol_r, eff_det_str.inputs[1])

    det_scaled = _new_vmath(nodes, 'SCALE', (-900, 500))
    links.new(t_det.outputs['Color'], det_scaled.inputs[0])
    links.new(eff_det_str.outputs[0], det_scaled.inputs['Scale'])

    det_sum_str = _new_math(nodes, 'ADD', (-900, 340))
    links.new(val_diff_str.outputs[0], det_sum_str.inputs[0])
    links.new(eff_det_str.outputs[0], det_sum_str.inputs[1])

    det_sum_safe = _new_math(nodes, 'MAXIMUM', (-740, 340))
    links.new(det_sum_str.outputs[0], det_sum_safe.inputs[0])
    det_sum_safe.inputs[1].default_value = 0.0001

    det_add_col = _new_vmath(nodes, 'ADD', (-740, 520))
    links.new(base_diff_vec, det_add_col.inputs[0])
    links.new(det_scaled.outputs['Vector'], det_add_col.inputs[1])

    det_inv_str = _new_math(nodes, 'DIVIDE', (-580, 340))
    det_inv_str.inputs[0].default_value = 1.0
    links.new(det_sum_safe.outputs[0], det_inv_str.inputs[1])

    det_combined = _new_vmath(nodes, 'SCALE', (-580, 520))
    links.new(det_add_col.outputs['Vector'], det_combined.inputs[0])
    links.new(det_inv_str.outputs[0], det_combined.inputs['Scale'])

    mix_use_det = nodes.new('ShaderNodeMix')
    mix_use_det.location = (-400, 700)
    diff_with_det = _link_mix_rgba(
        links, mix_use_det, 'MIX', flag_nodes["Has_DiffDetail_Value"].outputs[0],
        base_diff_vec, det_combined.outputs['Vector']
    )

    sat_min = _new_vmath(nodes, 'MAXIMUM', (-240, 700))
    links.new(diff_with_det, sat_min.inputs[0])
    sat_min.inputs[1].default_value = (0.0, 0.0, 0.0)
    sat_max = _new_vmath(nodes, 'MINIMUM', (-100, 700))
    links.new(sat_min.outputs['Vector'], sat_max.inputs[0])
    sat_max.inputs[1].default_value = (1.0, 1.0, 1.0)
    color_base_diff = sat_max.outputs['Vector']

    sep_diff = nodes.new('ShaderNodeSeparateColor')
    sep_diff.location = (60, 700)
    links.new(color_base_diff, sep_diff.inputs[0])
    diff_r = _get_sep_channel(sep_diff, 'Red')
    diff_g = _get_sep_channel(sep_diff, 'Green')
    diff_b = _get_sep_channel(sep_diff, 'Blue')

    mix_h_src = nodes.new('ShaderNodeMix')
    mix_h_src.location = (220, 620)
    height_val = _link_mix_float(links, mix_h_src, val_is_mvun.outputs[0], diff_r, t_diff.outputs['Alpha'])

    links.new(raw_uv, t_polar.inputs['Vector'])

    polar_a_pow = _new_math(nodes, 'POWER', (-900, 60), use_clamp=True)
    links.new(t_polar.outputs['Alpha'], polar_a_pow.inputs[0])
    polar_a_pow.inputs[1].default_value = 2.2

    mix_polar_a = nodes.new('ShaderNodeMix')
    mix_polar_a.location = (-740, 60)
    polar_a_eff = _link_mix_float(links, mix_polar_a, val_is_mvun.outputs[0], t_polar.outputs['Alpha'], polar_a_pow.outputs[0])

    ps_sign = _new_math(nodes, 'SIGN', (-900, -80))
    links.new(val_polar_scale.outputs[0], ps_sign.inputs[0])

    h_p_mvun = _new_math(nodes, 'MULTIPLY', (-740, -60))
    links.new(height_val, h_p_mvun.inputs[0])
    h_p_mvun.inputs[1].default_value = 0.5

    r_plus_02 = _new_math(nodes, 'ADD', (-900, -180))
    links.new(diff_r, r_plus_02.inputs[0])
    r_plus_02.inputs[1].default_value = 0.2
    h_p_std = _new_math(nodes, 'MULTIPLY', (-740, -180))
    links.new(r_plus_02.outputs[0], h_p_std.inputs[0])
    h_p_std.inputs[1].default_value = 0.2

    mix_p_bias = nodes.new('ShaderNodeMix')
    mix_p_bias.location = (-580, -120)
    p_bias_raw = _link_mix_float(links, mix_p_bias, val_is_mvun.outputs[0], h_p_std.outputs[0], h_p_mvun.outputs[0])

    p_bias = _new_math(nodes, 'MULTIPLY', (-420, -120))
    links.new(p_bias_raw, p_bias.inputs[0])
    links.new(ps_sign.outputs[0], p_bias.inputs[1])

    polar_metric = _new_math(nodes, 'ADD', (-420, 40))
    links.new(polar_a_eff, polar_metric.inputs[0])
    links.new(p_bias.outputs[0], polar_metric.inputs[1])

    ps_edge0 = _new_math(nodes, 'SUBTRACT', (-580, 140))
    links.new(val_polar_scale.outputs[0], ps_edge0.inputs[0])
    ps_edge0.inputs[1].default_value = 0.01

    ice_smooth = _make_smoothstep(nodes, links, ps_edge0.outputs[0], val_polar_scale.outputs[0], polar_metric.outputs[0], loc=(-240, 40))

    ps_lt1 = _new_math(nodes, 'LESS_THAN', (-420, 220))
    links.new(val_polar_scale.outputs[0], ps_lt1.inputs[0])
    ps_lt1.inputs[1].default_value = 0.9999

    ice_base = _new_math(nodes, 'MULTIPLY', (-80, 100), use_clamp=True)
    links.new(ice_smooth, ice_base.inputs[0])
    links.new(ps_lt1.outputs[0], ice_base.inputs[1])

    ice_base_has = _new_math(nodes, 'MULTIPLY', (60, 100), use_clamp=True)
    links.new(ice_base.outputs[0], ice_base_has.inputs[0])
    links.new(flag_nodes["Has_Polar_Value"].outputs[0], ice_base_has.inputs[1])

    is_under = _new_math(nodes, 'LESS_THAN', (420, 700))
    links.new(height_val, is_under.inputs[0])
    links.new(val_water.outputs[0], is_under.inputs[1])

    is_land = _new_math(nodes, 'SUBTRACT', (560, 700), use_clamp=True)
    is_land.inputs[0].default_value = 1.0
    links.new(is_under.outputs[0], is_land.inputs[1])

    mtn_snow_raw = _make_smoothstep(nodes, links, 0.8, 0.99, height_val, loc=(-80, -40))
    mtn_snow_mvun = _new_math(nodes, 'MULTIPLY', (60, -40))
    links.new(mtn_snow_raw, mtn_snow_mvun.inputs[0])
    links.new(val_is_mvun.outputs[0], mtn_snow_mvun.inputs[1])

    mtn_snow_land = _new_math(nodes, 'MULTIPLY', (200, -40))
    links.new(mtn_snow_mvun.outputs[0], mtn_snow_land.inputs[0])
    links.new(is_land.outputs[0], mtn_snow_land.inputs[1])

    mtn_snow_has = _new_math(nodes, 'MULTIPLY', (340, -40))
    links.new(mtn_snow_land.outputs[0], mtn_snow_has.inputs[0])
    links.new(flag_nodes["Has_Polar_Value"].outputs[0], mtn_snow_has.inputs[1])

    ice_factor = _new_math(nodes, 'ADD', (480, 40), use_clamp=True)
    links.new(ice_base_has.outputs[0], ice_factor.inputs[0])
    links.new(mtn_snow_has.outputs[0], ice_factor.inputs[1])

    is_lava_ge1 = _new_math(nodes, 'GREATER_THAN', (340, -160))
    links.new(val_is_lava.outputs[0], is_lava_ge1.inputs[0])
    is_lava_ge1.inputs[1].default_value = 0.9999
    lava_no_ice = _new_math(nodes, 'MULTIPLY', (480, -160))
    links.new(is_lava_ge1.outputs[0], lava_no_ice.inputs[0])
    links.new(val_is_mvun.outputs[0], lava_no_ice.inputs[1])
    allow_ice = _new_math(nodes, 'SUBTRACT', (620, -160), use_clamp=True)
    allow_ice.inputs[0].default_value = 1.0
    links.new(lava_no_ice.outputs[0], allow_ice.inputs[1])

    eff_ice_factor = _new_math(nodes, 'MULTIPLY', (660, 40), use_clamp=True)
    links.new(ice_factor.outputs[0], eff_ice_factor.inputs[0])
    links.new(allow_ice.outputs[0], eff_ice_factor.inputs[1])

    inv_ice = _new_math(nodes, 'SUBTRACT', (800, 40), use_clamp=True)
    inv_ice.inputs[0].default_value = 1.0
    links.new(eff_ice_factor.outputs[0], inv_ice.inputs[1])

    inv_ics = _new_math(nodes, 'SUBTRACT', (-80, 300), use_clamp=True)
    inv_ics.inputs[0].default_value = 1.0
    links.new(val_ice_col_scale.outputs[0], inv_ics.inputs[1])
    moon_plains_w = _new_math(nodes, 'MULTIPLY', (60, 300))
    links.new(inv_ics.outputs[0], moon_plains_w.inputs[0])
    moon_plains_w.inputs[1].default_value = 0.5

    moon_polar_a = _new_vmath(nodes, 'SCALE', (200, 380))
    links.new(t_polar.outputs['Color'], moon_polar_a.inputs[0])
    links.new(val_ice_col_scale.outputs[0], moon_polar_a.inputs['Scale'])

    moon_polar_b = _new_vmath(nodes, 'SCALE', (200, 260))
    links.new(col_plains.outputs[0], moon_polar_b.inputs[0])
    links.new(moon_plains_w.outputs[0], moon_polar_b.inputs['Scale'])

    moon_polar_tint = _new_vmath(nodes, 'ADD', (360, 320))
    links.new(moon_polar_a.outputs['Vector'], moon_polar_tint.inputs[0])
    links.new(moon_polar_b.outputs['Vector'], moon_polar_tint.inputs[1])

    mix_polar_tint = nodes.new('ShaderNodeMix')
    mix_polar_tint.location = (540, 280)
    polar_base_tint = _link_mix_rgba(
        links, mix_polar_tint, 'MIX', val_is_moon.outputs[0],
        t_polar.outputs['Color'], moon_polar_tint.outputs['Vector']
    )

    polar_scale_15 = _new_math(nodes, 'MULTIPLY', (720, 200))
    links.new(eff_ice_factor.outputs[0], polar_scale_15.inputs[0])
    polar_scale_15.inputs[1].default_value = 1.5

    polar_term = _new_vmath(nodes, 'SCALE', (880, 260))
    links.new(polar_base_tint, polar_term.inputs[0])
    links.new(polar_scale_15.outputs[0], polar_term.inputs['Scale'])

    uv_water = _make_uv_transform(
        nodes, links, u_raw, v_raw,
        val_water_til_u.outputs[0], val_water_til_v.outputs[0],
        0.0, 0.0, loc=(-300, 1100)
    )
    links.new(uv_water, t_water.inputs['Vector'])

    lava_tex_half = _new_vmath(nodes, 'SCALE', (200, 1100))
    links.new(t_water.outputs['Color'], lava_tex_half.inputs[0])
    lava_tex_half.inputs['Scale'].default_value = 0.5

    lava_e0 = _new_math(nodes, 'SUBTRACT', (0, 1260))
    links.new(val_lavalevel.outputs[0], lava_e0.inputs[0])
    lava_e0.inputs[1].default_value = 0.1
    lava_rim_sm = _make_smoothstep(nodes, links, lava_e0.outputs[0], val_lavalevel.outputs[0], height_val, loc=(160, 1260))
    lava_rim_pow = _new_math(nodes, 'POWER', (320, 1260))
    links.new(lava_rim_sm, lava_rim_pow.inputs[0])
    lava_rim_pow.inputs[1].default_value = 2.5
    lava_rim_tint = _new_vmath(nodes, 'SCALE', (460, 1260))
    lava_rim_tint.inputs[0].default_value = (0.06255, 0.1255, 0.05)
    links.new(lava_rim_pow.outputs[0], lava_rim_tint.inputs['Scale'])

    lava_tex_col = _new_vmath(nodes, 'ADD', (620, 1140))
    links.new(lava_tex_half.outputs['Vector'], lava_tex_col.inputs[0])
    links.new(lava_rim_tint.outputs['Vector'], lava_tex_col.inputs[1])

    is_lava_pos = _new_math(nodes, 'GREATER_THAN', (200, 960))
    links.new(val_is_lava.outputs[0], is_lava_pos.inputs[0])
    is_lava_pos.inputs[1].default_value = 0.0

    use_water_tex_l = _new_math(nodes, 'MULTIPLY', (400, 960))
    links.new(flag_nodes["Has_Water_Value"].outputs[0], use_water_tex_l.inputs[0])
    links.new(is_lava_pos.outputs[0], use_water_tex_l.inputs[1])
    use_water_tex_mvun = _new_math(nodes, 'MULTIPLY', (560, 960))
    links.new(use_water_tex_l.outputs[0], use_water_tex_mvun.inputs[0])
    links.new(val_is_mvun.outputs[0], use_water_tex_mvun.inputs[1])

    mix_wc = nodes.new('ShaderNodeMix')
    mix_wc.location = (780, 1040)
    eff_water_col = _link_mix_rgba(
        links, mix_wc, 'MIX', use_water_tex_mvun.outputs[0],
        col_water.outputs[0], lava_tex_col.outputs['Vector']
    )

    h_152 = _new_math(nodes, 'MULTIPLY', (780, 860))
    links.new(height_val, h_152.inputs[0])
    h_152.inputs[1].default_value = 1.52
    wl_sub = _new_math(nodes, 'SUBTRACT', (780, 760))
    wl_sub.inputs[0].default_value = 2.01
    links.new(val_water.outputs[0], wl_sub.inputs[1])
    w_boost = _new_math(nodes, 'ADD', (940, 820))
    links.new(wl_sub.outputs[0], w_boost.inputs[0])
    links.new(h_152.outputs[0], w_boost.inputs[1])
    w_boost_safe = _new_math(nodes, 'MAXIMUM', (1080, 820))
    links.new(w_boost.outputs[0], w_boost_safe.inputs[0])
    w_boost_safe.inputs[1].default_value = 1.0

    w_shaded = _new_vmath(nodes, 'SCALE', (1240, 920))
    links.new(eff_water_col, w_shaded.inputs[0])
    links.new(w_boost_safe.outputs[0], w_shaded.inputs['Scale'])

    wl_085 = _new_math(nodes, 'MULTIPLY', (940, 680))
    links.new(val_water.outputs[0], wl_085.inputs[0])
    wl_085.inputs[1].default_value = 0.85
    w_sh_diff = _new_math(nodes, 'SUBTRACT', (1080, 680))
    links.new(height_val, w_sh_diff.inputs[0])
    links.new(wl_085.outputs[0], w_sh_diff.inputs[1])
    w_sh_pos = _new_math(nodes, 'MAXIMUM', (1220, 680))
    links.new(w_sh_diff.outputs[0], w_sh_pos.inputs[0])
    w_sh_pos.inputs[1].default_value = 0.0
    w_sh_tint = _new_vmath(nodes, 'SCALE', (1380, 680))
    w_sh_tint.inputs[0].default_value = (1.0, 1.0, 0.5)
    links.new(w_sh_pos.outputs[0], w_sh_tint.inputs['Scale'])

    ocean_col = _new_vmath(nodes, 'ADD', (1540, 820))
    links.new(w_shaded.outputs['Vector'], ocean_col.inputs[0])
    links.new(w_sh_tint.outputs['Vector'], ocean_col.inputs[1])

    rgb_sum1 = _new_math(nodes, 'ADD', (220, 480))
    links.new(diff_r, rgb_sum1.inputs[0])
    links.new(diff_g, rgb_sum1.inputs[1])
    rgb_sum2 = _new_math(nodes, 'ADD', (360, 480))
    links.new(rgb_sum1.outputs[0], rgb_sum2.inputs[0])
    links.new(diff_b, rgb_sum2.inputs[1])
    rgb_avg = _new_math(nodes, 'MULTIPLY', (500, 480))
    links.new(rgb_sum2.outputs[0], rgb_avg.inputs[0])
    rgb_avg.inputs[1].default_value = 0.3333333

    wl_07 = _new_math(nodes, 'MULTIPLY', (500, 360))
    links.new(val_water.outputs[0], wl_07.inputs[0])
    wl_07.inputs[1].default_value = 0.7
    t_plains = _make_smoothstep(nodes, links, wl_07.outputs[0], val_water.outputs[0], rgb_avg.outputs[0], loc=(660, 420))

    mix_p_overlay = nodes.new('ShaderNodeMix')
    mix_p_overlay.location = (840, 500)
    plains_over = _link_mix_rgba(links, mix_p_overlay, 'OVERLAY', 1.0, color_base_diff, col_plains.outputs[0], clamp_result=True)

    mix_plains_final = nodes.new('ShaderNodeMix')
    mix_plains_final.location = (1020, 480)
    plains_col = _link_mix_rgba(links, mix_plains_final, 'MIX', t_plains, plains_over, color_base_diff)

    mix_under_col = nodes.new('ShaderNodeMix')
    mix_under_col.location = (1720, 740)
    under_col = _link_mix_rgba(links, mix_under_col, 'MIX', val_is_moon.outputs[0], ocean_col.outputs['Vector'], plains_col)

    not_moon = _new_math(nodes, 'SUBTRACT', (400, 560), use_clamp=True)
    not_moon.inputs[0].default_value = 1.0
    links.new(val_is_moon.outputs[0], not_moon.inputs[1])

    h_num = _new_math(nodes, 'SUBTRACT', (-200, 820))
    links.new(height_val, h_num.inputs[0])
    links.new(val_water.outputs[0], h_num.inputs[1])
    h_den_raw = _new_math(nodes, 'SUBTRACT', (-200, 700))
    h_den_raw.inputs[0].default_value = 1.0
    links.new(val_water.outputs[0], h_den_raw.inputs[1])
    h_den = _new_math(nodes, 'MAXIMUM', (-60, 700))
    links.new(h_den_raw.outputs[0], h_den.inputs[0])
    h_den.inputs[1].default_value = 0.0001
    h_u = _new_math(nodes, 'DIVIDE', (80, 780), use_clamp=True)
    links.new(h_num.outputs[0], h_u.inputs[0])
    links.new(h_den.outputs[0], h_u.inputs[1])
    comb_h_uv = nodes.new('ShaderNodeCombineXYZ')
    comb_h_uv.location = (220, 800)
    links.new(h_u.outputs[0], comb_h_uv.inputs[0])
    comb_h_uv.inputs[1].default_value = 0.5
    links.new(comb_h_uv.outputs[0], t_height.inputs['Vector'])

    h_mul_land = _new_vmath(nodes, 'MULTIPLY', (600, 820))
    links.new(color_base_diff, h_mul_land.inputs[0])
    links.new(t_height.outputs['Color'], h_mul_land.inputs[1])

    h_fac_1 = _new_math(nodes, 'MULTIPLY', (440, 920), use_clamp=True)
    links.new(val_height_str.outputs[0], h_fac_1.inputs[0])
    links.new(flag_nodes["Has_Height_Value"].outputs[0], h_fac_1.inputs[1])
    h_fac = _new_math(nodes, 'MULTIPLY', (580, 920), use_clamp=True)
    links.new(h_fac_1.outputs[0], h_fac.inputs[0])
    links.new(not_moon.outputs[0], h_fac.inputs[1])

    mix_height_land = nodes.new('ShaderNodeMix')
    mix_height_land.location = (780, 820)
    land_after_h = _link_mix_rgba(links, mix_height_land, 'MIX', h_fac.outputs[0], color_base_diff, h_mul_land.outputs['Vector'])

    mix_clim_u_mul = nodes.new('ShaderNodeMix')
    mix_clim_u_mul.location = (-400, 420)
    clim_u_scale = _link_mix_float(links, mix_clim_u_mul, val_is_mvun.outputs[0], 2.0, 1.0)
    clim_u = _new_math(nodes, 'MULTIPLY', (-240, 420))
    links.new(u_raw, clim_u.inputs[0])
    links.new(clim_u_scale, clim_u.inputs[1])

    v_sub_half = _new_math(nodes, 'SUBTRACT', (-560, 280))
    links.new(v_raw, v_sub_half.inputs[0])
    v_sub_half.inputs[1].default_value = 0.5
    v_sign = _new_math(nodes, 'SIGN', (-400, 280))
    links.new(v_sub_half.outputs[0], v_sign.inputs[0])
    ps_half = _new_math(nodes, 'MULTIPLY', (-560, 180))
    links.new(val_polar_scale.outputs[0], ps_half.inputs[0])
    ps_half.inputs[1].default_value = 0.5
    ps_shift = _new_math(nodes, 'SUBTRACT', (-400, 180))
    ps_shift.inputs[0].default_value = 0.5
    links.new(ps_half.outputs[0], ps_shift.inputs[1])
    v_delta = _new_math(nodes, 'MULTIPLY', (-240, 220))
    links.new(v_sign.outputs[0], v_delta.inputs[0])
    links.new(ps_shift.outputs[0], v_delta.inputs[1])
    clim_v = _new_math(nodes, 'ADD', (-100, 280))
    links.new(v_raw, clim_v.inputs[0])
    links.new(v_delta.outputs[0], clim_v.inputs[1])

    comb_c_uv = nodes.new('ShaderNodeCombineXYZ')
    comb_c_uv.location = (60, 360)
    links.new(clim_u.outputs[0], comb_c_uv.inputs[0])
    links.new(clim_v.outputs[0], comb_c_uv.inputs[1])
    links.new(comb_c_uv.outputs[0], t_climate.inputs['Vector'])

    c_mul = _new_vmath(nodes, 'MULTIPLY', (960, 620))
    links.new(land_after_h, c_mul.inputs[0])
    links.new(t_climate.outputs['Color'], c_mul.inputs[1])

    c_blend_clim = _make_blend_climate(nodes, links, land_after_h, t_climate.outputs['Color'], loc=(820, 440))

    mix_clim_formula = nodes.new('ShaderNodeMix')
    mix_clim_formula.location = (1380, 600)
    clim_formula_col = _link_mix_rgba(
        links, mix_clim_formula, 'MIX', val_is_mvun.outputs[0],
        c_blend_clim, c_mul.outputs['Vector']
    )

    c_fac_1 = _new_math(nodes, 'MULTIPLY', (1100, 760), use_clamp=True)
    links.new(val_climate_str.outputs[0], c_fac_1.inputs[0])
    links.new(flag_nodes["Has_Climate_Value"].outputs[0], c_fac_1.inputs[1])
    c_fac = _new_math(nodes, 'MULTIPLY', (1240, 760), use_clamp=True)
    links.new(c_fac_1.outputs[0], c_fac.inputs[0])
    links.new(not_moon.outputs[0], c_fac.inputs[1])

    mix_clim_land = nodes.new('ShaderNodeMix')
    mix_clim_land.location = (1540, 620)
    land_after_clim = _link_mix_rgba(links, mix_clim_land, 'MIX', c_fac.outputs[0], land_after_h, clim_formula_col)

    uv_city_base = _make_uv_transform(
        nodes, links, u_raw, v_raw,
        val_city_u.outputs[0], val_city_v.outputs[0],
        val_det_u.outputs[0], val_det_v.outputs[0],
        loc=(0, -100)
    )
    uv_c1000 = _new_vmath(nodes, 'SCALE', (200, -40))
    links.new(uv_city_base, uv_c1000.inputs[0])
    uv_c1000.inputs['Scale'].default_value = 1000.0
    links.new(uv_c1000.outputs['Vector'], t_city.inputs['Vector'])

    t_city_100 = _sample_tex_instance(nodes, t_city, "TEX_citymap_map_100", loc=(400, -240))
    uv_c100 = _new_vmath(nodes, 'SCALE', (200, -180))
    links.new(uv_city_base, uv_c100.inputs[0])
    uv_c100.inputs['Scale'].default_value = 100.0
    links.new(uv_c100.outputs['Vector'], t_city_100.inputs['Vector'])

    t_city_25 = _sample_tex_instance(nodes, t_city, "TEX_citymap_map_25", loc=(400, -340))
    uv_c25 = _new_vmath(nodes, 'SCALE', (200, -280))
    links.new(uv_city_base, uv_c25.inputs[0])
    uv_c25.inputs['Scale'].default_value = 25.0
    links.new(uv_c25.outputs['Vector'], t_city_25.inputs['Vector'])

    t_city_35 = _sample_tex_instance(nodes, t_city, "TEX_citymap_map_35", loc=(400, -440))
    uv_c35 = _new_vmath(nodes, 'SCALE', (200, -380))
    links.new(uv_city_base, uv_c35.inputs[0])
    uv_c35.inputs['Scale'].default_value = 35.0
    links.new(uv_c35.outputs['Vector'], t_city_35.inputs['Vector'])

    links.new(uv_city_base, t_glow.inputs['Vector'])

    city_rgb_sum = _new_vmath(nodes, 'ADD', (680, -120))
    links.new(t_city.outputs['Color'], city_rgb_sum.inputs[0])
    links.new(t_city_100.outputs['Color'], city_rgb_sum.inputs[1])
    city_rgb = _new_vmath(nodes, 'SCALE', (820, -120))
    links.new(city_rgb_sum.outputs['Vector'], city_rgb.inputs[0])
    city_rgb.inputs['Scale'].default_value = 0.5

    city_a = _new_math(nodes, 'MULTIPLY', (680, -320))
    links.new(t_city_25.outputs['Alpha'], city_a.inputs[0])
    links.new(t_city_35.outputs['Alpha'], city_a.inputs[1])

    glow_thresh = _new_math(nodes, 'SUBTRACT', (680, -480))
    glow_thresh.inputs[0].default_value = 1.0
    links.new(val_city_lvl.outputs[0], glow_thresh.inputs[1])
    glow_pop_gate = _new_math(nodes, 'GREATER_THAN', (820, -480))
    links.new(t_glow.outputs['Alpha'], glow_pop_gate.inputs[0])
    links.new(glow_thresh.outputs[0], glow_pop_gate.inputs[1])

    city_a_gate = _new_math(nodes, 'GREATER_THAN', (820, -320))
    links.new(city_a.outputs[0], city_a_gate.inputs[0])
    city_a_gate.inputs[1].default_value = 0.04

    city_day_raw = _new_math(nodes, 'MULTIPLY', (980, -240))
    links.new(city_a_gate.outputs[0], city_day_raw.inputs[0])
    links.new(glow_pop_gate.outputs[0], city_day_raw.inputs[1])

    not_bor = _new_math(nodes, 'SUBTRACT', (980, -140), use_clamp=True)
    not_bor.inputs[0].default_value = 1.0
    links.new(val_is_bor.outputs[0], not_bor.inputs[1])

    city_day_has = _new_math(nodes, 'MULTIPLY', (1120, -240))
    links.new(city_day_raw.outputs[0], city_day_has.inputs[0])
    links.new(flag_nodes["Has_City_Value"].outputs[0], city_day_has.inputs[1])

    city_day_mask = _new_math(nodes, 'MULTIPLY', (1260, -240))
    links.new(city_day_has.outputs[0], city_day_mask.inputs[0])
    links.new(not_bor.outputs[0], city_day_mask.inputs[1])

    city_overlay_col = _make_x4_blend_overlay(nodes, links, land_after_clim, city_rgb.outputs['Vector'], loc=(1340, 200))

    mix_c_xenon = nodes.new('ShaderNodeMix')
    mix_c_xenon.location = (1620, 200)
    city_styled_col = _link_mix_rgba(links, mix_c_xenon, 'MIX', val_is_xenon.outputs[0], city_overlay_col, city_rgb.outputs['Vector'])

    mix_land_city = nodes.new('ShaderNodeMix')
    mix_land_city.location = (1780, 360)
    land_col = _link_mix_rgba(links, mix_land_city, 'MIX', city_day_mask.outputs[0], land_after_clim, city_styled_col)

    mix_surface_ul = nodes.new('ShaderNodeMix')
    mix_surface_ul.location = (1960, 560)
    surface_pre_bor = _link_mix_rgba(links, mix_surface_ul, 'MIX', is_under.outputs[0], land_col, under_col)

    glow_scaled_str = _new_vmath(nodes, 'SCALE', (980, -480))
    links.new(t_glow.outputs['Color'], glow_scaled_str.inputs[0])
    links.new(val_glow_str.outputs[0], glow_scaled_str.inputs['Scale'])

    land_city_glow = _new_vmath(nodes, 'SCALE', (1140, -480))
    links.new(glow_scaled_str.outputs['Vector'], land_city_glow.inputs[0])
    city_glow_m1 = _new_math(nodes, 'MULTIPLY', (1000, -600))
    links.new(glow_pop_gate.outputs[0], city_glow_m1.inputs[0])
    links.new(flag_nodes["Has_City_Value"].outputs[0], city_glow_m1.inputs[1])
    city_glow_m2 = _new_math(nodes, 'MULTIPLY', (1140, -600))
    links.new(city_glow_m1.outputs[0], city_glow_m2.inputs[0])
    links.new(not_bor.outputs[0], city_glow_m2.inputs[1])
    city_glow_m3 = _new_math(nodes, 'MULTIPLY', (1280, -600))
    links.new(city_glow_m2.outputs[0], city_glow_m3.inputs[0])
    links.new(is_land.outputs[0], city_glow_m3.inputs[1])
    links.new(city_glow_m3.outputs[0], land_city_glow.inputs['Scale'])

    t_glow_raw = _sample_tex_instance(nodes, t_glow, "TEX_color_glow_map_RAW", loc=(400, -580))
    links.new(raw_uv, t_glow_raw.inputs['Vector'])
    no_city = _new_math(nodes, 'SUBTRACT', (820, -680), use_clamp=True)
    no_city.inputs[0].default_value = 1.0
    links.new(flag_nodes["Has_City_Value"].outputs[0], no_city.inputs[1])
    fb_g1 = _new_math(nodes, 'MULTIPLY', (960, -680))
    links.new(no_city.outputs[0], fb_g1.inputs[0])
    links.new(flag_nodes["Has_Glow_Value"].outputs[0], fb_g1.inputs[1])
    fb_g2 = _new_math(nodes, 'MULTIPLY', (1100, -680))
    links.new(fb_g1.outputs[0], fb_g2.inputs[0])
    links.new(val_is_mvun.outputs[0], fb_g2.inputs[1])
    fb_g3 = _new_math(nodes, 'MULTIPLY', (1240, -680))
    links.new(fb_g2.outputs[0], fb_g3.inputs[0])
    links.new(is_land.outputs[0], fb_g3.inputs[1])
    fb_gs = _new_math(nodes, 'MULTIPLY', (1380, -680))
    links.new(fb_g3.outputs[0], fb_gs.inputs[0])
    links.new(val_glow_str.outputs[0], fb_gs.inputs[1])
    mvun_fb_glow = _new_vmath(nodes, 'SCALE', (1520, -680))
    links.new(t_glow_raw.outputs['Color'], mvun_fb_glow.inputs[0])
    links.new(fb_gs.outputs[0], mvun_fb_glow.inputs['Scale'])

    wl_safe = _new_math(nodes, 'MAXIMUM', (820, -820))
    links.new(val_water.outputs[0], wl_safe.inputs[0])
    wl_safe.inputs[1].default_value = 0.0001
    h_ratio = _new_math(nodes, 'DIVIDE', (960, -820))
    links.new(diff_r, h_ratio.inputs[0])
    links.new(wl_safe.outputs[0], h_ratio.inputs[1])

    mipoff_raw = _new_math(nodes, 'SUBTRACT', (1100, -820))
    mipoff_raw.inputs[0].default_value = 1.0
    links.new(h_ratio.outputs[0], mipoff_raw.inputs[1])
    mipoff = _new_math(nodes, 'MAXIMUM', (1240, -820))
    links.new(mipoff_raw.outputs[0], mipoff.inputs[0])
    mipoff.inputs[1].default_value = 0.0
    mipoff_sqrt = _new_math(nodes, 'POWER', (1380, -820))
    links.new(mipoff.outputs[0], mipoff_sqrt.inputs[0])
    mipoff_sqrt.inputs[1].default_value = 0.5

    city_fac_raw = _new_math(nodes, 'SUBTRACT', (1100, -940))
    links.new(h_ratio.outputs[0], city_fac_raw.inputs[0])
    links.new(glow_thresh.outputs[0], city_fac_raw.inputs[1])
    city_fac = _new_math(nodes, 'MAXIMUM', (1240, -940))
    links.new(city_fac_raw.outputs[0], city_fac.inputs[0])
    city_fac.inputs[1].default_value = 0.0

    bor_w1 = _new_math(nodes, 'MULTIPLY', (1520, -880))
    links.new(city_fac.outputs[0], bor_w1.inputs[0])
    links.new(mipoff_sqrt.outputs[0], bor_w1.inputs[1])
    bor_w2 = _new_math(nodes, 'MULTIPLY', (1660, -880))
    links.new(bor_w1.outputs[0], bor_w2.inputs[0])
    links.new(val_glow_str.outputs[0], bor_w2.inputs[1])
    bor_w3 = _new_math(nodes, 'MULTIPLY', (1800, -880))
    links.new(bor_w2.outputs[0], bor_w3.inputs[0])
    bor_w3.inputs[1].default_value = 6.0
    bor_w4 = _new_math(nodes, 'MULTIPLY', (1940, -880))
    links.new(bor_w3.outputs[0], bor_w4.inputs[0])
    links.new(val_is_bor.outputs[0], bor_w4.inputs[1])
    bor_w5 = _new_math(nodes, 'MULTIPLY', (2080, -880))
    links.new(bor_w4.outputs[0], bor_w5.inputs[0])
    links.new(is_under.outputs[0], bor_w5.inputs[1])
    bor_w6 = _new_math(nodes, 'MULTIPLY', (2220, -880))
    links.new(bor_w5.outputs[0], bor_w6.inputs[0])
    links.new(flag_nodes["Has_Glow_Value"].outputs[0], bor_w6.inputs[1])

    bor_tint = _new_vmath(nodes, 'MULTIPLY', (1800, -760))
    links.new(t_glow.outputs['Color'], bor_tint.inputs[0])
    links.new(col_water.outputs[0], bor_tint.inputs[1])
    bor_glow = _new_vmath(nodes, 'SCALE', (2360, -820))
    links.new(bor_tint.outputs['Vector'], bor_glow.inputs[0])
    links.new(bor_w6.outputs[0], bor_glow.inputs['Scale'])

    surface_with_bor = _new_vmath(nodes, 'ADD', (2140, 560))
    links.new(surface_pre_bor, surface_with_bor.inputs[0])
    links.new(bor_glow.outputs['Vector'], surface_with_bor.inputs[1])

    surf_inv_ice = _new_vmath(nodes, 'SCALE', (2300, 560))
    links.new(surface_with_bor.outputs['Vector'], surf_inv_ice.inputs[0])
    links.new(inv_ice.outputs[0], surf_inv_ice.inputs['Scale'])

    surface_with_ice = _new_vmath(nodes, 'ADD', (2460, 500))
    links.new(surf_inv_ice.outputs['Vector'], surface_with_ice.inputs[0])
    links.new(polar_term.outputs['Vector'], surface_with_ice.inputs[1])

    glow_sum_1 = _new_vmath(nodes, 'ADD', (2520, -680))
    links.new(land_city_glow.outputs['Vector'], glow_sum_1.inputs[0])
    links.new(mvun_fb_glow.outputs['Vector'], glow_sum_1.inputs[1])
    glow_sum_2 = _new_vmath(nodes, 'ADD', (2660, -740))
    links.new(glow_sum_1.outputs['Vector'], glow_sum_2.inputs[0])
    links.new(bor_glow.outputs['Vector'], glow_sum_2.inputs[1])
    city_glow_final = _new_vmath(nodes, 'SCALE', (2800, -740))
    links.new(glow_sum_2.outputs['Vector'], city_glow_final.inputs[0])
    links.new(inv_ice.outputs[0], city_glow_final.inputs['Scale'])

    is_under_lava = _new_math(nodes, 'LESS_THAN', (800, 1260))
    links.new(height_val, is_under_lava.inputs[0])
    links.new(val_lavalevel.outputs[0], is_under_lava.inputs[1])
    lava_e2 = _new_math(nodes, 'SUBTRACT', (800, 1380))
    links.new(val_lavalevel.outputs[0], lava_e2.inputs[0])
    lava_e2.inputs[1].default_value = 0.2
    lava_fac_sm = _make_smoothstep(nodes, links, lava_e2.outputs[0], val_lavalevel.outputs[0], height_val, loc=(960, 1380))
    lava_fac_inv = _new_math(nodes, 'SUBTRACT', (1120, 1380), use_clamp=True)
    lava_fac_inv.inputs[0].default_value = 1.0
    links.new(lava_fac_sm, lava_fac_inv.inputs[1])
    lava_f1 = _new_math(nodes, 'MULTIPLY', (1280, 1300))
    links.new(lava_fac_inv.outputs[0], lava_f1.inputs[0])
    links.new(is_under_lava.outputs[0], lava_f1.inputs[1])
    lava_f2 = _new_math(nodes, 'MULTIPLY', (1420, 1300))
    links.new(lava_f1.outputs[0], lava_f2.inputs[0])
    links.new(val_is_lava.outputs[0], lava_f2.inputs[1])
    lava_f3 = _new_math(nodes, 'MULTIPLY', (1560, 1300))
    links.new(lava_f2.outputs[0], lava_f3.inputs[0])
    links.new(val_is_mvun.outputs[0], lava_f3.inputs[1])
    lava_f4 = _new_math(nodes, 'MULTIPLY', (1700, 1300))
    links.new(lava_f3.outputs[0], lava_f4.inputs[0])
    lava_f4.inputs[1].default_value = 3.6
    lava_emit = _new_vmath(nodes, 'SCALE', (1860, 1220))
    links.new(eff_water_col, lava_emit.inputs[0])
    links.new(lava_f4.outputs[0], lava_emit.inputs['Scale'])

    xen_city_mask = _new_math(nodes, 'MULTIPLY', (1700, -140))
    links.new(city_day_mask.outputs[0], xen_city_mask.inputs[0])
    links.new(val_is_xenon.outputs[0], xen_city_mask.inputs[1])

    mix_land_sm = nodes.new('ShaderNodeMix'); mix_land_sm.location = (2040, 1000)
    land_sm_base = _link_mix_float(links, mix_land_sm, xen_city_mask.outputs[0], 0.10, 0.50)
    mix_ocean_sm = nodes.new('ShaderNodeMix'); mix_ocean_sm.location = (2040, 860)
    ocean_sm_base = _link_mix_float(links, mix_ocean_sm, lava_no_ice.outputs[0], 0.85, 0.15)
    mix_surf_sm = nodes.new('ShaderNodeMix'); mix_surf_sm.location = (2220, 940)
    sm_no_ice = _link_mix_float(links, mix_surf_sm, is_under.outputs[0], land_sm_base, ocean_sm_base)
    smoothness_final = _new_math(nodes, 'MULTIPLY', (2420, 940), use_clamp=True)
    links.new(sm_no_ice, smoothness_final.inputs[0]); links.new(inv_ice.outputs[0], smoothness_final.inputs[1])

    xen_mt = _new_math(nodes, 'MULTIPLY', (2040, 720))
    links.new(xen_city_mask.outputs[0], xen_mt.inputs[0]); xen_mt.inputs[1].default_value = 0.50
    mix_ocean_mt = nodes.new('ShaderNodeMix'); mix_ocean_mt.location = (2040, 620)
    ocean_mt = _link_mix_float(links, mix_ocean_mt, lava_no_ice.outputs[0], 0.70, 0.0)
    mix_surf_mt = nodes.new('ShaderNodeMix'); mix_surf_mt.location = (2220, 660)
    metalness_final = _link_mix_float(links, mix_surf_mt, is_under.outputs[0], xen_mt.outputs[0], ocean_mt)

    cloud_time = _new_math(nodes, 'MULTIPLY', (-400, -1080))
    links.new(time_node.outputs[0], cloud_time.inputs[0])
    links.new(val_cloud_speed.outputs[0], cloud_time.inputs[1])

    uv_uvoff = _make_uv_transform(nodes, links, u1_raw, v1_raw, val_uvoff_til_u.outputs[0], val_uvoff_til_v.outputs[0], 0.0, 0.0, loc=(-900, -900))
    t_uvoff.interpolation = 'Cubic'
    links.new(uv_uvoff, t_uvoff.inputs['Vector'])

    blur_rad = _new_math(nodes, 'MULTIPLY', (-900, -1040), use_clamp=True)
    links.new(val_blur.outputs[0], blur_rad.inputs[0])
    blur_rad.inputs[1].default_value = 0.006
    blur_neg = _new_math(nodes, 'MULTIPLY', (-760, -1040))
    links.new(blur_rad.outputs[0], blur_neg.inputs[0])
    blur_neg.inputs[1].default_value = -1.0

    uvoff_sum = t_uvoff.outputs['Color']
    blur_offsets = [
        ("TEX_uvoffset_map_B1", (blur_rad.outputs[0], blur_rad.outputs[0]), -740),
        ("TEX_uvoffset_map_B2", (blur_neg.outputs[0], blur_rad.outputs[0]), -820),
        ("TEX_uvoffset_map_B3", (blur_rad.outputs[0], blur_neg.outputs[0]), -980),
        ("TEX_uvoffset_map_B4", (blur_neg.outputs[0], blur_neg.outputs[0]), -1060),
    ]
    for b_idx, (b_name, (dx_s, dy_s), by) in enumerate(blur_offsets):
        comb_off = nodes.new('ShaderNodeCombineXYZ')
        comb_off.location = (-740, by)
        links.new(dx_s, comb_off.inputs[0])
        links.new(dy_s, comb_off.inputs[1])
        uv_b = _new_vmath(nodes, 'ADD', (-580, by))
        links.new(uv_uvoff, uv_b.inputs[0])
        links.new(comb_off.outputs[0], uv_b.inputs[1])
        t_b = _sample_tex_instance(nodes, t_uvoff, b_name, loc=(-420, by))
        t_b.interpolation = 'Cubic'
        links.new(uv_b.outputs['Vector'], t_b.inputs['Vector'])
        add_b = _new_vmath(nodes, 'ADD', (-260 - (b_idx % 2) * 20, by))
        links.new(uvoff_sum, add_b.inputs[0])
        links.new(t_b.outputs['Color'], add_b.inputs[1])
        uvoff_sum = add_b.outputs['Vector']

    uvoff_avg = _new_vmath(nodes, 'SCALE', (-360, -900))
    links.new(uvoff_sum, uvoff_avg.inputs[0])
    uvoff_avg.inputs['Scale'].default_value = 0.2

    uvoff_c = _new_vmath(nodes, 'SUBTRACT', (-220, -900))
    uvoff_c.inputs[1].default_value = (0.5, 0.5, 0.5)
    links.new(uvoff_avg.outputs['Vector'], uvoff_c.inputs[0])

    blur_damp_k = _new_math(nodes, 'MULTIPLY', (-360, -1040))
    links.new(val_blur.outputs[0], blur_damp_k.inputs[0])
    blur_damp_k.inputs[1].default_value = 0.25
    blur_damp_den = _new_math(nodes, 'ADD', (-220, -1040))
    blur_damp_den.inputs[0].default_value = 1.0
    links.new(blur_damp_k.outputs[0], blur_damp_den.inputs[1])
    blur_damp = _new_math(nodes, 'DIVIDE', (-80, -1040))
    blur_damp.inputs[0].default_value = 1.0
    links.new(blur_damp_den.outputs[0], blur_damp.inputs[1])

    uvoff_xy = _new_vmath(nodes, 'MULTIPLY', (-80, -900))
    uvoff_xy.inputs[1].default_value = (2.0, -2.0, 0.0)
    links.new(uvoff_c.outputs['Vector'], uvoff_xy.inputs[0])
    uvoff_amp1 = _new_math(nodes, 'MULTIPLY', (40, -1020))
    links.new(val_uvoff_str.outputs[0], uvoff_amp1.inputs[0])
    links.new(flag_nodes["Has_UvOffset_Value"].outputs[0], uvoff_amp1.inputs[1])
    uvoff_amp = _new_math(nodes, 'MULTIPLY', (140, -1020))
    links.new(uvoff_amp1.outputs[0], uvoff_amp.inputs[0])
    links.new(blur_damp.outputs[0], uvoff_amp.inputs[1])
    uvoff_delta = _new_vmath(nodes, 'SCALE', (220, -900))
    links.new(uvoff_xy.outputs['Vector'], uvoff_delta.inputs[0])
    links.new(uvoff_amp.outputs[0], uvoff_delta.inputs['Scale'])

    uv_mv_base = _make_uv_transform(
        nodes, links, u1_raw, v1_raw, 1.0, 1.0,
        val_cloud_off_u.outputs[0], 0.0, u_speed_delta=cloud_time.outputs[0], loc=(-140, -1140)
    )
    new_uv_mv = _new_vmath(nodes, 'ADD', (360, -1020))
    links.new(uv_mv_base, new_uv_mv.inputs[0])
    links.new(uvoff_delta.outputs['Vector'], new_uv_mv.inputs[1])

    uv_moist = _make_uv_transform(nodes, links, u_raw, v_raw, val_moisture_til_u.outputs[0], val_moisture_til_v.outputs[0], 0.0, 0.0, loc=(-900, -1200))
    t_moist.interpolation = 'Cubic'
    links.new(uv_moist, t_moist.inputs['Vector'])

    eq_dist_raw = _new_math(nodes, 'SUBTRACT', (-900, -1340))
    links.new(v_raw, eq_dist_raw.inputs[0])
    eq_dist_raw.inputs[1].default_value = 0.5
    eq_dist = _new_math(nodes, 'ABSOLUTE', (-760, -1340))
    links.new(eq_dist_raw.outputs[0], eq_dist.inputs[0])
    eq_sm = _make_smoothstep(nodes, links, 0.02, 0.0, eq_dist.outputs[0], loc=(-620, -1340))
    eq_fac = _new_math(nodes, 'MULTIPLY', (-480, -1340), use_clamp=True)
    links.new(eq_sm, eq_fac.inputs[0])
    eq_fac.inputs[1].default_value = 0.90

    uv_m_p = _new_vmath(nodes, 'ADD', (-620, -1240)); links.new(uv_moist, uv_m_p.inputs[0]); uv_m_p.inputs[1].default_value = (0.0, 0.015, 0.0)
    uv_m_m = _new_vmath(nodes, 'ADD', (-620, -1420)); links.new(uv_moist, uv_m_m.inputs[0]); uv_m_m.inputs[1].default_value = (0.0, -0.015, 0.0)
    t_moist_p = _sample_tex_instance(nodes, t_moist, "TEX_moisture_map_EQP", loc=(-480, -1240)); t_moist_p.interpolation = 'Cubic'
    t_moist_m = _sample_tex_instance(nodes, t_moist, "TEX_moisture_map_EQM", loc=(-480, -1420)); t_moist_m.interpolation = 'Cubic'
    links.new(uv_m_p.outputs['Vector'], t_moist_p.inputs['Vector'])
    links.new(uv_m_m.outputs['Vector'], t_moist_m.inputs['Vector'])
    m_eq_sum = _new_vmath(nodes, 'ADD', (-360, -1340)); links.new(t_moist_p.outputs['Color'], m_eq_sum.inputs[0]); links.new(t_moist_m.outputs['Color'], m_eq_sum.inputs[1])
    m_eq_avg = _new_vmath(nodes, 'SCALE', (-240, -1340)); links.new(m_eq_sum.outputs['Vector'], m_eq_avg.inputs[0]); m_eq_avg.inputs['Scale'].default_value = 0.5
    mix_moist_eq = nodes.new('ShaderNodeMix'); mix_moist_eq.location = (-200, -1200)
    moist_feathered = _link_mix_rgba(links, mix_moist_eq, 'MIX', eq_fac.outputs[0], t_moist.outputs['Color'], m_eq_avg.outputs['Vector'])

    moist_sc = _new_vmath(nodes, 'SCALE', (-80, -1200))
    links.new(moist_feathered, moist_sc.inputs[0])
    links.new(val_moisture_str.outputs[0], moist_sc.inputs['Scale'])
    mix_moist = nodes.new('ShaderNodeMix')
    mix_moist.location = (60, -1200)
    moist_vec = _link_mix_rgba(links, mix_moist, 'MIX', flag_nodes["Has_Moisture_Value"].outputs[0], (1.0, 1.0, 1.0, 1.0), moist_sc.outputs['Vector'])

    sep_moist = nodes.new('ShaderNodeSeparateColor')
    sep_moist.location = (220, -1200)
    links.new(moist_vec, sep_moist.inputs[0])
    m_r = _get_sep_channel(sep_moist, 'Red')
    m_g = _get_sep_channel(sep_moist, 'Green')
    m_b = _get_sep_channel(sep_moist, 'Blue')

    c_pos = _new_math(nodes, 'MAXIMUM', (100, -1350)); links.new(val_cloudiness.outputs[0], c_pos.inputs[0]); c_pos.inputs[1].default_value = 0.0
    c_pow15 = _new_math(nodes, 'POWER', (220, -1350))
    links.new(c_pos.outputs[0], c_pow15.inputs[0])
    c_pow15.inputs[1].default_value = 1.5
    c_pow2 = _new_math(nodes, 'MULTIPLY', (220, -1450))
    links.new(c_pos.outputs[0], c_pow2.inputs[0])
    links.new(c_pos.outputs[0], c_pow2.inputs[1])

    t_cloudmap.interpolation = 'Cubic'
    t_cloud_l2 = _sample_tex_instance(nodes, t_cloudmap, "TEX_cloudmap_map_L2", loc=(1200, -1040))
    t_cloud_l2.interpolation = 'Cubic'
    t_cloud_l3 = _sample_tex_instance(nodes, t_cloudmap, "TEX_cloudmap_map_L3", loc=(1200, -760))
    t_cloud_l3.interpolation = 'Cubic'

    uv_cl1 = _new_vmath(nodes, 'MULTIPLY', (960, -900))
    uv_cl1.inputs[1].default_value = (2.0, 2.0, 1.0)
    links.new(new_uv_mv.outputs['Vector'], uv_cl1.inputs[0])
    links.new(uv_cl1.outputs['Vector'], t_cloudmap.inputs['Vector'])

    uv_cl2 = _new_vmath(nodes, 'MULTIPLY', (960, -1040))
    uv_cl2.inputs[1].default_value = (4.0, 4.0, 1.0)
    links.new(new_uv_mv.outputs['Vector'], uv_cl2.inputs[0])
    links.new(uv_cl2.outputs['Vector'], t_cloud_l2.inputs['Vector'])

    links.new(new_uv_mv.outputs['Vector'], t_cloud_l3.inputs['Vector'])

    def _mv_cloud_layer(tex_n, moist_ch, cloud_fac, y):
        c_col = _new_vmath(nodes, 'SCALE', (1460, y))
        links.new(tex_n.outputs['Color'], c_col.inputs[0])
        links.new(val_cloud_str.outputs[0], c_col.inputs['Scale'])
        a1 = _new_math(nodes, 'MULTIPLY', (1460, y - 90))
        links.new(tex_n.outputs['Alpha'], a1.inputs[0])
        links.new(val_cloud_str.outputs[0], a1.inputs[1])
        a2 = _new_math(nodes, 'MULTIPLY', (1600, y - 90))
        links.new(a1.outputs[0], a2.inputs[0])
        links.new(moist_ch, a2.inputs[1])
        a3 = _new_math(nodes, 'MULTIPLY', (1740, y - 90), use_clamp=True)
        links.new(a2.outputs[0], a3.inputs[0])
        links.new(cloud_fac, a3.inputs[1])
        return c_col.outputs['Vector'], a3.outputs[0]

    c3_rgb, c3_a = _mv_cloud_layer(t_cloud_l3, m_b, c_pow2.outputs[0], -760)
    c2_rgb, c2_a = _mv_cloud_layer(t_cloud_l2, m_g, c_pow15.outputs[0], -1040)
    c1_rgb, c1_a = _mv_cloud_layer(t_cloudmap, m_r, c_pos.outputs[0], -900)

    def _blend_alpha_f(rgb_a, a_a, rgb_b, a_b, loc_x, loc_y):
        inv_a = _new_math(nodes, 'SUBTRACT', (loc_x, loc_y - 100), use_clamp=True)
        inv_a.inputs[0].default_value = 1.0
        links.new(a_a, inv_a.inputs[1])
        t_a = _new_vmath(nodes, 'SCALE', (loc_x + 140, loc_y))
        links.new(rgb_a, t_a.inputs[0])
        links.new(a_a, t_a.inputs['Scale'])
        t_b = _new_vmath(nodes, 'SCALE', (loc_x + 140, loc_y - 100))
        links.new(rgb_b, t_b.inputs[0])
        links.new(inv_a.outputs[0], t_b.inputs['Scale'])
        sum_rgb = _new_vmath(nodes, 'ADD', (loc_x + 300, loc_y - 40))
        links.new(t_a.outputs['Vector'], sum_rgb.inputs[0])
        links.new(t_b.outputs['Vector'], sum_rgb.inputs[1])
        sum_a = _new_math(nodes, 'ADD', (loc_x + 300, loc_y - 160), use_clamp=True)
        links.new(a_a, sum_a.inputs[0])
        links.new(a_b, sum_a.inputs[1])
        return sum_rgb.outputs['Vector'], sum_a.outputs[0]

    mv_32_rgb, mv_32_a = _blend_alpha_f(c3_rgb, c3_a, c2_rgb, c2_a, 1920, -860)
    mv_cl_rgb, mv_cl_a_raw = _blend_alpha_f(mv_32_rgb, mv_32_a, c1_rgb, c1_a, 2380, -900)

    ca_m25 = _new_math(nodes, 'MULTIPLY', (2680, -1040))
    links.new(mv_cl_a_raw, ca_m25.inputs[0])
    ca_m25.inputs[1].default_value = 2.5
    ca_sub = _new_math(nodes, 'SUBTRACT', (2820, -1040))
    links.new(ca_m25.outputs[0], ca_sub.inputs[0])
    ca_sub.inputs[1].default_value = 0.5
    ca_c = _new_math(nodes, 'MULTIPLY', (2960, -1040))
    links.new(ca_sub.outputs[0], ca_c.inputs[0])
    ca_c.inputs[1].default_value = 1.25
    mv_cl_a = _new_math(nodes, 'ADD', (3100, -1040), use_clamp=True)
    links.new(ca_c.outputs[0], mv_cl_a.inputs[0])
    mv_cl_a.inputs[1].default_value = 0.5

    uv_cmask = _make_uv_transform(nodes, links, u_raw, v_raw, 1.0, 1.0, val_cloud_off_u.outputs[0], 0.0, loc=(900, -1250))
    links.new(uv_cmask, t_cmask.inputs['Vector'])
    uv_cdet = _make_uv_transform(
        nodes, links, u_raw, v_raw, val_cloud_det_u.outputs[0], val_cloud_det_v.outputs[0],
        val_cloud_det_off_u.outputs[0], val_cloud_det_off_v.outputs[0], loc=(900, -1550)
    )
    links.new(uv_cdet, t_cdet.inputs['Vector'])
    uv_dense = _make_uv_transform(
        nodes, links, u_raw, v_raw, 1.3, 1.3, val_cloud_off_u.outputs[0], 0.0,
        u_speed_delta=cloud_time.outputs[0], loc=(900, -1850)
    )
    links.new(uv_dense, t_dense.inputs['Vector'])

    t_cloud_classic = _sample_tex_instance(nodes, t_cloudmap, "TEX_cloudmap_map_CLASSIC", loc=(1200, -2100))
    uv_cclassic = _make_uv_transform(nodes, links, u_raw, v_raw, 1.0, 1.0, val_cloud_off_u.outputs[0], 0.0, u_speed_delta=cloud_time.outputs[0], loc=(900, -2100))
    links.new(uv_cclassic, t_cloud_classic.inputs['Vector'])

    sep_cmask = nodes.new('ShaderNodeSeparateColor'); sep_cmask.location = (1460, -1250); links.new(t_cmask.outputs['Color'], sep_cmask.inputs[0])
    sep_cdet = nodes.new('ShaderNodeSeparateColor'); sep_cdet.location = (1460, -1550); links.new(t_cdet.outputs['Color'], sep_cdet.inputs[0])

    cmask_val = _new_math(nodes, 'MULTIPLY', (1620, -1250), use_clamp=True)
    links.new(_get_sep_channel(sep_cmask, 'Red'), cmask_val.inputs[0])
    links.new(val_cloud_mask_str.outputs[0], cmask_val.inputs[1])
    mix_cmask_has = nodes.new('ShaderNodeMix'); mix_cmask_has.location = (1760, -1250)
    eff_cmask = _link_mix_float(links, mix_cmask_has, flag_nodes["Has_CloudMask_Value"].outputs[0], 1.0, cmask_val.outputs[0])

    cdet_val = _new_math(nodes, 'MULTIPLY', (1620, -1550), use_clamp=True)
    links.new(_get_sep_channel(sep_cdet, 'Red'), cdet_val.inputs[0])
    links.new(val_cloud_det_str.outputs[0], cdet_val.inputs[1])
    mix_cdet_has = nodes.new('ShaderNodeMix'); mix_cdet_has.location = (1760, -1550)
    eff_cdet = _link_mix_float(links, mix_cdet_has, flag_nodes["Has_CloudDetMask_Value"].outputs[0], 1.0, cdet_val.outputs[0])

    cmask_tot = _new_math(nodes, 'MULTIPLY', (1940, -1400), use_clamp=True)
    links.new(eff_cmask, cmask_tot.inputs[0])
    links.new(eff_cdet, cmask_tot.inputs[1])

    sep_cc = nodes.new('ShaderNodeSeparateColor'); sep_cc.location = (1460, -2100); links.new(t_cloud_classic.outputs['Color'], sep_cc.inputs[0])
    cc_mask = _make_smoothstep(nodes, links, 0.0, val_cloud_cutoff.outputs[0], _get_sep_channel(sep_cc, 'Red'), loc=(1640, -2100))

    sep_dc = nodes.new('ShaderNodeSeparateColor'); sep_dc.location = (1460, -1850); links.new(t_dense.outputs['Color'], sep_dc.inputs[0])
    dc_mask = _make_smoothstep(nodes, links, 0.0, val_dense_cutoff.outputs[0], _get_sep_channel(sep_dc, 'Red'), loc=(1640, -1850))

    classic_a_raw = _new_math(nodes, 'MAXIMUM', (1860, -1950))
    links.new(cc_mask, classic_a_raw.inputs[0])
    links.new(dc_mask, classic_a_raw.inputs[1])
    classic_a_masked = _new_math(nodes, 'MULTIPLY', (2040, -1800), use_clamp=True)
    links.new(classic_a_raw.outputs[0], classic_a_masked.inputs[0])
    links.new(cmask_tot.outputs[0], classic_a_masked.inputs[1])
    classic_a = _new_math(nodes, 'MULTIPLY', (2200, -1800), use_clamp=True)
    links.new(classic_a_masked.outputs[0], classic_a.inputs[0])
    links.new(val_cloud_str.outputs[0], classic_a.inputs[1])

    mix_cc_rgb = nodes.new('ShaderNodeMix'); mix_cc_rgb.location = (1860, -2100)
    classic_rgb_raw = _link_mix_rgba(links, mix_cc_rgb, 'MIX', dc_mask, t_cloud_classic.outputs['Color'], t_dense.outputs['Color'])
    mix_cc_hasd = nodes.new('ShaderNodeMix'); mix_cc_hasd.location = (2040, -2100)
    classic_rgb = _link_mix_rgba(links, mix_cc_hasd, 'MIX', flag_nodes["Has_DenseCloud_Value"].outputs[0], t_cloud_classic.outputs['Color'], classic_rgb_raw)

    mix_cl_rgb_mode = nodes.new('ShaderNodeMix'); mix_cl_rgb_mode.location = (3100, -1250)
    cloud_rgb_raw = _link_mix_rgba(links, mix_cl_rgb_mode, 'MIX', val_mv_clouds.outputs[0], classic_rgb, mv_cl_rgb)

    mix_cl_a_mode = nodes.new('ShaderNodeMix'); mix_cl_a_mode.location = (3100, -1120)
    cloud_a_raw = _link_mix_float(links, mix_cl_a_mode, val_mv_clouds.outputs[0], classic_a.outputs[0], mv_cl_a.outputs[0])

    cloud_map_a = _new_math(nodes, 'MULTIPLY', (3260, -1120), use_clamp=True)
    links.new(cloud_a_raw, cloud_map_a.inputs[0])
    links.new(flag_nodes["Has_CloudMap_Value"].outputs[0], cloud_map_a.inputs[1])

    cloud_map_rgb = _new_vmath(nodes, 'SCALE', (3260, -1250))
    links.new(cloud_rgb_raw, cloud_map_rgb.inputs[0])
    links.new(flag_nodes["Has_CloudMap_Value"].outputs[0], cloud_map_rgb.inputs['Scale'])

    sundir_grp = utils.create_planet_sundir_probe(nodes, links, mat, location=(2760, -240))

    rayleigh_grp = nodes.new('ShaderNodeGroup')
    rayleigh_grp.node_tree = utils.get_or_create_planet_rayleigh_group()
    rayleigh_grp.name = "X4_Rayleigh_Atmo"
    rayleigh_grp.location = (3020, -240)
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

    atmo_lin = nodes.new('ShaderNodeGamma')
    atmo_lin.inputs['Gamma'].default_value = 2.2
    atmo_lin.location = (2900, -1450)
    links.new(col_atmo.outputs[0], atmo_lin.inputs['Color'])

    mix_atmo_space = nodes.new('ShaderNodeMix'); mix_atmo_space.location = (3080, -1450)
    eff_atmo_rgb = _link_mix_rgba(links, mix_atmo_space, 'MIX', val_mv_clouds.outputs[0], col_atmo.outputs[0], atmo_lin.outputs['Color'])

    ndotl_pos = _new_math(nodes, 'MAXIMUM', (3260, -440), use_clamp=True); links.new(ndotl, ndotl_pos.inputs[0]); ndotl_pos.inputs[1].default_value = 0.0
    abs_nl = _new_math(nodes, 'ABSOLUTE', (3260, -520)); links.new(ndotl, abs_nl.inputs[0])
    one_m_nl = _new_math(nodes, 'SUBTRACT', (3400, -520), use_clamp=True); one_m_nl.inputs[0].default_value = 1.0; links.new(abs_nl.outputs[0], one_m_nl.inputs[1])
    sun_f6 = _new_math(nodes, 'POWER', (3540, -520), use_clamp=True); links.new(one_m_nl.outputs[0], sun_f6.inputs[0]); sun_f6.inputs[1].default_value = 6.0
    sun_f6_term = _new_math(nodes, 'MULTIPLY', (3680, -520)); links.new(sun_f6.outputs[0], sun_f6_term.inputs[0]); sun_f6_term.inputs[1].default_value = 0.075

    atmo_a_pos = _new_math(nodes, 'MAXIMUM', (3260, -680)); links.new(val_atmo_a.outputs[0], atmo_a_pos.inputs[0]); atmo_a_pos.inputs[1].default_value = 0.0
    atmo_a_p03 = _new_math(nodes, 'POWER', (3400, -680)); links.new(atmo_a_pos.outputs[0], atmo_a_p03.inputs[0]); atmo_a_p03.inputs[1].default_value = 0.3
    cam_f6_term = _new_math(nodes, 'MULTIPLY', (3560, -680)); links.new(fresnel6, cam_f6_term.inputs[0]); links.new(atmo_a_p03.outputs[0], cam_f6_term.inputs[1])

    inv_f02 = _new_math(nodes, 'SUBTRACT', (3400, -780), use_clamp=True); inv_f02.inputs[0].default_value = 1.0; links.new(fresnel02, inv_f02.inputs[1])
    atmo_a_h = _new_math(nodes, 'MULTIPLY', (3400, -860)); links.new(val_atmo_a.outputs[0], atmo_a_h.inputs[0]); atmo_a_h.inputs[1].default_value = 0.5
    cam_f02_term = _new_math(nodes, 'MULTIPLY', (3560, -820)); links.new(inv_f02.outputs[0], cam_f02_term.inputs[0]); links.new(atmo_a_h.outputs[0], cam_f02_term.inputs[1])

    na_s1 = _new_math(nodes, 'ADD', (3960, -620)); links.new(val_atmo_a.outputs[0], na_s1.inputs[0]); links.new(sun_f6_term.outputs[0], na_s1.inputs[1])
    na_s2 = _new_math(nodes, 'ADD', (4100, -620)); links.new(na_s1.outputs[0], na_s2.inputs[0]); links.new(cam_f6_term.outputs[0], na_s2.inputs[1])
    new_atmo_a = _new_math(nodes, 'SUBTRACT', (4240, -620), use_clamp=True); links.new(na_s2.outputs[0], new_atmo_a.inputs[0]); links.new(cam_f02_term.outputs[0], new_atmo_a.inputs[1])

    cloud_alpha = _new_math(nodes, 'MAXIMUM', (4400, -1120), use_clamp=True)
    links.new(new_atmo_a.outputs[0], cloud_alpha.inputs[0])
    links.new(cloud_map_a.outputs[0], cloud_alpha.inputs[1])

    cloud_max_rgb = _new_vmath(nodes, 'MAXIMUM', (3620, -1300))
    links.new(eff_atmo_rgb, cloud_max_rgb.inputs[0])
    links.new(cloud_map_rgb.outputs['Vector'], cloud_max_rgb.inputs[1])

    mix_cl_tint = nodes.new('ShaderNodeMix'); mix_cl_tint.location = (3820, -1300)
    cloud_col_tinted = _link_mix_rgba(links, mix_cl_tint, 'MIX', val_cloud_col_fac.outputs[0], cloud_max_rgb.outputs['Vector'], eff_atmo_rgb, clamp_result=True)

    c_bright = _new_vmath(nodes, 'SCALE', (2540, 500)); links.new(surface_with_ice.outputs['Vector'], c_bright.inputs[0]); links.new(val_val.outputs[0], c_bright.inputs['Scale'])
    c_sub = _new_vmath(nodes, 'SUBTRACT', (2680, 500)); links.new(c_bright.outputs['Vector'], c_sub.inputs[0]); c_sub.inputs[1].default_value = (0.5, 0.5, 0.5)
    c_mul_c = _new_vmath(nodes, 'SCALE', (2820, 500)); links.new(c_sub.outputs['Vector'], c_mul_c.inputs[0]); links.new(val_contrast.outputs[0], c_mul_c.inputs['Scale'])
    c_add_c = _new_vmath(nodes, 'ADD', (2960, 500)); links.new(c_mul_c.outputs['Vector'], c_add_c.inputs[0]); c_add_c.inputs[1].default_value = (0.5, 0.5, 0.5)

    hue_rad = _new_math(nodes, 'RADIANS', (2800, 680)); links.new(val_hue.outputs[0], hue_rad.inputs[0])
    hue_neg = _new_math(nodes, 'MULTIPLY', (2960, 680)); links.new(hue_rad.outputs[0], hue_neg.inputs[0]); hue_neg.inputs[1].default_value = -1.0

    cm_node = nodes.new('ShaderNodeGroup')
    cm_node.node_tree = utils._get_or_create_colormatrix_group()
    cm_node.name = "X4_Surface_ColorMatrix"
    cm_node.location = (3140, 500)
    links.new(c_add_c.outputs['Vector'], cm_node.inputs['Color'])
    cm_node.inputs['Brightness'].default_value = 1.0
    links.new(val_sat.outputs[0], cm_node.inputs['Saturation'])
    links.new(hue_neg.outputs[0], cm_node.inputs['HueRad'])

    cl_sh_ang_mix = nodes.new('ShaderNodeMix'); cl_sh_ang_mix.location = (3560, 320)
    cl_sh_ang = _link_mix_float(links, cl_sh_ang_mix, ndotl_pos.outputs[0], 0.85, 0.35)
    cl_shadow_amt = _new_math(nodes, 'MULTIPLY', (3740, 320), use_clamp=True)
    links.new(cloud_map_a.outputs[0], cl_shadow_amt.inputs[0])
    links.new(cl_sh_ang, cl_shadow_amt.inputs[1])
    cl_shadow_mul = _new_math(nodes, 'SUBTRACT', (3900, 320), use_clamp=True)
    cl_shadow_mul.inputs[0].default_value = 1.0
    links.new(cl_shadow_amt.outputs[0], cl_shadow_mul.inputs[1])

    uv_norm = _make_uv_transform(nodes, links, u_raw, v_raw, 1.0, 1.0, val_diff_u.outputs[0], 0.0, loc=(0, -850))
    links.new(uv_norm, t_norm.inputs['Vector'])

    uv_ndet = _make_uv_transform(
        nodes, links, u_raw, v_raw, val_norm_det_u.outputs[0], val_norm_det_v.outputs[0],
        val_det_u.outputs[0], val_det_v.outputs[0], loc=(0, -1150)
    )
    links.new(uv_ndet, t_norm_det.inputs['Vector'])

    land_ice_mask = _new_math(nodes, 'MULTIPLY', (640, -720), use_clamp=True)
    links.new(is_land.outputs[0], land_ice_mask.inputs[0])
    links.new(inv_ice.outputs[0], land_ice_mask.inputs[1])

    n_len = _new_vmath(nodes, 'LENGTH', (640, -820)); links.new(t_norm.outputs['Color'], n_len.inputs[0])
    n_act = _new_math(nodes, 'GREATER_THAN', (780, -820)); links.new(n_len.outputs['Value'], n_act.inputs[0]); n_act.inputs[1].default_value = 0.05
    n_s1 = _new_math(nodes, 'MULTIPLY', (920, -820)); links.new(val_norm_str.outputs[0], n_s1.inputs[0]); links.new(n_act.outputs[0], n_s1.inputs[1])
    n_eff = _new_math(nodes, 'MULTIPLY', (1060, -820)); links.new(n_s1.outputs[0], n_eff.inputs[0]); links.new(land_ice_mask.outputs[0], n_eff.inputs[1])

    nmap = nodes.new('ShaderNodeNormalMap'); nmap.location = (1240, -850)
    links.new(t_norm.outputs['Color'], nmap.inputs['Color'])
    links.new(n_eff.outputs[0], nmap.inputs['Strength'])

    nd_len = _new_vmath(nodes, 'LENGTH', (640, -1120)); links.new(t_norm_det.outputs['Color'], nd_len.inputs[0])
    nd_act = _new_math(nodes, 'GREATER_THAN', (780, -1120)); links.new(nd_len.outputs['Value'], nd_act.inputs[0]); nd_act.inputs[1].default_value = 0.05
    nd_s1 = _new_math(nodes, 'MULTIPLY', (920, -1120)); links.new(val_norm_det_str.outputs[0], nd_s1.inputs[0]); links.new(nd_act.outputs[0], nd_s1.inputs[1])
    nd_eff = _new_math(nodes, 'MULTIPLY', (1060, -1120)); links.new(nd_s1.outputs[0], nd_eff.inputs[0]); links.new(land_ice_mask.outputs[0], nd_eff.inputs[1])

    nmap_det = nodes.new('ShaderNodeNormalMap'); nmap_det.location = (1240, -1150)
    links.new(t_norm_det.outputs['Color'], nmap_det.inputs['Color'])
    links.new(nd_eff.outputs[0], nmap_det.inputs['Strength'])

    geom_n = nodes.new('ShaderNodeNewGeometry'); geom_n.location = (1240, -1000)
    nd_delta = _new_vmath(nodes, 'SUBTRACT', (1420, -1120)); links.new(nmap_det.outputs['Normal'], nd_delta.inputs[0]); links.new(geom_n.outputs['Normal'], nd_delta.inputs[1])
    n_add = _new_vmath(nodes, 'ADD', (1580, -980)); links.new(nmap.outputs['Normal'], n_add.inputs[0]); links.new(nd_delta.outputs['Vector'], n_add.inputs[1])
    n_norm = _new_vmath(nodes, 'NORMALIZE', (1740, -980)); links.new(n_add.outputs['Vector'], n_norm.inputs[0])

    strauss_grp = nodes.new('ShaderNodeGroup')
    strauss_grp.node_tree = utils.get_or_create_planet_strauss_compositor_group()
    strauss_grp.name = "X4_Strauss_Compositor"
    strauss_grp.location = (4920, 120)
    links.new(cm_node.outputs['Color'], strauss_grp.inputs['OutputColor'])
    links.new(n_norm.outputs['Vector'], strauss_grp.inputs['Normal'])
    links.new(sundir_grp.outputs['SunDir'], strauss_grp.inputs['SunDir'])
    links.new(sundir_grp.outputs['LightColor'], strauss_grp.inputs['LightColor'])
    links.new(smoothness_final.outputs[0], strauss_grp.inputs['Smoothness'])
    links.new(metalness_final, strauss_grp.inputs['Metalness'])
    links.new(val_aniso_x.outputs[0], strauss_grp.inputs['AnisoX'])
    links.new(val_aniso_y.outputs[0], strauss_grp.inputs['AnisoY'])
    links.new(atmo_col, strauss_grp.inputs['AtmoCol'])
    links.new(atmo_col_b, strauss_grp.inputs['AtmoColBlue'])
    links.new(val_density.outputs[0], strauss_grp.inputs['fDensity'])
    links.new(city_glow_final.outputs['Vector'], strauss_grp.inputs['NightGlow'])
    links.new(lava_emit.outputs['Vector'], strauss_grp.inputs['DirectEmit'])
    links.new(cl_shadow_mul.outputs[0], strauss_grp.inputs['CloudShadow'])
    links.new(cloud_col_tinted, strauss_grp.inputs['CloudRGB'])
    links.new(cloud_alpha.outputs[0], strauss_grp.inputs['CloudAlpha'])

    surf_emit = nodes.new('ShaderNodeEmission'); surf_emit.location = (5260, 120)
    links.new(strauss_grp.outputs['LinearColor'], surf_emit.inputs['Color'])
    surf_emit.inputs['Strength'].default_value = 1.0

    node_out = nodes.new('ShaderNodeOutputMaterial'); node_out.location = (5500, 120)
    links.new(surf_emit.outputs['Emission'], node_out.inputs['Surface'])
    return mat


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    mat.use_nodes = True
    mat["x4_shader"] = "p1_planet_earthlike_mv"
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

    val_marker = nodes.new('ShaderNodeValue')
    val_marker.name = "X4_EarthlikeMV_V3_Marker"
    val_marker.outputs[0].default_value = 1.0

    val_anim_uv0 = nodes.new('ShaderNodeValue'); val_anim_uv0.name = "animate_uv0_Value"; val_anim_uv0.outputs[0].default_value = xf('animate_uv0', 1.0)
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

    val_city_str = nodes.new('ShaderNodeValue'); val_city_str.name = "citymapStr_Value"; val_city_str.outputs[0].default_value = xf('citymapstr', 1.0)
    val_city_u = nodes.new('ShaderNodeValue'); val_city_u.name = "citymap_tiling_Value"; val_city_u.outputs[0].default_value = xf('citymap_tiling', 1.0)
    val_city_v = nodes.new('ShaderNodeValue'); val_city_v.name = "citymap_tiling_v_Value"; val_city_v.outputs[0].default_value = xf('citymap_tiling_v', 1.0)
    val_city_lvl = nodes.new('ShaderNodeValue'); val_city_lvl.name = "citylevel_Value"; val_city_lvl.outputs[0].default_value = xf('citylevel', 0.15)
    val_glow_str = nodes.new('ShaderNodeValue'); val_glow_str.name = "color_glowStr_Value"; val_glow_str.outputs[0].default_value = xf('color_glowstr', 1.0)

    val_norm_str = nodes.new('ShaderNodeValue'); val_norm_str.name = "NormalStr_Value"; val_norm_str.outputs[0].default_value = xf('normalstr', 1.0)
    val_norm_det_str = nodes.new('ShaderNodeValue'); val_norm_det_str.name = "NormalDetailStr_Value"; val_norm_det_str.outputs[0].default_value = xf('normal_detailstr', 1.0)
    val_norm_det_u = nodes.new('ShaderNodeValue'); val_norm_det_u.name = "NormalDetailTilingU_Value"; val_norm_det_u.outputs[0].default_value = xf('normal_detail_tiling', 3.0)
    val_norm_det_v = nodes.new('ShaderNodeValue'); val_norm_det_v.name = "NormalDetailTilingV_Value"; val_norm_det_v.outputs[0].default_value = xf('normal_detail_tiling_v', 3.0)
    val_env_str = nodes.new('ShaderNodeValue'); val_env_str.name = "environmentStr_Value"; val_env_str.outputs[0].default_value = xf('environmentstr', 1.0)

    val_hue = nodes.new('ShaderNodeValue'); val_hue.name = "base_hue_Value"; val_hue.outputs[0].default_value = xf('base_hue_shift', 0.0)
    val_sat = nodes.new('ShaderNodeValue'); val_sat.name = "base_sat_Value"; val_sat.outputs[0].default_value = xf('base_saturation_shift', 1.0)
    val_val = nodes.new('ShaderNodeValue'); val_val.name = "base_val_Value"; val_val.outputs[0].default_value = xf('base_brightness_shift', 1.0)
    val_contrast = nodes.new('ShaderNodeValue'); val_contrast.name = "base_contrast_Value"; val_contrast.outputs[0].default_value = xf('base_contrast_shift', 1.0)

    atmo_rgba = xc('color_atmo', (0.0, 0.0, 0.0, 1.0))
    col_atmo = nodes.new('ShaderNodeRGB'); col_atmo.name = "ColorAtmo_RGB"; col_atmo.outputs[0].default_value = atmo_rgba
    val_atmo_a = nodes.new('ShaderNodeValue'); val_atmo_a.name = "ColorAtmo_Alpha_Value"; val_atmo_a.outputs[0].default_value = atmo_rgba[3]

    val_outer_rad = nodes.new('ShaderNodeValue'); val_outer_rad.name = "fOuterRadius_Value"; val_outer_rad.outputs[0].default_value = xf('fouterradius', 1025.0)
    val_inner_rad = nodes.new('ShaderNodeValue'); val_inner_rad.name = "fInnerRadius_Value"; val_inner_rad.outputs[0].default_value = xf('finnerradius', 1000.0)
    val_density = nodes.new('ShaderNodeValue'); val_density.name = "fDensity_Value"; val_density.outputs[0].default_value = xf('fdensity', 1.0)
    val_scale_depth = nodes.new('ShaderNodeValue'); val_scale_depth.name = "fScaleDepth_Value"; val_scale_depth.outputs[0].default_value = xf('fscaledepth', 0.25)
    val_esun = nodes.new('ShaderNodeValue'); val_esun.name = "m_ESun_Value"; val_esun.outputs[0].default_value = xf('m_esun', 2.0)
    val_kr = nodes.new('ShaderNodeValue'); val_kr.name = "m_Kr_Value"; val_kr.outputs[0].default_value = xf('m_kr', 0.0025)
    val_km = nodes.new('ShaderNodeValue'); val_km.name = "m_Km_Value"; val_km.outputs[0].default_value = xf('m_km', 0.0010)
    val_wave_r = nodes.new('ShaderNodeValue'); val_wave_r.name = "wavelength_red_Value"; val_wave_r.outputs[0].default_value = xf('wavelength_red', 0.65)
    val_wave_g = nodes.new('ShaderNodeValue'); val_wave_g.name = "wavelength_green_Value"; val_wave_g.outputs[0].default_value = xf('wavelength_green', 0.57)
    val_wave_b = nodes.new('ShaderNodeValue'); val_wave_b.name = "wavelength_blue_Value"; val_wave_b.outputs[0].default_value = xf('wavelength_blue', 0.475)

    val_uvoff_str = nodes.new('ShaderNodeValue'); val_uvoff_str.name = "uvoffsetStr_Value"; val_uvoff_str.outputs[0].default_value = xf('uvoffsetstr', 1.0)
    val_uvoff_til_u = nodes.new('ShaderNodeValue'); val_uvoff_til_u.name = "uvoffset_tiling_Value"; val_uvoff_til_u.outputs[0].default_value = xf('uvoffset_tiling', 1.0)
    val_uvoff_til_v = nodes.new('ShaderNodeValue'); val_uvoff_til_v.name = "uvoffset_tiling_v_Value"; val_uvoff_til_v.outputs[0].default_value = xf('uvoffset_tiling_v', 1.0)
    val_blur = nodes.new('ShaderNodeValue'); val_blur.name = "Blur_Value"; val_blur.outputs[0].default_value = xf('blur', 0.0)

    val_moisture_str = nodes.new('ShaderNodeValue'); val_moisture_str.name = "moistureStr_Value"; val_moisture_str.outputs[0].default_value = xf('moisturestr', 1.0)
    val_moisture_til_u = nodes.new('ShaderNodeValue'); val_moisture_til_u.name = "moisture_tiling_Value"; val_moisture_til_u.outputs[0].default_value = xf('moisture_tiling', 1.0)
    val_moisture_til_v = nodes.new('ShaderNodeValue'); val_moisture_til_v.name = "moisture_tiling_v_Value"; val_moisture_til_v.outputs[0].default_value = xf('moisture_tiling_v', 1.0)
    val_cloudiness = nodes.new('ShaderNodeValue'); val_cloudiness.name = "Cloudiness_Value"; val_cloudiness.outputs[0].default_value = xf('cloudiness', 0.5)

    val_cloud_str = nodes.new('ShaderNodeValue'); val_cloud_str.name = "cloudmapStr_Value"; val_cloud_str.outputs[0].default_value = xf('cloudmapstr', 1.0)
    val_cloud_off_u = nodes.new('ShaderNodeValue'); val_cloud_off_u.name = "CloudsDiffOffsetU_Value"; val_cloud_off_u.outputs[0].default_value = xf('cloudsdiffoffsetu', 0.0)
    val_cloud_speed = nodes.new('ShaderNodeValue'); val_cloud_speed.name = "cloud_speed_Value"; val_cloud_speed.outputs[0].default_value = xf('cloud_speed', 0.0012)
    val_cloud_col_fac = nodes.new('ShaderNodeValue'); val_cloud_col_fac.name = "cloud_colorfactor_Value"; val_cloud_col_fac.outputs[0].default_value = xf('cloud_colorfactor', 0.0)

    ui_nodes = [
        val_marker, val_anim_uv0, val_aniso_x, val_aniso_y,
        val_diff_str, val_diff_u, val_det_str, val_det_til_u, val_det_til_v, val_det_u, val_det_v,
        val_polar_scale, val_ice_col_scale, col_water, val_water,
        val_height_str, val_climate_str,
        val_city_str, val_city_u, val_city_v, val_city_lvl, val_glow_str,
        val_norm_str, val_norm_det_str, val_norm_det_u, val_norm_det_v, val_env_str,
        val_hue, val_sat, val_val, val_contrast,
        col_atmo, val_atmo_a,
        val_outer_rad, val_inner_rad, val_density, val_scale_depth, val_esun, val_kr, val_km,
        val_wave_r, val_wave_g, val_wave_b,
        val_uvoff_str, val_uvoff_til_u, val_uvoff_til_v, val_blur,
        val_moisture_str, val_moisture_til_u, val_moisture_til_v, val_cloudiness,
        val_cloud_str, val_cloud_off_u, val_cloud_speed, val_cloud_col_fac,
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
    t_climate = _make_tex_placeholder(nodes, props, root_path, "color_climate_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(0, 480))
    t_climate.extension = 'REPEAT'

    t_city = _make_tex_placeholder(nodes, props, root_path, "citymap_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(400, -100))
    t_glow = _make_tex_placeholder(nodes, props, root_path, "color_glow_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(400, -450))

    t_norm = _make_tex_placeholder(nodes, props, root_path, "normal_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(400, -880))
    t_norm_det = _make_tex_placeholder(nodes, props, root_path, "normal_detail_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(400, -1180))
    for _tn in (t_norm, t_norm_det):
        if _tn.image and not _tn.image.packed_file and (_tn.image.filepath or "").lower().endswith(".dds"):
            try:
                _tn.image.pack()
            except Exception:
                pass

    t_env = _make_tex_placeholder(nodes, props, root_path, "environment_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(-1200, -260))

    t_uvoff = _make_tex_placeholder(nodes, props, root_path, "uvoffset_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(-600, -1050)); t_uvoff.interpolation = 'Cubic'
    t_moist = _make_tex_placeholder(nodes, props, root_path, "moisture_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(-600, -1420)); t_moist.interpolation = 'Cubic'
    t_cloudmap = _make_tex_placeholder(nodes, props, root_path, "cloudmap_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(1100, -1050)); t_cloudmap.interpolation = 'Cubic'

    has_flags = {
        "Has_Diff_Value": t_diff,
        "Has_DiffDetail_Value": t_det,
        "Has_Polar_Value": t_polar,
        "Has_Height_Value": t_height,
        "Has_Climate_Value": t_climate,
        "Has_City_Value": t_city,
        "Has_Glow_Value": t_glow,
        "Has_UvOffset_Value": t_uvoff,
        "Has_Moisture_Value": t_moist,
        "Has_CloudMap_Value": t_cloudmap,
    }
    flag_nodes = {}
    for idx, (fname, tex_n) in enumerate(has_flags.items()):
        fn = nodes.new('ShaderNodeValue')
        fn.name = fname
        fn.outputs[0].default_value = 1.0 if tex_n.image is not None else 0.0
        fn.location = (-2600, -600 - idx * 38)
        flag_nodes[fname] = fn

    uv_node = nodes.new('ShaderNodeTexCoord'); uv_node.location = (-2200, 620)
    raw_uv0 = uv_node.outputs['UV']
    links.new(raw_uv0, t_env.inputs['Vector'])

    sep_uv0_raw = nodes.new('ShaderNodeSeparateXYZ'); sep_uv0_raw.location = (-2040, 620)
    links.new(raw_uv0, sep_uv0_raw.inputs[0])

    surf_rot_0 = _new_math(nodes, 'MULTIPLY', (-2220, 460)); links.new(val_cloud_speed.outputs[0], surf_rot_0.inputs[0]); surf_rot_0.inputs[1].default_value = 0.5
    surf_rot_1 = _new_math(nodes, 'MULTIPLY', (-2080, 460)); links.new(surf_rot_0.outputs[0], surf_rot_1.inputs[0]); links.new(val_anim_uv0.outputs[0], surf_rot_1.inputs[1])
    surf_u_anim = _new_math(nodes, 'MULTIPLY', (-1940, 460)); links.new(time_node.outputs[0], surf_u_anim.inputs[0]); links.new(surf_rot_1.outputs[0], surf_u_anim.inputs[1])

    u0 = _new_math(nodes, 'ADD', (-1800, 620)); links.new(sep_uv0_raw.outputs[0], u0.inputs[0]); links.new(surf_u_anim.outputs[0], u0.inputs[1])
    v0 = sep_uv0_raw.outputs[1]

    comb_uv0 = nodes.new('ShaderNodeCombineXYZ'); comb_uv0.location = (-1660, 620)
    links.new(u0.outputs[0], comb_uv0.inputs[0]); links.new(v0, comb_uv0.inputs[1])
    io_uv0 = comb_uv0.outputs['Vector']

    if utils.mat_has_uv_layer(mat, "uv2"):
        uv2_node = nodes.new('ShaderNodeUVMap'); uv2_node.uv_map = "uv2"; uv2_node.location = (-2200, -1100)
        io_uv1 = uv2_node.outputs['UV']
    else:
        io_uv1 = raw_uv0

    sep_uv1 = nodes.new('ShaderNodeSeparateXYZ'); sep_uv1.location = (-2020, -1100)
    links.new(io_uv1, sep_uv1.inputs[0])
    u1_raw = sep_uv1.outputs[0]
    v1_raw = sep_uv1.outputs[1]

    if utils.mat_has_vcol_layer(mat, "col"):
        attr_col = nodes.new('ShaderNodeAttribute'); attr_col.attribute_name = "col"; attr_col.location = (-2200, 220)
        sep_vcol = nodes.new('ShaderNodeSeparateColor'); sep_vcol.location = (-2020, 220)
        links.new(attr_col.outputs['Color'], sep_vcol.inputs[0])
        vcol_r = _get_sep_channel(sep_vcol, 'Red')
    else:
        vcol_fb = nodes.new('ShaderNodeValue'); vcol_fb.name = "VCol_Fallback"; vcol_fb.outputs[0].default_value = 1.0; vcol_fb.location = (-2020, 220)
        vcol_r = vcol_fb.outputs[0]

    uv_diff = _make_uv_transform(nodes, links, u0.outputs[0], v0, 1.0, 1.0, val_diff_u.outputs[0], 0.0, loc=(-1520, 900))
    links.new(uv_diff, t_diff.inputs['Vector'])

    diff_scaled = _new_vmath(nodes, 'SCALE', (-900, 900))
    links.new(t_diff.outputs['Color'], diff_scaled.inputs[0]); links.new(val_diff_str.outputs[0], diff_scaled.inputs['Scale'])
    mix_has_diff = nodes.new('ShaderNodeMix'); mix_has_diff.location = (-740, 900)
    base_diff_vec = _link_mix_rgba(links, mix_has_diff, 'MIX', flag_nodes["Has_Diff_Value"].outputs[0], (0.5, 0.5, 0.5, 1.0), diff_scaled.outputs['Vector'])

    uv_det = _make_uv_transform(nodes, links, u0.outputs[0], v0, val_det_til_u.outputs[0], val_det_til_v.outputs[0], val_det_u.outputs[0], val_det_v.outputs[0], loc=(-1520, 520))
    links.new(uv_det, t_det.inputs['Vector'])

    det_str2 = _new_math(nodes, 'MULTIPLY', (-1380, 360)); links.new(val_det_str.outputs[0], det_str2.inputs[0]); links.new(vcol_r, det_str2.inputs[1])
    det_scaled = _new_vmath(nodes, 'SCALE', (-900, 520)); links.new(t_det.outputs['Color'], det_scaled.inputs[0]); links.new(det_str2.outputs[0], det_scaled.inputs['Scale'])
    det_cstr_raw = _new_math(nodes, 'ADD', (-900, 360)); links.new(val_diff_str.outputs[0], det_cstr_raw.inputs[0]); links.new(det_str2.outputs[0], det_cstr_raw.inputs[1])
    det_cstr = _new_math(nodes, 'MAXIMUM', (-740, 360)); links.new(det_cstr_raw.outputs[0], det_cstr.inputs[0]); det_cstr.inputs[1].default_value = 0.0001
    det_inv = _new_math(nodes, 'DIVIDE', (-580, 360)); det_inv.inputs[0].default_value = 1.0; links.new(det_cstr.outputs[0], det_inv.inputs[1])

    det_sum = _new_vmath(nodes, 'ADD', (-740, 520)); links.new(base_diff_vec, det_sum.inputs[0]); links.new(det_scaled.outputs['Vector'], det_sum.inputs[1])
    det_normed = _new_vmath(nodes, 'SCALE', (-580, 520)); links.new(det_sum.outputs['Vector'], det_normed.inputs[0]); links.new(det_inv.outputs[0], det_normed.inputs['Scale'])
    mix_det = nodes.new('ShaderNodeMix'); mix_det.location = (-400, 700)
    diff_raw = _link_mix_rgba(links, mix_det, 'MIX', flag_nodes["Has_DiffDetail_Value"].outputs[0], base_diff_vec, det_normed.outputs['Vector'])

    sat_lo = _new_vmath(nodes, 'MAXIMUM', (-240, 700)); links.new(diff_raw, sat_lo.inputs[0]); sat_lo.inputs[1].default_value = (0.0, 0.0, 0.0)
    sat_hi = _new_vmath(nodes, 'MINIMUM', (-100, 700)); links.new(sat_lo.outputs['Vector'], sat_hi.inputs[0]); sat_hi.inputs[1].default_value = (1.0, 1.0, 1.0)
    color_base_diff = sat_hi.outputs['Vector']

    sep_diff = nodes.new('ShaderNodeSeparateColor'); sep_diff.location = (60, 700)
    links.new(color_base_diff, sep_diff.inputs[0])
    diff_r = _get_sep_channel(sep_diff, 'Red')

    links.new(io_uv0, t_polar.inputs['Vector'])
    polar_rgb = _new_vmath(nodes, 'SCALE', (-740, 220))
    links.new(t_polar.outputs['Color'], polar_rgb.inputs[0]); links.new(val_ice_col_scale.outputs[0], polar_rgb.inputs['Scale'])

    ps_sign = _new_math(nodes, 'SIGN', (-900, 40)); links.new(val_polar_scale.outputs[0], ps_sign.inputs[0])
    r_p02 = _new_math(nodes, 'ADD', (-900, -60)); links.new(diff_r, r_p02.inputs[0]); r_p02.inputs[1].default_value = 0.2
    r_p02_sc = _new_math(nodes, 'MULTIPLY', (-740, -60)); links.new(r_p02.outputs[0], r_p02_sc.inputs[0]); r_p02_sc.inputs[1].default_value = 0.2
    p_bias = _new_math(nodes, 'MULTIPLY', (-580, -20)); links.new(r_p02_sc.outputs[0], p_bias.inputs[0]); links.new(ps_sign.outputs[0], p_bias.inputs[1])
    p_metric = _new_math(nodes, 'ADD', (-420, 60)); links.new(t_polar.outputs['Alpha'], p_metric.inputs[0]); links.new(p_bias.outputs[0], p_metric.inputs[1])

    ps_e0 = _new_math(nodes, 'SUBTRACT', (-580, 120)); links.new(val_polar_scale.outputs[0], ps_e0.inputs[0]); ps_e0.inputs[1].default_value = 0.01
    ice_sm = _make_smoothstep(nodes, links, ps_e0.outputs[0], val_polar_scale.outputs[0], p_metric.outputs[0], loc=(-240, 60))
    ps_lt1 = _new_math(nodes, 'LESS_THAN', (-240, 180)); links.new(val_polar_scale.outputs[0], ps_lt1.inputs[0]); ps_lt1.inputs[1].default_value = 0.99999
    ice_p1 = _new_math(nodes, 'MULTIPLY', (-60, 80), use_clamp=True); links.new(ice_sm, ice_p1.inputs[0]); links.new(ps_lt1.outputs[0], ice_p1.inputs[1])
    ice_polar = _new_math(nodes, 'MULTIPLY', (100, 80), use_clamp=True); links.new(ice_p1.outputs[0], ice_polar.inputs[0]); links.new(flag_nodes["Has_Polar_Value"].outputs[0], ice_polar.inputs[1])
    inv_ice_polar = _new_math(nodes, 'SUBTRACT', (260, 80), use_clamp=True); inv_ice_polar.inputs[0].default_value = 1.0; links.new(ice_polar.outputs[0], inv_ice_polar.inputs[1])

    ice_p_15 = _new_math(nodes, 'MULTIPLY', (260, 220)); links.new(ice_polar.outputs[0], ice_p_15.inputs[0]); ice_p_15.inputs[1].default_value = 1.5
    polar_init = _new_vmath(nodes, 'SCALE', (420, 220)); links.new(polar_rgb.outputs['Vector'], polar_init.inputs[0]); links.new(ice_p_15.outputs[0], polar_init.inputs['Scale'])

    is_under = _new_math(nodes, 'LESS_THAN', (260, 740)); links.new(diff_r, is_under.inputs[0]); links.new(val_water.outputs[0], is_under.inputs[1])
    is_land = _new_math(nodes, 'SUBTRACT', (420, 740), use_clamp=True); is_land.inputs[0].default_value = 1.0; links.new(is_under.outputs[0], is_land.inputs[1])

    r_152 = _new_math(nodes, 'MULTIPLY', (420, 1080)); links.new(diff_r, r_152.inputs[0]); r_152.inputs[1].default_value = 1.52
    wl_201 = _new_math(nodes, 'SUBTRACT', (420, 980)); wl_201.inputs[0].default_value = 2.01; links.new(val_water.outputs[0], wl_201.inputs[1])
    w_fac_raw = _new_math(nodes, 'ADD', (580, 1040)); links.new(wl_201.outputs[0], w_fac_raw.inputs[0]); links.new(r_152.outputs[0], w_fac_raw.inputs[1])
    w_fac = _new_math(nodes, 'MAXIMUM', (720, 1040)); links.new(w_fac_raw.outputs[0], w_fac.inputs[0]); w_fac.inputs[1].default_value = 1.0
    w_deep = _new_vmath(nodes, 'SCALE', (880, 1040)); links.new(col_water.outputs[0], w_deep.inputs[0]); links.new(w_fac.outputs[0], w_deep.inputs['Scale'])

    wl_085 = _new_math(nodes, 'MULTIPLY', (580, 900)); links.new(val_water.outputs[0], wl_085.inputs[0]); wl_085.inputs[1].default_value = 0.85
    sh_d = _new_math(nodes, 'SUBTRACT', (720, 900)); links.new(diff_r, sh_d.inputs[0]); links.new(wl_085.outputs[0], sh_d.inputs[1])
    sh_p = _new_math(nodes, 'MAXIMUM', (880, 900)); links.new(sh_d.outputs[0], sh_p.inputs[0]); sh_p.inputs[1].default_value = 0.0
    sh_tint = _new_vmath(nodes, 'SCALE', (1040, 900)); sh_tint.inputs[0].default_value = (1.0, 1.0, 0.5); links.new(sh_p.outputs[0], sh_tint.inputs['Scale'])

    ocean_0 = _new_vmath(nodes, 'ADD', (1200, 980)); links.new(w_deep.outputs['Vector'], ocean_0.inputs[0]); links.new(sh_tint.outputs['Vector'], ocean_0.inputs[1])
    ocean_rgb = _new_vmath(nodes, 'ADD', (1360, 980)); links.new(polar_init.outputs['Vector'], ocean_rgb.inputs[0]); links.new(ocean_0.outputs['Vector'], ocean_rgb.inputs[1])

    land_start = _new_vmath(nodes, 'ADD', (580, 660)); links.new(polar_init.outputs['Vector'], land_start.inputs[0]); links.new(color_base_diff, land_start.inputs[1])

    h_num = _new_math(nodes, 'SUBTRACT', (-320, 860)); links.new(diff_r, h_num.inputs[0]); links.new(val_water.outputs[0], h_num.inputs[1])
    h_den_r = _new_math(nodes, 'SUBTRACT', (-320, 760)); h_den_r.inputs[0].default_value = 1.0; links.new(val_water.outputs[0], h_den_r.inputs[1])
    h_den = _new_math(nodes, 'MAXIMUM', (-180, 760)); links.new(h_den_r.outputs[0], h_den.inputs[0]); h_den.inputs[1].default_value = 0.0001
    h_u = _new_math(nodes, 'DIVIDE', (-40, 820), use_clamp=True); links.new(h_num.outputs[0], h_u.inputs[0]); links.new(h_den.outputs[0], h_u.inputs[1])
    comb_h_uv = nodes.new('ShaderNodeCombineXYZ'); comb_h_uv.location = (100, 820)
    links.new(h_u.outputs[0], comb_h_uv.inputs[0]); comb_h_uv.inputs[1].default_value = 0.5
    links.new(comb_h_uv.outputs[0], t_height.inputs['Vector'])

    h_w = _new_math(nodes, 'MULTIPLY', (320, 860), use_clamp=True); links.new(val_height_str.outputs[0], h_w.inputs[0]); links.new(flag_nodes["Has_Height_Value"].outputs[0], h_w.inputs[1])
    mix_h_col = nodes.new('ShaderNodeMix'); mix_h_col.location = (480, 820)
    height_col = _link_mix_rgba(links, mix_h_col, 'MIX', h_w.outputs[0], (1.0, 1.0, 1.0, 1.0), t_height.outputs['Color'])

    land_after_h = _new_vmath(nodes, 'MULTIPLY', (740, 700)); links.new(land_start.outputs['Vector'], land_after_h.inputs[0]); links.new(height_col, land_after_h.inputs[1])

    clim_u = _new_math(nodes, 'MULTIPLY', (-320, 520)); links.new(u0.outputs[0], clim_u.inputs[0]); clim_u.inputs[1].default_value = 2.0
    v_sub05 = _new_math(nodes, 'SUBTRACT', (-480, 420)); links.new(v0, v_sub05.inputs[0]); v_sub05.inputs[1].default_value = 0.5
    v_sgn = _new_math(nodes, 'SIGN', (-340, 420)); links.new(v_sub05.outputs[0], v_sgn.inputs[0])
    ps_h = _new_math(nodes, 'MULTIPLY', (-480, 320)); links.new(val_polar_scale.outputs[0], ps_h.inputs[0]); ps_h.inputs[1].default_value = 0.5
    ps_sh = _new_math(nodes, 'SUBTRACT', (-340, 320)); ps_sh.inputs[0].default_value = 0.5; links.new(ps_h.outputs[0], ps_sh.inputs[1])
    v_del = _new_math(nodes, 'MULTIPLY', (-200, 360)); links.new(v_sgn.outputs[0], v_del.inputs[0]); links.new(ps_sh.outputs[0], v_del.inputs[1])
    clim_v = _new_math(nodes, 'ADD', (-60, 420)); links.new(v0, clim_v.inputs[0]); links.new(v_del.outputs[0], clim_v.inputs[1])
    comb_c_uv = nodes.new('ShaderNodeCombineXYZ'); comb_c_uv.location = (80, 480)
    links.new(clim_u.outputs[0], comb_c_uv.inputs[0]); links.new(clim_v.outputs[0], comb_c_uv.inputs[1])
    links.new(comb_c_uv.outputs[0], t_climate.inputs['Vector'])

    clim_blended = _make_blend_climate(nodes, links, land_after_h.outputs['Vector'], t_climate.outputs['Color'], loc=(900, 620))
    c_w = _new_math(nodes, 'MULTIPLY', (1340, 740), use_clamp=True); links.new(val_climate_str.outputs[0], c_w.inputs[0]); links.new(flag_nodes["Has_Climate_Value"].outputs[0], c_w.inputs[1])
    mix_clim = nodes.new('ShaderNodeMix'); mix_clim.location = (1640, 620)
    land_after_clim = _link_mix_rgba(links, mix_clim, 'MIX', c_w.outputs[0], land_after_h.outputs['Vector'], clim_blended)

    uv_city = _make_uv_transform(nodes, links, u0.outputs[0], v0, val_city_u.outputs[0], val_city_v.outputs[0], val_det_u.outputs[0], val_det_v.outputs[0], loc=(0, -140))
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
    city_half = _new_math(nodes, 'MULTIPLY', (680, -40)); links.new(val_city_str.outputs[0], city_half.inputs[0]); city_half.inputs[1].default_value = 0.5
    city_rgb = _new_vmath(nodes, 'SCALE', (840, -140)); links.new(city_sum.outputs['Vector'], city_rgb.inputs[0]); links.new(city_half.outputs[0], city_rgb.inputs['Scale'])

    city_a = _new_math(nodes, 'MULTIPLY', (680, -320)); links.new(t_city_25.outputs['Alpha'], city_a.inputs[0]); links.new(t_city_35.outputs['Alpha'], city_a.inputs[1])
    glow_thresh = _new_math(nodes, 'SUBTRACT', (680, -460)); glow_thresh.inputs[0].default_value = 1.0; links.new(val_city_lvl.outputs[0], glow_thresh.inputs[1])
    glow_pop = _new_math(nodes, 'GREATER_THAN', (840, -460)); links.new(t_glow.outputs['Alpha'], glow_pop.inputs[0]); links.new(glow_thresh.outputs[0], glow_pop.inputs[1])
    city_pop_a = _new_math(nodes, 'MULTIPLY', (980, -340)); links.new(glow_pop.outputs[0], city_pop_a.inputs[0]); links.new(city_a.outputs[0], city_pop_a.inputs[1])
    city_gt04 = _new_math(nodes, 'GREATER_THAN', (1120, -340)); links.new(city_pop_a.outputs[0], city_gt04.inputs[0]); city_gt04.inputs[1].default_value = 0.04
    city_day_mask = _new_math(nodes, 'MULTIPLY', (1260, -340)); links.new(city_gt04.outputs[0], city_day_mask.inputs[0]); links.new(flag_nodes["Has_City_Value"].outputs[0], city_day_mask.inputs[1])

    city_over = _make_x4_blend_overlay(nodes, links, land_after_clim, city_rgb.outputs['Vector'], loc=(1820, 560))
    mix_land_city = nodes.new('ShaderNodeMix'); mix_land_city.location = (2540, 620)
    land_rgb = _link_mix_rgba(links, mix_land_city, 'MIX', city_day_mask.outputs[0], land_after_clim, city_over)

    mix_surf = nodes.new('ShaderNodeMix'); mix_surf.location = (2740, 740)
    surf_pre_ice = _link_mix_rgba(links, mix_surf, 'MIX', is_under.outputs[0], land_rgb, ocean_rgb.outputs['Vector'])

    sep_hcol = nodes.new('ShaderNodeSeparateColor'); sep_hcol.location = (640, 860)
    links.new(t_height.outputs['Color'], sep_hcol.inputs[0])
    mtn_sm = _make_smoothstep(nodes, links, 0.8, 0.99, _get_sep_channel(sep_hcol, 'Blue'), loc=(820, 860))
    mtn_1 = _new_math(nodes, 'MULTIPLY', (1000, 860)); links.new(mtn_sm, mtn_1.inputs[0]); links.new(is_land.outputs[0], mtn_1.inputs[1])
    mtn_2 = _new_math(nodes, 'MULTIPLY', (1140, 860)); links.new(mtn_1.outputs[0], mtn_2.inputs[0]); links.new(flag_nodes["Has_Height_Value"].outputs[0], mtn_2.inputs[1])
    mtn_snow = _new_math(nodes, 'MULTIPLY', (1280, 860)); links.new(mtn_2.outputs[0], mtn_snow.inputs[0]); links.new(flag_nodes["Has_Polar_Value"].outputs[0], mtn_snow.inputs[1])

    ice_final = _new_math(nodes, 'ADD', (2740, 320), use_clamp=True); links.new(ice_polar.outputs[0], ice_final.inputs[0]); links.new(mtn_snow.outputs[0], ice_final.inputs[1])
    inv_ice_final = _new_math(nodes, 'SUBTRACT', (2900, 320), use_clamp=True); inv_ice_final.inputs[0].default_value = 1.0; links.new(ice_final.outputs[0], inv_ice_final.inputs[1])

    surf_inv_ice = _new_vmath(nodes, 'SCALE', (2920, 740)); links.new(surf_pre_ice, surf_inv_ice.inputs[0]); links.new(inv_ice_final.outputs[0], surf_inv_ice.inputs['Scale'])
    ice_f_15 = _new_math(nodes, 'MULTIPLY', (2920, 480)); links.new(ice_final.outputs[0], ice_f_15.inputs[0]); ice_f_15.inputs[1].default_value = 1.5
    polar_final = _new_vmath(nodes, 'SCALE', (3080, 480)); links.new(polar_rgb.outputs['Vector'], polar_final.inputs[0]); links.new(ice_f_15.outputs[0], polar_final.inputs['Scale'])
    output_color = _new_vmath(nodes, 'ADD', (3240, 620)); links.new(surf_inv_ice.outputs['Vector'], output_color.inputs[0]); links.new(polar_final.outputs['Vector'], output_color.inputs[1])

    c_bright = _new_vmath(nodes, 'SCALE', (3400, 620)); links.new(output_color.outputs['Vector'], c_bright.inputs[0]); links.new(val_val.outputs[0], c_bright.inputs['Scale'])
    c_sub = _new_vmath(nodes, 'SUBTRACT', (3540, 620)); links.new(c_bright.outputs['Vector'], c_sub.inputs[0]); c_sub.inputs[1].default_value = (0.5, 0.5, 0.5)
    c_mul_c = _new_vmath(nodes, 'SCALE', (3680, 620)); links.new(c_sub.outputs['Vector'], c_mul_c.inputs[0]); links.new(val_contrast.outputs[0], c_mul_c.inputs['Scale'])
    c_add_c = _new_vmath(nodes, 'ADD', (3820, 620)); links.new(c_mul_c.outputs['Vector'], c_add_c.inputs[0]); c_add_c.inputs[1].default_value = (0.5, 0.5, 0.5)

    hue_rad = _new_math(nodes, 'RADIANS', (3680, 780)); links.new(val_hue.outputs[0], hue_rad.inputs[0])
    hue_neg = _new_math(nodes, 'MULTIPLY', (3820, 780)); links.new(hue_rad.outputs[0], hue_neg.inputs[0]); hue_neg.inputs[1].default_value = -1.0

    cm_node = nodes.new('ShaderNodeGroup')
    cm_node.node_tree = utils._get_or_create_colormatrix_group()
    cm_node.name = "X4_Surface_ColorMatrix"
    cm_node.location = (3980, 620)
    links.new(c_add_c.outputs['Vector'], cm_node.inputs['Color'])
    cm_node.inputs['Brightness'].default_value = 1.0
    links.new(val_sat.outputs[0], cm_node.inputs['Saturation'])
    links.new(hue_neg.outputs[0], cm_node.inputs['HueRad'])

    glow_m1 = _new_math(nodes, 'MULTIPLY', (980, -500)); links.new(glow_pop.outputs[0], glow_m1.inputs[0]); links.new(flag_nodes["Has_City_Value"].outputs[0], glow_m1.inputs[1])
    glow_m2 = _new_math(nodes, 'MULTIPLY', (1120, -500)); links.new(glow_m1.outputs[0], glow_m2.inputs[0]); links.new(flag_nodes["Has_Glow_Value"].outputs[0], glow_m2.inputs[1])
    glow_m3 = _new_math(nodes, 'MULTIPLY', (1260, -500)); links.new(glow_m2.outputs[0], glow_m3.inputs[0]); links.new(is_land.outputs[0], glow_m3.inputs[1])
    glow_m4 = _new_math(nodes, 'MULTIPLY', (1400, -500)); links.new(glow_m3.outputs[0], glow_m4.inputs[0]); links.new(val_glow_str.outputs[0], glow_m4.inputs[1])
    glow_m5 = _new_math(nodes, 'MULTIPLY', (3080, -500)); links.new(glow_m4.outputs[0], glow_m5.inputs[0]); links.new(inv_ice_final.outputs[0], glow_m5.inputs[1])
    night_glow_vec = _new_vmath(nodes, 'SCALE', (3260, -500)); links.new(t_glow.outputs['Color'], night_glow_vec.inputs[0]); links.new(glow_m5.outputs[0], night_glow_vec.inputs['Scale'])

    mix_sm_base = nodes.new('ShaderNodeMix'); mix_sm_base.location = (3240, 380)
    sm_base = _link_mix_float(links, mix_sm_base, is_under.outputs[0], 0.1, 0.85)
    smoothness_final = _new_math(nodes, 'MULTIPLY', (3420, 380), use_clamp=True); links.new(sm_base, smoothness_final.inputs[0]); links.new(inv_ice_final.outputs[0], smoothness_final.inputs[1])
    metalness_final = _new_math(nodes, 'MULTIPLY', (3420, 260), use_clamp=True); links.new(is_under.outputs[0], metalness_final.inputs[0]); metalness_final.inputs[1].default_value = 0.7

    uv_norm = _make_uv_transform(nodes, links, u0.outputs[0], v0, 1.0, 1.0, val_diff_u.outputs[0], 0.0, loc=(0, -880))
    links.new(uv_norm, t_norm.inputs['Vector'])

    t_norm_det_o1 = _sample_tex_instance(nodes, t_norm_det, "TEX_normal_detail_map_OCT1", loc=(400, -1030))
    links.new(uv_det, t_norm_det_o1.inputs['Vector'])

    uv_ndet2 = _make_uv_transform(nodes, links, u0.outputs[0], v0, val_norm_det_u.outputs[0], val_norm_det_v.outputs[0], val_det_u.outputs[0], val_det_v.outputs[0], loc=(0, -1180))
    links.new(uv_ndet2, t_norm_det.inputs['Vector'])

    bump_damp = _new_math(nodes, 'MULTIPLY', (680, -780), use_clamp=True); links.new(is_land.outputs[0], bump_damp.inputs[0]); links.new(inv_ice_polar.outputs[0], bump_damp.inputs[1])

    n_len = _new_vmath(nodes, 'LENGTH', (680, -880)); links.new(t_norm.outputs['Color'], n_len.inputs[0])
    n_act = _new_math(nodes, 'GREATER_THAN', (820, -880)); links.new(n_len.outputs['Value'], n_act.inputs[0]); n_act.inputs[1].default_value = 0.05
    n_s1 = _new_math(nodes, 'MULTIPLY', (960, -880)); links.new(val_norm_str.outputs[0], n_s1.inputs[0]); links.new(n_act.outputs[0], n_s1.inputs[1])
    n_eff = _new_math(nodes, 'MULTIPLY', (1100, -880)); links.new(n_s1.outputs[0], n_eff.inputs[0]); links.new(bump_damp.outputs[0], n_eff.inputs[1])
    nmap = nodes.new('ShaderNodeNormalMap'); nmap.location = (1260, -880); links.new(t_norm.outputs['Color'], nmap.inputs['Color']); links.new(n_eff.outputs[0], nmap.inputs['Strength'])

    nd_len = _new_vmath(nodes, 'LENGTH', (680, -1180)); links.new(t_norm_det.outputs['Color'], nd_len.inputs[0])
    nd_act = _new_math(nodes, 'GREATER_THAN', (820, -1180)); links.new(nd_len.outputs['Value'], nd_act.inputs[0]); nd_act.inputs[1].default_value = 0.05
    nd_gate = _new_math(nodes, 'MULTIPLY', (960, -1180)); links.new(nd_act.outputs[0], nd_gate.inputs[0]); links.new(n_act.outputs[0], nd_gate.inputs[1])
    nd_base = _new_math(nodes, 'MULTIPLY', (1100, -1180)); links.new(val_norm_det_str.outputs[0], nd_base.inputs[0]); links.new(nd_gate.outputs[0], nd_base.inputs[1])
    nd_damped = _new_math(nodes, 'MULTIPLY', (1240, -1180)); links.new(nd_base.outputs[0], nd_damped.inputs[0]); links.new(bump_damp.outputs[0], nd_damped.inputs[1])

    nd_o1_str = _new_math(nodes, 'MULTIPLY', (1380, -1040)); links.new(nd_damped.outputs[0], nd_o1_str.inputs[0]); links.new(val_norm_str.outputs[0], nd_o1_str.inputs[1])
    nmap_o1 = nodes.new('ShaderNodeNormalMap'); nmap_o1.location = (1540, -1040); links.new(t_norm_det_o1.outputs['Color'], nmap_o1.inputs['Color']); links.new(nd_o1_str.outputs[0], nmap_o1.inputs['Strength'])

    nd_o2_str = _new_math(nodes, 'MULTIPLY', (1380, -1240)); links.new(nd_damped.outputs[0], nd_o2_str.inputs[0]); nd_o2_str.inputs[1].default_value = 0.75
    nmap_o2 = nodes.new('ShaderNodeNormalMap'); nmap_o2.location = (1540, -1240); links.new(t_norm_det.outputs['Color'], nmap_o2.inputs['Color']); links.new(nd_o2_str.outputs[0], nmap_o2.inputs['Strength'])

    geom_n = nodes.new('ShaderNodeNewGeometry'); geom_n.location = (1540, -1420)
    d1 = _new_vmath(nodes, 'SUBTRACT', (1740, -1040)); links.new(nmap_o1.outputs['Normal'], d1.inputs[0]); links.new(geom_n.outputs['Normal'], d1.inputs[1])
    d2 = _new_vmath(nodes, 'SUBTRACT', (1740, -1240)); links.new(nmap_o2.outputs['Normal'], d2.inputs[0]); links.new(geom_n.outputs['Normal'], d2.inputs[1])
    n_sum1 = _new_vmath(nodes, 'ADD', (1900, -980)); links.new(nmap.outputs['Normal'], n_sum1.inputs[0]); links.new(d1.outputs['Vector'], n_sum1.inputs[1])
    n_sum2 = _new_vmath(nodes, 'ADD', (2040, -1100)); links.new(n_sum1.outputs['Vector'], n_sum2.inputs[0]); links.new(d2.outputs['Vector'], n_sum2.inputs[1])
    n_final = _new_vmath(nodes, 'NORMALIZE', (2200, -1100)); links.new(n_sum2.outputs['Vector'], n_final.inputs[0])

    sundir_grp = utils.create_planet_sundir_probe(nodes, links, mat, location=(2760, -140))

    rayleigh_grp = nodes.new('ShaderNodeGroup')
    rayleigh_grp.node_tree = utils.get_or_create_planet_rayleigh_group()
    rayleigh_grp.name = "X4_Rayleigh_Atmo"
    rayleigh_grp.location = (3020, -140)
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

    cloud_time = _new_math(nodes, 'MULTIPLY', (-600, -1240)); links.new(time_node.outputs[0], cloud_time.inputs[0]); links.new(val_cloud_speed.outputs[0], cloud_time.inputs[1])

    uv_uvoff = _make_uv_transform(nodes, links, u1_raw, v1_raw, val_uvoff_til_u.outputs[0], val_uvoff_til_v.outputs[0], 0.0, 0.0, loc=(-960, -1050))
    links.new(uv_uvoff, t_uvoff.inputs['Vector'])

    blur_rad = _new_math(nodes, 'MULTIPLY', (-960, -1200), use_clamp=True); links.new(val_blur.outputs[0], blur_rad.inputs[0]); blur_rad.inputs[1].default_value = 0.006
    blur_neg = _new_math(nodes, 'MULTIPLY', (-820, -1200)); links.new(blur_rad.outputs[0], blur_neg.inputs[0]); blur_neg.inputs[1].default_value = -1.0

    uvoff_sum = t_uvoff.outputs['Color']
    blur_offsets = [
        ("TEX_uvoffset_map_B1", (blur_rad.outputs[0], blur_rad.outputs[0]), -880),
        ("TEX_uvoffset_map_B2", (blur_neg.outputs[0], blur_rad.outputs[0]), -960),
        ("TEX_uvoffset_map_B3", (blur_rad.outputs[0], blur_neg.outputs[0]), -1120),
        ("TEX_uvoffset_map_B4", (blur_neg.outputs[0], blur_neg.outputs[0]), -1200),
    ]
    for b_idx, (b_name, (dx_s, dy_s), by) in enumerate(blur_offsets):
        comb_off = nodes.new('ShaderNodeCombineXYZ'); comb_off.location = (-760, by)
        links.new(dx_s, comb_off.inputs[0]); links.new(dy_s, comb_off.inputs[1])
        uv_b = _new_vmath(nodes, 'ADD', (-600, by)); links.new(uv_uvoff, uv_b.inputs[0]); links.new(comb_off.outputs[0], uv_b.inputs[1])
        t_b = _sample_tex_instance(nodes, t_uvoff, b_name, loc=(-440, by)); t_b.interpolation = 'Cubic'
        links.new(uv_b.outputs['Vector'], t_b.inputs['Vector'])
        add_b = _new_vmath(nodes, 'ADD', (-260 - (b_idx % 2) * 20, by)); links.new(uvoff_sum, add_b.inputs[0]); links.new(t_b.outputs['Color'], add_b.inputs[1])
        uvoff_sum = add_b.outputs['Vector']

    uvoff_avg = _new_vmath(nodes, 'SCALE', (-100, -1050)); links.new(uvoff_sum, uvoff_avg.inputs[0]); uvoff_avg.inputs['Scale'].default_value = 0.2
    uvoff_c = _new_vmath(nodes, 'SUBTRACT', (40, -1050)); links.new(uvoff_avg.outputs['Vector'], uvoff_c.inputs[0]); uvoff_c.inputs[1].default_value = (0.5, 0.5, 0.5)
    uvoff_xy = _new_vmath(nodes, 'MULTIPLY', (180, -1050)); links.new(uvoff_c.outputs['Vector'], uvoff_xy.inputs[0]); uvoff_xy.inputs[1].default_value = (2.0, -2.0, 0.0)

    blur_dk = _new_math(nodes, 'MULTIPLY', (-100, -1200)); links.new(val_blur.outputs[0], blur_dk.inputs[0]); blur_dk.inputs[1].default_value = 0.25
    blur_dd = _new_math(nodes, 'ADD', (40, -1200)); blur_dd.inputs[0].default_value = 1.0; links.new(blur_dk.outputs[0], blur_dd.inputs[1])
    blur_damp = _new_math(nodes, 'DIVIDE', (180, -1200)); blur_damp.inputs[0].default_value = 1.0; links.new(blur_dd.outputs[0], blur_damp.inputs[1])

    uvoff_amp1 = _new_math(nodes, 'MULTIPLY', (320, -1180)); links.new(val_uvoff_str.outputs[0], uvoff_amp1.inputs[0]); links.new(flag_nodes["Has_UvOffset_Value"].outputs[0], uvoff_amp1.inputs[1])
    uvoff_amp = _new_math(nodes, 'MULTIPLY', (460, -1180)); links.new(uvoff_amp1.outputs[0], uvoff_amp.inputs[0]); links.new(blur_damp.outputs[0], uvoff_amp.inputs[1])
    uvoff_delta = _new_vmath(nodes, 'SCALE', (600, -1050)); links.new(uvoff_xy.outputs['Vector'], uvoff_delta.inputs[0]); links.new(uvoff_amp.outputs[0], uvoff_delta.inputs['Scale'])

    uv_mv_base = _make_uv_transform(nodes, links, u1_raw, v1_raw, 1.0, 1.0, val_cloud_off_u.outputs[0], 0.0, u_speed_delta=cloud_time.outputs[0], loc=(420, -1320))
    new_uv_mv = _new_vmath(nodes, 'ADD', (760, -1050)); links.new(uv_mv_base, new_uv_mv.inputs[0]); links.new(uvoff_delta.outputs['Vector'], new_uv_mv.inputs[1])

    uv_moist = _make_uv_transform(nodes, links, u0.outputs[0], v0, val_moisture_til_u.outputs[0], val_moisture_til_v.outputs[0], 0.0, 0.0, loc=(-960, -1420))
    links.new(uv_moist, t_moist.inputs['Vector'])

    eq_dist_r = _new_math(nodes, 'SUBTRACT', (-960, -1580)); links.new(v0, eq_dist_r.inputs[0]); eq_dist_r.inputs[1].default_value = 0.5
    eq_dist = _new_math(nodes, 'ABSOLUTE', (-820, -1580)); links.new(eq_dist_r.outputs[0], eq_dist.inputs[0])
    eq_sm = _make_smoothstep(nodes, links, 0.02, 0.0, eq_dist.outputs[0], loc=(-680, -1580))
    eq_fac = _new_math(nodes, 'MULTIPLY', (-520, -1580), use_clamp=True); links.new(eq_sm, eq_fac.inputs[0]); eq_fac.inputs[1].default_value = 0.90

    uv_m_p = _new_vmath(nodes, 'ADD', (-680, -1460)); links.new(uv_moist, uv_m_p.inputs[0]); uv_m_p.inputs[1].default_value = (0.0, 0.015, 0.0)
    uv_m_m = _new_vmath(nodes, 'ADD', (-680, -1680)); links.new(uv_moist, uv_m_m.inputs[0]); uv_m_m.inputs[1].default_value = (0.0, -0.015, 0.0)
    t_moist_p = _sample_tex_instance(nodes, t_moist, "TEX_moisture_map_EQP", loc=(-520, -1460)); t_moist_p.interpolation = 'Cubic'
    t_moist_m = _sample_tex_instance(nodes, t_moist, "TEX_moisture_map_EQM", loc=(-520, -1680)); t_moist_m.interpolation = 'Cubic'
    links.new(uv_m_p.outputs['Vector'], t_moist_p.inputs['Vector'])
    links.new(uv_m_m.outputs['Vector'], t_moist_m.inputs['Vector'])
    m_eq_sum = _new_vmath(nodes, 'ADD', (-360, -1580)); links.new(t_moist_p.outputs['Color'], m_eq_sum.inputs[0]); links.new(t_moist_m.outputs['Color'], m_eq_sum.inputs[1])
    m_eq_avg = _new_vmath(nodes, 'SCALE', (-220, -1580)); links.new(m_eq_sum.outputs['Vector'], m_eq_avg.inputs[0]); m_eq_avg.inputs['Scale'].default_value = 0.5
    mix_moist_eq = nodes.new('ShaderNodeMix'); mix_moist_eq.location = (-80, -1420)
    moist_feathered = _link_mix_rgba(links, mix_moist_eq, 'MIX', eq_fac.outputs[0], t_moist.outputs['Color'], m_eq_avg.outputs['Vector'])

    moist_sc = _new_vmath(nodes, 'SCALE', (80, -1420)); links.new(moist_feathered, moist_sc.inputs[0]); links.new(val_moisture_str.outputs[0], moist_sc.inputs['Scale'])
    mix_moist = nodes.new('ShaderNodeMix'); mix_moist.location = (240, -1420)
    moist_vec = _link_mix_rgba(links, mix_moist, 'MIX', flag_nodes["Has_Moisture_Value"].outputs[0], (1.0, 1.0, 1.0, 1.0), moist_sc.outputs['Vector'])

    sep_moist = nodes.new('ShaderNodeSeparateColor'); sep_moist.location = (420, -1420)
    links.new(moist_vec, sep_moist.inputs[0])
    m_r = _get_sep_channel(sep_moist, 'Red')
    m_g = _get_sep_channel(sep_moist, 'Green')
    m_b = _get_sep_channel(sep_moist, 'Blue')

    c_pos = _new_math(nodes, 'MAXIMUM', (420, -1580)); links.new(val_cloudiness.outputs[0], c_pos.inputs[0]); c_pos.inputs[1].default_value = 0.0
    c_pow15 = _new_math(nodes, 'POWER', (580, -1580)); links.new(c_pos.outputs[0], c_pow15.inputs[0]); c_pow15.inputs[1].default_value = 1.5
    c_pow2 = _new_math(nodes, 'MULTIPLY', (580, -1680)); links.new(c_pos.outputs[0], c_pow2.inputs[0]); links.new(c_pos.outputs[0], c_pow2.inputs[1])

    mw_r = _new_math(nodes, 'MULTIPLY', (760, -1420)); links.new(m_r, mw_r.inputs[0]); links.new(c_pos.outputs[0], mw_r.inputs[1])
    mw_g = _new_math(nodes, 'MULTIPLY', (760, -1520)); links.new(m_g, mw_g.inputs[0]); links.new(c_pow15.outputs[0], mw_g.inputs[1])
    mw_b = _new_math(nodes, 'MULTIPLY', (760, -1620)); links.new(m_b, mw_b.inputs[0]); links.new(c_pow2.outputs[0], mw_b.inputs[1])

    t_cloud_l2 = _sample_tex_instance(nodes, t_cloudmap, "TEX_cloudmap_map_L2", loc=(1100, -1200)); t_cloud_l2.interpolation = 'Cubic'
    t_cloud_l3 = _sample_tex_instance(nodes, t_cloudmap, "TEX_cloudmap_map_L3", loc=(1100, -900)); t_cloud_l3.interpolation = 'Cubic'

    uv_cl1 = _new_vmath(nodes, 'MULTIPLY', (920, -1050)); links.new(new_uv_mv.outputs['Vector'], uv_cl1.inputs[0]); uv_cl1.inputs[1].default_value = (2.0, 2.0, 1.0)
    links.new(uv_cl1.outputs['Vector'], t_cloudmap.inputs['Vector'])

    uv_cl2 = _new_vmath(nodes, 'MULTIPLY', (920, -1200)); links.new(new_uv_mv.outputs['Vector'], uv_cl2.inputs[0]); uv_cl2.inputs[1].default_value = (4.0, 4.0, 1.0)
    links.new(uv_cl2.outputs['Vector'], t_cloud_l2.inputs['Vector'])

    links.new(new_uv_mv.outputs['Vector'], t_cloud_l3.inputs['Vector'])

    def _mv_layer(tex_n, mw_sock, y):
        c_col = _new_vmath(nodes, 'SCALE', (1380, y)); links.new(tex_n.outputs['Color'], c_col.inputs[0]); links.new(val_cloud_str.outputs[0], c_col.inputs['Scale'])
        a1 = _new_math(nodes, 'MULTIPLY', (1380, y - 80)); links.new(tex_n.outputs['Alpha'], a1.inputs[0]); links.new(val_cloud_str.outputs[0], a1.inputs[1])
        a2 = _new_math(nodes, 'MULTIPLY', (1540, y - 80), use_clamp=True); links.new(a1.outputs[0], a2.inputs[0]); links.new(mw_sock, a2.inputs[1])
        return c_col.outputs['Vector'], a2.outputs[0]

    c3_rgb, c3_a = _mv_layer(t_cloud_l3, mw_b.outputs[0], -900)
    c2_rgb, c2_a = _mv_layer(t_cloud_l2, mw_g.outputs[0], -1200)
    c1_rgb, c1_a = _mv_layer(t_cloudmap, mw_r.outputs[0], -1050)

    mv_32_rgb, mv_32_a = _blend_alpha_f_shared(nodes, links, c3_rgb, c3_a, c2_rgb, c2_a, 1740, -980)
    mv_cl_rgb, mv_cl_a_raw = _blend_alpha_f_shared(nodes, links, mv_32_rgb, mv_32_a, c1_rgb, c1_a, 2200, -1040)

    cm3_m = _new_math(nodes, 'MULTIPLY', (2680, -1160)); links.new(mv_cl_a_raw, cm3_m.inputs[0]); cm3_m.inputs[1].default_value = 3.125
    cm3_a = _new_math(nodes, 'SUBTRACT', (2840, -1160), use_clamp=True); links.new(cm3_m.outputs[0], cm3_a.inputs[0]); cm3_a.inputs[1].default_value = 0.125

    mix_has_cmap_rgb = nodes.new('ShaderNodeMix'); mix_has_cmap_rgb.location = (3020, -1040)
    cmap_rgb_eff = _link_mix_rgba(links, mix_has_cmap_rgb, 'MIX', flag_nodes["Has_CloudMap_Value"].outputs[0], col_atmo.outputs[0], mv_cl_rgb)
    mix_has_cmap_a = nodes.new('ShaderNodeMix'); mix_has_cmap_a.location = (3020, -1200)
    cmap_a_eff = _link_mix_float(links, mix_has_cmap_a, flag_nodes["Has_CloudMap_Value"].outputs[0], val_atmo_a.outputs[0], cm3_a.outputs[0])

    atmo_lin = nodes.new('ShaderNodeGamma'); atmo_lin.inputs['Gamma'].default_value = 2.2; atmo_lin.location = (3020, -1420)
    links.new(col_atmo.outputs[0], atmo_lin.inputs['Color'])

    abs_nl = _new_math(nodes, 'ABSOLUTE', (3260, -520)); links.new(ndotl, abs_nl.inputs[0])
    one_m_abs_nl = _new_math(nodes, 'SUBTRACT', (3400, -520), use_clamp=True); one_m_abs_nl.inputs[0].default_value = 1.0; links.new(abs_nl.outputs[0], one_m_abs_nl.inputs[1])
    sun_f6 = _new_math(nodes, 'POWER', (3540, -520), use_clamp=True); links.new(one_m_abs_nl.outputs[0], sun_f6.inputs[0]); sun_f6.inputs[1].default_value = 6.0
    sun_f6_term = _new_math(nodes, 'MULTIPLY', (3680, -520)); links.new(sun_f6.outputs[0], sun_f6_term.inputs[0]); sun_f6_term.inputs[1].default_value = 0.075

    atmo_a_pos = _new_math(nodes, 'MAXIMUM', (3260, -680)); links.new(val_atmo_a.outputs[0], atmo_a_pos.inputs[0]); atmo_a_pos.inputs[1].default_value = 0.0
    atmo_a_p03 = _new_math(nodes, 'POWER', (3400, -680)); links.new(atmo_a_pos.outputs[0], atmo_a_p03.inputs[0]); atmo_a_p03.inputs[1].default_value = 0.3
    cam_f6_term = _new_math(nodes, 'MULTIPLY', (3560, -680)); links.new(fresnel6, cam_f6_term.inputs[0]); links.new(atmo_a_p03.outputs[0], cam_f6_term.inputs[1])

    inv_f02 = _new_math(nodes, 'SUBTRACT', (3400, -780), use_clamp=True); inv_f02.inputs[0].default_value = 1.0; links.new(fresnel02, inv_f02.inputs[1])
    atmo_a_h = _new_math(nodes, 'MULTIPLY', (3400, -860)); links.new(val_atmo_a.outputs[0], atmo_a_h.inputs[0]); atmo_a_h.inputs[1].default_value = 0.5
    cam_f02_term = _new_math(nodes, 'MULTIPLY', (3560, -820)); links.new(inv_f02.outputs[0], cam_f02_term.inputs[0]); links.new(atmo_a_h.outputs[0], cam_f02_term.inputs[1])

    na_s1 = _new_math(nodes, 'ADD', (3840, -620)); links.new(val_atmo_a.outputs[0], na_s1.inputs[0]); links.new(sun_f6_term.outputs[0], na_s1.inputs[1])
    na_s2 = _new_math(nodes, 'ADD', (3980, -620)); links.new(na_s1.outputs[0], na_s2.inputs[0]); links.new(cam_f6_term.outputs[0], na_s2.inputs[1])
    new_atmo_a = _new_math(nodes, 'SUBTRACT', (4120, -620), use_clamp=True); links.new(na_s2.outputs[0], new_atmo_a.inputs[0]); links.new(cam_f02_term.outputs[0], new_atmo_a.inputs[1])

    cloud_alpha = _new_math(nodes, 'MAXIMUM', (4280, -1120), use_clamp=True); links.new(new_atmo_a.outputs[0], cloud_alpha.inputs[0]); links.new(cmap_a_eff, cloud_alpha.inputs[1])
    cloud_max_rgb = _new_vmath(nodes, 'MAXIMUM', (3400, -1240)); links.new(atmo_lin.outputs['Color'], cloud_max_rgb.inputs[0]); links.new(cmap_rgb_eff, cloud_max_rgb.inputs[1])
    mix_cl_tint = nodes.new('ShaderNodeMix'); mix_cl_tint.location = (3620, -1240)
    cloud_rgb_final = _link_mix_rgba(links, mix_cl_tint, 'MIX', val_cloud_col_fac.outputs[0], cloud_max_rgb.outputs['Vector'], atmo_lin.outputs['Color'], clamp_result=True)

    geom_sh = nodes.new('ShaderNodeNewGeometry'); geom_sh.location = (520, -1960)
    sh_diff = _new_vmath(nodes, 'SUBTRACT', (680, -1960)); links.new(geom_sh.outputs['Normal'], sh_diff.inputs[0]); links.new(sundir_grp.outputs['SunDir'], sh_diff.inputs[1])
    sh_dir_n = _new_vmath(nodes, 'NORMALIZE', (820, -1960)); links.new(sh_diff.outputs['Vector'], sh_dir_n.inputs[0])
    sep_sh_d = nodes.new('ShaderNodeSeparateXYZ'); sep_sh_d.location = (940, -1960); links.new(sh_dir_n.outputs['Vector'], sep_sh_d.inputs[0])
    comb_sh_d = nodes.new('ShaderNodeCombineXYZ'); comb_sh_d.location = (1060, -1960)
    links.new(sep_sh_d.outputs[0], comb_sh_d.inputs[0]); links.new(sep_sh_d.outputs[2], comb_sh_d.inputs[1])
    sh_uv_del = _new_vmath(nodes, 'MULTIPLY', (1180, -1960)); links.new(comb_sh_d.outputs[0], sh_uv_del.inputs[0]); sh_uv_del.inputs[1].default_value = (-0.001, -0.001, 0.0)

    t_c_sh1 = _sample_tex_instance(nodes, t_cloudmap, "TEX_cloudmap_map_SHAD1", loc=(1500, -1860)); t_c_sh1.interpolation = 'Cubic'
    uv_sh1 = _new_vmath(nodes, 'ADD', (1340, -1860)); links.new(uv_cl1.outputs['Vector'], uv_sh1.inputs[0]); links.new(sh_uv_del.outputs['Vector'], uv_sh1.inputs[1])
    links.new(uv_sh1.outputs['Vector'], t_c_sh1.inputs['Vector'])

    t_c_sh2 = _sample_tex_instance(nodes, t_cloudmap, "TEX_cloudmap_map_SHAD2", loc=(1500, -2000)); t_c_sh2.interpolation = 'Cubic'
    uv_sh2 = _new_vmath(nodes, 'ADD', (1340, -2000)); links.new(uv_cl2.outputs['Vector'], uv_sh2.inputs[0]); links.new(sh_uv_del.outputs['Vector'], uv_sh2.inputs[1])
    links.new(uv_sh2.outputs['Vector'], t_c_sh2.inputs['Vector'])

    t_c_sh3 = _sample_tex_instance(nodes, t_cloudmap, "TEX_cloudmap_map_SHAD3", loc=(1500, -2140)); t_c_sh3.interpolation = 'Cubic'
    uv_sh3 = _new_vmath(nodes, 'ADD', (1340, -2140)); links.new(new_uv_mv.outputs['Vector'], uv_sh3.inputs[0]); links.new(sh_uv_del.outputs['Vector'], uv_sh3.inputs[1])
    links.new(uv_sh3.outputs['Vector'], t_c_sh3.inputs['Vector'])

    sh_a1 = _new_math(nodes, 'MULTIPLY', (1780, -1860), use_clamp=True); links.new(t_c_sh1.outputs['Alpha'], sh_a1.inputs[0]); links.new(mw_r.outputs[0], sh_a1.inputs[1])
    sh_a2 = _new_math(nodes, 'MULTIPLY', (1780, -2000), use_clamp=True); links.new(t_c_sh2.outputs['Alpha'], sh_a2.inputs[0]); links.new(mw_g.outputs[0], sh_a2.inputs[1])
    sh_a3 = _new_math(nodes, 'MULTIPLY', (1780, -2140), use_clamp=True); links.new(t_c_sh3.outputs['Alpha'], sh_a3.inputs[0]); links.new(mw_b.outputs[0], sh_a3.inputs[1])

    sh_32 = _new_math(nodes, 'ADD', (1940, -2060), use_clamp=True); links.new(sh_a3.outputs[0], sh_32.inputs[0]); links.new(sh_a2.outputs[0], sh_32.inputs[1])
    sh_321 = _new_math(nodes, 'ADD', (2100, -1960), use_clamp=True); links.new(sh_32.outputs[0], sh_321.inputs[0]); links.new(sh_a1.outputs[0], sh_321.inputs[1])
    sh_has = _new_math(nodes, 'MULTIPLY', (2260, -1960)); links.new(sh_321.outputs[0], sh_has.inputs[0]); links.new(flag_nodes["Has_CloudMap_Value"].outputs[0], sh_has.inputs[1])

    cm4_m = _new_math(nodes, 'MULTIPLY', (2420, -1960)); links.new(sh_has.outputs[0], cm4_m.inputs[0]); cm4_m.inputs[1].default_value = 1.875
    c2_a = _new_math(nodes, 'SUBTRACT', (2580, -1960), use_clamp=True); links.new(cm4_m.outputs[0], c2_a.inputs[0]); c2_a.inputs[1].default_value = 0.125

    sh_gt04 = _make_smoothstep(nodes, links, 0.38, 0.42, c2_a.outputs[0], loc=(2740, -1960))
    cl_lt1 = _new_math(nodes, 'LESS_THAN', (4440, -1120)); links.new(cloud_alpha.outputs[0], cl_lt1.inputs[0]); cl_lt1.inputs[1].default_value = 0.999
    sh_active = _new_math(nodes, 'MULTIPLY', (4440, -1320)); links.new(sh_gt04, sh_active.inputs[0]); links.new(cl_lt1.outputs[0], sh_active.inputs[1])

    ndotl_sat = _new_math(nodes, 'MAXIMUM', (4280, -1460), use_clamp=True); links.new(ndotl, ndotl_sat.inputs[0]); ndotl_sat.inputs[1].default_value = 0.0
    mix_sh_str = nodes.new('ShaderNodeMix'); mix_sh_str.location = (4440, -1460)
    sh_str = _link_mix_float(links, mix_sh_str, ndotl_sat.outputs[0], 0.990, 0.50)
    sh_sub = _new_math(nodes, 'MULTIPLY', (4620, -1380), use_clamp=True); links.new(sh_active.outputs[0], sh_sub.inputs[0]); links.new(sh_str, sh_sub.inputs[1])
    cloud_shadow_col = _new_math(nodes, 'SUBTRACT', (4780, -1380), use_clamp=True); cloud_shadow_col.inputs[0].default_value = 1.0; links.new(sh_sub.outputs[0], cloud_shadow_col.inputs[1])

    strauss_grp = nodes.new('ShaderNodeGroup')
    strauss_grp.node_tree = utils.get_or_create_planet_strauss_compositor_group()
    strauss_grp.name = "X4_Strauss_Compositor"
    strauss_grp.location = (5000, 120)
    links.new(cm_node.outputs['Color'], strauss_grp.inputs['OutputColor'])
    links.new(n_final.outputs['Vector'], strauss_grp.inputs['Normal'])
    links.new(sundir_grp.outputs['SunDir'], strauss_grp.inputs['SunDir'])
    links.new(sundir_grp.outputs['LightColor'], strauss_grp.inputs['LightColor'])
    links.new(smoothness_final.outputs[0], strauss_grp.inputs['Smoothness'])
    links.new(metalness_final.outputs[0], strauss_grp.inputs['Metalness'])
    links.new(val_aniso_x.outputs[0], strauss_grp.inputs['AnisoX'])
    links.new(val_aniso_y.outputs[0], strauss_grp.inputs['AnisoY'])
    links.new(atmo_col, strauss_grp.inputs['AtmoCol'])
    links.new(atmo_col_b, strauss_grp.inputs['AtmoColBlue'])
    links.new(val_density.outputs[0], strauss_grp.inputs['fDensity'])
    links.new(night_glow_vec.outputs['Vector'], strauss_grp.inputs['NightGlow'])
    strauss_grp.inputs['DirectEmit'].default_value = (0.0, 0.0, 0.0, 1.0)
    links.new(cloud_shadow_col.outputs[0], strauss_grp.inputs['CloudShadow'])
    links.new(cloud_rgb_final, strauss_grp.inputs['CloudRGB'])
    links.new(cloud_alpha.outputs[0], strauss_grp.inputs['CloudAlpha'])

    surf_emit = nodes.new('ShaderNodeEmission'); surf_emit.location = (5340, 120)
    links.new(strauss_grp.outputs['LinearColor'], surf_emit.inputs['Color'])
    surf_emit.inputs['Strength'].default_value = 1.0

    node_out = nodes.new('ShaderNodeOutputMaterial'); node_out.location = (5580, 120)
    links.new(surf_emit.outputs['Emission'], node_out.inputs['Surface'])

    return mat
