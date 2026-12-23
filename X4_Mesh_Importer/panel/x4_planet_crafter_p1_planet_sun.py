import os
import math
import bpy

SHADER_DEFAULTS = {
    'diffuseStr_Value': 1.0,
    'diffuse_tiling_Value': 1.0,
    'diffuse_tiling_v_Value': 1.0,
    'DiffOffsetU_Value': 0.0,
    'DiffOffsetV_Value': 0.0,
    'DiffScaleV_Value': 1.0,
    'DiffSpeed_Value': 0.05,

    'diffuse_detailStr_Value': 1.0,
    'diffuse_detail_tiling_Value': 3.0,
    'diffuse_detail_tiling_v_Value': 3.0,
    'DiffDetailOffsetU_Value': 0.0,
    'DiffDetailOffsetV_Value': 0.0,
    'DiffDetailScaleV_Value': 1.0,
    'DiffDetailSpeed_Value': 0.05,
    'DiffDetailCutOff_Value': 0.05,

    'BaseSamples_Value': 0.0,
    'Samples_Value': 1.0,
    'PulseStrength_Value': 0.1,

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

    'base_hue_Value': 0.0,
    'base_sat_Value': 1.0,
    'base_val_Value': 1.0,
    'base_contrast_Value': 1.0,

    'cloud_speed_Value': 0.05,

    'fDensity_Value': 1.0,
    'm_ESun_Value': 2.0,
    'm_Kr_Value': 0.0025,
    'm_Km_Value': 0.0010,
    'Rim_Sharpness': 3.5,
    'fScaleDepth_Value': 0.25,
    'fInnerRadius_Value': 0.0,
    'fOuterRadius_Value': 0.0,
    'wavelength_red_Value': 0.65,
    'wavelength_green_Value': 0.57,
    'wavelength_blue_Value': 0.475
}

SHADER_PROPS = {
    'diffuseStr': {'type': 'float', 'name': 'Diffuse Str', 'min': 0.0, 'max': 5.0, 'node': 'diffuseStr_Value'},
    'diffuse_tiling': {'type': 'float', 'name': 'Tiling U', 'min': 0.1, 'max': 10.0, 'node': 'diffuse_tiling_Value'},
    'diffuse_tiling_v': {'type': 'float', 'name': 'Tiling V', 'min': 0.1, 'max': 10.0, 'node': 'diffuse_tiling_v_Value'},
    'DiffOffsetU': {'type': 'float', 'name': 'Offset U', 'min': 0.0, 'max': 1.0, 'node': 'DiffOffsetU_Value'},
    'DiffOffsetV': {'type': 'float', 'name': 'Offset V', 'min': 0.0, 'max': 1.0, 'node': 'DiffOffsetV_Value'},
    'DiffScaleV': {'type': 'float', 'name': 'Scale V', 'min': 0.1, 'max': 5.0, 'node': 'DiffScaleV_Value'},
    'DiffSpeed': {'type': 'float', 'name': 'Speed', 'min': 0.0, 'max': 1.0, 'node': 'DiffSpeed_Value'},

    'diffuse_detailStr': {'type': 'float', 'name': 'Detail Str', 'min': 0.0, 'max': 4.0, 'node': 'diffuse_detailStr_Value'},
    'diffuse_detail_tiling': {'type': 'float', 'name': 'Detail Tiling U', 'min': 0.0, 'max': 10.0, 'node': 'diffuse_detail_tiling_Value'},
    'diffuse_detail_tiling_v': {'type': 'float', 'name': 'Detail Tiling V', 'min': 0.0, 'max': 10.0, 'node': 'diffuse_detail_tiling_v_Value'},
    'DiffDetailOffsetU': {'type': 'float', 'name': 'Detail Offset U', 'min': 0.0, 'max': 1.0, 'node': 'DiffDetailOffsetU_Value'},
    'DiffDetailOffsetV': {'type': 'float', 'name': 'Detail Offset V', 'min': 0.0, 'max': 1.0, 'node': 'DiffDetailOffsetV_Value'},
    'DiffDetailScaleV': {'type': 'float', 'name': 'Detail Scale V', 'min': 0.1, 'max': 3.0, 'node': 'DiffDetailScaleV_Value'},
    'DiffDetailSpeed': {'type': 'float', 'name': 'Detail Speed', 'min': 0.0, 'max': 1.0, 'node': 'DiffDetailSpeed_Value'},
    'DiffDetailCutOff': {'type': 'float', 'name': 'Detail Cutoff', 'min': 0.0, 'max': 1.0, 'node': 'DiffDetailCutOff_Value'},

    'BaseSamples': {'type': 'float', 'name': 'Base Iterations', 'min': 0.0, 'max': 10.0, 'node': 'BaseSamples_Value'},
    'Samples': {'type': 'float', 'name': 'Detail Iterations', 'min': 0.0, 'max': 10.0, 'node': 'Samples_Value'},
    'PulseStrength': {'type': 'float', 'name': 'Pulse Strength', 'min': 0.0, 'max': 1.0, 'node': 'PulseStrength_Value'},

    'color_heightstr': {'type': 'float', 'name': 'Height Str', 'min': 0.0, 'max': 2.0, 'node': 'color_heightstr_Value'},
    'HeightScaleV': {'type': 'float', 'name': 'Height Scale V', 'min': 0.0, 'max': 2.0, 'node': 'HeightScaleV_Value'},
    'HeightOffsetU': {'type': 'float', 'name': 'Height Palette (Offset U)', 'min': 0.0, 'max': 16.0, 'node': 'HeightOffsetU_Value'},
    'HeightOffsetV': {'type': 'float', 'name': 'Height Offset V', 'min': 0.0, 'max': 1.0, 'node': 'HeightOffsetV_Value'},
    'colorfactor': {'type': 'float', 'name': 'Color Factor', 'min': 0.0, 'max': 1.0, 'node': 'colorFactor_Value'},
    'smoothnessmax': {'type': 'float', 'name': 'Smoothness Factor', 'min': 0.0, 'max': 1.0, 'node': 'smoothnessMax_Value'},

    'normalStr': {'type': 'float', 'name': 'Normal Str', 'min': 0.0, 'max': 2.0, 'node': 'NormalStr_Value'},
    'normal_detailStr': {'type': 'float', 'name': 'Normal Detail Str', 'min': 0.0, 'max': 5.0, 'node': 'NormalDetailStr_Value'},
    'normal_detail_tiling': {'type': 'float', 'name': 'Normal Tiling U', 'min': 1.0, 'max': 50.0, 'node': 'NormalDetailTilingU_Value'},
    'normal_detail_tiling_v': {'type': 'float', 'name': 'Normal Tiling V', 'min': 1.0, 'max': 50.0, 'node': 'NormalDetailTilingV_Value'},

    'base_hue_shift': {'type': 'float', 'name': 'Hue Shift (0-360)', 'min': 0.0, 'max': 360.0, 'node': 'base_hue_Value'},
    'base_saturation_shift': {'type': 'float', 'name': 'Saturation', 'min': 0.0, 'max': 2.0, 'node': 'base_sat_Value'},
    'base_brightness_shift': {'type': 'float', 'name': 'Brightness', 'min': 0.0, 'max': 2.0, 'node': 'base_val_Value'},
    'base_contrast_shift': {'type': 'float', 'name': 'Contrast', 'min': 0.0, 'max': 2.0, 'node': 'base_contrast_Value'},

    'fDensity': {'type': 'float', 'name': 'Max Atmo Density', 'min': 0.0, 'max': 1.0, 'node': 'fDensity_Value'},
    'm_ESun': {'type': 'float', 'name': 'Sun Brightness', 'min': 0.0, 'max': 100.0, 'node': 'm_ESun_Value'},
    'm_Kr': {'type': 'float', 'name': 'Rayleigh (m_Kr)', 'min': 0.0, 'max': 1.0, 'node': 'm_Kr_Value'},
    'm_Km': {'type': 'float', 'name': 'Mie (m_Km)', 'min': 0.0, 'max': 1.0, 'node': 'm_Km_Value'},
    'atmo_rim_sharp': {'type': 'float', 'name': 'Rim Sharpness', 'min': 0.1, 'max': 15.0, 'node': 'Rim_Sharpness'},
    'fScaleDepth': {'type': 'float', 'name': 'Scale Depth', 'min': 0.0, 'max': 1.0, 'node': 'fScaleDepth_Value'},
    'fInnerRadius': {'type': 'float', 'name': 'Inner Radius', 'min': 0.0, 'max': 1000000.0, 'node': 'fInnerRadius_Value'},
    'fOuterRadius': {'type': 'float', 'name': 'Outer Radius', 'min': 0.0, 'max': 1000000.0, 'node': 'fOuterRadius_Value'},
    'wavelength_red': {'type': 'float', 'name': 'Wavelength Red', 'min': 0.0, 'max': 255.0, 'node': 'wavelength_red_Value'},
    'wavelength_green': {'type': 'float', 'name': 'Wavelength Green', 'min': 0.0, 'max': 255.0, 'node': 'wavelength_green_Value'},
    'wavelength_blue': {'type': 'float', 'name': 'Wavelength Blue', 'min': 0.0, 'max': 255.0, 'node': 'wavelength_blue_Value'},
    'cloud_speed': {'type': 'float', 'name': 'Cloud Speed', 'min': 0.0, 'max': 1.0, 'node': 'cloud_speed_Value'}
}

def draw(layout, props, nodes, draw_safe, draw_img, draw_img_with_button):
    box = layout.box()
    box.label(text="Sun Diffuse Settings:", icon='MATERIAL')
    draw_img_with_button(box, 'TEX_diffuse_map', "Diffuse Map", "BASE")
    draw_safe(box, 'diffuseStr', 'diffuseStr_Value', slider=True)
    draw_safe(box, 'diffuse_tiling', 'diffuse_tiling_Value', slider=True)
    draw_safe(box, 'diffuse_tiling_v', 'diffuse_tiling_v_Value', slider=True)
    draw_safe(box, 'DiffOffsetU', 'DiffOffsetU_Value', slider=True)
    draw_safe(box, 'DiffOffsetV', 'DiffOffsetV_Value', slider=True)
    draw_safe(box, 'DiffScaleV', 'DiffScaleV_Value', slider=True)
    draw_safe(box, 'DiffSpeed', 'DiffSpeed_Value', slider=True)

    box = layout.box()
    box.label(text="Sun Detail Diffuse Settings:", icon='MATERIAL')
    draw_img_with_button(box, 'TEX_diffuse_detail_map', "Detail Map", "DETAIL")
    draw_safe(box, 'diffuse_detailStr', 'diffuse_detailStr_Value', slider=True)
    draw_safe(box, 'diffuse_detail_tiling', 'diffuse_detail_tiling_Value', slider=True)
    draw_safe(box, 'diffuse_detail_tiling_v', 'diffuse_detail_tiling_v_Value', slider=True)
    draw_safe(box, 'DiffDetailOffsetU', 'DiffDetailOffsetU_Value', slider=True)
    draw_safe(box, 'DiffDetailOffsetV', 'DiffDetailOffsetV_Value', slider=True)
    draw_safe(box, 'DiffDetailScaleV', 'DiffDetailScaleV_Value', slider=True)
    draw_safe(box, 'DiffDetailSpeed', 'DiffDetailSpeed_Value', slider=True)
    draw_safe(box, 'DiffDetailCutOff', 'DiffDetailCutOff_Value', slider=True)

    box = layout.box()
    box.label(text="Height / Gradient Ramp (Solar Surface):", icon='COLOR')
    draw_img_with_button(box, 'TEX_color_height_map', "Height Map (Gradient)", "HEIGHT")
    draw_safe(box, 'color_heightstr', 'color_heightstr_Value', slider=True)
    draw_safe(box, 'HeightOffsetU', 'HeightOffsetU_Value', slider=True)
    draw_safe(box, 'HeightScaleV', 'HeightScaleV_Value', slider=True)
    draw_safe(box, 'HeightOffsetV', 'HeightOffsetV_Value', slider=True)
    draw_safe(box, 'PulseStrength', 'PulseStrength_Value', slider=True)

    box = layout.box()
    box.label(text="Normal Structure Settings:", icon='MATERIAL')
    draw_img_with_button(box, 'TEX_normal_map', "Normal Map", "NORMAL")
    draw_safe(box, 'normalStr', 'NormalStr_Value', slider=True)

    box = layout.box()
    box.label(text="Global Color Correction:", icon='COLORSET_11_VEC')
    draw_safe(box, 'base_hue_shift', 'base_hue_Value', slider=True)
    draw_safe(box, 'base_saturation_shift', 'base_sat_Value', slider=True)
    draw_safe(box, 'base_brightness_shift', 'base_val_Value', slider=True)
    draw_safe(box, 'base_contrast_shift', 'base_contrast_Value', slider=True)

    box = layout.box()
    box.label(text="Atmosphere & Solar Corona Glow:", icon='LIGHT_SUN')
    draw_safe(box, 'fDensity', 'fDensity_Value', slider=True)
    draw_safe(box, 'm_ESun', 'm_ESun_Value', slider=True)
    draw_safe(box, 'm_Kr', 'm_Kr_Value', slider=True)
    draw_safe(box, 'm_Km', 'm_Km_Value', slider=True)
    draw_safe(box, 'atmo_rim_sharp', 'Rim_Sharpness', slider=True)
    draw_safe(box, 'wavelength_red', 'wavelength_red_Value', slider=True)
    draw_safe(box, 'wavelength_green', 'wavelength_green_Value', slider=True)
    draw_safe(box, 'wavelength_blue', 'wavelength_blue_Value', slider=True)

def format_float(val):
    s = f"{float(val):.8f}".rstrip('0')
    if s.endswith('.'):
        s += '0'
    return s

def format_x4_texture_path(filepath, root_dir=""):
    if not filepath:
        return ""
    abs_path = os.path.normpath(bpy.path.abspath(filepath))
    path_no_ext = os.path.splitext(abs_path)[0]
    if root_dir:
        abs_root = os.path.normpath(bpy.path.abspath(root_dir))
        try:
            rel_path = os.path.relpath(path_no_ext, abs_root)
            return rel_path.replace("/", "\\")
        except ValueError:
            pass
    return path_no_ext.replace("/", "\\")

def export_material_properties(nodes, root_dir=""):
    properties = []
    EXPORT_SEQUENCE = [
        ('prop', 'diffuseStr'),
        ('tex', 'TEX_diffuse_map'),
        ('prop', 'diffuse_tiling'),
        ('prop', 'diffuse_tiling_v'),
        ('prop', 'DiffOffsetU'),
        ('prop', 'DiffOffsetV'),
        ('prop', 'DiffScaleV'),
        ('prop', 'DiffSpeed'),

        ('prop', 'diffuse_detailStr'),
        ('tex', 'TEX_diffuse_detail_map'),
        ('prop', 'diffuse_detail_tiling'),
        ('prop', 'diffuse_detail_tiling_v'),
        ('prop', 'DiffDetailOffsetU'),
        ('prop', 'DiffDetailOffsetV'),
        ('prop', 'DiffDetailScaleV'),
        ('prop', 'DiffDetailSpeed'),
        ('prop', 'DiffDetailCutOff'),

        ('prop', 'BaseSamples'),
        ('prop', 'Samples'),
        ('prop', 'PulseStrength'),

        ('prop', 'color_heightstr'),
        ('tex', 'TEX_color_height_map'),
        ('prop', 'HeightScaleV'),
        ('prop', 'HeightOffsetU'),
        ('prop', 'HeightOffsetV'),
        ('prop', 'colorfactor'),
        ('prop', 'smoothnessmax'),

        ('prop', 'normalStr'),
        ('tex', 'TEX_normal_map'),

        ('prop', 'base_hue_shift'),
        ('prop', 'base_saturation_shift'),
        ('prop', 'base_brightness_shift'),
        ('prop', 'base_contrast_shift'),

        ('prop', 'fDensity'),
        ('prop', 'm_ESun'),
        ('prop', 'm_Kr'),
        ('prop', 'm_Km'),
        ('prop', 'atmo_rim_sharp'),
        ('prop', 'fScaleDepth'),
        ('prop', 'fInnerRadius'),
        ('prop', 'fOuterRadius'),
        ('prop', 'wavelength_red'),
        ('prop', 'wavelength_green'),
        ('prop', 'wavelength_blue'),
        ('prop', 'cloud_speed')
    ]

    for item_type, key in EXPORT_SEQUENCE:
        if item_type == 'prop' and key in SHADER_PROPS:
            data = SHADER_PROPS[key]
            node_name = data.get('node')
            if not node_name:
                continue
            node = nodes.get(node_name)
            if not node or not hasattr(node, "outputs") or not node.outputs:
                continue

            val = node.outputs[0].default_value
            default_val = SHADER_DEFAULTS.get(node_name)
            xml_name = key.lower()

            formatted_val = format_float(val)
            if default_val is not None:
                formatted_def = format_float(default_val)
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
                formatted_path = format_x4_texture_path(node.image.filepath, root_dir)
                if formatted_path:
                    properties.append({
                        "type": "BitMap",
                        "name": prop_name,
                        "value": formatted_path
                    })

    return properties
