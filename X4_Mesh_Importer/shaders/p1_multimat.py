from . import p2_multimat


def build_shader(mat, props=None, root_path="", blend_mode="NONE", unpack_gz=True, keep_unpacked=False, **kwargs):
    return p2_multimat.build_shader(
        mat,
        props=props,
        root_path=root_path,
        blend_mode=blend_mode or "NONE",
        unpack_gz=unpack_gz,
        keep_unpacked=keep_unpacked,
        default_diff_rel=r"assets\textures\multimat\multimat_diff",
        default_norm_rel=r"assets\textures\multimat\multimat_normal",
        default_paint_rel=r"assets\textures\generic\generic_p1_dirt_01_diff",
        default_dirt_rel=r"assets\textures\generic\generic_p1_dirt_02_diff",
        shader_tag="p1_multimat",
        **kwargs,
    )
