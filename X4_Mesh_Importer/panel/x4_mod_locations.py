import os
import bpy
from bpy.app.handlers import persistent
from .. import x4_mod_paths

UI_CATEGORY = x4_mod_paths.MESH_UI_CATEGORY
GALAXY_UI_CATEGORY = x4_mod_paths.GALAXY_UI_CATEGORY
CLUSTER_UI_CATEGORY = x4_mod_paths.CLUSTER_UI_CATEGORY
SECTOR_UI_CATEGORY = x4_mod_paths.SECTOR_UI_CATEGORY

_IS_SYNCING = False


def _invalidate_mod_caches():
    try:
        from . import x4_uv_tools
        x4_uv_tools._TFILE_NAME_CACHE.clear()
        x4_uv_tools._PAINTMOD_LIST_CACHE.clear()
        x4_uv_tools._DEFAULTS_SCALE_CACHE.clear()
    except Exception:
        pass
    try:
        from .. import x4_universe_core as ucore
        ucore.invalidate_universe_cache(clear_data=True)
    except Exception:
        pass
    try:
        from ..sector_tools import universe_index as sc_uindex
        sc_uindex.clear_cache()
    except Exception:
        pass


def _sync_mod_locations(wm, persist=True):
    global _IS_SYNCING
    if _IS_SYNCING or wm is None or not hasattr(wm, "x4_mod_locations"):
        return

    _IS_SYNCING = True
    try:
        col = wm.x4_mod_locations
        raw_paths = []
        for item in col:
            p = item.path.strip()
            if p.startswith("//") and getattr(bpy.data, "filepath", ""):
                try:
                    p = os.path.normpath(os.path.abspath(bpy.path.abspath(p)))
                except Exception:
                    pass
            raw_paths.append(p)
        non_empty = [p for p in raw_paths if p]
        desired = non_empty + [""]

        if raw_paths != desired:
            col.clear()
            for p in desired:
                entry = col.add()
                entry.path = p

        if persist:
            x4_mod_paths.save_mod_locations(non_empty)
            _invalidate_mod_caches()
    finally:
        _IS_SYNCING = False


def _load_into_window_manager(wm):
    global _IS_SYNCING
    if _IS_SYNCING or wm is None or not hasattr(wm, "x4_mod_locations"):
        return

    _IS_SYNCING = True
    try:
        saved = x4_mod_paths.load_saved_mod_locations()
        desired = saved + [""]
        col = wm.x4_mod_locations
        current = [item.path for item in col]
        if current != desired:
            col.clear()
            for p in desired:
                entry = col.add()
                entry.path = p
    finally:
        _IS_SYNCING = False


def _on_mod_location_update(self, context):
    wm = getattr(context, "window_manager", None) if context else None
    if wm is None and getattr(bpy.data, "window_managers", None):
        wm = bpy.data.window_managers[0] if len(bpy.data.window_managers) > 0 else None
    _sync_mod_locations(wm, persist=True)


def _timer_ensure_slots():
    if not hasattr(bpy.data, "window_managers"):
        return 0.05
    for wm in bpy.data.window_managers:
        if hasattr(wm, "x4_mod_locations") and len(wm.x4_mod_locations) == 0:
            _load_into_window_manager(wm)
    return None


@persistent
def _on_load_post(_dummy):
    if not hasattr(bpy.data, "window_managers"):
        return
    for wm in bpy.data.window_managers:
        _load_into_window_manager(wm)


class X4_PG_ModLocationItem(bpy.types.PropertyGroup):
    path: bpy.props.StringProperty(
        name="Mod Location",
        description="External mod working directory treated like an entry in <X4 Root>/extensions",
        subtype='DIR_PATH',
        default="",
        update=_on_mod_location_update,
    )


class X4_OT_RemoveModLocation(bpy.types.Operator):
    bl_idname = "x4.remove_mod_location"
    bl_label = "Remove Mod Location"
    bl_description = "Remove this mod location directory"
    bl_options = {'INTERNAL'}

    index: bpy.props.IntProperty(default=-1)

    def execute(self, context):
        wm = context.window_manager
        if wm is None or not hasattr(wm, "x4_mod_locations"):
            return {'CANCELLED'}
        col = wm.x4_mod_locations
        if 0 <= self.index < len(col):
            col.remove(self.index)
            _sync_mod_locations(wm, persist=True)
        return {'FINISHED'}


def draw_mod_locations_ui(layout, context):
    wm = context.window_manager

    box = layout.box()
    box.label(text="Mod Working Directories", icon='FILE_FOLDER')

    if wm is None or not hasattr(wm, "x4_mod_locations"):
        box.label(text="Waiting for addon reload...", icon='INFO')
        return

    if len(wm.x4_mod_locations) == 0:
        if not bpy.app.timers.is_registered(_timer_ensure_slots):
            bpy.app.timers.register(_timer_ensure_slots, first_interval=0.0)
        box.label(text="Initializing...", icon='INFO')
        return

    for idx, item in enumerate(wm.x4_mod_locations):
        row = box.row(align=True)
        raw_p = item.path.strip()
        if raw_p:
            resolved = x4_mod_paths.normalize_mod_dir(raw_p)
            status_icon = 'CHECKMARK' if os.path.isdir(resolved) else 'ERROR'
            row.label(text="", icon=status_icon)
            row.prop(item, "path", text="")
            op = row.operator("x4.remove_mod_location", text="", icon='X')
            op.index = idx
        else:
            row.prop(item, "path", text="")


class X4_PT_ModLocations(bpy.types.Panel):
    bl_label = "Mod locations"
    bl_idname = "X4_PT_mod_locations"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 0
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return not x4_mod_paths.is_universe_scene_context(context)

    def draw(self, context):
        draw_mod_locations_ui(self.layout, context)


class X4_PT_GalaxyModLocations(bpy.types.Panel):
    bl_label = "Mod locations"
    bl_idname = "X4_PT_galaxy_mod_locations"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = GALAXY_UI_CATEGORY
    bl_order = 0
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return x4_mod_paths.is_galaxy_scene_context(context)

    def draw(self, context):
        draw_mod_locations_ui(self.layout, context)


class X4_PT_ClusterModLocations(bpy.types.Panel):
    bl_label = "Mod locations"
    bl_idname = "X4_PT_cluster_mod_locations"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = CLUSTER_UI_CATEGORY
    bl_order = 0
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return x4_mod_paths.is_cluster_scene_context(context)

    def draw(self, context):
        draw_mod_locations_ui(self.layout, context)


class X4_PT_SectorModLocations(bpy.types.Panel):
    bl_label = "Mod locations"
    bl_idname = "X4_PT_sector_mod_locations"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = SECTOR_UI_CATEGORY
    bl_order = 0
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return x4_mod_paths.is_sector_scene_context(context)

    def draw(self, context):
        draw_mod_locations_ui(self.layout, context)


classes = (
    X4_PG_ModLocationItem,
    X4_OT_RemoveModLocation,
    X4_PT_ModLocations,
    X4_PT_GalaxyModLocations,
    X4_PT_ClusterModLocations,
    X4_PT_SectorModLocations,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    bpy.types.WindowManager.x4_mod_locations = bpy.props.CollectionProperty(
        type=X4_PG_ModLocationItem
    )

    wms = list(getattr(bpy.data, "window_managers", []) or [])
    if not wms:
        ctx_wm = getattr(bpy.context, "window_manager", None)
        if ctx_wm is not None:
            wms = [ctx_wm]
    if wms:
        for wm in wms:
            _load_into_window_manager(wm)
    elif not bpy.app.timers.is_registered(_timer_ensure_slots):
        bpy.app.timers.register(_timer_ensure_slots, first_interval=0.05)

    if _on_load_post not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load_post)


def unregister():
    if _on_load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load_post)

    if hasattr(bpy.types.WindowManager, "x4_mod_locations"):
        del bpy.types.WindowManager.x4_mod_locations

    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass
