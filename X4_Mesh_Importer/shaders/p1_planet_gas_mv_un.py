import importlib
from . import p1_planet_gas


def build_shader(mat, props, root_path, blend_mode="NONE", unpack_gz=False, keep_unpacked=True, **kwargs):
    importlib.reload(p1_planet_gas)
    return p1_planet_gas.build_gas_planet_shader(
        mat, props, root_path, blend_mode=blend_mode,
        unpack_gz=unpack_gz, keep_unpacked=keep_unpacked,
        shader_variant="p1_planet_gas_mv_un", **kwargs
    )
