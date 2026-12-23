import bpy
import os
import xml.etree.ElementTree as ET
import math
from mathutils import Quaternion, Vector


def calculate_blender_watt(intensity, range_val=1.0, light_type='POINT'):
    if intensity <= 0:
        return 0.0
    return 0.8 * (intensity ** 4) * (range_val ** 2)


def create_light_object(node, light_type, parent_obj, light_col, anim_ctx=None, conn_name=None):
    from . import x4_ani_parser

    name = node.get("name", "XU Light")

    r = (float(node.get("r", 255)) / 255.0) ** 2.2
    g = (float(node.get("g", 255)) / 255.0) ** 2.2
    b = (float(node.get("b", 255)) / 255.0) ** 2.2

    intensity = float(node.get("intensity", 1.0))

    if light_type == 'AMBIENT':
        l_range = 1.0
    else:
        l_range = float(node.get("range", 5.0))

    formula_type = 'POINT'

    if light_type == 'OMNI' or light_type == 'AMBIENT':
        l_data = bpy.data.lights.new(name, 'POINT')
        formula_type = 'POINT'
        l_data.energy = calculate_blender_watt(intensity, l_range, formula_type)
        l_data.specular_factor = float(node.get("specularintensity", 1.0))

    elif light_type == 'SPOT':
        l_data = bpy.data.lights.new(name, 'SPOT')
        formula_type = 'SPOT'
        l_data.energy = calculate_blender_watt(intensity, l_range, formula_type)

        xml_angle = float(node.get("angle", 45.0))
        l_data.spot_size = math.radians(xml_angle)
        l_data.specular_factor = float(node.get("specularintensity", 1.0))

        from rna_prop_ui import rna_idprop_ui_create
        rna_idprop_ui_create(l_data, "gradient_index", default=1, min=1, max=64)
        l_data["gradient_index"] = int(node.get("gradientindex", 1))

    elif light_type == 'BOX':
        l_data = bpy.data.lights.new(name, 'AREA')
        l_data.shape = 'RECTANGLE'
        formula_type = 'BOX'

        size_node = node.find("size")
        if size_node is not None:
            size_x = float(size_node.get("x", 1.0))
            size_z = float(size_node.get("z", 5.0))
        else:
            size_x, size_z = 1.0, 5.0

        l_data.size = size_x
        l_data.size_y = 0.0
        l_data["linear"] = True
        l_data["attenuation"] = float(node.get("spotattenuation", 0.0))

        l_range = size_z
        l_data.energy = calculate_blender_watt(intensity, l_range, formula_type)

    else:
        l_data = bpy.data.lights.new(name, 'AREA')
        l_data.shape = 'RECTANGLE'
        formula_type = 'AREA'

        xml_areax = float(node.get("areax", 1.0))
        xml_areay = float(node.get("areay", 1.0))

        l_data.size = xml_areax if xml_areax > 0.0 else 0.00001
        l_data.size_y = xml_areay if xml_areay > 0.0 else 0.00001

        l_data["linear"] = False
        l_data["attenuation"] = float(node.get("spotattenuation", 0.0))
        l_data.energy = calculate_blender_watt(intensity, l_range, formula_type)

    l_data.color = (r, g, b)

    shadow_attr = node.get("shadow")
    if shadow_attr == "0":
        l_data.use_shadow = False
    else:
        l_data.use_shadow = True

    l_data.use_custom_distance = True
    l_data.cutoff_distance = l_range
    if hasattr(l_data, "distance"):
        l_data.distance = l_range

    own_raw_states = x4_ani_parser.extract_raw_states_from_anim_list(node.find("animations"))
    own_exp_states = None
    if own_raw_states:
        own_exp_states, _, map_frame_fn = x4_ani_parser.expand_animation_states(own_raw_states)
    else:
        gov_owner = anim_ctx['get_governing_owner'](conn_name) if (anim_ctx and conn_name) else None
        map_frame_fn = gov_owner['map_frame'] if gov_owner is not None else (lambda f: [f])

    anim_node = node.find("lightanimations")
    if anim_node is not None:
        intensity_anim = anim_node.find("./lightanimation[@name='intensity']")
        color_anim = anim_node.find("./lightanimation[@name='color']")

        if intensity_anim is not None or color_anim is not None:
            if not l_data.animation_data:
                l_data.animation_data_create()

            action = bpy.data.actions.new(name=f"{name}Action")

            if intensity_anim is not None:
                fcu_energy = action.fcurves.new(data_path="energy")
                for key_tag in intensity_anim.findall("key"):
                    frame_num = int(key_tag.get("frame", 1))
                    xml_value = float(key_tag.get("value", 0.0))

                    calibrated_watt = calculate_blender_watt(xml_value, l_range, formula_type)
                    for mapped_frame in map_frame_fn(frame_num):
                        kp = fcu_energy.keyframe_points.insert(frame=mapped_frame, value=calibrated_watt)
                        kp.interpolation = 'LINEAR'
                fcu_energy.update()

            if color_anim is not None:
                fcu_r = action.fcurves.new(data_path="color", index=0)
                fcu_g = action.fcurves.new(data_path="color", index=1)
                fcu_b = action.fcurves.new(data_path="color", index=2)

                for key_tag in color_anim.findall("key"):
                    frame_num = int(key_tag.get("frame", 1))

                    xml_r = (float(key_tag.get("r", 255)) / 255.0) ** 2.2
                    xml_g = (float(key_tag.get("g", 255)) / 255.0) ** 2.2
                    xml_b = (float(key_tag.get("b", 255)) / 255.0) ** 2.2

                    for mapped_frame in map_frame_fn(frame_num):
                        kp_r = fcu_r.keyframe_points.insert(frame=mapped_frame, value=xml_r)
                        kp_g = fcu_g.keyframe_points.insert(frame=mapped_frame, value=xml_g)
                        kp_b = fcu_b.keyframe_points.insert(frame=mapped_frame, value=xml_b)

                        kp_r.interpolation = 'LINEAR'
                        kp_g.interpolation = 'LINEAR'
                        kp_b.interpolation = 'LINEAR'

                fcu_r.update()
                fcu_g.update()
                fcu_b.update()

            l_data.animation_data.action = action

    l_obj = bpy.data.objects.new(name, l_data)
    light_col.objects.link(l_obj)

    if light_type == 'AMBIENT':
        l_obj["x4_is_ambient"] = 1
        l_obj["x4_ambient_range"] = str(node.get("range", "1E+11")).strip() or "1E+11"
        l_obj["x4_lenseffect"] = "none"
        l_obj["x4_trigger"] = 0
    else:
        lens_attr = node.get("lenseffect")
        if lens_attr is not None:
            l_obj["x4_lenseffect"] = str(lens_attr).strip()
        elif light_type == 'OMNI':
            l_obj["x4_lenseffect"] = "none"

        lighteff_attr = node.get("lighteffect")
        if lighteff_attr is not None:
            try:
                l_obj["x4_lighteffect"] = int(float(lighteff_attr))
            except ValueError:
                l_obj["x4_lighteffect"] = 1

        trig_attr = node.get("trigger")
        if trig_attr is not None:
            try:
                l_obj["x4_trigger"] = int(float(trig_attr))
            except ValueError:
                l_obj["x4_trigger"] = 1 if (lens_attr and str(lens_attr).strip().lower() != "none") else 0
        elif lens_attr is not None:
            l_obj["x4_trigger"] = 1 if str(lens_attr).strip().lower() != "none" else 0

        sh_rng_attr = node.get("shadowrange")
        if sh_rng_attr is not None:
            l_obj["x4_shadowrange"] = str(sh_rng_attr).strip()

    if parent_obj:
        l_obj.parent = parent_obj

    off = node.find("offset")
    if off is not None:
        pos = off.find("position")
        if pos is not None:
            l_obj.location = (float(pos.get("x", 0)), float(pos.get("z", 0)), float(pos.get("y", 0)))

        if light_type != 'AMBIENT':
            quat = off.find("quaternion")
            if quat is not None:
                l_obj.rotation_mode = 'QUATERNION'
                l_obj.rotation_quaternion = Quaternion((
                    float(quat.get("qw", 1)),
                    -float(quat.get("qx", 0)),
                    -float(quat.get("qz", 0)),
                    -float(quat.get("qy", 0)),
                ))
                l_obj.rotation_mode = 'XYZ'

            rot = off.find("rotation")
            if rot is not None:
                yaw = float(rot.get("yaw", 0))
                pitch = float(rot.get("pitch", 0))
                roll = float(rot.get("roll", 0))

                q_pitch = Quaternion((1, 0, 0), math.radians(-pitch))
                q_roll = Quaternion((0, 1, 0), math.radians(-roll))
                q_yaw = Quaternion((0, 0, 1), math.radians(-yaw))

                l_obj.rotation_mode = 'QUATERNION'
                l_obj.rotation_quaternion = q_yaw @ q_pitch @ q_roll
                l_obj.rotation_mode = 'XYZ'
    elif light_type == 'AMBIENT':
        l_obj.location = (0.0, 0.0, 0.0)

    if own_exp_states:
        if not l_obj.animation_data:
            l_obj.animation_data_create()
        tracks_by_seq = {}
        for st in own_exp_states:
            seq_n = st['seq']
            if seq_n not in tracks_by_seq:
                tr = l_obj.animation_data.nla_tracks.new()
                tr.name = seq_n
                tracks_by_seq[seq_n] = tr
            tr = tracks_by_seq[seq_n]
            c_start, c_end = st['exp_start'], st['exp_end']
            act = bpy.data.actions.new(name=f"ACT_{name}_{st['clip']}")
            for axis_i in range(3):
                fc = act.fcurves.new(data_path="location", index=axis_i)
                fc.keyframe_points.insert(c_start, l_obj.location[axis_i]).interpolation = 'LINEAR'
                fc.keyframe_points.insert(c_end, l_obj.location[axis_i]).interpolation = 'LINEAR'
                fc.update()
            tmp_act = bpy.data.actions.new(name="TMP_LIGHT_NLA")
            tmp_act.fcurves.new(data_path="location", index=0).keyframe_points.insert(c_start, 0.0)
            try:
                strip = tr.strips.new(st['clip'], c_start, tmp_act)
                strip.action = act
                strip.action_frame_start = c_start
                strip.action_frame_end = c_end
                strip.name = st['clip']
                strip.extrapolation = 'HOLD'
            finally:
                bpy.data.actions.remove(tmp_act)

    return l_obj


def process_omni_lights(xml_node, parent_obj=None, anim_ctx=None, current_conn_name=None):
    from . import x4_ani_parser
    from . import x4_ani_import

    if anim_ctx is None and xml_node.tag in ("components", "component"):
        anim_ctx = x4_ani_parser.parse_xml_animation_context(xml_node)

    if "Lights" not in bpy.data.collections:
        light_col = bpy.data.collections.new("Lights")
        bpy.context.scene.collection.children.link(light_col)
    else:
        light_col = bpy.data.collections["Lights"]

    if xml_node.tag == "connection":
        current_conn_name = xml_node.get("name")

    current_parent = parent_obj
    if xml_node.tag == "part":
        part_name = xml_node.get("name")
        found_parent = x4_ani_import.find_scene_part_object(part_name)
        if found_parent is not None:
            current_parent = found_parent

    if xml_node.tag == "omni":
        create_light_object(xml_node, 'OMNI', current_parent, light_col, anim_ctx=anim_ctx, conn_name=current_conn_name)
    elif xml_node.tag == "arealight":
        create_light_object(xml_node, 'AREA', current_parent, light_col, anim_ctx=anim_ctx, conn_name=current_conn_name)
    elif xml_node.tag == "spot":
        create_light_object(xml_node, 'SPOT', current_parent, light_col, anim_ctx=anim_ctx, conn_name=current_conn_name)
    elif xml_node.tag == "box":
        create_light_object(xml_node, 'BOX', current_parent, light_col, anim_ctx=anim_ctx, conn_name=current_conn_name)
    elif xml_node.tag == "ambient":
        create_light_object(xml_node, 'AMBIENT', current_parent, light_col, anim_ctx=anim_ctx, conn_name=current_conn_name)

    for child in xml_node:
        process_omni_lights(child, current_parent, anim_ctx=anim_ctx, current_conn_name=current_conn_name)


class OBJECT_OT_x4_light_import(bpy.types.Operator):
    bl_idname = "object.x4_light_import"
    bl_label = "X4 Light Import"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        xml_path = getattr(context.scene, "x4_current_xml_path", "")
        if not os.path.exists(xml_path):
            self.report({'ERROR'}, "No XML path found in scene.")
            return {'CANCELLED'}

        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()

            light_count = (
                len(root.findall(".//omni"))
                + len(root.findall(".//arealight"))
                + len(root.findall(".//spot"))
                + len(root.findall(".//box"))
                + len(root.findall(".//ambient"))
            )

            print("INFO: Processing lights...")
            process_omni_lights(root)
            print(f"INFO: Processed {light_count} lights.")
            try:
                from .panel import x4_planet_crafter
                x4_planet_crafter.refresh_all_scene_planet_sun_probes(
                    scene=context.scene, allow_topology_edit=True, redraw=True
                )
            except Exception:
                pass
            return {'FINISHED'}
        except Exception as e:
            self.report({'ERROR'}, f"Light import failed: {e}")
            return {'CANCELLED'}


def register():
    bpy.utils.register_class(OBJECT_OT_x4_light_import)


def unregister():
    bpy.utils.unregister_class(OBJECT_OT_x4_light_import)

