"""Blender background preview, using only the actual printable CAD meshes."""
import bpy
from pathlib import Path
from mathutils import Vector
ROOT=Path(__file__).resolve().parent
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
s=bpy.context.scene;s.render.engine='CYCLES';s.cycles.samples=24;s.cycles.use_denoising=True
s.render.resolution_x=1500;s.render.resolution_y=1000;s.render.resolution_percentage=100
s.world.color=(0.3,0.3,0.3);s.view_settings.view_transform='AgX'
def mat(name,c,r=.6):
 m=bpy.data.materials.new(name);m.diffuse_color=(*c,1);m.use_nodes=True
 b=m.node_tree.nodes.get('Principled BSDF');b.inputs['Base Color'].default_value=(*c,1);b.inputs['Roughness'].default_value=r;return m
black=mat('PETG nero satinato',(.002,.003,.004),.6);glass=mat('Vetro illustrativo',(.005,.012,.02),.2);wallmat=mat('Parete',(.72,.70,.65),.9)
def stl(name,flipped=False):
 bpy.ops.wm.stl_import(filepath=str(ROOT/'stl'/f'{name}.stl'));o=bpy.context.object;o.name=name
 for v in o.data.vertices:
  x,y,z=v.co
  if flipped:x,z=-x,50-z
  v.co=(x*.001,z*.001,y*.001)
 o.data.materials.append(black);return o
def box(name,xyz,size,material):
 bpy.ops.mesh.primitive_cube_add(size=1,location=(xyz[0]/1000,xyz[2]/1000,xyz[1]/1000));o=bpy.context.object;o.name=name;o.dimensions=(size[0]/1000,size[2]/1000,size[1]/1000)
 bpy.ops.object.transform_apply(location=False,rotation=False,scale=True);o.data.materials.append(material);return o
body=stl('cornice');back=stl('coperchio',True)
display=box('Vetro illustrativo 239x147x5',(0,0,7.3),(239,147,5),glass)
wall=box('Parete',(0,0,56),(1800,1200,12),wallmat)
# Optional illustrative UI image. It is not a live state of the installed panel.
mesh=bpy.data.meshes.new('Area attiva');mesh.from_pydata([(-.10859,.00479,-.06798),(.10859,.00479,-.06798),(.10859,.00479,.06798),(-.10859,.00479,.06798)],[],[(0,1,2,3)])
ui=bpy.data.objects.new('Interfaccia illustrativa',mesh);s.collection.objects.link(ui)
uv=mesh.uv_layers.new()
for p in mesh.polygons:
 for loop,co in zip(p.loop_indices,[(0,0),(1,0),(1,1),(0,1)]):uv.data[loop].uv=co
m=bpy.data.materials.new('Casa Control / anteprima');m.use_nodes=True;nodes=m.node_tree.nodes;nodes.clear();out=nodes.new('ShaderNodeOutputMaterial');em=nodes.new('ShaderNodeEmission');em.inputs['Strength'].default_value=.7
tex=nodes.new('ShaderNodeTexImage');tex.image=bpy.data.images.load(str(ROOT.parents[2]/'.local/casa-control/home-05-1280.png'));m.node_tree.links.new(tex.outputs['Color'],em.inputs['Color']);m.node_tree.links.new(em.outputs[0],out.inputs[0]);mesh.materials.append(m)
def light(loc,power,size):
 bpy.ops.object.light_add(type='AREA',location=loc);o=bpy.context.object;o.data.energy=power;o.data.shape='DISK';o.data.size=size;o.rotation_euler=(Vector((0,.02,0))-o.location).to_track_quat('-Z','Y').to_euler()
light((-.4,-.5,.65),75,.55);light((.5,-.3,.22),25,.4)
bpy.ops.object.camera_add();cam=bpy.context.object;s.camera=cam
cam.data.type='ORTHO';cam.data.ortho_scale=.34

def render(name,pos,target):
 cam.location=pos;cam.rotation_euler=(Vector(target)-cam.location).to_track_quat('-Z','Y').to_euler();s.render.filepath=str(ROOT/'preview'/name);bpy.ops.render.render(write_still=True)
render('cornice-50mm-parete.png',(.43,-.70,.30),(0,.018,0))
wall.hide_render=True;display.hide_render=True;ui.hide_render=True
light((.2,.45,.6),90,.6);light((-.5,.2,.3),35,.45)
# Explode only the two printable components. Lid is shown with its integrated posts.
back.location.y+=.10;cam.data.ortho_scale=.43
render('cornice-50mm-esploso.png',(.40,.65,.40),(0,.07,0))
