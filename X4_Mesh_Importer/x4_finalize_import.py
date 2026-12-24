import bpy
import math
import mathutils
import re

def sort_x4_collections():
    try:
        print("DEBUG: Checking for wreck objects to rename...")
        renamed_count = 0
        for obj in list(bpy.context.scene.objects):
            if "_wreck" in obj.name.lower():
                obj.name = obj.name.replace("_wreck", ".wreck").replace("_Wreck", ".wreck")
                renamed_count += 1
        if renamed_count: print(f"DEBUG: Renamed {renamed_count} wreck objects.")

        wreck_objs = [o for o in bpy.context.scene.objects if ".wreck" in o.name.lower() and not o.get("x4_is_preview")]
        lod_objs = [o for o in bpy.context.scene.objects if ".LOD" in o.name.upper() and ".LOD0" not in o.name.upper() and not o.get("x4_is_preview")]
        ship_objs = [
            o for o in bpy.context.scene.objects
            if o.type == 'MESH'
            and not o.get("x4_is_preview")
            and ((".wreck" not in o.name.lower() and ".LOD" not in o.name.upper()) or ".LOD0" in o.name.upper())
        ]

        if ship_objs:
            print(f"DEBUG: Calculating scene offset based on {len(ship_objs)} main mesh objects...")
            all_x_coords = []
            for o in ship_objs:
                mw = o.matrix_world
                all_x_coords.extend([(mw @ mathutils.Vector(v)).x for v in o.bound_box])

            scene_width = max(all_x_coords) - min(all_x_coords)
            half_width = scene_width / 2.0

            check_objs = wreck_objs + lod_objs
            max_extra_half_width = (max(o.dimensions.x for o in check_objs) / 2.0) if check_objs else 0
            raw_offset = half_width + max_extra_half_width + 15.0

            if raw_offset > 1000: step = 500
            elif raw_offset > 400: step = 100
            elif raw_offset > 200: step = 50
            elif raw_offset > 100: step = 25
            elif raw_offset > 50: step = 10
            else: step = 5

            final_offset = math.ceil(raw_offset / step) * step
            print(f"DEBUG: Offset calculated: {final_offset}m")

            if wreck_objs:
                print(f"DEBUG: Moving {len(wreck_objs)} wreck(s) to the right...")
                for o in wreck_objs:
                    o.location.x += final_offset

            if lod_objs:
                print(f"DEBUG: Moving {len(lod_objs)} LOD(s) to the left...")
                for o in lod_objs:
                    match = re.search(r"LOD(\d+)", o.name.upper())
                    lod_level = int(match.group(1)) if match else 1
                    o.location.x -= (final_offset * lod_level)
        else:
            print("DEBUG: No main mesh found for calculation. Skipping translation.")

        print("DEBUG: Collecting unassigned Empties from scene collection...")
        scene_col = bpy.context.scene.collection
        empties_to_move = [obj for obj in scene_col.objects if obj.type == 'EMPTY']
        if empties_to_move:
            empties_col = bpy.data.collections.get("Empties") or bpy.data.collections.new("Empties")
            if empties_col.name not in scene_col.children.keys():
                scene_col.children.link(empties_col)
            for obj in empties_to_move:
                try:
                    scene_col.objects.unlink(obj)
                except Exception:
                    pass
                if obj.name not in empties_col.objects.keys():
                    empties_col.objects.link(obj)

        print("DEBUG: Reordering and nesting collections in outliner...")
        sort_order = [
            "Mesh",
            "Collisions",
            "Hulls",
            "Waypoints",
            "Lights",
            {
                "Connections": [
                    "Engines",
                    "Thrusters",
                    "Shields",
                    "Weapons",
                    "Turrets",
                    "Docks",
                    "Launchtubes",
                    "Rooms",
                    "Countermeasures",
                    "Effectemitters",
                    "Trailemitters",
                    "Sounds",
                    "Empties"
                ]
            }
        ]

        def sort_and_nest(parent_collection, order_list):
            for item in order_list:
                if isinstance(item, str):
                    if item in parent_collection.children.keys():
                        col = parent_collection.children[item]
                        parent_collection.children.unlink(col)
                        parent_collection.children.link(col)
                elif isinstance(item, dict):
                    for parent_name, sub_items in item.items():
                        p_col = bpy.data.collections.get(parent_name) or bpy.data.collections.new(parent_name)

                        if p_col.name not in parent_collection.children.keys():
                            parent_collection.children.link(p_col)
                        else:
                            parent_collection.children.unlink(p_col)
                            parent_collection.children.link(p_col)

                        for sub_name in sub_items:
                            s_col = bpy.data.collections.get(sub_name)
                            if s_col:
                                if s_col.name in scene_col.children.keys() and parent_name != scene_col.name:
                                    try: scene_col.children.unlink(s_col)
                                    except Exception: pass

                                if s_col.name not in p_col.children.keys():
                                    p_col.children.link(s_col)
                                else:
                                    p_col.children.unlink(s_col)
                                    p_col.children.link(s_col)

        sort_and_nest(scene_col, sort_order)

        print("DEBUG: Resetting animation frame to refresh transformation state...")
        bpy.context.scene.frame_set(1)
        bpy.context.scene.frame_set(0)

        print("DEBUG: Adjusting 3D Viewport and Zoom...")
        is_celestial = (
            getattr(bpy.context.scene, "classAttr", "").lower() == "celestialbody" or
            bpy.context.scene.get("x4_class_attr", "").lower() == "celestialbody" or
            getattr(bpy.context.scene, "x4_current_macro_class", "").lower() == "celestialbody"
        )

        for area in bpy.context.screen.areas:
            if area.type == 'VIEW_3D':
                for space in area.spaces:
                    if space.type == 'VIEW_3D':
                        if hasattr(space, "shading"):
                            space.shading.show_backface_culling = True
                        if is_celestial:
                            space.clip_start = 100000.0
                            space.clip_end = 10000000000.0

                rv3d = area.spaces.active.region_3d
                rv3d.view_rotation = mathutils.Euler((math.radians(60), 0, math.radians(-150)), 'XYZ').to_quaternion()
                rv3d.view_location = (0, 0, 0)

                if ship_objs:
                    bpy.ops.object.select_all(action='DESELECT')
                    for o in ship_objs:
                        o.select_set(True)
                    win_reg = next((r for r in area.regions if r.type == 'WINDOW'), area.regions[-1])
                    try:
                        override_kwargs = {"area": area, "region": win_reg}
                        if getattr(bpy.context, "window", None) is not None:
                            override_kwargs["window"] = bpy.context.window
                        if getattr(bpy.context, "screen", None) is not None:
                            override_kwargs["screen"] = bpy.context.screen
                        with bpy.context.temp_override(**override_kwargs):
                            bpy.ops.view3d.view_selected()
                    except Exception:
                        if bpy.app.version < (4, 0, 0):
                            ctx = bpy.context.copy()
                            ctx['area'] = area
                            ctx['region'] = win_reg
                            bpy.ops.view3d.view_selected(ctx)

                    bpy.ops.object.select_all(action='DESELECT')
                break

        print("\n--- [GREAT SUCCESS] Finalization Successful ---")

    except Exception as e:
        print(f"\n!!! Error during Finalization: {str(e)}")

if __name__ == "__main__":
    sort_x4_collections()
