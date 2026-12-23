import re
import bpy
from mathutils import Vector


_COLLISION_RE = re.compile(r"(?:^|[_\-\.\s])(?:collision|colmesh|collider|phys)(?:$|[_\-\.\s\d])", re.IGNORECASE)
_WRECK_RE = re.compile(r"(?:^|[_\-\.\s])wreck(?:$|[_\-\.\s\d])", re.IGNORECASE)
_JOLT_HULL_RE = re.compile(r"(?:_hull_\d+$|_hull$|_cutout)", re.IGNORECASE)
_LOD_RE = re.compile(r"(?:^|[_\-\.\s])lod([0-9]+)(?:$|[_\-\.\s])", re.IGNORECASE)
_DUP_SUFFIX_RE = re.compile(r"^(.*)\.\d{3,}$")
_FX_OBJ_RE = re.compile(
    r"(?:^|[_\-\.\s])(?:fx|lightcone|decal|tailnumber|idcode|licence|license|"
    r"hologram|holo|shield|flame|exhaust|trail|laser|flare|navlight|poslight|"
    r"waypoint|blocker|dummy)(?:$|[_\-\.\s\d])",
    re.IGNORECASE,
)

_NON_OCCLUDING_MAT_TOKENS = (
    "tinted_glass",
    "cockpitglass",
    "_glass",
    "glass_",
    "lightcone",
    "distortion",
    "effects_layered_unlit",
    "simple_unlit",
    "simple_hdr_out",
    "tailnumber",
    "paint_idcode",
    "idcode",
    "_fx_",
    ".fx_",
    "_fx.",
    "p1_fx",
    "p2_fx",
    "p1_trail",
    "p1_star",
    "holo",
    "decal",
)


def strip_blender_numeric_suffix(name):
    if not name:
        return ""
    m = _DUP_SUFFIX_RE.match(name)
    return m.group(1) if m else name


def extract_lod_index(name):
    if not name:
        return None
    clean = strip_blender_numeric_suffix(name)
    m = _LOD_RE.search(clean)
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            return None
    return None


def _object_collection_names(obj):
    names = []
    try:
        for col in obj.users_collection:
            if col and col.name:
                names.append(col.name)
    except Exception:
        pass
    return names


def is_x4_collision_or_wreck(obj):
    col_names = _object_collection_names(obj)
    for cn in col_names:
        cn_clean = strip_blender_numeric_suffix(cn).strip().lower()
        if cn_clean in {"hulls", "hull_cutouts"}:
            return True

    check_names = [obj.name]
    if obj.data is not None:
        check_names.append(obj.data.name)
    if obj.parent is not None:
        check_names.append(obj.parent.name)

    for nm in check_names:
        clean = strip_blender_numeric_suffix(nm)
        if _JOLT_HULL_RE.search(clean):
            return True

    check_names.extend(col_names)
    for nm in check_names:
        clean = strip_blender_numeric_suffix(nm)
        if _COLLISION_RE.search(clean) or _WRECK_RE.search(clean):
            return True
    return False


def is_x4_fx_or_glass_object(obj):
    check_names = [obj.name]
    if obj.data is not None:
        check_names.append(obj.data.name)
    check_names.extend(_object_collection_names(obj))

    for nm in check_names:
        clean = strip_blender_numeric_suffix(nm)
        if _FX_OBJ_RE.search(clean):
            return True

    mesh = getattr(obj, "data", None)
    if mesh is None or not hasattr(mesh, "materials") or len(mesh.materials) == 0:
        return False

    valid_mats = [m for m in mesh.materials if m is not None]
    if not valid_mats:
        return False

    non_solid_count = 0
    for mat in valid_mats:
        mname = mat.name.lower()
        blend = getattr(mat, "blend_method", "OPAQUE")
        if blend in {"BLEND", "ADD", "MULTIPLY"}:
            non_solid_count += 1
            continue
        if any(tok in mname for tok in _NON_OCCLUDING_MAT_TOKENS):
            non_solid_count += 1

    return non_solid_count == len(valid_mats)


def detect_target_lod_tier(target_objs):
    tiers = []
    for obj in target_objs:
        lvl = extract_lod_index(obj.name)
        if lvl is None and obj.data is not None:
            lvl = extract_lod_index(obj.data.name)
        if lvl is None:
            for cname in _object_collection_names(obj):
                lvl = extract_lod_index(cname)
                if lvl is not None:
                    break
        if lvl is not None:
            tiers.append(lvl)
    if not tiers:
        return 0
    return min(tiers)


def is_mismatched_lod(obj, target_lod_tier=0):
    lvl = extract_lod_index(obj.name)
    if lvl is None and obj.data is not None:
        lvl = extract_lod_index(obj.data.name)
    if lvl is None:
        for cname in _object_collection_names(obj):
            lvl = extract_lod_index(cname)
            if lvl is not None:
                break
    if lvl is None:
        return False
    return lvl != target_lod_tier


def compute_world_aabb(objs):
    min_v = Vector((1e18, 1e18, 1e18))
    max_v = Vector((-1e18, -1e18, -1e18))
    valid = False
    for obj in objs:
        try:
            mw = obj.matrix_world
            for corner in obj.bound_box:
                wc = mw @ Vector(corner)
                min_v.x = min(min_v.x, wc.x)
                min_v.y = min(min_v.y, wc.y)
                min_v.z = min(min_v.z, wc.z)
                max_v.x = max(max_v.x, wc.x)
                max_v.y = max(max_v.y, wc.y)
                max_v.z = max(max_v.z, wc.z)
                valid = True
        except Exception:
            continue
    if not valid:
        return None, None
    return min_v, max_v


def _aabbs_overlap_with_margin(min_a, max_a, min_b, max_b, margin):
    return (
        (min_b.x <= max_a.x + margin and max_b.x >= min_a.x - margin)
        and (min_b.y <= max_a.y + margin and max_b.y >= min_a.y - margin)
        and (min_b.z <= max_a.z + margin and max_b.z >= min_a.z - margin)
    )


def get_target_mesh_objects(context):
    if context is None:
        return [], False

    act = getattr(context, "active_object", None)
    if act is not None and act.type == 'MESH' and act.mode == 'EDIT':
        raw_objs = list(getattr(context, "objects_in_mode_unique_data", None) or [act])
        objs = [
            o for o in raw_objs
            if o is not None and o.type == 'MESH' and o.data is not None and o.data.library is None
        ]
        if not objs and act.data is not None and act.data.library is None:
            objs = [act]
        return objs, True

    sel = [
        o for o in (getattr(context, "selected_objects", None) or [])
        if o is not None and o.type == 'MESH' and o.data is not None and o.data.library is None
    ]
    if act is not None and act.type == 'MESH' and act.data is not None and act.data.library is None:
        if act in sel:
            sel.remove(act)
            sel.insert(0, act)
        elif not sel:
            sel.append(act)

    unique_objs = []
    seen_meshes = set()
    for o in sel:
        if o.data.name not in seen_meshes:
            seen_meshes.add(o.data.name)
            unique_objs.append(o)
    return unique_objs, False


def resolve_occluder_objects(
    context,
    target_objs,
    scope='SMART_SCENE',
    ignore_x4_helpers=True,
    ignore_glass_fx=True,
):
    target_set = set(target_objs)
    if scope == 'SELF_ONLY':
        return list(target_objs), 0

    target_lod = detect_target_lod_tier(target_objs)
    target_stems = {strip_blender_numeric_suffix(o.name).lower() for o in target_objs}
    t_min, t_max = compute_world_aabb(target_objs)
    t_margin = ((t_max - t_min).length * 0.05) if (t_min is not None and t_max is not None) else 10.0

    skipped = 0
    occluders = []

    if scope == 'SELECTED':
        candidates = list(getattr(context, "selected_objects", None) or target_objs)
    else:
        view_layer = getattr(context, "view_layer", None)
        candidates = list(view_layer.objects) if view_layer is not None else list(context.scene.objects)

    for obj in candidates:
        if obj is None or obj.type != 'MESH' or obj.data is None:
            continue
        if len(obj.data.polygons) == 0 and len(obj.data.vertices) == 0:
            continue

        if obj in target_set:
            occluders.append(obj)
            continue

        try:
            if not obj.visible_get():
                continue
        except Exception:
            if obj.hide_get():
                continue

        if getattr(obj, "display_type", "TEXTURED") in {"BOUNDS", "WIRE"}:
            skipped += 1
            continue

        if ignore_x4_helpers:
            if is_x4_collision_or_wreck(obj) or is_mismatched_lod(obj, target_lod):
                skipped += 1
                continue

            if scope == 'SMART_SCENE':
                cand_stem = strip_blender_numeric_suffix(obj.name).lower()
                if cand_stem in target_stems:
                    skipped += 1
                    continue

        if ignore_glass_fx and is_x4_fx_or_glass_object(obj):
            skipped += 1
            continue

        if scope == 'SMART_SCENE' and t_min is not None and t_max is not None:
            c_min, c_max = compute_world_aabb([obj])
            if c_min is not None and not _aabbs_overlap_with_margin(t_min, t_max, c_min, c_max, t_margin):
                skipped += 1
                continue

        occluders.append(obj)

    return occluders, skipped


def estimate_auto_ao_distance(objs):
    min_v, max_v = compute_world_aabb(objs)
    if min_v is None or max_v is None:
        return 10.0

    diag = max((max_v - min_v).length, 1e-3)
    dist = 0.11 * diag
    if dist >= 10.0:
        return round(min(2500.0, dist), 1)
    return round(max(0.10, dist), 2)


def estimate_auto_noise_scale(objs):
    min_v, max_v = compute_world_aabb(objs)
    if min_v is None or max_v is None:
        return 5.0
    diag = max((max_v - min_v).length, 1e-3)
    scale = 0.035 * diag
    if scale >= 10.0:
        return round(min(1000.0, scale), 1)
    return round(max(0.15, scale), 2)

