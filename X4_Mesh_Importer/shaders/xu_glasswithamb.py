from . import xu_glass


def build_shader(mat, props, root_path, blend_mode="ALPHA8", unpack_gz=False, keep_unpacked=True, **kwargs):
    return xu_glass.build_xu_glass_common(
        mat, props, root_path,
        shader_name="xu_glasswithamb",
        blend_mode=blend_mode,
        with_ambient_boost=True,
        unpack_gz=unpack_gz,
        keep_unpacked=keep_unpacked,
    )
