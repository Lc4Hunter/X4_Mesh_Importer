from . import p1_complex_unlit
from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    eff_props = dict(props) if props else {}
    if not any(k.lower() == "useralphascale" for k in eff_props):
        eff_props["useralphascale"] = "0.35"

    mat = p1_complex_unlit.build_shader(
        mat, eff_props, root_path, blend_mode=blend_mode or "ADDITIVE",
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, **kwargs
    )
    mat["x4_shader"] = "p1_complex_unlit_forcefield"

    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    emis_node = next((n for n in nodes if n.type == 'EMISSION'), None)
    if emis_node is not None and emis_node.inputs['Color'].links:
        src_sock = emis_node.inputs['Color'].links[0].from_socket
        lw = nodes.new('ShaderNodeLayerWeight')
        lw.inputs['Blend'].default_value = 0.45
        lw.location = (emis_node.location.x - 420, emis_node.location.y - 180)

        add_min = nodes.new('ShaderNodeMath')
        add_min.operation = 'MAXIMUM'
        add_min.inputs[1].default_value = 0.18
        add_min.location = (emis_node.location.x - 240, emis_node.location.y - 180)
        links.new(lw.outputs['Fresnel'], add_min.inputs[0])

        mul_rim = nodes.new('ShaderNodeMix')
        mul_rim.data_type = 'RGBA'
        mul_rim.blend_type = 'MULTIPLY'
        mul_rim.inputs[0].default_value = 1.0
        mul_rim.location = (emis_node.location.x - 80, emis_node.location.y - 80)
        links.new(src_sock, mul_rim.inputs[6])
        links.new(add_min.outputs[0], mul_rim.inputs[7])
        links.new(mul_rim.outputs[2], emis_node.inputs['Color'])

    return mat

