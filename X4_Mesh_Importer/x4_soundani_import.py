import bpy
import os
import xml.etree.ElementTree as ET


def process_soundani_logic(xml_path):
    if not xml_path or not os.path.exists(xml_path):
        print("ERROR: XML path invalid or file missing for Sound-Animation import.")
        return

    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
        assigned_count = 0

        for conn in root.findall(".//connection"):
            animations_root = conn.find("animations")
            if animations_root is None:
                continue

            part_node = conn.find(".//part")
            if part_node is None:
                continue

            part_name = part_node.get("name")
            if not part_name:
                continue

            target_obj = bpy.data.objects.get(part_name)
            if not target_obj:
                for obj in bpy.data.objects:
                    if obj.name.startswith(part_name + "."):
                        target_obj = obj
                        break

            if not target_obj:
                continue

            nla_map = {}
            if target_obj.animation_data and target_obj.animation_data.nla_tracks:
                for track in target_obj.animation_data.nla_tracks:
                    t_name = track.name
                    for strip in track.strips:
                        s_name = strip.name.split('.')[0]
                        lookup = f"{t_name}_{s_name}" if t_name != 'generic' else s_name
                        defn = f"generic_{lookup}" if t_name == 'generic' else lookup
                        nla_map[lookup] = (lookup, defn)
                        nla_map[s_name] = (lookup, defn)
                        nla_map[t_name] = (lookup, defn)

            soundstartanims = ""
            soundstartlist = ""
            effectstartanims = ""
            effectstartlist = ""

            for ani in animations_root.findall("animation"):
                a_name = ani.get("name", "")
                if not a_name:
                    continue

                if a_name in nla_map:
                    lookupname, defname = nla_map[a_name]
                else:
                    lookupname = a_name.replace("generic_", "")
                    defname = f"generic_{lookupname}"

                if ani.get("startsound") == "1":
                    sounds_node = ani.find("sounds")
                    if sounds_node is not None:
                        found_sound = False
                        for s_node in sounds_node.findall("sound"):
                            s_local_name = s_node.get("ref", "")

                            if s_local_name:
                                soundstartlist += f"|{defname}#{s_local_name}"
                                found_sound = True
                        if found_sound and f"|{defname}|" not in (soundstartanims + "|"):
                            soundstartanims += f"|{defname}"

                if ani.get("starteffect") == "1":
                    effects_node = ani.find("effects")
                    if effects_node is not None:
                        found_effect = False
                        for e_node in effects_node.findall("effect"):
                            e_ref = e_node.get("ref", "")
                            if e_ref:
                                effectstartlist += f"|{defname}#{e_ref}"
                                found_effect = True
                        if found_effect and f"|{defname}|" not in (effectstartanims + "|"):
                            effectstartanims += f"|{defname}"

            if soundstartanims:
                val_anims = soundstartanims + "|"
                try:
                    setattr(target_obj, "soundstartanims", val_anims)
                except Exception:
                    pass
                target_obj["soundstartanims"] = val_anims

            if soundstartlist:
                val_list = soundstartlist + "|"
                try:
                    setattr(target_obj, "soundstartlist", val_list)
                except Exception:
                    pass
                target_obj["soundstartlist"] = val_list

            if effectstartanims:
                val_eanims = effectstartanims + "|"
                try:
                    setattr(target_obj, "effectstartanims", val_eanims)
                except Exception:
                    pass
                target_obj["effectstartanims"] = val_eanims

            if effectstartlist:
                val_elist = effectstartlist + "|"
                try:
                    setattr(target_obj, "effectstartlist", val_elist)
                except Exception:
                    pass
                target_obj["effectstartlist"] = val_elist

            if soundstartanims or effectstartanims:
                assigned_count += 1
                print(f"INFO: Assigned sound/effect UI data to object '{target_obj.name}': anims='{soundstartanims}|', list='{soundstartlist}|'")

        if assigned_count > 0:
            print(f"INFO: Sound-Animation UI setup completed for {assigned_count} objects.")
        else:
            print("INFO: No Sound-Animation triggers found to configure.")

    except Exception as e:
        print(f"ERROR: Sound-Animation setup failed: {e}")


class OBJECT_OT_x4_soundani_import(bpy.types.Operator):
    bl_idname = "object.x4_soundani_import"
    bl_label = "X4 Sound-Animation Import"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        xml_path = getattr(context.scene, "x4_current_xml_path", "")
        process_soundani_logic(xml_path)
        return {'FINISHED'}


def register():
    bpy.utils.register_class(OBJECT_OT_x4_soundani_import)


def unregister():
    bpy.utils.unregister_class(OBJECT_OT_x4_soundani_import)
