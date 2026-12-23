import bpy
import xml.etree.ElementTree as ET
import os
import re
import mathutils
import math
import traceback


def is_auxiliary_mesh_name(name):
    nl = name.lower()
    return (
        (".lod" in nl and ".lod0" not in nl)
        or ".wreck" in nl
        or "_wreck" in nl
        or "_hull" in nl
        or ".col" in nl
    )


def find_scene_part_object(p_name):
    if not p_name:
        return None

    exact = bpy.data.objects.get(p_name)
    if exact and not is_auxiliary_mesh_name(exact.name):
        return exact

    p_lower = p_name.lower()
    for scene_obj in bpy.data.objects:
        if is_auxiliary_mesh_name(scene_obj.name):
            continue
        if scene_obj.name.lower() == p_lower:
            return scene_obj

    dup_pattern = re.compile(rf"^{re.escape(p_name)}\.\d+$", re.IGNORECASE)
    for scene_obj in bpy.data.objects:
        if is_auxiliary_mesh_name(scene_obj.name):
            continue
        if dup_pattern.match(scene_obj.name):
            return scene_obj

    return None


def apply_keyframe_handles(kp, h_node, f_abs, raw_val, final_val, is_rot=False):
    if h_node is not None:
        interp = h_node.attrib.get('interp', 'LINEAR')
        if interp in ['BEZIER', 'CUBIC', 'BEZIER_LINEARTIME']:
            kp.interpolation = 'BEZIER'

            if is_rot:
                rx = float(h_node.attrib.get('rx', kp.co[0]))
                ry_raw = float(h_node.attrib.get('ry', raw_val))
                lx = float(h_node.attrib.get('lx', kp.co[0]))
                ly_raw = float(h_node.attrib.get('ly', raw_val))

                if lx > f_abs or rx < f_abs or (abs(rx - f_abs) < 0.001 and abs(lx - f_abs) < 0.001):
                    kp.handle_right_type = 'AUTO_CLAMPED'
                    kp.handle_left_type = 'AUTO_CLAMPED'
                    return

                delta_y = final_val - raw_val
                kp.handle_right = (rx, ry_raw + delta_y)
                kp.handle_left = (lx, ly_raw + delta_y)

                kp.handle_right_type = 'FREE'
                kp.handle_left_type = 'FREE'
            else:
                kp.handle_right_type = 'AUTO_CLAMPED'
                kp.handle_left_type = 'AUTO_CLAMPED'
        elif interp == 'STEP':
            kp.interpolation = 'CONSTANT'
        else:
            kp.interpolation = 'LINEAR'
    else:
        kp.interpolation = 'LINEAR'


def populate_action_from_keys(
    action,
    key_nodes,
    base_pos,
    base_rot_quat,
    base_rot_euler,
    base_scale,
    use_quaternions,
    is_legacy,
):
    has_pos = any(kn.find("position") is not None for kn in key_nodes)
    has_rot = any(kn.find("rotation") is not None for kn in key_nodes)
    has_sca = any(kn.find("scale") is not None for kn in key_nodes)

    fcu_loc = [action.fcurves.new(data_path="location", index=i) for i in range(3)] if has_pos else None
    if has_rot:
        if use_quaternions:
            fcu_rot = [action.fcurves.new(data_path="rotation_quaternion", index=i) for i in range(4)]
        else:
            fcu_rot = [action.fcurves.new(data_path="rotation_euler", index=i) for i in range(3)]
    else:
        fcu_rot = None
    fcu_scale = [action.fcurves.new(data_path="scale", index=i) for i in range(3)] if has_sca else None

    has_keys_written = False

    for key_node in key_nodes:
        f_abs = int(key_node.attrib.get('frame'))

        pos_node = key_node.find("position")
        if pos_node is not None and fcu_loc is not None:
            has_keys_written = True
            xml_v = mathutils.Vector((
                float(pos_node.attrib.get('x')),
                float(pos_node.attrib.get('z')),
                float(pos_node.attrib.get('y')),
            ))
            final_pos = (base_pos + xml_v) if is_legacy else (base_pos + (base_rot_quat @ xml_v))
            kp_x = fcu_loc[0].keyframe_points.insert(f_abs, final_pos[0])
            kp_y = fcu_loc[1].keyframe_points.insert(f_abs, final_pos[1])
            kp_z = fcu_loc[2].keyframe_points.insert(f_abs, final_pos[2])

            apply_keyframe_handles(kp_x, pos_node.find('hx'), f_abs, float(pos_node.attrib.get('x')), final_pos[0], is_rot=False)
            apply_keyframe_handles(kp_y, pos_node.find('hz'), f_abs, float(pos_node.attrib.get('z')), final_pos[1], is_rot=False)
            apply_keyframe_handles(kp_z, pos_node.find('hy'), f_abs, float(pos_node.attrib.get('y')), final_pos[2], is_rot=False)

        rot_node = key_node.find("rotation")
        if rot_node is not None and fcu_rot is not None:
            has_keys_written = True
            rx = math.radians(float(rot_node.attrib.get('x')))
            ry = math.radians(float(rot_node.attrib.get('y')))
            rz = math.radians(float(rot_node.attrib.get('z')))
            delta_rot = mathutils.Euler((rx, rz, ry), 'XYZ').to_quaternion()
            final_rot_quat = (delta_rot @ base_rot_quat) if is_legacy else (base_rot_quat @ delta_rot)

            if use_quaternions:
                kp_w = fcu_rot[0].keyframe_points.insert(f_abs, final_rot_quat.w)
                kp_x = fcu_rot[1].keyframe_points.insert(f_abs, final_rot_quat.x)
                kp_y = fcu_rot[2].keyframe_points.insert(f_abs, final_rot_quat.y)
                kp_z = fcu_rot[3].keyframe_points.insert(f_abs, final_rot_quat.z)

                h_node = rot_node.find('hx') or rot_node.find('hy') or rot_node.find('hz')
                interp = 'LINEAR'
                if h_node is not None:
                    raw_interp = h_node.attrib.get('interp', 'LINEAR')
                    if raw_interp in ['BEZIER', 'CUBIC', 'BEZIER_LINEARTIME']:
                        interp = 'BEZIER'
                    elif raw_interp == 'STEP':
                        interp = 'CONSTANT'

                for kp in (kp_w, kp_x, kp_y, kp_z):
                    kp.interpolation = interp
                    if interp == 'BEZIER':
                        kp.handle_left_type = 'AUTO_CLAMPED'
                        kp.handle_right_type = 'AUTO_CLAMPED'
            else:
                hint_x = base_rot_euler.x + rx
                hint_y = base_rot_euler.y + rz
                hint_z = base_rot_euler.z + ry
                expected_euler_hint = mathutils.Euler((hint_x, hint_y, hint_z), 'XYZ')
                final_euler = final_rot_quat.to_euler('XYZ', expected_euler_hint)

                kp_x = fcu_rot[0].keyframe_points.insert(f_abs, final_euler[0])
                kp_y = fcu_rot[1].keyframe_points.insert(f_abs, final_euler[1])
                kp_z = fcu_rot[2].keyframe_points.insert(f_abs, final_euler[2])

                apply_keyframe_handles(kp_x, rot_node.find('hx'), f_abs, rx, final_euler[0], is_rot=True)
                apply_keyframe_handles(kp_y, rot_node.find('hz'), f_abs, rz, final_euler[1], is_rot=True)
                apply_keyframe_handles(kp_z, rot_node.find('hy'), f_abs, ry, final_euler[2], is_rot=True)

        scale_node = key_node.find("scale")
        if scale_node is not None and fcu_scale is not None:
            has_keys_written = True
            sx_xml = float(scale_node.attrib.get('x', 1.0))
            sy_xml = float(scale_node.attrib.get('y', 1.0))
            sz_xml = float(scale_node.attrib.get('z', 1.0))
            val_x = base_scale.x * sx_xml
            val_y = base_scale.y * sz_xml
            val_z = base_scale.z * sy_xml

            kp_x = fcu_scale[0].keyframe_points.insert(f_abs, val_x)
            kp_y = fcu_scale[1].keyframe_points.insert(f_abs, val_y)
            kp_z = fcu_scale[2].keyframe_points.insert(f_abs, val_z)

            apply_keyframe_handles(kp_x, scale_node.find('hx'), f_abs, sx_xml, val_x, is_rot=False)
            apply_keyframe_handles(kp_y, scale_node.find('hz'), f_abs, sz_xml, val_y, is_rot=False)
            apply_keyframe_handles(kp_z, scale_node.find('hy'), f_abs, sy_xml, val_z, is_rot=False)

    for fc in action.fcurves:
        fc.update()

    return has_keys_written


class OBJECT_OT_x4_ani_import(bpy.types.Operator):
    bl_idname = "object.x4_ani_import"
    bl_label = "X4 ANIXML to Blender Import"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from . import x4_mesh_import_master
        x4_mesh_import_master.ensure_scene_30_fps(context.scene, operator=self)

        xml_path = getattr(context.scene, "x4_current_xml_path", "")
        root_path = getattr(context.scene, "x4_current_root_path", "")

        if not os.path.exists(xml_path):
            return {'CANCELLED'}

        tree = ET.parse(xml_path)
        source_node = tree.getroot().find(".//source[@geometry]")
        if source_node is None:
            return {'CANCELLED'}

        rel_geo_path = source_node.attrib['geometry']
        from . import x4_mod_paths
        geom_dir = x4_mod_paths.resolve_geometry_dir(
            rel_geo_path,
            xml_filepath=xml_path,
            root_path=root_path,
            context=context,
        )
        ani_path = os.path.normpath(geom_dir + "_DATA.ani")
        if not os.path.exists(ani_path):
            ani_path = os.path.normpath(geom_dir + ".ani")

        anixml_path = ani_path + "xml"
        if not os.path.exists(anixml_path):
            return {'CANCELLED'}

        ani_tree = ET.parse(anixml_path)
        root = ani_tree.getroot()
        parts_found = root.findall(".//part")

        print(f"INFO: Starting animations import for {os.path.basename(anixml_path)}")

        for part_node in parts_found:
            p_name = part_node.attrib.get('name')
            mode = part_node.attrib.get('mode', 'nla')
            obj = find_scene_part_object(p_name)
            if not obj:
                continue

            print(f"PART: {p_name} (mode={mode} -> obj='{obj.name}')")
            base_pos = obj.location.copy()

            if obj.rotation_mode == 'QUATERNION':
                base_rot_quat = obj.rotation_quaternion.copy()
            else:
                base_rot_quat = obj.rotation_euler.to_quaternion()

            use_quaternions = getattr(context.scene, "x4_anim_use_quaternions", False)
            base_rot_euler = base_rot_quat.to_euler('XYZ')
            if use_quaternions:
                obj.rotation_mode = 'QUATERNION'
            else:
                obj.rotation_mode = 'XYZ'
            base_scale = obj.scale.copy()

            if not obj.animation_data:
                obj.animation_data_create()
            while obj.animation_data.nla_tracks:
                obj.animation_data.nla_tracks.remove(obj.animation_data.nla_tracks[0])
            if obj.animation_data.action:
                old_act = obj.animation_data.action
                obj.animation_data.action = None
                if old_act.users == 0:
                    bpy.data.actions.remove(old_act)

            if mode == 'action':
                action_node = part_node.find("action")
                if action_node is not None:
                    act_name = action_node.attrib.get('name', f"{obj.name}Action")
                    is_legacy = action_node.attrib.get('legacy') == "1"
                    key_nodes = action_node.findall("key")
                    if key_nodes:
                        try:
                            action = bpy.data.actions.new(name=act_name)
                            has_keys = populate_action_from_keys(
                                action,
                                key_nodes,
                                base_pos,
                                base_rot_quat,
                                base_rot_euler,
                                base_scale,
                                use_quaternions,
                                is_legacy,
                            )
                            if has_keys:
                                obj.animation_data.action = action
                            else:
                                bpy.data.actions.remove(action)
                        except Exception:
                            print(f"!!! Error at sub-animation part: {p_name}")
                            traceback.print_exc()
            else:
                seq_nodes = part_node.findall("sequence")
                multi_seq = len(seq_nodes) > 1

                for seq_node in seq_nodes:
                    s_name = seq_node.attrib.get('name')
                    is_legacy = seq_node.attrib.get('legacy') == "1"

                    track = obj.animation_data.nla_tracks.new()
                    track.name = s_name

                    clips_nodes = sorted(seq_node.findall("clip"), key=lambda x: int(x.attrib.get('start', 0)))

                    for clip_node in clips_nodes:
                        c_name = clip_node.attrib.get('name')
                        c_start = int(clip_node.attrib.get('start'))
                        c_end = int(clip_node.attrib.get('end'))

                        key_nodes = clip_node.findall("key")
                        if not key_nodes:
                            continue

                        try:
                            act_name = f"ACT_{p_name}_{s_name}_{c_name}" if multi_seq else f"ACT_{p_name}_{c_name}"
                            action = bpy.data.actions.new(name=act_name)

                            has_keys_written = populate_action_from_keys(
                                action,
                                key_nodes,
                                base_pos,
                                base_rot_quat,
                                base_rot_euler,
                                base_scale,
                                use_quaternions,
                                is_legacy,
                            )

                            if not has_keys_written:
                                bpy.data.actions.remove(action)
                                continue

                            tmp_action = bpy.data.actions.new(name="TMP_NLA_BIND")
                            tmp_action.fcurves.new(data_path="location", index=0).keyframe_points.insert(c_start, 0.0)

                            try:
                                strip = track.strips.new(c_name, c_start, tmp_action)
                                strip.action = action
                                strip.action_frame_start = c_start
                                strip.action_frame_end = c_end
                            except RuntimeError:
                                alt_track = obj.animation_data.nla_tracks.new()
                                alt_track.name = f"{s_name}_overlap"
                                strip = alt_track.strips.new(c_name, c_start, tmp_action)
                                strip.action = action
                                strip.action_frame_start = c_start
                                strip.action_frame_end = c_end

                            bpy.data.actions.remove(tmp_action)

                            strip.name = c_name
                            strip.extrapolation = 'HOLD'

                        except Exception:
                            print(f"!!! Error at part: {p_name} | Clip: {c_name}")
                            traceback.print_exc()
                            continue

                    if not track.strips:
                        obj.animation_data.nla_tracks.remove(track)

            obj.location = base_pos
            if use_quaternions:
                obj.rotation_quaternion = base_rot_quat
            else:
                obj.rotation_euler = base_rot_euler
            obj.scale = base_scale

        keep_debug = getattr(context.scene, "x4_keep_debug_files", False)
        if not keep_debug:
            if os.path.exists(anixml_path):
                try:
                    os.remove(anixml_path)
                except Exception:
                    pass

        print("INFO: Animation import finished")
        return {'FINISHED'}


def register():
    bpy.utils.register_class(OBJECT_OT_x4_ani_import)


def unregister():
    bpy.utils.unregister_class(OBJECT_OT_x4_ani_import)


if __name__ == "__main__":
    register()

