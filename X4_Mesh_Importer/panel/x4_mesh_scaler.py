import bpy
import math
import re
from mathutils import Matrix, Vector, Quaternion
from .. import x4_mod_paths

UI_CATEGORY = x4_mod_paths.MESH_UI_CATEGORY


def is_preview_or_ignored_object(obj, allow_cameras=False):
    if obj is None:
        return True
    if obj.get("x4_is_preview"):
        return True
    if obj.name.startswith("x4_star_preview") or obj.name.startswith("x4_sun_preview"):
        return True
    if obj.type == 'CAMERA' and not allow_cameras:
        return True
    if obj.type == 'LIGHT' and obj.parent is None:
        l_data = getattr(obj, "data", None)
        if l_data and getattr(l_data, "type", "") == 'SUN':
            col_names = {c.name.lower() for c in obj.users_collection}
            if "lights" not in col_names and "small stars" not in col_names:
                return True
    return False


def parse_x4_object_identity(obj):
    raw_name = obj.name
    suffix_match = re.search(r'\.(\d+)$', raw_name)
    instance = suffix_match.group(1) if suffix_match else "000"
    clean = re.sub(r'\.\d+$', '', raw_name)

    lod_m = re.search(r'\.lod(\d+)$', clean, flags=re.IGNORECASE)
    if lod_m:
        lod_lvl = int(lod_m.group(1))
        core = clean[:lod_m.start()]
        if lod_lvl > 0:
            return {
                "core": core,
                "core_key": core.lower(),
                "core_norm": core.lower().replace("-", "_"),
                "instance": instance,
                "aux_type": 'LOD',
                "lod_level": lod_lvl,
            }
        return {
            "core": core,
            "core_key": core.lower(),
            "core_norm": core.lower().replace("-", "_"),
            "instance": instance,
            "aux_type": None,
            "lod_level": 0,
        }

    wreck_m = re.search(r'(\.wreck|_wreck)$', clean, flags=re.IGNORECASE)
    if wreck_m:
        core = clean[:wreck_m.start()]
        return {
            "core": core,
            "core_key": core.lower(),
            "core_norm": core.lower().replace("-", "_"),
            "instance": instance,
            "aux_type": 'WRECK',
            "lod_level": 0,
        }

    col_m = re.search(r'\.col$', clean, flags=re.IGNORECASE)
    if col_m:
        core = clean[:col_m.start()]
        return {
            "core": core,
            "core_key": core.lower(),
            "core_norm": core.lower().replace("-", "_"),
            "instance": instance,
            "aux_type": 'COL',
            "lod_level": 0,
        }

    hull_m = re.match(r'^(.+?)_hull(?:_(\d+))?$', clean, flags=re.IGNORECASE)
    if hull_m:
        core = hull_m.group(1)
        return {
            "core": core,
            "core_key": core.lower(),
            "core_norm": core.lower().replace("-", "_"),
            "instance": instance,
            "aux_type": 'HULL',
            "lod_level": 0,
        }

    col_names_lower = {c.name.lower() for c in obj.users_collection}
    if obj.type == 'MESH' and obj.parent is None:
        if "hulls" in col_names_lower:
            return {
                "core": clean,
                "core_key": clean.lower(),
                "core_norm": clean.lower().replace("-", "_"),
                "instance": instance,
                "aux_type": 'HULL',
                "lod_level": 0,
            }
        if "collisions" in col_names_lower:
            return {
                "core": clean,
                "core_key": clean.lower(),
                "core_norm": clean.lower().replace("-", "_"),
                "instance": instance,
                "aux_type": 'COL',
                "lod_level": 0,
            }

    return {
        "core": clean,
        "core_key": clean.lower(),
        "core_norm": clean.lower().replace("-", "_"),
        "instance": instance,
        "aux_type": None,
        "lod_level": 0,
    }


def _collect_object_actions(obj):
    actions = []
    ad = getattr(obj, "animation_data", None)
    if ad:
        if ad.action:
            actions.append(ad.action)
        for tr in ad.nla_tracks:
            for st in tr.strips:
                if st.action:
                    actions.append(st.action)
    data = getattr(obj, "data", None)
    data_ad = getattr(data, "animation_data", None) if data else None
    if data_ad:
        if data_ad.action:
            actions.append(data_ad.action)
        for tr in data_ad.nla_tracks:
            for st in tr.strips:
                if st.action:
                    actions.append(st.action)
    return actions


def object_has_scale_animation(obj):
    ad = getattr(obj, "animation_data", None)
    if not ad:
        return False
    if ad.action:
        for fc in ad.action.fcurves:
            if fc.data_path == "scale":
                return True
    for tr in ad.nla_tracks:
        for st in tr.strips:
            if st.action:
                for fc in st.action.fcurves:
                    if fc.data_path == "scale":
                        return True
    return False


def object_has_transform_animation(obj):
    ad = getattr(obj, "animation_data", None)
    if not ad:
        return False
    actions = []
    if ad.action:
        actions.append(ad.action)
    for tr in ad.nla_tracks:
        for st in tr.strips:
            if st.action:
                actions.append(st.action)
    for act in actions:
        for fc in act.fcurves:
            if fc.data_path in ("location", "rotation_euler", "rotation_quaternion", "scale"):
                return True
    return False


def _get_object_basis_quat(obj):
    rmode = obj.rotation_mode
    if rmode == 'QUATERNION':
        q = obj.rotation_quaternion.copy()
    elif rmode == 'AXIS_ANGLE':
        aa = obj.rotation_axis_angle
        q = Quaternion(Vector((aa[1], aa[2], aa[3])), aa[0])
    else:
        q = obj.rotation_euler.to_quaternion()

    dq = obj.delta_rotation_quaternion.copy() if rmode == 'QUATERNION' else obj.delta_rotation_euler.to_quaternion()
    return q, dq


def _set_object_rotation_from_quat(obj, quat):
    rmode = obj.rotation_mode
    if rmode == 'QUATERNION':
        obj.rotation_quaternion = quat
    elif rmode == 'AXIS_ANGLE':
        axis, angle = quat.to_axis_angle()
        obj.rotation_axis_angle = (angle, axis.x, axis.y, axis.z)
    else:
        obj.rotation_euler = quat.to_euler(rmode)


def _compute_unanimated_world_matrix(obj, memo):
    if obj in memo:
        return memo[obj]

    loc = obj.location + obj.delta_location
    q, dq = _get_object_basis_quat(obj)
    rot_mat = (q @ dq).to_matrix().to_4x4()

    if object_has_scale_animation(obj):
        sca_vec = obj.delta_scale.copy()
    else:
        sca_vec = Vector((
            obj.scale.x * obj.delta_scale.x,
            obj.scale.y * obj.delta_scale.y,
            obj.scale.z * obj.delta_scale.z,
        ))
    sca_mat = Matrix.Diagonal((sca_vec.x, sca_vec.y, sca_vec.z, 1.0))
    basis_mat = Matrix.Translation(loc) @ rot_mat @ sca_mat

    if obj.parent is not None and obj.parent_type == 'OBJECT':
        parent_mat = _compute_unanimated_world_matrix(obj.parent, memo)
        res = parent_mat @ obj.matrix_parent_inverse @ basis_mat
    else:
        res = obj.matrix_world.copy()
        if object_has_scale_animation(obj):
            p, r, _ = res.decompose()
            res = Matrix.Translation(p) @ r.to_matrix().to_4x4()

    memo[obj] = res
    return res


def discover_scale_targets(scene, selected_objects=None, scope='SCENE'):
    scene_objs = list(scene.objects) if scene else []
    identities = {obj: parse_x4_object_identity(obj) for obj in scene_objs}

    primary_set = set()
    aux_set = set()

    if scope == 'SCENE':
        for obj in scene_objs:
            if is_preview_or_ignored_object(obj, allow_cameras=False):
                continue
            ident = identities[obj]
            if ident["aux_type"] is not None and obj.parent is None:
                aux_set.add(obj)
            else:
                primary_set.add(obj)
    else:
        seeds = list(selected_objects or [])
        queue = list(seeds)
        visited = set()
        while queue:
            curr = queue.pop(0)
            if curr in visited or curr is None:
                continue
            visited.add(curr)
            if is_preview_or_ignored_object(curr, allow_cameras=(curr in seeds)):
                continue

            ident = identities.get(curr) or parse_x4_object_identity(curr)
            identities[curr] = ident

            if ident["aux_type"] is not None and curr.parent is None:
                aux_set.add(curr)
            else:
                primary_set.add(curr)
                for ch in curr.children:
                    if ch not in visited:
                        queue.append(ch)

        if primary_set:
            primary_exact_keys = set()
            primary_norm_keys = set()
            primary_cores_only = set()
            for p_obj in primary_set:
                if p_obj.type == 'MESH':
                    p_id = identities[p_obj]
                    primary_exact_keys.add((p_id["core_key"], p_id["instance"]))
                    primary_norm_keys.add((p_id["core_norm"], p_id["instance"]))
                    primary_cores_only.add(p_id["core_key"])
                    primary_cores_only.add(p_id["core_norm"])

            for obj in scene_objs:
                if obj in aux_set or obj in primary_set:
                    continue
                if is_preview_or_ignored_object(obj, allow_cameras=False):
                    continue
                ident = identities[obj]
                if ident["aux_type"] is None or obj.parent is not None:
                    continue
                if (
                    (ident["core_key"], ident["instance"]) in primary_exact_keys
                    or (ident["core_norm"], ident["instance"]) in primary_norm_keys
                    or ident["core_key"] in primary_cores_only
                    or ident["core_norm"] in primary_cores_only
                ):
                    aux_set.add(obj)

    main_by_exact = {}
    main_by_norm = {}
    main_by_core = {}
    for obj in scene_objs:
        ident = identities[obj]
        if ident["aux_type"] is None and obj.type == 'MESH' and not is_preview_or_ignored_object(obj):
            main_by_exact[(ident["core_key"], ident["instance"])] = obj
            main_by_norm[(ident["core_norm"], ident["instance"])] = obj
            main_by_core.setdefault(ident["core_key"], obj)
            main_by_core.setdefault(ident["core_norm"], obj)

    aux_to_main = {}
    for a_obj in aux_set:
        a_id = identities[a_obj]
        matched = (
            main_by_exact.get((a_id["core_key"], a_id["instance"]))
            or main_by_norm.get((a_id["core_norm"], a_id["instance"]))
            or main_by_core.get(a_id["core_key"])
            or main_by_core.get(a_id["core_norm"])
        )
        aux_to_main[a_obj] = matched

    primary_meshes = [o for o in primary_set if o.type == 'MESH']
    lights = [o for o in primary_set if o.type == 'LIGHT']
    empties_and_others = [o for o in primary_set if o.type not in ('MESH', 'LIGHT')]
    animated_objs = [o for o in (primary_set | aux_set) if len(_collect_object_actions(o)) > 0]
    constrained_objs = [o for o in (primary_set | aux_set) if len(getattr(o, "constraints", ())) > 0]

    return {
        "primary": primary_set,
        "auxiliaries": aux_set,
        "all_objects": primary_set | aux_set,
        "identities": identities,
        "aux_to_main": aux_to_main,
        "primary_meshes": primary_meshes,
        "lights": lights,
        "empties_and_others": empties_and_others,
        "animated_objs": animated_objs,
        "constrained_objs": constrained_objs,
    }


def compute_world_bounds(mesh_objects):
    valid = [o for o in mesh_objects if o is not None and o.type == 'MESH' and o.data is not None]
    if not valid:
        return None

    min_x = min_y = min_z = float('inf')
    max_x = max_y = max_z = float('-inf')

    for obj in valid:
        mw = obj.matrix_world
        for corner in obj.bound_box:
            wv = mw @ Vector(corner)
            if wv.x < min_x: min_x = wv.x
            if wv.y < min_y: min_y = wv.y
            if wv.z < min_z: min_z = wv.z
            if wv.x > max_x: max_x = wv.x
            if wv.y > max_y: max_y = wv.y
            if wv.z > max_z: max_z = wv.z

    b_min = Vector((min_x, min_y, min_z))
    b_max = Vector((max_x, max_y, max_z))
    return b_min, b_max, (b_max - b_min)


def detect_existing_lod_wreck_offset(identities, aux_to_main):
    by_main = {}
    for aux_obj, main_obj in aux_to_main.items():
        ident = identities[aux_obj]
        atype = ident["aux_type"]
        if atype not in ('LOD', 'WRECK'):
            continue
        key = main_obj if main_obj is not None else ident["core_key"]
        by_main.setdefault(key, []).append((aux_obj, ident))

    candidates = []

    for _, items in by_main.items():
        lods = {it[1]["lod_level"]: it[0].matrix_world.translation.x for it in items if it[1]["aux_type"] == 'LOD'}
        wrecks = [it[0].matrix_world.translation.x for it in items if it[1]["aux_type"] == 'WRECK']

        sorted_lvls = sorted(lods.keys())
        if len(sorted_lvls) >= 2:
            k1, k2 = sorted_lvls[0], sorted_lvls[1]
            d_est = (lods[k1] - lods[k2]) / float(k2 - k1)
            candidates.append(d_est)
        if wrecks and sorted_lvls:
            k1 = sorted_lvls[0]
            d_est = (wrecks[0] - lods[k1]) / float(1 + k1)
            candidates.append(d_est)

    if candidates:
        avg_d = sum(candidates) / len(candidates)
        return avg_d if abs(avg_d) > 1e-3 else 0.0

    for aux_obj, main_obj in aux_to_main.items():
        if main_obj is None or object_has_transform_animation(main_obj):
            continue
        ident = identities[aux_obj]
        ax = aux_obj.matrix_world.translation.x
        mx = main_obj.matrix_world.translation.x
        if ident["aux_type"] == 'LOD' and ident["lod_level"] > 0:
            candidates.append((mx - ax) / float(ident["lod_level"]))
        elif ident["aux_type"] == 'WRECK':
            candidates.append(ax - mx)

    if candidates:
        avg_d = sum(candidates) / len(candidates)
        return avg_d if abs(avg_d) > 1e-3 else 0.0

    for aux_obj, main_obj in aux_to_main.items():
        if main_obj is None:
            continue
        ident = identities[aux_obj]
        ax = aux_obj.matrix_world.translation.x
        mx = main_obj.matrix_world.translation.x
        if ident["aux_type"] == 'LOD' and ident["lod_level"] > 0:
            d_est = (mx - ax) / float(ident["lod_level"])
            if abs(d_est) > 1e-3:
                return d_est
        elif ident["aux_type"] == 'WRECK':
            d_est = ax - mx
            if abs(d_est) > 1e-3:
                return d_est

    return 0.0


def calculate_clean_x4_viewport_offset(main_meshes, aux_meshes):
    bounds = compute_world_bounds(main_meshes)
    if not bounds:
        return 50.0
    _, _, size_vec = bounds
    half_width = size_vec.x * 0.5

    max_extra_half_width = 0.0
    for o in aux_meshes:
        if o.type == 'MESH':
            max_extra_half_width = max(max_extra_half_width, o.dimensions.x * 0.5)

    raw_offset = half_width + max_extra_half_width + 15.0
    if raw_offset > 1000:
        step = 500
    elif raw_offset > 400:
        step = 100
    elif raw_offset > 200:
        step = 50
    elif raw_offset > 100:
        step = 25
    elif raw_offset > 50:
        step = 10
    else:
        step = 5

    return float(math.ceil(raw_offset / step) * step)


def _scale_fcurve_values(fcurve, factor):
    snapshots = []
    for kp in fcurve.keyframe_points:
        snapshots.append((
            kp.co[0],
            kp.co[1],
            kp.handle_left[0],
            kp.handle_left[1],
            kp.handle_right[0],
            kp.handle_right[1],
            kp.handle_left_type,
            kp.handle_right_type,
            kp.interpolation,
        ))

    for kp, snap in zip(fcurve.keyframe_points, snapshots):
        cx, cy, hlx, hly, hrx, hry, hlt, hrt, interp = snap
        if interp == 'BEZIER' and hlt in ('FREE', 'ALIGNED'):
            kp.handle_left_type = 'FREE'
        if interp == 'BEZIER' and hrt in ('FREE', 'ALIGNED'):
            kp.handle_right_type = 'FREE'

        kp.co = (cx, factor * cy)
        kp.handle_left = (hlx, factor * hly)
        kp.handle_right = (hrx, factor * hry)

        kp.handle_left_type = hlt
        kp.handle_right_type = hrt
        kp.interpolation = interp

    fcurve.update()


def _scale_action_location_curves(action, factor, bone_factor=None):
    scaled_count = 0
    for fc in action.fcurves:
        dp = fc.data_path
        if dp == "location" and fc.array_index in (0, 1, 2):
            if abs(factor - 1.0) > 1e-7:
                _scale_fcurve_values(fc, factor)
                scaled_count += 1
        elif bone_factor is not None and dp.endswith('.location') and dp.startswith('pose.bones['):
            if abs(bone_factor - 1.0) > 1e-7:
                _scale_fcurve_values(fc, bone_factor)
                scaled_count += 1
    return scaled_count


def _scale_light_action_energy_curves(action, watt_factor):
    scaled_count = 0
    for fc in action.fcurves:
        if fc.data_path == "energy":
            _scale_fcurve_values(fc, watt_factor)
            scaled_count += 1
    return scaled_count


def _matrix_diff_norm(m1, m2):
    total = 0.0
    for r in range(len(m1)):
        for c in range(len(m1[r])):
            d = m1[r][c] - m2[r][c]
            total += d * d
    return math.sqrt(total)


def _matrix_key(mat3, digits=6):
    return tuple(round(mat3[r][c], digits) for r in range(3) for c in range(3))


def _transform_mesh_datablock(mesh, linear_3x3, factor_for_skin=1.0):
    if len(mesh.vertices) == 0:
        return

    has_custom = getattr(mesh, "has_custom_normals", False)
    saved_loop_normals = None
    if has_custom and len(mesh.loops) > 0:
        try:
            mesh.calc_normals_split()
        except AttributeError:
            pass
        saved_loop_normals = [l.normal.copy() for l in mesh.loops]

    det = linear_3x3.determinant()
    for v in mesh.vertices:
        v.co = linear_3x3 @ v.co

    for sk in getattr(mesh.shape_keys, "key_blocks", ()) if mesh.shape_keys else ():
        for elem in sk.data:
            elem.co = linear_3x3 @ elem.co

    if getattr(mesh, "skin_vertices", None):
        for sv_layer in mesh.skin_vertices:
            for sv in sv_layer.data:
                sv.radius = (sv.radius[0] * factor_for_skin, sv.radius[1] * factor_for_skin)

    if det < 0.0:
        mesh.flip_normals()

    mesh.update()

    if saved_loop_normals is not None:
        s0 = linear_3x3.col[0].length
        is_uniform_pos = (
            det > 0.0
            and s0 > 1e-8
            and _matrix_diff_norm(linear_3x3, Matrix.Scale(s0, 3)) < 1e-5 * s0
        )
        if is_uniform_pos:
            new_normals = saved_loop_normals
        else:
            inv_t = linear_3x3.inverted_safe().transposed()
            sign = -1.0 if det < 0.0 else 1.0
            new_normals = []
            for n in saved_loop_normals:
                tn = inv_t @ (sign * n)
                if tn.length > 1e-12:
                    tn.normalize()
                else:
                    tn = Vector((0.0, 0.0, 1.0))
                new_normals.append(tn)

        try:
            mesh.use_auto_smooth = True
        except AttributeError:
            pass
        mesh.normals_split_custom_set(new_normals)
        mesh.update()


def _scale_object_constraints(constraints, factor):
    count = 0
    for con in constraints:
        ctype = con.type
        if ctype == 'LIMIT_LOCATION':
            con.min_x *= factor
            con.max_x *= factor
            con.min_y *= factor
            con.max_y *= factor
            con.min_z *= factor
            con.max_z *= factor
            count += 1
        elif ctype == 'LIMIT_DISTANCE':
            con.distance *= factor
            count += 1
        elif ctype == 'STRETCH_TO':
            con.rest_length *= factor
            count += 1
        elif ctype == 'FLOOR':
            con.offset *= factor
            count += 1
        elif ctype == 'TRANSFORM':
            if getattr(con, "map_from", "") == 'LOCATION':
                con.from_min_x *= factor
                con.from_max_x *= factor
                con.from_min_y *= factor
                con.from_max_y *= factor
                con.from_min_z *= factor
                con.from_max_z *= factor
            if getattr(con, "map_to", "") == 'LOCATION':
                con.to_min_x *= factor
                con.to_max_x *= factor
                con.to_min_y *= factor
                con.to_max_y *= factor
                con.to_min_z *= factor
                con.to_max_z *= factor
            count += 1
        elif ctype == 'ACTION':
            if getattr(con, "transform_channel", "").startswith('LOCATION'):
                con.min *= factor
                con.max *= factor
                count += 1
        elif ctype == 'CHILD_OF':
            inv_m = con.inverse_matrix.copy()
            inv_m.translation *= factor
            con.inverse_matrix = inv_m
            count += 1
    return count


def _scale_object_modifiers(obj, factor):
    count = 0
    for mod in getattr(obj, "modifiers", ()):
        mtype = mod.type
        if mtype == 'SOLIDIFY':
            mod.thickness *= factor
            count += 1
        elif mtype == 'BEVEL':
            if getattr(mod, "offset_type", 'OFFSET') != 'PERCENT':
                mod.width *= factor
                count += 1
        elif mtype == 'ARRAY':
            if getattr(mod, "use_constant_offset", False):
                mod.constant_offset_displace *= factor
            if hasattr(mod, "merge_threshold"):
                mod.merge_threshold *= factor
            count += 1
        elif mtype == 'MIRROR':
            if hasattr(mod, "merge_threshold"):
                mod.merge_threshold *= factor
            count += 1
        elif mtype == 'WELD':
            if hasattr(mod, "merge_threshold"):
                mod.merge_threshold *= factor
            count += 1
        elif mtype == 'DISPLACE':
            mod.strength *= factor
            count += 1
        elif mtype == 'SHRINKWRAP':
            mod.offset *= factor
            count += 1
        elif mtype == 'WIREFRAME':
            mod.thickness *= factor
            count += 1
        elif mtype == 'SCREW':
            mod.screw_offset *= factor
            count += 1
    return count


def _scale_armature_datablock(context, arm_obj, factor):
    arm_data = arm_obj.data
    if arm_data is None:
        return
    prev_active = context.view_layer.objects.active
    prev_mode = arm_obj.mode if hasattr(arm_obj, "mode") else 'OBJECT'
    try:
        if prev_active and prev_active.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        context.view_layer.objects.active = arm_obj
        bpy.ops.object.mode_set(mode='EDIT')
        for eb in arm_data.edit_bones:
            eb.head *= factor
            eb.tail *= factor
            eb.envelope_distance *= factor
            eb.head_radius *= factor
            eb.tail_radius *= factor
        bpy.ops.object.mode_set(mode='OBJECT')
    finally:
        context.view_layer.objects.active = prev_active
        if prev_active and prev_mode != 'OBJECT':
            try:
                bpy.ops.object.mode_set(mode=prev_mode)
            except Exception:
                pass


def execute_x4_scale(context, scale_factor, scope='SCENE'):
    s = float(scale_factor)
    if s <= 1e-6:
        return False, "Scale factor must be greater than 0.", {}

    if context.mode != 'OBJECT':
        try:
            bpy.ops.object.mode_set(mode='OBJECT')
        except Exception:
            pass

    scene = context.scene
    context.view_layer.update()

    discovery = discover_scale_targets(
        scene=scene,
        selected_objects=context.selected_objects,
        scope=scope,
    )

    primary_set = discovery["primary"]
    aux_set = discovery["auxiliaries"]
    all_targets = discovery["all_objects"]
    identities = discovery["identities"]
    aux_to_main = discovery["aux_to_main"]

    if not all_targets:
        return False, "No valid X4 objects found to scale.", {}

    old_lod_offset = detect_existing_lod_wreck_offset(identities, aux_to_main)

    orig_world = {obj: obj.matrix_world.copy() for obj in scene.objects}
    static_world_memo = {}
    orig_static_world = {obj: _compute_unanimated_world_matrix(obj, static_world_memo) for obj in scene.objects}

    unscaled_objs = [o for o in bpy.data.objects if o not in all_targets]
    external_data_users = set()
    external_action_users = set()
    for uo in unscaled_objs:
        if getattr(uo, "data", None) is not None:
            external_data_users.add(uo.data)
        for act in _collect_object_actions(uo):
            external_action_users.add(act)

    stats = {
        "meshes_scaled": 0,
        "aux_scaled": 0,
        "actions_scaled": 0,
        "fcurves_scaled": 0,
        "lights_scaled": 0,
        "constraints_scaled": 0,
        "modifiers_scaled": 0,
    }

    processed_meshes = {}
    in_place_used_meshes = set()
    processed_armatures = {}

    for obj in list(primary_set) + list(aux_set):
        mw = orig_static_world[obj]
        _, w_rot, _ = mw.decompose()
        a_3x3 = mw.to_3x3()
        r_3x3 = w_rot.to_matrix()
        g_3x3 = (r_3x3.inverted() @ a_3x3) * s

        if obj.type == 'MESH' and obj.data is not None:
            src_mesh = obj.data
            mkey = (src_mesh.name_full, _matrix_key(g_3x3))
            if mkey in processed_meshes:
                obj.data = processed_meshes[mkey]
            else:
                needs_copy = (
                    src_mesh.library is not None
                    or src_mesh in external_data_users
                    or src_mesh in in_place_used_meshes
                )
                dst_mesh = src_mesh.copy() if needs_copy else src_mesh
                if not needs_copy:
                    in_place_used_meshes.add(src_mesh)
                _transform_mesh_datablock(dst_mesh, g_3x3, factor_for_skin=s)
                processed_meshes[mkey] = dst_mesh
                if dst_mesh != src_mesh:
                    obj.data = dst_mesh
                stats["meshes_scaled"] += 1

        elif obj.type == 'ARMATURE' and obj.data is not None:
            src_arm = obj.data
            if src_arm.name_full in processed_armatures:
                obj.data = processed_armatures[src_arm.name_full]
            else:
                needs_copy = (src_arm.library is not None or src_arm in external_data_users)
                if needs_copy:
                    obj.data = src_arm.copy()
                _scale_armature_datablock(context, obj, s)
                processed_armatures[src_arm.name_full] = obj.data

    def _depth(o):
        d = 0
        curr = o.parent
        seen = {o}
        while curr is not None and curr not in seen:
            seen.add(curr)
            d += 1
            curr = curr.parent
        return d

    sorted_primary = sorted(primary_set, key=lambda o: (_depth(o), o.name))
    processed_actions = {}
    in_place_used_actions = set()

    def _remap_and_scale_obj_actions(obj, k_loc, bone_k=None):
        ad = getattr(obj, "animation_data", None)
        if not ad:
            return

        r_key_suffix = (
            round(k_loc, 7),
            round(bone_k, 7) if bone_k is not None else None,
        )

        def _action_has_scalable_loc(act):
            for fc in act.fcurves:
                if fc.data_path == "location" and fc.array_index in (0, 1, 2):
                    return True
                if bone_k is not None and fc.data_path.endswith(".location") and fc.data_path.startswith("pose.bones["):
                    return True
            return False

        def _get_scaled_action(src_act):
            if src_act is None or not _action_has_scalable_loc(src_act):
                return src_act
            akey = (src_act.name_full,) + r_key_suffix
            if akey in processed_actions:
                return processed_actions[akey]
            needs_copy = (
                src_act.library is not None
                or src_act in external_action_users
                or src_act in in_place_used_actions
            )
            dst_act = src_act.copy() if needs_copy else src_act
            if not needs_copy:
                in_place_used_actions.add(src_act)
            fc_cnt = _scale_action_location_curves(dst_act, k_loc, bone_factor=bone_k)
            if fc_cnt > 0:
                stats["actions_scaled"] += 1
                stats["fcurves_scaled"] += fc_cnt
            processed_actions[akey] = dst_act
            return dst_act

        if ad.action is not None:
            new_act = _get_scaled_action(ad.action)
            if new_act != ad.action:
                ad.action = new_act

        for tr in ad.nla_tracks:
            for strip in tr.strips:
                if strip.action is not None:
                    new_act = _get_scaled_action(strip.action)
                    if new_act != strip.action:
                        strip.action = new_act

    for obj in sorted_primary:
        mw = orig_static_world[obj]
        _, w_rot, _ = mw.decompose()
        has_sca_anim = object_has_scale_animation(obj)

        parent = obj.parent
        parent_in_scaled = (parent is not None and parent in primary_set)

        if parent_in_scaled and obj.parent_type == 'OBJECT':
            pmw_orig = orig_static_world[parent]
            _, pw_rot, pw_sca = pmw_orig.decompose()
            sigma_p = (pw_sca.x + pw_sca.y + pw_sca.z) / 3.0

            pinv = obj.matrix_parent_inverse.copy()
            pinv_pos, pinv_rot, pinv_sca = pinv.decompose()
            sigma_pinv = (pinv_sca.x + pinv_sca.y + pinv_sca.z) / 3.0

            if _matrix_diff_norm(pinv, Matrix.Identity(4)) > 1e-6:
                new_pinv = Matrix.Translation(pinv_pos * (s * sigma_p)) @ pinv_rot.to_matrix().to_4x4()
                obj.matrix_parent_inverse = new_pinv

            k_basis = s * sigma_p * sigma_pinv
            obj.location = obj.location * k_basis
            obj.delta_location = obj.delta_location * k_basis

            eff_parent_rot = pw_rot @ pinv_rot
            desired_total_local_quat = eff_parent_rot.inverted() @ w_rot
            _, dq = _get_object_basis_quat(obj)
            _set_object_rotation_from_quat(obj, desired_total_local_quat @ dq.inverted())

            if not has_sca_anim:
                obj.scale = Vector((1.0, 1.0, 1.0))
            obj.delta_scale = Vector((1.0, 1.0, 1.0))

            bone_k = s if obj.type == 'ARMATURE' else None
            _remap_and_scale_obj_actions(obj, k_basis, bone_k=bone_k)

        else:
            if parent is not None:
                eff_parent_mat = orig_static_world[parent] @ obj.matrix_parent_inverse
            else:
                eff_parent_mat = Matrix.Identity(4)

            _, ep_rot, ep_sca = eff_parent_mat.decompose()
            sigma_ep = (ep_sca.x + ep_sca.y + ep_sca.z) / 3.0 if ep_sca.length > 1e-8 else 1.0
            k_basis = s / sigma_ep if abs(sigma_ep) > 1e-8 else s

            obj.location = obj.location * k_basis
            obj.delta_location = obj.delta_location * k_basis

            desired_total_local_quat = ep_rot.inverted() @ w_rot
            _, dq = _get_object_basis_quat(obj)
            _set_object_rotation_from_quat(obj, desired_total_local_quat @ dq.inverted())

            if not has_sca_anim:
                inv_ep_s = 1.0 / sigma_ep if abs(sigma_ep) > 1e-8 else 1.0
                obj.scale = Vector((inv_ep_s, inv_ep_s, inv_ep_s))
            obj.delta_scale = Vector((1.0, 1.0, 1.0))

            bone_k = s if obj.type == 'ARMATURE' else None
            _remap_and_scale_obj_actions(obj, k_basis, bone_k=bone_k)

    context.view_layer.update()

    if aux_set:
        has_offset_aux = (abs(old_lod_offset) > 1e-3)
        if has_offset_aux:
            all_main_scene_meshes = [
                o for o in scene.objects
                if o.type == 'MESH'
                and not is_preview_or_ignored_object(o)
                and identities[o]["aux_type"] is None
            ]
            all_offset_aux_meshes = [
                o for o in scene.objects
                if o.type == 'MESH'
                and not is_preview_or_ignored_object(o)
                and identities[o]["aux_type"] in ('LOD', 'WRECK')
            ]
            new_lod_offset = calculate_clean_x4_viewport_offset(all_main_scene_meshes, all_offset_aux_meshes)
            if scope != 'SCENE':
                new_lod_offset = max(new_lod_offset, abs(old_lod_offset))
            if hasattr(scene, "x4_lod_distance"):
                scene.x4_lod_distance = new_lod_offset
        else:
            new_lod_offset = 0.0

        for aux_obj in aux_set:
            ident = identities[aux_obj]
            atype = ident["aux_type"]
            mw = orig_world[aux_obj]
            a_pos, a_rot, _ = mw.decompose()

            true_pos = a_pos.copy()
            if has_offset_aux:
                if atype == 'LOD' and ident["lod_level"] > 0:
                    true_pos.x += old_lod_offset * ident["lod_level"]
                elif atype == 'WRECK':
                    true_pos.x -= old_lod_offset

            scaled_true_pos = true_pos * s

            final_aux_pos = scaled_true_pos.copy()
            if has_offset_aux:
                if atype == 'LOD' and ident["lod_level"] > 0:
                    final_aux_pos.x -= new_lod_offset * ident["lod_level"]
                elif atype == 'WRECK':
                    final_aux_pos.x += new_lod_offset

            aux_obj.delta_location = Vector((0.0, 0.0, 0.0))
            aux_obj.delta_scale = Vector((1.0, 1.0, 1.0))
            aux_obj.matrix_world = Matrix.Translation(final_aux_pos) @ a_rot.to_matrix().to_4x4()
            aux_obj.scale = Vector((1.0, 1.0, 1.0))
            stats["aux_scaled"] += 1

        if has_offset_aux and abs(new_lod_offset - old_lod_offset) > 1e-4 and scope != 'SCENE':
            delta_d = new_lod_offset - old_lod_offset
            for other_obj in scene.objects:
                if other_obj in aux_set or is_preview_or_ignored_object(other_obj):
                    continue
                oid = identities.get(other_obj)
                if not oid or other_obj.parent is not None:
                    continue
                if oid["aux_type"] == 'LOD' and oid["lod_level"] > 0:
                    other_obj.location.x -= delta_d * oid["lod_level"]
                elif oid["aux_type"] == 'WRECK':
                    other_obj.location.x += delta_d

    processed_lights = {}
    in_place_lights = set()
    watt_factor = s * s

    for obj in primary_set:
        if obj.type != 'LIGHT' or obj.data is None:
            continue
        if obj.get("x4_is_ambient") == 1:
            continue

        if "x4_shadowrange" in obj:
            try:
                sr_val = float(obj["x4_shadowrange"])
                obj["x4_shadowrange"] = f"{sr_val * s:g}"
            except (ValueError, TypeError):
                pass

        is_small_star = obj.name.lower().startswith("smallstar_")
        src_light = obj.data
        lkey = (src_light.name_full, is_small_star)

        if lkey in processed_lights:
            obj.data = processed_lights[lkey]
            continue

        needs_copy = (
            src_light.library is not None
            or src_light in external_data_users
            or src_light in in_place_lights
        )
        dst_light = src_light.copy() if needs_copy else src_light
        if not needs_copy:
            in_place_lights.add(src_light)
        if dst_light != src_light:
            obj.data = dst_light

        if hasattr(dst_light, "cutoff_distance"):
            dst_light.cutoff_distance *= s
        if hasattr(dst_light, "distance"):
            dst_light.distance *= s
        if hasattr(dst_light, "shadow_soft_size"):
            dst_light.shadow_soft_size *= s

        if dst_light.type == 'AREA':
            if getattr(dst_light, "size", 0.0) > 1e-4:
                dst_light.size *= s
            if getattr(dst_light, "size_y", 0.0) > 1e-4:
                dst_light.size_y *= s

        if not is_small_star:
            dst_light.energy *= watt_factor

            lad = getattr(dst_light, "animation_data", None)
            if lad:
                if lad.action is not None:
                    if lad.action.library is not None or lad.action in external_action_users:
                        lad.action = lad.action.copy()
                    fc_cnt = _scale_light_action_energy_curves(lad.action, watt_factor)
                    if fc_cnt > 0:
                        stats["actions_scaled"] += 1
                        stats["fcurves_scaled"] += fc_cnt
                for tr in lad.nla_tracks:
                    for st in tr.strips:
                        if st.action is not None:
                            if st.action.library is not None or st.action in external_action_users:
                                st.action = st.action.copy()
                            fc_cnt = _scale_light_action_energy_curves(st.action, watt_factor)
                            if fc_cnt > 0:
                                stats["actions_scaled"] += 1
                                stats["fcurves_scaled"] += fc_cnt

        processed_lights[lkey] = dst_light
        stats["lights_scaled"] += 1

    for obj in all_targets:
        stats["constraints_scaled"] += _scale_object_constraints(obj.constraints, s)
        if obj.type == 'ARMATURE' and obj.pose:
            for pb in obj.pose.bones:
                stats["constraints_scaled"] += _scale_object_constraints(pb.constraints, s)

        if obj.type == 'MESH':
            stats["modifiers_scaled"] += _scale_object_modifiers(obj, s)

    cur_frame = scene.frame_current
    scene.frame_set(cur_frame)
    context.view_layer.update()

    summary = (
        f"Scaled by {s:.2f}x: {stats['meshes_scaled']} mesh(es), "
        f"{stats['aux_scaled']} LOD/wreck/col/hull, "
        f"{stats['actions_scaled']} action(s), {stats['lights_scaled']} light(s)."
    )
    return True, summary, stats


class X4_PG_ScalerSettings(bpy.types.PropertyGroup):
    scope: bpy.props.EnumProperty(
        name="Target Scope",
        description="Choose which X4 objects in the scene should be scaled",
        items=[
            ('SCENE', "Entire X4 Scene", "Scale all X4 objects in the scene (parts, sub-objects, animations, lights, LODs, wrecks, collisions, hulls)"),
            ('SELECTION', "Selected + Hierarchy", "Scale selected objects together with child objects and matching LODs, wrecks, collisions, and hulls"),
        ],
        default='SCENE',
    )

    scale_factor: bpy.props.FloatProperty(
        name="Scale Factor",
        description="Uniform scale factor applied to geometry, positions, animations, lights, LODs, and wrecks",
        default=1.00,
        min=0.01,
        soft_min=0.05,
        soft_max=20.00,
        step=5,
        precision=2,
    )


def _get_preview_object(context):
    act = context.view_layer.objects.active
    if act is not None and act.select_get():
        return act
    if context.selected_objects:
        return context.selected_objects[0]
    return None


class X4_OT_ScalerSelectTargets(bpy.types.Operator):
    bl_idname = "x4_scaler.select_targets"
    bl_label = "Select Target Objects"
    bl_description = "Select all objects in the 3D Viewport that will be affected by scaling"
    bl_options = {'REGISTER', 'UNDO'}

    include_aux: bpy.props.BoolProperty(default=True)

    def execute(self, context):
        props = context.scene.x4_scaler
        discovery = discover_scale_targets(
            scene=context.scene,
            selected_objects=context.selected_objects,
            scope=props.scope,
        )
        targets = discovery["all_objects"] if self.include_aux else discovery["primary"]
        if not targets:
            self.report({'WARNING'}, "No matching X4 objects found.")
            return {'CANCELLED'}

        if context.mode != 'OBJECT':
            try:
                bpy.ops.object.mode_set(mode='OBJECT')
            except Exception:
                pass

        bpy.ops.object.select_all(action='DESELECT')
        first_visible = None
        selected_cnt = 0
        for obj in targets:
            try:
                obj.select_set(True)
                if obj.select_get():
                    selected_cnt += 1
                    if first_visible is None:
                        first_visible = obj
            except Exception:
                pass

        if first_visible and context.view_layer.objects.active not in targets:
            context.view_layer.objects.active = first_visible

        self.report({'INFO'}, f"Selected {selected_cnt} target object(s) ({len(targets)} total in scope).")
        return {'FINISHED'}


class X4_OT_ApplyX4Scale(bpy.types.Operator):
    bl_idname = "x4_scaler.apply_scale"
    bl_label = "Apply X4 Scale"
    bl_description = "Scale meshes, positions, sub-objects, animations, sensible modifiers/constraints, lights, LODs, and wrecks uniformly"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        props = context.scene.x4_scaler
        factor = props.scale_factor

        if factor <= 1e-6:
            self.report({'ERROR'}, "Scale factor must be greater than 0.")
            return {'CANCELLED'}

        if abs(factor - 1.0) <= 1e-6:
            self.report({'INFO'}, "Scale factor is 1.00 — nothing to change.")
            return {'CANCELLED'}

        ok, msg, _ = execute_x4_scale(
            context=context,
            scale_factor=factor,
            scope=props.scope,
        )

        if not ok:
            self.report({'ERROR'}, msg)
            return {'CANCELLED'}

        self.report({'INFO'}, msg)
        return {'FINISHED'}


class X4_PT_MeshScaler(bpy.types.Panel):
    bl_label = "Mesh Scaler"
    bl_idname = "X4_PT_mesh_scaler"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 8
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return not x4_mod_paths.is_universe_scene_context(context)

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        if not hasattr(scene, "x4_scaler"):
            layout.label(text="Waiting for addon reload...", icon='INFO')
            return

        props = scene.x4_scaler
        factor = props.scale_factor
        discovery = discover_scale_targets(
            scene=scene,
            selected_objects=context.selected_objects,
            scope=props.scope,
        )

        box_scope = layout.box()
        box_scope.label(text="Target Scope", icon='OUTLINER_COLLECTION')
        box_scope.prop(props, "scope", text="")

        n_mesh = len(discovery["primary_meshes"])
        n_aux = len(discovery["auxiliaries"])
        n_emp = len(discovery["empties_and_others"])
        n_lgt = len(discovery["lights"])
        n_ani = len(discovery["animated_objs"])

        info_col = box_scope.column(align=True)
        if discovery["all_objects"]:
            info_col.label(text=f"Parts: {n_mesh}  |  Empties: {n_emp}  |  Lights: {n_lgt}", icon='OBJECT_DATA')
            info_col.label(text=f"LOD/Wreck/Hull: {n_aux}  |  Animated: {n_ani}", icon='MOD_DECIM')

            sel_row = box_scope.row(align=True)
            op_all = sel_row.operator("x4_scaler.select_targets", text="Select All Targets", icon='RESTRICT_SELECT_OFF')
            op_all.include_aux = True
            if n_aux > 0:
                op_main = sel_row.operator("x4_scaler.select_targets", text="Main Only", icon='MESH_DATA')
                op_main.include_aux = False
        else:
            if props.scope == 'SELECTION':
                info_col.label(text="Select at least one X4 object", icon='ERROR')
            else:
                info_col.label(text="No X4 objects in scene", icon='INFO')

        box_scale = layout.box()
        box_scale.label(text="Scaling Configuration", icon='FULLSCREEN_ENTER')
        box_scale.prop(props, "scale_factor", text="Scale Factor")

        dim_box = box_scale.box()
        preview_obj = _get_preview_object(context)
        if preview_obj is not None:
            if preview_obj.type in {'MESH', 'CURVE', 'SURFACE', 'META', 'FONT'}:
                sz = preview_obj.dimensions
                nsz = sz * factor
                dim_box.label(text=f"Selected: {preview_obj.name}", icon='MESH_DATA')
                dim_col = dim_box.column(align=True)
                dim_col.label(text=f"Current:  X {sz.x:.2f}m | Y {sz.y:.2f}m | Z {sz.z:.2f}m")
                dim_col.label(text=f"Scaled:   X {nsz.x:.2f}m | Y {nsz.y:.2f}m | Z {nsz.z:.2f}m")
            else:
                dim_box.label(text=f"Selected: {preview_obj.name}", icon='OBJECT_DATA')
                dim_box.label(text="Select a mesh object to preview dimensions", icon='INFO')
        else:
            dim_box.label(text="No object selected", icon='INFO')

        layout.separator()
        btn_row = layout.row()
        btn_row.scale_y = 1.4
        btn_row.enabled = bool(discovery["all_objects"]) and abs(factor - 1.0) > 1e-6
        btn_row.operator("x4_scaler.apply_scale", text=f"Apply X4 Scale ({factor:.2f}x)", icon='CHECKMARK')


classes = (
    X4_PG_ScalerSettings,
    X4_OT_ScalerSelectTargets,
    X4_OT_ApplyX4Scale,
    X4_PT_MeshScaler,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.x4_scaler = bpy.props.PointerProperty(type=X4_PG_ScalerSettings)


def unregister():
    if hasattr(bpy.types.Scene, "x4_scaler"):
        delattr(bpy.types.Scene, "x4_scaler")
    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass

