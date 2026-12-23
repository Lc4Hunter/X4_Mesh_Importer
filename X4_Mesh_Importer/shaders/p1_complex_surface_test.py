from . import p1_complex_surface


def build_shader(mat, props, root_path, blend_mode="TWOSIDED", unpack_gz=False, keep_unpacked=True, **kwargs):
    mat = p1_complex_surface.build_shader(
        mat, props, root_path, blend_mode=blend_mode,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, **kwargs
    )
    mat["x4_shader"] = "p1_complex_surface_test"
    return mat
