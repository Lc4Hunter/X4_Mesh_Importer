import math
from . import x4_planet_crafter_p1_planet_gas as gas_ui

SHADER_DEFAULTS = {
    'AnisoX_Value': 1.0,
    'AnisoY_Value': 1.0,
    'diffuseStr_Value': 1.0,
    'DiffOffsetU_Value': 0.0,
    'diffuse_detail_tiling_Value': 3.0,
    'diffuse_detail_tiling_v_Value': 3.0,
    'diffuse_detailStr_Value': 1.0,
    'DiffDetailOffsetU_Value': 0.0,
    'DiffDetailOffsetV_Value': 0.0,
    'PolarScale_Value': 0.5,
    'IceColScale_Value': 0.0,
    'color_plains_RGB': (0.5, 0.0, 0.0, 1.0),
    'WaterLevel_Value': 0.15,
    'citylevel_Value': 0.15,
    'citymapStr_Value': 1.0,
    'color_glowStr_Value': 1.0,
    'citymap_tiling_Value': 1.0,
    'citymap_tiling_v_Value': 1.0,
    'NormalStr_Value': 1.0,
    'NormalDetailStr_Value': 1.0,
    'NormalDetailTilingU_Value': 3.0,
    'NormalDetailTilingV_Value': 3.0,
    'environmentStr_Value': 1.3,
    'base_hue_Value': 0.0,
    'base_sat_Value': 1.0,
    'base_val_Value': 1.0,
    'base_contrast_Value': 1.0,
    'cloudmapStr_Value': 1.3,
    'cloudCutOff_Value': 0.2,
    'denseCutOff_Value': 0.5,
    'cloud_speed_Value': 0.0012,
    'CloudsMaskStr_Value': 1.0,
    'CloudsDiffOffsetU_Value': 0.0,
    'CloudsDetailStr_Value': 1.3,
    'CloudsDetailTilingU_Value': 3.0,
    'CloudsDetailTilingV_Value': 3.0,
    'CloudsDetailOffsetU_Value': 0.0,
    'CloudsDetailOffsetV_Value': 0.0,
    'ColorAtmo_RGB': (0.0, 0.0, 0.0, 1.0),
    'fDensity_Value': 1.0,
    'fOuterRadius_Value': 0.0,
    'fInnerRadius_Value': 0.0,
    'fScaleDepth_Value': 0.25,
    'm_ESun_Value': 2.0,
    'm_Kr_Value': 0.0025,
    'm_Km_Value': 0.0010,
    'wavelength_red_Value': 0.65,
    'wavelength_green_Value': 0.57,
    'wavelength_blue_Value': 0.475,
}

SHADER_PROPS = {
    'AnisoX': {'type': 'float', 'name': 'Anisotropy X', 'min': 0.0, 'max': 2.0, 'soft_min': 0.0, 'soft_max': 1.5, 'node': 'AnisoX_Value'},
    'AnisoY': {'type': 'float', 'name': 'Anisotropy Y', 'min': 0.0, 'max': 2.0, 'soft_min': 0.0, 'soft_max': 1.5, 'node': 'AnisoY_Value'},

    'diffuseStr': {'type': 'float', 'name': 'Diffuse Str', 'min': 0.0, 'max': 5.0, 'soft_min': 0.0, 'soft_max': 2.0, 'node': 'diffuseStr_Value'},
    'DiffOffsetU': {'type': 'float', 'name': 'Offset U', 'min': 0.0, 'max': 1.0, 'node': 'DiffOffsetU_Value'},

    'diffuse_detailStr': {'type': 'float', 'name': 'Detail Str', 'min': 0.0, 'max': 10.0, 'soft_min': 0.0, 'soft_max': 3.0, 'node': 'diffuse_detailStr_Value'},
    'diffuse_detail_tiling': {'type': 'float', 'name': 'Tiling U', 'min': 0.05, 'max': 50.0, 'soft_min': 0.5, 'soft_max': 15.0, 'node': 'diffuse_detail_tiling_Value'},
    'diffuse_detail_tiling_v': {'type': 'float', 'name': 'Tiling V', 'min': 0.05, 'max': 50.0, 'soft_min': 0.5, 'soft_max': 15.0, 'node': 'diffuse_detail_tiling_v_Value'},
    'DiffDetailOffsetU': {'type': 'float', 'name': 'Detail Offset U', 'min': 0.0, 'max': 1.0, 'node': 'DiffDetailOffsetU_Value'},
    'DiffDetailOffsetV': {'type': 'float', 'name': 'Detail Offset V', 'min': 0.0, 'max': 1.0, 'node': 'DiffDetailOffsetV_Value'},

    'PolarScale': {'type': 'float', 'name': 'Polar Scale (1.0 = Off)', 'min': 0.0, 'max': 1.0, 'node': 'PolarScale_Value'},
    'IceColScale': {'type': 'float', 'name': 'Use Ice Color (0=Plains, 1=Polar)', 'min': 0.0, 'max': 1.0, 'node': 'IceColScale_Value'},

    'col_plains': {'type': 'color', 'name': 'Plains Color', 'node': 'color_plains_RGB'},
    'waterlevel': {'type': 'float', 'name': 'Plains Level (waterlevel)', 'min': 0.0, 'max': 1.0, 'node': 'WaterLevel_Value'},

    'citylevel': {'type': 'float', 'name': 'Population (citylevel)', 'min': -0.1, 'max': 1.0, 'node': 'citylevel_Value'},
    'citymapStr': {'type': 'float', 'name': 'City Strength [XML]', 'min': 0.0, 'max': 20.0, 'soft_min': 0.0, 'soft_max': 5.0, 'node': 'citymapStr_Value'},
    'color_glowStr': {'type': 'float', 'name': 'Glow Strength', 'min': 0.0, 'max': 20.0, 'soft_min': 0.0, 'soft_max': 5.0, 'node': 'color_glowStr_Value'},
    'citymap_tiling': {'type': 'float', 'name': 'City Tiling U', 'min': 0.1, 'max': 40.0, 'soft_min': 0.5, 'soft_max': 10.0, 'node': 'citymap_tiling_Value'},
    'citymap_tiling_v': {'type': 'float', 'name': 'City Tiling V', 'min': 0.1, 'max': 40.0, 'soft_min': 0.5, 'soft_max': 10.0, 'node': 'citymap_tiling_v_Value'},

    'normalStr': {'type': 'float', 'name': 'Normal Str', 'min': 0.0, 'max': 10.0, 'soft_min': 0.0, 'soft_max': 5.0, 'node': 'NormalStr_Value'},
    'normal_detailStr': {'type': 'float', 'name': 'Normal Detail Str', 'min': 0.0, 'max': 10.0, 'soft_min': 0.0, 'soft_max': 5.0, 'node': 'NormalDetailStr_Value'},
    'normal_detail_tiling': {'type': 'float', 'name': 'Normal Tiling U', 'min': 0.1, 'max': 50.0, 'soft_min': 0.5, 'soft_max': 15.0, 'node': 'NormalDetailTilingU_Value'},
    'normal_detail_tiling_v': {'type': 'float', 'name': 'Normal Tiling V', 'min': 0.1, 'max': 50.0, 'soft_min': 0.5, 'soft_max': 15.0, 'node': 'NormalDetailTilingV_Value'},

    'environmentStr': {'type': 'float', 'name': 'Environment Str [Unused in X4]', 'min': 0.0, 'max': 5.0, 'node': 'environmentStr_Value'},

    'base_hue_shift': {'type': 'float', 'name': 'Hue Shift (0-360)', 'min': 0.0, 'max': 360.0, 'node': 'base_hue_Value'},
    'base_saturation_shift': {'type': 'float', 'name': 'Saturation', 'min': 0.0, 'max': 4.0, 'soft_min': 0.0, 'soft_max': 2.0, 'node': 'base_sat_Value'},
    'base_brightness_shift': {'type': 'float', 'name': 'Brightness', 'min': 0.0, 'max': 4.0, 'soft_min': 0.0, 'soft_max': 2.0, 'node': 'base_val_Value'},
    'base_contrast_shift': {'type': 'float', 'name': 'Contrast', 'min': 0.0, 'max': 4.0, 'soft_min': 0.0, 'soft_max': 2.0, 'node': 'base_contrast_Value'},

    'cloudmapstr': {'type': 'float', 'name': 'Cloud Map Str [Unused in Moon GLSL]', 'min': 0.0, 'max': 5.0, 'node': 'cloudmapStr_Value'},
    'cloudCutOff': {'type': 'float', 'name': 'Cloud Cutoff (>=1.4 = Off)', 'min': 0.0, 'max': 2.5, 'soft_min': 0.0, 'soft_max': 1.8, 'node': 'cloudCutOff_Value'},
    'denseCutOff': {'type': 'float', 'name': 'Dense Cutoff (>=1.4 = Off)', 'min': 0.0, 'max': 2.5, 'soft_min': 0.0, 'soft_max': 1.8, 'node': 'denseCutOff_Value'},
    'cloud_speed': {'type': 'float', 'name': 'Cloud / Rotation Speed', 'min': -1.0, 'max': 1.0, 'soft_min': -0.05, 'soft_max': 0.05, 'node': 'cloud_speed_Value'},
    'clouds_maskStr': {'type': 'float', 'name': 'Cloud Mask Str', 'min': 0.0, 'max': 5.0, 'soft_min': 0.0, 'soft_max': 2.0, 'node': 'CloudsMaskStr_Value'},
    'CloudsDiffOffsetU': {'type': 'float', 'name': 'Clouds Offset U', 'min': 0.0, 'max': 1.0, 'node': 'CloudsDiffOffsetU_Value'},
    'clouds_detailStr': {'type': 'float', 'name': 'Detail Mask Str', 'min': 0.0, 'max': 5.0, 'soft_min': 0.0, 'soft_max': 2.5, 'node': 'CloudsDetailStr_Value'},
    'clouds_detail_tiling': {'type': 'float', 'name': 'Detail Mask Tiling U', 'min': 0.1, 'max': 60.0, 'soft_min': 0.5, 'soft_max': 15.0, 'node': 'CloudsDetailTilingU_Value'},
    'clouds_detail_tiling_v': {'type': 'float', 'name': 'Detail Mask Tiling V', 'min': 0.1, 'max': 60.0, 'soft_min': 0.5, 'soft_max': 15.0, 'node': 'CloudsDetailTilingV_Value'},
    'CloudsDiffDetailOffsetU': {'type': 'float', 'name': 'Detail Offset U', 'min': 0.0, 'max': 1.0, 'node': 'CloudsDetailOffsetU_Value'},
    'CloudsDiffDetailOffsetV': {'type': 'float', 'name': 'Detail Offset V', 'min': 0.0, 'max': 1.0, 'node': 'CloudsDetailOffsetV_Value'},

    'col_atmo': {'type': 'color', 'name': 'Atmo Color (color_atmo)', 'node': 'ColorAtmo_RGB'},
    'fDensity': {'type': 'float', 'name': 'Atmo Density (fDensity)', 'min': 0.0, 'max': 5.0, 'soft_min': 0.0, 'soft_max': 1.0, 'node': 'fDensity_Value'},
    'fOuterRadius': {'type': 'float', 'name': 'Outer Radius', 'min': 0.0, 'max': 1000000000.0, 'soft_min': 100.0, 'soft_max': 100000000.0, 'node': 'fOuterRadius_Value'},
    'fInnerRadius': {'type': 'float', 'name': 'Inner Radius', 'min': 0.0, 'max': 1000000000.0, 'soft_min': 100.0, 'soft_max': 100000000.0, 'node': 'fInnerRadius_Value'},
    'fScaleDepth': {'type': 'float', 'name': 'Scale Depth', 'min': 0.01, 'max': 1.0, 'soft_min': 0.05, 'soft_max': 1.0, 'node': 'fScaleDepth_Value'},
    'm_ESun': {'type': 'float', 'name': 'Sun Brightness (m_ESun)', 'min': 0.0, 'max': 1000.0, 'soft_min': 0.0, 'soft_max': 30.0, 'node': 'm_ESun_Value'},
    'm_Kr': {'type': 'float', 'name': 'Rayleigh (m_Kr)', 'min': 0.0, 'max': 1.0, 'soft_min': 0.0, 'soft_max': 0.02, 'node': 'm_Kr_Value'},
    'm_Km': {'type': 'float', 'name': 'Mie (m_Km)', 'min': 0.0, 'max': 1.0, 'soft_min': 0.0, 'soft_max': 0.02, 'node': 'm_Km_Value'},
    'wavelength_red': {'type': 'float', 'name': 'Wavelength Red', 'min': 0.05, 'max': 255.0, 'soft_min': 0.20, 'soft_max': 1.50, 'node': 'wavelength_red_Value'},
    'wavelength_green': {'type': 'float', 'name': 'Wavelength Green', 'min': 0.05, 'max': 255.0, 'soft_min': 0.20, 'soft_max': 1.50, 'node': 'wavelength_green_Value'},
    'wavelength_blue': {'type': 'float', 'name': 'Wavelength Blue', 'min': 0.05, 'max': 255.0, 'soft_min': 0.20, 'soft_max': 1.50, 'node': 'wavelength_blue_Value'},
}


def format_float(val):
    s = f"{float(val):.6f}".rstrip('0')
    if s.endswith('.'):
        s += '0'
    return s


def draw(layout, props, nodes, draw_safe, draw_img, draw_img_with_button):
    row_sync = layout.row()
    row_sync.operator("x4.sync_gas_planet_nodes", text="Refresh / Repair Shader Nodes", icon='FILE_REFRESH')

    box = layout.box()
    box.label(text="General & Specular Anisotropy:", icon='MATERIAL')
    draw_safe(box, 'AnisoX', 'AnisoX_Value', slider=True)
    draw_safe(box, 'AnisoY', 'AnisoY_Value', slider=True)

    box = layout.box()
    box.label(text="Moon Surface (Diffuse):", icon='WORLD')
    draw_img_with_button(box, 'TEX_diffuse_map', "Diffuse Map", "BASE")
    draw_safe(box, 'diffuseStr', 'diffuseStr_Value', slider=True)
    draw_safe(box, 'DiffOffsetU', 'DiffOffsetU_Value', slider=True)

    box = layout.box()
    box.label(text="Crater & Surface Detail:", icon='TEXTURE')
    draw_img_with_button(box, 'TEX_diffuse_detail_map', "Detail Map", "DETAIL")
    draw_safe(box, 'diffuse_detail_tiling', 'diffuse_detail_tiling_Value', slider=True)
    draw_safe(box, 'diffuse_detail_tiling_v', 'diffuse_detail_tiling_v_Value', slider=True)
    draw_safe(box, 'diffuse_detailStr', 'diffuse_detailStr_Value', slider=True)
    draw_safe(box, 'DiffDetailOffsetU', 'DiffDetailOffsetU_Value', slider=True)
    draw_safe(box, 'DiffDetailOffsetV', 'DiffDetailOffsetV_Value', slider=True)

    box = layout.box()
    box.label(text="Plains / Maria:", icon='SURFACE_DATA')
    draw_safe(box, 'col_plains', 'color_plains_RGB')
    draw_safe(box, 'waterlevel', 'WaterLevel_Value', slider=True)

    box = layout.box()
    box.label(text="Polar Cap:", icon='FREEZE')
    draw_img_with_button(box, 'TEX_polar_map', "Polar Map", "POLAR")
    draw_safe(box, 'PolarScale', 'PolarScale_Value', slider=True)
    draw_safe(box, 'IceColScale', 'IceColScale_Value', slider=True)
    ps_node = nodes.get('PolarScale_Value')
    if ps_node and ps_node.outputs and float(ps_node.outputs[0].default_value) >= 0.99999:
        box.label(text="Polar Cap disabled (PolarScale = 1.0)", icon='INFO')

    box = layout.box()
    box.label(text="Colonies & Night Glow:", icon='LIGHT')
    draw_img_with_button(box, 'TEX_citymap_map', "City Map", "CITY")
    draw_safe(box, 'citylevel', 'citylevel_Value', slider=True)
    cl_node = nodes.get('citylevel_Value')
    if cl_node and cl_node.outputs and float(cl_node.outputs[0].default_value) <= 0.0:
        box.label(text="Colonies hidden (Population <= 0.0)", icon='INFO')
    draw_safe(box, 'citymap_tiling', 'citymap_tiling_Value', slider=True)
    draw_safe(box, 'citymap_tiling_v', 'citymap_tiling_v_Value', slider=True)
    draw_safe(box, 'citymapStr', 'citymapStr_Value', slider=True)
    draw_img_with_button(box, 'TEX_color_glow_map', "Glow Map", "GLOW")
    draw_safe(box, 'color_glowStr', 'color_glowStr_Value', slider=True)

    box = layout.box()
    box.label(text="Normals (2-Octave Detail):", icon='NORMALS_VERTEX_FACE')
    draw_img_with_button(box, 'TEX_normal_map', "Normal Map", "NORMAL")
    draw_safe(box, 'normalStr', 'NormalStr_Value', slider=True)
    draw_img_with_button(box, 'TEX_normal_detail_map', "Normal Detail Map", "NORMAL_DETAIL")
    draw_safe(box, 'normal_detailStr', 'NormalDetailStr_Value', slider=True)
    draw_safe(box, 'normal_detail_tiling', 'NormalDetailTilingU_Value', slider=True)
    draw_safe(box, 'normal_detail_tiling_v', 'NormalDetailTilingV_Value', slider=True)

    box = layout.box()
    box.label(text="Global Color Correction (ColorMatrix):", icon='COLORSET_11_VEC')
    draw_safe(box, 'base_brightness_shift', 'base_val_Value', slider=True)
    draw_safe(box, 'base_contrast_shift', 'base_contrast_Value', slider=True)
    draw_safe(box, 'base_saturation_shift', 'base_sat_Value', slider=True)
    draw_safe(box, 'base_hue_shift', 'base_hue_Value', slider=True)

    box = layout.box()
    box.label(text="Clouds (Cutoff >= 1.4 disables clouds):", icon='MOD_FLUIDSIM')
    draw_safe(box, 'cloudCutOff', 'cloudCutOff_Value', slider=True)
    draw_safe(box, 'denseCutOff', 'denseCutOff_Value', slider=True)
    cc_n = nodes.get('cloudCutOff_Value')
    dc_n = nodes.get('denseCutOff_Value')
    if cc_n and dc_n and cc_n.outputs and dc_n.outputs:
        if float(cc_n.outputs[0].default_value) >= 1.4 and float(dc_n.outputs[0].default_value) >= 1.4:
            box.label(text="Clouds disabled (both Cutoffs >= 1.4)", icon='CHECKMARK')
    draw_safe(box, 'cloud_speed', 'cloud_speed_Value', slider=True)
    draw_img_with_button(box, 'TEX_cloudmap_map', "Cloud Map", "CLOUDMAP")
    draw_img_with_button(box, 'TEX_densecloudmap_map', "Dense Cloud Map", "DENSECLOUD")
    draw_img_with_button(box, 'TEX_clouds_mask_map', "Cloud Mask Map", "CLOUDMASK")
    draw_safe(box, 'clouds_maskStr', 'CloudsMaskStr_Value', slider=True)
    draw_safe(box, 'CloudsDiffOffsetU', 'CloudsDiffOffsetU_Value', slider=True)
    draw_img_with_button(box, 'TEX_clouds_detail_mask_map', "Cloud Detail Mask", "CLOUDDET")
    draw_safe(box, 'clouds_detailStr', 'CloudsDetailStr_Value', slider=True)
    draw_safe(box, 'clouds_detail_tiling', 'CloudsDetailTilingU_Value', slider=True)
    draw_safe(box, 'clouds_detail_tiling_v', 'CloudsDetailTilingV_Value', slider=True)
    draw_safe(box, 'CloudsDiffDetailOffsetU', 'CloudsDetailOffsetU_Value', slider=True)
    draw_safe(box, 'CloudsDiffDetailOffsetV', 'CloudsDetailOffsetV_Value', slider=True)

    box = layout.box()
    box.label(text="Atmosphere & Scattering:", icon='LIGHT_SUN')
    draw_safe(box, 'col_atmo', 'ColorAtmo_RGB')
    draw_safe(box, 'fDensity', 'fDensity_Value', slider=True)
    draw_safe(box, 'm_ESun', 'm_ESun_Value', slider=True)
    draw_safe(box, 'm_Kr', 'm_Kr_Value', slider=True)
    draw_safe(box, 'm_Km', 'm_Km_Value', slider=True)
    draw_safe(box, 'fScaleDepth', 'fScaleDepth_Value', slider=True)
    draw_safe(box, 'fOuterRadius', 'fOuterRadius_Value', slider=True)
    draw_safe(box, 'fInnerRadius', 'fInnerRadius_Value', slider=True)
    n_out_r = nodes.get('fOuterRadius_Value')
    n_in_r = nodes.get('fInnerRadius_Value')
    if n_out_r and n_in_r and n_out_r.outputs and n_in_r.outputs:
        r_o = float(n_out_r.outputs[0].default_value)
        r_i = float(n_in_r.outputs[0].default_value)
        if r_o <= r_i:
            box.label(text="Warning: Outer Radius must be > Inner Radius in X4!", icon='ERROR')
        elif r_o > 0.0:
            pct = ((r_o - r_i) / r_o) * 100.0
            box.label(text=f"Shell Thickness: {r_o - r_i:,.1f} ({pct:.2f}% of Outer)", icon='DRIVER_DISTANCE')
    draw_safe(box, 'wavelength_red', 'wavelength_red_Value', slider=True)
    draw_safe(box, 'wavelength_green', 'wavelength_green_Value', slider=True)
    draw_safe(box, 'wavelength_blue', 'wavelength_blue_Value', slider=True)

    box_leg = layout.box()
    box_leg.label(text="Legacy / Unused in X4 Moon GLSL:", icon='INFO')
    draw_img_with_button(box_leg, 'TEX_environment_map', "Environment Map", "ENVIRONMENT")
    draw_safe(box_leg, 'environmentStr', 'environmentStr_Value', slider=True)
    draw_safe(box_leg, 'cloudmapstr', 'cloudmapStr_Value', slider=True)


def export_sequence_properties(nodes, root_dir, sequence, props_dict, defaults_dict, xml_name_map):
    properties = []
    for item_type, key in sequence:
        if item_type == 'prop' and key in props_dict:
            if key == 'atmo_rim_sharp':
                continue
            data = props_dict[key]
            node_name = data.get('node')
            if not node_name:
                continue
            node = nodes.get(node_name)
            if not node or not hasattr(node, "outputs") or not node.outputs:
                continue

            val = node.outputs[0].default_value
            default_val = defaults_dict.get(node_name)
            xml_name = xml_name_map.get(key, key)

            if data.get('type') == 'color':
                r = max(0, min(255, int(round(val[0] * 255))))
                g = max(0, min(255, int(round(val[1] * 255))))
                b = max(0, min(255, int(round(val[2] * 255))))
                alpha_f = val[3] if len(val) > 3 else 1.0
                if node_name == 'ColorAtmo_RGB':
                    a_node = nodes.get('ColorAtmo_Alpha_Value')
                    if a_node and hasattr(a_node, "outputs") and a_node.outputs:
                        alpha_f = float(a_node.outputs[0].default_value)
                a = max(0, min(255, int(round(alpha_f * 255))))
                if default_val is not None:
                    dr, dg, db = [max(0, min(255, int(round(c * 255)))) for c in default_val[:3]]
                    da = max(0, min(255, int(round(default_val[3] * 255)))) if len(default_val) > 3 else 255
                    if (r, g, b, a) == (dr, dg, db, da):
                        continue
                val_str = f"(color {r} {g} {b})" if a == 255 else f"(color {r} {g} {b} {a})"
                properties.append({
                    "type": "Color",
                    "name": xml_name,
                    "r": str(r), "g": str(g), "b": str(b), "a": str(a),
                    "value": val_str,
                })
            else:
                formatted_val = format_float(val)
                if default_val is not None:
                    formatted_def = format_float(default_val)
                    if formatted_val == formatted_def or math.isclose(float(val), float(default_val), abs_tol=1e-5):
                        continue
                properties.append({
                    "type": "Float",
                    "name": xml_name,
                    "value": formatted_val,
                })

        elif item_type == 'tex':
            node = nodes.get(key)
            if node and node.type == 'TEX_IMAGE' and node.image and node.image.filepath:
                prop_name = node.name.replace("TEX_", "")
                formatted_path = gas_ui._format_x4_texture_path(node.image.filepath, root_dir)
                if formatted_path:
                    properties.append({
                        "type": "BitMap",
                        "name": prop_name,
                        "value": formatted_path,
                    })

    return properties


def export_material_properties(nodes, root_dir=""):
    xml_map = {
        'col_plains': 'color_plains',
        'col_atmo': 'color_atmo',
        'cloudmapstr': 'cloudmapStr',
        'clouds_detailStr': 'clouds_detail_maskStr',
        'clouds_detail_tiling': 'clouds_detail_mask_tiling',
        'clouds_detail_tiling_v': 'clouds_detail_mask_tiling_v',
    }

    sequence = [
        ('prop', 'AnisoX'),
        ('prop', 'AnisoY'),
        ('tex', 'TEX_diffuse_map'),
        ('prop', 'diffuseStr'),
        ('prop', 'DiffOffsetU'),
        ('tex', 'TEX_diffuse_detail_map'),
        ('prop', 'diffuse_detailStr'),
        ('prop', 'diffuse_detail_tiling'),
        ('prop', 'diffuse_detail_tiling_v'),
        ('prop', 'DiffDetailOffsetU'),
        ('prop', 'DiffDetailOffsetV'),
        ('tex', 'TEX_polar_map'),
        ('prop', 'PolarScale'),
        ('prop', 'IceColScale'),
        ('prop', 'col_plains'),
        ('prop', 'waterlevel'),
        ('tex', 'TEX_citymap_map'),
        ('prop', 'citymapStr'),
        ('prop', 'citymap_tiling'),
        ('prop', 'citymap_tiling_v'),
        ('prop', 'citylevel'),
        ('tex', 'TEX_color_glow_map'),
        ('prop', 'color_glowStr'),
        ('tex', 'TEX_normal_map'),
        ('prop', 'normalStr'),
        ('tex', 'TEX_normal_detail_map'),
        ('prop', 'normal_detailStr'),
        ('prop', 'normal_detail_tiling'),
        ('prop', 'normal_detail_tiling_v'),
        ('tex', 'TEX_environment_map'),
        ('prop', 'environmentStr'),
        ('prop', 'base_hue_shift'),
        ('prop', 'base_saturation_shift'),
        ('prop', 'base_brightness_shift'),
        ('prop', 'base_contrast_shift'),
        ('prop', 'col_atmo'),
        ('prop', 'fOuterRadius'),
        ('prop', 'fInnerRadius'),
        ('prop', 'fDensity'),
        ('prop', 'fScaleDepth'),
        ('prop', 'm_ESun'),
        ('prop', 'm_Kr'),
        ('prop', 'm_Km'),
        ('prop', 'wavelength_red'),
        ('prop', 'wavelength_green'),
        ('prop', 'wavelength_blue'),
        ('tex', 'TEX_cloudmap_map'),
        ('prop', 'cloudmapstr'),
        ('prop', 'cloudCutOff'),
        ('tex', 'TEX_densecloudmap_map'),
        ('prop', 'denseCutOff'),
        ('prop', 'cloud_speed'),
        ('tex', 'TEX_clouds_mask_map'),
        ('prop', 'clouds_maskStr'),
        ('prop', 'CloudsDiffOffsetU'),
        ('tex', 'TEX_clouds_detail_mask_map'),
        ('prop', 'clouds_detailStr'),
        ('prop', 'clouds_detail_tiling'),
        ('prop', 'clouds_detail_tiling_v'),
        ('prop', 'CloudsDiffDetailOffsetU'),
        ('prop', 'CloudsDiffDetailOffsetV'),
    ]

    return export_sequence_properties(nodes, root_dir, sequence, SHADER_PROPS, SHADER_DEFAULTS, xml_map)
