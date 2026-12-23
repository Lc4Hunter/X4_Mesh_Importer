import bpy
import bmesh
import bisect
import json
import math
import random
import numpy as np
from mathutils import Vector, Euler, Color, Matrix, noise
from mathutils.geometry import interpolate_bezier
from bpy.app.handlers import persistent
from bpy.props import (
    IntProperty,
    FloatProperty,
    FloatVectorProperty,
    BoolProperty,
    EnumProperty,
    PointerProperty,
)

SIZE_TO_RADIUS_RATIO = 83907808.0 / 254765312.0

MATERIAL_NAME_01 = "p1.staratlas_additive"
MATERIAL_NAME_02 = "p1.staratlas_additive_02"

SPLINE_COLLECTION_NAME = "Nebula Spline (No Export)"
SPLINE_OBJECT_NAME = "X4CB_Band_Spline"

UV_LAYER_NAME = "uv1"
UV2_LAYER_NAME = "uv2"
COLOR_ATTR_NAME = "col"

UV_CELL_COUNT = 8
UV_CELL_WIDTH = 0.125
UV_V_BOTTOM = -0.375
UV_V_TOP = -0.25

STAR_FLARE_INDICES = (0, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15)
STAR_FLARE_CELL_W = 0.0625
STAR_FLARE_V_BOTTOM = -0.0625
STAR_FLARE_V_TOP = 0.0

STAR_CLUSTER_V_BOTTOM = -0.25
STAR_CLUSTER_V_TOP = -0.125

UV2_MASK_PASS_UVS = (
    (0.0, -0.25),
    (0.25, -0.25),
    (0.25, 0.0),
    (0.0, 0.0),
)

_SPLINE_GUARD = False
_SPLINE_SYNC_PENDING = False
_LAST_SPLINE_SNAPSHOT = None
_RECOLOR_GUARD = False
_RECOLOR_CACHE = {}


def _on_live_prop_update(self, context):
    if _SPLINE_GUARD or not getattr(self, "spline_mode", False):
        return
    _schedule_spline_sync()


def _on_recolor_prop_update(self, context):
    if _RECOLOR_GUARD:
        return
    apply_live_recolor_to_selection(context, self)


def _on_spline_topology_prop_update(self, context):
    if _SPLINE_GUARD or not getattr(self, "spline_mode", False):
        return
    _rebuild_spline_curve_from_procedural(context)
    _schedule_spline_sync()


def _on_spline_mode_update(self, context):
    if _SPLINE_GUARD:
        return
    _handle_spline_mode_toggle(self, context)


class X4CB_PG_Properties(bpy.types.PropertyGroup):
    nebula_shape: EnumProperty(
        name="Nebula Type",
        description="Overall structure and distribution pattern of the nebula",
        items=[
            ('CLUSTERS_BANDS', "Branched Bands", "Smoothly curved, kinked, and branching nebula bands/filaments"),
            ('LARGE_REGIONS', "Clusters & Large Regions", "Multi-lobed cloud complexes or expansive star-forming regions"),
            ('GALACTIC_RING', "Galactic Ring", "Tilted or flat galactic belt/arc with optional bulge, waviness, and rift"),
            ('UNIFORM_SPHERE', "Uniform Sphere / Cloud Sea", "All-around nebula shell with optional 3D cosmic voids and turbulence"),
            ('SPIRAL_VORTEX', "Spiral / Vortex", "Logarithmic spiral arms swirling around a luminous galactic or anomaly core"),
            ('SUPERNOVA_SHELL', "Supernova Shell / Bubble", "Limb-brightened expanding shockwave bubble or planetary ring nebula"),
            ('BIPOLAR_JETS', "Bipolar / Hourglass Jets", "Twin opposing outflow cones/jets with pinched waist and optional torus ring"),
            ('COSMIC_WEB', "Cosmic Web / Superbubbles", "Interconnected spherical Voronoi foam of dark cavities and glowing filament walls"),
            ('CURTAINS_PILLARS', "Nebula Curtains & Pillars", "Sweeping aurora-like shock curtains or eroded 'Pillars of Creation' columns"),
        ],
        default='CLUSTERS_BANDS',
        update=_on_live_prop_update,
    )
    material_mode: EnumProperty(
        name="Material / Texture",
        description="Select which staratlas material to assign to the generated planes",
        items=[
            ('MAT_01', "p1.staratlas_additive", "Use only p1.staratlas_additive for all planes"),
            ('MAT_02', "p1.staratlas_additive_02", "Use only p1.staratlas_additive_02 for all planes"),
            ('RANDOM_MIX', "Randomize Both", "Randomly assign p1.staratlas_additive and p1.staratlas_additive_02 per plane"),
        ],
        default='MAT_01',
        update=_on_live_prop_update,
    )
    material_mix_ratio: FloatProperty(
        name="Additive_02 Ratio (%)",
        description="Probability in percent for a plane to use p1.staratlas_additive_02 when randomized (50% = equal mix)",
        default=50.0,
        min=0.0,
        max=100.0,
        subtype='PERCENTAGE',
        update=_on_live_prop_update,
    )
    edge_falloff: FloatProperty(
        name="Edge Brightness Falloff",
        description="Softly dims scattered outer planes towards the edges of bands, clusters, rings, and shells",
        default=0.45,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    count: IntProperty(
        name="Tile Count",
        description="Total number of nebula tiles (planes) to generate",
        default=256,
        min=1,
        max=50000,
        update=_on_live_prop_update,
    )
    radius: FloatProperty(
        name="Radius",
        description="Distance from the origin (0,0,0)",
        default=350000000.0,
        min=0.001,
        soft_max=1000000000.0,
        unit='LENGTH',
        update=_on_live_prop_update,
    )
    shell_thickness_pct: FloatProperty(
        name="Shell Thickness (%)",
        description="Radial depth of the nebula layer around the radius in percent",
        default=2.0,
        min=0.0,
        soft_max=25.0,
        max=100.0,
        subtype='PERCENTAGE',
        update=_on_live_prop_update,
    )
    link_size_to_radius: BoolProperty(
        name="Scale Size with Radius",
        description="Automatically calculate the base plane size from the radius (disable to set a fixed meter size)",
        default=True,
        update=_on_live_prop_update,
    )
    plane_size_pct: FloatProperty(
        name="General Plane Size (%)",
        description="Global scale multiplier for all planes in percent (100% = default base size)",
        default=100.0,
        min=1.0,
        soft_max=500.0,
        max=5000.0,
        subtype='PERCENTAGE',
        update=_on_live_prop_update,
    )
    fixed_plane_size: FloatProperty(
        name="Base Plane Size",
        description="Fixed base edge length of a square plane before size variations",
        default=83907808.0,
        min=0.001,
        soft_max=500000000.0,
        unit='LENGTH',
        update=_on_live_prop_update,
    )
    size_var_smaller: FloatProperty(
        name="Smaller Planes (-%)",
        description="Maximum size reduction in percent",
        default=50.0,
        min=0.0,
        max=99.0,
        subtype='PERCENTAGE',
        update=_on_live_prop_update,
    )
    size_var_larger: FloatProperty(
        name="Larger Planes (+%)",
        description="Maximum size increase in percent",
        default=100.0,
        min=0.0,
        soft_max=500.0,
        max=1000.0,
        subtype='PERCENTAGE',
        update=_on_live_prop_update,
    )

    cluster_count: IntProperty(
        name="Count",
        description="Number of separate bands, cloud complexes, vortices, bubbles, or groups",
        default=4,
        min=1,
        max=500,
        update=_on_live_prop_update,
    )
    band_length: FloatProperty(
        name="Band Length",
        description="How far each main nebula band stretches across the sky",
        default=0.8,
        min=0.05,
        max=3.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    band_curvature: FloatProperty(
        name="Band Curvature",
        description="How strongly the bands wind and curve smoothly across the sky",
        default=0.7,
        min=0.0,
        max=2.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    band_kink: FloatProperty(
        name="Band Kinks",
        description="Adds sharper directional bends along the bands while maintaining smooth frame transitions",
        default=0.3,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    band_turbulence: FloatProperty(
        name="Width Turbulence",
        description="Organic 3D noise swells and narrow pinches along the band width",
        default=0.35,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    branch_count: IntProperty(
        name="Branches per Band",
        description="Number of side branches (filaments) forking off from each main band",
        default=3,
        min=0,
        max=12,
        update=_on_live_prop_update,
    )
    branch_length: FloatProperty(
        name="Branch Length",
        description="Length of forked side branches relative to the main band",
        default=0.55,
        min=0.1,
        max=1.5,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    taper_ends: BoolProperty(
        name="Taper Ends",
        description="Gradually narrows width and tile size towards the tips",
        default=True,
        update=_on_live_prop_update,
    )
    fade_ends: BoolProperty(
        name="Fade Out Ends",
        description="Narrows width, thins out tile density, and fades brightness towards tips",
        default=False,
        update=_on_live_prop_update,
    )
    fade_end_start: FloatProperty(
        name="Fade Start",
        description="Normalized position where the end fade begins (0 = center, 1 = very tip)",
        default=0.45,
        min=0.0,
        max=0.95,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    fade_end_strength: FloatProperty(
        name="Fade Strength",
        description="How strongly width, density, and brightness drop off towards the tips",
        default=0.85,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    spline_mode: BoolProperty(
        name="Spline Mode",
        description="Creates an interactive 3D Curve spline to bend and move the nebula bands live; disable when finished to remove the spline and keep the baked nebula",
        default=False,
        update=_on_spline_mode_update,
    )
    spline_include_branches: BoolProperty(
        name="Editable Branch Splines",
        description="Include side branches as editable splines in Spline Mode",
        default=True,
        update=_on_spline_topology_prop_update,
    )

    use_dark_rift: BoolProperty(
        name="Central Dark Rift",
        description="Carves a meandering dark dust rift splitting the middle of bands or the galactic ring",
        default=False,
        update=_on_live_prop_update,
    )
    rift_width: FloatProperty(
        name="Rift Width",
        description="Relative width of the central dark rift channel",
        default=0.35,
        min=0.05,
        max=1.2,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    rift_strength: FloatProperty(
        name="Rift Separation",
        description="How strongly tiles split apart and dim inside the central rift",
        default=0.80,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )

    use_bright_core: BoolProperty(
        name="Bright Core",
        description="Adds multi-layered luminous inner core layers to bands, regions, vortices, or jets",
        default=False,
        update=_on_live_prop_update,
    )
    bright_core_count: IntProperty(
        name="Core Tile Count",
        description="Number of additional nebula planes generated for the bright core",
        default=256,
        min=1,
        max=50000,
        update=_on_live_prop_update,
    )
    bright_core_layers: IntProperty(
        name="Core Layers",
        description="Number of nested core layers narrowing down to a compact luminous center",
        default=4,
        min=2,
        max=12,
        update=_on_live_prop_update,
    )
    bright_core_outer_width: FloatProperty(
        name="Outer Width (%)",
        description="Spread of the outermost core layer relative to the parent width/radius",
        default=85.0,
        min=5.0,
        max=150.0,
        subtype='PERCENTAGE',
        update=_on_live_prop_update,
    )
    bright_core_inner_width: FloatProperty(
        name="Inner Width (%)",
        description="Spread of the innermost core layer relative to the parent width/radius",
        default=6.0,
        min=0.5,
        max=100.0,
        subtype='PERCENTAGE',
        update=_on_live_prop_update,
    )
    bright_core_outer_scale: FloatProperty(
        name="Outer Tile Size (%)",
        description="Plane size of the outermost core layer relative to the base plane size",
        default=85.0,
        min=5.0,
        max=300.0,
        subtype='PERCENTAGE',
        update=_on_live_prop_update,
    )
    bright_core_inner_scale: FloatProperty(
        name="Inner Tile Size (%)",
        description="Plane size of the innermost core layer relative to the base plane size",
        default=28.0,
        min=2.0,
        max=150.0,
        subtype='PERCENTAGE',
        update=_on_live_prop_update,
    )
    bright_core_noise: FloatProperty(
        name="Core Path Noise",
        description="Distorts the bright core path laterally so it snakes organically",
        default=0.30,
        min=0.0,
        max=1.5,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    bright_core_noise_scale: FloatProperty(
        name="Noise Frequency",
        description="How rapidly the bright core distortion and thick/thin regions oscillate",
        default=2.5,
        min=0.5,
        max=10.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    bright_core_size_smaller: FloatProperty(
        name="Thinner Regions (-%)",
        description="Creates narrower and smaller pinched sections along the bright core",
        default=35.0,
        min=0.0,
        max=95.0,
        subtype='PERCENTAGE',
        update=_on_live_prop_update,
    )
    bright_core_size_larger: FloatProperty(
        name="Thicker Regions (+%)",
        description="Creates wider and larger bulging sections along the bright core",
        default=45.0,
        min=0.0,
        max=200.0,
        subtype='PERCENTAGE',
        update=_on_live_prop_update,
    )
    bright_core_whiten: FloatProperty(
        name="Core Glow / Whiten",
        description="Increases brightness and subtly reduces saturation toward the inner core layers",
        default=0.45,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    bright_core_include_branches: BoolProperty(
        name="Include Side Branches",
        description="Also extend the bright core into forked side branches",
        default=False,
        update=_on_live_prop_update,
    )

    region_size: FloatProperty(
        name="Cluster / Region Size",
        description="Overall angular radius of each cloud complex",
        default=0.5,
        min=0.02,
        max=2.5,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    region_stretch: FloatProperty(
        name="Cluster Elongation",
        description="Stretches each cloud region along its primary axis",
        default=0.25,
        min=0.0,
        max=2.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    region_size_variation: FloatProperty(
        name="Cluster Size Variation",
        description="Varies sizes across clusters to create dominant primary nebulae and smaller satellite clouds",
        default=0.45,
        min=0.0,
        max=0.95,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    region_lobes: IntProperty(
        name="Sub-Lobes per Region",
        description="Number of overlapping sub-clumps forming asymmetric star-forming complexes",
        default=3,
        min=1,
        max=8,
        update=_on_live_prop_update,
    )
    region_irregularity: FloatProperty(
        name="Shape Irregularity",
        description="Warps region silhouettes with 3D noise to form organic bays, cavities, and tendrils",
        default=0.45,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )

    ring_arc_angle: FloatProperty(
        name="Ring Arc (Degrees)",
        description="Arc length of the ring in degrees (360 = full ring, 180 = half ring)",
        default=360.0,
        min=1.0,
        max=360.0,
        update=_on_live_prop_update,
    )
    ring_start_angle: FloatProperty(
        name="Ring Start Angle (Degrees)",
        description="Starting rotation angle around the ring axis in degrees",
        default=0.0,
        min=0.0,
        max=360.0,
        update=_on_live_prop_update,
    )
    ring_tilt: FloatProperty(
        name="Ring Tilt (Degrees)",
        description="Inclination angle tilting the galactic ring out of the flat XY ecliptic plane",
        default=0.0,
        min=-90.0,
        max=90.0,
        update=_on_live_prop_update,
    )
    ring_roll: FloatProperty(
        name="Tilt Azimuth (Degrees)",
        description="Rotates the direction of the ring's tilt axis around Z",
        default=0.0,
        min=0.0,
        max=360.0,
        update=_on_live_prop_update,
    )
    ring_thickness_pct: FloatProperty(
        name="Ring Thickness (Up/Down %)",
        description="How far the galactic ring extends vertically up and down",
        default=15.0,
        min=0.0,
        soft_max=100.0,
        max=200.0,
        subtype='PERCENTAGE',
        update=_on_live_prop_update,
    )
    ring_waviness: FloatProperty(
        name="Ring Waviness & Clumping",
        description="Adds natural 3D undulation and density clumping along the galactic band",
        default=0.25,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    ring_bulge: FloatProperty(
        name="Galactic Core Bulge",
        description="Creates a thicker, brighter central galactic bulge at the middle of the ring arc",
        default=0.0,
        min=0.0,
        max=1.5,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    ring_invert: BoolProperty(
        name="Invert Ring (Leave Ring Empty)",
        description="Inverts the Galactic Ring so the belt stays empty with soft feathered borders",
        default=False,
        update=_on_live_prop_update,
    )

    sphere_turbulence: FloatProperty(
        name="Void / Cloud Contrast",
        description="Carves 3D fractal cavities and denser cloud walls into the uniform sphere (0 = even distribution)",
        default=0.0,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    sphere_noise_scale: FloatProperty(
        name="Turbulence Scale",
        description="Spatial frequency of the 3D cloud walls and voids across the sphere",
        default=2.2,
        min=0.4,
        max=8.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )

    spiral_scale_pct: FloatProperty(
        name="Overall Size / Scale (%)",
        description="Overall size of the spiral/vortex (e.g. 5-25% for a small distant background galaxy, 100% for a large nebula vortex)",
        default=100.0,
        min=1.0,
        soft_max=250.0,
        max=500.0,
        subtype='PERCENTAGE',
        update=_on_live_prop_update,
    )
    spiral_scale_tiles: BoolProperty(
        name="Scale Tiles with Vortex Size",
        description="Automatically scales plane sizes down proportionally so small background galaxies keep crisp spiral arms",
        default=True,
        update=_on_live_prop_update,
    )
    spiral_arms: IntProperty(
        name="Spiral Arms",
        description="Number of logarithmic spiral arms winding out from each vortex core",
        default=2,
        min=1,
        max=6,
        update=_on_live_prop_update,
    )
    spiral_span: FloatProperty(
        name="Vortex Angular Span",
        description="Base angular spread of the spiral arms before Overall Size is applied",
        default=0.80,
        min=0.02,
        max=3.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    spiral_winding: FloatProperty(
        name="Spiral Winding",
        description="Number of turns each spiral arm wraps around the core",
        default=1.25,
        min=0.15,
        max=4.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    spiral_bulge: FloatProperty(
        name="Central Bulge Ratio",
        description="Fraction of tiles concentrated in the glowing central vortex hub",
        default=0.28,
        min=0.0,
        max=0.85,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    spiral_tilt: FloatProperty(
        name="Perspective Foreshortening",
        description="Tilts the spiral disc in 3D perspective (0 = face-on swirl, high = inclined galaxy view)",
        default=25.0,
        min=0.0,
        max=82.0,
        update=_on_live_prop_update,
    )

    shell_angular_size: FloatProperty(
        name="Bubble Angular Size",
        description="Angular radius of each expanding supernova remnant or ring bubble",
        default=0.55,
        min=0.05,
        max=2.2,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    shell_hollowness: FloatProperty(
        name="Limb Hollowness",
        description="0 = filled Crab-like remnant, 1 = hollow Veil/Ring shockwave rim with strong limb-brightening",
        default=0.75,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    shell_shredding: FloatProperty(
        name="Rim Shredding / Gaps",
        description="Tears the shockwave rim into broken filamentary arcs and wisps",
        default=0.45,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    shell_rays: FloatProperty(
        name="Ejecta Rays",
        description="Adds radial shock spikes and ejecta streaks shooting outward through the rim",
        default=0.25,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )

    bipolar_length: FloatProperty(
        name="Lobe / Jet Length",
        description="Angular length of each opposing outflow lobe",
        default=0.75,
        min=0.1,
        max=2.2,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    bipolar_angle: FloatProperty(
        name="Opening Angle (Degrees)",
        description="Cone angle of the outflow lobes (small = narrow pulsar jets, wide = butterfly/hourglass wings)",
        default=42.0,
        min=5.0,
        max=110.0,
        update=_on_live_prop_update,
    )
    bipolar_hollow: FloatProperty(
        name="Hollow Cone Walls",
        description="Concentrates tiles along the glowing outer walls of the hourglass cones",
        default=0.60,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    bipolar_twist: FloatProperty(
        name="S-Jet Precession",
        description="Bends the opposing lobes into an S-shaped rotational precession curve",
        default=0.20,
        min=0.0,
        max=1.5,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    bipolar_waist_ring: BoolProperty(
        name="Equatorial Waist Torus",
        description="Adds a dense glowing ring/torus belt around the pinched central waist",
        default=True,
        update=_on_live_prop_update,
    )

    web_cell_count: IntProperty(
        name="Void / Bubble Count",
        description="Number of swept-out spherical Voronoi superbubble cavities",
        default=14,
        min=4,
        max=80,
        update=_on_live_prop_update,
    )
    web_wall_sharpness: FloatProperty(
        name="Wall Sharpness",
        description="How tightly nebula tiles hug the filamentary walls between voids",
        default=0.65,
        min=0.1,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    web_nexus_boost: FloatProperty(
        name="Nexus Knot Boost",
        description="Concentrates denser, brighter knots at 3-way filament junctions",
        default=0.50,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    web_coverage: FloatProperty(
        name="Sky Coverage",
        description="Fraction of the celestial sphere covered by the cosmic web (1.0 = full 360 sky)",
        default=1.0,
        min=0.15,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )

    curtain_mode: EnumProperty(
        name="Sub-Style",
        description="Choose sweeping parallel aurora/shock curtains or eroded Pillars-of-Creation columns",
        items=[
            ('CURTAINS', "Sweeping Curtains", "Parallel undulating shockwave drapes with bright leading rims and soft wakes"),
            ('PILLARS', "Eroded Pillars", "Finger-like star-forming trunks with bright ionized tips pointing towards radiation"),
        ],
        default='CURTAINS',
        update=_on_live_prop_update,
    )
    curtain_span: FloatProperty(
        name="Curtain / Pillar Length",
        description="Length of each sweeping curtain or height of pillar columns",
        default=0.70,
        min=0.1,
        max=2.2,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    curtain_wave: FloatProperty(
        name="Wave Undulation",
        description="Amplitude of serpentine waves along curtains or trunks",
        default=0.55,
        min=0.0,
        max=1.5,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    curtain_rim_glow: FloatProperty(
        name="Ionized Leading Rim",
        description="Brightens and highlights the windward/sunward leading edge while fading the trailing wake",
        default=0.60,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    curtain_align_sun: BoolProperty(
        name="Orient Towards Scene Sun",
        description="Automatically aligns pillar tips or ionized curtain rims towards the primary Sun/Omni light in the scene",
        default=False,
        update=_on_live_prop_update,
    )

    use_star_knots: BoolProperty(
        name="Embedded Star Knots",
        description="Embeds crisp flare stars and young star-forming micro-clusters inside dense nebula cores (0 extra drawcalls)",
        default=False,
        update=_on_live_prop_update,
    )
    star_knot_count: IntProperty(
        name="Star Knot Count",
        description="Number of bright star-forming knot planes embedded into the nebula mesh",
        default=48,
        min=1,
        max=5000,
        update=_on_live_prop_update,
    )
    star_knot_size_pct: FloatProperty(
        name="Star Knot Size (%)",
        description="Size of embedded star knot planes relative to the base plane size",
        default=16.0,
        min=2.0,
        max=100.0,
        subtype='PERCENTAGE',
        update=_on_live_prop_update,
    )
    star_knot_mix_clusters: BoolProperty(
        name="Include Star-Cluster Patches",
        description="Mix multi-star cluster cells alongside single bright 4-point flare hero stars",
        default=True,
        update=_on_live_prop_update,
    )

    cluster_spread: FloatProperty(
        name="Spread / Width",
        description="Controls lateral width (Bands/Spirals/Web), edge scatter (Clusters), or surface jitter (Sphere)",
        default=0.3,
        min=0.01,
        max=2.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    base_color: FloatVectorProperty(
        name="Primary Color",
        description="Primary color of the nebula tiles",
        subtype='COLOR',
        default=(0.85, 0.25, 0.20),
        min=0.0,
        max=1.0,
        update=_on_live_prop_update,
    )
    use_secondary_color: BoolProperty(
        name="Use Secondary Color",
        description="Enable a second color to create two-toned nebulae with smooth color gradients",
        default=False,
        update=_on_live_prop_update,
    )
    secondary_color: FloatVectorProperty(
        name="Secondary Color",
        description="Secondary color for nebula gradients or color islands",
        subtype='COLOR',
        default=(0.20, 0.45, 0.95),
        min=0.0,
        max=1.0,
        update=_on_live_prop_update,
    )
    gradient_mode: EnumProperty(
        name="Gradient Mode",
        description="How the secondary color is blended across the nebula",
        items=[
            ('END_TO_END', "End-to-End (A -> B)", "Smooth linear gradient from Primary Color at one end to Secondary Color at the other"),
            ('COLOR_ISLAND', "Color Island (A -> B -> A)", "Creates an island/core of Secondary Color surrounded by Primary Color"),
            ('EQUATOR_TO_POLE', "Center / Equator -> Rim (A -> B)", "Gradient from Primary Color at center/equator to Secondary Color at outer rim/tips"),
        ],
        default='END_TO_END',
        update=_on_live_prop_update,
    )
    island_size: FloatProperty(
        name="Island Size",
        description="Relative size and falloff width of the Secondary Color island",
        default=0.45,
        min=0.05,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    island_position: FloatProperty(
        name="Island Position",
        description="Shifts the center of the Secondary Color island along the nebula (-1 = start, 0 = middle, +1 = end)",
        default=0.0,
        min=-0.85,
        max=0.85,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    hue_variation: FloatProperty(
        name="Hue Variation",
        description="Slight variation in color hue per tile",
        default=0.04,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    sat_variation: FloatProperty(
        name="Saturation Variation",
        description="Random variation in color saturation per tile",
        default=0.15,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    val_variation: FloatProperty(
        name="Brightness Variation",
        description="Random variation in brightness per tile",
        default=0.2,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_live_prop_update,
    )
    face_origin: BoolProperty(
        name="Face Origin",
        description="Orient planes towards the origin (0,0,0)",
        default=True,
        update=_on_live_prop_update,
    )
    auto_clip: BoolProperty(
        name="Adjust Viewport Clipping",
        description="Automatically increases viewport clip end distance for huge radii",
        default=True,
    )
    seed: IntProperty(
        name="Random Seed",
        description="Seed value for random generation (type a number or click the randomize button)",
        default=42,
        min=0,
        max=9999999,
        update=_on_live_prop_update,
    )

    recolor_mode: EnumProperty(
        name="Hue Mode",
        description="Choose how to recolor the selected nebula(e) while keeping brightness and saturation gradations",
        items=[
            ('TARGET_HUE', "Target Color (Set Hue)", "Moves the nebula's central hue to match the chosen target color"),
            ('HUE_SHIFT', "Hue Shift (+/- Deg)", "Rotates all existing tile hues around the color wheel"),
        ],
        default='TARGET_HUE',
        update=_on_recolor_prop_update,
    )
    recolor_target_color: FloatVectorProperty(
        name="Target Hue",
        description="Pick the desired color tone (only its Hue is applied; existing saturation and brightness steps are preserved)",
        subtype='COLOR_GAMMA',
        default=(0.20, 0.65, 1.0),
        min=0.0,
        max=1.0,
        update=_on_recolor_prop_update,
    )
    recolor_keep_hue_spread: FloatProperty(
        name="Keep Hue Variations (%)",
        description="100% preserves existing per-tile hue variations and multi-color gradients around the new Target Hue; 0% unifies all tiles to the exact Target Hue",
        default=100.0,
        min=0.0,
        max=100.0,
        subtype='PERCENTAGE',
        update=_on_recolor_prop_update,
    )
    recolor_hue_shift_deg: FloatProperty(
        name="Hue Shift (Degrees)",
        description="Rotates all tile hues around the color wheel (-180 to +180 degrees)",
        default=0.0,
        min=-180.0,
        max=180.0,
        update=_on_recolor_prop_update,
    )
    recolor_saturation_pct: FloatProperty(
        name="Saturation (%)",
        description="Scales existing saturation proportionally (100% = unchanged, 0% = monochrome white/gray, >100% = richer saturation while keeping bright cores pale)",
        default=100.0,
        min=0.0,
        soft_max=250.0,
        max=400.0,
        subtype='PERCENTAGE',
        update=_on_recolor_prop_update,
    )
    recolor_value_pct: FloatProperty(
        name="Brightness (%)",
        description="Scales overall nebula brightness proportionally while preserving dark-to-bright layering",
        default=100.0,
        min=1.0,
        soft_max=250.0,
        max=400.0,
        subtype='PERCENTAGE',
        update=_on_recolor_prop_update,
    )
    recolor_contrast: FloatProperty(
        name="Contrast",
        description="Expands (>0) or softens (<0) brightness differences between faint outer wisps and bright cores",
        default=0.0,
        min=-1.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_recolor_prop_update,
    )
    recolor_gamma: FloatProperty(
        name="Gamma (Midtones)",
        description="Adjusts midtone cloud density without clipping black or pure white (>1 = fuller midtones, <1 = airier wisps)",
        default=1.0,
        min=0.20,
        max=3.0,
        update=_on_recolor_prop_update,
    )


def get_base_edge_length(props):
    raw_base = (props.radius * SIZE_TO_RADIUS_RATIO) if props.link_size_to_radius else props.fixed_plane_size
    return raw_base * (props.plane_size_pct / 100.0)


def get_next_nebula_name(prefix="nebula"):
    if prefix not in bpy.data.objects:
        return prefix
    idx = 1
    while True:
        candidate = f"{prefix}_{idx:02d}"
        if candidate not in bpy.data.objects:
            return candidate
        idx += 1


def get_active_target_collection(context):
    if context.view_layer and context.view_layer.active_layer_collection:
        col = context.view_layer.active_layer_collection.collection
        if col and col.name != SPLINE_COLLECTION_NAME:
            return col
    if context.collection and context.collection.name != SPLINE_COLLECTION_NAME:
        return context.collection
    return context.scene.collection


def random_unit_vector():
    theta = random.uniform(0.0, 2.0 * math.pi)
    z = random.uniform(-1.0, 1.0)
    r = math.sqrt(max(0.0, 1.0 - z * z))
    return Vector((r * math.cos(theta), r * math.sin(theta), z))


def orthonormal_tangent_frame(normal_vec, angle_offset=0.0):
    n = normal_vec.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(n.z) < 0.9 else Vector((1.0, 0.0, 0.0))
    t0 = n.cross(ref).normalized()
    b0 = n.cross(t0).normalized()
    if abs(angle_offset) > 1e-6:
        ca, sa = math.cos(angle_offset), math.sin(angle_offset)
        t = (t0 * ca + b0 * sa).normalized()
        b = (-t0 * sa + b0 * ca).normalized()
        return t, b
    return t0, b0


def spherical_exp_map(center_dir, tangent, binormal, u_rad, v_rad):
    r = math.hypot(u_rad, v_rad)
    if r < 1e-6:
        return center_dir.copy()
    r_c = min(math.pi * 0.996, r)
    inv_r = 1.0 / r
    dir_tan = (tangent * (u_rad * inv_r) + binormal * (v_rad * inv_r)).normalized()
    return (center_dir * math.cos(r_c) + dir_tan * math.sin(r_c)).normalized()


def slerp_unit(p0, p1, t):
    if t <= 0.0:
        return p0.copy()
    if t >= 1.0:
        return p1.copy()
    dot = max(-1.0, min(1.0, p0.dot(p1)))
    omega = math.acos(dot)
    if omega < 1e-4:
        return p0.lerp(p1, t).normalized()
    inv_sin = 1.0 / math.sin(omega)
    w0 = math.sin((1.0 - t) * omega) * inv_sin
    w1 = math.sin(t * omega) * inv_sin
    return (p0 * w0 + p1 * w1).normalized()


def fbm3(vec3, octaves=3, lacunarity=2.03, gain=0.5):
    total = 0.0
    amp = 1.0
    amp_sum = 0.0
    p = vec3.copy()
    for _ in range(octaves):
        total += noise.noise(p) * amp
        amp_sum += amp
        p = p * lacunarity + Vector((13.7, -7.3, 5.1))
        amp *= gain
    if amp_sum <= 1e-6:
        return 0.0
    return max(-1.0, min(1.0, (total / amp_sum) * 1.55))


def is_angle_in_arc(angle, start_rad, arc_rad):
    if arc_rad >= 2.0 * math.pi - 0.0001:
        return True
    diff = (angle - start_rad) % (2.0 * math.pi)
    return diff <= arc_rad


def rotate_tangent_around_normal(tangent, normal, angle):
    binorm = normal.cross(tangent).normalized()
    return (tangent * math.cos(angle) + binorm * math.sin(angle)).normalized()


def advance_on_sphere(pos, tangent, step_arc):
    new_pos = (pos * math.cos(step_arc) + tangent * math.sin(step_arc)).normalized()
    new_tan = (-pos * math.sin(step_arc) + tangent * math.cos(step_arc)).normalized()
    new_tan = (new_tan - new_pos * new_tan.dot(new_pos)).normalized()
    return new_pos, new_tan


def smoothstep(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def build_cumulative_weights(weights):
    cum = []
    acc = 0.0
    for w in weights:
        acc += max(0.0, float(w))
        cum.append(acc)
    return cum, acc


def sample_stratified_weighted(items, cum_weights, total_w, slot_idx, slot_total, jitter=0.72):
    if not items:
        return None, 0, 0.0
    if total_w <= 1e-9 or slot_total <= 0:
        idx = slot_idx % len(items)
        return items[idx], idx, random.uniform(0.0, 1.0)
    frac = (slot_idx + 0.5 + random.uniform(-0.5 * jitter, 0.5 * jitter)) / slot_total
    frac = max(0.0001, min(0.9999, frac))
    target = frac * total_w
    idx = bisect.bisect_right(cum_weights, target)
    if idx >= len(items):
        idx = len(items) - 1
    prev_acc = cum_weights[idx - 1] if idx > 0 else 0.0
    seg_w = max(1e-9, cum_weights[idx] - prev_acc)
    local_t = max(0.0, min(1.0, (target - prev_acc) / seg_w))
    return items[idx], idx, local_t


def compute_gradient_factor(grad_coord, props):
    u = max(-1.0, min(1.0, grad_coord))
    if props.gradient_mode in ('END_TO_END', 'EQUATOR_TO_POLE'):
        t = (u + 1.0) * 0.5
        return smoothstep(t)
    dist = abs(u - props.island_position)
    width = max(0.05, props.island_size * 1.1)
    raw = max(0.0, 1.0 - (dist / width))
    return smoothstep(raw)


def mix_nebula_colors(color_a, color_b, factor):
    f = max(0.0, min(1.0, factor))
    if f <= 0.0:
        return Color(color_a)
    if f >= 1.0:
        return Color(color_b)

    ca = Color(color_a)
    cb = Color(color_b)

    r = ca.r * (1.0 - f) + cb.r * f
    g = ca.g * (1.0 - f) + cb.g * f
    b = ca.b * (1.0 - f) + cb.b * f
    mixed = Color((r, g, b))

    target_v = ca.v * (1.0 - f) + cb.v * f
    if mixed.v > 0.001:
        mixed.v = mixed.v * 0.35 + target_v * 0.65

    return mixed


def get_needed_staratlas_materials(props):
    mode = props.material_mode
    if mode == 'MAT_01':
        return [MATERIAL_NAME_01]
    if mode == 'MAT_02':
        return [MATERIAL_NAME_02]
    return [MATERIAL_NAME_01, MATERIAL_NAME_02]


def is_randomized_material_mode(props):
    return props.material_mode == 'RANDOM_MIX'


def resolve_scene_sun_direction(context):
    scene = getattr(context, "scene", None)
    if scene is None:
        return None
    try:
        from . import x4_star_tools
        omnis = x4_star_tools.get_scene_cluster_omnis(scene)
        for om in omnis:
            loc = x4_star_tools.get_true_world_position(om)
            if loc.length > 1.0:
                return loc.normalized()
    except Exception:
        pass
    for obj in scene.objects:
        if obj.type == 'LIGHT' and not obj.name.startswith("smallstar_"):
            loc = obj.matrix_world.to_translation()
            if loc.length > 1.0:
                return loc.normalized()
    return None


def generate_well_spaced_clusters(num_clusters, jitter=0.35):
    if num_clusters <= 1:
        c_dir = random_unit_vector()
        t_vec, _ = orthonormal_tangent_frame(c_dir, random.uniform(0.0, 2.0 * math.pi))
        return [(c_dir, t_vec)]

    rand_rot = Euler((
        random.uniform(0.0, 2.0 * math.pi),
        random.uniform(0.0, 2.0 * math.pi),
        random.uniform(0.0, 2.0 * math.pi)
    ), 'XYZ').to_matrix()

    golden_angle = math.pi * (3.0 - math.sqrt(5.0))
    avg_spacing = math.sqrt(4.0 * math.pi / num_clusters)

    clusters = []
    for k in range(num_clusters):
        y = 1.0 - (2.0 * k + 1.0) / num_clusters
        radius_at_y = math.sqrt(max(0.0, 1.0 - y * y))
        theta = golden_angle * k

        base_vec = Vector((math.cos(theta) * radius_at_y, y, math.sin(theta) * radius_at_y))
        center_dir = rand_rot @ base_vec

        offset = random_unit_vector() * (avg_spacing * jitter * random.uniform(0.2, 1.0))
        center_dir = (center_dir + offset).normalized()

        tangent, _ = orthonormal_tangent_frame(center_dir, random.uniform(0.0, 2.0 * math.pi))
        clusters.append((center_dir, tangent))

    return clusters


def _build_plane_transform(dir_vec, pos, face_origin):
    if face_origin:
        rot_quat = dir_vec.to_track_quat('Z', 'Y')
        jitter_euler = Euler((
            random.uniform(-0.04, 0.04),
            random.uniform(-0.04, 0.04),
            random.uniform(0.0, 2.0 * math.pi)
        ), 'XYZ')
        final_quat = rot_quat @ jitter_euler.to_quaternion()
    else:
        final_quat = Euler((
            random.uniform(0.0, 2.0 * math.pi),
            random.uniform(0.0, 2.0 * math.pi),
            random.uniform(0.0, 2.0 * math.pi)
        ), 'XYZ').to_quaternion()

    return Matrix.Translation(pos) @ final_quat.to_matrix().to_4x4()


def emit_nebula_plane(
    bm, uv_layer, color_layer, base_coords,
    dir_vec, pos, edge_len, grad_coord, props,
    is_core=False, layer_t=0.0, end_fade_t=0.0, edge_t=0.0, extra_whiten=0.0
):
    transform_mat = _build_plane_transform(dir_vec, pos, props.face_origin)
    verts = [bm.verts.new(transform_mat @ (co * edge_len)) for co in base_coords]
    face = bm.faces.new(verts)

    if is_randomized_material_mode(props):
        face.material_index = 1 if (random.uniform(0.0, 100.0) < props.material_mix_ratio) else 0
    else:
        face.material_index = 0

    cell_index = random.randint(0, UV_CELL_COUNT - 1)
    u_min = cell_index * UV_CELL_WIDTH
    u_max = u_min + UV_CELL_WIDTH

    tile_uvs = (
        (u_min, UV_V_BOTTOM),
        (u_max, UV_V_BOTTOM),
        (u_max, UV_V_TOP),
        (u_min, UV_V_TOP),
    )

    if props.use_secondary_color:
        jittered_coord = grad_coord + random.gauss(0.0, 0.06)
        blend_fac = compute_gradient_factor(jittered_coord, props)
        c = mix_nebula_colors(props.base_color, props.secondary_color, blend_fac)
    else:
        c = Color(props.base_color)

    c.h = (c.h + random.uniform(-props.hue_variation, props.hue_variation)) % 1.0
    c.s = max(0.0, min(1.0, c.s + random.uniform(-props.sat_variation, props.sat_variation)))
    c.v = max(0.05, min(1.0, c.v + random.uniform(-props.val_variation, props.val_variation)))

    if is_core and props.bright_core_whiten > 0.0:
        whiten = props.bright_core_whiten * (0.25 + 0.75 * layer_t)
        c.s = max(0.0, c.s * (1.0 - 0.6 * whiten))
        c.v = max(0.05, min(1.0, c.v + (1.0 - c.v) * whiten))

    if extra_whiten > 0.0:
        w = max(0.0, min(1.0, extra_whiten))
        c.s = max(0.0, c.s * (1.0 - 0.55 * w))
        c.v = max(0.05, min(1.0, c.v + (1.0 - c.v) * w))

    if not is_core and props.edge_falloff > 0.0 and edge_t > 0.0:
        edge_dim = max(0.06, 1.0 - 0.82 * props.edge_falloff * smoothstep(min(1.0, edge_t)))
        c.v = max(0.02, c.v * edge_dim)

    if end_fade_t > 0.0:
        fade_alpha = max(0.02, 1.0 - 0.92 * end_fade_t)
        c.v = max(0.02, c.v * fade_alpha)

    tile_color = (c.r, c.g, c.b, 1.0)

    for loop, uv in zip(face.loops, tile_uvs):
        loop[uv_layer].uv = uv
        loop[color_layer] = tile_color


def emit_star_knot_plane(
    bm, uv_layer, color_layer, base_coords,
    dir_vec, pos, edge_len, grad_coord, props
):
    transform_mat = _build_plane_transform(dir_vec, pos, props.face_origin)
    verts = [bm.verts.new(transform_mat @ (co * edge_len)) for co in base_coords]
    face = bm.faces.new(verts)

    if is_randomized_material_mode(props):
        face.material_index = 1 if (random.uniform(0.0, 100.0) < props.material_mix_ratio) else 0
    else:
        face.material_index = 0

    use_cluster_patch = props.star_knot_mix_clusters and (random.random() < 0.35)
    if use_cluster_patch:
        c_idx = random.randint(0, UV_CELL_COUNT - 1)
        u_min = c_idx * UV_CELL_WIDTH
        u_max = u_min + UV_CELL_WIDTH
        v_bot, v_top = STAR_CLUSTER_V_BOTTOM, STAR_CLUSTER_V_TOP
    else:
        s_idx = random.choice(STAR_FLARE_INDICES)
        u_min = s_idx * STAR_FLARE_CELL_W
        u_max = u_min + STAR_FLARE_CELL_W
        v_bot, v_top = STAR_FLARE_V_BOTTOM, STAR_FLARE_V_TOP

    tile_uvs = (
        (u_min, v_bot),
        (u_max, v_bot),
        (u_max, v_top),
        (u_min, v_top),
    )

    if props.use_secondary_color:
        blend_fac = compute_gradient_factor(grad_coord, props)
        c = mix_nebula_colors(props.base_color, props.secondary_color, blend_fac)
    else:
        c = Color(props.base_color)

    c.h = (c.h + random.uniform(-0.05, 0.05)) % 1.0
    c.s = max(0.0, min(0.55, c.s * random.uniform(0.20, 0.55)))
    c.v = random.uniform(0.72, 1.0)

    tile_color = (c.r, c.g, c.b, 1.0)
    for loop, uv in zip(face.loops, tile_uvs):
        loop[uv_layer].uv = uv
        loop[color_layer] = tile_color


def sample_tile_size_mult(smaller_ratio, larger_ratio, lateral_norm=0.0):
    r_size = random.uniform(-1.0, 1.0)
    if r_size < 0.0:
        return max(0.01, 1.0 + r_size * smaller_ratio)
    halo_damp = max(0.35, 1.0 - 0.50 * (lateral_norm ** 1.4))
    return max(0.01, 1.0 + r_size * larger_ratio * halo_damp)


def apply_dark_rift_offset(raw_offset, spread_scale, spine_coord, rift_seed, props):
    if not props.use_dark_rift or props.rift_strength <= 0.0:
        return raw_offset, 0.0
    meander = noise.noise(Vector((spine_coord * 2.4, rift_seed, 3.7))) * spread_scale * 0.32
    rel = raw_offset - meander
    half_rift = spread_scale * props.rift_width * 0.55
    sign = 1.0 if (rel >= 0.0) else -1.0
    pushed = meander + sign * (abs(rel) + half_rift * props.rift_strength * 0.85)
    dist_after = abs(pushed - meander)
    rift_dim = 0.0
    if half_rift > 1e-5 and dist_after < half_rift * 1.15:
        inside = 1.0 - (dist_after / (half_rift * 1.15))
        rift_dim = smoothstep(inside) * props.rift_strength * 0.88
    return pushed, rift_dim


def _compute_smooth_chain_tangents(positions):
    n = len(positions)
    if n == 0:
        return []
    if n == 1:
        t0, _ = orthonormal_tangent_frame(positions[0])
        return [t0]

    tangents = []
    for k in range(n):
        p = positions[k]
        if k == 0:
             chord = positions[1] - positions[0]
        elif k == n - 1:
            chord = positions[-1] - positions[-2]
        else:
            chord = positions[k + 1] - positions[k - 1]
        proj = chord - p * chord.dot(p)
        if proj.length < 1e-6:
            proj, _ = orthonormal_tangent_frame(p)
        else:
            proj.normalize()
        tangents.append(proj)
    return tangents


def build_segments_from_polyline(
    positions, radii, tip_progs, spine_us, is_branch=False
):
    n = len(positions)
    if n < 2:
        return []
    tangents = _compute_smooth_chain_tangents(positions)
    segs = []
    for k in range(n - 1):
        p0 = positions[k]
        p1 = positions[k + 1]
        dot = max(-1.0, min(1.0, p0.dot(p1)))
        step_arc = math.acos(dot)
        if step_arc < 1e-6:
            continue
        segs.append((
            p0, p1,
            tangents[k], tangents[k + 1],
            tip_progs[k], tip_progs[k + 1],
            spine_us[k], spine_us[k + 1],
            is_branch, step_arc,
            radii[k], radii[k + 1],
        ))
    return segs


def _trace_half_filament_points(start_pos, start_tan, half_arc, num_steps, curvature, kink, noise_seed):
    pts = [start_pos.copy()]
    if num_steps < 1 or half_arc <= 1e-4:
        return pts

    step_arc = half_arc / num_steps
    curr_pos = start_pos.copy()
    curr_tan = start_tan.copy()

    wave_freq = random.uniform(0.85, 1.75) * math.pi
    wave_phase = random.uniform(0.0, 2.0 * math.pi)
    curve_sign = random.choice([-1.0, 1.0])

    kink_impulses = [0.0] * num_steps
    if kink > 0.0:
        num_kinks = max(1, int(round(num_steps * 0.16)))
        for _ in range(num_kinks):
            k_idx = random.randint(1, max(1, num_steps - 2))
            angle = random.choice([-1.0, 1.0]) * random.uniform(0.45, 1.15) * (kink * 1.15)
            kink_impulses[k_idx] += angle * 0.55
            if k_idx - 1 >= 0:
                kink_impulses[k_idx - 1] += angle * 0.225
            if k_idx + 1 < num_steps:
                kink_impulses[k_idx + 1] += angle * 0.225

    step_scale = 7.0 / max(7.0, float(num_steps))
    for s in range(num_steps):
        t0 = s / num_steps
        sine_turn = curve_sign * curvature * 0.36 * step_scale * math.sin(t0 * wave_freq + wave_phase)
        fbm_turn = curvature * 0.22 * step_scale * fbm3(curr_pos * 2.4 + Vector((noise_seed, 0.0, 0.0)), octaves=2)
        micro_kink = random.gauss(0.0, kink * 0.14 * math.sqrt(step_scale)) if kink > 0.0 else 0.0

        total_turn = sine_turn + fbm_turn + kink_impulses[s] + micro_kink
        curr_tan = rotate_tangent_around_normal(curr_tan, curr_pos, total_turn)
        curr_pos, curr_tan = advance_on_sphere(curr_pos, curr_tan, step_arc)
        pts.append(curr_pos.copy())

    return pts


def generate_procedural_band_polylines(center_dir, tangent, props, band_idx=0):
    half_arc = max(0.03, props.band_length * 0.75)
    half_steps = max(16, min(56, int(round(half_arc * 26.0))))
    n_seed = (props.seed % 991) * 0.73 + band_idx * 17.3

    fwd_pts = _trace_half_filament_points(
        center_dir, tangent, half_arc, half_steps,
        props.band_curvature, props.band_kink, n_seed
    )
    bwd_pts = _trace_half_filament_points(
        center_dir, -tangent, half_arc, half_steps,
        props.band_curvature, props.band_kink, n_seed + 5.7
    )

    main_pts = list(reversed(bwd_pts[1:])) + fwd_pts
    n_main = len(main_pts)
    main_us = [-1.0 + 2.0 * (i / max(1, n_main - 1)) for i in range(n_main)]
    main_tips = [abs(u) for u in main_us]
    main_radii = [1.0] * n_main
    main_tans = _compute_smooth_chain_tangents(main_pts)

    polylines = [{
        'pts': main_pts,
        'radii': main_radii,
        'tips': main_tips,
        'us': main_us,
        'is_branch': False,
    }]

    margin = max(1, n_main // 10)
    candidate_indices = list(range(margin, max(margin + 1, n_main - margin)))

    for b in range(props.branch_count):
        if not candidate_indices:
            break
        spawn_i = random.choice(candidate_indices)
        spawn_pos = main_pts[spawn_i]
        spawn_tan = main_tans[spawn_i]
        spawn_u = main_us[spawn_i]

        side = 1.0 if (b % 2 == 0) else -1.0
        if random.random() < 0.25:
            side = -side

        fork_angle = side * random.uniform(0.50, 1.18)
        base_tan = spawn_tan if spawn_u >= 0.0 else -spawn_tan
        branch_tan = rotate_tangent_around_normal(base_tan, spawn_pos, fork_angle)

        branch_arc = max(0.02, (half_arc * 2.0) * props.branch_length * random.uniform(0.65, 1.15))
        branch_steps = max(10, min(36, int(round(branch_arc * 22.0))))

        u_dir = 1.0 if spawn_u >= 0.0 else -1.0
        branch_u_end = max(-1.0, min(1.0, spawn_u + u_dir * props.branch_length * 0.45))

        b_pts = _trace_half_filament_points(
            spawn_pos, branch_tan, branch_arc, branch_steps,
            props.band_curvature * 1.15, props.band_kink * 1.05,
            n_seed + 31.0 + b * 11.3
        )
        nb = len(b_pts)
        b_tips = [i / max(1, nb - 1) for i in range(nb)]
        b_us = [spawn_u + (branch_u_end - spawn_u) * t for t in b_tips]
        b_radii = [1.0] * nb

        polylines.append({
            'pts': b_pts,
            'radii': b_radii,
            'tips': b_tips,
            'us': b_us,
            'is_branch': True,
        })

    return polylines


def polylines_to_band_segments(polylines):
    segs = []
    for pl in polylines:
        segs.extend(build_segments_from_polyline(
            pl['pts'], pl['radii'], pl['tips'], pl['us'], is_branch=pl['is_branch']
        ))
    return segs


def compute_end_fade_progress(tip_progress, props):
    if not props.fade_ends:
        return 0.0
    start = min(0.95, max(0.0, props.fade_end_start))
    if tip_progress <= start:
        return 0.0
    t = (tip_progress - start) / max(0.0001, 1.0 - start)
    return smoothstep(t) * props.fade_end_strength


def compute_segment_density_weight(seg, props, branch_factor=1.0):
    is_branch = seg[8]
    step_arc = seg[9]
    avg_rad = max(0.15, 0.5 * (seg[10] + seg[11]))
    base_w = step_arc * (avg_rad ** 0.65) * (branch_factor if is_branch else 1.0)
    if not props.fade_ends:
        return base_w
    tip_mid = 0.5 * (seg[4] + seg[5])
    fade_t = compute_end_fade_progress(tip_mid, props)
    return base_w * max(0.04, 1.0 - 0.92 * fade_t)


def sample_band_segment_frame(
    segs, cum_weights, total_w, props,
    is_core=False, stratified_slot=None
):
    if stratified_slot is not None:
        slot_idx, slot_total = stratified_slot
        chosen_seg, _, local_t = sample_stratified_weighted(
            segs, cum_weights, total_w, slot_idx, slot_total, jitter=0.78
        )
    else:
        chosen_seg, _, local_t = sample_stratified_weighted(
            segs, cum_weights, total_w, random.randint(0, 9999), 10000, jitter=1.0
        )

    p0, p1, tan0, tan1, tip0, tip1, u0, u1, is_branch, _, rad0, rad1 = chosen_seg

    seg_pos = slerp_unit(p0, p1, local_t)
    interp_tan = tan0.lerp(tan1, local_t)
    interp_tan = interp_tan - seg_pos * interp_tan.dot(seg_pos)
    if interp_tan.length < 1e-5:
        interp_tan, _ = orthonormal_tangent_frame(seg_pos)
    else:
        interp_tan.normalize()

    seg_binorm = seg_pos.cross(interp_tan)
    if seg_binorm.length < 1e-5:
        _, seg_binorm = orthonormal_tangent_frame(seg_pos)
    else:
        seg_binorm.normalize()

    tip_progress = tip0 + (tip1 - tip0) * local_t
    spine_u = u0 + (u1 - u0) * local_t
    spline_rad = max(0.08, rad0 + (rad1 - rad0) * local_t)
    grad_coord = (tip_progress * 2.0 - 1.0) if props.gradient_mode == 'EQUATOR_TO_POLE' else spine_u

    if is_core:
        branch_width_mult = 0.55 if is_branch else 1.0
        if props.taper_ends:
            taper_mult = max(0.25, 1.0 - 0.6 * (tip_progress ** 1.35))
            taper_scale = (0.72 if is_branch else 1.0) * max(0.35, 1.0 - 0.45 * tip_progress)
        else:
            taper_mult = 1.0
            taper_scale = 0.78 if is_branch else 1.0
    else:
        branch_width_mult = 0.65 if is_branch else 1.0
        if props.taper_ends:
            taper_mult = 1.0 - 0.5 * tip_progress
            taper_scale = (0.78 if is_branch else 1.0) * (1.0 - 0.35 * tip_progress)
        else:
            taper_mult = 1.0
            taper_scale = 0.85 if is_branch else 1.0

    turb_mult = 1.0
    if not is_core and props.band_turbulence > 0.0:
        w_noise = fbm3(seg_pos * 3.1 + Vector((0.0, 7.3, -4.1)), octaves=3)
        turb_mult = max(0.30, 1.0 + props.band_turbulence * 0.68 * w_noise)

    taper_mult *= spline_rad * turb_mult
    taper_scale *= (spline_rad ** 0.75) * (0.75 + 0.25 * turb_mult)

    end_fade_t = compute_end_fade_progress(tip_progress, props)
    if end_fade_t > 0.0:
        taper_mult *= max(0.08, 1.0 - 0.85 * end_fade_t)
        taper_scale *= max(0.20, 1.0 - 0.72 * end_fade_t)

    return (
        seg_pos, seg_binorm, grad_coord,
        branch_width_mult, taper_mult, taper_scale,
        spine_u, is_branch, end_fade_t,
    )


def allocate_core_layer_counts(total_tiles, num_layers):
    if total_tiles <= 0 or num_layers <= 0:
        return []
    weights = [1.0 + 0.65 * (l_idx / max(1, num_layers - 1)) for l_idx in range(num_layers)]
    weight_sum = sum(weights)
    exact = [(total_tiles * w) / weight_sum for w in weights]
    counts = [int(math.floor(x)) for x in exact]
    remainder = total_tiles - sum(counts)
    by_frac = sorted(range(num_layers), key=lambda idx: (exact[idx] - counts[idx], idx), reverse=True)
    for idx in by_frac[:remainder]:
        counts[idx] += 1
    return counts


def build_large_regions_descriptors(num_clusters, props):
    raw_centers = generate_well_spaced_clusters(num_clusters, jitter=0.38)
    descriptors = []
    weights = []

    for idx, (c_dir, c_tan) in enumerate(raw_centers):
        c_bin = c_dir.cross(c_tan).normalized()
        if num_clusters > 1 and props.region_size_variation > 0.0:
            rank_t = idx / max(1, num_clusters - 1)
            base_var = 1.0 + props.region_size_variation * (0.55 - 1.15 * rank_t + random.uniform(-0.18, 0.18))
            size_mult = max(0.22, base_var)
        else:
            size_mult = 1.0

        reg_rad = max(0.02, props.region_size * 0.46 * size_mult)
        stretch = 1.0 + props.region_stretch * random.uniform(0.65, 1.05)

        lobes = []
        lobe_weights = []
        n_lobes = max(1, props.region_lobes)
        for l_idx in range(n_lobes):
            if l_idx == 0:
                lu, lv = 0.0, 0.0
                l_rad = reg_rad
                l_stretch = stretch
                l_rot = 0.0
                lw = 1.35
            else:
                ang = (2.0 * math.pi * l_idx / max(1, n_lobes - 1)) + random.uniform(-0.45, 0.45)
                off_r = reg_rad * random.uniform(0.38, 0.88)
                lu = math.cos(ang) * off_r * (0.7 + 0.3 * stretch)
                lv = math.sin(ang) * off_r
                l_rad = reg_rad * random.uniform(0.42, 0.78)
                l_stretch = 1.0 + (stretch - 1.0) * random.uniform(0.35, 0.95)
                l_rot = random.uniform(-0.8, 0.8)
                lw = (l_rad / max(1e-4, reg_rad)) ** 1.4
            lobes.append((lu, lv, l_rad, l_stretch, l_rot))
            lobe_weights.append(lw)

        l_cum, l_tot = build_cumulative_weights(lobe_weights)
        descriptors.append({
            'center': c_dir,
            'tan': c_tan,
            'bin': c_bin,
            'reg_rad': reg_rad,
            'stretch': stretch,
            'size_mult': size_mult,
            'lobes': lobes,
            'lobe_cum': l_cum,
            'lobe_tot': l_tot,
            'noise_off': Vector((idx * 13.1, (props.seed % 503) * 0.41, idx * 7.7)),
        })
        weights.append(max(0.08, size_mult ** 1.55))

    cum_w, tot_w = build_cumulative_weights(weights)
    return descriptors, cum_w, tot_w


def sample_large_region_point(desc, props, is_core=False, layer_t=0.0):
    lobe, _, _ = sample_stratified_weighted(
        desc['lobes'], desc['lobe_cum'], desc['lobe_tot'],
        random.randint(0, 9999), 10000, jitter=1.0
    )
    lu, lv, l_rad, l_stretch, l_rot = lobe

    angle = random.uniform(0.0, 2.0 * math.pi)
    if is_core:
        outer_w = max(0.02, props.bright_core_outer_width / 100.0)
        inner_w = max(0.005, props.bright_core_inner_width / 100.0)
        w_frac = outer_w * ((inner_w / outer_w) ** layer_t)
        r_raw = abs(random.gauss(0.0, 0.45)) * l_rad * w_frac
        lu_eff, lv_eff = lu * (1.0 - 0.35 * layer_t), lv * (1.0 - 0.35 * layer_t)
    else:
        core_dist = math.sqrt(random.uniform(0.0, 1.0)) * l_rad
        scatter_dist = abs(random.gauss(0.0, props.cluster_spread * 0.28 * desc['size_mult']))
        r_raw = core_dist + scatter_dist
        lu_eff, lv_eff = lu, lv

    if props.region_irregularity > 0.0:
        probe = Vector((math.cos(angle) * 2.1, math.sin(angle) * 2.1, lu_eff * 3.0)) + desc['noise_off']
        warp = 1.0 + props.region_irregularity * 0.62 * fbm3(probe, octaves=3)
        r_raw *= max(0.28, warp)

    du_local = math.cos(angle) * l_stretch * r_raw
    dv_local = math.sin(angle) * r_raw
    ca, sa = math.cos(l_rot), math.sin(l_rot)
    u_comp = lu_eff + du_local * ca - dv_local * sa
    v_comp = lv_eff + du_local * sa + dv_local * ca

    dir_vec = spherical_exp_map(desc['center'], desc['tan'], desc['bin'], u_comp, v_comp)

    max_reach = max(0.05, desc['reg_rad'] * 1.25 + props.cluster_spread * 0.35 * desc['size_mult'])
    total_r = math.hypot(u_comp / max(1.0, desc['stretch']), v_comp)
    edge_t = min(1.0, total_r / max_reach)

    norm_u = max(-1.0, min(1.0, u_comp / max(0.05, max_reach * desc['stretch'])))
    norm_v = max(-1.0, min(1.0, v_comp / max_reach))
    if props.gradient_mode == 'COLOR_ISLAND':
        island_dist = math.hypot(norm_u - props.island_position, norm_v)
        grad_coord = props.island_position + island_dist
    elif props.gradient_mode == 'EQUATOR_TO_POLE':
        grad_coord = min(1.0, edge_t) * 2.0 - 1.0
    else:
        grad_coord = norm_u

    scale_mod = desc['size_mult'] ** 0.45
    return dir_vec, grad_coord, edge_t, scale_mod


def build_galactic_ring_frame(props):
    roll_rad = math.radians(props.ring_roll)
    tilt_rad = math.radians(props.ring_tilt)
    rot_mat = Euler((0.0, 0.0, roll_rad), 'XYZ').to_matrix() @ Euler((tilt_rad, 0.0, 0.0), 'XYZ').to_matrix()
    ring_u = (rot_mat @ Vector((1.0, 0.0, 0.0))).normalized()
    ring_v = (rot_mat @ Vector((0.0, 1.0, 0.0))).normalized()
    ring_normal = (rot_mat @ Vector((0.0, 0.0, 1.0))).normalized()
    return ring_u, ring_v, ring_normal


def sample_galactic_ring_point(slot_idx, slot_total, ring_frame, props):
    ring_u, ring_v, ring_normal = ring_frame
    start_rad = math.radians(props.ring_start_angle)
    arc_rad = math.radians(props.ring_arc_angle)
    is_partial = arc_rad < (2.0 * math.pi - 0.001)
    max_ring_elev = min(math.pi * 0.49, (props.ring_thickness_pct / 100.0) * (math.pi * 0.45))
    sin_ring_elev = math.sin(max_ring_elev)
    n_seed = (props.seed % 613) * 0.37

    if not props.ring_invert:
        t_ring = (slot_idx + random.uniform(0.1, 0.9)) / max(1, slot_total)
        if props.ring_waviness > 0.0:
            clump = math.sin(t_ring * 6.0 * math.pi + n_seed) * 0.018 * props.ring_waviness
            t_ring = (t_ring + clump) % 1.0 if not is_partial else max(0.0, min(1.0, t_ring + clump))

        tip_prog = abs(t_ring * 2.0 - 1.0) if is_partial else 0.0
        end_fade_t = compute_end_fade_progress(tip_prog, props) if is_partial else 0.0
        arc_taper = (1.0 - 0.48 * tip_prog) if (is_partial and props.taper_ends) else 1.0
        if end_fade_t > 0.0:
            arc_taper *= max(0.12, 1.0 - 0.80 * end_fade_t)

        angle = start_rad + t_ring * arc_rad
        ring_dir = (math.cos(angle) * ring_u + math.sin(angle) * ring_v).normalized()

        bulge_fac = 0.0
        if props.ring_bulge > 0.0:
            bulge_dist = abs(t_ring - 0.5) / 0.22
            if bulge_dist < 1.0:
                bulge_fac = smoothstep(1.0 - bulge_dist) * props.ring_bulge

        local_max_elev = max_ring_elev * arc_taper * (1.0 + 0.95 * bulge_fac)
        if local_max_elev > 0.0001:
            elev_raw = 0.5 * (
                random.uniform(-local_max_elev, local_max_elev)
                + random.triangular(-local_max_elev, local_max_elev, 0.0)
            )
        else:
            elev_raw = 0.0

        elev_shifted, rift_dim = apply_dark_rift_offset(
            elev_raw, max(0.02, local_max_elev), angle, n_seed + 19.1, props
        )

        wave_off = 0.0
        if props.ring_waviness > 0.0:
            wave_off = fbm3(ring_dir * 2.6 + Vector((n_seed, 2.2, -1.4)), octaves=3) * max(0.03, max_ring_elev) * 0.55 * props.ring_waviness

        elev_angle = max(-math.pi * 0.49, min(math.pi * 0.49, elev_shifted + wave_off))
        dir_vec = (ring_dir * math.cos(elev_angle) + ring_normal * math.sin(elev_angle)).normalized()

        edge_t = min(1.0, abs(elev_raw) / max(0.0005, local_max_elev))
        if rift_dim > 0.0:
            end_fade_t = min(1.0, max(end_fade_t, rift_dim))

        if props.gradient_mode == 'EQUATOR_TO_POLE':
            grad_coord = edge_t * 2.0 - 1.0
        else:
            grad_coord = t_ring * 2.0 - 1.0

        extra_whiten = min(0.65, bulge_fac * 0.35 * (1.0 - 0.7 * edge_t))
        return dir_vec, grad_coord, edge_t, arc_taper * (1.0 + 0.25 * bulge_fac), end_fade_t, extra_whiten

    feather = max(0.02, min(0.22, sin_ring_elev * 0.35 + 0.04))
    dir_vec = None
    void_edge_t = 0.0

    for _ in range(120):
        z_local = random.uniform(-1.0, 1.0)
        angle = random.uniform(0.0, 2.0 * math.pi)
        in_arc = is_angle_in_arc(angle, start_rad, arc_rad)
        if in_arc:
            eff_bound = max(0.0, sin_ring_elev - abs(random.gauss(0.0, feather * 0.55)))
            if abs(z_local) < eff_bound:
                continue
            void_edge_t = max(0.0, 1.0 - (abs(z_local) - eff_bound) / max(0.02, feather * 1.8))
        r_xy = math.sqrt(max(0.0, 1.0 - z_local * z_local))
        dir_vec = (r_xy * math.cos(angle) * ring_u + r_xy * math.sin(angle) * ring_v + z_local * ring_normal).normalized()
        break

    if dir_vec is None:
        hemi = 1.0 if random.random() < 0.5 else -1.0
        z_local = hemi * random.uniform(min(0.999, sin_ring_elev), 1.0)
        angle = random.uniform(0.0, 2.0 * math.pi)
        r_xy = math.sqrt(max(0.0, 1.0 - z_local * z_local))
        dir_vec = (r_xy * math.cos(angle) * ring_u + r_xy * math.sin(angle) * ring_v + z_local * ring_normal).normalized()

    z_proj = dir_vec.dot(ring_normal)
    if props.gradient_mode == 'EQUATOR_TO_POLE':
        span = max(0.001, 1.0 - sin_ring_elev)
        grad_coord = (max(0.0, abs(z_proj) - sin_ring_elev) / span) * 2.0 - 1.0
    else:
        grad_coord = z_proj

    return dir_vec, grad_coord, void_edge_t, 1.0, 0.0, 0.0


def build_uniform_sphere_samples(total_count, uni_rot, sphere_grad_axis, props):
    golden_angle = math.pi * (3.0 - math.sqrt(5.0))
    turb = props.sphere_turbulence

    if turb <= 0.001:
        results = []
        for i in range(total_count):
            y = 1.0 - (2.0 * i + 1.0) / max(1, total_count)
            r_y = math.sqrt(max(0.0, 1.0 - y * y))
            theta = golden_angle * i
            base_dir = uni_rot @ Vector((math.cos(theta) * r_y, y, math.sin(theta) * r_y))
            jitter_vec = random_unit_vector() * (props.cluster_spread * 0.35)
            dir_vec = (base_dir + jitter_vec).normalized()
            grad_coord = (abs(dir_vec.z) * 2.0 - 1.0) if props.gradient_mode == 'EQUATOR_TO_POLE' else dir_vec.dot(sphere_grad_axis)
            results.append((dir_vec, grad_coord, 0.0, 1.0))
        return results

    n_cand = max(total_count * 4, 512)
    n_scale = props.sphere_noise_scale
    n_off = Vector(((props.seed % 701) * 0.31, -11.4, 6.8))
    candidates = []
    weights = []

    for k in range(n_cand):
        y = 1.0 - (2.0 * k + 1.0) / n_cand
        r_y = math.sqrt(max(0.0, 1.0 - y * y))
        theta = golden_angle * k
        d = uni_rot @ Vector((math.cos(theta) * r_y, y, math.sin(theta) * r_y))
        n_val = 0.5 + 0.5 * fbm3(d * n_scale + n_off, octaves=4)
        thresh = 0.46 * turb
        density = max(0.0, (n_val - thresh) / max(0.05, 1.0 - thresh))
        w = (1.0 - turb) * 0.25 + (density ** (1.0 + 2.4 * turb))
        candidates.append((d, density))
        weights.append(w)

    cum_w, tot_w = build_cumulative_weights(weights)
    results = []
    for i in range(total_count):
        (base_dir, density), _, _ = sample_stratified_weighted(
            candidates, cum_w, tot_w, i, total_count, jitter=0.85
        )
        jitter_amp = props.cluster_spread * 0.22 * (1.0 - 0.45 * turb)
        dir_vec = (base_dir + random_unit_vector() * jitter_amp).normalized()
        edge_t = max(0.0, min(1.0, (1.0 - density) * turb))
        if props.gradient_mode == 'EQUATOR_TO_POLE':
            grad_coord = density * 2.0 - 1.0
        else:
            grad_coord = dir_vec.dot(sphere_grad_axis)
        scale_mod = 0.75 + 0.45 * density
        results.append((dir_vec, grad_coord, edge_t, scale_mod))
    return results


def build_spiral_vortex_descriptors(num_vortices, props):
    centers = generate_well_spaced_clusters(num_vortices, jitter=0.32)
    vortices = []
    all_spine_trees = []

    tilt_cos = math.cos(math.radians(props.spiral_tilt))
    arms = max(1, props.spiral_arms)
    winding_rad = props.spiral_winding * 2.0 * math.pi
    overall_scale = max(0.01, props.spiral_scale_pct / 100.0)

    for v_idx, (c_dir, c_tan) in enumerate(centers):
        c_bin = c_dir.cross(c_tan).normalized()
        spin_sign = random.choice([-1.0, 1.0])
        span = max(
            0.005,
            props.spiral_span * overall_scale * (1.0 if num_vortices == 1 else random.uniform(0.72, 1.15))
        )
        tile_scale_mult = max(0.008, min(3.0, span / 0.80)) if props.spiral_scale_tiles else 1.0
        phase0 = random.uniform(0.0, 2.0 * math.pi)
        n_off = Vector((v_idx * 19.3, (props.seed % 617) * 0.29, -5.4))

        arm_polylines = []
        steps = max(18, min(48, int(round(max(0.4, span) * (1.0 + props.spiral_winding) * 16.0))))
        for a_idx in range(arms):
            arm_base = phase0 + (2.0 * math.pi * a_idx / arms)
            pts = []
            tips = []
            us = []
            radii = []
            for s in range(steps + 1):
                rn = s / steps
                r_ang = span * (rn ** 0.88)
                theta = arm_base + spin_sign * winding_rad * (rn ** 0.85)
                u_disc = math.cos(theta) * r_ang
                v_disc = math.sin(theta) * r_ang * tilt_cos
                p = spherical_exp_map(c_dir, c_tan, c_bin, u_disc, v_disc)
                pts.append(p)
                tips.append(rn)
                us.append(rn * 2.0 - 1.0)
                radii.append(max(0.25, 1.0 - 0.45 * rn))
            arm_polylines.append({
                'pts': pts, 'radii': radii, 'tips': tips, 'us': us, 'is_branch': False
            })

        segs = polylines_to_band_segments(arm_polylines)
        s_weights = [compute_segment_density_weight(seg, props, branch_factor=1.0) for seg in segs]
        all_spine_trees.append((segs, s_weights))

        vortices.append({
            'center': c_dir,
            'tan': c_tan,
            'bin': c_bin,
            'spin_sign': spin_sign,
            'span': span,
            'tile_scale_mult': tile_scale_mult,
            'arms': arms,
            'winding_rad': winding_rad,
            'tilt_cos': tilt_cos,
            'phase0': phase0,
            'noise_off': n_off,
        })

    return vortices, all_spine_trees


def sample_spiral_vortex_point(vortex, slot_idx, slot_total, props):
    c_dir, c_tan, c_bin = vortex['center'], vortex['tan'], vortex['bin']
    span = vortex['span']
    tile_scale_mult = vortex['tile_scale_mult']
    tilt_cos = vortex['tilt_cos']
    u_frac = (slot_idx + random.uniform(0.15, 0.85)) / max(1, slot_total)

    if u_frac < props.spiral_bulge:
        r_hub = abs(random.gauss(0.0, span * 0.16))
        ang = random.uniform(0.0, 2.0 * math.pi)
        u_c = math.cos(ang) * r_hub
        v_c = math.sin(ang) * r_hub * (0.55 + 0.45 * tilt_cos)
        dir_vec = spherical_exp_map(c_dir, c_tan, c_bin, u_c, v_c)
        edge_t = min(1.0, r_hub / max(0.002, span * 0.35))
        grad_coord = -1.0 + 0.5 * edge_t
        whiten = 0.42 * (1.0 - edge_t)
        return dir_vec, grad_coord, edge_t * 0.5, 0.55 * tile_scale_mult, 0.0, whiten

    arm_t = (u_frac - props.spiral_bulge) / max(0.001, 1.0 - props.spiral_bulge)
    arm_idx = slot_idx % vortex['arms']
    rn = (arm_t ** 0.82)
    rn = max(0.02, min(1.0, rn + random.uniform(-0.03, 0.03)))

    end_fade_t = compute_end_fade_progress(rn, props)
    taper = (1.0 - 0.52 * rn) if props.taper_ends else 1.0
    if end_fade_t > 0.0:
        taper *= max(0.10, 1.0 - 0.82 * end_fade_t)

    arm_base = vortex['phase0'] + (2.0 * math.pi * arm_idx / vortex['arms'])
    theta_spine = arm_base + vortex['spin_sign'] * vortex['winding_rad'] * (rn ** 0.85)
    r_spine = span * (rn ** 0.88)

    arm_sigma = props.cluster_spread * 0.22 * span * taper * (0.45 + 0.65 * rn)
    wobble = fbm3(Vector((math.cos(theta_spine), math.sin(theta_spine), rn * 3.0)) + vortex['noise_off'], octaves=2)
    perp_off = random.gauss(0.0, arm_sigma) + wobble * arm_sigma * 0.45

    rad_dir_u, rad_dir_v = math.cos(theta_spine), math.sin(theta_spine)
    tan_dir_u, tan_dir_v = -rad_dir_v, rad_dir_u
    u_disc = rad_dir_u * r_spine + tan_dir_u * perp_off * 0.65 + rad_dir_u * perp_off * 0.45
    v_disc = (rad_dir_v * r_spine + tan_dir_v * perp_off * 0.65 + rad_dir_v * perp_off * 0.45) * tilt_cos

    dir_vec = spherical_exp_map(c_dir, c_tan, c_bin, u_disc, v_disc)
    edge_t = min(1.0, abs(perp_off) / max(0.0005, arm_sigma * 2.1))
    grad_coord = rn * 2.0 - 1.0

    scale_mod = max(0.005, taper * (0.52 + 0.25 * (1.0 - edge_t)) * tile_scale_mult)
    return dir_vec, grad_coord, edge_t, scale_mod, end_fade_t, 0.0


def build_supernova_shell_descriptors(num_shells, props):
    centers = generate_well_spaced_clusters(num_shells, jitter=0.35)
    shells = []
    for s_idx, (c_dir, c_tan) in enumerate(centers):
        c_bin = c_dir.cross(c_tan).normalized()
        s_mult = 1.0 if num_shells == 1 else random.uniform(0.65, 1.25)
        ang_rad = max(0.04, props.shell_angular_size * s_mult)
        stretch = 1.0 + props.region_stretch * 0.65
        shells.append({
            'center': c_dir,
            'tan': c_tan,
            'bin': c_bin,
            'ang_rad': ang_rad,
            'stretch': stretch,
            'noise_off': Vector((s_idx * 23.7, (props.seed % 733) * 0.33, 9.1)),
        })
    return shells


def sample_supernova_shell_point(shell, props):
    c_dir, c_tan, c_bin = shell['center'], shell['tan'], shell['bin']
    ang_rad = shell['ang_rad']
    stretch = shell['stretch']
    hollow = props.shell_hollowness

    phi = random.uniform(0.0, 2.0 * math.pi)
    if props.shell_shredding > 0.0:
        for _ in range(8):
            cand_phi = random.uniform(0.0, 2.0 * math.pi)
            shred_n = 0.5 + 0.5 * fbm3(
                Vector((math.cos(cand_phi) * 2.4, math.sin(cand_phi) * 2.4, 0.0)) + shell['noise_off'],
                octaves=3
            )
            keep_prob = (1.0 - props.shell_shredding * 0.85) + props.shell_shredding * (shred_n ** 1.8)
            if random.random() <= keep_prob:
                phi = cand_phi
                break

    is_ray = (props.shell_rays > 0.0) and (random.random() < props.shell_rays * 0.22)
    if is_ray:
        ray_Angle = round(phi * 9.0 / math.pi) * (math.pi / 9.0) + random.gauss(0.0, 0.03)
        r_frac = random.uniform(0.78, 1.42)
        phi_use = ray_Angle
        scale_mod = random.uniform(0.35, 0.68)
        edge_t = min(1.0, max(0.0, (r_frac - 0.85) / 0.57))
        whiten = 0.25 * (1.0 - edge_t)
    else:
        phi_use = phi
        if random.random() < (0.25 + 0.68 * hollow):
            rim_width = max(0.04, props.cluster_spread * 0.28 * (1.15 - 0.65 * hollow))
            r_frac = 1.0 + random.gauss(0.0, rim_width)
        else:
            r_frac = math.sqrt(random.uniform(0.0, 0.92))

        front_warp = 1.0 + 0.18 * fbm3(
            Vector((math.cos(phi_use) * 3.1, math.sin(phi_use) * 3.1, 1.7)) + shell['noise_off'],
            octaves=3
        )
        r_frac = max(0.01, r_frac * front_warp)
        rim_prox = max(0.0, 1.0 - abs(r_frac - 1.0) / 0.22)
        scale_mod = 0.58 + 0.55 * (1.0 - rim_prox)
        edge_t = min(1.0, abs(r_frac - 1.0) / 0.45) if hollow > 0.5 else min(1.0, r_frac / 1.25)
        whiten = 0.30 * rim_prox * hollow

    u_c = math.cos(phi_use) * stretch * ang_rad * r_frac
    v_c = math.sin(phi_use) * ang_rad * r_frac
    dir_vec = spherical_exp_map(c_dir, c_tan, c_bin, u_c, v_c)

    if props.gradient_mode == 'END_TO_END':
        grad_coord = math.cos(phi_use) * min(1.0, r_frac)
    else:
        grad_coord = max(-1.0, min(1.0, r_frac * 2.0 - 1.0))

    return dir_vec, grad_coord, edge_t, scale_mod, whiten


def build_bipolar_jets_descriptors(num_systems, props):
    centers = generate_well_spaced_clusters(num_systems, jitter=0.35)
    systems = []
    core_trees = []

    for idx, (c_dir, c_tan) in enumerate(centers):
        c_bin = c_dir.cross(c_tan).normalized()
        jet_len = max(0.08, props.bipolar_length * (1.0 if num_systems == 1 else random.uniform(0.75, 1.15)))
        half_cone = math.radians(props.bipolar_angle * 0.5)
        twist = props.bipolar_twist * random.choice([-1.0, 1.0])

        pts = []
        tips = []
        us = []
        radii = []
        steps = 28
        for k in range(-steps, steps + 1):
            s_signed = k / steps
            t_abs = abs(s_signed)
            z_d = s_signed * jet_len
            lat_curve = twist * 0.32 * jet_len * math.sin(s_signed * math.pi)
            p = spherical_exp_map(c_dir, c_tan, c_bin, z_d, lat_curve)
            pts.append(p)
            tips.append(t_abs)
            us.append(s_signed)
            radii.append(0.35 + 0.65 * math.sin(t_abs * math.pi * 0.85))

        segs = build_segments_from_polyline(pts, radii, tips, us, is_branch=False)
        s_weights = [compute_segment_density_weight(seg, props, branch_factor=1.0) for seg in segs]
        core_trees.append((segs, s_weights))

        systems.append({
            'center': c_dir,
            'tan': c_tan,
            'bin': c_bin,
            'jet_len': jet_len,
            'half_cone': half_cone,
            'twist': twist,
            'noise_off': Vector((idx * 17.9, (props.seed % 577) * 0.43, -3.2)),
        })

    return systems, core_trees


def sample_bipolar_jets_point(sys_desc, props):
    c_dir, c_tan, c_bin = sys_desc['center'], sys_desc['tan'], sys_desc['bin']
    jet_len = sys_desc['jet_len']
    half_cone = sys_desc['half_cone']
    twist = sys_desc['twist']

    if props.bipolar_waist_ring and random.random() < 0.18:
        ring_ang = random.uniform(0.0, 2.0 * math.pi)
        waist_rad = jet_len * (0.14 + 0.16 * math.sin(half_cone))
        u_c = random.gauss(0.0, waist_rad * 0.22)
        v_c = math.cos(ring_ang) * waist_rad + random.gauss(0.0, waist_rad * 0.15)
        u_c += math.sin(ring_ang) * waist_rad * 0.28
        dir_vec = spherical_exp_map(c_dir, c_tan, c_bin, u_c, v_c)
        grad_coord = -1.0 if props.gradient_mode == 'EQUATOR_TO_POLE' else 0.0
        return dir_vec, grad_coord, 0.2, 0.58, 0.0, 0.35

    lobe_sign = 1.0 if random.random() < 0.5 else -1.0
    t_lobe = random.uniform(0.02, 1.0) ** 0.85
    end_fade_t = compute_end_fade_progress(t_lobe, props)

    cone_env = math.sin(min(1.0, t_lobe) * math.pi * 0.78) if half_cone > 0.32 else t_lobe
    max_w = jet_len * 0.05 + jet_len * math.tan(min(1.15, half_cone)) * cone_env
    if props.taper_ends and t_lobe > 0.7:
        max_w *= max(0.25, 1.0 - 0.65 * ((t_lobe - 0.7) / 0.3))

    az = random.uniform(0.0, 2.0 * math.pi)
    if props.bipolar_hollow > 0.0 and random.random() < props.bipolar_hollow:
        r_perp = max_w * (0.78 + abs(random.gauss(0.0, 0.18)))
    else:
        r_perp = max_w * math.sqrt(random.uniform(0.0, 1.0))

    s_bend = twist * 0.32 * jet_len * math.sin(lobe_sign * t_lobe * math.pi)
    turb = fbm3(Vector((lobe_sign * t_lobe * 3.0, math.cos(az), math.sin(az))) + sys_desc['noise_off'], octaves=2)
    r_perp *= max(0.35, 1.0 + 0.28 * turb)

    u_c = lobe_sign * t_lobe * jet_len + math.sin(az) * r_perp * 0.22
    v_c = s_bend + math.cos(az) * r_perp

    dir_vec = spherical_exp_map(c_dir, c_tan, c_bin, u_c, v_c)
    edge_t = min(1.0, abs(r_perp - max_w * 0.8) / max(0.01, max_w)) if props.bipolar_hollow > 0.5 else min(1.0, r_perp / max(0.01, max_w * 1.15))

    if props.gradient_mode == 'EQUATOR_TO_POLE':
        grad_coord = t_lobe * 2.0 - 1.0
    else:
        grad_coord = lobe_sign * t_lobe

    whiten = 0.38 * max(0.0, 1.0 - t_lobe * 3.2)
    scale_mod = (0.55 + 0.55 * t_lobe) * (max(0.25, 1.0 - 0.65 * end_fade_t))
    return dir_vec, grad_coord, edge_t, scale_mod, end_fade_t, whiten


def build_cosmic_web_samples(total_count, props):
    num_cells = max(4, props.web_cell_count)
    cell_centers = [c_dir for c_dir, _ in generate_well_spaced_clusters(num_cells, jitter=0.45)]
    cap_center = random_unit_vector()
    cap_tan, _ = orthonormal_tangent_frame(cap_center)
    cos_cov = 1.0 - 2.0 * props.web_coverage

    golden_angle = math.pi * (3.0 - math.sqrt(5.0))
    uni_rot = Euler((
        random.uniform(0.0, 2.0 * math.pi),
        random.uniform(0.0, 2.0 * math.pi),
        random.uniform(0.0, 2.0 * math.pi)
    ), 'XYZ').to_matrix()

    n_cand = max(total_count * 6, 900)
    n_off = Vector(((props.seed % 809) * 0.27, 4.9, -8.3))
    sharpness = props.web_wall_sharpness
    wall_sigma = max(0.018, (1.05 - 0.85 * sharpness) * 0.22 + props.cluster_spread * 0.08)

    candidates = []
    weights = []

    for k in range(n_cand):
        z = cos_cov + (1.0 - cos_cov) * ((k + 0.5) / n_cand)
        r_z = math.sqrt(max(0.0, 1.0 - z * z))
        th = golden_angle * k
        local_v = Vector((math.cos(th) * r_z, math.sin(th) * r_z, z))
        d = (uni_rot @ local_v).normalized() if props.web_coverage >= 0.999 else (
            cap_center * z + rotate_tangent_around_normal(cap_tan, cap_center, th) * r_z
        ).normalized()

        warp_vec = Vector((
            fbm3(d * 2.3 + n_off, octaves=2),
            fbm3(d * 2.3 + n_off + Vector((5.2, 1.3, 0.0)), octaves=2),
            fbm3(d * 2.3 + n_off + Vector((0.0, 7.1, 3.4)), octaves=2),
        )) * 0.14
        d_warped = (d + warp_vec).normalized()

        dots = sorted((d_warped.dot(c) for c in cell_centers), reverse=True)
        ang1 = math.acos(max(-1.0, min(1.0, dots[0])))
        ang2 = math.acos(max(-1.0, min(1.0, dots[1])))
        ang3 = math.acos(max(-1.0, min(1.0, dots[2])))

        wall_dist = ang2 - ang1
        nexus_dist = ang3 - ang1

        if wall_dist > wall_sigma * 2.6:
            continue

        wall_fac = math.exp(-0.5 * ((wall_dist / wall_sigma) ** 2))
        nexus_fac = math.exp(-0.5 * ((nexus_dist / (wall_sigma * 1.65)) ** 2))
        w = wall_fac * (1.0 + props.web_nexus_boost * 3.2 * nexus_fac)

        candidates.append((d, wall_fac, nexus_fac))
        weights.append(w)

    if not candidates:
        candidates = [(random_unit_vector(), 1.0, 0.0)]
        weights = [1.0]

    cum_w, tot_w = build_cumulative_weights(weights)
    results = []
    for i in range(total_count):
        (base_d, wall_fac, nexus_fac), _, _ = sample_stratified_weighted(
            candidates, cum_w, tot_w, i, total_count, jitter=0.85
        )
        jit = random_unit_vector() * (wall_sigma * 0.32)
        dir_vec = (base_d + jit).normalized()
        edge_t = max(0.0, min(1.0, 1.0 - wall_fac))
        whiten = props.web_nexus_boost * 0.45 * nexus_fac
        scale_mod = 0.55 + 0.45 * wall_fac - 0.18 * nexus_fac
        if props.gradient_mode == 'EQUATOR_TO_POLE':
            grad_coord = (1.0 - nexus_fac) * 2.0 - 1.0
        else:
            grad_coord = dir_vec.dot(cap_center)
        results.append((dir_vec, grad_coord, edge_t, scale_mod, whiten))

    return results


def build_curtains_pillars_descriptors(num_groups, props, context=None):
    sun_dir = resolve_scene_sun_direction(context) if props.curtain_align_sun else None
    raw_groups = generate_well_spaced_clusters(num_groups, jitter=0.35)
    groups = []

    for g_idx, (c_dir, c_tan) in enumerate(raw_groups):
        if sun_dir is not None:
            proj = sun_dir - c_dir * sun_dir.dot(c_dir)
            if proj.length > 0.05:
                rad_axis = proj.normalized()
            else:
                rad_axis = c_tan
        else:
            rad_axis = c_tan

        perp_axis = c_dir.cross(rad_axis).normalized()
        span = max(0.08, props.curtain_span * (1.0 if num_groups == 1 else random.uniform(0.75, 1.18)))

        if props.curtain_mode == 'CURTAINS':
            n_ribbons = random.randint(2, 3)
            sub_items = []
            for r_i in range(n_ribbons):
                offset_perp = (r_i - 0.5 * (n_ribbons - 1)) * (props.cluster_spread * 0.42 + 0.08)
                phase = random.uniform(0.0, 2.0 * math.pi)
                freq = random.uniform(1.4, 2.6) * math.pi
                sub_items.append((offset_perp, phase, freq, random.uniform(0.75, 1.15)))
        else:
            n_pillars = random.randint(2, 5)
            sub_items = []
            for p_i in range(n_pillars):
                lat_off = (p_i - 0.5 * (n_pillars - 1)) * (props.cluster_spread * 0.28 + 0.05) + random.uniform(-0.02, 0.02)
                head_shift = random.uniform(-0.18, 0.22) * span
                p_len = span * random.uniform(0.55, 1.08)
                p_width = max(0.015, props.cluster_spread * 0.11 * random.uniform(0.75, 1.25))
                sub_items.append((lat_off, head_shift, p_len, p_width))

        groups.append({
            'center': c_dir,
            'rad_axis': rad_axis,
            'perp_axis': perp_axis,
            'span': span,
            'sub_items': sub_items,
            'noise_off': Vector((g_idx * 14.3, (props.seed % 659) * 0.39, 2.7)),
        })

    return groups


def sample_curtains_pillars_point(group, slot_idx, props):
    c_dir = group['center']
    rad_axis = group['rad_axis']
    perp_axis = group['perp_axis']
    span = group['span']
    subs = group['sub_items']
    sub = subs[slot_idx % len(subs)]

    if props.curtain_mode == 'CURTAINS':
        offset_perp, phase, freq, len_mult = sub
        s_along = random.uniform(-1.0, 1.0)
        tip_prog = abs(s_along)
        end_fade_t = compute_end_fade_progress(tip_prog, props)
        taper = (1.0 - 0.45 * tip_prog) if props.taper_ends else 1.0

        u_lat = s_along * span * 0.65 * len_mult
        wave = props.curtain_wave * 0.16 * span * (
            math.sin(s_along * freq + phase) + 0.45 * fbm3(Vector((s_along * 2.5, offset_perp * 4.0, 0.0)) + group['noise_off'], octaves=2)
        )
        wake_t = random.uniform(0.0, 1.0) ** 1.65
        wake_depth = props.cluster_spread * 0.36 * taper
        v_rad = offset_perp + wave - wake_t * wake_depth

        dir_vec = spherical_exp_map(c_dir, perp_axis, rad_axis, u_lat, v_rad)
        edge_t = min(1.0, wake_t * 0.92)
        whiten = props.curtain_rim_glow * 0.58 * max(0.0, 1.0 - wake_t * 4.2)
        scale_mod = (0.48 + 0.72 * wake_t) * taper
        grad_coord = (1.0 - wake_t * 2.0) if props.gradient_mode == 'EQUATOR_TO_POLE' else s_along
        return dir_vec, grad_coord, edge_t, scale_mod, end_fade_t, whiten

    lat_off, head_shift, p_len, p_width = sub
    t_trunk = random.uniform(0.0, 1.0) ** 0.78
    end_fade_t = compute_end_fade_progress(t_trunk, props)

    w_here = p_width * (0.62 + 0.75 * t_trunk)
    meander = props.curtain_wave * p_width * 1.4 * fbm3(
        Vector((t_trunk * 3.2, lat_off * 8.0, 1.1)) + group['noise_off'], octaves=2
    )
    lat_jitter = random.gauss(0.0, w_here)
    u_lat = lat_off + meander + lat_jitter
    v_rad = head_shift + (0.35 - t_trunk) * p_len + random.gauss(0.0, p_width * 0.35)

    dir_vec = spherical_exp_map(c_dir, perp_axis, rad_axis, u_lat, v_rad)
    edge_t = min(1.0, 0.55 * t_trunk + 0.45 * min(1.0, abs(lat_jitter) / max(0.005, w_here * 1.8)))
    whiten = props.curtain_rim_glow * 0.65 * max(0.0, 1.0 - t_trunk * 3.8)
    scale_mod = (0.42 + 0.72 * t_trunk) * (max(0.25, 1.0 - 0.65 * end_fade_t))
    grad_coord = (t_trunk * 2.0 - 1.0) if props.gradient_mode == 'EQUATOR_TO_POLE' else (1.0 - 2.0 * t_trunk)
    return dir_vec, grad_coord, edge_t, scale_mod, end_fade_t, whiten


def _finalize_nebula_mesh_layers_and_mats(mesh, needed_mat_names):
    num_polys = len(mesh.polygons)
    if num_polys > 0 and len(mesh.loops) == num_polys * 4:
        uv2_mesh_layer = mesh.uv_layers.get(UV2_LAYER_NAME) or mesh.uv_layers.new(name=UV2_LAYER_NAME)
        quad_uv2_flat = [coord for uv in UV2_MASK_PASS_UVS for coord in uv]
        uv2_mesh_layer.data.foreach_set("uv", quad_uv2_flat * num_polys)
    else:
        ensure_nebula_uv2_on_mesh(mesh)

    mesh.materials.clear()
    created_new_mat = False
    for m_name in needed_mat_names:
        b_mat = bpy.data.materials.get(m_name)
        if b_mat is None:
            b_mat = bpy.data.materials.new(name=m_name)
            created_new_mat = True
        mesh.materials.append(b_mat)

    if UV_LAYER_NAME in mesh.uv_layers:
        mesh.uv_layers[UV_LAYER_NAME].active = True
        mesh.uv_layers[UV_LAYER_NAME].active_render = True

    if hasattr(mesh, "color_attributes") and COLOR_ATTR_NAME in mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[COLOR_ATTR_NAME]
        mesh.color_attributes.render_color_index = mesh.color_attributes.find(COLOR_ATTR_NAME)

    _RECOLOR_CACHE.pop(mesh.name, None)
    mesh.update()
    return created_new_mat


def build_nebula_geometry_into_objects(
    context, props, target_obj, collection, custom_band_polylines=None
):
    random.seed(props.seed)

    base_edge_length = get_base_edge_length(props)
    shape = props.nebula_shape
    smaller_ratio = props.size_var_smaller / 100.0
    larger_ratio = props.size_var_larger / 100.0
    half_shell = (props.shell_thickness_pct / 100.0) * 0.5

    num_clusters = max(1, min(props.cluster_count, props.count))
    cluster_trees = []
    core_capable_trees = []
    core_tree_scale_mults = []
    reg_descs, reg_cum, reg_tot = [], [], 0.0
    ring_frame = (Vector((1.0, 0.0, 0.0)), Vector((0.0, 1.0, 0.0)), Vector((0.0, 0.0, 1.0)))
    sphere_samples = []
    vortices = []
    shells = []
    jet_systems = []
    web_samples = []
    curtain_groups = []
    saved_band_polylines = None

    if shape == 'CLUSTERS_BANDS':
        if custom_band_polylines is not None:
            saved_band_polylines = custom_band_polylines
            main_groups = []
            for pl in custom_band_polylines:
                if not pl['is_branch'] or not main_groups:
                    main_groups.append([pl])
                else:
                    main_groups[-1].append(pl)
            for grp in main_groups:
                segs = polylines_to_band_segments(grp)
                if not segs:
                    continue
                ws = [compute_segment_density_weight(seg, props, branch_factor=0.75) for seg in segs]
                cw, tw = build_cumulative_weights(ws)
                cluster_trees.append((segs, cw, tw, ws))
                core_capable_trees.append((segs, ws))
                core_tree_scale_mults.append(1.0)
            num_clusters = max(1, len(cluster_trees))
        else:
            clusters = generate_well_spaced_clusters(num_clusters, jitter=0.35)
            saved_band_polylines = []
            for b_idx, (c_dir, c_tan) in enumerate(clusters):
                pls = generate_procedural_band_polylines(c_dir, c_tan, props, band_idx=b_idx)
                saved_band_polylines.extend(pls)
                segs = polylines_to_band_segments(pls)
                ws = [compute_segment_density_weight(seg, props, branch_factor=0.75) for seg in segs]
                cw, tw = build_cumulative_weights(ws)
                cluster_trees.append((segs, cw, tw, ws))
                core_capable_trees.append((segs, ws))
                core_tree_scale_mults.append(1.0)

    elif shape == 'LARGE_REGIONS':
        reg_descs, reg_cum, reg_tot = build_large_regions_descriptors(num_clusters, props)

    elif shape == 'GALACTIC_RING':
        ring_frame = build_galactic_ring_frame(props)

    elif shape == 'UNIFORM_SPHERE':
        uni_rot = Euler((
            random.uniform(0.0, 2.0 * math.pi),
            random.uniform(0.0, 2.0 * math.pi),
            random.uniform(0.0, 2.0 * math.pi)
        ), 'XYZ').to_matrix()
        sphere_grad_axis = uni_rot @ Vector((1.0, 0.0, 0.0))
        sphere_samples = build_uniform_sphere_samples(props.count, uni_rot, sphere_grad_axis, props)

    elif shape == 'SPIRAL_VORTEX':
        vortices, core_capable_trees = build_spiral_vortex_descriptors(num_clusters, props)
        core_tree_scale_mults = [v['tile_scale_mult'] for v in vortices]

    elif shape == 'SUPERNOVA_SHELL':
        shells = build_supernova_shell_descriptors(num_clusters, props)

    elif shape == 'BIPOLAR_JETS':
        jet_systems, core_capable_trees = build_bipolar_jets_descriptors(num_clusters, props)
        core_tree_scale_mults = [1.0 for _ in jet_systems]

    elif shape == 'COSMIC_WEB':
        web_samples = build_cosmic_web_samples(props.count, props)

    elif shape == 'CURTAINS_PILLARS':
        curtain_groups = build_curtains_pillars_descriptors(num_clusters, props, context=context)

    bm = bmesh.new()
    bm.loops.layers.uv.new(UV_LAYER_NAME)
    bm.loops.layers.color.new(COLOR_ATTR_NAME)
    uv_layer = bm.loops.layers.uv[UV_LAYER_NAME]
    color_layer = bm.loops.layers.color[COLOR_ATTR_NAME]

    base_coords = (
        Vector((-0.5, -0.5, 0.0)),
        Vector(( 0.5, -0.5, 0.0)),
        Vector(( 0.5,  0.5, 0.0)),
        Vector((-0.5,  0.5, 0.0)),
    )

    knot_anchors = []

    for i in range(props.count):
        taper_scale = 1.0
        grad_coord = 0.0
        end_fade_t = 0.0
        edge_t = 0.0
        extra_whiten = 0.0
        knot_scale = 1.0

        if shape == 'UNIFORM_SPHERE':
            dir_vec, grad_coord, edge_t, taper_scale = sphere_samples[i]

        elif shape == 'GALACTIC_RING':
            dir_vec, grad_coord, edge_t, taper_scale, end_fade_t, extra_whiten = sample_galactic_ring_point(
                i, props.count, ring_frame, props
            )

        elif shape == 'LARGE_REGIONS':
            desc, _, _ = sample_stratified_weighted(reg_descs, reg_cum, reg_tot, i, props.count)
            dir_vec, grad_coord, edge_t, taper_scale = sample_large_region_point(desc, props)

        elif shape == 'SPIRAL_VORTEX':
            v_idx = i % len(vortices)
            v_total = props.count // len(vortices) + (1 if v_idx < (props.count % len(vortices)) else 0)
            v_slot = i // len(vortices)
            v_desc = vortices[v_idx]
            knot_scale = v_desc['tile_scale_mult']
            dir_vec, grad_coord, edge_t, taper_scale, end_fade_t, extra_whiten = sample_spiral_vortex_point(
                v_desc, v_slot, v_total, props
            )

        elif shape == 'SUPERNOVA_SHELL':
            shell = shells[i % len(shells)]
            dir_vec, grad_coord, edge_t, taper_scale, extra_whiten = sample_supernova_shell_point(shell, props)

        elif shape == 'BIPOLAR_JETS':
            sys_d = jet_systems[i % len(jet_systems)]
            dir_vec, grad_coord, edge_t, taper_scale, end_fade_t, extra_whiten = sample_bipolar_jets_point(
                sys_d, props
            )

        elif shape == 'COSMIC_WEB':
            dir_vec, grad_coord, edge_t, taper_scale, extra_whiten = web_samples[i]

        elif shape == 'CURTAINS_PILLARS':
            grp = curtain_groups[i % len(curtain_groups)]
            dir_vec, grad_coord, edge_t, taper_scale, end_fade_t, extra_whiten = sample_curtains_pillars_point(
                grp, i // len(curtain_groups), props
            )

        else:
            if not cluster_trees:
                dir_vec = random_unit_vector()
            else:
                b_idx = i % len(cluster_trees)
                b_total = props.count // len(cluster_trees) + (1 if b_idx < (props.count % len(cluster_trees)) else 0)
                b_slot = i // len(cluster_trees)
                segs, cw, tw, _ = cluster_trees[b_idx]
                (
                    seg_pos, seg_binorm, grad_coord,
                    branch_width_mult, taper_mult, taper_scale,
                    spine_u, seg_is_branch, end_fade_t,
                ) = sample_band_segment_frame(
                    segs, cw, tw, props, is_core=False, stratified_slot=(b_slot, b_total)
                )
                raw_gauss = random.gauss(0.0, 1.0)
                edge_t = min(1.0, abs(raw_gauss) / 2.2)
                spread_scale = props.cluster_spread * 0.16 * branch_width_mult * taper_mult
                u_raw = raw_gauss * spread_scale

                if not seg_is_branch:
                    u_angle, rift_dim = apply_dark_rift_offset(
                        u_raw, max(0.01, spread_scale * 2.2), spine_u, b_idx * 23.1, props
                    )
                    if rift_dim > 0.0:
                        end_fade_t = min(1.0, max(end_fade_t, rift_dim))
                else:
                    u_angle = u_raw

                dir_vec = (seg_pos * math.cos(u_angle) + seg_binorm * math.sin(u_angle)).normalized()

        micro_step = ((i / max(1, props.count)) - 0.5) * 0.0004
        radial_factor = 1.0 + random.uniform(-half_shell, half_shell) + micro_step
        pos = dir_vec * (props.radius * max(0.05, radial_factor))

        size_mult = sample_tile_size_mult(smaller_ratio, larger_ratio, edge_t)
        edge_len = base_edge_length * max(0.002, size_mult * taper_scale)

        emit_nebula_plane(
            bm, uv_layer, color_layer, base_coords,
            dir_vec, pos, edge_len, grad_coord, props,
            is_core=False, layer_t=0.0, end_fade_t=end_fade_t,
            edge_t=edge_t, extra_whiten=extra_whiten
        )

        if edge_t < 0.52 and end_fade_t < 0.55:
            knot_anchors.append((dir_vec, grad_coord, knot_scale))

    supports_spine_core = shape in ('CLUSTERS_BANDS', 'SPIRAL_VORTEX', 'BIPOLAR_JETS') and bool(core_capable_trees)
    if props.use_bright_core and props.bright_core_count > 0 and (supports_spine_core or shape == 'LARGE_REGIONS'):
        num_layers = max(1, props.bright_core_layers)
        layer_counts = allocate_core_layer_counts(props.bright_core_count, num_layers)
        outer_w = max(0.005, props.bright_core_outer_width / 100.0)
        inner_w = max(0.002, props.bright_core_inner_width / 100.0)
        outer_s = max(0.02, props.bright_core_outer_scale / 100.0)
        inner_s = max(0.02, props.bright_core_inner_scale / 100.0)
        core_smaller_ratio = props.bright_core_size_smaller / 100.0
        core_larger_ratio = props.bright_core_size_larger / 100.0
        has_core_size_var = (core_smaller_ratio > 0.0 or core_larger_ratio > 0.0)
        noise_freq = max(0.25, props.bright_core_noise_scale)
        seed_base = (props.seed % 997) * 1.37
        total_core = props.bright_core_count
        core_idx = 0

        if shape == 'LARGE_REGIONS':
            for layer_idx, l_count in enumerate(layer_counts):
                layer_t = 1.0 if num_layers == 1 else (layer_idx / (num_layers - 1))
                layer_scale = outer_s * ((inner_s / outer_s) ** layer_t)
                layer_shell = half_shell * (1.0 - 0.5 * layer_t)
                for slot_i in range(l_count):
                    desc, _, _ = sample_stratified_weighted(reg_descs, reg_cum, reg_tot, slot_i, l_count)
                    dir_vec, grad_coord, _, s_mod = sample_large_region_point(
                        desc, props, is_core=True, layer_t=layer_t
                    )
                    micro_step = 0.00022 + ((core_idx + 1) / max(1, total_core)) * 0.00028
                    radial_factor = 1.0 + random.uniform(-layer_shell, layer_shell) + micro_step
                    pos = dir_vec * (props.radius * max(0.05, radial_factor))
                    edge_len = base_edge_length * max(0.01, layer_scale * s_mod * random.uniform(0.86, 1.14))
                    emit_nebula_plane(
                        bm, uv_layer, color_layer, base_coords,
                        dir_vec, pos, edge_len, grad_coord, props,
                        is_core=True, layer_t=layer_t, end_fade_t=0.0
                    )
                    if layer_t > 0.5:
                        knot_anchors.append((dir_vec, grad_coord, 1.0))
                    core_idx += 1
        else:
            prepared_core_trees = []
            for idx_ct, (segs, _) in enumerate(core_capable_trees):
                if props.bright_core_include_branches:
                    c_segs = segs
                    c_ws = [compute_segment_density_weight(seg, props, branch_factor=0.45) for seg in c_segs]
                else:
                    c_segs = [seg for seg in segs if not seg[8]] or segs
                    c_ws = [compute_segment_density_weight(seg, props, branch_factor=1.0) for seg in c_segs]
                cw, tw = build_cumulative_weights(c_ws)
                t_scale = core_tree_scale_mults[idx_ct] if idx_ct < len(core_tree_scale_mults) else 1.0
                prepared_core_trees.append((c_segs, cw, tw, t_scale))

            n_ctrees = len(prepared_core_trees)
            for layer_idx, l_count in enumerate(layer_counts):
                layer_t = 1.0 if num_layers == 1 else (layer_idx / (num_layers - 1))
                width_frac = outer_w * ((inner_w / outer_w) ** layer_t)
                layer_scale = outer_s * ((inner_s / outer_s) ** layer_t)
                layer_shell = half_shell * (1.0 - 0.5 * layer_t)

                per_band_totals = [l_count // n_ctrees + (1 if b < (l_count % n_ctrees) else 0) for b in range(n_ctrees)]
                for band_idx, band_total in enumerate(per_band_totals):
                    c_segs, cw, tw, tree_scale = prepared_core_trees[band_idx]
                    for slot_idx in range(band_total):
                        (
                            seg_pos, seg_binorm, grad_coord,
                            branch_width_mult, taper_mult, taper_scale,
                            spine_u, seg_is_branch, core_end_fade_t,
                        ) = sample_band_segment_frame(
                            c_segs, cw, tw, props, is_core=True,
                            stratified_slot=(slot_idx, band_total)
                        )

                        band_seed = seed_base + band_idx * 19.73 + (41.3 if seg_is_branch else 0.0)

                        if has_core_size_var:
                            w1 = noise.noise(Vector((spine_u * noise_freq * 0.85, band_seed + 113.5, 2.3)))
                            w2 = noise.noise(Vector((spine_u * noise_freq * 1.95, band_seed + 119.2, 4.1))) * 0.4
                            region_wave = max(-1.0, min(1.0, ((w1 + w2) / 1.4) * 1.45))
                            local_jit = random.uniform(-1.0, 1.0)
                            var_t = max(-1.0, min(1.0, region_wave * 0.78 + local_jit * 0.22))
                            region_mult = (1.0 + var_t * core_smaller_ratio) if var_t < 0.0 else (1.0 + var_t * core_larger_ratio)
                        else:
                            region_mult = 1.0

                        center_u_offset = 0.0
                        if props.bright_core_noise > 0.0:
                            n1 = noise.noise(Vector((spine_u * noise_freq, band_seed, 0.25)))
                            n2 = noise.noise(Vector((spine_u * noise_freq * 2.15, band_seed + 7.1, 1.8))) * 0.45
                            disp = max(-1.0, min(1.0, ((n1 + n2) / 1.45) * 1.4))
                            center_u_offset = (
                                disp * props.cluster_spread * 0.24
                                * props.bright_core_noise * branch_width_mult * taper_mult
                                * (0.75 + 0.25 * layer_t) * tree_scale
                            )

                        max_u_angle = props.cluster_spread * 0.32 * width_frac * region_mult * branch_width_mult * taper_mult * tree_scale
                        u_angle = center_u_offset + random.triangular(-1.0, 1.0, 0.0) * max_u_angle
                        dir_vec = (seg_pos * math.cos(u_angle) + seg_binorm * math.sin(u_angle)).normalized()

                        micro_step = 0.00022 + ((core_idx + 1) / max(1, total_core)) * 0.00028
                        radial_factor = 1.0 + random.uniform(-layer_shell, layer_shell) + micro_step
                        pos = dir_vec * (props.radius * max(0.05, radial_factor))

                        size_jitter = random.uniform(0.88, 1.12)
                        edge_len = base_edge_length * max(0.002, layer_scale * region_mult * size_jitter * taper_scale * tree_scale)

                        emit_nebula_plane(
                            bm, uv_layer, color_layer, base_coords,
                            dir_vec, pos, edge_len, grad_coord, props,
                            is_core=True, layer_t=layer_t, end_fade_t=core_end_fade_t
                        )
                        if layer_t >= 0.5 and core_end_fade_t < 0.6:
                            knot_anchors.append((dir_vec, grad_coord, tree_scale))
                        core_idx += 1

    if props.use_star_knots and props.star_knot_count > 0:
        default_kscale = (max(0.008, min(3.0, (props.spiral_span * (props.spiral_scale_pct / 100.0)) / 0.80))
                          if (shape == 'SPIRAL_VORTEX' and props.spiral_scale_tiles) else 1.0)
        knot_pool = knot_anchors if knot_anchors else [(random_unit_vector(), 0.0, default_kscale)]
        knot_base_size = base_edge_length * (props.star_knot_size_pct / 100.0)
        for k_i in range(props.star_knot_count):
            anchor_dir, anchor_grad, anchor_kscale = knot_pool[(k_i * 7 + random.randint(0, len(knot_pool) - 1)) % len(knot_pool)]
            dir_vec = (anchor_dir + random_unit_vector() * (props.cluster_spread * 0.045 * anchor_kscale)).normalized()
            micro_step = 0.00055 + (k_i / max(1, props.star_knot_count)) * 0.00020
            radial_factor = 1.0 + random.uniform(-half_shell * 0.35, half_shell * 0.35) + micro_step
            pos = dir_vec * (props.radius * max(0.05, radial_factor))
            edge_len = max(1.0, knot_base_size * anchor_kscale * random.uniform(0.55, 1.45))
            emit_star_knot_plane(
                bm, uv_layer, color_layer, base_coords,
                dir_vec, pos, edge_len, anchor_grad, props
            )

    mesh = target_obj.data
    bm.to_mesh(mesh)
    bm.free()

    created_new_mat = _finalize_nebula_mesh_layers_and_mats(mesh, get_needed_staratlas_materials(props))
    target_obj.color = (*props.base_color, 1.0)
    target_obj["x4cb_nebula"] = True

    return created_new_mat, saved_band_polylines


def trigger_x4_shader_auto_build_if_needed(context, check_objs, force_new=False):
    needs_build = force_new
    if not needs_build:
        for o in check_objs:
            if o and o.type == 'MESH' and o.data:
                if any((m is not None and not m.get("x4_shader")) for m in o.data.materials):
                    needs_build = True
                    break
    if needs_build:
        try:
            from . import x4_star_tools
            root_p = x4_star_tools._resolve_root_path(context)
            if root_p and hasattr(bpy.ops.import_scene, "x4_material_import"):
                bpy.ops.import_scene.x4_material_import(
                    root_path=root_p,
                    create_shader_mats=True,
                    unpack_gz_textures=True,
                    keep_unpacked_textures=False,
                )
        except Exception:
            pass


def _evaluate_clamped_bspline(ctrl_pts, ctrl_radii, order, num_samples):
    n = len(ctrl_pts)
    if n == 0:
        return [], []
    if n == 1 or num_samples <= 1:
        return [ctrl_pts[0].copy()], [ctrl_radii[0]]

    k = max(2, min(int(order), n))
    p = k - 1
    n_internal = n - k
    knots = [0.0] * k + [j / (n_internal + 1) for j in range(1, n_internal + 1)] + [1.0] * k

    out_pts = []
    out_rads = []
    for s in range(num_samples):
        u = s / (num_samples - 1)
        if u <= 0.0:
            out_pts.append(ctrl_pts[0].copy())
            out_rads.append(ctrl_radii[0])
            continue
        if u >= 1.0:
            out_pts.append(ctrl_pts[-1].copy())
            out_rads.append(ctrl_radii[-1])
            continue

        span = p
        for idx in range(p, n):
            if knots[idx] <= u < knots[idx + 1]:
                span = idx
                break
        else:
            span = n - 1

        d_pts = [ctrl_pts[span - p + j].copy() for j in range(k)]
        d_rad = [float(ctrl_radii[span - p + j]) for j in range(k)]

        for r in range(1, k):
            for j in range(p, r - 1, -1):
                i_knot = span - p + j
                denom = knots[i_knot + k - r] - knots[i_knot]
                alpha = ((u - knots[i_knot]) / denom) if denom > 1e-9 else 0.0
                d_pts[j] = d_pts[j - 1] * (1.0 - alpha) + d_pts[j] * alpha
                d_rad[j] = d_rad[j - 1] * (1.0 - alpha) + d_rad[j] * alpha

        out_pts.append(d_pts[p])
        out_rads.append(d_rad[p])

    return out_pts, out_rads


def _downsample_polyline_to_cage(pl, num_ctrl):
    pts = pl['pts']
    rads = pl['radii']
    n = len(pts)
    if n <= num_ctrl:
        return [ [float(v.x), float(v.y), float(v.z)] for v in pts ], [float(r) for r in rads]

    cage_pts = []
    cage_rads = []
    for k in range(num_ctrl):
        f = (k / max(1, num_ctrl - 1)) * (n - 1)
        i0 = min(n - 1, int(math.floor(f)))
        i1 = min(n - 1, i0 + 1)
        lt = f - i0
        v = slerp_unit(pts[i0], pts[i1], lt)
        r = rads[i0] + (rads[i1] - rads[i0]) * lt
        cage_pts.append([float(v.x), float(v.y), float(v.z)])
        cage_rads.append(float(r))
    return cage_pts, cage_rads


def serialize_band_polylines_to_json(polylines):
    if not polylines:
        return ""
    cage_list = []
    for pl in polylines:
        is_b = bool(pl.get('is_branch', False))
        n_ctrl = 5 if is_b else 9
        c_pts, c_rads = _downsample_polyline_to_cage(pl, n_ctrl)
        us = pl.get('us', [-1.0, 1.0])
        cage_list.append({
            'pts': c_pts,
            'radii': c_rads,
            'is_branch': is_b,
            'u0': float(us[0]) if us else (-1.0 if not is_b else 0.0),
            'u1': float(us[-1]) if us else (1.0 if not is_b else 0.5),
        })
    try:
        return json.dumps(cage_list)
    except Exception:
        return ""


def deserialize_band_cage_json(raw_json):
    if not raw_json or not isinstance(raw_json, str):
        return None
    try:
        data = json.loads(raw_json)
        if not isinstance(data, list) or not data:
            return None
        valid = []
        for item in data:
            pts = item.get('pts')
            if not pts or len(pts) < 2:
                continue
            rads = item.get('radii') or [1.0] * len(pts)
            if len(rads) < len(pts):
                rads = list(rads) + [1.0] * (len(pts) - len(rads))
            valid.append({
                'pts': pts,
                'radii': rads[:len(pts)],
                'is_branch': bool(item.get('is_branch', False)),
                'u0': float(item.get('u0', -1.0)),
                'u1': float(item.get('u1', 1.0)),
            })
        return valid if valid else None
    except Exception:
        return None


def _ensure_spline_preview_collection(scene):
    col = bpy.data.collections.get(SPLINE_COLLECTION_NAME)
    if col is None:
        col = bpy.data.collections.new(SPLINE_COLLECTION_NAME)
    if col.name not in scene.collection.children:
        scene.collection.children.link(col)
    return col


def _cleanup_spline_object_and_collection():
    spline_obj = bpy.data.objects.get(SPLINE_OBJECT_NAME)
    if spline_obj is not None:
        c_data = spline_obj.data if spline_obj.type == 'CURVE' else None
        bpy.data.objects.remove(spline_obj, do_unlink=True)
        if c_data is not None and c_data.users == 0:
            bpy.data.curves.remove(c_data)

    col = bpy.data.collections.get(SPLINE_COLLECTION_NAME)
    if col is not None and len(col.objects) == 0:
        for sc in bpy.data.scenes:
            if col.name in sc.collection.children:
                sc.collection.children.unlink(col)
        bpy.data.collections.remove(col)


def _populate_curve_from_cage_items(curve_data, cage_items, radius, include_branches=True):
    curve_data.splines.clear()
    meta_list = []

    for item in cage_items:
        is_b = bool(item.get('is_branch', False))
        if is_b and not include_branches:
            continue
        pts = item['pts']
        rads = item['radii']
        sp = curve_data.splines.new('NURBS')
        sp.points.add(len(pts) - 1)
        for idx, (co3, rad) in enumerate(zip(pts, rads)):
            v = Vector(co3)
            if v.length > 1e-6:
                v.normalize()
            else:
                v = Vector((0.0, 0.0, 1.0))
            p_world = v * radius
            sp.points[idx].co = (p_world.x, p_world.y, p_world.z, 1.0)
            sp.points[idx].radius = max(0.05, float(rad))
        sp.use_endpoint_u = True
        sp.use_cyclic_u = False
        sp.order_u = min(4, len(pts))
        sp.resolution_u = 16
        sp.use_smooth = (not is_b)
        meta_list.append({
            'is_branch': is_b,
            'u0': float(item.get('u0', -1.0 if not is_b else 0.0)),
            'u1': float(item.get('u1', 1.0 if not is_b else 0.5)),
        })

    return meta_list


def _capture_spline_snapshot(spline_obj):
    if spline_obj is None or spline_obj.type != 'CURVE' or spline_obj.data is None:
        return None
    mw = tuple(round(float(x), 4) for row in spline_obj.matrix_world for x in row)
    sp_snaps = []
    for sp in spline_obj.data.splines:
        if sp.type == 'BEZIER':
            pts = tuple(
                (
                    round(bp.co.x, 1), round(bp.co.y, 1), round(bp.co.z, 1),
                    round(bp.handle_left.x, 1), round(bp.handle_left.y, 1), round(bp.handle_left.z, 1),
                    round(bp.handle_right.x, 1), round(bp.handle_right.y, 1), round(bp.handle_right.z, 1),
                    round(bp.radius, 3),
                )
                for bp in sp.bezier_points
            )
        else:
            pts = tuple(
                (round(p.co.x, 1), round(p.co.y, 1), round(p.co.z, 1), round(p.radius, 3))
                for p in sp.points
            )
        sp_snaps.append((sp.type, bool(sp.use_smooth), int(sp.order_u), pts))
    return (mw, tuple(sp_snaps))


def _extract_polylines_and_cage_from_spline_obj(spline_obj, props):
    if spline_obj is None or spline_obj.type != 'CURVE' or not spline_obj.data:
        return [], []

    mw = spline_obj.matrix_world
    raw_meta = spline_obj.get("x4cb_branch_meta", "")
    try:
        meta_list = json.loads(raw_meta) if raw_meta else []
    except Exception:
        meta_list = []

    polylines = []
    cage_items = []
    has_branch_splines = any(not sp.use_smooth for sp in spline_obj.data.splines)

    rng = random.Random(props.seed + 7919)

    for s_idx, sp in enumerate(spline_obj.data.splines):
        meta = meta_list[s_idx] if s_idx < len(meta_list) else {}
        is_b = not bool(sp.use_smooth)
        u0 = float(meta.get('u0', 0.0 if is_b else -1.0))
        u1 = float(meta.get('u1', 0.55 if is_b else 1.0))

        if sp.type == 'BEZIER':
            bpts = sp.bezier_points
            if len(bpts) < 2:
                continue
            eval_pts = []
            eval_rads = []
            seg_res = 12
            for k in range(len(bpts) - 1):
                k0 = mw @ bpts[k].co
                h0 = mw @ bpts[k].handle_right
                h1 = mw @ bpts[k + 1].handle_left
                k1 = mw @ bpts[k + 1].co
                seg_p = interpolate_bezier(k0, h0, h1, k1, seg_res)
                r0, r1 = float(bpts[k].radius), float(bpts[k + 1].radius)
                start_j = 0 if k == 0 else 1
                for j in range(start_j, len(seg_p)):
                    lt = j / max(1, len(seg_p) - 1)
                    eval_pts.append(seg_p[j])
                    eval_rads.append(max(0.05, r0 + (r1 - r0) * lt))
            cage_dirs = [
                list((mw @ bp.co).normalized()) if (mw @ bp.co).length > 1e-6 else [0.0, 0.0, 1.0]
                for bp in bpts
            ]
            cage_rads = [max(0.05, float(bp.radius)) for bp in bpts]
        else:
            pts = sp.points
            if len(pts) < 2:
                continue
            ctrl_w = [mw @ Vector(p.co[:3]) for p in pts]
            ctrl_r = [max(0.05, float(p.radius)) for p in pts]
            n_samples = 22 if is_b else 42
            if sp.type == 'NURBS' and len(ctrl_w) >= 3:
                eval_pts, eval_rads = _evaluate_clamped_bspline(ctrl_w, ctrl_r, sp.order_u, n_samples)
            else:
                eval_pts, eval_rads = _evaluate_clamped_bspline(ctrl_w, ctrl_r, 2, n_samples)
            cage_dirs = [
                list(v.normalized()) if v.length > 1e-6 else [0.0, 0.0, 1.0]
                for v in ctrl_w
            ]
            cage_rads = ctrl_r

        unit_pts = [
            v.normalized() if v.length > 1e-6 else Vector((0.0, 0.0, 1.0))
            for v in eval_pts
        ]
        n_u = len(unit_pts)
        if n_u < 2:
            continue

        if is_b:
            tips = [i / max(1, n_u - 1) for i in range(n_u)]
            us = [u0 + (u1 - u0) * t for t in tips]
        else:
            us = [-1.0 + 2.0 * (i / max(1, n_u - 1)) for i in range(n_u)]
            tips = [abs(u) for u in us]

        pl_dict = {
            'pts': unit_pts,
            'radii': eval_rads,
            'tips': tips,
            'us': us,
            'is_branch': is_b,
        }
        polylines.append(pl_dict)
        cage_items.append({
            'pts': cage_dirs,
            'radii': cage_rads,
            'is_branch': is_b,
            'u0': u0,
            'u1': u1,
        })

        if (not is_b) and (not has_branch_splines) and (not props.spline_include_branches) and props.branch_count > 0:
            tans = _compute_smooth_chain_tangents(unit_pts)
            margin = max(1, n_u // 8)
            cand_i = list(range(margin, max(margin + 1, n_u - margin)))
            tot_arc = sum(
                math.acos(max(-1.0, min(1.0, unit_pts[k].dot(unit_pts[k + 1]))))
                for k in range(n_u - 1)
            )
            for b in range(props.branch_count):
                if not cand_i:
                    break
                sp_i = rng.choice(cand_i)
                sp_pos = unit_pts[sp_i]
                sp_tan = tans[sp_i]
                sp_u = us[sp_i]
                sp_rad = eval_rads[sp_i]
                side = 1.0 if (b % 2 == 0) else -1.0
                if rng.random() < 0.25:
                    side = -side
                fork_ang = side * rng.uniform(0.52, 1.18)
                base_t = sp_tan if sp_u >= 0.0 else -sp_tan
                b_tan = rotate_tangent_around_normal(base_t, sp_pos, fork_ang)
                b_arc = max(0.02, tot_arc * props.branch_length * rng.uniform(0.65, 1.10))
                b_steps = max(10, min(28, int(round(b_arc * 20.0))))
                saved_state = random.getstate()
                random.seed(props.seed + s_idx * 131 + b * 37)
                b_pts = _trace_half_filament_points(
                    sp_pos, b_tan, b_arc, b_steps,
                    props.band_curvature * 1.15, props.band_kink * 1.05,
                    s_idx * 9.1 + b * 4.7
                )
                random.setstate(saved_state)
                nb = len(b_pts)
                b_tips = [k / max(1, nb - 1) for k in range(nb)]
                u_dir = 1.0 if sp_u >= 0.0 else -1.0
                b_u_end = max(-1.0, min(1.0, sp_u + u_dir * props.branch_length * 0.45))
                b_us = [sp_u + (b_u_end - sp_u) * t for t in b_tips]
                polylines.append({
                    'pts': b_pts,
                    'radii': [sp_rad] * nb,
                    'tips': b_tips,
                    'us': b_us,
                    'is_branch': True,
                })

    return polylines, cage_items


def _get_spline_target_nebula(scene):
    if scene is None:
        return None
    t_name = scene.get("x4cb_spline_target", "")
    if t_name:
        obj = scene.objects.get(t_name)
        if obj is not None and obj.type == 'MESH' and obj.get("x4cb_nebula"):
            return obj
    return None


def _find_or_create_nebula_for_spline(context, props):
    scene = context.scene
    act = context.active_object
    if act is not None and act.type == 'MESH' and act.get("x4cb_nebula"):
        return act, False

    tracked = _get_spline_target_nebula(scene)
    if tracked is not None:
        return tracked, False

    existing = [
        o for o in scene.objects
        if o.type == 'MESH' and o.get("x4cb_nebula")
    ]
    if existing:
        return existing[-1], False

    col = get_active_target_collection(context)
    obj_name = get_next_nebula_name()
    mesh = bpy.data.meshes.new(f"{obj_name}_mesh")
    obj = bpy.data.objects.new(obj_name, mesh)
    obj["x4cb_nebula"] = True
    col.objects.link(obj)
    return obj, True


def _get_object_parent_collection(obj, fallback_scene):
    if obj and obj.users_collection:
        for c in obj.users_collection:
            if c.name != SPLINE_COLLECTION_NAME:
                return c
    return fallback_scene.collection


def _sync_nebula_from_spline_now(scene, context=None):
    global _LAST_SPLINE_SNAPSHOT
    if scene is None or not hasattr(scene, "x4cb_props"):
        return
    props = scene.x4cb_props
    spline_obj = bpy.data.objects.get(SPLINE_OBJECT_NAME)
    target_obj = _get_spline_target_nebula(scene)

    if (
        spline_obj is None
        or target_obj is None
        or target_obj.mode == 'EDIT'
        or bool(getattr(target_obj.data, "is_editmode", False))
    ):
        return

    polylines, cage_items = _extract_polylines_and_cage_from_spline_obj(spline_obj, props)
    if not polylines:
        return

    ctx = context or bpy.context
    col = _get_object_parent_collection(target_obj, scene)
    created_mat, _ = build_nebula_geometry_into_objects(
        ctx, props, target_obj, col, custom_band_polylines=polylines
    )
    if cage_items:
        try:
            target_obj["x4cb_band_splines_json"] = json.dumps(cage_items)
        except Exception:
            pass

    if created_mat:
        trigger_x4_shader_auto_build_if_needed(ctx, [target_obj], force_new=True)

    _LAST_SPLINE_SNAPSHOT = _capture_spline_snapshot(spline_obj)


def _deferred_spline_sync_timer():
    global _SPLINE_SYNC_PENDING, _SPLINE_GUARD
    _SPLINE_SYNC_PENDING = False
    ctx = bpy.context
    scene = getattr(ctx, "scene", None)
    if scene is None or not hasattr(scene, "x4cb_props"):
        return None
    props = scene.x4cb_props
    if not props.spline_mode:
        return None

    spline_obj = bpy.data.objects.get(SPLINE_OBJECT_NAME)
    target_obj = _get_spline_target_nebula(scene)
    if spline_obj is None or target_obj is None:
        _SPLINE_GUARD = True
        try:
            props.spline_mode = False
        finally:
            _SPLINE_GUARD = False
        _cleanup_spline_object_and_collection()
        return None

    _sync_nebula_from_spline_now(scene, context=ctx)
    return None


def _schedule_spline_sync():
    global _SPLINE_SYNC_PENDING
    if _SPLINE_SYNC_PENDING:
        return
    _SPLINE_SYNC_PENDING = True
    bpy.app.timers.register(_deferred_spline_sync_timer, first_interval=0.04)


def _rebuild_spline_curve_from_procedural(context):
    scene = context.scene
    props = scene.x4cb_props
    spline_obj = bpy.data.objects.get(SPLINE_OBJECT_NAME)
    if spline_obj is None or spline_obj.type != 'CURVE':
        return

    was_edit = (context.mode == 'EDIT_CURVE')
    if was_edit and bpy.ops.object.mode_set.poll():
        bpy.ops.object.mode_set(mode='OBJECT')

    random.seed(props.seed)
    num_c = max(1, min(props.cluster_count, props.count))
    clusters = generate_well_spaced_clusters(num_c, jitter=0.35)
    all_pls = []
    for b_idx, (c_dir, c_tan) in enumerate(clusters):
        all_pls.extend(generate_procedural_band_polylines(c_dir, c_tan, props, band_idx=b_idx))

    raw_json = serialize_band_polylines_to_json(all_pls)
    cage_items = deserialize_band_cage_json(raw_json) or []
    meta = _populate_curve_from_cage_items(
        spline_obj.data, cage_items, props.radius, include_branches=props.spline_include_branches
    )
    spline_obj["x4cb_branch_meta"] = json.dumps(meta)

    if was_edit and bpy.ops.object.mode_set.poll():
        bpy.ops.object.mode_set(mode='EDIT')


def _handle_spline_mode_toggle(props, context):
    global _SPLINE_GUARD, _LAST_SPLINE_SNAPSHOT
    scene = context.scene

    if props.spline_mode:
        _SPLINE_GUARD = True
        try:
            if props.nebula_shape != 'CLUSTERS_BANDS':
                props.nebula_shape = 'CLUSTERS_BANDS'
        finally:
            _SPLINE_GUARD = False

        if context.mode != 'OBJECT' and bpy.ops.object.mode_set.poll():
            bpy.ops.object.mode_set(mode='OBJECT')

        target_obj, is_brand_new = _find_or_create_nebula_for_spline(context, props)
        scene["x4cb_spline_target"] = target_obj.name

        cage_items = deserialize_band_cage_json(target_obj.get("x4cb_band_splines_json", ""))
        if not cage_items:
            random.seed(props.seed)
            num_c = max(1, min(props.cluster_count, props.count))
            clusters = generate_well_spaced_clusters(num_c, jitter=0.35)
            all_pls = []
            for b_idx, (c_dir, c_tan) in enumerate(clusters):
                all_pls.extend(generate_procedural_band_polylines(c_dir, c_tan, props, band_idx=b_idx))
            cage_items = deserialize_band_cage_json(serialize_band_polylines_to_json(all_pls)) or []

        _cleanup_spline_object_and_collection()
        spline_col = _ensure_spline_preview_collection(scene)
        curve_data = bpy.data.curves.new(f"{SPLINE_OBJECT_NAME}_Curve", type='CURVE')
        curve_data.dimensions = '3D'
        curve_data.resolution_u = 16

        meta = _populate_curve_from_cage_items(
            curve_data, cage_items, props.radius, include_branches=props.spline_include_branches
        )

        spline_obj = bpy.data.objects.new(SPLINE_OBJECT_NAME, curve_data)
        spline_obj.show_in_front = True
        spline_obj.color = (0.2, 0.9, 1.0, 1.0)
        spline_obj["x4cb_branch_meta"] = json.dumps(meta)
        try:
            from . import x4_star_tools
            x4_star_tools.apply_egosoft_skipexport(spline_obj)
        except Exception:
            spline_obj["x4_is_preview"] = True
            spline_obj["skipexport"] = True

        spline_col.objects.link(spline_obj)

        _sync_nebula_from_spline_now(scene, context=context)
        if is_brand_new:
            trigger_x4_shader_auto_build_if_needed(context, [target_obj], force_new=False)

        _apply_viewport_settings(context, props)

        if context.view_layer:
            for o in context.view_layer.objects:
                o.select_set(False)
            spline_obj.select_set(True)
            context.view_layer.objects.active = spline_obj
            if bpy.ops.object.mode_set.poll():
                try:
                    bpy.ops.object.mode_set(mode='EDIT')
                except Exception:
                    pass
    else:
        target_obj = _get_spline_target_nebula(scene)
        if context.mode == 'EDIT_CURVE' and bpy.ops.object.mode_set.poll():
            try:
                bpy.ops.object.mode_set(mode='OBJECT')
            except Exception:
                pass

        if bpy.data.objects.get(SPLINE_OBJECT_NAME) is not None and target_obj is not None:
            _sync_nebula_from_spline_now(scene, context=context)

        _cleanup_spline_object_and_collection()
        _LAST_SPLINE_SNAPSHOT = None
        if "x4cb_spline_target" in scene:
            del scene["x4cb_spline_target"]

        if target_obj is not None and context.view_layer and target_obj.name in context.view_layer.objects:
            for o in context.view_layer.objects:
                o.select_set(False)
            target_obj.select_set(True)
            context.view_layer.objects.active = target_obj


@persistent
def _x4cb_depsgraph_handler(scene, depsgraph):
    global _LAST_SPLINE_SNAPSHOT
    if _SPLINE_GUARD or scene is None or not hasattr(scene, "x4cb_props"):
        return
    props = scene.x4cb_props
    if not props.spline_mode:
        return
    spline_obj = bpy.data.objects.get(SPLINE_OBJECT_NAME)
    if spline_obj is None:
        _schedule_spline_sync()
        return
    snap = _capture_spline_snapshot(spline_obj)
    if snap != _LAST_SPLINE_SNAPSHOT:
        _LAST_SPLINE_SNAPSHOT = snap
        _schedule_spline_sync()


@persistent
def _x4cb_undo_redo_handler(scene, *_args):
    global _LAST_SPLINE_SNAPSHOT
    _LAST_SPLINE_SNAPSHOT = None
    if scene is not None and hasattr(scene, "x4cb_props") and scene.x4cb_props.spline_mode:
        _schedule_spline_sync()


def _apply_viewport_settings(context, props):
    base_edge_length = get_base_edge_length(props)
    larger_ratio = props.size_var_larger / 100.0
    max_extent = (props.radius + base_edge_length * (1.0 + larger_ratio)) * 4.0
    if context.screen:
        for area in context.screen.areas:
            if area.type == 'VIEW_3D':
                for space in area.spaces:
                    if space.type == 'VIEW_3D':
                        if space.shading.type == 'SOLID':
                            space.shading.color_type = 'VERTEX'
                        if props.auto_clip and space.clip_end < max_extent:
                            space.clip_end = max_extent
                            space.clip_start = max(0.1, props.radius * 0.0001)


class X4CB_OT_RandomizeSeed(bpy.types.Operator):
    bl_idname = "mesh.x4cb_randomize_seed"
    bl_label = "Randomize Seed"
    bl_description = "Pick a new random seed number"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        sys_rand = random.SystemRandom()
        props = context.scene.x4cb_props
        props.seed = sys_rand.randint(0, 999999)
        if props.spline_mode:
            _rebuild_spline_curve_from_procedural(context)
            _schedule_spline_sync()
        return {'FINISHED'}


class X4CB_OT_EditSplinePoints(bpy.types.Operator):
    bl_idname = "mesh.x4cb_edit_spline_points"
    bl_label = "Select & Edit Spline"
    bl_description = "Selects the active Band Spline curve and switches into Curve Edit Mode"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        spline_obj = bpy.data.objects.get(SPLINE_OBJECT_NAME)
        if spline_obj is None:
            self.report({'WARNING'}, "No active Band Spline found.")
            return {'CANCELLED'}
        if context.mode != 'OBJECT' and bpy.ops.object.mode_set.poll():
            bpy.ops.object.mode_set(mode='OBJECT')
        if context.view_layer:
            for o in context.view_layer.objects:
                o.select_set(False)
            spline_obj.select_set(True)
            context.view_layer.objects.active = spline_obj
            if bpy.ops.object.mode_set.poll():
                bpy.ops.object.mode_set(mode='EDIT')
        return {'FINISHED'}


class X4CB_OT_ResetSpline(bpy.types.Operator):
    bl_idname = "mesh.x4cb_reset_spline"
    bl_label = "Reset Spline from Seed"
    bl_description = "Rebuilds the spline control points from the current procedural Band settings and Seed"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if not context.scene.x4cb_props.spline_mode:
            return {'CANCELLED'}
        _rebuild_spline_curve_from_procedural(context)
        _sync_nebula_from_spline_now(context.scene, context=context)
        return {'FINISHED'}


class X4CB_OT_Generate(bpy.types.Operator):
    bl_idname = "mesh.x4cb_generate_nebula"
    bl_label = "Generate Nebula"
    bl_description = "Creates a new nebula object in the currently active collection"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        global _SPLINE_GUARD
        props = context.scene.x4cb_props

        if props.spline_mode:
            _SPLINE_GUARD = True
            try:
                props.spline_mode = False
            finally:
                _SPLINE_GUARD = False
            _handle_spline_mode_toggle(props, context)

        if context.mode != 'OBJECT' and bpy.ops.object.mode_set.poll():
            bpy.ops.object.mode_set(mode='OBJECT')

        collection = get_active_target_collection(context)
        obj_name = get_next_nebula_name()
        mesh = bpy.data.meshes.new(f"{obj_name}_mesh")
        obj = bpy.data.objects.new(obj_name, mesh)
        collection.objects.link(obj)

        created_new_mat, band_pls = build_nebula_geometry_into_objects(
            context, props, obj, collection
        )
        if band_pls:
            raw_json = serialize_band_polylines_to_json(band_pls)
            if raw_json:
                obj["x4cb_band_splines_json"] = raw_json

        trigger_x4_shader_auto_build_if_needed(
            context, [obj], force_new=created_new_mat
        )

        if context.view_layer:
            for o in context.view_layer.objects:
                o.select_set(False)
            obj.select_set(True)
            context.view_layer.objects.active = obj

        _apply_viewport_settings(context, props)
        return {'FINISHED'}


def _is_staratlas_nebula_object(obj):
    if obj is None or obj.type != 'MESH' or not obj.data:
        return False
    if obj.get("x4_is_preview") or obj.get("skipexport"):
        return False
    if obj.get("x4cb_nebula"):
        return True
    lname = obj.name.lower()
    if lname == "nebula" or lname.startswith("nebula_") or lname.startswith("nebula0"):
        return True
    for slot in obj.material_slots:
        mat = slot.material
        if mat and mat.name.split(".")[0].lower() == "p1" and "staratlas_" in mat.name.lower():
            return True
    return False


def _nebula_mesh_needs_uv2(mesh):
    if mesh is None or not mesh.polygons:
        return False
    if UV2_LAYER_NAME not in mesh.uv_layers:
        return True
    uv2_data = mesh.uv_layers[UV2_LAYER_NAME].data
    if not uv2_data:
        return True
    sample_count = min(len(uv2_data), 64)
    return all(abs(uv2_data[i].uv[0]) < 1e-6 and abs(uv2_data[i].uv[1]) < 1e-6 for i in range(sample_count))


def find_nebulae_missing_uv2(scene=None):
    objs = scene.objects if scene is not None else bpy.data.objects
    missing = []
    for obj in objs:
        if _is_staratlas_nebula_object(obj) and _nebula_mesh_needs_uv2(obj.data):
            missing.append(obj)
    return missing


def ensure_nebula_uv2_on_mesh(mesh):
    if mesh is None or not mesh.polygons:
        return False
    needs_populate = _nebula_mesh_needs_uv2(mesh)
    if UV_LAYER_NAME not in mesh.uv_layers:
        if len(mesh.uv_layers) > 0:
            mesh.uv_layers[0].name = UV_LAYER_NAME
        else:
            mesh.uv_layers.new(name=UV_LAYER_NAME)
        needs_populate = True

    uv1_data = mesh.uv_layers[UV_LAYER_NAME].data
    if UV2_LAYER_NAME not in mesh.uv_layers:
        uv2_layer = mesh.uv_layers.new(name=UV2_LAYER_NAME)
        needs_populate = True
    else:
        uv2_layer = mesh.uv_layers[UV2_LAYER_NAME]

    if not needs_populate:
        return False

    uv2_data = uv2_layer.data
    for poly in mesh.polygons:
        loops = poly.loop_indices
        if not loops:
            continue
        if len(loops) == 4:
            for li, uv_p in zip(loops, UV2_MASK_PASS_UVS):
                uv2_data[li].uv = uv_p
        else:
            u_vals = [float(uv1_data[li].uv[0]) for li in loops]
            v_vals = [float(uv1_data[li].uv[1]) for li in loops]
            u_avg = sum(u_vals) / len(u_vals)
            v_avg = sum(v_vals) / len(v_vals)
            u_cell_min = math.floor(u_avg / UV_CELL_WIDTH) * UV_CELL_WIDTH
            v_cell_min = math.floor(v_avg / UV_CELL_WIDTH) * UV_CELL_WIDTH

            for li, u1, v1 in zip(loops, u_vals, v_vals):
                u2 = max(0.0, min(0.25, (u1 - u_cell_min) * 2.0))
                v2 = max(-0.25, min(0.0, (v1 - v_cell_min) * 2.0 - 0.25))
                uv2_data[li].uv = (u2, v2)

    mesh.uv_layers[UV_LAYER_NAME].active = True
    mesh.uv_layers[UV_LAYER_NAME].active_render = True
    mesh.update()
    return True


def repair_missing_nebula_uv2_in_scene(scene=None):
    seen_meshes = set()
    repaired = 0
    for obj in find_nebulae_missing_uv2(scene):
        if obj.data and obj.data.name not in seen_meshes:
            seen_meshes.add(obj.data.name)
            if ensure_nebula_uv2_on_mesh(obj.data):
                repaired += 1
    return repaired


class X4CB_OT_RepairUV2(bpy.types.Operator):
    bl_idname = "mesh.x4cb_repair_nebula_uv2"
    bl_label = "Repair Missing uv2 on Nebulae"
    bl_description = "Adds the required X4 'uv2' mask pass-through UV channel to existing nebula meshes in the scene"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        repaired = repair_missing_nebula_uv2_in_scene(context.scene)
        if repaired > 0:
            trigger_x4_shader_auto_build_if_needed(context, [], force_new=True)
            self.report({'INFO'}, f"Added 'uv2' channel to {repaired} nebula mesh(es).")
        else:
            self.report({'INFO'}, "All nebula meshes already have 'uv1' and 'uv2'.")
        return {'FINISHED'}


class X4CB_OT_Clear(bpy.types.Operator):
    bl_idname = "mesh.x4cb_clear_nebula"
    bl_label = "Clear All Nebulae"
    bl_description = "Removes all generated nebula and dust objects (and any active helper spline) from the scene"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        global _SPLINE_GUARD, _LAST_SPLINE_SNAPSHOT
        props = context.scene.x4cb_props
        if props.spline_mode:
            _SPLINE_GUARD = True
            try:
                props.spline_mode = False
            finally:
                _SPLINE_GUARD = False
        if context.mode == 'EDIT_CURVE' and bpy.ops.object.mode_set.poll():
            bpy.ops.object.mode_set(mode='OBJECT')
        _cleanup_spline_object_and_collection()
        _LAST_SPLINE_SNAPSHOT = None
        if "x4cb_spline_target" in context.scene:
            del context.scene["x4cb_spline_target"]

        to_remove = [
            obj for obj in list(bpy.data.objects)
            if obj.get("x4cb_nebula") or obj.name == "nebula" or obj.name.startswith("nebula_")
        ]
        for obj in to_remove:
            mesh = obj.data if obj.type == 'MESH' else None
            if mesh is not None:
                _RECOLOR_CACHE.pop(mesh.name, None)
            bpy.data.objects.remove(obj, do_unlink=True)
            if mesh and mesh.users == 0:
                bpy.data.meshes.remove(mesh)
        return {'FINISHED'}


def _get_mesh_color_attr(mesh):
    if mesh is None or not hasattr(mesh, "color_attributes") or not mesh.color_attributes:
        return None
    if COLOR_ATTR_NAME in mesh.color_attributes:
        return mesh.color_attributes[COLOR_ATTR_NAME]
    return mesh.color_attributes.active_color


def get_recolor_target_objects(context):
    if context is None:
        return []
    candidates = []
    seen = set()
    sel = list(getattr(context, "selected_objects", []) or [])
    act = getattr(context, "active_object", None)
    if act is not None and act.select_get():
        sel.insert(0, act)
    elif act is not None and not sel:
        sel.append(act)

    for obj in sel:
        if obj is None or obj.name in seen or obj.type != 'MESH' or obj.data is None:
            continue
        if obj.get("x4_is_preview") or obj.get("skipexport"):
            continue
        if _get_mesh_color_attr(obj.data) is None:
            continue
        seen.add(obj.name)
        candidates.append(obj)

    neb_only = [o for o in candidates if _is_staratlas_nebula_object(o)]
    return neb_only if neb_only else candidates


def _rgb_array_to_hsv(rgb):
    r = rgb[:, 0]
    g = rgb[:, 1]
    b = rgb[:, 2]
    maxc = np.maximum(np.maximum(r, g), b)
    minc = np.minimum(np.minimum(r, g), b)
    delta = maxc - minc

    v = maxc
    s = np.where(maxc > 1e-6, delta / np.maximum(maxc, 1e-6), 0.0)

    h = np.zeros_like(maxc)
    mask = delta > 1e-6
    if np.any(mask):
        idx_r = mask & (r == maxc)
        idx_g = mask & (g == maxc) & ~idx_r
        idx_b = mask & ~idx_r & ~idx_g
        if np.any(idx_r):
            h[idx_r] = ((g[idx_r] - b[idx_r]) / delta[idx_r]) % 6.0
        if np.any(idx_g):
            h[idx_g] = ((b[idx_g] - r[idx_g]) / delta[idx_g]) + 2.0
        if np.any(idx_b):
            h[idx_b] = ((r[idx_b] - g[idx_b]) / delta[idx_b]) + 4.0
        h = (h / 6.0) % 1.0
    return h, s, v


def _hsv_arrays_to_rgb(h, s, v):
    h6 = (h % 1.0) * 6.0
    fl = np.floor(h6)
    i_sec = fl.astype(np.int32) % 6
    f = h6 - fl
    p = v * (1.0 - s)
    q = v * (1.0 - s * f)
    t = v * (1.0 - s * (1.0 - f))

    r_out = np.choose(i_sec, [v, q, p, p, t, v])
    g_out = np.choose(i_sec, [t, v, v, q, p, p])
    b_out = np.choose(i_sec, [p, p, t, v, v, q])
    return np.stack((r_out, g_out, b_out), axis=1)


def _ensure_recolor_baseline_for_mesh(mesh):
    ca = _get_mesh_color_attr(mesh)
    if ca is None or len(ca.data) == 0:
        return None
    n_elems = len(ca.data)
    cached = _RECOLOR_CACHE.get(mesh.name)
    if cached is not None and cached['n_elems'] == n_elems:
        return cached

    flat = np.zeros(n_elems * 4, dtype=np.float32)
    prop_key = "color_srgb" if hasattr(ca.data[0], "color_srgb") else "color"
    ca.data.foreach_get(prop_key, flat)
    rgba = flat.reshape((n_elems, 4)).copy()
    rgb = np.clip(rgba[:, :3], 0.0, 1.0)
    h, s, v = _rgb_array_to_hsv(rgb)

    weights = s * v
    w_sum = float(np.sum(weights))
    if w_sum > 1e-6:
        ang = h * (2.0 * math.pi)
        mean_ang = math.atan2(float(np.sum(weights * np.sin(ang))), float(np.sum(weights * np.cos(ang))))
        mean_hue = (mean_ang / (2.0 * math.pi)) % 1.0
    else:
        mean_hue = 0.0

    max_s = float(np.max(s)) if n_elems > 0 else 0.0
    pos_v = v[v > 1e-4]
    mean_v = float(np.mean(pos_v)) if pos_v.size > 0 else 0.5
    mean_s = float(np.sum(s * v) / max(1e-6, float(np.sum(v)))) if n_elems > 0 else 0.5

    entry = {
        'n_elems': n_elems,
        'prop_key': prop_key,
        'rgba_orig': rgba,
        'h': h,
        's': s,
        'v': v,
        'mean_hue': mean_hue,
        'mean_s': mean_s,
        'max_s': max_s,
        'mean_v': mean_v,
    }
    _RECOLOR_CACHE[mesh.name] = entry
    return entry


def _reset_recolor_sliders_to_neutral(props, target_rgb=None):
    global _RECOLOR_GUARD
    _RECOLOR_GUARD = True
    try:
        if target_rgb is not None:
            props.recolor_target_color = target_rgb
        props.recolor_hue_shift_deg = 0.0
        props.recolor_keep_hue_spread = 100.0
        props.recolor_saturation_pct = 100.0
        props.recolor_value_pct = 100.0
        props.recolor_contrast = 0.0
        props.recolor_gamma = 1.0
    finally:
        _RECOLOR_GUARD = False


def apply_live_recolor_to_selection(context, props):
    targets = get_recolor_target_objects(context)
    if not targets:
        return 0

    seen_meshes = set()
    updated_count = 0
    target_h = Color(props.recolor_target_color).h
    keep_spread = props.recolor_keep_hue_spread / 100.0
    shift_h = props.recolor_hue_shift_deg / 360.0
    sat_mult = props.recolor_saturation_pct / 100.0
    val_mult = props.recolor_value_pct / 100.0
    gamma = max(0.10, props.recolor_gamma)
    contrast = props.recolor_contrast

    for obj in targets:
        mesh = obj.data
        if mesh.name in seen_meshes:
            continue
        seen_meshes.add(mesh.name)
        entry = _ensure_recolor_baseline_for_mesh(mesh)
        if entry is None:
            continue

        h = entry['h']
        s = entry['s']
        v = entry['v']

        if props.recolor_mode == 'TARGET_HUE':
            rel_dh = ((h - entry['mean_hue'] + 0.5) % 1.0) - 0.5
            h_new = (target_h + rel_dh * keep_spread) % 1.0
            rep_hue = target_h
        else:
            h_new = (h + shift_h) % 1.0
            rep_hue = (entry['mean_hue'] + shift_h) % 1.0

        if entry['max_s'] < 0.01 and sat_mult > 1.0:
            s_new = np.full_like(s, min(1.0, sat_mult - 1.0))
        else:
            s_new = np.clip(s * sat_mult, 0.0, 1.0)

        v_work = v.copy()
        if abs(gamma - 1.0) > 1e-4:
            v_work = np.power(np.clip(v_work, 0.0, 1.0), 1.0 / gamma)
        if abs(contrast) > 1e-4:
            c_fac = ((1.0 + contrast * 0.90) / max(0.08, 1.0 - contrast * 0.90)) if contrast >= 0.0 else (1.0 + contrast * 0.85)
            v_work = entry['mean_v'] + (v_work - entry['mean_v']) * c_fac
        v_new = np.clip(v_work * val_mult, 0.0, 1.0)

        rgb_new = np.clip(_hsv_arrays_to_rgb(h_new, s_new, v_new), 0.0, 1.0)
        rgba_out = entry['rgba_orig'].copy()
        rgba_out[:, :3] = rgb_new

        ca = _get_mesh_color_attr(mesh)
        ca.data.foreach_set(entry['prop_key'], rgba_out.ravel())
        mesh.update()

        rep_col = Color()
        rep_col.hsv = (rep_hue, min(1.0, max(0.15, entry['mean_s'] * sat_mult)), min(1.0, max(0.25, entry['mean_v'] * val_mult)))
        obj.color = (rep_col.r, rep_col.g, rep_col.b, 1.0)
        updated_count += 1

    return updated_count


class X4CB_OT_PickNebulaHue(bpy.types.Operator):
    bl_idname = "mesh.x4cb_pick_nebula_hue"
    bl_label = "Read Current Nebula Color"
    bl_description = "Reads the dominant hue of the selected nebula into the Target Color swatch and resets adjustment sliders to neutral"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        targets = get_recolor_target_objects(context)
        if not targets:
            self.report({'WARNING'}, "Please select a nebula mesh first.")
            return {'CANCELLED'}
        entry = _ensure_recolor_baseline_for_mesh(targets[0].data)
        if entry is None:
            self.report({'WARNING'}, "Selected mesh has no 'col' color attribute.")
            return {'CANCELLED'}
        c = Color()
        c.hsv = (entry['mean_hue'], max(0.25, min(1.0, entry['mean_s'])), max(0.55, min(1.0, entry['mean_v'])))
        _reset_recolor_sliders_to_neutral(context.scene.x4cb_props, target_rgb=(c.r, c.g, c.b))
        return {'FINISHED'}


class X4CB_OT_ApplyRecolor(bpy.types.Operator):
    bl_idname = "mesh.x4cb_apply_recolor"
    bl_label = "Apply / Bake Colors"
    bl_description = "Commits the current recolored vertex colors permanently onto the selected nebula(e) and resets sliders to 100%"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        props = context.scene.x4cb_props
        targets = get_recolor_target_objects(context)
        if not targets:
            self.report({'WARNING'}, "No nebula mesh selected.")
            return {'CANCELLED'}
        apply_live_recolor_to_selection(context, props)
        for obj in targets:
            _RECOLOR_CACHE.pop(obj.data.name, None)
        new_entry = _ensure_recolor_baseline_for_mesh(targets[0].data)
        target_rgb = None
        if new_entry is not None:
            c = Color()
            c.hsv = (new_entry['mean_hue'], max(0.25, min(1.0, new_entry['mean_s'])), max(0.55, min(1.0, new_entry['mean_v'])))
            target_rgb = (c.r, c.g, c.b)
            _RECOLOR_CACHE.pop(targets[0].data.name, None)
        _reset_recolor_sliders_to_neutral(props, target_rgb=target_rgb)
        self.report({'INFO'}, f"Baked new colors onto {len(targets)} nebula object(s).")
        return {'FINISHED'}


class X4CB_OT_ResetRecolor(bpy.types.Operator):
    bl_idname = "mesh.x4cb_reset_recolor"
    bl_label = "Reset Original"
    bl_description = "Restores the original cached vertex colors before recoloring and resets sliders"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        props = context.scene.x4cb_props
        targets = get_recolor_target_objects(context)
        restored = 0
        first_rgb = None
        for obj in targets:
            mesh = obj.data
            entry = _RECOLOR_CACHE.pop(mesh.name, None)
            if entry is not None:
                ca = _get_mesh_color_attr(mesh)
                if ca is not None and len(ca.data) == entry['n_elems']:
                    ca.data.foreach_set(entry['prop_key'], entry['rgba_orig'].ravel())
                    mesh.update()
                    c = Color()
                    c.hsv = (entry['mean_hue'], max(0.25, entry['mean_s']), max(0.35, entry['mean_v']))
                    obj.color = (c.r, c.g, c.b, 1.0)
                    if first_rgb is None:
                        first_rgb = (c.r, c.g, c.b)
                    restored += 1
        _reset_recolor_sliders_to_neutral(props, target_rgb=first_rgb)
        if restored > 0:
            self.report({'INFO'}, f"Restored original colors on {restored} nebula(e).")
        return {'FINISHED'}


def _draw_end_taper_fade_ui(box, props, label="Taper Ends"):
    box.prop(props, "taper_ends", text=label)
    box.prop(props, "fade_ends", text="Fade Out Ends")
    if props.fade_ends:
        fade_box = box.box()
        fade_box.prop(props, "fade_end_start")
        fade_box.prop(props, "fade_end_strength")


def _draw_dark_rift_ui(box, props):
    rift_box = box.box()
    rift_box.prop(props, "use_dark_rift", icon='MOD_EXPLODE')
    if props.use_dark_rift:
        rift_box.prop(props, "rift_width")
        rift_box.prop(props, "rift_strength")


def _draw_bright_core_ui(box, props, allow_branches=False):
    core_box = box.box()
    core_box.prop(props, "use_bright_core", text="Bright Core", icon='LIGHT_SUN')
    if props.use_bright_core:
        core_box.prop(props, "bright_core_count")
        core_box.prop(props, "bright_core_layers")
        core_box.prop(props, "bright_core_outer_width")
        core_box.prop(props, "bright_core_inner_width")
        core_box.prop(props, "bright_core_outer_scale")
        core_box.prop(props, "bright_core_inner_scale")
        if props.nebula_shape != 'LARGE_REGIONS':
            core_box.prop(props, "bright_core_noise")
            if (
                props.bright_core_noise > 0.0
                or props.bright_core_size_smaller > 0.0
                or props.bright_core_size_larger > 0.0
            ):
                core_box.prop(props, "bright_core_noise_scale")
            sub_var = core_box.box()
            sub_var.label(text="Core Size Variation:", icon='RNDCURVE')
            sub_var.prop(props, "bright_core_size_smaller")
            sub_var.prop(props, "bright_core_size_larger")
        core_box.prop(props, "bright_core_whiten", text="Core Glow")
        if allow_branches and props.branch_count > 0:
            core_box.prop(props, "bright_core_include_branches")


from .. import x4_mod_paths


class X4CB_PT_Panel(bpy.types.Panel):
    bl_label = "X4 Cluster Bakery"
    bl_idname = "X4CB_PT_Panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = x4_mod_paths.CLUSTER_UI_CATEGORY
    bl_order = 2
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return x4_mod_paths.is_cluster_scene_context(context)

    def draw(self, context):
        layout = self.layout
        props = context.scene.x4cb_props
        shape = props.nebula_shape

        box = layout.box()
        box.label(text="Nebula Type & Shape:", icon='FORCE_VORTEX')
        box.prop(props, "nebula_shape", text="Type")

        if shape == 'CLUSTERS_BANDS':
            sp_box = box.box()
            sp_row = sp_box.row(align=True)
            sp_row.scale_y = 1.25
            sp_label = "Finish Spline Mode (Keep Nebula)" if props.spline_mode else "Spline Mode (Bend Bands Live)"
            sp_row.prop(
                props, "spline_mode",
                text=sp_label,
                toggle=True,
                icon='CHECKMARK' if props.spline_mode else 'CURVE_BEZCURVE',
            )
            if props.spline_mode:
                target_n = _get_spline_target_nebula(context.scene)
                if target_n is not None:
                    sp_box.label(text=f"Editing: {target_n.name} (G = Move, Alt+S = Width)", icon='INFO')
                sp_box.prop(props, "spline_include_branches")
                btn_row = sp_box.row(align=True)
                if context.mode != 'EDIT_CURVE':
                    btn_row.operator("mesh.x4cb_edit_spline_points", icon='EDITMODE_HLT')
                btn_row.operator("mesh.x4cb_reset_spline", icon='FILE_REFRESH')

            if props.spline_mode:
                box.prop(props, "cluster_spread", text="Band Width (Live)")
                box.prop(props, "band_turbulence", text="Width Turbulence (Live)")
                proc_box = box.box()
                proc_box.label(text="Spine Seed Settings (Apply via 'Reset Spline'):", icon='RNDCURVE')
                proc_box.prop(props, "cluster_count", text="Band Count")
                proc_box.prop(props, "band_length", text="Band Length")
                proc_box.prop(props, "band_curvature", text="Band Curvature")
                proc_box.prop(props, "band_kink", text="Band Kinks")
                proc_box.prop(props, "branch_count", text="Branches per Band")
                if props.branch_count > 0:
                    proc_box.prop(props, "branch_length", text="Branch Length")
            else:
                box.prop(props, "cluster_count", text="Band Count")
                box.prop(props, "band_length", text="Band Length")
                box.prop(props, "cluster_spread", text="Band Width")
                box.prop(props, "band_curvature", text="Band Curvature")
                box.prop(props, "band_kink", text="Band Kinks")
                box.prop(props, "band_turbulence", text="Width Turbulence")
                box.separator()
                box.prop(props, "branch_count", text="Branches per Band")
                if props.branch_count > 0:
                    box.prop(props, "branch_length", text="Branch Length")
            _draw_end_taper_fade_ui(box, props, label="Taper Band & Branch Ends")
            _draw_dark_rift_ui(box, props)
            _draw_bright_core_ui(box, props, allow_branches=True)

        elif shape == 'LARGE_REGIONS':
            box.prop(props, "cluster_count", text="Cluster Count")
            box.prop(props, "region_size", text="Cluster / Region Size")
            if props.cluster_count > 1:
                box.prop(props, "region_size_variation", text="Cluster Size Variation")
            box.prop(props, "region_stretch", text="Cluster Elongation")
            box.prop(props, "region_lobes", text="Sub-Lobes per Region")
            box.prop(props, "region_irregularity", text="Shape Irregularity")
            box.prop(props, "cluster_spread", text="Edge Scatter / Falloff")
            _draw_bright_core_ui(box, props, allow_branches=False)

        elif shape == 'GALACTIC_RING':
            box.prop(props, "ring_arc_angle", text="Ring Arc (Degrees)")
            box.prop(props, "ring_start_angle", text="Start Angle (Degrees)")
            row_t = box.row(align=True)
            row_t.prop(props, "ring_tilt", text="Tilt")
            row_t.prop(props, "ring_roll", text="Azimuth")
            box.prop(props, "ring_thickness_pct", text="Ring Thickness (Up/Down %)")
            box.prop(props, "ring_waviness", text="Waviness & Clumping")
            if not props.ring_invert:
                box.prop(props, "ring_bulge", text="Galactic Core Bulge")
            box.prop(props, "ring_invert", text="Invert Ring (Leave Ring Empty)")
            if not props.ring_invert:
                if props.ring_arc_angle < 359.9:
                    _draw_end_taper_fade_ui(box, props, label="Taper Arc Ends")
                _draw_dark_rift_ui(box, props)

        elif shape == 'UNIFORM_SPHERE':
            box.prop(props, "cluster_spread", text="Position Jitter")
            box.prop(props, "sphere_turbulence", text="Void / Cloud Contrast")
            if props.sphere_turbulence > 0.0:
                box.prop(props, "sphere_noise_scale", text="Turbulence Scale")

        elif shape == 'SPIRAL_VORTEX':
            box.prop(props, "spiral_scale_pct", text="Overall Size (%)")
            box.prop(props, "spiral_scale_tiles", text="Scale Tiles with Size")
            box.separator()
            box.prop(props, "cluster_count", text="Vortex Count")
            box.prop(props, "spiral_arms", text="Spiral Arms")
            box.prop(props, "spiral_span", text="Angular Span")
            box.prop(props, "spiral_winding", text="Spiral Winding")
            box.prop(props, "spiral_bulge", text="Central Bulge Ratio")
            box.prop(props, "spiral_tilt", text="Perspective Tilt")
            box.prop(props, "cluster_spread", text="Arm Width")
            _draw_end_taper_fade_ui(box, props, label="Taper Arm Tips")
            _draw_bright_core_ui(box, props, allow_branches=False)

        elif shape == 'SUPERNOVA_SHELL':
            box.prop(props, "cluster_count", text="Bubble / Shell Count")
            box.prop(props, "shell_angular_size", text="Bubble Angular Size")
            box.prop(props, "shell_hollowness", text="Limb Hollowness")
            box.prop(props, "shell_shredding", text="Rim Shredding / Gaps")
            box.prop(props, "shell_rays", text="Ejecta Rays")
            box.prop(props, "region_stretch", text="Shell Ellipticity")
            box.prop(props, "cluster_spread", text="Shock Rim Width")

        elif shape == 'BIPOLAR_JETS':
            box.prop(props, "cluster_count", text="System Count")
            box.prop(props, "bipolar_length", text="Lobe / Jet Length")
            box.prop(props, "bipolar_angle", text="Opening Angle (Deg)")
            box.prop(props, "bipolar_hollow", text="Hollow Cone Walls")
            box.prop(props, "bipolar_twist", text="S-Jet Precession")
            box.prop(props, "bipolar_waist_ring", text="Equatorial Waist Torus")
            _draw_end_taper_fade_ui(box, props, label="Taper Lobe Tips")
            _draw_bright_core_ui(box, props, allow_branches=False)

        elif shape == 'COSMIC_WEB':
            box.prop(props, "web_cell_count", text="Void / Bubble Count")
            box.prop(props, "web_wall_sharpness", text="Wall Sharpness")
            box.prop(props, "web_nexus_boost", text="Nexus Knot Boost")
            box.prop(props, "web_coverage", text="Sky Coverage")
            box.prop(props, "cluster_spread", text="Wall Spread")

        elif shape == 'CURTAINS_PILLARS':
            box.prop(props, "curtain_mode", text="Style")
            box.prop(props, "cluster_count", text="Group Count")
            box.prop(props, "curtain_span", text="Length / Height")
            box.prop(props, "curtain_wave", text="Wave Undulation")
            box.prop(props, "curtain_rim_glow", text="Ionized Leading Rim")
            box.prop(props, "curtain_align_sun", text="Orient Towards Scene Sun")
            box.prop(props, "cluster_spread", text="Wake / Trunk Width")
            _draw_end_taper_fade_ui(box, props, label="Taper Ends")

        box.separator()
        row = box.row(align=True)
        row.prop(props, "seed")
        row.operator("mesh.x4cb_randomize_seed", text="", icon='FILE_REFRESH')

        extra_box = layout.box()
        extra_box.label(text="Detail Layer (Star Knots):", icon='PARTICLES')
        extra_box.prop(props, "use_star_knots", icon='SOLO_ON')
        if props.use_star_knots:
            sk_sub = extra_box.box()
            sk_sub.prop(props, "star_knot_count")
            sk_sub.prop(props, "star_knot_size_pct")
            sk_sub.prop(props, "star_knot_mix_clusters")

        box = layout.box()
        box.label(text="Tile Count & Dimensions:", icon='MESH_PLANE')
        box.prop(props, "count")
        box.prop(props, "radius")
        box.prop(props, "shell_thickness_pct")
        box.separator()
        box.prop(props, "plane_size_pct")
        box.prop(props, "link_size_to_radius")
        if not props.link_size_to_radius:
            box.prop(props, "fixed_plane_size")
        calc_size = get_base_edge_length(props)
        box.label(text=f"Base Edge Length: {calc_size:,.1f} m (1:1 Square)")
        box.prop(props, "size_var_smaller")
        box.prop(props, "size_var_larger")
        box.separator()
        box.prop(props, "face_origin")
        box.prop(props, "auto_clip")

        box = layout.box()
        box.label(text="Material, Colors & Gradient:", icon='MATERIAL')
        box.prop(props, "material_mode", text="Material")
        if is_randomized_material_mode(props):
            box.prop(props, "material_mix_ratio")
        box.prop(props, "edge_falloff")
        box.separator()
        box.prop(props, "base_color")
        box.prop(props, "use_secondary_color")
        if props.use_secondary_color:
            sub = box.box()
            sub.prop(props, "secondary_color")
            sub.prop(props, "gradient_mode", text="Mode")
            if props.gradient_mode == 'COLOR_ISLAND':
                sub.prop(props, "island_size")
                sub.prop(props, "island_position")
        box.separator()
        box.prop(props, "hue_variation")
        box.prop(props, "sat_variation")
        box.prop(props, "val_variation")

        layout.separator()
        missing_uv2 = find_nebulae_missing_uv2(context.scene)
        if missing_uv2:
            warn_box = layout.box()
            warn_box.label(text=f"{len(missing_uv2)} Nebula(e) missing 'uv2' layer!", icon='ERROR')
            warn_box.operator("mesh.x4cb_repair_nebula_uv2", icon='UV_DATA')

        row = layout.row(align=True)
        row.scale_y = 1.4
        row.operator("mesh.x4cb_generate_nebula", icon='ADD')
        layout.operator("mesh.x4cb_clear_nebula", icon='TRASH')

        layout.separator()
        rc_box = layout.box()
        rc_box.label(text="Recolor Selected Nebula(e):", icon='COLOR')
        rc_targets = get_recolor_target_objects(context)
        if not rc_targets:
            rc_box.label(text="Select a nebula object in Viewport/Outliner", icon='INFO')
        else:
            t_label = rc_targets[0].name if len(rc_targets) == 1 else f"{len(rc_targets)} Nebulae selected"
            rc_box.label(text=f"Target: {t_label}", icon='CHECKMARK')
            rc_box.prop(props, "recolor_mode", text="Mode")
            if props.recolor_mode == 'TARGET_HUE':
                c_row = rc_box.row(align=True)
                c_row.prop(props, "recolor_target_color", text="Target Hue")
                c_row.operator("mesh.x4cb_pick_nebula_hue", text="", icon='EYEDROPPER')
                rc_box.prop(props, "recolor_keep_hue_spread")
            else:
                rc_box.prop(props, "recolor_hue_shift_deg")

            rc_box.separator()
            rc_box.prop(props, "recolor_saturation_pct")
            rc_box.prop(props, "recolor_value_pct")
            rc_box.prop(props, "recolor_contrast")
            rc_box.prop(props, "recolor_gamma")

            act_row = rc_box.row(align=True)
            act_row.scale_y = 1.2
            act_row.operator("mesh.x4cb_apply_recolor", icon='CHECKMARK')
            act_row.operator("mesh.x4cb_reset_recolor", icon='LOOP_BACK')


classes = (
    X4CB_PG_Properties,
    X4CB_OT_RandomizeSeed,
    X4CB_OT_EditSplinePoints,
    X4CB_OT_ResetSpline,
    X4CB_OT_Generate,
    X4CB_OT_RepairUV2,
    X4CB_OT_Clear,
    X4CB_OT_PickNebulaHue,
    X4CB_OT_ApplyRecolor,
    X4CB_OT_ResetRecolor,
    X4CB_PT_Panel,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.x4cb_props = PointerProperty(type=X4CB_PG_Properties)
    if _x4cb_depsgraph_handler not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_x4cb_depsgraph_handler)
    if _x4cb_undo_redo_handler not in bpy.app.handlers.undo_post:
        bpy.app.handlers.undo_post.append(_x4cb_undo_redo_handler)
    if _x4cb_undo_redo_handler not in bpy.app.handlers.redo_post:
        bpy.app.handlers.redo_post.append(_x4cb_undo_redo_handler)


def unregister():
    if _x4cb_depsgraph_handler in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_x4cb_depsgraph_handler)
    if _x4cb_undo_redo_handler in bpy.app.handlers.undo_post:
        bpy.app.handlers.undo_post.remove(_x4cb_undo_redo_handler)
    if _x4cb_undo_redo_handler in bpy.app.handlers.redo_post:
        bpy.app.handlers.redo_post.remove(_x4cb_undo_redo_handler)
    if hasattr(bpy.types.Scene, "x4cb_props"):
        del bpy.types.Scene.x4cb_props
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

