import os
import bpy
import xml.etree.ElementTree as ET
from pathlib import Path
from mathutils import Quaternion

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

def assign_egosoft_tags(obj, tag_list, prop_map, group_name=""):
    obj_type = "WAYPOINT" if obj.type == 'EMPTY' else ("GEOMETRY" if obj.type == 'MESH' else "CONNECTION")

    if group_name:
        clean_group = group_name.strip()
        if clean_group and hasattr(obj, "groups"):
            setattr(obj, "groups", clean_group)

    for tag in tag_list:
        assigned = False
        tag_lower = tag.lower()

        if prop_map:
            matched_key = next((k for k in prop_map if k.lower() == tag_lower), None)
            if matched_key:
                group_name_xml = (prop_map[matched_key].get(obj_type) or
                                 prop_map[matched_key].get("CONNECTION") or
                                 prop_map[matched_key].get("ALL"))

                if group_name_xml and hasattr(obj, group_name_xml):
                    prop_group = getattr(obj, group_name_xml)
                    prop_attr = next((a for a in dir(prop_group) if a.lower() == tag_lower), None)
                    if prop_attr:
                        try:
                            setattr(prop_group, prop_attr, True)
                            assigned = True
                        except:
                            prop_group[prop_attr] = True
                            assigned = True

        if not assigned:
            for g_name in ["Waypoints", "ConnectionTags", "GeometryTags", "Meshflags", "Stuff"]:
                if hasattr(obj, g_name):
                    prop_group = getattr(obj, g_name)
                    prop_attr = next((a for a in dir(prop_group) if a.lower() == tag_lower), None)
                    if prop_attr:
                        try:
                            setattr(prop_group, prop_attr, True)
                            assigned = True
                        except:
                            prop_group[prop_attr] = True
                            assigned = True
                        break

def process_waypoints(xml_node, parent_obj=None, created_waypoints=None, prop_map=None):
    if created_waypoints is None:
        created_waypoints = []

    from .x4_xml_import import get_or_create_collection
    wp_col = get_or_create_collection("Waypoints")

    current_parent = parent_obj
    if xml_node.tag == "part":
        part_name = xml_node.get("name")
        if part_name in bpy.data.objects:
            current_parent = bpy.data.objects[part_name]

    if xml_node.tag == "waypoint":
        name = xml_node.get("name", "Waypoint")
        tags_raw = xml_node.get("tags", "")
        group_raw = xml_node.get("group", "")

        pos = (float(xml_node.get("x", 0)), float(xml_node.get("z", 0)), float(xml_node.get("y", 0)))
        rot = Quaternion((
            float(xml_node.get("qw", 1)),
            -float(xml_node.get("qx", 0)),
            -float(xml_node.get("qz", 0)),
            -float(xml_node.get("qy", 0))
        ))

        empty = bpy.data.objects.new(name, None)

        tags_lower = tags_raw.lower()
        if "start" in tags_lower:
            empty.empty_display_type = 'SPHERE'
        elif "end" in tags_lower:
            empty.empty_display_type = 'CUBE'
        else:
            empty.empty_display_type = 'CONE'

        empty.empty_display_size = 5.0
        wp_col.objects.link(empty)

        empty.location = pos
        empty.rotation_mode = 'QUATERNION'
        empty.rotation_quaternion = rot
        empty.rotation_mode = 'XYZ'

        if current_parent:
            empty.parent = current_parent

        empty["waypoint"] = 1
        empty["list"] = ""
        empty["x4_tags"] = tags_raw
        if hasattr(empty, "groups"):
            empty.groups = group_raw

        if tags_raw:
            tag_list = tags_raw.split()
            assign_egosoft_tags(empty, tag_list, prop_map, group_name=group_raw)

        created_waypoints.append((empty, xml_node))

    for child in xml_node:
        process_waypoints(child, current_parent, created_waypoints, prop_map)

    return created_waypoints

def apply_waypoint_links(waypoint_data):
    name_map = {obj.name: obj for obj, node in waypoint_data}

    for obj, node in waypoint_data:
        links_node = node.find("links")
        linked_names = []

        if links_node is not None:
            for link in links_node.findall("link"):
                target_name = link.get("ref")
                if target_name:
                    linked_names.append(target_name)
                    target_obj = name_map.get(target_name)

                    if target_obj:
                        tt = obj.constraints.new(type='TRACK_TO')
                        tt.target = target_obj
                        tt.track_axis = 'TRACK_Y'
                        tt.up_axis = 'UP_Z'
                        tt.target_space = 'WORLD'
                        tt.owner_space = 'WORLD'

        obj["list"] = " ".join(linked_names)

def start_import_chain(root):
    prop_map = get_egosoft_property_map()
    waypoint_data = process_waypoints(root, prop_map=prop_map)
    apply_waypoint_links(waypoint_data)

class OBJECT_OT_x4_waypoint_import(bpy.types.Operator):
    bl_idname = "object.x4_waypoint_import"
    bl_label = "X4 Waypoint Import"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        xml_path = getattr(context.scene, "x4_current_xml_path", "")

        if not xml_path or not os.path.exists(xml_path):
            self.report({'ERROR'}, "No XML path found in scene.")
            return {'CANCELLED'}

        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()

            waypoints_node = root.find(".//waypoints")
            if waypoints_node is not None:
                wp_count = len(waypoints_node.findall(".//waypoint"))
                print("INFO: Processing waypoints...")
                start_import_chain(root)
                print(f"INFO: Processed {wp_count} waypoints.")
            else:
                print("INFO: No waypoints found in XML.")

            return {'FINISHED'}

        except Exception as e:
            self.report({'ERROR'}, f"Waypoint import failed: {e}")
            return {'CANCELLED'}

def register():
    bpy.utils.register_class(OBJECT_OT_x4_waypoint_import)

def unregister():
    bpy.utils.unregister_class(OBJECT_OT_x4_waypoint_import)
