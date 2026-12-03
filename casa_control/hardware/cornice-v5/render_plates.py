"""Generate 3MF thumbnails from the actual two STL meshes, without old V3 previews."""
import bpy
from pathlib import Path
from mathutils import Vector
ROOT=Path(__file__).resolve().parent
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
s=bpy.context.scene;s.render.engine='CYCLES';s.cycles.samples=12;s.cycles.use_denoising=True;s.render.resolution_x=400;s.render.resolution_y=300;s.render.resolution_percentage=100;s.world.color=(.5,.5,.5)
m=bpy.data.materials.new('CAD');m.diffuse_color=(.2,.22,.24,1)
bpy.ops.object.camera_add(location=(.24,-.32,.42));cam=bpy.context.object;s.camera=cam;cam.data.type='ORTHO';cam.data.ortho_scale=.34;cam.rotation_euler=(Vector((0,0,.02))-cam.location).to_track_quat('-Z','Y').to_euler()
bpy.ops.object.light_add(type='AREA',location=(-.3,-.25,.5));bpy.context.object.data.energy=50;bpy.context.object.data.size=.5
for n,name in enumerate(('cornice','coperchio'),1):
 bpy.ops.wm.stl_import(filepath=str(ROOT/'stl'/f'{name}.stl'));o=bpy.context.object
 for v in o.data.vertices:v.co*=.001
 o.data.materials.append(m);s.render.filepath=str(ROOT/'preview'/f'plate_{n}.png');bpy.ops.render.render(write_still=True);bpy.data.objects.remove(o,do_unlink=True)
