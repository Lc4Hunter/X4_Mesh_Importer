from . import x4_planet_crafter_p1_planet_moon as moon_ui

SHADER_DEFAULTS = dict(moon_ui.SHADER_DEFAULTS)
SHADER_DEFAULTS.update({
    'AnisoX_Value': 1.0,
    'AnisoY_Value': 1.0,
    'animate_uv0_Value': 1.0,
    'IceColScale_Value': 1.0,
    'environmentStr_Value': 1.0,
    'WaterColor_RGB': (0.5, 0.0, 0.0, 1.0),
    'is_lava_Value': 0.0,
    'lavalevel_Value': 0.0,
    'waterStr_Value': 1.0,
    'water_tiling_Value': 1.0,
    'water_tiling_v_Value': 1.0,
    'color_heightstr_Value': 1.0,
    'color_climatestr_Value': 1.0,
    'fOuterRadius_Value': 1025.0,
    'fInnerRadius_Value': 1000.0,
    'cloudmapStr_Value': 1.0,
    'cloud_speed_Value': 0.0012,
    'uvoffsetStr_Value': 1.0,
    'uvoffset_tiling_Value': 1.0,
    'uvoffset_tiling_v_Value': 1.0,
    'Blur_Value': 0.0,
    'moistureStr_Value': 1.0,
    'moisture_tiling_Value': 1.0,
    'moisture_tiling_v_Value': 1.0,
    'Cloudiness_Value': 0.5,
})

SHADER_PROPS = {
    **moon_ui.SHADER_PROPS,
    'animate_uv0': {'type': 'float', 'name': 'Animate Surface UV0', 'min': 0.0, 'max': 1.0, 'node': 'animate_uv0_Value'},
    'col_water': {'type': 'color', 'name': 'Water Color', 'node': 'WaterColor_RGB'},
    'waterlevel': {'type': 'float', 'name': 'Water Level', 'min': 0.0, 'max': 1.0, 'node': 'WaterLevel_Value'},
    'is_lava': {'type': 'float', 'name': 'Is Lava (Lava Glow)', 'min': 0.0, 'max': 10.0, 'node': 'is_lava_Value'},
    'lavalevel': {'type': 'float', 'name': 'Lava Level', 'min': 0.0, 'max': 1.0, 'node': 'lavalevel_Value'},
    'waterStr': {'type': 'float', 'name': 'Water/Lava Map Str', 'min': 0.0, 'max': 5.0, 'node': 'waterStr_Value'},
    'water_tiling': {'type': 'float', 'name': 'Water/Lava Tiling U', 'min': 0.1, 'max': 50.0, 'node': 'water_tiling_Value'},
    'water_tiling_v': {'type': 'float', 'name': 'Water/Lava Tiling V', 'min': 0.1, 'max': 50.0, 'node': 'water_tiling_v_Value'},

    'color_heightstr': {'type': 'float', 'name': 'Height Str', 'min': 0.0, 'max': 2.0, 'node': 'color_heightstr_Value'},
    'color_climatestr': {'type': 'float', 'name': 'Climate Str', 'min': 0.0, 'max': 2.0, 'node': 'color_climatestr_Value'},

    'uvoffsetStr': {'type': 'float', 'name': 'Motion Vector Str', 'min': 0.0, 'max': 2.0, 'node': 'uvoffsetStr_Value'},
    'uvoffset_tiling': {'type': 'float', 'name': 'MV Tiling U', 'min': 0.1, 'max': 20.0, 'node': 'uvoffset_tiling_Value'},
    'uvoffset_tiling_v': {'type': 'float', 'name': 'MV Tiling V', 'min': 0.1, 'max': 20.0, 'node': 'uvoffset_tiling_v_Value'},
    'Blur': {'type': 'float', 'name': 'MV Blur (Mip)', 'min': 0.0, 'max': 10.0, 'node': 'Blur_Value'},

    'moistureStr': {'type': 'float', 'name': 'Moisture Str', 'min': 0.0, 'max': 5.0, 'node': 'moistureStr_Value'},
    'moisture_tiling': {'type': 'float', 'name': 'Moisture Tiling U', 'min': 0.1, 'max': 20.0, 'node': 'moisture_tiling_Value'},
    'moisture_tiling_v': {'type': 'float', 'name': 'Moisture Tiling V', 'min': 0.1, 'max': 20.0, 'node': 'moisture_tiling_v_Value'},
    'Cloudiness': {'type': 'float', 'name': 'Cloudiness', 'min': 0.0, 'max': 5.0, 'soft_max': 2.0, 'node': 'Cloudiness_Value'},
}


def _detect_variant(nodes):
    n_bor = nodes.get("Is_BorMV_Value")
    if n_bor and n_bor.outputs[0].default_value > 0.5:
        return "p1_planet_earthlike_bor_mv"
    n_mvun = nodes.get("Is_MVUN_Value")
    if n_mvun and n_mvun.outputs[0].default_value > 0.5:
        return "p1_planet_earthlike_mv_un"
    return "p1_planet_earthlike_mv"


def draw(layout, props, nodes, draw_safe, draw_img, draw_img_with_button):
    variant = _detect_variant(nodes)
    is_bor = (variant == "p1_planet_earthlike_bor_mv")
    is_mvun = (variant == "p1_planet_earthlike_mv_un")
    is_pure_mv = (variant == "p1_planet_earthlike_mv")

    row_sync = layout.row()
    row_sync.operator("x4.sync_gas_planet_nodes", text="Refresh / Repair Shader Nodes", icon='FILE_REFRESH')

    box = layout.box()
    box.label(text="General Settings:", icon='MATERIAL')
    draw_safe(box, 'AnisoX', 'AnisoX_Value', slider=True)
    draw_safe(box, 'AnisoY', 'AnisoY_Value', slider=True)
    if is_pure_mv:
        draw_safe(box, 'animate_uv0', 'animate_uv0_Value', slider=True)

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
    box.label(text="Polar Cap:", icon='FREEZE')
    draw_img_with_button(box, 'TEX_polar_map', "Polar Map", "POLAR")
    draw_safe(box, 'PolarScale', 'PolarScale_Value', slider=True)
    draw_safe(box, 'IceColScale', 'IceColScale_Value', slider=True)

    box = layout.box()
    box.label(text="Ocean / Water:", icon='MOD_OCEAN')
    draw_safe(box, 'col_water', 'WaterColor_RGB')
    draw_safe(box, 'waterlevel', 'WaterLevel_Value', slider=True)

    if is_mvun:
        box = layout.box()
        box.label(text="Lava & Surface Water Map (MV UN):", icon='FORCE_WIND')
        draw_safe(box, 'is_lava', 'is_lava_Value', slider=True)
        draw_safe(box, 'lavalevel', 'lavalevel_Value', slider=True)
        draw_img_with_button(box, 'TEX_water_map', "Water / Lava Map", "WATER")
        draw_safe(box, 'waterStr', 'waterStr_Value', slider=True)
        draw_safe(box, 'water_tiling', 'water_tiling_Value', slider=True)
        draw_safe(box, 'water_tiling_v', 'water_tiling_v_Value', slider=True)

    box = layout.box()
    box.label(text="Height & Climate Biomes:", icon='COLOR')
    draw_img_with_button(box, 'TEX_color_height_map', "Height Gradient", "HEIGHT")
    draw_safe(box, 'color_heightstr', 'color_heightstr_Value', slider=True)
    draw_img_with_button(box, 'TEX_color_climate_map', "Climate Gradient", "CLIMATE")
    draw_safe(box, 'color_climatestr', 'color_climatestr_Value', slider=True)

    box = layout.box()
    if is_bor:
        box.label(text="Boron Underwater Cities & Glow:", icon='LIGHT')
        draw_img_with_button(box, 'TEX_color_glow_map', "Underwater Glow Map", "GLOW")
        draw_safe(box, 'color_glowStr', 'color_glowStr_Value', slider=True)
        draw_safe(box, 'citylevel', 'citylevel_Value', slider=True)
        draw_safe(box, 'citymap_tiling', 'citymap_tiling_Value', slider=True)
        draw_safe(box, 'citymap_tiling_v', 'citymap_tiling_v_Value', slider=True)
    else:
        box.label(text="Cities & Night Glow:", icon='LIGHT')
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
    box.label(text="Clouds (Motion Vectors & Moisture):", icon='MOD_WAVE')
    draw_img_with_button(box, 'TEX_uvoffset_map', "Motion Vector Map", "UVOFFSET")
    draw_safe(box, 'uvoffsetStr', 'uvoffsetStr_Value', slider=True)
    draw_safe(box, 'uvoffset_tiling', 'uvoffset_tiling_Value', slider=True)
    draw_safe(box, 'uvoffset_tiling_v', 'uvoffset_tiling_v_Value', slider=True)
    draw_safe(box, 'Blur', 'Blur_Value', slider=True)
    draw_img_with_button(box, 'TEX_moisture_map', "Moisture Map", "MOISTURE")
    draw_safe(box, 'moistureStr', 'moistureStr_Value', slider=True)
    draw_safe(box, 'moisture_tiling', 'moisture_tiling_Value', slider=True)
    draw_safe(box, 'moisture_tiling_v', 'moisture_tiling_v_Value', slider=True)
    draw_safe(box, 'Cloudiness', 'Cloudiness_Value', slider=True)
    draw_img_with_button(box, 'TEX_cloudmap_map', "Cloud Map", "CLOUDMAP")
    draw_safe(box, 'cloudmapstr', 'cloudmapStr_Value', slider=True)
    draw_safe(box, 'CloudsDiffOffsetU', 'CloudsDiffOffsetU_Value', slider=True)
    draw_safe(box, 'cloud_speed', 'cloud_speed_Value', slider=True)
    draw_safe(box, 'cloud_colorfactor', 'cloud_colorfactor_Value', slider=True)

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
    n_in = nodes.get('fInnerRadius_Value')
    n_out = nodes.get('fOuterRadius_Value')
    if n_in and n_out:
        r_in = float(n_in.outputs[0].default_value)
        r_out = float(n_out.outputs[0].default_value)
        pct = ((r_out - r_in) / max(r_in, 1.0)) * 100.0
        box.label(text=f"Shell Thickness: {r_out - r_in:.1f} ({pct:.2f}%)", icon='INFO')
    draw_safe(box, 'wavelength_red', 'wavelength_red_Value', slider=True)
    draw_safe(box, 'wavelength_green', 'wavelength_green_Value', slider=True)
    draw_safe(box, 'wavelength_blue', 'wavelength_blue_Value', slider=True)


def export_material_properties(nodes, root_dir=""):
    variant = _detect_variant(nodes)
    is_bor = (variant == "p1_planet_earthlike_bor_mv")
    is_mvun = (variant == "p1_planet_earthlike_mv_un")
    is_pure_mv = (variant == "p1_planet_earthlike_mv")

    xml_map = {
        'IceColScale': 'polarstr',
        'col_water': 'color_water',
        'col_atmo': 'color_atmo',
        'color_heightstr': 'color_heightStr',
        'color_climatestr': 'color_climateStr',
    }

    sequence = [
        ('prop', 'AnisoX'),
        ('prop', 'AnisoY'),
    ]
    if is_pure_mv:
        sequence.append(('prop', 'animate_uv0'))

    sequence.extend([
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
        ('prop', 'IceColScale'),
        ('prop', 'PolarScale'),
        ('prop', 'col_water'),
        ('prop', 'waterlevel'),
    ])

    if is_mvun:
        sequence.extend([
            ('prop', 'is_lava'),
            ('prop', 'lavalevel'),
            ('tex', 'TEX_water_map'),
            ('prop', 'waterStr'),
            ('prop', 'water_tiling'),
            ('prop', 'water_tiling_v'),
        ])

    sequence.extend([
        ('tex', 'TEX_color_height_map'),
        ('prop', 'color_heightstr'),
        ('tex', 'TEX_color_climate_map'),
        ('prop', 'color_climatestr'),
    ])

    if not is_bor:
        sequence.extend([
            ('tex', 'TEX_citymap_map'),
            ('prop', 'citymapStr'),
        ])

    sequence.extend([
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
    ])

    if is_pure_mv:
        sequence.extend([
            ('tex', 'TEX_environment_map'),
            ('prop', 'environmentStr'),
        ])

    sequence.extend([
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
        ('tex', 'TEX_uvoffset_map'),
        ('prop', 'uvoffsetStr'),
        ('prop', 'uvoffset_tiling'),
        ('prop', 'uvoffset_tiling_v'),
        ('prop', 'Blur'),
        ('tex', 'TEX_moisture_map'),
        ('prop', 'moistureStr'),
        ('prop', 'moisture_tiling'),
        ('prop', 'moisture_tiling_v'),
        ('prop', 'Cloudiness'),
        ('tex', 'TEX_cloudmap_map'),
        ('prop', 'cloudmapstr'),
        ('prop', 'CloudsDiffOffsetU'),
        ('prop', 'cloud_speed'),
        ('prop', 'cloud_colorfactor'),
    ])

    return moon_ui.export_sequence_properties(nodes, root_dir, sequence, SHADER_PROPS, SHADER_DEFAULTS, xml_map)
