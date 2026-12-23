import bpy
import xml.etree.ElementTree as ET
import os
import math
from mathutils import Quaternion, Vector

def get_or_create_collection(name):
    if name not in bpy.data.collections:
        new_col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(new_col)
    return bpy.data.collections[name]

def safe_float(val, default=0.0):
    if val is None:
        return default
    try:
        return float(val)
    except ValueError:
        return default

def apply_transform(obj, node):
    pos_node = node.find("./offset/position")
    if pos_node is not None:
        obj.location = Vector((
            safe_float(pos_node.get("x")),
            safe_float(pos_node.get("z")),
            safe_float(pos_node.get("y"))
        ))
    else:
        obj.location = Vector((0.0, 0.0, 0.0))

    quat_node = node.find("./offset/quaternion")
    rot_node = node.find("./offset/rotation")
    if quat_node is not None:
        qx = safe_float(quat_node.get("qx"))
        qy = safe_float(quat_node.get("qy"))
        qz = safe_float(quat_node.get("qz"))
        qw = safe_float(quat_node.get("qw", 1.0))
        obj.rotation_mode = 'QUATERNION'
        obj.rotation_quaternion = Quaternion((qw, -qx, -qz, -qy))
        obj.rotation_mode = 'XYZ'
    elif rot_node is not None:
        yaw = safe_float(rot_node.get("yaw"))
        pitch = safe_float(rot_node.get("pitch"))
        roll = safe_float(rot_node.get("roll"))
        q_pitch = Quaternion((1.0, 0.0, 0.0), math.radians(-pitch))
        q_roll = Quaternion((0.0, 1.0, 0.0), math.radians(-roll))
        q_yaw = Quaternion((0.0, 0.0, 1.0), math.radians(-yaw))
        obj.rotation_mode = 'QUATERNION'
        obj.rotation_quaternion = q_yaw @ q_pitch @ q_roll
        obj.rotation_mode = 'XYZ'
    else:
        obj.rotation_mode = 'XYZ'
        obj.rotation_euler = (0.0, 0.0, 0.0)

def parent_to_part(root, obj, node_tag, node_name):
    for part in root.findall(".//part"):
        if part.find(f".//{node_tag}[@name='{node_name}']") is not None:
            part_name = part.get("name")
            if part_name:
                p_obj = bpy.data.objects.get(part_name)
                if not p_obj:
                    for o in bpy.data.objects:
                        if o.name.startswith(part_name + "."):
                            p_obj = o
                            break
                if p_obj:
                    obj.parent = p_obj
            break

def process_emitter_import(xml_filepath):
    print(f"INFO: Importing emitters and sounds from '{os.path.basename(xml_filepath)}'")
    try:
        tree = ET.parse(xml_filepath)
        root = tree.getroot()

        col_trail = get_or_create_collection("Trailemitters")
        col_effects = get_or_create_collection("Effect Emitters")
        col_sounds = get_or_create_collection("Sounds")

        trail_nodes = root.findall(".//trailemitters/emitter")
        emitter_counts = {}
        for emitter in trail_nodes:
            raw_name = emitter.get("name")
            if not raw_name:
                continue

            count = emitter_counts.get(raw_name, 0)
            emitter_counts[raw_name] = count + 1
            e_name = raw_name if count == 0 else f"{raw_name}.{count:03d}"
            e_type = emitter.get("type", "none")

            t_obj = bpy.data.objects.get(e_name)
            if not t_obj:
                t_obj = bpy.data.objects.new(e_name, None)
                t_obj.empty_display_type = 'SPHERE'
                t_obj.empty_display_size = 0.2
                col_trail.objects.link(t_obj)
            else:
                if t_obj.name not in col_trail.objects:
                    for col in list(t_obj.users_collection):
                        col.objects.unlink(t_obj)
                    col_trail.objects.link(t_obj)

            t_obj["subtype"] = "TRAILEMITTER"
            t_obj["traileffect"] = str(e_type)

            if '_RNA_UI' not in t_obj:
                t_obj['_RNA_UI'] = {}
            t_obj['_RNA_UI']["traileffect"] = {"description": "String", "default": "none"}
            try:
                t_obj.id_properties_ui("traileffect").update(description="Trail Effect Name", default="none")
            except Exception:
                pass

            apply_transform(t_obj, emitter)
            parent_to_part(root, t_obj, "emitter", raw_name)

        effect_nodes = root.findall(".//effectemitters/emitter")
        effect_emitter_counts = {}
        for emitter in effect_nodes:
            raw_name = emitter.get("name")
            e_type = emitter.get("type") or emitter.get("ref", "none")
            if not raw_name:
                continue

            count = effect_emitter_counts.get(raw_name, 0)
            effect_emitter_counts[raw_name] = count + 1
            e_name = raw_name if count == 0 else f"{raw_name}.{count:03d}"

            e_obj = bpy.data.objects.get(e_name)
            if not e_obj:
                e_obj = bpy.data.objects.new(e_name, None)
                e_obj.empty_display_type = 'SPHERE'
                e_obj.empty_display_size = 0.2
                col_effects.objects.link(e_obj)
            else:
                if e_obj.name not in col_effects.objects:
                    for col in list(e_obj.users_collection):
                        col.objects.unlink(e_obj)
                    col_effects.objects.link(e_obj)

            e_obj["subtype"] = "EFFECTEMITTER"
            e_obj["effectname"] = str(e_type)

            if '_RNA_UI' not in e_obj:
                e_obj['_RNA_UI'] = {}
            e_obj['_RNA_UI']["effectname"] = {"description": "String", "default": "none"}
            try:
                e_obj.id_properties_ui("effectname").update(description="Effect Name", default="none")
            except Exception:
                pass

            apply_transform(e_obj, emitter)
            parent_to_part(root, e_obj, "emitter", raw_name)

        sound_nodes = root.findall(".//sounds/sound")
        for s_node in sound_nodes:
            name = s_node.get("name")
            s_type = s_node.get("ref") or s_node.get("type", "")
            if not name:
                continue

            obj = bpy.data.objects.get(name)
            if not obj or obj.type != 'SPEAKER':
                if obj:
                    bpy.data.objects.remove(obj, do_unlink=True)
                speaker_data = bpy.data.speakers.new(name=f"{name}_data")
                obj = bpy.data.objects.new(name, speaker_data)
                col_sounds.objects.link(obj)
            else:
                if obj.name not in col_sounds.objects:
                    for col in list(obj.users_collection):
                        col.objects.unlink(obj)
                    col_sounds.objects.link(obj)

            obj.data["soundeffect"] = str(s_type)
            apply_transform(obj, s_node)
            parent_to_part(root, obj, "sound", name)

        print(f"INFO: Imported {len(trail_nodes)} trail emitters, {len(effect_nodes)} effect emitters, and {len(sound_nodes)} sounds.")

    except Exception as e:
        print(f"ERROR: Emitter/Sound import failed: {e}")

class OBJECT_OT_x4_emitter_import(bpy.types.Operator):
    bl_idname = "object.x4_emitter_import"
    bl_label = "X4 Emitter/Sound Import"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        xml_path = getattr(context.scene, "x4_current_xml_path", "")
        if not xml_path or not os.path.exists(xml_path):
            self.report({'ERROR'}, "No XML path found in scene.")
            return {'CANCELLED'}
        process_emitter_import(xml_path)
        return {'FINISHED'}

def register():
    bpy.utils.register_class(OBJECT_OT_x4_emitter_import)

def unregister():
    bpy.utils.unregister_class(OBJECT_OT_x4_emitter_import)
