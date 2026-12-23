import bpy
import bmesh
import math

def to_hex(c):
    if c < 0.0031308:
        srgb = 0.0 if c < 0.0 else c * 12.92
    else:
        srgb = 1.055 * math.pow(c, 1.0 / 2.4) - 0.055
    return hex(max(min(int(srgb * 255 + 0.5), 255), 0))

def toHex(r, g, b):
    rgb = [r, g, b]
    result = ""
    i = 0
    while i < 3:
        val = str(to_hex(rgb[i]))
        val = val[2:]
        if len(val) == 1:
            val = "0" + val
        result += val
        i += 1
    return result

def srgb_to_linearrgb(c):
    if   c < 0:       return 0
    elif c < 0.04045: return c/12.92
    else:             return ((c+0.055)/1.055)**2.4

def hex_to_rgb(h, target_mode='0', alpha=1):
    lin_val = srgb_to_linearrgb(h/0xff)

    if target_mode == 'RGB':
        return (lin_val, lin_val, lin_val, alpha)

    if target_mode == 'RGB_INV':
        inv_val = 1.0 - lin_val
        return (inv_val, inv_val, inv_val, alpha)

    res = [0.0, 0.0, 0.0, alpha]
    res[int(target_mode)] = lin_val
    return tuple(res)

def run_vertex_extraction(obj, source_layer_name, target_layer_name, source_ch_idx, target_mode):
    if not obj or obj.type != 'MESH':
        print("Error: Object is not a mesh.")
        return False

    mesh = obj.data
    loops = len(mesh.loops)

    vcol_source = mesh.vertex_colors.get(source_layer_name)
    if not vcol_source:
        print(f"Error: Source layer '{source_layer_name}' not found.")
        return False

    vcol_target = mesh.vertex_colors.get(target_layer_name) or mesh.vertex_colors.new(name=target_layer_name)

    for l in range(loops):
        c = vcol_source.data[l].color
        vr = '' + toHex(c[0], c[1], c[2]).upper()

        hex_start = int(source_ch_idx) * 2
        selected_hex = vr[hex_start:hex_start+2]
        val = int(selected_hex, 16)

        vcol_target.data[l].color = hex_to_rgb(val, target_mode=target_mode)

    return True
