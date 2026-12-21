"""Validate the delivered separate flat ornaments and both matching caps."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import numpy as np
import trimesh
import manifold3d
from build_no_bridges import boolean,taller,CENTER,patterns_without_bridges


def verify(folder,head=None):
    metadata=json.loads((folder/'no-bridges-checks.json').read_text())
    source=Path(__file__).with_name('source_doppi.stl')
    assert hashlib.sha256(source.read_bytes()).hexdigest()==metadata['source_sha256']
    original=trimesh.load_mesh(source,process=True)
    source_shape=taller(original)
    origin=np.array(metadata['assembly_origin_world_mm'])
    source_shape.apply_translation(-origin)
    for part in metadata['white_parts']:
        mesh=trimesh.load_mesh(folder/part['filename'],process=True)
        assert mesh.is_volume and mesh.is_watertight and len(mesh.split())==1
        z=np.unique(mesh.vertices[:,2])
        assert len(z)==2 and np.allclose(z,[0,.6],atol=1e-7)
        assert mesh.extents[:2].max()<150
    plate=trimesh.load_mesh(folder/'White_All_5_Parts_Print_Plate.stl',process=True)
    assert plate.is_volume and len(plate.split())==5 and plate.extents[:2].max()<240
    shapes=patterns_without_bridges()
    for name in ['front','back','left','right']:
        assert shapes[name].bounds[3]<1318
    assert shapes['top'].bounds[2]-shapes['top'].bounds[0]<126
    black=trimesh.load_mesh(folder/'black_full_reference.stl',process=True)
    top_black=trimesh.load_mesh(folder/'black_top_reference.stl',process=True)
    for mesh in [black,top_black]:
        assert mesh.is_volume and mesh.is_watertight and len(mesh.split())==1
    whites={name:trimesh.load_mesh(folder/(name+'_reference.stl'),process=True) for name in shapes}
    max_overlap=0.
    for name,mesh in whites.items():
        assert mesh.is_volume and len(mesh.split())==1,name
        intersection=boolean([black,mesh],manifold3d.OpType.Intersect)
        max_overlap=max(max_overlap,0 if intersection.is_empty else abs(intersection.volume))
    assert max_overlap<.08,max_overlap
    white_white_overlap=0.
    for a,b in itertools.combinations(whites.values(),2):
        intersection=boolean([a,b],manifold3d.OpType.Intersect)
        white_white_overlap=max(white_white_overlap,0 if intersection.is_empty else abs(intersection.volume))
    assert white_white_overlap<.01,white_white_overlap
    # Every former vertical-bridge location must now retain its original wall.
    for x,y,dimensions in [(x,y,[4,30,2]) for x in [-44,44] for y in [-78,77]]+[
            (-71,-.5,[30,4,2]),(71,-.5,[30,4,2])]:
        probe=trimesh.creation.box(dimensions);probe.apply_translation([x,y,1321-origin[2]])
        wall=boolean([source_shape,probe],manifold3d.OpType.Intersect)
        lost=boolean([wall,black],manifold3d.OpType.Subtract)
        assert lost.is_empty or abs(lost.volume)<.01,'A long connector groove remains'
    # The optional top-only cap must have plain original sides everywhere
    # below the top engraving; no side or vertical-connector grooves.
    lower_box=trimesh.creation.box([200,200,53])
    lower_box.apply_translation([0,0,26.5])
    lower=boolean([source_shape,lower_box],manifold3d.OpType.Intersect)
    missing=boolean([lower,top_black],manifold3d.OpType.Subtract)
    assert missing.is_empty or abs(missing.volume)<.01,'Top-only cap has unexpected side grooves'
    for name in metadata['black_variants']:
        mesh=trimesh.load_mesh(folder/name,process=True)
        assert mesh.is_volume and len(mesh.split())==1 and abs(mesh.bounds[0,2])<.0001
    if head:
        assert hashlib.sha256(head.read_bytes()).hexdigest()==metadata['head_sha256']
    result={'passed':True,'flat_white_parts':5,'top_is_one_connected_part':True,
            'long_bridges_removed':True,'bridge_grooves_removed':True,'top_only_sides_plain':True,
            'max_formed_white_black_overlap_mm3':max_overlap,'head_unchanged':bool(head),
            'max_formed_white_white_overlap_mm3':white_white_overlap,
            'physical_print_fit_verified':False}
    (folder/'export-validation.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--head-check',type=Path)
    args=parser.parse_args();verify(args.folder,args.head_check)
