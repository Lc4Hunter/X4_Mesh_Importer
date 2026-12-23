from . import xu_cloud_hdr


def build_shader(mat, props, root_path, blend_mode="ALPHA8", unpack_gz=False, keep_unpacked=True, **kwargs):
    return xu_cloud_hdr.build_xu_cloud_common(
        mat, props, root_path,
        shader_name="xu_cloud",
        blend_mode=blend_mode,
        unpack_gz=unpack_gz,
        keep_unpacked=keep_unpacked,
    )
