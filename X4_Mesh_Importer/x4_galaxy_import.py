import bpy
from . import x4_universe_core as ucore


def _remove_collection_recursive(col):
    if col is None:
        return
    for child_col in list(col.children):
        _remove_collection_recursive(child_col)
    for obj in list(col.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.collections.remove(col)


def create_cluster_object_in_collection(
    c_info,
    target_col,
    hex_mesh=None,
    color_mode="FACTION",
    factions_db=None,
    show_blender_names=False,
):
    if hex_mesh is None:
        hex_mesh = ucore.get_or_create_cluster_hex_mesh()

    bx, by = ucore.offset_to_blender_xy(c_info["col"], c_info["row"])
    bz = float(c_info.get("y", 0.0)) * ucore.MAP_SCALE

    obj_name = c_info["cluster_id"]
    existing = bpy.data.objects.get(obj_name)
    if existing is not None and existing.get("x4_type") == "cluster":
        new_obj = existing
        new_obj.data = hex_mesh
    else:
        new_obj = bpy.data.objects.new(obj_name, hex_mesh)

    new_obj.location = (bx, by, bz)
    new_obj.show_name = bool(show_blender_names)

    src_ext = c_info.get("source_ext", "basegame")
    owner_fac = c_info.get("owner_faction", "ownerless")
    owner_nm = c_info.get("owner_name") or ucore.get_faction_display_name(owner_fac, factions_db=factions_db)

    new_obj["x4_type"] = "cluster"
    new_obj["x4_cluster_id"] = c_info["cluster_id"]
    new_obj["x4_connection"] = c_info["conn_name"]
    new_obj["x4_macro"] = c_info["macro_ref"]
    new_obj["x4_source_ext"] = src_ext
    new_obj["x4_source_dir"] = c_info.get("source_dir", "")
    new_obj["x4_has_offset"] = bool(c_info.get("has_offset", True))
    new_obj["x4_owner_faction"] = owner_fac
    new_obj["x4_owner_name"] = owner_nm
    new_obj["x4_ingame_name"] = c_info.get("ingame_name", "")
    new_obj["x4_description"] = c_info.get("description", "")
    new_obj["x4_hex_col"] = int(c_info["col"])
    new_obj["x4_hex_row"] = int(c_info["row"])
    new_obj["x4_hex_half_row"] = int(c_info["half_row"])
    new_obj["x4_pos_x"] = int(round(c_info["x"]))
    new_obj["x4_pos_z"] = int(round(c_info["z"]))

    try:
        from .panel import x4_galaxy_panel as gpanel
        gpanel.populate_cluster_object_data(new_obj, c_info, is_new=bool(c_info.get("is_new", False)))
    except Exception:
        pass

    ucore.apply_map_object_color(
        new_obj,
        is_sector=False,
        color_mode=color_mode,
        factions_db=factions_db,
    )

    if target_col is not None and new_obj.name not in target_col.objects:
        for old_c in list(new_obj.users_collection):
            old_c.objects.unlink(new_obj)
        target_col.objects.link(new_obj)

    return new_obj


class IMPORT_OT_x4_galaxy(bpy.types.Operator):
    bl_idname = "import_scene.x4_galaxy_import"
    bl_label = "Import X4 Galaxy (Main Map)"
    bl_options = {'REGISTER', 'UNDO'}

    filepath: bpy.props.StringProperty(subtype="FILE_PATH", default="")
    clear_existing: bpy.props.BoolProperty(name="Clear Previous Map", default=True)
    color_mode: bpy.props.StringProperty(name="Color Mode", default="FACTION")
    force_reload_cache: bpy.props.BoolProperty(name="Reload XML Cache", default=True)

    def execute(self, context):
        root_path = ucore.resolve_root_path(context=context, galaxy_filepath=self.filepath)
        if not root_path:
            self.report({'ERROR'}, "X4 Root Path not set or could not be determined.")
            return {'CANCELLED'}

        context.scene.x4_current_root_path = root_path
        context.scene.x4_current_macro_class = "galaxy"
        context.scene["x4_class_attr"] = "galaxy"
        if hasattr(context.scene, "classAttr"):
            try:
                context.scene.classAttr = "galaxy"
            except Exception:
                pass
        try:
            from .panel import x4_galaxy_panel as gpanel
            gpanel.install_x4_mesh_galaxy_poll_wrappers()
            gpanel.focus_universe_sidebar_tab()
        except Exception:
            pass

        u_data = ucore.load_universe_data(
            root_path=root_path,
            galaxy_filepath=self.filepath,
            context=context,
            force_reload=self.force_reload_cache,
        )
        if not u_data or not u_data["clusters"]:
            self.report({'WARNING'}, "No galaxy clusters found.")
            return {'CANCELLED'}

        universe_name = u_data["universe_name"]

        if self.clear_existing:
            for col_name in (universe_name, "Gate_Connections", "SuperHighway_Connections"):
                old_col = bpy.data.collections.get(col_name)
                if old_col is not None:
                    _remove_collection_recursive(old_col)

        master_col = bpy.data.collections.get(universe_name)
        if master_col is None:
            master_col = bpy.data.collections.new(universe_name)
            context.scene.collection.children.link(master_col)

        hex_mesh = ucore.get_or_create_cluster_hex_mesh()
        g_props = getattr(context.scene, "x4_galaxy_props", None)
        show_bl_names = bool(getattr(g_props, "show_blender_obj_names", False)) if g_props else False
        eff_color_mode = getattr(g_props, "color_mode", self.color_mode) if g_props else self.color_mode
        factions_db = u_data.get("factions")

        total_clusters = 0
        sub_cols = {}

        for c_info in u_data["clusters"].values():
            sub_col_name = ucore.normalize_source_collection_name(c_info["source_ext"])
            clusters_col = sub_cols.get(sub_col_name)
            if clusters_col is None:
                _, clusters_col, _ = ucore.get_or_create_source_subcollections(
                    master_col,
                    sub_col_name,
                    create_clusters=True,
                    create_connections=True,
                )
                sub_cols[sub_col_name] = clusters_col

            c_obj = create_cluster_object_in_collection(
                c_info,
                clusters_col,
                hex_mesh=hex_mesh,
                color_mode=eff_color_mode,
                factions_db=factions_db,
                show_blender_names=show_bl_names,
            )
            cm = u_data["cluster_macros"].get(c_info["macro_ref"].lower())
            if cm and cm.get("environment_ref"):
                c_obj["x4_environment_ref"] = cm["environment_ref"]
            total_clusters += 1

        hide_nat_grid = True
        if g_props is not None:
            g_props.show_hex_grid = True
            hide_nat_grid = bool(getattr(g_props, "hide_blender_grid", True))

        try:
            from .panel import x4_galaxy_panel
            x4_galaxy_panel.ensure_hex_grid_draw_handler()
            x4_galaxy_panel.mark_hex_grid_dirty()
        except Exception:
            pass

        ucore.frame_galaxy_viewport(context, hide_native_grid=hide_nat_grid)
        self.report({'INFO'}, f"Galaxy imported ({total_clusters} clusters)")
        return {'FINISHED'}


def register():
    bpy.utils.register_class(IMPORT_OT_x4_galaxy)


def unregister():
    bpy.utils.unregister_class(IMPORT_OT_x4_galaxy)


if __name__ == "__main__":
    register()
