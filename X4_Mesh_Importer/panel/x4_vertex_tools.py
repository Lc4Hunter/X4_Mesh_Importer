import re
import bpy
import bmesh
import numpy as np


_VCOL_SYNC_GUARD = False
_VCOL_PREVIEW_CACHE = {}
_LAYER_ENUM_CACHE = []

_HEX_RE = re.compile(r"^(?:#|0x)?([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")


def _srgb_to_linear_np(arr):
    c = np.clip(arr, 0.0, 1.0)
    return np.where(c <= 0.04045, c / 12.92, np.power((c + 0.055) / 1.055, 2.4))


def _linear_to_srgb_np(arr):
    c = np.clip(arr, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1.0 / 2.4) - 0.055)


def rgb_to_hex_str(rgb):
    r = max(0, min(255, int(round(float(rgb[0]) * 255.0))))
    g = max(0, min(255, int(round(float(rgb[1]) * 255.0))))
    b = max(0, min(255, int(round(float(rgb[2]) * 255.0))))
    return f"#{r:02X}{g:02X}{b:02X}"


def parse_hex_color(raw_str):
    if not raw_str:
        return None, None
    s = str(raw_str).strip()
    m = _HEX_RE.match(s)
    if not m:
        return None, None
    h = m.group(1)
    if len(h) == 3:
        h = f"{h[0]}{h[0]}{h[1]}{h[1]}{h[2]}{h[2]}"
    elif len(h) == 8:
        h = h[:6]
    h = h.upper()
    r = int(h[0:2], 16) / 255.0
    g = int(h[2:4], 16) / 255.0
    b = int(h[4:6], 16) / 255.0
    return (r, g, b), f"#{h}"


def _tag_3d_views_redraw(context):
    if context is None or getattr(context, "screen", None) is None:
        return
    for area in context.screen.areas:
        if area.type in {'VIEW_3D', 'PROPERTIES'}:
            area.tag_redraw()


def get_target_mesh_objects(context):
    if context is None:
        return [], False
    act = getattr(context, "active_object", None)
    if act is not None and act.type == 'MESH' and act.mode == 'EDIT':
        objs = [
            o for o in getattr(context, "objects_in_mode_unique_data", [act])
            if o is not None and o.type == 'MESH' and o.data is not None and o.data.library is None
        ]
        if not objs:
            objs = [act]
        return objs, True

    sel = [
        o for o in (getattr(context, "selected_objects", None) or [])
        if o is not None and o.type == 'MESH' and o.data is not None and o.data.library is None
    ]
    if act is not None and act.type == 'MESH' and act.data is not None and act.data.library is None:
        if act not in sel:
            if not sel:
                sel.append(act)
        else:
            sel.remove(act)
            sel.insert(0, act)
    return sel, False


def _resolve_target_layer_name(mesh, requested_layer):
    has_ca = hasattr(mesh, "color_attributes") and len(mesh.color_attributes) > 0
    if requested_layer == '__ACTIVE__':
        if has_ca and mesh.color_attributes.active_color is not None:
            return mesh.color_attributes.active_color.name
        return "col"
    if not requested_layer or requested_layer == 'NONE':
        return "col"
    return requested_layer


def _read_write_object_mode_srgb(mesh, layer_name, new_srgb=None, create_if_missing=True):
    ca = mesh.color_attributes.get(layer_name) if hasattr(mesh, "color_attributes") else None
    if ca is None:
        if not create_if_missing:
            return None
        n_loops = len(mesh.loops)
        if n_loops == 0:
            return None
        ca = mesh.color_attributes.new(name=layer_name, type='BYTE_COLOR', domain='CORNER')
        ones = np.ones(n_loops * 4, dtype=np.float32)
        if hasattr(ca.data[0], "color_srgb"):
            ca.data.foreach_set("color_srgb", ones)
        else:
            ca.data.foreach_set("color", ones)

    n_elems = len(ca.data)
    if n_elems == 0:
        return None

    use_srgb_prop = hasattr(ca.data[0], "color_srgb")
    if new_srgb is not None:
        arr = np.asarray(new_srgb, dtype=np.float32)
        if not use_srgb_prop:
            lin = arr.copy()
            lin[:, :3] = _srgb_to_linear_np(arr[:, :3])
            ca.data.foreach_set("color", lin.ravel())
        else:
            ca.data.foreach_set("color_srgb", np.clip(arr, 0.0, 1.0).ravel())
        try:
            mesh.color_attributes.active_color = ca
        except Exception:
            pass
        mesh.update()
        mesh.update_tag()
        return arr

    flat = np.empty(n_elems * 4, dtype=np.float32)
    if use_srgb_prop:
        ca.data.foreach_get("color_srgb", flat)
        rgba = flat.reshape((n_elems, 4))
    else:
        ca.data.foreach_get("color", flat)
        rgba = flat.reshape((n_elems, 4))
        rgba[:, :3] = _linear_to_srgb_np(rgba[:, :3])
    return np.clip(rgba, 0.0, 1.0)


def _locate_or_create_bmesh_color_layer(bm, layer_name, create_if_missing=True):
    if layer_name in bm.loops.layers.color:
        return bm.loops.layers.color[layer_name], 'CORNER', False
    if layer_name in bm.loops.layers.float_color:
        return bm.loops.layers.float_color[layer_name], 'CORNER', True
    if layer_name in bm.verts.layers.color:
        return bm.verts.layers.color[layer_name], 'POINT', False
    if layer_name in bm.verts.layers.float_color:
        return bm.verts.layers.float_color[layer_name], 'POINT', True

    if not create_if_missing:
        return None, None, False

    lay = bm.loops.layers.color.new(layer_name)
    white = (1.0, 1.0, 1.0, 1.0)
    for f in bm.faces:
        for l in f.loops:
            l[lay] = white
    return lay, 'CORNER', False


def _read_bmesh_srgb_and_mask(mesh, layer_name, create_if_missing=True):
    bm = bmesh.from_edit_mesh(mesh)
    lay, domain, is_float_linear = _locate_or_create_bmesh_color_layer(
        bm, layer_name, create_if_missing=create_if_missing
    )
    if lay is None:
        return None, None, None, False, [], None, None

    if domain == 'CORNER':
        elems = []
        has_sel_face = any(f.select for f in bm.faces)
        mask_list = []
        raw_list = []
        for f in bm.faces:
            f_sel = f.select
            for l in f.loops:
                elems.append(l)
                c = l[lay]
                raw_list.append((c[0], c[1], c[2], c[3]))
                mask_list.append(f_sel if has_sel_face else l.vert.select)
    else:
        elems = list(bm.verts)
        raw_list = []
        mask_list = []
        for v in elems:
            c = v[lay]
            raw_list.append((c[0], c[1], c[2], c[3]))
            mask_list.append(v.select)

    if not elems:
        return bm, lay, domain, is_float_linear, [], None, None

    rgba = np.array(raw_list, dtype=np.float32)
    if is_float_linear:
        rgba[:, :3] = _linear_to_srgb_np(rgba[:, :3])
    rgba = np.clip(rgba, 0.0, 1.0)
    sel_mask = np.array(mask_list, dtype=bool)
    return bm, lay, domain, is_float_linear, elems, rgba, sel_mask


def _write_bmesh_srgb(mesh, bm, lay, is_float_linear, elems, new_srgb, mask=None):
    write_arr = np.clip(new_srgb, 0.0, 1.0)
    if is_float_linear:
        write_arr = write_arr.copy()
        write_arr[:, :3] = _srgb_to_linear_np(write_arr[:, :3])

    rows = write_arr.tolist()
    if mask is None:
        for elem, col in zip(elems, rows):
            elem[lay] = col
    else:
        indices = np.flatnonzero(mask)
        for idx in indices:
            elems[int(idx)][lay] = rows[int(idx)]

    bmesh.update_edit_mesh(mesh, loop_triangles=False, destructive=False)
    mesh.update_tag()


def _set_luma_photoshop(rgb_target, target_luma):
    c_t = np.asarray(rgb_target, dtype=np.float32)
    l_t = 0.299 * c_t[0] + 0.587 * c_t[1] + 0.114 * c_t[2]
    d = target_luma - l_t
    c = c_t[None, :] + d[:, None]

    min_c = np.min(c, axis=1)
    max_c = np.max(c, axis=1)
    l = target_luma

    neg_mask = min_c < 0.0
    if np.any(neg_mask):
        denom = np.maximum(l[neg_mask] - min_c[neg_mask], 1e-6)
        c[neg_mask] = l[neg_mask, None] + (c[neg_mask] - l[neg_mask, None]) * (l[neg_mask] / denom)[:, None]

    hi_mask = max_c > 1.0
    if np.any(hi_mask):
        denom = np.maximum(max_c[hi_mask] - l[hi_mask], 1e-6)
        c[hi_mask] = l[hi_mask, None] + (c[hi_mask] - l[hi_mask, None]) * ((1.0 - l[hi_mask]) / denom)[:, None]

    return np.clip(c, 0.0, 1.0)


def compute_colorized_srgb(
    orig_srgb,
    target_rgb,
    strength_pct=100.0,
    brightness_pct=0.0,
    mode='TINT',
    normalize_shading=True,
    sel_mask=None,
):
    out_rgba = orig_srgb.copy()
    if sel_mask is not None:
        if not np.any(sel_mask):
            return out_rgba
        work_rgb = orig_srgb[sel_mask, :3]
    else:
        work_rgb = orig_srgb[:, :3]

    t_rgb = np.clip(np.asarray(target_rgb, dtype=np.float32)[:3], 0.0, 1.0)
    strength = max(0.0, min(1.0, float(strength_pct) / 100.0))
    brightness = max(-1.0, min(1.0, float(brightness_pct) / 100.0))

    if mode == 'TINT':
        v_work = np.max(work_rgb, axis=1)
        if normalize_shading:
            v_peak = float(np.max(orig_srgb[:, :3])) if orig_srgb.shape[0] > 0 else 1.0
            if v_peak > 1e-4:
                shading = np.clip(v_work / v_peak, 0.0, 1.0)
            else:
                shading = v_work
        else:
            shading = v_work

        tint_vec = (1.0 - strength) + strength * t_rgb
        blended = shading[:, None] * tint_vec[None, :]

    elif mode == 'COLOR':
        luma_orig = 0.299 * work_rgb[:, 0] + 0.587 * work_rgb[:, 1] + 0.114 * work_rgb[:, 2]
        colored = _set_luma_photoshop(t_rgb, luma_orig)
        blended = (1.0 - strength) * work_rgb + strength * colored

    elif mode == 'MULTIPLY':
        mult = work_rgb * t_rgb[None, :]
        blended = (1.0 - strength) * work_rgb + strength * mult

    elif mode == 'OVERLAY':
        ov = np.where(
            work_rgb < 0.5,
            2.0 * work_rgb * t_rgb[None, :],
            1.0 - 2.0 * (1.0 - work_rgb) * (1.0 - t_rgb[None, :]),
        )
        blended = (1.0 - strength) * work_rgb + strength * ov

    else:
        blended = (1.0 - strength) * work_rgb + strength * t_rgb[None, :]

    if brightness < -1e-5:
        final_rgb = blended * (1.0 + brightness)
    elif brightness > 1e-5:
        v = np.max(blended, axis=1)
        v_lifted = 1.0 - np.power(np.clip(1.0 - v, 0.0, 1.0), 1.0 + 2.0 * brightness)
        scale = np.where(v > 1e-6, v_lifted / np.maximum(v, 1e-6), 0.0)
        rgb_scaled = blended * scale[:, None]
        lift = brightness * (0.65 * np.power(v, 1.5) + 0.35 * (brightness ** 1.5))
        lift = np.clip(lift, 0.0, 1.0)[:, None]
        final_rgb = rgb_scaled + lift * (1.0 - rgb_scaled)
    else:
        final_rgb = blended

    final_rgb = np.clip(final_rgb, 0.0, 1.0)
    if sel_mask is not None:
        out_rgba[sel_mask, :3] = final_rgb
    else:
        out_rgba[:, :3] = final_rgb

    return out_rgba


def has_active_colorize_preview(context):
    if not _VCOL_PREVIEW_CACHE:
        return False
    objs, _ = get_target_mesh_objects(context)
    mesh_names = {o.data.name for o in objs if o.data is not None}
    return any(k[0] in mesh_names for k in _VCOL_PREVIEW_CACHE)


def clear_colorize_preview_cache(meshes=None):
    if meshes is None:
        _VCOL_PREVIEW_CACHE.clear()
        return
    names = {m.name for m in meshes if m is not None}
    for k in list(_VCOL_PREVIEW_CACHE.keys()):
        if k[0] in names:
            _VCOL_PREVIEW_CACHE.pop(k, None)


def apply_vertex_colorize(context, commit=False):
    scene = context.scene
    objs, in_edit_mode = get_target_mesh_objects(context)
    if not objs:
        return 0, 0, "No Mesh object selected."

    target_rgb = tuple(scene.x4_vcol_tint_color)
    strength_pct = scene.x4_vcol_tint_strength
    brightness_pct = scene.x4_vcol_tint_brightness
    mode = scene.x4_vcol_tint_mode
    normalize_shading = scene.x4_vcol_tint_normalize
    req_layer = scene.x4_vcol_target_layer

    seen_meshes = set()
    updated_meshes = 0
    updated_elems = 0

    for obj in objs:
        mesh = obj.data
        if mesh is None or mesh.name in seen_meshes:
            continue
        seen_meshes.add(mesh.name)
        layer_name = _resolve_target_layer_name(mesh, req_layer)
        cache_key = (mesh.name, layer_name)

        if in_edit_mode:
            bm, lay, domain, is_float_lin, elems, cur_srgb, sel_mask = _read_bmesh_srgb_and_mask(
                mesh, layer_name, create_if_missing=True
            )
            if cur_srgb is None or sel_mask is None:
                continue
            n_sel = int(np.count_nonzero(sel_mask))
            if n_sel == 0:
                continue

            sel_sig = ('EDIT', domain, len(elems), hash(sel_mask.tobytes()))
            entry = _VCOL_PREVIEW_CACHE.get(cache_key)
            if (
                entry is not None
                and entry['sig'] == sel_sig
                and entry['last_srgb'].shape == cur_srgb.shape
                and np.allclose(cur_srgb, entry['last_srgb'], atol=2.5 / 255.0)
            ):
                base_srgb = entry['orig_srgb']
            else:
                base_srgb = cur_srgb.copy()

            new_srgb = compute_colorized_srgb(
                orig_srgb=base_srgb,
                target_rgb=target_rgb,
                strength_pct=strength_pct,
                brightness_pct=brightness_pct,
                mode=mode,
                normalize_shading=normalize_shading,
                sel_mask=sel_mask,
            )
            _write_bmesh_srgb(mesh, bm, lay, is_float_lin, elems, new_srgb, mask=sel_mask)

            if commit:
                _VCOL_PREVIEW_CACHE.pop(cache_key, None)
            else:
                _VCOL_PREVIEW_CACHE[cache_key] = {
                    'sig': sel_sig,
                    'orig_srgb': base_srgb,
                    'last_srgb': new_srgb.copy(),
                }
            updated_meshes += 1
            updated_elems += n_sel

        else:
            cur_srgb = _read_write_object_mode_srgb(mesh, layer_name, new_srgb=None, create_if_missing=True)
            if cur_srgb is None or cur_srgb.shape[0] == 0:
                continue

            sel_sig = ('OBJECT', cur_srgb.shape[0])
            entry = _VCOL_PREVIEW_CACHE.get(cache_key)
            if (
                entry is not None
                and entry['sig'] == sel_sig
                and entry['last_srgb'].shape == cur_srgb.shape
                and np.allclose(cur_srgb, entry['last_srgb'], atol=2.5 / 255.0)
            ):
                base_srgb = entry['orig_srgb']
            else:
                base_srgb = cur_srgb.copy()

            new_srgb = compute_colorized_srgb(
                orig_srgb=base_srgb,
                target_rgb=target_rgb,
                strength_pct=strength_pct,
                brightness_pct=brightness_pct,
                mode=mode,
                normalize_shading=normalize_shading,
                sel_mask=None,
            )
            _read_write_object_mode_srgb(mesh, layer_name, new_srgb=new_srgb, create_if_missing=True)
            obj.update_tag()

            if commit:
                _VCOL_PREVIEW_CACHE.pop(cache_key, None)
            else:
                _VCOL_PREVIEW_CACHE[cache_key] = {
                    'sig': sel_sig,
                    'orig_srgb': base_srgb,
                    'last_srgb': new_srgb.copy(),
                }
            updated_meshes += 1
            updated_elems += int(cur_srgb.shape[0])

    _tag_3d_views_redraw(context)

    if updated_meshes == 0:
        if in_edit_mode:
            return 0, 0, "No faces or vertices selected in Edit Mode."
        return 0, 0, "Selected mesh has no geometry to colorize."

    return updated_meshes, updated_elems, ""


def restore_colorize_preview(context):
    scene = context.scene
    objs, in_edit_mode = get_target_mesh_objects(context)
    req_layer = scene.x4_vcol_target_layer
    restored = 0
    seen_meshes = set()

    for obj in objs:
        mesh = obj.data
        if mesh is None or mesh.name in seen_meshes:
            continue
        seen_meshes.add(mesh.name)
        layer_name = _resolve_target_layer_name(mesh, req_layer)
        entry = _VCOL_PREVIEW_CACHE.pop((mesh.name, layer_name), None)
        if entry is None:
            continue

        orig_srgb = entry['orig_srgb']
        if in_edit_mode:
            bm, lay, _, is_float_lin, elems, cur_srgb, _ = _read_bmesh_srgb_and_mask(
                mesh, layer_name, create_if_missing=False
            )
            if cur_srgb is not None and cur_srgb.shape == orig_srgb.shape:
                _write_bmesh_srgb(mesh, bm, lay, is_float_lin, elems, orig_srgb, mask=None)
                restored += 1
        else:
            cur_srgb = _read_write_object_mode_srgb(mesh, layer_name, new_srgb=None, create_if_missing=False)
            if cur_srgb is not None and cur_srgb.shape == orig_srgb.shape:
                _read_write_object_mode_srgb(mesh, layer_name, new_srgb=orig_srgb, create_if_missing=False)
                obj.update_tag()
                restored += 1

    _tag_3d_views_redraw(context)
    return restored


def get_colorize_layer_items(self, context):
    global _LAYER_ENUM_CACHE
    items = [
        ('col', "col (X4 Default)", "Primary X4 RGB & shading vertex color attribute ('col'); created automatically if missing"),
        ('__ACTIVE__', "Active Color Attribute", "Use each mesh's currently active Color Attribute"),
    ]
    act = getattr(context, "active_object", None) if context else None
    if act is not None and act.type == 'MESH' and act.data is not None and hasattr(act.data, "color_attributes"):
        for ca in act.data.color_attributes:
            if ca.name != "col":
                items.append((
                    ca.name,
                    ca.name,
                    f"Color Attribute '{ca.name}' ({ca.domain}, {ca.data_type})",
                ))
    _LAYER_ENUM_CACHE = items
    return _LAYER_ENUM_CACHE


def _trigger_live_preview_if_enabled(context):
    if context is None or getattr(context, "scene", None) is None:
        return
    if getattr(context.scene, "x4_vcol_live_preview", False):
        apply_vertex_colorize(context, commit=False)


def _on_tint_color_update(self, context):
    global _VCOL_SYNC_GUARD
    if _VCOL_SYNC_GUARD:
        return
    hex_str = rgb_to_hex_str(self.x4_vcol_tint_color)
    _VCOL_SYNC_GUARD = True
    try:
        if self.x4_vcol_tint_hex != hex_str:
            self.x4_vcol_tint_hex = hex_str
    finally:
        _VCOL_SYNC_GUARD = False
    _trigger_live_preview_if_enabled(context)


def _on_tint_hex_update(self, context):
    global _VCOL_SYNC_GUARD
    if _VCOL_SYNC_GUARD:
        return
    rgb, canonical = parse_hex_color(self.x4_vcol_tint_hex)
    _VCOL_SYNC_GUARD = True
    try:
        if rgb is not None:
            self.x4_vcol_tint_color = rgb
            if self.x4_vcol_tint_hex != canonical:
                self.x4_vcol_tint_hex = canonical
        else:
            self.x4_vcol_tint_hex = rgb_to_hex_str(self.x4_vcol_tint_color)
    finally:
        _VCOL_SYNC_GUARD = False

    if rgb is not None:
        _trigger_live_preview_if_enabled(context)


def _on_tint_param_update(self, context):
    if _VCOL_SYNC_GUARD:
        return
    _trigger_live_preview_if_enabled(context)


def _on_live_preview_toggle(self, context):
    if _VCOL_SYNC_GUARD:
        return
    if self.x4_vcol_live_preview:
        apply_vertex_colorize(context, commit=False)
    else:
        restore_colorize_preview(context)


class X4_OT_VertexOper(bpy.types.Operator):
    bl_idname = "opr.vertex_oper"
    bl_label = "Extract & Map Channels"
    bl_description = "Transfers vertex color channels based on UI selection"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from ..x4_vertex_extractor import run_vertex_extraction
        scene = context.scene

        if not scene.pix:
            self.report({'ERROR'}, "No object defined in the 'Object' selection field.")
            return {'CANCELLED'}

        success = run_vertex_extraction(
            obj=scene.pix,
            source_layer_name=scene.filtteri,
            target_layer_name=scene.kohde,
            source_ch_idx=scene.source_channel,
            target_mode=scene.target_channel
        )

        if success:
            self.report({'INFO'}, "Vertex extraction completed successfully.")
            return {'FINISHED'}
        else:
            self.report({'ERROR'}, "Error during extraction. See system console.")
            return {'CANCELLED'}


class X4_OT_SelectPaintmodMask(bpy.types.Operator):
    bl_idname = "x4.select_paintmod_mask"
    bl_label = "Select Paintmod Mask"
    bl_description = "Selects all faces that have pure red (FF0000) in the 'paintmodmask' attribute"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obj = context.active_object
        if not obj or obj.type != 'MESH':
            self.report({'ERROR'}, "No valid mesh object actively selected.")
            return {'CANCELLED'}

        if obj.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        mesh = obj.data
        v_col = mesh.color_attributes.get("paintmodmask")

        if not v_col:
            self.report({'ERROR'}, "No paintmodmask attribute found.")
            return {'CANCELLED'}

        for poly in mesh.polygons:
            poly.select = False

        selected_count = 0
        for poly in mesh.polygons:
            is_red = True
            for loop_idx in poly.loop_indices:
                try:
                    color = v_col.data[loop_idx].color
                    if not (color[0] > 0.9 and color[1] < 0.1 and color[2] < 0.1):
                        is_red = False
                        break
                except (IndexError, RuntimeError):
                    is_red = False
                    break

            if is_red:
                poly.select = True
                selected_count += 1

        bpy.ops.object.mode_set(mode='EDIT')

        if selected_count > 0:
            self.report({'INFO'}, f"{selected_count} faces selected in 'paintmodmask'.")
        else:
            self.report({'WARNING'}, "Attribute found, but no red faces (FF0000) contained.")

        return {'FINISHED'}


class X4_OT_PickVertexColor(bpy.types.Operator):
    bl_idname = "x4.pick_vertex_color"
    bl_label = "Read Color from Mesh"
    bl_description = "Reads the unoccluded peak vertex color from the active mesh (or selected faces in Edit Mode) into the Color & Hex fields"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        global _VCOL_SYNC_GUARD
        scene = context.scene
        objs, in_edit_mode = get_target_mesh_objects(context)
        if not objs:
            self.report({'WARNING'}, "No Mesh object selected.")
            return {'CANCELLED'}

        mesh = objs[0].data
        layer_name = _resolve_target_layer_name(mesh, scene.x4_vcol_target_layer)

        cached = _VCOL_PREVIEW_CACHE.get((mesh.name, layer_name))
        if in_edit_mode:
            _, _, _, _, _, srgb, sel_mask = _read_bmesh_srgb_and_mask(mesh, layer_name, create_if_missing=False)
            if srgb is None:
                self.report({'WARNING'}, f"Color Attribute '{layer_name}' not found on '{objs[0].name}'.")
                return {'CANCELLED'}
            if cached is not None and cached['orig_srgb'].shape == srgb.shape:
                srgb = cached['orig_srgb']
            sample_rgb = srgb[sel_mask, :3] if (sel_mask is not None and np.any(sel_mask)) else srgb[:, :3]
        else:
            srgb = _read_write_object_mode_srgb(mesh, layer_name, new_srgb=None, create_if_missing=False)
            if srgb is None:
                self.report({'WARNING'}, f"Color Attribute '{layer_name}' not found on '{objs[0].name}'.")
                return {'CANCELLED'}
            if cached is not None and cached['orig_srgb'].shape == srgb.shape:
                srgb = cached['orig_srgb']
            sample_rgb = srgb[:, :3]

        if sample_rgb.shape[0] == 0:
            self.report({'WARNING'}, "No vertex color elements to sample.")
            return {'CANCELLED'}

        v = np.max(sample_rgb, axis=1)
        v_thresh = float(np.percentile(v, 95.0))
        top_mask = v >= max(0.0, v_thresh - 1e-5)
        picked = np.mean(sample_rgb[top_mask], axis=0) if np.any(top_mask) else np.mean(sample_rgb, axis=0)
        picked_tuple = (float(picked[0]), float(picked[1]), float(picked[2]))
        hex_str = rgb_to_hex_str(picked_tuple)

        if cached is not None:
            restore_colorize_preview(context)

        _VCOL_SYNC_GUARD = True
        try:
            scene.x4_vcol_tint_color = picked_tuple
            scene.x4_vcol_tint_hex = hex_str
            scene.x4_vcol_tint_brightness = 0.0
            scene.x4_vcol_tint_strength = 100.0
        finally:
            _VCOL_SYNC_GUARD = False

        self.report({'INFO'}, f"Picked {hex_str} from '{objs[0].name}' ({layer_name}).")
        return {'FINISHED'}


class X4_OT_ApplyVertexColorize(bpy.types.Operator):
    bl_idname = "x4.apply_vertex_colorize"
    bl_label = "Apply Color"
    bl_description = "Applies the chosen Hex color, brightness, and color strength onto the selected mesh(es) or selected Edit Mode faces while keeping vertex shading"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        n_meshes, n_elems, err = apply_vertex_colorize(context, commit=True)
        if err:
            self.report({'WARNING'}, err)
            return {'CANCELLED'}

        scene = context.scene
        self.report(
            {'INFO'},
            f"Applied {scene.x4_vcol_tint_hex} (Strength {scene.x4_vcol_tint_strength:.0f}%, Brightness {scene.x4_vcol_tint_brightness:+.0f}%) to {n_meshes} mesh(es) ({n_elems} corners/verts)."
        )
        return {'FINISHED'}


class X4_OT_ResetVertexColorize(bpy.types.Operator):
    bl_idname = "x4.reset_vertex_colorize"
    bl_label = "Reset"
    bl_description = "Restores unbaked live-preview vertex colors (if active) and resets Brightness (0%) and Color Strength (100%)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        global _VCOL_SYNC_GUARD
        scene = context.scene
        restored = restore_colorize_preview(context)

        _VCOL_SYNC_GUARD = True
        try:
            scene.x4_vcol_tint_brightness = 0.0
            scene.x4_vcol_tint_strength = 100.0
        finally:
            _VCOL_SYNC_GUARD = False

        if restored > 0:
            self.report({'INFO'}, f"Restored original vertex colors on {restored} mesh(es).")
        else:
            self.report({'INFO'}, "Reset Brightness to 0% and Color Strength to 100%.")
        return {'FINISHED'}


def draw_vertex_colorize_ui(layout, context):
    scene = context.scene
    box = layout.box()

    hdr = box.row(align=True)
    hdr.label(text="Vertex Colorize (Keep Shading)", icon='GROUP_VCOL')
    if hasattr(scene, "x4_vcol_live_preview"):
        hdr.prop(
            scene,
            "x4_vcol_live_preview",
            text="Preview",
            toggle=True,
            icon='HIDE_OFF' if scene.x4_vcol_live_preview else 'HIDE_ON',
        )

    if not hasattr(scene, "x4_vcol_tint_hex"):
        box.label(text="Waiting for addon reload...", icon='INFO')
        return

    objs, in_edit_mode = get_target_mesh_objects(context)
    if not objs:
        box.label(text="No Mesh Selected", icon='ERROR')
    else:
        if in_edit_mode:
            target_txt = f"Edit Mode (Selected Faces): {objs[0].name}" if len(objs) == 1 else f"Edit Mode ({len(objs)} Meshes)"
            box.label(text=target_txt, icon='EDITMODE_HLT')
        else:
            names = ", ".join(o.name for o in objs)
            if len(names) > 36:
                names = names[:33] + "..."
            box.label(text=f"Target: {names}", icon='MESH_DATA')

    box.prop(scene, "x4_vcol_target_layer", text="Layer")
    box.prop(scene, "x4_vcol_tint_mode", text="Mode")

    if scene.x4_vcol_tint_mode == 'TINT':
        box.prop(scene, "x4_vcol_tint_normalize", text="Normalize Peak Shading")

    box.separator(factor=0.5)

    c_row = box.row(align=True)
    swatch = c_row.row(align=True)
    swatch.scale_x = 0.75
    swatch.prop(scene, "x4_vcol_tint_color", text="")
    c_row.prop(scene, "x4_vcol_tint_hex", text="Hex")
    c_row.operator("x4.pick_vertex_color", text="", icon='EYEDROPPER')

    s_col = box.column(align=True)
    s_col.prop(scene, "x4_vcol_tint_strength", text="Color Strength", slider=True)
    s_col.prop(scene, "x4_vcol_tint_brightness", text="Brightness", slider=True)

    if has_active_colorize_preview(context):
        info_row = box.row(align=True)
        info_row.scale_y = 0.8
        info_row.label(text="Preview active — click Apply to bake", icon='INFO')

    act_row = box.row(align=True)
    act_row.scale_y = 1.25
    apply_sub = act_row.row(align=True)
    apply_sub.enabled = bool(objs)
    apply_sub.operator("x4.apply_vertex_colorize", text="Apply Color", icon='CHECKMARK')
    act_row.operator("x4.reset_vertex_colorize", text="", icon='LOOP_BACK')


_SCENE_PROPS = (
    "x4_vcol_target_layer",
    "x4_vcol_tint_mode",
    "x4_vcol_tint_normalize",
    "x4_vcol_tint_color",
    "x4_vcol_tint_hex",
    "x4_vcol_tint_strength",
    "x4_vcol_tint_brightness",
    "x4_vcol_live_preview",
)


def register_properties():
    bpy.types.Scene.x4_vcol_target_layer = bpy.props.EnumProperty(
        name="Target Layer",
        description="Vertex Color / Color Attribute to colorize",
        items=get_colorize_layer_items,
        update=_on_tint_param_update,
    )
    bpy.types.Scene.x4_vcol_tint_mode = bpy.props.EnumProperty(
        name="Blend Mode",
        description="3ds Max-style vertex color blending mode",
        items=[
            ('TINT', "Colorize / Tint (Keep Shading)", "Replaces existing color with the chosen Hex color while keeping all brighter and darker shading gradations"),
            ('COLOR', "Color (3ds Max Luma Lock)", "Keeps exact perceptual luminance (Y) of each vertex and applies Hue & Saturation of the target color"),
            ('MULTIPLY', "Multiply (3ds Max Layer)", "Multiplies existing vertex colors with the target color"),
            ('OVERLAY', "Overlay (3ds Max Layer)", "Tints midtones while preserving deep shadows and bright highlights"),
            ('REPLACE', "Normal / Flat (Ignore Shading)", "Blends flat target color directly over existing vertex colors without preserving shading at 100%"),
        ],
        default='TINT',
        update=_on_tint_param_update,
    )
    bpy.types.Scene.x4_vcol_tint_normalize = bpy.props.BoolProperty(
        name="Normalize Peak Shading",
        description="Normalizes the mesh's brightest vertex to 1.0 before tinting so re-coloring an already dark/colored mesh hits the exact Hex color without progressive darkening",
        default=True,
        update=_on_tint_param_update,
    )
    bpy.types.Scene.x4_vcol_tint_color = bpy.props.FloatVectorProperty(
        name="Target Color",
        description="Target sRGB vertex color (synchronized with Hex field)",
        subtype='COLOR_GAMMA',
        size=3,
        min=0.0,
        max=1.0,
        default=(1.0, 1.0, 1.0),
        update=_on_tint_color_update,
    )
    bpy.types.Scene.x4_vcol_tint_hex = bpy.props.StringProperty(
        name="Hex Color",
        description="Enter target color as Hex value (e.g. #4A89DC or 4A89DC)",
        default="#FFFFFF",
        maxlen=16,
        update=_on_tint_hex_update,
    )
    bpy.types.Scene.x4_vcol_tint_strength = bpy.props.FloatProperty(
        name="Color Strength",
        description="Strength / intensity of the applied color (0% = neutral shading / original, 100% = full color)",
        default=100.0,
        min=0.0,
        max=100.0,
        subtype='PERCENTAGE',
        update=_on_tint_param_update,
    )
    bpy.types.Scene.x4_vcol_tint_brightness = bpy.props.FloatProperty(
        name="Brightness",
        description="Adjusts overall vertex brightness (-100% to +100%) while preserving darker and brighter shading gradations",
        default=0.0,
        min=-100.0,
        max=100.0,
        subtype='PERCENTAGE',
        update=_on_tint_param_update,
    )
    bpy.types.Scene.x4_vcol_live_preview = bpy.props.BoolProperty(
        name="Live Preview",
        description="Interactively preview color, strength, and brightness changes on the selected mesh in real time (like 3ds Max VertexPaint Preview)",
        default=True,
        update=_on_live_preview_toggle,
    )


def unregister_properties():
    clear_colorize_preview_cache()
    for prop in _SCENE_PROPS:
        if hasattr(bpy.types.Scene, prop):
            delattr(bpy.types.Scene, prop)


classes = (
    X4_OT_VertexOper,
    X4_OT_SelectPaintmodMask,
    X4_OT_PickVertexColor,
    X4_OT_ApplyVertexColorize,
    X4_OT_ResetVertexColorize,
)


def register():
    register_properties()
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    unregister_properties()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

