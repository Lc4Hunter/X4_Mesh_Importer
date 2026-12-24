import bmesh
import bpy
import math
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from bpy.props import StringProperty
from bpy_extras.io_utils import ExportHelper
from mathutils import Matrix, Vector
from .. import x4_mod_paths
from .accelerator_dummy_data import (
    ACCEL_DUMMY_AUTO_SMOOTH,
    ACCEL_DUMMY_AUTO_SMOOTH_ANGLE,
    ACCEL_DUMMY_FACES,
    ACCEL_DUMMY_FLAT_FACES,
    ACCEL_DUMMY_SHARP_EDGES,
    ACCEL_DUMMY_VERTS,
)
from .gate_dummy_data import (
    GATE_DUMMY_AUTO_SMOOTH,
    GATE_DUMMY_AUTO_SMOOTH_ANGLE,
    GATE_DUMMY_FACES,
    GATE_DUMMY_FLAT_FACES,
    GATE_DUMMY_SHARP_EDGES,
    GATE_DUMMY_VERTS,
)
from .superhighway_dummy_data import (
    SH_ENTRY_AUTO_SMOOTH,
    SH_ENTRY_AUTO_SMOOTH_ANGLE,
    SH_ENTRY_FACES,
    SH_ENTRY_FLAT_FACES,
    SH_ENTRY_SHARP_EDGES,
    SH_ENTRY_VERTS,
    SH_EXIT_AUTO_SMOOTH,
    SH_EXIT_AUTO_SMOOTH_ANGLE,
    SH_EXIT_FACES,
    SH_EXIT_FLAT_FACES,
    SH_EXIT_SHARP_EDGES,
    SH_EXIT_VERTS,
)

try:
    import gpu
    from gpu_extras.batch import batch_for_shader
except Exception:
    gpu = None
    batch_for_shader = None

OBJECTS_COLLECTION_NAME = "X4_Sector_Objects"
_AXIS_SWAP_4 = Matrix(((1.0, 0.0, 0.0, 0.0), (0.0, 0.0, 1.0, 0.0), (0.0, 1.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)))

_DROP_LINE_HANDLER = None
_ACTIVE_LOADER = None

ASSET_SPECS = {
    'GATE': {
        'label': 'Gate',
        'macro': 'props_gates_anc_gate_macro',
        'xml': 'assets/props/gates/props_gates_anc_gate.xml',
        'color': (0.60, 0.60, 0.60, 1.0),
        'emission_strength': 0.0,
    },
    'ACCELERATOR': {
        'label': 'Accelerator',
        'macro': 'props_gates_orb_accelerator_01_macro',
        'xml': 'assets/props/gates/props_gates_orb_accelerator_01.xml',
        'color': (0.60, 0.60, 0.60, 1.0),
        'emission_strength': 0.0,
    },
    'SH_ENTRY': {
        'label': 'SH_Entry',
        'macro': 'he_gen_superhighway_entrance_01_macro',
        'xml': 'assets/props/highwayelements/he_gen_superhighway_entrance_01.xml',
        'color': (0.60, 0.60, 0.60, 1.0),
        'emission_strength': 0.0,
    },
    'SH_EXIT': {
        'label': 'SH_Exit',
        'macro': 'he_gen_superhighway_exit_01_macro',
        'xml': 'assets/props/highwayelements/he_gen_superhighway_exit_01.xml',
        'color': (0.60, 0.60, 0.60, 1.0),
        'emission_strength': 0.0,
    },
    'ACCELERATOR_02': {
        'label': 'Accelerator_02',
        'macro': 'props_gates_orb_accelerator_02_macro',
        'xml': 'assets/props/gates/props_gates_orb_accelerator_02.xml',
        'color': (0.20, 0.85, 0.85, 0.90),
    },
    'ANOMALY': {
        'label': 'Anomaly',
        'macro': 'anomaly_standard_macro',
        'xml': 'assets/fx/misc/effect_gen_anomaly_01.xml',
        'color': (0.78, 0.35, 1.0, 0.90),
    },
    'BEACON': {
        'label': 'NavBeacon',
        'macro': 'env_navbeacon_01_macro',
        'xml': '',
        'color': (1.0, 0.86, 0.25, 0.90),
    },
    'DATAVAULT': {
        'label': 'DataVault',
        'macro': 'landmarks_vault_01_macro',
        'xml': '',
        'color': (0.98, 0.56, 0.18, 0.90),
    },
    'ASTEROID_ORE': {
        'label': 'Asteroid_Ore',
        'macro': 'env_ast_ore_l_01_macro',
        'xml': 'assets/environments/asteroids/env_ast_ore_l_01.xml',
        'color': (0.78, 0.52, 0.32, 0.90),
    },
    'ASTEROID_CRYSTAL': {
        'label': 'Asteroid_Crystal',
        'macro': 'env_ast_crystal_l_01_macro',
        'xml': 'assets/environments/asteroids/env_ast_crystal_l_01.xml',
        'color': (0.45, 0.84, 0.98, 0.90),
    },
    'STATION': {
        'label': 'Station',
        'macro': 'custom_station_macro',
        'xml': '',
        'color': (0.82, 0.86, 0.94, 0.90),
    },
}


def is_background_loader_running():
    return _ACTIVE_LOADER is not None


def get_loader_status_text():
    if _ACTIVE_LOADER is None:
        return ""
    rem = len(_ACTIVE_LOADER.get("queue", [])) + 1
    return f"Loading: {os.path.basename(_ACTIVE_LOADER['xml_path'])} ({rem} queued)"


def _get_or_create_collection(scene, name):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
    if col.name not in scene.collection.children:
        scene.collection.children.link(col)
    return col


def _get_dummy_material(kind, color_rgba, emission_strength=0.7):
    mat_name = f"X4SC_Dummy_{kind}"
    mat = bpy.data.materials.get(mat_name)
    if mat is None:
        mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    out = next((n for n in nodes if n.type == 'OUTPUT_MATERIAL'), None)
    bsdf = next((n for n in nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if out is None or bsdf is None:
        nodes.clear()
        out = nodes.new('ShaderNodeOutputMaterial')
        out.location = (220, 0)
        bsdf = nodes.new('ShaderNodeBsdfPrincipled')
        bsdf.location = (-40, 0)
        links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
    bsdf.inputs['Base Color'].default_value = color_rgba
    if 'Alpha' in bsdf.inputs:
        bsdf.inputs['Alpha'].default_value = color_rgba[3]
    if 'Roughness' in bsdf.inputs and emission_strength == 0.0:
        bsdf.inputs['Roughness'].default_value = 0.6
    if 'Emission Color' in bsdf.inputs:
        bsdf.inputs['Emission Color'].default_value = color_rgba
    elif 'Emission' in bsdf.inputs:
        bsdf.inputs['Emission'].default_value = color_rgba
    if 'Emission Strength' in bsdf.inputs:
        bsdf.inputs['Emission Strength'].default_value = emission_strength
    mat.blend_method = 'OPAQUE' if color_rgba[3] >= 0.999 else 'BLEND'
    mat.diffuse_color = color_rgba
    return mat


def _apply_scanned_dummy_mesh(mesh, verts, faces, flat_faces, sharp_edges, auto_smooth, auto_angle):
    mesh.clear_geometry()
    mesh.from_pydata(verts, [], faces)
    flat_set = set(flat_faces)
    for idx, poly in enumerate(mesh.polygons):
        poly.use_smooth = idx not in flat_set
    sharp_set = set(sharp_edges)
    for edge in mesh.edges:
        key = (edge.vertices[0], edge.vertices[1]) if edge.vertices[0] < edge.vertices[1] else (edge.vertices[1], edge.vertices[0])
        edge.use_edge_sharp = key in sharp_set
    if hasattr(mesh, "use_auto_smooth"):
        mesh.use_auto_smooth = auto_smooth
        mesh.auto_smooth_angle = auto_angle
    mesh.update()


def _extract_scene_dummy_mesh_data(obj_name):
    src = next(
        (o for o in bpy.data.objects if o.name.lower() == obj_name.lower() and o.type == 'MESH' and not o.x4sc_asset.is_x4_asset),
        None,
    )
    if src is None or src.data is None:
        return None
    m = src.data
    verts = [(v.co.x, v.co.y, v.co.z) for v in m.vertices]
    faces = [tuple(p.vertices) for p in m.polygons]
    flat_faces = tuple(i for i, p in enumerate(m.polygons) if not p.use_smooth)
    sharp_edges = tuple(sorted((e.vertices[0], e.vertices[1]) if e.vertices[0] < e.vertices[1] else (e.vertices[1], e.vertices[0]) for e in m.edges if e.use_edge_sharp))
    auto_smooth = bool(getattr(m, "use_auto_smooth", True))
    auto_angle = float(getattr(m, "auto_smooth_angle", math.radians(30.0)))
    return verts, faces, flat_faces, sharp_edges, auto_smooth, auto_angle


_GATE_ASSET_KINDS = ('GATE', 'ACCELERATOR', 'ACCELERATOR_02', 'SH_ENTRY', 'SH_EXIT')
_SH_ASSET_KINDS = ('SH_ENTRY', 'SH_EXIT')

_SCANNED_DUMMY_SPECS = {
    'GATE': ("Gatedummy", GATE_DUMMY_VERTS, GATE_DUMMY_FACES, GATE_DUMMY_FLAT_FACES, GATE_DUMMY_SHARP_EDGES, GATE_DUMMY_AUTO_SMOOTH, GATE_DUMMY_AUTO_SMOOTH_ANGLE, False),
    'ACCELERATOR': ("AcceleratorDummy", ACCEL_DUMMY_VERTS, ACCEL_DUMMY_FACES, ACCEL_DUMMY_FLAT_FACES, ACCEL_DUMMY_SHARP_EDGES, ACCEL_DUMMY_AUTO_SMOOTH, ACCEL_DUMMY_AUTO_SMOOTH_ANGLE, True),
    'SH_ENTRY': ("SuperHighwayEntryDummy", SH_ENTRY_VERTS, SH_ENTRY_FACES, SH_ENTRY_FLAT_FACES, SH_ENTRY_SHARP_EDGES, SH_ENTRY_AUTO_SMOOTH, SH_ENTRY_AUTO_SMOOTH_ANGLE, True),
    'SH_EXIT': ("SuperHighwayExitDummy", SH_EXIT_VERTS, SH_EXIT_FACES, SH_EXIT_FLAT_FACES, SH_EXIT_SHARP_EDGES, SH_EXIT_AUTO_SMOOTH, SH_EXIT_AUTO_SMOOTH_ANGLE, True),
}


def _resolve_scanned_dummy_data(kind):
    spec = _SCANNED_DUMMY_SPECS.get(kind)
    if spec is None:
        return None
    obj_name, verts, faces, flat, sharp, auto_sm, auto_ang, prefer_scene = spec
    if prefer_scene:
        live = _extract_scene_dummy_mesh_data(obj_name)
        if live is not None:
            return live
    return verts, faces, flat, sharp, auto_sm, auto_ang


def _build_dummy_mesh(mesh, kind):
    scanned = _resolve_scanned_dummy_data(kind)
    if scanned is not None:
        _apply_scanned_dummy_mesh(mesh, *scanned)
        return

    bm = bmesh.new()

    if kind == 'ACCELERATOR_02':
        radius = 1200.0 if kind == 'ACCELERATOR_02' else 900.0
        segs = 6 if 'ACCELERATOR' in kind else 16
        ring_verts = []
        for i in range(segs):
            a = i * (2.0 * math.pi / segs)
            ring_verts.append(bm.verts.new((radius * math.cos(a), 0.0, radius * math.sin(a))))
        for i in range(segs):
            bm.edges.new((ring_verts[i], ring_verts[(i + 1) % segs]))

        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((-radius * 1.05, 0.0, 0.0)) @ Matrix.Diagonal((260.0, 420.0, radius * 1.4, 1.0)))
        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((radius * 1.05, 0.0, 0.0)) @ Matrix.Diagonal((260.0, 420.0, radius * 1.4, 1.0)))
        rot_fwd = Matrix.Rotation(math.radians(-90.0), 4, 'X')
        bmesh.ops.create_cone(
            bm, cap_ends=True, cap_tris=False, segments=8,
            radius1=320.0, radius2=0.0, depth=1400.0,
            matrix=Matrix.Translation((0.0, 1200.0, 0.0)) @ rot_fwd,
        )
    elif kind == 'ANOMALY':
        bmesh.ops.create_icosphere(bm, subdivisions=1, radius=550.0)
        bmesh.ops.create_cone(
            bm, cap_ends=False, segments=16, radius1=950.0, radius2=950.0, depth=120.0,
            matrix=Matrix.Rotation(math.radians(35.0), 4, 'X'),
        )
    elif kind == 'BEACON':
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=4, radius1=240.0, radius2=0.0, depth=900.0, matrix=Matrix.Translation((0.0, 0.0, 450.0)))
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=4, radius1=0.0, radius2=240.0, depth=900.0, matrix=Matrix.Translation((0.0, 0.0, -450.0)))
    elif kind == 'DATAVAULT':
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=6, radius1=520.0, radius2=420.0, depth=900.0)
        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Diagonal((1300.0, 320.0, 320.0, 1.0)))
    elif kind in ('ASTEROID_ORE', 'ASTEROID_CRYSTAL'):
        offsets = [
            (0.0, 0.0, 0.0, 520.0),
            (720.0, 380.0, 140.0, 320.0),
            (-650.0, 410.0, -180.0, 360.0),
            (250.0, -720.0, 220.0, 280.0),
            (-420.0, -540.0, -120.0, 260.0),
        ]
        subdiv = 1 if kind == 'ASTEROID_CRYSTAL' else 2
        for ox, oy, oz, rad in offsets:
            bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=rad, matrix=Matrix.Translation((ox, oy, oz)))
    else:
        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Diagonal((2400.0, 500.0, 500.0, 1.0)))
        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Diagonal((500.0, 2400.0, 500.0, 1.0)))
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=8, radius1=650.0, radius2=400.0, depth=1400.0)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()


def apply_proxy_visibility(dummy_obj):
    if dummy_obj is None or not hasattr(dummy_obj, "x4sc_asset"):
        return
    ax = dummy_obj.x4sc_asset
    show_proxy = ax.show_dummy_proxy or not ax.has_real_mesh

    proxy_data_name = dummy_obj.get("x4sc_proxy_mesh")
    real_children = [ch for ch in dummy_obj.children if ch.get("x4sc_real_instance")]
    for ch in real_children:
        ch.hide_viewport = show_proxy
        ch.hide_render = show_proxy

    if not show_proxy and real_children:
        dummy_obj.display_type = 'BOUNDS'
        dummy_obj.hide_render = True
    else:
        dummy_obj.display_type = 'SOLID'
        dummy_obj.hide_render = False
        if proxy_data_name and proxy_data_name in bpy.data.meshes and dummy_obj.data != bpy.data.meshes[proxy_data_name]:
            dummy_obj.data = bpy.data.meshes[proxy_data_name]


def _draw_drop_lines():
    if gpu is None or batch_for_shader is None:
        return
    scene = getattr(bpy.context, "scene", None)
    if scene is None or not x4_mod_paths.is_sector_scene(scene):
        return
    if not hasattr(scene, "x4sc_props") or not scene.x4sc_props.show_drop_lines:
        return

    coords = []
    for obj in scene.objects:
        is_asset = hasattr(obj, "x4sc_asset") and obj.x4sc_asset.is_x4_asset
        is_zone = bool(obj.get("x4sc_zone"))
        is_region = hasattr(obj, "x4sc_spline") and obj.x4sc_spline.is_x4_spline and obj.type == 'MESH'
        if not (is_asset or is_zone or is_region):
            continue
        p = obj.matrix_world.to_translation()
        if abs(p.z) > 1.0:
            coords.append((p.x, p.y, p.z))
            coords.append((p.x, p.y, 0.0))

    if not coords:
        return

    shader = None
    for sh_name in ('UNIFORM_COLOR', '3D_UNIFORM_COLOR'):
        try:
            shader = gpu.shader.from_builtin(sh_name)
            if shader is not None:
                break
        except Exception:
            continue
    if shader is None:
        return
    batch = batch_for_shader(shader, 'LINES', {"pos": coords})
    gpu.state.blend_set('ALPHA')
    gpu.state.line_width_set(1.5)
    shader.bind()
    shader.uniform_float("color", (0.85, 0.90, 1.0, 0.55))
    batch.draw(shader)
    gpu.state.line_width_set(1.0)
    gpu.state.blend_set('NONE')


def sync_drop_lines_handler(enabled):
    global _DROP_LINE_HANDLER
    if bpy.app.background or gpu is None:
        return
    if enabled and _DROP_LINE_HANDLER is None:
        _DROP_LINE_HANDLER = bpy.types.SpaceView3D.draw_handler_add(_draw_drop_lines, (), 'WINDOW', 'POST_VIEW')
    elif not enabled and _DROP_LINE_HANDLER is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(_DROP_LINE_HANDLER, 'WINDOW')
        except Exception:
            pass
        _DROP_LINE_HANDLER = None

    wm = getattr(bpy.context, "window_manager", None)
    if wm:
        for win in wm.windows:
            if not win.screen:
                continue
            for area in win.screen.areas:
                if area.type == 'VIEW_3D':
                    area.tag_redraw()


def _attach_cached_model_to_dummy(dummy_obj, cache_blend, cache_key):
    if dummy_obj is None or not os.path.isfile(cache_blend):
        return False

    col = bpy.data.collections.get(cache_key)
    if col is None:
        with bpy.data.libraries.load(cache_blend, link=False) as (data_from, data_to):
            if cache_key in data_from.collections:
                data_to.collections = [cache_key]
            elif data_from.collections:
                data_to.collections = [data_from.collections[0]]
        if data_to.collections:
            col = data_to.collections[0]
            col.name = cache_key

    if col is None:
        return False

    for ch in list(dummy_obj.children):
        if ch.get("x4sc_real_instance"):
            bpy.data.objects.remove(ch, do_unlink=True)

    inst = bpy.data.objects.new(f"{dummy_obj.name}_Model", None)
    inst.instance_type = 'COLLECTION'
    inst.instance_collection = col
    inst["x4sc_real_instance"] = True
    inst.parent = dummy_obj
    inst.location = (0.0, 0.0, 0.0)
    inst.rotation_euler = (0.0, 0.0, 0.0)
    inst.scale = (1.0, 1.0, 1.0)
    for uc in dummy_obj.users_collection:
        uc.objects.link(inst)

    dummy_obj.x4sc_asset.has_real_mesh = True
    dummy_obj.x4sc_asset.show_dummy_proxy = False
    apply_proxy_visibility(dummy_obj)
    return True


def _spawn_next_worker():
    global _ACTIVE_LOADER
    if _ACTIVE_LOADER is None:
        return
    queue = _ACTIVE_LOADER.get("queue", [])
    while queue:
        cache_key, xml_path, cache_blend, target_names = queue.pop(0)
        if os.path.isfile(cache_blend):
            for name in target_names:
                _attach_cached_model_to_dummy(bpy.data.objects.get(name), cache_blend, cache_key)
            continue

        os.makedirs(os.path.dirname(cache_blend), exist_ok=True)
        worker_expr = (
            "import bpy, os\n"
            "bpy.ops.wm.read_factory_settings(use_empty=True)\n"
            "bpy.ops.preferences.addon_enable(module='X4_Mesh_Importer')\n"
            f"bpy.ops.import_scene.x4_mesh_master(filepath={xml_path!r})\n"
            f"col = bpy.data.collections.new({cache_key!r})\n"
            "bpy.context.scene.collection.children.link(col)\n"
            "for o in list(bpy.data.objects):\n"
            "    for uc in list(o.users_collection):\n"
            "        uc.objects.unlink(o)\n"
            "    col.objects.link(o)\n"
            "try:\n"
            "    bpy.ops.file.pack_all()\n"
            "except Exception:\n"
            "    pass\n"
            f"bpy.ops.wm.save_as_mainfile(filepath={cache_blend!r})\n"
        )
        proc = subprocess.Popen(
            [bpy.app.binary_path, "-b", "--python-expr", worker_expr],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _ACTIVE_LOADER.update({
            "proc": proc,
            "cache_key": cache_key,
            "xml_path": xml_path,
            "cache_blend": cache_blend,
            "target_names": target_names,
        })
        return

    _ACTIVE_LOADER = None


def _poll_background_loader():
    global _ACTIVE_LOADER
    if _ACTIVE_LOADER is None:
        return None
    proc = _ACTIVE_LOADER.get("proc")
    if proc is None:
        _spawn_next_worker()
        return 0.4 if _ACTIVE_LOADER is not None else None

    rc = proc.poll()
    if rc is None:
        return 0.4

    cache_blend = _ACTIVE_LOADER["cache_blend"]
    cache_key = _ACTIVE_LOADER["cache_key"]
    target_names = _ACTIVE_LOADER["target_names"]
    if rc == 0 and os.path.isfile(cache_blend):
        for name in target_names:
            _attach_cached_model_to_dummy(bpy.data.objects.get(name), cache_blend, cache_key)
    else:
        print(f"[X4 Sector Customizer] Background model import exited with code {rc} for {_ACTIVE_LOADER['xml_path']}")

    _spawn_next_worker()

    wm = getattr(bpy.context, "window_manager", None)
    if wm:
        for win in wm.windows:
            if win.screen:
                for area in win.screen.areas:
                    area.tag_redraw()

    return 0.4 if _ACTIVE_LOADER is not None else None


def find_active_zone(context):
    obj = getattr(context, "active_object", None)
    while obj is not None:
        if obj.get("x4sc_zone"):
            return obj
        obj = obj.parent
    return None


def find_active_gate_connection(context):
    obj = getattr(context, "active_object", None)
    if obj is None:
        return None, None

    def _is_conn(o):
        if o is None:
            return False
        if hasattr(o, "x4sc_gate") and o.x4sc_gate.is_gate_connection:
            return True
        if o.get("x4sc_gate_connection"):
            return True
        return False

    if _is_conn(obj):
        gate_child = find_active_gate_object(obj)
        return obj, gate_child

    if hasattr(obj, "x4sc_asset") and obj.x4sc_asset.is_x4_asset and obj.x4sc_asset.asset_kind in _GATE_ASSET_KINDS:
        p = obj.parent
        while p is not None:
            if _is_conn(p) or (p.type == 'EMPTY' and p.parent is not None and p.parent.get("x4sc_zone")):
                return p, obj
            if p.get("x4sc_zone"):
                break
            p = p.parent

    return None, None


def find_active_gate_object(obj):
    return next(
        (ch for ch in obj.children if hasattr(ch, "x4sc_asset") and ch.x4sc_asset.is_x4_asset and ch.x4sc_asset.asset_kind in _GATE_ASSET_KINDS),
        None,
    )


def is_superhighway_connection(conn_obj, gate_obj=None):
    g = gate_obj or (find_active_gate_object(conn_obj) if conn_obj is not None else None)
    if g is not None and hasattr(g, "x4sc_asset") and g.x4sc_asset.is_x4_asset:
        return g.x4sc_asset.asset_kind in _SH_ASSET_KINDS
    return False


def spawn_dummy_object(
    scene,
    kind,
    world_location,
    name_prefix=None,
    parent_obj=None,
    collection=None,
    blender_naming=False,
    local_location=None,
):
    spec = ASSET_SPECS[kind]
    col = collection or _get_or_create_collection(scene, OBJECTS_COLLECTION_NAME)
    mesh_name = f"X4SC_DummyMesh_{kind}"
    mesh = bpy.data.meshes.get(mesh_name)
    emission_strength = spec.get('emission_strength', 0.7)
    mat = _get_dummy_material(kind, spec['color'], emission_strength=emission_strength)
    if mesh is None:
        mesh = bpy.data.meshes.new(mesh_name)
        _build_dummy_mesh(mesh, kind)
        mesh.materials.append(mat)
    elif kind in _SCANNED_DUMMY_SPECS:
        data = _resolve_scanned_dummy_data(kind)
        sharp_count = sum(1 for e in mesh.edges if e.use_edge_sharp)
        auto_mismatch = hasattr(mesh, "use_auto_smooth") and mesh.use_auto_smooth != data[4]
        if len(mesh.polygons) != len(data[1]) or sharp_count != len(data[3]) or auto_mismatch:
            _build_dummy_mesh(mesh, kind)
        if not mesh.materials:
            mesh.materials.append(mat)
        else:
            mesh.materials[0] = mat

    base = name_prefix or f"X4_{spec['label']}"
    if blender_naming:
        obj_name = base
    elif name_prefix and name_prefix not in bpy.data.objects:
        obj_name = name_prefix
    else:
        idx = 1 if not name_prefix else 2
        while f"{base}_{idx:02d}" in bpy.data.objects:
            idx += 1
        obj_name = f"{base}_{idx:02d}"

    obj = bpy.data.objects.new(obj_name, mesh)
    col.objects.link(obj)
    if parent_obj is not None:
        obj.parent = parent_obj
        if local_location is not None:
            obj.location = Vector(local_location)
        else:
            obj.location = parent_obj.matrix_world.inverted() @ Vector(world_location)
    else:
        obj.location = Vector(world_location)

    obj.color = spec['color']
    obj["x4sc_proxy_mesh"] = mesh.name

    ax = obj.x4sc_asset
    ax.is_x4_asset = True
    ax.asset_kind = kind
    ax.macro_ref = base if blender_naming else spec['macro']
    ax.xml_rel_path = spec['xml']
    ax.show_dummy_proxy = True

    if hasattr(scene, "x4sc_props"):
        sync_drop_lines_handler(scene.x4sc_props.show_drop_lines)
    return obj


class X4SC_OT_AddSectorDummy(bpy.types.Operator):
    bl_idname = "x4sc.add_sector_dummy"
    bl_label = "Place Dummy at Cursor"
    bl_description = "Creates a lightweight X4 object dummy at the 3D Cursor location"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        props = scene.x4sc_props
        obj = spawn_dummy_object(scene, props.dummy_asset_type, scene.cursor.location.copy())

        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        context.view_layer.objects.active = obj
        self.report({'INFO'}, f"Placed {props.dummy_asset_type} dummy '{obj.name}'.")
        return {'FINISHED'}


class X4SC_OT_CreateGate(bpy.types.Operator):
    bl_idname = "x4sc.create_gate"
    bl_label = "Create Gate"
    bl_description = "Requires an active Zone: creates connection_ClusterGate under the Zone and spawns the Gate dummy underneath"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return find_active_zone(context) is not None

    def execute(self, context):
        from . import operators
        scene = context.scene
        target_zone = find_active_zone(context)
        if target_zone is None:
            self.report({'ERROR'}, "Please select a Zone first.")
            return {'CANCELLED'}

        props = scene.x4sc_props
        kind = props.gate_category if props.gate_category in ('GATE', 'ACCELERATOR', 'SH_ENTRY', 'SH_EXIT') else 'GATE'
        default_macro = ASSET_SPECS[kind]['macro']
        gate_type = (props.gate_macro_type or "").strip() or default_macro
        col = target_zone.users_collection[0] if target_zone.users_collection else _get_or_create_collection(scene, OBJECTS_COLLECTION_NAME)

        conn_name = "connection_SuperHighwayGate" if kind in _SH_ASSET_KINDS else "connection_ClusterGate"
        conn_obj = bpy.data.objects.new(conn_name, None)
        conn_obj.empty_display_type = 'PLAIN_AXES'
        conn_obj.empty_display_size = 500.0
        conn_obj.x4sc_gate.is_gate_connection = True
        col.objects.link(conn_obj)
        conn_obj.parent = target_zone
        conn_obj.location = (0.0, 0.0, 0.0)
        conn_obj.rotation_euler = (0.0, 0.0, 0.0)
        conn_obj.scale = (1.0, 1.0, 1.0)

        obj = spawn_dummy_object(
            scene=scene,
            kind=kind,
            world_location=(0.0, 0.0, 0.0),
            name_prefix=gate_type,
            parent_obj=conn_obj,
            collection=col,
            blender_naming=True,
            local_location=(0.0, 0.0, 0.0),
        )
        obj.rotation_euler = (0.0, 0.0, 0.0)
        obj.scale = (1.0, 1.0, 1.0)
        operators._disable_relationship_lines(context)

        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        context.view_layer.objects.active = obj
        kind_labels = {
            'GATE': "Gate",
            'ACCELERATOR': "Accelerator",
            'SH_ENTRY': "Superhighway Entry",
            'SH_EXIT': "Superhighway Exit",
        }
        self.report({'INFO'}, f"Created {kind_labels[kind]} '{obj.name}' under '{conn_obj.name}' (Zone: {target_zone.name}).")
        return {'FINISHED'}


class X4SC_OT_RefreshUniverseTargets(bpy.types.Operator):
    bl_idname = "x4sc.refresh_universe_targets"
    bl_label = "Refresh Universe Targets"
    bl_description = "Rescans Unpacked Game and Mod Location XMLs for Clusters, Sectors, Zones, and Gates"

    def execute(self, context):
        from . import universe_index
        universe_index.clear_cache()
        idx = universe_index.get_universe_index(context.scene)
        self.report(
            {'INFO'},
            f"Scanned {len(idx['clusters'])} Clusters, {len(idx['sectors'])} Sectors, "
            f"{len(idx['zones_with_gates'])} Zones with Gates.",
        )
        return {'FINISHED'}


class X4SC_OT_LoadBackgroundModels(bpy.types.Operator):
    bl_idname = "x4sc.load_background_models"
    bl_label = "Load X4 Models (Background)"
    bl_description = "Loads real X4 .xml/.xmf models in a background Blender process without freezing the UI"

    @classmethod
    def poll(cls, context):
        return _ACTIVE_LOADER is None

    def execute(self, context):
        global _ACTIVE_LOADER
        scene = context.scene
        props = scene.x4sc_props
        root_dir = bpy.path.abspath(props.x4_game_root).strip() or getattr(scene, "x4_current_root_path", "").strip()
        if not root_dir or not os.path.isdir(root_dir):
            self.report({'ERROR'}, "Please set a valid X4 Unpacked Folder first.")
            return {'CANCELLED'}

        sel_assets = [o for o in context.selected_objects if o.x4sc_asset.is_x4_asset]
        targets = sel_assets if sel_assets else [o for o in scene.objects if o.x4sc_asset.is_x4_asset]
        targets = [o for o in targets if o.x4sc_asset.xml_rel_path.strip()]
        if not targets:
            self.report({'WARNING'}, "No X4 dummy objects with a valid XML asset path found.")
            return {'CANCELLED'}

        here_dir = os.path.dirname(os.path.abspath(__file__))
        cache_dir = os.path.join(here_dir, "_cache")
        legacy_cache_dir = os.path.join(os.path.dirname(os.path.dirname(here_dir)), "X4_Sector_Customizer", "_cache")
        grouped = {}
        missing = []
        for obj in targets:
            rel = obj.x4sc_asset.xml_rel_path.strip().replace("\\", "/")
            full_xml = rel if os.path.isabs(rel) else os.path.normpath(os.path.join(root_dir, rel))
            if not os.path.isfile(full_xml):
                missing.append(rel)
                continue
            cache_key = re.sub(r"[^A-Za-z0-9_.-]+", "_", os.path.splitext(rel)[0])[:60]
            legacy_cand = os.path.join(legacy_cache_dir, f"{cache_key}.blend")
            cache_blend = legacy_cand if os.path.isfile(legacy_cand) else os.path.join(cache_dir, f"{cache_key}.blend")
            grouped.setdefault((cache_key, full_xml, cache_blend), []).append(obj.name)

        if not grouped:
            self.report({'WARNING'}, f"Asset XML(s) not found under {root_dir}: {missing[:2]}")
            return {'CANCELLED'}

        queue = [(k, x, b, names) for (k, x, b), names in grouped.items()]
        _ACTIVE_LOADER = {"proc": None, "queue": queue}
        _spawn_next_worker()
        if _ACTIVE_LOADER is not None:
            bpy.app.timers.register(_poll_background_loader, first_interval=0.4)
            self.report({'INFO'}, f"Started background model loader ({len(queue) + 1} asset type(s))...")
        else:
            self.report({'INFO'}, "Attached cached X4 model(s) immediately.")
        return {'FINISHED'}


class X4SC_OT_ToggleAllProxies(bpy.types.Operator):
    bl_idname = "x4sc.toggle_all_proxies"
    bl_label = "Toggle Dummy / Real Models"
    bl_description = "Toggles loaded X4 objects between lightweight Dummy proxies and Real X4 meshes"

    def execute(self, context):
        loaded = [o for o in context.scene.objects if o.x4sc_asset.is_x4_asset and o.x4sc_asset.has_real_mesh]
        if not loaded:
            self.report({'INFO'}, "No real X4 models attached yet.")
            return {'CANCELLED'}
        new_state = not loaded[0].x4sc_asset.show_dummy_proxy
        for o in loaded:
            o.x4sc_asset.show_dummy_proxy = new_state
        mode_txt = "Dummy Proxy" if new_state else "Real X4 Model"
        self.report({'INFO'}, f"Switched {len(loaded)} object(s) to {mode_txt}.")
        return {'FINISHED'}


def build_zone_objects_xml_string(asset_objects):
    root = ET.Element("connections")
    for obj in asset_objects:
        if not obj.x4sc_asset.is_x4_asset:
            continue
        ax = obj.x4sc_asset
        zone_parent = None
        conn_parent = None
        p = obj.parent
        while p is not None:
            if conn_parent is None and (p.x4sc_gate.is_gate_connection or p.get("x4sc_gate_connection")):
                conn_parent = p
            if p.get("x4sc_zone"):
                zone_parent = p
                break
            p = p.parent

        rel_mat = zone_parent.matrix_world.inverted() @ obj.matrix_world if zone_parent is not None else obj.matrix_world
        loc = rel_mat.to_translation()
        rot_mat_b = rel_mat.to_3x3().normalized().to_4x4()
        rot_x4 = (_AXIS_SWAP_4 @ rot_mat_b @ _AXIS_SWAP_4).to_quaternion()

        ref_attr = "gates" if ax.asset_kind in ('GATE', 'ACCELERATOR', 'ACCELERATOR_02') else "objects"
        safe_name = re.sub(r"[^A-Za-z0-9_.]", "_", conn_parent.name) if conn_parent is not None else f"{re.sub(r'[^A-Za-z0-9_]', '_', obj.name)}_connection"
        conn = ET.SubElement(root, "connection", {"name": safe_name, "ref": ref_attr})
        offset = ET.SubElement(conn, "offset")
        ET.SubElement(offset, "position", {
            "x": f"{loc.x:.3f}",
            "y": f"{loc.z:.3f}",
            "z": f"{loc.y:.3f}",
        })
        ET.SubElement(offset, "quaternion", {
            "qw": f"{rot_x4.w:.6f}",
            "qx": f"{rot_x4.x:.6f}",
            "qy": f"{rot_x4.y:.6f}",
            "qz": f"{rot_x4.z:.6f}",
        })
        macro = ET.SubElement(conn, "macro", {"ref": ax.macro_ref or "custom_macro", "connection": "space"})
        if ax.target_sector.strip():
            conn.set("target_note", ax.target_sector.strip())

    def _indent(el, lvl=0):
        i = "\n" + lvl * "  "
        if len(el):
            el.text = i + "  "
            for c in el:
                _indent(c, lvl + 1)
            el[-1].tail = i
        if lvl and (not el.tail or not el.tail.strip()):
            el.tail = i

    _indent(root)
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="utf-8").decode("utf-8") + "\n"


class X4SC_OT_ExportZoneObjectsXml(bpy.types.Operator, ExportHelper):
    bl_idname = "x4sc.export_zone_objects_xml"
    bl_label = "Export Sector Objects XML"
    bl_description = "Exports placed Gates, Anomalies, Asteroids, etc. as X4 <connection> snippets"
    filename_ext = ".xml"
    filter_glob: StringProperty(default="*.xml", options={'HIDDEN'})

    def invoke(self, context, event):
        if not self.filepath:
            self.filepath = "sector_objects_custom.xml"
        return super().invoke(context, event)

    def execute(self, context):
        objs = [o for o in context.scene.objects if o.x4sc_asset.is_x4_asset]
        if not objs:
            self.report({'WARNING'}, "No X4 Dummy objects in scene to export.")
            return {'CANCELLED'}
        xml_text = build_zone_objects_xml_string(objs)
        os.makedirs(os.path.dirname(os.path.abspath(self.filepath)), exist_ok=True)
        with open(self.filepath, "w", encoding="utf-8") as f:
            f.write(xml_text)
        self.report({'INFO'}, f"Exported {len(objs)} sector object(s) to {os.path.basename(self.filepath)}.")
        return {'FINISHED'}


classes = (
    X4SC_OT_AddSectorDummy,
    X4SC_OT_CreateGate,
    X4SC_OT_RefreshUniverseTargets,
    X4SC_OT_LoadBackgroundModels,
    X4SC_OT_ToggleAllProxies,
    X4SC_OT_ExportZoneObjectsXml,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    sync_drop_lines_handler(True)


def unregister():
    global _ACTIVE_LOADER
    if _ACTIVE_LOADER and _ACTIVE_LOADER.get("proc"):
        try:
            _ACTIVE_LOADER["proc"].terminate()
        except Exception:
            pass
    _ACTIVE_LOADER = None
    sync_drop_lines_handler(False)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

