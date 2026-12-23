import os
import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    FloatVectorProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)


from .. import x4_mod_paths


def _default_game_root():
    rem = x4_mod_paths.get_remembered_unpacked_x4_root() or x4_mod_paths.get_saved_cluster_root_path()
    if rem and os.path.isdir(rem):
        return rem
    candidate = r"e:\Proggis\X4_Modding\X4_Entpackt_900"
    if os.path.isdir(candidate):
        return candidate
    return ""


from contextlib import contextmanager

_REGION_BATCH_DEPTH = 0


@contextmanager
def suspend_region_updates():
    global _REGION_BATCH_DEPTH
    _REGION_BATCH_DEPTH += 1
    try:
        yield
    finally:
        _REGION_BATCH_DEPTH = max(0, _REGION_BATCH_DEPTH - 1)


def _find_owner_object(prop_group, attr_name):
    for obj in bpy.data.objects:
        if getattr(obj, attr_name, None) == prop_group:
            return obj
    return None


def _sync_spline_appearance(self, context):
    if _REGION_BATCH_DEPTH > 0:
        return
    obj = _find_owner_object(self, "x4sc_spline")
    if obj is None or obj.data is None:
        return
    if obj.type == 'CURVE':
        obj.data.bevel_depth = max(100.0, self.tube_radius)
    from . import nebula_shader
    nebula_shader.apply_region_preview_shader(obj)


def _sync_volume_geometry(self, context):
    if _REGION_BATCH_DEPTH > 0:
        return
    obj = _find_owner_object(self, "x4sc_spline")
    if obj is None or obj.type != 'MESH' or not self.is_x4_spline:
        return
    from . import spline_tools
    spline_tools.rebuild_volume_mesh(obj)
    from . import nebula_shader
    nebula_shader.apply_region_preview_shader(obj)


def _on_xml_path_updated(self, context):
    path = bpy.path.abspath(self.spline_xml_path).strip()
    if not path or not os.path.isfile(path):
        self.xml_spline_items.clear()
        self.xml_spline_index = 0
        return
    from . import spline_tools
    scene = getattr(context, "scene", None) or bpy.context.scene
    if scene is not None:
        spline_tools.scan_xml_spline_regions(scene, path)


def _on_drop_lines_toggled(self, context):
    from . import object_tools
    object_tools.sync_drop_lines_handler(self.show_drop_lines)


def _on_proxy_toggle(self, context):
    obj = _find_owner_object(self, "x4sc_asset")
    if obj is None:
        return
    from . import object_tools
    object_tools.apply_proxy_visibility(obj)


class X4SC_PG_SplineObject(bpy.types.PropertyGroup):
    is_x4_spline: BoolProperty(
        name="Is X4 Region",
        description="Marks this object as an X4 region boundary (splinetube, sphere, cylinder, or box)",
        default=False,
    )
    boundary_shape: EnumProperty(
        name="Boundary Shape",
        description="X4 region boundary geometry class",
        items=[
            ('SPLINETUBE', "Spline Tube", "<boundary class='splinetube'>"),
            ('SPHERE', "Sphere", "<boundary class='sphere'>"),
            ('CYLINDER', "Cylinder", "<boundary class='cylinder'>"),
            ('BOX', "Box", "<boundary class='box'>"),
        ],
        default='SPLINETUBE',
    )
    region_kind: EnumProperty(
        name="Region Content",
        description="Visual & export style of this region",
        items=[
            ('NEBULA', "Nebula Fog", "Gas/volumetric nebula region"),
            ('ASTEROIDS', "Asteroid Field", "Resource/asteroid belt region"),
            ('MIXED', "Nebula + Asteroids", "Nebula clouds combined with asteroid fields"),
            ('HAZARD', "Hazard Field", "Hazardous/damage nebula region"),
        ],
        default='NEBULA',
        update=_sync_spline_appearance,
    )
    region_name: StringProperty(
        name="Region Name",
        description="X4 region macro name in region_definitions.xml (boundaries with the same Region Name export into the same <region>)",
        default="custom_sector_nebula_01",
    )
    tube_radius: FloatProperty(
        name="Tube Radius (m)",
        description="Radius of the splinetube boundary (<size r='...'/>) in meters",
        default=18000.0,
        min=100.0,
        max=500000.0,
        step=50000,
        precision=0,
        update=_sync_spline_appearance,
    )
    volume_radius: FloatProperty(
        name="Radius (m)",
        description="Radius in meters (<size r='...'/>) for sphere or cylinder boundary",
        default=40000.0,
        min=100.0,
        max=500000.0,
        step=100000,
        precision=0,
        update=_sync_volume_geometry,
    )
    volume_height: FloatProperty(
        name="Height (m)",
        description="Vertical height in meters (<size linear='...'/>) for cylinder boundary",
        default=25000.0,
        min=100.0,
        max=500000.0,
        step=100000,
        precision=0,
        update=_sync_volume_geometry,
    )
    volume_box_size: FloatVectorProperty(
        name="Box Size (m)",
        description="Side lengths (X, Y-depth, Z-height) in meters for box boundary",
        subtype='XYZ',
        size=3,
        default=(60000.0, 60000.0, 25000.0),
        min=100.0,
        max=1000000.0,
        update=_sync_volume_geometry,
    )
    invert_boundary: BoolProperty(
        name="Invert (Cutout Tunnel)",
        description="Exports invert='true' to carve an empty space out of other boundaries in the same region",
        default=False,
        update=_sync_spline_appearance,
    )
    falloff_preset: EnumProperty(
        name="Falloff Profile",
        description="Lateral and radial density falloff along and across the region boundary",
        items=[
            ('TAPERED', "Tapered Ends", "Fades smoothly to 0 at ends and toward outer edge"),
            ('UNIFORM_SOFT', "Uniform + Soft Edge", "Full density inside, fades cleanly toward boundary wall"),
            ('SHARP', "Uniform + Sharp Edge", "Constant density until 99% boundary radius"),
        ],
        default='TAPERED',
        update=_sync_spline_appearance,
    )
    falloff_lateral_steps: StringProperty(
        name="Lateral Steps",
        description="Optional custom <lateral> step pairs 'pos:val, ...' (empty = use Falloff Profile)",
        default="",
        update=_sync_spline_appearance,
    )
    falloff_radial_steps: StringProperty(
        name="Radial Steps",
        description="Optional custom <radial> step pairs 'pos:val, ...' (empty = use Falloff Profile)",
        default="",
        update=_sync_spline_appearance,
    )
    region_density: FloatProperty(
        name="Region Density",
        description="Base density attribute on the <region> tag (default 1.0 - 1.5)",
        default=1.0,
        min=0.0,
        max=100.0,
    )
    noisescale: FloatProperty(
        name="Noise Scale",
        description="Perlin noise scale in meters (also drives viewport cloud size)",
        default=12000.0,
        min=100.0,
        max=500000.0,
        update=_sync_spline_appearance,
    )
    seed: IntProperty(
        name="Seed",
        description="Perlin noise seed (>= 1)",
        default=8888,
        min=1,
        update=_sync_spline_appearance,
    )
    minnoisevalue: FloatProperty(
        name="Min Noise",
        description="Minimum Perlin noise cutoff below which fog/asteroids are omitted",
        default=0.15,
        min=0.0,
        max=1.0,
        update=_sync_spline_appearance,
    )
    maxnoisevalue: FloatProperty(
        name="Max Noise",
        description="Maximum Perlin noise cutoff",
        default=1.0,
        min=0.0,
        max=1.0,
        update=_sync_spline_appearance,
    )
    include_nebula: BoolProperty(
        name="Nebula Fog (<nebula>)",
        description="Includes a <nebula> local/uniform fog field in <fields>",
        default=True,
        update=_sync_spline_appearance,
    )
    nebula_color: FloatVectorProperty(
        name="Region Color",
        description="RGB color (converted to 0..255 uniform/local RGB in X4 XML and shown in shader)",
        subtype='COLOR',
        size=3,
        min=0.0,
        max=1.0,
        default=(0.35, 0.62, 0.95),
        update=_sync_spline_appearance,
    )
    local_density: FloatProperty(
        name="Local Density",
        description="Density of local fog inside the region (localdensity)",
        default=0.075,
        min=0.0,
        max=20.0,
        update=_sync_spline_appearance,
    )
    uniform_density: FloatProperty(
        name="Uniform Density",
        description="Density of uniform ambient fog inside the region (uniformdensity)",
        default=0.30,
        min=0.0,
        max=20.0,
        update=_sync_spline_appearance,
    )
    fog_distance: FloatProperty(
        name="Fog Distance (m)",
        description="Background fog distance in meters (fogdistance)",
        default=15000.0,
        min=500.0,
        max=500000.0,
    )
    background_fog: BoolProperty(
        name="Background Fog",
        description="Sets backgroundfog='true'/'false' on <nebula>",
        default=False,
    )
    resources: EnumProperty(
        name="Gas Resource",
        description="Optional gatherable gas ware associated with this nebula",
        items=[
            ('NONE', "None", "No gas resource attribute"),
            ('hydrogen', "Hydrogen", "resources='hydrogen'"),
            ('helium', "Helium", "resources='helium'"),
            ('methane', "Methane", "resources='methane'"),
        ],
        default='hydrogen',
    )
    include_volumetric: BoolProperty(
        name="Volumetric Fog",
        description="Includes a <volumetricfog> cloud field inside the region",
        default=True,
    )
    volumetric_medium: EnumProperty(
        name="Fog Medium",
        description="X4 volumetric fog medium preset",
        items=[
            ('fog_whiteblue', "fog_whiteblue", "White-blue wispy cloud medium"),
            ('fog_purplethin', "fog_purplethin", "Purple thin nebula medium (Boron style)"),
            ('fog_asteroidbelt', "fog_asteroidbelt", "Dense dust/asteroid belt fog"),
            ('fog_wreckfield', "fog_wreckfield", "Amber/warm wreckfield dust fog"),
            ('fog_greystructure', "fog_greystructure", "Grey structured dust medium"),
            ('fog_dangerregion', "fog_dangerregion", "Hazard region volumetric medium"),
            ('hydrogen', "hydrogen", "Hydrogen volumetric medium"),
            ('helium', "helium", "Helium volumetric medium"),
        ],
        default='fog_whiteblue',
    )
    volumetric_texture: EnumProperty(
        name="Fog Texture",
        description="X4 volumetric fog mask texture",
        items=[
            ('assets/textures/environments/fog_maskrnd_06_gui', "fog_maskrnd_06_gui", "Organic masked cloud puffs"),
            ('assets/textures/environments/fog_maskrnd_07', "fog_maskrnd_07", "Soft rounded gas puffs"),
            ('assets/textures/environments/fog_smoothclouds_03', "fog_smoothclouds_03", "Smooth layered nebula clouds"),
            ('assets/textures/environments/fog_pattern_01_gui', "fog_pattern_01_gui", "Structured pattern clouds"),
        ],
        default='assets/textures/environments/fog_maskrnd_06_gui',
    )
    volumetric_size: FloatProperty(
        name="Cloud Size (m)",
        description="Base size of volumetric fog elements in meters",
        default=32000.0,
        min=1000.0,
        max=250000.0,
    )
    volumetric_sizevariation: FloatProperty(
        name="Size Variation",
        description="Random size variation factor (0..1)",
        default=0.50,
        min=0.0,
        max=1.0,
    )
    volumetric_density: FloatProperty(
        name="Fog DensityFactor",
        description="Volumetric fog densityfactor (typically 0.001 - 0.1)",
        default=0.025,
        min=0.0,
        max=10.0,
        precision=4,
        update=_sync_spline_appearance,
    )
    volumetric_multiplier: FloatProperty(
        name="Fog Multiplier",
        description="Volumetric fog multiplier",
        default=1.5,
        min=0.0,
        max=10.0,
    )
    volumetric_medium_custom: StringProperty(
        name="Custom Medium",
        description="Preserves exact X4/DLC medium name when not in the quick preset dropdown",
        default="",
    )
    volumetric_texture_custom: StringProperty(
        name="Custom Texture",
        description="Preserves exact X4/DLC volumetric fog texture path when not in the quick preset dropdown",
        default="",
    )
    asteroid_group: EnumProperty(
        name="Asteroid Group",
        description="Optional <asteroid groupref='...'/> exported inside <fields> for asteroid/mixed regions",
        items=[
            ('NONE', "None", "Do not emit <asteroid> entries"),
            ('asteroid_ore_l', "Ore (Mixed S-L)", "Exports asteroid_ore_l / m / s fields"),
            ('asteroid_silicon_l', "Silicon (Mixed S-L)", "Exports asteroid_silicon_l / m / s fields"),
            ('asteroid_ice_l', "Ice (Mixed S-L)", "Exports asteroid_ice_l / m / s fields"),
            ('asteroid_ore_xl', "Rich Ore + Nividium", "Exports dense ore + silicon + crystal fields"),
        ],
        default='NONE',
        update=_sync_spline_appearance,
    )
    show_asteroid_preview: BoolProperty(
        name="3D Asteroid Field Preview",
        description="Generates a real-time Geometry Nodes 3D asteroid scatter following radial/lateral falloff and 3D noise",
        default=True,
        update=_sync_spline_appearance,
    )
    preview_asteroid_count: IntProperty(
        name="Sample Points",
        description="Number of interior sample candidates before radial/lateral falloff and Perlin noise culling",
        default=1400,
        min=100,
        max=8000,
        update=_sync_spline_appearance,
    )
    preview_asteroid_scale: FloatProperty(
        name="Asteroid Visual Scale",
        description="Visual size multiplier for preview asteroid rocks inside the region",
        default=1.0,
        min=0.1,
        max=10.0,
        update=_sync_spline_appearance,
    )
    show_cloud_preview: BoolProperty(
        name="3D Nebula Cloud Preview",
        description="Generates overlapping 3D wispy gas cloud puffs inside nebula/mixed/hazard regions",
        default=True,
        update=_sync_spline_appearance,
    )
    preview_cloud_count: IntProperty(
        name="Cloud Puffs",
        description="Number of lightweight 3D gas cloud puffs before falloff and noise filtering",
        default=65,
        min=8,
        max=300,
        update=_sync_spline_appearance,
    )


class X4SC_PG_AssetObject(bpy.types.PropertyGroup):
    is_x4_asset: BoolProperty(
        name="Is X4 Asset",
        default=False,
    )
    asset_kind: StringProperty(
        name="Type",
        default="GATE",
    )
    macro_ref: StringProperty(
        name="Macro Ref",
        description="X4 macro name referenced in zones.xml / sectors.xml",
        default="props_gates_anc_gate_macro",
    )
    xml_rel_path: StringProperty(
        name="Asset XML Path",
        description="Relative path inside the unpacked X4 game folder for background model loading",
        default="assets/props/gates/props_gates_anc_gate.xml",
    )
    target_sector: StringProperty(
        name="Target / Note",
        description="Optional destination sector or connection label",
        default="",
    )
    has_real_mesh: BoolProperty(
        name="Real Model Loaded",
        default=False,
    )
    show_dummy_proxy: BoolProperty(
        name="Use Dummy Proxy",
        description="Displays the lightweight dummy proxy instead of hiding it for loaded real X4 meshes",
        default=True,
        update=_on_proxy_toggle,
    )


_UPDATING_GATE_TARGET = False
_UPDATING_PATHS = False
_LAST_AUTO_PREFIX = ""
_MOD_ENUM_REF_CACHE = []


def _enum_import_sectors(self, context):
    from . import universe_index
    scene = getattr(context, "scene", None) or bpy.context.scene
    cmacro = getattr(self, "import_cluster", "__NONE__") if self else "__NONE__"
    return universe_index.get_sector_enum_items(scene, cmacro)


def _on_import_cluster_updated(self, context):
    self.import_sector = "__NONE__"


def _is_base_game_or_dlc_dir(path_str, game_root_str):
    if not path_str or not path_str.strip():
        return False, ""
    norm = os.path.normcase(os.path.normpath(bpy.path.abspath(path_str).strip()))
    game_norm = os.path.normcase(os.path.normpath(bpy.path.abspath(game_root_str).strip())) if game_root_str and game_root_str.strip() else ""

    if game_norm and norm == game_norm:
        return True, "Game directory itself cannot be selected as Target Mod."

    base_name = os.path.basename(norm)
    if base_name.startswith("ego_dlc_"):
        return True, "Official DLC folders cannot be selected as Target Mod."

    if os.path.isdir(norm) and not os.path.isfile(os.path.join(norm, "content.xml")):
        if os.path.isfile(os.path.join(norm, "X4.exe")):
            return True, "X4 game installation cannot be selected as Target Mod."
        if os.path.isdir(os.path.join(norm, "extensions")) and os.path.isdir(os.path.join(norm, "maps", "xu_ep2_universe")):
            return True, "Unpacked X4 base game cannot be selected as Target Mod."
        if game_norm:
            for vanilla_sub in ("maps", "libraries", "assets", "t", "md", "aiscripts", "extensions"):
                if norm == os.path.join(game_norm, vanilla_sub) or norm.startswith(os.path.join(game_norm, vanilla_sub) + os.sep):
                    if vanilla_sub != "extensions" or base_name == "extensions":
                        return True, "Base game folder cannot be selected as Target Mod."

    return False, ""


def _on_data_paths_updated(self, context):
    from . import universe_index
    universe_index.clear_cache()


def _enum_sector_target_mods(self, context):
    global _MOD_ENUM_REF_CACHE
    from .. import x4_universe_core as ucore
    items = [("__NONE__", "Select Target Mod...", "Choose a Target Mod folder for Sector Export")]
    seen = set()
    seen_mod_loc_ids = set()

    def _add_dir(dpath, tag_label, is_mod_loc=False):
        if not dpath or not os.path.isdir(dpath):
            return
        norm = os.path.normpath(dpath)
        key = os.path.normcase(os.path.abspath(norm))
        if key in seen:
            return
        base = os.path.basename(norm)
        if base.lower().startswith("ego_dlc_"):
            return
        dir_ids = x4_mod_paths.get_extension_ids(norm)
        if not is_mod_loc and (dir_ids & seen_mod_loc_ids):
            return
        seen.add(key)
        if is_mod_loc:
            seen_mod_loc_ids.update(dir_ids)
        ext_id = ucore.get_mod_extension_id(norm)
        disp = f"{base}" if ext_id.lower() == base.lower() else f"{base} ({ext_id})"
        items.append((norm, f"{disp} [{tag_label}]", norm))

    for md in x4_mod_paths.get_mod_locations(context=context, existing_only=True):
        _add_dir(md, "Mod Location", is_mod_loc=True)

    root_p = ""
    if self is not None and getattr(self, "x4_game_root", "").strip():
        root_p = x4_mod_paths.normalize_mod_dir(self.x4_game_root)
    if not root_p:
        root_p = ucore.resolve_root_path(context=context)

    if root_p and os.path.isdir(root_p):
        ext_root = os.path.join(root_p, "extensions")
        if os.path.isdir(ext_root):
            try:
                for entry in sorted(os.listdir(ext_root)):
                    full_p = os.path.join(ext_root, entry)
                    if os.path.isdir(full_p):
                        _add_dir(full_p, "extensions/")
            except OSError:
                pass

    items.append(("__CUSTOM__", "Custom Mod Folder...", "Specify a custom target mod folder path"))
    _MOD_ENUM_REF_CACHE = items
    return _MOD_ENUM_REF_CACHE


def _auto_sync_file_prefix(props, mod_dir):
    global _LAST_AUTO_PREFIX
    if not mod_dir or not os.path.isdir(mod_dir):
        return
    from . import sector_export
    detected = sector_export.detect_sector_mod_file_prefix(mod_dir)
    cur = (props.file_prefix or "").strip()
    if not cur or cur == _LAST_AUTO_PREFIX:
        props.file_prefix = detected
        _LAST_AUTO_PREFIX = detected


def _on_target_mod_enum_updated(self, context):
    global _UPDATING_PATHS
    if _UPDATING_PATHS:
        return
    sel = self.target_mod_enum
    _UPDATING_PATHS = True
    try:
        if sel == "__NONE__":
            self.x4_target_mod_root = ""
            self.target_mod_error = ""
        elif sel != "__CUSTOM__":
            self.x4_target_mod_root = sel
            self.target_mod_error = ""
            _auto_sync_file_prefix(self, sel)
    finally:
        _UPDATING_PATHS = False
    from . import universe_index
    universe_index.clear_cache()


def _on_target_mod_updated(self, context):
    global _UPDATING_PATHS
    if _UPDATING_PATHS:
        return
    is_bad, msg = _is_base_game_or_dlc_dir(self.x4_target_mod_root, self.x4_game_root)
    _UPDATING_PATHS = True
    try:
        if is_bad:
            self.x4_target_mod_root = ""
            self.target_mod_error = msg
        else:
            self.target_mod_error = ""
            norm_t = x4_mod_paths.normalize_mod_dir(self.x4_target_mod_root)
            if norm_t:
                items = _enum_sector_target_mods(self, context)
                matched = next(
                    (
                        it[0] for it in items
                        if not it[0].startswith("__")
                        and os.path.normcase(os.path.abspath(it[0])) == os.path.normcase(os.path.abspath(norm_t))
                    ),
                    "__CUSTOM__",
                )
                try:
                    self.target_mod_enum = matched
                except Exception:
                    pass
                _auto_sync_file_prefix(self, norm_t)
            else:
                try:
                    if self.target_mod_enum != "__CUSTOM__":
                        self.target_mod_enum = "__NONE__"
                except Exception:
                    pass
    finally:
        _UPDATING_PATHS = False
    from . import universe_index
    universe_index.clear_cache()


_CATEGORY_MACRO_DEFAULTS = {
    'GATE': "props_gates_anc_gate_macro",
    'ACCELERATOR': "props_gates_orb_accelerator_01_macro",
    'SH_ENTRY': "he_gen_superhighway_entrance_01_macro",
    'SH_EXIT': "he_gen_superhighway_exit_01_macro",
}


def _on_gate_category_updated(self, context):
    cur = (self.gate_macro_type or "").strip()
    new_default = _CATEGORY_MACRO_DEFAULTS.get(self.gate_category, "props_gates_anc_gate_macro")
    if not cur or cur in _CATEGORY_MACRO_DEFAULTS.values():
        self.gate_macro_type = new_default


def _is_sh_target_group(xg):
    from . import object_tools
    owner = _find_owner_object(xg, "x4sc_gate")
    if owner is None:
        return False
    return object_tools.is_superhighway_connection(owner)


def _sync_resolved_gate_target(xg, scene):
    from . import universe_index
    c_val = "" if xg.target_cluster == "__NONE__" else xg.target_cluster
    s_val = "" if xg.target_sector == "__NONE__" else xg.target_sector
    z_val = "" if xg.target_zone == "__NONE__" else xg.target_zone
    if _is_sh_target_group(xg):
        sh_info = universe_index.get_sh_endpoint_info(scene, xg.target_zone)
        g_conn = sh_info["sh_macro"] if sh_info else ""
        g_macro = g_conn
    else:
        g_conn, g_macro = universe_index.get_zone_gate(scene, xg.target_zone)
    res = universe_index.resolve_connection_names(
        scene, xg.target_cluster, xg.target_sector, xg.target_zone, g_conn
    )
    xg.target_cluster_macro = c_val
    xg.target_sector_macro = s_val
    xg.target_zone_macro = z_val
    xg.target_cluster_conn = res["cluster_conn"]
    xg.target_sector_conn = res["sector_conn"]
    xg.target_zone_conn = res["zone_conn"]
    xg.target_gate_conn = g_conn
    xg.target_gate_macro = g_macro


def _enum_target_clusters(self, context):
    from . import universe_index
    scene = getattr(context, "scene", None) or bpy.context.scene
    return universe_index.get_cluster_enum_items(scene)


def _enum_target_sectors(self, context):
    from . import universe_index
    scene = getattr(context, "scene", None) or bpy.context.scene
    cmacro = getattr(self, "target_cluster", "__NONE__") if self else "__NONE__"
    return universe_index.get_sector_enum_items(scene, cmacro)


def _enum_target_zones(self, context):
    from . import universe_index
    scene = getattr(context, "scene", None) or bpy.context.scene
    smacro = getattr(self, "target_sector", "__NONE__") if self else "__NONE__"
    if self is not None and _is_sh_target_group(self):
        return universe_index.get_sh_zone_enum_items(scene, smacro)
    return universe_index.get_zone_enum_items(scene, smacro)


def _on_target_cluster_updated(self, context):
    global _UPDATING_GATE_TARGET
    if _UPDATING_GATE_TARGET:
        return
    scene = getattr(context, "scene", None) or bpy.context.scene
    _UPDATING_GATE_TARGET = True
    try:
        self.target_sector = "__NONE__"
        self.target_zone = "__NONE__"
        _sync_resolved_gate_target(self, scene)
    finally:
        _UPDATING_GATE_TARGET = False


def _on_target_sector_updated(self, context):
    global _UPDATING_GATE_TARGET
    if _UPDATING_GATE_TARGET:
        return
    scene = getattr(context, "scene", None) or bpy.context.scene
    _UPDATING_GATE_TARGET = True
    try:
        self.target_zone = "__NONE__"
        _sync_resolved_gate_target(self, scene)
    finally:
        _UPDATING_GATE_TARGET = False


def _on_target_zone_updated(self, context):
    global _UPDATING_GATE_TARGET
    if _UPDATING_GATE_TARGET:
        return
    scene = getattr(context, "scene", None) or bpy.context.scene
    _UPDATING_GATE_TARGET = True
    try:
        _sync_resolved_gate_target(self, scene)
    finally:
        _UPDATING_GATE_TARGET = False


class X4SC_PG_GateTarget(bpy.types.PropertyGroup):
    is_gate_connection: BoolProperty(
        name="Is Gate Connection",
        default=False,
    )
    target_cluster: EnumProperty(
        name="Cluster",
        description="Target Cluster from Unpacked Game / Mod Location",
        items=_enum_target_clusters,
        update=_on_target_cluster_updated,
    )
    target_sector: EnumProperty(
        name="Sector",
        description="Target Sector belonging to the selected Cluster",
        items=_enum_target_sectors,
        update=_on_target_sector_updated,
    )
    target_zone: EnumProperty(
        name="Zone",
        description="Target Zone containing a Gate",
        items=_enum_target_zones,
        update=_on_target_zone_updated,
    )
    target_cluster_macro: StringProperty(name="Target Cluster Macro", default="")
    target_cluster_conn: StringProperty(name="Target Cluster Connection", default="")
    target_sector_macro: StringProperty(name="Target Sector Macro", default="")
    target_sector_conn: StringProperty(name="Target Sector Connection", default="")
    target_zone_macro: StringProperty(name="Target Zone Macro", default="")
    target_zone_conn: StringProperty(name="Target Zone Connection", default="")
    target_gate_conn: StringProperty(name="Target Gate Connection", default="")
    target_gate_macro: StringProperty(name="Target Gate Macro", default="")


class X4SC_PG_XmlSplineEntry(bpy.types.PropertyGroup):
    selected: BoolProperty(
        name="Import",
        description="Select this region for import",
        default=False,
    )
    region_name: StringProperty(name="Region Name")
    comment_hint: StringProperty(name="Hint")
    shape_label: StringProperty(name="Shape", default="Spline")
    boundary_count: IntProperty(name="Boundaries", default=1)
    invert_count: IntProperty(name="Cutouts", default=0)
    point_count: IntProperty(name="Points", default=0)
    radius_m: FloatProperty(name="Radius (m)", default=18000.0)
    has_nebula: BoolProperty(name="Nebula", default=False)
    has_volumetric: BoolProperty(name="VolumetricFog", default=False)


def _on_sector_id_updated(self, context):
    from . import operators
    scene = getattr(context, "scene", None) or bpy.context.scene
    if scene is not None:
        operators.refresh_zone_name_suggestion(scene)


def _on_zone_size_updated(self, context):
    from . import operators
    scene = getattr(context, "scene", None) or bpy.context.scene
    if scene is not None:
        operators.update_zone_display_sizes(scene, self.zone_display_size)


def _on_region_quality_updated(self, context):
    from . import nebula_shader
    scene = getattr(context, "scene", None) or bpy.context.scene
    if scene is not None:
        nebula_shader.refresh_all_scene_regions(scene)


def _on_region_lock_updated(self, context):
    scene = getattr(context, "scene", None) or bpy.context.scene
    if scene is None:
        return
    locked = bool(self.lock_region_selection)
    for obj in scene.objects:
        if obj.type in ('CURVE', 'MESH') and hasattr(obj, "x4sc_spline") and obj.x4sc_spline.is_x4_spline:
            obj.hide_select = locked


def _on_backdrop_scale_updated(self, context):
    from . import cluster_backdrop
    scene = getattr(context, "scene", None) or bpy.context.scene
    if scene is not None:
        cluster_backdrop.sync_backdrop_scale(scene, context=context)


def _on_backdrop_lock_updated(self, context):
    from . import cluster_backdrop
    scene = getattr(context, "scene", None) or bpy.context.scene
    if scene is not None:
        cluster_backdrop.sync_backdrop_lock(scene, self.lock_backdrop_selection)


class X4SC_PG_Properties(bpy.types.PropertyGroup):
    cluster_name: StringProperty(
        name="Cluster Name",
        description="Cluster identifier this sector belongs to (e.g. Cluster_01)",
        default="Cluster_01",
        update=_on_sector_id_updated,
    )
    sector_name: StringProperty(
        name="Sector Name",
        description="Sector identifier within the cluster (e.g. Sector001)",
        default="Sector001",
        update=_on_sector_id_updated,
    )
    sector_size_km: FloatProperty(
        name="Sector Size (km)",
        description="Inner hexagon radius of the sector border in kilometers (200 km = 200,000 m)",
        default=200.0,
        min=1.0,
        max=5000.0,
        step=1000,
        precision=1,
    )
    zone_custom_name: StringProperty(
        name="Next Zone Name",
        description="Automatically suggested X4 zone name (Zone001_<Cluster>_<Sector>); can be edited before creating or renamed later in the Outliner",
        default="Zone001_Cluster_01_Sector001",
    )
    zone_at_cursor: BoolProperty(
        name="Place at 3D Cursor",
        description="Places newly created zones at the 3D Cursor (otherwise at sector origin 0,0,0)",
        default=True,
    )
    zone_display_size: FloatProperty(
        name="Zone Radius (m)",
        description="Visual radius of the zone footprint in meters (X4 standardzone gate anchors sit at +/-20,000 m)",
        default=20000.0,
        min=100.0,
        max=200000.0,
        step=100000,
        precision=0,
        update=lambda self, ctx: _on_zone_size_updated(self, ctx),
    )
    gate_category: EnumProperty(
        name="Type",
        description="Choose Gate, Accelerator, Superhighway Entry, or Superhighway Exit",
        items=[
            ('GATE', "Gate", "Standard Jump Gate"),
            ('ACCELERATOR', "Accelerator", "Orbital Accelerator"),
            ('SH_ENTRY', "SH Entry", "Superhighway Entry Gate"),
            ('SH_EXIT', "SH Exit", "Superhighway Exit Gate"),
        ],
        default='GATE',
        update=lambda self, ctx: _on_gate_category_updated(self, ctx),
    )
    gate_macro_type: StringProperty(
        name="Gate Type",
        description="X4 gate/accelerator macro name used as the object name and macro ref",
        default="props_gates_anc_gate_macro",
    )
    viewport_clip_start: FloatProperty(
        name="Clip Start",
        description="Near clipping distance in the 3D Viewport (default 10 m)",
        default=10.0,
        min=0.01,
        max=10000.0,
        unit='LENGTH',
    )
    viewport_clip_end: FloatProperty(
        name="Clip End",
        description="Far clipping distance in the 3D Viewport covering the sector scale",
        default=2000000.0,
        min=1000.0,
        max=100000000.0,
        unit='LENGTH',
    )
    spline_sample_type: EnumProperty(
        name="Sample Spline",
        description="Prebuilt X4 spline nebula pattern ready to place, edit, and export",
        items=[
            ('CURVED_ARC', "Nebula Arc (Bogen)", "Smooth sweeping arc across the sector"),
            ('S_BELT', "S-Curve Belt (S-Band)", "Classic winding S-shaped gas/asteroid filament"),
            ('RING_LOOP', "Closed Ring (Ringnebel)", "Closed cyclic nebula loop around the sector center"),
            ('SPIRAL_ARM', "3D Spiral Arm (Spiralarm)", "Curved arm with vertical Z-variation"),
            ('DOUBLE_CUTOUT', "Nebula + Tunnel Cutout", "Main nebula tube paired with an inverted corridor spline"),
        ],
        default='CURVED_ARC',
    )
    spline_spawn_at_cursor: BoolProperty(
        name="Spawn at 3D Cursor",
        description="Offsets newly created sample splines or region volumes to the current 3D Cursor location",
        default=False,
    )
    spline_export_selected_only: BoolProperty(
        name="Selected Regions Only",
        description="Exports only selected X4 region objects instead of all X4 regions in the scene",
        default=False,
    )
    spline_xml_path: StringProperty(
        name="Region XML",
        description="Path to a region_definitions.xml file to scan for regions",
        default="",
        update=_on_xml_path_updated,
    )
    xml_splines_only: BoolProperty(
        name="Splines Only",
        description="When checked, filters the Region XML list to <boundary class='splinetube'> only; uncheck to also list Sphere/Cylinder/Box regions",
        default=True,
        update=_on_xml_path_updated,
    )
    xml_spline_items: CollectionProperty(type=X4SC_PG_XmlSplineEntry)
    xml_spline_index: IntProperty(
        name="Active XML Spline",
        default=0,
    )
    region_sample_shape: EnumProperty(
        name="Volume Preset",
        description="Non-spline X4 region boundary preset",
        items=[
            ('P1_40KM_ASTEROID_FIELD', "p1_40km_asteroid_field (X4)", "Vanilla X4 Cylinder (r=25km, linear=5km, radial/lateral falloff, noise=1500, seed=2001)"),
            ('SPHERE_NEBULA', "Nebula Sphere", "Spherical gas nebula region (<boundary class='sphere'>)"),
            ('CYL_ASTEROID', "Asteroid Cylinder", "Cylindrical ore/silicon belt (<boundary class='cylinder'>)"),
            ('BOX_HAZARD', "Hazard Box", "Box-shaped hazardous radiation/damage region (<boundary class='box'>)"),
            ('SPHERE_CUTOUT', "Cutout Sphere (invert)", "Spherical cutout carving a safe hole out of another region"),
        ],
        default='P1_40KM_ASTEROID_FIELD',
    )
    dummy_asset_type: EnumProperty(
        name="Object Dummy",
        description="Lightweight sector layout proxy ready for positioning and optional background model loading",
        items=[
            ('GATE', "Jump Gate", "Standard ancient jump gate (props_gates_anc_gate_macro)"),
            ('ACCELERATOR', "Accelerator", "Orbital accelerator gate (props_gates_orb_accelerator_01_macro)"),
            ('ACCELERATOR_02', "Accelerator Mk2", "Large orbital accelerator (props_gates_orb_accelerator_02_macro)"),
            ('SH_ENTRY', "Superhighway Entry", "Superhighway entry gate (he_gen_superhighway_entrance_01_macro)"),
            ('SH_EXIT', "Superhighway Exit", "Superhighway exit gate (he_gen_superhighway_exit_01_macro)"),
            ('ANOMALY', "Anomaly", "Warp anomaly landmark"),
            ('BEACON', "Nav Beacon", "Navigation beacon / sector marker"),
            ('DATAVAULT', "Data Vault", "Hidden data vault / wreck landmark"),
            ('ASTEROID_ORE', "Asteroid Ore (L)", "Large ore asteroid cluster proxy (env_ast_ore_l_01)"),
            ('ASTEROID_CRYSTAL', "Asteroid Crystal (L)", "Silicon/crystal asteroid cluster proxy (env_ast_crystal_l_01)"),
            ('STATION', "Station / Landmark", "Generic station / landmark placeholder"),
        ],
        default='GATE',
    )
    show_drop_lines: BoolProperty(
        name="Ecliptic Drop-Lines (Z=0)",
        description="Draws vertical elevation lines from sector objects & region centers to the Z=0 ecliptic plane",
        default=True,
        update=_on_drop_lines_toggled,
    )
    x4_game_root: StringProperty(
        name="Unpacked Game",
        description="Path to your unpacked X4 folder (used for gate targets and model loading)",
        subtype='DIR_PATH',
        default=_default_game_root(),
        update=_on_data_paths_updated,
    )
    x4_mod_root: StringProperty(
        name="Mod Location",
        description="Optional path to an unpacked source mod/extension folder",
        subtype='DIR_PATH',
        default="",
        update=_on_data_paths_updated,
    )
    target_mod_enum: EnumProperty(
        name="Target Mod",
        description="Target Mod directory where Sector, Zone, Gate, and Region XML files will be exported/reconciled",
        items=_enum_sector_target_mods,
        update=_on_target_mod_enum_updated,
    )
    x4_target_mod_root: StringProperty(
        name="Target Mod Path",
        description="Target mod directory where sector/gate files will be exported (must not be the base game folder)",
        subtype='DIR_PATH',
        default="",
        update=_on_target_mod_updated,
    )
    file_prefix: StringProperty(
        name="XML Prefix",
        description="File prefix for owned mod files (e.g. 'xup' -> xup_sectors.xml, xup_zones.xml, xup_clusters.xml)",
        default="",
    )
    target_mod_error: StringProperty(
        name="Target Mod Warning",
        default="",
    )

    def resolve_target_mod_dir(self):
        raw_path = (self.x4_target_mod_root or "").strip()
        if raw_path:
            return x4_mod_paths.normalize_mod_dir(bpy.path.abspath(raw_path))
        sel = getattr(self, "target_mod_enum", "")
        if sel and not sel.startswith("__"):
            return x4_mod_paths.normalize_mod_dir(sel)
        return ""
    import_cluster: EnumProperty(
        name="Cluster",
        description="Select a Cluster from Unpacked Game / Mod Location to import a Sector",
        items=_enum_target_clusters,
        update=_on_import_cluster_updated,
    )
    import_sector: EnumProperty(
        name="Sector",
        description="Select a Sector belonging to the chosen Cluster",
        items=_enum_import_sectors,
    )
    region_preview_quality: EnumProperty(
        name="Nebula & Spline Detail",
        description="Controls visual detail vs. Blender viewport performance for X4 nebulae, splines, and asteroid previews",
        items=[
            ('WIRE_ONLY', "Wireframe Guide", "Ultra-fast wireframe/rib boundaries only (0 shader/instance cost)"),
            ('PERFORMANCE', "Fast (Low GPU)", "Clean volumetric shell + spline guide ribs + reduced rock count"),
            ('BALANCED', "Balanced", "Multi-shell smooth volumetric nebulae + crisp spline ribs + balanced rocks"),
            ('HIGH', "High Detail", "Rich multi-shell + internal cloud wisps + dense asteroid scatter"),
        ],
        default='BALANCED',
        update=_on_region_quality_updated,
    )
    lock_region_selection: BoolProperty(
        name="Click-Through Nebulae & Splines",
        description="Locks selection on X4 nebula/spline volumes so you can easily click Zones, Gates, and Dummies inside them",
        default=False,
        update=_on_region_lock_updated,
    )
    load_backdrop_on_import: BoolProperty(
        name="Load Cluster Backdrop on Import",
        description="Automatically loads the Cluster's planets, stars, and nebulae scaled around the Sector without clipping",
        default=False,
    )
    backdrop_scale: FloatProperty(
        name="Cluster Backdrop Scale",
        description="Uniform optical perspective scale around the Sector center (preserves 100% identical sky angles & planet sizes while eliminating depth clipping)",
        default=0.02,
        min=0.001,
        max=1.0,
        soft_min=0.004,
        soft_max=0.10,
        step=0.1,
        precision=4,
        update=_on_backdrop_scale_updated,
    )
    lock_backdrop_selection: BoolProperty(
        name="Lock Backdrop Selection",
        description="Prevents accidentally clicking background planets, atmospheres, or skyboxes while editing the Sector",
        default=True,
        update=_on_backdrop_lock_updated,
    )


classes = (
    X4SC_PG_SplineObject,
    X4SC_PG_AssetObject,
    X4SC_PG_GateTarget,
    X4SC_PG_XmlSplineEntry,
    X4SC_PG_Properties,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Object.x4sc_spline = PointerProperty(type=X4SC_PG_SplineObject)
    bpy.types.Object.x4sc_asset = PointerProperty(type=X4SC_PG_AssetObject)
    bpy.types.Object.x4sc_gate = PointerProperty(type=X4SC_PG_GateTarget)
    bpy.types.Scene.x4sc_props = PointerProperty(type=X4SC_PG_Properties)


def unregister():
    if hasattr(bpy.types.Scene, "x4sc_props"):
        del bpy.types.Scene.x4sc_props
    if hasattr(bpy.types.Object, "x4sc_gate"):
        del bpy.types.Object.x4sc_gate
    if hasattr(bpy.types.Object, "x4sc_asset"):
        del bpy.types.Object.x4sc_asset
    if hasattr(bpy.types.Object, "x4sc_spline"):
        del bpy.types.Object.x4sc_spline
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

