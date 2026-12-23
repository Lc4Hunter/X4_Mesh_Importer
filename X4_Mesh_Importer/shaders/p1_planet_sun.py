import os
import math
import bpy
import gzip
import shutil

def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    mat.use_nodes = True
    mat["x4_shader"] = "p1_planet_sun"
    mat["x4_blendmode"] = blend_mode or mat.get("x4_blendmode") or "NONE"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    mat.node_tree.animation_data_clear()
    nodes.clear()

    mat.blend_method = 'OPAQUE'
    if hasattr(mat, 'shadow_method'):
        mat.shadow_method = 'OPAQUE'

    def get_xml_float(name, default=0.0):
        for k, v in props.items():
            if k.lower() == name.lower():
                try: return float(v)
                except: return default
        return default

    def get_xml_color(name, default=(1.0, 1.0, 1.0, 1.0)):
        for k, v in props.items():
            if k.lower() == name.lower():
                c = v.replace('(', '').replace(')', '').replace('color', '')
                parts = c.split()
                nums = []
                for p in parts:
                    try: nums.append(float(p) / 255.0)
                    except ValueError: pass
                if len(nums) >= 4:
                    return (nums[0], nums[1], nums[2], nums[3])
                elif len(nums) >= 3:
                    return (nums[0], nums[1], nums[2], default[3] if len(default) > 3 else 1.0)
        return default

    def add_tex(prop_names, is_data=False):
        if isinstance(prop_names, str): prop_names = [prop_names]
        rel_path = ""
        for name in prop_names:
            for k, v in props.items():
                if k.lower() == name.lower():
                    rel_path = v
                    break
            if rel_path: break

        node = nodes.new('ShaderNodeTexImage')
        node.name = "TEX_" + prop_names[0]
        node.label = node.name

        if rel_path:
            from .. import x4_mod_paths
            scene = getattr(bpy.context, "scene", None)
            xml_path = getattr(scene, "x4_current_xml_path", "") if scene else ""
            full_path, gz_src = x4_mod_paths.resolve_texture_source(
                rel_path,
                root_path=root_path or "",
                extensions=("", ".dds", ".jpg", ".png", ".tga"),
                unpack_gz=unpack_gz,
                xml_path=xml_path,
            )

            unpacked_temp = False
            if full_path and not os.path.exists(full_path) and gz_src and os.path.exists(gz_src):
                try:
                    with gzip.open(gz_src, 'rb') as f_in:
                        with open(full_path, 'wb') as f_out:
                            shutil.copyfileobj(f_in, f_out)
                    unpacked_temp = True
                except Exception:
                    full_path = None

            if full_path and os.path.exists(full_path):
                try:
                    img = bpy.data.images.load(full_path, check_existing=True)
                    if is_data: img.colorspace_settings.name = 'Non-Color'
                    node.image = img

                    if unpacked_temp and not keep_unpacked:
                        img.pack()
                        try: os.remove(full_path)
                        except: pass

                except: pass
        return node

    def link_mix_rgba(mix_node, fac, color_a, color_b):
        fac_sock = mix_node.inputs.get('Factor') or mix_node.inputs[0]
        if isinstance(fac, (int, float)):
            fac_sock.default_value = float(fac)
        else:
            links.new(fac, fac_sock)

        a_sock = None
        b_sock = None
        for s in mix_node.inputs:
            if s.type == 'RGBA' and s.name in ['A', 'Color1']: a_sock = s
            elif s.type == 'RGBA' and s.name in ['B', 'Color2']: b_sock = s
        if not a_sock: a_sock = mix_node.inputs[6] if len(mix_node.inputs) > 6 else mix_node.inputs[1]
        if not b_sock: b_sock = mix_node.inputs[7] if len(mix_node.inputs) > 7 else mix_node.inputs[2]

        links.new(color_a, a_sock)
        links.new(color_b, b_sock)

        out_sock = None
        for s in mix_node.outputs:
            if s.type == 'RGBA': out_sock = s; break
        if not out_sock: out_sock = mix_node.outputs[2] if len(mix_node.outputs) > 2 else mix_node.outputs[0]
        return out_sock

    def get_sep_color(node, channel='Green'):
        for out in node.outputs:
            if channel in out.name: return out
        idx = {'Red':0, 'Green':1, 'Blue':2}.get(channel, 0)
        return node.outputs[idx] if len(node.outputs) > idx else node.outputs[0]

    val_diff_str = nodes.new('ShaderNodeValue'); val_diff_str.name = "diffuseStr_Value"; val_diff_str.outputs[0].default_value = get_xml_float('diffusestr', 1.0)
    col_diff = nodes.new('ShaderNodeRGB'); col_diff.name = "diffuse_color_RGB"; col_diff.outputs[0].default_value = get_xml_color('diffuse_color', (0.0, 0.0, 0.0, 1.0))
    val_diff_tiling = nodes.new('ShaderNodeValue'); val_diff_tiling.name = "diffuse_tiling_Value"; val_diff_tiling.outputs[0].default_value = get_xml_float('diffuse_tiling', 1.0)
    val_diff_tiling_v = nodes.new('ShaderNodeValue'); val_diff_tiling_v.name = "diffuse_tiling_v_Value"; val_diff_tiling_v.outputs[0].default_value = get_xml_float('diffuse_tiling_v', 1.0)

    val_diff_u = nodes.new('ShaderNodeValue'); val_diff_u.name = "DiffOffsetU_Value"; val_diff_u.outputs[0].default_value = get_xml_float('diffoffsetu', 0.0)
    val_diff_v = nodes.new('ShaderNodeValue'); val_diff_v.name = "DiffOffsetV_Value"; val_diff_v.outputs[0].default_value = get_xml_float('diffoffsetv', 0.0)
    val_diff_scale_v = nodes.new('ShaderNodeValue'); val_diff_scale_v.name = "DiffScaleV_Value"; val_diff_scale_v.outputs[0].default_value = get_xml_float('diffscalev', 1.0)
    val_diff_speed = nodes.new('ShaderNodeValue'); val_diff_speed.name = "DiffSpeed_Value"; val_diff_speed.outputs[0].default_value = get_xml_float('diffspeed', 0.05)

    val_det_str = nodes.new('ShaderNodeValue'); val_det_str.name = "diffuse_detailStr_Value"; val_det_str.outputs[0].default_value = get_xml_float('diffuse_detailstr', 1.0)
    col_det = nodes.new('ShaderNodeRGB'); col_det.name = "diffuse_detail_color_RGB"; col_det.outputs[0].default_value = get_xml_color('diffuse_detail_color', (0.0, 0.0, 0.0, 1.0))
    val_det_til_u = nodes.new('ShaderNodeValue'); val_det_til_u.name = "diffuse_detail_tiling_Value"; val_det_til_u.outputs[0].default_value = get_xml_float('diffuse_detail_tiling', 3.0)
    val_det_til_v = nodes.new('ShaderNodeValue'); val_det_til_v.name = "diffuse_detail_tiling_v_Value"; val_det_til_v.outputs[0].default_value = get_xml_float('diffuse_detail_tiling_v', 3.0)

    val_det_u = nodes.new('ShaderNodeValue'); val_det_u.name = "DiffDetailOffsetU_Value"; val_det_u.outputs[0].default_value = get_xml_float('diffdetailoffsetu', 0.0)
    val_det_v = nodes.new('ShaderNodeValue'); val_det_v.name = "DiffDetailOffsetV_Value"; val_det_v.outputs[0].default_value = get_xml_float('diffdetailoffsetv', 0.0)
    val_det_scale_v = nodes.new('ShaderNodeValue'); val_det_scale_v.name = "DiffDetailScaleV_Value"; val_det_scale_v.outputs[0].default_value = get_xml_float('diffdetailscalev', 1.0)
    val_det_speed = nodes.new('ShaderNodeValue'); val_det_speed.name = "DiffDetailSpeed_Value"; val_det_speed.outputs[0].default_value = get_xml_float('diffdetailspeed', 0.05)
    val_det_cutoff = nodes.new('ShaderNodeValue'); val_det_cutoff.name = "DiffDetailCutOff_Value"; val_det_cutoff.outputs[0].default_value = get_xml_float('diffdetailcutoff', 0.05)

    val_samples_base = nodes.new('ShaderNodeValue'); val_samples_base.name = "BaseSamples_Value"; val_samples_base.outputs[0].default_value = get_xml_float('basesamples', 0.0)
    val_samples_detail = nodes.new('ShaderNodeValue'); val_samples_detail.name = "Samples_Value"; val_samples_detail.outputs[0].default_value = get_xml_float('samples', 1.0)
    val_pulse_str = nodes.new('ShaderNodeValue'); val_pulse_str.name = "PulseStrength_Value"; val_pulse_str.outputs[0].default_value = get_xml_float('pulsestrength', 0.1)

    val_height_str = nodes.new('ShaderNodeValue'); val_height_str.name = "color_heightstr_Value"; val_height_str.outputs[0].default_value = get_xml_float('color_heightstr', 1.0)
    val_height_scale_v = nodes.new('ShaderNodeValue'); val_height_scale_v.name = "HeightScaleV_Value"; val_height_scale_v.outputs[0].default_value = get_xml_float('heightscalev', 1.0)
    val_height_off_u = nodes.new('ShaderNodeValue'); val_height_off_u.name = "HeightOffsetU_Value"; val_height_off_u.outputs[0].default_value = get_xml_float('heightoffsetu', 0.0)
    val_height_off_v = nodes.new('ShaderNodeValue'); val_height_off_v.name = "HeightOffsetV_Value"; val_height_off_v.outputs[0].default_value = get_xml_float('heightoffsetv', 0.0)
    val_color_factor = nodes.new('ShaderNodeValue'); val_color_factor.name = "colorFactor_Value"; val_color_factor.outputs[0].default_value = get_xml_float('colorfactor', 0.0)
    val_smoothness_max = nodes.new('ShaderNodeValue'); val_smoothness_max.name = "smoothnessMax_Value"; val_smoothness_max.outputs[0].default_value = get_xml_float('smoothnessmax', 0.0)

    val_norm_str = nodes.new('ShaderNodeValue'); val_norm_str.name = "NormalStr_Value"; val_norm_str.outputs[0].default_value = get_xml_float('normalstr', 1.0)
    val_norm_det_str = nodes.new('ShaderNodeValue'); val_norm_det_str.name = "NormalDetailStr_Value"; val_norm_det_str.outputs[0].default_value = get_xml_float('normal_detailstr', 1.0)
    val_norm_det_u = nodes.new('ShaderNodeValue'); val_norm_det_u.name = "NormalDetailTilingU_Value"; val_norm_det_u.outputs[0].default_value = get_xml_float('normal_detail_tiling', 3.0)
    val_norm_det_v = nodes.new('ShaderNodeValue'); val_norm_det_v.name = "NormalDetailTilingV_Value"; val_norm_det_v.outputs[0].default_value = get_xml_float('normal_detail_tiling_v', 3.0)

    val_hue = nodes.new('ShaderNodeValue'); val_hue.name = "base_hue_Value"; val_hue.outputs[0].default_value = get_xml_float('base_hue_shift', 0.0)
    val_sat = nodes.new('ShaderNodeValue'); val_sat.name = "base_sat_Value"; val_sat.outputs[0].default_value = get_xml_float('base_saturation_shift', 1.0)
    val_val = nodes.new('ShaderNodeValue'); val_val.name = "base_val_Value"; val_val.outputs[0].default_value = get_xml_float('base_brightness_shift', 1.0)
    val_contrast = nodes.new('ShaderNodeValue'); val_contrast.name = "base_contrast_Value"; val_contrast.outputs[0].default_value = get_xml_float('base_contrast_shift', 1.0)

    val_cloud_speed = nodes.new('ShaderNodeValue'); val_cloud_speed.name = "cloud_speed_Value"; val_cloud_speed.outputs[0].default_value = get_xml_float('cloud_speed', 0.05)

    val_density = nodes.new('ShaderNodeValue'); val_density.name = "fDensity_Value"; val_density.outputs[0].default_value = get_xml_float('fdensity', 1.0)
    val_esun = nodes.new('ShaderNodeValue'); val_esun.name = "m_ESun_Value"; val_esun.outputs[0].default_value = get_xml_float('m_esun', 2.0)
    val_kr = nodes.new('ShaderNodeValue'); val_kr.name = "m_Kr_Value"; val_kr.outputs[0].default_value = get_xml_float('m_kr', 0.0025)
    val_km = nodes.new('ShaderNodeValue'); val_km.name = "m_Km_Value"; val_km.outputs[0].default_value = get_xml_float('m_km', 0.0010)
    val_rim_sharp = nodes.new('ShaderNodeValue'); val_rim_sharp.name = "Rim_Sharpness"; val_rim_sharp.outputs[0].default_value = 3.5

    val_scale_depth = nodes.new('ShaderNodeValue'); val_scale_depth.name = "fScaleDepth_Value"; val_scale_depth.outputs[0].default_value = get_xml_float('fscaledepth', 0.25)
    val_inner_rad = nodes.new('ShaderNodeValue'); val_inner_rad.name = "fInnerRadius_Value"; val_inner_rad.outputs[0].default_value = get_xml_float('finnerradius', 0.0)
    val_outer_rad = nodes.new('ShaderNodeValue'); val_outer_rad.name = "fOuterRadius_Value"; val_outer_rad.outputs[0].default_value = get_xml_float('fouterradius', 0.0)
    val_wave_r = nodes.new('ShaderNodeValue'); val_wave_r.name = "wavelength_red_Value"; val_wave_r.outputs[0].default_value = get_xml_float('wavelength_red', 0.65)
    val_wave_g = nodes.new('ShaderNodeValue'); val_wave_g.name = "wavelength_green_Value"; val_wave_g.outputs[0].default_value = get_xml_float('wavelength_green', 0.57)
    val_wave_b = nodes.new('ShaderNodeValue'); val_wave_b.name = "wavelength_blue_Value"; val_wave_b.outputs[0].default_value = get_xml_float('wavelength_blue', 0.475)

    ui_nodes = [
        val_diff_str, col_diff, val_diff_tiling, val_diff_tiling_v, val_diff_u, val_diff_v, val_diff_scale_v, val_diff_speed,
        val_det_str, col_det, val_det_til_u, val_det_til_v, val_det_u, val_det_v, val_det_scale_v, val_det_speed, val_det_cutoff,
        val_samples_base, val_samples_detail, val_pulse_str,
        val_height_str, val_height_scale_v, val_height_off_u, val_height_off_v, val_color_factor, val_smoothness_max,
        val_norm_str, val_norm_det_str, val_norm_det_u, val_norm_det_v,
        val_hue, val_sat, val_val, val_contrast, val_cloud_speed,
        val_density, val_esun, val_kr, val_km, val_rim_sharp, val_scale_depth, val_inner_rad, val_outer_rad, val_wave_r, val_wave_g, val_wave_b
    ]
    for i, n in enumerate(ui_nodes):
        n.location = (-1800, 1500 - (i * 45))

    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (4500, 0)
    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (3800, 0)

    node_bsdf.inputs['Roughness'].default_value = 1.0
    if 'Specular IOR Level' in node_bsdf.inputs:
        node_bsdf.inputs['Specular IOR Level'].default_value = 0.0
    if 'Specular' in node_bsdf.inputs:
        node_bsdf.inputs['Specular'].default_value = 0.0

    uv_node = nodes.new('ShaderNodeTexCoord')
    raw_uv = uv_node.outputs['UV']

    t_diff = add_tex("diffuse_map", is_data=False)
    t_diff_det = add_tex("diffuse_detail_map", is_data=False)
    t_height = add_tex("color_height_map", is_data=False)
    t_norm = add_tex("normal_map", is_data=True)

    t_diff.location = (-600, 500)
    t_diff_det.location = (-600, 100)
    t_height.location = (600, 400)
    t_norm.location = (-600, -300)

    time_node = nodes.new('ShaderNodeValue')
    time_node.name = "Time_Frame"
    time_node.label = "Time (Frame)"
    time_node.outputs[0].default_value = 1.0

    sep_uv = nodes.new('ShaderNodeSeparateXYZ')
    sep_uv.location = (-1300, 500)
    links.new(raw_uv, sep_uv.inputs[0])
    u_raw = sep_uv.outputs[0]
    v_raw = sep_uv.outputs[1]

    math_u_tile = nodes.new('ShaderNodeMath'); math_u_tile.operation = 'MULTIPLY'
    math_u_tile.location = (-1100, 600)
    links.new(u_raw, math_u_tile.inputs[0])
    links.new(val_diff_tiling.outputs[0], math_u_tile.inputs[1])

    math_speed = nodes.new('ShaderNodeMath'); math_speed.operation = 'MULTIPLY'
    math_speed.location = (-1300, 750)
    links.new(time_node.outputs[0], math_speed.inputs[0])
    links.new(val_diff_speed.outputs[0], math_speed.inputs[1])

    math_speed_scaled = nodes.new('ShaderNodeMath'); math_speed_scaled.operation = 'MULTIPLY'; math_speed_scaled.inputs[1].default_value = 0.05
    math_speed_scaled.location = (-1100, 750)
    links.new(math_speed.outputs[0], math_speed_scaled.inputs[0])

    math_u_off = nodes.new('ShaderNodeMath'); math_u_off.operation = 'ADD'
    math_u_off.location = (-900, 750)
    links.new(val_diff_u.outputs[0], math_u_off.inputs[0])
    links.new(math_speed_scaled.outputs[0], math_u_off.inputs[1])

    math_u_final = nodes.new('ShaderNodeMath'); math_u_final.operation = 'ADD'
    math_u_final.location = (-750, 650)
    links.new(math_u_tile.outputs[0], math_u_final.inputs[0])
    links.new(math_u_off.outputs[0], math_u_final.inputs[1])

    math_v_scale = nodes.new('ShaderNodeMath'); math_v_scale.operation = 'MULTIPLY'
    math_v_scale.location = (-1100, 450)
    links.new(v_raw, math_v_scale.inputs[0])
    links.new(val_diff_scale_v.outputs[0], math_v_scale.inputs[1])

    math_v_tile = nodes.new('ShaderNodeMath'); math_v_tile.operation = 'MULTIPLY'
    math_v_tile.location = (-900, 450)
    links.new(math_v_scale.outputs[0], math_v_tile.inputs[0])
    links.new(val_diff_tiling_v.outputs[0], math_v_tile.inputs[1])

    math_v_final = nodes.new('ShaderNodeMath'); math_v_final.operation = 'ADD'
    math_v_final.location = (-750, 450)
    links.new(math_v_tile.outputs[0], math_v_final.inputs[0])
    links.new(val_diff_v.outputs[0], math_v_final.inputs[1])

    comb_base_uv = nodes.new('ShaderNodeCombineXYZ')
    comb_base_uv.location = (-600, 550)
    links.new(math_u_final.outputs[0], comb_base_uv.inputs[0])
    links.new(math_v_final.outputs[0], comb_base_uv.inputs[1])
    links.new(comb_base_uv.outputs[0], t_diff.inputs['Vector'])

    comb_diff_str = nodes.new('ShaderNodeCombineXYZ')
    comb_diff_str.location = (-350, 400)
    links.new(val_diff_str.outputs[0], comb_diff_str.inputs[0])
    links.new(val_diff_str.outputs[0], comb_diff_str.inputs[1])
    links.new(val_diff_str.outputs[0], comb_diff_str.inputs[2])

    math_diff_str = nodes.new('ShaderNodeVectorMath'); math_diff_str.operation = 'MULTIPLY'
    math_diff_str.location = (-200, 500)
    links.new(t_diff.outputs['Color'], math_diff_str.inputs[0])
    links.new(comb_diff_str.outputs[0], math_diff_str.inputs[1])
    color_base_diffuse = math_diff_str.outputs[0]

    det_u_tile = nodes.new('ShaderNodeMath'); det_u_tile.operation = 'MULTIPLY'
    det_u_tile.location = (-1100, 200)
    links.new(u_raw, det_u_tile.inputs[0])
    links.new(val_det_til_u.outputs[0], det_u_tile.inputs[1])

    det_speed = nodes.new('ShaderNodeMath'); det_speed.operation = 'MULTIPLY'
    det_speed.location = (-1300, 300)
    links.new(time_node.outputs[0], det_speed.inputs[0])
    links.new(val_det_speed.outputs[0], det_speed.inputs[1])

    det_speed_scaled = nodes.new('ShaderNodeMath'); det_speed_scaled.operation = 'MULTIPLY'; det_speed_scaled.inputs[1].default_value = 0.05
    det_speed_scaled.location = (-1100, 300)
    links.new(det_speed.outputs[0], det_speed_scaled.inputs[0])

    det_u_off = nodes.new('ShaderNodeMath'); det_u_off.operation = 'ADD'
    det_u_off.location = (-900, 300)
    links.new(val_det_u.outputs[0], det_u_off.inputs[0])
    links.new(det_speed_scaled.outputs[0], det_u_off.inputs[1])

    det_u_final = nodes.new('ShaderNodeMath'); det_u_final.operation = 'ADD'
    det_u_final.location = (-750, 250)
    links.new(det_u_tile.outputs[0], det_u_final.inputs[0])
    links.new(det_u_off.outputs[0], det_u_final.inputs[1])

    det_v_scale = nodes.new('ShaderNodeMath'); det_v_scale.operation = 'MULTIPLY'
    det_v_scale.location = (-1100, 50)
    links.new(v_raw, det_v_scale.inputs[0])
    links.new(val_det_scale_v.outputs[0], det_v_scale.inputs[1])

    det_v_tile = nodes.new('ShaderNodeMath'); det_v_tile.operation = 'MULTIPLY'
    det_v_tile.location = (-900, 50)
    links.new(det_v_scale.outputs[0], det_v_tile.inputs[0])
    links.new(val_det_til_v.outputs[0], det_v_tile.inputs[1])

    det_v_final = nodes.new('ShaderNodeMath'); det_v_final.operation = 'ADD'
    det_v_final.location = (-750, 50)
    links.new(det_v_tile.outputs[0], det_v_final.inputs[0])
    links.new(val_det_v.outputs[0], det_v_final.inputs[1])

    comb_det_uv = nodes.new('ShaderNodeCombineXYZ')
    comb_det_uv.location = (-600, 150)
    links.new(det_u_final.outputs[0], comb_det_uv.inputs[0])
    links.new(det_v_final.outputs[0], comb_det_uv.inputs[1])
    links.new(comb_det_uv.outputs[0], t_diff_det.inputs['Vector'])

    sep_det = nodes.new('ShaderNodeSeparateColor')
    sep_det.location = (-350, 100)
    links.new(t_diff_det.outputs['Color'], sep_det.inputs[0])
    sep_det_r = get_sep_color(sep_det, 'Red')

    smooth_sub = nodes.new('ShaderNodeMath'); smooth_sub.operation = 'SUBTRACT'; smooth_sub.inputs[1].default_value = 0.2
    smooth_sub.location = (-350, -50)
    links.new(val_det_cutoff.outputs[0], smooth_sub.inputs[0])

    smooth_add = nodes.new('ShaderNodeMath'); smooth_add.operation = 'ADD'; smooth_add.inputs[1].default_value = 0.001
    smooth_add.location = (-350, -180)
    links.new(val_det_cutoff.outputs[0], smooth_add.inputs[0])

    det_map_range = nodes.new('ShaderNodeMapRange'); det_map_range.interpolation_type = 'SMOOTHSTEP'
    det_map_range.location = (-150, -50)
    links.new(sep_det_r, det_map_range.inputs[0])
    links.new(smooth_sub.outputs[0], det_map_range.inputs[1])
    links.new(smooth_add.outputs[0], det_map_range.inputs[2])

    det_fac = nodes.new('ShaderNodeMath'); det_fac.operation = 'MULTIPLY'
    det_fac.location = (50, -50)
    links.new(det_map_range.outputs[0], det_fac.inputs[0])
    links.new(val_det_str.outputs[0], det_fac.inputs[1])

    mix_det = nodes.new('ShaderNodeMix'); mix_det.data_type = 'RGBA'; mix_det.blend_type = 'MULTIPLY'
    mix_det.location = (200, 300)
    color_after_detail = link_mix_rgba(mix_det, det_fac.outputs[0], color_base_diffuse, t_diff_det.outputs['Color'])

    u_ramp_mul = nodes.new('ShaderNodeMath'); u_ramp_mul.operation = 'MULTIPLY'; u_ramp_mul.inputs[1].default_value = 0.125
    u_ramp_mul.location = (0, 700)
    links.new(val_height_off_u.outputs[0], u_ramp_mul.inputs[0])

    u_ramp_final = nodes.new('ShaderNodeMath'); u_ramp_final.operation = 'ADD'; u_ramp_final.inputs[0].default_value = 0.0625
    u_ramp_final.location = (150, 700)
    links.new(u_ramp_mul.outputs[0], u_ramp_final.inputs[1])

    sep_diff_g = nodes.new('ShaderNodeSeparateColor')
    sep_diff_g.location = (0, 500)
    links.new(color_after_detail, sep_diff_g.inputs[0])
    green_ch = get_sep_color(sep_diff_g, 'Green')

    time_pulse = nodes.new('ShaderNodeMath'); time_pulse.operation = 'MULTIPLY'; time_pulse.inputs[1].default_value = 0.05
    time_pulse.location = (-150, 600)
    links.new(time_node.outputs[0], time_pulse.inputs[0])

    sine_pulse = nodes.new('ShaderNodeMath'); sine_pulse.operation = 'SINE'
    sine_pulse.location = (0, 600)
    links.new(time_pulse.outputs[0], sine_pulse.inputs[0])

    pulse_mul = nodes.new('ShaderNodeMath'); pulse_mul.operation = 'MULTIPLY'
    pulse_mul.location = (150, 600)
    links.new(sine_pulse.outputs[0], pulse_mul.inputs[0])
    links.new(val_pulse_str.outputs[0], pulse_mul.inputs[1])

    g_plus_pulse = nodes.new('ShaderNodeMath'); g_plus_pulse.operation = 'ADD'
    g_plus_pulse.location = (300, 500)
    links.new(green_ch, g_plus_pulse.inputs[0])
    links.new(pulse_mul.outputs[0], g_plus_pulse.inputs[1])

    v_scaled = nodes.new('ShaderNodeMath'); v_scaled.operation = 'MULTIPLY'
    v_scaled.location = (450, 500)
    links.new(g_plus_pulse.outputs[0], v_scaled.inputs[0])
    links.new(val_height_scale_v.outputs[0], v_scaled.inputs[1])

    v_plus_off = nodes.new('ShaderNodeMath'); v_plus_off.operation = 'ADD'
    v_plus_off.location = (600, 500)
    links.new(v_scaled.outputs[0], v_plus_off.inputs[0])
    links.new(val_height_off_v.outputs[0], v_plus_off.inputs[1])

    v_clamp = nodes.new('ShaderNodeClamp')
    v_clamp.location = (750, 500)
    v_clamp.inputs['Min'].default_value = 0.01
    v_clamp.inputs['Max'].default_value = 0.99
    links.new(v_plus_off.outputs[0], v_clamp.inputs['Value'])

    v_ramp_final = nodes.new('ShaderNodeMath'); v_ramp_final.operation = 'SUBTRACT'; v_ramp_final.inputs[0].default_value = 1.0
    v_ramp_final.location = (900, 500)
    links.new(v_clamp.outputs['Result'], v_ramp_final.inputs[1])

    comb_ramp_uv = nodes.new('ShaderNodeCombineXYZ')
    comb_ramp_uv.location = (1050, 600)
    links.new(u_ramp_final.outputs[0], comb_ramp_uv.inputs[0])
    links.new(v_ramp_final.outputs[0], comb_ramp_uv.inputs[1])
    links.new(comb_ramp_uv.outputs[0], t_height.inputs['Vector'])

    comb_h_str = nodes.new('ShaderNodeCombineXYZ')
    comb_h_str.location = (850, 300)
    links.new(val_height_str.outputs[0], comb_h_str.inputs[0])
    links.new(val_height_str.outputs[0], comb_h_str.inputs[1])
    links.new(val_height_str.outputs[0], comb_h_str.inputs[2])

    height_scaled = nodes.new('ShaderNodeVectorMath'); height_scaled.operation = 'MULTIPLY'
    height_scaled.location = (1050, 400)
    links.new(t_height.outputs['Color'], height_scaled.inputs[0])
    links.new(comb_h_str.outputs[0], height_scaled.inputs[1])

    mix_height = nodes.new('ShaderNodeMix'); mix_height.data_type = 'RGBA'; mix_height.blend_type = 'MIX'
    mix_height.location = (1300, 300)
    has_height_map = 1.0 if (t_height.image is not None or any(k.lower() in ['color_height_map', 'height_map'] for k in props.keys())) else 0.0
    sun_surface = link_mix_rgba(mix_height, has_height_map, color_after_detail, height_scaled.outputs[0])

    node_hsv = nodes.new('ShaderNodeHueSaturation')
    node_hsv.location = (1750, 300)

    math_hue_div = nodes.new('ShaderNodeMath'); math_hue_div.operation = 'DIVIDE'; math_hue_div.inputs[1].default_value = 360.0
    math_hue_div.location = (1300, 100)
    links.new(val_hue.outputs[0], math_hue_div.inputs[0])

    math_hue_add = nodes.new('ShaderNodeMath'); math_hue_add.operation = 'ADD'; math_hue_add.inputs[1].default_value = 0.5
    math_hue_add.location = (1450, 100)
    links.new(math_hue_div.outputs[0], math_hue_add.inputs[0])

    math_hue_frac = nodes.new('ShaderNodeMath'); math_hue_frac.operation = 'FRACT'
    math_hue_frac.location = (1600, 100)
    links.new(math_hue_add.outputs[0], math_hue_frac.inputs[0])

    links.new(math_hue_frac.outputs[0], node_hsv.inputs['Hue'])
    links.new(val_sat.outputs[0], node_hsv.inputs['Saturation'])
    links.new(val_val.outputs[0], node_hsv.inputs['Value'])
    links.new(sun_surface, node_hsv.inputs['Color'])

    vec_sub_half = nodes.new('ShaderNodeVectorMath'); vec_sub_half.operation = 'SUBTRACT'; vec_sub_half.inputs[1].default_value = (0.5, 0.5, 0.5)
    vec_sub_half.location = (1950, 300)
    links.new(node_hsv.outputs['Color'], vec_sub_half.inputs[0])

    comb_contrast = nodes.new('ShaderNodeCombineXYZ')
    comb_contrast.location = (1950, 150)
    links.new(val_contrast.outputs[0], comb_contrast.inputs[0])
    links.new(val_contrast.outputs[0], comb_contrast.inputs[1])
    links.new(val_contrast.outputs[0], comb_contrast.inputs[2])

    vec_mul_contrast = nodes.new('ShaderNodeVectorMath'); vec_mul_contrast.operation = 'MULTIPLY'
    vec_mul_contrast.location = (2150, 300)
    links.new(vec_sub_half.outputs[0], vec_mul_contrast.inputs[0])
    links.new(comb_contrast.outputs[0], vec_mul_contrast.inputs[1])

    vec_add_half = nodes.new('ShaderNodeVectorMath'); vec_add_half.operation = 'ADD'; vec_add_half.inputs[1].default_value = (0.5, 0.5, 0.5)
    vec_add_half.location = (2350, 300)
    links.new(vec_mul_contrast.outputs[0], vec_add_half.inputs[0])

    vec_clamp_min = nodes.new('ShaderNodeVectorMath'); vec_clamp_min.operation = 'MAXIMUM'; vec_clamp_min.inputs[1].default_value = (0.0, 0.0, 0.0)
    vec_clamp_min.location = (2550, 300)
    links.new(vec_add_half.outputs[0], vec_clamp_min.inputs[0])

    final_sun_surface = vec_clamp_min.outputs[0]

    layer_weight = nodes.new('ShaderNodeLayerWeight')
    layer_weight.location = (2500, -200)

    rim_inv = nodes.new('ShaderNodeMath'); rim_inv.operation = 'SUBTRACT'; rim_inv.inputs[0].default_value = 1.0
    rim_inv.location = (2650, -200)
    links.new(layer_weight.outputs['Facing'], rim_inv.inputs[1])

    rim_pow = nodes.new('ShaderNodeMath'); rim_pow.operation = 'POWER'
    rim_pow.location = (2800, -200)
    links.new(rim_inv.outputs[0], rim_pow.inputs[0])
    links.new(val_rim_sharp.outputs[0], rim_pow.inputs[1])

    kr_km_add = nodes.new('ShaderNodeMath'); kr_km_add.operation = 'ADD'
    kr_km_add.location = (2550, -400)
    links.new(val_kr.outputs[0], kr_km_add.inputs[0])
    links.new(val_km.outputs[0], kr_km_add.inputs[1])

    kr_esun = nodes.new('ShaderNodeMath'); kr_esun.operation = 'MULTIPLY'
    kr_esun.location = (2750, -400)
    links.new(kr_km_add.outputs[0], kr_esun.inputs[0])
    links.new(val_esun.outputs[0], kr_esun.inputs[1])

    kr_dens = nodes.new('ShaderNodeMath'); kr_dens.operation = 'MULTIPLY'
    kr_dens.location = (2950, -400)
    links.new(kr_esun.outputs[0], kr_dens.inputs[0])
    links.new(val_density.outputs[0], kr_dens.inputs[1])

    rim_int = nodes.new('ShaderNodeMath'); rim_int.operation = 'MULTIPLY'
    rim_int.location = (3150, -300)
    links.new(rim_pow.outputs[0], rim_int.inputs[0])
    links.new(kr_dens.outputs[0], rim_int.inputs[1])

    comb_wave = nodes.new('ShaderNodeCombineXYZ')
    comb_wave.location = (2950, -200)
    links.new(val_wave_r.outputs[0], comb_wave.inputs[0])
    links.new(val_wave_g.outputs[0], comb_wave.inputs[1])
    links.new(val_wave_b.outputs[0], comb_wave.inputs[2])

    rim_color = nodes.new('ShaderNodeVectorMath'); rim_color.operation = 'MULTIPLY'
    rim_color.location = (3350, -300)
    links.new(comb_wave.outputs[0], rim_color.inputs[0])
    links.new(rim_int.outputs[0], rim_color.inputs[1])

    final_output_color = nodes.new('ShaderNodeVectorMath'); final_output_color.operation = 'ADD'
    final_output_color.location = (3550, 0)
    links.new(final_sun_surface, final_output_color.inputs[0])
    links.new(rim_color.outputs[0], final_output_color.inputs[1])

    has_normal = (t_norm.image is not None) or any(k.lower() == 'normal_map' for k in props.keys())
    sun_hdr_sock = final_output_color.outputs[0]
    if has_normal:
        links.new(comb_base_uv.outputs[0], t_norm.inputs['Vector'])
        norm_str_scale = nodes.new('ShaderNodeMath')
        norm_str_scale.operation = 'MULTIPLY'
        norm_str_scale.inputs[1].default_value = 0.1
        norm_str_scale.location = (3400, -380)
        links.new(val_norm_str.outputs[0], norm_str_scale.inputs[0])

        struct_col = nodes.new('ShaderNodeVectorMath')
        struct_col.operation = 'SCALE'
        struct_col.location = (3560, -380)
        links.new(t_norm.outputs['Color'], struct_col.inputs[0])
        links.new(norm_str_scale.outputs[0], struct_col.inputs['Scale'])

        add_struct = nodes.new('ShaderNodeVectorMath')
        add_struct.operation = 'ADD'
        add_struct.location = (3720, 0)
        links.new(sun_hdr_sock, add_struct.inputs[0])
        links.new(struct_col.outputs['Vector'], add_struct.inputs[1])
        sun_hdr_sock = add_struct.outputs['Vector']

    gam_sun = nodes.new('ShaderNodeGamma')
    gam_sun.inputs['Gamma'].default_value = 2.2
    gam_sun.location = (3900, 0)
    links.new(sun_hdr_sock, gam_sun.inputs['Color'])

    node_emis = nodes.new('ShaderNodeEmission')
    node_emis.inputs['Strength'].default_value = 2.0
    node_emis.location = (4120, 0)
    links.new(gam_sun.outputs['Color'], node_emis.inputs['Color'])

    links.new(node_emis.outputs['Emission'], node_out.inputs['Surface'])

    return mat
