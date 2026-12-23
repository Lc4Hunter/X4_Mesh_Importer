import bpy
import math
from . import x4_universe_core as ucore


def _hex_metric_dist(dx, dy):
    sqrt3 = 1.7320508075688772
    return max((2.0 / sqrt3) * abs(dy), abs(dx) + (1.0 / sqrt3) * abs(dy))


def _clamp_to_hex_radius(lx, ly, max_r):
    d = _hex_metric_dist(lx, ly)
    if d > max_r and d > 1e-6:
        factor = max_r / d
        return lx * factor, ly * factor
    return lx, ly


class IMPORT_OT_x4_sector(bpy.types.Operator):
    bl_idname = "import_scene.x4_sector_import"
    bl_label = "Import X4 Gates & Zones (Inside Sectors)"
    bl_options = {'REGISTER', 'UNDO'}

    filepath: bpy.props.StringProperty(subtype="FILE_PATH", default="")
    only_connector_zones: bpy.props.BoolProperty(
        name="Only Gate & Highway Zones",
        description="Only create empties for zones that hold gates/superhighways (keeps scene much lighter)",
        default=False,
    )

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

        sector_macros = u_data["sector_macros"]
        zone_macros = u_data["zone_macros"]

        sh_zone_keys = set()
        for cm in u_data["cluster_macros"].values():
            for sh in cm["sechighways"].values():
                for raw_p in (sh["entry_path"], sh["exit_path"]):
                    parts = [p for p in raw_p.replace("\\", "/").split("/") if p and p != ".."]
                    if parts:
                        sh_zone_keys.add(parts[-1].lower())

        gates_created = 0
        zones_created = 0

        sector_objects = [
            obj for obj in context.scene.objects
            if obj.get("x4_type") == "sector"
            or (obj.type == 'MESH' and obj.data and obj.data.name == "X4_Sector_Hex")
        ]

        for sec_obj in sector_objects:
            s_macro_low = (sec_obj.get("x4_macro") or f"{sec_obj.name}_macro").lower()
            s_entry = sector_macros.get(s_macro_low)
            if not s_entry or not s_entry["zones"]:
                continue

            zones_list = list(s_entry["zones"].values())
            cluster_conn = sec_obj.get("x4_cluster_conn") or (
                sec_obj.parent.get("x4_connection", f"{sec_obj.parent.name}_connection") if sec_obj.parent else ""
            )
            sector_conn = sec_obj.get("x4_connection") or f"{sec_obj.name}_connection"

            core_points = []
            all_points = []

            for z in zones_list:
                zx, zy = z["x"], z["z"]
                all_points.append((zx, zy))

                zm = zone_macros.get(z["macro_ref"].lower())
                has_gate = bool(zm and (zm["gates"] or zm["sh_gates"]))
                is_sh_zone = z["conn_name"].lower() in sh_zone_keys

                if has_gate or is_sh_zone or math.hypot(zx, zy) <= 350000.0:
                    core_points.append((zx, zy))
                    if zm:
                        for g in zm["gates"].values():
                            core_points.append((zx + g["x"], zy + g["z"]))
                        for shg in zm["sh_gates"].values():
                            core_points.append((zx + shg["x"], zy + shg["z"]))

            ref_points = core_points if core_points else all_points
            min_x = min(p[0] for p in ref_points)
            max_x = max(p[0] for p in ref_points)
            min_y = min(p[1] for p in ref_points)
            max_y = max(p[1] for p in ref_points)

            mid_x = (min_x + max_x) * 0.5
            mid_y = (min_y + max_y) * 0.5

            if math.hypot(mid_x, mid_y) < 250000.0:
                center_x, center_y = mid_x * 0.25, mid_y * 0.25
            else:
                center_x, center_y = mid_x, mid_y

            max_hex_dist = 200000.0
            for px, py in ref_points:
                d = _hex_metric_dist(px - center_x, py - center_y)
                if d > max_hex_dist:
                    max_hex_dist = d

            safe_hex_radius = 790.0
            uniform_scale = safe_hex_radius / max_hex_dist if max_hex_dist > 0 else 1.0
            sec_obj["x4_map_center_x"] = float(center_x)
            sec_obj["x4_map_center_y"] = float(center_y)
            sec_obj["x4_map_uniform_scale"] = float(uniform_scale)
            target_col = sec_obj.users_collection[0] if sec_obj.users_collection else context.scene.collection

            for z in zones_list:
                zm = zone_macros.get(z["macro_ref"].lower())
                has_connectors = bool(zm and (zm["gates"] or zm["sh_gates"])) or (z["conn_name"].lower() in sh_zone_keys)
                if self.only_connector_zones and not has_connectors:
                    continue

                raw_z_loc_x = (z["x"] - center_x) * uniform_scale
                raw_z_loc_y = (z["z"] - center_y) * uniform_scale
                z_loc_x, z_loc_y = _clamp_to_hex_radius(raw_z_loc_x, raw_z_loc_y, 845.0)
                was_clamped = (abs(z_loc_x - raw_z_loc_x) > 1e-4) or (abs(z_loc_y - raw_z_loc_y) > 1e-4)
                z_loc_z = z["y"] * uniform_scale * 0.1

                zone_empty = bpy.data.objects.new(z["zone_id"], None)
                zone_empty.empty_display_type = 'CIRCLE'
                zone_empty.empty_display_size = 55.0 if has_connectors else 32.0
                zone_empty.location = (z_loc_x, z_loc_y, z_loc_z)
                zone_empty.rotation_euler = (0.0, 0.0, 0.0)
                zone_empty.parent = sec_obj

                z_hier = f"{cluster_conn}/{sector_conn}/{z['conn_name']}".lower()
                zone_empty["x4_type"] = "zone"
                zone_empty["x4_connection"] = z["conn_name"]
                zone_empty["x4_macro"] = z["macro_ref"]
                zone_empty["x4_hier_path"] = z_hier
                zone_empty["x4_was_clamped"] = bool(was_clamped)
                zone_empty["x4_orig_loc"] = (float(z_loc_x), float(z_loc_y), float(z_loc_z))
                zone_empty["x4_orig_rot"] = (0.0, 0.0, 0.0)
                zone_empty["x4_orig_x4_pos"] = (float(z["x"]), float(z["y"]), float(z["z"]))

                target_col.objects.link(zone_empty)
                zones_created += 1

                if zm and zm["gates"]:
                    for gate in zm["gates"].values():
                        g_loc = (
                            float(gate["x"] * uniform_scale),
                            float(gate["z"] * uniform_scale),
                            float(gate["y"] * uniform_scale * 0.1),
                        )
                        g_rot = (0.0, 0.0, float(gate["yaw"]))

                        gate_empty = bpy.data.objects.new(gate["gate_id"], None)
                        gate_empty.empty_display_type = 'ARROWS'
                        gate_empty.empty_display_size = 42.0
                        gate_empty.location = g_loc
                        gate_empty.rotation_euler = g_rot
                        gate_empty.parent = zone_empty

                        g_hier = f"{z_hier}/{gate['conn_name']}".lower()
                        gate_empty["x4_type"] = "gate"
                        gate_empty["x4_connection"] = gate["conn_name"]
                        gate_empty["x4_macro"] = gate["macro_ref"]
                        gate_empty["x4_hier_path"] = g_hier
                        gate_empty["x4_orig_loc"] = g_loc
                        gate_empty["x4_orig_rot"] = g_rot
                        gate_empty["x4_orig_x4_pos"] = (float(gate["x"]), float(gate["y"]), float(gate["z"]))
                        gate_empty["x4_orig_x4_quat"] = (
                            float(gate.get("qw", 1.0)),
                            float(gate.get("qx", 0.0)),
                            float(gate.get("qy", 0.0)),
                            float(gate.get("qz", 0.0)),
                        )

                        target_col.objects.link(gate_empty)
                        gates_created += 1

        self.report({'INFO'}, f"Placed {gates_created} gates and {zones_created} zones in sectors.")
        return {'FINISHED'}


def register():
    bpy.utils.register_class(IMPORT_OT_x4_sector)


def unregister():
    bpy.utils.unregister_class(IMPORT_OT_x4_sector)


if __name__ == "__main__":
    register()

