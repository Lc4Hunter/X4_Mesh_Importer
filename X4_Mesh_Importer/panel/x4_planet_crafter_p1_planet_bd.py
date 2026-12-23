from . import x4_planet_crafter_p1_planet_gas as gas_ui

SHADER_DEFAULTS = dict(gas_ui.SHADER_DEFAULTS)
SHADER_DEFAULTS.update({
    'color_glowStr_Value': 1.0,
})

SHADER_PROPS = {
    **gas_ui.SHADER_PROPS,
    'color_glowStr': {'type': 'float', 'name': 'Glow Strength', 'min': 0.0, 'max': 10.0, 'node': 'color_glowStr_Value'},
}


def draw(layout, props, nodes, draw_safe, draw_img, draw_img_with_button):
    gas_ui.draw(layout, props, nodes, draw_safe, draw_img, draw_img_with_button)

    box = layout.box()
    box.label(text="Brown Dwarf Photosphere Glow:", icon='LIGHT_SUN')
    draw_img_with_button(box, 'TEX_color_glow_map', "Glow Map", "GLOW")
    draw_safe(box, 'color_glowStr', 'color_glowStr_Value', slider=True)


def export_material_properties(nodes, root_dir=""):
    properties = gas_ui.export_material_properties(nodes, root_dir=root_dir)

    tex_node = nodes.get('TEX_color_glow_map')
    if tex_node and tex_node.type == 'TEX_IMAGE' and tex_node.image and tex_node.image.filepath:
        formatted = gas_ui._format_x4_texture_path(tex_node.image.filepath, root_dir)
        if formatted:
            properties.append({
                "type": "BitMap",
                "name": "color_glow_map",
                "value": formatted,
            })

    glow_node = nodes.get('color_glowStr_Value')
    if glow_node and hasattr(glow_node, "outputs") and glow_node.outputs:
        val = float(glow_node.outputs[0].default_value)
        def_val = SHADER_DEFAULTS['color_glowStr_Value']
        if abs(val - def_val) > 1e-5:
            properties.append({
                "type": "Float",
                "name": "color_glowStr",
                "value": gas_ui._format_float(val),
            })

    return properties
