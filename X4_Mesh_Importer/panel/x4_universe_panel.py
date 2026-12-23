import importlib
import bpy
from .. import x4_mod_paths
from . import x4_star_tools
from . import x4_universe_export
from . import x4_planet_crafter
from . import x4_cluster_setup
from . import x4_cluster_bakery
from . import x4_galaxy_overlay
from . import x4_galaxy_panel

UI_CATEGORY = x4_mod_paths.CLUSTER_UI_CATEGORY

class X4_PT_UniverseStarPanel(bpy.types.Panel):
    bl_label = "X4 Star Master"
    bl_idname = "X4_PT_universe_star_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = UI_CATEGORY
    bl_order = 3
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return x4_mod_paths.is_cluster_scene_context(context)

    def draw(self, context):
        layout = self.layout
        if not hasattr(context.scene, "x4_star_props"):
            layout.label(text="Star Properties not loaded!", icon='ERROR')
            return

        props = context.scene.x4_star_props

        info_box = layout.box()
        info_box.label(text=f"Current Stars in Scene: {x4_star_tools.get_star_count()}", icon='LIGHT')

        prev_box = layout.box()
        prev_box.label(text="Viewport Star & Sun Preview:", icon='SHADING_RENDERED')
        row_p = prev_box.row(align=True)
        row_p.prop(props, "show_star_preview", toggle=True)
        row_p.prop(props, "show_sun_preview", toggle=True)
        prev_box.prop(props, "show_light_gizmos")
        col_p = prev_box.column(align=True)
        col_p.prop(props, "preview_brightness", slider=True)
        col_p.prop(props, "preview_size_scale", slider=True)
        col_s = prev_box.column(align=True)
        col_s.prop(props, "sun_preview_brightness", slider=True)
        col_s.prop(props, "sun_preview_size_scale", slider=True)
        prev_box.operator("x4.refresh_star_preview", icon='FILE_REFRESH', text="Refresh Star Preview")

        omni_box = layout.box()
        omni_box.label(text="Cluster Lights (Sun / Omni / Ambient):", icon='LIGHT_SUN')
        active_obj = context.active_object
        scene_omnis = x4_star_tools.get_scene_cluster_omnis(context.scene)

        if scene_omnis:
            for chunk_start in range(0, len(scene_omnis), 4):
                sel_row = omni_box.row(align=True)
                for om in scene_omnis[chunk_start:chunk_start + 4]:
                    is_amb_btn = x4_star_tools.is_cluster_ambient_light(om)
                    btn_icon = 'OUTLINER_OB_LIGHT' if active_obj == om else ('WORLD' if is_amb_btn else 'LIGHT_POINT')
                    op = sel_row.operator(
                        "x4.select_cluster_omni",
                        text=om.name,
                        depress=(active_obj == om),
                        icon=btn_icon,
                    )
                    op.target_name = om.name

        if x4_star_tools.is_cluster_omni_light(active_obj):
            is_amb_active = x4_star_tools.is_cluster_ambient_light(active_obj)
            hdr_row = omni_box.row(align=True)
            hdr_row.label(
                text=f"Active {'Ambient' if is_amb_active else 'Omni'}: {active_obj.name}",
                icon='WORLD' if is_amb_active else 'CHECKMARK',
            )
            omni_box.prop(active_obj, "x4_omni_is_ambient", text="Ambient Light")

            if is_amb_active:
                omni_box.label(text=f"XML <ambient name=\"{active_obj.name}\" />", icon='PROPERTIES')
            else:
                omni_box.prop(props, "filter_sun_lenseffects")
                omni_box.prop(active_obj, "x4_omni_lenseffect_enum", text="Star Visual (Lens)")
                row_flags = omni_box.row(align=True)
                row_flags.prop(active_obj, "x4_omni_trigger", toggle=True)
                row_flags.prop(active_obj, "x4_omni_lighteffect", toggle=True)
                cur_le = active_obj.get("x4_lenseffect", "none")
                omni_box.label(text=f"XML lenseffect=\"{cur_le}\"", icon='PROPERTIES')

            if active_obj.data:
                omni_box.separator()
                row_col = omni_box.row(align=True)
                row_col.prop(active_obj.data, "color", text="Scene Light Color")
                if hasattr(active_obj, "x4_omni_intensity"):
                    omni_box.prop(active_obj, "x4_omni_intensity", slider=True)
        else:
            omni_box.label(text="Select a Cluster light (e.g. XU Omni01 / XU Ambient001)", icon='INFO')
            omni_box.label(text="to configure its Lens Effect or Ambient flag.")

        layout.separator()
        layout.prop(props, "count")
        layout.operator("x4.random_count", text="Vary Count (+/- 500)", icon='FORCE_DRAG')

        layout.separator()
        layout.label(text="Color Range:")
        row = layout.row(align=True)
        row.prop(props, "color_start", text="")
        row.prop(props, "color_end", text="")

        layout.separator()
        row = layout.row(align=True)
        row.prop(props, "energy_min")
        row.prop(props, "energy_max")

        layout.separator()
        layout.label(text="Orbit Distances:", icon='WORLD')
        layout.operator("x4.get_orbit_picker", icon='EYEDROPPER')
        layout.prop(props, "orbit_radius")
        layout.prop(props, "orbit_buffer")

        layout.separator()
        layout.label(text="Seed Generation:")
        row = layout.row(align=True)
        row.operator("x4.roll_seed", icon='FILE_REFRESH')
        row.prop(props, "seed", text="")

        layout.separator()
        layout.operator("x4.star_generator", icon='PARTICLES', text="Generate Stars")
        layout.operator("x4.clear_stars", icon='TRASH', text="Clear All")


def register():
    importlib.reload(x4_galaxy_overlay)
    importlib.reload(x4_galaxy_panel)
    x4_galaxy_panel.register()
    x4_star_tools.register()
    x4_cluster_setup.register()
    x4_cluster_bakery.register()
    bpy.utils.register_class(X4_PT_UniverseStarPanel)
    x4_planet_crafter.register()
    x4_universe_export.register()

def unregister():
    x4_universe_export.unregister()
    x4_planet_crafter.unregister()
    bpy.utils.unregister_class(X4_PT_UniverseStarPanel)
    x4_cluster_bakery.unregister()
    x4_cluster_setup.unregister()
    x4_star_tools.unregister()
    x4_galaxy_panel.unregister()
