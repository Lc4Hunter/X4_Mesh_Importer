import bpy
import os
import xml.etree.ElementTree as ET

def get_paintmods_callback(self, context):
    root_path = context.scene.x4_current_root_path
    items = [("NONE", "No paintmod selected", "")]

    if not root_path: return items

    xml_path = os.path.join(root_path, "libraries", "paintmods.xml")
    if not os.path.exists(xml_path): return items

    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
        for paint in root.findall(".//paint"):
            ware = paint.get("ware")
            if ware:
                items.append((ware, ware, ""))
    except Exception as e:
        print(f"Error reading paintmods.xml: {e}")

    return items

class X4_OT_ApplyPaintmod(bpy.types.Operator):
    bl_idname = "x4.apply_paintmod"
    bl_label = "Apply Paintmod to Materials"
    bl_description = "Applies the selected paintmod to the active materials"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        selected_mod = context.scene.x4_selected_paintmod
        if selected_mod == "NONE":
            self.report({'WARNING'}, "No paintmod selected!")
            return {'CANCELLED'}

        root_path = context.scene.x4_current_root_path
        xml_path = os.path.join(root_path, "libraries", "paintmods.xml")

        hue, sat, bright, metal = None, 0.0, 0.0, 0.0
        try:
            tree = ET.parse(xml_path)
            paint_node = tree.getroot().find(f".//paint[@ware='{selected_mod}']")
            if paint_node is not None:
                hue = float(paint_node.get("hue")) if paint_node.get("hue") else None
                sat = float(paint_node.get("saturation", "0.0"))
                bright = float(paint_node.get("brightness", "0.0"))
                metal = float(paint_node.get("metal", "0.0"))
        except:
            self.report({'ERROR'}, "Error reading paintmod values.")
            return {'CANCELLED'}

        meshes = [obj for obj in context.selected_objects if obj.type == 'MESH']
        for obj in meshes:
            for slot in obj.material_slots:
                mat = slot.material
                if not mat or not mat.use_nodes: continue

                nodes = mat.node_tree.nodes
                links = mat.node_tree.links
                bsdf = None

                for n in nodes:
                    if n.type == 'BSDF_PRINCIPLED':
                        bsdf = n
                        break

                if not bsdf: continue

                base_color_input = bsdf.inputs.get('Base Color') or bsdf.inputs[0]
                if not base_color_input.links: continue

                original_link = base_color_input.links[0]
                original_node_out = original_link.from_socket

                for n in list(nodes):
                    if n.name.startswith("PM_"):
                        nodes.remove(n)

                mask_node = nodes.new('ShaderNodeAttribute')
                mask_node.name = "PM_Mask"
                mask_node.attribute_name = "paintmodmask"
                mask_node.location = (bsdf.location.x - 600, bsdf.location.y + 200)

                sep_rgb = nodes.new('ShaderNodeSeparateColor')
                sep_rgb.name = "PM_SepRGB"
                sep_rgb.location = (bsdf.location.x - 400, bsdf.location.y + 200)
                links.new(mask_node.outputs['Color'], sep_rgb.inputs[0])

                hsv_node = nodes.new('ShaderNodeHueSaturation')
                hsv_node.name = "PM_HSV"
                hsv_node.location = (bsdf.location.x - 400, bsdf.location.y)

                hsv_node.inputs['Saturation'].default_value = max(0.0, 1.0 + sat)
                hsv_node.inputs['Value'].default_value = max(0.0, 1.0 + bright)

                if hue is not None:
                    blender_hue = (hue / 360.0)
                    hsv_node.inputs['Hue'].default_value = blender_hue

                links.new(original_node_out, hsv_node.inputs['Color'])

                mix_color = nodes.new('ShaderNodeMix')
                mix_color.name = "PM_MixColor"
                mix_color.data_type = 'RGBA'
                mix_color.blend_type = 'MIX'
                mix_color.location = (bsdf.location.x - 200, bsdf.location.y)

                links.new(sep_rgb.outputs['Red'], mix_color.inputs[0])
                links.new(original_node_out, mix_color.inputs[6])
                links.new(hsv_node.outputs['Color'], mix_color.inputs[7])

                links.new(mix_color.outputs[2], base_color_input)

                if metal > 0.0:
                    met_input = bsdf.inputs.get('Metallic')
                    if met_input:
                        mix_met = nodes.new('ShaderNodeMix')
                        mix_met.name = "PM_MixMet"
                        mix_met.data_type = 'FLOAT'
                        mix_met.location = (bsdf.location.x - 200, bsdf.location.y - 200)

                        if met_input.links:
                            links.new(met_input.links[0].from_socket, mix_met.inputs[2])
                        else:
                            mix_met.inputs[2].default_value = met_input.default_value

                        mix_met.inputs[3].default_value = metal

                        links.new(sep_rgb.outputs['Red'], mix_met.inputs[0])
                        links.new(mix_met.outputs[1], met_input)

        self.report({'INFO'}, f"Paintmod {selected_mod} applied to active materials.")
        return {'FINISHED'}

classes = (X4_OT_ApplyPaintmod,)

def register():
    for cls in classes:
        bpy.utils.register_class(cls)

def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
