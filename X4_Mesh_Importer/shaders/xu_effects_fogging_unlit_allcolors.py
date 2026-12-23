from . import xu_effects_fogging_unlit


def build_shader(mat, props, root_path, blend_mode="ALPHA8_OVERLAY", unpack_gz=False, keep_unpacked=True, **kwargs):
    return xu_effects_fogging_unlit.build_fogging_unlit_common(
        mat, props, root_path,
        shader_name="xu_effects_fogging_unlit_allcolors",
        blend_mode=blend_mode,
        max_layers=4,
        darken=False,
        unpack_gz=unpack_gz,
        keep_unpacked=keep_unpacked,
    )
