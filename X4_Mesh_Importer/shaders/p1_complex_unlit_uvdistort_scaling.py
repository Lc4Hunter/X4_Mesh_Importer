from . import p1_complex_unlit_uvdistort


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    eff_props = dict(props) if props else {}
    if not any(k.lower() == "fresnel_min" for k in eff_props):
        eff_props["fresnel_min"] = "1.0"

    mat = p1_complex_unlit_uvdistort.build_shader(
        mat,
        eff_props,
        root_path,
        blend_mode=blend_mode,
        unpack_gz=unpack_gz,
        keep_unpacked=keep_unpacked,
        **kwargs,
    )
    mat["x4_shader"] = "p1_complex_unlit_uvdistort_scaling"
    return mat
