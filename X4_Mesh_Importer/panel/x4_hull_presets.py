import os
import bpy
from bpy.props import StringProperty
from bpy.types import Menu, Operator
from bl_operators.presets import AddPresetBase


PRESET_SUBDIR = "x4_hull_generator"
DEFAULT_MENU_LABEL = "Hull Presets"

PRESET_PROPS = (
    "viewport_display",
    "replace_existing",
    "symmetry_mode",
    "symmetry_frame",
    "symmetry_axis",
    "symmetry_tolerance_pct",
    "fuse_centerline",
    "max_hulls",
    "max_verts_per_hull",
    "error_mode",
    "concavity_pct",
    "concavity_meters",
    "search_quality",
    "oversplit_factor",
    "pocket_weight",
    "apply_modifiers",
    "separate_islands",
    "island_gap",
    "min_detail_pct",
    "protect_cutouts",
    "protect_x4_docks",
    "coplanar_angle_deg",
    "hull_margin",
    "min_thickness",
    "triangulate_output",
    "collection_name",
    "name_template",
)

DEFAULT_PRESET_VALUES = {
    "viewport_display": "WIRE",
    "replace_existing": True,
    "symmetry_mode": "SMART",
    "symmetry_frame": "WORLD",
    "symmetry_axis": "X",
    "symmetry_tolerance_pct": 1.60,
    "fuse_centerline": True,
    "max_hulls": 48,
    "max_verts_per_hull": 96,
    "error_mode": "PERCENT",
    "concavity_pct": 0.45,
    "concavity_meters": 0.50,
    "search_quality": "HIGH",
    "oversplit_factor": 3.0,
    "pocket_weight": 0.75,
    "apply_modifiers": True,
    "separate_islands": True,
    "island_gap": 0.15,
    "min_detail_pct": 0.50,
    "protect_cutouts": True,
    "protect_x4_docks": True,
    "coplanar_angle_deg": 2.2,
    "hull_margin": 0.0,
    "min_thickness": 0.05,
    "triangulate_output": True,
    "collection_name": "Hulls",
    "name_template": "?_hull_#",
}


def ensure_default_preset():
    pdir = get_presets_dir(create=True)
    if not pdir:
        return
    fp = os.path.join(pdir, "Default.py")
    if os.path.isfile(fp):
        return
    lines = [
        "import bpy",
        "s = bpy.context.scene.x4_hullgen",
        "",
    ]
    for prop in PRESET_PROPS:
        if prop in DEFAULT_PRESET_VALUES:
            lines.append(f"s.{prop} = {DEFAULT_PRESET_VALUES[prop]!r}")
    try:
        with open(fp, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except OSError:
        pass


def get_presets_dir(create=False):
    return bpy.utils.user_resource('SCRIPTS', path=os.path.join("presets", PRESET_SUBDIR), create=create)


def preset_display_name(filepath):
    return bpy.path.display_name(os.path.basename(filepath), title_case=False)


def write_preset_filepath(settings, filepath):
    lines = [
        "import bpy",
        "s = bpy.context.scene.x4_hullgen",
        "",
    ]
    for prop in PRESET_PROPS:
        if hasattr(settings, prop):
            val = getattr(settings, prop)
            lines.append(f"s.{prop} = {val!r}")
    with open(filepath, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def resolve_active_preset_filepath(context):
    scene = getattr(context, "scene", None) if context is not None else None
    s = getattr(scene, "x4_hullgen", None) if scene is not None else None

    if s is not None:
        raw_fp = (getattr(s, "active_preset_filepath", "") or "").strip()
        if raw_fp:
            fp = os.path.normpath(raw_fp)
            if os.path.isfile(fp):
                return fp

    lbl = (getattr(X4_HULLGEN_MT_Presets, "bl_label", "") or "").strip()
    if not lbl or lbl in (DEFAULT_MENU_LABEL, "Presets"):
        return None

    fp = bpy.utils.preset_find(lbl, PRESET_SUBDIR, ext=".py")
    if not fp:
        fp = bpy.utils.preset_find(lbl, PRESET_SUBDIR, display_name=True, ext=".py")
    if fp and os.path.isfile(fp):
        return os.path.normpath(fp)

    pdir = get_presets_dir(create=False)
    if pdir and os.path.isdir(pdir):
        target_l = lbl.lower()
        try:
            for fname in os.listdir(pdir):
                if not fname.lower().endswith(".py"):
                    continue
                stem = os.path.splitext(fname)[0]
                d_raw = bpy.path.display_name(fname, title_case=False).lower()
                d_title = bpy.path.display_name(fname, title_case=True).lower()
                if target_l in (stem.lower(), d_raw, d_title):
                    cand = os.path.normpath(os.path.join(pdir, fname))
                    if os.path.isfile(cand):
                        return cand
        except OSError:
            pass

    return None


def get_active_preset_display_label(context):
    fp = resolve_active_preset_filepath(context)
    if fp:
        disp = preset_display_name(fp)
        X4_HULLGEN_MT_Presets.bl_label = disp
        return disp
    X4_HULLGEN_MT_Presets.bl_label = DEFAULT_MENU_LABEL
    return DEFAULT_MENU_LABEL


def set_active_preset(context, filepath):
    scene = getattr(context, "scene", None) if context is not None else None
    s = getattr(scene, "x4_hullgen", None) if scene is not None else None
    if filepath and os.path.isfile(filepath):
        norm_fp = os.path.normpath(filepath)
        disp = preset_display_name(norm_fp)
        X4_HULLGEN_MT_Presets.bl_label = disp
        if s is not None:
            s.active_preset_filepath = norm_fp
            s.active_preset_label = disp
    else:
        X4_HULLGEN_MT_Presets.bl_label = DEFAULT_MENU_LABEL
        if s is not None:
            s.active_preset_filepath = ""
            s.active_preset_label = DEFAULT_MENU_LABEL


class X4_HULLGEN_MT_Presets(Menu):
    bl_idname = "X4_HULLGEN_MT_Presets"
    bl_label = DEFAULT_MENU_LABEL
    preset_subdir = PRESET_SUBDIR
    preset_operator = "x4_hullgen.preset_execute"
    draw = Menu.draw_preset


class X4_HULLGEN_OT_ExecutePreset(Operator):
    bl_idname = "x4_hullgen.preset_execute"
    bl_label = "Load X4 Hull Preset"
    bl_description = "Load the selected Jolt Hull Tools preset"
    bl_options = {'REGISTER', 'INTERNAL'}

    filepath: StringProperty(
        subtype='FILE_PATH',
        options={'SKIP_SAVE'},
    )

    def execute(self, context):
        fp = (self.filepath or "").strip()
        if not fp or not os.path.isfile(fp):
            self.report({'WARNING'}, "Preset file not found.")
            return {'CANCELLED'}

        try:
            bpy.utils.execfile(fp)
        except Exception as ex:
            self.report({'ERROR'}, f"Failed to load preset: {ex}")
            return {'CANCELLED'}

        set_active_preset(context, fp)
        return {'FINISHED'}


class X4_HULLGEN_OT_AddPreset(AddPresetBase, Operator):
    bl_idname = "x4_hullgen.preset_add"
    bl_label = "Add / Remove X4 Hull Preset"
    bl_description = "Add a new hull generator preset or delete the currently active preset"
    preset_menu = "X4_HULLGEN_MT_Presets"

    preset_defines = [
        "s = bpy.context.scene.x4_hullgen"
    ]

    preset_values = [f"s.{prop}" for prop in PRESET_PROPS]
    preset_subdir = PRESET_SUBDIR

    def execute(self, context):
        if self.remove_active:
            fp = resolve_active_preset_filepath(context)
            if not fp or not os.path.isfile(fp):
                self.report({'WARNING'}, "No active preset selected to remove.")
                return {'CANCELLED'}
            disp = preset_display_name(fp)
            try:
                os.remove(fp)
            except OSError as ex:
                self.report({'ERROR'}, f"Unable to delete preset '{disp}': {ex}")
                return {'CANCELLED'}
            set_active_preset(context, None)
            self.report({'INFO'}, f"Deleted preset '{disp}'.")
            return {'FINISHED'}

        res = super().execute(context)
        if 'FINISHED' in res and not self.remove_name and self.name.strip():
            filename = self.as_filename(self.name.strip())
            pdir = get_presets_dir(create=False)
            if pdir and filename:
                fp = os.path.join(pdir, f"{filename}.py")
                if os.path.isfile(fp):
                    set_active_preset(context, fp)
        return res


class X4_HULLGEN_OT_SaveCurrentPreset(Operator):
    bl_idname = "x4_hullgen.preset_save_current"
    bl_label = "Save current preset"
    bl_description = "Overwrite the currently selected preset with the current Hull Generator settings"
    bl_options = {'REGISTER', 'INTERNAL'}

    def execute(self, context):
        s = getattr(context.scene, "x4_hullgen", None)
        if s is None:
            return {'CANCELLED'}

        fp = resolve_active_preset_filepath(context)
        if not fp:
            self.report({'WARNING'}, "No active preset selected. Use '+' to create a preset first.")
            return {'CANCELLED'}

        disp = preset_display_name(fp)
        try:
            write_preset_filepath(s, fp)
        except OSError as ex:
            self.report({'ERROR'}, f"Failed to overwrite preset '{disp}': {ex}")
            return {'CANCELLED'}

        set_active_preset(context, fp)
        self.report({'INFO'}, f"Saved preset '{disp}'.")
        return {'FINISHED'}


classes = (
    X4_HULLGEN_MT_Presets,
    X4_HULLGEN_OT_ExecutePreset,
    X4_HULLGEN_OT_AddPreset,
    X4_HULLGEN_OT_SaveCurrentPreset,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    ensure_default_preset()


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

