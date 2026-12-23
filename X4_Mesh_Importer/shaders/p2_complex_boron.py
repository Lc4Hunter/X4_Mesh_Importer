import math

from . import x4_shader_utils as utils
from . import p2_complex_surface


BORON_GRAZING_HUE_RAD = math.radians(54.0)


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    mat = p2_complex_surface.build_shader(
        mat, props, root_path, blend_mode=blend_mode,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, **kwargs
    )
    mat["x4_shader"] = "p2_complex_boron"

    nodes = mat.node_tree.nodes
    links = mat.node_tree.links

    gamma_nd = nodes.get("Global_Gamma_Tweak")
    if gamma_nd is not None and "Gamma" in gamma_nd.inputs:
        gamma_nd.inputs["Gamma"].default_value = 1.0

    sat_nd = nodes.get("Global_Sat_Tweak")
    if sat_nd is not None and "Saturation" in sat_nd.inputs:
        sat_nd.inputs["Saturation"].default_value = 1.0

    sm_nd = nodes.get("Global_Smooth_Scale")
    if sm_nd is not None and len(sm_nd.inputs) > 1:
        sm_nd.inputs[1].default_value = 1.0

    mt_nd = nodes.get("Global_Metal_Scale")
    if mt_nd is not None and len(mt_nd.inputs) > 1:
        mt_nd.inputs[1].default_value = 1.0

    node_bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
    if not node_bsdf or not node_bsdf.inputs["Base Color"].links:
        return mat

    if "Specular IOR Level" in node_bsdf.inputs:
        node_bsdf.inputs["Specular IOR Level"].default_value = 0.5
    elif "Specular" in node_bsdf.inputs:
        node_bsdf.inputs["Specular"].default_value = 0.5

    base_color_sock = node_bsdf.inputs["Base Color"].links[0].from_socket

    cm_boron = nodes.new("ShaderNodeGroup")
    cm_boron.name = "Boron_Iridescence"
    cm_boron.node_tree = utils._get_or_create_colormatrix_group()
    cm_boron.inputs["Brightness"].default_value = 1.0
    cm_boron.inputs["Saturation"].default_value = 1.0
    cm_boron.inputs["HueRad"].default_value = BORON_GRAZING_HUE_RAD
    cm_boron.location = (2100, 350)
    links.new(base_color_sock, cm_boron.inputs["Color"])

    lw = nodes.new("ShaderNodeLayerWeight")
    lw.name = "Boron_LayerWeight"
    lw.inputs["Blend"].default_value = 0.5
    lw.location = (1900, 550)
    if node_bsdf.inputs["Normal"].links:
        links.new(node_bsdf.inputs["Normal"].links[0].from_socket, lw.inputs["Normal"])

    inv_f = nodes.new("ShaderNodeMath")
    inv_f.operation = "SUBTRACT"
    inv_f.use_clamp = True
    inv_f.inputs[0].default_value = 1.0
    inv_f.location = (2060, 550)
    links.new(lw.outputs["Facing"], inv_f.inputs[1])

    pow_ang = nodes.new("ShaderNodeMath")
    pow_ang.operation = "POWER"
    pow_ang.use_clamp = True
    pow_ang.inputs[1].default_value = 0.6
    pow_ang.location = (2220, 550)
    links.new(inv_f.outputs[0], pow_ang.inputs[0])

    mix_boron = nodes.new("ShaderNodeMix")
    mix_boron.name = "Boron_Iridescence_Mix"
    mix_boron.data_type = "RGBA"
    mix_boron.blend_type = "MIX"
    mix_boron.location = (2380, 300)
    links.new(pow_ang.outputs[0], mix_boron.inputs[0])
    links.new(cm_boron.outputs["Color"], mix_boron.inputs[6])
    links.new(base_color_sock, mix_boron.inputs[7])

    links.new(mix_boron.outputs[2], node_bsdf.inputs["Base Color"])

    has_all_ao = utils.mat_all_meshes_have_vcol_layer(mat, "ao")
    ao_nd = nodes.new("ShaderNodeAmbientOcclusion")
    ao_nd.name = "Boron_AO_Fallback"
    ao_nd.samples = 4
    ao_nd.inputs["Distance"].default_value = 2.2
    ao_nd.location = (2200, 50)
    if node_bsdf.inputs["Normal"].links:
        links.new(node_bsdf.inputs["Normal"].links[0].from_socket, ao_nd.inputs["Normal"])

    pw_ao = nodes.new("ShaderNodeMath")
    pw_ao.operation = "POWER"
    pw_ao.use_clamp = True
    pw_ao.inputs[1].default_value = 2.0
    pw_ao.location = (2380, 50)
    links.new(ao_nd.outputs["AO"], pw_ao.inputs[0])

    m_ao = nodes.new("ShaderNodeMix")
    m_ao.name = "Boron_AO_Fallback_Mul"
    m_ao.data_type = "RGBA"
    m_ao.blend_type = "MULTIPLY"
    m_ao.inputs[0].default_value = 0.0 if has_all_ao else 1.0
    m_ao.location = (2520, 180)
    links.new(mix_boron.outputs[2], m_ao.inputs[6])
    links.new(pw_ao.outputs[0], m_ao.inputs[7])
    links.new(m_ao.outputs[2], node_bsdf.inputs["Base Color"])

    return mat
