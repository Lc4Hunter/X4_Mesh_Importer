import bpy
import os
from .. import x4_mod_paths

UI_CATEGORY = x4_mod_paths.MESH_UI_CATEGORY


def _is_current_blend_file(filepath):
    cur = bpy.data.filepath
    if not cur or not filepath:
        return False
    try:
        if os.path.exists(cur) and os.path.exists(filepath):
            return os.path.samefile(cur, filepath)
    except OSError:
        pass
    return os.path.normcase(os.path.realpath(filepath)) == os.path.normcase(os.path.realpath(cur))

def copy_x4_tags_and_properties(src_obj, dst_obj):

    for key, value in src_obj.items():
        if key == "_RNA_UI":
            continue
        try:
            if hasattr(value, "to_dict"):
                dst_obj[key] = value.to_dict()
            elif hasattr(value, "copy"):
                dst_obj[key] = value.copy()
            else:
                dst_obj[key] = value
        except Exception as e:
            print(f"DEBUG: Could not copy ID property '{key}' for {dst_obj.name}: {e}")

    if "_RNA_UI" in src_obj:
        try:
            dst_obj["_RNA_UI"] = src_obj["_RNA_UI"].to_dict()
        except Exception:
            pass

    tag_groups = ["ConnectionTags", "GeometryTags", "Meshflags", "Stuff"]
    for g_name in tag_groups:
        if hasattr(src_obj, g_name) and hasattr(dst_obj, g_name):
            src_group = getattr(src_obj, g_name)
            dst_group = getattr(dst_obj, g_name)
            for prop_name in src_group.keys():
                try:
                    dst_group[prop_name] = src_group[prop_name]
                except Exception:
                    pass

    if hasattr(src_obj, "groups") and hasattr(dst_obj, "groups"):
        try:
            dst_obj.groups = src_obj.groups
        except Exception:
            pass

class X4_PG_XrefObjectItem(bpy.types.PropertyGroup):
    name: bpy.props.StringProperty(name="Object Name")
    selected: bpy.props.BoolProperty(name="Select", default=True)

class X4_UL_XrefObjectList(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        if self.layout_type in {'DEFAULT', 'COMPACT'}:
            row = layout.row(align=True)
            row.prop(item, "selected", text="")
            row.label(text=item.name, icon='OBJECT_DATA')
        elif self.layout_type == 'GRID':
            layout.alignment = 'CENTER'
            layout.prop(item, "selected", text="")

class X4_OT_XrefSelectAll(bpy.types.Operator):
    bl_idname = "x4.xref_select_all"
    bl_label = "Select All"

    def execute(self, context):
        for item in context.scene.x4_xref_objects:
            item.selected = True
        return {'FINISHED'}


class X4_OT_XrefDeselectAll(bpy.types.Operator):
    bl_idname = "x4.xref_deselect_all"
    bl_label = "Deselect All"

    def execute(self, context):
        for item in context.scene.x4_xref_objects:
            item.selected = False
        return {'FINISHED'}

class X4_OT_ImportSelectedXrefs(bpy.types.Operator):
    bl_idname = "x4.import_selected_xrefs"
    bl_label = "Import Selected Xref Objects"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        raw_path = context.scene.x4_xref_filepath
        filepath = bpy.path.abspath(raw_path)

        if not filepath or not os.path.exists(filepath):
            self.report({'ERROR'}, f"Invalid or missing .blend file path: {raw_path}")
            return {'CANCELLED'}

        if _is_current_blend_file(filepath):
            self.report({'ERROR'}, "Cannot import Xrefs from the currently open .blend file itself.")
            return {'CANCELLED'}

        selected_names = [item.name for item in context.scene.x4_xref_objects if item.selected]
        if not selected_names:
            self.report({'WARNING'}, "No objects selected for import.")
            return {'CANCELLED'}

        from .. import x4_mesh_import_master
        x4_mesh_import_master.ensure_scene_30_fps(context.scene, operator=self)

        import_anims = getattr(context.scene, "x4_import_ref_animations", False)
        target_col = context.collection or context.scene.collection
        imported_count = 0
        imported_map = {}

        try:
            with bpy.data.libraries.load(filepath, link=True) as (data_from, data_to):
                data_to.objects = [name for name in selected_names if name in data_from.objects]

            for src_obj in data_to.objects:
                if src_obj is None:
                    continue

                linked_data = src_obj.data if hasattr(src_obj, "data") else None
                for ref_mat in getattr(linked_data, "materials", ()):
                    if ref_mat is not None:
                        rm_nl = ref_mat.name.lower()
                        if not any(t in rm_nl for t in ("thruster", "flame", "lightcone", "trail", "exhaust", "chair_ui")):
                            try:
                                ref_mat.use_backface_culling = True
                            except Exception:
                                pass
                local_obj = bpy.data.objects.new(src_obj.name, linked_data)

                local_obj.location = src_obj.location.copy()
                local_obj.rotation_mode = src_obj.rotation_mode
                if src_obj.rotation_mode == 'QUATERNION':
                    local_obj.rotation_quaternion = src_obj.rotation_quaternion.copy()
                elif src_obj.rotation_mode == 'AXIS_ANGLE':
                    local_obj.rotation_axis_angle = src_obj.rotation_axis_angle
                else:
                    local_obj.rotation_euler = src_obj.rotation_euler.copy()
                local_obj.scale = src_obj.scale.copy()
                local_obj.matrix_parent_inverse = src_obj.matrix_parent_inverse.copy()

                if src_obj.type == 'EMPTY':
                    local_obj.empty_display_type = src_obj.empty_display_type
                    local_obj.empty_display_size = src_obj.empty_display_size

                copy_x4_tags_and_properties(src_obj, local_obj)
                local_obj["x4_xref_part"] = src_obj.name

                target_col.objects.link(local_obj)

                if import_anims and src_obj.animation_data:
                    if not local_obj.animation_data:
                        local_obj.animation_data_create()

                    if src_obj.animation_data.action:
                        local_obj.animation_data.action = src_obj.animation_data.action

                    for track in src_obj.animation_data.nla_tracks:
                        dst_track = local_obj.animation_data.nla_tracks.new()
                        dst_track.name = track.name
                        dst_track.mute = track.mute
                        dst_track.is_solo = track.is_solo
                        for strip in track.strips:
                            if strip.action:
                                dst_strip = dst_track.strips.new(
                                    strip.name, int(strip.frame_start), strip.action
                                )
                                dst_strip.frame_end = strip.frame_end
                                dst_strip.blend_type = strip.blend_type
                                dst_strip.extrapolation = strip.extrapolation
                                dst_strip.influence = strip.influence
                                dst_strip.use_animated_influence = strip.use_animated_influence
                                dst_strip.use_animated_time = strip.use_animated_time

                imported_map[src_obj.name] = (src_obj, local_obj)
                imported_count += 1

            for src_name, (src_obj, local_obj) in imported_map.items():
                if src_obj.parent:
                    parent_src_name = src_obj.parent.name
                    parent_target = None

                    if parent_src_name in imported_map:
                        parent_target = imported_map[parent_src_name][1]

                    elif parent_src_name in bpy.data.objects:
                        parent_target = bpy.data.objects[parent_src_name]

                    if parent_target and parent_target != local_obj:
                        local_obj.parent = parent_target
                        local_obj.parent_type = src_obj.parent_type
                        if src_obj.parent_type == 'BONE':
                            local_obj.parent_bone = src_obj.parent_bone

            context.view_layer.update()

            self.report({'INFO'}, f"Successfully imported {imported_count} Xref object(s) with hierarchy.")
            return {'FINISHED'}

        except Exception as e:
            self.report({'ERROR'}, f"Error during Xref import: {e}")
            return {'CANCELLED'}

class X4_PT_XrefTools(bpy.types.Panel):
    bl_label = "Xref Tools"
    bl_idname = "X4_PT_xref_tools"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 10
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return not x4_mod_paths.is_universe_scene_context(context)

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        box = layout.box()
        box.label(text="Xref File Selection", icon='LINKED')
        box.prop(scene, "x4_xref_filepath", text="File")

        if scene.x4_xref_objects:
            box.separator()
            box.label(text="Objects to Import:", icon='OBJECT_DATA')

            row = box.row(align=True)
            row.operator("x4.xref_select_all", text="All", icon='CHECKBOX_HLT')
            row.operator("x4.xref_deselect_all", text="None", icon='CHECKBOX_DEHLT')

            box.template_list(
                "X4_UL_XrefObjectList", "",
                scene, "x4_xref_objects",
                scene, "x4_xref_objects_index",
                rows=5
            )
        elif scene.x4_xref_filepath:
            if _is_current_blend_file(bpy.path.abspath(scene.x4_xref_filepath)):
                box.label(text="Cannot link from currently open .blend file.", icon='ERROR')
            else:
                box.label(text="No objects found or unreadable file.", icon='INFO')

        box.separator()
        box.prop(scene, "x4_import_ref_animations", text="Import Animations")

        has_selection = (
            any(item.selected for item in scene.x4_xref_objects)
            and not _is_current_blend_file(bpy.path.abspath(scene.x4_xref_filepath))
        ) if scene.x4_xref_objects else False

        btn_row = box.row()
        btn_row.scale_y = 1.3
        btn_row.enabled = has_selection
        btn_row.operator("x4.import_selected_xrefs", text="Import Selected Objects", icon='IMPORT')

def update_xref_filepath(self, context):
    raw_path = self.x4_xref_filepath
    filepath = bpy.path.abspath(raw_path)
    self.x4_xref_objects.clear()

    if _is_current_blend_file(filepath):
        print(f"WARNING: Selected Xref file '{filepath}' is the currently open .blend file; skipping self-link.")
        return

    if filepath and os.path.exists(filepath) and filepath.lower().endswith(".blend"):
        try:
            with bpy.data.libraries.load(filepath) as (data_from, _):
                for obj_name in sorted(data_from.objects):
                    item = self.x4_xref_objects.add()
                    item.name = obj_name
                    item.selected = True
        except Exception as e:
            print(f"DEBUG: Error loading blend file '{filepath}': {e}")


classes = (
    X4_PG_XrefObjectItem,
    X4_UL_XrefObjectList,
    X4_OT_XrefSelectAll,
    X4_OT_XrefDeselectAll,
    X4_OT_ImportSelectedXrefs,
    X4_PT_XrefTools,
)

def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    bpy.types.Scene.x4_xref_filepath = bpy.props.StringProperty(
        name="Xref File Path",
        description="Select .blend file to import Xrefs from",
        subtype='FILE_PATH',
        update=update_xref_filepath
    )
    bpy.types.Scene.x4_xref_objects = bpy.props.CollectionProperty(type=X4_PG_XrefObjectItem)
    bpy.types.Scene.x4_xref_objects_index = bpy.props.IntProperty()

def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

    if hasattr(bpy.types.Scene, "x4_xref_filepath"):
        delattr(bpy.types.Scene, "x4_xref_filepath")
    if hasattr(bpy.types.Scene, "x4_xref_objects"):
        delattr(bpy.types.Scene, "x4_xref_objects")
    if hasattr(bpy.types.Scene, "x4_xref_objects_index"):
        delattr(bpy.types.Scene, "x4_xref_objects_index")
