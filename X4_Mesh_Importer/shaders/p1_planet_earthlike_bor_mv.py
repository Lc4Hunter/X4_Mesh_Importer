from .p1_planet_earthlike_mv import build_earthlike_family_shader


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    return build_earthlike_family_shader(
        mat, props, root_path, blend_mode=blend_mode,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked,
        shader_variant="p1_planet_earthlike_bor_mv", **kwargs
    )
