from . import xu_lightcone


def build_shader(mat, props, root_path, blend_mode="ALPHA8", unpack_gz=False, keep_unpacked=True, **kwargs):
    mat = xu_lightcone.build_shader(
        mat, props, root_path, blend_mode=blend_mode or "ALPHA8",
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, **kwargs
    )
    mat["x4_shader"] = "xu_lightcone_alpha"
    return mat
