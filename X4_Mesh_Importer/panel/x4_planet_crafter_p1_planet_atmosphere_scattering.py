import math

SHADER_DEFAULTS = {
    'wavelength_red_Value': 0.65,
    'wavelength_green_Value': 0.57,
    'wavelength_blue_Value': 0.475,
    'ColorAtmo_RGB': (1.0, 1.0, 1.0, 1.0),
    'fOuterRadius_Value': 1025.0,
    'fInnerRadius_Value': 1000.0,
    'fDensity_Value': 1.0,
    'm_ESun_Value': 4.0,
    'm_Kr_Value': 0.0025,
    'm_Km_Value': 0.0010,
    'fScaleDepth_Value': 0.25,
    'g_Value': -0.480,
}

SHADER_PROPS = {
    'wavelength_red': {
        'type': 'float', 'name': 'Wavelength Red',
        'min': 0.05, 'max': 255.0, 'soft_min': 0.20, 'soft_max': 1.50,
        'node': 'wavelength_red_Value',
    },
    'wavelength_green': {
        'type': 'float', 'name': 'Wavelength Green',
        'min': 0.05, 'max': 255.0, 'soft_min': 0.20, 'soft_max': 1.50,
        'node': 'wavelength_green_Value',
    },
    'wavelength_blue': {
        'type': 'float', 'name': 'Wavelength Blue',
        'min': 0.05, 'max': 255.0, 'soft_min': 0.20, 'soft_max': 1.50,
        'node': 'wavelength_blue_Value',
    },
    'color_atmo': {
        'type': 'color', 'name': 'Atmo Color (color_Atmo)',
        'node': 'ColorAtmo_RGB',
    },
    'fOuterRadius': {
        'type': 'float', 'name': 'Outer Radius',
        'min': 0.0, 'max': 1000000000.0, 'soft_min': 100.0, 'soft_max': 100000000.0,
        'node': 'fOuterRadius_Value',
    },
    'fInnerRadius': {
        'type': 'float', 'name': 'Inner Radius',
        'min': 0.0, 'max': 1000000000.0, 'soft_min': 100.0, 'soft_max': 100000000.0,
        'node': 'fInnerRadius_Value',
    },
    'fDensity': {
        'type': 'float', 'name': 'Atmo Density (fDensity)',
        'min': 0.0, 'max': 10.0, 'soft_min': 0.0, 'soft_max': 1.5,
        'node': 'fDensity_Value',
    },
    'm_ESun': {
        'type': 'float', 'name': 'Sun Brightness (m_ESun)',
        'min': 0.0, 'max': 1000.0, 'soft_min': 0.0, 'soft_max': 25.0,
        'node': 'm_ESun_Value',
    },
    'm_Kr': {
        'type': 'float', 'name': 'Rayleigh Scatter (m_Kr)',
        'min': 0.0, 'max': 1.0, 'soft_min': 0.0, 'soft_max': 0.02,
        'node': 'm_Kr_Value',
    },
    'm_Km': {
        'type': 'float', 'name': 'Mie Extinction (m_Km)',
        'min': 0.0, 'max': 1.0, 'soft_min': 0.0, 'soft_max': 0.02,
        'node': 'm_Km_Value',
    },
    'fScaleDepth': {
        'type': 'float', 'name': 'Scale Depth (fScaleDepth)',
        'min': 0.01, 'max': 1.0, 'soft_min': 0.05, 'soft_max': 1.0,
        'node': 'fScaleDepth_Value',
    },
    'g': {
        'type': 'float', 'name': 'Asymmetry (g) [Unused in X4]',
        'min': -0.999, 'max': 0.999,
        'node': 'g_Value',
    },
}


def draw(layout, props, nodes, draw_safe, draw_img, draw_img_with_button):
    row_sync = layout.row()
    row_sync.operator("x4.sync_gas_planet_nodes", text="Refresh / Repair Shader Nodes", icon='FILE_REFRESH')

    box_col = layout.box()
    box_col.label(text="Atmosphere Color & Wavelengths:", icon='COLOR')
    draw_safe(box_col, 'color_atmo', 'ColorAtmo_RGB')

    c_node = nodes.get('ColorAtmo_RGB')
    red_val = float(c_node.outputs[0].default_value[0]) if (c_node and c_node.outputs) else 1.0
    if red_val < 0.998:
        box_col.label(text="Active Mode: Custom Color * col.b^2 (Red < 255)", icon='CHECKMARK')
    else:
        box_col.label(text="Active Mode: Pure Rayleigh Wavelengths (Red = 255)", icon='LIGHT_SUN')
    box_col.label(text="(Alpha is unused in X4; adjust Density & Sun Brightness)", icon='INFO')

    draw_safe(box_col, 'wavelength_red', 'wavelength_red_Value', slider=True)
    draw_safe(box_col, 'wavelength_green', 'wavelength_green_Value', slider=True)
    draw_safe(box_col, 'wavelength_blue', 'wavelength_blue_Value', slider=True)

    box_geo = layout.box()
    box_geo.label(text="Shell Radii & Scale Depth:", icon='MESH_UVSPHERE')
    draw_safe(box_geo, 'fOuterRadius', 'fOuterRadius_Value', slider=True)
    draw_safe(box_geo, 'fInnerRadius', 'fInnerRadius_Value', slider=True)
    draw_safe(box_geo, 'fScaleDepth', 'fScaleDepth_Value', slider=True)

    n_out_r = nodes.get('fOuterRadius_Value')
    n_in_r = nodes.get('fInnerRadius_Value')
    if n_out_r and n_in_r and n_out_r.outputs and n_in_r.outputs:
        r_o = float(n_out_r.outputs[0].default_value)
        r_i = float(n_in_r.outputs[0].default_value)
        if r_o <= r_i:
            box_geo.label(text="Warning: Outer Radius should be > Inner Radius!", icon='ERROR')
        elif r_o > 0.0:
            pct = ((r_o - r_i) / r_o) * 100.0
            box_geo.label(text=f"Shell Thickness: {r_o - r_i:,.1f} ({pct:.2f}% of Outer)", icon='DRIVER_DISTANCE')

    box_sc = layout.box()
    box_sc.label(text="Scattering & Extinction:", icon='LIGHT_SUN')
    draw_safe(box_sc, 'fDensity', 'fDensity_Value', slider=True)
    draw_safe(box_sc, 'm_ESun', 'm_ESun_Value', slider=True)
    draw_safe(box_sc, 'm_Kr', 'm_Kr_Value', slider=True)
    draw_safe(box_sc, 'm_Km', 'm_Km_Value', slider=True)

    box_un = layout.box()
    box_un.label(text="Legacy / Unused in X4 Fragment Shader:", icon='INFO')
    draw_safe(box_un, 'g', 'g_Value', slider=True)


def format_float(val):
    s = f"{float(val):.6f}".rstrip('0')
    if s.endswith('.'):
        s += '0'
    return s


def export_material_properties(nodes, root_dir=""):
    properties = []

    XML_MAP = {
        'color_atmo': ('Color', 'color_Atmo'),
        'wavelength_red': ('Float', 'wavelength_red'),
        'wavelength_green': ('Float', 'wavelength_green'),
        'wavelength_blue': ('Float', 'wavelength_blue'),
        'fOuterRadius': ('Float', 'fOuterRadius'),
        'fInnerRadius': ('Float', 'fInnerRadius'),
        'fDensity': ('Float', 'fDensity'),
        'm_ESun': ('Float', 'm_ESun'),
        'm_Kr': ('Float', 'm_Kr'),
        'm_Km': ('Float', 'm_Km'),
        'fScaleDepth': ('Float', 'fScaleDepth'),
        'g': ('Float', 'g'),
    }

    EXPORT_SEQUENCE = [
        ('prop', 'wavelength_red'),
        ('prop', 'wavelength_green'),
        ('prop', 'wavelength_blue'),
        ('prop', 'color_atmo'),
        ('prop', 'fOuterRadius'),
        ('prop', 'fInnerRadius'),
        ('prop', 'fDensity'),
        ('prop', 'm_ESun'),
        ('prop', 'm_Kr'),
        ('prop', 'm_Km'),
        ('prop', 'fScaleDepth'),
        ('prop', 'g'),
    ]

    for item_type, key in EXPORT_SEQUENCE:
        if item_type == 'prop' and key in SHADER_PROPS:
            data = SHADER_PROPS[key]
            node_name = data.get('node')
            if not node_name:
                continue

            node = nodes.get(node_name)
            if not node or not hasattr(node, "outputs") or not node.outputs:
                continue

            val = node.outputs[0].default_value
            default_val = SHADER_DEFAULTS.get(node_name)
            p_type, xml_name = XML_MAP.get(key, (data['type'].capitalize(), key))

            if data['type'] == 'float':
                formatted_val = format_float(val)
                if default_val is not None:
                    formatted_def = format_float(default_val)
                    if formatted_val == formatted_def or math.isclose(float(val), float(default_val), abs_tol=1e-5):
                        continue

                properties.append({
                    "type": "Float",
                    "name": xml_name,
                    "value": formatted_val,
                })

            elif data['type'] == 'color':
                r = max(0, min(255, int(round(val[0] * 255))))
                g = max(0, min(255, int(round(val[1] * 255))))
                b = max(0, min(255, int(round(val[2] * 255))))
                alpha_f = val[3] if len(val) > 3 else 1.0
                if node_name == 'ColorAtmo_RGB':
                    a_node = nodes.get('ColorAtmo_Alpha_Value')
                    if a_node and hasattr(a_node, "outputs") and a_node.outputs:
                        alpha_f = float(a_node.outputs[0].default_value)
                a = max(0, min(255, int(round(alpha_f * 255))))

                if default_val is not None:
                    def_r = max(0, min(255, int(round(default_val[0] * 255))))
                    def_g = max(0, min(255, int(round(default_val[1] * 255))))
                    def_b = max(0, min(255, int(round(default_val[2] * 255))))
                    def_a = max(0, min(255, int(round(default_val[3] * 255)))) if len(default_val) > 3 else 255

                    if (r, g, b, a) == (def_r, def_g, def_b, def_a):
                        continue

                val_str = f"(color {r} {g} {b})" if a == 255 else f"(color {r} {g} {b} {a})"
                properties.append({
                    "type": "Color",
                    "name": xml_name,
                    "r": str(r),
                    "g": str(g),
                    "b": str(b),
                    "a": str(a),
                    "value": val_str,
                })

    return properties
