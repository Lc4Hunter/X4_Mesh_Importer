from . import xu_planet_haze_hdr


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    return xu_planet_haze_hdr.build_planet_haze_common(
        mat, props, root_path,
        shader_name="xu_planet_haze_new_hdr",
        blend_mode=blend_mode,
        unpack_gz=unpack_gz,
        keep_unpacked=keep_unpacked,
    )
