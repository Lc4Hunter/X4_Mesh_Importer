from . import xu_distortion
from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="DISTORTION", unpack_gz=False, keep_unpacked=True, **kwargs):
    norm_props = utils.normalize_props(props)
    mat = xu_distortion.build_shader(
        mat, props, root_path, blend_mode=blend_mode,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, **kwargs
    )
    mat["x4_shader"] = "p1_distortion_bh"

    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = next((n for n in nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if bsdf is not None:
        t_diff = utils.add_tex(
            nodes, links, norm_props, root_path, "diffuse_map",
            is_data=False, tiling=14.0,
            unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(400, -450), mat=mat
        )
        lw = nodes.new('ShaderNodeLayerWeight')
        lw.inputs['Blend'].default_value = 0.65
        lw.location = (400, -180)
        if t_diff is not None:
            m_gl = nodes.new('ShaderNodeMix')
            m_gl.data_type = 'RGBA'
            m_gl.blend_type = 'MULTIPLY'
            m_gl.inputs[0].default_value = 1.0
            m_gl.location = (720, -250)
            links.new(t_diff.outputs['Color'], m_gl.inputs[6])
            links.new(lw.outputs['Fresnel'], m_gl.inputs[7])
            utils.link_emission(links, bsdf, m_gl.outputs[2], strength=1.5)
        else:
            bsdf.inputs['IOR'].default_value = 1.35

    return mat
