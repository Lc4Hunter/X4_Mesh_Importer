from . import p1_particle_unlit


def build_shader(mat, props, root_path, blend_mode="PREALPHA8", unpack_gz=False, keep_unpacked=True, **kwargs):
    return p1_particle_unlit.build_p1_particle_common(
        mat, props, root_path,
        shader_name="p1_particle_unlit_hdr",
        blend_mode=blend_mode,
        unpack_gz=unpack_gz,
        keep_unpacked=keep_unpacked,
    )
