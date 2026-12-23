import bpy
from bpy.app.handlers import persistent
from mathutils import Vector
from . import x4_mod_paths
from . import x4_universe_core as ucore

_REFRESHING_GATE_LINKS = False


def _normalize_rel_hier_path(raw_path, prefix_conn=""):
    if not raw_path:
        return ""
    parts = [p.strip() for p in raw_path.replace("\\", "/").split("/") if p.strip() and p.strip() != ".."]
    if prefix_conn:
        p_low = prefix_conn.lower()
        if not parts or parts[0].lower() != p_low:
            parts.insert(0, prefix_conn)
    return "/".join(parts).lower()


def _norm_dlc_col_name(raw_ext):
    raw = (raw_ext or "basegame").strip()
    return "basegame" if raw.lower() in ("base_game", "basegame", "") else raw


def _find_ancestor_cluster(obj):
    cur = obj
    while cur is not None:
        if cur.get("x4_type") == "cluster" or (cur.type == 'MESH' and cur.data and cur.data.name == "X4_Hex_Icon"):
            return cur
        cur = cur.parent
    return None


def _ext_tier(col_name):
    low = col_name.lower()
    if low == "basegame":
        return 0
    if low.startswith("ego_dlc_"):
        return 1
    return 2


def _choose_owner_dlc_collection_name(src_obj, dest_obj, link_source_ext):
    c1 = _find_ancestor_cluster(src_obj)
    c2 = _find_ancestor_cluster(dest_obj)

    ext1 = _norm_dlc_col_name(c1.get("x4_source_ext", "basegame") if c1 else "basegame")
    ext2 = _norm_dlc_col_name(c2.get("x4_source_ext", "basegame") if c2 else "basegame")
    link_ext = _norm_dlc_col_name(link_source_ext)

    if ext1.lower() == ext2.lower():
        return ext1

    t1, t2 = _ext_tier(ext1), _ext_tier(ext2)
    if t1 > t2:
        return ext1
    if t2 > t1:
        return ext2
    if link_ext.lower() == ext1.lower():
        return ext1
    if link_ext.lower() == ext2.lower():
        return ext2
    return ext2


def _get_or_create_dlc_connections_subcol(master_col, dlc_col_name, cache_dict):
    norm_name = ucore.normalize_source_collection_name(dlc_col_name)
    if norm_name in cache_dict:
        return cache_dict[norm_name]

    _, _, sub_col = ucore.get_or_create_source_subcollections(
        master_col,
        norm_name,
        create_clusters=True,
        create_connections=True,
    )
    cache_dict[norm_name] = sub_col
    return sub_col


def _apply_bezier_endpoints(curve_obj, src_obj, dest_obj, z_offset=1.5, use_gate_dirs=True):
    curve_data = curve_obj.data
    if not curve_data or not curve_data.splines:
        return
    spline = curve_data.splines[0]
    if len(spline.bezier_points) < 2:
        return

    p1 = src_obj.matrix_world.to_translation().copy()
    p2 = dest_obj.matrix_world.to_translation().copy()
    p1.z = z_offset
    p2.z = z_offset

    dist = (p2 - p1).length
    handle_len = dist * 0.28
    midpoint = (p1 + p2) * 0.5

    p_start = spline.bezier_points[0]
    p_end = spline.bezier_points[1]

    p_start.co = p1 - midpoint
    p_end.co = p2 - midpoint

    if use_gate_dirs and dist > 1e-3:
        f1 = src_obj.matrix_world.to_quaternion() @ Vector((0.0, 1.0, 0.0))
        f2 = dest_obj.matrix_world.to_quaternion() @ Vector((0.0, 1.0, 0.0))
        f1.z = 0.0
        f2.z = 0.0
        if f1.length > 1e-5:
            f1.normalize()
        if f2.length > 1e-5:
            f2.normalize()
        p_start.handle_right_type = 'FREE'
        p_start.handle_left_type = 'FREE'
        p_start.handle_right = (p1 - (f1 * handle_len)) - midpoint
        p_start.handle_left = p1 - midpoint

        p_end.handle_left_type = 'FREE'
        p_end.handle_right_type = 'FREE'
        p_end.handle_left = (p2 - (f2 * handle_len)) - midpoint
        p_end.handle_right = p2 - midpoint
    else:
        dir_v = (p2 - p1).normalized() if dist > 1e-3 else Vector((1.0, 0.0, 0.0))
        p_start.handle_right_type = 'FREE'
        p_start.handle_left_type = 'FREE'
        p_start.handle_right = (p1 + dir_v * handle_len) - midpoint
        p_start.handle_left = p1 - midpoint

        p_end.handle_left_type = 'FREE'
        p_end.handle_right_type = 'FREE'
        p_end.handle_left = (p2 - dir_v * handle_len) - midpoint
        p_end.handle_right = p2 - midpoint

    curve_obj.location = midpoint


def _create_bezier_link_curve(name, src_obj, dest_obj, collection, mat=None, bevel_depth=22.0, z_offset=1.5, use_gate_dirs=True):
    curve_data = bpy.data.curves.new(name=name, type='CURVE')
    curve_data.dimensions = '3D'
    curve_data.fill_mode = 'FULL'
    curve_data.resolution_u = 20
    curve_data.bevel_depth = bevel_depth
    curve_data.bevel_resolution = 1

    spline = curve_data.splines.new('BEZIER')
    spline.bezier_points.add(1)

    if mat is not None:
        curve_data.materials.append(mat)

    obj = bpy.data.objects.new(name, curve_data)
    obj.scale = (1.0, 1.0, 0.05)
    if mat is not None:
        obj.color = mat.diffuse_color
    obj["x4_src_obj"] = src_obj.name
    obj["x4_dest_obj"] = dest_obj.name
    obj["x4_z_offset"] = float(z_offset)
    obj["x4_use_gate_dirs"] = bool(use_gate_dirs)
    _apply_bezier_endpoints(obj, src_obj, dest_obj, z_offset=z_offset, use_gate_dirs=use_gate_dirs)
    collection.objects.link(obj)
    return obj


def refresh_link_curves_for_clusters(scene, target_clusters):
    global _REFRESHING_GATE_LINKS
    if _REFRESHING_GATE_LINKS or scene is None or not target_clusters:
        return
    cluster_set = {c for c in target_clusters if c is not None}
    if not cluster_set:
        return
    _REFRESHING_GATE_LINKS = True
    try:
        for obj in scene.objects:
            if obj.get("x4_type") not in ("gate_link", "superhighway_link"):
                continue
            s_nm = obj.get("x4_src_obj", "")
            d_nm = obj.get("x4_dest_obj", "")
            if not s_nm or not d_nm:
                continue
            s_obj = bpy.data.objects.get(s_nm)
            d_obj = bpy.data.objects.get(d_nm)
            if s_obj is None or d_obj is None:
                continue
            if _find_ancestor_cluster(s_obj) in cluster_set or _find_ancestor_cluster(d_obj) in cluster_set:
                _apply_bezier_endpoints(
                    obj,
                    s_obj,
                    d_obj,
                    z_offset=float(obj.get("x4_z_offset", 1.5)),
                    use_gate_dirs=bool(obj.get("x4_use_gate_dirs", True)),
                )
    finally:
        _REFRESHING_GATE_LINKS = False


def refresh_link_curves_for_cluster(context, cluster_obj):
    if context is None or cluster_obj is None:
        return
    context.view_layer.update()
    refresh_link_curves_for_clusters(context.scene, (cluster_obj,))


@persistent
def _on_galaxy_depsgraph_update(scene, depsgraph):
    if _REFRESHING_GATE_LINKS or scene is None or not x4_mod_paths.is_galaxy_scene(scene):
        return
    touched_clusters = set()
    for upd in depsgraph.updates:
        if not getattr(upd, "is_updated_transform", False):
            continue
        uid = getattr(upd, "id", None)
        if not isinstance(uid, bpy.types.Object):
            continue
        if uid.get("x4_type") not in ("gate", "zone", "sector", "cluster"):
            continue
        orig_obj = bpy.data.objects.get(uid.name)
        if orig_obj is None:
            continue
        c_obj = _find_ancestor_cluster(orig_obj)
        if c_obj is not None:
            touched_clusters.add(c_obj)
    if touched_clusters:
        refresh_link_curves_for_clusters(scene, touched_clusters)


class IMPORT_OT_x4_gate_connections(bpy.types.Operator):
    bl_idname = "import_scene.x4_gateconnection_import"
    bl_label = "Import X4 Gate & Superhighway Connections"
    bl_options = {'REGISTER', 'UNDO'}

    filepath: bpy.props.StringProperty(subtype="FILE_PATH", default="")
    import_superhighways: bpy.props.BoolProperty(
        name="Import Superhighways",
        description="Also create intra-cluster Superhighway connections between sectors",
        default=True,
    )

    def execute(self, context):
        root_path = ucore.resolve_root_path(context=context, galaxy_filepath=self.filepath)
        if not root_path:
            self.report({'ERROR'}, "X4 Root Path not set.")
            return {'CANCELLED'}

        u_data = ucore.load_universe_data(
            root_path=root_path,
            galaxy_filepath=self.filepath,
            context=context,
            force_reload=False,
        )
        if not u_data:
            return {'CANCELLED'}

        context.view_layer.update()

        for legacy_name in ("Gate_Connections", "SuperHighway_Connections"):
            leg_col = bpy.data.collections.get(legacy_name)
            if leg_col is not None:
                for obj in list(leg_col.objects):
                    bpy.data.objects.remove(obj, do_unlink=True)
                bpy.data.collections.remove(leg_col)

        master_col = bpy.data.collections.get(u_data["universe_name"])
        conn_subcols_cache = {}

        gate_by_hier = {}
        gate_by_conn = {}
        zone_by_hier = {}

        for obj in context.scene.objects:
            otype = obj.get("x4_type", "")
            hpath = (obj.get("x4_hier_path") or "").lower()
            cname = (obj.get("x4_connection") or "").lower()
            if otype == "gate":
                if hpath:
                    gate_by_hier[hpath] = obj
                if cname:
                    gate_by_conn[cname] = obj
                gate_by_conn[obj.name.lower()] = obj
            elif otype == "zone":
                if hpath:
                    zone_by_hier[hpath] = obj
            elif obj.type == 'EMPTY' and obj.empty_display_type == 'ARROWS':
                gate_by_conn[obj.name.lower()] = obj

        gate_mat = ucore.get_or_create_map_material(
            "X4_Map_GateLink",
            (1.0, 0.68, 0.18, 0.95),
            alpha=0.95,
            emission_strength=1.1,
        )

        links_created = 0
        processed_gate_pairs = set()

        for gl in u_data["gate_links"].values():
            src_hier = _normalize_rel_hier_path(gl["src_path"])
            dst_hier = _normalize_rel_hier_path(gl["dest_path"])

            src_obj = gate_by_hier.get(src_hier)
            dest_obj = gate_by_hier.get(dst_hier)

            if src_obj is None and src_hier:
                tail = src_hier.split("/")[-1]
                src_obj = gate_by_conn.get(tail) or gate_by_conn.get(tail.replace("_connection", ""))
            if dest_obj is None and dst_hier:
                tail = dst_hier.split("/")[-1]
                dest_obj = gate_by_conn.get(tail) or gate_by_conn.get(tail.replace("_connection", ""))

            if src_obj is None or dest_obj is None or src_obj == dest_obj:
                continue

            pair_key = tuple(sorted((src_obj.name, dest_obj.name)))
            if pair_key in processed_gate_pairs:
                continue

            owner_dlc_name = _choose_owner_dlc_collection_name(src_obj, dest_obj, gl["source_ext"])
            target_conn_col = _get_or_create_dlc_connections_subcol(master_col, owner_dlc_name, conn_subcols_cache)

            link_obj = _create_bezier_link_curve(
                f"GateLink_{gl['conn_name']}",
                src_obj,
                dest_obj,
                target_conn_col,
                mat=gate_mat,
                bevel_depth=22.0,
                z_offset=1.5,
                use_gate_dirs=True,
            )
            link_obj["x4_type"] = "gate_link"
            link_obj["x4_connection"] = gl["conn_name"]
            link_obj["x4_source_ext"] = owner_dlc_name
            processed_gate_pairs.add(pair_key)
            links_created += 1

        sh_created = 0
        if self.import_superhighways:
            sh_mat = ucore.get_or_create_map_material(
                "X4_Map_SuperHighway",
                (0.20, 0.88, 1.0, 0.90),
                alpha=0.90,
                emission_strength=1.0,
            )

            processed_sh_sector_pairs = set()
            for c_info in u_data["clusters"].values():
                cm = u_data["cluster_macros"].get(c_info["macro_ref"].lower())
                if not cm or not cm["sechighways"]:
                    continue
                c_conn = c_info["conn_name"]
                dlc_col_name = _norm_dlc_col_name(c_info["source_ext"])

                for sh in cm["sechighways"].values():
                    ep_hier = _normalize_rel_hier_path(sh["entry_path"], prefix_conn=c_conn)
                    xp_hier = _normalize_rel_hier_path(sh["exit_path"], prefix_conn=c_conn)
                    z1 = zone_by_hier.get(ep_hier)
                    z2 = zone_by_hier.get(xp_hier)
                    if z1 is None or z2 is None or z1 == z2:
                        continue
                    s1_name = z1.parent.name if z1.parent else z1.name
                    s2_name = z2.parent.name if z2.parent else z2.name
                    sh_pair = tuple(sorted((s1_name, s2_name)))
                    if sh_pair in processed_sh_sector_pairs:
                        continue

                    target_sh_col = _get_or_create_dlc_connections_subcol(master_col, dlc_col_name, conn_subcols_cache)
                    sh_obj = _create_bezier_link_curve(
                        f"SH_{sh['conn_name'] or (s1_name + '_' + s2_name)}",
                        z1,
                        z2,
                        target_sh_col,
                        mat=sh_mat,
                        bevel_depth=16.0,
                        z_offset=1.0,
                        use_gate_dirs=False,
                    )
                    sh_obj["x4_type"] = "superhighway_link"
                    sh_obj["x4_connection"] = sh["conn_name"]
                    sh_obj["x4_source_ext"] = dlc_col_name
                    processed_sh_sector_pairs.add(sh_pair)
                    sh_created += 1

        self.report({'INFO'}, f"Created {links_created} gate links and {sh_created} superhighway links.")
        return {'FINISHED'}


def register():
    bpy.utils.register_class(IMPORT_OT_x4_gate_connections)
    if _on_galaxy_depsgraph_update not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_on_galaxy_depsgraph_update)


def unregister():
    if _on_galaxy_depsgraph_update in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_on_galaxy_depsgraph_update)
    bpy.utils.unregister_class(IMPORT_OT_x4_gate_connections)


if __name__ == "__main__":
    register()

