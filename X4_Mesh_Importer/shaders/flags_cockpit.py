from . import flags_stationary


def build_shader(mat, props, root_path, blend_mode="LOGIC_OR", unpack_gz=False, keep_unpacked=True, **kwargs):
    return flags_stationary.build_flags_common(mat, "flags_cockpit")
