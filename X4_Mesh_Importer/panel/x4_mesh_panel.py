import importlib
import bpy
from .. import x4_mod_paths
from . import x4_uv_tools
from . import x4_vertex_tools
from . import x4_lod_tools

importlib.reload(x4_uv_tools)
importlib.reload(x4_vertex_tools)
importlib.reload(x4_lod_tools)

UI_CATEGORY = x4_mod_paths.MESH_UI_CATEGORY

class X4_PT_MaterialTools(bpy.types.Panel):
    bl_label = "Material Tools"
    bl_idname = "X4_PT_material_tools"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 2
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return not x4_mod_paths.is_universe_scene_context(context)

    def draw(self, context):
        layout = self.layout

        box = layout.box()
        box.label(text="Paintmod Application", icon='COLOR')

        if hasattr(context.scene, "x4_selected_paintmod"):
            box.prop(context.scene, "x4_selected_paintmod", text="")
            if hasattr(context.scene, "x4_paintmod_use_tfile_names"):
                box.prop(context.scene, "x4_paintmod_use_tfile_names")
            if hasattr(context.scene, "x4_paintmod_ship_class"):
                box.prop(context.scene, "x4_paintmod_ship_class", text="Class Scale")
                if context.scene.x4_paintmod_ship_class == 'AUTO':
                    detected = x4_uv_tools.detect_scene_ship_class(context)
                    root_p = getattr(context.scene, "x4_current_root_path", "")
                    eff_scale = x4_uv_tools.get_class_paint_scale(context, root_p)
                    cls_txt = detected if detected else "default"
                    box.label(text=f"Detected: {cls_txt} ({eff_scale:.1f}x)", icon='DRIVER_DISTANCE')
            box.operator("x4.apply_paintmod", icon='BRUSH_DATA', text="Apply Paintmod")
        else:
            box.label(text="Waiting for addon reload...", icon='INFO')

        box = layout.box()
        box.label(text="Material Cleanup", icon='NODE_MATERIAL')
        box.operator("x4.cleanup_materials", icon='BRUSH_DATA', text="Remove cloned materials")
        box = layout.box()
        box.label(text="Convert p1 to p2-materials", icon='UV_SYNC_SELECT')
        col = box.column(align=True)
        col.operator("x4.get_p1_materials", icon='EYEDROPPER', text="Get p1-materials")
        col.operator("x4.convert_p1_to_p2", icon='FORCE_VORTEX', text="Convert materials")

        box = layout.box()
        box.label(text="Shader Materials", icon='SHADING_RENDERED')
        box.operator("x4.convert_to_shader_materials", icon='MATERIAL', text="Convert to Shader Materials")


class X4_PT_VertexDataTools(bpy.types.Panel):
    bl_label = "Vertex Data Tools"
    bl_idname = "X4_PT_vertex_data_tools"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 4
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return not x4_mod_paths.is_universe_scene_context(context)

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        col = layout.column(align=True)
        col.prop(scene, 'pix')

        sbox = col.box()
        sbox.label(text="Source (Input)")
        sbox.prop(scene, 'filtteri')
        sbox.prop(scene, 'source_channel')

        tbox = col.box()
        tbox.label(text="Target (Output)")
        tbox.prop(scene, 'kohde')
        tbox.prop(scene, 'target_channel')

        layout.separator()
        layout.operator('opr.vertex_oper', text='Run Extraction', icon='PLAY')

        layout.separator()
        box = layout.box()
        box.label(text="Selection Tools", icon='RESTRICT_SELECT_OFF')
        box.operator("x4.select_paintmod_mask", text="Select Paintmodmask", icon='IMAGE_ALPHA')

        layout.separator()
        x4_vertex_tools.draw_vertex_colorize_ui(layout, context)


class X4_PT_LODTools(bpy.types.Panel):
    bl_label = "LOD Tools"
    bl_idname = "X4_PT_lod_tools"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 6
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return not x4_mod_paths.is_universe_scene_context(context)

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        selected_meshes = [obj for obj in context.selected_objects if obj.type == 'MESH']

        box = layout.box()
        box.label(text="LOD Configuration", icon='SETTINGS')

        row = box.row(align=True)
        row.prop(scene, "x4_lod_distance", text="Offset")
        row.operator("x4.calculate_lod_distance", text="", icon='EYEDROPPER')

        box.separator()

        col = box.column(align=True)
        col.prop(scene, "x4_lod1_ratio", text="LOD1")
        col.prop(scene, "x4_lod2_ratio", text="LOD2")
        col.prop(scene, "x4_lod3_ratio", text="LOD3")

        box.separator()

        if selected_meshes:
            names = [obj.name for obj in selected_meshes]
            names_str = ", ".join(names)
            if len(names_str) > 40:
                names_str = names_str[:37] + "..."

            box.label(text=f"Target: {names_str}", icon='MESH_DATA')
            box.operator("x4.create_lods", icon='MOD_DECIM', text=f"Create LODs ({len(selected_meshes)})")
        else:
            box.label(text="No Mesh Selected", icon='ERROR')
            col = box.column()
            col.enabled = False
            col.operator("x4.create_lods", text="Create LODs")

classes = (
    X4_PT_MaterialTools,
    X4_PT_VertexDataTools,
    X4_PT_LODTools
) + x4_uv_tools.classes + x4_vertex_tools.classes + x4_lod_tools.classes

def register():
    try:
        bpy.types.Scene.x4_selected_paintmod = bpy.props.EnumProperty(
            name="Paintmod",
            description="Select a paintmod from the XML",
            items=x4_uv_tools.get_paintmods_callback
        )
        bpy.types.Scene.x4_paintmod_use_tfile_names = bpy.props.BoolProperty(
            name="Ingame Names (T-Files)",
            description="Display resolved ingame names from wares.xml and T-files alongside paintmod IDs",
            default=False
        )
        bpy.types.Scene.x4_paintmod_ship_class = bpy.props.EnumProperty(
            name="Pattern Class Scale",
            description="Ship class multiplier (U_pattern_class_scale from defaults.xml) for textured paintmods",
            items=[
                ('AUTO', "Auto (Detect Class)", "Automatically detect ship_s / ship_m / ship_l / ship_xl"),
                ('ship_s', "Ship S (1.0x)", "Small ships (scale = 1.0)"),
                ('ship_m', "Ship M (4.0x)", "Medium ships (scale = 4.0)"),
                ('ship_l', "Ship L (16.0x)", "Large ships (scale = 16.0)"),
                ('ship_xl', "Ship XL (32.0x)", "Extra-Large ships (scale = 32.0)"),
            ],
            default='AUTO'
        )
    except Exception as e:
        print(f"DEBUG: Paintmod Registration Error: {e}")

    try:
        x4_vertex_tools.register_properties()
    except Exception as e:
        print(f"DEBUG: Vertex Colorize Property Registration Error: {e}")

    for cls in classes:
        try:
            bpy.utils.register_class(cls)
        except Exception as e:
            print(f"DEBUG: Registration Error for {cls}: {e}")

def unregister():
    try:
        x4_vertex_tools.unregister_properties()
    except Exception:
        pass

    if hasattr(bpy.types.Scene, "x4_paintmod_use_tfile_names"):
        delattr(bpy.types.Scene, "x4_paintmod_use_tfile_names")
    if hasattr(bpy.types.Scene, "x4_paintmod_ship_class"):
        delattr(bpy.types.Scene, "x4_paintmod_ship_class")
    if hasattr(bpy.types.Scene, "x4_selected_paintmod"):
        delattr(bpy.types.Scene, "x4_selected_paintmod")

    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except: pass

if __name__ == "__main__":
    register()
