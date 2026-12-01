"""Validate binary OpenSCAD STLs and build H2D input using an existing Bambu profile.

Run with Python + numpy. Final native export/slicing is done with Bambu Studio.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import struct
import uuid
import zipfile
import xml.etree.ElementTree as ET

import numpy as np

ROOT = Path(__file__).resolve().parent
CORE = 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'
PROD = 'http://schemas.microsoft.com/3dmanufacturing/production/2015/06'
REL = 'http://schemas.openxmlformats.org/package/2006/relationships'
ET.register_namespace('', CORE)
ET.register_namespace('p', PROD)


def mesh(name):
    raw = (ROOT/'stl'/f'{name}.stl').read_bytes()
    count = struct.unpack_from('<I', raw, 80)[0]
    assert len(raw) == 84 + count * 50, 'Expected binary STL'
    dtype = np.dtype([('normal', '<f4', (3,)), ('v', '<f4', (3, 3)), ('attr', '<u2')])
    triangles = np.frombuffer(raw, dtype=dtype, count=count, offset=84)['v'].astype(float)
    vertices, inverse = np.unique(np.round(triangles.reshape(-1, 3), 5), axis=0, return_inverse=True)
    faces = inverse.reshape(-1, 3)
    edges = np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), axis=1)
    _, edge_counts = np.unique(edges, axis=0, return_counts=True)
    nonmanifold = int(np.sum(edge_counts != 2))
    area = np.linalg.norm(np.cross(triangles[:, 1]-triangles[:, 0], triangles[:, 2]-triangles[:, 0]), axis=1)
    volume = float(np.einsum('ij,ij->i', triangles[:, 0], np.cross(triangles[:, 1], triangles[:, 2])).sum()/6)
    assert nonmanifold == 0 and volume > 0 and np.all(area > 1e-8), f'Invalid mesh: {name}'
    low, high = vertices.min(axis=0), vertices.max(axis=0)
    center = (low+high)/2
    dimensions = high-low
    return vertices-center, faces, center, {'part': name, 'dimensions_mm': dimensions.round(3).tolist(),
        'triangles': count, 'nonmanifold_edges': nonmanifold, 'volume_cm3': round(volume/1000, 2)}


def xml(element):
    return ET.tostring(element, encoding='utf-8', xml_declaration=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--template', type=Path, default=ROOT.parent/'cornice-v2/Casa-Control-Cornice-H2D-v2.3mf')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with zipfile.ZipFile(args.template) as archive:
        package = {name: archive.read(name) for name in archive.namelist()}
    model = ET.fromstring(package['3D/3dmodel.model'])
    resources = model.find(f'{{{CORE}}}resources'); resources.clear()
    build = model.find(f'{{{CORE}}}build'); build.clear(); build.set(f'{{{PROD}}}UUID', str(uuid.uuid4()))
    for metadata in model.findall(f'{{{CORE}}}metadata'):
        if metadata.get('name') == 'Title':
            metadata.text = 'Casa Control / Cornice V3 / vano alimentazione regolabile / PROTOTIPO'
    settings = ET.fromstring(package['Metadata/model_settings.config'])
    original_object = deepcopy(settings.find('object'))
    original_plate = deepcopy(settings.find('plate'))
    settings.clear()
    relationships = ET.Element('Relationships', xmlns=REL)
    # Plate 2 begins at X=420 in the Bambu H2D project coordinate system.
    layout = [
        ('body', 'Corpo 300x219x106 / bordo uniforme 39 mm', 1, 205, 160, 90),
        ('back', 'Fondo con asole e supporti vassoio', 2, 620, 160, 90),
        ('rail', 'Traversa fermadisplay 1', 1, 25, 160, 90),
        ('rail', 'Traversa fermadisplay 2', 1, 62, 160, 90),
        ('power_tray', 'Vassoio alimentatore e presa regolabile', 2, 460, 160, 90),
        ('fit_coupon', 'Provino incastro display e inserto M3', 2, 620, 120, 0),
        ('keyhole_coupon', 'Provino asola di sospensione', 2, 620, 180, 0),
    ]
    plate_objects = {1: [], 2: []}; report = {}; bounds = []
    for index, (name, label, plate, x, y, angle) in enumerate(layout):
        vertices, faces, center, stat = mesh(name)
        report[name] = stat
        mesh_id, object_id = index*2+1, index*2+2
        object_file = f'3D/Objects/object_{index+1}.model'
        submodel = ET.Element(f'{{{CORE}}}model', unit='millimeter', requiredextensions='p')
        subresources = ET.SubElement(submodel, f'{{{CORE}}}resources')
        subobject = ET.SubElement(subresources, f'{{{CORE}}}object', id=str(mesh_id), type='model')
        subobject.set(f'{{{PROD}}}UUID', str(uuid.uuid4()))
        submesh = ET.SubElement(subobject, f'{{{CORE}}}mesh')
        verts = ET.SubElement(submesh, f'{{{CORE}}}vertices')
        for v in vertices:
            ET.SubElement(verts, f'{{{CORE}}}vertex', {axis: f'{n:.5f}' for axis, n in zip('xyz', v)})
        tris = ET.SubElement(submesh, f'{{{CORE}}}triangles')
        for f in faces:
            ET.SubElement(tris, f'{{{CORE}}}triangle', {f'v{n+1}': str(int(v)) for n, v in enumerate(f)})
        package[object_file] = xml(submodel)
        obj = ET.SubElement(resources, f'{{{CORE}}}object', id=str(object_id), type='model')
        obj.set(f'{{{PROD}}}UUID', str(uuid.uuid4()))
        components = ET.SubElement(obj, f'{{{CORE}}}components')
        component = ET.SubElement(components, f'{{{CORE}}}component', objectid=str(mesh_id), transform='1 0 0 0 1 0 0 0 1 0 0 0')
        component.set(f'{{{PROD}}}path', '/'+object_file); component.set(f'{{{PROD}}}UUID', str(uuid.uuid4()))
        rotation = '0 1 0 -1 0 0 0 0 1' if angle == 90 else '1 0 0 0 1 0 0 0 1'
        item = ET.SubElement(build, f'{{{CORE}}}item', objectid=str(object_id), printable='1',
                             transform=f'{rotation} {x} {y} {stat["dimensions_mm"][2]/2}')
        item.set(f'{{{PROD}}}UUID', str(uuid.uuid4()))
        ET.SubElement(relationships, 'Relationship', Target='/'+object_file, Id=f'rel-{index+1}',
                      Type='http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel')
        config = deepcopy(original_object); config.set('id', str(object_id))
        config.find("metadata[@key='name']").set('value', label)
        config.find('metadata[@face_count]').set('face_count', str(stat['triangles']))
        part = config.find('part'); part.set('id', str(mesh_id)); part.set('uuid', str(uuid.uuid4()))
        for metadata in part.findall('metadata'):
            key = metadata.get('key')
            if key in ('name', 'source_file'): metadata.set('value', name+'.stl')
            elif key == 'matrix': metadata.set('value', f'1 0 0 {center[0]} 0 1 0 {center[1]} 0 0 1 {center[2]} 0 0 0 1')
            elif key in ('source_offset_x', 'source_offset_y', 'source_offset_z'):
                metadata.set('value', str(center['xyz'.index(key[-1])]))
        part.find('mesh_stat').set('face_count', str(stat['triangles']))
        settings.append(config); plate_objects[plate].append(object_id)
        dimensions = stat['dimensions_mm'][:2]
        if angle == 90: dimensions = dimensions[::-1]
        local_x = x - (plate-1)*420
        low = [local_x-dimensions[0]/2-8, y-dimensions[1]/2-8]
        high = [local_x+dimensions[0]/2+8, y+dimensions[1]/2+8]
        assert low[0] >= 0 and low[1] >= 0 and high[0] <= 325 and high[1] <= 320, f'Outside H2D single-nozzle bed: {label}'
        bounds.append({'part': label, 'plate': plate, 'bounds_with_8mm_brim': [low, high]})
    for number, objects in plate_objects.items():
        plate = deepcopy(original_plate)
        for item in list(plate):
            if item.tag == 'model_instance': plate.remove(item)
        for metadata in plate.findall('metadata'):
            key = metadata.get('key')
            if key == 'plater_id': metadata.set('value', str(number))
            elif key == 'plater_name': metadata.set('value', 'Corpo e traverse' if number == 1 else 'Fondo, vassoio e provini')
            elif key in ('thumbnail_file','thumbnail_no_light_file','top_file','pick_file'):
                metadata.set('value', metadata.get('value').replace('_1.', f'_{number}.'))
        for oid in objects:
            instance = ET.SubElement(plate, 'model_instance')
            for key, value in [('object_id',oid),('instance_id',0),('identify_id',100+oid)]:
                ET.SubElement(instance,'metadata',key=key,value=str(value))
        settings.append(plate)
    ET.SubElement(settings,'assemble')
    package['3D/3dmodel.model'] = xml(model)
    package['3D/_rels/3dmodel.model.rels'] = xml(relationships)
    package['Metadata/model_settings.config'] = xml(settings)
    profile = json.loads(package['Metadata/project_settings.config'])
    assert profile['printer_settings_id'] == 'Bambu Lab H2D 0.4 nozzle'
    package['Metadata/project_settings.config'] = json.dumps(profile).encode()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(args.output,'w',zipfile.ZIP_DEFLATED) as archive:
        for name,data in package.items(): archive.writestr(name,data)
    validation = {'revision':'V3','models':list(report.values()),'plate_count':2,'object_count':len(layout),
        'printer':'Bambu Lab H2D, singolo ugello 325x320x325','placement':bounds,
        'power_bay_max_assembly_mm':[180,46,44],'display_stack_mm':[239,147,30],
        'case_mm':[300,219,106],'front_border_all_sides_mm':39,'power_tray_removable':True,'power_supply_physical_fit_verified':False,
        'physical_fit_verified':False,'thermal_verified':False,'sliced':False,'native_3mf':False,
        'nested_parts':'Only coupons inside rear access opening. Tray separate from frame; no mesh overlap.'}
    (ROOT/'validation.json').write_text(json.dumps(validation,indent=2)+'\n')
    print(json.dumps({'models':validation['models'],'input_3mf':str(args.output)},indent=2))


if __name__ == '__main__':
    main()
