from . import xu_surface_layered


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    return xu_surface_layered.build_surface_layered_common(
        mat, props, root_path,
        shader_name="xu_surface_layered_unlit",
        blend_mode=blend_mode,
        is_unlit=True,
        unpack_gz=unpack_gz,
        keep_unpacked=keep_unpacked,
    )
