"""Produce vendor-neutral 3MF arrangements in mm, without slicer settings."""
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile,ZIP_DEFLATED
import numpy as np
import trimesh

root=Path(__file__).resolve().parent
def plate(name, positions):
    model=ET.Element('model',unit='millimeter',xmlns='http://schemas.microsoft.com/3dmanufacturing/core/2015/02')
    resources=ET.SubElement(model,'resources')
    build=ET.SubElement(model,'build')
    occupied=[]
    for i,(prefix,x,y) in enumerate(positions,1):
        path,=list((root/'print').glob(prefix+'*.stl'))
        stl=trimesh.load_mesh(path)
        assert stl.is_volume
        coords=stl.vertices-stl.bounds[0]+[x,y,0]
        lo,hi=coords.min(0),coords.max(0)
        for a,b in occupied:
            assert any((hi[:2]+4<=a[:2]) | (lo[:2]>=b[:2]+4))
        occupied.append((lo,hi))
        obj=ET.SubElement(resources,'object',id=str(i),name=path.stem,type='model')
        mesh=ET.SubElement(obj,'mesh')
        vertices=ET.SubElement(mesh,'vertices')
        for point in coords:
            ET.SubElement(vertices,'vertex',**dict(zip('xyz',map(str,point.tolist()))))
        triangles=ET.SubElement(mesh,'triangles')
        for face in stl.faces:
            ET.SubElement(triangles,'triangle',**dict(zip(('v1','v2','v3'),map(str,face.tolist()))))
        ET.SubElement(build,'item',objectid=str(i))
    with ZipFile(root/(name+'.3mf'),'w',compression=ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr('3D/3dmodel.model',ET.tostring(model,encoding="UTF-8",xml_declaration=True))
    print(name, np.max([b for a,b in occupied],axis=0) - np.min([a for a,b in occupied],axis=0))

plate('01-fit-first',[('T1',5,5),('T2',66,5),('03',106,5),('04',120,5)])
plate('02-main',[('01',7,7),('02',125,7),('03',125,84),('04',140,84),('05',155,84)])
