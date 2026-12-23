import bpy
import os
from bpy.app.handlers import persistent
from bpy_extras.io_utils import ImportHelper

from .. import x4_mod_paths
from . import x4_planet_crafter_p1_planet_earthlike
from .. import x4_mod_paths
from . import x4_planet_crafter_p1_planet_earthlike_mv
from . import x4_planet_crafter_p1_planet_moon
from . import x4_planet_crafter_p1_planet_xenon
from . import x4_planet_crafter_p1_planet_sun
from . import x4_planet_crafter_p1_planet_atmosphere_scattering
from . import x4_planet_crafter_p1_planet_gas
from . import x4_planet_crafter_p1_planet_bd

GAS_SHADERS = ("p1_planet_gas", "p1_planet_gas_mv", "p1_planet_gas_mv_un", "p1_planet_bd")
FAMILY_SURFACE_SHADERS = (
    "p1_planet_earthlike_bor_mv",
    "p1_planet_earthlike_mv_un",
    "p1_planet_xenon",
)
SURFACE_SHADERS = ("p1_planet_earthlike", "p1_planet_earthlike_mv", "p1_planet_moon") + FAMILY_SURFACE_SHADERS


def _default_blendmode_for_shader(shader_name):
    if shader_name == "p1_planet_atmosphere_scattering":
        return "PLANET_ATMOSPHERE"
    return "NONE"


def _effective_blendmode(mat):
    if not mat:
        return "NONE"
    shader_name = mat.get("x4_shader", "NONE")
    stored = (mat.get("x4_blendmode") or "").strip()
    if stored:
        return stored
    return _default_blendmode_for_shader(shader_name)


_IS_SYNCING_SUN_PROBES = False
_LAST_SUN_PROBE_SCENE_SIGNATURE = None


def _sync_sun_probe_on_material(mat, sun_dir=None, sun_col=None, allow_topology_edit=True):
    if not mat or not getattr(mat, "use_nodes", False) or not mat.node_tree:
        return False
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    sundir_node = nodes.get("X4_SunDir_Probe")
    if not sundir_node:
        return False
    try:
        from ..shaders import x4_shader_utils as utils
        if allow_topology_edit:
            target_grp = utils.get_or_create_planet_sundir_group()
            if sundir_node.type == 'GROUP' and sundir_node.node_tree != target_grp:
                out_targets = {
                    out_s.name: [lk.to_socket for lk in out_s.links]
                    for out_s in sundir_node.outputs
                }
                sundir_node.node_tree = target_grp
                for out_name, to_socks in out_targets.items():
                    if out_name in sundir_node.outputs:
                        for ts in to_socks:
                            links.new(sundir_node.outputs[out_name], ts)

        changed, has_uniforms = utils.ensure_planet_sundir_uniform_nodes(
            mat, sundir_node, sun_dir=sun_dir, sun_col=sun_col, allow_topology_edit=allow_topology_edit
        )

        if allow_topology_edit and not has_uniforms:
            if "SunDir" in sundir_node.outputs and sundir_node.outputs["SunDir"].links:
                first_lk = sundir_node.outputs["SunDir"].links[0]
                f_sock, t_sock = first_lk.from_socket, first_lk.to_socket
                links.remove(first_lk)
                links.new(f_sock, t_sock)

        if changed or allow_topology_edit:
            mat.node_tree.update_tag()
            mat.update_tag()
        return True
    except Exception:
        return False


def _get_scene_materials(scene):
    from ..shaders import x4_shader_utils as utils
    seen = set()
    mats = []
    if scene is not None:
        for obj in utils._iter_non_star_scene_objects(scene, include_backdrop=True):
            for slot in getattr(obj, "material_slots", ()):
                m = slot.material
                if (
                    m is not None
                    and not getattr(m, "is_grease_pencil", False)
                    and not m.get("x4_is_preview_mat")
                    and m.name not in seen
                ):
                    seen.add(m.name)
                    mats.append(m)
    for m in bpy.data.materials:
        if (
            m is not None
            and not getattr(m, "is_grease_pencil", False)
            and not m.get("x4_is_preview_mat")
            and m.name not in seen
        ):
            if m.get("x4_shader") or not mats:
                seen.add(m.name)
                mats.append(m)
    mats.sort(key=lambda x: x.name.lower())
    return mats


def refresh_all_scene_planet_sun_probes(scene=None, allow_topology_edit=True, redraw=True):
    global _IS_SYNCING_SUN_PROBES, _LAST_SUN_PROBE_SCENE_SIGNATURE
    if _IS_SYNCING_SUN_PROBES:
        return 0

    _IS_SYNCING_SUN_PROBES = True
    count = 0
    try:
        from mathutils import Vector
        from ..shaders import x4_shader_utils as utils

        if scene is None:
            ctx = getattr(bpy, "context", None)
            scene = getattr(ctx, "scene", None) if ctx else None

        _, best_sun, best_omni = utils._find_primary_scene_lights(
            mat=None, scene=scene, call_vl_update=allow_topology_edit
        )

        mat_planet_pos = {}
        for include_bd in (False, True):
            for obj in utils._iter_non_star_scene_objects(scene, include_backdrop=include_bd):
                if obj.type == 'MESH' and obj.data:
                    pos = utils.get_mesh_world_center(obj)
                    for m in obj.data.materials:
                        if m is not None and m.name not in mat_planet_pos:
                            mat_planet_pos[m.name] = pos

        for m in _get_scene_materials(scene):
            if not m or not getattr(m, "use_nodes", False) or not m.node_tree:
                continue
            if m.node_tree.nodes.get("X4_SunDir_Probe") is None:
                continue
            p_pos = mat_planet_pos.get(m.name, Vector((0.0, 0.0, 0.0)))
            s_dir, s_col = utils.compute_sun_dir_and_color(p_pos, best_sun, best_omni)
            if _sync_sun_probe_on_material(m, sun_dir=s_dir, sun_col=s_col, allow_topology_edit=allow_topology_edit):
                count += 1

        try:
            from . import x4_star_tools
            x4_star_tools.sync_sun_preview_orientations(scene)
        except Exception:
            pass

        _LAST_SUN_PROBE_SCENE_SIGNATURE = _compute_sun_probe_scene_signature(scene)

        if redraw and count > 0:
            try:
                wm = getattr(bpy.context, "window_manager", None)
                if wm:
                    for win in wm.windows:
                        if win.screen:
                            for area in win.screen.areas:
                                if area.type in ('VIEW_3D', 'NODE_EDITOR'):
                                    area.tag_redraw()
            except Exception:
                pass
    finally:
        _IS_SYNCING_SUN_PROBES = False
    return count


def _compute_sun_probe_scene_signature(scene):
    if scene is None:
        return None
    try:
        from ..shaders import x4_shader_utils as utils
        light_sig = []
        planet_sig = []
        has_probe_mat = False
        for obj in utils._iter_non_star_scene_objects(scene, include_backdrop=True):
            if obj.type == 'LIGHT' and obj.data:
                lname = obj.name.lower()
                is_amb_obj = bool(int(obj["x4_is_ambient"])) if ("x4_is_ambient" in obj) else ("ambient" in lname)
                if is_amb_obj or lname.startswith("smallstar"):
                    continue
                eff_e, _, _ = utils._get_effective_light_energy_and_cutoff(obj.data)
                if eff_e <= 1e-5:
                    continue
                mw = obj.matrix_world
                col = getattr(obj.data, "color", (1.0, 1.0, 1.0))
                light_sig.append((
                    obj.name,
                    obj.data.type,
                    bool(getattr(obj, "hide_viewport", False)),
                    tuple(round(float(mw[r][c]), 4) for r in range(3) for c in range(4)),
                    round(float(col[0]), 4),
                    round(float(col[1]), 4),
                    round(float(col[2]), 4),
                    round(float(eff_e), 3),
                ))
            elif obj.type == 'MESH' and obj.data:
                uses_probe = False
                for m in obj.data.materials:
                    if m and getattr(m, "use_nodes", False) and m.node_tree and m.node_tree.nodes.get("X4_SunDir_Probe"):
                        uses_probe = True
                        has_probe_mat = True
                        break
                if uses_probe:
                    tr = utils.get_mesh_world_center(obj)
                    planet_sig.append((obj.name, round(float(tr.x), 1), round(float(tr.y), 1), round(float(tr.z), 1)))
        if not has_probe_mat:
            return None
        light_sig.sort()
        planet_sig.sort()
        return (tuple(light_sig), tuple(planet_sig))
    except Exception:
        return None


@persistent
def _on_depsgraph_update_sun_probes(scene, depsgraph=None):
    global _LAST_SUN_PROBE_SCENE_SIGNATURE
    if _IS_SYNCING_SUN_PROBES:
        return
    sig = _compute_sun_probe_scene_signature(scene)
    if sig is None or sig == _LAST_SUN_PROBE_SCENE_SIGNATURE:
        return
    refresh_all_scene_planet_sun_probes(scene=scene, allow_topology_edit=False, redraw=False)


@persistent
def _on_frame_change_sun_probes(scene, depsgraph=None):
    if _IS_SYNCING_SUN_PROBES:
        return
    sig = _compute_sun_probe_scene_signature(scene)
    if sig is None or sig == _LAST_SUN_PROBE_SCENE_SIGNATURE:
        return
    refresh_all_scene_planet_sun_probes(scene=scene, allow_topology_edit=False, redraw=False)


@persistent
def _on_load_post_sun_probes(_dummy=None):
    global _LAST_SUN_PROBE_SCENE_SIGNATURE
    _LAST_SUN_PROBE_SCENE_SIGNATURE = None
    try:
        scene = getattr(getattr(bpy, "context", None), "scene", None)
        if scene is not None:
            refresh_all_scene_planet_sun_probes(scene=scene, allow_topology_edit=True, redraw=True)
    except Exception:
        pass


def _sync_gas_node_state(mat):
    if not mat or not getattr(mat, "use_nodes", False) or not mat.node_tree:
        return
    nodes = mat.node_tree.nodes
    shader_name = mat.get("x4_shader", "")
    is_surface = shader_name in SURFACE_SHADERS
    is_gas = shader_name in GAS_SHADERS

    mv_node = nodes.get("MV_Mode_Value")
    if mv_node and hasattr(mv_node, "outputs") and mv_node.outputs:
        mv_node.outputs[0].default_value = 1.0 if shader_name in ("p1_planet_gas_mv", "p1_planet_gas_mv_un") else 0.0

    bd_node = nodes.get("BD_Mode_Value")
    if bd_node and hasattr(bd_node, "outputs") and bd_node.outputs:
        bd_node.outputs[0].default_value = 1.0 if shader_name == "p1_planet_bd" else 0.0

    surface_flags = {
        "Is_Moon_Value": 1.0 if shader_name == "p1_planet_moon" else 0.0,
        "Is_Xenon_Value": 1.0 if shader_name == "p1_planet_xenon" else 0.0,
        "MV_Clouds_Value": 1.0 if shader_name in ("p1_planet_earthlike_mv", "p1_planet_earthlike_bor_mv", "p1_planet_earthlike_mv_un") else 0.0,
        "Is_BorMV_Value": 1.0 if shader_name == "p1_planet_earthlike_bor_mv" else 0.0,
        "Is_MVUN_Value": 1.0 if shader_name == "p1_planet_earthlike_mv_un" else 0.0,
    }
    for fname, fval in surface_flags.items():
        fnode = nodes.get(fname)
        if fnode and hasattr(fnode, "outputs") and fnode.outputs:
            fnode.outputs[0].default_value = fval

    sync_groups = [
        (
            "TEX_diffuse_map",
            ["TEX_diffuse_map_NONMV"]
            + [f"TEX_diffuse_map_LYR{idx}" for idx in range(1, 4)]
            + ["TEX_diffuse_map_SH1", "TEX_diffuse_map_SH2"],
        ),
        ("TEX_diffuse_detail_map", [f"TEX_diffuse_detail_map_OCT{idx}" for idx in range(2, 5)]),
        (
            "TEX_uvoffset_map",
            [f"TEX_uvoffset_map_B{idx}" for idx in range(1, 5)]
            + ["TEX_uvoffset_map_SH1", "TEX_uvoffset_map_SH2"],
        ),
        ("TEX_moisture_map", ["TEX_moisture_map_EQP", "TEX_moisture_map_EQM"]),
        (
            "TEX_cloudmap_map",
            [
                "TEX_cloudmap_map_L2",
                "TEX_cloudmap_map_L3",
                "TEX_cloudmap_map_CLASSIC",
                "TEX_cloudmap_map_MASK",
                "TEX_cloudmap_map_TAP2",
                "TEX_cloudmap_map_TAP3",
                "TEX_cloudmap_map_SHAD",
                "TEX_cloudmap_map_SHAD1",
                "TEX_cloudmap_map_SHAD2",
                "TEX_cloudmap_map_SHAD3",
            ],
        ),
        (
            "TEX_densecloudmap_map",
            [
                "TEX_densecloudmap_map_TAP2",
                "TEX_densecloudmap_map_TAP3",
                "TEX_densecloudmap_map_SHAD",
            ],
        ),
        ("TEX_normal_map", ["TEX_normal_map_LYR2", "TEX_normal_map_LYR3"]),
        (
            "TEX_normal_detail_map",
            ["TEX_normal_detail_map_OCT1"]
            + [f"TEX_normal_detail_map_OCT{idx}" for idx in range(2, 5)],
        ),
        ("TEX_citymap_map", ["TEX_citymap_map_100", "TEX_citymap_map_25", "TEX_citymap_map_35"]),
        ("TEX_color_glow_map", ["TEX_color_glow_map_RAW"]),
    ]
    for src_name, clones in sync_groups:
        src = nodes.get(src_name)
        if src and src.type == 'TEX_IMAGE':
            for cname in clones:
                cn = nodes.get(cname)
                if cn and cn.type == 'TEX_IMAGE':
                    cn.image = src.image

    flag_map = {
        "Has_Diff_Value": "TEX_diffuse_map",
        "Has_DiffDetail_Value": "TEX_diffuse_detail_map",
        "Has_Polar_Value": "TEX_polar_map",
        "Has_Height_Value": "TEX_color_height_map",
        "Has_Climate_Value": "TEX_color_climate_map",
        "Has_Water_Value": "TEX_water_map",
        "Has_City_Value": "TEX_citymap_map",
        "Has_Glow_Value": "TEX_color_glow_map",
        "Has_ExtraGlow_Value": "TEX_color_extraglow_map",
        "Has_UvOffset_Value": "TEX_uvoffset_map",
        "Has_Moisture_Value": "TEX_moisture_map",
        "Has_CloudMap_Value": "TEX_cloudmap_map",
        "Has_CloudMask_Value": "TEX_clouds_mask_map",
        "Has_CloudDetMask_Value": "TEX_clouds_detail_mask_map",
        "Has_DenseCloud_Value": "TEX_densecloudmap_map",
        "Has_Norm_Value": "TEX_normal_map",
        "Has_NormDet_Value": "TEX_normal_detail_map",
    }
    for flag_name, tex_name in flag_map.items():
        fn = nodes.get(flag_name)
        tn = nodes.get(tex_name)
        if fn and tn and hasattr(fn, "outputs") and fn.outputs:
            fn.outputs[0].default_value = 1.0 if tn.image is not None else 0.0

    noncolor_slots = ["TEX_normal_map", "TEX_normal_detail_map", "TEX_uvoffset_map", "TEX_color_height_map"]
    if is_gas:
        noncolor_slots.extend(["TEX_diffuse_map", "TEX_diffuse_detail_map", "TEX_color_glow_map"])
    if is_surface:
        noncolor_slots.extend([
            "TEX_diffuse_map", "TEX_diffuse_detail_map", "TEX_polar_map",
            "TEX_color_climate_map", "TEX_water_map", "TEX_citymap_map", "TEX_color_glow_map",
            "TEX_color_extraglow_map", "TEX_environment_map", "TEX_moisture_map", "TEX_cloudmap_map",
            "TEX_clouds_mask_map", "TEX_clouds_detail_mask_map", "TEX_densecloudmap_map",
        ])
    for tname in noncolor_slots:
        tn = nodes.get(tname)
        if tn and tn.type == 'TEX_IMAGE' and tn.image:
            tn.image.colorspace_settings.name = 'Non-Color'
            if (is_surface or is_gas) and tname in ("TEX_normal_map", "TEX_normal_detail_map") and not tn.image.packed_file:
                if (tn.image.filepath or "").lower().endswith(".dds"):
                    try:
                        tn.image.pack()
                    except Exception:
                        pass

    _sync_sun_probe_on_material(mat)

    if shader_name == "p1_planet_atmosphere_scattering":
        from ..shaders import p1_planet_atmosphere_scattering as atmo_sh
        atmo_sh.apply_atmo_blend_mode(mat, _effective_blendmode(mat))


def _extract_existing_props_from_nodes(mat, root_dir=""):
    recovered = {}
    if not mat or not getattr(mat, "use_nodes", False) or not mat.node_tree:
        return recovered
    shader = mat.get("x4_shader", "")
    ui_mod = _get_ui_module_for_shader(shader)
    if ui_mod and hasattr(ui_mod, "export_material_properties"):
        try:
            for item in ui_mod.export_material_properties(mat.node_tree.nodes, root_dir=root_dir):
                name = item.get("name")
                if not name:
                    continue
                if item.get("type") == "Color":
                    r = item.get("r", "0")
                    g = item.get("g", "0")
                    b = item.get("b", "0")
                    a = item.get("a", "255")
                    recovered[name] = f"(color {r} {g} {b} {a})"
                    recovered[name.lower()] = recovered[name]
                elif "value" in item:
                    recovered[name] = item["value"]
                    recovered[name.lower()] = item["value"]
        except Exception:
            pass
    return recovered


def _get_ui_module_for_shader(shader_name):
    mapping = {
        "p1_planet_earthlike": x4_planet_crafter_p1_planet_earthlike,
        "p1_planet_earthlike_mv": x4_planet_crafter_p1_planet_earthlike_mv,
        "p1_planet_earthlike_bor_mv": x4_planet_crafter_p1_planet_earthlike_mv,
        "p1_planet_earthlike_mv_un": x4_planet_crafter_p1_planet_earthlike_mv,
        "p1_planet_moon": x4_planet_crafter_p1_planet_moon,
        "p1_planet_xenon": x4_planet_crafter_p1_planet_xenon,
        "p1_planet_sun": x4_planet_crafter_p1_planet_sun,
        "p1_planet_atmosphere_scattering": x4_planet_crafter_p1_planet_atmosphere_scattering,
        "p1_planet_gas": x4_planet_crafter_p1_planet_gas,
        "p1_planet_gas_mv": x4_planet_crafter_p1_planet_gas,
        "p1_planet_gas_mv_un": x4_planet_crafter_p1_planet_gas,
        "p1_planet_bd": x4_planet_crafter_p1_planet_bd,
    }
    return mapping.get(shader_name)


def get_default_for_current_shader(obj, node_name):
    mat = getattr(obj, "active_material", None)
    if not mat:
        return 0.0
    shader = mat.get("x4_shader", "NONE")
    mod = _get_ui_module_for_shader(shader)
    if mod:
        return getattr(mod, "SHADER_DEFAULTS", {}).get(node_name, 0.0)
    return 0.0


def make_getter(node_name, is_color=False):
    def getter(self):
        obj = self.id_data
        if obj and getattr(obj, "active_material", None) and obj.active_material.use_nodes:
            nodes = obj.active_material.node_tree.nodes
            node = nodes.get(node_name)
            if node:
                val = node.outputs[0].default_value
                if is_color:
                    rgba = list(val)[:4]
                    if node_name == "ColorAtmo_RGB":
                        a_node = nodes.get("ColorAtmo_Alpha_Value")
                        if a_node and hasattr(a_node, "outputs") and a_node.outputs:
                            rgba[3] = float(a_node.outputs[0].default_value)
                    return rgba
                return val

        default_val = get_default_for_current_shader(obj, node_name)
        if is_color and not isinstance(default_val, (list, tuple)):
            return (1.0, 1.0, 1.0, 1.0)
        return default_val
    return getter


def _sync_image_clones_if_dirty(mat):
    if not mat or not getattr(mat, "use_nodes", False) or not mat.node_tree:
        return
    nodes = mat.node_tree.nodes
    dirty = False
    check_flags = (
        ("Has_Diff_Value", "TEX_diffuse_map"),
        ("Has_DiffDetail_Value", "TEX_diffuse_detail_map"),
        ("Has_Polar_Value", "TEX_polar_map"),
        ("Has_Height_Value", "TEX_color_height_map"),
        ("Has_Climate_Value", "TEX_color_climate_map"),
        ("Has_Water_Value", "TEX_water_map"),
        ("Has_City_Value", "TEX_citymap_map"),
        ("Has_Glow_Value", "TEX_color_glow_map"),
        ("Has_ExtraGlow_Value", "TEX_color_extraglow_map"),
        ("Has_UvOffset_Value", "TEX_uvoffset_map"),
        ("Has_Moisture_Value", "TEX_moisture_map"),
        ("Has_CloudMap_Value", "TEX_cloudmap_map"),
        ("Has_CloudMask_Value", "TEX_clouds_mask_map"),
        ("Has_CloudDetMask_Value", "TEX_clouds_detail_mask_map"),
        ("Has_DenseCloud_Value", "TEX_densecloudmap_map"),
        ("Has_Norm_Value", "TEX_normal_map"),
        ("Has_NormDet_Value", "TEX_normal_detail_map"),
    )
    for flag_name, tex_name in check_flags:
        fn = nodes.get(flag_name)
        tn = nodes.get(tex_name)
        if fn and tn and hasattr(fn, "outputs") and fn.outputs:
            want = 1.0 if tn.image is not None else 0.0
            if abs(float(fn.outputs[0].default_value) - want) > 1e-4:
                dirty = True
                break
    if dirty:
        _sync_gas_node_state(mat)


def make_setter(node_name):
    def setter(self, value):
        obj = self.id_data
        if obj and getattr(obj, "active_material", None) and obj.active_material.use_nodes:
            mat = obj.active_material
            _sync_image_clones_if_dirty(mat)
            nodes = mat.node_tree.nodes
            node = nodes.get(node_name)
            if node:
                if hasattr(value, '__iter__'):
                    node.outputs[0].default_value = list(value)
                    if node_name == "ColorAtmo_RGB" and len(value) > 3:
                        alpha_node = nodes.get("ColorAtmo_Alpha_Value")
                        if alpha_node:
                            alpha_node.outputs[0].default_value = value[3]
                else:
                    node.outputs[0].default_value = value
    return setter


SHADER_ITEMS = [
    ("NONE", "--- Select a Shader ---", "This material is not an X4 Planet"),
    ("p1_planet_earthlike", "p1_planet_earthlike", "Standard Earthlike Shader"),
    ("p1_planet_earthlike_mv", "p1_planet_earthlike_mv", "Earthlike Shader with Motion-Vector Clouds & Moisture"),
    ("p1_planet_earthlike_bor_mv", "p1_planet_earthlike_bor_mv", "Boron Ocean Planet Shader (Underwater Cities & MV Clouds)"),
    ("p1_planet_earthlike_mv_un", "p1_planet_earthlike_mv_un", "Earthlike Unlit/Lava/MV Planet Shader"),
    ("p1_planet_moon", "p1_planet_moon", "Moon Shader (Plains, Polar, Cratering, Glow)"),
    ("p1_planet_xenon", "p1_planet_xenon", "Xenon Planet Shader (Metallic Xenon Cities)"),
    ("p1_planet_gas", "p1_planet_gas", "Standard Gas Planet Shader"),
    ("p1_planet_gas_mv", "p1_planet_gas_mv", "Gas Planet Shader with Motion Vectors & Cloud Layers"),
    ("p1_planet_gas_mv_un", "p1_planet_gas_mv_un", "Gas Planet Shader MV (Limb/Unlit Variant)"),
    ("p1_planet_bd", "p1_planet_bd", "Brown Dwarf Shader (Gas + Fresnel Photosphere Glow)"),
    ("p1_planet_sun", "p1_planet_sun", "Sun Shader"),
    ("p1_planet_atmosphere_scattering", "p1_planet_atmosphere_scattering", "Atmosphere Scattering Shader"),
]

BLENDMODE_ITEMS = [
    ("NONE", "NONE (Opaque Surface)", "Standard opaque mode for solid planets, moons, gas giants, and suns"),
    ("PLANET_ATMOSPHERE", "PLANET_ATMOSPHERE (Atmosphere Shell)", "X4 front-culled atmosphere halo mode — standard for p1_planet_atmosphere_scattering"),
    ("ADDITIVE", "ADDITIVE (Additive Glow)", "Additive blending — also used on several X4 planet atmospheres and corona/background meshes"),
    ("SCREEN", "SCREEN", "Screen blending"),
    ("ALPHA8", "ALPHA8 (Alpha Blend)", "Standard alpha blending"),
    ("PREALPHA8", "PREALPHA8", "Premultiplied alpha blending"),
    ("HAZEBLEND", "HAZEBLEND", "Haze blending"),
    ("TWOSIDED", "TWOSIDED", "Two-sided opaque rendering"),
]

PRIORITY_ITEMS = [
    ("OMIT", "Default (Omit attribute)", "Do not write a priority attribute on <material>"),
    ("-1", "-1 (Planet Atmosphere v7)", "Render priority -1 used on modern X4 planet atmospheres"),
    ("0", "0", "Render priority 0"),
    ("1", "1", "Render priority 1"),
]


def get_blendmode_index(self):
    bm = _effective_blendmode(self)
    for i, item in enumerate(BLENDMODE_ITEMS):
        if item[0].upper() == bm.upper():
            return i
    return 0


def set_blendmode_index(self, value):
    prev_bm = _effective_blendmode(self)
    selected_bm = BLENDMODE_ITEMS[value][0]
    self["x4_blendmode"] = selected_bm
    shader_name = self.get("x4_shader", "NONE")
    if shader_name == "p1_planet_atmosphere_scattering":
        from ..shaders import p1_planet_atmosphere_scattering as atmo_sh
        atmo_sh.apply_atmo_blend_mode(self, selected_bm)
    elif shader_name in GAS_SHADERS and ("ALPHA" in prev_bm.upper()) != ("ALPHA" in selected_bm.upper()):
        root_dir = getattr(bpy.context.scene, "x4_root_dir", "") if (bpy.context and getattr(bpy.context, "scene", None)) else ""
        recovered = _extract_existing_props_from_nodes(self, root_dir)
        from ..shaders import p1_planet_gas
        p1_planet_gas.build_gas_planet_shader(self, recovered, root_dir, blend_mode=selected_bm, shader_variant=shader_name)
    else:
        if selected_bm in ("NONE", "TWOSIDED"):
            self.blend_method = 'OPAQUE'
            if hasattr(self, "shadow_method"):
                self.shadow_method = 'OPAQUE'
            self.use_backface_culling = (selected_bm != "TWOSIDED")
        else:
            self.blend_method = 'BLEND'
            if hasattr(self, "shadow_method"):
                self.shadow_method = 'NONE'


def get_priority_index(self):
    pr = str(self.get("x4_priority", "") or "").strip()
    if not pr:
        return 0
    for i, item in enumerate(PRIORITY_ITEMS):
        if item[0] == pr:
            return i
    return 0


def set_priority_index(self, value):
    selected_pr = PRIORITY_ITEMS[value][0]
    if selected_pr == "OMIT":
        if "x4_priority" in self:
            del self["x4_priority"]
    else:
        self["x4_priority"] = selected_pr


def get_shader_index(self):
    val = self.get("x4_shader", "NONE")
    for i, item in enumerate(SHADER_ITEMS):
        if item[0] == val:
            return i
    return 0


def set_shader_index(self, value):
    prev_shader = self.get("x4_shader", "NONE")
    selected_shader = SHADER_ITEMS[value][0]
    if selected_shader == "NONE":
        if "x4_shader" in self:
            del self["x4_shader"]
        return

    root_dir = ""
    if bpy.context and getattr(bpy.context, "scene", None):
        root_dir = getattr(bpy.context.scene, "x4_root_dir", "")

    recovered = _extract_existing_props_from_nodes(self, root_dir)
    self["x4_shader"] = selected_shader

    cur_bm = (self.get("x4_blendmode") or "").strip()
    if selected_shader == "p1_planet_atmosphere_scattering":
        if not cur_bm or cur_bm.upper() == "NONE":
            self["x4_blendmode"] = "PLANET_ATMOSPHERE"
        if "x4_priority" not in self and prev_shader != "p1_planet_atmosphere_scattering":
            self["x4_priority"] = "-1"
    else:
        if not cur_bm or cur_bm.upper() == "PLANET_ATMOSPHERE":
            self["x4_blendmode"] = "NONE"
        if prev_shader == "p1_planet_atmosphere_scattering" and self.get("x4_priority") == "-1":
            del self["x4_priority"]

    eff_bm = _effective_blendmode(self)

    if selected_shader in GAS_SHADERS:
        has_gas_nodes = (
            self.use_nodes and self.node_tree is not None and
            self.node_tree.nodes.get("X4_Gas_V2_Marker") is not None and
            self.node_tree.nodes.get("MV_Mode_Value") is not None and
            self.node_tree.nodes.get("BD_Mode_Value") is not None
        )
        if not has_gas_nodes:
            from ..shaders import p1_planet_gas
            p1_planet_gas.build_gas_planet_shader(self, recovered, root_dir, blend_mode=eff_bm, shader_variant=selected_shader)
        else:
            _sync_gas_node_state(self)
    elif selected_shader in FAMILY_SURFACE_SHADERS:
        has_surface_nodes = (
            self.use_nodes and self.node_tree is not None and
            self.node_tree.nodes.get("X4_Family_V4_Marker") is not None
        )
        if not has_surface_nodes:
            from ..shaders import p1_planet_earthlike_mv
            p1_planet_earthlike_mv.build_earthlike_family_shader(self, recovered, root_dir, blend_mode=eff_bm, shader_variant=selected_shader)
        else:
            _sync_gas_node_state(self)
    elif selected_shader == "p1_planet_earthlike":
        has_earthlike_v4 = (
            self.use_nodes and self.node_tree is not None and
            self.node_tree.nodes.get("X4_Earthlike_V4_Marker") is not None
        )
        if not has_earthlike_v4:
            from ..shaders import p1_planet_earthlike
            p1_planet_earthlike.build_shader(self, recovered, root_dir, blend_mode=eff_bm)
        else:
            _sync_gas_node_state(self)
    elif selected_shader == "p1_planet_earthlike_mv":
        has_mv_v3 = (
            self.use_nodes and self.node_tree is not None and
            self.node_tree.nodes.get("X4_EarthlikeMV_V3_Marker") is not None
        )
        if not has_mv_v3:
            from ..shaders import p1_planet_earthlike_mv
            p1_planet_earthlike_mv.build_shader(self, recovered, root_dir, blend_mode=eff_bm)
        else:
            _sync_gas_node_state(self)
    elif selected_shader == "p1_planet_moon":
        has_moon_v4 = (
            self.use_nodes and self.node_tree is not None and
            self.node_tree.nodes.get("X4_Moon_V4_Marker") is not None
        )
        if not has_moon_v4:
            from ..shaders import p1_planet_moon
            p1_planet_moon.build_shader(self, recovered, root_dir, blend_mode=eff_bm)
        else:
            _sync_gas_node_state(self)
    elif selected_shader == "p1_planet_sun":
        if not (self.use_nodes and self.node_tree and self.node_tree.nodes.get("BaseSamples_Value")):
            from ..shaders import p1_planet_sun
            p1_planet_sun.build_shader(self, recovered, root_dir, blend_mode=eff_bm)
    elif selected_shader == "p1_planet_atmosphere_scattering":
        has_atmo_v3 = (
            self.use_nodes and self.node_tree is not None and
            self.node_tree.nodes.get("X4_SkyAtmo_Scattering") is not None
        )
        if not has_atmo_v3:
            from ..shaders import p1_planet_atmosphere_scattering
            p1_planet_atmosphere_scattering.build_shader(self, recovered, root_dir, blend_mode=eff_bm)
        else:
            _sync_gas_node_state(self)


class X4_Planet_Data_V3(bpy.types.PropertyGroup):
    pass


class X4_OT_LoadMapAuto(bpy.types.Operator, ImportHelper):
    bl_idname = "x4.load_map_auto"
    bl_label = "Load Map"
    bl_options = {'REGISTER', 'UNDO'}
    target_slot: bpy.props.StringProperty(default="BASE")
    filter_glob: bpy.props.StringProperty(default="*.dds;*.png;*.jpg;*.jpeg;*.tif;*.tiff", options={'HIDDEN'})

    def execute(self, context):
        obj = context.active_object
        if not obj or not getattr(obj, "active_material", None) or not obj.active_material.use_nodes:
            return {'CANCELLED'}

        nodes = obj.active_material.node_tree.nodes
        slots = {
            "BASE": ('TEX_diffuse_map', 'TEX_normal_map', ['NormalStr_Value']),
            "DETAIL": ('TEX_diffuse_detail_map', 'TEX_normal_detail_map', ['NormalDetailStr_Value', 'NormalDetailTilingU_Value', 'NormalDetailTilingV_Value']),
            "NORMAL": ('TEX_normal_map', None, ['NormalStr_Value']),
            "NORMAL_DETAIL": ('TEX_normal_detail_map', None, ['NormalDetailStr_Value', 'NormalDetailTilingU_Value', 'NormalDetailTilingV_Value']),
            "CLIMATE": ('TEX_color_climate_map', None, []),
            "HEIGHT": ('TEX_color_height_map', None, []),
            "POLAR": ('TEX_polar_map', None, ['PolarScale_Value', 'IceColScale_Value']),
            "WATER": ('TEX_water_map', None, ['waterStr_Value', 'water_tiling_Value', 'water_tiling_v_Value']),
            "CITY": ('TEX_citymap_map', None, ['citylevel_Value', 'citymapStr_Value', 'citymap_tiling_Value', 'citymap_tiling_v_Value']),
            "GLOW": ('TEX_color_glow_map', None, ['color_glowStr_Value']),
            "EXTRAGLOW": ('TEX_color_extraglow_map', None, ['extraglowlevel_Value', 'color_extraglowStr_Value', 'color_extraglow_tiling_Value', 'color_extraglow_tiling_v_Value']),
            "CLOUD": ('TEX_cloudmap_map', None, ['cloudCutOff_Value', 'cloud_speed_Value', 'cloud_colorfactor_Value']),
            "CLOUDMAP": ('TEX_cloudmap_map', None, ['cloudmapStr_Value', 'cloud_speed_Value', 'cloud_colorfactor_Value']),
            "DENSE_CLOUD": ('TEX_densecloudmap_map', None, ['denseCutOff_Value']),
            "DENSECLOUD": ('TEX_densecloudmap_map', None, ['denseCutOff_Value']),
            "CLOUD_MASK": ('TEX_clouds_mask_map', None, ['CloudsMaskStr_Value', 'CloudsDiffOffsetU_Value']),
            "CLOUDMASK": ('TEX_clouds_mask_map', None, ['CloudsMaskStr_Value', 'CloudsDiffOffsetU_Value']),
            "CLOUD_DETAIL": ('TEX_clouds_detail_mask_map', None, ['CloudsDetailStr_Value', 'CloudsDetailTilingU_Value', 'CloudsDetailTilingV_Value', 'CloudsDetailOffsetU_Value', 'CloudsDetailOffsetV_Value']),
            "CLOUDDET": ('TEX_clouds_detail_mask_map', None, ['CloudsDetailStr_Value', 'CloudsDetailTilingU_Value', 'CloudsDetailTilingV_Value', 'CloudsDetailOffsetU_Value', 'CloudsDetailOffsetV_Value']),
            "UVOFFSET": ('TEX_uvoffset_map', None, ['uvoffsetStr_Value', 'uvoffset_tiling_Value', 'uvoffset_tiling_v_Value']),
            "MOISTURE": ('TEX_moisture_map', None, ['moistureStr_Value', 'moisture_tiling_Value', 'moisture_tiling_v_Value']),
            "ENVIRONMENT": ('TEX_environment_map', None, ['environmentStr_Value']),
        }

        if self.target_slot not in slots:
            return {'CANCELLED'}
        main_name, norm_name, val_nodes = slots[self.target_slot]

        main_node = nodes.get(main_name)
        if not main_node:
            main_node = nodes.new('ShaderNodeTexImage')
            main_node.name = main_name; main_node.label = main_name; main_node.location = (0, 0)

        try:
            img = bpy.data.images.load(self.filepath, check_existing=True)
            shader_type = obj.active_material.get("x4_shader", "NONE")
            if shader_type in SURFACE_SHADERS or shader_type in GAS_SHADERS or self.target_slot in ("NORMAL", "NORMAL_DETAIL", "UVOFFSET", "HEIGHT"):
                img.colorspace_settings.name = 'Non-Color'
            main_node.image = img
        except Exception:
            pass

        for v_name in val_nodes:
            if not nodes.get(v_name):
                n = nodes.new('ShaderNodeValue'); n.name = v_name; n.label = v_name; n.outputs[0].default_value = 1.0

        if norm_name:
            directory = os.path.dirname(self.filepath)
            filename = os.path.basename(self.filepath)
            name, ext = os.path.splitext(filename)
            normal_path = os.path.join(directory, f"{name}_normal{ext}")

            if os.path.exists(normal_path):
                norm_node = nodes.get(norm_name)
                if not norm_node:
                    norm_node = nodes.new('ShaderNodeTexImage')
                    norm_node.name = norm_name; norm_node.label = norm_name; norm_node.location = (main_node.location.x, main_node.location.y - 300)
                try:
                    n_img = bpy.data.images.load(normal_path, check_existing=True)
                    n_img.colorspace_settings.name = 'Non-Color'
                    norm_node.image = n_img
                except Exception:
                    pass

        _sync_gas_node_state(obj.active_material)
        return {'FINISHED'}


class X4_OT_ClearMapAuto(bpy.types.Operator):
    bl_idname = "x4.clear_map_auto"
    bl_label = "Clear Map Slot"
    bl_description = "Clears this texture slot and synchronizes all dependent shader nodes"
    bl_options = {'REGISTER', 'UNDO'}

    node_name: bpy.props.StringProperty(default="")

    def execute(self, context):
        obj = context.active_object
        mat = getattr(obj, "active_material", None) if obj else None
        if not mat or not getattr(mat, "use_nodes", False) or not mat.node_tree:
            return {'CANCELLED'}
        tn = mat.node_tree.nodes.get(self.node_name)
        if tn and tn.type == 'TEX_IMAGE':
            tn.image = None
            _sync_gas_node_state(mat)
        return {'FINISHED'}


class X4_OT_SyncGasPlanetNodes(bpy.types.Operator):
    bl_idname = "x4.sync_gas_planet_nodes"
    bl_label = "Sync Planet Nodes"
    bl_description = "Synchronizes textures (octaves/layers/color space) or rebuilds missing/legacy planet nodes"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obj = context.active_object
        mat = getattr(obj, "active_material", None) if obj else None
        if not mat:
            updated = refresh_all_scene_planet_sun_probes(context.scene)
            if updated:
                self.report({'INFO'}, f"Refreshed sun direction on {updated} planet material(s).")
                return {'FINISHED'}
            return {'CANCELLED'}
        shader = mat.get("x4_shader", "p1_planet_gas")
        root_dir = getattr(context.scene, "x4_root_dir", "")
        recovered = _extract_existing_props_from_nodes(mat, root_dir)
        eff_bm = _effective_blendmode(mat)

        if shader == "p1_planet_earthlike":
            if not mat.use_nodes or not mat.node_tree or not mat.node_tree.nodes.get("X4_Earthlike_V4_Marker"):
                from ..shaders import p1_planet_earthlike
                p1_planet_earthlike.build_shader(mat, recovered, root_dir, blend_mode=eff_bm)
            else:
                _sync_gas_node_state(mat)
        elif shader == "p1_planet_earthlike_mv":
            if not mat.use_nodes or not mat.node_tree or not mat.node_tree.nodes.get("X4_EarthlikeMV_V3_Marker"):
                from ..shaders import p1_planet_earthlike_mv
                p1_planet_earthlike_mv.build_shader(mat, recovered, root_dir, blend_mode=eff_bm)
            else:
                _sync_gas_node_state(mat)
        elif shader == "p1_planet_moon":
            if not mat.use_nodes or not mat.node_tree or not mat.node_tree.nodes.get("X4_Moon_V4_Marker"):
                from ..shaders import p1_planet_moon
                p1_planet_moon.build_shader(mat, recovered, root_dir, blend_mode=eff_bm)
            else:
                _sync_gas_node_state(mat)
        elif shader in FAMILY_SURFACE_SHADERS:
            if not mat.use_nodes or not mat.node_tree or not mat.node_tree.nodes.get("X4_Family_V4_Marker"):
                from ..shaders import p1_planet_earthlike_mv
                p1_planet_earthlike_mv.build_earthlike_family_shader(mat, recovered, root_dir, blend_mode=eff_bm, shader_variant=shader)
            else:
                _sync_gas_node_state(mat)
        elif shader == "p1_planet_atmosphere_scattering":
            if not mat.use_nodes or not mat.node_tree or not mat.node_tree.nodes.get("X4_SkyAtmo_Scattering"):
                from ..shaders import p1_planet_atmosphere_scattering
                p1_planet_atmosphere_scattering.build_shader(mat, recovered, root_dir, blend_mode=eff_bm)
            else:
                _sync_gas_node_state(mat)
        else:
            if shader not in GAS_SHADERS:
                shader = "p1_planet_gas"
            if (
                not mat.use_nodes
                or not mat.node_tree
                or not mat.node_tree.nodes.get("X4_Gas_V2_Marker")
                or not mat.node_tree.nodes.get("MV_Mode_Value")
                or not mat.node_tree.nodes.get("BD_Mode_Value")
            ):
                from ..shaders import p1_planet_gas
                p1_planet_gas.build_gas_planet_shader(mat, recovered, root_dir, blend_mode=eff_bm, shader_variant=shader)
            else:
                _sync_gas_node_state(mat)

        updated = refresh_all_scene_planet_sun_probes(context.scene)
        self.report({'INFO'}, f"Refreshed '{mat.name}' ({updated} planet/atmo sun probe(s) synced).")
        return {'FINISHED'}


class X4_PT_PlanetCrafterPanel(bpy.types.Panel):
    bl_label = "X4 Planet Crafter"
    bl_idname = "X4_PT_planet_crafter_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = x4_mod_paths.CLUSTER_UI_CATEGORY
    bl_order = 4
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return x4_mod_paths.is_cluster_scene_context(context)

    def draw(self, context):
        layout = self.layout
        obj = context.active_object

        if not obj or not getattr(obj, "active_material", None) or not obj.active_material.use_nodes:
            layout.label(text="No active object material with nodes selected", icon='INFO')
            return

        mat = obj.active_material
        props = obj.x4_planet_data_v3
        nodes = mat.node_tree.nodes
        current_shader = mat.get("x4_shader", "NONE")

        box_mat = layout.box()
        box_mat.label(text="Active Material (Collection.Materialname):", icon='MATERIAL')
        box_mat.prop(mat, "name", text="")
        box_mat.prop(mat, "x4_shader_list", text="Shader")
        if current_shader != "NONE":
            box_mat.prop(mat, "x4_blendmode_list", text="Blend Mode")
            box_mat.prop(mat, "x4_priority_list", text="Priority")
            if current_shader == "p1_planet_atmosphere_scattering" and _effective_blendmode(mat).upper() == "NONE":
                warn_box = box_mat.box()
                warn_box.label(text="Blend Mode 'NONE' is opaque in X4!", icon='ERROR')
                warn_box.label(text="Use PLANET_ATMOSPHERE or ADDITIVE.")

        def draw_safe(box, prop_name, node_name, slider=True):
            if hasattr(props, prop_name) and nodes.get(node_name):
                box.prop(props, prop_name, slider=slider)
            else:
                row = box.row(); row.enabled = False
                name_fallback = props.bl_rna.properties[prop_name].name if hasattr(props, prop_name) else prop_name
                row.label(text=name_fallback + " (N/A)")

        def draw_img(box, node_name, text):
            node = nodes.get(node_name)
            if node and node.type == 'TEX_IMAGE':
                box.prop(node, "image", text=text)
            else:
                row = box.row(); row.enabled = False; row.label(text=text + " (N/A)", icon='IMAGE_DATA')

        def draw_img_with_button(box, node_name, text, target_slot):
            node = nodes.get(node_name)
            row = box.row(align=True)
            if node and node.type == 'TEX_IMAGE':
                row.prop(node, "image", text=text)
            else:
                row.label(text=f"{text} (Missing)", icon='IMAGE_DATA')
            op = row.operator("x4.load_map_auto", text="", icon='FILEBROWSER')
            op.target_slot = target_slot
            if node and node.type == 'TEX_IMAGE' and node.image is not None:
                op_clr = row.operator("x4.clear_map_auto", text="", icon='TRASH')
                op_clr.node_name = node_name

        ui_mod = _get_ui_module_for_shader(current_shader)
        if ui_mod and hasattr(ui_mod, "draw"):
            ui_mod.draw(layout, props, nodes, draw_safe, draw_img, draw_img_with_button)
        elif current_shader == "NONE":
            box = layout.box()
            box.label(text="No X4 Planet Shader detected.", icon='INFO')
            box.label(text="Select a shader from the dropdown above")
            box.label(text="to assign it.")
        else:
            layout.label(text="No UI layout available for this shader.", icon='INFO')


classes = (
    X4_OT_LoadMapAuto,
    X4_OT_ClearMapAuto,
    X4_OT_SyncGasPlanetNodes,
    X4_PT_PlanetCrafterPanel,
)


def register():
    bpy.types.Material.x4_shader_list = bpy.props.EnumProperty(
        name="Shader List",
        description="Switch the shader for this material",
        items=SHADER_ITEMS,
        get=get_shader_index,
        set=set_shader_index,
    )
    bpy.types.Material.x4_blendmode_list = bpy.props.EnumProperty(
        name="X4 Blend Mode",
        description="X4 material blendmode attribute exported to material_library.xml (e.g. PLANET_ATMOSPHERE, ADDITIVE, NONE)",
        items=BLENDMODE_ITEMS,
        get=get_blendmode_index,
        set=set_blendmode_index,
    )
    bpy.types.Material.x4_priority_list = bpy.props.EnumProperty(
        name="X4 Render Priority",
        description="Optional X4 material priority attribute (e.g. -1 for modern planet atmospheres)",
        items=PRIORITY_ITEMS,
        get=get_priority_index,
        set=set_priority_index,
    )
    if not hasattr(bpy.types.Scene, "x4_root_dir"):
        bpy.types.Scene.x4_root_dir = bpy.props.StringProperty(
            name="X4 Root Directory",
            description="Root directory of X4 or your mod. Paths will be resolved relative to it.",
            subtype='DIR_PATH',
            default="",
        )

    prop_specs = {}
    modules = [
        x4_planet_crafter_p1_planet_earthlike,
        x4_planet_crafter_p1_planet_earthlike_mv,
        x4_planet_crafter_p1_planet_moon,
        x4_planet_crafter_p1_planet_xenon,
        x4_planet_crafter_p1_planet_sun,
        x4_planet_crafter_p1_planet_atmosphere_scattering,
        x4_planet_crafter_p1_planet_gas,
        x4_planet_crafter_p1_planet_bd,
    ]

    for mod in modules:
        if hasattr(mod, 'SHADER_PROPS'):
            for prop_key, data in mod.SHADER_PROPS.items():
                p_min = data.get('min', 0.0)
                p_max = data.get('max', 1.0)
                s_min = data.get('soft_min', p_min)
                s_max = data.get('soft_max', p_max)
                if prop_key not in prop_specs:
                    prop_specs[prop_key] = dict(data)
                    prop_specs[prop_key]['soft_min'] = s_min
                    prop_specs[prop_key]['soft_max'] = s_max
                else:
                    prop_specs[prop_key]['min'] = min(prop_specs[prop_key].get('min', 0.0), p_min)
                    prop_specs[prop_key]['max'] = max(prop_specs[prop_key].get('max', 1.0), p_max)
                    if 'soft_min' in data:
                        prop_specs[prop_key]['soft_min'] = min(prop_specs[prop_key].get('soft_min', p_min), s_min)
                    if 'soft_max' in data:
                        prop_specs[prop_key]['soft_max'] = max(prop_specs[prop_key].get('soft_max', p_max), s_max)

    annotations = {}
    for prop_key, data in prop_specs.items():
        p_type = data.get('type', 'float')
        name = data.get('name', prop_key)
        node = data.get('node')

        if p_type == 'float':
            p_min = data.get('min', 0.0)
            p_max = data.get('max', 1.0)
            s_min = max(p_min, data.get('soft_min', p_min))
            s_max = min(p_max, data.get('soft_max', p_max))
            annotations[prop_key] = bpy.props.FloatProperty(
                name=name,
                min=p_min,
                max=p_max,
                soft_min=s_min,
                soft_max=s_max,
                get=make_getter(node, is_color=False),
                set=make_setter(node),
            )
        elif p_type == 'color':
            annotations[prop_key] = bpy.props.FloatVectorProperty(
                name=name,
                subtype='COLOR',
                size=4,
                min=data.get('min', 0.0),
                max=data.get('max', 1.0),
                soft_min=data.get('min', 0.0),
                soft_max=data.get('max', 1.0),
                get=make_getter(node, is_color=True),
                set=make_setter(node),
            )

    X4_Planet_Data_V3.__annotations__ = annotations
    bpy.utils.register_class(X4_Planet_Data_V3)

    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Object.x4_planet_data_v3 = bpy.props.PointerProperty(type=X4_Planet_Data_V3)

    if _on_depsgraph_update_sun_probes not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_on_depsgraph_update_sun_probes)
    if _on_frame_change_sun_probes not in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.append(_on_frame_change_sun_probes)
    if _on_load_post_sun_probes not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load_post_sun_probes)


def unregister():
    for h_list, h_fn in (
        (bpy.app.handlers.depsgraph_update_post, _on_depsgraph_update_sun_probes),
        (bpy.app.handlers.frame_change_post, _on_frame_change_sun_probes),
        (bpy.app.handlers.load_post, _on_load_post_sun_probes),
    ):
        while h_fn in h_list:
            h_list.remove(h_fn)

    for attr in ("x4_shader_list", "x4_blendmode_list", "x4_priority_list"):
        if hasattr(bpy.types.Material, attr):
            delattr(bpy.types.Material, attr)
    if hasattr(bpy.types.Object, "x4_planet_data_v3"):
        del bpy.types.Object.x4_planet_data_v3
    if hasattr(bpy.types.Scene, "x4_root_dir"):
        delattr(bpy.types.Scene, "x4_root_dir")

    if hasattr(X4_Planet_Data_V3, '__annotations__'):
        X4_Planet_Data_V3.__annotations__.clear()

    bpy.utils.unregister_class(X4_Planet_Data_V3)
    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass
