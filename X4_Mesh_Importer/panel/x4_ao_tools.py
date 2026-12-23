import addon_utils
import bpy
from bpy.app.handlers import persistent

from .. import x4_mod_paths
from .. import x4_ao_occluders as ao_occluders
from .. import x4_ao_core as ao_core


UI_CATEGORY = x4_mod_paths.MESH_UI_CATEGORY
_CURRENT_SCHEMA_VERSION = 2

_PROP_GUARD = False
_SAVED_VIEWPORT_SHADING = {}


def _get_active_target_channels(scene):
    mode = getattr(scene, "x4_aogen_view_mode", 'SHADER')
    if mode == 'AO':
        return 'AO'
    if mode == 'DIRT':
        return 'DIRT'
    return 'BOTH'


def _apply_viewport_inspect_mode(context, mode):
    if context is None or getattr(context, "screen", None) is None:
        return

    target_objs, in_edit_mode = ao_occluders.get_target_mesh_objects(context)

    if mode in {'AO', 'DIRT'} and target_objs and getattr(context.scene, "x4_aogen_live_update", True):
        attr_check = "ao" if mode == 'AO' else "dirt"
        missing_attr = any(
            (o.data is not None and hasattr(o.data, "color_attributes") and attr_check not in o.data.color_attributes)
            for o in target_objs
        )
        if missing_attr and ao_core.has_valid_cache_for_objects(target_objs, target_channels=mode):
            ao_core.apply_cached_shaping_to_targets(
                context, target_objs=target_objs, in_edit_mode=in_edit_mode, commit=False
            )

    target_attr_name = None
    if mode == 'AO':
        target_attr_name = "ao"
    elif mode == 'DIRT':
        target_attr_name = "dirt"
    elif mode == 'SHADER':
        target_attr_name = "col"

    if target_attr_name:
        for obj in target_objs:
            me = obj.data
            if me is not None and hasattr(me, "color_attributes"):
                ca = me.color_attributes.get(target_attr_name)
                if ca is not None:
                    try:
                        me.color_attributes.active_color = ca
                    except Exception:
                        pass

    for area in context.screen.areas:
        if area.type != 'VIEW_3D':
            continue
        for space in area.spaces:
            if space.type != 'VIEW_3D':
                continue
            shading = space.shading
            ptr = space.as_pointer()

            if mode in {'AO', 'DIRT'}:
                if ptr not in _SAVED_VIEWPORT_SHADING:
                    _SAVED_VIEWPORT_SHADING[ptr] = (
                        shading.type,
                        shading.light,
                        shading.color_type,
                    )
                shading.type = 'SOLID'
                shading.light = 'FLAT'
                shading.color_type = 'VERTEX'
            else:
                saved = _SAVED_VIEWPORT_SHADING.pop(ptr, None)
                if saved is not None:
                    shading.type, shading.light, shading.color_type = saved
                else:
                    if shading.type == 'SOLID' and shading.light == 'FLAT' and shading.color_type == 'VERTEX':
                        shading.type = 'MATERIAL'
                        shading.light = 'STUDIO'
                        shading.color_type = 'MATERIAL'
        area.tag_redraw()


def _on_view_mode_update(self, context):
    if _PROP_GUARD:
        return
    _apply_viewport_inspect_mode(context, self.x4_aogen_view_mode)


def _on_shaping_param_update(self, context):
    if _PROP_GUARD or context is None:
        return
    if not getattr(self, "x4_aogen_live_update", True):
        return
    target_objs, in_edit_mode = ao_occluders.get_target_mesh_objects(context)
    if not target_objs:
        return
    target_ch = _get_active_target_channels(self)
    if ao_core.has_valid_cache_for_objects(target_objs, target_channels=target_ch):
        ao_core.apply_cached_shaping_to_targets(
            context, target_objs=target_objs, in_edit_mode=in_edit_mode, commit=False
        )


def _on_auto_scale_toggle(self, context):
    global _PROP_GUARD
    if _PROP_GUARD or context is None:
        return
    if self.x4_aogen_auto_scale:
        objs, _ = ao_occluders.get_target_mesh_objects(context)
        if objs:
            _PROP_GUARD = True
            try:
                self.x4_aogen_distance = ao_occluders.estimate_auto_ao_distance(objs)
                self.x4_aogen_dirt_noise_scale = ao_occluders.estimate_auto_noise_scale(objs)
            finally:
                _PROP_GUARD = False
            _on_shaping_param_update(self, context)


class X4_AOGEN_OT_AutoDistance(bpy.types.Operator):
    bl_idname = "x4_aogen.auto_distance"
    bl_label = "Auto Distance from Mesh Size"
    bl_description = "Calibrates full-hull AO ray distance (~11% of ship diagonal) and 3D Dirt noise scale from the selected mesh bounding box"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        global _PROP_GUARD
        objs, _ = ao_occluders.get_target_mesh_objects(context)
        if not objs:
            self.report({'WARNING'}, "No Mesh object selected.")
            return {'CANCELLED'}

        auto_dist = ao_occluders.estimate_auto_ao_distance(objs)
        auto_noise_scale = ao_occluders.estimate_auto_noise_scale(objs)

        _PROP_GUARD = True
        try:
            context.scene.x4_aogen_distance = auto_dist
            context.scene.x4_aogen_dirt_noise_scale = auto_noise_scale
        finally:
            _PROP_GUARD = False

        _on_shaping_param_update(context.scene, context)
        self.report(
            {'INFO'},
            f"Calibrated AO Distance = {auto_dist:.2f} m, Dirt Noise Scale = {auto_noise_scale:.2f} m.",
        )
        return {'FINISHED'}


class X4_AOGEN_OT_Generate(bpy.types.Operator):
    bl_idname = "x4_aogen.generate"
    bl_label = "Generate AO / Dirt"
    bl_description = "Raytraces and synthesizes seamless X4 'ao' and/or 'dirt' vertex color attributes on the selected mesh(es)"
    bl_options = {'REGISTER', 'UNDO'}

    commit_immediately: bpy.props.BoolProperty(default=False, options={'HIDDEN'})

    def execute(self, context):
        n_meshes, n_loops, skipped_occ, elapsed, err = ao_core.run_full_ao_dirt_generation(
            context, commit=self.commit_immediately
        )
        if err:
            self.report({'WARNING'}, err)
            return {'CANCELLED'}

        scene = context.scene
        if scene.x4_aogen_view_mode in {'AO', 'DIRT'}:
            _apply_viewport_inspect_mode(context, scene.x4_aogen_view_mode)

        target_ch = _get_active_target_channels(scene)
        ch_label = {
            'AO': "'ao'",
            'DIRT': "'dirt'",
            'BOTH': "'ao' + 'dirt'",
        }.get(target_ch, "'ao' + 'dirt'")

        dist_used = scene.x4_aogen_distance
        skip_note = f", {skipped_occ} helper/ref meshes filtered" if skipped_occ > 0 else ""
        self.report(
            {'INFO'},
            f"Generated {ch_label} on {n_meshes} mesh(es) ({n_loops:,} corners, dist={dist_used:.1f}m) via {scene.x4_aogen_engine} in {elapsed:.2f}s{skip_note}.",
        )
        return {'FINISHED'}


class X4_AOGEN_OT_Commit(bpy.types.Operator):
    bl_idname = "x4_aogen.commit"
    bl_label = "Apply / Commit"
    bl_description = "Finalizes the current live-updated AO / Dirt values as the new baseline"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        objs, in_edit = ao_occluders.get_target_mesh_objects(context)
        if not objs:
            self.report({'WARNING'}, "No Mesh object selected.")
            return {'CANCELLED'}

        n_upd, err = ao_core.apply_cached_shaping_to_targets(
            context, target_objs=objs, in_edit_mode=in_edit, commit=True
        )
        if err:
            self.report({'WARNING'}, err)
            return {'CANCELLED'}
        if n_upd == 0:
            self.report({'WARNING'}, "Nothing cached to commit — click Generate first.")
            return {'CANCELLED'}

        ao_core.clear_bake_cache({o.data.name for o in objs if o.data is not None})
        self.report({'INFO'}, f"Committed AO / Dirt attributes on {n_upd} mesh(es).")
        return {'FINISHED'}


class X4_AOGEN_OT_RestoreOriginal(bpy.types.Operator):
    bl_idname = "x4_aogen.restore_original"
    bl_label = "Restore Pre-Bake"
    bl_description = "Reverts uncommitted AO / Dirt changes back to the mesh's original state before generating"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        restored = ao_core.restore_original_channels(context)
        if restored > 0:
            self.report({'INFO'}, f"Restored original pre-bake vertex attributes on {restored} mesh(es).")
        else:
            self.report({'INFO'}, "No uncommitted preview state to restore on selected mesh(es).")
        return {'FINISHED'}


class X4_PT_DirtAndAOTools(bpy.types.Panel):
    bl_label = "Dirt and AO Tools"
    bl_idname = "X4_PT_dirt_and_ao_tools"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 5
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return not x4_mod_paths.is_universe_scene_context(context)

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        if not hasattr(scene, "x4_aogen_engine"):
            layout.label(text="Waiting for addon reload...", icon='INFO')
            return

        objs, in_edit_mode = ao_occluders.get_target_mesh_objects(context)
        view_mode = scene.x4_aogen_view_mode
        target_ch = _get_active_target_channels(scene)

        vbox = layout.box()
        vhdr = vbox.row(align=True)
        vhdr.label(text="Viewport Settings", icon='RESTRICT_VIEW_OFF')
        vhdr.prop(
            scene,
            "x4_aogen_live_update",
            text="Live Update",
            toggle=True,
            icon='HIDE_OFF' if scene.x4_aogen_live_update else 'HIDE_ON',
        )
        vrow = vbox.row(align=True)
        vrow.prop(scene, "x4_aogen_view_mode", expand=True)

        if not objs:
            vbox.label(text="No Mesh Selected", icon='ERROR')
        else:
            if in_edit_mode:
                lbl = f"Edit Mode: {objs[0].name}" if len(objs) == 1 else f"Edit Mode ({len(objs)} Meshes)"
                vbox.label(text=lbl, icon='EDITMODE_HLT')
                vbox.prop(scene, "x4_aogen_edit_selected_only", text="Selected Faces Only")
            else:
                names = ", ".join(o.name for o in objs)
                if len(names) > 34:
                    names = names[:31] + "..."
                total_l = sum(len(o.data.loops) for o in objs if o.data)
                vbox.label(text=f"{names} ({total_l:,} corners)", icon='MESH_DATA')

        rbox = layout.box()
        rbox.label(text="Raytracing & Scale", icon='SHADING_RENDERED')
        rbox.prop(scene, "x4_aogen_engine", text="Engine")
        if scene.x4_aogen_engine == 'CYCLES':
            rbox.prop(scene, "x4_aogen_cycles_device", text="Device")

        rbox.prop(scene, "x4_aogen_samples", text="Rays / Samples")
        rbox.prop(scene, "x4_aogen_occluder_scope", text="Occluders")
        rbox.prop(scene, "x4_aogen_seamless_transitions", text="Seamless Transitions (3D Weld)")

        rbox.separator(factor=0.3)
        rbox.prop(scene, "x4_aogen_auto_scale", text="Auto Scale to Ship Size (S / M / L / XL)")

        eff_ao_dist = (
            ao_occluders.estimate_auto_ao_distance(objs)
            if (scene.x4_aogen_auto_scale and objs)
            else scene.x4_aogen_distance
        )
        eff_noise_sc = (
            ao_occluders.estimate_auto_noise_scale(objs)
            if (scene.x4_aogen_auto_scale and objs)
            else scene.x4_aogen_dirt_noise_scale
        )

        if scene.x4_aogen_auto_scale:
            info = rbox.row(align=True)
            info.scale_y = 0.85
            if objs:
                if view_mode == 'DIRT':
                    info.label(text=f"Auto AO Radius: {eff_ao_dist:.1f} m  |  Noise: {eff_noise_sc:.1f} m", icon='DRIVER_DISTANCE')
                else:
                    info.label(text=f"Auto AO Radius: {eff_ao_dist:.1f} m", icon='DRIVER_DISTANCE')
            else:
                info.label(text="Select a mesh to compute Auto Scale", icon='INFO')
        else:
            drow = rbox.row(align=True)
            drow.prop(scene, "x4_aogen_distance", text="AO Distance (m)")
            drow.operator("x4_aogen.auto_distance", text="", icon='DRIVER_DISTANCE')

        params = ao_core.extract_scene_params(scene, target_objs=objs)
        has_cache = ao_core.has_valid_cache_for_objects(objs, target_channels=target_ch)
        ray_stale = has_cache and ao_core.is_cache_ray_params_stale(objs, params, target_channels=target_ch)

        abox = layout.box()
        if ray_stale:
            srow = abox.row(align=True)
            srow.scale_y = 0.85
            srow.label(text="Ray/Scale settings changed — click Re-Bake", icon='FILE_REFRESH')
        elif has_cache:
            srow = abox.row(align=True)
            srow.scale_y = 0.85
            srow.label(text="Cache active — Live Update ready", icon='CHECKMARK')

        gen_row = abox.row(align=True)
        gen_row.scale_y = 1.35
        gen_row.enabled = bool(objs)
        if view_mode == 'AO':
            gen_lbl = "Re-Bake AO" if has_cache else "Generate AO"
        elif view_mode == 'DIRT':
            gen_lbl = "Re-Bake Dirt" if has_cache else "Generate Dirt"
        else:
            gen_lbl = "Re-Bake AO & Dirt" if has_cache else "Generate AO & Dirt"
        op_gen = gen_row.operator("x4_aogen.generate", text=gen_lbl, icon='RENDER_STILL')
        op_gen.commit_immediately = False

        any_cache = (
            ao_core.has_valid_cache_for_objects(objs, target_channels='AO')
            or ao_core.has_valid_cache_for_objects(objs, target_channels='DIRT')
        )
        sub_row = abox.row(align=True)
        sub_row.enabled = bool(objs) and any_cache
        sub_row.operator("x4_aogen.commit", text="Commit / Apply", icon='CHECKMARK')
        sub_row.operator("x4_aogen.restore_original", text="Revert", icon='LOOP_BACK')

        if view_mode == 'AO':
            aobox = layout.box()
            aobox.label(text="AO Settings ('ao')", icon='SHADING_SOLID')
            col = aobox.column(align=True)
            col.prop(scene, "x4_aogen_ao_strength", text="AO Strength", slider=True)
            col.prop(scene, "x4_aogen_ao_gamma", text="Contrast / Gamma", slider=True)
            col.prop(scene, "x4_aogen_ao_min_floor", text="Shadow Floor (Min)", slider=True)
            col.prop(scene, "x4_aogen_ao_white_clip", text="White Clip (Open Hull)", slider=True)
            aobox.separator(factor=0.3)
            col2 = aobox.column(align=True)
            col2.prop(scene, "x4_aogen_ao_cavity_boost", text="Seam / Cavity Boost", slider=True)
            col2.prop(scene, "x4_aogen_ao_smooth_steps", text="Smooth Gradient Steps")
            aobox.prop(scene, "x4_aogen_ao_blend_mode", text="Blend")

        elif view_mode == 'DIRT':
            dtbox = layout.box()
            dtbox.label(text="Dirt Settings ('dirt')", icon='BRUSH_DATA')

            eff_dirt_d = eff_ao_dist * scene.x4_aogen_dirt_radius_ratio
            dtbox.prop(
                scene,
                "x4_aogen_dirt_radius_ratio",
                text=f"Dirt Pocket Ratio ({eff_dirt_d:.1f}m)",
                slider=True,
            )

            col = dtbox.column(align=True)
            col.prop(scene, "x4_aogen_dirt_strength", text="Dirt Strength", slider=True)
            col.prop(scene, "x4_aogen_dirt_threshold", text="Clean Hull Cutoff", slider=True)
            col.prop(scene, "x4_aogen_dirt_contrast", text="Contrast", slider=True)
            col.prop(scene, "x4_aogen_dirt_max_cap", text="Max Dirt Cap", slider=True)

            dtbox.separator(factor=0.3)
            dtbox.label(text="Geometry & Smooth Falloff:", icon='MOD_SMOOTH')
            gcol = dtbox.column(align=True)
            gcol.prop(scene, "x4_aogen_dirt_cavity_weight", text="Concave Seam Focus", slider=True)
            gcol.prop(scene, "x4_aogen_dirt_edge_wipe", text="Outer Ridge Wipe / Wear", slider=True)
            gcol.prop(scene, "x4_aogen_dirt_smooth_steps", text="Smooth Gradient Steps")

            dtbox.separator(factor=0.3)
            dtbox.label(text="3D Grime Breakup & Flow:", icon='FORCE_TURBULENCE')
            ncol = dtbox.column(align=True)
            ncol.prop(scene, "x4_aogen_dirt_noise_amount", text="3D Grime Noise", slider=True)
            nrow = ncol.row(align=True)
            if not scene.x4_aogen_auto_scale:
                nrow.prop(scene, "x4_aogen_dirt_noise_scale", text="Scale (m)")
            nrow.prop(scene, "x4_aogen_dirt_noise_seed", text="Seed")

            bcol = dtbox.column(align=True)
            bcol.prop(scene, "x4_aogen_dirt_underside_bias", text="Underside Bias (-Z)", slider=True)
            bcol.prop(scene, "x4_aogen_dirt_aft_bias", text="Aft / Exhaust Bias (-Y)", slider=True)

            dtbox.prop(scene, "x4_aogen_dirt_blend_mode", text="Blend")


_SCENE_PROPS = (
    "x4_aogen_view_mode",
    "x4_aogen_live_update",
    "x4_aogen_edit_selected_only",
    "x4_aogen_engine",
    "x4_aogen_cycles_device",
    "x4_aogen_samples",
    "x4_aogen_seamless_transitions",
    "x4_aogen_auto_scale",
    "x4_aogen_distance",
    "x4_aogen_dirt_radius_ratio",
    "x4_aogen_occluder_scope",
    "x4_aogen_ao_strength",
    "x4_aogen_ao_gamma",
    "x4_aogen_ao_min_floor",
    "x4_aogen_ao_white_clip",
    "x4_aogen_ao_cavity_boost",
    "x4_aogen_ao_smooth_steps",
    "x4_aogen_ao_blend_mode",
    "x4_aogen_dirt_strength",
    "x4_aogen_dirt_threshold",
    "x4_aogen_dirt_cavity_weight",
    "x4_aogen_dirt_edge_wipe",
    "x4_aogen_dirt_noise_amount",
    "x4_aogen_dirt_noise_scale",
    "x4_aogen_dirt_noise_seed",
    "x4_aogen_dirt_underside_bias",
    "x4_aogen_dirt_aft_bias",
    "x4_aogen_dirt_contrast",
    "x4_aogen_dirt_max_cap",
    "x4_aogen_dirt_smooth_steps",
    "x4_aogen_dirt_blend_mode",
    "x4_aogen_schema_version",
)


def migrate_scene_to_v2(scene):
    global _PROP_GUARD
    if scene is None:
        return
    if int(getattr(scene, "x4_aogen_schema_version", 0)) >= _CURRENT_SCHEMA_VERSION:
        return

    had_v1_props = ("x4_aogen_distance" in scene) or ("x4_aogen_ao_smooth_steps" in scene)
    _PROP_GUARD = True
    try:
        if had_v1_props:
            scene.x4_aogen_auto_scale = True
            scene.x4_aogen_seamless_transitions = True
            scene.x4_aogen_ao_gamma = 1.00
            scene.x4_aogen_ao_min_floor = 0.02
            scene.x4_aogen_ao_white_clip = 0.99
            scene.x4_aogen_ao_cavity_boost = 0.12
            scene.x4_aogen_ao_smooth_steps = 3
            scene.x4_aogen_dirt_threshold = 0.08
            scene.x4_aogen_dirt_cavity_weight = 0.40
            scene.x4_aogen_dirt_noise_amount = 0.30
            scene.x4_aogen_dirt_contrast = 1.05
            scene.x4_aogen_dirt_max_cap = 0.96
            scene.x4_aogen_dirt_smooth_steps = 3
        scene.x4_aogen_schema_version = _CURRENT_SCHEMA_VERSION
    finally:
        _PROP_GUARD = False


@persistent
def _on_blend_load_post(_dummy):
    for sc in bpy.data.scenes:
        migrate_scene_to_v2(sc)


def register_properties():
    bpy.types.Scene.x4_aogen_view_mode = bpy.props.EnumProperty(
        name="Viewport Settings",
        description="Switch 3D Viewport between Shaded material view, AO-View, and Dirt-View",
        items=[
            ('SHADER', "Shaded", "Normal Material / Viewport shading"),
            ('AO', "AO-View", "Flat unlit grayscale preview and settings for the 'ao' Color Attribute"),
            ('DIRT', "Dirt-View", "Flat unlit grayscale preview and settings for the 'dirt' Color Attribute"),
        ],
        default='SHADER',
        update=_on_view_mode_update,
    )
    bpy.types.Scene.x4_aogen_live_update = bpy.props.BoolProperty(
        name="Live Update",
        description="Immediately update mesh 'ao' / 'dirt' attributes when tweaking sliders using the cached raybake",
        default=True,
    )
    bpy.types.Scene.x4_aogen_edit_selected_only = bpy.props.BoolProperty(
        name="Selected Faces Only",
        description="In Edit Mode, only modify selected faces/vertices while preserving existing colors on unselected geometry",
        default=True,
        update=_on_shaping_param_update,
    )

    bpy.types.Scene.x4_aogen_engine = bpy.props.EnumProperty(
        name="Engine",
        description="Raytracing backend used to sample hemisphere occlusion",
        items=[
            ('CYCLES', "Cycles Vertex Bake (Fast CPU/GPU)", "Uses Blender 3.5 native Cycles VERTEX_COLORS AO baking with smooth welded normals"),
            ('BVH', "BVH Raycast (No Engine Switch)", "Pure geometry BVHTree raycaster on welded 3D vertices (never leaves EEVEE/Solid mode)"),
        ],
        default='CYCLES',
    )
    bpy.types.Scene.x4_aogen_cycles_device = bpy.props.EnumProperty(
        name="Cycles Device",
        description="Compute device used during Cycles Vertex AO baking",
        items=[
            ('AUTO', "Auto (GPU if enabled)", "Automatically use GPU if configured in Blender Preferences > System, otherwise CPU"),
            ('CPU', "CPU", "Force multi-threaded CPU baking"),
            ('GPU', "GPU", "Request GPU compute baking"),
        ],
        default='AUTO',
    )
    bpy.types.Scene.x4_aogen_samples = bpy.props.IntProperty(
        name="Samples",
        description="Number of hemisphere rays / Cycles AO samples (24-32 = fast & smooth, 64-128 = ultra quality)",
        default=32,
        min=4,
        max=256,
    )
    bpy.types.Scene.x4_aogen_seamless_transitions = bpy.props.BoolProperty(
        name="Seamless Transitions (3D Weld)",
        description="Virtually welds split/unwelded 3D seam vertices and consolidates shading across sharp edges so polygon transitions are 100% continuous",
        default=True,
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_auto_scale = bpy.props.BoolProperty(
        name="Auto Scale to Ship Size",
        description="Automatically scales AO ray distance (~11% of ship diagonal) and 3D Dirt noise scale to match the selected S / M / L / XL mesh dimensions",
        default=True,
        update=_on_auto_scale_toggle,
    )
    bpy.types.Scene.x4_aogen_distance = bpy.props.FloatProperty(
        name="AO Distance",
        description="Manual occlusion ray distance in meters (used when Auto Scale is unchecked)",
        default=25.0,
        min=0.05,
        max=5000.0,
        step=100,
        precision=2,
    )
    bpy.types.Scene.x4_aogen_dirt_radius_ratio = bpy.props.FloatProperty(
        name="Dirt Pocket Ratio",
        description="Multiplier relative to AO Distance for tight Dirt pocket trapping (lower = grime focuses more tightly in narrow recesses)",
        default=0.30,
        min=0.05,
        max=1.00,
        precision=2,
    )
    bpy.types.Scene.x4_aogen_occluder_scope = bpy.props.EnumProperty(
        name="Occluder Scope",
        description="Which objects cast contact shadows onto the target mesh(es) (collision, Jolt hulls, wreck, mismatched LODs, clones, glass, decals, and FX are always excluded automatically)",
        items=[
            ('SMART_SCENE', "Smart Scene (X4 Auto-Filter)", "Attached visible hull/detail parts cast contact shadows while collision, Jolt hulls, wreck, LODs, glass/FX, and separate reference clones are excluded"),
            ('SELECTED', "Selected Meshes Only", "Only currently selected mesh objects occlude one another"),
            ('SELF_ONLY', "Self Only (Isolated)", "Each mesh only occludes itself without cross-part shadows"),
        ],
        default='SMART_SCENE',
    )

    bpy.types.Scene.x4_aogen_ao_strength = bpy.props.FloatProperty(
        name="AO Strength",
        description="Overall Ambient Occlusion intensity (100% = physical X4 calibration)",
        default=100.0,
        min=0.0,
        max=150.0,
        subtype='PERCENTAGE',
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_ao_gamma = bpy.props.FloatProperty(
        name="AO Contrast / Gamma",
        description="Midtone falloff curve (1.00 = natural linear-to-sRGB physical curve, >1.0 deepens midtones)",
        default=1.00,
        min=0.30,
        max=3.00,
        precision=2,
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_ao_min_floor = bpy.props.FloatProperty(
        name="Shadow Floor",
        description="Minimum sRGB brightness in the deepest occluded pockets",
        default=0.02,
        min=0.00,
        max=0.80,
        precision=2,
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_ao_white_clip = bpy.props.FloatProperty(
        name="White Clip",
        description="Values above this threshold reach pure 1.0 (#FFFFFF) on open outer surfaces",
        default=0.99,
        min=0.50,
        max=1.00,
        precision=2,
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_ao_cavity_boost = bpy.props.FloatProperty(
        name="Seam / Cavity Boost",
        description="Subtle welded concave groove emphasis",
        default=0.12,
        min=0.00,
        max=1.00,
        precision=2,
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_ao_smooth_steps = bpy.props.IntProperty(
        name="Smooth Gradient Steps",
        description="Distance-weighted welded Laplacian diffusion passes for silky-smooth polygon transitions without hard edges",
        default=3,
        min=0,
        max=12,
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_ao_blend_mode = bpy.props.EnumProperty(
        name="AO Blend Mode",
        description="How generated AO combines with any pre-existing 'ao' attribute on the mesh",
        items=[
            ('REPLACE', "Replace", "Overwrite 'ao' with the newly generated occlusion"),
            ('MULTIPLY', "Multiply with Existing", "Multiply generated AO onto existing 'ao' values"),
            ('DARKEN', "Darken Only (Min)", "Only darken where generated AO is darker than existing 'ao'"),
        ],
        default='REPLACE',
        update=_on_shaping_param_update,
    )

    bpy.types.Scene.x4_aogen_dirt_strength = bpy.props.FloatProperty(
        name="Dirt Strength",
        description="Overall grime / age accumulation intensity",
        default=100.0,
        min=0.0,
        max=180.0,
        subtype='PERCENTAGE',
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_dirt_threshold = bpy.props.FloatProperty(
        name="Clean Hull Cutoff",
        description="Linear shelter cutoff below which exposed outer hull surfaces stay completely clean (0.0)",
        default=0.08,
        min=0.00,
        max=0.70,
        precision=2,
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_dirt_cavity_weight = bpy.props.FloatProperty(
        name="Concave Seam Focus",
        description="Balance between tight pocket occlusion and welded concave seam curvature",
        default=0.40,
        min=0.00,
        max=1.00,
        precision=2,
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_dirt_edge_wipe = bpy.props.FloatProperty(
        name="Outer Ridge Wipe / Wear",
        description="Positive values keep exposed convex outer spines/ridges cleaner; negative values add outer edge wear",
        default=0.35,
        min=-1.00,
        max=1.00,
        precision=2,
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_dirt_noise_amount = bpy.props.FloatProperty(
        name="3D Grime Noise",
        description="Organic 3D object-space multi-octave noise breakup (evaluated on welded 3D positions — zero UV or patch seams)",
        default=0.30,
        min=0.00,
        max=1.00,
        precision=2,
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_dirt_noise_scale = bpy.props.FloatProperty(
        name="Noise Scale (m)",
        description="Manual 3D grime patch size in meters (used when Auto Scale is unchecked)",
        default=10.0,
        min=0.10,
        max=2000.0,
        precision=2,
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_dirt_noise_seed = bpy.props.IntProperty(
        name="Noise Seed",
        description="Random seed for 3D procedural grime variation",
        default=42,
        min=0,
        max=99999,
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_dirt_underside_bias = bpy.props.FloatProperty(
        name="Underside Bias (-Z)",
        description="Accumulates extra grime on downward-facing and lower hull surfaces",
        default=0.12,
        min=-0.50,
        max=1.00,
        precision=2,
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_dirt_aft_bias = bpy.props.FloatProperty(
        name="Aft / Exhaust Bias (-Y)",
        description="Accumulates extra soot/grime toward the rear (-Y thruster/engine section) of the ship",
        default=0.12,
        min=-0.50,
        max=1.00,
        precision=2,
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_dirt_contrast = bpy.props.FloatProperty(
        name="Dirt Contrast",
        description="Sharpness of grime falloff from deep recesses outward",
        default=1.05,
        min=0.30,
        max=3.00,
        precision=2,
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_dirt_max_cap = bpy.props.FloatProperty(
        name="Max Dirt Cap",
        description="Maximum sRGB dirt value",
        default=0.96,
        min=0.10,
        max=1.00,
        precision=2,
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_dirt_smooth_steps = bpy.props.IntProperty(
        name="Smooth Gradient Steps",
        description="Distance-weighted welded Laplacian diffusion passes for soft organic grime transitions",
        default=3,
        min=0,
        max=12,
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_dirt_blend_mode = bpy.props.EnumProperty(
        name="Dirt Blend Mode",
        description="How generated Dirt combines with any pre-existing 'dirt' attribute on the mesh",
        items=[
            ('REPLACE', "Replace", "Overwrite 'dirt' with the newly generated grime mask"),
            ('MAX', "Lighten / Max", "Keep whichever dirt value is stronger (existing vs generated)"),
            ('ADD', "Add", "Add generated dirt onto existing 'dirt' values"),
            ('MULTIPLY', "Multiply", "Multiply generated dirt with existing 'dirt' values"),
        ],
        default='REPLACE',
        update=_on_shaping_param_update,
    )
    bpy.types.Scene.x4_aogen_schema_version = bpy.props.IntProperty(
        name="Schema Version",
        default=_CURRENT_SCHEMA_VERSION,
        options={'HIDDEN'},
    )


def unregister_properties():
    ao_core.clear_bake_cache()
    _SAVED_VIEWPORT_SHADING.clear()
    for prop in _SCENE_PROPS:
        if hasattr(bpy.types.Scene, prop):
            delattr(bpy.types.Scene, prop)


classes = (
    X4_AOGEN_OT_AutoDistance,
    X4_AOGEN_OT_Generate,
    X4_AOGEN_OT_Commit,
    X4_AOGEN_OT_RestoreOriginal,
    X4_PT_DirtAndAOTools,
)


def register():
    try:
        loaded_default, loaded_state = addon_utils.check("X4_AO_Generator")
        if loaded_state or loaded_default:
            addon_utils.disable("X4_AO_Generator", default_set=True)
    except Exception:
        pass

    register_properties()
    for cls in classes:
        bpy.utils.register_class(cls)
    if _on_blend_load_post not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_blend_load_post)
    for sc in getattr(bpy.data, "scenes", ()):
        migrate_scene_to_v2(sc)


def unregister():
    if _on_blend_load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_blend_load_post)
    unregister_properties()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

