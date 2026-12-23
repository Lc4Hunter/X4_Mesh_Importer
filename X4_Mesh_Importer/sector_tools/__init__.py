import importlib
import os
import sys
import bpy

from . import (
    cluster_backdrop,
    nebula_shader,
    object_tools,
    operators,
    panel,
    properties,
    region_visualizer,
    sector_export,
    spline_tools,
    universe_index,
)

_SUBMODULES = (
    properties,
    universe_index,
    region_visualizer,
    nebula_shader,
    spline_tools,
    object_tools,
    cluster_backdrop,
    operators,
    sector_export,
    panel,
)


def _suppress_standalone_sector_customizer():
    for legacy_name in ("X4_Sector_Customizer", "X4_Cluster_Bakery"):
        legacy_mod = sys.modules.get(legacy_name)

        if legacy_mod is not None:
            if getattr(legacy_mod, "__addon_enabled__", False):
                try:
                    legacy_mod.unregister()
                except Exception:
                    pass
                legacy_mod.__addon_enabled__ = False
        else:
            try:
                legacy_mod = __import__(legacy_name)
            except Exception:
                legacy_mod = None

        if legacy_mod is not None:
            try:
                if getattr(legacy_mod, "__file__", None) and os.path.exists(legacy_mod.__file__):
                    legacy_mod.__time__ = os.path.getmtime(legacy_mod.__file__)
                legacy_mod.register = lambda: None
                legacy_mod.unregister = lambda: None
            except Exception:
                pass


def register():
    _suppress_standalone_sector_customizer()
    for mod in _SUBMODULES:
        importlib.reload(mod)
    properties.register()
    spline_tools.register()
    object_tools.register()
    cluster_backdrop.register()
    operators.register()
    sector_export.register()
    panel.register()


def unregister():
    panel.unregister()
    sector_export.unregister()
    operators.unregister()
    cluster_backdrop.unregister()
    object_tools.unregister()
    spline_tools.unregister()
    properties.unregister()

