from . import xu_distortion
from . import x4_shader_utils as utils


def build_shader(mat, props, root_path, blend_mode="DISTORTION", unpack_gz=False, keep_unpacked=True, **kwargs):
    norm_props = utils.normalize_props(props)
    mat = xu_distortion.build_shader(
        mat, props, root_path, blend_mode=blend_mode,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, **kwargs
    )
    mat["x4_shader"] = "p1_distortion_uvanim"

    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = next((n for n in nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if bsdf is not None:
        t_diff = utils.add_tex(
            nodes, links, norm_props, root_path, "diffuse_map",
            is_data=False, tiling=utils.get_tiling(norm_props, "diffuse", 1.0),
            unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, location=(400, -450), mat=mat
        )
        if t_diff is not None:
            utils.link_emission(links, bsdf, t_diff.outputs['Color'], strength=utils.get_float(norm_props, ["diffusestr"], 1.0))

    return mat
