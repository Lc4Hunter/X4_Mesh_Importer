bl_info = {
    "name": "X4 Foundation Tools",
    "author": "Lc4Hunter and Gemini",
    "version": (4, 0, 0),
    "blender": (3, 5, 0),
    "location": "File > Import, Object Menu",
    "category": "Import-Export",
}

import bpy
import importlib

sub_modules = [
    "x4_mod_paths",
    "x4_universe_core",
    "x4_mesh_import_master",
    "x4_class_parser",
    "x4_galaxy_import",
    "x4_cluster_import",
    "x4_sector_import",
    "x4_gateconnection_import",
    "x4_geometry_import",
    "x4_jcs_import",
    "x4_hull_core",
    "x4_ao_occluders",
    "x4_ao_core",
    "x4_material_import",
    "x4_vertex_extractor",
    "x4_light_importer",
    "x4_xml_import",
    "x4_emitter_import",
    "x4_ani_parser",
    "x4_ani_import",
    "x4_uvani_import",
    "x4_soundani_import",
    "x4_waypoint_import",
    "x4_finalize_import",
    "panel.x4_mod_locations",
    "panel.x4_mesh_panel",
    "panel.x4_ao_tools",
    "panel.x4_multimat_tools",
    "panel.x4_lod_tools",
    "panel.x4_hull_presets",
    "panel.x4_hull_generator",
    "panel.x4_mesh_scaler",
    "panel.x4_preview_renderer",
    "panel.x4_universe_panel",
    "panel.x4_xref_tools",
    "panel.x4_diff_tools",
    "sector_tools",
    "better_egosoft_exporter",
]

def get_vertex_layers(self, context):
    items = []
    obj = context.scene.pix
    if obj and obj.type == 'MESH' and obj.data.vertex_colors:
        for i, layer in enumerate(obj.data.vertex_colors):
            items.append((layer.name, layer.name, f"Layer: {layer.name}"))

    if not items:
        items.append(('NONE', 'No layers found', 'Please select a mesh with vertex colors'))

    return items

def register():
    bpy.types.Scene.x4_current_xml_path = bpy.props.StringProperty(name="X4 XML Path", default="")
    bpy.types.Scene.x4_current_root_path = bpy.props.StringProperty(name="X4 Root Path", default="")
    bpy.types.Scene.x4_current_macro_class = bpy.props.StringProperty(name="X4 Macro Class", default="")
    bpy.types.Scene.x4_import_animations = bpy.props.BoolProperty(name="Import Animations", default=True)
    bpy.types.Scene.x4_restore_sharp_edges = bpy.props.BoolProperty(name="Restore Sharp Edges", default=True)
    bpy.types.Scene.x4_import_lods = bpy.props.BoolProperty(name="Import LODs", default=False)

    bpy.types.Scene.pix = bpy.props.PointerProperty(
        name="Object",
        type=bpy.types.Object,
        poll=lambda self, obj: obj.type == 'MESH'
    )

    bpy.types.Scene.filtteri = bpy.props.EnumProperty(
        name="Source Layer",
        items=get_vertex_layers
    )

    bpy.types.Scene.kohde = bpy.props.EnumProperty(
        name="Target Layer",
        items=get_vertex_layers
    )

    source_items = [
        ('0', 'Red', 'Extract Red'),
        ('1', 'Green', 'Extract Green'),
        ('2', 'Blue', 'Extract Blue')
    ]
    bpy.types.Scene.source_channel = bpy.props.EnumProperty(
        name="Source Color", items=source_items, default='0'
    )

    target_items = [
        ('0', 'Red', 'Write to Red'),
        ('1', 'Green', 'Write to Green'),
        ('2', 'Blue', 'Write to Blue'),
        ('RGB', 'RGB (All)', 'Write to all channels'),
        ('RGB_INV', 'RGB (Inverted)', 'Write inverted to all channels')
    ]
    bpy.types.Scene.target_channel = bpy.props.EnumProperty(
        name="Target Color", items=target_items, default='0'
    )

    bpy.types.Scene.x4_lod_distance = bpy.props.FloatProperty(
        name="LOD Offset",
        default=50.0,
        min=0.0
    )

    bpy.types.Scene.x4_lod1_ratio = bpy.props.FloatProperty(name="LOD1 Ratio", default=0.7, min=0.0, max=1.0)
    bpy.types.Scene.x4_lod2_ratio = bpy.props.FloatProperty(name="LOD2 Ratio", default=0.4, min=0.0, max=1.0)
    bpy.types.Scene.x4_lod3_ratio = bpy.props.FloatProperty(name="LOD3 Ratio", default=0.1, min=0.0, max=1.0)

    bpy.types.Scene.x4_import_ref_animations = bpy.props.BoolProperty(
        name="Import Ref Animations",
        description="Import animation data associated with Xrefs",
        default=False
    )

    for mod_name in sub_modules:
        full_mod_name = f"{__package__}.{mod_name}"
        try:
            mod = importlib.import_module(full_mod_name)
            importlib.reload(mod)
            if hasattr(mod, "register"):
                mod.register()
        except Exception as e:
            print(f"ERROR loading {mod_name}: {e}")

def unregister():
    for mod_name in reversed(sub_modules):
        full_mod_name = f"{__package__}.{mod_name}"
        try:
            mod = importlib.import_module(full_mod_name)
            if hasattr(mod, "unregister"):
                mod.unregister()
        except:
            pass

    props_to_del = [
        "x4_current_xml_path",
        "x4_current_root_path",
        "x4_current_macro_class",
        "x4_import_animations",
        "x4_import_ref_animations",
        "x4_restore_sharp_edges",
        "x4_import_lods",
        "pix",
        "filtteri",
        "kohde",
        "source_channel",
        "target_channel",
        "x4_lod_distance",
        "x4_lod1_ratio",
        "x4_lod2_ratio",
        "x4_lod3_ratio"
    ]

    for prop in props_to_del:
        if hasattr(bpy.types.Scene, prop):
            delattr(bpy.types.Scene, prop)

if __name__ == "__main__":
    register()
