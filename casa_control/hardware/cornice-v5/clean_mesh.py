"""Dissolve collinear CGAL triangulation edges, then triangulate planar faces."""
import bpy,bmesh
from pathlib import Path
ROOT=Path(__file__).resolve().parent
for name in ('cornice','coperchio'):
 bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
 bpy.ops.wm.stl_import(filepath=str(ROOT/'stl'/f'{name}.stl'))
 o=bpy.context.object;bm=bmesh.new();bm.from_mesh(o.data)
 bmesh.ops.dissolve_degenerate(bm,dist=0.00001,edges=list(bm.edges))
 bmesh.ops.dissolve_limit(bm,angle_limit=0.00001,use_dissolve_boundaries=False,verts=list(bm.verts),edges=list(bm.edges),delimit=set())
 bmesh.ops.triangulate(bm,faces=list(bm.faces));bm.normal_update();bm.to_mesh(o.data);bm.free()
 bpy.ops.wm.stl_export(filepath=str(ROOT/'stl'/f'{name}.stl'),export_selected_objects=True,ascii_format=False)
