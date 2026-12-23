import bpy
from .. import x4_mod_paths
from . import cluster_backdrop
from . import object_tools
from . import universe_index
from .operators import (
    find_target_sector_object,
    get_combined_sector_name,
)

UI_CATEGORY = x4_mod_paths.SECTOR_UI_CATEGORY


def _draw_active_region_inspector(layout, obj):
    sp = obj.x4sc_spline
    box_active = layout.box()
    if not sp.is_x4_spline:
        if obj.type == 'CURVE':
            box_active.label(text=f"Curve: {obj.name}", icon='OUTLINER_OB_CURVE')
            box_active.operator("x4sc.convert_to_x4_spline", icon='SHADERFX')
        return

    icon = 'OUTLINER_OB_CURVE' if obj.type == 'CURVE' else 'MESH_UVSPHERE'
    box_active.label(text=f"Active [{sp.boundary_shape}]: {obj.name}", icon=icon)
    box_active.prop(sp, "region_name")
    box_active.prop(sp, "region_kind")

    if sp.boundary_shape == 'SPLINETUBE':
        box_active.prop(sp, "tube_radius")
        box_active.operator("x4sc.flip_spline_direction", icon='ARROW_LEFTRIGHT')
    elif sp.boundary_shape == 'SPHERE':
        box_active.prop(sp, "volume_radius")
    elif sp.boundary_shape == 'CYLINDER':
        col_dim = box_active.column(align=True)
        col_dim.prop(sp, "volume_radius")
        col_dim.prop(sp, "volume_height")
    elif sp.boundary_shape == 'BOX':
        box_active.prop(sp, "volume_box_size")

    box_active.prop(sp, "invert_boundary")
    box_active.prop(sp, "falloff_preset")
    col_fo = box_active.column(align=True)
    col_fo.prop(sp, "falloff_radial_steps")
    col_fo.prop(sp, "falloff_lateral_steps")

    box_noise = box_active.box()
    box_noise.label(text="Region & Noise:", icon='FORCE_TURBULENCE')
    box_noise.prop(sp, "region_density")
    col_n = box_noise.column(align=True)
    col_n.prop(sp, "noisescale")
    col_n.prop(sp, "seed")
    row_nv = box_noise.row(align=True)
    row_nv.prop(sp, "minnoisevalue")
    row_nv.prop(sp, "maxnoisevalue")

    if not sp.invert_boundary:
        box_neb = box_active.box()
        box_neb.prop(sp, "include_nebula", icon='VOLUME_DATA')
        if sp.include_nebula:
            box_neb.prop(sp, "nebula_color")
            row_d = box_neb.row(align=True)
            row_d.prop(sp, "local_density")
            row_d.prop(sp, "uniform_density")
            box_neb.prop(sp, "fog_distance")
            box_neb.prop(sp, "background_fog")
            box_neb.prop(sp, "resources")
        elif sp.region_kind in ('ASTEROIDS', 'HAZARD'):
            box_neb.prop(sp, "nebula_color")

        box_vf = box_active.box()
        box_vf.prop(sp, "include_volumetric", icon='MOD_FLUIDSIM')
        if sp.include_volumetric:
            if getattr(sp, "volumetric_medium_custom", "").strip():
                box_vf.prop(sp, "volumetric_medium_custom", text="Medium (XML)")
            else:
                box_vf.prop(sp, "volumetric_medium")
            if getattr(sp, "volumetric_texture_custom", "").strip():
                box_vf.prop(sp, "volumetric_texture_custom", text="Texture (XML)")
            else:
                box_vf.prop(sp, "volumetric_texture")
            box_vf.prop(sp, "volumetric_size")
            row_vf = box_vf.row(align=True)
            row_vf.prop(sp, "volumetric_density")
            row_vf.prop(sp, "volumetric_multiplier")
            box_vf.prop(sp, "volumetric_sizevariation")
        if sp.region_kind in ('NEBULA', 'MIXED', 'HAZARD') or sp.include_nebula or sp.include_volumetric:
            box_vf.prop(sp, "show_cloud_preview")
            if sp.show_cloud_preview:
                box_vf.prop(sp, "preview_cloud_count")

        box_ast = box_active.box()
        box_ast.prop(sp, "asteroid_group", icon='MESH_ICOSPHERE')
        if sp.region_kind == 'ASTEROIDS' or sp.asteroid_group != 'NONE':
            box_ast.prop(sp, "show_asteroid_preview")
            if sp.show_asteroid_preview:
                row_ast = box_ast.row(align=True)
                row_ast.prop(sp, "preview_asteroid_count")
                row_ast.prop(sp, "preview_asteroid_scale")


class X4SC_PT_GeneralSettingsPanel(bpy.types.Panel):
    bl_label = "General Settings"
    bl_idname = "X4SC_PT_GeneralSettingsPanel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 1

    @classmethod
    def poll(cls, context):
        return x4_mod_paths.is_sector_scene_context(context)

    def draw(self, context):
        layout = self.layout
        props = context.scene.x4sc_props

        box = layout.box()
        box.label(text="X4 Data Paths:", icon='FILE_FOLDER')
        box.prop(props, "x4_game_root")
        box.prop(props, "x4_mod_root")

        box_exp = layout.box()
        box_exp.label(text="Target Mod & Sector Export:", icon='EXPORT')
        box_exp.prop(props, "target_mod_enum", text="")
        if props.target_mod_enum == "__CUSTOM__" or (props.x4_target_mod_root.strip() and props.target_mod_enum == "__NONE__"):
            box_exp.prop(props, "x4_target_mod_root", text="Folder")
        if props.target_mod_error:
            box_exp.label(text=props.target_mod_error, icon='ERROR')

        box_exp.prop(props, "file_prefix", text="XML Prefix")

        sec_obj = find_target_sector_object(context)
        if sec_obj is not None:
            z_count = sum(1 for ch in sec_obj.children if ch.get("x4sc_zone"))
            g_count = sum(
                1
                for ch in sec_obj.children if ch.get("x4sc_zone")
                for gch in ch.children if hasattr(gch, "x4sc_gate") and gch.x4sc_gate.is_gate_connection
            )
            r_count = sum(
                1 for o in context.scene.objects
                if o.type in ('CURVE', 'MESH') and hasattr(o, "x4sc_spline") and o.x4sc_spline.is_x4_spline
            )
            box_exp.label(
                text=f"{sec_obj.name}: {z_count} Zone(s), {g_count} Gate(s), {r_count} Region(s)",
                icon='FILE_TICK',
            )

        row_exp_btn = box_exp.row(align=True)
        row_exp_btn.scale_y = 1.45
        row_exp_btn.enabled = bool(props.resolve_target_mod_dir()) and not bool(props.target_mod_error) and sec_obj is not None
        row_exp_btn.operator("x4sc.export_sector_to_mod", text="Export Sector", icon='EXPORT')

        box_imp = layout.box()
        row_imp_hdr = box_imp.row(align=True)
        row_imp_hdr.label(text="Import Sector:", icon='IMPORT')
        row_imp_hdr.operator("x4sc.refresh_universe_targets", text="", icon='FILE_REFRESH')
        if not universe_index.has_configured_data_roots(context.scene):
            box_imp.label(text="Set Unpacked Game or Mod Location above.", icon='INFO')
        else:
            box_imp.prop(props, "import_cluster", text="Cluster")
            if props.import_cluster and props.import_cluster != "__NONE__":
                box_imp.prop(props, "import_sector", text="Sector")
                box_imp.prop(props, "load_backdrop_on_import")
                row_ibtn = box_imp.row()
                row_ibtn.scale_y = 1.25
                row_ibtn.operator("x4sc.import_sector", text="Import Sector", icon='IMPORT')

        box_bd = layout.box()
        box_bd.label(text="Cluster & Planet View (No Clipping):", icon='WORLD')
        has_bd = cluster_backdrop.has_loaded_backdrop(context.scene)
        native_active = cluster_backdrop.is_native_cluster_anticlip_active(context.scene)
        native_objs = [] if has_bd else cluster_backdrop.find_existing_native_cluster_objects(context.scene)

        if has_bd:
            root_bd = bpy.data.objects.get(cluster_backdrop.BACKDROP_ROOT_NAME)
            cref = root_bd.get("x4sc_cluster_ref", "Cluster") if root_bd else "Cluster"
            box_bd.label(text=f"Active Backdrop: {cref}", icon='CHECKMARK')
            box_bd.prop(props, "backdrop_scale", text="Optical Scale")
            box_bd.prop(props, "lock_backdrop_selection")
            row_bops = box_bd.row(align=True)
            row_bops.operator("x4sc.load_cluster_backdrop", text="Reload", icon='FILE_REFRESH')
            row_bops.operator("x4sc.remove_cluster_backdrop", text="Remove", icon='TRASH')
        elif native_active or native_objs:
            if native_active:
                box_bd.label(text="Native Cluster: Anti-Clip Active", icon='CHECKMARK')
                box_bd.prop(props, "backdrop_scale", text="Optical Scale")
                box_bd.operator("x4sc.toggle_cluster_anticlip", text="Restore 1:1 Cluster Scale", icon='LOOP_BACK')
            else:
                box_bd.label(text=f"Native Cluster Detected ({len(native_objs)} objs)", icon='INFO')
                box_bd.operator("x4sc.toggle_cluster_anticlip", text="Enable Anti-Clip Cluster View", icon='VIEWZOOM')
        else:
            row_lbd = box_bd.row()
            row_lbd.scale_y = 1.2
            row_lbd.operator("x4sc.load_cluster_backdrop", text="Load Cluster Backdrop", icon='WORLD')


class X4SC_PT_Panel(bpy.types.Panel):
    bl_label = "X4 Sector Customizer"
    bl_idname = "X4SC_PT_Panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 2

    @classmethod
    def poll(cls, context):
        return x4_mod_paths.is_sector_scene_context(context)

    def draw(self, context):
        layout = self.layout
        props = context.scene.x4sc_props
        combined = get_combined_sector_name(props)

        box_basic = layout.box()
        box_basic.label(text="Basic-Sector Setup", icon='MESH_CIRCLE')
        box_basic.prop(props, "cluster_name")
        box_basic.prop(props, "sector_name")
        box_basic.label(text=f"Collection: {combined}", icon='OUTLINER_COLLECTION')
        box_basic.prop(props, "sector_size_km")

        row_btn = box_basic.row()
        row_btn.scale_y = 1.4
        row_btn.operator("x4sc.create_sector_layout", icon='ADD')

        box_vp = layout.box()
        box_vp.label(text="Viewport & Nebula Display", icon='VIEW3D')
        box_vp.prop(props, "region_preview_quality", text="Detail")
        box_vp.prop(props, "lock_region_selection")
        box_vp.operator("x4sc.set_preview_shading", icon='SHADING_TEXTURE')
        box_vp.separator()
        row_clip = box_vp.row(align=True)
        row_clip.prop(props, "viewport_clip_start", text="Start")
        row_clip.prop(props, "viewport_clip_end", text="End")
        box_vp.operator("x4sc.apply_viewport_settings", icon='RESTRICT_VIEW_OFF')


class X4SC_PT_ZonesPanel(bpy.types.Panel):
    bl_label = "Sector Zones"
    bl_idname = "X4SC_PT_ZonesPanel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 3

    @classmethod
    def poll(cls, context):
        return x4_mod_paths.is_sector_scene_context(context)

    def draw(self, context):
        layout = self.layout
        props = context.scene.x4sc_props
        sector_obj = find_target_sector_object(context)

        box = layout.box()
        if sector_obj is None:
            box.label(text="Create a Sector Layout first.", icon='INFO')
            return

        box.label(text=f"Parent Sector: {sector_obj.name}", icon='MESH_CIRCLE')
        row_zname = box.row(align=True)
        row_zname.prop(props, "zone_custom_name", text="Next")
        row_zname.operator("x4sc.refresh_zone_suggestion", text="", icon='FILE_REFRESH')
        box.prop(props, "zone_at_cursor")
        box.prop(props, "zone_display_size")

        row_btn = box.row()
        row_btn.scale_y = 1.3
        row_btn.operator("x4sc.create_zone", text="Add New Zone", icon='EMPTY_AXIS')


class X4SC_PT_GatesPanel(bpy.types.Panel):
    bl_label = "Sector Gates"
    bl_idname = "X4SC_PT_GatesPanel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 4

    @classmethod
    def poll(cls, context):
        return x4_mod_paths.is_sector_scene_context(context)

    def draw(self, context):
        layout = self.layout
        props = context.scene.x4sc_props
        sector_obj = find_target_sector_object(context)

        box_gate = layout.box()
        if sector_obj is None:
            box_gate.label(text="Create a Sector Layout first.", icon='INFO')
        else:
            active_zone = object_tools.find_active_zone(context)
            if active_zone is not None:
                box_gate.label(text=f"Zone: {active_zone.name}", icon='MESH_TORUS')
            else:
                box_gate.label(text="Select a Zone to create a Gate", icon='INFO')

            grid_cat = box_gate.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
            grid_cat.prop(props, "gate_category", expand=True)

            cat_labels = {
                'GATE': ("Gate Type", "Create Gate"),
                'ACCELERATOR': ("Accelerator Type", "Create Accelerator"),
                'SH_ENTRY': ("SH Entry Type", "Create SH Entry"),
                'SH_EXIT': ("SH Exit Type", "Create SH Exit"),
            }
            macro_label, btn_text = cat_labels.get(props.gate_category, ("Gate Type", "Create Gate"))
            box_gate.prop(props, "gate_macro_type", text=macro_label)

            row_gate = box_gate.row()
            row_gate.scale_y = 1.3
            row_gate.operator("x4sc.create_gate", text=btn_text, icon='ADD')

        conn_obj, gate_obj = object_tools.find_active_gate_connection(context)
        if conn_obj is not None:
            xg = conn_obj.x4sc_gate
            is_sh = object_tools.is_superhighway_connection(conn_obj, gate_obj)
            box_target = layout.box()
            row_hdr = box_target.row(align=True)
            row_hdr.label(text=f"Target: {conn_obj.name}", icon='LINKED')
            row_hdr.operator("x4sc.refresh_universe_targets", text="", icon='FILE_REFRESH')
            if gate_obj is not None:
                box_target.label(text=f"Object: {gate_obj.name}", icon='OBJECT_DATA')

            if not universe_index.has_configured_data_roots(context.scene):
                box_target.label(text="Set Game or Mod path in General Settings.", icon='INFO')
            else:
                box_target.prop(xg, "target_cluster", text="Cluster")
                if xg.target_cluster and xg.target_cluster != "__NONE__":
                    box_target.prop(xg, "target_sector", text="Sector")
                    if xg.target_sector and xg.target_sector != "__NONE__":
                        if is_sh:
                            zones_with_sh = universe_index.get_zones_with_sh(context.scene, xg.target_sector)
                            if not zones_with_sh:
                                box_target.label(text="no Zones with Superhighways found", icon='INFO')
                            else:
                                box_target.prop(xg, "target_zone", text="Zone")
                                if xg.target_zone and xg.target_zone != "__NONE__":
                                    sh_txt = xg.target_gate_conn or "(no Superhighway found)"
                                    box_target.label(text=f"Target SH: {sh_txt}", icon='CURVE_PATH')
                                    sh_info = universe_index.get_sh_endpoint_info(context.scene, xg.target_zone)
                                    if sh_info is not None and not universe_index.is_existing_sh_link_for_connection(conn_obj, sh_info):
                                        box_warn = box_target.box()
                                        box_warn.label(
                                            text=f"Already connected ({sh_info['source']} clusters.xml):",
                                            icon='ERROR',
                                        )
                                        box_warn.label(text=f"-> {sh_info['other_sector_label']}")
                                        box_warn.label(text=f"   {sh_info['sh_macro']}")
                        else:
                            zones_with_gates = universe_index.get_zones_with_gates(context.scene, xg.target_sector)
                            if not zones_with_gates:
                                box_target.label(text="no Zones with Gates found", icon='INFO')
                            else:
                                box_target.prop(xg, "target_zone", text="Zone")
                                if xg.target_zone and xg.target_zone != "__NONE__":
                                    gate_txt = xg.target_gate_conn or "(no Gate found)"
                                    box_target.label(text=f"Target Gate: {gate_txt}", icon='MESH_TORUS')
                                    link_info = universe_index.get_existing_gate_connection(
                                        context.scene, xg.target_zone_conn, xg.target_gate_conn
                                    )
                                    if link_info is not None and not universe_index.is_existing_link_for_connection(conn_obj, link_info):
                                        box_warn = box_target.box()
                                        box_warn.label(
                                            text=f"Already connected ({link_info['source']} galaxy.xml):",
                                            icon='ERROR',
                                        )
                                        box_warn.label(text=f"-> {link_info['other_sector_label']}")
                                        box_warn.label(text=f"   {link_info['other_gate_conn']}")


class X4SC_UL_XmlSplines(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        if self.layout_type in {'DEFAULT', 'COMPACT'}:
            row = layout.row(align=True)
            row.prop(item, "selected", text="")
            title = f"{item.region_name} ({item.comment_hint})" if item.comment_hint else item.region_name
            ic = 'CURVE_BEZCURVE' if item.shape_label == 'Spline' else 'MESH_UVSPHERE'
            row.label(text=title, icon=ic)

            info_parts = [f"[{item.shape_label}]"]
            if item.boundary_count > 1:
                info_parts.append(f"{item.boundary_count}x")
            if item.invert_count > 0:
                info_parts.append(f"{item.invert_count}cut")
            info_parts.append(f"r={item.radius_m / 1000.0:.0f}km")
            if item.point_count > 0:
                info_parts.append(f"{item.point_count}p")
            sub = row.row()
            sub.alignment = 'RIGHT'
            sub.label(text=" ".join(info_parts))
        elif self.layout_type == 'GRID':
            layout.alignment = 'CENTER'
            layout.label(text=item.region_name, icon='CURVE_BEZCURVE')


class X4SC_PT_SplinePanel(bpy.types.Panel):
    bl_label = "Spline & Region XML"
    bl_idname = "X4SC_PT_SplinePanel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 5
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return x4_mod_paths.is_sector_scene_context(context)

    def draw(self, context):
        layout = self.layout
        props = context.scene.x4sc_props

        box_disp = layout.box()
        box_disp.label(text="Nebula & Spline Display:", icon='SHADING_RENDERED')
        box_disp.prop(props, "region_preview_quality", text="Quality")
        box_disp.prop(props, "lock_region_selection")

        box_samples = layout.box()
        box_samples.label(text="Sample Spline Nebulae:", icon='CURVE_BEZCURVE')
        box_samples.prop(props, "spline_sample_type", text="")
        box_samples.prop(props, "spline_spawn_at_cursor")
        row_create = box_samples.row()
        row_create.scale_y = 1.3
        row_create.operator("x4sc.create_sample_spline", icon='ADD')

        obj = context.active_object
        if obj is not None and (obj.type == 'CURVE' or (obj.type == 'MESH' and obj.x4sc_spline.is_x4_spline)):
            _draw_active_region_inspector(layout, obj)

        box_xml = layout.box()
        box_xml.label(text="Load Regions from XML:", icon='FILEBROWSER')
        row_path = box_xml.row(align=True)
        row_path.prop(props, "spline_xml_path", text="")
        row_path.operator("x4sc.browse_region_xml", text="", icon='FILE_FOLDER')
        row_path.operator("x4sc.scan_region_xml", text="", icon='FILE_REFRESH')
        box_xml.prop(props, "xml_splines_only")

        item_count = len(props.xml_spline_items)
        if item_count > 0:
            selected_count = sum(1 for it in props.xml_spline_items if it.selected)
            box_xml.label(text=f"Found {item_count} Region(s) ({selected_count} checked):")
            box_xml.template_list(
                "X4SC_UL_XmlSplines",
                "",
                props,
                "xml_spline_items",
                props,
                "xml_spline_index",
                rows=5,
            )
            row_sel = box_xml.row(align=True)
            op_all = row_sel.operator("x4sc.toggle_xml_spline_selection", text="All")
            op_all.mode = 'ALL'
            op_none = row_sel.operator("x4sc.toggle_xml_spline_selection", text="None")
            op_none.mode = 'NONE'

            row_imp = box_xml.row()
            row_imp.scale_y = 1.3
            btn_imp_label = f"Import Checked ({selected_count})" if selected_count > 0 else "Import Highlighted Region"
            row_imp.operator("x4sc.import_selected_xml_splines", text=btn_imp_label, icon='IMPORT')
        elif props.spline_xml_path.strip():
            box_xml.label(text="No matching regions found in XML.", icon='INFO')

        total_regions = sum(
            1 for o in bpy.data.objects
            if o.type in ('CURVE', 'MESH') and o.x4sc_spline.is_x4_spline
        )
        box_io = layout.box()
        box_io.label(text=f"Export X4 Region XML ({total_regions} Boundaries):", icon='FILE_TEXT')
        box_io.prop(props, "spline_export_selected_only")
        row_exp = box_io.row()
        row_exp.scale_y = 1.3
        row_exp.enabled = total_regions > 0
        row_exp.operator("x4sc.export_spline_regions", icon='EXPORT')


class X4SC_PT_RegionVolumePanel(bpy.types.Panel):
    bl_label = "Region Volumes (Sphere / Cyl / Box)"
    bl_idname = "X4SC_PT_RegionVolumePanel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 6
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return x4_mod_paths.is_sector_scene_context(context)

    def draw(self, context):
        layout = self.layout
        props = context.scene.x4sc_props

        box_vol = layout.box()
        box_vol.label(text="Volume Presets:", icon='MESH_UVSPHERE')
        box_vol.prop(props, "region_sample_shape", text="")
        box_vol.prop(props, "spline_spawn_at_cursor")
        row_btn = box_vol.row()
        row_btn.scale_y = 1.3
        row_btn.operator("x4sc.create_region_volume", icon='ADD')


class X4SC_PT_ObjectsPanel(bpy.types.Panel):
    bl_label = "Sector Objects (Dummies)"
    bl_idname = "X4SC_PT_ObjectsPanel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 7
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return x4_mod_paths.is_sector_scene_context(context)

    def draw(self, context):
        layout = self.layout
        props = context.scene.x4sc_props

        box_add = layout.box()
        box_add.label(text="Quick Place Dummies:", icon='EMPTY_AXIS')
        box_add.prop(props, "dummy_asset_type", text="")
        row_add = box_add.row()
        row_add.scale_y = 1.3
        row_add.operator("x4sc.add_sector_dummy", icon='ADD')
        box_add.prop(props, "show_drop_lines")

        obj = context.active_object
        if obj is not None and obj.x4sc_asset.is_x4_asset:
            ax = obj.x4sc_asset
            box_sel = layout.box()
            box_sel.label(text=f"Selected: {obj.name} ({ax.asset_kind})", icon='OBJECT_DATA')
            box_sel.prop(ax, "macro_ref")
            box_sel.prop(ax, "xml_rel_path")
            box_sel.prop(ax, "target_sector")
            if ax.has_real_mesh:
                box_sel.prop(ax, "show_dummy_proxy")

        box_bg = layout.box()
        box_bg.label(text="Background Model Loader:", icon='IMPORT')
        if not props.x4_game_root.strip():
            box_bg.label(text="Set Unpacked Game in General Settings", icon='INFO')
        status_txt = object_tools.get_loader_status_text()
        if status_txt:
            box_bg.label(text=status_txt, icon='TIME')
        row_load = box_bg.row()
        row_load.scale_y = 1.25
        row_load.operator("x4sc.load_background_models", icon='FILE_REFRESH')
        box_bg.operator("x4sc.toggle_all_proxies", icon='MOD_MESHDEFORM')

        asset_count = sum(1 for o in context.scene.objects if o.x4sc_asset.is_x4_asset)
        box_exp = layout.box()
        row_exp = box_exp.row()
        row_exp.enabled = asset_count > 0
        row_exp.operator("x4sc.export_zone_objects_xml", text=f"Export Objects XML ({asset_count})", icon='EXPORT')


classes = (
    X4SC_UL_XmlSplines,
    X4SC_PT_GeneralSettingsPanel,
    X4SC_PT_Panel,
    X4SC_PT_ZonesPanel,
    X4SC_PT_GatesPanel,
    X4SC_PT_SplinePanel,
    X4SC_PT_RegionVolumePanel,
    X4SC_PT_ObjectsPanel,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
