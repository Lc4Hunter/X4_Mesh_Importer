import bpy
import xml.etree.ElementTree as ET
import os
import math
import re
from pathlib import Path
from mathutils import Quaternion, Vector
from . import x4_waypoint_import
from . import x4_finalize_import

def safe_float(val, default=0.0):
    if val is None:
        return default
    s = str(val).strip()
    if not s:
        return default
    try:
        return float(s)
    except ValueError:
        return default

def get_egosoft_property_map():
    home = Path.home()
    xml_path = home / "Documents" / "Blender" / "Blender_Properties.xml"
    prop_map = {}
    if not xml_path.exists(): return None
    try:
        tree = ET.parse(str(xml_path))
        root = tree.getroot()
        for group in root.findall(".//group"):
            group_name = group.get("name")
            group_type = group.get("typespecific", "ALL")
            for prop in group.findall("property"):
                p_name = prop.get("name")
                if p_name not in prop_map: prop_map[p_name] = {}
                prop_map[p_name][group_type] = group_name
        return prop_map
    except: return None

def get_or_create_collection(name):
    if name not in bpy.data.collections:
        new_col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(new_col)
    return bpy.data.collections[name]

def assign_egosoft_tags(obj, tag_list, prop_map, group_name=""):
    obj_type = "GEOMETRY" if obj.type == 'MESH' else "CONNECTION"
    if group_name:
        clean_group = group_name.strip()
        if clean_group:
            if hasattr(obj, "groups"):
                obj.groups = clean_group + " "
            if hasattr(bpy, "tempGroups"):
                if clean_group not in bpy.tempGroups:
                    bpy.tempGroups.append(clean_group)

    for tag in tag_list:
        assigned = False
        if prop_map and tag in prop_map:
            group_name_xml = prop_map[tag].get(obj_type) or prop_map[tag].get("ALL")
            if group_name_xml and hasattr(obj, group_name_xml):
                prop_group = getattr(obj, group_name_xml)
                if hasattr(prop_group, tag):
                    try:
                        setattr(prop_group, tag, True)
                        assigned = True
                    except:
                        prop_group[tag] = True
                        assigned = True
        if not assigned:
            for g_name in ["ConnectionTags", "GeometryTags", "Meshflags", "Stuff"]:
                if hasattr(obj, g_name):
                    prop_group = getattr(obj, g_name)
                    if hasattr(prop_group, tag):
                        try:
                            setattr(prop_group, tag, True)
                            assigned = True
                        except:
                            prop_group[tag] = True
                            assigned = True
                        break

def process_xml_logic(xml_filepath):
    print(f"INFO: Synchronizing logic from '{os.path.basename(xml_filepath)}'")
    prop_map = get_egosoft_property_map()
    if not hasattr(bpy, "tempGroups"): bpy.tempGroups = []
    ref_mesh_cache = {}

    try:
        tree = ET.parse(xml_filepath)
        root = tree.getroot()

        component_node = root.find("component")
        if component_node is not None:
            xml_class = component_node.get("class")
            if xml_class:
                bpy.context.scene["x4_class_attr"] = xml_class
                if hasattr(bpy.context.scene, "classAttr"):
                    bpy.context.scene.classAttr = xml_class
                print(f"INFO: Set scene-class to '{xml_class}'.")

        all_connections = root.findall(".//connection")
        print(f"INFO: Found {len(all_connections)} connections in XML.")

        parent_map = {}
        group_to_collection = {}
        objects_data = []

        for conn in all_connections:
            conn_name = conn.get("name")
            conn_name_clean = (conn_name or "").strip().lower()
            if conn_name_clean == "position":
                continue
            if conn_name_clean == "space" and conn.find(".//part") is None:
                continue

            group_attr = conn.get("group", "").strip()
            parent_name = conn.get("parent")
            part_node = conn.find(".//part")
            part_name = part_node.get("name") if part_node is not None else None
            ref_attr = part_node.get("ref") if part_node is not None else None

            final_target_name = part_name if part_name else conn_name
            if not final_target_name: continue
            if parent_name: parent_map[final_target_name] = parent_name

            tag_list = conn.get("tags", "").split()
            for flag in ["hidden", "skipexport"]:
                val = conn.get(flag, "").lower()
                if val in ["true", "1"] and flag not in tag_list:
                    tag_list.append(flag)

            target_obj = bpy.data.objects.get(final_target_name)
            if not target_obj:
                for obj in bpy.data.objects:
                    if obj.name.startswith(final_target_name + "."):
                        target_obj = obj; break

            is_ref_object = False
            source_pos = Vector((0.0, 0.0, 0.0))
            source_euler = Vector((0.0, 0.0, 0.0))
            source_scale = Vector((1.0, 1.0, 1.0))
            tracks_data = []
            active_action = None

            import_refs_val = getattr(bpy.context.scene, "x4_import_refs", True)
            import_ref_animations_val = getattr(bpy.context.scene, "x4_import_ref_animations", True)
            no_empty_ref_import_val = getattr(bpy.context.scene, "x4_no_empty_ref_import", False)

            if ref_attr and not import_refs_val:
                print(f"INFO: Skipping referenced object '{final_target_name}' (ref: '{ref_attr}') completely (Import References disabled).")
                if target_obj and target_obj.type == 'EMPTY':
                    bpy.data.objects.remove(target_obj, do_unlink=True)
                continue

            p1_assets_path = ""
            if hasattr(bpy.context.preferences.addons[__package__].preferences, "p1_assets_path"):
                p1_assets_path = bpy.context.preferences.addons[__package__].preferences.p1_assets_path

            if import_refs_val and ref_attr and "." in ref_attr and p1_assets_path:
                ref_comp, ref_part = ref_attr.split(".", 1)
                blend_filename = f"{ref_comp}.blend"
                full_blend_path = os.path.join(p1_assets_path, blend_filename)

                is_self_blend = False
                if os.path.exists(full_blend_path):
                    cur_blend = bpy.data.filepath
                    if cur_blend:
                        try:
                            is_self_blend = os.path.samefile(cur_blend, full_blend_path)
                        except OSError:
                            is_self_blend = (
                                os.path.normcase(os.path.realpath(cur_blend))
                                == os.path.normcase(os.path.realpath(full_blend_path))
                            )
                    if is_self_blend:
                        print(f"WARNING: Skipping self-reference link from currently open blend file '{blend_filename}'")

                if os.path.exists(full_blend_path) and not is_self_blend:
                    print(f"INFO: Import reference '{final_target_name}' ({ref_part}) from '{blend_filename}'")
                    try:
                        linked_mesh = None
                        cache_key = (blend_filename, ref_part)

                        if target_obj and not target_obj.users_collection:
                            print(f"DEBUG: Resetting orphaned scene object reference for '{final_target_name}'")
                            bpy.data.objects.remove(target_obj, do_unlink=True)
                            target_obj = None

                        if cache_key in ref_mesh_cache:
                            cached_mesh = ref_mesh_cache[cache_key][0]
                            if cached_mesh and cached_mesh.name in bpy.data.meshes:
                                linked_mesh, source_pos, source_euler, source_scale, tracks_data, active_action = ref_mesh_cache[cache_key]
                            else:
                                del ref_mesh_cache[cache_key]

                        if linked_mesh is None:
                            tmp_obj = None
                            for obj in bpy.data.objects:
                                if obj.name == ref_part and obj.library and os.path.basename(obj.library.filepath) == blend_filename:
                                    tmp_obj = obj; break

                            if tmp_obj and (not tmp_obj.data or tmp_obj.data.name not in bpy.data.meshes):
                                print(f"DEBUG: Re-linking broken library data block for '{ref_part}'")
                                bpy.data.objects.remove(tmp_obj, do_unlink=True)
                                tmp_obj = None

                            if not tmp_obj:
                                with bpy.data.libraries.load(full_blend_path, link=True) as (data_from, data_to):
                                    if ref_part in data_from.objects:
                                        data_to.objects = [ref_part]
                                if data_to.objects and data_to.objects[0] is not None:
                                    tmp_obj = data_to.objects[0]

                            if tmp_obj is not None:
                                source_pos = tmp_obj.location.copy()
                                source_euler = tmp_obj.rotation_euler.copy()
                                source_scale = tmp_obj.scale.copy()
                                linked_mesh = tmp_obj.data

                                if import_ref_animations_val and tmp_obj.animation_data:
                                    active_action = tmp_obj.animation_data.action if tmp_obj.animation_data.action else None
                                    for track in tmp_obj.animation_data.nla_tracks:
                                        strips_list = []
                                        for strip in track.strips:
                                            strips_list.append({
                                                'name': strip.name,
                                                'frame_start': strip.frame_start,
                                                'frame_end': strip.frame_end,
                                                'blend_type': strip.blend_type,
                                                'extrapolation': strip.extrapolation,
                                                'influence': strip.influence,
                                                'use_animated_influence': strip.use_animated_influence,
                                                'use_animated_time': strip.use_animated_time,
                                                'action': strip.action
                                            })
                                        tracks_data.append({
                                            'name': track.name,
                                            'mute': track.mute,
                                            'is_solo': track.is_solo,
                                            'strips': strips_list
                                        })
                                ref_mesh_cache[cache_key] = (linked_mesh, source_pos, source_euler, source_scale, tracks_data, active_action)
                            else:
                                print(f"WARNING: Object '{ref_part}' not found inside '{blend_filename}'")

                        if linked_mesh is not None:
                            for ref_mat in getattr(linked_mesh, "materials", ()):
                                if ref_mat is not None:
                                    rm_nl = ref_mat.name.lower()
                                    if not any(t in rm_nl for t in ("thruster", "flame", "lightcone", "trail", "exhaust", "chair_ui")):
                                        try:
                                            ref_mat.use_backface_culling = True
                                        except Exception:
                                            pass
                            mesh_col = get_or_create_collection("Mesh")
                            if not target_obj:
                                target_obj = bpy.data.objects.new(final_target_name, linked_mesh)
                                mesh_col.objects.link(target_obj)
                            elif target_obj.type == 'EMPTY':
                                new_obj = bpy.data.objects.new(final_target_name, linked_mesh)
                                mesh_col.objects.link(new_obj)
                                bpy.data.objects.remove(target_obj, do_unlink=True)
                                target_obj = new_obj
                            elif target_obj.type == 'MESH':
                                target_obj.data = linked_mesh
                                if target_obj.name not in mesh_col.objects and not target_obj.users_collection:
                                    mesh_col.objects.link(target_obj)
                            target_obj["x4_xref_part"] = ref_part
                            is_ref_object = True

                            if import_ref_animations_val and (active_action or tracks_data):
                                if not target_obj.animation_data:
                                    target_obj.animation_data_create()
                                if active_action:
                                    target_obj.animation_data.action = active_action
                                for t_info in tracks_data:
                                    track_name = t_info['name']
                                    dst_track = next((t for t in target_obj.animation_data.nla_tracks if t.name == track_name), None)
                                    if not dst_track:
                                        dst_track = target_obj.animation_data.nla_tracks.new()
                                        dst_track.name = track_name
                                    dst_track.mute = t_info['mute']
                                    dst_track.is_solo = t_info['is_solo']
                                    for s_info in t_info['strips']:
                                        if s_info['action']:
                                            if s_info['name'] not in [s.name for s in dst_track.strips]:
                                                dst_strip = dst_track.strips.new(s_info['name'], int(s_info['frame_start']), s_info['action'])
                                                dst_strip.frame_end = s_info['frame_end']
                                                dst_strip.blend_type = s_info['blend_type']
                                                dst_strip.extrapolation = s_info['extrapolation']
                                                dst_strip.influence = s_info['influence']
                                                dst_strip.use_animated_influence = s_info['use_animated_influence']
                                                dst_strip.use_animated_time = s_info['use_animated_time']
                        else:
                            print(f"ERROR: Geometry linking failed for '{final_target_name}'")
                    except Exception as e:
                        print(f"ERROR: Exception during import of '{final_target_name}': {e}")
                elif not is_self_blend:
                    print(f"WARNING: Library file missing: '{blend_filename}'")

            if ref_attr and not is_ref_object and no_empty_ref_import_val:
                print(f"INFO: Skipping empty placeholder creation for unmerged reference '{final_target_name}' (ref: '{ref_attr}')")
                if target_obj and target_obj.type == 'EMPTY':
                    bpy.data.objects.remove(target_obj, do_unlink=True)
                continue

            if not target_obj:
                target_obj = bpy.data.objects.new(final_target_name, None)
                bpy.context.collection.objects.link(target_obj)
                target_obj.empty_display_type, target_obj.empty_display_size = 'CUBE', 0.25

            conn_pos_node = conn.find("./offset/position")
            cx = safe_float(conn_pos_node.get("x")) if conn_pos_node is not None else 0.0
            cy = safe_float(conn_pos_node.get("y")) if conn_pos_node is not None else 0.0
            cz = safe_float(conn_pos_node.get("z")) if conn_pos_node is not None else 0.0
            c_pos = Vector((cx, cy, cz))

            conn_quat_node = conn.find("./offset/quaternion")
            if conn_quat_node is not None:
                cqx = safe_float(conn_quat_node.get("qx"))
                cqy = safe_float(conn_quat_node.get("qy"))
                cqz = safe_float(conn_quat_node.get("qz"))
                cqw = safe_float(conn_quat_node.get("qw", 1.0))
                c_quat = Quaternion((cqw, cqx, cqy, cqz))
            else:
                c_quat = Quaternion((1.0, 0.0, 0.0, 0.0))

            final_pos_x4 = c_pos
            final_quat_x4 = c_quat

            xml_loc_vec = Vector((final_pos_x4.x, final_pos_x4.z, final_pos_x4.y))
            xml_rot_quat = Quaternion((
                final_quat_x4.w,
                -final_quat_x4.x,
                -final_quat_x4.z,
                -final_quat_x4.y
            ))

            if is_ref_object:
                if not parent_name:
                    target_obj.location = source_pos
                    target_obj.delta_location = xml_loc_vec - source_pos

                    target_obj.rotation_mode = 'XYZ'
                    target_obj.rotation_euler = source_euler

                    q_src = source_euler.to_quaternion()
                    q_xml = xml_rot_quat
                    q_delta = q_xml @ q_src.inverted()
                    target_obj.delta_rotation_euler = q_delta.to_euler('XYZ')

                    target_obj.scale = source_scale
                    target_obj.delta_scale = (
                        1.0 / source_scale.x if source_scale.x != 0 else 1.0,
                        1.0 / source_scale.y if source_scale.y != 0 else 1.0,
                        1.0 / source_scale.z if source_scale.z != 0 else 1.0
                    )
                else:
                    target_obj.location = xml_loc_vec
                    target_obj.rotation_mode = 'QUATERNION'
                    target_obj.rotation_quaternion = xml_rot_quat
                    target_obj.rotation_mode = 'XYZ'
                    target_obj.scale = Vector((1.0, 1.0, 1.0))
            else:
                restrictions_node = conn.find("restrictions")
                if restrictions_node is not None:
                    for rest in restrictions_node.findall("restriction"):
                        rest_type = rest.get("type", "")
                        if "rotation_" in rest_type:
                            xml_axis = rest_type.split("_")[1]
                            blender_axis = xml_axis
                            if xml_axis == "y": blender_axis = "z"
                            elif xml_axis == "z": blender_axis = "y"

                            con = next((c for c in target_obj.constraints if c.type == 'LIMIT_ROTATION'), None)
                            if not con: con = target_obj.constraints.new('LIMIT_ROTATION')
                            con.owner_space = 'WORLD'
                            con.use_transform_limit = True
                            for a in ['x', 'y', 'z']:
                                setattr(con, f"use_transform_limit", True)
                                setattr(con, f"use_limit_{a}", True)
                                setattr(con, f"min_{a}", 0.0)
                                setattr(con, f"max_{a}", 0.0)
                            limits = rest.find("limits")
                            if limits is not None:
                                min_node, max_node = limits.find("min"), limits.find("max")
                                if min_node is not None: setattr(con, f"min_{blender_axis}", math.radians(safe_float(min_node.get("value"))))
                                if max_node is not None: setattr(con, f"max_{blender_axis}", math.radians(safe_float(max_node.get("value"))))
                            else: setattr(con, f"use_limit_{blender_axis}", False)

                target_obj.location = xml_loc_vec
                target_obj.rotation_mode = 'QUATERNION'
                target_obj.rotation_quaternion = xml_rot_quat
                target_obj.rotation_mode = 'XYZ'

            hull_prefix = f"{final_target_name}_"
            for h_obj in bpy.data.objects:
                if h_target_obj_check(h_obj, final_target_name):
                    h_obj.location = target_obj.location
                    if is_ref_object and not parent_name:
                        h_obj.delta_location = target_obj.delta_location
                        h_obj.rotation_euler = target_obj.rotation_euler
                        h_obj.delta_rotation_euler = target_obj.delta_rotation_euler
                        h_obj.scale = target_obj.scale
                        h_obj.delta_scale = target_obj.delta_scale
                    else:
                        h_obj.rotation_mode = target_obj.rotation_mode
                        if target_obj.rotation_mode == 'QUATERNION':
                            h_obj.rotation_quaternion = target_obj.rotation_quaternion
                        else:
                            h_obj.rotation_euler = target_obj.rotation_euler
                        h_obj.scale = target_obj.scale

            if target_obj:
                assign_egosoft_tags(target_obj, tag_list, prop_map, group_attr)
                base_col = None
                if "thruster" in target_obj.name.lower():  base_col = "Thrusters"
                elif "weapon" in tag_list: base_col = "Weapons"
                elif "turret" in tag_list: base_col = "Turrets"
                elif "engine" in tag_list: base_col = "Engines"
                elif "shield" in tag_list: base_col = "Shields"
                if group_attr and base_col and base_col != "Shields": group_to_collection[group_attr] = base_col
                objects_data.append((target_obj, tag_list, group_attr, base_col))

        print(f"INFO: Processing collection sorting for {len(objects_data)} objects...")
        cm_count = sum(1 for obj, _, _, _ in objects_data if obj.type == 'EMPTY' and "countermeasures" in obj.name.lower())
        lt_count = sum(1 for obj, _, _, _ in objects_data if obj.type == 'EMPTY' and "launchtube" in obj.name.lower())
        room_count = sum(1 for obj, _, _, _ in objects_data if obj.type == 'EMPTY' and "room" in obj.name.lower())
        engine_groups = {g_attr for _, _, g_attr, _ in objects_data if "engine" in g_attr and g_attr}

        for obj, tags, group, base_col in objects_data:
            if obj.type != 'EMPTY' or "shield" in tags: continue
            target_col_name = None
            name_l = obj.name.lower()
            if "thruster" in name_l: target_col_name = "Thrusters"
            elif group in engine_groups or "engine" in tags: target_col_name = "Engines"
            elif group and ("turret" in tags or "turret" in group.lower()):
                parent_col = get_or_create_collection("Turrets")
                if group not in bpy.data.collections:
                    sub_col = bpy.data.collections.new(group)
                    parent_col.children.link(sub_col)
                target_col_name = group
            elif "countermeasures" in name_l and cm_count > 1: target_col_name = "Countermeasures"
            elif "launchtube" in name_l and lt_count > 1: target_col_name = "Launchtubes"
            elif "room" in name_l and room_count > 1: target_col_name = "Rooms"
            else: target_col_name = base_col

            if target_col_name:
                target_col = get_or_create_collection(target_col_name)
                if obj.name not in target_col.objects:
                    for col in list(obj.users_collection): col.objects.unlink(obj)
                    target_col.objects.link(obj)

        for obj, tags, group, base_col in objects_data:
            if obj.type != 'EMPTY' or "shield" not in tags: continue
            target_col_name = "Engines" if group in engine_groups else group if group and group in bpy.data.collections else "Shields"
            target_col = get_or_create_collection(target_col_name)
            if obj.name not in target_col.objects:
                for col in list(obj.users_collection): col.objects.unlink(obj)
                target_col.objects.link(obj)

        for o_data in objects_data:
            obj = o_data[0]
            if obj.name.lower().startswith("anim_") and obj.type == 'MESH':
                obj.location = obj.location

        stars = root.findall(".//star")
        star_records = []
        if stars:
            print(f"INFO: Found {len(stars)} Stars in XML. Processing Star Import...")
            star_coll = bpy.data.collections.get("Small Stars") or bpy.data.collections.new("Small Stars")
            if star_coll.name not in bpy.context.scene.collection.children:
                bpy.context.scene.collection.children.link(star_coll)

            for obj in list(star_coll.objects):
                if obj.name.startswith("smallstar_"):
                    old_ld = obj.data
                    bpy.data.objects.remove(obj, do_unlink=True)
                    if old_ld and old_ld.users == 0:
                        bpy.data.lights.remove(old_ld)

            for i, s in enumerate(stars):
                cr = safe_float(s.get('r', 255)) / 255.0
                cg = safe_float(s.get('g', 255)) / 255.0
                cb = safe_float(s.get('b', 255)) / 255.0
                c_int = safe_float(s.get('intensity', 1.0))
                c_spec = safe_float(s.get('specularintensity', 0.5))
                c_rng = safe_float(s.get('range', 1.0))

                bx = safe_float(s.get('x', 0.0))
                by = safe_float(s.get('z', 0.0))
                bz = safe_float(s.get('y', 0.0))

                light_data = bpy.data.lights.new(name=f"smallstar_data_{i}", type='POINT')
                light_data.color = (cr, cg, cb)
                light_data.energy = c_int
                light_data.specular_factor = c_spec
                light_data.use_custom_distance = True
                light_data.cutoff_distance = c_rng
                light_data.use_shadow = False

                light_obj = bpy.data.objects.new(name=f"smallstar_{i}", object_data=light_data)
                star_coll.objects.link(light_obj)
                light_obj.location = (bx, by, bz)
                star_records.append((bx, by, bz, cr, cg, cb, c_int, c_rng, c_spec))

            try:
                from .panel import x4_star_tools
                x4_star_tools.build_star_preview_from_records(star_records, scene=bpy.context.scene)
                print(f"INFO: Built visual X4 star sprite preview for {len(star_records)} stars.")
            except Exception as e_st:
                print(f"WARNING: Could not build star preview mesh: {e_st}")

        print("DEBUG: Establishing parent-child relationships...")
        for child_name, parent_name in parent_map.items():
            c_obj = bpy.data.objects.get(child_name)

            if c_obj:
                col_names = {col.name for col in c_obj.users_collection}
                if "Hulls" in col_names or "Collisions" in col_names:
                    continue

            p_obj = bpy.data.objects.get(parent_name)
            if not p_obj:
                for obj in bpy.data.objects:
                    if obj.name.startswith(parent_name + "."):
                        p_obj = obj; break
            if c_obj and p_obj and c_obj != p_obj: c_obj.parent = p_obj

        bpy.context.view_layer.update()

        print("DEBUG: Aligning LODs, Wrecks, Hulls, and Collisions to absolute world positions of main parts...")

        def get_x4_core_and_instance(obj_name):
            suffix_match = re.search(r'\.(\d+)$', obj_name)
            instance = suffix_match.group(1) if suffix_match else "000"
            clean_name = re.sub(r'\.\d+$', '', obj_name)
            core = re.sub(r'\.(LOD\d+|wreck|col)$', '', clean_name)
            core = re.sub(r'_hull(_\d+)?$', '', core)
            return core.lower(), instance

        main_parts_map = {}
        for obj in bpy.data.objects:
            name_lower = obj.name.lower()
            if ".lod" in name_lower or ".wreck" in name_lower or "_hull" in name_lower or ".col" in name_lower:
                continue
            core, instance = get_x4_core_and_instance(obj.name)
            main_parts_map[(core, instance)] = obj

        for dep_obj in bpy.data.objects:
            name_lower = dep_obj.name.lower()
            if ".lod" in name_lower or ".wreck" in name_lower or "_hull" in name_lower or ".col" in name_lower:
                core, instance = get_x4_core_and_instance(dep_obj.name)
                main_obj = main_parts_map.get((core, instance))
                if main_obj:
                    dep_obj.matrix_world = main_obj.matrix_world.copy()

        bpy.context.view_layer.update()

        print("INFO: XML component synchronization finished.")
    except Exception as e:
        print(f"ERROR: XML Sync failed: {e}")

def h_target_obj_check(obj, base_name):
    name = obj.name
    prefix = f"{base_name}_hull"
    if name == prefix: return True
    if name.startswith(prefix + "_"): return True
    if name.startswith(prefix + "."): return True
    return False

class OBJECT_OT_x4_xml_import(bpy.types.Operator):
    bl_idname = "object.x4_xml_import"
    bl_label = "X4 XML Synchronize"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        xml_path = getattr(context.scene, "x4_current_xml_path", "")
        if not xml_path or not os.path.exists(xml_path):
            self.report({'ERROR'}, "No XML path found in scene."); return {'CANCELLED'}
        process_xml_logic(xml_path)
        try:
            from .panel import x4_planet_crafter
            x4_planet_crafter.refresh_all_scene_planet_sun_probes(
                scene=context.scene, allow_topology_edit=True, redraw=True
            )
        except Exception:
            pass
        return {'FINISHED'}

def register():
    bpy.utils.register_class(OBJECT_OT_x4_xml_import)

def unregister():
    bpy.utils.unregister_class(OBJECT_OT_x4_xml_import)
