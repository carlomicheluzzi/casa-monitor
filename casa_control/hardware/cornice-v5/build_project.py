"""Validate the two meshes and export separate, printer-neutral 3MF models."""
import json,struct,zipfile,hashlib
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np
ROOT=Path(__file__).resolve().parent
CORE='http://schemas.microsoft.com/3dmanufacturing/core/2015/02'
ET.register_namespace('',CORE)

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
    parent=np.arange(len(vertices))
    def root(i):
        while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
        return i
    for a,b in edges:
        a,b=root(a),root(b)
        if a!=b:parent[a]=b
    components=len({root(i) for i in range(len(vertices))})
    assert components==1, f'Disconnected mesh: {name}'
    assert max(dimensions[:2])+4<=256, '256mm bed exceeded with 2mm brim'
    return vertices-center, faces, center, {'part': name, 'dimensions_mm': dimensions.round(3).tolist(),
        'triangles': count, 'nonmanifold_edges': nonmanifold, 'connected_components':components, 'volume_cm3': round(volume/1000, 2)}



def main():
    stats=[]
    for name in ('cornice','coperchio'):
        vertices,faces,center,stat=mesh(name);stats.append(stat)
        # Preserve mm scale and orient exactly like the STL, lying on the bed.
        vertices[:,2]+=stat['dimensions_mm'][2]/2
        vertices[:,:2]+=128
        model=ET.Element(f'{{{CORE}}}model',unit='millimeter',attrib={'xml:lang':'it-IT'})
        ET.SubElement(model,f'{{{CORE}}}metadata',name='Title').text=f'Casa Control V5 / {name} / piatto 256 mm'
        resources=ET.SubElement(model,f'{{{CORE}}}resources');obj=ET.SubElement(resources,f'{{{CORE}}}object',id='1',type='model',name=name)
        meshxml=ET.SubElement(obj,f'{{{CORE}}}mesh');vs=ET.SubElement(meshxml,f'{{{CORE}}}vertices');ts=ET.SubElement(meshxml,f'{{{CORE}}}triangles')
        for v in vertices:ET.SubElement(vs,f'{{{CORE}}}vertex',{a:f'{n:.5f}' for a,n in zip('xyz',v)})
        for f in faces:ET.SubElement(ts,f'{{{CORE}}}triangle',{f'v{n+1}':str(int(v)) for n,v in enumerate(f)})
        build=ET.SubElement(model,f'{{{CORE}}}build');ET.SubElement(build,f'{{{CORE}}}item',objectid='1')
        with zipfile.ZipFile(ROOT/f'{name}-256mm.3mf','w',zipfile.ZIP_DEFLATED) as z:
            z.writestr('3D/3dmodel.model',ET.tostring(model,encoding='utf-8',xml_declaration=True))
            z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
            z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
    report={'revision':'V5','models':stats,'case_assembled_mm':[250,169,50],'front_border_all_sides_mm':14,'display_glass_mm':[239,147,5],'seat_mm':[239.8,147.8],'window_mm':[222,141],'max_bed_mm':[256,256],'brim_mm':2,'brim_outer_bounds_mm':[254,173],'rear_cable_window_mm':[110,70],'wall_keyhole_spacing_mm':190,'cover_screws':'4 x M3x8 countersunk + 4 short M3 inserts','physical_fit_verified':False,'power_supply_physical_fit_verified':False,'thermal_verified':False,'printer_profile':'none; choose actual printer in slicer','sliced':False}
    (ROOT/'validation.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__':main()
