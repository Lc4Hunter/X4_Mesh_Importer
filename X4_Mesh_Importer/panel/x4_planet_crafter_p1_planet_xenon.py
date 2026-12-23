from . import x4_planet_crafter_p1_planet_moon as moon_ui
from . import x4_planet_crafter_p1_planet_earthlike_mv as mv_ui

SHADER_DEFAULTS = dict(mv_ui.SHADER_DEFAULTS)
SHADER_DEFAULTS.update({
    'cloudmapStr_Value': 1.3,
    'cloud_speed_Value': 0.0012,
})

SHADER_PROPS = dict(mv_ui.SHADER_PROPS)


def draw(layout, props, nodes, draw_safe, draw_img, draw_img_with_button):
    row_sync = layout.row()
    row_sync.operator("x4.sync_gas_planet_nodes", text="Refresh / Repair Shader Nodes", icon='FILE_REFRESH')

    box = layout.box()
    box.label(text="General Settings:", icon='MATERIAL')
    draw_safe(box, 'AnisoX', 'AnisoX_Value', slider=True)
    draw_safe(box, 'AnisoY', 'AnisoY_Value', slider=True)

    box = layout.box()
    box.label(text="Xenon Surface (Diffuse):", icon='WORLD')
    draw_img_with_button(box, 'TEX_diffuse_map', "Diffuse Map", "BASE")
    draw_safe(box, 'diffuseStr', 'diffuseStr_Value', slider=True)
    draw_safe(box, 'DiffOffsetU', 'DiffOffsetU_Value', slider=True)

    box = layout.box()
    box.label(text="Surface Details:", icon='TEXTURE')
    draw_img_with_button(box, 'TEX_diffuse_detail_map', "Detail Map", "DETAIL")
    draw_safe(box, 'diffuse_detail_tiling', 'diffuse_detail_tiling_Value', slider=True)
    draw_safe(box, 'diffuse_detail_tiling_v', 'diffuse_detail_tiling_v_Value', slider=True)
    draw_safe(box, 'diffuse_detailStr', 'diffuse_detailStr_Value', slider=True)
    draw_safe(box, 'DiffDetailOffsetU', 'DiffDetailOffsetU_Value', slider=True)
    draw_safe(box, 'DiffDetailOffsetV', 'DiffDetailOffsetV_Value', slider=True)

    box = layout.box()
    box.label(text="Polar Cap:", icon='FREEZE')
    draw_img_with_button(box, 'TEX_polar_map', "Polar Map", "POLAR")
    draw_safe(box, 'PolarScale', 'PolarScale_Value', slider=True)

    box = layout.box()
    box.label(text="Water / Liquid:", icon='MOD_OCEAN')
    draw_safe(box, 'col_water', 'WaterColor_RGB')
    draw_safe(box, 'waterlevel', 'WaterLevel_Value', slider=True)

    box = layout.box()
    box.label(text="Height & Climate Biomes:", icon='COLOR')
    draw_img_with_button(box, 'TEX_color_height_map', "Height Gradient", "HEIGHT")
    draw_safe(box, 'color_heightstr', 'color_heightstr_Value', slider=True)
    draw_img_with_button(box, 'TEX_color_climate_map', "Climate Gradient", "CLIMATE")
    draw_safe(box, 'color_climatestr', 'color_climatestr_Value', slider=True)

    box = layout.box()
    box.label(text="Xenon Metallic Cities & Glow:", icon='LIGHT')
    draw_img_with_button(box, 'TEX_citymap_map', "City Map", "CITY")
    draw_safe(box, 'citylevel', 'citylevel_Value', slider=True)
    draw_safe(box, 'citymapStr', 'citymapStr_Value', slider=True)
    draw_safe(box, 'citymap_tiling', 'citymap_tiling_Value', slider=True)
    draw_safe(box, 'citymap_tiling_v', 'citymap_tiling_v_Value', slider=True)
    draw_img_with_button(box, 'TEX_color_glow_map', "Glow Map", "GLOW")
    draw_safe(box, 'color_glowStr', 'color_glowStr_Value', slider=True)

    box = layout.box()
    box.label(text="Normals:", icon='NORMALS_VERTEX_FACE')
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
    box.label(text="Clouds (Xenon):", icon='MOD_FLUIDSIM')
    draw_safe(box, 'cloudmapstr', 'cloudmapStr_Value', slider=True)
    draw_safe(box, 'cloudCutOff', 'cloudCutOff_Value', slider=True)
    draw_safe(box, 'denseCutOff', 'denseCutOff_Value', slider=True)
    draw_safe(box, 'cloud_speed', 'cloud_speed_Value', slider=True)
    draw_safe(box, 'cloud_colorfactor', 'cloud_colorfactor_Value', slider=True)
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
    draw_safe(box, 'fInnerRadius', 'fInnerRadius_Value', slider=True)
    draw_safe(box, 'fOuterRadius', 'fOuterRadius_Value', slider=True)
    draw_safe(box, 'wavelength_red', 'wavelength_red_Value', slider=True)
    draw_safe(box, 'wavelength_green', 'wavelength_green_Value', slider=True)
    draw_safe(box, 'wavelength_blue', 'wavelength_blue_Value', slider=True)
    draw_safe(box, 'atmo_rim_sharp', 'Rim_Sharpness', slider=True)


def export_material_properties(nodes, root_dir=""):
    xml_map = {
        'col_water': 'color_water',
        'col_atmo': 'color_atmo',
        'color_heightstr': 'color_heightStr',
        'color_climatestr': 'color_climateStr',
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
        ('prop', 'col_water'),
        ('prop', 'waterlevel'),
        ('tex', 'TEX_color_height_map'),
        ('prop', 'color_heightstr'),
        ('tex', 'TEX_color_climate_map'),
        ('prop', 'color_climatestr'),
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
        ('prop', 'cloud_colorfactor'),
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

    return moon_ui.export_sequence_properties(nodes, root_dir, sequence, SHADER_PROPS, SHADER_DEFAULTS, xml_map)
