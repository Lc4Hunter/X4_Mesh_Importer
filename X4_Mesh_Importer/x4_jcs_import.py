bl_info = {
    "name": "X4 JCS Collision Importer",
    "author": "z1p + Claude",
}

import os
import struct
import bpy
import bmesh
import re
from bpy_extras.io_utils import ImportHelper
from bpy.props import StringProperty, BoolProperty, CollectionProperty
from bpy.types import Operator


class Reader:
    def __init__(self, data, off=0):
        self.d = data
        self.o = off

    def u8(self):
        v = self.d[self.o]; self.o += 1; return v

    def u16(self):
        v = struct.unpack_from('<H', self.d, self.o)[0]; self.o += 2; return v

    def u32(self):
        v = struct.unpack_from('<I', self.d, self.o)[0]; self.o += 4; return v

    def u64(self):
        v = struct.unpack_from('<Q', self.d, self.o)[0]; self.o += 8; return v

    def f32(self):
        v = struct.unpack_from('<f', self.d, self.o)[0]; self.o += 4; return v

    def vec3(self):
        v = struct.unpack_from('<3f', self.d, self.o); self.o += 12; return v

    def bytes(self, n):
        v = self.d[self.o:self.o + n]; self.o += n; return v


def half_to_float(h):
    sign = (h >> 15) & 0x1
    exp = (h >> 10) & 0x1F
    mant = h & 0x3FF
    if exp == 0:
        val = 0.0 if mant == 0 else mant * (2.0 ** -24)
    elif exp == 31:
        val = float('inf') if mant == 0 else float('nan')
    else:
        val = (1 + mant / 1024.0) * (2.0 ** (exp - 15))
    return -val if sign else val


SHAPE_SUBTYPE_NAMES = {
    0: 'Sphere', 1: 'Box', 2: 'Triangle', 3: 'Capsule', 4: 'TaperedCapsule',
    5: 'Cylinder', 6: 'ConvexHull', 7: 'StaticCompound', 8: 'MutableCompound',
    9: 'RotatedTranslated', 10: 'Scaled', 11: 'OffsetCenterOfMass',
    12: 'Mesh', 13: 'HeightField', 14: 'SoftBody',
}


def parse_shape_header(r):
    subtype = r.u8()
    userdata = r.u64()
    return subtype, userdata


TRIANGLE_COUNT_SHIFT = 28
TRIANGLE_COUNT_MASK = 0xF
OFFSET_MASK = (1 << 28) - 1
OFFSET_NON_SIGNIFICANT_BITS = 2


def parse_node_header(buf):
    r = Reader(buf, 0)
    root_min = r.vec3()
    root_max = r.vec3()
    root_properties = r.u32()
    block_id_bits = r.u8()
    r.bytes(3)
    return {'root_min': root_min, 'root_max': root_max,
            'root_properties': root_properties, 'block_id_bits': block_id_bits}, r.o


def parse_node(buf, node_offset):
    r = Reader(buf, node_offset)
    minx = [r.u16() for _ in range(4)]
    miny = [r.u16() for _ in range(4)]
    minz = [r.u16() for _ in range(4)]
    maxx = [r.u16() for _ in range(4)]
    maxy = [r.u16() for _ in range(4)]
    maxz = [r.u16() for _ in range(4)]
    props = [r.u32() for _ in range(4)]
    return [{'properties': props[i]} for i in range(4)]


def walk_tree(buf, root_properties):
    leaves = []
    stack = [root_properties]
    while stack:
        node_properties = stack.pop()
        tri_count = node_properties >> TRIANGLE_COUNT_SHIFT
        if tri_count == 0:
            node_offset = node_properties << OFFSET_NON_SIGNIFICANT_BITS
            for c in parse_node(buf, node_offset):
                stack.append(c['properties'])
        elif tri_count != TRIANGLE_COUNT_MASK:
            triangle_block_id = node_properties & OFFSET_MASK
            leaves.append((triangle_block_id, tri_count))
    return leaves


COMPONENT_BITS = 21
COMPONENT_MASK = (1 << COMPONENT_BITS) - 1
COMPONENT_Y1_SHIFT = COMPONENT_BITS
COMPONENT_Y1_BITS = 32 - COMPONENT_BITS
COMPONENT_Y2_SHIFT = COMPONENT_BITS
OFFSET_TO_VERTICES_BITS = 29
OFFSET_TO_VERTICES_MASK = (1 << OFFSET_TO_VERTICES_BITS) - 1
TRI_OFFSET_NON_SIG_BITS = 2


def decode_vertex(vxy, vzy, offset, scale):
    xc = vxy & COMPONENT_MASK
    yc = (vxy >> COMPONENT_Y1_SHIFT) | ((vzy >> COMPONENT_Y2_SHIFT) << COMPONENT_Y1_BITS)
    zc = vzy & COMPONENT_MASK
    return (offset[0] + scale[0] * xc, offset[1] + scale[1] * yc, offset[2] + scale[2] * zc)


def get_triangles_for_leaf(buf, triangle_block_id, tri_count):
    header_off = triangle_block_id << OFFSET_NON_SIGNIFICANT_BITS
    flags = struct.unpack_from('<I', buf, header_off)[0]
    vert_rel_off = (flags & OFFSET_TO_VERTICES_MASK) << TRI_OFFSET_NON_SIG_BITS
    vertex_data_off = header_off + vert_rel_off
    triangle_block_off = header_off + 4

    num_blocks = (tri_count + 3) // 4
    triangles = []
    for b in range(num_blocks):
        block_off = triangle_block_off + b * 16
        idx = [[buf[block_off + v * 4 + t] for t in range(4)] for v in range(3)]
        flagsb = [buf[block_off + 12 + t] for t in range(4)]
        for t in range(4):
            global_tri = b * 4 + t
            if global_tri >= tri_count:
                break
            triangles.append((idx[0][t], idx[1][t], idx[2][t], flagsb[t]))
    return triangles, vertex_data_off


def decode_mesh_tree(buf):
    header, header_size = parse_node_header(buf)
    r = Reader(buf, header_size)
    tri_offset = r.vec3()
    tri_scale = r.vec3()

    leaves = walk_tree(buf, header['root_properties'])

    all_triangles = []
    for triangle_block_id, tri_count in leaves:
        tris, vertex_data_off = get_triangles_for_leaf(buf, triangle_block_id, tri_count)
        for (i0, i1, i2, flag) in tris:
            def vert(idx):
                voff = vertex_data_off + idx * 8
                vxy, vzy = struct.unpack_from('<2I', buf, voff)
                return decode_vertex(vxy, vzy, tri_offset, tri_scale)
            all_triangles.append((vert(i0), vert(i1), vert(i2), flag))
    return header, all_triangles


def decode_convex_hull(r):
    center_of_mass = r.vec3()
    r.o += 64
    bounds_min = r.vec3()
    bounds_max = r.vec3()

    num_points = r.u32()
    points = []
    for _ in range(num_points):
        pos = r.vec3()
        r.o += 4
        r.o += 4
        r.o += 12
        points.append(pos)

    num_faces_arr = r.u32()
    faces = []
    for _ in range(num_faces_arr):
        first_vertex = r.u16()
        num_vertices = r.u16()
        faces.append((first_vertex, num_vertices))

    num_planes = r.u32()
    r.o += num_planes * 16

    num_vertex_idx = r.u32()
    vertex_idx = list(r.bytes(num_vertex_idx))

    convex_radius = r.f32()
    volume = r.f32()
    inner_radius = r.f32()

    return {
        'center_of_mass': center_of_mass,
        'bounds_min': bounds_min, 'bounds_max': bounds_max,
        'points': points, 'faces': faces, 'vertex_idx': vertex_idx,
        'convex_radius': convex_radius, 'volume': volume, 'inner_radius': inner_radius,
    }


def quat_from_compressed_float3(xyz):
    x, y, z = xyz
    len_sq = x * x + y * y + z * z
    w = (max(1.0 - len_sq, 0.0)) ** 0.5
    return (x, y, z, w)


def decode_compound_header(r):
    center_of_mass = r.vec3()
    bounds_min = r.vec3()
    bounds_max = r.vec3()
    inner_radius = r.f32()

    num_sub_shapes = r.u32()
    sub_shapes = []
    for _ in range(num_sub_shapes):
        user_data = r.u32()
        position_com = r.vec3()
        rotation_xyz = r.vec3()
        sub_shapes.append({
            'user_data': user_data,
            'position_com': position_com,
            'rotation_quat': quat_from_compressed_float3(rotation_xyz),
        })

    return {
        'center_of_mass': center_of_mass,
        'bounds_min': bounds_min, 'bounds_max': bounds_max,
        'inner_radius': inner_radius,
        'sub_shapes': sub_shapes,
    }


def skip_static_compound_nodes(r):
    num_nodes = r.u32()
    r.bytes(num_nodes * 64)


def load_shape(r, shape_map):
    shape_id = r.u32()
    if shape_id == 0xFFFFFFFF:
        return None
    if shape_id < len(shape_map):
        return shape_map[shape_id]

    subtype, userdata = parse_shape_header(r)
    subtype_name = SHAPE_SUBTYPE_NAMES.get(subtype, f'Unknown({subtype})')
    shape = {'subtype': subtype_name, 'userdata': userdata}

    if subtype_name == 'Mesh':
        tree_len = r.u32()
        tree_buf = r.bytes(tree_len)
        header, triangles = decode_mesh_tree(tree_buf)
        shape.update({'triangles': triangles, 'header': header})

    elif subtype_name == 'ConvexHull':
        density = r.f32()
        shape['density'] = density
        shape.update(decode_convex_hull(r))

    elif subtype_name == 'StaticCompound':
        shape.update(decode_compound_header(r))
        skip_static_compound_nodes(r)

    else:
        raise NotImplementedError()

    shape_map.append(shape)

    num_children = r.u32()
    children = [load_shape(r, shape_map) for _ in range(num_children)]
    if subtype_name == 'StaticCompound':
        for sub, child in zip(shape['sub_shapes'], children):
            sub['shape'] = child
    elif num_children:
        raise AssertionError()

    num_materials = r.u32()
    for _ in range(num_materials):
        material_id = r.u32()
        if material_id != 0xFFFFFFFF:
            raise NotImplementedError()

    return shape


def load_jcs(path, legacy=False):
    with open(path, 'rb') as f:
        data = f.read()
    r = Reader(data)
    shape_map = []
    loader = load_shape_legacy if legacy else load_shape
    return loader(r, shape_map)


def decode_convex_hull_legacy(r):
    center_of_mass = r.vec3()
    r.o += 64
    bounds_min = r.vec3()
    bounds_max = r.vec3()

    num_points = r.u32()
    r.u32()
    points = []
    for _ in range(num_points):
        pos = r.vec3()
        r.o += 4
        r.o += 4
        r.o += 12
        points.append(pos)

    num_faces_arr = r.u32()
    r.u32()
    faces = []
    for _ in range(num_faces_arr):
        first_vertex = r.u16()
        num_vertices = r.u16()
        faces.append((first_vertex, num_vertices))

    num_planes = r.u32()
    r.u32()
    r.o += num_planes * 16

    num_vertex_idx = r.u32()
    r.u32()
    vertex_idx = list(r.bytes(num_vertex_idx))

    convex_radius = r.f32()
    volume = r.f32()
    inner_radius = r.f32()

    return {
        'center_of_mass': center_of_mass,
        'bounds_min': bounds_min, 'bounds_max': bounds_max,
        'points': points, 'faces': faces, 'vertex_idx': vertex_idx,
        'convex_radius': convex_radius, 'volume': volume, 'inner_radius': inner_radius,
    }


def decode_compound_header_legacy(r):
    center_of_mass = r.vec3()
    bounds_min = r.vec3()
    bounds_max = r.vec3()
    inner_radius = r.f32()

    num_sub_shapes = r.u32()
    r.u32()
    sub_shapes = []
    for _ in range(num_sub_shapes):
        user_data = r.u32()
        position_com = r.vec3()
        rotation_xyz = r.vec3()
        sub_shapes.append({
            'user_data': user_data,
            'position_com': position_com,
            'rotation_quat': quat_from_compressed_float3(rotation_xyz),
        })

    return {
        'center_of_mass': center_of_mass,
        'bounds_min': bounds_min, 'bounds_max': bounds_max,
        'inner_radius': inner_radius,
        'sub_shapes': sub_shapes,
    }


def skip_static_compound_nodes_legacy(r):
    num_nodes = r.u32()
    r.u32()
    r.bytes(num_nodes * 64)


def load_shape_legacy(r, shape_map):
    shape_id = r.u32()
    if shape_id == 0xFFFFFFFF:
        return None
    if shape_id < len(shape_map):
        return shape_map[shape_id]

    subtype, userdata = parse_shape_header(r)
    subtype_name = SHAPE_SUBTYPE_NAMES.get(subtype, f'Unknown({subtype})')
    shape = {'subtype': subtype_name, 'userdata': userdata}

    if subtype_name == 'Mesh':
        tree_len = r.u32()
        tree_buf = r.bytes(tree_len)
        header, triangles = decode_mesh_tree(tree_buf)
        shape.update({'triangles': triangles, 'header': header})

    elif subtype_name == 'ConvexHull':
        density = r.f32()
        shape['density'] = density
        shape.update(decode_convex_hull_legacy(r))

    elif subtype_name == 'StaticCompound':
        shape.update(decode_compound_header_legacy(r))
        skip_static_compound_nodes_legacy(r)

    else:
        raise NotImplementedError()

    shape_map.append(shape)

    num_children = r.u32()
    r.u32()
    children = [load_shape_legacy(r, shape_map) for _ in range(num_children)]
    if subtype_name == 'StaticCompound':
        for sub, child in zip(shape['sub_shapes'], children):
            sub['shape'] = child
    elif num_children:
        raise AssertionError()

    num_materials = r.u32()
    r.u32()
    for _ in range(num_materials):
        material_id = r.u32()
        if material_id != 0xFFFFFFFF:
            raise NotImplementedError()

    return shape


def jcs_to_blender_coord(p):
    x, y, z = p
    return (x, z, y)


def rotate_point_by_quat(p, q):
    px, py, pz = p
    qx, qy, qz, qw = q
    cx1 = qy * pz - qz * py
    cy1 = qz * px - qx * pz
    cz1 = qx * py - qy * px
    ax = cx1 + qw * px
    ay = cy1 + qw * py
    az = cz1 + qw * pz
    cx2 = qy * az - qz * ay
    cy2 = qz * ax - qx * az
    cz2 = qx * ay - qy * ax
    return (px + 2 * cx2, py + 2 * cy2, pz + 2 * cz2)


def apply_pretransform(p, pretransform):
    if pretransform is None:
        return p
    position, quat = pretransform
    rp = rotate_point_by_quat(p, quat)
    return (rp[0] + position[0], rp[1] + position[1], rp[2] + position[2])


def build_mesh_shape_object(name, triangles, weld=True, pretransform=None):
    bm = bmesh.new()
    vert_lookup = {}

    def get_or_add_vert(p):
        bp = jcs_to_blender_coord(apply_pretransform(p, pretransform))
        if weld:
            key = (round(bp[0], 6), round(bp[1], 6), round(bp[2], 6))
            v = vert_lookup.get(key)
            if v is not None:
                return v
            v = bm.verts.new(bp)
            vert_lookup[key] = v
            return v
        else:
            return bm.verts.new(bp)

    skipped = 0
    for (v0, v1, v2, flag) in triangles:
        bv0 = get_or_add_vert(v0)
        bv1 = get_or_add_vert(v1)
        bv2 = get_or_add_vert(v2)
        try:
            bm.faces.new((bv0, bv1, bv2))
        except ValueError:
            skipped += 1
            continue

    bm.normal_update()
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    return obj, skipped


def build_convex_hull_object(name, hull, pretransform=None):
    bm = bmesh.new()
    bverts = [bm.verts.new(jcs_to_blender_coord(apply_pretransform(p, pretransform))) for p in hull['points']]
    bm.verts.ensure_lookup_table()

    skipped = 0
    vertex_idx = hull['vertex_idx']
    for (first_vertex, num_vertices) in hull['faces']:
        idxs = vertex_idx[first_vertex: first_vertex + num_vertices]
        face_verts = [bverts[i] for i in idxs]
        try:
            bm.faces.new((face_verts))
        except ValueError:
            skipped += 1
            continue

    bm.normal_update()
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    return obj, skipped


class IMPORT_OT_x4_jcs(Operator, ImportHelper):
    bl_idname = "import_scene.x4_jcs"
    bl_label = "Import X4 Collision (.jcs)"
    bl_description = "Import an X4: Foundations Jolt .jcs collision shape"
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".jcs"
    filter_glob: StringProperty(default="*.xml;*.jcs", options={'HIDDEN'})
    files: CollectionProperty(type=bpy.types.OperatorFileListElement, options={'HIDDEN', 'SKIP_SAVE'})
    directory: StringProperty(subtype='DIR_PATH', options={'HIDDEN', 'SKIP_SAVE'})

    weld_vertices: BoolProperty(
        name="Weld Duplicate Vertices",
        description="Merge identical vertex positions across BVH leaves (MeshShape only).",
        default=True,
    )

    def _build_shape_objects(self, base_name, shape, pretransform=None):
        subtype = shape['subtype']

        if subtype == 'Mesh':
            obj, skipped = build_mesh_shape_object(
                base_name, shape['triangles'], weld=self.weld_vertices, pretransform=pretransform)
            msg = f"{base_name}: Mesh, {len(shape['triangles'])} triangles" + (f", {skipped} degenerate skipped" if skipped else "")
            return [(obj, msg)]

        elif subtype == 'ConvexHull':
            if pretransform is None:
                com = shape['center_of_mass']
                pretransform = (com, (0.0, 0.0, 0.0, 1.0))

            obj, skipped = build_convex_hull_object(base_name, shape, pretransform=pretransform)
            msg = f"{base_name}: ConvexHull, {len(shape['points'])} points, {len(shape['faces'])} faces" + (f", {skipped} skipped" if skipped else "")
            return [(obj, msg)]

        elif subtype == 'StaticCompound':
            results = []
            com = shape['center_of_mass']
            for i, sub in enumerate(shape['sub_shapes']):
                child = sub['shape']
                if child is None:
                    continue
                pos_com = sub['position_com']
                adjusted_position = (pos_com[0] + com[0], pos_com[1] + com[1], pos_com[2] + com[2])
                child_pretransform = (adjusted_position, sub['rotation_quat'])
                results.extend(self._build_shape_objects(f"{base_name}_{i}", child, pretransform=child_pretransform))
            return results
        else:
            raise NotImplementedError()

    def _import_one(self, context, filepath):
        shape = None
        version_str = ""
        try:
            shape = load_jcs(filepath, legacy=False)
            version_str = "Jolt 5.50"
        except Exception:
            try:
                shape = load_jcs(filepath, legacy=True)
                version_str = "Jolt 5.00"
            except Exception:
                if not getattr(self, '_failure_printed', False):
                    print("Can't find suitable format for hulls. Aborting import")
                    self._failure_printed = True
                raise Exception("Can't find suitable format for hulls.")

        if not getattr(self, '_version_printed', False):
            print(f"{version_str} hulls found.")
            self._version_printed = True

        base_name = bpy.path.display_name_from_filepath(filepath)
        base_name = base_name.replace("-", "_")

        part_name = base_name
        if part_name.endswith("_hull"):
            part_name = part_name[:-5]

        if "Hulls" in bpy.data.collections:
            hulls_collection = bpy.data.collections["Hulls"]
        else:
            hulls_collection = bpy.data.collections.new("Hulls")
            context.scene.collection.children.link(hulls_collection)

        built = self._build_shape_objects(base_name, shape)

        print(f"Importing {len(built)} Convex Hulls for {part_name}.")

        final_results = []
        for i, (obj, msg) in enumerate(built):
            if not re.search(r'_\d+$', obj.name):
                obj.name = f"{obj.name}_{i}"
                obj.data.name = obj.name

            obj.display_type = 'WIRE'
            mat = bpy.data.materials.new(name="Default OBJ")
            obj.data.materials.append(mat)
            hulls_collection.objects.link(obj)
            final_results.append((obj, msg))
        return final_results

    def execute(self, context):
        self._version_printed = False
        self._failure_printed = False

        if self.files and len(self.files) > 0:
            filepaths = [os.path.join(self.directory, f.name) for f in self.files if f.name]
        else:
            filepaths = [self.filepath]

        for o in context.selected_objects:
            o.select_set(False)

        for fp in filepaths:
            if fp.lower().endswith('.xml'):
                try:
                    import xml.etree.ElementTree as ET
                    from pathlib import Path
                    xml_path = Path(fp)
                    tree = ET.parse(fp)
                    root = tree.getroot()
                    component = root.find("component")
                    if component is not None:
                        source_node = component.find("source")
                        if source_node is not None:
                            source_geom_path = source_node.get("geometry")
                            from . import x4_mod_paths
                            root_p = getattr(context.scene, "x4_current_root_path", "")
                            xmf_data_dir = x4_mod_paths.resolve_geometry_dir(
                                source_geom_path,
                                xml_filepath=fp,
                                root_path=root_p,
                                context=context,
                            )

                            connections_node = component.find("connections")
                            if connections_node is not None:
                                imported_jcs = set()
                                for conn in connections_node.findall("connection"):
                                    parts_node = conn.find("parts")
                                    if parts_node is None:
                                        continue
                                    for part in parts_node.findall("part"):
                                        part_name = part.get("name")
                                        if part_name:
                                            tags = conn.get("tags", "").lower().split()
                                            if "nocollision" in tags or "platformcollision" in tags:
                                                continue
                                            jcs_filename = f"{part_name}-hull.jcs"
                                            jcs_filepath = os.path.join(xmf_data_dir, jcs_filename)
                                            if os.path.exists(jcs_filepath) and jcs_filepath not in imported_jcs:
                                                try:
                                                    self._import_one(context, jcs_filepath)
                                                except Exception:
                                                    pass
                                                imported_jcs.add(jcs_filepath)
                except Exception:
                    pass
            else:
                try:
                    self._import_one(context, fp)
                except Exception:
                    pass

        return {'FINISHED'}


def register():
    bpy.utils.register_class(IMPORT_OT_x4_jcs)


def unregister():
    bpy.utils.unregister_class(IMPORT_OT_x4_jcs)


if __name__ == "__main__":
    register()
