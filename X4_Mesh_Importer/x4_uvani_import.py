import bpy
import os
import math
import xml.etree.ElementTree as ET


def interpolate_uv_curve(uv_points, target_f):
    if not uv_points:
        return None
    for f, v, interp in uv_points:
        if abs(f - target_f) <= 1e-5:
            return (v, interp)
    prev_pts = [(f, v, interp) for (f, v, interp) in uv_points if f < target_f]
    next_pts = [(f, v, interp) for (f, v, interp) in uv_points if f > target_f]
    if not prev_pts:
        return (next_pts[0][1], next_pts[0][2])
    if not next_pts:
        return (prev_pts[-1][1], prev_pts[-1][2])
    f1, v1, interp1 = prev_pts[-1]
    f2, v2, _ = next_pts[0]
    if interp1 == 'CONSTANT' or abs(f2 - f1) <= 1e-6:
        return (v1, interp1)
    t = (target_f - f1) / float(f2 - f1)
    return (v1 + (v2 - v1) * t, interp1)


def write_uv_curves_to_action(action, curves_spec, clip_range=None):
    wrote_any = False
    for data_path, array_idx, uv_points in curves_spec:
        if not uv_points:
            continue

        if clip_range is not None:
            c_start, c_end = float(clip_range[0]), float(clip_range[1])
            pts_map = {f: (v, interp) for (f, v, interp) in uv_points if c_start - 1e-5 <= f <= c_end + 1e-5}
            if c_start not in pts_map and not any(abs(f - c_start) <= 1e-5 for f in pts_map):
                iv = interpolate_uv_curve(uv_points, c_start)
                if iv is not None:
                    pts_map[c_start] = iv
            if c_end > c_start and not any(abs(f - c_end) <= 1e-5 for f in pts_map):
                iv = interpolate_uv_curve(uv_points, c_end)
                if iv is not None:
                    pts_map[c_end] = iv
            pts_to_write = [(f, pts_map[f][0], pts_map[f][1]) for f in sorted(pts_map.keys())]
        else:
            pts_to_write = uv_points

        if not pts_to_write:
            continue

        if array_idx is None:
            fcurve = action.fcurves.find(data_path)
            if fcurve is None:
                fcurve = action.fcurves.new(data_path=data_path)
        else:
            fcurve = action.fcurves.find(data_path, index=array_idx)
            if fcurve is None:
                fcurve = action.fcurves.new(data_path=data_path, index=array_idx)

        for f_val, y_val, interp_str in pts_to_write:
            kp = fcurve.keyframe_points.insert(frame=f_val, value=y_val)
            kp.interpolation = interp_str
            wrote_any = True

        fcurve.update()

    return wrote_any


def process_uvani_logic(xml_path):
    if not xml_path or not os.path.exists(xml_path):
        print("ERROR: XML path invalid or file missing.")
        return

    from . import x4_ani_parser
    from . import x4_ani_import

    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
        anim_ctx = x4_ani_parser.parse_xml_animation_context(root)
        conn_info = anim_ctx['conn_info']
        owner_conns = anim_ctx['owner_conns']
        get_governing_owner = anim_ctx['get_governing_owner']

        ani_count = 0

        for conn in root.findall(".//connection"):
            if "textureanimation" not in conn.get("tags", ""):
                part_probe = conn.find(".//part")
                if part_probe is None or part_probe.find("uv_animations") is None:
                    continue

            part_node = conn.find("./parts/part")
            if part_node is None:
                part_node = conn.find(".//part")
            if part_node is None:
                continue
            uv_root = part_node.find("uv_animations")
            if uv_root is None:
                continue

            part_name = part_node.get("name")
            target_obj = x4_ani_import.find_scene_part_object(part_name)
            if not target_obj or target_obj.type != 'MESH':
                continue

            c_name = conn.get("name")
            c_meta = conn_info.get(c_name, {})
            is_state_owner = c_meta.get('is_state_owner', False)
            gov_owner = get_governing_owner(c_name) if c_name else None
            map_frame_fn = gov_owner['map_frame'] if gov_owner is not None else (lambda f: [f])

            for mod in list(target_obj.modifiers):
                if mod.name.startswith("UVWarp"):
                    target_obj.modifiers.remove(mod)

            curves_spec = []
            for uv_ani in uv_root.findall("uv_animation"):
                m_channel = uv_ani.get("mapchannel", "1")
                mod = target_obj.modifiers.new(name="UVWarp", type='UV_WARP')

                try:
                    uv_idx = int(m_channel) - 1
                    if 0 <= uv_idx < len(target_obj.data.uv_layers):
                        mod.uv_layer = target_obj.data.uv_layers[uv_idx].name
                except Exception:
                    pass

                for prop in uv_ani.findall("uv_property"):
                    prop_name = prop.get("name")
                    keys = prop.findall("key")
                    if not keys:
                        continue

                    data_path = None
                    array_idx = None
                    val_transform = lambda v: v

                    if prop_name in ("u_offset", "v_offset"):
                        array_idx = 0 if prop_name == "u_offset" else 1
                        data_path = f'modifiers["{mod.name}"].offset'
                        if prop_name == "v_offset":
                            val_transform = lambda v: -v
                    elif prop_name == "rotation_angle":
                        array_idx = None
                        data_path = f'modifiers["{mod.name}"].rotation'
                        val_transform = lambda v: math.radians(v)
                    elif prop_name in ("u_tile", "v_tile"):
                        array_idx = 0 if prop_name == "u_tile" else 1
                        data_path = f'modifiers["{mod.name}"].scale'
                    else:
                        continue

                    pts_dict = {}
                    for k in keys:
                        f_raw = float(k.get("frame", 1.0))
                        f_val = val_transform(float(k.get("value", 0.0)))
                        interp = (
                            'CONSTANT'
                            if (k.get("in_tangent_type") == "step" or k.get("out_tangent_type") == "step")
                            else 'LINEAR'
                        )
                        for f_mapped in map_frame_fn(f_raw):
                            pts_dict[float(f_mapped)] = (f_val, interp)

                    uv_points = [(f, pts_dict[f][0], pts_dict[f][1]) for f in sorted(pts_dict.keys())]
                    if uv_points:
                        curves_spec.append((data_path, array_idx, uv_points))

            if not curves_spec:
                continue

            if not target_obj.animation_data:
                target_obj.animation_data_create()

            if not is_state_owner:
                print(f"INFO: Found UV Sub-Animation for child object '{target_obj.name}' (Action mode).")
                while target_obj.animation_data.nla_tracks:
                    target_obj.animation_data.nla_tracks.remove(target_obj.animation_data.nla_tracks[0])

                act = target_obj.animation_data.action
                if act is None:
                    act = bpy.data.actions.new(name=f"{part_name}Action")
                    target_obj.animation_data.action = act

                if write_uv_curves_to_action(act, curves_spec, clip_range=None):
                    ani_count += 1
            else:
                owner_data = owner_conns.get(c_name)
                if target_obj.animation_data.nla_tracks:
                    print(f"INFO: Merging UV-Animation into existing NLA strips for '{target_obj.name}'.")
                    multi_strips = sum(len(tr.strips) for tr in target_obj.animation_data.nla_tracks) > 1
                    wrote = False
                    for tr in target_obj.animation_data.nla_tracks:
                        for strip in tr.strips:
                            if strip.action is not None:
                                c_rng = (strip.action_frame_start, strip.action_frame_end) if multi_strips else None
                                if write_uv_curves_to_action(strip.action, curves_spec, clip_range=c_rng):
                                    wrote = True
                    target_obj.animation_data.action = None
                    if wrote:
                        ani_count += 1
                elif owner_data is not None:
                    print(f"INFO: Creating NLA UV-Animation tracks for '{target_obj.name}'.")
                    if target_obj.animation_data.action:
                        old_act = target_obj.animation_data.action
                        target_obj.animation_data.action = None
                        if old_act.users == 0:
                            bpy.data.actions.remove(old_act)

                    single_state = len(owner_data['states']) == 1
                    wrote = False

                    for seq_name in owner_data['seq_order']:
                        seq_states = [st for st in owner_data['states'] if st['seq'] == seq_name]
                        if not seq_states:
                            continue
                        seq_states.sort(key=lambda s: (s['exp_start'], s['exp_end'], s['order_idx']))

                        track = target_obj.animation_data.nla_tracks.new()
                        track.name = seq_name

                        for st in seq_states:
                            c_name_strip = st['clip']
                            c_start, c_end = st['exp_start'], st['exp_end']
                            act = bpy.data.actions.new(name=c_name_strip)
                            c_rng = None if single_state else (c_start, c_end)

                            if not write_uv_curves_to_action(act, curves_spec, clip_range=c_rng):
                                bpy.data.actions.remove(act)
                                continue

                            tmp_act = bpy.data.actions.new(name="TMP_UV_NLA")
                            tmp_act.fcurves.new(data_path="location", index=0).keyframe_points.insert(c_start, 0.0)
                            try:
                                strip = track.strips.new(c_name_strip, c_start, tmp_act)
                                strip.action = act
                                strip.action_frame_start = c_start
                                strip.action_frame_end = c_end
                            except RuntimeError:
                                alt_track = target_obj.animation_data.nla_tracks.new()
                                alt_track.name = f"{seq_name}_overlap"
                                strip = alt_track.strips.new(c_name_strip, c_start, tmp_act)
                                strip.action = act
                                strip.action_frame_start = c_start
                                strip.action_frame_end = c_end
                            finally:
                                bpy.data.actions.remove(tmp_act)

                            strip.name = c_name_strip
                            strip.extrapolation = 'HOLD'
                            wrote = True

                        if not track.strips:
                            target_obj.animation_data.nla_tracks.remove(track)

                    if wrote:
                        ani_count += 1

        if ani_count > 0:
            print(f"DEBUG: UV animations processed for {ani_count} objects.")
        else:
            print("INFO: No UV-Animations found to process.")

        print("INFO: UV-ANI import process finished")

    except Exception as e:
        import traceback
        print(f"ERROR: {str(e)}")
        traceback.print_exc()


class OBJECT_OT_x4_uvani_import(bpy.types.Operator):
    bl_idname = "object.x4_uvani_import"
    bl_label = "X4 UV-Animation Import"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        xml_path = getattr(context.scene, "x4_current_xml_path", "")
        process_uvani_logic(xml_path)
        return {'FINISHED'}


def register():
    bpy.utils.register_class(OBJECT_OT_x4_uvani_import)


def unregister():
    bpy.utils.unregister_class(OBJECT_OT_x4_uvani_import)

