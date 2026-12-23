import bpy
import mathutils
import math

class X4_OT_CalculateLODDistance(bpy.types.Operator):
    bl_idname = "x4.calculate_lod_distance"
    bl_label = "Get Distance"
    bl_description = "Calculates the optimal offset based on scene width (excluding wrecks)"

    def execute(self, context):
        objs = [o for o in bpy.data.objects if o.type == 'MESH'
                and ".wreck" not in o.name.lower()
                and ".lod" not in o.name.lower()]

        if not objs:
            self.report({'WARNING'}, "No base ships found for calculation.")
            return {'CANCELLED'}

        all_x_coords = []
        for o in objs:
            mw = o.matrix_world
            all_x_coords.extend([(mw @ mathutils.Vector(v)).x for v in o.bound_box])

        scene_width = max(all_x_coords) - min(all_x_coords)
        raw_offset = scene_width + 10.0

        if raw_offset > 1000: step = 500
        elif raw_offset > 400: step = 100
        elif raw_offset > 200: step = 50
        elif raw_offset > 100: step = 25
        elif raw_offset > 50: step = 10
        else: step = 5

        final_offset = math.ceil(raw_offset / step) * step
        context.scene.x4_lod_distance = final_offset

        self.report({'INFO'}, f"Distance (excluding wrecks/LODs) calculated: {final_offset}m")
        return {'FINISHED'}

class X4_OT_CreateLODs(bpy.types.Operator):
    bl_idname = "x4.create_lods"
    bl_label = "Create LODs"
    bl_description = "Creates 3 LOD levels using Decimate & Weighted Normals"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        dist = scene.x4_lod_distance
        selected_meshes = [obj for obj in context.selected_objects if obj.type == 'MESH']

        if not selected_meshes:
            self.report({'ERROR'}, "No valid mesh objects selected!")
            return {'CANCELLED'}

        suffixes = [".LOD1", ".LOD2", ".LOD3"]
        ratios = [scene.x4_lod1_ratio, scene.x4_lod2_ratio, scene.x4_lod3_ratio]

        existing_names = []
        for source_obj in selected_meshes:
            for s in suffixes:
                check_name = source_obj.name + s
                if check_name in bpy.data.objects:
                    existing_names.append(check_name)

        if existing_names:
            names_str = ", ".join(existing_names[:3])
            self.report({'ERROR'}, f"Aborted: {len(existing_names)} LODs already exist (e.g., {names_str})")
            return {'CANCELLED'}

        for source_obj in selected_meshes:
            for i, suffix in enumerate(suffixes):
                ratio = ratios[i]
                step = i + 1

                lod_obj = source_obj.copy()
                lod_obj.data = source_obj.data.copy()
                lod_obj.name = source_obj.name + suffix

                for coll in source_obj.users_collection:
                    coll.objects.link(lod_obj)

                world_matrix = lod_obj.matrix_world.copy()
                lod_obj.parent = None
                lod_obj.matrix_world = world_matrix
                lod_obj.modifiers.clear()
                lod_obj.constraints.clear()

                if lod_obj.animation_data:
                    lod_obj.animation_data_clear()

                lod_obj.location.x = source_obj.location.x - (dist * step)

                dec = lod_obj.modifiers.new(name="Decimate", type='DECIMATE')
                dec.ratio = ratio

                tri = lod_obj.modifiers.new(name="Triangulate", type='TRIANGULATE')

                wn = lod_obj.modifiers.new(name="Weighted Normal", type='WEIGHTED_NORMAL')
                wn.keep_sharp = True

                if hasattr(lod_obj.data, "use_auto_smooth"):
                    lod_obj.data.use_auto_smooth = True

        self.report({'INFO'}, f"Clean LODs created for {len(selected_meshes)} objects.")
        return {'FINISHED'}

classes = (
    X4_OT_CalculateLODDistance,
    X4_OT_CreateLODs
)

def register():
    for cls in classes:
        bpy.utils.register_class(cls)

def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

if __name__ == "__main__":
    register()
