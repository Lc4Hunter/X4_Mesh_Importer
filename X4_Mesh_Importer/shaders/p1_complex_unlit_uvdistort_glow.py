import bpy
from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=True, keep_unpacked=False, **kwargs):
    props = utils.normalize_props(props)
    mat.use_nodes = True
    mat["x4_shader"] = "p1_complex_unlit_uvdistort_glow"

    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    if mat.node_tree.animation_data:
        mat.node_tree.animation_data_clear()

    utils.setup_blend_mode(mat, blend_mode or "ADDITIVE", default_opaque=False)
    mat.use_backface_culling = False
    if "ADDITIVE" in (blend_mode or "ADDITIVE").upper():
        mat.blend_method = 'BLEND'
        mat.shadow_method = 'CLIP'

    diff1_rel = utils.get_prop(props, ["diffuse_map", "diffuse1_map"], r"assets\textures\fx\fx_p2_thruster_01_diff")
    diff2_rel = utils.get_prop(props, ["diffuse2_map"], r"assets\textures\fx\fx_p2_thruster_02_diff")
    warp_rel = utils.get_prop(props, ["uvoffset_map"], r"assets\textures\fx\fx_p2_warp_01_normal")

    uv_til_u, uv_til_v = utils.get_tiling(props, "uvoffset", 1.0, 0.5)
    uv_scale_val = max(uv_til_u, uv_til_v) * 2.0 if props else 2.0
    distort_raw = utils.get_float(props, ["uvoffsetstr"], 0.25)
    distort_val = distort_raw * 100.0 if distort_raw <= 2.0 else distort_raw

    speed_v = utils.get_float(props, ["uvoffsetspeed_v"], 8.0)
    uv_speed_val = (speed_v / 80.0) if speed_v > 0.0 else 0.1

    emissive_col = utils.get_color(props, ["color_emissive"], (1.0, 1.0, 1.0, 1.0))

    uv1 = nodes.new('ShaderNodeUVMap')
    uv1.uv_map = "uv1"
    uv1.location = (-1460, 260)

    uv2 = nodes.new('ShaderNodeUVMap')
    if utils.mat_has_uv_layer(mat, "uv2"):
        uv2.uv_map = "uv2"
    else:
        uv2.uv_map = "uv1"
    uv2.location = (-1460, -120)

    map_uv1 = nodes.new('ShaderNodeMapping')
    map_uv1.vector_type = 'POINT'
    map_uv1.location = (-1050, 300)
    links.new(uv1.outputs['UV'], map_uv1.inputs['Vector'])

    map_uv2 = nodes.new('ShaderNodeMapping')
    map_uv2.vector_type = 'POINT'
    map_uv2.location = (-1050, -80)
    links.new(uv2.outputs['UV'], map_uv2.inputs['Vector'])

    val_frame = nodes.new('ShaderNodeValue')
    val_frame.name = "X4_Thruster_Frame"
    val_frame.outputs[0].default_value = 1.0
    val_frame.location = (-1600, 30)
    try:
        fcurve = val_frame.outputs[0].driver_add("default_value")
        fcurve.driver.type = 'SCRIPTED'
        fcurve.driver.expression = "frame"
    except Exception:
        pass

    val_speed = nodes.new('ShaderNodeValue')
    val_speed.label = "uv_speed"
    val_speed.outputs[0].default_value = uv_speed_val
    val_speed.location = (-1600, -90)

    sub_frame = nodes.new('ShaderNodeMath')
    sub_frame.operation = 'SUBTRACT'
    sub_frame.inputs[0].default_value = 1.0
    sub_frame.location = (-1380, 90)
    links.new(val_frame.outputs[0], sub_frame.inputs[1])

    mul_scroll = nodes.new('ShaderNodeMath')
    mul_scroll.operation = 'MULTIPLY'
    mul_scroll.location = (-1160, 10)
    links.new(sub_frame.outputs[0], mul_scroll.inputs[0])
    links.new(val_speed.outputs[0], mul_scroll.inputs[1])

    comb_scroll = nodes.new('ShaderNodeCombineXYZ')
    comb_scroll.location = (-840, 10)
    links.new(mul_scroll.outputs[0], comb_scroll.inputs['X'])
    links.new(mul_scroll.outputs[0], comb_scroll.inputs['Y'])

    val_uvscale = nodes.new('ShaderNodeValue')
    val_uvscale.label = "uvscale"
    val_uvscale.outputs[0].default_value = uv_scale_val
    val_uvscale.location = (-1000, -150)

    map_warp = nodes.new('ShaderNodeMapping')
    map_warp.vector_type = 'POINT'
    map_warp.location = (-600, 30)
    links.new(map_uv1.outputs['Vector'], map_warp.inputs['Vector'])
    links.new(comb_scroll.outputs['Vector'], map_warp.inputs['Location'])
    links.new(val_uvscale.outputs[0], map_warp.inputs['Scale'])

    img_warp = utils.resolve_texture_image(warp_rel, root_path, is_data=True, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked)
    tex_warp = nodes.new('ShaderNodeTexImage')
    tex_warp.interpolation = 'Linear'
    tex_warp.extension = 'REPEAT'
    tex_warp.location = (-320, 110)
    if img_warp is not None:
        tex_warp.image = img_warp
    links.new(map_warp.outputs['Vector'], tex_warp.inputs['Vector'])

    sub_half = nodes.new('ShaderNodeMath')
    sub_half.operation = 'SUBTRACT'
    sub_half.inputs[0].default_value = 0.5
    sub_half.location = (0, 170)
    links.new(tex_warp.outputs['Color'], sub_half.inputs[1])

    val_dist_str = nodes.new('ShaderNodeValue')
    val_dist_str.label = "distortionstr"
    val_dist_str.outputs[0].default_value = distort_val
    val_dist_str.location = (-360, -270)

    mul_dist_001 = nodes.new('ShaderNodeMath')
    mul_dist_001.operation = 'MULTIPLY'
    mul_dist_001.inputs[1].default_value = 0.01
    mul_dist_001.location = (-160, -190)
    links.new(val_dist_str.outputs[0], mul_dist_001.inputs[0])

    mul_dist = nodes.new('ShaderNodeMath')
    mul_dist.operation = 'MULTIPLY'
    mul_dist.location = (200, 70)
    links.new(sub_half.outputs[0], mul_dist.inputs[0])
    links.new(mul_dist_001.outputs[0], mul_dist.inputs[1])

    comb_dist = nodes.new('ShaderNodeCombineXYZ')
    comb_dist.location = (380, 70)
    links.new(mul_dist.outputs[0], comb_dist.inputs['X'])
    links.new(mul_dist.outputs[0], comb_dist.inputs['Y'])

    vadd_uv1 = nodes.new('ShaderNodeVectorMath')
    vadd_uv1.operation = 'ADD'
    vadd_uv1.location = (560, 50)
    links.new(comb_dist.outputs['Vector'], vadd_uv1.inputs[0])
    links.new(map_uv1.outputs['Vector'], vadd_uv1.inputs[1])

    vadd_uv2 = nodes.new('ShaderNodeVectorMath')
    vadd_uv2.operation = 'ADD'
    vadd_uv2.location = (480, -200)
    links.new(map_uv2.outputs['Vector'], vadd_uv2.inputs[0])
    links.new(comb_dist.outputs['Vector'], vadd_uv2.inputs[1])

    img_d1 = utils.resolve_texture_image(diff1_rel, root_path, is_data=False, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked)
    tex_d1 = nodes.new('ShaderNodeTexImage')
    tex_d1.interpolation = 'Linear'
    tex_d1.extension = 'REPEAT'
    tex_d1.location = (-680, 640)
    if img_d1 is not None:
        tex_d1.image = img_d1
    links.new(vadd_uv1.outputs['Vector'], tex_d1.inputs['Vector'])

    img_d2 = utils.resolve_texture_image(diff2_rel, root_path, is_data=False, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked)
    tex_d2 = nodes.new('ShaderNodeTexImage')
    tex_d2.interpolation = 'Linear'
    tex_d2.extension = 'REPEAT'
    tex_d2.location = (-690, 80)
    if img_d2 is not None:
        tex_d2.image = img_d2
    links.new(vadd_uv2.outputs['Vector'], tex_d2.inputs['Vector'])

    ramp = nodes.new('ShaderNodeValToRGB')
    ramp.location = (-300, 640)
    cr = ramp.color_ramp
    cr.color_mode = 'RGB'
    cr.interpolation = 'LINEAR'
    cr.elements[0].position = 0.0
    cr.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    cr.elements[1].position = 1.0
    cr.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    mid = cr.elements.new(0.6591)
    mid.color = (0.2482, 0.2482, 0.2482, 1.0)
    links.new(tex_d1.outputs['Color'], ramp.inputs['Fac'])

    vcol = nodes.new('ShaderNodeVertexColor')
    vcol.layer_name = "col"
    vcol.location = (-760, 930)
    col_sock = vcol.outputs['Color']

    if any(abs(emissive_col[i] - 1.0) > 1e-4 for i in range(3)):
        m_em_col = nodes.new('ShaderNodeMix')
        m_em_col.data_type = 'RGBA'
        m_em_col.blend_type = 'MULTIPLY'
        m_em_col.inputs[0].default_value = 1.0
        m_em_col.inputs[7].default_value = (
            utils.srgb_to_linear(emissive_col[0]),
            utils.srgb_to_linear(emissive_col[1]),
            utils.srgb_to_linear(emissive_col[2]),
            1.0,
        )
        m_em_col.location = (-520, 930)
        links.new(col_sock, m_em_col.inputs[6])
        col_sock = m_em_col.outputs[2]

    mul_ramp_vcol = nodes.new('ShaderNodeMath')
    mul_ramp_vcol.operation = 'MULTIPLY'
    mul_ramp_vcol.location = (-20, 700)
    links.new(ramp.outputs['Color'], mul_ramp_vcol.inputs[0])
    links.new(col_sock, mul_ramp_vcol.inputs[1])

    mix_d2 = nodes.new('ShaderNodeMix')
    mix_d2.data_type = 'RGBA'
    mix_d2.blend_type = 'MULTIPLY'
    mix_d2.inputs[0].default_value = 1.0
    mix_d2.location = (230, 410)
    links.new(mul_ramp_vcol.outputs[0], mix_d2.inputs[6])
    if img_d2 is not None:
        links.new(tex_d2.outputs['Color'], mix_d2.inputs[7])
    else:
        mix_d2.inputs[7].default_value = (1.0, 1.0, 1.0, 1.0)

    lw = nodes.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.5
    lw.location = (-260, 60)

    inv_facing = nodes.new('ShaderNodeInvert')
    inv_facing.inputs['Fac'].default_value = 1.0
    inv_facing.location = (80, 160)
    links.new(lw.outputs['Facing'], inv_facing.inputs['Color'])

    mix_fresnel = nodes.new('ShaderNodeMix')
    mix_fresnel.data_type = 'RGBA'
    mix_fresnel.blend_type = 'MULTIPLY'
    mix_fresnel.inputs[0].default_value = 1.0
    mix_fresnel.location = (480, 340)
    links.new(mix_d2.outputs[2], mix_fresnel.inputs[6])
    links.new(inv_facing.outputs['Color'], mix_fresnel.inputs[7])

    mul_strength = nodes.new('ShaderNodeMath')
    mul_strength.operation = 'MULTIPLY'
    mul_strength.inputs[1].default_value = 8.0
    mul_strength.location = (820, 310)
    links.new(mix_fresnel.outputs[2], mul_strength.inputs[0])

    emission = nodes.new('ShaderNodeEmission')
    emission.location = (940, 600)
    links.new(col_sock, emission.inputs['Color'])
    links.new(mul_strength.outputs[0], emission.inputs['Strength'])

    transp = nodes.new('ShaderNodeBsdfTransparent')
    transp.inputs['Color'].default_value = (1.0, 1.0, 1.0, 1.0)
    transp.location = (780, 460)

    add_sh = nodes.new('ShaderNodeAddShader')
    add_sh.location = (1180, 580)
    links.new(emission.outputs['Emission'], add_sh.inputs[0])
    links.new(transp.outputs['BSDF'], add_sh.inputs[1])

    out = nodes.new('ShaderNodeOutputMaterial')
    out.location = (1440, 640)
    links.new(add_sh.outputs['Shader'], out.inputs['Surface'])

    return mat

