import bpy
from . import x4_shader_utils as utils
from .p1_planet_gas import _new_math, _link_mix_rgba


def apply_atmo_blend_mode(mat, blend_mode=None):
    if not mat:
        return
    bm = (blend_mode if blend_mode is not None else mat.get("x4_blendmode", "PLANET_ATMOSPHERE") or "PLANET_ATMOSPHERE").strip()
    mat["x4_blendmode"] = bm
    bm_upper = bm.upper()

    is_opaque = (bm_upper == "NONE")
    if is_opaque:
        mat.blend_method = 'OPAQUE'
        if hasattr(mat, 'shadow_method'):
            mat.shadow_method = 'OPAQUE'
        mat.use_backface_culling = True
        if hasattr(mat, 'show_transparent_back'):
            mat.show_transparent_back = False
    else:
        mat.blend_method = 'BLEND'
        if hasattr(mat, 'shadow_method'):
            mat.shadow_method = 'NONE'
        mat.use_backface_culling = False
        if hasattr(mat, 'show_transparent_back'):
            mat.show_transparent_back = True

    if getattr(mat, "use_nodes", False) and mat.node_tree:
        op_node = mat.node_tree.nodes.get("Is_Opaque_Mode_Value")
        if op_node and hasattr(op_node, "outputs") and op_node.outputs:
            op_node.outputs[0].default_value = 1.0 if is_opaque else 0.0


def build_shader(mat, props, root_path, blend_mode="PLANET_ATMOSPHERE", unpack_gz=False, keep_unpacked=True, **kwargs):
    mat.use_nodes = True
    mat["x4_shader"] = "p1_planet_atmosphere_scattering"
    eff_blend = blend_mode if blend_mode else mat.get("x4_blendmode", "PLANET_ATMOSPHERE")
    if not eff_blend:
        eff_blend = "PLANET_ATMOSPHERE"
    mat["x4_blendmode"] = eff_blend

    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    mat.node_tree.animation_data_clear()
    nodes.clear()

    def xf(names, default=0.0):
        return utils.get_float(props, names, default)

    def xc(names, default=(1.0, 1.0, 1.0, 1.0)):
        return utils.get_color(props, names, default)

    val_wave_r = nodes.new('ShaderNodeValue'); val_wave_r.name = "wavelength_red_Value"; val_wave_r.outputs[0].default_value = xf('wavelength_red', 0.65)
    val_wave_g = nodes.new('ShaderNodeValue'); val_wave_g.name = "wavelength_green_Value"; val_wave_g.outputs[0].default_value = xf('wavelength_green', 0.57)
    val_wave_b = nodes.new('ShaderNodeValue'); val_wave_b.name = "wavelength_blue_Value"; val_wave_b.outputs[0].default_value = xf('wavelength_blue', 0.475)

    atmo_rgba = xc(['color_atmo', 'color_Atmo'], (1.0, 1.0, 1.0, 1.0))
    col_atmo = nodes.new('ShaderNodeRGB'); col_atmo.name = "ColorAtmo_RGB"; col_atmo.outputs[0].default_value = atmo_rgba
    val_atmo_a = nodes.new('ShaderNodeValue'); val_atmo_a.name = "ColorAtmo_Alpha_Value"; val_atmo_a.outputs[0].default_value = atmo_rgba[3]

    val_outer_rad = nodes.new('ShaderNodeValue'); val_outer_rad.name = "fOuterRadius_Value"; val_outer_rad.outputs[0].default_value = xf('fouterradius', 1025.0)
    val_inner_rad = nodes.new('ShaderNodeValue'); val_inner_rad.name = "fInnerRadius_Value"; val_inner_rad.outputs[0].default_value = xf('finnerradius', 1000.0)
    val_density = nodes.new('ShaderNodeValue'); val_density.name = "fDensity_Value"; val_density.outputs[0].default_value = xf('fdensity', 1.0)
    val_esun = nodes.new('ShaderNodeValue'); val_esun.name = "m_ESun_Value"; val_esun.outputs[0].default_value = xf('m_esun', 4.0)
    val_kr = nodes.new('ShaderNodeValue'); val_kr.name = "m_Kr_Value"; val_kr.outputs[0].default_value = xf('m_kr', 0.0025)
    val_km = nodes.new('ShaderNodeValue'); val_km.name = "m_Km_Value"; val_km.outputs[0].default_value = xf('m_km', 0.0010)
    val_scale_depth = nodes.new('ShaderNodeValue'); val_scale_depth.name = "fScaleDepth_Value"; val_scale_depth.outputs[0].default_value = xf('fscaledepth', 0.25)
    val_g = nodes.new('ShaderNodeValue'); val_g.name = "g_Value"; val_g.outputs[0].default_value = xf('g', -0.480)
    val_opaque_mode = nodes.new('ShaderNodeValue'); val_opaque_mode.name = "Is_Opaque_Mode_Value"; val_opaque_mode.outputs[0].default_value = 1.0 if eff_blend.upper() == "NONE" else 0.0

    ui_nodes = [
        val_wave_r, val_wave_g, val_wave_b, col_atmo, val_atmo_a,
        val_outer_rad, val_inner_rad, val_density, val_esun,
        val_kr, val_km, val_scale_depth, val_g, val_opaque_mode,
    ]
    for i, n in enumerate(ui_nodes):
        n.location = (-1200, 800 - i * 50)

    sundir_grp = utils.create_planet_sundir_probe(nodes, links, mat, location=(-720, 320))

    sky_grp = nodes.new('ShaderNodeGroup')
    sky_grp.node_tree = utils.get_or_create_planet_sky_atmo_group()
    sky_grp.name = "X4_SkyAtmo_Scattering"
    sky_grp.location = (-400, 320)
    links.new(sundir_grp.outputs['SunDir'], sky_grp.inputs['SunDir'])
    links.new(val_wave_r.outputs[0], sky_grp.inputs['WavelengthR'])
    links.new(val_wave_g.outputs[0], sky_grp.inputs['WavelengthG'])
    links.new(val_wave_b.outputs[0], sky_grp.inputs['WavelengthB'])
    links.new(val_inner_rad.outputs[0], sky_grp.inputs['InnerRadius'])
    links.new(val_outer_rad.outputs[0], sky_grp.inputs['OuterRadius'])
    links.new(val_scale_depth.outputs[0], sky_grp.inputs['ScaleDepth'])
    links.new(val_kr.outputs[0], sky_grp.inputs['Kr'])
    links.new(val_km.outputs[0], sky_grp.inputs['Km'])
    links.new(val_esun.outputs[0], sky_grp.inputs['ESun'])
    links.new(val_density.outputs[0], sky_grp.inputs['Density'])
    links.new(col_atmo.outputs[0], sky_grp.inputs['ColorAtmo'])

    node_trans = nodes.new('ShaderNodeBsdfTransparent'); node_trans.location = (-40, 420)
    emis_shell = nodes.new('ShaderNodeEmission'); emis_shell.location = (-40, 260)
    links.new(sky_grp.outputs['ShellColor'], emis_shell.inputs['Color'])
    emis_shell.inputs['Strength'].default_value = 1.0

    add_shell = nodes.new('ShaderNodeAddShader'); add_shell.location = (180, 340)
    links.new(node_trans.outputs['BSDF'], add_shell.inputs[0])
    links.new(emis_shell.outputs['Emission'], add_shell.inputs[1])

    emis_opaque = nodes.new('ShaderNodeEmission'); emis_opaque.location = (180, 120)
    links.new(sky_grp.outputs['OpaqueColor'], emis_opaque.inputs['Color'])
    emis_opaque.inputs['Strength'].default_value = 1.0

    mix_mode = nodes.new('ShaderNodeMixShader'); mix_mode.location = (420, 260)
    links.new(val_opaque_mode.outputs[0], mix_mode.inputs['Fac'])
    links.new(add_shell.outputs['Shader'], mix_mode.inputs[1])
    links.new(emis_opaque.outputs['Emission'], mix_mode.inputs[2])

    node_out = nodes.new('ShaderNodeOutputMaterial'); node_out.location = (660, 260)
    links.new(mix_mode.outputs['Shader'], node_out.inputs['Surface'])

    apply_atmo_blend_mode(mat, eff_blend)
    return mat
