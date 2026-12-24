import bpy
import math
import os
import gzip
import shutil


def normalize_props(props):
    if not props:
        return {}
    norm = dict(props)
    for k, v in props.items():
        if isinstance(k, str):
            kl = k.lower()
            if kl not in norm:
                norm[kl] = v
    return norm


def get_prop(props, names, default=None):
    if not props:
        return default
    if isinstance(names, str):
        names = [names]
    for name in names:
        if name in props and props[name] is not None:
            return props[name]
    lower_map = {k.lower(): v for k, v in props.items() if isinstance(k, str)}
    for name in names:
        nl = name.lower()
        if nl in lower_map and lower_map[nl] is not None:
            return lower_map[nl]
    return default


def get_float(props, names, default=0.0):
    val = get_prop(props, names, None)
    if val is None:
        return float(default)
    try:
        return float(val)
    except (ValueError, TypeError):
        return float(default)


def get_int(props, names, default=0):
    val = get_prop(props, names, None)
    if val is None:
        return int(default)
    try:
        return int(float(val))
    except (ValueError, TypeError):
        return int(default)


def get_color(props, names, default=(1.0, 1.0, 1.0, 1.0)):
    c = get_prop(props, names, None)
    if c and isinstance(c, str):
        is_255 = "color" in c.lower()
        clean = c.replace('(', ' ').replace(')', ' ').replace(',', ' ')
        clean = clean.replace('color', ' ').replace('COLOR', ' ')
        parts = clean.split()
        nums = []
        for p in parts:
            try:
                nums.append(float(p))
            except ValueError:
                pass
        if len(nums) >= 3:
            if is_255 or any(n > 1.0 for n in nums[:3]):
                r, g, b = nums[0] / 255.0, nums[1] / 255.0, nums[2] / 255.0
                a = (nums[3] / 255.0) if len(nums) >= 4 else default[3]
            else:
                r, g, b = nums[0], nums[1], nums[2]
                a = nums[3] if len(nums) >= 4 else default[3]
            return (r, g, b, a)
    return default


def srgb_to_linear(c):
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def mat_has_uv_layer(mat, uv_name):
    found_any_mesh = False
    for mesh in bpy.data.meshes:
        if mat.name in mesh.materials:
            found_any_mesh = True
            if uv_name in mesh.uv_layers:
                return True
    if not found_any_mesh:
        return uv_name in ("uv1", "uv2")
    return False


def mat_has_vcol_layer(mat, layer_name):
    found_any_mesh = False
    for mesh in bpy.data.meshes:
        if mat.name in mesh.materials:
            found_any_mesh = True
            if hasattr(mesh, "color_attributes") and layer_name in mesh.color_attributes:
                return True
            if hasattr(mesh, "vertex_colors") and layer_name in mesh.vertex_colors:
                return True
    if not found_any_mesh:
        return True
    return False


def mat_all_meshes_have_vcol_layer(mat, layer_name):
    found_any_mesh = False
    for mesh in bpy.data.meshes:
        if mat.name in mesh.materials:
            found_any_mesh = True
            has_attr = (
                hasattr(mesh, "color_attributes") and layer_name in mesh.color_attributes
            ) or (
                hasattr(mesh, "vertex_colors") and layer_name in mesh.vertex_colors
            )
            if not has_attr:
                return False
    return found_any_mesh


def refresh_material_ao_factor(mat):
    if mat is None or not getattr(mat, "use_nodes", False) or mat.node_tree is None:
        return
    has_all_ao = mat_all_meshes_have_vcol_layer(mat, "ao")
    nodes = mat.node_tree.nodes
    m_ao = nodes.get("X4_Vertex_AO_Mul")
    if m_ao is not None and len(m_ao.inputs) > 0:
        m_ao.inputs[0].default_value = 1.0 if has_all_ao else 0.0
    mm_ao = nodes.get("X4_MM_AO_Mix")
    if mm_ao is not None and len(mm_ao.inputs) > 0:
        mm_ao.inputs[0].default_value = 1.0 if has_all_ao else 0.0
    boron_fb = nodes.get("Boron_AO_Fallback_Mul")
    if boron_fb is not None and len(boron_fb.inputs) > 0:
        boron_fb.inputs[0].default_value = 0.0 if has_all_ao else 1.0


def link_alpha_to_bsdf(nodes, links, node_bsdf, alpha_sock, is_alpha_clip=False, threshold=0.5, location=(2350, -320)):
    if alpha_sock is None or 'Alpha' not in node_bsdf.inputs:
        return
    if is_alpha_clip:
        gt = nodes.new('ShaderNodeMath')
        gt.name = "X4_Alpha_Clip"
        gt.operation = 'GREATER_THAN'
        gt.inputs[1].default_value = threshold
        gt.location = location
        links.new(alpha_sock, gt.inputs[0])
        links.new(gt.outputs[0], node_bsdf.inputs['Alpha'])
    else:
        links.new(alpha_sock, node_bsdf.inputs['Alpha'])


def setup_blend_mode(mat, blend_mode="NONE", default_opaque=True, prefer_hashed=False):
    bm = (blend_mode or "NONE").upper()
    is_additive = "ADDITIVE" in bm
    is_screen = "SCREEN" in bm
    is_alpha1 = "ALPHA1" in bm
    is_alpha8 = ("ALPHA8" in bm or "PREALPHA8" in bm or "HAZEBLEND" in bm or "ALPHA" in bm) and not is_alpha1
    is_twosided = "TWOSIDED" in bm
    is_single = "SINGLE" in bm

    if is_twosided:
        mat.use_backface_culling = False
    elif is_single:
        mat.use_backface_culling = True
    else:
        mat.use_backface_culling = not (is_additive or is_screen)

    def _set_mat_blend(bm_val, sm_val):
        if hasattr(mat, "blend_method"):
            mat.blend_method = bm_val
        if hasattr(mat, "shadow_method"):
            mat.shadow_method = sm_val

    if is_alpha1:
        _set_mat_blend('CLIP', 'CLIP')
        try:
            mat.alpha_threshold = 0.5
        except AttributeError:
            pass
    elif is_additive or is_screen:
        _set_mat_blend('BLEND', 'NONE')
        if hasattr(mat, "show_transparent_back"):
            mat.show_transparent_back = True
    elif is_alpha8:
        if prefer_hashed:
            _set_mat_blend('HASHED', 'HASHED')
        else:
            _set_mat_blend('BLEND', 'NONE')
    elif not default_opaque:
        _set_mat_blend('BLEND', 'NONE')
    else:
        _set_mat_blend('OPAQUE', 'OPAQUE')

    return {
        "is_additive": is_additive or is_screen,
        "is_screen": is_screen,
        "is_alpha_clip": is_alpha1,
        "is_alpha_blend": is_alpha8,
        "is_alpha": is_alpha1 or is_alpha8,
    }


def resolve_texture_image(rel_path, root_path, is_data=False, unpack_gz=False, keep_unpacked=True):
    if not rel_path:
        return None

    from .. import x4_mod_paths
    scene = getattr(bpy.context, "scene", None)
    xml_path = getattr(scene, "x4_current_xml_path", "") if scene else ""

    full_path, gz_src = x4_mod_paths.resolve_texture_source(
        rel_path,
        root_path=root_path or "",
        extensions=(".dds",),
        unpack_gz=unpack_gz,
        xml_path=xml_path,
    )

    if not full_path and root_path:
        clean_rel = rel_path.replace('\\', os.sep).replace('/', os.sep)
        full_path = os.path.normpath(os.path.join(root_path, clean_rel))
        stem_fp, ext_fp = os.path.splitext(full_path)
        if not ext_fp:
            full_path += ".dds"
        elif ext_fp.lower() != ".dds" and not os.path.exists(full_path):
            if os.path.exists(stem_fp + ".dds") or os.path.exists(stem_fp + ".dds.gz") or os.path.exists(stem_fp + ".gz"):
                full_path = stem_fp + ".dds"

    if not full_path:
        return None

    unpacked_temp = False
    if not os.path.exists(full_path) and unpack_gz:
        gz_candidates = [gz_src] if gz_src else [
            full_path + ".gz",
            os.path.splitext(full_path)[0] + ".gz"
        ]
        for gz_path in gz_candidates:
            if gz_path and os.path.exists(gz_path):
                try:
                    with gzip.open(gz_path, 'rb') as f_in:
                        with open(full_path, 'wb') as f_out:
                            shutil.copyfileobj(f_in, f_out)
                    unpacked_temp = True
                    break
                except Exception as e:
                    print(f"ERROR unpacking {gz_path}: {e}")

    if not os.path.exists(full_path):
        return None

    try:
        img = bpy.data.images.load(full_path, check_existing=True)
        img.colorspace_settings.name = 'Non-Color' if is_data else 'sRGB'
        if unpacked_temp and not keep_unpacked:
            img.pack()
            try:
                os.remove(full_path)
            except Exception:
                pass
        return img
    except Exception as e:
        print(f"ERROR loading texture {full_path}: {e}")
        return None


def add_tex(
    nodes, links, props, root_path, prop_names,
    is_data=False, tiling=None, uv_name=None, uv_socket=None,
    unpack_gz=False, keep_unpacked=True, location=None, mat=None
):
    rel_path = get_prop(props, prop_names, "")
    if not rel_path:
        return None

    img = resolve_texture_image(rel_path, root_path, is_data=is_data, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked)
    if not img:
        return None

    node = nodes.new('ShaderNodeTexImage')
    node.image = img
    if location:
        node.location = location

    need_uv_node = False
    if uv_name and uv_name != "uv1":
        if mat is None or mat_has_uv_layer(mat, uv_name):
            need_uv_node = True

    if isinstance(tiling, (int, float)):
        tiling = (float(tiling), float(tiling))
    has_tiling = tiling is not None and (tiling[0] != 1.0 or tiling[1] != 1.0)

    src_vec = uv_socket
    if src_vec is None and (need_uv_node or has_tiling):
        if need_uv_node:
            uv_node = nodes.new('ShaderNodeUVMap')
            uv_node.uv_map = uv_name
            if location:
                uv_node.location = (location[0] - 450, location[1])
            src_vec = uv_node.outputs['UV']
        else:
            c_node = nodes.new('ShaderNodeTexCoord')
            if location:
                c_node.location = (location[0] - 450, location[1])
            src_vec = c_node.outputs['UV']

    if has_tiling and src_vec is not None:
        m_node = nodes.new('ShaderNodeMapping')
        if location:
            m_node.location = (location[0] - 220, location[1])
        m_node.inputs['Scale'].default_value[0] = tiling[0]
        m_node.inputs['Scale'].default_value[1] = tiling[1]
        links.new(src_vec, m_node.inputs['Vector'])
        links.new(m_node.outputs['Vector'], node.inputs['Vector'])
    elif src_vec is not None:
        links.new(src_vec, node.inputs['Vector'])

    return node


def get_tiling(props, base_name, default_u=1.0, default_v=None):
    if default_v is None:
        default_v = default_u
    u = get_float(props, [f"{base_name}_tiling"], default_u)
    v = get_float(props, [f"{base_name}_tiling_v", f"{base_name}_tiling"], default_v)
    return (u, v)


def build_normal_map(
    nodes, links,
    t_norm, norm_str=1.0,
    t_norm_det=None, norm_det_str=1.0,
    t_height=None, height_str=0.0,
    location=(1600, -400)
):
    normal_out_socket = None

    if t_norm is not None:
        unpack_1 = nodes.new('ShaderNodeVectorMath')
        unpack_1.operation = 'MULTIPLY_ADD'
        unpack_1.inputs[1].default_value = (2.0 * norm_str, 2.0 * norm_str, 0.0)
        unpack_1.inputs[2].default_value = (-norm_str, -norm_str, 0.0)
        unpack_1.location = (location[0] - 600, location[1])
        links.new(t_norm.outputs['Color'], unpack_1.inputs[0])
        xy_sock = unpack_1.outputs['Vector']

        if t_norm_det is not None:
            unpack_2 = nodes.new('ShaderNodeVectorMath')
            unpack_2.operation = 'MULTIPLY_ADD'
            unpack_2.inputs[1].default_value = (2.0 * norm_det_str, 2.0 * norm_det_str, 0.0)
            unpack_2.inputs[2].default_value = (-norm_det_str, -norm_det_str, 0.0)
            unpack_2.location = (location[0] - 600, location[1] - 200)
            links.new(t_norm_det.outputs['Color'], unpack_2.inputs[0])

            add_xy = nodes.new('ShaderNodeVectorMath')
            add_xy.operation = 'ADD'
            add_xy.location = (location[0] - 420, location[1] - 100)
            links.new(xy_sock, add_xy.inputs[0])
            links.new(unpack_2.outputs['Vector'], add_xy.inputs[1])
            xy_sock = add_xy.outputs['Vector']

        dot_xy = nodes.new('ShaderNodeVectorMath')
        dot_xy.operation = 'DOT_PRODUCT'
        dot_xy.location = (location[0] - 260, location[1] - 150)
        links.new(xy_sock, dot_xy.inputs[0])
        links.new(xy_sock, dot_xy.inputs[1])

        one_minus = nodes.new('ShaderNodeMath')
        one_minus.operation = 'SUBTRACT'
        one_minus.use_clamp = True
        one_minus.inputs[0].default_value = 1.0
        one_minus.location = (location[0] - 100, location[1] - 150)
        links.new(dot_xy.outputs['Value'], one_minus.inputs[1])

        sqrt_z = nodes.new('ShaderNodeMath')
        sqrt_z.operation = 'SQRT'
        sqrt_z.location = (location[0] + 50, location[1] - 150)
        links.new(one_minus.outputs[0], sqrt_z.inputs[0])

        comb_z = nodes.new('ShaderNodeCombineXYZ')
        comb_z.location = (location[0] + 200, location[1] - 150)
        links.new(sqrt_z.outputs[0], comb_z.inputs['Z'])

        add_z = nodes.new('ShaderNodeVectorMath')
        add_z.operation = 'ADD'
        add_z.location = (location[0] + 350, location[1])
        links.new(xy_sock, add_z.inputs[0])
        links.new(comb_z.outputs['Vector'], add_z.inputs[1])

        norm_vec = nodes.new('ShaderNodeVectorMath')
        norm_vec.operation = 'NORMALIZE'
        norm_vec.location = (location[0] + 500, location[1])
        links.new(add_z.outputs['Vector'], norm_vec.inputs[0])

        repack = nodes.new('ShaderNodeVectorMath')
        repack.operation = 'MULTIPLY_ADD'
        repack.inputs[1].default_value = (0.5, 0.5, 0.5)
        repack.inputs[2].default_value = (0.5, 0.5, 0.5)
        repack.location = (location[0] + 650, location[1])
        links.new(norm_vec.outputs['Vector'], repack.inputs[0])

        nm = nodes.new('ShaderNodeNormalMap')
        nm.inputs['Strength'].default_value = 1.0
        nm.location = (location[0] + 820, location[1])
        links.new(repack.outputs['Vector'], nm.inputs['Color'])
        normal_out_socket = nm.outputs['Normal']

    if t_height is not None and height_str > 0.0:
        bump = nodes.new('ShaderNodeBump')
        bump.inputs['Strength'].default_value = min(1.0, height_str * 0.50)
        bump.inputs['Distance'].default_value = 0.12
        bump.location = (location[0] + 1020, location[1] - 100)
        links.new(t_height.outputs['Color'], bump.inputs['Height'])
        if normal_out_socket is not None:
            links.new(normal_out_socket, bump.inputs['Normal'])
        normal_out_socket = bump.outputs['Normal']

    return normal_out_socket


def _get_or_create_colormatrix_group():
    ng_name = "X4_ColorMatrix"
    ng = bpy.data.node_groups.get(ng_name)
    if ng is not None:
        return ng

    ng = bpy.data.node_groups.new(ng_name, 'ShaderNodeTree')
    _add_group_socket(ng, False, 'NodeSocketColor', "Color", (1.0, 1.0, 1.0, 1.0))
    _add_group_socket(ng, False, 'NodeSocketFloat', "Brightness", 1.0, 0.0, 100.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', "Saturation", 1.0, 0.0, 10.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', "HueRad", 0.0, -100.0, 100.0)
    _add_group_socket(ng, True, 'NodeSocketColor', "Color")

    g_in = ng.nodes.new('NodeGroupInput')
    g_in.location = (-800, 0)
    g_out = ng.nodes.new('NodeGroupOutput')
    g_out.location = (800, 0)

    v_bright = ng.nodes.new('ShaderNodeVectorMath')
    v_bright.operation = 'SCALE'
    v_bright.location = (-580, 100)
    ng.links.new(g_in.outputs['Color'], v_bright.inputs[0])
    ng.links.new(g_in.outputs['Brightness'], v_bright.inputs['Scale'])

    v_lum = ng.nodes.new('ShaderNodeVectorMath')
    v_lum.operation = 'DOT_PRODUCT'
    v_lum.inputs[1].default_value = (0.3086, 0.6094, 0.0820)
    v_lum.location = (-360, -80)
    ng.links.new(v_bright.outputs['Vector'], v_lum.inputs[0])

    v_csat = ng.nodes.new('ShaderNodeVectorMath')
    v_csat.operation = 'SCALE'
    v_csat.location = (-360, 120)
    ng.links.new(v_bright.outputs['Vector'], v_csat.inputs[0])
    ng.links.new(g_in.outputs['Saturation'], v_csat.inputs['Scale'])

    m_invsat = ng.nodes.new('ShaderNodeMath')
    m_invsat.operation = 'SUBTRACT'
    m_invsat.inputs[0].default_value = 1.0
    m_invsat.location = (-360, -240)
    ng.links.new(g_in.outputs['Saturation'], m_invsat.inputs[1])

    m_lumfac = ng.nodes.new('ShaderNodeMath')
    m_lumfac.operation = 'MULTIPLY'
    m_lumfac.location = (-180, -140)
    ng.links.new(v_lum.outputs['Value'], m_lumfac.inputs[0])
    ng.links.new(m_invsat.outputs[0], m_lumfac.inputs[1])

    v_lumvec = ng.nodes.new('ShaderNodeVectorMath')
    v_lumvec.operation = 'SCALE'
    v_lumvec.inputs[0].default_value = (1.0, 1.0, 1.0)
    v_lumvec.location = (-20, -100)
    ng.links.new(m_lumfac.outputs[0], v_lumvec.inputs['Scale'])

    v_sat = ng.nodes.new('ShaderNodeVectorMath')
    v_sat.operation = 'ADD'
    v_sat.location = (140, 60)
    ng.links.new(v_csat.outputs['Vector'], v_sat.inputs[0])
    ng.links.new(v_lumvec.outputs['Vector'], v_sat.inputs[1])

    v_rot = ng.nodes.new('ShaderNodeVectorRotate')
    v_rot.rotation_type = 'AXIS_ANGLE'
    v_rot.inputs['Center'].default_value = (0.0, 0.0, 0.0)
    v_rot.inputs['Axis'].default_value = (1.0, 1.0, 1.0)
    v_rot.location = (300, 60)
    ng.links.new(v_sat.outputs['Vector'], v_rot.inputs['Vector'])
    ng.links.new(g_in.outputs['HueRad'], v_rot.inputs['Angle'])

    sep = ng.nodes.new('ShaderNodeSeparateXYZ')
    sep.location = (450, 60)
    ng.links.new(v_rot.outputs['Vector'], sep.inputs['Vector'])

    comb = ng.nodes.new('ShaderNodeCombineXYZ')
    comb.location = (660, 60)
    for idx, ch in enumerate(('X', 'Y', 'Z')):
        cl = ng.nodes.new('ShaderNodeClamp')
        cl.inputs['Min'].default_value = 0.0
        cl.inputs['Max'].default_value = 1.0
        cl.location = (555, 120 - idx * 80)
        ng.links.new(sep.outputs[ch], cl.inputs['Value'])
        ng.links.new(cl.outputs['Result'], comb.inputs[ch])

    ng.links.new(comb.outputs['Vector'], g_out.inputs['Color'])
    return ng


def build_paintmod_nodes(
    nodes, links,
    color_after_vcol_sock,
    smooth_sock,
    metal_sock,
    location=(600, 300)
):
    lx, ly = location

    a_paintmask = nodes.new('ShaderNodeAttribute')
    a_paintmask.name = "PM_Mask"
    a_paintmask.attribute_name = "paintmodmask"
    a_paintmask.location = (lx - 400, ly + 250)

    sep_rgb = nodes.new('ShaderNodeSeparateColor')
    sep_rgb.location = (lx - 200, ly + 250)
    links.new(a_paintmask.outputs['Color'], sep_rgb.inputs[0])

    pm_active = nodes.new('ShaderNodeValue')
    pm_active.name = "PM_Active"
    pm_active.location = (lx - 200, ly + 400)
    pm_active.outputs[0].default_value = 0.0

    pm_has_hue = nodes.new('ShaderNodeValue')
    pm_has_hue.name = "PM_Has_Hue"
    pm_has_hue.location = (lx - 600, ly + 100)
    pm_has_hue.outputs[0].default_value = 0.0

    pm_hue_xml = nodes.new('ShaderNodeValue')
    pm_hue_xml.name = "PM_Hue_XML"
    pm_hue_xml.location = (lx - 600, ly)
    pm_hue_xml.outputs[0].default_value = 0.0

    pm_sat = nodes.new('ShaderNodeValue')
    pm_sat.name = "PM_Sat_Shift"
    pm_sat.location = (lx - 600, ly - 100)
    pm_sat.outputs[0].default_value = 0.0

    pm_bright = nodes.new('ShaderNodeValue')
    pm_bright.name = "PM_Val_Shift"
    pm_bright.location = (lx - 600, ly - 200)
    pm_bright.outputs[0].default_value = 0.0

    pm_metal = nodes.new('ShaderNodeValue')
    pm_metal.name = "PM_Metalness"
    pm_metal.location = (lx - 600, ly - 300)
    pm_metal.outputs[0].default_value = 0.0

    pm_smooth = nodes.new('ShaderNodeValue')
    pm_smooth.name = "PM_Smoothness"
    pm_smooth.location = (lx - 600, ly - 400)
    pm_smooth.outputs[0].default_value = 0.0

    math_active = nodes.new('ShaderNodeMath')
    math_active.name = "PM_Mask_Factor"
    math_active.operation = 'MULTIPLY'
    math_active.use_clamp = True
    math_active.location = (lx, ly + 250)
    links.new(sep_rgb.outputs[0], math_active.inputs[0])
    links.new(pm_active.outputs[0], math_active.inputs[1])

    math_mul_has = nodes.new('ShaderNodeMath')
    math_mul_has.operation = 'MULTIPLY'
    math_mul_has.location = (lx - 380, ly + 80)
    links.new(pm_hue_xml.outputs[0], math_mul_has.inputs[0])
    links.new(pm_has_hue.outputs[0], math_mul_has.inputs[1])

    math_hue_masked = nodes.new('ShaderNodeMath')
    math_hue_masked.operation = 'MULTIPLY'
    math_hue_masked.location = (lx - 220, ly + 80)
    links.new(math_mul_has.outputs[0], math_hue_masked.inputs[0])
    links.new(math_active.outputs[0], math_hue_masked.inputs[1])

    math_hue_rad = nodes.new('ShaderNodeMath')
    math_hue_rad.operation = 'MULTIPLY'
    math_hue_rad.inputs[1].default_value = -0.017453292519943295
    math_hue_rad.location = (lx - 60, ly + 80)
    links.new(math_hue_masked.outputs[0], math_hue_rad.inputs[0])

    math_sat_mul = nodes.new('ShaderNodeMath')
    math_sat_mul.operation = 'MULTIPLY'
    math_sat_mul.location = (lx - 380, ly - 100)
    links.new(pm_sat.outputs[0], math_sat_mul.inputs[0])
    links.new(math_active.outputs[0], math_sat_mul.inputs[1])

    math_sat_add = nodes.new('ShaderNodeMath')
    math_sat_add.operation = 'ADD'
    math_sat_add.inputs[1].default_value = 1.0
    math_sat_add.location = (lx - 200, ly - 100)
    links.new(math_sat_mul.outputs[0], math_sat_add.inputs[0])

    math_sat_max = nodes.new('ShaderNodeMath')
    math_sat_max.operation = 'MAXIMUM'
    math_sat_max.inputs[1].default_value = 0.0
    math_sat_max.location = (lx - 40, ly - 100)
    links.new(math_sat_add.outputs[0], math_sat_max.inputs[0])

    math_val_mul = nodes.new('ShaderNodeMath')
    math_val_mul.operation = 'MULTIPLY'
    math_val_mul.location = (lx - 380, ly - 200)
    links.new(pm_bright.outputs[0], math_val_mul.inputs[0])
    links.new(math_active.outputs[0], math_val_mul.inputs[1])

    math_val_add = nodes.new('ShaderNodeMath')
    math_val_add.operation = 'ADD'
    math_val_add.inputs[1].default_value = 1.0
    math_val_add.location = (lx - 200, ly - 200)
    links.new(math_val_mul.outputs[0], math_val_add.inputs[0])

    math_val_max = nodes.new('ShaderNodeMath')
    math_val_max.operation = 'MAXIMUM'
    math_val_max.inputs[1].default_value = 0.0
    math_val_max.location = (lx - 40, ly - 200)
    links.new(math_val_add.outputs[0], math_val_max.inputs[0])

    cm_node = nodes.new('ShaderNodeGroup')
    cm_node.name = "PM_ColorMatrix"
    cm_node.node_tree = _get_or_create_colormatrix_group()
    cm_node.location = (lx + 220, ly - 50)
    links.new(color_after_vcol_sock, cm_node.inputs['Color'])
    links.new(math_val_max.outputs[0], cm_node.inputs['Brightness'])
    links.new(math_sat_max.outputs[0], cm_node.inputs['Saturation'])
    links.new(math_hue_rad.outputs[0], cm_node.inputs['HueRad'])

    math_has_mask = nodes.new('ShaderNodeMath')
    math_has_mask.operation = 'GREATER_THAN'
    math_has_mask.inputs[1].default_value = 0.0001
    math_has_mask.location = (lx + 380, ly + 220)
    links.new(math_active.outputs[0], math_has_mask.inputs[0])

    mix_final_paint = nodes.new('ShaderNodeMix')
    mix_final_paint.name = "PM_Out_Color"
    mix_final_paint.data_type = 'RGBA'
    mix_final_paint.blend_type = 'MIX'
    mix_final_paint.location = (lx + 600, ly)
    links.new(math_has_mask.outputs[0], mix_final_paint.inputs[0])
    links.new(color_after_vcol_sock, mix_final_paint.inputs[6])
    links.new(cm_node.outputs['Color'], mix_final_paint.inputs[7])
    out_color_sock = mix_final_paint.outputs[2]

    out_smooth_sock = smooth_sock
    if smooth_sock is not None:
        mul_sm = nodes.new('ShaderNodeMath')
        mul_sm.operation = 'MULTIPLY'
        mul_sm.location = (lx + 400, ly - 350)
        links.new(pm_smooth.outputs[0], mul_sm.inputs[0])
        links.new(math_active.outputs[0], mul_sm.inputs[1])

        add_sm = nodes.new('ShaderNodeMath')
        add_sm.name = "PM_Out_Smooth"
        add_sm.operation = 'ADD'
        add_sm.use_clamp = True
        add_sm.location = (lx + 600, ly - 350)
        links.new(smooth_sock, add_sm.inputs[0])
        links.new(mul_sm.outputs[0], add_sm.inputs[1])
        out_smooth_sock = add_sm.outputs[0]

    out_metal_sock = metal_sock
    if metal_sock is not None:
        mul_mt = nodes.new('ShaderNodeMath')
        mul_mt.operation = 'MULTIPLY'
        mul_mt.location = (lx + 400, ly - 250)
        links.new(pm_metal.outputs[0], mul_mt.inputs[0])
        links.new(math_active.outputs[0], mul_mt.inputs[1])

        add_mt = nodes.new('ShaderNodeMath')
        add_mt.name = "PM_Out_Metal"
        add_mt.operation = 'ADD'
        add_mt.use_clamp = True
        add_mt.location = (lx + 600, ly - 250)
        links.new(metal_sock, add_mt.inputs[0])
        links.new(mul_mt.outputs[0], add_mt.inputs[1])
        out_metal_sock = add_mt.outputs[0]

    return out_color_sock, out_smooth_sock, out_metal_sock, math_active.outputs[0]


def apply_color_matrix_nodes(nodes, links, color_sock, brightness=1.0, contrast=1.0, saturation=1.0, hue=0.0, location=(800, 0)):
    if abs(brightness - 1.0) < 1e-4 and abs(contrast - 1.0) < 1e-4 and abs(saturation - 1.0) < 1e-4 and abs(hue) < 1e-4:
        return color_sock

    curr = color_sock
    if abs(brightness - 1.0) >= 1e-4 or abs(saturation - 1.0) >= 1e-4 or abs(hue) >= 1e-4:
        hsv = nodes.new('ShaderNodeHueSaturation')
        hsv.location = location
        hsv.inputs['Hue'].default_value = (0.5 + (360.0 - hue) / 360.0) % 1.0 if abs(hue) >= 1e-4 else 0.5
        hsv.inputs['Saturation'].default_value = max(0.0, saturation)
        hsv.inputs['Value'].default_value = max(0.0, brightness)
        links.new(curr, hsv.inputs['Color'])
        curr = hsv.outputs['Color']

    if abs(contrast - 1.0) >= 1e-4:
        bc = nodes.new('ShaderNodeBrightContrast')
        bc.location = (location[0] + 200, location[1])
        bc.inputs['Bright'].default_value = 0.0
        bc.inputs['Contrast'].default_value = contrast - 1.0
        links.new(curr, bc.inputs['Color'])
        curr = bc.outputs['Color']

    return curr


def build_dblend_mix(nodes, links, base_col_sock, base_alp_sock, layer_tex, layer_str, blend_mode_int, location=(0, 0)):
    eff_str = layer_str * layer_str

    m_str = nodes.new('ShaderNodeMix')
    m_str.data_type = 'RGBA'
    m_str.blend_type = 'MULTIPLY'
    m_str.inputs[0].default_value = 1.0
    m_str.inputs[7].default_value = (eff_str, eff_str, eff_str, 1.0)
    m_str.location = (location[0], location[1])
    links.new(layer_tex.outputs['Color'], m_str.inputs[6])

    b_map = {
        1: 'MULTIPLY',
        2: 'ADD',
        3: 'SUBTRACT',
        4: 'SCREEN',
        5: 'OVERLAY',
        6: 'MIX',
    }
    b_type = b_map.get(blend_mode_int, 'MULTIPLY')
    fac = 0.5 if blend_mode_int == 6 else 1.0

    m_mix = nodes.new('ShaderNodeMix')
    m_mix.data_type = 'RGBA'
    m_mix.blend_type = b_type
    m_mix.inputs[0].default_value = fac
    m_mix.location = (location[0] + 200, location[1])
    links.new(base_col_sock, m_mix.inputs[6])
    links.new(m_str.outputs[2], m_mix.inputs[7])
    out_col = m_mix.outputs[2]

    out_alp = base_alp_sock
    if base_alp_sock is not None:
        m_a_str = nodes.new('ShaderNodeMath')
        m_a_str.operation = 'MULTIPLY'
        m_a_str.inputs[1].default_value = eff_str if blend_mode_int in (1, 2, 3) else layer_str
        m_a_str.location = (location[0], location[1] - 180)
        links.new(layer_tex.outputs['Alpha'], m_a_str.inputs[0])

        m_a_op = nodes.new('ShaderNodeMath')
        m_a_op.use_clamp = True
        m_a_op.location = (location[0] + 200, location[1] - 180)
        if blend_mode_int == 2:
            m_a_op.operation = 'ADD'
        elif blend_mode_int == 3:
            m_a_op.operation = 'SUBTRACT'
        else:
            m_a_op.operation = 'MULTIPLY'
        links.new(base_alp_sock, m_a_op.inputs[0])
        links.new(m_a_str.outputs[0], m_a_op.inputs[1])
        out_alp = m_a_op.outputs[0]

    return out_col, out_alp


def link_emission(links, bsdf_node, glow_socket, strength=1.0):
    if 'Emission Color' in bsdf_node.inputs:
        links.new(glow_socket, bsdf_node.inputs['Emission Color'])
    elif 'Emission' in bsdf_node.inputs:
        links.new(glow_socket, bsdf_node.inputs['Emission'])

    if 'Emission Strength' in bsdf_node.inputs:
        bsdf_node.inputs['Emission Strength'].default_value = strength


def build_unlit_output(nodes, links, final_color_sock, final_alpha_sock, mode_flags, location=(1400, 0)):
    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (location[0] + 400, location[1])

    node_emis = nodes.new('ShaderNodeEmission')
    node_emis.location = (location[0], location[1] - 80)

    if mode_flags["is_additive"]:
        if final_alpha_sock is not None:
            m_premul = nodes.new('ShaderNodeMix')
            m_premul.data_type = 'RGBA'
            m_premul.blend_type = 'MULTIPLY'
            m_premul.inputs[0].default_value = 1.0
            m_premul.location = (location[0] - 200, location[1] - 80)
            links.new(final_color_sock, m_premul.inputs[6])
            links.new(final_alpha_sock, m_premul.inputs[7])
            links.new(m_premul.outputs[2], node_emis.inputs['Color'])
        else:
            links.new(final_color_sock, node_emis.inputs['Color'])

        node_trans = nodes.new('ShaderNodeBsdfTransparent')
        node_trans.location = (location[0], location[1] + 80)
        node_add = nodes.new('ShaderNodeAddShader')
        node_add.location = (location[0] + 200, location[1])
        links.new(node_trans.outputs[0], node_add.inputs[0])
        links.new(node_emis.outputs[0], node_add.inputs[1])
        links.new(node_add.outputs[0], node_out.inputs['Surface'])

    elif mode_flags["is_alpha"] and final_alpha_sock is not None:
        links.new(final_color_sock, node_emis.inputs['Color'])
        node_trans = nodes.new('ShaderNodeBsdfTransparent')
        node_trans.location = (location[0], location[1] + 80)
        node_mix = nodes.new('ShaderNodeMixShader')
        node_mix.location = (location[0] + 200, location[1])
        links.new(final_alpha_sock, node_mix.inputs[0])
        links.new(node_trans.outputs[0], node_mix.inputs[1])
        links.new(node_emis.outputs[0], node_mix.inputs[2])
        links.new(node_mix.outputs[0], node_out.inputs['Surface'])

    else:
        links.new(final_color_sock, node_emis.inputs['Color'])
        links.new(node_emis.outputs[0], node_out.inputs['Surface'])

    return node_out


def build_smooth_metal_sockets(nodes, links, props, t_smooth, t_metal, default_smooth=0.0, default_metal=0.0, location=(-600, -400)):
    lx, ly = location
    u_smooth = get_float(props, ['smoothness', 'mat_smoothness', 'smoothstr'], default_smooth)
    u_metal = get_float(props, ['metallness', 'metalness', 'mat_metallness', 'metalstr'], default_metal)

    if t_smooth is not None:
        sep_s = nodes.new('ShaderNodeSeparateColor')
        sep_s.location = (lx, ly)
        links.new(t_smooth.outputs['Color'], sep_s.inputs['Color'])

        math_s = nodes.new('ShaderNodeMath')
        math_s.operation = 'MULTIPLY'
        math_s.use_clamp = True
        math_s.inputs[1].default_value = u_smooth
        math_s.location = (lx + 180, ly)
        links.new(sep_s.outputs['Red'], math_s.inputs[0])
        smooth_sock = math_s.outputs[0]
    else:
        val_s = nodes.new('ShaderNodeValue')
        val_s.outputs[0].default_value = u_smooth
        val_s.location = (lx + 180, ly)
        smooth_sock = val_s.outputs[0]

    if t_metal is not None:
        sep_m = nodes.new('ShaderNodeSeparateColor')
        sep_m.location = (lx, ly - 150)
        links.new(t_metal.outputs['Color'], sep_m.inputs['Color'])

        math_m = nodes.new('ShaderNodeMath')
        math_m.operation = 'MULTIPLY'
        math_m.use_clamp = True
        math_m.inputs[1].default_value = u_metal
        math_m.location = (lx + 180, ly - 150)
        links.new(sep_m.outputs['Red'], math_m.inputs[0])
        metal_sock = math_m.outputs[0]
    else:
        val_m = nodes.new('ShaderNodeValue')
        val_m.outputs[0].default_value = u_metal
        val_m.location = (lx + 180, ly - 150)
        metal_sock = val_m.outputs[0]

    return smooth_sock, metal_sock


def apply_diffuse_detail(nodes, links, t_diff_det, detail_str, diff_sock, smooth_sock, metal_sock, location=(-200, 100)):
    if t_diff_det is None:
        return diff_sock, smooth_sock, metal_sock

    lx, ly = location
    sep_det = nodes.new('ShaderNodeSeparateColor')
    sep_det.location = (lx, ly)
    links.new(t_diff_det.outputs['Color'], sep_det.inputs['Color'])

    m_diff_det = nodes.new('ShaderNodeMix')
    m_diff_det.data_type = 'RGBA'
    m_diff_det.blend_type = 'MULTIPLY'
    m_diff_det.inputs[0].default_value = min(1.0, max(0.0, detail_str))
    m_diff_det.location = (lx + 200, ly + 100)
    links.new(diff_sock, m_diff_det.inputs[6])
    links.new(sep_det.outputs['Red'], m_diff_det.inputs[7])
    diff_sock = m_diff_det.outputs[2]

    if smooth_sock is not None:
        m_sm_det = nodes.new('ShaderNodeMix')
        m_sm_det.data_type = 'RGBA'
        m_sm_det.blend_type = 'OVERLAY'
        m_sm_det.clamp_result = True
        m_sm_det.inputs[0].default_value = min(1.0, max(0.0, detail_str))
        m_sm_det.location = (lx + 200, ly - 50)
        links.new(smooth_sock, m_sm_det.inputs[6])
        links.new(sep_det.outputs['Green'], m_sm_det.inputs[7])

        sep_sm_out = nodes.new('ShaderNodeSeparateColor')
        sep_sm_out.location = (lx + 380, ly - 50)
        links.new(m_sm_det.outputs[2], sep_sm_out.inputs['Color'])
        smooth_sock = sep_sm_out.outputs['Red']

    if metal_sock is not None:
        m_mt_det = nodes.new('ShaderNodeMix')
        m_mt_det.data_type = 'RGBA'
        m_mt_det.blend_type = 'OVERLAY'
        m_mt_det.clamp_result = True
        m_mt_det.inputs[0].default_value = min(1.0, max(0.0, detail_str))
        m_mt_det.location = (lx + 200, ly - 220)
        links.new(metal_sock, m_mt_det.inputs[6])
        links.new(sep_det.outputs['Blue'], m_mt_det.inputs[7])

        sep_mt_out = nodes.new('ShaderNodeSeparateColor')
        sep_mt_out.location = (lx + 380, ly - 220)
        links.new(m_mt_det.outputs[2], sep_mt_out.inputs['Color'])
        metal_sock = sep_mt_out.outputs['Red']

    return diff_sock, smooth_sock, metal_sock


def apply_diffuse_paint_layer(nodes, links, t_paint, paint_str, diff_sock, smooth_sock, metal_sock, is_p2=False, alpha_sock=None, location=(900, 500)):
    if t_paint is None:
        return diff_sock, smooth_sock, metal_sock, alpha_sock

    lx, ly = location
    uv_check = nodes.new('ShaderNodeUVMap')
    uv_check.uv_map = "uv3"
    uv_check.location = (lx - 400, ly + 180)

    vec_len = nodes.new('ShaderNodeVectorMath')
    vec_len.operation = 'LENGTH'
    vec_len.location = (lx - 220, ly + 180)
    links.new(uv_check.outputs['UV'], vec_len.inputs[0])

    has_uv3 = nodes.new('ShaderNodeMath')
    has_uv3.operation = 'GREATER_THAN'
    has_uv3.inputs[1].default_value = 0.00001
    has_uv3.location = (lx - 60, ly + 180)
    links.new(vec_len.outputs['Value'], has_uv3.inputs[0])

    math_p_str = nodes.new('ShaderNodeMath')
    math_p_str.operation = 'MULTIPLY'
    math_p_str.use_clamp = True
    math_p_str.inputs[1].default_value = paint_str
    math_p_str.location = (lx - 60, ly + 40)
    links.new(t_paint.outputs['Alpha'], math_p_str.inputs[0])

    math_p_fac = nodes.new('ShaderNodeMath')
    math_p_fac.operation = 'MULTIPLY'
    math_p_fac.use_clamp = True
    math_p_fac.location = (lx + 100, ly + 100)
    links.new(math_p_str.outputs[0], math_p_fac.inputs[0])
    links.new(has_uv3.outputs[0], math_p_fac.inputs[1])

    m_paint = nodes.new('ShaderNodeMix')
    m_paint.data_type = 'RGBA'
    m_paint.blend_type = 'MIX'
    m_paint.location = (lx + 280, ly + 100)
    links.new(math_p_fac.outputs[0], m_paint.inputs[0])
    links.new(diff_sock, m_paint.inputs[6])
    links.new(t_paint.outputs['Color'], m_paint.inputs[7])
    diff_sock = m_paint.outputs[2]

    if is_p2:
        inv_p = nodes.new('ShaderNodeMath')
        inv_p.operation = 'SUBTRACT'
        inv_p.use_clamp = True
        inv_p.inputs[0].default_value = 1.0
        inv_p.location = (lx + 280, ly - 80)
        links.new(math_p_fac.outputs[0], inv_p.inputs[1])
        mod_sock = inv_p.outputs[0]
    else:
        mul2 = nodes.new('ShaderNodeMath')
        mul2.operation = 'MULTIPLY'
        mul2.use_clamp = True
        mul2.inputs[1].default_value = 2.0
        mul2.location = (lx + 260, ly - 80)
        links.new(math_p_fac.outputs[0], mul2.inputs[0])

        mix_mod = nodes.new('ShaderNodeMix')
        mix_mod.data_type = 'FLOAT'
        mix_mod.inputs[2].default_value = 1.0
        mix_mod.inputs[3].default_value = 0.15
        mix_mod.location = (lx + 420, ly - 80)
        links.new(mul2.outputs[0], mix_mod.inputs[0])
        mod_sock = mix_mod.outputs[0]

    if smooth_sock is not None:
        mul_s = nodes.new('ShaderNodeMath')
        mul_s.operation = 'MULTIPLY'
        mul_s.use_clamp = True
        mul_s.location = (lx + 600, ly - 40)
        links.new(smooth_sock, mul_s.inputs[0])
        links.new(mod_sock, mul_s.inputs[1])
        smooth_sock = mul_s.outputs[0]

    if metal_sock is not None:
        mul_m = nodes.new('ShaderNodeMath')
        mul_m.operation = 'MULTIPLY'
        mul_m.use_clamp = True
        mul_m.location = (lx + 600, ly - 160)
        links.new(metal_sock, mul_m.inputs[0])
        links.new(mod_sock, mul_m.inputs[1])
        metal_sock = mul_m.outputs[0]

    if alpha_sock is not None:
        add_a = nodes.new('ShaderNodeMath')
        add_a.operation = 'ADD'
        add_a.use_clamp = True
        add_a.location = (lx + 280, ly - 220)
        links.new(alpha_sock, add_a.inputs[0])
        links.new(math_p_fac.outputs[0], add_a.inputs[1])
        alpha_sock = add_a.outputs[0]

    return diff_sock, smooth_sock, metal_sock, alpha_sock


def apply_p1_dirt_layer(nodes, links, t_dirt, dirt_str, diff_sock, smooth_sock, alpha_sock=None, location=(1300, 100)):
    if t_dirt is None:
        return diff_sock, smooth_sock, alpha_sock

    lx, ly = location
    a_dirt = nodes.new('ShaderNodeAttribute')
    a_dirt.attribute_name = "dirt"
    a_dirt.location = (lx - 200, ly - 150)

    math_dfac = nodes.new('ShaderNodeMath')
    math_dfac.operation = 'MULTIPLY'
    math_dfac.use_clamp = True
    math_dfac.inputs[1].default_value = dirt_str
    math_dfac.location = (lx, ly - 150)
    links.new(a_dirt.outputs['Fac'], math_dfac.inputs[0])

    m_dirt = nodes.new('ShaderNodeMix')
    m_dirt.data_type = 'RGBA'
    m_dirt.blend_type = 'MULTIPLY'
    m_dirt.location = (lx + 200, ly)
    links.new(math_dfac.outputs[0], m_dirt.inputs[0])
    links.new(diff_sock, m_dirt.inputs[6])
    links.new(t_dirt.outputs['Color'], m_dirt.inputs[7])
    diff_sock = m_dirt.outputs[2]

    if smooth_sock is not None:
        inv_da = nodes.new('ShaderNodeMath')
        inv_da.operation = 'SUBTRACT'
        inv_da.use_clamp = True
        inv_da.inputs[0].default_value = 1.0
        inv_da.location = (lx, ly - 300)
        links.new(t_dirt.outputs['Alpha'], inv_da.inputs[1])

        mul_da = nodes.new('ShaderNodeMath')
        mul_da.operation = 'MULTIPLY'
        mul_da.use_clamp = True
        mul_da.location = (lx + 180, ly - 300)
        links.new(inv_da.outputs[0], mul_da.inputs[0])
        links.new(math_dfac.outputs[0], mul_da.inputs[1])

        keep_s = nodes.new('ShaderNodeMath')
        keep_s.operation = 'SUBTRACT'
        keep_s.use_clamp = True
        keep_s.inputs[0].default_value = 1.0
        keep_s.location = (lx + 340, ly - 300)
        links.new(mul_da.outputs[0], keep_s.inputs[1])

        mul_s = nodes.new('ShaderNodeMath')
        mul_s.operation = 'MULTIPLY'
        mul_s.use_clamp = True
        mul_s.location = (lx + 500, ly - 300)
        links.new(smooth_sock, mul_s.inputs[0])
        links.new(keep_s.outputs[0], mul_s.inputs[1])
        smooth_sock = mul_s.outputs[0]

    if alpha_sock is not None:
        mul_a = nodes.new('ShaderNodeMath')
        mul_a.operation = 'MULTIPLY'
        mul_a.location = (lx + 180, ly - 440)
        links.new(t_dirt.outputs['Alpha'], mul_a.inputs[0])
        links.new(math_dfac.outputs[0], mul_a.inputs[1])

        add_a = nodes.new('ShaderNodeMath')
        add_a.operation = 'ADD'
        add_a.use_clamp = True
        add_a.location = (lx + 360, ly - 440)
        links.new(alpha_sock, add_a.inputs[0])
        links.new(mul_a.outputs[0], add_a.inputs[1])
        alpha_sock = add_a.outputs[0]

    return diff_sock, smooth_sock, alpha_sock


def apply_p2_dirt_layer(nodes, links, t_dirt, dirt_str, diff_sock, smooth_sock, metal_sock, height_or_diff_r_sock=None, location=(1300, 100)):
    if t_dirt is None:
        return diff_sock, smooth_sock, metal_sock

    lx, ly = location
    a_dirt = nodes.new('ShaderNodeAttribute')
    a_dirt.attribute_name = "dirt"
    a_dirt.location = (lx - 400, ly - 150)

    math_dfac = nodes.new('ShaderNodeMath')
    math_dfac.operation = 'MULTIPLY'
    math_dfac.use_clamp = True
    math_dfac.inputs[1].default_value = dirt_str
    math_dfac.location = (lx - 200, ly - 150)
    links.new(a_dirt.outputs['Fac'], math_dfac.inputs[0])

    curr_fac = math_dfac.outputs[0]

    if height_or_diff_r_sock is not None:
        inv_h = nodes.new('ShaderNodeMath')
        inv_h.operation = 'SUBTRACT'
        inv_h.use_clamp = True
        inv_h.inputs[0].default_value = 1.0
        inv_h.location = (lx - 200, ly - 300)
        links.new(height_or_diff_r_sock, inv_h.inputs[1])

        mul_h = nodes.new('ShaderNodeMath')
        mul_h.operation = 'MULTIPLY'
        mul_h.use_clamp = True
        mul_h.location = (lx - 40, ly - 220)
        links.new(curr_fac, mul_h.inputs[0])
        links.new(inv_h.outputs[0], mul_h.inputs[1])
        curr_fac = mul_h.outputs[0]

    mul_da = nodes.new('ShaderNodeMath')
    mul_da.operation = 'MULTIPLY'
    mul_da.use_clamp = True
    mul_da.location = (lx + 120, ly - 150)
    links.new(curr_fac, mul_da.inputs[0])
    links.new(t_dirt.outputs['Alpha'], mul_da.inputs[1])

    m_dirt = nodes.new('ShaderNodeMix')
    m_dirt.data_type = 'RGBA'
    m_dirt.blend_type = 'MIX'
    m_dirt.location = (lx + 320, ly)
    links.new(mul_da.outputs[0], m_dirt.inputs[0])
    links.new(diff_sock, m_dirt.inputs[6])
    links.new(t_dirt.outputs['Color'], m_dirt.inputs[7])
    diff_sock = m_dirt.outputs[2]

    inv_fac = nodes.new('ShaderNodeMath')
    inv_fac.operation = 'SUBTRACT'
    inv_fac.use_clamp = True
    inv_fac.inputs[0].default_value = 1.0
    inv_fac.location = (lx + 320, ly - 200)
    links.new(mul_da.outputs[0], inv_fac.inputs[1])

    if smooth_sock is not None:
        mul_s = nodes.new('ShaderNodeMath')
        mul_s.operation = 'MULTIPLY'
        mul_s.use_clamp = True
        mul_s.location = (lx + 500, ly - 160)
        links.new(smooth_sock, mul_s.inputs[0])
        links.new(inv_fac.outputs[0], mul_s.inputs[1])
        smooth_sock = mul_s.outputs[0]

    if metal_sock is not None:
        mul_m = nodes.new('ShaderNodeMath')
        mul_m.operation = 'MULTIPLY'
        mul_m.use_clamp = True
        mul_m.location = (lx + 500, ly - 300)
        links.new(metal_sock, mul_m.inputs[0])
        links.new(inv_fac.outputs[0], mul_m.inputs[1])
        metal_sock = mul_m.outputs[0]

    return diff_sock, smooth_sock, metal_sock


def build_glow_chain(
    nodes, links, props,
    t_glow, t_glow_det=None, t_gradient=None,
    is_p2=False, location=(1700, -250)
):
    lx, ly = location
    glow_str = get_float(props, ['color_glowstr', 'glowstr'], 1.0)
    dyn_glow = get_float(props, ['mat_dynamicglow'], 1.0)
    use_eng_glow = get_float(props, ['use_engineglow'], 0.0)
    eng_glow_str = get_float(props, ['mat_engineglow'], 1.0)
    total_str = glow_str * dyn_glow

    if t_glow is None:
        glow_col = get_color(props, ['color_glow_color', 'color_emissive'], (0.0, 0.0, 0.0, 1.0))
        if any(c > 0.0 for c in glow_col[:3]) and total_str > 0.0:
            rgb_n = nodes.new('ShaderNodeRGB')
            rgb_n.outputs[0].default_value = (
                glow_col[0] * total_str,
                glow_col[1] * total_str,
                glow_col[2] * total_str,
                1.0
            )
            rgb_n.location = (lx, ly)
            return rgb_n.outputs[0]
        return None

    if is_p2 and use_eng_glow > 0.0 and t_gradient is not None:
        idx_val = get_float(props, ['index'], 0.0)
        v_coord = 1.0 - ((idx_val + 0.5) / 16.0)

        sep_g = nodes.new('ShaderNodeSeparateColor')
        sep_g.location = (lx - 400, ly)
        links.new(t_glow.outputs['Color'], sep_g.inputs['Color'])

        comb_uv = nodes.new('ShaderNodeCombineXYZ')
        comb_uv.inputs['Y'].default_value = v_coord
        comb_uv.location = (lx - 220, ly)
        links.new(sep_g.outputs['Red'], comb_uv.inputs['X'])
        links.new(comb_uv.outputs['Vector'], t_gradient.inputs['Vector'])

        eff_eng = total_str * (eng_glow_str if eng_glow_str > 0.0 else 1.0)
        m_eng = nodes.new('ShaderNodeMix')
        m_eng.data_type = 'RGBA'
        m_eng.blend_type = 'MULTIPLY'
        m_eng.inputs[0].default_value = 1.0
        m_eng.inputs[7].default_value = (eff_eng, eff_eng, eff_eng, 1.0)
        m_eng.location = (lx + 150, ly)
        links.new(t_gradient.outputs['Color'], m_eng.inputs[6])
        glow_sock = m_eng.outputs[2]
    else:
        math_a9 = nodes.new('ShaderNodeMath')
        math_a9.operation = 'MULTIPLY_ADD'
        math_a9.inputs[1].default_value = 9.0
        math_a9.inputs[2].default_value = 1.0
        math_a9.location = (lx - 420, ly - 120)
        links.new(t_glow.outputs['Alpha'], math_a9.inputs[0])

        math_pre = nodes.new('ShaderNodeMath')
        math_pre.operation = 'MULTIPLY'
        math_pre.inputs[1].default_value = dyn_glow
        math_pre.location = (lx - 250, ly - 120)
        links.new(math_a9.outputs[0], math_pre.inputs[0])

        m_pre_glow = nodes.new('ShaderNodeMix')
        m_pre_glow.data_type = 'RGBA'
        m_pre_glow.blend_type = 'MULTIPLY'
        m_pre_glow.inputs[0].default_value = 1.0
        m_pre_glow.location = (lx - 250, ly + 40)
        links.new(t_glow.outputs['Color'], m_pre_glow.inputs[6])
        links.new(math_pre.outputs[0], m_pre_glow.inputs[7])
        glow_col_sock = m_pre_glow.outputs[2]

        if is_p2:
            glow_hue = get_float(props, ['glow_hue'], 0.5)
            glow_sat = get_float(props, ['glow_saturation'], 1.0)
            cm_glow = nodes.new('ShaderNodeGroup')
            cm_glow.name = "Glow_ColorMatrix"
            cm_glow.node_tree = _get_or_create_colormatrix_group()
            cm_glow.location = (lx - 60, ly + 40)
            cm_glow.inputs['Brightness'].default_value = 1.0
            cm_glow.inputs['Saturation'].default_value = max(0.0, glow_sat)
            cm_glow.inputs['HueRad'].default_value = math.radians((glow_hue - 0.5) * 360.0)
            links.new(glow_col_sock, cm_glow.inputs['Color'])
            glow_col_sock = cm_glow.outputs['Color']

        m_glow_str = nodes.new('ShaderNodeMix')
        m_glow_str.data_type = 'RGBA'
        m_glow_str.blend_type = 'MULTIPLY'
        m_glow_str.inputs[0].default_value = 1.0
        m_glow_str.inputs[7].default_value = (total_str, total_str, total_str, 1.0)
        m_glow_str.location = (lx + 140, ly)
        links.new(glow_col_sock, m_glow_str.inputs[6])
        glow_sock = m_glow_str.outputs[2]

    if t_glow_det is not None:
        g_det_str = max(0.0, get_float(props, ['glow_detailstr'], 1.0))
        m_det_scale = nodes.new('ShaderNodeMix')
        m_det_scale.data_type = 'RGBA'
        m_det_scale.blend_type = 'MULTIPLY'
        m_det_scale.inputs[0].default_value = 1.0
        m_det_scale.inputs[7].default_value = (g_det_str, g_det_str, g_det_str, 1.0)
        m_det_scale.location = (lx + 320, ly - 120)
        links.new(t_glow_det.outputs['Color'], m_det_scale.inputs[6])

        m_glow_det = nodes.new('ShaderNodeMix')
        m_glow_det.data_type = 'RGBA'
        m_glow_det.blend_type = 'MULTIPLY'
        m_glow_det.inputs[0].default_value = 1.0
        m_glow_det.location = (lx + 500, ly)
        links.new(glow_sock, m_glow_det.inputs[6])
        links.new(m_det_scale.outputs[2], m_glow_det.inputs[7])
        glow_sock = m_glow_det.outputs[2]

    return glow_sock


def add_global_color_tweaks(nodes, links, color_sock, gamma_val=1.0, sat_val=1.0, location=(1800, 100)):
    tweak_gamma = nodes.new('ShaderNodeGamma')
    tweak_gamma.name = "Global_Gamma_Tweak"
    tweak_gamma.inputs['Gamma'].default_value = gamma_val
    tweak_gamma.location = location

    tweak_hsv = nodes.new('ShaderNodeHueSaturation')
    tweak_hsv.name = "Global_Sat_Tweak"
    tweak_hsv.inputs['Saturation'].default_value = sat_val
    tweak_hsv.location = (location[0] + 200, location[1])

    links.new(color_sock, tweak_gamma.inputs['Color'])
    links.new(tweak_gamma.outputs['Color'], tweak_hsv.inputs['Color'])
    return tweak_hsv.outputs['Color']


def connect_smooth_metal_to_bsdf(
    nodes, links, node_bsdf, smooth_sock, metal_sock, props=None,
    smooth_scale=0.78, metal_scale=0.85, specular_val=0.42, location=(1900, -100)
):
    lx, ly = location
    if smooth_sock is not None:
        sm_scale = nodes.new('ShaderNodeMath')
        sm_scale.name = "Global_Smooth_Scale"
        sm_scale.operation = 'MULTIPLY'
        sm_scale.use_clamp = True
        sm_scale.inputs[1].default_value = smooth_scale
        sm_scale.location = (lx - 170, ly)
        links.new(smooth_sock, sm_scale.inputs[0])

        inv_s = nodes.new('ShaderNodeMath')
        inv_s.name = "X4_Smooth_To_Rough"
        inv_s.operation = 'SUBTRACT'
        inv_s.use_clamp = True
        inv_s.inputs[0].default_value = 1.0
        inv_s.location = (lx, ly)
        links.new(sm_scale.outputs[0], inv_s.inputs[1])
        if 'Roughness' in node_bsdf.inputs:
            links.new(inv_s.outputs[0], node_bsdf.inputs['Roughness'])

    if metal_sock is not None and 'Metallic' in node_bsdf.inputs:
        mt_scale = nodes.new('ShaderNodeMath')
        mt_scale.name = "Global_Metal_Scale"
        mt_scale.operation = 'MULTIPLY'
        mt_scale.use_clamp = True
        mt_scale.inputs[1].default_value = metal_scale
        mt_scale.location = (lx - 170, ly - 150)
        links.new(metal_sock, mt_scale.inputs[0])
        links.new(mt_scale.outputs[0], node_bsdf.inputs['Metallic'])

    if specular_val is not None:
        if 'Specular IOR Level' in node_bsdf.inputs:
            node_bsdf.inputs['Specular IOR Level'].default_value = specular_val
        elif 'Specular' in node_bsdf.inputs:
            node_bsdf.inputs['Specular'].default_value = specular_val

    if props is not None and 'Anisotropic' in node_bsdf.inputs:
        aniso_x = get_float(props, ['anisox'], 1.0)
        aniso_y = get_float(props, ['anisoy'], 1.0)
        if abs(aniso_x - aniso_y) > 0.01:
            hi = max(abs(aniso_x), abs(aniso_y), 0.001)
            lo = min(abs(aniso_x), abs(aniso_y))
            node_bsdf.inputs['Anisotropic'].default_value = min(1.0, max(0.0, 1.0 - (lo / hi)))


def _clear_group_sockets(ng):
    if hasattr(ng, "interface"):
        ng.interface.clear()
    else:
        ng.inputs.clear()
        ng.outputs.clear()


def _add_group_socket(ng, is_output, socket_type, name, default_val=None, min_val=None, max_val=None):
    if hasattr(ng, "interface"):
        in_out = 'OUTPUT' if is_output else 'INPUT'
        sock = ng.interface.new_socket(name=name, in_out=in_out, socket_type=socket_type)
    else:
        coll = ng.outputs if is_output else ng.inputs
        sock = coll.new(socket_type, name)
    if not is_output and default_val is not None:
        sock.default_value = default_val
    if min_val is not None and hasattr(sock, "min_value"):
        sock.min_value = min_val
    if max_val is not None and hasattr(sock, "max_value"):
        sock.max_value = max_val
    return sock


def get_or_create_pattern_uv_group():
    grp_name = "X4_Paintmod_Pattern_UV"
    existing = bpy.data.node_groups.get(grp_name)
    if existing is not None:
        return existing

    ng = bpy.data.node_groups.new(grp_name, 'ShaderNodeTree')
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Scale', 16.0, 0.001, 100000.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Sharpness', 10.0, 0.0, 200.0)
    _add_group_socket(ng, True, 'NodeSocketVector', 'UV_X')
    _add_group_socket(ng, True, 'NodeSocketVector', 'UV_Y')
    _add_group_socket(ng, True, 'NodeSocketVector', 'UV_Z')
    _add_group_socket(ng, True, 'NodeSocketFloat', 'Weight_X')
    _add_group_socket(ng, True, 'NodeSocketFloat', 'Weight_Y')
    _add_group_socket(ng, True, 'NodeSocketFloat', 'Weight_Z')

    nodes = ng.nodes
    links = ng.links

    n_in = nodes.new('NodeGroupInput')
    n_in.location = (-900, 0)
    n_out = nodes.new('NodeGroupOutput')
    n_out.location = (700, 0)

    tex_coord = nodes.new('ShaderNodeTexCoord')
    tex_coord.location = (-900, 300)

    max_scale = nodes.new('ShaderNodeMath')
    max_scale.operation = 'MAXIMUM'
    max_scale.inputs[1].default_value = 0.001
    max_scale.location = (-700, 120)
    links.new(n_in.outputs['Scale'], max_scale.inputs[0])

    inv_scale = nodes.new('ShaderNodeMath')
    inv_scale.operation = 'DIVIDE'
    inv_scale.inputs[0].default_value = 1.0
    inv_scale.location = (-520, 120)
    links.new(max_scale.outputs[0], inv_scale.inputs[1])

    vec_scale = nodes.new('ShaderNodeVectorMath')
    vec_scale.operation = 'SCALE'
    vec_scale.location = (-340, 260)
    links.new(tex_coord.outputs['Object'], vec_scale.inputs['Vector'])
    links.new(inv_scale.outputs[0], vec_scale.inputs['Scale'])

    sep_p = nodes.new('ShaderNodeSeparateXYZ')
    sep_p.location = (-140, 260)
    links.new(vec_scale.outputs['Vector'], sep_p.inputs['Vector'])

    neg_x = nodes.new('ShaderNodeMath')
    neg_x.operation = 'MULTIPLY_ADD'
    neg_x.inputs[1].default_value = -1.0
    neg_x.inputs[2].default_value = -0.5
    neg_x.location = (80, 420)
    links.new(sep_p.outputs['X'], neg_x.inputs[0])

    neg_y = nodes.new('ShaderNodeMath')
    neg_y.operation = 'MULTIPLY_ADD'
    neg_y.inputs[1].default_value = -1.0
    neg_y.inputs[2].default_value = -0.5
    neg_y.location = (80, 260)
    links.new(sep_p.outputs['Y'], neg_y.inputs[0])

    pos_y = nodes.new('ShaderNodeMath')
    pos_y.operation = 'ADD'
    pos_y.inputs[1].default_value = 0.5
    pos_y.location = (80, 120)
    links.new(sep_p.outputs['Y'], pos_y.inputs[0])

    pos_z = nodes.new('ShaderNodeMath')
    pos_z.operation = 'ADD'
    pos_z.inputs[1].default_value = 0.5
    pos_z.location = (80, -20)
    links.new(sep_p.outputs['Z'], pos_z.inputs[0])

    uv_x = nodes.new('ShaderNodeCombineXYZ')
    uv_x.location = (360, 400)
    links.new(neg_y.outputs[0], uv_x.inputs['X'])
    links.new(pos_z.outputs[0], uv_x.inputs['Y'])
    links.new(uv_x.outputs['Vector'], n_out.inputs['UV_X'])

    uv_y = nodes.new('ShaderNodeCombineXYZ')
    uv_y.location = (360, 220)
    links.new(neg_x.outputs[0], uv_y.inputs['X'])
    links.new(pos_z.outputs[0], uv_y.inputs['Y'])
    links.new(uv_y.outputs['Vector'], n_out.inputs['UV_Y'])

    uv_z = nodes.new('ShaderNodeCombineXYZ')
    uv_z.location = (360, 40)
    links.new(neg_x.outputs[0], uv_z.inputs['X'])
    links.new(pos_y.outputs[0], uv_z.inputs['Y'])
    links.new(uv_z.outputs['Vector'], n_out.inputs['UV_Z'])

    geom = nodes.new('ShaderNodeNewGeometry')
    geom.location = (-900, -260)

    v_trans = nodes.new('ShaderNodeVectorTransform')
    v_trans.vector_type = 'NORMAL'
    v_trans.convert_from = 'WORLD'
    v_trans.convert_to = 'OBJECT'
    v_trans.location = (-700, -260)
    links.new(geom.outputs['Normal'], v_trans.inputs['Vector'])

    v_abs = nodes.new('ShaderNodeVectorMath')
    v_abs.operation = 'ABSOLUTE'
    v_abs.location = (-520, -260)
    links.new(v_trans.outputs['Vector'], v_abs.inputs[0])

    v_eps = nodes.new('ShaderNodeVectorMath')
    v_eps.operation = 'ADD'
    v_eps.inputs[1].default_value = (1e-4, 1e-4, 1e-4)
    v_eps.location = (-340, -260)
    links.new(v_abs.outputs['Vector'], v_eps.inputs[0])

    sep_n = nodes.new('ShaderNodeSeparateXYZ')
    sep_n.location = (-160, -260)
    links.new(v_eps.outputs['Vector'], sep_n.inputs['Vector'])

    max_sharp = nodes.new('ShaderNodeMath')
    max_sharp.operation = 'MAXIMUM'
    max_sharp.inputs[1].default_value = 0.01
    max_sharp.location = (-340, -100)
    links.new(n_in.outputs['Sharpness'], max_sharp.inputs[0])

    pows = []
    for idx, axis in enumerate(('X', 'Y', 'Z')):
        pw = nodes.new('ShaderNodeMath')
        pw.operation = 'POWER'
        pw.location = (60, -180 - idx * 140)
        links.new(sep_n.outputs[axis], pw.inputs[0])
        links.new(max_sharp.outputs[0], pw.inputs[1])
        pows.append(pw.outputs[0])

    add_xy = nodes.new('ShaderNodeMath')
    add_xy.operation = 'ADD'
    add_xy.location = (240, -320)
    links.new(pows[0], add_xy.inputs[0])
    links.new(pows[1], add_xy.inputs[1])

    add_xyz = nodes.new('ShaderNodeMath')
    add_xyz.operation = 'ADD'
    add_xyz.location = (400, -380)
    links.new(add_xy.outputs[0], add_xyz.inputs[0])
    links.new(pows[2], add_xyz.inputs[1])

    for idx, out_name in enumerate(('Weight_X', 'Weight_Y', 'Weight_Z')):
        dv = nodes.new('ShaderNodeMath')
        dv.operation = 'DIVIDE'
        dv.location = (540, -180 - idx * 140)
        links.new(pows[idx], dv.inputs[0])
        links.new(add_xyz.outputs[0], dv.inputs[1])
        links.new(dv.outputs[0], n_out.inputs[out_name])

    return ng


def get_or_create_pattern_blend_group():
    grp_name = "X4_Paintmod_Pattern_Blend"
    existing = bpy.data.node_groups.get(grp_name)
    if existing is not None:
        return existing

    ng = bpy.data.node_groups.new(grp_name, 'ShaderNodeTree')
    _add_group_socket(ng, False, 'NodeSocketColor', 'Base Color', (0.5, 0.5, 0.5, 1.0))
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Smoothness', 0.5, 0.0, 1.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Metalness', 0.0, 0.0, 1.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Shader Mask', 1.0, 0.0, 1.0)
    _add_group_socket(ng, False, 'NodeSocketColor', 'X Color', (1.0, 1.0, 1.0, 1.0))
    _add_group_socket(ng, False, 'NodeSocketFloat', 'X Alpha', 1.0, 0.0, 1.0)
    _add_group_socket(ng, False, 'NodeSocketColor', 'Y Color', (1.0, 1.0, 1.0, 1.0))
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Y Alpha', 1.0, 0.0, 1.0)
    _add_group_socket(ng, False, 'NodeSocketColor', 'Z Color', (1.0, 1.0, 1.0, 1.0))
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Z Alpha', 1.0, 0.0, 1.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Weight_X', 0.333)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Weight_Y', 0.333)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Weight_Z', 0.334)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Strength', 1.0, 0.0, 10.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Invert', 0.0, 0.0, 1.0)
    _add_group_socket(ng, False, 'NodeSocketColor', 'Pattern Color', (1.0, 1.0, 1.0, 1.0))
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Pattern Alpha', 1.0, 0.0, 1.0)

    _add_group_socket(ng, True, 'NodeSocketColor', 'Color')
    _add_group_socket(ng, True, 'NodeSocketFloat', 'Smoothness')
    _add_group_socket(ng, True, 'NodeSocketFloat', 'Metalness')

    nodes = ng.nodes
    links = ng.links

    n_in = nodes.new('NodeGroupInput')
    n_in.location = (-1200, 0)
    n_out = nodes.new('NodeGroupOutput')
    n_out.location = (1100, 0)

    def scale_rgb(col_name, w_name, loc):
        vm = nodes.new('ShaderNodeVectorMath')
        vm.operation = 'SCALE'
        vm.location = loc
        links.new(n_in.outputs[col_name], vm.inputs['Vector'])
        links.new(n_in.outputs[w_name], vm.inputs['Scale'])
        return vm.outputs['Vector']

    cx = scale_rgb('X Color', 'Weight_X', (-900, 350))
    cy = scale_rgb('Y Color', 'Weight_Y', (-900, 200))
    cz = scale_rgb('Z Color', 'Weight_Z', (-900, 50))

    add_cxy = nodes.new('ShaderNodeVectorMath')
    add_cxy.operation = 'ADD'
    add_cxy.location = (-700, 280)
    links.new(cx, add_cxy.inputs[0])
    links.new(cy, add_cxy.inputs[1])

    add_cxyz = nodes.new('ShaderNodeVectorMath')
    add_cxyz.operation = 'ADD'
    add_cxyz.location = (-520, 220)
    links.new(add_cxy.outputs['Vector'], add_cxyz.inputs[0])
    links.new(cz, add_cxyz.inputs[1])

    m_inv = nodes.new('ShaderNodeMix')
    m_inv.data_type = 'RGBA'
    m_inv.blend_type = 'MIX'
    m_inv.location = (-340, 220)
    links.new(n_in.outputs['Invert'], m_inv.inputs[0])
    links.new(add_cxyz.outputs['Vector'], m_inv.inputs[6])

    v_inv = nodes.new('ShaderNodeVectorMath')
    v_inv.operation = 'SUBTRACT'
    v_inv.inputs[0].default_value = (1.0, 1.0, 1.0)
    v_inv.location = (-520, 80)
    links.new(add_cxyz.outputs['Vector'], v_inv.inputs[1])
    links.new(v_inv.outputs['Vector'], m_inv.inputs[7])

    m_str = nodes.new('ShaderNodeMix')
    m_str.data_type = 'RGBA'
    m_str.blend_type = 'MULTIPLY'
    m_str.inputs[0].default_value = 1.0
    m_str.location = (-140, 220)
    links.new(m_inv.outputs[2], m_str.inputs[6])
    links.new(n_in.outputs['Strength'], m_str.inputs[7])

    gam = nodes.new('ShaderNodeGamma')
    gam.inputs['Gamma'].default_value = 2.2
    gam.location = (60, 320)
    links.new(m_str.outputs[2], gam.inputs['Color'])

    m_tint = nodes.new('ShaderNodeMix')
    m_tint.data_type = 'RGBA'
    m_tint.blend_type = 'MULTIPLY'
    m_tint.inputs[0].default_value = 1.0
    m_tint.location = (260, 320)
    links.new(gam.outputs['Color'], m_tint.inputs[6])
    links.new(n_in.outputs['Pattern Color'], m_tint.inputs[7])

    def scale_a(a_name, w_name, loc):
        ma = nodes.new('ShaderNodeMath')
        ma.operation = 'MULTIPLY'
        ma.location = loc
        links.new(n_in.outputs[a_name], ma.inputs[0])
        links.new(n_in.outputs[w_name], ma.inputs[1])
        return ma.outputs[0]

    ax = scale_a('X Alpha', 'Weight_X', (-900, -140))
    ay = scale_a('Y Alpha', 'Weight_Y', (-900, -260))
    az = scale_a('Z Alpha', 'Weight_Z', (-900, -380))

    add_axy = nodes.new('ShaderNodeMath')
    add_axy.operation = 'ADD'
    add_axy.location = (-700, -200)
    links.new(ax, add_axy.inputs[0])
    links.new(ay, add_axy.inputs[1])

    add_axyz = nodes.new('ShaderNodeMath')
    add_axyz.operation = 'ADD'
    add_axyz.location = (-520, -260)
    links.new(add_axy.outputs[0], add_axyz.inputs[0])
    links.new(az, add_axyz.inputs[1])

    mul_astr = nodes.new('ShaderNodeMath')
    mul_astr.operation = 'MULTIPLY'
    mul_astr.location = (-340, -260)
    links.new(add_axyz.outputs[0], mul_astr.inputs[0])
    links.new(n_in.outputs['Strength'], mul_astr.inputs[1])

    mul_apalp = nodes.new('ShaderNodeMath')
    mul_apalp.operation = 'MULTIPLY'
    mul_apalp.location = (-160, -260)
    links.new(mul_astr.outputs[0], mul_apalp.inputs[0])
    links.new(n_in.outputs['Pattern Alpha'], mul_apalp.inputs[1])

    mul_amask = nodes.new('ShaderNodeMath')
    mul_amask.operation = 'MULTIPLY'
    mul_amask.use_clamp = True
    mul_amask.location = (40, -260)
    links.new(mul_apalp.outputs[0], mul_amask.inputs[0])
    links.new(n_in.outputs['Shader Mask'], mul_amask.inputs[1])

    m_out_col = nodes.new('ShaderNodeMix')
    m_out_col.data_type = 'RGBA'
    m_out_col.blend_type = 'MIX'
    m_out_col.location = (650, 320)
    links.new(mul_amask.outputs[0], m_out_col.inputs[0])
    links.new(n_in.outputs['Base Color'], m_out_col.inputs[6])
    links.new(m_tint.outputs[2], m_out_col.inputs[7])
    links.new(m_out_col.outputs[2], n_out.inputs['Color'])

    len_rgb = nodes.new('ShaderNodeVectorMath')
    len_rgb.operation = 'LENGTH'
    len_rgb.location = (60, -40)
    links.new(m_str.outputs[2], len_rgb.inputs[0])

    ms_fac = nodes.new('ShaderNodeMath')
    ms_fac.operation = 'MULTIPLY'
    ms_fac.use_clamp = True
    ms_fac.location = (280, -120)
    links.new(mul_amask.outputs[0], ms_fac.inputs[0])
    links.new(len_rgb.outputs['Value'], ms_fac.inputs[1])

    m_out_met = nodes.new('ShaderNodeMix')
    m_out_met.data_type = 'FLOAT'
    m_out_met.inputs[3].default_value = 0.1
    m_out_met.location = (650, 20)
    links.new(ms_fac.outputs[0], m_out_met.inputs[0])
    links.new(n_in.outputs['Metalness'], m_out_met.inputs[2])
    links.new(m_out_met.outputs[0], n_out.inputs['Metalness'])

    m_out_sm = nodes.new('ShaderNodeMix')
    m_out_sm.data_type = 'FLOAT'
    m_out_sm.inputs[3].default_value = 0.5
    m_out_sm.location = (650, -180)
    links.new(ms_fac.outputs[0], m_out_sm.inputs[0])
    links.new(n_in.outputs['Smoothness'], m_out_sm.inputs[2])
    links.new(m_out_sm.outputs[0], n_out.inputs['Smoothness'])

    return ng


def remove_pattern_overlay_from_material(mat):
    if not mat or not mat.use_nodes:
        return
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links

    blend_node = nodes.get("PM_Pattern_Blend")
    if blend_node is not None:
        passthrough = [
            ('Base Color', 'Color'),
            ('Smoothness', 'Smoothness'),
            ('Metalness', 'Metalness'),
        ]
        for in_name, out_name in passthrough:
            in_sock = blend_node.inputs.get(in_name)
            out_sock = blend_node.outputs.get(out_name)
            if in_sock and out_sock and in_sock.links and out_sock.links:
                src_sock = in_sock.links[0].from_socket
                for lnk in list(out_sock.links):
                    dst_sock = lnk.to_socket
                    links.remove(lnk)
                    links.new(src_sock, dst_sock)

    for n in list(nodes):
        if n.name.startswith("PM_Pattern_"):
            nodes.remove(n)


def apply_pattern_overlay_to_material(
    mat, pattern_img, total_scale, strength=1.0, sharpness=10.0,
    invert=False, pattern_color=(1.0, 1.0, 1.0, 1.0), pattern_alpha=1.0
):
    if not mat or not mat.use_nodes:
        return False

    remove_pattern_overlay_from_material(mat)
    if pattern_img is None:
        return False

    nodes = mat.node_tree.nodes
    links = mat.node_tree.links

    node_bsdf = next((n for n in nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if not node_bsdf:
        return False

    mask_sock = None
    mask_factor_node = nodes.get("PM_Mask_Factor")
    if mask_factor_node is not None:
        mask_sock = mask_factor_node.outputs[0]
    elif nodes.get("PM_Mask") is not None:
        pm_mask_node = nodes.get("PM_Mask")
        sep_m = nodes.new('ShaderNodeSeparateColor')
        sep_m.name = "PM_Pattern_MaskSep"
        sep_m.location = (pm_mask_node.location.x + 180, pm_mask_node.location.y - 80)
        links.new(pm_mask_node.outputs['Color'], sep_m.inputs[0])
        mask_sock = sep_m.outputs['Red']

    gamma_tweak = nodes.get("Global_Gamma_Tweak")
    if gamma_tweak is not None and gamma_tweak.inputs['Color'].links:
        color_target_sock = gamma_tweak.inputs['Color']
    elif 'Base Color' in node_bsdf.inputs and node_bsdf.inputs['Base Color'].links:
        color_target_sock = node_bsdf.inputs['Base Color']
    else:
        return False

    color_src_sock = color_target_sock.links[0].from_socket
    for lnk in list(color_target_sock.links):
        links.remove(lnk)

    smooth_target_sock = None
    smooth_src_sock = None
    gl_sm = nodes.get("Global_Smooth_Scale")
    sm_to_rough = nodes.get("X4_Smooth_To_Rough")
    if gl_sm is not None and gl_sm.inputs[0].links:
        smooth_target_sock = gl_sm.inputs[0]
        smooth_src_sock = smooth_target_sock.links[0].from_socket
        for lnk in list(smooth_target_sock.links):
            links.remove(lnk)
    elif sm_to_rough is not None and sm_to_rough.inputs[1].links:
        smooth_target_sock = sm_to_rough.inputs[1]
        smooth_src_sock = smooth_target_sock.links[0].from_socket
        for lnk in list(smooth_target_sock.links):
            links.remove(lnk)
    elif nodes.get("PM_Out_Smooth") is not None:
        pm_sm = nodes.get("PM_Out_Smooth")
        if pm_sm.outputs[0].links:
            smooth_src_sock = pm_sm.outputs[0]
            smooth_target_sock = pm_sm.outputs[0].links[0].to_socket
            for lnk in list(pm_sm.outputs[0].links):
                links.remove(lnk)

    metal_target_sock = None
    metal_src_sock = None
    gl_mt = nodes.get("Global_Metal_Scale")
    if gl_mt is not None and gl_mt.inputs[0].links:
        metal_target_sock = gl_mt.inputs[0]
        metal_src_sock = metal_target_sock.links[0].from_socket
        for lnk in list(metal_target_sock.links):
            links.remove(lnk)
    elif 'Metallic' in node_bsdf.inputs and node_bsdf.inputs['Metallic'].links:
        metal_target_sock = node_bsdf.inputs['Metallic']
        metal_src_sock = metal_target_sock.links[0].from_socket
        for lnk in list(metal_target_sock.links):
            links.remove(lnk)

    bx = gamma_tweak.location.x - 500 if gamma_tweak else node_bsdf.location.x - 500
    by = gamma_tweak.location.y + 400 if gamma_tweak else node_bsdf.location.y + 400

    uv_group = get_or_create_pattern_uv_group()
    blend_group = get_or_create_pattern_blend_group()

    n_uv = nodes.new('ShaderNodeGroup')
    n_uv.name = "PM_Pattern_UV"
    n_uv.node_tree = uv_group
    n_uv.location = (bx - 420, by)
    n_uv.inputs['Scale'].default_value = max(0.001, float(total_scale))
    n_uv.inputs['Sharpness'].default_value = max(0.0, float(sharpness))

    n_tex_x = nodes.new('ShaderNodeTexImage')
    n_tex_x.name = "PM_Pattern_Tex_X"
    n_tex_x.image = pattern_img
    n_tex_x.extension = 'REPEAT'
    n_tex_x.location = (bx - 180, by + 280)
    links.new(n_uv.outputs['UV_X'], n_tex_x.inputs['Vector'])

    n_tex_y = nodes.new('ShaderNodeTexImage')
    n_tex_y.name = "PM_Pattern_Tex_Y"
    n_tex_y.image = pattern_img
    n_tex_y.extension = 'REPEAT'
    n_tex_y.location = (bx - 180, by)
    links.new(n_uv.outputs['UV_Y'], n_tex_y.inputs['Vector'])

    n_tex_z = nodes.new('ShaderNodeTexImage')
    n_tex_z.name = "PM_Pattern_Tex_Z"
    n_tex_z.image = pattern_img
    n_tex_z.extension = 'REPEAT'
    n_tex_z.location = (bx - 180, by - 280)
    links.new(n_uv.outputs['UV_Z'], n_tex_z.inputs['Vector'])

    n_blend = nodes.new('ShaderNodeGroup')
    n_blend.name = "PM_Pattern_Blend"
    n_blend.node_tree = blend_group
    n_blend.location = (bx + 140, by)

    links.new(color_src_sock, n_blend.inputs['Base Color'])
    if smooth_src_sock is not None:
        links.new(smooth_src_sock, n_blend.inputs['Smoothness'])
    else:
        n_blend.inputs['Smoothness'].default_value = 0.5
    if metal_src_sock is not None:
        links.new(metal_src_sock, n_blend.inputs['Metalness'])
    else:
        n_blend.inputs['Metalness'].default_value = node_bsdf.inputs['Metallic'].default_value if 'Metallic' in node_bsdf.inputs else 0.0

    if mask_sock is not None:
        links.new(mask_sock, n_blend.inputs['Shader Mask'])
    else:
        n_blend.inputs['Shader Mask'].default_value = 1.0

    links.new(n_tex_x.outputs['Color'], n_blend.inputs['X Color'])
    links.new(n_tex_x.outputs['Alpha'], n_blend.inputs['X Alpha'])
    links.new(n_tex_y.outputs['Color'], n_blend.inputs['Y Color'])
    links.new(n_tex_y.outputs['Alpha'], n_blend.inputs['Y Alpha'])
    links.new(n_tex_z.outputs['Color'], n_blend.inputs['Z Color'])
    links.new(n_tex_z.outputs['Alpha'], n_blend.inputs['Z Alpha'])
    links.new(n_uv.outputs['Weight_X'], n_blend.inputs['Weight_X'])
    links.new(n_uv.outputs['Weight_Y'], n_blend.inputs['Weight_Y'])
    links.new(n_uv.outputs['Weight_Z'], n_blend.inputs['Weight_Z'])

    n_blend.inputs['Strength'].default_value = float(strength)
    n_blend.inputs['Invert'].default_value = 1.0 if invert else 0.0
    n_blend.inputs['Pattern Color'].default_value = pattern_color
    n_blend.inputs['Pattern Alpha'].default_value = float(pattern_alpha)

    links.new(n_blend.outputs['Color'], color_target_sock)
    if smooth_target_sock is not None:
        links.new(n_blend.outputs['Smoothness'], smooth_target_sock)
    if metal_target_sock is not None:
        links.new(n_blend.outputs['Metalness'], metal_target_sock)

    return True


_BACKDROP_HELPER_PREFIXES = (
    "smallstar_",
    "X4_Starfield_Preview",
    "X4_Sun_Preview_",
    "X4_Cluster_Backdrop_Root",
    "X4_Cluster_Origin_Offset",
)


def get_mesh_world_center(obj):
    from mathutils import Vector
    if obj is None:
        return Vector((0.0, 0.0, 0.0))
    mw = obj.matrix_world
    bb = getattr(obj, "bound_box", None)
    if bb:
        try:
            acc = Vector((0.0, 0.0, 0.0))
            for c in bb:
                acc += mw @ Vector(c)
            return acc * 0.125
        except Exception:
            pass
    return mw.to_translation()


def _is_ignored_preview_obj(obj, include_backdrop=False):
    if obj.name.startswith(_BACKDROP_HELPER_PREFIXES):
        return True
    if include_backdrop and obj.get("x4sc_is_backdrop"):
        return False
    return bool(obj.get("x4_is_preview"))


def _iter_non_star_scene_objects(scene=None, include_backdrop=False):
    if scene is None:
        ctx = getattr(bpy, "context", None)
        scene = getattr(ctx, "scene", None) if ctx else None
    if scene is None or not hasattr(scene, "collection"):
        for obj in bpy.data.objects:
            if not _is_ignored_preview_obj(obj, include_backdrop=include_backdrop):
                yield obj
        return

    seen = set()
    stack = [scene.collection]
    while stack:
        col = stack.pop()
        if col.name in ("Small Stars", "Star Preview (No Export)", "Star Preview"):
            continue
        if col.get("x4_is_preview") and not (include_backdrop and col.name == "X4_Cluster_Backdrop (No Export)"):
            continue
        for obj in col.objects:
            if obj.name not in seen and not _is_ignored_preview_obj(obj, include_backdrop=include_backdrop):
                seen.add(obj.name)
                yield obj
        for child in col.children:
            stack.append(child)


def _get_effective_light_energy_and_cutoff(ldata):
    if ldata is None:
        return 0.0, 0.0, False
    if "x4sc_orig_energy" in ldata:
        energy = max(0.0, float(ldata["x4sc_orig_energy"]))
        cutoff = float(ldata.get("x4sc_orig_cutoff", getattr(ldata, "cutoff_distance", 0.0)) or 0.0)
        use_cd = bool(ldata.get("x4sc_orig_use_custom_dist", True))
        return energy, cutoff, use_cd
    energy = max(0.0, float(getattr(ldata, "energy", 0.0) or 0.0))
    cutoff = float(getattr(ldata, "cutoff_distance", 0.0) or 0.0)
    use_cd = bool(getattr(ldata, "use_custom_distance", False))
    return energy, cutoff, use_cd


def _find_primary_scene_lights(mat=None, scene=None, call_vl_update=True):
    from mathutils import Vector

    if call_vl_update:
        try:
            ctx = getattr(bpy, "context", None)
            vl = getattr(ctx, "view_layer", None) if ctx else None
            if vl is not None:
                vl.update()
        except Exception:
            pass

    if scene is None:
        scene = getattr(getattr(bpy, "context", None), "scene", None)
    native_objs = list(_iter_non_star_scene_objects(scene, include_backdrop=False))
    all_objs = list(_iter_non_star_scene_objects(scene, include_backdrop=True))

    planet_pos = Vector((0.0, 0.0, 0.0))
    if mat is not None:
        for pool in (native_objs, all_objs):
            found_p = False
            for obj in pool:
                if obj.type == 'MESH' and obj.data and mat.name in obj.data.materials:
                    planet_pos = get_mesh_world_center(obj)
                    found_p = True
                    break
            if found_p:
                break

    def _collect_lights(pool, only_visible=True):
        b_sun = None
        b_sun_score = -1.0
        b_omni = None
        b_omni_score = -1.0
        for obj in pool:
            if obj.type != 'LIGHT' or not obj.data:
                continue
            if only_visible:
                if getattr(obj, "hide_viewport", False):
                    continue
                if hasattr(obj, "visible_get"):
                    try:
                        if not obj.visible_get():
                            continue
                    except Exception:
                        pass
            lname = obj.name.lower()
            is_amb_obj = bool(int(obj["x4_is_ambient"])) if ("x4_is_ambient" in obj) else ("ambient" in lname)
            if is_amb_obj or lname.startswith("smallstar"):
                continue
            ltype = obj.data.type
            energy, _cutoff, _use_cd = _get_effective_light_energy_and_cutoff(obj.data)
            if energy <= 1e-5:
                continue
            is_fill = "starfill" in lname or "fill" in lname
            if ltype == 'SUN':
                score = energy * (0.001 if is_fill else 1.0)
                if score > b_sun_score:
                    b_sun_score = score
                    b_sun = obj
            elif ltype == 'POINT':
                is_xu_omni = "omni" in lname
                score = energy * (1e6 if is_xu_omni else 1.0) * (0.001 if is_fill else 1.0)
                if score > b_omni_score:
                    b_omni_score = score
                    b_omni = obj
        return b_sun, b_omni

    best_sun, best_omni = _collect_lights(native_objs, only_visible=True)
    if best_sun is None and best_omni is None:
        best_sun, best_omni = _collect_lights(all_objs, only_visible=True)
    if best_sun is None and best_omni is None:
        best_sun, best_omni = _collect_lights(native_objs, only_visible=False)
    if best_sun is None and best_omni is None:
        best_sun, best_omni = _collect_lights(all_objs, only_visible=False)

    return planet_pos, best_sun, best_omni


def compute_sun_dir_and_color(planet_pos, best_sun, best_omni):
    from mathutils import Vector

    sun_dir = None
    if best_sun is not None:
        d = (best_sun.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0)))
        if d.length > 1e-6:
            d.normalize()
            sun_dir = (float(d.x), float(d.y), float(d.z))
    elif best_omni is not None:
        from ..panel import x4_star_tools
        d = x4_star_tools.get_true_world_position(best_omni) - planet_pos
        if d.length > 1e-6:
            d.normalize()
            sun_dir = (float(d.x), float(d.y), float(d.z))

    if sun_dir is None:
        fb = Vector((-0.45, -0.65, 0.60)).normalized()
        sun_dir = (float(fb.x), float(fb.y), float(fb.z))

    sun_col = (1.45, 1.45, 1.40, 1.0)
    if best_sun is not None:
        col = getattr(best_sun.data, "color", (1.0, 1.0, 1.0))
        energy, _, _ = _get_effective_light_energy_and_cutoff(best_sun.data)
        energy = max(0.05, min(float(energy or 1.5), 4.0))
        sun_col = (float(col[0]) * energy, float(col[1]) * energy, float(col[2]) * energy, 1.0)
    elif best_omni is not None:
        col = getattr(best_omni.data, "color", (1.0, 1.0, 1.0))
        energy, cutoff, use_cd = _get_effective_light_energy_and_cutoff(best_omni.data)
        if use_cd and cutoff > 100.0 and energy > 1e4:
            try:
                x4_int = (energy / (0.8 * (cutoff ** 2))) ** 0.25
                x4_int = max(0.4, min(float(x4_int), 3.5))
            except Exception:
                x4_int = 1.5
            r_s = max(0.0, float(col[0])) ** (1.0 / 2.2)
            g_s = max(0.0, float(col[1])) ** (1.0 / 2.2)
            b_s = max(0.0, float(col[2])) ** (1.0 / 2.2)
            sun_col = (r_s * x4_int, g_s * x4_int, b_s * x4_int, 1.0)
        else:
            sun_col = (float(col[0]) * 1.5, float(col[1]) * 1.5, float(col[2]) * 1.5, 1.0)

    return sun_dir, sun_col


def find_scene_sun_direction(mat=None):
    planet_pos, best_sun, best_omni = _find_primary_scene_lights(mat)
    sun_dir, _ = compute_sun_dir_and_color(planet_pos, best_sun, best_omni)
    return sun_dir


def find_scene_sun_color(mat=None):
    planet_pos, best_sun, best_omni = _find_primary_scene_lights(mat)
    _, sun_col = compute_sun_dir_and_color(planet_pos, best_sun, best_omni)
    return sun_col


def ensure_planet_sundir_uniform_nodes(mat, sundir_grp, sun_dir=None, sun_col=None, allow_topology_edit=True):
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    if sun_dir is None or sun_col is None:
        p_pos, b_sun, b_omni = _find_primary_scene_lights(mat, call_vl_update=allow_topology_edit)
        calc_dir, calc_col = compute_sun_dir_and_color(p_pos, b_sun, b_omni)
        if sun_dir is None:
            sun_dir = calc_dir
        if sun_col is None:
            sun_col = calc_col

    bx, by = sundir_grp.location.x - 360, sundir_grp.location.y

    val_sx = nodes.get("SunDir_X_Value")
    val_sy = nodes.get("SunDir_Y_Value")
    val_sz = nodes.get("SunDir_Z_Value")
    comb_s = nodes.get("SunDir_Uniform_Combine")

    val_cr = nodes.get("SunLight_R_Value")
    val_cg = nodes.get("SunLight_G_Value")
    val_cb = nodes.get("SunLight_B_Value")
    comb_c = nodes.get("SunLight_Uniform_Combine")

    if allow_topology_edit:
        if val_sx is None:
            val_sx = nodes.new('ShaderNodeValue'); val_sx.name = "SunDir_X_Value"; val_sx.location = (bx, by + 120)
        if val_sy is None:
            val_sy = nodes.new('ShaderNodeValue'); val_sy.name = "SunDir_Y_Value"; val_sy.location = (bx, by + 80)
        if val_sz is None:
            val_sz = nodes.new('ShaderNodeValue'); val_sz.name = "SunDir_Z_Value"; val_sz.location = (bx, by + 40)
        if comb_s is None:
            comb_s = nodes.new('ShaderNodeCombineXYZ'); comb_s.name = "SunDir_Uniform_Combine"; comb_s.location = (bx + 180, by + 80)
            links.new(val_sx.outputs[0], comb_s.inputs['X'])
            links.new(val_sy.outputs[0], comb_s.inputs['Y'])
            links.new(val_sz.outputs[0], comb_s.inputs['Z'])
        if 'FallbackSunDir' in sundir_grp.inputs and not sundir_grp.inputs['FallbackSunDir'].is_linked:
            links.new(comb_s.outputs['Vector'], sundir_grp.inputs['FallbackSunDir'])

        if 'FallbackLightColor' in sundir_grp.inputs:
            if val_cr is None:
                val_cr = nodes.new('ShaderNodeValue'); val_cr.name = "SunLight_R_Value"; val_cr.location = (bx, by - 40)
            if val_cg is None:
                val_cg = nodes.new('ShaderNodeValue'); val_cg.name = "SunLight_G_Value"; val_cg.location = (bx, by - 80)
            if val_cb is None:
                val_cb = nodes.new('ShaderNodeValue'); val_cb.name = "SunLight_B_Value"; val_cb.location = (bx, by - 120)
            if comb_c is None:
                comb_c = nodes.new('ShaderNodeCombineXYZ'); comb_c.name = "SunLight_Uniform_Combine"; comb_c.location = (bx + 180, by - 80)
                links.new(val_cr.outputs[0], comb_c.inputs['X'])
                links.new(val_cg.outputs[0], comb_c.inputs['Y'])
                links.new(val_cb.outputs[0], comb_c.inputs['Z'])
            if not sundir_grp.inputs['FallbackLightColor'].is_linked:
                links.new(comb_c.outputs['Vector'], sundir_grp.inputs['FallbackLightColor'])

    changed = False
    for node_v, target_f in ((val_sx, sun_dir[0]), (val_sy, sun_dir[1]), (val_sz, sun_dir[2])):
        if node_v is not None and node_v.outputs:
            if abs(float(node_v.outputs[0].default_value) - float(target_f)) > 1e-5:
                node_v.outputs[0].default_value = float(target_f)
                changed = True

    for node_c, target_c in ((val_cr, sun_col[0]), (val_cg, sun_col[1]), (val_cb, sun_col[2])):
        if node_c is not None and node_c.outputs:
            if abs(float(node_c.outputs[0].default_value) - float(target_c)) > 1e-4:
                node_c.outputs[0].default_value = float(target_c)
                changed = True

    if 'FallbackSunDir' in sundir_grp.inputs:
        cur_sd = sundir_grp.inputs['FallbackSunDir'].default_value
        if any(abs(float(cur_sd[i]) - float(sun_dir[i])) > 1e-5 for i in range(3)):
            sundir_grp.inputs['FallbackSunDir'].default_value = sun_dir
            changed = True
    if 'FallbackLightColor' in sundir_grp.inputs:
        cur_sc = sundir_grp.inputs['FallbackLightColor'].default_value
        if any(abs(float(cur_sc[i]) - float(sun_col[i])) > 1e-4 for i in range(3)):
            sundir_grp.inputs['FallbackLightColor'].default_value = sun_col
            changed = True

    return changed, (val_sx is not None and comb_s is not None)


def create_planet_sundir_probe(nodes, links, mat, location=(2400, -140)):
    sundir_grp = nodes.new('ShaderNodeGroup')
    sundir_grp.node_tree = get_or_create_planet_sundir_group()
    sundir_grp.name = "X4_SunDir_Probe"
    sundir_grp.location = location
    ensure_planet_sundir_uniform_nodes(mat, sundir_grp, allow_topology_edit=True)
    return sundir_grp


def _populate_clean_sundir_group(ng):
    nodes = ng.nodes
    links = ng.links
    ng.animation_data_clear()
    nodes.clear()

    n_in = nodes.new('NodeGroupInput')
    n_in.location = (-600, 0)
    n_out = nodes.new('NodeGroupOutput')
    n_out.location = (420, 0)

    v_len = nodes.new('ShaderNodeVectorMath')
    v_len.operation = 'LENGTH'
    v_len.location = (-380, 140)
    links.new(n_in.outputs['FallbackSunDir'], v_len.inputs[0])

    has_v = nodes.new('ShaderNodeMath')
    has_v.operation = 'GREATER_THAN'
    has_v.location = (-200, 140)
    links.new(v_len.outputs['Value'], has_v.inputs[0])
    has_v.inputs[1].default_value = 1e-5

    inv_v = nodes.new('ShaderNodeMath')
    inv_v.operation = 'SUBTRACT'
    inv_v.location = (-200, 0)
    inv_v.inputs[0].default_value = 1.0
    links.new(has_v.outputs[0], inv_v.inputs[1])

    fb_norm = nodes.new('ShaderNodeVectorMath')
    fb_norm.operation = 'NORMALIZE'
    fb_norm.location = (-380, 280)
    links.new(n_in.outputs['FallbackSunDir'], fb_norm.inputs[0])

    v_main = nodes.new('ShaderNodeVectorMath')
    v_main.operation = 'SCALE'
    v_main.location = (-20, 220)
    links.new(fb_norm.outputs['Vector'], v_main.inputs[0])
    links.new(has_v.outputs[0], v_main.inputs['Scale'])

    v_def = nodes.new('ShaderNodeVectorMath')
    v_def.operation = 'SCALE'
    v_def.location = (-20, 60)
    v_def.inputs[0].default_value = (-0.464, -0.670, 0.580)
    links.new(inv_v.outputs[0], v_def.inputs['Scale'])

    v_sum = nodes.new('ShaderNodeVectorMath')
    v_sum.operation = 'ADD'
    v_sum.location = (140, 160)
    links.new(v_main.outputs['Vector'], v_sum.inputs[0])
    links.new(v_def.outputs['Vector'], v_sum.inputs[1])

    v_out = nodes.new('ShaderNodeVectorMath')
    v_out.operation = 'NORMALIZE'
    v_out.location = (280, 160)
    links.new(v_sum.outputs['Vector'], v_out.inputs[0])
    links.new(v_out.outputs['Vector'], n_out.inputs['SunDir'])

    if 'FallbackLightColor' in n_in.outputs and 'LightColor' in n_out.inputs:
        lc_lo = nodes.new('ShaderNodeVectorMath')
        lc_lo.operation = 'MAXIMUM'
        lc_lo.location = (0, -140)
        links.new(n_in.outputs['FallbackLightColor'], lc_lo.inputs[0])
        lc_lo.inputs[1].default_value = (0.0, 0.0, 0.0)
        links.new(lc_lo.outputs['Vector'], n_out.inputs['LightColor'])


def get_or_create_planet_sundir_group():
    for legacy_name in ("X4_Planet_SunDir_Probe_v3", "X4_Planet_SunDir_Probe_v4"):
        leg_ng = bpy.data.node_groups.get(legacy_name)
        if leg_ng is not None and any(n.type == 'BSDF_DIFFUSE' for n in leg_ng.nodes):
            _populate_clean_sundir_group(leg_ng)

    grp_name = "X4_Planet_SunDir_Probe_v5"
    existing = bpy.data.node_groups.get(grp_name)
    if existing is not None:
        return existing

    ng = bpy.data.node_groups.new(grp_name, 'ShaderNodeTree')
    _add_group_socket(ng, False, 'NodeSocketVector', 'FallbackSunDir', (-0.464, -0.670, 0.580))
    _add_group_socket(ng, False, 'NodeSocketColor', 'FallbackLightColor', (1.45, 1.45, 1.40, 1.0))
    _add_group_socket(ng, True, 'NodeSocketVector', 'SunDir')
    _add_group_socket(ng, True, 'NodeSocketColor', 'LightColor')
    _populate_clean_sundir_group(ng)
    return ng


def get_or_create_planet_rayleigh_group():
    import math
    grp_name = "X4_Planet_Rayleigh_Atmo_v2"
    existing = bpy.data.node_groups.get(grp_name)
    if existing is not None:
        return existing

    ng = bpy.data.node_groups.new(grp_name, 'ShaderNodeTree')
    _add_group_socket(ng, False, 'NodeSocketVector', 'SunDir', (-0.464, -0.670, 0.580))
    _add_group_socket(ng, False, 'NodeSocketFloat', 'WavelengthR', 0.65, 0.001, 255.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'WavelengthG', 0.57, 0.001, 255.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'WavelengthB', 0.475, 0.001, 255.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'InnerRadius', 1000.0, 0.0, 1e12)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'OuterRadius', 1025.0, 0.0, 1e12)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'ScaleDepth', 0.25, 0.001, 10.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Kr', 0.0025, 0.0, 10.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Km', 0.0010, 0.0, 10.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'ESun', 2.0, 0.0, 1000.0)

    _add_group_socket(ng, True, 'NodeSocketColor', 'Col')
    _add_group_socket(ng, True, 'NodeSocketColor', 'IO_Color0')
    _add_group_socket(ng, True, 'NodeSocketFloat', 'ColBlue')
    _add_group_socket(ng, True, 'NodeSocketFloat', 'NdotL')
    _add_group_socket(ng, True, 'NodeSocketFloat', 'Fresnel6')
    _add_group_socket(ng, True, 'NodeSocketFloat', 'Fresnel02')

    nodes = ng.nodes
    links = ng.links

    def _m(op, a=None, b=None, clamp=False, loc=(0, 0)):
        n = nodes.new('ShaderNodeMath')
        n.operation = op
        n.use_clamp = clamp
        n.location = loc
        if a is not None:
            if isinstance(a, (int, float)):
                n.inputs[0].default_value = float(a)
            else:
                links.new(a, n.inputs[0])
        if b is not None and len(n.inputs) > 1:
            if isinstance(b, (int, float)):
                n.inputs[1].default_value = float(b)
            else:
                links.new(b, n.inputs[1])
        return n.outputs[0]

    def _vm(op, a=None, b=None, loc=(0, 0)):
        n = nodes.new('ShaderNodeVectorMath')
        n.operation = op
        n.location = loc
        if a is not None:
            if isinstance(a, (tuple, list)):
                n.inputs[0].default_value = tuple(a)
            else:
                links.new(a, n.inputs[0])
        if b is not None:
            if op == 'SCALE':
                if isinstance(b, (int, float)):
                    n.inputs['Scale'].default_value = float(b)
                else:
                    links.new(b, n.inputs['Scale'])
            else:
                if isinstance(b, (tuple, list)):
                    n.inputs[1].default_value = tuple(b)
                else:
                    links.new(b, n.inputs[1])
        return n.outputs['Value'] if op in ('DOT_PRODUCT', 'LENGTH', 'DISTANCE') else n.outputs['Vector']

    def _vec_exp(vec_sock, loc=(0, 0)):
        sep = nodes.new('ShaderNodeSeparateXYZ'); sep.location = loc
        links.new(vec_sock, sep.inputs[0])
        ex = _m('EXPONENT', sep.outputs[0], loc=(loc[0] + 140, loc[1] + 60))
        ey = _m('EXPONENT', sep.outputs[1], loc=(loc[0] + 140, loc[1]))
        ez = _m('EXPONENT', sep.outputs[2], loc=(loc[0] + 140, loc[1] - 60))
        comb = nodes.new('ShaderNodeCombineXYZ'); comb.location = (loc[0] + 280, loc[1])
        links.new(ex, comb.inputs[0])
        links.new(ey, comb.inputs[1])
        links.new(ez, comb.inputs[2])
        return comb.outputs['Vector']

    n_in = nodes.new('NodeGroupInput'); n_in.location = (-1800, 0)
    n_out = nodes.new('NodeGroupOutput'); n_out.location = (1600, 0)
    geom = nodes.new('ShaderNodeNewGeometry'); geom.location = (-1800, 500)

    n_geom = geom.outputs['Normal']
    v_cam = geom.outputs['Incoming']
    sun_norm = _vm('NORMALIZE', n_in.outputs['SunDir'], loc=(-1600, 360))

    cam_dot_raw = _vm('DOT_PRODUCT', v_cam, n_geom, loc=(-1400, 560))
    cam_cos = _m('MAXIMUM', cam_dot_raw, 0.0, clamp=True, loc=(-1240, 560))

    one_minus_cam = _m('SUBTRACT', 1.0, cam_cos, clamp=True, loc=(-1060, 680))
    fresnel6 = _m('POWER', one_minus_cam, 6.0, clamp=True, loc=(-880, 720))
    fresnel02 = _m('POWER', one_minus_cam, 0.20, clamp=True, loc=(-880, 620))

    ndotl = _vm('DOT_PRODUCT', sun_norm, n_geom, loc=(-1400, 380))

    sd_safe = _m('MAXIMUM', n_in.outputs['ScaleDepth'], 0.01, loc=(-1400, 120))

    def _oneil_scale(fcos_sock, y_base):
        x_raw = _m('SUBTRACT', 1.0, fcos_sock, loc=(-1200, y_base))
        x_pos = _m('MAXIMUM', x_raw, 0.0, loc=(-1060, y_base))
        x = _m('MINIMUM', x_pos, 1.55, loc=(-920, y_base))
        p1 = _m('MULTIPLY', x, 5.25, loc=(-780, y_base))
        p2 = _m('ADD', p1, -6.80, loc=(-640, y_base))
        p3 = _m('MULTIPLY', x, p2, loc=(-500, y_base))
        p4 = _m('ADD', p3, 3.83, loc=(-360, y_base))
        p5 = _m('MULTIPLY', x, p4, loc=(-220, y_base))
        p6 = _m('ADD', p5, 0.459, loc=(-80, y_base))
        p7 = _m('MULTIPLY', x, p6, loc=(60, y_base))
        p8 = _m('ADD', p7, -0.00287, loc=(200, y_base))
        ep = _m('EXPONENT', p8, loc=(340, y_base))
        return _m('MULTIPLY', sd_safe, ep, loc=(480, y_base))

    cam_scale = _oneil_scale(cam_cos, 480)
    light_scale = _oneil_scale(ndotl, 320)
    ftemp = _m('ADD', light_scale, cam_scale, loc=(640, 400))

    r_in_safe = _m('MAXIMUM', n_in.outputs['InnerRadius'], 1.0, loc=(-1400, -40))
    rho_raw = _m('DIVIDE', n_in.outputs['OuterRadius'], r_in_safe, loc=(-1240, -40))
    rho = _m('MAXIMUM', rho_raw, 1.001, loc=(-1080, -40))
    delta = _m('SUBTRACT', rho, 1.0, loc=(-920, -40))

    rho2 = _m('MULTIPLY', rho, rho, loc=(-920, -140))
    rho2_m1 = _m('SUBTRACT', rho2, 1.0, loc=(-760, -140))
    c2 = _m('MULTIPLY', cam_cos, cam_cos, loc=(-760, -240))
    disc = _m('ADD', c2, rho2_m1, loc=(-600, -180))
    disc_pos = _m('MAXIMUM', disc, 0.0, loc=(-460, -180))
    sqrt_disc = _m('POWER', disc_pos, 0.5, loc=(-320, -180))
    chord_raw = _m('SUBTRACT', sqrt_disc, cam_cos, loc=(-160, -180))
    chord = _m('MAXIMUM', chord_raw, 0.0, loc=(-20, -180))

    two_delta = _m('MULTIPLY', delta, 2.0, loc=(-160, -40))
    f_scaled_len = _m('DIVIDE', chord, two_delta, loc=(140, -100))

    def _inv_w4(w_sock, y_loc):
        ws = _m('MAXIMUM', w_sock, 0.05, loc=(-1400, y_loc))
        w4 = _m('POWER', ws, 4.0, loc=(-1240, y_loc))
        return _m('DIVIDE', 1.0, w4, loc=(-1080, y_loc))

    iw_r = _inv_w4(n_in.outputs['WavelengthR'], -400)
    iw_g = _inv_w4(n_in.outputs['WavelengthG'], -500)
    iw_b = _inv_w4(n_in.outputs['WavelengthB'], -600)
    inv_wave = nodes.new('ShaderNodeCombineXYZ'); inv_wave.location = (-900, -500)
    links.new(iw_r, inv_wave.inputs[0])
    links.new(iw_g, inv_wave.inputs[1])
    links.new(iw_b, inv_wave.inputs[2])

    four_pi = 4.0 * math.pi
    kr_4pi = _m('MULTIPLY', n_in.outputs['Kr'], four_pi, loc=(-900, -680))
    km_4pi = _m('MULTIPLY', n_in.outputs['Km'], four_pi, loc=(-900, -780))
    km_4pi_vec = nodes.new('ShaderNodeCombineXYZ'); km_4pi_vec.location = (-720, -780)
    links.new(km_4pi, km_4pi_vec.inputs[0])
    links.new(km_4pi, km_4pi_vec.inputs[1])
    links.new(km_4pi, km_4pi_vec.inputs[2])

    k_4pi_r = _vm('SCALE', inv_wave.outputs['Vector'], kr_4pi, loc=(-720, -640))
    k_4pi = _vm('ADD', k_4pi_r, km_4pi_vec.outputs['Vector'], loc=(-540, -680))

    esun_pos = _m('MAXIMUM', n_in.outputs['ESun'], 0.0, loc=(-1080, -900))
    kr_esun = _m('MULTIPLY', n_in.outputs['Kr'], esun_pos, loc=(-900, -900))
    km_esun = _m('MULTIPLY', n_in.outputs['Km'], esun_pos, loc=(-900, -1000))
    km_esun_vec = nodes.new('ShaderNodeCombineXYZ'); km_esun_vec.location = (-720, -1000)
    links.new(km_esun, km_esun_vec.inputs[0])
    links.new(km_esun, km_esun_vec.inputs[1])
    links.new(km_esun, km_esun_vec.inputs[2])

    k_esun_r = _vm('SCALE', inv_wave.outputs['Vector'], kr_esun, loc=(-720, -880))
    k_esun = _vm('ADD', k_esun_r, km_esun_vec.outputs['Vector'], loc=(-540, -920))

    def _sample_step(frac, y_loc):
        s = _m('MULTIPLY', chord, frac, loc=(140, y_loc))
        s2 = _m('MULTIPLY', s, s, loc=(280, y_loc))
        two_s = _m('MULTIPLY', s, 2.0, loc=(280, y_loc - 80))
        two_sc = _m('MULTIPLY', two_s, cam_cos, loc=(420, y_loc - 80))
        one_s2 = _m('ADD', 1.0, s2, loc=(420, y_loc))
        rad2 = _m('ADD', one_s2, two_sc, loc=(560, y_loc))
        rad = _m('POWER', _m('MAXIMUM', rad2, 1.0, loc=(680, y_loc)), 0.5, loc=(800, y_loc))
        alt = _m('MAXIMUM', _m('DIVIDE', _m('SUBTRACT', rad, 1.0, loc=(920, y_loc)), delta, loc=(1040, y_loc)), 0.0, loc=(1160, y_loc))
        neg_u = _m('MULTIPLY', _m('DIVIDE', alt, sd_safe, loc=(1280, y_loc)), -1.0, loc=(1400, y_loc))
        fdepth = _m('EXPONENT', neg_u, loc=(1520, y_loc))
        fscatter = _m('MAXIMUM', _m('MULTIPLY', fdepth, ftemp, loc=(1660, y_loc)), 0.0, loc=(1780, y_loc))
        neg_sc = _m('MULTIPLY', fscatter, -1.0, loc=(1900, y_loc))
        tau = _vm('SCALE', k_4pi, neg_sc, loc=(2040, y_loc))
        atten = _vec_exp(tau, loc=(2200, y_loc))
        contrib = _vm('SCALE', atten, fdepth, loc=(2640, y_loc))
        return contrib, atten

    c0, _ = _sample_step(0.75, -360)
    c1, atten1 = _sample_step(0.25, -660)

    front_sum = _vm('ADD', c0, c1, loc=(2820, -480))
    front_col = _vm('SCALE', front_sum, f_scaled_len, loc=(2980, -480))

    io_color0 = _vm('MULTIPLY', front_col, k_esun, loc=(3160, -560))

    esun_gate = _m('MINIMUM', esun_pos, 1.0, loc=(2820, -760))
    atten_quarter = _vm('SCALE', atten1, _m('MULTIPLY', esun_gate, 0.25, loc=(2980, -760)), loc=(3160, -760))

    raw_sum = _vm('ADD', io_color0, atten_quarter, loc=(3340, -640))
    neg_raw = _vm('SCALE', raw_sum, -1.0, loc=(3500, -640))
    exp_neg = _vec_exp(neg_raw, loc=(3660, -640))
    col_vec = _vm('SUBTRACT', (1.0, 1.0, 1.0), exp_neg, loc=(4100, -640))
    col_clamped = _vm('MAXIMUM', col_vec, (0.0, 0.0, 0.0), loc=(4260, -640))

    sep_col = nodes.new('ShaderNodeSeparateXYZ'); sep_col.location = (4420, -760)
    links.new(col_clamped, sep_col.inputs[0])

    n_out.location = (4620, -300)
    links.new(col_clamped, n_out.inputs['Col'])
    links.new(io_color0, n_out.inputs['IO_Color0'])
    links.new(sep_col.outputs[2], n_out.inputs['ColBlue'])
    links.new(ndotl, n_out.inputs['NdotL'])
    links.new(fresnel6, n_out.inputs['Fresnel6'])
    links.new(fresnel02, n_out.inputs['Fresnel02'])

    return ng


def get_or_create_planet_sky_atmo_group():
    import math
    grp_name = "X4_Planet_SkyAtmo_Scattering_v1"
    existing = bpy.data.node_groups.get(grp_name)
    if existing is not None:
        return existing

    ng = bpy.data.node_groups.new(grp_name, 'ShaderNodeTree')
    _add_group_socket(ng, False, 'NodeSocketVector', 'SunDir', (-0.464, -0.670, 0.580))
    _add_group_socket(ng, False, 'NodeSocketFloat', 'WavelengthR', 0.65, 0.001, 255.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'WavelengthG', 0.57, 0.001, 255.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'WavelengthB', 0.475, 0.001, 255.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'InnerRadius', 1000.0, 0.0, 1e12)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'OuterRadius', 1025.0, 0.0, 1e12)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'ScaleDepth', 0.25, 0.001, 10.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Kr', 0.0025, 0.0, 10.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Km', 0.0010, 0.0, 10.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'ESun', 4.0, 0.0, 1000.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Density', 1.0, 0.0, 100.0)
    _add_group_socket(ng, False, 'NodeSocketColor', 'ColorAtmo', (1.0, 1.0, 1.0, 1.0))

    _add_group_socket(ng, True, 'NodeSocketColor', 'ShellColor')
    _add_group_socket(ng, True, 'NodeSocketColor', 'OpaqueColor')

    nodes = ng.nodes
    links = ng.links

    def _m(op, a=None, b=None, clamp=False, loc=(0, 0)):
        n = nodes.new('ShaderNodeMath')
        n.operation = op
        n.use_clamp = clamp
        n.location = loc
        if a is not None:
            if isinstance(a, (int, float)):
                n.inputs[0].default_value = float(a)
            else:
                links.new(a, n.inputs[0])
        if b is not None and len(n.inputs) > 1:
            if isinstance(b, (int, float)):
                n.inputs[1].default_value = float(b)
            else:
                links.new(b, n.inputs[1])
        return n.outputs[0]

    def _vm(op, a=None, b=None, loc=(0, 0)):
        n = nodes.new('ShaderNodeVectorMath')
        n.operation = op
        n.location = loc
        if a is not None:
            if isinstance(a, (tuple, list)):
                n.inputs[0].default_value = tuple(a)
            else:
                links.new(a, n.inputs[0])
        if b is not None:
            if op == 'SCALE':
                if isinstance(b, (int, float)):
                    n.inputs['Scale'].default_value = float(b)
                else:
                    links.new(b, n.inputs['Scale'])
            else:
                if isinstance(b, (tuple, list)):
                    n.inputs[1].default_value = tuple(b)
                else:
                    links.new(b, n.inputs[1])
        return n.outputs['Value'] if op in ('DOT_PRODUCT', 'LENGTH', 'DISTANCE') else n.outputs['Vector']

    def _vec_exp_clamped(vec_sock, min_exp=-80.0, max_exp=10.0, saturate_out=False, loc=(0, 0)):
        sep = nodes.new('ShaderNodeSeparateXYZ'); sep.location = loc
        links.new(vec_sock, sep.inputs[0])
        outs = []
        for idx, dy in enumerate((60, 0, -60)):
            c_lo = _m('MAXIMUM', sep.outputs[idx], min_exp, loc=(loc[0] + 140, loc[1] + dy))
            c_hi = _m('MINIMUM', c_lo, max_exp, loc=(loc[0] + 280, loc[1] + dy))
            ex = _m('EXPONENT', c_hi, clamp=saturate_out, loc=(loc[0] + 420, loc[1] + dy))
            outs.append(ex)
        comb = nodes.new('ShaderNodeCombineXYZ'); comb.location = (loc[0] + 580, loc[1])
        links.new(outs[0], comb.inputs[0])
        links.new(outs[1], comb.inputs[1])
        links.new(outs[2], comb.inputs[2])
        return comb.outputs['Vector']

    def _scale_025(fcos_sock, y_base):
        x_raw = _m('SUBTRACT', 1.0, fcos_sock, loc=(-1100, y_base))
        x_pos = _m('MAXIMUM', x_raw, 0.0, loc=(-960, y_base))
        x = _m('MINIMUM', x_pos, 1.55, loc=(-820, y_base))
        p1 = _m('MULTIPLY', x, 5.25, loc=(-680, y_base))
        p2 = _m('ADD', p1, -6.80, loc=(-540, y_base))
        p3 = _m('MULTIPLY', x, p2, loc=(-400, y_base))
        p4 = _m('ADD', p3, 3.83, loc=(-260, y_base))
        p5 = _m('MULTIPLY', x, p4, loc=(-120, y_base))
        p6 = _m('ADD', p5, 0.459, loc=(20, y_base))
        p7 = _m('MULTIPLY', x, p6, loc=(160, y_base))
        p8 = _m('ADD', p7, -0.00287, loc=(300, y_base))
        ep = _m('EXPONENT', p8, loc=(440, y_base))
        return _m('MULTIPLY', 0.25, ep, loc=(580, y_base))

    n_in = nodes.new('NodeGroupInput'); n_in.location = (-1800, 0)
    n_out = nodes.new('NodeGroupOutput'); n_out.location = (4400, 0)
    geom = nodes.new('ShaderNodeNewGeometry'); geom.location = (-1800, 520)

    n_flipped = geom.outputs['Normal']
    v_cam = geom.outputs['Incoming']
    is_back = geom.outputs['Backfacing']
    sun_dir = _vm('NORMALIZE', n_in.outputs['SunDir'], loc=(-1580, 360))
    neg_v = _vm('SCALE', v_cam, -1.0, loc=(-1580, 480))

    n_sign = _m('SUBTRACT', 1.0, _m('MULTIPLY', is_back, 2.0, loc=(-1720, 620)), loc=(-1580, 620))
    u_back = _vm('SCALE', n_flipped, n_sign, loc=(-1420, 620))
    c_raw = _vm('DOT_PRODUCT', v_cam, n_flipped, loc=(-1400, 540))
    c_cos = _m('MAXIMUM', c_raw, 0.0, clamp=True, loc=(-1240, 540))

    r_out_safe = _m('MAXIMUM', n_in.outputs['OuterRadius'], 1.0, loc=(-1580, 120))
    alpha_raw = _m('DIVIDE', n_in.outputs['InnerRadius'], r_out_safe, loc=(-1420, 120))
    alpha_lo = _m('MAXIMUM', alpha_raw, 0.01, loc=(-1260, 120))
    alpha = _m('MINIMUM', alpha_lo, 0.9999, loc=(-1100, 120))
    delta = _m('SUBTRACT', 1.0, alpha, loc=(-940, 120))

    sd_safe = _m('MAXIMUM', n_in.outputs['ScaleDepth'], 0.01, loc=(-1580, -20))
    delta_sd = _m('MULTIPLY', delta, sd_safe, loc=(-780, 60))

    neg_c = _m('MULTIPLY', c_cos, -1.0, loc=(-1260, 420))
    start_scale = _scale_025(neg_c, 420)
    neg_inv_sd = _m('DIVIDE', -1.0, sd_safe, loc=(-1260, -20))
    start_depth = _m('EXPONENT', _m('MAXIMUM', neg_inv_sd, -80.0, loc=(-1100, -20)), loc=(-940, -20))
    start_offset = _m('MULTIPLY', start_depth, start_scale, loc=(740, 360))

    two_c = _m('MULTIPLY', c_cos, 2.0, loc=(-780, 220))
    three_delta = _m('MULTIPLY', delta, 3.0, loc=(-780, 140))
    f_scaled_len = _m('DIVIDE', two_c, three_delta, loc=(-600, 180))

    def _inv_w4(w_sock, y_loc):
        ws = _m('MAXIMUM', w_sock, 0.05, loc=(-1580, y_loc))
        w4 = _m('POWER', ws, 4.0, loc=(-1420, y_loc))
        return _m('DIVIDE', 1.0, w4, loc=(-1260, y_loc))

    iw_r = _inv_w4(n_in.outputs['WavelengthR'], -220)
    iw_g = _inv_w4(n_in.outputs['WavelengthG'], -320)
    iw_b = _inv_w4(n_in.outputs['WavelengthB'], -420)
    inv_wave = nodes.new('ShaderNodeCombineXYZ'); inv_wave.location = (-1080, -320)
    links.new(iw_r, inv_wave.inputs[0])
    links.new(iw_g, inv_wave.inputs[1])
    links.new(iw_b, inv_wave.inputs[2])

    four_pi = 4.0 * math.pi
    kr_4pi = _m('MULTIPLY', n_in.outputs['Kr'], four_pi, loc=(-1080, -500))
    km_4pi = _m('MULTIPLY', n_in.outputs['Km'], four_pi, loc=(-1080, -600))
    km_vec = nodes.new('ShaderNodeCombineXYZ'); km_vec.location = (-900, -600)
    links.new(km_4pi, km_vec.inputs[0]); links.new(km_4pi, km_vec.inputs[1]); links.new(km_4pi, km_vec.inputs[2])
    k_4pi = _vm('ADD', _vm('SCALE', inv_wave.outputs['Vector'], kr_4pi, loc=(-900, -480)), km_vec.outputs['Vector'], loc=(-720, -540))

    esun_pos = _m('MAXIMUM', n_in.outputs['ESun'], 0.0, loc=(-1260, -720))
    kr_esun = _m('MULTIPLY', n_in.outputs['Kr'], esun_pos, loc=(-1080, -720))
    k_esun = _vm('SCALE', inv_wave.outputs['Vector'], kr_esun, loc=(-900, -720))

    def _sky_sample(c_mult, y_loc):
        s_len = _m('MULTIPLY', c_cos, c_mult, loc=(-1260, y_loc))
        s_vec = _vm('SCALE', v_cam, s_len, loc=(-1100, y_loc - 60))
        p_vec = _vm('ADD', u_back, s_vec, loc=(-940, y_loc - 60))
        h_raw = _vm('LENGTH', p_vec, loc=(-780, y_loc - 60))
        h_safe = _m('MAXIMUM', h_raw, 0.001, loc=(-620, y_loc - 60))

        num_d = _m('SUBTRACT', alpha, h_safe, loc=(-460, y_loc - 60))
        exp_arg_raw = _m('DIVIDE', num_d, delta_sd, loc=(-300, y_loc - 60))
        exp_arg_lo = _m('MAXIMUM', exp_arg_raw, -80.0, loc=(-160, y_loc - 60))
        exp_arg = _m('MINIMUM', exp_arg_lo, 0.35, loc=(-20, y_loc - 60))
        fdepth = _m('EXPONENT', exp_arg, loc=(120, y_loc - 60))

        la = _m('DIVIDE', _vm('DOT_PRODUCT', sun_dir, p_vec, loc=(-620, y_loc + 60)), h_safe, loc=(-460, y_loc + 60))
        ca = _m('DIVIDE', _vm('DOT_PRODUCT', neg_v, p_vec, loc=(-620, y_loc - 160)), h_safe, loc=(-460, y_loc - 160))

        sc_l = _scale_025(la, y_loc + 60)
        sc_c = _scale_025(ca, y_loc - 160)
        sc_diff = _m('SUBTRACT', sc_l, sc_c, loc=(740, y_loc))
        sc_term = _m('MULTIPLY', fdepth, sc_diff, loc=(900, y_loc))
        fscatter = _m('ADD', start_offset, sc_term, loc=(1060, y_loc))
        neg_fsc = _m('MULTIPLY', fscatter, -1.0, loc=(1220, y_loc))
        tau = _vm('SCALE', k_4pi, neg_fsc, loc=(1380, y_loc))
        atten = _vec_exp_clamped(tau, min_exp=-80.0, max_exp=0.0, saturate_out=True, loc=(1540, y_loc))
        contrib = _vm('SCALE', atten, fdepth, loc=(2260, y_loc))
        return contrib, h_safe

    s0, _ = _sky_sample(5.0 / 3.0, -980)
    s1, h_mid = _sky_sample(1.0, -1380)
    s2, _ = _sky_sample(1.0 / 3.0, -1780)

    sum_01 = _vm('ADD', s0, s1, loc=(2460, -1180))
    sum_012 = _vm('ADD', sum_01, s2, loc=(2620, -1380))
    front_col = _vm('SCALE', sum_012, f_scaled_len, loc=(2780, -1380))
    io_color0 = _vm('MULTIPLY', front_col, k_esun, loc=(2940, -1380))

    fcos_view = _vm('DOT_PRODUCT', sun_dir, v_cam, loc=(2620, -900))
    fcos2 = _m('MULTIPLY', fcos_view, fcos_view, loc=(2780, -900))
    phase = _m('ADD', 0.75, _m('MULTIPLY', fcos2, 0.75, loc=(2920, -900)), loc=(3060, -900))

    ph_col = _vm('SCALE', io_color0, phase, loc=(3220, -1180))
    neg4_col = _vm('SCALE', _vm('MAXIMUM', ph_col, (0.0, 0.0, 0.0), loc=(3360, -1180)), -4.0, loc=(3500, -1180))
    exp_neg4 = _vec_exp_clamped(neg4_col, min_exp=-80.0, max_exp=0.0, saturate_out=True, loc=(3640, -1180))
    hdr_mapped = _vm('SUBTRACT', (1.0, 1.0, 1.0), exp_neg4, loc=(4340, -1180))

    dens_pos = _m('MAXIMUM', n_in.outputs['Density'], 0.0, loc=(4340, -1020))
    col_rayleigh = _vm('SCALE', hdr_mapped, dens_pos, loc=(4500, -1140))

    sep_ca = nodes.new('ShaderNodeSeparateColor'); sep_ca.location = (4340, -1420)
    links.new(n_in.outputs['ColorAtmo'], sep_ca.inputs[0])
    r_lt_1 = _m('LESS_THAN', sep_ca.outputs['Red'], 0.998, loc=(4500, -1420))

    atmo_lin = nodes.new('ShaderNodeGamma'); atmo_lin.inputs['Gamma'].default_value = 2.2; atmo_lin.location = (4500, -1540)
    links.new(n_in.outputs['ColorAtmo'], atmo_lin.inputs['Color'])

    sep_cr = nodes.new('ShaderNodeSeparateXYZ'); sep_cr.location = (4660, -1220)
    links.new(col_rayleigh, sep_cr.inputs[0])
    cb_pos = _m('MAXIMUM', sep_cr.outputs[2], 0.0, loc=(4820, -1220))
    cb_sq = _m('MULTIPLY', cb_pos, cb_pos, loc=(4960, -1220))
    col_tinted = _vm('SCALE', atmo_lin.outputs['Color'], cb_sq, loc=(5120, -1380))

    inv_r_lt = _m('SUBTRACT', 1.0, r_lt_1, loc=(4960, -1080))
    c_branch_a = _vm('SCALE', col_rayleigh, inv_r_lt, loc=(5120, -1140))
    c_branch_b = _vm('SCALE', col_tinted, r_lt_1, loc=(5280, -1380))
    col_combined = _vm('ADD', c_branch_a, c_branch_b, loc=(5440, -1240))
    col_sat = _vm('MINIMUM', _vm('MAXIMUM', col_combined, (0.0, 0.0, 0.0), loc=(5600, -1240)), (1.0, 1.0, 1.0), loc=(5760, -1240))

    core_e0 = _m('SUBTRACT', alpha, _m('MULTIPLY', delta, 2.5, loc=(5280, -1620)), loc=(5440, -1620))
    core_e1 = _m('SUBTRACT', alpha, _m('MULTIPLY', delta, 0.6, loc=(5280, -1720)), loc=(5440, -1720))
    mr_core = nodes.new('ShaderNodeMapRange'); mr_core.interpolation_type = 'SMOOTHSTEP'; mr_core.clamp = True; mr_core.location = (5620, -1660)
    links.new(h_mid, mr_core.inputs[0])
    links.new(core_e0, mr_core.inputs[1])
    links.new(core_e1, mr_core.inputs[2])
    mr_core.inputs[3].default_value = 0.0
    mr_core.inputs[4].default_value = 1.0

    shell_mask = _m('MULTIPLY', is_back, mr_core.outputs['Result'], clamp=True, loc=(5820, -1540))
    shell_col = _vm('SCALE', col_sat, shell_mask, loc=(6000, -1240))

    n_out.location = (6220, -1240)
    links.new(shell_col, n_out.inputs['ShellColor'])
    links.new(col_sat, n_out.inputs['OpaqueColor'])

    return ng


def get_or_create_planet_strauss_compositor_group():
    import math
    grp_name = "X4_Planet_Strauss_Compositor_v1"
    existing = bpy.data.node_groups.get(grp_name)
    if existing is not None:
        return existing

    ng = bpy.data.node_groups.new(grp_name, 'ShaderNodeTree')
    _add_group_socket(ng, False, 'NodeSocketColor', 'OutputColor', (0.5, 0.5, 0.5, 1.0))
    _add_group_socket(ng, False, 'NodeSocketVector', 'Normal', (0.0, 0.0, 1.0))
    _add_group_socket(ng, False, 'NodeSocketVector', 'SunDir', (-0.464, -0.670, 0.580))
    _add_group_socket(ng, False, 'NodeSocketColor', 'LightColor', (1.45, 1.45, 1.40, 1.0))
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Smoothness', 0.1, 0.0, 1.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Metalness', 0.0, 0.0, 1.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'AnisoX', 1.0, -100.0, 100.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'AnisoY', 1.0, -100.0, 100.0)
    _add_group_socket(ng, False, 'NodeSocketColor', 'AtmoCol', (0.0, 0.0, 0.0, 1.0))
    _add_group_socket(ng, False, 'NodeSocketFloat', 'AtmoColBlue', 0.0, 0.0, 10.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'fDensity', 1.0, 0.0, 10.0)
    _add_group_socket(ng, False, 'NodeSocketColor', 'NightGlow', (0.0, 0.0, 0.0, 1.0))
    _add_group_socket(ng, False, 'NodeSocketColor', 'DirectEmit', (0.0, 0.0, 0.0, 1.0))
    _add_group_socket(ng, False, 'NodeSocketFloat', 'CloudShadow', 1.0, 0.0, 1.0)
    _add_group_socket(ng, False, 'NodeSocketColor', 'CloudRGB', (0.0, 0.0, 0.0, 1.0))
    _add_group_socket(ng, False, 'NodeSocketFloat', 'CloudAlpha', 0.0, 0.0, 1.0)

    _add_group_socket(ng, True, 'NodeSocketColor', 'LinearColor')

    nodes = ng.nodes
    links = ng.links

    def _m(op, a=None, b=None, clamp=False, loc=(0, 0)):
        n = nodes.new('ShaderNodeMath')
        n.operation = op
        n.use_clamp = clamp
        n.location = loc
        if a is not None:
            if isinstance(a, (int, float)):
                n.inputs[0].default_value = float(a)
            else:
                links.new(a, n.inputs[0])
        if b is not None and len(n.inputs) > 1:
            if isinstance(b, (int, float)):
                n.inputs[1].default_value = float(b)
            else:
                links.new(b, n.inputs[1])
        return n.outputs[0]

    def _vm(op, a=None, b=None, loc=(0, 0)):
        n = nodes.new('ShaderNodeVectorMath')
        n.operation = op
        n.location = loc
        if a is not None:
            if isinstance(a, (tuple, list)):
                n.inputs[0].default_value = tuple(a)
            else:
                links.new(a, n.inputs[0])
        if b is not None:
            if op == 'SCALE':
                if isinstance(b, (int, float)):
                    n.inputs['Scale'].default_value = float(b)
                else:
                    links.new(b, n.inputs['Scale'])
            else:
                if isinstance(b, (tuple, list)):
                    n.inputs[1].default_value = tuple(b)
                else:
                    links.new(b, n.inputs[1])
        return n.outputs['Value'] if op in ('DOT_PRODUCT', 'LENGTH', 'DISTANCE') else n.outputs['Vector']

    n_in = nodes.new('NodeGroupInput'); n_in.location = (-1800, 0)
    n_out = nodes.new('NodeGroupOutput'); n_out.location = (2800, 0)
    geom = nodes.new('ShaderNodeNewGeometry'); geom.location = (-1800, 520)

    n_geo = geom.outputs['Normal']
    v_eye = _vm('NORMALIZE', geom.outputs['Incoming'], loc=(-1560, 520))
    n_surf = _vm('NORMALIZE', n_in.outputs['Normal'], loc=(-1560, 380))
    l_sun = _vm('NORMALIZE', n_in.outputs['SunDir'], loc=(-1560, 240))

    ndotl_geo = _vm('DOT_PRODUCT', n_geo, l_sun, loc=(-1340, 520))
    mr_hor = nodes.new('ShaderNodeMapRange')
    mr_hor.interpolation_type = 'SMOOTHSTEP'
    mr_hor.clamp = True
    mr_hor.location = (-1160, 520)
    links.new(ndotl_geo, mr_hor.inputs[0])
    mr_hor.inputs[1].default_value = -0.04
    mr_hor.inputs[2].default_value = 0.02
    mr_hor.inputs[3].default_value = 0.0
    mr_hor.inputs[4].default_value = 1.0
    horizon_gate = mr_hor.outputs['Result']

    ndotl_raw = _vm('DOT_PRODUCT', n_surf, l_sun, loc=(-1340, 360))
    ndotl_pos = _m('MAXIMUM', ndotl_raw, 0.0, loc=(-1160, 360))
    ndotl_eff = _m('MULTIPLY', ndotl_pos, horizon_gate, loc=(-980, 420))
    ndotv_raw = _vm('DOT_PRODUCT', n_surf, v_eye, loc=(-1340, 220))

    sm = _m('MINIMUM', _m('MAXIMUM', n_in.outputs['Smoothness'], 0.0, loc=(-1560, 80)), 0.999, loc=(-1400, 80))
    mt = _m('MINIMUM', _m('MAXIMUM', n_in.outputs['Metalness'], 0.0, loc=(-1560, -40)), 1.0, loc=(-1400, -40))

    sm2 = _m('MULTIPLY', sm, sm, loc=(-1220, 80))
    sm3 = _m('MULTIPLY', sm2, sm, loc=(-1080, 80))
    rd = _m('SUBTRACT', 1.0, sm3, loc=(-940, 80))
    d_term = _m('SUBTRACT', 1.0, _m('MULTIPLY', mt, sm, loc=(-1220, -40)), loc=(-1080, -40))
    diff_k = _m('MULTIPLY', ndotl_eff, _m('MULTIPLY', d_term, rd, loc=(-800, 20)), loc=(-640, 200))

    albedo_lit = _vm('MULTIPLY', n_in.outputs['OutputColor'], n_in.outputs['LightColor'], loc=(-640, 360))
    diffuse_rgb = _vm('SCALE', albedo_lit, diff_k, loc=(-460, 320))

    abs_ax = _m('ABSOLUTE', n_in.outputs['AnisoX'], loc=(-1560, -220))
    abs_ay = _m('ABSOLUTE', n_in.outputs['AnisoY'], loc=(-1560, -320))
    has_ax = _m('GREATER_THAN', abs_ax, 1e-4, loc=(-1400, -220))
    has_ay = _m('GREATER_THAN', abs_ay, 1e-4, loc=(-1400, -320))
    has_sm = _m('GREATER_THAN', sm, 1e-4, loc=(-1400, -120))
    has_spec = _m('MULTIPLY', _m('MULTIPLY', has_ax, has_ay, loc=(-1240, -260)), has_sm, loc=(-1080, -220))

    one_m_sm = _m('MAXIMUM', _m('SUBTRACT', 1.0, sm, loc=(-1240, -400)), 0.02, loc=(-1100, -400))
    ax = _m('MAXIMUM', _m('MULTIPLY', abs_ax, one_m_sm, loc=(-940, -340)), 0.02, loc=(-800, -340))
    ay = _m('MAXIMUM', _m('MULTIPLY', abs_ay, one_m_sm, loc=(-940, -440)), 0.02, loc=(-800, -440))

    tx_raw = _vm('CROSS_PRODUCT', n_surf, (1.0, 0.0, 0.0), loc=(-1340, -580))
    tx_len = _vm('LENGTH', tx_raw, loc=(-1180, -580))
    use_y = _m('LESS_THAN', tx_len, 1e-3, loc=(-1020, -580))
    ty_fb = _vm('SCALE', _vm('CROSS_PRODUCT', n_surf, (0.0, 1.0, 0.0), loc=(-1180, -700)), use_y, loc=(-860, -700))
    tang = _vm('NORMALIZE', _vm('ADD', tx_raw, ty_fb, loc=(-700, -620)), loc=(-540, -620))
    bitang = _vm('NORMALIZE', _vm('CROSS_PRODUCT', n_surf, tang, loc=(-380, -620)), loc=(-220, -620))

    h2 = _vm('NORMALIZE', _vm('ADD', l_sun, v_eye, loc=(-980, -500)), loc=(-820, -500))
    h2_dot_n = _m('MAXIMUM', _vm('DOT_PRODUCT', h2, n_surf, loc=(-640, -500)), 0.0, loc=(-480, -500))
    h2_dot_t = _vm('DOT_PRODUCT', h2, tang, loc=(-220, -460))
    h2_dot_b = _vm('DOT_PRODUCT', h2, bitang, loc=(-220, -560))

    ba = _m('DIVIDE', h2_dot_t, ax, loc=(-60, -420))
    bb = _m('DIVIDE', h2_dot_b, ay, loc=(-60, -520))
    ba2 = _m('MULTIPLY', ba, ba, loc=(80, -420))
    bb2 = _m('MULTIPLY', bb, bb, loc=(80, -520))
    b_num = _m('MULTIPLY', -2.0, _m('ADD', ba2, bb2, loc=(220, -460)), loc=(360, -460))
    b_den = _m('ADD', 1.0, h2_dot_n, loc=(220, -560))
    beta = _m('MAXIMUM', _m('DIVIDE', b_num, b_den, loc=(500, -480)), -40.0, loc=(640, -480))
    exp_beta = _m('EXPONENT', beta, loc=(780, -480))

    nl_nv = _m('MAXIMUM', _m('ABSOLUTE', _m('MULTIPLY', ndotl_raw, ndotv_raw, loc=(80, -680)), loc=(220, -680)), 1e-4, loc=(360, -680))
    sqrt_nlnv = _m('POWER', nl_nv, 0.5, loc=(500, -680))
    s_den_1 = _m('MULTIPLY', _m('MULTIPLY', ax, ay, loc=(360, -780)), 4.0 * math.pi, loc=(500, -780))
    s_den = _m('MAXIMUM', _m('MULTIPLY', s_den_1, sqrt_nlnv, loc=(640, -720)), 1e-3, loc=(780, -720))

    lh_base = _m('ADD', _m('MULTIPLY', ndotl_raw, 0.5, loc=(360, -320)), 0.5, clamp=True, loc=(500, -320))
    lh_62 = _m('MULTIPLY', _m('POWER', lh_base, 6.2, loc=(640, -320)), horizon_gate, loc=(780, -320))

    spec_f0 = _m('DIVIDE', exp_beta, s_den, loc=(940, -580))
    spec_f1 = _m('MULTIPLY', spec_f0, _m('ADD', sm, 0.001, loc=(780, -200)), loc=(1080, -480))
    spec_mag = _m('MULTIPLY', _m('MULTIPLY', spec_f1, lh_62, loc=(1220, -420)), has_spec, loc=(1360, -420))

    inv_mt = _m('SUBTRACT', 1.0, mt, loc=(1080, -160))
    tint_w = _vm('SCALE', (1.0, 1.0, 1.0), inv_mt, loc=(1220, -120))
    tint_m = _vm('SCALE', n_in.outputs['OutputColor'], mt, loc=(1220, -240))
    spec_tint = _vm('ADD', tint_w, tint_m, loc=(1380, -180))
    spec_lcol = _vm('MULTIPLY', spec_tint, n_in.outputs['LightColor'], loc=(1520, -180))
    spec_rgb = _vm('SCALE', spec_lcol, spec_mag, loc=(1660, -260))

    strauss_raw = _vm('ADD', diffuse_rgb, spec_rgb, loc=(1820, 120))
    strauss_rgb = _vm('MINIMUM', _vm('MAXIMUM', strauss_raw, (0.0, 0.0, 0.0), loc=(1960, 120)), (1.0, 1.0, 1.0), loc=(2100, 120))

    atten_f = _m('ADD', n_in.outputs['AtmoColBlue'], _m('SUBTRACT', 1.0, n_in.outputs['fDensity'], loc=(1820, 320)), loc=(1960, 320))
    s_atten = _vm('SCALE', strauss_rgb, atten_f, loc=(2260, 180))
    s_haze = _vm('SCALE', n_in.outputs['AtmoCol'], n_in.outputs['fDensity'], loc=(2100, 420))
    after_atmo = _vm('ADD', s_atten, s_haze, loc=(2420, 240))

    atmo_pos = _vm('MAXIMUM', after_atmo, (0.0, 0.0, 0.0), loc=(2420, 40))
    lum_val = _vm('DOT_PRODUCT', atmo_pos, (0.299, 0.587, 0.114), loc=(2560, 40))
    night_gate = _m('SUBTRACT', 1.0, _m('MULTIPLY', lum_val, 6.0, loc=(2700, 40)), clamp=True, loc=(2840, 40))
    nglow = _vm('SCALE', n_in.outputs['NightGlow'], night_gate, loc=(2980, -40))
    glow_tot = _vm('ADD', nglow, n_in.outputs['DirectEmit'], loc=(3120, -40))
    with_glow = _vm('ADD', after_atmo, glow_tot, loc=(3260, 180))

    sh_cl = _m('MINIMUM', _m('MAXIMUM', n_in.outputs['CloudShadow'], 0.0, loc=(3120, 320)), 1.0, loc=(3260, 320))
    surf_sh = _vm('SCALE', with_glow, sh_cl, loc=(3420, 220))

    c2 = _vm('ADD', _vm('SCALE', n_in.outputs['CloudRGB'], 2.0, loc=(2980, -320)), (1.0, 1.0, 1.0), loc=(3140, -320))
    cloud_lit = _vm('MULTIPLY', c2, n_in.outputs['AtmoCol'], loc=(3300, -320))

    ca = _m('MINIMUM', _m('MAXIMUM', n_in.outputs['CloudAlpha'], 0.0, loc=(3260, -480)), 1.0, loc=(3400, -480))
    one_m_ca = _m('SUBTRACT', 1.0, ca, loc=(3540, -480))

    mix_s = _vm('SCALE', surf_sh, one_m_ca, loc=(3680, 120))
    mix_c = _vm('SCALE', cloud_lit, ca, loc=(3680, -240))
    out_srgb_raw = _vm('ADD', mix_s, mix_c, loc=(3840, 0))
    out_srgb = _vm('MINIMUM', _vm('MAXIMUM', out_srgb_raw, (0.0, 0.0, 0.0), loc=(3980, 0)), (1.0, 1.0, 1.0), loc=(4120, 0))

    gamma_out = nodes.new('ShaderNodeGamma')
    gamma_out.inputs['Gamma'].default_value = 2.2
    gamma_out.location = (4280, 0)
    links.new(out_srgb, gamma_out.inputs['Color'])

    n_out.location = (4460, 0)
    links.new(gamma_out.outputs['Color'], n_out.inputs['LinearColor'])

    return ng


def get_or_create_gas_strauss_compositor_group():
    import math
    grp_name = "X4_Gas_Strauss_Compositor_v1"
    existing = bpy.data.node_groups.get(grp_name)
    if existing is not None:
        return existing

    ng = bpy.data.node_groups.new(grp_name, 'ShaderNodeTree')
    _add_group_socket(ng, False, 'NodeSocketColor', 'OutputColor', (0.5, 0.5, 0.5, 1.0))
    _add_group_socket(ng, False, 'NodeSocketVector', 'Normal', (0.0, 0.0, 1.0))
    _add_group_socket(ng, False, 'NodeSocketVector', 'SunDir', (-0.464, -0.670, 0.580))
    _add_group_socket(ng, False, 'NodeSocketColor', 'LightColor', (1.45, 1.45, 1.40, 1.0))
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Smoothness', 0.0, 0.0, 1.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'Metalness', 0.1, 0.0, 1.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'AnisoX', 0.0, -100.0, 100.0)
    _add_group_socket(ng, False, 'NodeSocketFloat', 'AnisoY', 0.0, -100.0, 100.0)
    _add_group_socket(ng, False, 'NodeSocketColor', 'AtmoCol', (0.0, 0.0, 0.0, 1.0))
    _add_group_socket(ng, False, 'NodeSocketFloat', 'fDensity', 1.0, 0.0, 10.0)
    _add_group_socket(ng, False, 'NodeSocketColor', 'BDGlow', (0.0, 0.0, 0.0, 1.0))

    _add_group_socket(ng, True, 'NodeSocketColor', 'LinearColor')

    nodes = ng.nodes
    links = ng.links

    def _m(op, a=None, b=None, clamp=False, loc=(0, 0)):
        n = nodes.new('ShaderNodeMath')
        n.operation = op
        n.use_clamp = clamp
        n.location = loc
        if a is not None:
            if isinstance(a, (int, float)):
                n.inputs[0].default_value = float(a)
            else:
                links.new(a, n.inputs[0])
        if b is not None and len(n.inputs) > 1:
            if isinstance(b, (int, float)):
                n.inputs[1].default_value = float(b)
            else:
                links.new(b, n.inputs[1])
        return n.outputs[0]

    def _vm(op, a=None, b=None, loc=(0, 0)):
        n = nodes.new('ShaderNodeVectorMath')
        n.operation = op
        n.location = loc
        if a is not None:
            if isinstance(a, (tuple, list)):
                n.inputs[0].default_value = tuple(a)
            else:
                links.new(a, n.inputs[0])
        if b is not None:
            if op == 'SCALE':
                if isinstance(b, (int, float)):
                    n.inputs['Scale'].default_value = float(b)
                else:
                    links.new(b, n.inputs['Scale'])
            else:
                if isinstance(b, (tuple, list)):
                    n.inputs[1].default_value = tuple(b)
                else:
                    links.new(b, n.inputs[1])
        return n.outputs['Value'] if op in ('DOT_PRODUCT', 'LENGTH', 'DISTANCE') else n.outputs['Vector']

    n_in = nodes.new('NodeGroupInput'); n_in.location = (-1800, 0)
    n_out = nodes.new('NodeGroupOutput'); n_out.location = (3200, 0)
    geom = nodes.new('ShaderNodeNewGeometry'); geom.location = (-1800, 520)

    n_geo = geom.outputs['Normal']
    v_eye = _vm('NORMALIZE', geom.outputs['Incoming'], loc=(-1560, 520))
    n_surf = _vm('NORMALIZE', n_in.outputs['Normal'], loc=(-1560, 380))
    l_sun = _vm('NORMALIZE', n_in.outputs['SunDir'], loc=(-1560, 240))

    ndotl_geo = _vm('DOT_PRODUCT', n_geo, l_sun, loc=(-1340, 520))
    mr_hor = nodes.new('ShaderNodeMapRange')
    mr_hor.interpolation_type = 'SMOOTHSTEP'
    mr_hor.clamp = True
    mr_hor.location = (-1160, 520)
    links.new(ndotl_geo, mr_hor.inputs[0])
    mr_hor.inputs[1].default_value = -0.04
    mr_hor.inputs[2].default_value = 0.02
    mr_hor.inputs[3].default_value = 0.0
    mr_hor.inputs[4].default_value = 1.0
    horizon_gate = mr_hor.outputs['Result']

    ndotl_raw = _vm('DOT_PRODUCT', n_surf, l_sun, loc=(-1340, 360))
    ndotl_pos = _m('MAXIMUM', ndotl_raw, 0.0, loc=(-1160, 360))
    ndotl_eff = _m('MULTIPLY', ndotl_pos, horizon_gate, loc=(-980, 420))
    ndotv_raw = _vm('DOT_PRODUCT', n_surf, v_eye, loc=(-1340, 220))

    sm = _m('MINIMUM', _m('MAXIMUM', n_in.outputs['Smoothness'], 0.0, loc=(-1560, 80)), 0.999, loc=(-1400, 80))
    mt = _m('MINIMUM', _m('MAXIMUM', n_in.outputs['Metalness'], 0.0, loc=(-1560, -40)), 1.0, loc=(-1400, -40))

    sm2 = _m('MULTIPLY', sm, sm, loc=(-1220, 80))
    sm3 = _m('MULTIPLY', sm2, sm, loc=(-1080, 80))
    rd = _m('SUBTRACT', 1.0, sm3, loc=(-940, 80))
    d_term = _m('SUBTRACT', 1.0, _m('MULTIPLY', mt, sm, loc=(-1220, -40)), loc=(-1080, -40))
    diff_k = _m('MULTIPLY', ndotl_eff, _m('MULTIPLY', d_term, rd, loc=(-800, 20)), loc=(-640, 200))

    albedo_lit = _vm('MULTIPLY', n_in.outputs['OutputColor'], n_in.outputs['LightColor'], loc=(-640, 360))
    diffuse_rgb = _vm('SCALE', albedo_lit, diff_k, loc=(-460, 320))

    abs_ax = _m('ABSOLUTE', n_in.outputs['AnisoX'], loc=(-1560, -220))
    abs_ay = _m('ABSOLUTE', n_in.outputs['AnisoY'], loc=(-1560, -320))
    has_ax = _m('GREATER_THAN', abs_ax, 1e-4, loc=(-1400, -220))
    has_ay = _m('GREATER_THAN', abs_ay, 1e-4, loc=(-1400, -320))
    has_spec = _m('MULTIPLY', has_ax, has_ay, loc=(-1240, -260))

    one_m_sm = _m('MAXIMUM', _m('SUBTRACT', 1.0, sm, loc=(-1240, -400)), 0.02, loc=(-1100, -400))
    ax = _m('MAXIMUM', _m('MULTIPLY', abs_ax, one_m_sm, loc=(-940, -340)), 0.02, loc=(-800, -340))
    ay = _m('MAXIMUM', _m('MULTIPLY', abs_ay, one_m_sm, loc=(-940, -440)), 0.02, loc=(-800, -440))

    tx_raw = _vm('CROSS_PRODUCT', n_surf, (1.0, 0.0, 0.0), loc=(-1340, -580))
    tx_len = _vm('LENGTH', tx_raw, loc=(-1180, -580))
    use_y = _m('LESS_THAN', tx_len, 1e-3, loc=(-1020, -580))
    ty_fb = _vm('SCALE', _vm('CROSS_PRODUCT', n_surf, (0.0, 1.0, 0.0), loc=(-1180, -700)), use_y, loc=(-860, -700))
    tang = _vm('NORMALIZE', _vm('ADD', tx_raw, ty_fb, loc=(-700, -620)), loc=(-540, -620))
    bitang = _vm('NORMALIZE', _vm('CROSS_PRODUCT', n_surf, tang, loc=(-380, -620)), loc=(-220, -620))

    h2 = _vm('NORMALIZE', _vm('ADD', l_sun, v_eye, loc=(-980, -500)), loc=(-820, -500))
    h2_dot_n = _m('MAXIMUM', _vm('DOT_PRODUCT', h2, n_surf, loc=(-640, -500)), 0.0, loc=(-480, -500))
    h2_dot_t = _vm('DOT_PRODUCT', h2, tang, loc=(-220, -460))
    h2_dot_b = _vm('DOT_PRODUCT', h2, bitang, loc=(-220, -560))

    ba = _m('DIVIDE', h2_dot_t, ax, loc=(-60, -420))
    bb = _m('DIVIDE', h2_dot_b, ay, loc=(-60, -520))
    ba2 = _m('MULTIPLY', ba, ba, loc=(80, -420))
    bb2 = _m('MULTIPLY', bb, bb, loc=(80, -520))
    b_num = _m('MULTIPLY', -2.0, _m('ADD', ba2, bb2, loc=(220, -460)), loc=(360, -460))
    b_den = _m('ADD', 1.0, h2_dot_n, loc=(220, -560))
    beta = _m('MAXIMUM', _m('DIVIDE', b_num, b_den, loc=(500, -480)), -40.0, loc=(640, -480))
    exp_beta = _m('EXPONENT', beta, loc=(780, -480))

    nl_nv = _m('MAXIMUM', _m('ABSOLUTE', _m('MULTIPLY', ndotl_raw, ndotv_raw, loc=(80, -680)), loc=(220, -680)), 1e-4, loc=(360, -680))
    sqrt_nlnv = _m('POWER', nl_nv, 0.5, loc=(500, -680))
    s_den_1 = _m('MULTIPLY', _m('MULTIPLY', ax, ay, loc=(360, -780)), 4.0 * math.pi, loc=(500, -780))
    s_den = _m('MAXIMUM', _m('MULTIPLY', s_den_1, sqrt_nlnv, loc=(640, -720)), 1e-3, loc=(780, -720))

    lh_base = _m('ADD', _m('MULTIPLY', ndotl_raw, 0.5, loc=(360, -320)), 0.5, clamp=True, loc=(500, -320))
    lh_62 = _m('MULTIPLY', _m('POWER', lh_base, 6.2, loc=(640, -320)), horizon_gate, loc=(780, -320))

    spec_f0 = _m('DIVIDE', exp_beta, s_den, loc=(940, -580))
    spec_f1 = _m('MULTIPLY', spec_f0, _m('ADD', sm, 0.001, loc=(780, -200)), loc=(1080, -480))
    spec_mag = _m('MULTIPLY', _m('MULTIPLY', spec_f1, lh_62, loc=(1220, -420)), has_spec, loc=(1360, -420))

    inv_mt = _m('SUBTRACT', 1.0, mt, loc=(1080, -160))
    tint_w = _vm('SCALE', (1.0, 1.0, 1.0), inv_mt, loc=(1220, -120))
    tint_m = _vm('SCALE', n_in.outputs['OutputColor'], mt, loc=(1220, -240))
    spec_tint = _vm('ADD', tint_w, tint_m, loc=(1380, -180))
    spec_lcol = _vm('MULTIPLY', spec_tint, n_in.outputs['LightColor'], loc=(1520, -180))
    spec_rgb = _vm('SCALE', spec_lcol, spec_mag, loc=(1660, -260))

    strauss_raw = _vm('ADD', diffuse_rgb, spec_rgb, loc=(1820, 120))
    strauss_rgb = _vm('MINIMUM', _vm('MAXIMUM', strauss_raw, (0.0, 0.0, 0.0), loc=(1960, 120)), (1.0, 1.0, 1.0), loc=(2100, 120))

    dens_pos = _m('MAXIMUM', n_in.outputs['fDensity'], 0.0, loc=(2100, 320))
    out_atmo = _vm('MULTIPLY', n_in.outputs['OutputColor'], n_in.outputs['AtmoCol'], loc=(2260, 360))
    atmo_add = _vm('SCALE', out_atmo, dens_pos, loc=(2420, 360))
    with_atmo = _vm('ADD', strauss_rgb, atmo_add, loc=(2580, 180))

    with_glow = _vm('ADD', with_atmo, n_in.outputs['BDGlow'], loc=(2740, 120))
    out_srgb = _vm('MINIMUM', _vm('MAXIMUM', with_glow, (0.0, 0.0, 0.0), loc=(2880, 120)), (20.0, 20.0, 20.0), loc=(3020, 120))

    gamma_out = nodes.new('ShaderNodeGamma')
    gamma_out.inputs['Gamma'].default_value = 2.2
    gamma_out.location = (3180, 120)
    links.new(out_srgb, gamma_out.inputs['Color'])

    n_out.location = (3360, 120)
    links.new(gamma_out.outputs['Color'], n_out.inputs['LinearColor'])

    return ng
