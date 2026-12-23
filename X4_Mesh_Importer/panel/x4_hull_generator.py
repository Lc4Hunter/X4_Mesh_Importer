import bpy
import bmesh
from bpy.types import Operator, Panel, PropertyGroup
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from mathutils import Vector

from .. import x4_mod_paths
from .. import x4_hull_core as hull_core
from . import x4_hull_presets as hull_presets


UI_CATEGORY = x4_mod_paths.MESH_UI_CATEGORY


def _is_hull_or_helper_object(ob, settings):
    if ob is None or ob.type != 'MESH':
        return True
    nl = ob.name.lower()
    if "_hull_" in nl or nl.endswith("_hull") or "_cutout" in nl:
        return True
    col_names = {c.name.lower() for c in ob.users_collection}
    hull_col_l = (settings.collection_name.strip() or "Hulls").lower()
    if hull_col_l in col_names or "hull_cutouts" in col_names:
        return True
    return False


def get_valid_target_meshes(context, settings):
    targets = []
    for ob in context.selected_objects:
        if ob.type == 'MESH' and not _is_hull_or_helper_object(ob, settings):
            targets.append(ob)
    if not targets and context.active_object is not None:
        ao = context.active_object
        if ao.type == 'MESH' and not _is_hull_or_helper_object(ao, settings):
            targets.append(ao)
    return targets


def _on_viewport_display_update(self, context):
    if context is None:
        return
    col_name = self.collection_name.strip() or "Hulls"
    col = bpy.data.collections.get(col_name)
    objs = list(col.all_objects) if col is not None else [o for o in bpy.data.objects if "_hull_" in o.name.lower()]
    for idx, o in enumerate(objs):
        if o.type == 'MESH':
            hull_core.apply_hull_object_display(o, self.viewport_display, fallback_idx=idx)

    if getattr(context, "screen", None) is not None:
        for area in context.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


class X4HullGenSettings(PropertyGroup):
    active_preset_label: StringProperty(
        name="Active Preset",
        default="Hull Presets",
    )
    active_preset_filepath: StringProperty(
        name="Active Preset Path",
        default="",
        subtype='FILE_PATH',
    )

    viewport_display: EnumProperty(
        name="Hull Display",
        description="Display generated Jolt convex hulls as Wireframes or as opaque Colored Blocks (does not alter scene viewport shading)",
        items=[
            ('WIRE', "Wireframe", "Display hulls as clean wireframes (Default)"),
            ('SOLID_BLOCKS', "Colored Blocks", "Display hulls as solid colored blocks like normal objects (works with Color -> Attribute, Material, and Object)"),
        ],
        default='WIRE',
        update=_on_viewport_display_update,
    )
    replace_existing: BoolProperty(
        name="Replace Existing Hulls",
        description="Automatically delete old '<part>_hull_*' objects of the selected part before generating new ones",
        default=True,
    )

    symmetry_mode: EnumProperty(
        name="Symmetry Mode",
        description="Creates identical mirrored hulls on Left and Right sides of the ship",
        items=[
            ('SMART', "Smart Mirror (Auto Asym)", "Detects symmetric hull areas for exact Left/Right mirrored twins while keeping asymmetric towers/attachments only on their side"),
            ('STRICT_POS', "Strict Mirror (+ to -)", "Decomposes +Axis half (Right/+X) and mirrors 1:1 onto -Axis (Left/-X)"),
            ('STRICT_NEG', "Strict Mirror (- to +)", "Decomposes -Axis half (Left/-X) and mirrors 1:1 onto +Axis (Right/+X)"),
            ('OFF', "Off (No Symmetry)", "Standard asymmetric decomposition across the whole mesh"),
        ],
        default='SMART',
    )
    symmetry_axis: EnumProperty(
        name="Symmetry Axis",
        description="Mirror plane normal axis (X = Left/Right in Blender & X4)",
        items=[
            ('X', "X (Left / Right)", "Mirror across X plane (X4 standard port/starboard)"),
            ('Y', "Y (Front / Back)", "Mirror across Y plane"),
            ('Z', "Z (Top / Bottom)", "Mirror across Z plane"),
        ],
        default='X',
    )
    symmetry_frame: EnumProperty(
        name="Center Plane",
        description="Reference origin for the symmetry mirror plane",
        items=[
            ('WORLD', "World Center (X=0)", "Use World 0-plane (ideal even if sub-parts have shifted local origins)"),
            ('LOCAL', "Object Origin", "Use the selected object's own local pivot origin"),
            ('BBOX', "Bounding Box Center", "Use geometric bounding-box center of the mesh"),
        ],
        default='WORLD',
    )
    symmetry_tolerance_pct: FloatProperty(
        name="Asym Tolerance (%)",
        description="Distance tolerance (% of ship diagonal) within which Left/Right surfaces count as symmetric despite minor triangulation differences",
        default=1.60,
        min=0.10,
        max=15.0,
        precision=2,
    )
    fuse_centerline: BoolProperty(
        name="Fuse Convex Centerline",
        description="Merges convex centerline parts (nose cones, spines, bridges) across X=0 into a single self-symmetric hull instead of splitting them down the middle",
        default=True,
    )

    max_hulls: IntProperty(
        name="Max Hulls",
        description="Maximum total convex hulls for this part (S: 12-24, M: 24-48, L: 64-128, XL: 128-256)",
        default=48,
        min=1,
        max=512,
    )
    max_verts_per_hull: IntProperty(
        name="Max Verts / Hull",
        description="Maximum vertices per single Jolt ConvexHullShape (Jolt Physics hard limit = 256; higher hugs curved hulls tighter without adding extra hulls)",
        default=96,
        min=12,
        max=256,
    )
    error_mode: EnumProperty(
        name="Precision Unit",
        description="Specify allowed surface overhang relative to ship diagonal (%) or in absolute meters",
        items=[
            ('PERCENT', "Relative (% of Ship)", "Scale-independent surface error threshold as % of part diagonal"),
            ('METERS', "Absolute (Meters)", "Exact maximum allowed phantom overhang in meters"),
        ],
        default='PERCENT',
    )
    concavity_pct: FloatProperty(
        name="Max Overhang (%)",
        description="Stop splitting once exterior hull-to-ship overhang is below this % of part diagonal (lower = tighter hull fit)",
        default=0.45,
        min=0.05,
        max=15.0,
        precision=2,
    )
    concavity_meters: FloatProperty(
        name="Max Overhang (m)",
        description="Stop splitting once exterior hull-to-ship overhang is below this distance in meters",
        default=0.50,
        min=0.01,
        max=100.0,
        precision=2,
    )
    search_quality: EnumProperty(
        name="Cut Angle Precision",
        description="How thoroughly diagonal and sloped cut angles are tested so hulls hug angled ship armor, wing roots, and corners",
        items=[
            ('FAST', "Fast (Main Axes Only)", "Tests mostly straight X/Y/Z cuts (fastest, best for boxy modules)"),
            ('BALANCED', "Balanced (Standard Angles)", "Tests straight axes plus major hull creases (good speed and fit)"),
            ('HIGH', "High (Follow Sloped Hulls)", "Tests sloped armor angles, wing valleys, and 45° chamfers (Recommended)"),
            ('ULTRA', "Ultra (Max Contour Fit)", "Tests the maximum number of diagonal and crease angles (slowest, tightest fit)"),
        ],
        default='HIGH',
    )
    oversplit_factor: FloatProperty(
        name="Shape Fit Effort (Oversplit)",
        description="Decomposes into N× finer micro-hulls first and optimally re-merges down to Max Hulls so small islands never waste hull budget",
        default=3.0,
        min=1.0,
        max=5.0,
        precision=1,
    )
    pocket_weight: FloatProperty(
        name="Hangar / Trench Depth",
        description="Extra priority given to opening recessed bays, weapon trenches, and deep pockets instead of sealing lids across them",
        default=0.75,
        min=0.0,
        max=1.5,
        precision=2,
    )

    apply_modifiers: BoolProperty(
        name="Apply Modifiers",
        description="Evaluate active Blender modifiers (Mirror, Array, Solidify, etc.) when reading mesh geometry",
        default=True,
    )
    separate_islands: BoolProperty(
        name="Separate Spaced Islands",
        description="Split spatially separated mesh pods/wings before cutting so air gaps are never bridged",
        default=True,
    )
    island_gap: FloatProperty(
        name="Island Merge Gap (m)",
        description="Kitbash sub-parts closer than this distance are grouped together; parts farther apart stay strictly separated",
        default=0.15,
        min=0.001,
        max=50.0,
        precision=2,
    )
    min_detail_pct: FloatProperty(
        name="Ignore Tiny Greebles (%)",
        description="Skip isolated micro-details smaller than this % of ship diagonal (0% = keep every tiny bolt/antenna)",
        default=0.50,
        min=0.0,
        max=10.0,
        precision=2,
    )
    protect_cutouts: BoolProperty(
        name="Carve Cutout Boxes",
        description="Automatically carve out any volume marked by helper boxes in the 'Hull_Cutouts' collection (or '*_cutout*')",
        default=True,
    )
    protect_x4_docks: BoolProperty(
        name="Auto-Protect X4 Docks",
        description="Automatically keep 'dockarea*', 'dockingbay*', and 'launchtube*' bounding boxes free of intruding hull walls",
        default=True,
    )

    coplanar_angle_deg: FloatProperty(
        name="Planar Simplify (°)",
        description="Dissolve nearly coplanar faces below this angle before vertex budgeting so flat armor plates stay clean",
        default=2.2,
        min=0.0,
        max=15.0,
        precision=1,
    )
    hull_margin: FloatProperty(
        name="Surface Offset (m)",
        description="Optional outward (+) or inward (-) surface offset in meters (0.00 = exact ship surface)",
        default=0.0,
        min=-2.0,
        max=2.0,
        precision=3,
    )
    min_thickness: FloatProperty(
        name="Min Hull Thickness (m)",
        description="Minimum 3D thickness given to flat 2D fins/plates so Jolt ConvexHull never fails or falls back to BoxShape",
        default=0.05,
        min=0.005,
        max=2.0,
        precision=3,
    )
    triangulate_output: BoolProperty(
        name="Triangulate Hulls",
        description="Triangulate generated convex hull faces for clean COLLADA / XUConverter export",
        default=True,
    )
    collection_name: StringProperty(
        name="Collection",
        description="Target collection for generated hulls (must be 'Hulls' for Egosoft EgoTools exporter)",
        default="Hulls",
    )
    name_template: StringProperty(
        name="Name Template",
        description="Naming pattern (? = part name, # = hull index; must be '?_hull_#' for XUConverter)",
        default="?_hull_#",
    )


class X4_HULLGEN_OT_Generate(Operator):
    bl_idname = "x4_hullgen.generate"
    bl_label = "Generate Jolt Hulls"
    bl_description = "Generate surface-accurate, symmetry-aware convex hulls for the selected X4 ship/part mesh(es)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = context.scene.x4_hullgen
        targets = get_valid_target_meshes(context, s)
        if not targets:
            self.report({'WARNING'}, "Select at least one ship/part Mesh object (not a hull itself).")
            return {'CANCELLED'}

        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        total_hulls = 0
        total_pairs = 0
        total_center = 0
        total_asym = 0
        all_min_v = 999999
        all_max_v = 0
        all_tot_v = 0
        worst_overhang = 0.0
        mean_overhang_acc = []
        total_time = 0.0
        all_created = []

        wm = context.window_manager
        wm.progress_begin(0, len(targets))
        try:
            for idx, ob in enumerate(targets):
                wm.progress_update(idx)
                res = hull_core.generate_hulls_for_object(context, ob, s)
                if res.get("error"):
                    self.report({'WARNING'}, res["error"])
                    continue
                n_h = res["hull_count"]
                total_hulls += n_h
                total_pairs += res["sym_pairs"]
                total_center += res["center_hulls"]
                total_asym += res["asym_hulls"]
                if n_h > 0:
                    all_min_v = min(all_min_v, res["min_verts"])
                    all_max_v = max(all_max_v, res["max_verts"])
                    all_tot_v += res["total_verts"]
                worst_overhang = max(worst_overhang, res["max_overhang_m"])
                mean_overhang_acc.append(res["mean_overhang_m"])
                total_time += res["elapsed_s"]
                all_created.extend(res["created_objects"])
        finally:
            wm.progress_end()

        if total_hulls == 0:
            self.report({'WARNING'}, "No hulls were generated.")
            return {'CANCELLED'}

        if s.symmetry_mode != 'OFF':
            sym_info = f"{total_pairs} L/R Mirror Pairs ({total_pairs * 2}) + {total_center} Center + {total_asym} Asym"
        else:
            sym_info = "Symmetry: Off"

        for o in context.selected_objects:
            o.select_set(False)
        for t in targets:
            t.select_set(True)
        context.view_layer.objects.active = targets[0]

        _on_viewport_display_update(s, context)

        self.report(
            {'INFO'},
            f"Generated {total_hulls} Jolt hulls ({sym_info}) in {total_time:.2f}s.",
        )
        return {'FINISHED'}


class X4_HULLGEN_OT_SelectHulls(Operator):
    bl_idname = "x4_hullgen.select_hulls"
    bl_label = "Select Hulls"
    bl_description = "Select all generated hulls belonging to the selected part(s)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = context.scene.x4_hullgen
        targets = get_valid_target_meshes(context, s)
        found = []
        if targets:
            for t in targets:
                found.extend(hull_core.find_existing_hulls_for_object(context, t, s.name_template))
        else:
            col = bpy.data.collections.get(s.collection_name.strip() or "Hulls")
            if col is not None:
                found = [o for o in col.all_objects if o.type == 'MESH']

        if not found:
            self.report({'WARNING'}, "No matching hull objects found.")
            return {'CANCELLED'}

        bpy.ops.object.select_all(action='DESELECT')
        for h in found:
            h.hide_set(False)
            h.select_set(True)
        context.view_layer.objects.active = found[0]
        self.report({'INFO'}, f"Selected {len(found)} hull object(s).")
        return {'FINISHED'}


class X4_HULLGEN_OT_DeleteHulls(Operator):
    bl_idname = "x4_hullgen.delete_hulls"
    bl_label = "Delete Hulls"
    bl_description = "Delete generated hulls for the selected part(s) (or selected hull objects themselves)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = context.scene.x4_hullgen
        targets = get_valid_target_meshes(context, s)
        to_delete = []
        if targets:
            for t in targets:
                to_delete.extend(hull_core.find_existing_hulls_for_object(context, t, s.name_template))
        else:
            to_delete = [o for o in context.selected_objects if o.type == 'MESH' and "_hull" in o.name.lower()]

        if not to_delete:
            self.report({'WARNING'}, "No hulls found to delete.")
            return {'CANCELLED'}

        count = len(to_delete)
        hull_core.delete_hull_objects(to_delete)
        self.report({'INFO'}, f"Deleted {count} hull object(s).")
        return {'FINISHED'}


X4_DOCK_CUTOUT_PRESETS = {
    'S_DOCK': ("s_dock_cutout_01", (40.0, 45.0, 30.0), "S-Dock (40×45×30m)"),
    'M_DOCK': ("m_dock_cutout_01", (115.0, 185.0, 115.0), "M-Dock (115×185×115m)"),
}


def _create_top_center_pivot_box_mesh(mesh_name, dim_x, dim_y, dim_z):
    hx = 0.5 * float(dim_x)
    hy = 0.5 * float(dim_y)
    dz = float(dim_z)

    bm = bmesh.new()
    v0 = bm.verts.new((-hx, -hy, -dz))
    v1 = bm.verts.new((hx, -hy, -dz))
    v2 = bm.verts.new((hx, hy, -dz))
    v3 = bm.verts.new((-hx, hy, -dz))
    v4 = bm.verts.new((-hx, -hy, 0.0))
    v5 = bm.verts.new((hx, -hy, 0.0))
    v6 = bm.verts.new((hx, hy, 0.0))
    v7 = bm.verts.new((-hx, hy, 0.0))

    bm.faces.new((v3, v2, v1, v0))
    bm.faces.new((v4, v5, v6, v7))
    bm.faces.new((v0, v1, v5, v4))
    bm.faces.new((v2, v3, v7, v6))
    bm.faces.new((v3, v0, v4, v7))
    bm.faces.new((v1, v2, v6, v5))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])

    me = bpy.data.meshes.new(mesh_name)
    bm.to_mesh(me)
    bm.free()
    me.update()
    return me


class X4_HULLGEN_OT_AddCutoutBox(Operator):
    bl_idname = "x4_hullgen.add_cutout_box"
    bl_label = "Add Hangar / Dock Cutout Box"
    bl_description = (
        "Creates a wireframe Carveout Box in 'Hull_Cutouts' with its Pivot at Top-Center (X/Y center, top of Z). "
        "Tip: Select a 'con_dockarea*' Empty or place the 3D Cursor on your deck before clicking"
    )
    bl_options = {'REGISTER', 'UNDO'}

    preset_type: EnumProperty(
        name="Cutout Type",
        items=[
            ('CUSTOM', "Custom Cutout Box", "Custom hangar/tunnel carveout box with Top-Center pivot"),
            ('S_DOCK', "X4 S-Dock (40×45×30m)", "Official X4 S-Dock bay carveout box (40×45×30m, Pivot Top-Center)"),
            ('M_DOCK', "X4 M-Dock (115×185×115m)", "Official X4 M-Dock bay carveout box (115×185×115m, Pivot Top-Center)"),
        ],
        default='CUSTOM',
    )

    def execute(self, context):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        cut_col = bpy.data.collections.get("Hull_Cutouts")
        if cut_col is None:
            cut_col = bpy.data.collections.new("Hull_Cutouts")
            context.scene.collection.children.link(cut_col)
        elif cut_col.name not in context.scene.collection.children:
            try:
                context.scene.collection.children.link(cut_col)
            except RuntimeError:
                pass

        ao = context.active_object
        loc = context.scene.cursor.location.copy()
        rot_euler = None

        if ao is not None and ao.type == 'EMPTY':
            loc = ao.matrix_world.translation.copy()
            rot_euler = ao.matrix_world.to_euler()

        if self.preset_type in X4_DOCK_CUTOUT_PRESETS:
            base_name, (dx, dy, dz), label_info = X4_DOCK_CUTOUT_PRESETS[self.preset_type]
        else:
            size = 15.0
            if ao is not None and ao.type == 'MESH':
                dims = ao.dimensions
                max_d = max(dims.x, dims.y, dims.z)
                if max_d > 0.5:
                    size = max(2.0, round(0.12 * max_d, 1))
            dx = dy = dz = size
            base_name = "hangar_cutout_01"
            label_info = f"Custom ({size:.1f}×{size:.1f}×{size:.1f}m)"

        me = _create_top_center_pivot_box_mesh(base_name, dx, dy, dz)
        box = bpy.data.objects.new(base_name, me)
        box.location = loc
        if rot_euler is not None:
            box.rotation_euler = rot_euler
        box.display_type = 'WIRE'
        box.show_all_edges = True
        box.show_in_front = True
        box.color = (1.0, 0.22, 0.22, 0.45)
        box["x4_hull_cutout"] = self.preset_type
        hull_core.mark_cutout_box_skipexport(box)

        cut_col.objects.link(box)

        for o in context.selected_objects:
            o.select_set(False)
        box.select_set(True)
        context.view_layer.objects.active = box

        self.report(
            {'INFO'},
            f"Added '{box.name}' [{label_info}, Pivot Top-Center] in 'Hull_Cutouts'.",
        )
        return {'FINISHED'}


class X4_PT_HullGenerator(Panel):
    bl_label = "Jolt Hull Tools"
    bl_idname = "X4_PT_hull_generator"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 7
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return not x4_mod_paths.is_universe_scene_context(context)

    def draw(self, context):
        layout = self.layout
        if not hasattr(context.scene, "x4_hullgen"):
            layout.label(text="Waiting for addon reload...", icon='INFO')
            return

        s = context.scene.x4_hullgen
        targets = get_valid_target_meshes(context, s)

        pbox = layout.box()
        prow = pbox.row(align=True)
        preset_lbl = hull_presets.get_active_preset_display_label(context)
        prow.menu("X4_HULLGEN_MT_Presets", text=preset_lbl, icon='PRESET')
        prow.operator("x4_hullgen.preset_add", text="", icon='ADD')
        op_del = prow.operator("x4_hullgen.preset_add", text="", icon='REMOVE')
        op_del.remove_active = True

        srow = pbox.row(align=True)
        srow.enabled = hull_presets.resolve_active_preset_filepath(context) is not None
        srow.operator("x4_hullgen.preset_save_current", text="Save current preset", icon='FILE_TICK')

        tbox = layout.box()
        if targets:
            t0 = targets[0]
            bb = [Vector(c) for c in t0.bound_box]
            diag = (bb[6] - bb[0]).length
            lbl = f"{t0.name} ({diag:.1f}m)" if len(targets) == 1 else f"{len(targets)} parts selected ({t0.name}...)"
            tbox.label(text=lbl, icon='MESH_ICOSPHERE')
        else:
            tbox.label(text="Select a Ship / Part Mesh", icon='INFO')

        vrow = tbox.row(align=True)
        vrow.prop(s, "viewport_display", expand=True)

        mbox = layout.box()

        mbox.label(text="Symmetry (Left / Right):", icon='MOD_MIRROR')
        scol = mbox.column(align=True)
        scol.prop(s, "symmetry_mode", text="Mode")
        if s.symmetry_mode != 'OFF':
            arow = scol.row(align=True)
            arow.prop(s, "symmetry_axis", text="Axis")
            arow.prop(s, "symmetry_frame", text="")
            if s.symmetry_mode == 'SMART':
                scol.prop(s, "symmetry_tolerance_pct", slider=True)
            scol.prop(s, "fuse_centerline")

        mbox.separator(factor=0.6)

        mbox.label(text="Hull Precision & Limits:", icon='SNAP_ON')
        dcol = mbox.column(align=True)
        dcol.prop(s, "max_hulls")
        dcol.prop(s, "max_verts_per_hull")
        dcol.separator(factor=0.3)
        dcol.prop(s, "error_mode", text="Threshold")
        if s.error_mode == 'METERS':
            dcol.prop(s, "concavity_meters")
        else:
            dcol.prop(s, "concavity_pct", slider=True)
        dcol.separator(factor=0.3)
        dcol.prop(s, "search_quality", text="Cut Angles")
        dcol.prop(s, "oversplit_factor", slider=True)
        dcol.prop(s, "pocket_weight", slider=True)

        mbox.separator(factor=0.6)

        mbox.label(text="Islands & Hangar Protection:", icon='CUBE')
        fcol = mbox.column(align=True)
        fcol.prop(s, "apply_modifiers")
        fcol.prop(s, "separate_islands")
        if s.separate_islands:
            fcol.prop(s, "island_gap")
        fcol.prop(s, "min_detail_pct", slider=True)
        fcol.separator(factor=0.3)
        fcol.prop(s, "protect_x4_docks")
        fcol.prop(s, "protect_cutouts")
        fcol.separator(factor=0.2)
        drow = fcol.row(align=True)
        op_s = drow.operator("x4_hullgen.add_cutout_box", text="S-Dock Box", icon='MESH_CUBE')
        op_s.preset_type = 'S_DOCK'
        op_m = drow.operator("x4_hullgen.add_cutout_box", text="M-Dock Box", icon='MESH_CUBE')
        op_m.preset_type = 'M_DOCK'
        op_c = fcol.operator("x4_hullgen.add_cutout_box", text="Custom Cutout Box", icon='CUBE')
        op_c.preset_type = 'CUSTOM'

        mbox.separator(factor=0.6)

        mbox.label(text="Jolt Output & Naming:", icon='EXPORT')
        ocol = mbox.column(align=True)
        ocol.prop(s, "coplanar_angle_deg", slider=True)
        ocol.prop(s, "hull_margin")
        ocol.prop(s, "min_thickness")
        ocol.prop(s, "triangulate_output")
        ocol.separator(factor=0.3)
        ocol.prop(s, "collection_name")
        ocol.prop(s, "name_template")

        abox = layout.box()
        abox.prop(s, "replace_existing")
        grow = abox.row(align=True)
        grow.scale_y = 1.5
        grow.enabled = bool(targets)
        grow.operator("x4_hullgen.generate", text="Generate Jolt Hulls", icon='MOD_MESHDEFORM')

        urow = abox.row(align=True)
        urow.operator("x4_hullgen.select_hulls", text="Select Hulls", icon='RESTRICT_SELECT_OFF')
        urow.operator("x4_hullgen.delete_hulls", text="Delete Hulls", icon='TRASH')


classes = (
    X4HullGenSettings,
    X4_HULLGEN_OT_Generate,
    X4_HULLGEN_OT_SelectHulls,
    X4_HULLGEN_OT_DeleteHulls,
    X4_HULLGEN_OT_AddCutoutBox,
    X4_PT_HullGenerator,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.x4_hullgen = PointerProperty(type=X4HullGenSettings)


def unregister():
    if hasattr(bpy.types.Scene, "x4_hullgen"):
        del bpy.types.Scene.x4_hullgen
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

