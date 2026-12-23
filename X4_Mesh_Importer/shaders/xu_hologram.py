from . import p1_simple_unlit


def build_shader(mat, props, root_path, blend_mode="ADDITIVE", unpack_gz=False, keep_unpacked=True, **kwargs):
    eff_props = dict(props) if props else {}
    if not any(k.lower() in ("diffuse_color", "color_emissive", "diffuse_map") for k in eff_props):
        eff_props["color_emissive"] = "(color 64 200 255 255)"
    eff_bm = blend_mode if (blend_mode and blend_mode.upper() != "NONE") else "ADDITIVE"
    mat = p1_simple_unlit.build_shader(
        mat, eff_props, root_path, blend_mode=eff_bm,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked, **kwargs
    )
    mat["x4_shader"] = "xu_hologram"
    return mat
