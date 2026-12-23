from . import x4_shader_utils as utils
from . import p1_complex_surface


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    props = utils.normalize_props(props)
    mat = p1_complex_surface.build_shader(
        mat, props, root_path, blend_mode=blend_mode,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, **kwargs
    )
    mat["x4_shader"] = "p1_complex_surface_translucent"

    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    node_bsdf = next((n for n in nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if not node_bsdf:
        return mat

    trans_val = utils.get_float(props, ["translucency"], 0.0)
    if trans_val > 0.01:
        t_trans = utils.add_tex(
            nodes, links, props, root_path, "translucency_map",
            is_data=True, tiling=utils.get_tiling(props, "translucency", 1.0),
            uv_name="uv1", unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(1600, 450), mat=mat
        )
        trans_str = utils.get_float(props, ["translucencystr"], 1.0)
        trans_scale = utils.get_float(props, ["trans_scale"], 0.5)
        trans_col = utils.get_color(props, ["translucency_color"], (1.0, 1.0, 1.0, 1.0))

        eff_trans = min(1.0, max(0.0, trans_val * trans_str * trans_scale))
        if t_trans is not None:
            sep_t = nodes.new('ShaderNodeSeparateColor')
            sep_t.location = (1880, 450)
            links.new(t_trans.outputs['Color'], sep_t.inputs['Color'])

            m_tr = nodes.new('ShaderNodeMath')
            m_tr.operation = 'MULTIPLY'
            m_tr.use_clamp = True
            m_tr.inputs[1].default_value = eff_trans
            m_tr.location = (2050, 450)
            links.new(sep_t.outputs['Red'], m_tr.inputs[0])
            weight_sock = m_tr.outputs[0]
        else:
            val_t = nodes.new('ShaderNodeValue')
            val_t.outputs[0].default_value = eff_trans
            val_t.location = (2050, 450)
            weight_sock = val_t.outputs[0]

        if 'Subsurface Weight' in node_bsdf.inputs:
            links.new(weight_sock, node_bsdf.inputs['Subsurface Weight'])
        elif 'Subsurface' in node_bsdf.inputs:
            links.new(weight_sock, node_bsdf.inputs['Subsurface'])
            if 'Subsurface Color' in node_bsdf.inputs and node_bsdf.inputs['Base Color'].links:
                base_col_sock = node_bsdf.inputs['Base Color'].links[0].from_socket
                m_scol = nodes.new('ShaderNodeMix')
                m_scol.data_type = 'RGBA'
                m_scol.blend_type = 'MULTIPLY'
                m_scol.inputs[0].default_value = 1.0
                m_scol.inputs[7].default_value = trans_col
                m_scol.location = (2250, 350)
                links.new(base_col_sock, m_scol.inputs[6])
                links.new(m_scol.outputs[2], node_bsdf.inputs['Subsurface Color'])

    return mat
