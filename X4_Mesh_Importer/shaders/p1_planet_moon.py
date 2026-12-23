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


def _make_x4_blend_overlay(nodes, links, a_sock, b_sock, loc=(0, 0)):
    lum = _new_vmath(nodes, 'DOT_PRODUCT', (loc[0], loc[1] + 90))
    links.new(a_sock, lum.inputs[0])
    lum.inputs[1].default_value = (0.2126, 0.7152, 0.0722)

    lum_sub = _new_math(nodes, 'SUBTRACT', (loc[0] + 140, loc[1] + 90))
    links.new(lum.outputs['Value'], lum_sub.inputs[0])
    lum_sub.inputs[1].default_value = 0.45

    l_fac = _new_math(nodes, 'MULTIPLY', (loc[0] + 280, loc[1] + 90), use_clamp=True)
    links.new(lum_sub.outputs[0], l_fac.inputs[0])
    l_fac.inputs[1].default_value = 10.0

    ab = _new_vmath(nodes, 'MULTIPLY', (loc[0], loc[1]))
    links.new(a_sock, ab.inputs[0])
    links.new(b_sock, ab.inputs[1])
    res1 = _new_vmath(nodes, 'SCALE', (loc[0] + 140, loc[1]))
    links.new(ab.outputs['Vector'], res1.inputs[0])
    res1.inputs['Scale'].default_value = 2.0

    inv_a = _new_vmath(nodes, 'SUBTRACT', (loc[0], loc[1] - 90))
    inv_a.inputs[0].default_value = (1.0, 1.0, 1.0)
    links.new(a_sock, inv_a.inputs[1])

    inv_b = _new_vmath(nodes, 'SUBTRACT', (loc[0], loc[1] - 170))
    inv_b.inputs[0].default_value = (1.0, 1.0, 1.0)
    links.new(b_sock, inv_b.inputs[1])

    inv_ab = _new_vmath(nodes, 'MULTIPLY', (loc[0] + 140, loc[1] - 120))
    links.new(inv_a.outputs['Vector'], inv_ab.inputs[0])
    links.new(inv_b.outputs['Vector'], inv_ab.inputs[1])

    two_inv = _new_vmath(nodes, 'SCALE', (loc[0] + 280, loc[1] - 120))
    links.new(inv_ab.outputs['Vector'], two_inv.inputs[0])
    two_inv.inputs['Scale'].default_value = 2.0

    res2 = _new_vmath(nodes, 'SUBTRACT', (loc[0] + 420, loc[1] - 120))
    res2.inputs[0].default_value = (1.0, 1.0, 1.0)
    links.new(two_inv.outputs['Vector'], res2.inputs[1])

    mix_ov = nodes.new('ShaderNodeMix')
    mix_ov.location = (loc[0] + 580, loc[1])
    return _link_mix_rgba(links, mix_ov, 'MIX', l_fac.outputs[0], res1.outputs['Vector'], res2.outputs['Vector'], clamp_result=True)


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    mat.use_nodes = True
    mat["x4_shader"] = "p1_planet_moon"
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
    val_marker.name = "X4_Moon_V4_Marker"
    val_marker.outputs[0].default_value = 1.0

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
    val_ice_col_scale = nodes.new('ShaderNodeValue'); val_ice_col_scale.name = "IceColScale_Value"; val_ice_col_scale.outputs[0].default_value = xf('icecolscale', 0.0)

    col_plains = nodes.new('ShaderNodeRGB'); col_plains.name = "color_plains_RGB"; col_plains.outputs[0].default_value = xc('color_plains', (0.5, 0.0, 0.0, 1.0))
    val_water = nodes.new('ShaderNodeValue'); val_water.name = "WaterLevel_Value"; val_water.outputs[0].default_value = xf('waterlevel', 0.15)

    val_city_lvl = nodes.new('ShaderNodeValue'); val_city_lvl.name = "citylevel_Value"; val_city_lvl.outputs[0].default_value = xf('citylevel', 0.15)
    val_city_str = nodes.new('ShaderNodeValue'); val_city_str.name = "citymapStr_Value"; val_city_str.outputs[0].default_value = xf('citymapstr', 1.0)
    val_city_u = nodes.new('ShaderNodeValue'); val_city_u.name = "citymap_tiling_Value"; val_city_u.outputs[0].default_value = xf('citymap_tiling', 1.0)
    val_city_v = nodes.new('ShaderNodeValue'); val_city_v.name = "citymap_tiling_v_Value"; val_city_v.outputs[0].default_value = xf('citymap_tiling_v', 1.0)
    val_glow_str = nodes.new('ShaderNodeValue'); val_glow_str.name = "color_glowStr_Value"; val_glow_str.outputs[0].default_value = xf('color_glowstr', 1.0)

    val_norm_str = nodes.new('ShaderNodeValue'); val_norm_str.name = "NormalStr_Value"; val_norm_str.outputs[0].default_value = xf('normalstr', 1.0)
    val_norm_det_str = nodes.new('ShaderNodeValue'); val_norm_det_str.name = "NormalDetailStr_Value"; val_norm_det_str.outputs[0].default_value = xf('normal_detailstr', 1.0)
    val_norm_det_u = nodes.new('ShaderNodeValue'); val_norm_det_u.name = "NormalDetailTilingU_Value"; val_norm_det_u.outputs[0].default_value = xf('normal_detail_tiling', 3.0)
    val_norm_det_v = nodes.new('ShaderNodeValue'); val_norm_det_v.name = "NormalDetailTilingV_Value"; val_norm_det_v.outputs[0].default_value = xf('normal_detail_tiling_v', 3.0)

    val_env_str = nodes.new('ShaderNodeValue'); val_env_str.name = "environmentStr_Value"; val_env_str.outputs[0].default_value = xf('environmentstr', 1.3)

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

    val_cloud_str = nodes.new('ShaderNodeValue'); val_cloud_str.name = "cloudmapStr_Value"; val_cloud_str.outputs[0].default_value = xf('cloudmapstr', 1.3)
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
        val_marker, val_aniso_x, val_aniso_y,
        val_diff_str, val_diff_u, val_det_str, val_det_til_u, val_det_til_v, val_det_u, val_det_v,
        val_polar_scale, val_ice_col_scale, col_plains, val_water,
        val_city_lvl, val_city_str, val_city_u, val_city_v, val_glow_str,
        val_norm_str, val_norm_det_str, val_norm_det_u, val_norm_det_v, val_env_str,
        val_hue, val_sat, val_val, val_contrast,
        col_atmo, val_atmo_a,
        val_density, val_outer_rad, val_inner_rad, val_scale_depth, val_esun, val_kr, val_km,
        val_wave_r, val_wave_g, val_wave_b,
        val_cloud_str, val_cloud_cutoff, val_dense_cutoff, val_cloud_speed,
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

    t_cloudmap = _make_tex_placeholder(nodes, props, root_path, "cloudmap_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(1100, -1050))
    t_cmask = _make_tex_placeholder(nodes, props, root_path, "clouds_mask_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(1100, -1380))
    t_cdet = _make_tex_placeholder(nodes, props, root_path, "clouds_detail_mask_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(1100, -1680))
    t_dense = _make_tex_placeholder(nodes, props, root_path, "densecloudmap_map", is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, loc=(1100, -1980))

    has_flags = {
        "Has_Diff_Value": t_diff,
        "Has_DiffDetail_Value": t_det,
        "Has_Polar_Value": t_polar,
        "Has_City_Value": t_city,
        "Has_Glow_Value": t_glow,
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
        fn.location = (-2600, -600 - idx * 38)
        flag_nodes[fname] = fn

    uv_node = nodes.new('ShaderNodeTexCoord'); uv_node.location = (-2200, 620)
    raw_uv0 = uv_node.outputs['UV']
    links.new(raw_uv0, t_env.inputs['Vector'])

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
    diff_g = _get_sep_channel(sep_diff, 'Green')
    diff_b = _get_sep_channel(sep_diff, 'Blue')

    links.new(io_uv0, t_polar.inputs['Vector'])
    inv_ics = _new_math(nodes, 'SUBTRACT', (-900, 220))
    inv_ics.inputs[0].default_value = 1.0
    links.new(val_ice_col_scale.outputs[0], inv_ics.inputs[1])
    plains_ice_w = _new_math(nodes, 'MULTIPLY', (-740, 220))
    links.new(inv_ics.outputs[0], plains_ice_w.inputs[0])
    plains_ice_w.inputs[1].default_value = 0.5

    polar_part_a = _new_vmath(nodes, 'SCALE', (-740, 320))
    links.new(t_polar.outputs['Color'], polar_part_a.inputs[0])
    links.new(val_ice_col_scale.outputs[0], polar_part_a.inputs['Scale'])

    polar_part_b = _new_vmath(nodes, 'SCALE', (-580, 220))
    links.new(col_plains.outputs[0], polar_part_b.inputs[0])
    links.new(plains_ice_w.outputs[0], polar_part_b.inputs['Scale'])

    color_polar_rgb = _new_vmath(nodes, 'ADD', (-420, 280))
    links.new(polar_part_a.outputs['Vector'], color_polar_rgb.inputs[0])
    links.new(polar_part_b.outputs['Vector'], color_polar_rgb.inputs[1])

    ps_sign = _new_math(nodes, 'SIGN', (-900, 40)); links.new(val_polar_scale.outputs[0], ps_sign.inputs[0])
    r_p02 = _new_math(nodes, 'ADD', (-900, -60)); links.new(diff_r, r_p02.inputs[0]); r_p02.inputs[1].default_value = 0.2
    r_p02_sc = _new_math(nodes, 'MULTIPLY', (-740, -60)); links.new(r_p02.outputs[0], r_p02_sc.inputs[0]); r_p02_sc.inputs[1].default_value = 0.2
    p_bias = _new_math(nodes, 'MULTIPLY', (-580, -20)); links.new(r_p02_sc.outputs[0], p_bias.inputs[0]); links.new(ps_sign.outputs[0], p_bias.inputs[1])

    p_metric = _new_math(nodes, 'ADD', (-420, 60))
    links.new(t_polar.outputs['Alpha'], p_metric.inputs[0])
    links.new(p_bias.outputs[0], p_metric.inputs[1])

    ps_e0 = _new_math(nodes, 'SUBTRACT', (-580, 120)); links.new(val_polar_scale.outputs[0], ps_e0.inputs[0]); ps_e0.inputs[1].default_value = 0.01
    ice_sm = _make_smoothstep(nodes, links, ps_e0.outputs[0], val_polar_scale.outputs[0], p_metric.outputs[0], loc=(-240, 60))
    ps_lt1 = _new_math(nodes, 'LESS_THAN', (-240, 180)); links.new(val_polar_scale.outputs[0], ps_lt1.inputs[0]); ps_lt1.inputs[1].default_value = 0.99999
    ice_p1 = _new_math(nodes, 'MULTIPLY', (-60, 80), use_clamp=True); links.new(ice_sm, ice_p1.inputs[0]); links.new(ps_lt1.outputs[0], ice_p1.inputs[1])
    ice_factor = _new_math(nodes, 'MULTIPLY', (100, 80), use_clamp=True); links.new(ice_p1.outputs[0], ice_factor.inputs[0]); links.new(flag_nodes["Has_Polar_Value"].outputs[0], ice_factor.inputs[1])

    inv_ice = _new_math(nodes, 'SUBTRACT', (260, 80), use_clamp=True)
    inv_ice.inputs[0].default_value = 1.0
    links.new(ice_factor.outputs[0], inv_ice.inputs[1])

    is_plains = _new_math(nodes, 'LESS_THAN', (260, 740))
    links.new(diff_r, is_plains.inputs[0])
    links.new(val_water.outputs[0], is_plains.inputs[1])

    rgb_sum1 = _new_math(nodes, 'ADD', (260, 580)); links.new(diff_r, rgb_sum1.inputs[0]); links.new(diff_g, rgb_sum1.inputs[1])
    rgb_sum2 = _new_math(nodes, 'ADD', (400, 580)); links.new(rgb_sum1.outputs[0], rgb_sum2.inputs[0]); links.new(diff_b, rgb_sum2.inputs[1])
    rgb_avg = _new_math(nodes, 'MULTIPLY', (540, 580)); links.new(rgb_sum2.outputs[0], rgb_avg.inputs[0]); rgb_avg.inputs[1].default_value = 1.0 / 3.0

    wl_07 = _new_math(nodes, 'MULTIPLY', (540, 460)); links.new(val_water.outputs[0], wl_07.inputs[0]); wl_07.inputs[1].default_value = 0.7
    t_plains = _make_smoothstep(nodes, links, wl_07.outputs[0], val_water.outputs[0], rgb_avg.outputs[0], loc=(700, 520))

    plains_overlay = _make_x4_blend_overlay(nodes, links, color_base_diff, col_plains.outputs[0], loc=(700, 820))

    mix_plains_t = nodes.new('ShaderNodeMix'); mix_plains_t.location = (1460, 700)
    plains_col = _link_mix_rgba(links, mix_plains_t, 'MIX', t_plains, plains_overlay, color_base_diff)

    mix_surf_plains = nodes.new('ShaderNodeMix'); mix_surf_plains.location = (1660, 700)
    surf_after_plains = _link_mix_rgba(links, mix_surf_plains, 'MIX', is_plains.outputs[0], color_base_diff, plains_col)

    ns_t075 = _new_math(nodes, 'MULTIPLY', (880, 460)); links.new(t_plains, ns_t075.inputs[0]); ns_t075.inputs[1].default_value = 0.75
    ns_plains = _new_math(nodes, 'ADD', (1020, 460)); links.new(ns_t075.outputs[0], ns_plains.inputs[0]); ns_plains.inputs[1].default_value = 0.25
    mix_ns = nodes.new('ShaderNodeMix'); mix_ns.name = "Moon_NormalSmooth_Mix"; mix_ns.location = (1180, 460)
    normal_smooth = _link_mix_float(links, mix_ns, is_plains.outputs[0], 1.0, ns_plains.outputs[0])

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

    city_sum = _new_vmath(nodes, 'ADD', (680, -140))
    links.new(t_city.outputs['Color'], city_sum.inputs[0])
    links.new(t_city_100.outputs['Color'], city_sum.inputs[1])
    city_rgb = _new_vmath(nodes, 'SCALE', (840, -140))
    links.new(city_sum.outputs['Vector'], city_rgb.inputs[0])
    city_rgb.inputs['Scale'].default_value = 0.5

    city_a = _new_math(nodes, 'MULTIPLY', (680, -320))
    links.new(t_city_25.outputs['Alpha'], city_a.inputs[0])
    links.new(t_city_35.outputs['Alpha'], city_a.inputs[1])

    glow_thresh = _new_math(nodes, 'SUBTRACT', (680, -460)); glow_thresh.inputs[0].default_value = 1.0; links.new(val_city_lvl.outputs[0], glow_thresh.inputs[1])
    glow_pop = _new_math(nodes, 'GREATER_THAN', (840, -460)); links.new(t_glow.outputs['Alpha'], glow_pop.inputs[0]); links.new(glow_thresh.outputs[0], glow_pop.inputs[1])
    city_pop_a = _new_math(nodes, 'MULTIPLY', (980, -340)); links.new(glow_pop.outputs[0], city_pop_a.inputs[0]); links.new(city_a.outputs[0], city_pop_a.inputs[1])
    city_gt04 = _new_math(nodes, 'GREATER_THAN', (1120, -340)); links.new(city_pop_a.outputs[0], city_gt04.inputs[0]); city_gt04.inputs[1].default_value = 0.04
    city_day_mask = _new_math(nodes, 'MULTIPLY', (1260, -340)); links.new(city_gt04.outputs[0], city_day_mask.inputs[0]); links.new(flag_nodes["Has_City_Value"].outputs[0], city_day_mask.inputs[1])

    city_over = _make_x4_blend_overlay(nodes, links, surf_after_plains, city_rgb.outputs['Vector'], loc=(1820, 560))
    mix_surf_city = nodes.new('ShaderNodeMix'); mix_surf_city.location = (2540, 620)
    surf_with_city = _link_mix_rgba(links, mix_surf_city, 'MIX', city_day_mask.outputs[0], surf_after_plains, city_over)

    glow_m1 = _new_math(nodes, 'MULTIPLY', (980, -500)); links.new(glow_pop.outputs[0], glow_m1.inputs[0]); links.new(flag_nodes["Has_City_Value"].outputs[0], glow_m1.inputs[1])
    glow_m2 = _new_math(nodes, 'MULTIPLY', (1120, -500)); links.new(glow_m1.outputs[0], glow_m2.inputs[0]); links.new(flag_nodes["Has_Glow_Value"].outputs[0], glow_m2.inputs[1])
    glow_m3 = _new_math(nodes, 'MULTIPLY', (1260, -500)); links.new(glow_m2.outputs[0], glow_m3.inputs[0]); links.new(val_glow_str.outputs[0], glow_m3.inputs[1])
    color_glow_rgb = _new_vmath(nodes, 'SCALE', (1420, -500))
    links.new(t_glow.outputs['Color'], color_glow_rgb.inputs[0])
    links.new(glow_m3.outputs[0], color_glow_rgb.inputs['Scale'])

    surf_inv_ice = _new_vmath(nodes, 'SCALE', (2740, 620))
    links.new(surf_with_city, surf_inv_ice.inputs[0])
    links.new(inv_ice.outputs[0], surf_inv_ice.inputs['Scale'])

    ice_15 = _new_math(nodes, 'MULTIPLY', (2740, 320)); links.new(ice_factor.outputs[0], ice_15.inputs[0]); ice_15.inputs[1].default_value = 1.5
    polar_final = _new_vmath(nodes, 'SCALE', (2900, 320))
    links.new(color_polar_rgb.outputs['Vector'], polar_final.inputs[0])
    links.new(ice_15.outputs[0], polar_final.inputs['Scale'])

    output_color = _new_vmath(nodes, 'ADD', (2900, 560))
    links.new(surf_inv_ice.outputs['Vector'], output_color.inputs[0])
    links.new(polar_final.outputs['Vector'], output_color.inputs[1])

    c_bright = _new_vmath(nodes, 'SCALE', (3060, 560))
    links.new(output_color.outputs['Vector'], c_bright.inputs[0])
    links.new(val_val.outputs[0], c_bright.inputs['Scale'])

    c_sub = _new_vmath(nodes, 'SUBTRACT', (3200, 560)); links.new(c_bright.outputs['Vector'], c_sub.inputs[0]); c_sub.inputs[1].default_value = (0.5, 0.5, 0.5)
    c_mul_c = _new_vmath(nodes, 'SCALE', (3340, 560)); links.new(c_sub.outputs['Vector'], c_mul_c.inputs[0]); links.new(val_contrast.outputs[0], c_mul_c.inputs['Scale'])
    c_add_c = _new_vmath(nodes, 'ADD', (3480, 560)); links.new(c_mul_c.outputs['Vector'], c_add_c.inputs[0]); c_add_c.inputs[1].default_value = (0.5, 0.5, 0.5)

    hue_rad = _new_math(nodes, 'RADIANS', (3340, 720)); links.new(val_hue.outputs[0], hue_rad.inputs[0])
    hue_neg = _new_math(nodes, 'MULTIPLY', (3480, 720)); links.new(hue_rad.outputs[0], hue_neg.inputs[0]); hue_neg.inputs[1].default_value = -1.0

    cm_node = nodes.new('ShaderNodeGroup')
    cm_node.node_tree = utils._get_or_create_colormatrix_group()
    cm_node.name = "X4_Surface_ColorMatrix"
    cm_node.location = (3640, 560)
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

    c_time = _new_math(nodes, 'MULTIPLY', (200, -1380))
    links.new(time_node.outputs[0], c_time.inputs[0])
    links.new(val_cloud_speed.outputs[0], c_time.inputs[1])

    c_time_half = _new_math(nodes, 'MULTIPLY', (360, -1460))
    links.new(c_time.outputs[0], c_time_half.inputs[0]); c_time_half.inputs[1].default_value = 0.5

    uv_cm_base = _make_uv_transform(
        nodes, links, u1_raw, v1_raw, 1.0, 1.0,
        val_cloud_off_u.outputs[0], c_time_half.outputs[0],
        u_speed_delta=c_time.outputs[0], loc=(840, -1380)
    )
    links.new(uv_cm_base, t_cmask.inputs['Vector'])

    cm_base_sc = _new_vmath(nodes, 'SCALE', (1360, -1380))
    links.new(t_cmask.outputs['Color'], cm_base_sc.inputs[0])
    links.new(val_cloud_mask_str.outputs[0], cm_base_sc.inputs['Scale'])
    mix_has_cmask = nodes.new('ShaderNodeMix'); mix_has_cmask.location = (1520, -1380)
    cm_base_vec = _link_mix_rgba(
        links, mix_has_cmask, 'MIX', flag_nodes["Has_CloudMask_Value"].outputs[0],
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
    cdet_off_u_tot = _new_math(nodes, 'ADD', (800, -1560)); links.new(val_cloud_det_off_u.outputs[0], cdet_off_u_tot.inputs[0]); links.new(cdet_du.outputs[0], cdet_off_u_tot.inputs[1])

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
    links.new(val_cloud_mask_str.outputs[0], cm_cstr_r.inputs[0])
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

    abs_ndotl = _new_math(nodes, 'ABSOLUTE', (2820, -440)); links.new(ndotl, abs_ndotl.inputs[0])
    one_m_abs_nl = _new_math(nodes, 'SUBTRACT', (2960, -440), use_clamp=True); one_m_abs_nl.inputs[0].default_value = 1.0; links.new(abs_ndotl.outputs[0], one_m_abs_nl.inputs[1])
    sun_f6 = _new_math(nodes, 'POWER', (3100, -440), use_clamp=True); links.new(one_m_abs_nl.outputs[0], sun_f6.inputs[0]); sun_f6.inputs[1].default_value = 6.0
    sun_f6_term = _new_math(nodes, 'MULTIPLY', (3240, -440)); links.new(sun_f6.outputs[0], sun_f6_term.inputs[0]); sun_f6_term.inputs[1].default_value = 0.075

    atmo_a_pos = _new_math(nodes, 'MAXIMUM', (2940, -560)); links.new(val_atmo_a.outputs[0], atmo_a_pos.inputs[0]); atmo_a_pos.inputs[1].default_value = 0.0
    atmo_a_p03 = _new_math(nodes, 'POWER', (3080, -560)); links.new(atmo_a_pos.outputs[0], atmo_a_p03.inputs[0]); atmo_a_p03.inputs[1].default_value = 0.3
    f6_term = _new_math(nodes, 'MULTIPLY', (3220, -560)); links.new(fresnel6, f6_term.inputs[0]); links.new(atmo_a_p03.outputs[0], f6_term.inputs[1])

    inv_f02 = _new_math(nodes, 'SUBTRACT', (3080, -660), use_clamp=True); inv_f02.inputs[0].default_value = 1.0; links.new(fresnel02, inv_f02.inputs[1])
    atmo_a_half = _new_math(nodes, 'MULTIPLY', (3080, -740)); links.new(val_atmo_a.outputs[0], atmo_a_half.inputs[0]); atmo_a_half.inputs[1].default_value = 0.5
    f02_term = _new_math(nodes, 'MULTIPLY', (3220, -700)); links.new(inv_f02.outputs[0], f02_term.inputs[0]); links.new(atmo_a_half.outputs[0], f02_term.inputs[1])

    na_0 = _new_math(nodes, 'ADD', (3380, -500)); links.new(val_atmo_a.outputs[0], na_0.inputs[0]); links.new(sun_f6_term.outputs[0], na_0.inputs[1])
    na_1 = _new_math(nodes, 'ADD', (3520, -540)); links.new(na_0.outputs[0], na_1.inputs[0]); links.new(f6_term.outputs[0], na_1.inputs[1])
    new_atmo_a = _new_math(nodes, 'SUBTRACT', (3660, -560), use_clamp=True); links.new(na_1.outputs[0], new_atmo_a.inputs[0]); links.new(f02_term.outputs[0], new_atmo_a.inputs[1])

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
    ct3_ou = _new_math(nodes, 'ADD', (800, -750)); links.new(val_cloud_det_off_u.outputs[0], ct3_ou.inputs[0]); links.new(ct3_du.outputs[0], ct3_ou.inputs[1])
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
    cloud_rgb_final = _new_vmath(nodes, 'ADD', (4040, -1200))
    links.new(cloud_screened, cloud_rgb_final.inputs[0])
    links.new(col_atmo.outputs[0], cloud_rgb_final.inputs[1])

    geom_sh = nodes.new('ShaderNodeNewGeometry'); geom_sh.location = (520, -2420)
    sh_dir_diff = _new_vmath(nodes, 'SUBTRACT', (680, -2420))
    links.new(geom_sh.outputs['Normal'], sh_dir_diff.inputs[0])
    links.new(sundir_grp.outputs['SunDir'], sh_dir_diff.inputs[1])
    sh_dir_n = _new_vmath(nodes, 'NORMALIZE', (820, -2420)); links.new(sh_dir_diff.outputs['Vector'], sh_dir_n.inputs[0])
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
    mix_sh_self_ang = nodes.new('ShaderNodeMix'); mix_sh_self_ang.location = (3860, 140)
    sh_self_ang = _link_mix_float(links, mix_sh_self_ang, ndotl_cl.outputs[0], 1.0, 0.0)
    mix_sh_nb_ang = nodes.new('ShaderNodeMix'); mix_sh_nb_ang.location = (3860, 280)
    sh_nb_ang = _link_mix_float(links, mix_sh_nb_ang, ndotl_cl.outputs[0], 1.0, 0.05)

    sh_self_gt = _make_smoothstep(nodes, links, 0.82, 0.88, cloud_alpha.outputs[0], loc=(3860, 0))
    sh_self_1 = _new_math(nodes, 'MULTIPLY', (4040, 60)); links.new(sh_self_gt, sh_self_1.inputs[0]); links.new(cloud_alpha.outputs[0], sh_self_1.inputs[1])
    sh_self_2 = _new_math(nodes, 'MULTIPLY', (4180, 60)); links.new(sh_self_1.outputs[0], sh_self_2.inputs[0]); sh_self_2.inputs[1].default_value = 0.65
    sh_self_term = _new_math(nodes, 'MULTIPLY', (4320, 100)); links.new(sh_self_2.outputs[0], sh_self_term.inputs[0]); links.new(sh_self_ang, sh_self_term.inputs[1])

    sh_nb_1 = _new_math(nodes, 'MULTIPLY', (4040, 260)); links.new(sh_nb_str.outputs[0], sh_nb_1.inputs[0]); sh_nb_1.inputs[1].default_value = 0.75
    sh_nb_term = _new_math(nodes, 'MULTIPLY', (4320, 260)); links.new(sh_nb_1.outputs[0], sh_nb_term.inputs[0]); links.new(sh_nb_ang, sh_nb_term.inputs[1])

    sh_tot = _new_math(nodes, 'ADD', (4460, 200), use_clamp=True); links.new(sh_self_term.outputs[0], sh_tot.inputs[0]); links.new(sh_nb_term.outputs[0], sh_tot.inputs[1])
    cloud_shadow_col = _new_math(nodes, 'SUBTRACT', (4600, 200), use_clamp=True); cloud_shadow_col.inputs[0].default_value = 1.0; links.new(sh_tot.outputs[0], cloud_shadow_col.inputs[1])

    uv_norm = _make_uv_transform(nodes, links, u0.outputs[0], v0, 1.0, 1.0, val_diff_u.outputs[0], 0.0, loc=(0, -880))
    links.new(uv_norm, t_norm.inputs['Vector'])

    t_norm_det_o1 = _sample_tex_instance(nodes, t_norm_det, "TEX_normal_detail_map_OCT1", loc=(400, -1030))
    links.new(uv_det, t_norm_det_o1.inputs['Vector'])

    uv_ndet2 = _make_uv_transform(
        nodes, links, u0.outputs[0], v0,
        val_norm_det_u.outputs[0], val_norm_det_v.outputs[0],
        val_det_u.outputs[0], val_det_v.outputs[0], loc=(0, -1180)
    )
    links.new(uv_ndet2, t_norm_det.inputs['Vector'])

    bump_damp = _new_math(nodes, 'MULTIPLY', (680, -780), use_clamp=True)
    links.new(normal_smooth, bump_damp.inputs[0])
    links.new(inv_ice.outputs[0], bump_damp.inputs[1])

    n_len = _new_vmath(nodes, 'LENGTH', (680, -880)); links.new(t_norm.outputs['Color'], n_len.inputs[0])
    n_act = _new_math(nodes, 'GREATER_THAN', (820, -880)); links.new(n_len.outputs['Value'], n_act.inputs[0]); n_act.inputs[1].default_value = 0.05
    n_s1 = _new_math(nodes, 'MULTIPLY', (960, -880)); links.new(val_norm_str.outputs[0], n_s1.inputs[0]); links.new(n_act.outputs[0], n_s1.inputs[1])
    n_eff = _new_math(nodes, 'MULTIPLY', (1100, -880)); links.new(n_s1.outputs[0], n_eff.inputs[0]); links.new(bump_damp.outputs[0], n_eff.inputs[1])
    nmap = nodes.new('ShaderNodeNormalMap'); nmap.location = (1260, -880)
    links.new(t_norm.outputs['Color'], nmap.inputs['Color']); links.new(n_eff.outputs[0], nmap.inputs['Strength'])

    nd_len = _new_vmath(nodes, 'LENGTH', (680, -1180)); links.new(t_norm_det.outputs['Color'], nd_len.inputs[0])
    nd_act = _new_math(nodes, 'GREATER_THAN', (820, -1180)); links.new(nd_len.outputs['Value'], nd_act.inputs[0]); nd_act.inputs[1].default_value = 0.05
    nd_base = _new_math(nodes, 'MULTIPLY', (960, -1180)); links.new(val_norm_det_str.outputs[0], nd_base.inputs[0]); links.new(nd_act.outputs[0], nd_base.inputs[1])
    nd_o1_str = _new_math(nodes, 'MULTIPLY', (1100, -1040)); links.new(nd_base.outputs[0], nd_o1_str.inputs[0]); links.new(bump_damp.outputs[0], nd_o1_str.inputs[1])

    nmap_o1 = nodes.new('ShaderNodeNormalMap'); nmap_o1.location = (1260, -1040)
    links.new(t_norm_det_o1.outputs['Color'], nmap_o1.inputs['Color']); links.new(nd_o1_str.outputs[0], nmap_o1.inputs['Strength'])

    nd_o2_str = _new_math(nodes, 'MULTIPLY', (1100, -1240)); links.new(nd_o1_str.outputs[0], nd_o2_str.inputs[0]); nd_o2_str.inputs[1].default_value = 0.75
    nmap_o2 = nodes.new('ShaderNodeNormalMap'); nmap_o2.location = (1260, -1240)
    links.new(t_norm_det.outputs['Color'], nmap_o2.inputs['Color']); links.new(nd_o2_str.outputs[0], nmap_o2.inputs['Strength'])

    geom_n = nodes.new('ShaderNodeNewGeometry'); geom_n.location = (1260, -1420)
    d1 = _new_vmath(nodes, 'SUBTRACT', (1460, -1040)); links.new(nmap_o1.outputs['Normal'], d1.inputs[0]); links.new(geom_n.outputs['Normal'], d1.inputs[1])
    d2 = _new_vmath(nodes, 'SUBTRACT', (1460, -1240)); links.new(nmap_o2.outputs['Normal'], d2.inputs[0]); links.new(geom_n.outputs['Normal'], d2.inputs[1])
    n_sum1 = _new_vmath(nodes, 'ADD', (1620, -980)); links.new(nmap.outputs['Normal'], n_sum1.inputs[0]); links.new(d1.outputs['Vector'], n_sum1.inputs[1])
    n_sum2 = _new_vmath(nodes, 'ADD', (1760, -1100)); links.new(n_sum1.outputs['Vector'], n_sum2.inputs[0]); links.new(d2.outputs['Vector'], n_sum2.inputs[1])
    n_final = _new_vmath(nodes, 'NORMALIZE', (1920, -1100)); links.new(n_sum2.outputs['Vector'], n_final.inputs[0])

    sm_val = _new_math(nodes, 'MULTIPLY', (4600, 420), use_clamp=True)
    links.new(inv_ice.outputs[0], sm_val.inputs[0]); sm_val.inputs[1].default_value = 0.1

    night_glow_eff = _new_vmath(nodes, 'SCALE', (4600, -340))
    links.new(color_glow_rgb.outputs['Vector'], night_glow_eff.inputs[0])
    links.new(inv_ice.outputs[0], night_glow_eff.inputs['Scale'])

    strauss_grp = nodes.new('ShaderNodeGroup')
    strauss_grp.node_tree = utils.get_or_create_planet_strauss_compositor_group()
    strauss_grp.name = "X4_Strauss_Compositor"
    strauss_grp.location = (5000, 120)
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
    links.new(night_glow_eff.outputs['Vector'], strauss_grp.inputs['NightGlow'])
    strauss_grp.inputs['DirectEmit'].default_value = (0.0, 0.0, 0.0, 1.0)
    links.new(cloud_shadow_col.outputs[0], strauss_grp.inputs['CloudShadow'])
    links.new(cloud_rgb_final.outputs['Vector'], strauss_grp.inputs['CloudRGB'])
    links.new(cloud_alpha.outputs[0], strauss_grp.inputs['CloudAlpha'])

    surf_emit = nodes.new('ShaderNodeEmission'); surf_emit.location = (5340, 120)
    links.new(strauss_grp.outputs['LinearColor'], surf_emit.inputs['Color'])
    surf_emit.inputs['Strength'].default_value = 1.0

    node_out = nodes.new('ShaderNodeOutputMaterial'); node_out.location = (5580, 120)
    links.new(surf_emit.outputs['Emission'], node_out.inputs['Surface'])

    return mat
