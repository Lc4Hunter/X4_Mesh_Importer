import bpy
from . import x4_universe_core as ucore


def populate_cluster_sectors(
    parent_obj,
    c_info,
    cluster_macro_data,
    sector_mesh=None,
    color_mode="FACTION",
    factions_db=None,
    show_blender_names=False,
):
    if parent_obj is None or not cluster_macro_data:
        return 0

    sectors_list = list(cluster_macro_data.get("sectors", {}).values())
    if not sectors_list:
        return 0

    if sector_mesh is None:
        sector_mesh = ucore.get_or_create_sector_hex_mesh()

    raw_inputs = [{"raw_x": s["x"], "raw_y": s["z"]} for s in sectors_list]
    positions_2d, sec_scale = ucore.calculate_sector_hex_layout(raw_inputs)

    target_col = parent_obj.users_collection[0] if parent_obj.users_collection else bpy.context.scene.collection
    src_ext = c_info.get("source_ext", parent_obj.get("x4_source_ext", "basegame"))
    fallback_owner = c_info.get("owner_faction", parent_obj.get("x4_owner_faction", "ownerless"))

    created_count = 0
    for idx, s_data in enumerate(sectors_list):
        sec_name = s_data["sector_id"]
        existing = bpy.data.objects.get(sec_name)
        if existing is not None and existing.get("x4_type") == "sector" and existing.parent == parent_obj:
            sec_obj = existing
            sec_obj.data = sector_mesh
        else:
            sec_obj = bpy.data.objects.new(sec_name, sector_mesh)

        px, py = positions_2d[idx]
        sec_obj.parent = parent_obj
        sec_obj.location = (px, py, 0.0)
        sec_obj.scale = (sec_scale, sec_scale, sec_scale)
        sec_obj.show_name = bool(show_blender_names)

        s_owner = s_data.get("owner_faction") or fallback_owner
        s_owner_nm = s_data.get("owner_name") or ucore.get_faction_display_name(s_owner, factions_db=factions_db)

        sec_obj["x4_type"] = "sector"
        sec_obj["x4_sector_order"] = int(idx)
        sec_obj["x4_sector_id"] = s_data["sector_id"]
        sec_obj["x4_connection"] = s_data["conn_name"]
        sec_obj["x4_macro"] = s_data["macro_ref"]
        sec_obj["x4_cluster_conn"] = c_info["conn_name"]
        sec_obj["x4_source_ext"] = src_ext
        sec_obj["x4_owner_faction"] = s_owner
        sec_obj["x4_owner_name"] = s_owner_nm
        sec_obj["x4_ingame_name"] = s_data.get("ingame_name", "")
        sec_obj["x4_description"] = s_data.get("description", "")
        sec_obj["x4_pos_x"] = float(s_data.get("x", 0.0) or 0.0)
        sec_obj["x4_pos_y"] = float(s_data.get("y", 0.0) or 0.0)
        sec_obj["x4_pos_z"] = float(s_data.get("z", 0.0) or 0.0)
        sec_obj["x4_has_offset"] = bool(
            s_data.get(
                "has_offset",
                bool(s_data.get("x", 0) or s_data.get("y", 0) or s_data.get("z", 0)),
            )
        )

        try:
            from .panel import x4_galaxy_panel as gpanel
            gpanel.populate_sector_object_data(sec_obj, s_data, is_new=bool(s_data.get("is_new", False)))
        except Exception:
            pass

        ucore.apply_map_object_color(
            sec_obj,
            is_sector=True,
            color_mode=color_mode,
            factions_db=factions_db,
        )

        if sec_obj.name not in target_col.objects:
            for old_c in list(sec_obj.users_collection):
                old_c.objects.unlink(sec_obj)
            target_col.objects.link(sec_obj)

        created_count += 1

    return created_count


class IMPORT_OT_x4_cluster(bpy.types.Operator):
    bl_idname = "import_scene.x4_cluster_import"
    bl_label = "Import X4 Sectors (Internal Map)"
    bl_options = {'REGISTER', 'UNDO'}

    filepath: bpy.props.StringProperty(subtype="FILE_PATH", default="")
    color_mode: bpy.props.StringProperty(name="Color Mode", default="FACTION")

    def execute(self, context):
        root_path = ucore.resolve_root_path(context=context, galaxy_filepath=self.filepath)
        if not root_path:
            self.report({'ERROR'}, "X4 Root Path missing.")
            return {'CANCELLED'}

        u_data = ucore.load_universe_data(
            root_path=root_path,
            galaxy_filepath=self.filepath,
            context=context,
            force_reload=False,
        )
        if not u_data:
            return {'CANCELLED'}

        sector_mesh = ucore.get_or_create_sector_hex_mesh()
        g_props = getattr(context.scene, "x4_galaxy_props", None)
        show_bl_names = bool(getattr(g_props, "show_blender_obj_names", False)) if g_props else False
        eff_color_mode = getattr(g_props, "color_mode", self.color_mode) if g_props else self.color_mode
        factions_db = u_data.get("factions")

        cluster_objs_by_conn = {}
        for obj in context.scene.objects:
            if obj.get("x4_type") == "cluster":
                conn_key = (obj.get("x4_connection") or "").lower()
                if conn_key:
                    cluster_objs_by_conn[conn_key] = obj
            elif obj.type == 'MESH' and obj.data and obj.data.name == "X4_Hex_Icon":
                cluster_objs_by_conn[f"{obj.name}_connection".lower()] = obj

        clusters_populated = 0
        sectors_created = 0

        for c_conn_low, c_info in u_data["clusters"].items():
            parent_obj = cluster_objs_by_conn.get(c_conn_low) or bpy.data.objects.get(c_info["cluster_id"])
            if parent_obj is None:
                continue

            cm = u_data["cluster_macros"].get(c_info["macro_ref"].lower())
            if not cm:
                continue

            added = populate_cluster_sectors(
                parent_obj,
                c_info,
                cm,
                sector_mesh=sector_mesh,
                color_mode=eff_color_mode,
                factions_db=factions_db,
                show_blender_names=show_bl_names,
            )
            if added > 0:
                clusters_populated += 1
                sectors_created += added

        hide_nat_grid = bool(getattr(g_props, "hide_blender_grid", True)) if g_props else True
        ucore.frame_galaxy_viewport(context, hide_native_grid=hide_nat_grid)
        self.report({'INFO'}, f"Imported {sectors_created} sectors across {clusters_populated} clusters.")
        return {'FINISHED'}


def register():
    bpy.utils.register_class(IMPORT_OT_x4_cluster)


def unregister():
    bpy.utils.unregister_class(IMPORT_OT_x4_cluster)


if __name__ == "__main__":
    register()
