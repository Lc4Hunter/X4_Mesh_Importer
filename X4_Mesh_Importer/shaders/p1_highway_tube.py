from . import p1_distortion_uvanim


def build_shader(mat, props, root_path, blend_mode="DISTORTION", unpack_gz=False, keep_unpacked=True, **kwargs):
    mat = p1_distortion_uvanim.build_shader(
        mat, props, root_path, blend_mode=blend_mode,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, **kwargs
    )
    mat["x4_shader"] = "p1_highway_tube"
    return mat
