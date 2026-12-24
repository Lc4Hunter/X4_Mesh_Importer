import bmesh
import bpy
import math
import re
from bpy.props import StringProperty
from mathutils import Quaternion, Vector

FIXED_BORDER_THICKNESS_M = 50.0
FIXED_BORDER_HEIGHT_M = 1000.0


def _sanitize_identifier(text):
    return "_".join(text.strip().split())


def get_combined_sector_name(props):
    c = _sanitize_identifier(props.cluster_name or "")
    s = _sanitize_identifier(props.sector_name or "")
    if c and s:
        if s.lower().startswith(c.lower() + "_"):
            return s
        return f"{c}_{s}"
    return c or s or "Cluster_01_Sector001"


def _get_or_create_collection(scene, name):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
    if col.name not in scene.collection.children:
        scene.collection.children.link(col)
    return col


def _get_or_create_border_material():
    mat_name = "X4_Sector_Border_Mat"
    mat = bpy.data.materials.get(mat_name)
    if mat is None:
        mat = bpy.data.materials.new(mat_name)
        mat.use_nodes = True
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        nodes.clear()

        out = nodes.new('ShaderNodeOutputMaterial')
        out.location = (240, 0)

        bsdf = nodes.new('ShaderNodeBsdfPrincipled')
        bsdf.location = (-40, 0)
        bsdf.inputs['Base Color'].default_value = (0.15, 0.78, 1.0, 1.0)
        bsdf.inputs['Roughness'].default_value = 0.4
        if 'Emission Color' in bsdf.inputs:
            bsdf.inputs['Emission Color'].default_value = (0.15, 0.78, 1.0, 1.0)
        elif 'Emission' in bsdf.inputs:
            bsdf.inputs['Emission'].default_value = (0.15, 0.78, 1.0, 1.0)
        if 'Emission Strength' in bsdf.inputs:
            bsdf.inputs['Emission Strength'].default_value = 2.0

        links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])

    mat.diffuse_color = (0.15, 0.78, 1.0, 1.0)
    return mat


def _build_hex_border_mesh(mesh, inner_radius_m):
    r_in = max(100.0, float(inner_radius_m))
    miter = 1.0 / math.cos(math.pi / 6.0)
    r_out = r_in + FIXED_BORDER_THICKNESS_M * miter
    hz = FIXED_BORDER_HEIGHT_M * 0.5

    bm = bmesh.new()
    sides = 6
    outer_bot = []
    outer_top = []
    inner_bot = []
    inner_top = []

    for i in range(sides):
        angle = i * (2.0 * math.pi / sides)
        ca = math.cos(angle)
        sa = math.sin(angle)
        outer_bot.append(bm.verts.new((r_out * ca, r_out * sa, -hz)))
        outer_top.append(bm.verts.new((r_out * ca, r_out * sa, hz)))
        inner_bot.append(bm.verts.new((r_in * ca, r_in * sa, -hz)))
        inner_top.append(bm.verts.new((r_in * ca, r_in * sa, hz)))

    for i in range(sides):
        j = (i + 1) % sides
        bm.faces.new((outer_bot[i], outer_bot[j], outer_top[j], outer_top[i]))
        bm.faces.new((inner_bot[j], inner_bot[i], inner_top[i], inner_top[j]))
        bm.faces.new((outer_top[i], outer_top[j], inner_top[j], inner_top[i]))
        bm.faces.new((inner_bot[i], inner_bot[j], outer_bot[j], outer_bot[i]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return r_out


def find_target_sector_object(context):
    active = getattr(context, "active_object", None)
    if active is not None:
        if active.get("x4sc_sector_border"):
            return active
        if active.get("x4sc_zone") and active.parent and active.parent.get("x4sc_sector_border"):
            return active.parent

    scene = getattr(context, "scene", None) or bpy.context.scene
    if scene and hasattr(scene, "x4sc_props"):
        combined = get_combined_sector_name(scene.x4sc_props)
        by_name = bpy.data.objects.get(combined)
        if by_name is not None and by_name.get("x4sc_sector_border"):
            return by_name

    for obj in scene.objects if scene else bpy.data.objects:
        if obj.get("x4sc_sector_border"):
            return obj
    return None


def get_sector_zones(sector_obj):
    if sector_obj is None:
        return []
    return [ch for ch in sector_obj.children if ch.get("x4sc_zone")]


def suggest_next_zone_name(sector_name, sector_obj=None):
    base = _sanitize_identifier(sector_name or "Cluster_01_Sector001")
    max_idx = 0
    if sector_obj is not None:
        existing = get_sector_zones(sector_obj)
        max_idx = len(existing)
        pat = re.compile(r"^Zone(\d+)_", re.IGNORECASE)
        for ch in existing:
            m = pat.match(ch.name)
            if m:
                max_idx = max(max_idx, int(m.group(1)))

    idx = max_idx + 1
    while f"Zone{idx:03d}_{base}" in bpy.data.objects:
        idx += 1
    return f"Zone{idx:03d}_{base}"


def refresh_zone_name_suggestion(scene, sector_obj=None):
    if scene is None or not hasattr(scene, "x4sc_props"):
        return ""
    props = scene.x4sc_props
    if sector_obj is None:
        combined = get_combined_sector_name(props)
        cand = bpy.data.objects.get(combined)
        if cand is not None and cand.get("x4sc_sector_border"):
            sector_obj = cand
    sector_name = sector_obj.name if sector_obj is not None else get_combined_sector_name(props)
    suggestion = suggest_next_zone_name(sector_name, sector_obj=sector_obj)
    props.zone_custom_name = suggestion
    return suggestion


def _next_zone_name(sector_obj, custom_name=""):
    custom = _sanitize_identifier(custom_name or "")
    if custom:
        if custom not in bpy.data.objects:
            return custom
        if re.match(r"^Zone\d+_", custom, re.IGNORECASE):
            return suggest_next_zone_name(sector_obj.name, sector_obj=sector_obj)
        idx = 2
        while f"{custom}_{idx:02d}" in bpy.data.objects:
            idx += 1
        return f"{custom}_{idx:02d}"
    return suggest_next_zone_name(sector_obj.name, sector_obj=sector_obj)


def _build_zone_marker_mesh(mesh, radius_m):
    r = max(100.0, float(radius_m))
    cross = min(2500.0, max(200.0, r * 0.12))
    segs = 64

    bm = bmesh.new()
    verts = []
    for i in range(segs):
        a = i * (2.0 * math.pi / segs)
        verts.append(bm.verts.new((r * math.cos(a), r * math.sin(a), 0.0)))
    for i in range(segs):
        bm.edges.new((verts[i], verts[(i + 1) % segs]))

    bm.edges.new((bm.verts.new((-cross, 0.0, 0.0)), bm.verts.new((cross, 0.0, 0.0))))
    bm.edges.new((bm.verts.new((0.0, -cross, 0.0)), bm.verts.new((0.0, cross, 0.0))))
    bm.edges.new((bm.verts.new((0.0, 0.0, -cross)), bm.verts.new((0.0, 0.0, cross))))

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()


def _create_zone_empty(sector_obj, collection, zone_name, world_location, display_size):
    mesh = bpy.data.meshes.new(f"{zone_name}_Mesh")
    _build_zone_marker_mesh(mesh, display_size)

    z_obj = bpy.data.objects.new(zone_name, mesh)
    z_obj["x4sc_zone"] = True
    z_obj["x4sc_zone_radius_m"] = float(display_size)
    z_obj.color = (0.35, 0.92, 0.55, 0.85)
    z_obj.show_name = True

    collection.objects.link(z_obj)
    z_obj.parent = sector_obj
    z_obj.location = sector_obj.matrix_world.inverted() @ Vector(world_location)
    return z_obj


def update_zone_display_sizes(scene, radius_m):
    if scene is None:
        return
    for obj in scene.objects:
        if obj.get("x4sc_zone") and obj.type == 'MESH' and obj.data is not None:
            _build_zone_marker_mesh(obj.data, radius_m)
            obj["x4sc_zone_radius_m"] = float(radius_m)


def _disable_relationship_lines(context):
    screens = []
    wm = getattr(context, "window_manager", None) or getattr(bpy.context, "window_manager", None)
    if wm:
        for win in wm.windows:
            if win.screen and win.screen not in screens:
                screens.append(win.screen)
    if getattr(context, "screen", None) and context.screen not in screens:
        screens.append(context.screen)
    for screen in screens:
        for area in screen.areas:
            if area.type != 'VIEW_3D':
                continue
            for space in area.spaces:
                if space.type == 'VIEW_3D' and hasattr(space, "overlay"):
                    space.overlay.show_relationship_lines = False


def apply_sector_viewport_settings(context, props, frame_radius=None, apply_clipping=True):
    screens = []
    wm = getattr(context, "window_manager", None) or getattr(bpy.context, "window_manager", None)
    if wm:
        for win in wm.windows:
            if win.screen and win.screen not in screens:
                screens.append(win.screen)
    if getattr(context, "screen", None) and context.screen not in screens:
        screens.append(context.screen)

    for screen in screens:
        for area in screen.areas:
            if area.type != 'VIEW_3D':
                continue
            for space in area.spaces:
                if space.type != 'VIEW_3D':
                    continue
                if apply_clipping:
                    space.clip_start = props.viewport_clip_start
                    space.clip_end = props.viewport_clip_end
                else:
                    min_needed_end = max(props.viewport_clip_end, (frame_radius or 200000.0) * 12.0)
                    if space.clip_end < min_needed_end:
                        space.clip_end = min_needed_end
                    if space.clip_start > 500.0:
                        space.clip_start = props.viewport_clip_start
                if hasattr(space, "overlay"):
                    space.overlay.show_relationship_lines = False
                rv3d = space.region_3d
                if frame_radius and rv3d and rv3d.view_distance < frame_radius * 0.25:
                    rv3d.view_location = Vector((0.0, 0.0, 0.0))
                    rv3d.view_distance = frame_radius * 2.8

    if apply_clipping:
        scene = getattr(context, "scene", None) or bpy.context.scene
        if scene and scene.camera and scene.camera.data:
            scene.camera.data.clip_start = props.viewport_clip_start
            scene.camera.data.clip_end = props.viewport_clip_end


def _create_or_update_sector_border(scene, props, combined_name, radius_m):
    col = _get_or_create_collection(scene, combined_name)
    sector_obj = bpy.data.objects.get(combined_name)
    if sector_obj is not None and (sector_obj.type != 'MESH' or not sector_obj.get("x4sc_sector_border")):
        sector_obj = None

    if sector_obj is not None:
        mesh = sector_obj.data
    else:
        mesh = bpy.data.meshes.new(f"{combined_name}_Mesh")
        sector_obj = bpy.data.objects.new(combined_name, mesh)
        col.objects.link(sector_obj)

    r_out = _build_hex_border_mesh(mesh, radius_m)

    if sector_obj.name not in col.objects:
        col.objects.link(sector_obj)
    sector_obj.location = (0.0, 0.0, 0.0)
    sector_obj.rotation_euler = (0.0, 0.0, 0.0)
    sector_obj.scale = (1.0, 1.0, 1.0)
    sector_obj["x4sc_sector_border"] = True
    sector_obj["x4sc_sector_radius_m"] = radius_m
    sector_obj["x4sc_cluster_name"] = _sanitize_identifier(props.cluster_name or "")
    sector_obj["x4sc_sector_name"] = _sanitize_identifier(props.sector_name or "")
    sector_obj.display_type = 'SOLID'
    sector_obj.show_wire = True

    mat = _get_or_create_border_material()
    if not sector_obj.data.materials:
        sector_obj.data.materials.append(mat)
    else:
        sector_obj.data.materials[0] = mat
    return col, sector_obj, r_out


class X4SC_OT_CreateSectorLayout(bpy.types.Operator):
    bl_idname = "x4sc.create_sector_layout"
    bl_label = "Create Sector Layout"
    bl_description = "Creates the named Sector collection, 50m x 1000m hexagonal border mesh, and default _Zone_001 child"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        scene["x4_scene_type"] = "sector"
        if hasattr(scene, "x4_current_macro_class"):
            scene.x4_current_macro_class = "sector"
        props = scene.x4sc_props

        combined_name = get_combined_sector_name(props)
        radius_m = props.sector_size_km * 1000.0
        col, sector_obj, r_out = _create_or_update_sector_border(scene, props, combined_name, radius_m)

        created_zone = None
        if not get_sector_zones(sector_obj):
            z_name = suggest_next_zone_name(sector_obj.name, sector_obj=sector_obj)
            created_zone = _create_zone_empty(
                sector_obj=sector_obj,
                collection=col,
                zone_name=z_name,
                world_location=sector_obj.matrix_world.translation,
                display_size=props.zone_display_size,
            )

        refresh_zone_name_suggestion(scene, sector_obj=sector_obj)

        apply_sector_viewport_settings(context, props, frame_radius=r_out, apply_clipping=False)

        bpy.ops.object.select_all(action='DESELECT')
        sector_obj.select_set(True)
        context.view_layer.objects.active = sector_obj

        zone_note = f" + {created_zone.name}" if created_zone else ""
        self.report(
            {'INFO'},
            f"Sector '{combined_name}' ready ({props.sector_size_km:.1f} km inner radius, 50m x 1000m){zone_note}."
        )
        return {'FINISHED'}


class X4SC_OT_CreateZone(bpy.types.Operator):
    bl_idname = "x4sc.create_zone"
    bl_label = "Create Zone"
    bl_description = "Creates a new Zone Empty parented as a child under the current Sector (without dashed lines)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        scene["x4_scene_type"] = "sector"
        if hasattr(scene, "x4_current_macro_class"):
            scene.x4_current_macro_class = "sector"
        props = scene.x4sc_props
        sector_obj = find_target_sector_object(context)
        if sector_obj is None:
            self.report({'WARNING'}, "No Sector found. Please click 'Create Sector Layout' first.")
            return {'CANCELLED'}

        col = sector_obj.users_collection[0] if sector_obj.users_collection else _get_or_create_collection(scene, sector_obj.name)
        candidate_name = _sanitize_identifier(props.zone_custom_name or "")
        m_auto = re.match(r"^Zone\d+_(.+)$", candidate_name, re.IGNORECASE)
        if m_auto and m_auto.group(1).lower() != sector_obj.name.lower():
            candidate_name = ""

        zone_name = _next_zone_name(sector_obj, candidate_name)
        world_loc = scene.cursor.location.copy() if props.zone_at_cursor else sector_obj.matrix_world.translation.copy()

        z_obj = _create_zone_empty(
            sector_obj=sector_obj,
            collection=col,
            zone_name=zone_name,
            world_location=world_loc,
            display_size=props.zone_display_size,
        )
        _disable_relationship_lines(context)
        refresh_zone_name_suggestion(scene, sector_obj=sector_obj)

        bpy.ops.object.select_all(action='DESELECT')
        z_obj.select_set(True)
        context.view_layer.objects.active = z_obj
        self.report({'INFO'}, f"Created zone '{z_obj.name}' as child of '{sector_obj.name}'.")
        return {'FINISHED'}


class X4SC_OT_RefreshZoneSuggestion(bpy.types.Operator):
    bl_idname = "x4sc.refresh_zone_suggestion"
    bl_label = "Suggest Next Zone Name"
    bl_description = "Updates Next Zone Name to the next free ZoneXXX_<Sector> identifier"

    def execute(self, context):
        sector_obj = find_target_sector_object(context)
        suggestion = refresh_zone_name_suggestion(context.scene, sector_obj=sector_obj)
        self.report({'INFO'}, f"Next suggested zone: {suggestion}")
        return {'FINISHED'}


class X4SC_OT_SelectZone(bpy.types.Operator):
    bl_idname = "x4sc.select_zone"
    bl_label = "Select Zone"
    bl_description = "Selects this zone in the viewport and Outliner"

    zone_name: StringProperty()

    def execute(self, context):
        z_obj = bpy.data.objects.get(self.zone_name)
        if z_obj is None:
            return {'CANCELLED'}
        bpy.ops.object.select_all(action='DESELECT')
        z_obj.select_set(True)
        context.view_layer.objects.active = z_obj
        return {'FINISHED'}


class X4SC_OT_ApplyViewportSettings(bpy.types.Operator):
    bl_idname = "x4sc.apply_viewport_settings"
    bl_label = "Apply Viewport Settings"
    bl_description = "Applies sector clipping distances to all 3D Viewports and the active camera"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        apply_sector_viewport_settings(context, context.scene.x4sc_props)
        self.report({'INFO'}, "Sector viewport clipping applied.")
        return {'FINISHED'}


class X4SC_OT_SetPreviewShading(bpy.types.Operator):
    bl_idname = "x4sc.set_preview_shading"
    bl_label = "Nebula Preview Mode (Material)"
    bl_description = "Toggles 3D Viewports between Material Preview (for volumetric-style nebula shaders) and Solid mode"

    def execute(self, context):
        wm = getattr(context, "window_manager", None) or bpy.context.window_manager
        target_mode = 'MATERIAL'
        for win in wm.windows:
            if not win.screen:
                continue
            for area in win.screen.areas:
                if area.type == 'VIEW_3D':
                    for sp in area.spaces:
                        if sp.type == 'VIEW_3D':
                            if sp.shading.type == 'MATERIAL':
                                target_mode = 'SOLID'
                            break
        for win in wm.windows:
            if not win.screen:
                continue
            for area in win.screen.areas:
                if area.type == 'VIEW_3D':
                    for sp in area.spaces:
                        if sp.type == 'VIEW_3D':
                            sp.shading.type = target_mode
        self.report({'INFO'}, f"3D Viewport shading set to {target_mode}.")
        return {'FINISHED'}


def _x4_quat_to_blender_euler(quat_x4):
    qw, qx, qy, qz = quat_x4
    return Quaternion((qw, -qx, -qz, -qy)).normalized().to_euler('XYZ')


def _x4_tangent_to_blender_euler(tangent_x4):
    tx, ty, tz = tangent_x4
    vec = Vector((tx, tz, ty))
    if vec.length < 1e-6:
        return Vector((0.0, 0.0, 0.0))
    return vec.normalized().to_track_quat('Y', 'Z').to_euler('XYZ')


def _spawn_imported_connection(scene, col, z_obj, gconn_name, loc_b, rot_euler_b, kind, gmacro, link):
    from . import object_tools
    conn_obj = bpy.data.objects.new(gconn_name, None)
    conn_obj.empty_display_type = 'PLAIN_AXES'
    conn_obj.empty_display_size = 500.0
    conn_obj.x4sc_gate.is_gate_connection = True
    conn_obj["x4sc_orig_gate_conn"] = gconn_name
    conn_obj["x4sc_had_imported_link"] = bool(link)
    col.objects.link(conn_obj)
    conn_obj.parent = z_obj
    conn_obj.location = Vector(loc_b)
    conn_obj.rotation_euler = rot_euler_b
    conn_obj.scale = (1.0, 1.0, 1.0)

    gate_obj = object_tools.spawn_dummy_object(
        scene=scene,
        kind=kind,
        world_location=(0.0, 0.0, 0.0),
        name_prefix=gmacro,
        parent_obj=conn_obj,
        collection=col,
        blender_naming=True,
        local_location=(0.0, 0.0, 0.0),
    )
    gate_obj.rotation_euler = (0.0, 0.0, 0.0)
    gate_obj.scale = (1.0, 1.0, 1.0)

    if link:
        xg = conn_obj.x4sc_gate
        try:
            xg.target_cluster = link["target_cluster_macro"]
            xg.target_sector = link["target_sector_macro"]
            xg.target_zone = link["target_zone_macro"]
        except Exception:
            pass
        xg.target_cluster_macro = link["target_cluster_macro"]
        xg.target_sector_macro = link["target_sector_macro"]
        xg.target_zone_macro = link["target_zone_macro"]
        xg.target_cluster_conn = link["target_cluster_conn"]
        xg.target_sector_conn = link["target_sector_conn"]
        xg.target_zone_conn = link["target_zone_conn"]
        xg.target_gate_conn = link["target_gate_conn"]
    return conn_obj


class X4SC_OT_ImportSector(bpy.types.Operator):
    bl_idname = "x4sc.import_sector"
    bl_label = "Import Sector"
    bl_description = "Imports the selected Sector's Zones, Gates/Accelerators, Superhighways, and visual Regions"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        scene = getattr(context, "scene", None)
        props = getattr(scene, "x4sc_props", None) if scene else None
        if props is None:
            return False
        return (
            bool(props.import_cluster) and props.import_cluster != "__NONE__"
            and bool(props.import_sector) and props.import_sector != "__NONE__"
        )

    def execute(self, context):
        from . import spline_tools
        from . import universe_index
        scene = context.scene
        scene["x4_scene_type"] = "sector"
        if hasattr(scene, "x4_current_macro_class"):
            scene.x4_current_macro_class = "sector"
        props = scene.x4sc_props

        cluster_macro = props.import_cluster
        sector_macro = props.import_sector
        cluster_id = universe_index._strip_macro_suffix(cluster_macro)
        sector_id = universe_index._strip_macro_suffix(sector_macro)

        props.cluster_name = cluster_id
        if sector_id.lower().startswith(cluster_id.lower() + "_"):
            props.sector_name = sector_id[len(cluster_id) + 1:]
        else:
            props.sector_name = sector_id

        combined_name = get_combined_sector_name(props)
        radius_m = max(1000.0, float(props.sector_size_km or 200.0) * 1000.0)
        col, sector_obj, r_out = _create_or_update_sector_border(scene, props, combined_name, radius_m)

        imp = universe_index.get_sector_import_data(scene, sector_macro)
        existing_zones = {ch.name: ch for ch in get_sector_zones(sector_obj)}

        zone_count = 0
        gate_count = 0
        sh_count = 0
        for zd in imp["zones"]:
            zone_name = universe_index._strip_macro_suffix(zd["zone_macro"])
            z_pos = zd["pos_b"]
            z_rot = _x4_quat_to_blender_euler(zd["quat_x4"])

            z_obj = existing_zones.get(zone_name)
            if z_obj is not None:
                z_obj.location = Vector(z_pos)
                z_obj.rotation_euler = z_rot
            else:
                z_obj = _create_zone_empty(
                    sector_obj=sector_obj,
                    collection=col,
                    zone_name=zone_name,
                    world_location=sector_obj.matrix_world @ Vector(z_pos),
                    display_size=props.zone_display_size,
                )
                z_obj.location = Vector(z_pos)
                z_obj.rotation_euler = z_rot
            z_obj["x4sc_zone_conn"] = zd["zone_conn"]
            z_obj["x4sc_zone_macro"] = zd["zone_macro"]
            zone_count += 1

            existing_conns = {ch.name: ch for ch in z_obj.children if ch.x4sc_gate.is_gate_connection}
            for gd in zd["gates"]:
                gconn_name = gd["gate_conn"]
                if gconn_name in existing_conns:
                    continue
                gmacro = gd["gate_macro"]
                kind = 'ACCELERATOR' if "accelerator" in gmacro.lower() else 'GATE'
                _spawn_imported_connection(
                    scene=scene,
                    col=col,
                    z_obj=z_obj,
                    gconn_name=gconn_name,
                    loc_b=gd["pos_b"],
                    rot_euler_b=_x4_quat_to_blender_euler(gd["quat_x4"]),
                    kind=kind,
                    gmacro=gmacro,
                    link=gd.get("existing_link"),
                )
                gate_count += 1

            for shd in zd.get("sh_endpoints", []):
                gconn_name = shd["gate_conn"]
                if gconn_name in existing_conns:
                    continue
                _spawn_imported_connection(
                    scene=scene,
                    col=col,
                    z_obj=z_obj,
                    gconn_name=gconn_name,
                    loc_b=(0.0, 0.0, 0.0),
                    rot_euler_b=_x4_tangent_to_blender_euler(shd["tangent_x4"]),
                    kind=shd["kind"],
                    gmacro=shd["gate_macro"],
                    link=shd.get("existing_link"),
                )
                sh_count += 1

        region_count = spline_tools.import_sector_regions(
            scene=scene,
            sector_obj=sector_obj,
            region_entries=imp.get("regions", []),
        )

        refresh_zone_name_suggestion(scene, sector_obj=sector_obj)
        apply_sector_viewport_settings(context, props, frame_radius=r_out, apply_clipping=False)
        _disable_relationship_lines(context)

        from . import cluster_backdrop
        backdrop_note = ""
        if props.load_backdrop_on_import or cluster_backdrop.has_loaded_backdrop(scene):
            ok_bd, msg_bd = cluster_backdrop.load_cluster_backdrop_for_sector(
                context, cluster_macro=cluster_macro, sector_macro=sector_macro
            )
            if ok_bd:
                backdrop_note = " + Cluster Backdrop"
            else:
                print(f"[X4 Sector Customizer] Cluster Backdrop note: {msg_bd}")
        elif cluster_backdrop.find_existing_native_cluster_objects(scene) and not cluster_backdrop.is_native_cluster_anticlip_active(scene):
            auto_k, _ = cluster_backdrop._compute_optimal_k(
                cluster_backdrop.find_existing_native_cluster_objects(scene),
                sector_obj.matrix_world.to_translation(),
                sector_radius_m=radius_m,
            )
            props.backdrop_scale = auto_k
            cluster_backdrop.apply_native_cluster_anticlip(scene, auto_k, context=context)
            backdrop_note = f" + Anti-Clip ({auto_k:.4f}x)"

        bpy.ops.object.select_all(action='DESELECT')
        sector_obj.select_set(True)
        context.view_layer.objects.active = sector_obj

        self.report(
            {'INFO'},
            f"Imported Sector '{combined_name}' ({zone_count} Zone(s), {gate_count} Gate(s), {sh_count} Superhighway(s), {region_count} Region(s)){backdrop_note}.",
        )
        return {'FINISHED'}


classes = (
    X4SC_OT_CreateSectorLayout,
    X4SC_OT_ImportSector,
    X4SC_OT_CreateZone,
    X4SC_OT_RefreshZoneSuggestion,
    X4SC_OT_SelectZone,
    X4SC_OT_ApplyViewportSettings,
    X4SC_OT_SetPreviewShading,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

