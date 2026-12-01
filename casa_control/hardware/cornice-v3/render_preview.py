"""Run with Blender --background --python render_preview.py. Real CAD geometry."""
import bpy
import math
from pathlib import Path
from mathutils import Vector

ROOT=Path(__file__).resolve().parent
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
scene=bpy.context.scene
scene.render.engine='CYCLES';scene.cycles.samples=40
scene.cycles.use_denoising=True
scene.render.resolution_x=1600;scene.render.resolution_y=1100;scene.render.resolution_percentage=100
scene.world.color=(0.3,0.3,0.3)
scene.view_settings.view_transform='AgX'

def mat(name,color,rough=0.5):
 m=bpy.data.materials.new(name);m.diffuse_color=(*color,1);m.use_nodes=True
 bs=m.node_tree.nodes.get('Principled BSDF');bs.inputs['Base Color'].default_value=(*color,1);bs.inputs['Roughness'].default_value=rough
 return m
black=mat('Nero satinato PETG',(0.001,0.0012,0.0015),0.55)
backmat=mat('Fondo nero',(0.003,0.0035,0.004),0.6)
glassmat=mat('Vetro display',(0.009,0.014,0.02),0.19)
silver=mat('Metallo satinato',(0.4,0.43,0.47),0.3)
green=mat('PCB indicativo',(0.015,0.18,0.09),0.55)
wallmat=mat('Parete chiara',(0.71,0.68,0.62),0.85)

def cad(obj):
 # CAD x/y on front, depth +z. Blender x/z on front, depth +y.
 for v in obj.data.vertices:
  x,y,z=v.co;v.co=(x*.001,z*.001,y*.001)
 return obj
def stl(name,material,depth=0,flip=False):
 bpy.ops.wm.stl_import(filepath=str(ROOT/'stl'/f'{name}.stl'))
 o=bpy.context.object;o.name=name
 for v in o.data.vertices:
  x,y,z=v.co
  if flip:x,z=-x,106-z
  v.co=(x,y,z+depth)
 cad(o);o.data.materials.append(material)
 bevel=o.modifiers.new('Bordi morbidi','BEVEL');bevel.width=.00035;bevel.segments=2
 o.modifiers.new('Normali','WEIGHTED_NORMAL')
 return o
def box(name,xyz,size,material):
 bpy.ops.mesh.primitive_cube_add(size=1,location=(xyz[0]/1000,xyz[2]/1000,xyz[1]/1000))
 o=bpy.context.object;o.name=name;o.dimensions=(size[0]/1000,size[2]/1000,size[1]/1000)
 bpy.ops.object.transform_apply(location=False,rotation=False,scale=True);o.data.materials.append(material)
 bevel=o.modifiers.new('Bordi','BEVEL');bevel.width=.0006;bevel.segments=3
 o.modifiers.new('Normali','WEIGHTED_NORMAL');return o

body=stl('body',black)
back=stl('back',backmat,flip=True)
tray=stl('power_tray',backmat,48);tray.location.z=-.045
rails=[]
for y in [-68,68]:
 rail=stl('rail',backmat,11.5);rail.location.z=y/1000;rails.append(rail)
screen=box('Display 239x147', (0,0,7.2),(239,147,4.8),glassmat)
# Active lens opening 217.18 x 135.96 from official drawing.
mesh=bpy.data.meshes.new('Schermo');mesh.from_pydata([(-.10859,.00465,-.06798),(.10859,.00465,-.06798),(.10859,.00465,.06798),(-.10859,.00465,.06798)],[],[(0,1,2,3)])
display=bpy.data.objects.new('Casa Control',mesh);scene.collection.objects.link(display)
uv=mesh.uv_layers.new()
for face in mesh.polygons:
 for loop,co in zip(face.loop_indices,[(0,0),(1,0),(1,1),(0,1)]):uv.data[loop].uv=co
m=bpy.data.materials.new('Interfaccia Casa Control');m.use_nodes=True
nodes=m.node_tree.nodes;nodes.clear();out=nodes.new('ShaderNodeOutputMaterial');em=nodes.new('ShaderNodeEmission');em.inputs['Strength'].default_value=.8
tex=nodes.new('ShaderNodeTexImage');tex.image=bpy.data.images.load(str(ROOT.parents[2]/'.local/casa-control/home-afterboot.png'))
m.node_tree.links.new(tex.outputs['Color'],em.inputs['Color']);m.node_tree.links.new(em.outputs[0],out.inputs[0]);mesh.materials.append(m)
# Envelopes only; these are not replacement electrical/mechanical drawings.
controller=box('Controller display indicativo',(0,0,15),(108,72,5),green)
pi=box('Raspberry ingombro indicativo',(25,12,24),(85,56,20),green)
psu=box('Anker: ingombro indicativo da confermare',(25,-45,71),(54,36,36),silver)
socket=box('Presa completa: ingombro massimo da verificare',(-40,-45,75),(55,44,44),backmat)
wall=box('Parete',(0,0,117),(1800,1200,12),wallmat)

def area(name,location,power,size):
 bpy.ops.object.light_add(type='AREA',location=location);o=bpy.context.object;o.name=name;o.data.energy=power;o.data.shape='DISK';o.data.size=size
 o.rotation_euler=(Vector((0,.02,0))-o.location).to_track_quat('-Z','Y').to_euler()
area('Softbox',(-.4,-.5,.65),70,.55);area('Riempimento',(.5,-.3,.22),25,.4)
bpy.ops.object.camera_add(location=(.43,-.65,.32));camera=bpy.context.object;scene.camera=camera
def camera_at(position,target,lens=53):
 camera.location=position;camera.rotation_euler=(Vector(target)-camera.location).to_track_quat('-Z','Y').to_euler();camera.data.lens=lens

camera_at((.40,-.64,.27),(0,.018,0),58)
scene.render.filepath=str(ROOT/'preview/cornice-parete.png');bpy.ops.render.render(write_still=True)
camera.data.type='ORTHO';camera.data.ortho_scale=.37
camera_at((0,-.8,0),(0,.015,0),58)
scene.render.filepath=str(ROOT/'preview/cornice-fronte.png');bpy.ops.render.render(write_still=True)
camera.data.type='PERSP'

wall.hide_render=True
area('Luce retro',(.3,.55,.55),90,.65)
area('Riempimento retro',(-.4,.4,.15),35,.45)
back.hide_render=True
camera_at((.40,.73,.40),(0,.03,0),50)
scene.render.filepath=str(ROOT/'preview/cornice-interno.png');bpy.ops.render.render(write_still=True)
back.hide_render=False
back.location.y+=.13
tray.location.y+=.055;psu.location.y+=.055;socket.location.y+=.055
for rail in rails:rail.location.y+=.055
screen.location.y+=.025;display.location.y+=.025;controller.location.y+=.025;pi.location.y+=.025
camera_at((.52,.90,.48),(0,.09,0),50)
scene.render.filepath=str(ROOT/'preview/cornice-esploso.png');bpy.ops.render.render(write_still=True)
bpy.ops.wm.save_as_mainfile(filepath=str(ROOT.parents[2]/'.local/casa-control/cad-v3-build/cornice.blend'))
