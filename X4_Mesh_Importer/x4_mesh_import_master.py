import bpy, os, sys, subprocess, math, re, copy
import xml.etree.ElementTree as ET
from pathlib import Path
from bpy_extras.io_utils import ImportHelper

TARGET_X4_FPS = 30
TARGET_X4_FPS_BASE = 1.0


def get_addon_version():
    mod = sys.modules.get(__package__)
    if mod and hasattr(mod, "bl_info") and "version" in mod.bl_info:
        return ".".join(map(str, mod.bl_info["version"]))
    return "Unknown"


def ensure_scene_30_fps(scene, operator=None):
    if scene is None or not hasattr(scene, "render"):
        return False

    cur_fps = int(scene.render.fps)
    cur_base = float(scene.render.fps_base) if scene.render.fps_base else 1.0

    if cur_fps == TARGET_X4_FPS and abs(cur_base - TARGET_X4_FPS_BASE) <= 1e-5:
        return False

    if abs(cur_base - 1.0) <= 1e-5:
        detected_str = f"{cur_fps} fps"
    else:
        eff_fps = cur_fps / cur_base
        detected_str = f"{eff_fps:.2f} fps (fps={cur_fps}, base={cur_base:g})"

    scene.render.fps = TARGET_X4_FPS
    scene.render.fps_base = TARGET_X4_FPS_BASE

    log_msg = (
        f"Deviating scene frame rate detected ({detected_str}). "
        f"Corrected scene frame rate to {TARGET_X4_FPS} fps for X4 animation export."
    )
    print(f"WARNING: {log_msg}")
    if operator is not None and hasattr(operator, "report"):
        operator.report({'INFO'}, log_msg)
    return True


def _save_prefs_update(self, context):
    if context and hasattr(context, "preferences") and context.preferences:
        context.preferences.is_dirty = True
        if not bpy.app.background and context.preferences.use_preferences_save:
            try:
                bpy.ops.wm.save_userpref()
            except Exception:
                pass


def _on_better_exporter_toggle(self, context):
    _save_prefs_update(self, context)
    try:
        from . import better_egosoft_exporter
        better_egosoft_exporter.on_better_exporter_pref_updated(self, context)
    except Exception as exc:
        print(f"WARNING: Could not update Better Egosoft Exporter hook: {exc}")


class X4ImportPreferences(bpy.types.AddonPreferences):
    bl_idname = __package__

    p1_assets_path: bpy.props.StringProperty(
        name="p1[assets] Path (optional)",
        description="Required for the import of referenced objects.",
        subtype='DIR_PATH',
        default=""
    )

    p1_data_path: bpy.props.StringProperty(
        name="p1[data] Path (optional)",
        description="If you use a different output path than default. Otherwise the standard path will be used.",
        subtype='DIR_PATH',
        default=""
    )

    import_animations: bpy.props.BoolProperty(
        name="Import Animations",
        description="Import of X4 Animations",
        default=True
    )

    anim_use_quaternions: bpy.props.BoolProperty(
        name="Rotation as Quaternions",
        description="Keyframe rotation curves as Quaternions instead of XYZ Euler",
        default=False
    )

    keep_debug_files: bpy.props.BoolProperty(
        name="Keep Debug Files",
        description="Keep temporary .anixml files after import",
        default=False
    )

    restore_sharp_edges: bpy.props.BoolProperty(
        name="Restore Sharp Edges",
        description="Welds vertices and restores sharp edges without losing geometry or custom normals",
        default=True,
        update=_save_prefs_update
    )

    import_lods: bpy.props.BoolProperty(
        name="Import LODs",
        description="Imports LODs 1 - 3",
        default=False
    )

    create_shader_mats: bpy.props.BoolProperty(
        name="Create Shader Materials",
        description="Creates Shader based materials. If deactivated, only the diff-texture will be loaded.",
        default=True
    )

    unpack_gz_textures: bpy.props.BoolProperty(
        name="Unpack missing textures",
        description="Decompress .gz texture files if .dds is missing",
        default=True
    )

    keep_unpacked_textures: bpy.props.BoolProperty(
        name="Keep unpacked textures",
        description="Keep decompressed .dds files on disk instead of removing them after packing into blend file",
        default=False
    )

    import_refs: bpy.props.BoolProperty(
        name="Import Referenced Objects",
        description="Resolves and imports referenced external parts directly from p1[data] .blend files",
        default=True
    )

    import_ref_animations: bpy.props.BoolProperty(
        name="Import Reference Animations",
        description="Import animations for referenced objects directly from .blend files",
        default=True
    )

    no_empty_ref_import: bpy.props.BoolProperty(
        name="No empty reference import",
        description="Do not create empty objects/placeholders for missing or unresolved external references",
        default=False
    )

    import_xmf_collision: bpy.props.BoolProperty(
        name="Import XMF Collisions",
        description="Automatically import corresponding -collision.xmf files for valid parts",
        default=False
    )

    import_jcs: bpy.props.BoolProperty(
        name="Import Collision Hulls",
        description="Automatically import corresponding .jcs collision hulls for valid parts",
        default=False
    )

    use_better_egosoft_exporter: bpy.props.BoolProperty(
        name="Use Better Egosoft Exporter",
        description=(
            "Enhances the Egosoft Export panel with a Better/Classic switch, "
            "Blender 3.5/4.2 fixes, importer-compatible lights, and direct Target Mod deployment"
        ),
        default=True,
        update=_on_better_exporter_toggle
    )

    ego_export_mode: bpy.props.EnumProperty(
        name="Exporter Mode",
        description="Switch between Better Export (with bugfixes & Mod deployment) and original Classic Egosoft Export",
        items=[
            ('BETTER', "Better Export", "Use Better Egosoft Exporter with 3.5/4.2 fixes and Target Mod deployment"),
            ('CLASSIC', "Classic Export", "Use original unmodified Egosoft Exporter"),
        ],
        default='BETTER',
        update=_on_better_exporter_toggle
    )

    def draw(self, context):
        layout = self.layout

        box_paths = layout.box()
        box_paths.label(text="Path Settings", icon='FILE_FOLDER')
        box_paths.prop(self, "p1_assets_path")
        box_paths.prop(self, "p1_data_path")

        box_exp = layout.box()
        box_exp.label(text="Exporter Settings", icon='EXPORT')
        box_exp.prop(self, "use_better_egosoft_exporter")
        if self.use_better_egosoft_exporter:
            row_mode = box_exp.row(align=True)
            row_mode.prop(self, "ego_export_mode", expand=True)

        layout.separator()

        ver_str = get_addon_version()
        info_row = layout.row()
        info_row.label(text=f"X4 Foundation Tools v{ver_str}", icon='INFO')

        box_mesh = layout.box()
        box_mesh.label(text="General Mesh Settings", icon='MESH_DATA')
        box_mesh.prop(self, "restore_sharp_edges")
        box_mesh.prop(self, "import_lods")
        box_mesh.prop(self, "import_xmf_collision")
        box_mesh.prop(self, "import_jcs")

        box_anim = layout.box()
        box_anim.label(text="Animation Settings", icon='ACTION')
        box_anim.prop(self, "import_animations")
        sub_anim = box_anim.column()
        sub_anim.enabled = self.import_animations
        row_quat = sub_anim.row()
        row_quat.separator()
        row_quat.prop(self, "anim_use_quaternions")
        row_anim = sub_anim.row()
        row_anim.separator()
        row_anim.prop(self, "keep_debug_files")

        box_tex = layout.box()
        box_tex.label(text="Texture Settings", icon='TEXTURE')
        sub_tex = box_tex.column()
        sub_tex.prop(self, "unpack_gz_textures")
        sub_keep = sub_tex.column()
        sub_keep.enabled = self.unpack_gz_textures
        row_keep = sub_keep.row()
        row_keep.separator()
        row_keep.prop(self, "keep_unpacked_textures")
        box_tex.prop(self, "create_shader_mats")

        box_add = layout.box()
        box_add.label(text="Additional Settings", icon='PREFERENCES')
        box_add.prop(self, "import_refs")
        sub_ref = box_add.column()
        sub_ref.enabled = self.import_refs
        row_ref = sub_ref.row()
        row_ref.separator()
        row_ref.prop(self, "import_ref_animations")
        box_add.prop(self, "no_empty_ref_import")


class IMPORT_OT_x4_mesh_master(bpy.types.Operator, ImportHelper):
    bl_idname = "import_scene.x4_mesh_master"
    bl_label = "Import X4 Mesh"
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".xml"
    filter_glob: bpy.props.StringProperty(default="*.xml", options={'HIDDEN'})

    def draw(self, context):
        prefs = context.preferences.addons[__package__].preferences
        layout = self.layout

        ver_str = get_addon_version()
        info_row = layout.row()
        info_row.label(text=f"X4 Foundation Tools v{ver_str}", icon='INFO')

        box_mesh = layout.box()
        box_mesh.label(text="General Mesh Settings", icon='MESH_DATA')
        box_mesh.prop(prefs, "restore_sharp_edges")
        box_mesh.prop(prefs, "import_lods")
        box_mesh.prop(prefs, "import_xmf_collision")
        box_mesh.prop(prefs, "import_jcs")

        box_anim = layout.box()
        box_anim.label(text="Animation Settings", icon='ACTION')
        box_anim.prop(prefs, "import_animations")
        sub_anim = box_anim.column()
        sub_anim.enabled = prefs.import_animations

        row_quat = sub_anim.row()
        row_quat.separator()
        row_quat.prop(prefs, "anim_use_quaternions")

        row_anim = sub_anim.row()
        row_anim.separator()
        row_anim.prop(prefs, "keep_debug_files")

        box_tex = layout.box()
        box_tex.label(text="Texture Settings", icon='TEXTURE')
        sub_tex = box_tex.column()
        sub_tex.prop(prefs, "unpack_gz_textures")
        sub_keep = sub_tex.column()
        sub_keep.enabled = prefs.unpack_gz_textures
        row_keep = sub_keep.row()
        row_keep.separator()
        row_keep.prop(prefs, "keep_unpacked_textures")
        box_tex.prop(prefs, "create_shader_mats")

        box_add = layout.box()
        box_add.label(text="Additional Settings", icon='PREFERENCES')
        box_add.prop(prefs, "import_refs")
        sub_ref = box_add.column()
        sub_ref.enabled = prefs.import_refs
        row_ref = sub_ref.row()
        row_ref.separator()
        row_ref.prop(prefs, "import_ref_animations")
        box_add.prop(prefs, "no_empty_ref_import")

    def execute(self, context):
        prefs = context.preferences.addons[__package__].preferences
        script_version = get_addon_version()

        print("\n" + "="*60)
        print("STARTING X4 MESH IMPORT PROCESS")
        print(f"Blender Version: {bpy.app.version_string}")
        print(f"Script Version:  v{script_version}")
        print("="*60)

        ensure_scene_30_fps(context.scene, operator=self)

        context.scene.x4_import_animations = prefs.import_animations
        context.scene.x4_anim_use_quaternions = prefs.anim_use_quaternions
        context.scene.x4_restore_sharp_edges = prefs.restore_sharp_edges
        context.scene.x4_import_lods = prefs.import_lods
        context.scene.x4_import_refs = prefs.import_refs
        context.scene.x4_import_ref_animations = prefs.import_ref_animations
        context.scene.x4_no_empty_ref_import = prefs.no_empty_ref_import
        context.scene.x4_import_xmf_collision = prefs.import_xmf_collision
        context.scene.x4_import_jcs = prefs.import_jcs
        context.scene.x4_unpack_gz_textures = prefs.unpack_gz_textures
        context.scene.x4_keep_unpacked_textures = prefs.keep_unpacked_textures
        context.scene.x4_p1_data_path = prefs.p1_data_path
        context.scene.x4_current_xml_path = self.filepath

        xml_path = Path(self.filepath)

        try:
            tree = ET.parse(self.filepath)
            root = tree.getroot()
            source_node = root.find(".//source[@geometry]")
            source_geom_path = source_node.attrib.get("geometry") if source_node is not None else None

            from . import x4_mod_paths
            context.scene.x4_current_root_path = x4_mod_paths.infer_x4_root_path(
                self.filepath,
                source_geom_path=source_geom_path,
                current_root_path=getattr(context.scene, "x4_current_root_path", ""),
                context=context,
            )

            print(f"INFO: Root path set to: {context.scene.x4_current_root_path}")

        except Exception as e:
            self.report({'ERROR'}, f"Failed to determine root path: {e}")
            return {'CANCELLED'}

        from . import x4_class_parser
        macro_info = x4_class_parser.get_macro_data(self.filepath)
        macro_class = macro_info["class"]
        context.scene.x4_current_macro_class = macro_class if macro_class else ""

        if macro_class == "galaxy":
            g_props = getattr(context.scene, "x4_galaxy_props", None)
            eff_color_mode = getattr(g_props, "color_mode", "FACTION") if g_props else "FACTION"
            if g_props is not None:
                g_props.has_free_hex_selection = False
                if context.scene.x4_current_root_path:
                    g_props.root_path = context.scene.x4_current_root_path

            print("--- [STEP 1] Galaxy Import ---")
            if hasattr(bpy.ops.import_scene, "x4_galaxy_import"):
                bpy.ops.import_scene.x4_galaxy_import(
                    filepath=self.filepath,
                    clear_existing=True,
                    color_mode=eff_color_mode,
                    force_reload_cache=True,
                )

            print("--- [STEP 2] Cluster and Sector Import ---")
            if hasattr(bpy.ops.import_scene, "x4_cluster_import"):
                bpy.ops.import_scene.x4_cluster_import(filepath=self.filepath, color_mode=eff_color_mode)

            print("--- [STEP 3] Zone and Gate Import ---")
            if hasattr(bpy.ops.import_scene, "x4_sector_import"):
                bpy.ops.import_scene.x4_sector_import(filepath=self.filepath, only_connector_zones=False)

            print("--- [STEP 4] Gate & Superhighway Connection Import ---")
            if hasattr(bpy.ops.import_scene, "x4_gateconnection_import"):
                bpy.ops.import_scene.x4_gateconnection_import(
                    filepath=self.filepath,
                    import_superhighways=True,
                )

            try:
                from .panel import x4_galaxy_panel as gpanel, x4_galaxy_overlay as goverlay
                gpanel.ensure_hex_grid_draw_handler()
                goverlay.ensure_hex_click_watcher()
                gpanel.mark_hex_grid_dirty()
                gpanel.focus_universe_sidebar_tab()
            except Exception:
                pass

            return {'FINISHED'}

        elif macro_class == "sector":
             context.scene["x4_scene_type"] = "sector"
             print("INFO: Sector detected. Loading sector layout...")

        if macro_class != "sector" and "x4_scene_type" in context.scene and str(context.scene.get("x4_scene_type", "")).lower() == "sector":
            del context.scene["x4_scene_type"]

        if str(context.scene.get("x4_class_attr", "")).lower() == "galaxy":
            context.scene["x4_class_attr"] = macro_class or ""
        if hasattr(context.scene, "classAttr") and str(getattr(context.scene, "classAttr", "")).lower() == "galaxy":
            try:
                context.scene.classAttr = macro_class or ""
            except Exception:
                pass

        print("\n--- [STEP 1] Geometry Import ---")
        bpy.ops.import_scene.x4_geometry(filepath=self.filepath)

        if prefs.import_jcs:
            try:
                bpy.ops.import_scene.x4_jcs('EXEC_DEFAULT', filepath=self.filepath)
            except Exception as ej:
                print(f"ERROR: Collision hull auto-import failed: {ej}")

        print("\n--- [STEP 2] Material & Texture Import ---")
        root_p = context.scene.x4_current_root_path

        bpy.ops.import_scene.x4_material_import(
            root_path=root_p,
            create_shader_mats=prefs.create_shader_mats,
            unpack_gz_textures=prefs.unpack_gz_textures,
            keep_unpacked_textures=prefs.keep_unpacked_textures
        )

        print("\n--- [STEP 3] XML Synchronization ---")
        if hasattr(bpy.ops.object, "x4_xml_import"):
            bpy.ops.object.x4_xml_import()
        elif hasattr(bpy.ops.import_scene, "x4_xml_import"):
            bpy.ops.import_scene.x4_xml_import()
        if hasattr(bpy.ops.object, "x4_light_import"):
            bpy.ops.object.x4_light_import()
        if hasattr(bpy.ops.object, "x4_waypoint_import"):
            bpy.ops.object.x4_waypoint_import()
        if hasattr(bpy.ops.object, "x4_emitter_import"):
            bpy.ops.object.x4_emitter_import()

        if prefs.import_animations:
            print("\n--- [STEP 4] ANI Animation Import ---")
            context.scene.x4_keep_debug_files = prefs.keep_debug_files
            if hasattr(bpy.ops.object, "x4_ani_parser"):
                bpy.ops.object.x4_ani_parser()

            if hasattr(bpy.ops.object, "x4_ani_import"):
                bpy.ops.object.x4_ani_import()

        print("\n--- [STEP 5] UV-Animation Import ---")
        if hasattr(bpy.ops.object, "x4_uvani_import"):
            bpy.ops.object.x4_uvani_import()

        print("\n--- [STEP 6] Sound-Animation Import ---")
        if hasattr(bpy.ops.object, "x4_soundani_import"):
            bpy.ops.object.x4_soundani_import()

        from . import x4_finalize_import
        print("\n--- [FINAL] Collection Sorting ---")
        try:
            x4_finalize_import.sort_x4_collections()
        except Exception as e:
            print(f"DEBUG: Sorting failed: {e}")

        try:
            from .panel import x4_planet_crafter, x4_star_tools
            is_cel = (
                getattr(context.scene, "classAttr", "") or context.scene.get("x4_class_attr", "")
            ).lower() == "celestialbody"
            if is_cel:
                x4_star_tools.build_or_update_sun_previews(scene=context.scene)
            synced_mats = x4_planet_crafter.refresh_all_scene_planet_sun_probes(
                scene=context.scene, allow_topology_edit=True, redraw=True
            )
            if synced_mats:
                print(f"INFO: Synchronized sun shadow direction on {synced_mats} planet/atmosphere material(s).")
        except Exception as e:
            print(f"DEBUG: Sun probe sync failed: {e}")

        print("\n" + "="*60)
        print("X4 MESH IMPORT FINISHED")
        print("="*60 + "\n")

        return {'FINISHED'}

def menu_func_import(self, context):
    self.layout.operator(IMPORT_OT_x4_mesh_master.bl_idname, text="X4 Mesh (.xml)")

def register():
    bpy.utils.register_class(X4ImportPreferences)
    bpy.utils.register_class(IMPORT_OT_x4_mesh_master)

    bpy.types.Scene.x4_keep_debug_files = bpy.props.BoolProperty(name="Keep Debug Files", default=False)
    bpy.types.Scene.x4_anim_use_quaternions = bpy.props.BoolProperty(name="Rotation as Quaternions", default=False)
    bpy.types.Scene.x4_import_animations = bpy.props.BoolProperty(name="Import Animations", default=True)
    bpy.types.Scene.x4_restore_sharp_edges = bpy.props.BoolProperty(name="Restore Sharp Edges", default=True)
    bpy.types.Scene.x4_import_lods = bpy.props.BoolProperty(name="Import LODs", default=False)
    bpy.types.Scene.x4_import_refs = bpy.props.BoolProperty(name="Import References", default=True)
    bpy.types.Scene.x4_import_ref_animations = bpy.props.BoolProperty(name="Import Reference Animations", default=True)
    bpy.types.Scene.x4_no_empty_ref_import = bpy.props.BoolProperty(name="No empty reference import", default=False)
    bpy.types.Scene.x4_import_xmf_collision = bpy.props.BoolProperty(name="Import XMF Collisions", default=False)
    bpy.types.Scene.x4_import_jcs = bpy.props.BoolProperty(name="Import Collision Hulls", default=False)
    bpy.types.Scene.x4_unpack_gz_textures = bpy.props.BoolProperty(name="Unpack missing textures", default=True)
    bpy.types.Scene.x4_keep_unpacked_textures = bpy.props.BoolProperty(name="Keep unpacked textures", default=False)
    bpy.types.Scene.x4_p1_data_path = bpy.props.StringProperty(name="p1[data] Path", default="")

    bpy.types.TOPBAR_MT_file_import.append(menu_func_import)

def unregister():
    bpy.types.TOPBAR_MT_file_import.remove(menu_func_import)
    bpy.utils.unregister_class(IMPORT_OT_x4_mesh_master)
    bpy.utils.unregister_class(X4ImportPreferences)

    del bpy.types.Scene.x4_keep_debug_files
    del bpy.types.Scene.x4_anim_use_quaternions
    del bpy.types.Scene.x4_import_animations
    if hasattr(bpy.types.Scene, "x4_restore_sharp_edges"):
        del bpy.types.Scene.x4_restore_sharp_edges
    del bpy.types.Scene.x4_import_lods
    del bpy.types.Scene.x4_import_refs
    del bpy.types.Scene.x4_import_ref_animations
    del bpy.types.Scene.x4_no_empty_ref_import
    del bpy.types.Scene.x4_import_xmf_collision
    del bpy.types.Scene.x4_import_jcs
    del bpy.types.Scene.x4_unpack_gz_textures
    del bpy.types.Scene.x4_keep_unpacked_textures
    del bpy.types.Scene.x4_p1_data_path

if __name__ == "__main__":
    register()
