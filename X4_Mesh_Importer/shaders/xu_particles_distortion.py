from . import xu_distortion


def build_shader(mat, props, root_path, blend_mode="DISTORTION", unpack_gz=False, keep_unpacked=True, **kwargs):
    mat = xu_distortion.build_shader(
        mat, props, root_path, blend_mode=blend_mode,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, **kwargs
    )
    mat["x4_shader"] = "xu_particles_distortion"
    return mat
