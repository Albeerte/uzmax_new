"""Validate the exported glue kit, not just the pre-export construction meshes."""
import argparse
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

import manifold3d
import numpy as np
import trimesh

from build_glue_doppi import boolean,taller


def verify(folder):
    report=json.loads((folder/'fit-checks.json').read_text(encoding='utf-8'))
    black=trimesh.load_mesh(folder/'RoboMed_Doppi_Black_Glue_Base_54mm.stl',process=True)
    white=trimesh.load_mesh(folder/'RoboMed_Doppi_White_Glue_Inlays_54mm.stl',process=True)
    assert black.is_volume and black.is_watertight and len(black.split())==1
    assert white.is_volume and white.is_watertight
    assert len(white.split())==report['white_connected_solids']==128
    assert np.allclose(black.extents,[144,166.99961853027344,54.078857421875],atol=.001)
    overlap=boolean([black,white],manifold3d.OpType.Intersect)
    assert overlap.is_empty or abs(overlap.volume)<.08
    source=Path(__file__).with_name('source_doppi.stl')
    assert hashlib.sha256(source.read_bytes()).hexdigest()==report['source_sha256']
    envelope=taller(trimesh.load_mesh(source,process=True))
    envelope.apply_translation(-np.array(report['assembly_origin_world_mm']))
    outside=boolean([white,envelope],manifold3d.OpType.Subtract)
    # A few-micron float32 rounding skin over thousands of square mm can
    # exceed an arbitrary volume cutoff. Check protrusion distance instead.
    maximum_protrusion=0.
    if not outside.is_empty:
        _,distance,_=trimesh.proximity.closest_point(envelope,outside.vertices)
        maximum_protrusion=float(distance.max())
        assert maximum_protrusion<.00002
    individual_volume=0.
    for part in report['parts']:
        mesh=trimesh.load_mesh(folder/part['filename'],process=True)
        assert mesh.is_volume and mesh.is_watertight
        assert len(mesh.split())==1
        assert abs(mesh.bounds[0,2])<.0001
        individual_volume+=mesh.volume
    assert abs(individual_volume-white.volume)<.05
    for number in range(1,report['plate_count']+1):
        plate=trimesh.load_mesh(folder/f'RoboMed_White_Plate_{number:02}.stl',process=True)
        assert plate.is_watertight and plate.is_volume
        assert plate.extents[:2].max()<280.001
        expected=[p for p in report['parts'] if p['plate_number']==number]
        assert len(plate.split())==len(expected)
    for name in ['Fit_Test_Black.stl','Fit_Test_White.stl']:
        assert trimesh.load_mesh(folder/name,process=True).is_volume
    # The thermal opening and its immediate surrounding rim stay intact.
    check=trimesh.creation.cylinder(6.5,30,sections=96)
    check.apply_transform(trimesh.transformations.rotation_matrix(np.pi/2,[1,0,0]))
    check.apply_translation([-.0035743578,-80,1314-report['assembly_origin_world_mm'][2]])
    rim=boolean([envelope,check],manifold3d.OpType.Intersect)
    missing=boolean([rim,black],manifold3d.OpType.Subtract)
    assert missing.is_empty or abs(missing.volume)<.01
    ns={'m':'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'}
    with zipfile.ZipFile(folder/'RoboMed_Doppi_Glue_Assembly_54mm.3mf') as package:
        assert package.testzip() is None
        root=ET.fromstring(package.read('3D/3dmodel.model'))
        assert root.attrib['unit']=='millimeter'
        assert len(root.findall('m:resources/m:object',ns))==3
        assert len(root.findall('m:resources/m:object/m:components/m:component',ns))==2
    result={'exported_STL_verified':True,'black_solids':1,'white_parts':128,
            'plates':report['plate_count'],'thermal_port_preserved':True,
            'maximum_float32_protrusion_mm':maximum_protrusion,
            'physical_print_fit_verified':False}
    (folder/'export-validation.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    verify(parser.parse_args().folder)
