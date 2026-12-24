import gzip
import os
import re
import shutil
import struct
import tempfile

import bpy
from . import x4_shader_utils as utils


def _mesh_has_vcol(mesh, layer_name):
    return (
        (hasattr(mesh, "color_attributes") and layer_name in mesh.color_attributes)
        or (hasattr(mesh, "vertex_colors") and layer_name in mesh.vertex_colors)
    )


def ensure_multimat_mesh_attributes(mat):
    if mat is None:
        return
    defaults = (
        ("ao", (1.0, 1.0, 1.0, 1.0)),
        ("dirt", (0.0, 0.0, 0.0, 1.0)),
        ("multimatid", (0.0, 0.0, 0.0, 1.0)),
        ("multimatsmooth", (0.0, 0.0, 0.0, 1.0)),
        ("multimatmetal", (0.0, 0.0, 0.0, 1.0)),
    )
    for mesh in bpy.data.meshes:
        if mesh.library is not None or len(mesh.loops) == 0:
            continue
        if not any(m == mat for m in mesh.materials):
            continue
        if any(obj.type == 'MESH' and obj.data == mesh and obj.mode == 'EDIT' for obj in bpy.data.objects):
            continue
        n_loops = len(mesh.loops)
        for attr_name, rgba in defaults:
            if not _mesh_has_vcol(mesh, attr_name):
                ca = mesh.color_attributes.new(name=attr_name, type='BYTE_COLOR', domain='CORNER')
                ca.data.foreach_set("color", list(rgba) * n_loops)


def refresh_multimat_ao_factor(mat):
    if mat is None or not mat.use_nodes or mat.node_tree is None:
        return
    m_ao = mat.node_tree.nodes.get("X4_MM_AO_Mix")
    if m_ao is not None:
        has_all_ao = utils.mat_all_meshes_have_vcol_layer(mat, "ao")
        m_ao.inputs[0].default_value = 1.0 if has_all_ao else 0.0


def _make_legacy_dxt_header(w, h, mips, fourcc):
    block_sz = 8 if fourcc == b"DXT1" else 16
    pitch = max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * block_sz
    flags = 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000 | 0x80000
    caps = 0x1000 | (0x8 | 0x400000 if mips > 1 else 0)
    hdr = bytearray(128)
    struct.pack_into("<4s7I", hdr, 0, b"DDS ", 124, flags, h, w, pitch, 0, mips)
    struct.pack_into("<2I4s", hdr, 76, 32, 0x4, fourcc)
    struct.pack_into("<I", hdr, 108, caps)
    return bytes(hdr)


def resolve_multimat_dds_file(rel_path, root_path=""):
    from .. import x4_mod_paths

    eff_root = root_path or ""
    if not x4_mod_paths._has_unpacked_base_libraries(eff_root):
        fb = x4_mod_paths._find_fallback_unpacked_x4_root(current_root_path=eff_root)
        if fb:
            eff_root = fb
    else:
        x4_mod_paths.remember_unpacked_x4_root(eff_root)

    if eff_root and x4_mod_paths._has_unpacked_base_libraries(eff_root):
        x4_mod_paths.remember_unpacked_x4_root(eff_root)

    scene = getattr(bpy.context, "scene", None)
    xml_path = getattr(scene, "x4_current_xml_path", "") if scene else ""

    full_path, gz_src = x4_mod_paths.resolve_texture_source(
        rel_path,
        root_path=eff_root,
        extensions=(".dds",),
        unpack_gz=True,
        xml_path=xml_path,
    )
    if full_path and os.path.exists(full_path):
        return full_path, None
    if gz_src and os.path.exists(gz_src):
        return None, gz_src

    if eff_root:
        clean_rel = rel_path.replace("\\", os.sep).replace("/", os.sep)
        cand = os.path.normpath(os.path.join(eff_root, clean_rel))
        if not os.path.splitext(cand)[1]:
            cand += ".dds"
        if os.path.exists(cand):
            return cand, None
        for gz_cand in (cand + ".gz", os.path.splitext(cand)[0] + ".gz"):
            if os.path.exists(gz_cand):
                return None, gz_cand

    return None, None


def slice_dds_array_to_dir(dds_path, gz_path, out_dir, file_stem, max_slices=64, skip_trailing_empty=True):
    opener = (lambda: open(dds_path, "rb")) if dds_path else (lambda: gzip.open(gz_path, "rb"))
    with opener() as f:
        hdr128 = f.read(128)
        if len(hdr128) < 128 or hdr128[:4] != b"DDS ":
            return 0
        _, _, _, h, w, _, _, mips = struct.unpack_from("<4s7I", hdr128, 0)
        fourcc = hdr128[84:88]
        mip_count = max(1, mips)

        if fourcc == b"DX10":
            dx10_ext = f.read(20)
            if len(dx10_ext) < 20:
                return 0
            dxgi, _, _, array_size, _ = struct.unpack_from("<5I", dx10_ext, 0)
            if dxgi in (70, 71, 72, 79, 80, 81):
                block_bytes = 8
            else:
                block_bytes = 16

            if dxgi in (70, 71, 72):
                single_hdr = _make_legacy_dxt_header(w, h, mip_count, b"DXT1")
            elif dxgi in (76, 77, 78):
                single_hdr = _make_legacy_dxt_header(w, h, mip_count, b"DXT5")
            else:
                patched_dx10 = bytearray(dx10_ext)
                struct.pack_into("<I", patched_dx10, 12, 1)
                single_hdr = hdr128 + bytes(patched_dx10)
        else:
            array_size = 1
            block_bytes = 8 if fourcc == b"DXT1" else 16
            single_hdr = hdr128

        slice_bytes = sum(
            max(1, (max(1, w >> m) + 3) // 4) * max(1, (max(1, h >> m) + 3) // 4) * block_bytes
            for m in range(mip_count)
        )
        top_mip_bytes = max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * block_bytes

        n_to_read = min(max(1, array_size), max_slices)
        slices_raw = []
        for _ in range(n_to_read):
            chunk = f.read(slice_bytes)
            if len(chunk) < slice_bytes:
                break
            slices_raw.append(chunk)

    if not slices_raw:
        return 0

    last_valid = len(slices_raw)
    if skip_trailing_empty and len(slices_raw) > 1:
        while last_valid > 1:
            top = slices_raw[last_valid - 1][:top_mip_bytes]
            sample_blocks = {top[i : i + block_bytes] for i in range(0, min(len(top), 4096), block_bytes)}
            if len(sample_blocks) <= 1 and last_valid > 39:
                last_valid -= 1
            else:
                break

    os.makedirs(out_dir, exist_ok=True)
    for idx in range(last_valid):
        tile_num = 1001 + idx
        out_fp = os.path.join(out_dir, f"{file_stem}.{tile_num}.dds")
        with open(out_fp, "wb") as fo:
            fo.write(single_hdr)
            fo.write(slices_raw[idx])

    return last_valid


def get_or_load_multimat_udim_image(rel_path, root_path="", unpack_gz=True, keep_unpacked=False):
    base_key = re.sub(r"[^a-zA-Z0-9_]", "_", os.path.splitext(os.path.basename(rel_path))[0])
    canon_name = f"X4_UDIM_{base_key}"

    existing = bpy.data.images.get(canon_name)
    if existing is not None and existing.source == 'TILED' and len(existing.tiles) >= 1:
        if len(existing.packed_files) > 0:
            return existing
        first_tile_fp = bpy.path.abspath(existing.filepath).replace("<UDIM>", "1001")
        if os.path.exists(first_tile_fp):
            return existing

    dds_path, gz_path = resolve_multimat_dds_file(rel_path, root_path=root_path)
    if dds_path is None and (gz_path is None or not unpack_gz):
        print(f"WARNING: Multimat texture array not found for '{rel_path}' (root='{root_path}')")
        return None

    use_temp = not keep_unpacked
    if use_temp:
        out_dir = tempfile.mkdtemp(prefix=f"x4_mm_{base_key}_")
    else:
        parent = os.path.dirname(dds_path or gz_path)
        out_dir = os.path.join(parent, f"_{base_key}_udim")

    try:
        n_tiles = slice_dds_array_to_dir(dds_path, gz_path, out_dir, base_key, max_slices=64, skip_trailing_empty=True)
        if n_tiles <= 0:
            if use_temp:
                shutil.rmtree(out_dir, ignore_errors=True)
            return None

        if existing is not None:
            bpy.data.images.remove(existing)

        first_fp = os.path.join(out_dir, f"{base_key}.1001.dds")
        img = bpy.data.images.load(first_fp, check_existing=False)
        img.name = canon_name
        img.source = 'TILED'
        for idx in range(1, n_tiles):
            img.tiles.new(1001 + idx)
        img.filepath = os.path.join(out_dir, f"{base_key}.<UDIM>.dds")
        img.colorspace_settings.name = 'Non-Color'
        img.reload()

        if use_temp:
            img.pack()
            shutil.rmtree(out_dir, ignore_errors=True)

        return img
    except Exception as e:
        print(f"ERROR: Failed to build Multimat UDIM '{rel_path}': {e}")
        if use_temp:
            shutil.rmtree(out_dir, ignore_errors=True)
        return None


def _get_or_create_linear_to_srgb_group():
    name = "X4_MM_Linear_To_sRGB"
    ng = bpy.data.node_groups.get(name)
    if ng is not None and len(ng.nodes) > 5:
        return ng
    if ng is None:
        ng = bpy.data.node_groups.new(name, 'ShaderNodeTree')
    ng.nodes.clear()
    utils._clear_group_sockets(ng)

    utils._add_group_socket(ng, False, 'NodeSocketFloat', 'Value')
    utils._add_group_socket(ng, True, 'NodeSocketFloat', 'Value')

    nodes = ng.nodes
    links = ng.links

    g_in = nodes.new('NodeGroupInput')
    g_in.location = (-700, 0)
    g_out = nodes.new('NodeGroupOutput')
    g_out.location = (700, 0)

    lt = nodes.new('ShaderNodeMath')
    lt.operation = 'LESS_THAN'
    lt.inputs[1].default_value = 0.0031308
    lt.location = (-420, 220)
    links.new(g_in.outputs[0], lt.inputs[0])

    mul_low = nodes.new('ShaderNodeMath')
    mul_low.operation = 'MULTIPLY'
    mul_low.inputs[1].default_value = 12.92
    mul_low.location = (-420, 60)
    links.new(g_in.outputs[0], mul_low.inputs[0])

    branch_low = nodes.new('ShaderNodeMath')
    branch_low.operation = 'MULTIPLY'
    branch_low.location = (-160, 140)
    links.new(lt.outputs[0], branch_low.inputs[0])
    links.new(mul_low.outputs[0], branch_low.inputs[1])

    ge = nodes.new('ShaderNodeMath')
    ge.operation = 'SUBTRACT'
    ge.inputs[0].default_value = 1.0
    ge.location = (-420, -120)
    links.new(lt.outputs[0], ge.inputs[1])

    pw = nodes.new('ShaderNodeMath')
    pw.operation = 'POWER'
    pw.inputs[1].default_value = 1.0 / 2.4
    pw.location = (-420, -280)
    links.new(g_in.outputs[0], pw.inputs[0])

    mad_hi = nodes.new('ShaderNodeMath')
    mad_hi.operation = 'MULTIPLY_ADD'
    mad_hi.inputs[1].default_value = 1.055
    mad_hi.inputs[2].default_value = -0.055
    mad_hi.location = (-220, -280)
    links.new(pw.outputs[0], mad_hi.inputs[0])

    branch_hi = nodes.new('ShaderNodeMath')
    branch_hi.operation = 'MULTIPLY'
    branch_hi.location = (20, -180)
    links.new(ge.outputs[0], branch_hi.inputs[0])
    links.new(mad_hi.outputs[0], branch_hi.inputs[1])

    add_out = nodes.new('ShaderNodeMath')
    add_out.operation = 'ADD'
    add_out.use_clamp = True
    add_out.location = (300, 0)
    links.new(branch_low.outputs[0], add_out.inputs[0])
    links.new(branch_hi.outputs[0], add_out.inputs[1])
    links.new(add_out.outputs[0], g_out.inputs[0])

    return ng


def _get_or_create_weaken_vcol_group():
    name = "X4_MM_Weaken_VCol"
    ng = bpy.data.node_groups.get(name)
    if ng is not None and len(ng.nodes) >= 4:
        return ng
    if ng is None:
        ng = bpy.data.node_groups.new(name, 'ShaderNodeTree')
    ng.nodes.clear()
    utils._clear_group_sockets(ng)

    utils._add_group_socket(ng, False, 'NodeSocketFloat', 'Albedo')
    utils._add_group_socket(ng, False, 'NodeSocketColor', 'Color')
    utils._add_group_socket(ng, True, 'NodeSocketColor', 'Color')

    nodes = ng.nodes
    links = ng.links

    g_in = nodes.new('NodeGroupInput')
    g_in.location = (-420, 0)
    g_out = nodes.new('NodeGroupOutput')
    g_out.location = (360, 0)

    hsv = nodes.new('ShaderNodeHueSaturation')
    hsv.inputs['Hue'].default_value = 0.5
    hsv.inputs['Saturation'].default_value = 0.0
    hsv.inputs['Value'].default_value = 1.0
    hsv.inputs['Fac'].default_value = 1.0
    hsv.location = (-140, 120)
    links.new(g_in.outputs['Color'], hsv.inputs['Color'])

    ramp = nodes.new('ShaderNodeValToRGB')
    ramp.location = (-160, -100)
    cr = ramp.color_ramp
    cr.elements[0].position = 0.2909
    cr.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    cr.elements[1].position = 0.4000
    cr.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    links.new(g_in.outputs['Albedo'], ramp.inputs['Fac'])

    mix_c = nodes.new('ShaderNodeMix')
    mix_c.data_type = 'RGBA'
    mix_c.blend_type = 'MIX'
    mix_c.clamp_factor = True
    mix_c.location = (140, 40)
    links.new(ramp.outputs['Color'], mix_c.inputs[0])
    links.new(hsv.outputs['Color'], mix_c.inputs[6])
    links.new(g_in.outputs['Color'], mix_c.inputs[7])
    links.new(mix_c.outputs[2], g_out.inputs['Color'])

    return ng


def _get_or_create_udim_select_group(tile_px=512.0):
    name = "X4_MM_UDIM_Select"
    ng = bpy.data.node_groups.get(name)
    if ng is not None and len(ng.nodes) > 10:
        return ng
    if ng is None:
        ng = bpy.data.node_groups.new(name, 'ShaderNodeTree')
    ng.nodes.clear()
    utils._clear_group_sockets(ng)

    utils._add_group_socket(ng, False, 'NodeSocketVector', 'UV')
    utils._add_group_socket(ng, False, 'NodeSocketColor', 'MultimatID')
    utils._add_group_socket(ng, True, 'NodeSocketVector', 'Vector')

    nodes = ng.nodes
    links = ng.links

    eps = 0.5 / float(tile_px)
    hi = 1.0 - eps

    g_in = nodes.new('NodeGroupInput')
    g_in.location = (-900, 0)
    g_out = nodes.new('NodeGroupOutput')
    g_out.location = (900, 0)

    sep_id = nodes.new('ShaderNodeSeparateColor')
    sep_id.location = (-700, -140)
    links.new(g_in.outputs['MultimatID'], sep_id.inputs['Color'])

    lin2srgb = nodes.new('ShaderNodeGroup')
    lin2srgb.node_tree = _get_or_create_linear_to_srgb_group()
    lin2srgb.location = (-520, -140)
    links.new(sep_id.outputs['Red'], lin2srgb.inputs[0])

    mul_255 = nodes.new('ShaderNodeMath')
    mul_255.operation = 'MULTIPLY'
    mul_255.inputs[1].default_value = 255.0
    mul_255.location = (-320, -140)
    links.new(lin2srgb.outputs[0], mul_255.inputs[0])

    rnd_idx = nodes.new('ShaderNodeMath')
    rnd_idx.operation = 'ROUND'
    rnd_idx.location = (-140, -140)
    links.new(mul_255.outputs[0], rnd_idx.inputs[0])

    mod_10 = nodes.new('ShaderNodeMath')
    mod_10.operation = 'MODULO'
    mod_10.inputs[1].default_value = 10.0
    mod_10.location = (80, -80)
    links.new(rnd_idx.outputs[0], mod_10.inputs[0])

    rnd_col = nodes.new('ShaderNodeMath')
    rnd_col.operation = 'ROUND'
    rnd_col.location = (260, -80)
    links.new(mod_10.outputs[0], rnd_col.inputs[0])

    div_10 = nodes.new('ShaderNodeMath')
    div_10.operation = 'DIVIDE'
    div_10.inputs[1].default_value = 10.0
    div_10.location = (80, -240)
    links.new(rnd_idx.outputs[0], div_10.inputs[0])

    trn_row = nodes.new('ShaderNodeMath')
    trn_row.operation = 'TRUNC'
    trn_row.location = (260, -240)
    links.new(div_10.outputs[0], trn_row.inputs[0])

    sep_uv = nodes.new('ShaderNodeSeparateXYZ')
    sep_uv.location = (-520, 180)
    links.new(g_in.outputs['UV'], sep_uv.inputs['Vector'])

    fr_u = nodes.new('ShaderNodeMath')
    fr_u.operation = 'FRACT'
    fr_u.location = (-320, 240)
    links.new(sep_uv.outputs['X'], fr_u.inputs[0])

    max_u = nodes.new('ShaderNodeMath')
    max_u.operation = 'MAXIMUM'
    max_u.inputs[1].default_value = eps
    max_u.location = (-140, 240)
    links.new(fr_u.outputs[0], max_u.inputs[0])

    min_u = nodes.new('ShaderNodeMath')
    min_u.operation = 'MINIMUM'
    min_u.inputs[1].default_value = hi
    min_u.location = (40, 240)
    links.new(max_u.outputs[0], min_u.inputs[0])

    fr_v = nodes.new('ShaderNodeMath')
    fr_v.operation = 'FRACT'
    fr_v.location = (-320, 80)
    links.new(sep_uv.outputs['Y'], fr_v.inputs[0])

    max_v = nodes.new('ShaderNodeMath')
    max_v.operation = 'MAXIMUM'
    max_v.inputs[1].default_value = eps
    max_v.location = (-140, 80)
    links.new(fr_v.outputs[0], max_v.inputs[0])

    min_v = nodes.new('ShaderNodeMath')
    min_v.operation = 'MINIMUM'
    min_v.inputs[1].default_value = hi
    min_v.location = (40, 80)
    links.new(max_v.outputs[0], min_v.inputs[0])

    add_u = nodes.new('ShaderNodeMath')
    add_u.operation = 'ADD'
    add_u.location = (480, 160)
    links.new(rnd_col.outputs[0], add_u.inputs[0])
    links.new(min_u.outputs[0], add_u.inputs[1])

    add_v = nodes.new('ShaderNodeMath')
    add_v.operation = 'ADD'
    add_v.location = (480, -40)
    links.new(trn_row.outputs[0], add_v.inputs[0])
    links.new(min_v.outputs[0], add_v.inputs[1])

    comb = nodes.new('ShaderNodeCombineXYZ')
    comb.location = (680, 60)
    links.new(add_u.outputs[0], comb.inputs['X'])
    links.new(add_v.outputs[0], comb.inputs['Y'])
    links.new(comb.outputs['Vector'], g_out.inputs['Vector'])

    return ng


def _build_bc5_dx_normal_chain(nodes, links, tex_norm, norm_str=1.0, location=(1200, -550)):
    if tex_norm is None:
        return None
    lx, ly = location

    mad = nodes.new('ShaderNodeVectorMath')
    mad.operation = 'MULTIPLY_ADD'
    mad.inputs[1].default_value = (2.0 * norm_str, -2.0 * norm_str, 0.0)
    mad.inputs[2].default_value = (-norm_str, norm_str, 0.0)
    mad.location = (lx - 720, ly)
    links.new(tex_norm.outputs['Color'], mad.inputs[0])

    dot_xy = nodes.new('ShaderNodeVectorMath')
    dot_xy.operation = 'DOT_PRODUCT'
    dot_xy.location = (lx - 520, ly - 160)
    links.new(mad.outputs['Vector'], dot_xy.inputs[0])
    links.new(mad.outputs['Vector'], dot_xy.inputs[1])

    one_minus = nodes.new('ShaderNodeMath')
    one_minus.operation = 'SUBTRACT'
    one_minus.use_clamp = True
    one_minus.inputs[0].default_value = 1.0
    one_minus.location = (lx - 340, ly - 160)
    links.new(dot_xy.outputs['Value'], one_minus.inputs[1])

    sqrt_z = nodes.new('ShaderNodeMath')
    sqrt_z.operation = 'SQRT'
    sqrt_z.location = (lx - 180, ly - 160)
    links.new(one_minus.outputs[0], sqrt_z.inputs[0])

    comb_z = nodes.new('ShaderNodeCombineXYZ')
    comb_z.location = (lx - 20, ly - 160)
    links.new(sqrt_z.outputs[0], comb_z.inputs['Z'])

    add_z = nodes.new('ShaderNodeVectorMath')
    add_z.operation = 'ADD'
    add_z.location = (lx + 150, ly)
    links.new(mad.outputs['Vector'], add_z.inputs[0])
    links.new(comb_z.outputs['Vector'], add_z.inputs[1])

    nrm = nodes.new('ShaderNodeVectorMath')
    nrm.operation = 'NORMALIZE'
    nrm.location = (lx + 320, ly)
    links.new(add_z.outputs['Vector'], nrm.inputs[0])

    repack = nodes.new('ShaderNodeVectorMath')
    repack.operation = 'MULTIPLY_ADD'
    repack.inputs[1].default_value = (0.5, 0.5, 0.5)
    repack.inputs[2].default_value = (0.5, 0.5, 0.5)
    repack.location = (lx + 500, ly)
    links.new(nrm.outputs['Vector'], repack.inputs[0])

    nm_node = nodes.new('ShaderNodeNormalMap')
    nm_node.space = 'TANGENT'
    nm_node.inputs['Strength'].default_value = 1.0
    nm_node.location = (lx + 680, ly)
    links.new(repack.outputs['Vector'], nm_node.inputs['Color'])
    return nm_node.outputs['Normal']


def build_shader(
    mat,
    props=None,
    root_path="",
    blend_mode="ALPHA1",
    unpack_gz=True,
    keep_unpacked=False,
    default_diff_rel=r"assets\textures\multimat\p2_multimat_01_diff",
    default_norm_rel=r"assets\textures\multimat\p2_multimat_01_normal",
    default_paint_rel=r"assets\textures\generic\gen_p2_dirt_01_diff",
    default_dirt_rel=r"assets\textures\generic\gen_p2_dirt_02_diff",
    shader_tag="p2_multimat",
    **kwargs,
):
    props = utils.normalize_props(props or {})
    ensure_multimat_mesh_attributes(mat)

    mat.use_nodes = True
    mat["x4_shader"] = shader_tag
    eff_blend = blend_mode if (blend_mode and blend_mode != "NONE") else ("ALPHA1" if shader_tag == "p2_multimat" else "NONE")
    mat["x4_blendmode"] = eff_blend
    mode_flags = utils.setup_blend_mode(mat, eff_blend, default_opaque=True)
    mat.use_backface_culling = True

    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    diff_rel = utils.get_prop(props, ["diffuse_detail3d_map"], default_diff_rel)
    norm_rel = utils.get_prop(props, ["normal_detail3d_map"], default_norm_rel)
    paint_rel = utils.get_prop(props, ["diffuse_paint_map"], default_paint_rel)
    dirt_rel = utils.get_prop(props, ["color_dirt_map"], default_dirt_rel)

    det_tiling = utils.get_float(props, ["diffuse_detail3d_tiling"], 1.0)
    norm_str = utils.get_float(props, ["normal_detail3dstr"], 1.0)
    paint_str = utils.get_float(props, ["diffuse_paintstr"], 1.0)
    dirt_str = utils.get_float(props, ["color_dirtstr"], 1.0)
    dirt_til = utils.get_tiling(props, "color_dirt", 1.0)

    uv1 = nodes.new('ShaderNodeUVMap')
    uv1.uv_map = "uv1"
    uv1.location = (-2000, 260)
    uv1_sock = uv1.outputs['UV']

    if abs(det_tiling - 1.0) > 1e-4:
        v_til = nodes.new('ShaderNodeVectorMath')
        v_til.operation = 'SCALE'
        v_til.inputs['Scale'].default_value = det_tiling
        v_til.location = (-1820, 260)
        links.new(uv1_sock, v_til.inputs[0])
        uv1_sock = v_til.outputs['Vector']

    vc_id = nodes.new('ShaderNodeVertexColor')
    vc_id.layer_name = "multimatid"
    vc_id.location = (-2000, 80)

    udim_grp = nodes.new('ShaderNodeGroup')
    udim_grp.label = "UDIM tile selection"
    udim_grp.node_tree = _get_or_create_udim_select_group()
    udim_grp.location = (-1620, 180)
    links.new(uv1_sock, udim_grp.inputs['UV'])
    links.new(vc_id.outputs['Color'], udim_grp.inputs['MultimatID'])

    img_diff = get_or_load_multimat_udim_image(diff_rel, root_path=root_path, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked)
    tex_diff = nodes.new('ShaderNodeTexImage')
    tex_diff.name = "X4_MM_UDIM_Diff"
    tex_diff.interpolation = 'Linear'
    tex_diff.extension = 'REPEAT'
    tex_diff.location = (-1320, 320)
    if img_diff is not None:
        tex_diff.image = img_diff
    links.new(udim_grp.outputs['Vector'], tex_diff.inputs['Vector'])

    img_norm = get_or_load_multimat_udim_image(norm_rel, root_path=root_path, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked)
    tex_norm = None
    if img_norm is not None:
        tex_norm = nodes.new('ShaderNodeTexImage')
        tex_norm.name = "X4_MM_UDIM_Norm"
        tex_norm.interpolation = 'Linear'
        tex_norm.extension = 'REPEAT'
        tex_norm.location = (-1320, -280)
        tex_norm.image = img_norm
        links.new(udim_grp.outputs['Vector'], tex_norm.inputs['Vector'])

    sep_diff = nodes.new('ShaderNodeSeparateColor')
    sep_diff.location = (-980, 320)
    links.new(tex_diff.outputs['Color'], sep_diff.inputs['Color'])
    albedo_r_sock = sep_diff.outputs['Red']
    smooth_g_sock = sep_diff.outputs['Green']
    metal_b_sock = sep_diff.outputs['Blue']

    l2s_grp = _get_or_create_linear_to_srgb_group()

    vc_sm = nodes.new('ShaderNodeVertexColor')
    vc_sm.layer_name = "multimatsmooth"
    vc_sm.location = (-1320, -620)
    sep_sm = nodes.new('ShaderNodeSeparateColor')
    sep_sm.location = (-1120, -620)
    links.new(vc_sm.outputs['Color'], sep_sm.inputs['Color'])
    srgb_sm = nodes.new('ShaderNodeGroup')
    srgb_sm.node_tree = l2s_grp
    srgb_sm.location = (-940, -620)
    links.new(sep_sm.outputs['Red'], srgb_sm.inputs[0])

    mul_sm = nodes.new('ShaderNodeMath')
    mul_sm.operation = 'MULTIPLY'
    mul_sm.use_clamp = True
    mul_sm.location = (-720, -560)
    links.new(srgb_sm.outputs[0], mul_sm.inputs[0])
    links.new(smooth_g_sock, mul_sm.inputs[1])
    smooth_sock = mul_sm.outputs[0]

    vc_mt = nodes.new('ShaderNodeVertexColor')
    vc_mt.layer_name = "multimatmetal"
    vc_mt.location = (-1320, -820)
    sep_mt = nodes.new('ShaderNodeSeparateColor')
    sep_mt.location = (-1120, -820)
    links.new(vc_mt.outputs['Color'], sep_mt.inputs['Color'])
    srgb_mt = nodes.new('ShaderNodeGroup')
    srgb_mt.node_tree = l2s_grp
    srgb_mt.location = (-940, -820)
    links.new(sep_mt.outputs['Red'], srgb_mt.inputs[0])

    mul_mt = nodes.new('ShaderNodeMath')
    mul_mt.operation = 'MULTIPLY'
    mul_mt.use_clamp = True
    mul_mt.location = (-720, -760)
    links.new(srgb_mt.outputs[0], mul_mt.inputs[0])
    links.new(metal_b_sock, mul_mt.inputs[1])
    metal_sock = mul_mt.outputs[0]

    attr_col = nodes.new('ShaderNodeAttribute')
    attr_col.attribute_name = "col"
    attr_col.location = (-980, 80)

    weaken_grp = nodes.new('ShaderNodeGroup')
    weaken_grp.node_tree = _get_or_create_weaken_vcol_group()
    weaken_grp.location = (-720, 140)
    links.new(albedo_r_sock, weaken_grp.inputs['Albedo'])
    links.new(attr_col.outputs['Color'], weaken_grp.inputs['Color'])

    mul_col = nodes.new('ShaderNodeMix')
    mul_col.data_type = 'RGBA'
    mul_col.blend_type = 'MULTIPLY'
    mul_col.inputs[0].default_value = 1.0
    mul_col.location = (-460, 240)
    links.new(weaken_grp.outputs['Color'], mul_col.inputs[6])
    links.new(albedo_r_sock, mul_col.inputs[7])
    curr_color_sock = mul_col.outputs[2]

    curr_color_sock, smooth_sock, metal_sock, _ = utils.build_paintmod_nodes(
        nodes, links, curr_color_sock, smooth_sock, metal_sock, location=(-180, 240)
    )

    t_dirt = utils.add_tex(
        nodes, links, {"color_dirt_map": dirt_rel}, root_path, "color_dirt_map",
        is_data=False, tiling=dirt_til, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked,
        location=(360, -100), mat=mat,
    )
    if t_dirt is not None and dirt_str > 0.0:
        curr_color_sock, smooth_sock, metal_sock = utils.apply_p2_dirt_layer(
            nodes, links, t_dirt, dirt_str, curr_color_sock, smooth_sock, metal_sock,
            height_or_diff_r_sock=albedo_r_sock, location=(680, 180),
        )

    img_paint = utils.resolve_texture_image(
        paint_rel, root_path, is_data=False, unpack_gz=unpack_gz, keep_unpacked=keep_unpacked
    )
    if img_paint is not None and paint_str > 0.0:
        uv3 = nodes.new('ShaderNodeUVMap')
        uv3.uv_map = "uv3"
        uv3.location = (680, 660)

        tex_paint = nodes.new('ShaderNodeTexImage')
        tex_paint.name = "X4_MM_Paint_Tex"
        tex_paint.image = img_paint
        tex_paint.location = (880, 660)
        links.new(uv3.outputs['UV'], tex_paint.inputs['Vector'])

        vlen = nodes.new('ShaderNodeVectorMath')
        vlen.operation = 'LENGTH'
        vlen.location = (880, 380)
        links.new(uv3.outputs['UV'], vlen.inputs[0])

        has_uv3 = nodes.new('ShaderNodeMath')
        has_uv3.operation = 'GREATER_THAN'
        has_uv3.inputs[1].default_value = 0.0001
        has_uv3.location = (1060, 380)
        links.new(vlen.outputs['Value'], has_uv3.inputs[0])

        p_fac = nodes.new('ShaderNodeMath')
        p_fac.operation = 'MULTIPLY'
        p_fac.use_clamp = True
        p_fac.location = (1240, 500)
        links.new(tex_paint.outputs['Alpha'], p_fac.inputs[0])
        links.new(has_uv3.outputs[0], p_fac.inputs[1])

        if abs(paint_str - 1.0) > 1e-4:
            p_str_m = nodes.new('ShaderNodeMath')
            p_str_m.operation = 'MULTIPLY'
            p_str_m.use_clamp = True
            p_str_m.inputs[1].default_value = paint_str
            p_str_m.location = (1400, 500)
            links.new(p_fac.outputs[0], p_str_m.inputs[0])
            paint_mask_sock = p_str_m.outputs[0]
        else:
            paint_mask_sock = p_fac.outputs[0]

        mix_paint_col = nodes.new('ShaderNodeMix')
        mix_paint_col.data_type = 'RGBA'
        mix_paint_col.blend_type = 'MIX'
        mix_paint_col.clamp_factor = True
        mix_paint_col.location = (1580, 320)
        links.new(paint_mask_sock, mix_paint_col.inputs[0])
        links.new(curr_color_sock, mix_paint_col.inputs[6])
        links.new(tex_paint.outputs['Color'], mix_paint_col.inputs[7])
        curr_color_sock = mix_paint_col.outputs[2]

        mul2_pa = nodes.new('ShaderNodeMath')
        mul2_pa.operation = 'MULTIPLY'
        mul2_pa.use_clamp = True
        mul2_pa.inputs[1].default_value = 2.0
        mul2_pa.location = (1400, 120)
        links.new(paint_mask_sock, mul2_pa.inputs[0])

        spec_mod = nodes.new('ShaderNodeMath')
        spec_mod.operation = 'MULTIPLY_ADD'
        spec_mod.inputs[1].default_value = -0.85
        spec_mod.inputs[2].default_value = 1.0
        spec_mod.location = (1580, 120)
        links.new(mul2_pa.outputs[0], spec_mod.inputs[0])

        sm_paint = nodes.new('ShaderNodeMath')
        sm_paint.operation = 'MULTIPLY'
        sm_paint.use_clamp = True
        sm_paint.location = (1760, -40)
        links.new(smooth_sock, sm_paint.inputs[0])
        links.new(spec_mod.outputs[0], sm_paint.inputs[1])
        smooth_sock = sm_paint.outputs[0]

        mt_paint = nodes.new('ShaderNodeMath')
        mt_paint.operation = 'MULTIPLY'
        mt_paint.use_clamp = True
        mt_paint.location = (1760, -200)
        links.new(metal_sock, mt_paint.inputs[0])
        links.new(spec_mod.outputs[0], mt_paint.inputs[1])
        metal_sock = mt_paint.outputs[0]

    a_ao = nodes.new('ShaderNodeAttribute')
    a_ao.name = "X4_MM_AO_Attr"
    a_ao.attribute_name = "ao"
    a_ao.location = (1760, 420)

    m_ao = nodes.new('ShaderNodeMix')
    m_ao.name = "X4_MM_AO_Mix"
    m_ao.data_type = 'RGBA'
    m_ao.blend_type = 'MULTIPLY'
    m_ao.inputs[0].default_value = 1.0 if utils.mat_all_meshes_have_vcol_layer(mat, "ao") else 0.0
    m_ao.location = (1960, 280)
    links.new(curr_color_sock, m_ao.inputs[6])
    links.new(a_ao.outputs['Color'], m_ao.inputs[7])
    final_col_sock = m_ao.outputs[2]

    node_bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    node_bsdf.location = (2420, 120)
    node_out = nodes.new('ShaderNodeOutputMaterial')
    node_out.location = (2720, 120)

    links.new(final_col_sock, node_bsdf.inputs['Base Color'])

    utils.connect_smooth_metal_to_bsdf(
        nodes, links, node_bsdf, smooth_sock, metal_sock, props=props, location=(2140, -120)
    )

    normal_out = _build_bc5_dx_normal_chain(nodes, links, tex_norm, norm_str=norm_str, location=(1400, -560))
    if normal_out is not None and 'Normal' in node_bsdf.inputs:
        links.new(normal_out, node_bsdf.inputs['Normal'])

    if img_diff is not None and (mode_flags["is_alpha"] or eff_blend.upper() == "ALPHA1"):
        links.new(tex_diff.outputs['Alpha'], node_bsdf.inputs['Alpha'])

    links.new(node_bsdf.outputs['BSDF'], node_out.inputs['Surface'])
    return mat

