import os
import re
import xml.dom.minidom
import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy.types import Operator, PropertyGroup
from mathutils import Matrix, Quaternion

from .. import x4_mod_paths


_DUP_SUFFIX_RE = re.compile(r"\.\d+$")


def clean_blender_object_name(name: str) -> str:
    if not name:
        return ""
    return _DUP_SUFFIX_RE.sub("", name.strip())


def _is_helper_mesh_object(obj) -> bool:
    if obj is None or obj.type != "MESH":
        return False
    low = obj.name.lower()
    if ".wreck" in low or "_wreck" in obj.name or ".lod" in low or ".col" in low:
        return True
    if len(obj.users_collection) > 0 and obj.users_collection[0].name.lower() == "hulls":
        return True
    return False


def is_object_marked_diff_remove(obj) -> bool:
    if obj is None or not hasattr(obj, "x4_diff"):
        return False
    return getattr(obj.x4_diff, "action", "NONE") == "REMOVE"


def get_effective_target_name(obj) -> str:
    if obj is None:
        return ""
    if hasattr(obj, "x4_diff"):
        raw = (getattr(obj.x4_diff, "target_name", "") or "").strip()
        if raw:
            return raw
    return clean_blender_object_name(obj.name)


def _resolve_xref_component_name(scene=None) -> str:
    blend_fp = getattr(bpy.data, "filepath", "") or ""
    if blend_fp:
        base = os.path.basename(blend_fp)
        ind = base.find(".")
        comp = base[:ind] if ind != -1 else base
        m_ind = comp.rfind("_macro")
        if m_ind != -1:
            comp = comp[:m_ind]
        if comp:
            return comp
    return "xref_component"


def resolve_xref_target_filepath(scene) -> str:
    if scene is None:
        return ""
    raw = (getattr(scene, "x4_xref_target_file", "") or "").strip()
    if not raw:
        return ""
    if raw.startswith("//") and getattr(bpy.data, "filepath", ""):
        try:
            raw = bpy.path.abspath(raw)
        except Exception:
            pass
    if not os.path.isabs(raw):
        mod_raw = (getattr(scene, "x4_ego_target_mod_path", "") or "").strip()
        if mod_raw:
            mod_dir = x4_mod_paths.normalize_mod_dir(mod_raw)
            raw = os.path.join(mod_dir, raw.lstrip("\\/"))
    norm = os.path.normpath(raw)
    if not norm.lower().endswith(".xml"):
        norm += ".xml"
    return norm


def _classify_object_xml_target(obj, target_name: str):
    if obj.type == "MESH":
        return (
            "MESH_PART",
            f"/components/component/connections/connection[@name='{target_name}']",
            "/components/component/connections",
        )

    if obj.type == "LIGHT" and obj.data is not None:
        ltype = obj.data.type
        if ltype == "POINT":
            ltag = "omni"
        elif ltype == "SPOT":
            ltag = "spot"
        elif ltype == "AREA" and bool(obj.data.get("linear", False)):
            ltag = "box"
        else:
            ltag = "arealight"
        return (
            "LIGHT",
            f"/components/component/layers/layer/lights/{ltag}[@name='{target_name}']",
            "/components/component/layers/layer/lights",
        )

    if obj.type == "SPEAKER":
        return (
            "SOUND",
            f"/components/component/layers/layer/sounds/sound[@name='{target_name}']",
            "/components/component/layers/layer/sounds",
        )

    if obj.type == "EMPTY":
        if obj.get("traileffect") is not None:
            return (
                "EMITTER",
                f"/components/component/layers/layer/trailemitters/emitter[@name='{target_name}']",
                "/components/component/layers/layer/trailemitters",
            )
        if obj.get("effectname") is not None:
            return (
                "EMITTER",
                f"/components/component/layers/layer/effectemitters/emitter[@name='{target_name}']",
                "/components/component/layers/layer/effectemitters",
            )
        if obj.get("particleeffect") is not None:
            return (
                "EMITTER",
                f"/components/component/layers/layer/particleemitters/emitter[@name='{target_name}']",
                "/components/component/layers/layer/particleemitters",
            )
        if obj.get("waypoint") is not None:
            return (
                "WAYPOINT",
                f"/components/component/layers/layer/waypoints/waypoint[@name='{target_name}']",
                "/components/component/layers/layer/waypoints",
            )
        if obj.get("subtype") == 16:
            return (
                "ENVPROBE",
                f"/components/component/layers/layer/envprobes/envprobe[@name='{target_name}']",
                "/components/component/layers/layer/envprobes",
            )

    return (
        "CONN_EMPTY",
        f"/components/component/connections/connection[@name='{target_name}']",
        "/components/component/connections",
    )


def _effective_mesh_parent_and_matrix(obj):
    anc = obj.parent
    while anc is not None and (anc.type != "MESH" or is_object_marked_diff_remove(anc)):
        anc = anc.parent
    if anc is obj.parent:
        return anc, obj.matrix_local
    if anc is None:
        return None, obj.matrix_world
    try:
        inv_parent = anc.matrix_world.inverted()
    except ValueError:
        inv_parent = Matrix.Identity(4)
    return anc, (inv_parent @ obj.matrix_world)


def _append_offset_element_always_or_nonidentity(doc, parent_el, obj, force_include=False, matrix_override=None):
    from .. import better_egosoft_exporter as bee

    mat = matrix_override if matrix_override is not None else obj.matrix_local
    oPos = mat.to_translation()
    oRot = mat.to_quaternion()
    testQ = Quaternion()

    has_pos = oPos.length > 1e-7
    has_rot = oRot != testQ and abs(abs(oRot.w) - 1.0) > 1e-7

    if not force_include and not has_pos and not has_rot:
        return None

    offset_node = doc.createElement("offset")
    parent_el.appendChild(offset_node)

    if force_include or has_pos:
        pos_node = doc.createElement("position")
        pos_node.setAttribute("x", bee.convert_to_string(oPos.x))
        pos_node.setAttribute("y", bee.convert_to_string(oPos.z))
        pos_node.setAttribute("z", bee.convert_to_string(oPos.y))
        offset_node.appendChild(pos_node)

    if has_rot:
        rot_node = doc.createElement("quaternion")
        rot_node.setAttribute("qx", bee.convert_to_string(oRot.x))
        rot_node.setAttribute("qy", bee.convert_to_string(oRot.z))
        rot_node.setAttribute("qz", bee.convert_to_string(oRot.y))
        rot_node.setAttribute("qw", bee.convert_to_string(-oRot.w))
        offset_node.appendChild(rot_node)

    return offset_node


def _build_mesh_xref_connection_node(doc, obj, target_name: str, xref_comp_name: str):
    from .. import better_egosoft_exporter as bee

    dprops = obj.x4_diff
    part_name = clean_blender_object_name(obj.name)
    if dprops.keep_connection_name and target_name:
        conn_name = target_name
    else:
        conn_name = f"ConnectionFor{part_name}"

    eff_parent, eff_mat = _effective_mesh_parent_and_matrix(obj)

    raw_tags = bee.extractTags(obj)
    if not raw_tags and obj.parent is not None and obj.parent.type == "EMPTY" and len(obj.parent.children) == 1:
        raw_tags = bee.extractTags(obj.parent)
    tag_tokens = [t for t in raw_tags.split() if t]
    if "part" not in tag_tokens:
        tag_tokens.append("part")
    tags_str = (" ".join(tag_tokens) + " ") if tag_tokens else "part "

    conn_el = doc.createElement("connection")
    conn_el.setAttribute("name", conn_name)

    groups = (getattr(obj, "groups", "") or "").strip()
    if not groups and obj.parent is not None and obj.parent.type == "EMPTY" and len(obj.parent.children) == 1:
        groups = (getattr(obj.parent, "groups", "") or "").strip()
    if groups:
        conn_el.setAttribute("group", groups)

    conn_el.setAttribute("tags", tags_str)

    val = getattr(obj, "value", 0)
    if val != 0:
        conn_el.setAttribute("value", str(val))

    if eff_parent is not None:
        conn_el.setAttribute("parent", clean_blender_object_name(eff_parent.name))

    is_hidden = bee.EgoHelpers.getTag(obj, "hidden") is True or (
        obj.parent is not None
        and obj.parent.type == "EMPTY"
        and len(obj.parent.children) == 1
        and bee.EgoHelpers.getTag(obj.parent, "hidden") is True
    )
    if is_hidden:
        conn_el.setAttribute("hidden", "true")

    _append_offset_element_always_or_nonidentity(
        doc, conn_el, obj, force_include=False, matrix_override=eff_mat
    )

    parts_el = doc.createElement("parts")
    conn_el.appendChild(parts_el)
    part_el = doc.createElement("part")
    part_el.setAttribute("ref", f"{xref_comp_name}.{part_name}")
    part_el.setAttribute("name", part_name)
    parts_el.appendChild(part_el)
    return conn_el


def _build_empty_connection_node(doc, obj, target_name: str):
    from .. import better_egosoft_exporter as bee

    dprops = obj.x4_diff
    conn_name = target_name if (dprops.keep_connection_name and target_name) else clean_blender_object_name(obj.name)
    tags_str = bee.extractTags(obj)
    if obj.get("extratags") is not None:
        tags_str = tags_str + " " + str(obj.get("extratags"))

    conn_el = doc.createElement("connection")
    conn_el.setAttribute("name", conn_name)

    groups = (getattr(obj, "groups", "") or "").strip()
    if groups:
        conn_el.setAttribute("group", groups)

    conn_el.setAttribute("tags", tags_str)

    val = getattr(obj, "value", 0)
    if val != 0:
        conn_el.setAttribute("value", str(val))

    if obj.parent is not None:
        conn_el.setAttribute("parent", clean_blender_object_name(obj.parent.name))

    if bee.EgoHelpers.getTag(obj, "hidden") is True:
        conn_el.setAttribute("hidden", "true")

    _append_offset_element_always_or_nonidentity(doc, conn_el, obj, force_include=False)

    return conn_el


def _build_full_layer_child_node(doc, obj, kind: str, target_name: str, is_add: bool = False):
    from .. import better_egosoft_exporter as bee

    tmp_layer = doc.createElement("layer")
    if kind == "LIGHT":
        bee.exportLightData(-1, obj, 0, tmp_layer)
    elif kind == "SOUND":
        bee.exportSoundEmitterData(-1, obj, 0, tmp_layer)
    elif kind == "EMITTER":
        if obj.get("traileffect") is not None:
            bee.exportTrailEmitterData(-1, obj, 0, tmp_layer)
        elif obj.get("effectname") is not None:
            bee.exportEffectEmitterData(-1, obj, 0, tmp_layer)
        elif obj.get("particleeffect") is not None:
            bee.exportParticleEmitterData(-1, obj, 0, tmp_layer)
    elif kind == "WAYPOINT":
        bee.exportWaypointData(-1, obj, 0, tmp_layer)
    elif kind == "ENVPROBE":
        bee.exportEnvProbeData(-1, obj, 0, tmp_layer)

    if is_add:
        desired_name = (obj.x4_diff.target_name or "").strip() or clean_blender_object_name(obj.name)
    else:
        desired_name = target_name if (obj.x4_diff.keep_connection_name and target_name) else clean_blender_object_name(obj.name)

    for container in tmp_layer.childNodes:
        if container.nodeType == container.ELEMENT_NODE:
            for item in container.childNodes:
                if item.nodeType == item.ELEMENT_NODE:
                    if desired_name and item.hasAttribute("name"):
                        item.setAttribute("name", desired_name)
                    return item
    return None


def _manual_remove_xpath(node_type: str, target_name: str) -> str:
    t = (target_name or "").strip()
    if not t:
        return ""
    if node_type == "CUSTOM":
        return t
    mapping = {
        "CONNECTION": f"/components/component/connections/connection[@name='{t}']",
        "OMNI": f"/components/component/layers/layer/lights/omni[@name='{t}']",
        "SPOT": f"/components/component/layers/layer/lights/spot[@name='{t}']",
        "AREALIGHT": f"/components/component/layers/layer/lights/arealight[@name='{t}']",
        "BOX": f"/components/component/layers/layer/lights/box[@name='{t}']",
        "TRAIL": f"/components/component/layers/layer/trailemitters/emitter[@name='{t}']",
        "EFFECT": f"/components/component/layers/layer/effectemitters/emitter[@name='{t}']",
        "PARTICLE": f"/components/component/layers/layer/particleemitters/emitter[@name='{t}']",
        "SOUND": f"/components/component/layers/layer/sounds/sound[@name='{t}']",
    }
    return mapping.get(node_type, f"/components/component/connections/connection[@name='{t}']")


def generate_diff_xml_bytes(scene) -> tuple:
    from .. import better_egosoft_exporter as bee

    xref_comp_name = _resolve_xref_component_name(scene)

    doc = xml.dom.minidom.Document()
    diff_el = doc.createElement("diff")
    doc.appendChild(diff_el)

    prev_frame = scene.frame_current
    replace_ops = []
    add_groups = {}
    remove_sels = []
    seen_remove_sels = set()

    try:
        for obj in scene.objects:
            if not hasattr(obj, "x4_diff"):
                continue
            act = obj.x4_diff.action
            if act == "NONE":
                continue
            if _is_helper_mesh_object(obj) and act != "REMOVE":
                continue

            target_name = get_effective_target_name(obj)
            kind, node_xpath, add_parent_xpath = _classify_object_xml_target(obj, target_name)

            if act == "REMOVE":
                if node_xpath not in seen_remove_sels:
                    seen_remove_sels.add(node_xpath)
                    remove_sels.append(node_xpath)

            elif act == "UPDATE_OFFSET":
                if obj.x4_diff.add_offset_node:
                    op_el = doc.createElement("add")
                    op_el.setAttribute("sel", node_xpath)
                else:
                    op_el = doc.createElement("replace")
                    op_el.setAttribute("sel", f"{node_xpath}/offset")
                eff_mat = _effective_mesh_parent_and_matrix(obj)[1] if kind == "MESH_PART" else None
                _append_offset_element_always_or_nonidentity(
                    doc, op_el, obj, force_include=True, matrix_override=eff_mat
                )
                replace_ops.append(op_el)

            elif act == "REPLACE":
                op_el = doc.createElement("replace")
                op_el.setAttribute("sel", node_xpath)
                if kind == "MESH_PART":
                    child_el = _build_mesh_xref_connection_node(doc, obj, target_name, xref_comp_name)
                elif kind == "CONN_EMPTY":
                    child_el = _build_empty_connection_node(doc, obj, target_name)
                else:
                    child_el = _build_full_layer_child_node(doc, obj, kind, target_name, is_add=False)
                if child_el is not None:
                    op_el.appendChild(child_el)
                    replace_ops.append(op_el)

            elif act == "ADD":
                if kind == "MESH_PART":
                    child_el = _build_mesh_xref_connection_node(doc, obj, target_name, xref_comp_name)
                elif kind == "CONN_EMPTY":
                    child_el = _build_empty_connection_node(doc, obj, target_name)
                else:
                    child_el = _build_full_layer_child_node(doc, obj, kind, target_name, is_add=True)
                if child_el is not None:
                    add_groups.setdefault(add_parent_xpath, []).append(child_el)
    finally:
        if scene.frame_current != prev_frame:
            scene.frame_set(prev_frame)

    if hasattr(scene, "x4_diff_extra_removes"):
        for item in scene.x4_diff_extra_removes:
            sel = _manual_remove_xpath(item.node_type, item.target_name)
            if sel and sel not in seen_remove_sels:
                seen_remove_sels.add(sel)
                remove_sels.append(sel)

    op_count = 0
    for r_el in replace_ops:
        diff_el.appendChild(r_el)
        op_count += 1

    for parent_sel, children in add_groups.items():
        add_el = doc.createElement("add")
        add_el.setAttribute("sel", parent_sel)
        for ch in children:
            add_el.appendChild(ch)
        diff_el.appendChild(add_el)
        op_count += len(children)

    for r_sel in remove_sels:
        rem_el = doc.createElement("remove")
        rem_el.setAttribute("sel", r_sel)
        diff_el.appendChild(rem_el)
        op_count += 1

    xml_bytes = doc.toprettyxml(indent="  ", encoding="utf-8")
    xml_bytes = bee.add_space_after_last_attribute(xml_bytes)
    return True, xml_bytes, op_count


def write_scene_diff_xml(scene) -> tuple:
    target_fp = resolve_xref_target_filepath(scene)
    if not target_fp:
        return False, "No Target File specified."

    ok, payload, op_count = generate_diff_xml_bytes(scene)
    if not ok:
        return False, str(payload)

    try:
        parent_dir = os.path.dirname(target_fp)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
        with open(target_fp, "wb") as fp:
            fp.write(payload)
    except OSError as exc:
        return False, f"Failed to write Diff XML '{target_fp}': {exc}"

    return True, f"Wrote Diff XML ({op_count} operation(s)) -> {target_fp}"


def _on_diff_target_name_updated(self, context):
    t = (self.target_name or "").strip()
    if t.lower().startswith("con_") and not self.keep_connection_name:
        self.keep_connection_name = True


class X4_PG_ObjectDiffSettings(PropertyGroup):
    action: EnumProperty(
        name="Diff Action",
        description="How this object should be written into the Xref Target Diff XML",
        items=[
            ("NONE", "None", "Ignore this object in the Diff XML"),
            ("REPLACE", "Replace", "Replace the target XML node (<replace sel='...'>)"),
            ("UPDATE_OFFSET", "Update Offset", "Update only the <offset> of the target XML node"),
            ("ADD", "Add", "Add as a new XML node (<add sel='...'>)"),
            ("REMOVE", "Remove", "Remove the target XML node (<remove sel='...'/>) and skip in XRef export"),
        ],
        default="NONE",
    )
    target_name: StringProperty(
        name="Target Name",
        description="Name of the target XML node to replace/update/remove (leave empty to use this object's name)",
        default="",
        update=_on_diff_target_name_updated,
    )
    keep_connection_name: BoolProperty(
        name="Keep connection name",
        description="Use Target Name as the new <connection name='...'> instead of 'ConnectionFor<part>'",
        default=False,
    )
    add_offset_node: BoolProperty(
        name="Add <offset> (no existing offset)",
        description="Use <add sel='...'> instead of <replace sel='.../offset'> when the vanilla node had no <offset>",
        default=False,
    )


class X4_PG_ManualRemoveEntry(PropertyGroup):
    node_type: EnumProperty(
        name="Type",
        items=[
            ("CONNECTION", "Connection", "/components/component/connections/connection[@name='...']"),
            ("OMNI", "Omni Light", "/components/component/layers/layer/lights/omni[@name='...']"),
            ("SPOT", "Spot Light", "/components/component/layers/layer/lights/spot[@name='...']"),
            ("AREALIGHT", "Area Light", "/components/component/layers/layer/lights/arealight[@name='...']"),
            ("BOX", "Box Light", "/components/component/layers/layer/lights/box[@name='...']"),
            ("TRAIL", "Trail Emitter", "/components/component/layers/layer/trailemitters/emitter[@name='...']"),
            ("EFFECT", "Effect Emitter", "/components/component/layers/layer/effectemitters/emitter[@name='...']"),
            ("PARTICLE", "Particle Emitter", "/components/component/layers/layer/particleemitters/emitter[@name='...']"),
            ("SOUND", "Sound", "/components/component/layers/layer/sounds/sound[@name='...']"),
            ("CUSTOM", "Custom XPath", "Enter full sel='...' XPath directly"),
        ],
        default="CONNECTION",
    )
    target_name: StringProperty(
        name="Target Name / XPath",
        description="Name of the XML node to remove (or full XPath if Type is Custom XPath)",
        default="",
    )


class X4_OT_PickXrefTargetFile(Operator):
    bl_idname = "x4.pick_xref_target_file"
    bl_label = "Select Target File"
    bl_description = "Choose or enter the destination XML file for the <diff> patch"
    bl_options = {"INTERNAL"}

    filepath: StringProperty(
        name="Target File",
        subtype="FILE_PATH",
        default="",
    )
    filter_glob: StringProperty(default="*.xml", options={"HIDDEN"})

    def invoke(self, context, event):
        scene = context.scene
        cur = resolve_xref_target_filepath(scene)
        if cur and os.path.isdir(os.path.dirname(cur)):
            self.filepath = cur
        else:
            start_dir = ""
            t_path = (getattr(scene, "x4_ego_target_path", "") or "").strip()
            m_path = (getattr(scene, "x4_ego_target_mod_path", "") or "").strip()
            mod_dir = x4_mod_paths.normalize_mod_dir(m_path) if m_path else ""

            if t_path:
                res_t = t_path if os.path.isabs(t_path) else (os.path.join(mod_dir, t_path) if mod_dir else t_path)
                res_t = os.path.normpath(res_t)
                if os.path.basename(res_t).lower() == "xref" and os.path.isdir(os.path.dirname(res_t)):
                    start_dir = os.path.dirname(res_t)
                elif os.path.isdir(res_t):
                    start_dir = res_t
            if not start_dir and mod_dir and os.path.isdir(mod_dir):
                start_dir = mod_dir

            if start_dir:
                self.filepath = os.path.join(os.path.normpath(start_dir), "")

        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        picked = (self.filepath or "").strip()
        if not picked:
            return {"CANCELLED"}
        if picked.startswith("//") and getattr(bpy.data, "filepath", ""):
            picked = bpy.path.abspath(picked)
        norm = os.path.normpath(picked)
        if os.path.isdir(norm):
            self.report({"WARNING"}, "Please enter a filename (e.g. missile_dumbfire_light_mk1.xml), not a folder.")
            return {"CANCELLED"}
        if not norm.lower().endswith(".xml"):
            norm += ".xml"
        context.scene.x4_xref_target_file = norm
        return {"FINISHED"}


class X4_OT_WriteDiffXmlNow(Operator):
    bl_description = 'Create or overwrite the Xref Target Diff XML file immediately without re-exporting geometry'
    bl_idname = "x4.write_diff_xml_now"
    bl_label = "Write Diff File Only"
    bl_options = {"REGISTER"}

    def execute(self, context):
        ok, msg = write_scene_diff_xml(context.scene)
        self.report({"INFO"} if ok else {"ERROR"}, msg)
        return {"FINISHED"} if ok else {"CANCELLED"}


class X4_OT_ApplyDiffActionToSelected(Operator):
    bl_description = "Apply the active object's Diff Action to all currently selected objects"
    bl_idname = "x4.apply_diff_action_to_selected"
    bl_label = "Apply Action to Selected"
    bl_options = {"REGISTER", "UNDO"}

    action: StringProperty(default="NONE")

    def execute(self, context):
        count = 0
        for obj in context.selected_objects:
            if hasattr(obj, "x4_diff") and not _is_helper_mesh_object(obj):
                obj.x4_diff.action = self.action
                count += 1
        self.report({"INFO"}, f"Set Diff Action '{self.action}' on {count} object(s).")
        return {"FINISHED"}


class X4_OT_SelectTaggedDiffObject(Operator):
    bl_description = 'Select and focus this tagged object in the 3D Viewport'
    bl_idname = "x4.select_tagged_diff_object"
    bl_label = "Select Object"
    bl_options = {"INTERNAL", "UNDO"}

    object_name: StringProperty(default="")

    def execute(self, context):
        obj = bpy.data.objects.get(self.object_name)
        if obj is None:
            return {"CANCELLED"}
        for o in context.selected_objects:
            o.select_set(False)
        if not obj.hide_get() and not obj.hide_viewport:
            obj.select_set(True)
        context.view_layer.objects.active = obj
        return {"FINISHED"}


class X4_OT_ClearObjectDiffTag(Operator):
    bl_description = "Reset this object's Diff Action back to None"
    bl_idname = "x4.clear_object_diff_tag"
    bl_label = "Clear Diff Tag"
    bl_options = {"INTERNAL", "UNDO"}

    object_name: StringProperty(default="")

    def execute(self, context):
        obj = bpy.data.objects.get(self.object_name)
        if obj is not None and hasattr(obj, "x4_diff"):
            obj.x4_diff.action = "NONE"
        return {"FINISHED"}


class X4_OT_AddManualRemoveEntry(Operator):
    bl_idname = "x4.add_manual_diff_remove"
    bl_label = "Add Remove Entry"
    bl_options = {"INTERNAL", "UNDO"}

    def execute(self, context):
        context.scene.x4_diff_extra_removes.add()
        return {"FINISHED"}


class X4_OT_RemoveManualRemoveEntry(Operator):
    bl_idname = "x4.remove_manual_diff_remove"
    bl_label = "Delete Entry"
    bl_options = {"INTERNAL", "UNDO"}

    index: IntProperty(default=-1)

    def execute(self, context):
        col = context.scene.x4_diff_extra_removes
        if 0 <= self.index < len(col):
            col.remove(self.index)
        return {"FINISHED"}


_ACTION_SHORT_LABEL = {
    "REPLACE": "REPLACE",
    "UPDATE_OFFSET": "OFFSET",
    "ADD": "ADD",
    "REMOVE": "REMOVE",
}

_OBJ_TYPE_ICON = {
    "MESH": "MESH_DATA",
    "LIGHT": "LIGHT_DATA",
    "EMPTY": "EMPTY_DATA",
    "SPEAKER": "SPEAKER",
}


def draw_diff_tools_in_export_panel(layout, context):
    scene = context.scene
    diff_box = layout.box()

    row_tf = diff_box.row(align=True)
    sp_tf = row_tf.split(factor=0.32, align=True)
    sp_tf.label(text="Target File:")
    sub_tf = sp_tf.row(align=True)
    sub_tf.prop(scene, "x4_xref_target_file", text="")
    sub_tf.operator("x4.pick_xref_target_file", text="", icon="FILE_FOLDER")

    tagged_objs = [
        o for o in scene.objects
        if hasattr(o, "x4_diff")
        and o.x4_diff.action != "NONE"
        and (not _is_helper_mesh_object(o) or o.x4_diff.action == "REMOVE")
    ]
    total_tagged = len(tagged_objs) + len(scene.x4_diff_extra_removes)

    hdr_row = diff_box.row(align=True)
    hdr_left = hdr_row.row(align=True)
    hdr_left.alignment = "LEFT"
    hdr_left.prop(
        scene,
        "x4_diff_show_section",
        icon="TRIA_DOWN" if scene.x4_diff_show_section else "TRIA_RIGHT",
        emboss=False,
        text=f"Diff-File Tools ({total_tagged} tagged)",
    )
    if not scene.x4_diff_show_section:
        return

    box_obj = diff_box.box()
    act_obj = context.active_object
    if act_obj is None or not hasattr(act_obj, "x4_diff"):
        box_obj.label(text="No active object selected.", icon="INFO")
    elif _is_helper_mesh_object(act_obj):
        box_obj.label(text=f"{act_obj.name} (Helper LOD/Col/Hull)", icon="INFO")
    else:
        dprops = act_obj.x4_diff
        hdr = box_obj.row(align=True)
        hdr.label(
            text=f"Object: {act_obj.name}",
            icon=_OBJ_TYPE_ICON.get(act_obj.type, "OBJECT_DATA"),
        )

        col_act = box_obj.column(align=True)
        col_act.prop(dprops, "action", text="Action")

        sel_valid = [o for o in context.selected_objects if not _is_helper_mesh_object(o)]
        if len(sel_valid) > 1:
            op_batch = col_act.operator(
                "x4.apply_diff_action_to_selected",
                text=f"Apply '{dprops.action}' to Selected ({len(sel_valid)})",
                icon="COPYDOWN",
            )
            op_batch.action = dprops.action

        if dprops.action in ("REPLACE", "UPDATE_OFFSET", "REMOVE"):
            box_obj.separator(factor=0.4)
            row_tn = box_obj.row(align=True)
            sp_tn = row_tn.split(factor=0.34, align=True)
            sp_tn.label(text="Target Name:")
            sp_tn.prop(dprops, "target_name", text="")
            if not (dprops.target_name or "").strip():
                def_row = box_obj.row()
                def_row.scale_y = 0.75
                def_row.label(text=f"Default: {clean_blender_object_name(act_obj.name)}")

        if dprops.action in ("REPLACE", "ADD"):
            if act_obj.type in ("MESH", "EMPTY"):
                box_obj.prop(dprops, "keep_connection_name")
        elif dprops.action == "UPDATE_OFFSET":
            box_obj.prop(dprops, "add_offset_node")

    box_list = diff_box.box()
    row_lhdr = box_list.row(align=True)
    lhdr_left = row_lhdr.row(align=True)
    lhdr_left.alignment = "LEFT"
    lhdr_left.prop(
        scene,
        "x4_diff_show_tagged_list",
        icon="TRIA_DOWN" if scene.x4_diff_show_tagged_list else "TRIA_RIGHT",
        emboss=False,
        text=f"Tagged Objects ({len(tagged_objs)})",
    )
    if scene.x4_diff_show_tagged_list:
        if not tagged_objs:
            box_list.label(text="No objects tagged yet.")
        else:
            col_items = box_list.column(align=True)
            for obj in tagged_objs:
                act_lbl = _ACTION_SHORT_LABEL.get(obj.x4_diff.action, obj.x4_diff.action)
                eff_t = get_effective_target_name(obj)
                if obj.x4_diff.action == "ADD":
                    desc = f"[{act_lbl}] {obj.name}"
                elif eff_t != clean_blender_object_name(obj.name):
                    desc = f"[{act_lbl}] {obj.name} -> {eff_t}"
                else:
                    desc = f"[{act_lbl}] {obj.name}"

                r = col_items.row(align=True)
                is_act = (obj == context.active_object)
                sel_op = r.operator(
                    "x4.select_tagged_diff_object",
                    text="",
                    icon=_OBJ_TYPE_ICON.get(obj.type, "OBJECT_DATA"),
                    depress=is_act,
                )
                sel_op.object_name = obj.name
                r.separator(factor=0.6)
                r.label(text=desc)
                clr_op = r.operator("x4.clear_object_diff_tag", text="", icon="X")
                clr_op.object_name = obj.name

    box_rem = diff_box.box()
    row_rhdr = box_rem.row(align=True)
    rhdr_left = row_rhdr.row(align=True)
    rhdr_left.alignment = "LEFT"
    rhdr_left.prop(
        scene,
        "x4_diff_show_manual_removes",
        icon="TRIA_DOWN" if scene.x4_diff_show_manual_removes else "TRIA_RIGHT",
        emboss=False,
        text=f"Manual Removes ({len(scene.x4_diff_extra_removes)})",
    )
    row_rhdr.label(text="")
    row_rhdr.operator("x4.add_manual_diff_remove", text="", icon="ADD")

    if scene.x4_diff_show_manual_removes or len(scene.x4_diff_extra_removes) > 0:
        for idx, entry in enumerate(scene.x4_diff_extra_removes):
            r = box_rem.row(align=True)
            sp = r.split(factor=0.38, align=True)
            sp.prop(entry, "node_type", text="")
            sub = sp.row(align=True)
            sub.prop(entry, "target_name", text="")
            del_op = sub.operator("x4.remove_manual_diff_remove", text="", icon="X")
            del_op.index = idx

    row_write = diff_box.row()
    row_write.scale_y = 1.25
    row_write.enabled = bool((getattr(scene, "x4_xref_target_file", "") or "").strip())
    row_write.operator("x4.write_diff_xml_now", text="Write Diff File Only", icon="FILE_TICK")


classes = (
    X4_PG_ObjectDiffSettings,
    X4_PG_ManualRemoveEntry,
    X4_OT_PickXrefTargetFile,
    X4_OT_WriteDiffXmlNow,
    X4_OT_ApplyDiffActionToSelected,
    X4_OT_SelectTaggedDiffObject,
    X4_OT_ClearObjectDiffTag,
    X4_OT_AddManualRemoveEntry,
    X4_OT_RemoveManualRemoveEntry,
)

_SCENE_PROPS = (
    "x4_xref_target_file",
    "x4_diff_extra_removes",
    "x4_diff_show_section",
    "x4_diff_show_tagged_list",
    "x4_diff_show_manual_removes",
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    bpy.types.Object.x4_diff = PointerProperty(type=X4_PG_ObjectDiffSettings)

    bpy.types.Scene.x4_xref_target_file = StringProperty(
        name="Target File",
        description="Destination XML file for the <diff> patch (created if missing, overwritten if existing)",
        default="",
    )
    bpy.types.Scene.x4_diff_extra_removes = CollectionProperty(type=X4_PG_ManualRemoveEntry)
    bpy.types.Scene.x4_diff_show_section = BoolProperty(
        name="Show Diff-File Tools",
        default=True,
    )
    bpy.types.Scene.x4_diff_show_tagged_list = BoolProperty(
        name="Show Tagged Objects",
        default=True,
    )
    bpy.types.Scene.x4_diff_show_manual_removes = BoolProperty(
        name="Show Manual Removes",
        default=False,
    )


def unregister():
    for prop in _SCENE_PROPS:
        if hasattr(bpy.types.Scene, prop):
            delattr(bpy.types.Scene, prop)

    if hasattr(bpy.types.Object, "x4_diff"):
        del bpy.types.Object.x4_diff

    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass

