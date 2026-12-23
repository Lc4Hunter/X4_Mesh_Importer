from . import xu_ui_unlit


def build_shader(mat, props, root_path, blend_mode="ALPHA8_ANARK", unpack_gz=False, keep_unpacked=True, **kwargs):
    return xu_ui_unlit.build_xu_ui_common(
        mat, props, root_path,
        shader_name="xu_ui_unlit_overlay",
        blend_mode=blend_mode,
        is_sdf=False,
        unpack_gz=unpack_gz,
        keep_unpacked=keep_unpacked,
    )
