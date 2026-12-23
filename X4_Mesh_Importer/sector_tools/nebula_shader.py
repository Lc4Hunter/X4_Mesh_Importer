import bpy
from . import region_visualizer


def _get_or_create_region_material(obj):
    mat_name = f"X4SC_Region_{obj.name}"
    mat = obj.data.materials[0] if (obj.data.materials and obj.data.materials[0]) else None
    if mat is None or mat.users > 1 or not mat.name.startswith("X4SC_Region_"):
        existing = bpy.data.materials.get(mat_name)
        if existing is not None and existing.users == 0:
            mat = existing
        else:
            mat = bpy.data.materials.new(mat_name)
        mat.use_nodes = True

    if not obj.data.materials:
        obj.data.materials.append(mat)
    else:
        obj.data.materials[0] = mat
    return mat


def get_or_create_guide_material(obj):
    sp = obj.x4sc_spline
    mat_name = f"X4SC_Guide_{obj.name}"
    mat = bpy.data.materials.get(mat_name)
    if mat is None:
        mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    mat.blend_method = 'BLEND'
    mat.shadow_method = 'NONE'
    mat.use_backface_culling = False
    if hasattr(mat, "show_transparent_back"):
        mat.show_transparent_back = True

    if sp.invert_boundary:
        rgb = (1.0, 0.28, 0.22)
        strength = 0.55
    elif sp.region_kind == 'HAZARD':
        rgb = (1.0, 0.42, 0.14)
        strength = 0.45
    elif sp.region_kind == 'ASTEROIDS' and not (sp.include_nebula or sp.include_volumetric):
        c = sp.nebula_color
        rgb = (min(1.0, max(c[0], 0.65)), min(1.0, max(c[1], 0.48)), min(1.0, max(c[2], 0.28)))
        strength = 0.35
    else:
        c = sp.nebula_color
        rgb = (
            min(1.0, c[0] * 0.80 + 0.16),
            min(1.0, c[1] * 0.80 + 0.16),
            min(1.0, c[2] * 0.80 + 0.18),
        )
        strength = 0.16

    mat.diffuse_color = (rgb[0], rgb[1], rgb[2], 0.78)

    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new('ShaderNodeOutputMaterial')
    out.location = (420, 0)
    transp = nodes.new('ShaderNodeBsdfTransparent')
    transp.location = (40, 80)
    emit = nodes.new('ShaderNodeEmission')
    emit.location = (40, -60)
    emit.inputs['Color'].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
    emit.inputs['Strength'].default_value = strength

    add_sh = nodes.new('ShaderNodeAddShader')
    add_sh.location = (240, 0)
    links.new(transp.outputs['BSDF'], add_sh.inputs[0])
    links.new(emit.outputs['Emission'], add_sh.inputs[1])
    links.new(add_sh.outputs['Shader'], out.inputs['Surface'])
    return mat


def _region_characteristic_extent(sp):
    if sp.boundary_shape == 'SPLINETUBE':
        return float(sp.tube_radius)
    if sp.boundary_shape == 'CYLINDER':
        return float(sp.volume_radius)
    if sp.boundary_shape == 'SPHERE':
        return float(sp.volume_radius)
    return max(float(sp.volume_box_size[0]), float(sp.volume_box_size[1])) * 0.5


def apply_region_preview_shader(obj):
    if obj is None or obj.data is None or not hasattr(obj, "x4sc_spline"):
        return None

    sp = obj.x4sc_spline
    scene = getattr(bpy.context, "scene", None)
    quality = getattr(scene.x4sc_props, "region_preview_quality", "BALANCED") if (scene and hasattr(scene, "x4sc_props")) else "BALANCED"

    mat = _get_or_create_region_material(obj)
    mat.use_nodes = True
    mat.blend_method = 'BLEND'
    mat.shadow_method = 'NONE'
    mat.use_backface_culling = False
    if hasattr(mat, "show_transparent_back"):
        mat.show_transparent_back = True

    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new('ShaderNodeOutputMaterial')
    out.location = (1180, 0)
    transp = nodes.new('ShaderNodeBsdfTransparent')
    transp.location = (780, 110)
    emit = nodes.new('ShaderNodeEmission')
    emit.location = (780, -50)
    add_sh = nodes.new('ShaderNodeAddShader')
    add_sh.location = (980, 20)

    extent_m = _region_characteristic_extent(sp)
    is_giant_ambient = (sp.boundary_shape != 'SPLINETUBE') and (extent_m >= 165000.0)

    c = sp.nebula_color
    if sp.invert_boundary:
        base_rgb = (1.0, 0.24, 0.18)
        shell_gain = 0.11
        noise_scale_m = max(3000.0, sp.noisescale * 0.7)
        detail = 1.5
        min_v, max_v = 0.18, 0.82
        obj.color = (1.0, 0.24, 0.18, 0.22)
        obj.show_wire = (obj.type == 'MESH')
    elif sp.region_kind == 'ASTEROIDS' and not (sp.include_nebula or sp.include_volumetric):
        base_rgb = (max(c[0], 0.55), max(c[1] * 0.85, 0.40), max(c[2], 0.24))
        shell_gain = 0.045
        noise_scale_m = max(1200.0, sp.noisescale)
        detail = 2.2
        min_v = max(0.0, min(0.88, sp.minnoisevalue))
        max_v = max(min_v + 0.06, sp.maxnoisevalue)
        obj.color = (base_rgb[0], base_rgb[1], base_rgb[2], 0.10)
        obj.show_wire = (obj.type == 'MESH' and quality == 'WIRE_ONLY')
    elif sp.region_kind == 'HAZARD':
        base_rgb = (max(c[0], 0.95), min(0.45, max(c[1], 0.22)), min(0.35, max(c[2], 0.10)))
        shell_gain = 0.13
        noise_scale_m = max(2500.0, sp.noisescale * 0.85)
        detail = 2.6
        min_v = max(0.0, min(0.82, sp.minnoisevalue))
        max_v = max(min_v + 0.10, sp.maxnoisevalue)
        obj.color = (base_rgb[0], base_rgb[1], base_rgb[2], 0.12)
        obj.show_wire = False
    else:
        base_rgb = (max(0.06, c[0]), max(0.06, c[1]), max(0.06, c[2]))
        dens_hint = max(
            sp.local_density * 0.8,
            sp.uniform_density * 0.35,
            sp.volumetric_density * 2.5 * max(0.25, min(2.5, sp.volumetric_multiplier)),
            0.12,
        )
        shell_gain = max(0.052, min(0.125, 0.058 + dens_hint * 0.085))
        if is_giant_ambient:
            shell_gain *= 0.28
        elif quality == 'PERFORMANCE':
            shell_gain *= 1.25
        elif quality == 'HIGH':
            shell_gain *= 0.82
        noise_scale_m = max(
            2500.0,
            float(sp.volumetric_size) * 0.55 if (sp.include_volumetric and sp.volumetric_size > 2000.0) else float(sp.noisescale),
        )
        detail = 2.0 if quality == 'PERFORMANCE' else 2.8
        min_v = max(0.0, min(0.80, sp.minnoisevalue))
        max_v = max(min_v + 0.12, sp.maxnoisevalue)
        obj.color = (base_rgb[0], base_rgb[1], base_rgb[2], 0.08)
        obj.show_wire = False

    mat.diffuse_color = (base_rgb[0], base_rgb[1], base_rgb[2], 0.055 if not sp.invert_boundary else 0.14)
    obj.display_type = 'WIRE' if (quality == 'WIRE_ONLY' and obj.type == 'MESH') else 'TEXTURED'

    geom = nodes.new('ShaderNodeNewGeometry')
    geom.location = (-1180, 160)
    tex_coord = nodes.new('ShaderNodeTexCoord')
    tex_coord.location = (-1180, -140)

    seed_f = float(int(sp.seed) % 9973)
    v_off = nodes.new('ShaderNodeVectorMath')
    v_off.operation = 'ADD'
    v_off.location = (-940, 220)
    v_off.inputs[1].default_value = (
        (seed_f * 13.37) % 1000.0,
        (seed_f * 7.91) % 1000.0,
        (seed_f * 3.17) % 1000.0,
    )
    links.new(geom.outputs['Position'], v_off.inputs[0])

    n_macro = nodes.new('ShaderNodeTexNoise')
    n_macro.noise_dimensions = '3D'
    n_macro.location = (-720, 260)
    n_macro.inputs['Scale'].default_value = 1.15 / noise_scale_m
    n_macro.inputs['Detail'].default_value = detail
    n_macro.inputs['Roughness'].default_value = 0.56
    n_macro.inputs['Distortion'].default_value = 0.32 if not sp.invert_boundary else 0.0
    links.new(v_off.outputs['Vector'], n_macro.inputs['Vector'])

    if quality != 'PERFORMANCE' and not sp.invert_boundary:
        n_wisp = nodes.new('ShaderNodeTexNoise')
        n_wisp.noise_dimensions = '3D'
        n_wisp.location = (-720, 20)
        n_wisp.inputs['Scale'].default_value = 2.95 / noise_scale_m
        n_wisp.inputs['Detail'].default_value = 2.0
        n_wisp.inputs['Roughness'].default_value = 0.62
        n_wisp.inputs['Distortion'].default_value = 0.15
        links.new(v_off.outputs['Vector'], n_wisp.inputs['Vector'])

        mix_fbm = nodes.new('ShaderNodeMath')
        mix_fbm.operation = 'MULTIPLY_ADD'
        mix_fbm.location = (-480, 180)
        mix_fbm.inputs[1].default_value = 0.68
        links.new(n_macro.outputs['Fac'], mix_fbm.inputs[0])

        wisp_scaled = nodes.new('ShaderNodeMath')
        wisp_scaled.operation = 'MULTIPLY'
        wisp_scaled.location = (-660, -140)
        wisp_scaled.inputs[1].default_value = 0.32
        links.new(n_wisp.outputs['Fac'], wisp_scaled.inputs[0])
        links.new(wisp_scaled.outputs['Value'], mix_fbm.inputs[2])
        fbm_out = mix_fbm.outputs['Value']
    else:
        fbm_out = n_macro.outputs['Fac']

    map_noise = nodes.new('ShaderNodeMapRange')
    map_noise.interpolation_type = 'SMOOTHSTEP'
    map_noise.clamp = True
    map_noise.location = (-260, 180)
    map_noise.inputs['From Min'].default_value = max(0.22, min_v * 0.50 + 0.26)
    map_noise.inputs['From Max'].default_value = min(0.88, max_v * 0.45 + 0.36)
    map_noise.inputs['To Min'].default_value = 0.06 if sp.invert_boundary else 0.0
    map_noise.inputs['To Max'].default_value = 1.0
    links.new(fbm_out, map_noise.inputs['Value'])

    lat_steps, rad_steps = region_visualizer.get_falloff_steps(sp)

    attr_lat = nodes.new('ShaderNodeAttribute')
    attr_lat.attribute_name = "x4_lat"
    attr_lat.location = (-720, -260)

    lat_curve = nodes.new('ShaderNodeFloatCurve')
    lat_curve.location = (-460, -260)
    region_visualizer.populate_float_curve(lat_curve.mapping, lat_steps)
    links.new(attr_lat.outputs['Fac'], lat_curve.inputs['Value'])

    attr_rad = nodes.new('ShaderNodeAttribute')
    attr_rad.attribute_name = "x4_rad"
    attr_rad.location = (-720, -500)

    rad_curve = nodes.new('ShaderNodeFloatCurve')
    rad_curve.location = (-460, -500)
    region_visualizer.populate_float_curve(rad_curve.mapping, rad_steps)
    links.new(attr_rad.outputs['Fac'], rad_curve.inputs['Value'])

    inv_rad = nodes.new('ShaderNodeMath')
    inv_rad.operation = 'SUBTRACT'
    inv_rad.use_clamp = True
    inv_rad.location = (-180, -480)
    inv_rad.inputs[0].default_value = 1.08
    links.new(attr_rad.outputs['Fac'], inv_rad.inputs[1])

    rad_combined = nodes.new('ShaderNodeMath')
    rad_combined.operation = 'MULTIPLY'
    rad_combined.use_clamp = True
    rad_combined.location = (0, -420)
    links.new(rad_curve.outputs['Value'], rad_combined.inputs[0])
    links.new(inv_rad.outputs['Value'], rad_combined.inputs[1])

    falloff_prod = nodes.new('ShaderNodeMath')
    falloff_prod.operation = 'MULTIPLY'
    falloff_prod.use_clamp = True
    falloff_prod.location = (180, -320)
    links.new(lat_curve.outputs['Value'], falloff_prod.inputs[0])
    links.new(rad_combined.outputs['Value'], falloff_prod.inputs[1])

    dot_ni = nodes.new('ShaderNodeVectorMath')
    dot_ni.operation = 'DOT_PRODUCT'
    dot_ni.location = (-460, -760)
    links.new(geom.outputs['Normal'], dot_ni.inputs[0])
    links.new(geom.outputs['Incoming'], dot_ni.inputs[1])

    abs_ni = nodes.new('ShaderNodeMath')
    abs_ni.operation = 'ABSOLUTE'
    abs_ni.use_clamp = True
    abs_ni.location = (-260, -760)
    links.new(dot_ni.outputs['Value'], abs_ni.inputs[0])

    grazing_pow = nodes.new('ShaderNodeMath')
    grazing_pow.operation = 'POWER'
    grazing_pow.use_clamp = True
    grazing_pow.location = (-60, -760)
    grazing_pow.inputs[1].default_value = 0.75 if sp.invert_boundary else 1.40
    links.new(abs_ni.outputs['Value'], grazing_pow.inputs[0])

    bf_mul = nodes.new('ShaderNodeMath')
    bf_mul.operation = 'MULTIPLY_ADD'
    bf_mul.location = (140, -760)
    bf_mul.inputs[1].default_value = -0.45
    bf_mul.inputs[2].default_value = 1.0
    links.new(geom.outputs['Backfacing'], bf_mul.inputs[0])

    view_weight = nodes.new('ShaderNodeMath')
    view_weight.operation = 'MULTIPLY'
    view_weight.use_clamp = True
    view_weight.location = (320, -620)
    links.new(grazing_pow.outputs['Value'], view_weight.inputs[0])
    links.new(bf_mul.outputs['Value'], view_weight.inputs[1])

    deep_col = (
        base_rgb[0] * 0.52,
        base_rgb[1] * 0.54,
        base_rgb[2] * 0.62,
        1.0,
    )
    core_col = (
        min(1.0, base_rgb[0] * 1.18 + 0.12),
        min(1.0, base_rgb[1] * 1.16 + 0.12),
        min(1.0, base_rgb[2] * 1.18 + 0.14),
        1.0,
    )
    col_ramp = nodes.new('ShaderNodeValToRGB')
    col_ramp.location = (140, 220)
    col_ramp.color_ramp.elements[0].position = 0.18
    col_ramp.color_ramp.elements[0].color = deep_col
    col_ramp.color_ramp.elements[1].position = 0.82
    col_ramp.color_ramp.elements[1].color = core_col

    core_mix_val = nodes.new('ShaderNodeMath')
    core_mix_val.operation = 'MULTIPLY'
    core_mix_val.use_clamp = True
    core_mix_val.location = (-60, 180)
    links.new(map_noise.outputs['Result'], core_mix_val.inputs[0])
    links.new(inv_rad.outputs['Value'], core_mix_val.inputs[1])
    links.new(core_mix_val.outputs['Value'], col_ramp.inputs['Fac'])

    dens_a = nodes.new('ShaderNodeMath')
    dens_a.operation = 'MULTIPLY'
    dens_a.use_clamp = True
    dens_a.location = (380, -80)
    links.new(map_noise.outputs['Result'], dens_a.inputs[0])
    links.new(falloff_prod.outputs['Value'], dens_a.inputs[1])

    dens_b = nodes.new('ShaderNodeMath')
    dens_b.operation = 'MULTIPLY'
    dens_b.use_clamp = True
    dens_b.location = (540, -140)
    links.new(dens_a.outputs['Value'], dens_b.inputs[0])
    links.new(view_weight.outputs['Value'], dens_b.inputs[1])

    final_str = nodes.new('ShaderNodeMath')
    final_str.operation = 'MULTIPLY'
    final_str.location = (640, -260)
    final_str.inputs[1].default_value = shell_gain
    links.new(dens_b.outputs['Value'], final_str.inputs[0])

    links.new(col_ramp.outputs['Color'], emit.inputs['Color'])
    links.new(final_str.outputs['Value'], emit.inputs['Strength'])
    links.new(transp.outputs['BSDF'], add_sh.inputs[0])
    links.new(emit.outputs['Emission'], add_sh.inputs[1])
    links.new(add_sh.outputs['Shader'], out.inputs['Surface'])

    region_visualizer.sync_region_geometry_nodes(obj)
    return mat


def get_or_create_nebula_puff_material(obj):
    if obj is None or not hasattr(obj, "x4sc_spline"):
        return None

    sp = obj.x4sc_spline
    mat_name = f"X4SC_CloudPuff_{obj.name}"
    mat = bpy.data.materials.get(mat_name)
    if mat is None:
        mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    mat.blend_method = 'BLEND'
    mat.shadow_method = 'NONE'
    mat.use_backface_culling = True
    if hasattr(mat, "show_transparent_back"):
        mat.show_transparent_back = True

    c = sp.nebula_color
    if sp.region_kind == 'HAZARD':
        base_rgb = (max(c[0], 0.95), min(0.42, max(c[1], 0.20)), min(0.32, max(c[2], 0.08)))
    else:
        base_rgb = (max(0.06, c[0]), max(0.06, c[1]), max(0.06, c[2]))

    deep_col = (base_rgb[0] * 0.55, base_rgb[1] * 0.58, base_rgb[2] * 0.66, 1.0)
    glow_col = (
        min(1.0, base_rgb[0] * 1.20 + 0.12),
        min(1.0, base_rgb[1] * 1.18 + 0.12),
        min(1.0, base_rgb[2] * 1.20 + 0.14),
        1.0,
    )
    mat.diffuse_color = (base_rgb[0], base_rgb[1], base_rgb[2], 0.04)

    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new('ShaderNodeOutputMaterial')
    out.location = (760, 0)
    transp = nodes.new('ShaderNodeBsdfTransparent')
    transp.location = (380, 100)
    emit = nodes.new('ShaderNodeEmission')
    emit.location = (380, -40)
    add_sh = nodes.new('ShaderNodeAddShader')
    add_sh.location = (580, 0)

    geom = nodes.new('ShaderNodeNewGeometry')
    geom.location = (-680, 120)

    warp_m = max(2500.0, min(55000.0, float(sp.volumetric_size) * 0.50 if sp.volumetric_size > 1000.0 else float(sp.noisescale)))
    seed_f = float(int(sp.seed) % 9973)

    v_off = nodes.new('ShaderNodeVectorMath')
    v_off.operation = 'ADD'
    v_off.location = (-480, 120)
    v_off.inputs[1].default_value = (
        (seed_f * 13.37) % 1000.0,
        (seed_f * 7.91) % 1000.0,
        (seed_f * 3.17) % 1000.0,
    )
    links.new(geom.outputs['Position'], v_off.inputs[0])

    fbm = nodes.new('ShaderNodeTexNoise')
    fbm.noise_dimensions = '3D'
    fbm.location = (-280, 120)
    fbm.inputs['Scale'].default_value = 1.65 / warp_m
    fbm.inputs['Detail'].default_value = 2.4
    fbm.inputs['Roughness'].default_value = 0.58
    fbm.inputs['Distortion'].default_value = 0.28
    links.new(v_off.outputs['Vector'], fbm.inputs['Vector'])

    col_ramp = nodes.new('ShaderNodeValToRGB')
    col_ramp.location = (-20, 200)
    col_ramp.color_ramp.elements[0].position = 0.32
    col_ramp.color_ramp.elements[0].color = deep_col
    col_ramp.color_ramp.elements[1].position = 0.76
    col_ramp.color_ramp.elements[1].color = glow_col

    map_d = nodes.new('ShaderNodeMapRange')
    map_d.interpolation_type = 'SMOOTHSTEP'
    map_d.clamp = True
    map_d.location = (-20, -20)
    map_d.inputs['From Min'].default_value = 0.34
    map_d.inputs['From Max'].default_value = 0.76
    map_d.inputs['To Min'].default_value = 0.0
    map_d.inputs['To Max'].default_value = 1.0

    dot_ni = nodes.new('ShaderNodeVectorMath')
    dot_ni.operation = 'DOT_PRODUCT'
    dot_ni.location = (-440, -200)
    links.new(geom.outputs['Normal'], dot_ni.inputs[0])
    links.new(geom.outputs['Incoming'], dot_ni.inputs[1])

    abs_ni = nodes.new('ShaderNodeMath')
    abs_ni.operation = 'ABSOLUTE'
    abs_ni.use_clamp = True
    abs_ni.location = (-240, -200)
    links.new(dot_ni.outputs['Value'], abs_ni.inputs[0])

    edge_pow = nodes.new('ShaderNodeMath')
    edge_pow.operation = 'POWER'
    edge_pow.use_clamp = True
    edge_pow.location = (-40, -200)
    edge_pow.inputs[1].default_value = 2.6
    links.new(abs_ni.outputs['Value'], edge_pow.inputs[0])

    mul_a = nodes.new('ShaderNodeMath')
    mul_a.operation = 'MULTIPLY'
    mul_a.use_clamp = True
    mul_a.location = (160, -80)

    puff_gain = max(0.030, min(0.075, 0.036 + sp.local_density * 0.018 + sp.volumetric_density * 0.04))
    scale_a = nodes.new('ShaderNodeMath')
    scale_a.operation = 'MULTIPLY'
    scale_a.location = (260, -160)
    scale_a.inputs[1].default_value = puff_gain

    links.new(fbm.outputs['Fac'], col_ramp.inputs['Fac'])
    links.new(fbm.outputs['Fac'], map_d.inputs['Value'])
    links.new(col_ramp.outputs['Color'], emit.inputs['Color'])
    links.new(map_d.outputs['Result'], mul_a.inputs[0])
    links.new(edge_pow.outputs['Value'], mul_a.inputs[1])
    links.new(mul_a.outputs['Value'], scale_a.inputs[0])
    links.new(scale_a.outputs['Value'], emit.inputs['Strength'])

    links.new(transp.outputs['BSDF'], add_sh.inputs[0])
    links.new(emit.outputs['Emission'], add_sh.inputs[1])
    links.new(add_sh.outputs['Shader'], out.inputs['Surface'])
    return mat


def refresh_all_scene_regions(scene=None):
    target_objs = (scene.objects if scene is not None else bpy.data.objects)
    count = 0
    for obj in target_objs:
        if obj.type in ('CURVE', 'MESH') and hasattr(obj, "x4sc_spline") and obj.x4sc_spline.is_x4_spline:
            apply_region_preview_shader(obj)
            count += 1
    return count

