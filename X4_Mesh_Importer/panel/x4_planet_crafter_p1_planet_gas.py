import os
import math
import bpy

SHADER_DEFAULTS = {
    'diffuseStr_Value': 1.0,
    'DiffOffsetU_Value': 0.0,
    'DiffOffsetV_Value': 0.0,
    'DiffScaleV_Value': 1.0,
    'DiffSpeed_Value': 0.05,
    'cloud_speed_Value': 0.0,

    'diffuse_detailStr_Value': 1.0,
    'diffuse_detail_tiling_Value': 3.0,
    'diffuse_detail_tiling_v_Value': 3.0,
    'DiffDetailOffsetU_Value': 0.0,
    'DiffDetailOffsetV_Value': 0.0,
    'DiffDetailScaleV_Value': 1.0,
    'DiffDetailSpeed_Value': 0.05,
    'DiffDetailCutOff_Value': 0.05,
    'Samples_Value': 1.0,

    'uvoffsetStr_Value': 1.0,
    'uvoffset_tiling_Value': 1.0,
    'uvoffset_tiling_v_Value': 1.0,
    'Blur_Value': 0.0,
    'parallaxstr_Value': 0.2,
    'cloudoffsetx_Value': 0.0,
    'cloudoffsety_Value': 0.0,
    'CloudShadowPower_Value': 1.0,

    'color_heightstr_Value': 1.0,
    'HeightScaleV_Value': 1.0,
    'HeightOffsetU_Value': 0.0,
    'HeightOffsetV_Value': 0.0,
    'colorFactor_Value': 0.0,
    'smoothnessMax_Value': 0.0,

    'NormalStr_Value': 1.0,
    'NormalDetailStr_Value': 1.0,
    'NormalDetailTilingU_Value': 3.0,
    'NormalDetailTilingV_Value': 3.0,
    'AnisoX_Value': 0.0,
    'AnisoY_Value': 0.0,

    'base_hue_Value': 0.0,
    'base_sat_Value': 1.0,
    'base_val_Value': 1.0,
    'base_contrast_Value': 1.0,

    'ColorAtmo_RGB': (1.0, 1.0, 1.0, 1.0),
    'fDensity_Value': 1.0,
    'm_ESun_Value': 2.0,
    'm_Kr_Value': 0.0025,
    'm_Km_Value': 0.0010,
    'fScaleDepth_Value': 0.25,
    'fInnerRadius_Value': 0.0,
    'fOuterRadius_Value': 0.0,
    'wavelength_red_Value': 0.65,
    'wavelength_green_Value': 0.57,
    'wavelength_blue_Value': 0.475,
    'Rim_Sharpness': 3.5,
}

SHADER_PROPS = {
    'diffuseStr': {'type': 'float', 'name': 'Diffuse Str', 'min': 0.0, 'max': 20.0, 'soft_max': 5.0, 'node': 'diffuseStr_Value'},
    'DiffOffsetU': {'type': 'float', 'name': 'Offset U', 'min': -2.0, 'max': 2.0, 'node': 'DiffOffsetU_Value'},
    'DiffOffsetV': {'type': 'float', 'name': 'Offset V', 'min': -2.0, 'max': 2.0, 'node': 'DiffOffsetV_Value'},
    'DiffScaleV': {'type': 'float', 'name': 'Scale V', 'min': -5.0, 'max': 5.0, 'node': 'DiffScaleV_Value'},
    'DiffSpeed': {'type': 'float', 'name': 'Flow Speed', 'min': -2.0, 'max': 2.0, 'node': 'DiffSpeed_Value'},
    'cloud_speed': {'type': 'float', 'name': 'Global Rotation Speed', 'min': -2.0, 'max': 2.0, 'soft_min': -0.2, 'soft_max': 0.2, 'node': 'cloud_speed_Value'},

    'diffuse_detailStr': {'type': 'float', 'name': 'Detail Str', 'min': 0.0, 'max': 10.0, 'soft_max': 5.0, 'node': 'diffuse_detailStr_Value'},
    'diffuse_detail_tiling': {'type': 'float', 'name': 'Detail Tiling U', 'min': 0.0, 'max': 20.0, 'node': 'diffuse_detail_tiling_Value'},
    'diffuse_detail_tiling_v': {'type': 'float', 'name': 'Detail Tiling V', 'min': 0.0, 'max': 20.0, 'node': 'diffuse_detail_tiling_v_Value'},
    'DiffDetailOffsetU': {'type': 'float', 'name': 'Detail Offset U', 'min': -2.0, 'max': 2.0, 'node': 'DiffDetailOffsetU_Value'},
    'DiffDetailOffsetV': {'type': 'float', 'name': 'Detail Offset V', 'min': -2.0, 'max': 2.0, 'node': 'DiffDetailOffsetV_Value'},
    'DiffDetailScaleV': {'type': 'float', 'name': 'Detail Scale V', 'min': -5.0, 'max': 5.0, 'node': 'DiffDetailScaleV_Value'},
    'DiffDetailSpeed': {'type': 'float', 'name': 'Detail Flow Speed', 'min': -2.0, 'max': 2.0, 'node': 'DiffDetailSpeed_Value'},
    'DiffDetailCutOff': {'type': 'float', 'name': 'Detail Cutoff', 'min': 0.0, 'max': 1.0, 'node': 'DiffDetailCutOff_Value'},
    'Samples': {'type': 'float', 'name': 'Samples (Octaves / Layers)', 'min': 0.0, 'max': 8.0, 'soft_max': 4.0, 'node': 'Samples_Value'},

    'uvoffsetStr': {'type': 'float', 'name': 'Motion Vector Str', 'min': 0.0, 'max': 10.0, 'node': 'uvoffsetStr_Value'},
    'uvoffset_tiling': {'type': 'float', 'name': 'Motion Tiling U', 'min': 0.1, 'max': 20.0, 'node': 'uvoffset_tiling_Value'},
    'uvoffset_tiling_v': {'type': 'float', 'name': 'Motion Tiling V', 'min': 0.1, 'max': 20.0, 'node': 'uvoffset_tiling_v_Value'},
    'Blur': {'type': 'float', 'name': 'Blur (Mip Bias)', 'min': 0.0, 'max': 10.0, 'node': 'Blur_Value'},
    'parallaxstr': {'type': 'float', 'name': 'Parallax Str', 'min': 0.0, 'max': 10.0, 'soft_max': 2.0, 'node': 'parallaxstr_Value'},
    'cloudoffsetx': {'type': 'float', 'name': 'Cloud Layer Offset X', 'min': -10.0, 'max': 10.0, 'soft_min': -5.0, 'soft_max': 5.0, 'node': 'cloudoffsetx_Value'},
    'cloudoffsety': {'type': 'float', 'name': 'Cloud Layer Offset Y', 'min': -10.0, 'max': 10.0, 'soft_min': -5.0, 'soft_max': 5.0, 'node': 'cloudoffsety_Value'},
    'CloudShadowPower': {'type': 'float', 'name': 'Cloud Shadow Power', 'min': 0.0, 'max': 10.0, 'node': 'CloudShadowPower_Value'},

    'color_heightstr': {'type': 'float', 'name': 'Height Gradient Str', 'min': 0.0, 'max': 5.0, 'node': 'color_heightstr_Value'},
    'HeightOffsetU': {'type': 'float', 'name': 'Gradient Palette (0-31)', 'min': 0.0, 'max': 31.0, 'node': 'HeightOffsetU_Value'},
    'HeightScaleV': {'type': 'float', 'name': 'Height Scale V', 'min': -5.0, 'max': 5.0, 'node': 'HeightScaleV_Value'},
    'HeightOffsetV': {'type': 'float', 'name': 'Height Offset V', 'min': -2.0, 'max': 2.0, 'node': 'HeightOffsetV_Value'},
    'colorfactor': {'type': 'float', 'name': 'Color Blend Factor', 'min': 0.0, 'max': 1.0, 'node': 'colorFactor_Value'},
    'smoothnessmax': {'type': 'float', 'name': 'Smoothness Max', 'min': 0.0, 'max': 1.0, 'node': 'smoothnessMax_Value'},

    'normalStr': {'type': 'float', 'name': 'Normal Str', 'min': 0.0, 'max': 5.0, 'node': 'NormalStr_Value'},
    'normal_detailStr': {'type': 'float', 'name': 'Normal Detail Str', 'min': 0.0, 'max': 5.0, 'node': 'NormalDetailStr_Value'},
    'normal_detail_tiling': {'type': 'float', 'name': 'Normal Detail Tiling U', 'min': 0.1, 'max': 50.0, 'node': 'NormalDetailTilingU_Value'},
    'normal_detail_tiling_v': {'type': 'float', 'name': 'Normal Detail Tiling V', 'min': 0.1, 'max': 50.0, 'node': 'NormalDetailTilingV_Value'},
    'AnisoX': {'type': 'float', 'name': 'Aniso X', 'min': 0.0, 'max': 20.0, 'soft_max': 5.5, 'node': 'AnisoX_Value'},
    'AnisoY': {'type': 'float', 'name': 'Aniso Y', 'min': 0.0, 'max': 20.0, 'soft_max': 5.5, 'node': 'AnisoY_Value'},

    'base_hue_shift': {'type': 'float', 'name': 'Hue Shift (0-360)', 'min': 0.0, 'max': 360.0, 'node': 'base_hue_Value'},
    'base_saturation_shift': {'type': 'float', 'name': 'Saturation', 'min': 0.0, 'max': 5.0, 'node': 'base_sat_Value'},
    'base_brightness_shift': {'type': 'float', 'name': 'Brightness', 'min': 0.0, 'max': 5.0, 'node': 'base_val_Value'},
    'base_contrast_shift': {'type': 'float', 'name': 'Contrast', 'min': 0.0, 'max': 5.0, 'node': 'base_contrast_Value'},

    'col_atmo': {'type': 'color', 'name': 'Atmosphere Color', 'node': 'ColorAtmo_RGB'},
    'fDensity': {'type': 'float', 'name': 'Atmo Density', 'min': 0.0, 'max': 10.0, 'node': 'fDensity_Value'},
    'm_ESun': {'type': 'float', 'name': 'Sun Brightness (m_ESun)', 'min': 0.0, 'max': 1000.0, 'soft_max': 100.0, 'node': 'm_ESun_Value'},
    'm_Kr': {'type': 'float', 'name': 'Rayleigh (m_Kr)', 'min': 0.0, 'max': 1.0, 'node': 'm_Kr_Value'},
    'm_Km': {'type': 'float', 'name': 'Mie (m_Km)', 'min': 0.0, 'max': 1.0, 'node': 'm_Km_Value'},
    'fScaleDepth': {'type': 'float', 'name': 'Scale Depth', 'min': 0.0, 'max': 1.0, 'node': 'fScaleDepth_Value'},
    'fInnerRadius': {'type': 'float', 'name': 'Inner Radius', 'min': 0.0, 'max': 1000000000.0, 'node': 'fInnerRadius_Value'},
    'fOuterRadius': {'type': 'float', 'name': 'Outer Radius', 'min': 0.0, 'max': 1000000000.0, 'node': 'fOuterRadius_Value'},
    'wavelength_red': {'type': 'float', 'name': 'Wavelength Red', 'min': 0.0, 'max': 255.0, 'node': 'wavelength_red_Value'},
    'wavelength_green': {'type': 'float', 'name': 'Wavelength Green', 'min': 0.0, 'max': 255.0, 'node': 'wavelength_green_Value'},
    'wavelength_blue': {'type': 'float', 'name': 'Wavelength Blue', 'min': 0.0, 'max': 255.0, 'node': 'wavelength_blue_Value'},
    'atmo_rim_sharp': {'type': 'float', 'name': 'Rim Sharpness (Preview)', 'min': 0.1, 'max': 15.0, 'node': 'Rim_Sharpness'},
}


def draw(layout, props, nodes, draw_safe, draw_img, draw_img_with_button):
    mv_node = nodes.get("MV_Mode_Value")
    is_mv = bool(mv_node and mv_node.outputs[0].default_value > 0.5)

    row_sync = layout.row()
    row_sync.operator("x4.sync_gas_planet_nodes", text="Refresh / Repair Shader Nodes", icon='FILE_REFRESH')

    box = layout.box()
    box.label(text="Gas Base Bands (Diffuse):", icon='WORLD')
    draw_img_with_button(box, 'TEX_diffuse_map', "Diffuse Map", "BASE")
    draw_safe(box, 'diffuseStr', 'diffuseStr_Value', slider=True)
    draw_safe(box, 'DiffOffsetU', 'DiffOffsetU_Value', slider=True)
    draw_safe(box, 'DiffOffsetV', 'DiffOffsetV_Value', slider=True)
    draw_safe(box, 'DiffScaleV', 'DiffScaleV_Value', slider=True)
    draw_safe(box, 'DiffSpeed', 'DiffSpeed_Value', slider=True)
    draw_safe(box, 'cloud_speed', 'cloud_speed_Value', slider=True)

    box = layout.box()
    box.label(text="Storm & Cloud Detail (Multi-Octave):", icon='FORCE_TURBULENCE')
    draw_img_with_button(box, 'TEX_diffuse_detail_map', "Detail Map", "DETAIL")
    draw_safe(box, 'diffuse_detailStr', 'diffuse_detailStr_Value', slider=True)
    draw_safe(box, 'diffuse_detail_tiling', 'diffuse_detail_tiling_Value', slider=True)
    draw_safe(box, 'diffuse_detail_tiling_v', 'diffuse_detail_tiling_v_Value', slider=True)
    draw_safe(box, 'DiffDetailOffsetU', 'DiffDetailOffsetU_Value', slider=True)
    draw_safe(box, 'DiffDetailOffsetV', 'DiffDetailOffsetV_Value', slider=True)
    draw_safe(box, 'DiffDetailScaleV', 'DiffDetailScaleV_Value', slider=True)
    draw_safe(box, 'DiffDetailSpeed', 'DiffDetailSpeed_Value', slider=True)
    draw_safe(box, 'DiffDetailCutOff', 'DiffDetailCutOff_Value', slider=True)
    draw_safe(box, 'Samples', 'Samples_Value', slider=True)

    if is_mv:
        box = layout.box()
        box.label(text="Motion Vectors & Multi-Layer (MV):", icon='MOD_WAVE')
        draw_img_with_button(box, 'TEX_uvoffset_map', "Motion Vector Map", "UVOFFSET")
        draw_safe(box, 'uvoffsetStr', 'uvoffsetStr_Value', slider=True)
        draw_safe(box, 'uvoffset_tiling', 'uvoffset_tiling_Value', slider=True)
        draw_safe(box, 'uvoffset_tiling_v', 'uvoffset_tiling_v_Value', slider=True)
        draw_safe(box, 'parallaxstr', 'parallaxstr_Value', slider=True)
        draw_safe(box, 'cloudoffsetx', 'cloudoffsetx_Value', slider=True)
        draw_safe(box, 'cloudoffsety', 'cloudoffsety_Value', slider=True)
        draw_safe(box, 'Blur', 'Blur_Value', slider=True)
        draw_safe(box, 'CloudShadowPower', 'CloudShadowPower_Value', slider=True)

    box = layout.box()
    box.label(text="Color Gradient Palette (Height Map):", icon='COLOR')
    draw_img_with_button(box, 'TEX_color_height_map', "Gradient Map", "HEIGHT")
    draw_safe(box, 'color_heightstr', 'color_heightstr_Value', slider=True)
    draw_safe(box, 'HeightOffsetU', 'HeightOffsetU_Value', slider=True)
    draw_safe(box, 'HeightScaleV', 'HeightScaleV_Value', slider=True)
    draw_safe(box, 'HeightOffsetV', 'HeightOffsetV_Value', slider=True)
    draw_safe(box, 'colorfactor', 'colorFactor_Value', slider=True)
    draw_safe(box, 'smoothnessmax', 'smoothnessMax_Value', slider=True)

    box = layout.box()
    box.label(text="Normals & Anisotropy:", icon='NORMALS_VERTEX_FACE')
    draw_img_with_button(box, 'TEX_normal_map', "Normal Map", "NORMAL")
    draw_safe(box, 'normalStr', 'NormalStr_Value', slider=True)
    draw_img_with_button(box, 'TEX_normal_detail_map', "Normal Detail Map", "NORMAL_DETAIL")
    draw_safe(box, 'normal_detailStr', 'NormalDetailStr_Value', slider=True)
    draw_safe(box, 'normal_detail_tiling', 'NormalDetailTilingU_Value', slider=True)
    draw_safe(box, 'normal_detail_tiling_v', 'NormalDetailTilingV_Value', slider=True)
    draw_safe(box, 'AnisoX', 'AnisoX_Value', slider=True)
    draw_safe(box, 'AnisoY', 'AnisoY_Value', slider=True)

    box = layout.box()
    box.label(text="Global Color Correction (ColorMatrix):", icon='COLORSET_11_VEC')
    draw_safe(box, 'base_hue_shift', 'base_hue_Value', slider=True)
    draw_safe(box, 'base_saturation_shift', 'base_sat_Value', slider=True)
    draw_safe(box, 'base_brightness_shift', 'base_val_Value', slider=True)
    draw_safe(box, 'base_contrast_shift', 'base_contrast_Value', slider=True)

    box = layout.box()
    box.label(text="Atmosphere & Scattering (O'Neil Rayleigh):", icon='LIGHT_SUN')
    draw_safe(box, 'fDensity', 'fDensity_Value', slider=True)
    draw_safe(box, 'm_ESun', 'm_ESun_Value', slider=True)
    draw_safe(box, 'm_Kr', 'm_Kr_Value', slider=True)
    draw_safe(box, 'm_Km', 'm_Km_Value', slider=True)
    draw_safe(box, 'fScaleDepth', 'fScaleDepth_Value', slider=True)
    draw_safe(box, 'fInnerRadius', 'fInnerRadius_Value', slider=True)
    draw_safe(box, 'fOuterRadius', 'fOuterRadius_Value', slider=True)
    draw_safe(box, 'wavelength_red', 'wavelength_red_Value', slider=True)
    draw_safe(box, 'wavelength_green', 'wavelength_green_Value', slider=True)
    draw_safe(box, 'wavelength_blue', 'wavelength_blue_Value', slider=True)


def _format_float(val):
    s = f"{float(val):.8f}".rstrip('0')
    if s.endswith('.'):
        s += '0'
    return s


def _format_x4_texture_path(filepath, root_dir=""):
    if not filepath:
        return ""
    abs_path = os.path.normpath(bpy.path.abspath(filepath))
    path_no_ext = os.path.splitext(abs_path)[0]
    if root_dir:
        abs_root = os.path.normpath(bpy.path.abspath(root_dir))
        try:
            rel_path = os.path.relpath(path_no_ext, abs_root)
            if not rel_path.startswith(".."):
                return rel_path.replace("/", "\\")
        except ValueError:
            pass
    norm_lower = path_no_ext.replace("/", "\\").lower()
    for marker in ("\\extensions\\", "\\assets\\"):
        idx = norm_lower.find(marker)
        if idx != -1:
            return path_no_ext.replace("/", "\\")[idx + 1:]
    return path_no_ext.replace("/", "\\")


def export_material_properties(nodes, root_dir=""):
    properties = []
    mv_node = nodes.get("MV_Mode_Value")
    is_mv = bool(mv_node and mv_node.outputs[0].default_value > 0.5)

    XML_NAME_MAP = {
        'col_atmo': 'color_atmo',
        'colorfactor': 'colorFactor',
        'smoothnessmax': 'smoothnessMax',
    }

    EXPORT_SEQUENCE = [
        ('prop', 'AnisoX'),
        ('prop', 'AnisoY'),
        ('tex', 'TEX_diffuse_map'),
        ('prop', 'diffuseStr'),
        ('prop', 'DiffOffsetU'),
        ('prop', 'DiffOffsetV'),
        ('prop', 'DiffScaleV'),
        ('prop', 'DiffSpeed'),
        ('prop', 'cloud_speed'),

        ('tex', 'TEX_diffuse_detail_map'),
        ('prop', 'diffuse_detailStr'),
        ('prop', 'diffuse_detail_tiling'),
        ('prop', 'diffuse_detail_tiling_v'),
        ('prop', 'DiffDetailOffsetU'),
        ('prop', 'DiffDetailOffsetV'),
        ('prop', 'DiffDetailScaleV'),
        ('prop', 'DiffDetailSpeed'),
        ('prop', 'DiffDetailCutOff'),
        ('prop', 'Samples'),

        ('tex', 'TEX_color_height_map'),
        ('prop', 'color_heightstr'),
        ('prop', 'HeightOffsetU'),
        ('prop', 'HeightScaleV'),
        ('prop', 'HeightOffsetV'),
        ('prop', 'colorfactor'),
        ('prop', 'smoothnessmax'),

        ('tex', 'TEX_normal_map'),
        ('prop', 'normalStr'),
        ('tex', 'TEX_normal_detail_map'),
        ('prop', 'normal_detailStr'),
        ('prop', 'normal_detail_tiling'),
        ('prop', 'normal_detail_tiling_v'),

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
    ]

    if is_mv:
        EXPORT_SEQUENCE.extend([
            ('tex', 'TEX_uvoffset_map'),
            ('prop', 'uvoffsetStr'),
            ('prop', 'uvoffset_tiling'),
            ('prop', 'uvoffset_tiling_v'),
            ('prop', 'Blur'),
            ('prop', 'parallaxstr'),
            ('prop', 'cloudoffsetx'),
            ('prop', 'cloudoffsety'),
            ('prop', 'CloudShadowPower'),
        ])

    for item_type, key in EXPORT_SEQUENCE:
        if item_type == 'prop' and key in SHADER_PROPS:
            if key == 'atmo_rim_sharp':
                continue
            data = SHADER_PROPS[key]
            node_name = data.get('node')
            if not node_name:
                continue
            node = nodes.get(node_name)
            if not node or not hasattr(node, "outputs") or not node.outputs:
                continue

            val = node.outputs[0].default_value
            default_val = SHADER_DEFAULTS.get(node_name)
            xml_name = XML_NAME_MAP.get(key, key)

            if data.get('type') == 'color':
                r = max(0, min(255, int(round(val[0] * 255))))
                g = max(0, min(255, int(round(val[1] * 255))))
                b = max(0, min(255, int(round(val[2] * 255))))
                a = max(0, min(255, int(round(val[3] * 255)))) if len(val) > 3 else 255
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
                    "value": val_str
                })
            else:
                formatted_val = _format_float(val)
                if default_val is not None:
                    formatted_def = _format_float(default_val)
                    if formatted_val == formatted_def or math.isclose(float(val), float(default_val), abs_tol=1e-5):
                        continue
                properties.append({
                    "type": "Float",
                    "name": xml_name,
                    "value": formatted_val
                })

        elif item_type == 'tex':
            node = nodes.get(key)
            if node and node.type == 'TEX_IMAGE' and node.image and node.image.filepath:
                prop_name = node.name.replace("TEX_", "")
                formatted_path = _format_x4_texture_path(node.image.filepath, root_dir)
                if formatted_path:
                    properties.append({
                        "type": "BitMap",
                        "name": prop_name,
                        "value": formatted_path
                    })

    return properties
