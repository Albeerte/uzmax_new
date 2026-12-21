"""Check exported connected solids, cap envelope, sensor and assembly package."""
import argparse
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

import manifold3d
import numpy as np
import trimesh

from build_flat_doppi import boolean,taller,CENTER,BACK_RELIEF


def verify_formed_reference(folder,head=None):
    report=json.loads((folder/'one-piece-checks.json').read_text(encoding='utf-8'))
    meshes={}
    for key,name in [('white','RoboMed_Doppi_White_ONE_PIECE_54mm.stl'),
                     ('black','RoboMed_Doppi_Black_ONE_PIECE_Base_54mm.stl')]:
        mesh=trimesh.load_mesh(folder/name,process=True)
        assert mesh.is_volume and mesh.is_watertight,(key,'Not a printable closed volume')
        assert len(mesh.split())==1,(key,'Must be one physically connected solid')
        meshes[key]=mesh
    white,black=meshes['white'],meshes['black']
    assert np.allclose(black.extents,[144,166.99961853,54.07885742],atol=.001)
    overlap=boolean([black,white],manifold3d.OpType.Intersect)
    overlap_volume=0. if overlap.is_empty else abs(overlap.volume)
    assert overlap_volume<.08,overlap_volume
    source=Path(__file__).with_name('source_doppi.stl')
    assert hashlib.sha256(source.read_bytes()).hexdigest()==report['source_sha256']
    envelope=taller(trimesh.load_mesh(source,process=True))
    origin=np.array(report['assembly_origin_world_mm'])
    envelope.apply_translation(-origin)
    protrusion={}
    for key,mesh in meshes.items():
        outside=boolean([mesh,envelope],manifold3d.OpType.Subtract)
        max_distance=0.
        if not outside.is_empty:
            _,distance,_=trimesh.proximity.closest_point(envelope,outside.vertices)
            max_distance=float(distance.max())
        assert max_distance<.0002,(key,max_distance)
        protrusion[key]=max_distance
    # All white joins except the intended rear relief are physically connected.
    relief=trimesh.creation.box([BACK_RELIEF-.4,14,19])
    relief.apply_translation([CENTER[0],82,1310-origin[2]])
    gap=boolean([white,relief],manifold3d.OpType.Intersect)
    assert gap.is_empty or abs(gap.volume)<.001,'Rear assembly relief is obstructed'
    for name in ['White_ONE_PIECE_Print_Orientation.stl','Black_Base_Print_Orientation.stl',
                 'Fit_Test_White_One_Piece.stl','Fit_Test_Black.stl']:
        mesh=trimesh.load_mesh(folder/name,process=True)
        assert mesh.is_volume and mesh.is_watertight
        assert len(mesh.split())==1
        assert abs(mesh.bounds[0,2])<.0001
        assert mesh.extents[:2].max()<280
    probe=trimesh.creation.cylinder(6.5,30,sections=96)
    probe.apply_transform(trimesh.transformations.rotation_matrix(np.pi/2,[1,0,0]))
    probe.apply_translation([CENTER[0],-80,1314-origin[2]])
    original_rim=boolean([envelope,probe],manifold3d.OpType.Intersect)
    lost=boolean([original_rim,black],manifold3d.OpType.Subtract)
    assert lost.is_empty or abs(lost.volume)<.01,'Thermal sensor rim changed'
    with zipfile.ZipFile(folder/'RoboMed_Doppi_Two_Parts_54mm.3mf') as package:
        assert package.testzip() is None
        root=ET.fromstring(package.read('3D/3dmodel.model'))
        ns={'m':'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'}
        assert root.attrib['unit']=='millimeter'
        assert len(root.findall('m:resources/m:object',ns))==3
        assert len(root.findall('m:resources/m:object/m:components/m:component',ns))==2
    if head:
        assert hashlib.sha256(head.read_bytes()).hexdigest()==report['head_sha256']
    result={'exported_white_connected_solids':1,'exported_black_connected_solids':1,
            'overlap_mm3':overlap_volume,'maximum_protrusion_mm':protrusion,
            'rear_relief_open':True,'sensor_rim_preserved':True,
            'head_file_unchanged':bool(head),'print_orientation_verified':True,
            'physical_print_fit_verified':False,'passed':True}
    (folder/'export-validation.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result))


def verify_flat(folder,head=None):
    verify_formed_reference(folder,head)
    metadata=json.loads((folder/'flat-checks.json').read_text(encoding='utf-8'))
    white=trimesh.load_mesh(folder/'RoboMed_White_FLAT_ONE_PIECE.stl',process=True)
    assert white.is_watertight and white.is_volume
    assert len(white.split())==1,'Flat white must be physically one piece'
    z=np.unique(white.vertices[:,2])
    assert len(z)==2 and np.allclose(z,[0,.6],atol=1e-7),z
    assert abs(white.bounds[0,2])<1e-8
    assert white.extents[:2].max()<280
    # A genuinely flat constant-thickness solid has only horizontal caps and
    # vertical walls. This rejects merely rotating the old curved cage.
    normals=np.abs(white.face_normals[:,2])
    assert np.all((normals<1e-6)|(normals>1-1e-6))
    black=trimesh.load_mesh(folder/'RoboMed_Black_Base_For_FLAT_Net.stl',process=True)
    assert black.is_volume and len(black.split())==1
    result={'white_connected_solids':1,'white_is_completely_flat':True,
            'z_levels_mm':z.tolist(),'footprint_mm':white.extents[:2].tolist(),
            'thickness_mm':float(white.extents[2]),'black_connected_solids':1,
            'forming_required_for_installation':True,'physical_forming_fit_verified':False,
            'passed':True}
    (folder/'flat-export-validation.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('--head-check',type=Path)
    a=p.parse_args()
    verify_flat(a.folder,a.head_check)
