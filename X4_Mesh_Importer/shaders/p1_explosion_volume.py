from . import p1_simple_unlit


def build_shader(mat, props, root_path, blend_mode="ALPHA8_SINGLE", unpack_gz=False, keep_unpacked=True, **kwargs):
    mat = p1_simple_unlit.build_shader(
        mat, props, root_path, blend_mode=blend_mode,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, **kwargs
    )
    mat["x4_shader"] = "p1_explosion_volume"
    return mat
