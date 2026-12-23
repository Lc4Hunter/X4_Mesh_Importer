import os
import math
import bpy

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
    'IceColScale_Value': 1.0,
    'WaterColor_RGB': (0.5, 0.0, 0.0, 1.0),
    'WaterLevel_Value': 0.15,
    'color_heightstr_Value': 1.0,
    'color_climatestr_Value': 1.0,
    'citylevel_Value': 0.15,
    'citymapStr_Value': 1.0,
    'color_glowStr_Value': 1.0,
    'citymap_tiling_Value': 1.0,
    'citymap_tiling_v_Value': 1.0,
    'NormalStr_Value': 1.0,
    'NormalDetailStr_Value': 1.0,
    'NormalDetailTilingU_Value': 3.0,
    'NormalDetailTilingV_Value': 3.0,
    'base_hue_Value': 0.0,
    'base_sat_Value': 1.0,
    'base_val_Value': 1.0,
    'base_contrast_Value': 1.0,
    'cloudmapStr_Value': 1.3,
    'cloud_colorfactor_Value': 0.0,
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
    'extraglowlevel_Value': 0.0,
    'color_extraglowStr_Value': 1.0,
    'color_extraglow_tiling_Value': 1.0,
    'color_extraglow_tiling_v_Value': 1.0,
    'ColorAtmo_RGB': (0.0, 0.0, 0.0, 1.0),
    'fDensity_Value': 1.0,
    'fOuterRadius_Value': 1025.0,
    'fInnerRadius_Value': 1000.0,
    'fScaleDepth_Value': 0.25,
    'm_ESun_Value': 2.0,
    'm_Kr_Value': 0.0025,
    'm_Km_Value': 0.0010,
    'Rim_Sharpness': 3.5,
    'wavelength_red_Value': 0.65,
    'wavelength_green_Value': 0.57,
    'wavelength_blue_Value': 0.475,
}

SHADER_PROPS = {
    'AnisoX': {'type': 'float', 'name': 'Anisotropy X', 'min': 0.0, 'max': 2.0, 'node': 'AnisoX_Value'},
    'AnisoY': {'type': 'float', 'name': 'Anisotropy Y', 'min': 0.0, 'max': 2.0, 'node': 'AnisoY_Value'},

    'diffuseStr': {'type': 'float', 'name': 'Diffuse Str', 'min': 0.0, 'max': 2.0, 'node': 'diffuseStr_Value'},
    'DiffOffsetU': {'type': 'float', 'name': 'Offset U', 'min': 0.0, 'max': 1.0, 'node': 'DiffOffsetU_Value'},

    'diffuse_detailStr': {'type': 'float', 'name': 'Detail Str', 'min': 0.0, 'max': 4.0, 'node': 'diffuse_detailStr_Value'},
    'diffuse_detail_tiling': {'type': 'float', 'name': 'Tiling U', 'min': 0.0, 'max': 20.0, 'node': 'diffuse_detail_tiling_Value'},
    'diffuse_detail_tiling_v': {'type': 'float', 'name': 'Tiling V', 'min': 0.0, 'max': 20.0, 'node': 'diffuse_detail_tiling_v_Value'},
    'DiffDetailOffsetU': {'type': 'float', 'name': 'Detail Offset U', 'min': 0.0, 'max': 1.0, 'node': 'DiffDetailOffsetU_Value'},
    'DiffDetailOffsetV': {'type': 'float', 'name': 'Detail Offset V', 'min': 0.0, 'max': 1.0, 'node': 'DiffDetailOffsetV_Value'},

    'normalStr': {'type': 'float', 'name': 'Normal Str', 'min': 0.0, 'max': 5.0, 'node': 'NormalStr_Value'},
    'normal_detailStr': {'type': 'float', 'name': 'Normal Detail Str', 'min': 0.0, 'max': 5.0, 'node': 'NormalDetailStr_Value'},
    'normal_detail_tiling': {'type': 'float', 'name': 'Normal Tiling U', 'min': 0.1, 'max': 50.0, 'node': 'NormalDetailTilingU_Value'},
    'normal_detail_tiling_v': {'type': 'float', 'name': 'Normal Tiling V', 'min': 0.1, 'max': 50.0, 'node': 'NormalDetailTilingV_Value'},

    'base_hue_shift': {'type': 'float', 'name': 'Hue Shift (0-360)', 'min': 0.0, 'max': 360.0, 'node': 'base_hue_Value'},
    'base_saturation_shift': {'type': 'float', 'name': 'Saturation', 'min': 0.0, 'max': 2.0, 'node': 'base_sat_Value'},
    'base_brightness_shift': {'type': 'float', 'name': 'Brightness', 'min': 0.0, 'max': 2.0, 'node': 'base_val_Value'},
    'base_contrast_shift': {'type': 'float', 'name': 'Contrast', 'min': 0.0, 'max': 2.0, 'node': 'base_contrast_Value'},

    'PolarScale': {'type': 'float', 'name': 'Polar Scale', 'min': 0.0, 'max': 1.0, 'node': 'PolarScale_Value'},
    'IceColScale': {'type': 'float', 'name': 'Polar Str', 'min': 0.0, 'max': 2.0, 'node': 'IceColScale_Value'},

    'col_water': {'type': 'color', 'name': 'Water Color', 'node': 'WaterColor_RGB'},
    'waterlevel': {'type': 'float', 'name': 'Water Level', 'min': 0.0, 'max': 1.0, 'node': 'WaterLevel_Value'},

    'color_heightstr': {'type': 'float', 'name': 'Height Str', 'min': 0.0, 'max': 2.0, 'node': 'color_heightstr_Value'},
    'color_climatestr': {'type': 'float', 'name': 'Climate Str', 'min': 0.0, 'max': 2.0, 'node': 'color_climatestr_Value'},

    'citylevel': {'type': 'float', 'name': 'Population', 'min': -0.1, 'max': 1.0, 'node': 'citylevel_Value'},
    'citymapStr': {'type': 'float', 'name': 'City Strength', 'min': 0.0, 'max': 5.0, 'node': 'citymapStr_Value'},
    'color_glowStr': {'type': 'float', 'name': 'Glow Strength', 'min': 0.0, 'max': 5.0, 'node': 'color_glowStr_Value'},
    'citymap_tiling': {'type': 'float', 'name': 'City Tiling U', 'min': 0.1, 'max': 40.0, 'node': 'citymap_tiling_Value'},
    'citymap_tiling_v': {'type': 'float', 'name': 'City Tiling V', 'min': 0.1, 'max': 40.0, 'node': 'citymap_tiling_v_Value'},

    'extraglowlevel': {'type': 'float', 'name': 'Extra Glow Level', 'min': -0.1, 'max': 1.0, 'node': 'extraglowlevel_Value'},
    'color_extraglowStr': {'type': 'float', 'name': 'Extra Glow Str', 'min': 0.0, 'max': 10.0, 'node': 'color_extraglowStr_Value'},
    'color_extraglow_tiling': {'type': 'float', 'name': 'Extra Glow Tiling U', 'min': 0.1, 'max': 20.0, 'node': 'color_extraglow_tiling_Value'},
    'color_extraglow_tiling_v': {'type': 'float', 'name': 'Extra Glow Tiling V', 'min': 0.1, 'max': 20.0, 'node': 'color_extraglow_tiling_v_Value'},

    'col_atmo': {'type': 'color', 'name': 'Cloud / Rim Tint (color_atmo)', 'node': 'ColorAtmo_RGB'},
    'fDensity': {'type': 'float', 'name': 'Max Atmo Density', 'min': 0.0, 'max': 1.0, 'node': 'fDensity_Value'},
    'fOuterRadius': {'type': 'float', 'name': 'Outer Radius', 'min': 0.0, 'max': 1000000000.0, 'node': 'fOuterRadius_Value'},
    'fInnerRadius': {'type': 'float', 'name': 'Inner Radius', 'min': 0.0, 'max': 1000000000.0, 'node': 'fInnerRadius_Value'},
    'fScaleDepth': {'type': 'float', 'name': 'Scale Depth', 'min': 0.0, 'max': 1.0, 'node': 'fScaleDepth_Value'},
    'm_ESun': {'type': 'float', 'name': 'Sun Brightness (m_ESun)', 'min': 0.0, 'max': 100.0, 'node': 'm_ESun_Value'},
    'm_Kr': {'type': 'float', 'name': 'Rayleigh (m_Kr)', 'min': 0.0, 'max': 1.0, 'node': 'm_Kr_Value'},
    'm_Km': {'type': 'float', 'name': 'Mie (m_Km)', 'min': 0.0, 'max': 1.0, 'node': 'm_Km_Value'},
    'wavelength_red': {'type': 'float', 'name': 'Wavelength Red', 'min': 0.05, 'max': 255.0, 'node': 'wavelength_red_Value'},
    'wavelength_green': {'type': 'float', 'name': 'Wavelength Green', 'min': 0.05, 'max': 255.0, 'node': 'wavelength_green_Value'},
    'wavelength_blue': {'type': 'float', 'name': 'Wavelength Blue', 'min': 0.05, 'max': 255.0, 'node': 'wavelength_blue_Value'},

    'cloudmapstr': {'type': 'float', 'name': 'Cloud Map Str', 'min': 0.0, 'max': 5.0, 'node': 'cloudmapStr_Value'},
    'cloudCutOff': {'type': 'float', 'name': 'Cloud Cutoff', 'min': 0.0, 'max': 2.0, 'node': 'cloudCutOff_Value'},
    'denseCutOff': {'type': 'float', 'name': 'Dense Cutoff', 'min': 0.0, 'max': 2.0, 'node': 'denseCutOff_Value'},
    'cloud_speed': {'type': 'float', 'name': 'Cloud Speed', 'min': 0.0, 'max': 1.0, 'node': 'cloud_speed_Value'},
    'clouds_maskStr': {'type': 'float', 'name': 'Mask Str', 'min': 0.0, 'max': 5.0, 'node': 'CloudsMaskStr_Value'},
    'CloudsDiffOffsetU': {'type': 'float', 'name': 'Clouds Offset U', 'min': 0.0, 'max': 1.0, 'node': 'CloudsDiffOffsetU_Value'},

    'clouds_detailStr': {'type': 'float', 'name': 'Detail Mask Str', 'min': 0.0, 'max': 5.0, 'node': 'CloudsDetailStr_Value'},
    'clouds_detail_tiling': {'type': 'float', 'name': 'Tiling U', 'min': 0.1, 'max': 60.0, 'node': 'CloudsDetailTilingU_Value'},
    'clouds_detail_tiling_v': {'type': 'float', 'name': 'Tiling V', 'min': 0.1, 'max': 35.0, 'node': 'CloudsDetailTilingV_Value'},
    'CloudsDiffDetailOffsetU': {'type': 'float', 'name': 'Detail Offset U', 'min': 0.0, 'max': 1.0, 'node': 'CloudsDetailOffsetU_Value'},
    'CloudsDiffDetailOffsetV': {'type': 'float', 'name': 'Detail Offset V', 'min': 0.0, 'max': 1.0, 'node': 'CloudsDetailOffsetV_Value'},
    'cloud_colorfactor': {'type': 'float', 'name': 'Cloud Color Factor', 'min': 0.0, 'max': 1.0, 'node': 'cloud_colorfactor_Value'},
}


def draw(layout, props, nodes, draw_safe, draw_img, draw_img_with_button):
    row_sync = layout.row()
    row_sync.operator("x4.sync_gas_planet_nodes", text="Refresh / Repair Shader Nodes", icon='FILE_REFRESH')

    box = layout.box()
    box.label(text="General Settings:", icon='MATERIAL')
    draw_safe(box, 'AnisoX', 'AnisoX_Value', slider=True)
    draw_safe(box, 'AnisoY', 'AnisoY_Value', slider=True)

    box = layout.box()
    box.label(text="Continents (Diffuse):", icon='WORLD')
    draw_img_with_button(box, 'TEX_diffuse_map', "Diffuse Map", "BASE")
    draw_safe(box, 'diffuseStr', 'diffuseStr_Value', slider=True)
    draw_safe(box, 'DiffOffsetU', 'DiffOffsetU_Value', slider=True)

    box = layout.box()
    box.label(text="Continent Details:", icon='TEXTURE')
    draw_img_with_button(box, 'TEX_diffuse_detail_map', "Detail Map", "DETAIL")
    draw_safe(box, 'diffuse_detail_tiling', 'diffuse_detail_tiling_Value', slider=True)
    draw_safe(box, 'diffuse_detail_tiling_v', 'diffuse_detail_tiling_v_Value', slider=True)
    draw_safe(box, 'diffuse_detailStr', 'diffuse_detailStr_Value', slider=True)
    draw_safe(box, 'DiffDetailOffsetU', 'DiffDetailOffsetU_Value', slider=True)
    draw_safe(box, 'DiffDetailOffsetV', 'DiffDetailOffsetV_Value', slider=True)

    box = layout.box()
    box.label(text="Polar Cap Settings:", icon='FREEZE')
    draw_img_with_button(box, 'TEX_polar_map', "Polar Map", "POLAR")
    draw_safe(box, 'PolarScale', 'PolarScale_Value', slider=True)
    draw_safe(box, 'IceColScale', 'IceColScale_Value', slider=True)

    box = layout.box()
    box.label(text="Water Settings:", icon='MOD_OCEAN')
    draw_safe(box, 'col_water', 'WaterColor_RGB')
    draw_safe(box, 'waterlevel', 'WaterLevel_Value', slider=True)

    box = layout.box()
    box.label(text="Color Height & Climate Biomes:", icon='COLOR')
    draw_img_with_button(box, 'TEX_color_height_map', "Height Map", "HEIGHT")
    draw_safe(box, 'color_heightstr', 'color_heightstr_Value', slider=True)
    draw_img_with_button(box, 'TEX_color_climate_map', "Climate Map", "CLIMATE")
    draw_safe(box, 'color_climatestr', 'color_climatestr_Value', slider=True)

    box = layout.box()
    box.label(text="City Lights & Night Glow:", icon='LIGHT_DATA')
    draw_img_with_button(box, 'TEX_citymap_map', "City Map", "CITY")
    draw_img_with_button(box, 'TEX_color_glow_map', "Glow Map", "GLOW")
    draw_safe(box, 'citylevel', 'citylevel_Value', slider=True)
    draw_safe(box, 'citymapStr', 'citymapStr_Value', slider=True)
    draw_safe(box, 'color_glowStr', 'color_glowStr_Value', slider=True)
    draw_safe(box, 'citymap_tiling', 'citymap_tiling_Value', slider=True)
    draw_safe(box, 'citymap_tiling_v', 'citymap_tiling_v_Value', slider=True)

    box = layout.box()
    box.label(text="Continent Normals:", icon='NORMALS_VERTEX_FACE')
    draw_img_with_button(box, 'TEX_normal_map', "Normal Map", "NORMAL")
    draw_safe(box, 'normalStr', 'NormalStr_Value', slider=True)
    draw_img_with_button(box, 'TEX_normal_detail_map', "Normal Detail Map", "NORMAL_DETAIL")
    draw_safe(box, 'normal_detailStr', 'NormalDetailStr_Value', slider=True)
    draw_safe(box, 'normal_detail_tiling', 'NormalDetailTilingU_Value', slider=True)
    draw_safe(box, 'normal_detail_tiling_v', 'NormalDetailTilingV_Value', slider=True)

    box = layout.box()
    box.label(text="Global Color Correction (ColorMatrix):", icon='COLORSET_11_VEC')
    draw_safe(box, 'base_hue_shift', 'base_hue_Value', slider=True)
    draw_safe(box, 'base_saturation_shift', 'base_sat_Value', slider=True)
    draw_safe(box, 'base_brightness_shift', 'base_val_Value', slider=True)
    draw_safe(box, 'base_contrast_shift', 'base_contrast_Value', slider=True)

    box = layout.box()
    box.label(text="Rayleigh Atmosphere & Cloud Tint:", icon='LIGHT_SUN')
    box.label(text="Sky color = 1 / Wavelength^4 | color_atmo tints clouds & rim", icon='INFO')
    draw_safe(box, 'wavelength_red', 'wavelength_red_Value', slider=True)
    draw_safe(box, 'wavelength_green', 'wavelength_green_Value', slider=True)
    draw_safe(box, 'wavelength_blue', 'wavelength_blue_Value', slider=True)
    draw_safe(box, 'fDensity', 'fDensity_Value', slider=True)
    draw_safe(box, 'm_ESun', 'm_ESun_Value', slider=True)
    draw_safe(box, 'm_Kr', 'm_Kr_Value', slider=True)
    draw_safe(box, 'm_Km', 'm_Km_Value', slider=True)
    draw_safe(box, 'fScaleDepth', 'fScaleDepth_Value', slider=True)
    draw_safe(box, 'fInnerRadius', 'fInnerRadius_Value', slider=True)
    draw_safe(box, 'fOuterRadius', 'fOuterRadius_Value', slider=True)
    draw_safe(box, 'col_atmo', 'ColorAtmo_RGB')

    box = layout.box()
    box.label(text="Clouds (6-Tap UV2):", icon='OUTLINER_OB_VOLUME')
    draw_img_with_button(box, 'TEX_cloudmap_map', "Cloud Map", "CLOUD")
    draw_img_with_button(box, 'TEX_densecloudmap_map', "Dense Cloud Map", "DENSE_CLOUD")
    draw_safe(box, 'cloudmapstr', 'cloudmapStr_Value', slider=True)
    draw_safe(box, 'cloud_colorfactor', 'cloud_colorfactor_Value', slider=True)
    draw_safe(box, 'cloudCutOff', 'cloudCutOff_Value', slider=True)
    draw_safe(box, 'denseCutOff', 'denseCutOff_Value', slider=True)
    draw_safe(box, 'cloud_speed', 'cloud_speed_Value', slider=True)

    box.label(text="Cloud Masks:")
    draw_img_with_button(box, 'TEX_clouds_mask_map', "Clouds Mask (XML Slot)", "CLOUD_MASK")
    draw_safe(box, 'clouds_maskStr', 'CloudsMaskStr_Value', slider=True)
    draw_safe(box, 'CloudsDiffOffsetU', 'CloudsDiffOffsetU_Value', slider=True)

    draw_img_with_button(box, 'TEX_clouds_detail_mask_map', "Clouds Detail Mask", "CLOUD_DETAIL")
    draw_safe(box, 'clouds_detailStr', 'CloudsDetailStr_Value', slider=True)
    draw_safe(box, 'clouds_detail_tiling', 'CloudsDetailTilingU_Value', slider=True)
    draw_safe(box, 'clouds_detail_tiling_v', 'CloudsDetailTilingV_Value', slider=True)
    draw_safe(box, 'CloudsDiffDetailOffsetU', 'CloudsDetailOffsetU_Value', slider=True)
    draw_safe(box, 'CloudsDiffDetailOffsetV', 'CloudsDetailOffsetV_Value', slider=True)

    box = layout.box()
    box.label(text="Extra Glow (Lava/Cracks):", icon='LIGHT_SUN')
    draw_img_with_button(box, 'TEX_color_extraglow_map', "Extra Glow Map", "EXTRAGLOW")
    draw_safe(box, 'extraglowlevel', 'extraglowlevel_Value', slider=True)
    draw_safe(box, 'color_extraglowStr', 'color_extraglowStr_Value', slider=True)
    draw_safe(box, 'color_extraglow_tiling', 'color_extraglow_tiling_Value', slider=True)
    draw_safe(box, 'color_extraglow_tiling_v', 'color_extraglow_tiling_v_Value', slider=True)


def format_float(val):
    s = f"{float(val):.6f}".rstrip('0')
    if s.endswith('.'):
        s += '0'
    return s


def format_x4_color_value(r, g, b, a):
    if a == 255:
        return f"(color {r} {g} {b})"
    return f"(color {r} {g} {b} {a})"


def format_x4_texture_path(filepath, root_dir=""):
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

    XML_MAP = {
        'col_water': ('Color', 'color_water'),
        'col_atmo': ('Color', 'color_atmo'),
        'IceColScale': ('Float', 'polarstr'),
        'color_heightstr': ('Float', 'color_heightStr'),
        'color_climatestr': ('Float', 'color_climateStr'),
        'cloudmapstr': ('Float', 'cloudmapStr'),
        'clouds_detailStr': ('Float', 'clouds_detail_maskStr'),
        'clouds_detail_tiling': ('Float', 'clouds_detail_mask_tiling'),
        'clouds_detail_tiling_v': ('Float', 'clouds_detail_mask_tiling_v'),
        'CloudsDiffOffsetU': ('Float', 'cloudsdiffoffsetu'),
        'CloudsDiffDetailOffsetU': ('Float', 'cloudsdiffdetailoffsetu'),
        'CloudsDiffDetailOffsetV': ('Float', 'cloudsdiffdetailoffsetv'),
        'fOuterRadius': ('Float', 'fOuterRadius'),
        'fInnerRadius': ('Float', 'fInnerRadius'),
        'fScaleDepth': ('Float', 'fScaleDepth'),
        'm_Km': ('Float', 'm_Km'),
        'fDensity': ('Float', 'fDensity'),
        'm_ESun': ('Float', 'm_ESun'),
        'm_Kr': ('Float', 'm_Kr'),
        'wavelength_red': ('Float', 'wavelength_red'),
        'wavelength_green': ('Float', 'wavelength_green'),
        'wavelength_blue': ('Float', 'wavelength_blue'),
    }

    EXPORT_SEQUENCE = [
        ('prop', 'AnisoX'),
        ('prop', 'AnisoY'),

        ('tex', 'TEX_diffuse_map'),
        ('prop', 'diffuseStr'),
        ('prop', 'DiffOffsetU'),

        ('tex', 'TEX_diffuse_detail_map'),
        ('prop', 'diffuse_detail_tiling'),
        ('prop', 'diffuse_detail_tiling_v'),
        ('prop', 'diffuse_detailStr'),
        ('prop', 'DiffDetailOffsetU'),
        ('prop', 'DiffDetailOffsetV'),

        ('tex', 'TEX_polar_map'),
        ('prop', 'PolarScale'),
        ('prop', 'IceColScale'),

        ('prop', 'col_water'),
        ('prop', 'waterlevel'),

        ('tex', 'TEX_color_height_map'),
        ('prop', 'color_heightstr'),
        ('tex', 'TEX_color_climate_map'),
        ('prop', 'color_climatestr'),

        ('tex', 'TEX_citymap_map'),
        ('prop', 'citymap_tiling'),
        ('prop', 'citymap_tiling_v'),
        ('prop', 'citymapStr'),
        ('prop', 'citylevel'),
        ('tex', 'TEX_color_glow_map'),
        ('prop', 'color_glowStr'),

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
        ('prop', 'fDensity'),
        ('prop', 'fOuterRadius'),
        ('prop', 'fInnerRadius'),
        ('prop', 'fScaleDepth'),
        ('prop', 'm_ESun'),
        ('prop', 'm_Kr'),
        ('prop', 'm_Km'),
        ('prop', 'wavelength_red'),
        ('prop', 'wavelength_green'),
        ('prop', 'wavelength_blue'),

        ('tex', 'TEX_cloudmap_map'),
        ('tex', 'TEX_densecloudmap_map'),
        ('prop', 'cloudmapstr'),
        ('prop', 'cloud_colorfactor'),
        ('prop', 'cloudCutOff'),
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

        ('tex', 'TEX_color_extraglow_map'),
        ('prop', 'extraglowlevel'),
        ('prop', 'color_extraglowStr'),
        ('prop', 'color_extraglow_tiling'),
        ('prop', 'color_extraglow_tiling_v'),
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
            p_type, xml_name = XML_MAP.get(key, (data['type'].capitalize(), key))

            if data['type'] == 'float':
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

            elif data['type'] == 'color':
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
                    def_r = max(0, min(255, int(round(default_val[0] * 255))))
                    def_g = max(0, min(255, int(round(default_val[1] * 255))))
                    def_b = max(0, min(255, int(round(default_val[2] * 255))))
                    def_a = max(0, min(255, int(round(default_val[3] * 255)))) if len(default_val) > 3 else 255
                    if (r, g, b, a) == (def_r, def_g, def_b, def_a):
                        continue

                properties.append({
                    "type": "Color",
                    "name": xml_name,
                    "r": str(r),
                    "g": str(g),
                    "b": str(b),
                    "a": str(a),
                    "value": format_x4_color_value(r, g, b, a),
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
                        "value": formatted_path,
                    })

    return properties
