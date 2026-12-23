import bpy
import struct
import zlib
import os
import math
import xml.etree.ElementTree as ET
from pathlib import Path
from mathutils import Vector, Quaternion
from bpy_extras.io_utils import ImportHelper

TYPE_MAPPING = {
    0: (4, 'f'),
    1: (8, 'ff'),
    2: (12, 'fff'),
    3: (16, 'ffff'),
    4: (4, '4B'),
    5: (4, '4B'),
    6: (4, '2h'),
    7: (8, '4h'),
    15: (4, '2e'),
    16: (8, '4e'),
}

def srgb_to_linear(c):
    if c <= 0.04045:
        return c / 12.92
    else:
        return ((c + 0.055) / 1.055) ** 2.4

def parse_and_build_mesh(filepath, target_obj_name, xml_pos, xml_quat, dest_collection, pivot_pos=None, pivot_quat=None, restore_sharp_edges=True):
    if not os.path.exists(filepath):
        print(f"WARNING: XMF file not found: {os.path.basename(filepath)}")
        return None

    with open(filepath, "rb") as f:
        file_data = f.read()

    header_data = file_data[:64]
    magic, version, big_endian, desc_offset, _, num_buffers, desc_size, num_materials, mat_size, _, prim_type = struct.unpack("<4sBBBBBBBB10sI", header_data[:26])

    if magic[:4] != b"XUMF":
        print(f"  [!] ERROR: Invalid XMF identification in {os.path.basename(filepath)}")
        return None

    buffers = []
    offset = desc_offset
    for b_idx in range(num_buffers):
        buf_desc = file_data[offset:offset+60]
        b_type, b_usage_idx, b_data_offset, b_compressed, _, b_format, b_comp_size, b_num_items, b_item_size, b_num_sections, _, b_num_v_elems = struct.unpack("<IIII4sIIIII16sI", buf_desc)

        v_elems = []
        elem_offset = offset + 60
        for _ in range(16):
            elem_data = file_data[elem_offset:elem_offset+8]
            e_type, e_usage, e_usage_idx, _ = struct.unpack("<IBB2s", elem_data)
            if b_num_v_elems > 0 and e_type != 0xFFFFFFFF and len(v_elems) < b_num_v_elems:
                v_elems.append({'type': e_type, 'usage': e_usage, 'usage_idx': e_usage_idx})
            elem_offset += 8

        if b_num_v_elems == 0 and b_type != 30:
            e_type = b_format
            e_usage_idx = b_usage_idx
            if b_type in [0, 1]: e_usage = 0
            elif b_type in [2, 3]: e_usage = 3
            elif b_type == 4: e_usage = 6
            elif b_type == 8: e_usage = 10
            else: e_usage = 5

            v_elems.append({'type': e_type, 'usage': e_usage, 'usage_idx': e_usage_idx})

        buffers.append({
            'type': b_type, 'usage_idx': b_usage_idx, 'data_offset': b_data_offset,
            'compressed': b_compressed, 'format': b_format, 'comp_size': b_comp_size,
            'num_items': b_num_items, 'item_size': b_item_size, 'v_elems': v_elems
        })
        offset += desc_size

    materials = []
    for _ in range(num_materials):
        mat_data = file_data[offset:offset+136]
        first_idx, num_idxs, mat_name_bytes = struct.unpack("<ii128s", mat_data)
        mat_name = mat_name_bytes.decode('utf-8').split('\x00')[0]
        materials.append({'first_index': first_idx, 'num_indices': num_idxs, 'name': mat_name})
        offset += 136

    base_file_offset = offset

    vertex_buffers = []
    index_buffer = None

    for buf in buffers:
        buf_start = base_file_offset + buf['data_offset']
        buf_end = buf_start + buf['comp_size']
        raw_bytes = file_data[buf_start:buf_end]

        if buf['compressed'] != 0:
            uncompressed_data = zlib.decompress(raw_bytes)
        else:
            uncompressed_data = raw_bytes

        if buf['type'] == 30:
            index_buffer = buf
            index_buffer['data'] = uncompressed_data
        else:
            buf['data'] = uncompressed_data
            vertex_buffers.append(buf)

    if not index_buffer:
        return None

    indices = []
    idx_data = index_buffer['data']
    if index_buffer['item_size'] == 2:
        indices = list(struct.unpack(f"<{index_buffer['num_items']}H", idx_data))
    else:
        indices = list(struct.unpack(f"<{index_buffer['num_items']}I", idx_data))
    faces = [indices[i:i+3] for i in range(0, len(indices), 3)]

    num_vertices = max(vbuf['num_items'] for vbuf in vertex_buffers) if vertex_buffers else 0
    raw_vertices = [None] * num_vertices
    normals_list = [None] * num_vertices
    uv_sets = {}
    raw_color_data = {}

    has_real_normals = False

    for vbuf in vertex_buffers:
        stride = vbuf['item_size']
        v_data = vbuf['data']

        current_offset = 0
        elements_meta = []
        for elem in vbuf['v_elems']:
            size, fmt = TYPE_MAPPING.get(elem['type'], (4, '4B'))
            elements_meta.append({
                'usage': elem['usage'],
                'usage_idx': elem['usage_idx'],
                'offset': current_offset,
                'size': size,
                'fmt': fmt
            })
            current_offset += size

        for i in range(vbuf['num_items']):
            v_start = i * stride
            v_bytes = v_data[v_start:v_start+stride]

            for meta in elements_meta:
                chunk = v_bytes[meta['offset']:meta['offset']+meta['size']]
                if len(chunk) < meta['size']: continue
                val = struct.unpack(f"<{meta['fmt']}", chunk)

                if meta['usage'] == 0:
                    vx, vy, vz = val[0], val[1], val[2]
                    raw_vertices[i] = (vx, vz, vy)

                elif meta['usage'] == 3:
                    nx = (val[2] / 255.0) * 2.0 - 1.0 if 'B' in meta['fmt'] else val[0]
                    ny = (val[1] / 255.0) * 2.0 - 1.0 if 'B' in meta['fmt'] else val[1]
                    nz = (val[0] / 255.0) * 2.0 - 1.0 if 'B' in meta['fmt'] else val[2]
                    normals_list[i] = (nx, nz, ny)
                    has_real_normals = True

                elif meta['usage'] == 5:
                    u_idx = meta['usage_idx']
                    if u_idx not in uv_sets: uv_sets[u_idx] = [None] * num_vertices
                    uv_sets[u_idx][i] = (val[0], 1.0 - val[1])

                elif meta['usage'] == 10:
                    c_idx = meta['usage_idx']
                    if c_idx not in raw_color_data: raw_color_data[c_idx] = [None] * num_vertices

                    if 'B' in meta['fmt']:
                        r_raw, g_raw, b_raw, a_raw = val[2]/255.0, val[1]/255.0, val[0]/255.0, val[3]/255.0
                    else:
                        r_raw = val[0] if len(val) >= 1 else 1.0
                        g_raw = val[1] if len(val) >= 2 else 1.0
                        b_raw = val[2] if len(val) >= 3 else 1.0
                        a_raw = val[3] if len(val) >= 4 else 1.0

                    raw_color_data[c_idx][i] = (r_raw, g_raw, b_raw, a_raw)

    for i in range(num_vertices):
        if raw_vertices[i] is None: raw_vertices[i] = (0.0, 0.0, 0.0)
        if normals_list[i] is None: normals_list[i] = (0.0, 0.0, 1.0)

    if not isinstance(xml_pos, Vector): xml_pos = Vector(xml_pos)
    if not isinstance(xml_quat, Quaternion): xml_quat = Quaternion(xml_quat)

    if pivot_pos is not None and pivot_quat is not None and (pivot_pos.length > 0 or pivot_quat.angle > 0):
        p_pos = -pivot_pos
        p_quat = pivot_quat.inverted()

        inv_p_quat = p_quat.inverted()
        for i in range(num_vertices):
            v = Vector(raw_vertices[i])
            v = inv_p_quat @ (v - p_pos)
            raw_vertices[i] = (v.x, v.y, v.z)

            n = Vector(normals_list[i])
            n = inv_p_quat @ n
            normals_list[i] = (n.x, n.y, n.z)

        final_pos = xml_pos + (xml_quat @ p_pos)
        final_quat = xml_quat @ p_quat
    else:
        final_pos = xml_pos
        final_quat = xml_quat

    norm_keys = []
    for n_raw in normals_list:
        nx, ny, nz = n_raw
        n_len = math.sqrt(nx * nx + ny * ny + nz * nz)
        if n_len > 1e-12:
            nx, ny, nz = nx / n_len, ny / n_len, nz / n_len
        else:
            nx, ny, nz = 0.0, 0.0, 1.0
        norm_keys.append((round(nx, 6), round(ny, 6), round(nz, 6)))

    if restore_sharp_edges:
        unique_vertices = []
        pos_cells = {}
        pos_norm_cells = {}
        pos_keys = []

        for i in range(num_vertices):
            pos = raw_vertices[i]
            pk = (round(pos[0], 7), round(pos[1], 7), round(pos[2], 7))
            pos_keys.append(pk)
            if pk not in pos_cells:
                pos_cells[pk] = len(unique_vertices)
                unique_vertices.append(pos)

        new_faces = []
        face_mapping = []
        used_face_vsets = set()
        used_half_edges = set()

        for f_idx, face in enumerate(faces):
            if not all(idx < num_vertices for idx in face):
                continue
            c_face = [pos_cells[pos_keys[idx]] for idx in face]
            if len(set(c_face)) < 3:
                exact_pts = [raw_vertices[idx] for idx in face]
                if len(set(exact_pts)) < 3:
                    continue
                c_face = []
                for idx in face:
                    c_face.append(len(unique_vertices))
                    unique_vertices.append(raw_vertices[idx])

            fset = frozenset(c_face)
            he0 = (c_face[0], c_face[1])
            he1 = (c_face[1], c_face[2])
            he2 = (c_face[2], c_face[0])

            if fset in used_face_vsets or he0 in used_half_edges or he1 in used_half_edges or he2 in used_half_edges:
                alt_face = []
                for idx in face:
                    pn_key = (pos_keys[idx], norm_keys[idx])
                    if pn_key not in pos_norm_cells:
                        pos_norm_cells[pn_key] = len(unique_vertices)
                        unique_vertices.append(raw_vertices[idx])
                    alt_face.append(pos_norm_cells[pn_key])
                if len(set(alt_face)) < 3:
                    continue
                fset = frozenset(alt_face)
                ahe0 = (alt_face[0], alt_face[1])
                ahe1 = (alt_face[1], alt_face[2])
                ahe2 = (alt_face[2], alt_face[0])
                if fset in used_face_vsets or ahe0 in used_half_edges or ahe1 in used_half_edges or ahe2 in used_half_edges:
                    alt_face = []
                    for idx in face:
                        alt_face.append(len(unique_vertices))
                        unique_vertices.append(raw_vertices[idx])
                    fset = frozenset(alt_face)
                    ahe0 = (alt_face[0], alt_face[1])
                    ahe1 = (alt_face[1], alt_face[2])
                    ahe2 = (alt_face[2], alt_face[0])
                c_face = alt_face
                he0, he1, he2 = ahe0, ahe1, ahe2

            used_face_vsets.add(fset)
            used_half_edges.add(he0)
            used_half_edges.add(he1)
            used_half_edges.add(he2)
            new_faces.append([c_face[0], c_face[1], c_face[2]])
            face_mapping.append(f_idx)
    else:
        unique_vertices = []
        vertex_map = {}
        vertex_map_cells = {}

        for i in range(num_vertices):
            pos = raw_vertices[i]
            norm = normals_list[i]

            cell_key = (
                round(pos[0], 7), round(pos[1], 7), round(pos[2], 7),
                round(norm[0], 6), round(norm[1], 6), round(norm[2], 6)
            )

            if cell_key not in vertex_map_cells:
                unique_vertices.append(pos)
                new_idx = len(unique_vertices) - 1
                vertex_map[i] = new_idx
                vertex_map_cells[cell_key] = new_idx
            else:
                vertex_map[i] = vertex_map_cells[cell_key]

        new_faces = []
        face_mapping = []
        for f_idx, face in enumerate(faces):
            if all(idx < num_vertices for idx in face):
                new_face = [vertex_map[idx] for idx in face]
                if len(set(new_face)) == 3:
                    new_faces.append([new_face[0], new_face[1], new_face[2]])
                    face_mapping.append(f_idx)

    has_idcode_material = False
    has_p1_global = False
    has_p2_global = False
    has_multimat_global = False

    face_to_mat_info = {}
    for f_idx in range(len(faces)):
        face_to_mat_info[f_idx] = {'name': '', 'is_p1': False, 'is_multimat': False}

    for mat_info in materials:
        mat_name_lower = mat_info['name'].lower()
        if "p2paint.pnt_p2_tailnumber_01" in mat_name_lower or "p1paint.paint_idcode" in mat_name_lower:
            has_idcode_material = True
        is_p1 = any(x in mat_name_lower for x in ["_p1_", "p1.", "p1paint", "arcp1", "p1generic"])
        if is_p1:
            has_p1_global = True
        else:
            has_p2_global = True
        is_mm = "multimat" in mat_name_lower
        if is_mm:
            has_multimat_global = True

        start_face = mat_info['first_index'] // 3
        num_faces = mat_info['num_indices'] // 3
        for f_idx in range(start_face, start_face + num_faces):
            face_to_mat_info[f_idx] = {'name': mat_info['name'], 'is_p1': is_p1, 'is_multimat': is_mm}

    layers_to_create = ["col"]
    if has_idcode_material: layers_to_create.append("idcode")
    if 1 in raw_color_data:
        layers_to_create.append("paintmodmask")
        if has_p2_global or has_multimat_global:
            layers_to_create.append("ao")
        layers_to_create.append("dirt")
    elif has_multimat_global:
        layers_to_create.append("ao")
    if has_multimat_global:
        layers_to_create.extend(["multimatsmooth", "multimatmetal", "multimatid"])

    mesh_data = bpy.data.meshes.new(f"{target_obj_name}")
    mesh_obj = bpy.data.objects.new(target_obj_name, mesh_data)
    dest_collection.objects.link(mesh_obj)

    mesh_data.from_pydata(unique_vertices, [], new_faces)
    mesh_data.update()

    for poly in mesh_data.polygons:
        poly.use_smooth = True

    mesh_obj.location = final_pos
    mesh_obj.rotation_mode = 'QUATERNION'
    mesh_obj.rotation_quaternion = final_quat
    mesh_obj.rotation_mode = 'XYZ'

    loop_to_orig = (0, 1, 2)

    for u_idx, uv_list in uv_sets.items():
        uv_layer = mesh_data.uv_layers.new(name=f"uv{u_idx + 1}")
        for poly_idx, poly in enumerate(mesh_data.polygons):
            orig_f_idx = face_mapping[poly_idx]
            orig_face = faces[orig_f_idx]
            for loop_pos, l_idx in enumerate(poly.loop_indices):
                orig_v_idx = orig_face[loop_to_orig[loop_pos]]
                if orig_v_idx < len(uv_list) and uv_list[orig_v_idx] is not None:
                    uv_layer.data[l_idx].uv = uv_list[orig_v_idx]

    for layer_name in layers_to_create:
        col_layer = mesh_data.color_attributes.new(name=layer_name, type='BYTE_COLOR', domain='CORNER')

        for poly_idx, poly in enumerate(mesh_data.polygons):
            orig_f_idx = face_mapping[poly_idx]
            face_info = face_to_mat_info.get(orig_f_idx, {'name': '', 'is_p1': False, 'is_multimat': False})
            orig_face = faces[orig_f_idx]

            for loop_pos, l_idx in enumerate(poly.loop_indices):
                v_idx = orig_face[loop_to_orig[loop_pos]]
                final_color = (1.0, 1.0, 1.0, 1.0)

                if layer_name == "col":
                    if 0 in raw_color_data and v_idx < len(raw_color_data[0]) and raw_color_data[0][v_idx] is not None:
                        r, g, b, a = raw_color_data[0][v_idx]
                        if face_info['is_p1']: final_color = (srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b), 1.0)
                        else: final_color = (srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b), a)

                elif layer_name == "idcode":
                    if 0 in raw_color_data and v_idx < len(raw_color_data[0]) and raw_color_data[0][v_idx] is not None:
                        _, _, _, a = raw_color_data[0][v_idx]
                        val_lin = srgb_to_linear(a)
                        final_color = (val_lin, val_lin, val_lin, 1.0)

                elif layer_name == "paintmodmask":
                    is_p1_mm = face_info['is_p1'] and face_info['is_multimat']
                    if not is_p1_mm and 1 in raw_color_data and v_idx < len(raw_color_data[1]) and raw_color_data[1][v_idx] is not None:
                        r, _, _, _ = raw_color_data[1][v_idx]
                        final_color = (srgb_to_linear(r), 0.0, 0.0, 1.0)
                    else: final_color = (0.0, 0.0, 0.0, 1.0)

                elif layer_name == "ao":
                    if not face_info['is_p1'] and 1 in raw_color_data and v_idx < len(raw_color_data[1]) and raw_color_data[1][v_idx] is not None:
                        _, g, _, _ = raw_color_data[1][v_idx]
                        g_lin = srgb_to_linear(g)
                        final_color = (g_lin, g_lin, g_lin, 1.0)
                    else: final_color = (1.0, 1.0, 1.0, 1.0)

                elif layer_name == "dirt":
                    if face_info['is_p1']:
                        if 1 in raw_color_data and v_idx < len(raw_color_data[1]) and raw_color_data[1][v_idx] is not None and not face_info['is_multimat']:
                            _, _, b, _ = raw_color_data[1][v_idx]
                            final_color = (srgb_to_linear(b), srgb_to_linear(b), srgb_to_linear(b), 1.0)
                        else: final_color = (0.0, 0.0, 0.0, 1.0)
                    else:
                        if 1 in raw_color_data and v_idx < len(raw_color_data[1]) and raw_color_data[1][v_idx] is not None:
                            _, _, _, a = raw_color_data[1][v_idx]
                            dirt_lin = srgb_to_linear(a)
                            final_color = (dirt_lin, dirt_lin, dirt_lin, 1.0)
                        else: final_color = (0.0, 0.0, 0.0, 1.0)

                elif layer_name in ["multimatsmooth", "multimatmetal", "multimatid"]:
                    if face_info['is_multimat']:
                        src_buf = 1 if face_info['is_p1'] else 2
                        if src_buf in raw_color_data and v_idx < len(raw_color_data[src_buf]) and raw_color_data[src_buf][v_idx] is not None:
                            r, g, b, _ = raw_color_data[src_buf][v_idx]
                            if layer_name == "multimatsmooth":   val = srgb_to_linear(r)
                            elif layer_name == "multimatmetal": val = srgb_to_linear(g)
                            elif layer_name == "multimatid":    val = srgb_to_linear(b)
                            final_color = (val, val, val, 1.0)
                        else: final_color = (0.0, 0.0, 0.0, 1.0)
                    else: final_color = (0.0, 0.0, 0.0, 1.0)

                col_layer.data[l_idx].color = final_color

    if has_real_normals and normals_list:
        custom_loop_normals = []
        loop_norm_keys = []
        for poly_idx, poly in enumerate(mesh_data.polygons):
            orig_f_idx = face_mapping[poly_idx]
            orig_face = faces[orig_f_idx]
            for loop_pos in range(3):
                orig_v_idx = orig_face[loop_to_orig[loop_pos]]
                if orig_v_idx < len(normals_list) and normals_list[orig_v_idx] is not None:
                    n = Vector(normals_list[orig_v_idx])
                    if n.length > 0.0: n.normalize()
                    custom_loop_normals.append(n)
                    loop_norm_keys.append(norm_keys[orig_v_idx])
                else:
                    custom_loop_normals.append(Vector((0.0, 0.0, 1.0)))
                    loop_norm_keys.append((0.0, 0.0, 1.0))
        if restore_sharp_edges and len(mesh_data.edges) > 0:
            edge_first = {}
            edge_sharp = [False] * len(mesh_data.edges)
            for poly in mesh_data.polygons:
                l_start = poly.loop_start
                for k in range(3):
                    la = l_start + k
                    lb = l_start + ((k + 1) % 3)
                    e_idx = mesh_data.loops[la].edge_index
                    va = mesh_data.loops[la].vertex_index
                    nka = loop_norm_keys[la]
                    nkb = loop_norm_keys[lb]
                    if e_idx not in edge_first:
                        edge_first[e_idx] = (va, nka, nkb)
                    else:
                        va0, nka0, nkb0 = edge_first[e_idx]
                        if va == va0:
                            ca, cb = nka0, nkb0
                        else:
                            ca, cb = nkb0, nka0
                        if nka != ca and nkb != cb:
                            edge_sharp[e_idx] = True
            mesh_data.edges.foreach_set("use_edge_sharp", edge_sharp)
        try:
            mesh_data.use_auto_smooth = True
        except AttributeError:
            pass
        mesh_data.normals_split_custom_set(custom_loop_normals)
    else:
        try:
            mesh_data.use_auto_smooth = True
            mesh_data.auto_smooth_angle = math.radians(30.0)
        except AttributeError:
            old_active = bpy.context.view_layer.objects.active
            bpy.context.view_layer.objects.active = mesh_obj
            try:
                bpy.ops.object.modifier_add_node_group(
                    asset_library_type='ESSENTIALS',
                    asset_identifier='geometry_nodes_smooth_by_angle'
                )
            except Exception:
                pass
            bpy.context.view_layer.objects.active = old_active

    orig_to_new_face_map = {orig_idx: new_idx for new_idx, orig_idx in enumerate(face_mapping)}
    for mat_info in materials:
        mat_name = mat_info['name']
        b_mat = bpy.data.materials.get(mat_name) or bpy.data.materials.new(name=mat_name)
        mesh_data.materials.append(b_mat)
        mat_slot_idx = len(mesh_data.materials) - 1
        start_face = mat_info['first_index'] // 3
        num_faces = mat_info['num_indices'] // 3
        for f_idx in range(start_face, start_face + num_faces):
            if f_idx in orig_to_new_face_map:
                mesh_data.polygons[orig_to_new_face_map[f_idx]].material_index = mat_slot_idx

    print(f"Importing object {target_obj_name}: ({num_vertices} vertices, {len(new_faces)} faces)")

class IMPORT_OT_x4_geometry(bpy.types.Operator, ImportHelper):
    bl_idname = "import_scene.x4_geometry"
    bl_label = "Import X4 Geometry"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    filename_ext = ".xml"
    filter_glob: bpy.props.StringProperty(default="*.xml", options={'HIDDEN'})

    def execute(self, context):
        restore_sharp_val = getattr(context.scene, "x4_restore_sharp_edges", True)
        import_lods_val = getattr(context.scene, "x4_import_lods", False)
        import_refs_val = getattr(context.scene, "x4_import_refs", True)
        import_xmf_collision_val = getattr(context.scene, "x4_import_xmf_collision", False)
        xml_path = Path(self.filepath)

        try:
            tree = ET.parse(self.filepath)
            root = tree.getroot()

            component = root.find("component")
            if component is None:
                self.report({'ERROR'}, "XML: No <component> tag found!")
                return {'CANCELLED'}
            component_name = component.get("name")

            source_node = component.find("source")
            if source_node is None:
                self.report({'ERROR'}, "XML: <source> element missing!")
                return {'CANCELLED'}
            source_geom_path = source_node.get("geometry")
            from . import x4_mod_paths
            root_p = getattr(context.scene, "x4_current_root_path", "")
            xmf_data_dir = x4_mod_paths.resolve_geometry_dir(
                source_geom_path,
                xml_filepath=self.filepath,
                root_path=root_p,
                context=context,
            )

            print(f"Importing: {component_name}")
            print(f"Source Directory: {xmf_data_dir}")

            connections_node = component.find("connections")
            if connections_node is None:
                return {'FINISHED'}

            mesh_col = bpy.data.collections.get("Mesh") or bpy.data.collections.new("Mesh")
            if mesh_col.name not in context.scene.collection.children:
                context.scene.collection.children.link(mesh_col)

            manifest = []
            for conn in connections_node.findall("connection"):
                parts_node = conn.find("parts")
                if parts_node is None:
                    continue

                offset_node = conn.find("offset")
                pos_v = Vector((0.0, 0.0, 0.0))
                quat_v = Quaternion((1.0, 0.0, 0.0, 0.0))

                if offset_node is not None:
                    p_node = offset_node.find("position")
                    if p_node is not None:
                        pos_v = Vector((float(p_node.get("x", 0.0)), float(p_node.get("z", 0.0)), float(p_node.get("y", 0.0))))
                    q_node = offset_node.find("quaternion")
                    if q_node is not None:
                        quat_v = Quaternion((
                            float(q_node.get("qw", 1.0)),
                            -float(q_node.get("qx", 0.0)),
                            -float(q_node.get("qz", 0.0)),
                            -float(q_node.get("qy", 0.0))
                        ))

                for part in parts_node.findall("part"):
                    part_name = part.get("name")
                    wreck_name = part.get("wreck")
                    ref_attr = part.get("ref")

                    pivot_node = part.find("pivot/offset")
                    p_pos_v = Vector((0.0, 0.0, 0.0))
                    p_quat_v = Quaternion((1.0, 0.0, 0.0, 0.0))

                    if pivot_node is not None:
                        p_pos = pivot_node.find("position")
                        if p_pos is not None:
                            p_pos_v = Vector((float(p_pos.get("x", 0.0)), float(p_pos.get("z", 0.0)), float(p_pos.get("y", 0.0))))
                        p_quat = pivot_node.find("quaternion")
                        if p_quat is not None:
                            p_quat_v = Quaternion((
                                float(p_quat.get("qw", 1.0)),
                                -float(p_quat.get("qx", 0.0)),
                                -float(p_quat.get("qz", 0.0)),
                                -float(p_quat.get("qy", 0.0))
                            ))

                    lod_indices = []
                    lods_node = part.find("lods")
                    if lods_node is not None:
                        for lod in lods_node.findall("lod"):
                            lod_indices.append(int(lod.get("index", 0)))
                    else:
                        lod_indices = [0]

                    manifest.append({
                        "part_name": part_name,
                        "wreck_name": wreck_name,
                        "lods": lod_indices,
                        "position": pos_v,
                        "quaternion": quat_v,
                        "pivot_pos": p_pos_v,
                        "pivot_quat": p_quat_v,
                        "ref": ref_attr
                    })

            for item in manifest:
                ref_attr = item.get("ref")

                if import_refs_val and ref_attr and "." in ref_attr:
                    continue

                for lod_idx in item["lods"]:
                    if lod_idx > 0 and not import_lods_val:
                        continue

                    xmf_filename = f"{item['part_name']}-lod{lod_idx}.xmf"
                    full_xmf_path = os.path.join(xmf_data_dir, xmf_filename)

                    if os.path.exists(full_xmf_path):
                        blender_name = item['part_name'] if lod_idx == 0 else f"{item['part_name']}.LOD{lod_idx}"
                        parse_and_build_mesh(
                            full_xmf_path, blender_name, item["position"], item["quaternion"], mesh_col,
                            item["pivot_pos"], item["pivot_quat"], restore_sharp_val
                        )

                if item["wreck_name"]:
                    wreck_filename = f"{item['wreck_name']}-lod0.xmf"
                    full_wreck_path = os.path.join(xmf_data_dir, wreck_filename)

                    if os.path.exists(full_wreck_path):
                        blender_wreck_name = f"{item['part_name']}.wreck"
                        parse_and_build_mesh(
                            full_wreck_path, blender_wreck_name, item["position"], item["quaternion"], mesh_col,
                            item["pivot_pos"], item["pivot_quat"], restore_sharp_val
                        )

                if import_xmf_collision_val:
                    collision_filename = f"{item['part_name']}-collision.xmf"
                    full_collision_path = os.path.join(xmf_data_dir, collision_filename)

                    if os.path.exists(full_collision_path):
                        collisions_col = bpy.data.collections.get("Collisions") or bpy.data.collections.new("Collisions")
                        if collisions_col.name not in context.scene.collection.children:
                            context.scene.collection.children.link(collisions_col)

                        blender_col_name = f"{item['part_name']}.col"
                        print(f"INFO: Auto-importing classic XMF collision: {collision_filename}")

                        parse_and_build_mesh(
                            full_collision_path, blender_col_name, item["position"], item["quaternion"], collisions_col,
                            item["pivot_pos"], item["pivot_quat"], restore_sharp_val
                        )

        except Exception as e:
            self.report({'ERROR'}, f"Native Geometry Import failed: {e}")
            return {'CANCELLED'}

        return {'FINISHED'}

def register():
    bpy.utils.register_class(IMPORT_OT_x4_geometry)

def unregister():
    bpy.utils.unregister_class(IMPORT_OT_x4_geometry)
