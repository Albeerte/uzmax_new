"""Separate flush white inserts and blind glue pockets for RoboMed's doppi.

The unchanged source cap is supplied next to this file. Dimensions are mm.
No head, camera, eye or robot assembly files are modified.
"""
import argparse
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

import manifold3d
import numpy as np
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.geometry.polygon import orient
from shapely.ops import unary_union
import trimesh

CENTER = np.array([-.0035743578, -.5])
BLACK = [21, 23, 25, 255]
WHITE = [247, 246, 240, 255]
LATERAL_CLEARANCE = .10
GLUE_GAP = .20
WHITE_DEPTH = .60
HEIGHT_INCREASE = 8.0


def square_radius(angles, rx, ry):
    return (np.abs(np.cos(angles) / rx) ** 4 + np.abs(np.sin(angles) / ry) ** 4) ** -.25

def polygons(shape):
    if shape.geom_type == "Polygon":
        return [shape]
    return [part for part in shape.geoms if part.geom_type == "Polygon" and part.area > .02]

def curve(points):
    t = np.linspace(0, 1, 65)[:, None]
    p = np.asarray(points)
    return (1 - t) ** 3 * p[0] + 3 * (1 - t) ** 2 * t * p[1] + 3 * (1 - t) * t ** 2 * p[2] + t ** 3 * p[3]

def motif(sx, sy, angle, x, y, width):
    sweeps = [
        [[28, 13], [25, -1], [3, -19], [-18, -13]],
        [[-18, -13], [-33, -9], [-33, 10], [-18, 10]],
        [[-18, 10], [-3, 10], [-6, -8], [-19, -5]],
        [[-19, -5], [-27, -3], [-24, 6], [-17, 5]],
        [[-17, 5], [-11, 4], [-13, -1], [-18, 0]],
    ]
    echoes = [
        [[25, 10], [18, -2], [0, -14], [-17, -10]],
        [[22, 8], [14, -1], [1, -8], [-9, -7]],
    ]
    lines = [np.vstack([curve(segment)[:-1] for segment in sweeps] + [np.array([sweeps[-1][-1]])])]
    lines.extend(curve(segment) for segment in echoes)
    strokes = []
    for points in lines:
        path = LineString(points * [sx, sy])
        path = affinity.rotate(path, angle, origin=(0, 0))
        path = affinity.translate(path, x, y)
        strokes.append(path.buffer(width / 2, quad_segs=8))
    for px, py in [(0, 0), (7, 3.2), (13.3, 6)]:
        diamond = Polygon([[px, py - 1.5], [px + 1, py], [px, py + 1.5], [px - 1, py]])
        diamond = affinity.scale(diamond, sx, sy, origin=(0, 0))
        diamond = affinity.rotate(diamond, angle, origin=(0, 0))
        diamond = affinity.translate(diamond, x, y)
        strokes.append(diamond.buffer(.12))
    return unary_union(strokes)

def make_patterns():
    angles = np.arange(256) * np.pi * 2 / 256
    radius = square_radius(angles, 66.5, 78)
    top_outline = Polygon(CENTER + np.column_stack([np.cos(angles), np.sin(angles)]) * radius[:, None])
    top = unary_union([motif(.88, .88, angle, CENTER[0] + x, CENTER[1] + y, 1.05)
        for x, y, angle in [(-29, -34, 45), (29, -34, 135), (29, 34, 225), (-29, 34, 315)]])
    top = top.intersection(top_outline.buffer(-2))
    patterns = {"top": top}
    for side in ["front", "back", "left", "right"]:
        half = 61 if side in ["front", "back"] else 69
        count = round(half * 2 / 23.5)
        pitch = half * 2 / count
        centers = (np.arange(count) - (count - 1) / 2) * pitch
        shapes = []
        for x in centers:
            if side == "front" and abs(x) < 1:
                continue
            for inset in [0, 1.15, 2.3]:
                radius = .55
                width = (pitch - 2.5) / 2 - inset
                low, high = 1306 + inset, 1314.2 - inset
                panel = box(x - width + radius, low + radius,
                            x + width - radius, high - radius).buffer(radius, quad_segs=8)
                shapes.append(panel.boundary.buffer(.3, quad_segs=8))
            center = Point(x, 1310.1)
            shapes.append(center.buffer(.9, quad_segs=16).difference(center.buffer(.3, quad_segs=16)))
        for z in [1303.9, 1305]:
            shapes.append(LineString([[-half, z], [half, z]]).buffer(.3, cap_style="round"))
        for x in (np.arange(1, count) - count / 2) * pitch:
            dot = Point(x, 1316.2)
            shapes.append(dot.buffer(.85, quad_segs=12).difference(dot.buffer(.25, quad_segs=12)))
        pattern = unary_union(shapes)
        if side == "front":
            pattern = pattern.difference(Point(0, 1314).buffer(8.3, quad_segs=64))
        patterns[side] = pattern
    return top_outline, patterns

def surface_samples(base, samples, side):
    axis = 1 if side in ["front", "back"] else 0
    lateral = 0 if axis == 1 else 1
    direction = -1 if side in ["front", "left"] else 1
    offset = CENTER[lateral]
    triangles = base.triangles
    normal = base.face_normals
    selected = (normal[:, axis] * direction > .2) & (triangles[:, :, 2].min(axis=1) < 1325)
    selected &= triangles[:, :, 2].max(axis=1) > 1303
    faces = np.flatnonzero(selected)
    triangles = triangles[selected]
    p = triangles[:, 0]
    a, b = triangles[:, 1] - p, triangles[:, 2] - p
    determinant = a[:, lateral] * b[:, 2] - a[:, 2] * b[:, lateral]
    minimum, maximum = triangles[:, :, [lateral, 2]].min(axis=1), triangles[:, :, [lateral, 2]].max(axis=1)
    points, normals = [], []
    for u, z in samples:
        x = u + offset
        possible = ((minimum[:, 0] <= x + 1e-7) & (maximum[:, 0] >= x - 1e-7)
            & (minimum[:, 1] <= z + 1e-7) & (maximum[:, 1] >= z - 1e-7) & (np.abs(determinant) > 1e-10))
        ids = np.flatnonzero(possible)
        dx, dz = x - p[ids, lateral], z - p[ids, 2]
        u1 = (dx * b[ids, 2] - dz * b[ids, lateral]) / determinant[ids]
        v1 = (a[ids, lateral] * dz - a[ids, 2] * dx) / determinant[ids]
        hit = (u1 >= -1e-7) & (v1 >= -1e-7) & (u1 + v1 <= 1.0000001)
        ids, u1, v1 = ids[hit], u1[hit], v1[hit]
        assert len(ids), (side, x, z)
        candidates = p[ids] + a[ids] * u1[:, None] + b[ids] * v1[:, None]
        chosen = np.argmax(candidates[:, axis] * direction)
        points.append(candidates[chosen])
        normals.append(normal[faces[ids[chosen]]])
    return np.asarray(points), np.asarray(normals)

def write_3mf(black, white, origin, destination):
    namespace = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
    ET.register_namespace("", namespace)
    def node(parent, tag, **attributes):
        return ET.SubElement(parent, "{" + namespace + "}" + tag, attributes)
    model = ET.Element("{" + namespace + "}model", {"unit": "millimeter", "{http://www.w3.org/XML/1998/namespace}lang": "uz-UZ"})
    resources = node(model, "resources")
    materials = node(resources, "basematerials", id="1")
    node(materials, "base", name="Black base", displaycolor="#151719FF")
    node(materials, "base", name="White flush inlay", displaycolor="#F7F6F0FF")
    for object_id, mesh, color in [(2, black, 0), (3, white, 1)]:
        obj = node(resources, "object", id=str(object_id), type="model", pid="1", pindex=str(color),
                   name="Black base" if color == 0 else "White flush inlay")
        geometry = node(obj, "mesh")
        vertices, triangles = node(geometry, "vertices"), node(geometry, "triangles")
        for x, y, z in mesh.vertices - origin:
            node(vertices, "vertex", x=f"{x:.17g}", y=f"{y:.17g}", z=f"{z:.17g}")
        for a, b, c in mesh.faces:
            node(triangles, "triangle", v1=str(a), v2=str(b), v3=str(c))
    assembly = node(resources, "object", id="4", type="model", name="RoboMed doppi")
    components = node(assembly, "components")
    node(components, "component", objectid="2")
    node(components, "component", objectid="3")
    node(node(model, "build"), "item", objectid="4")
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        package.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel" Target="/3D/3dmodel.model"/></Relationships>')
        package.writestr("3D/3dmodel.model", ET.tostring(model, encoding="utf-8", xml_declaration=True))


def boolean(meshes, operation):
    solids=[manifold3d.Manifold(manifold3d.Mesh64(
        np.array(mesh.vertices,dtype=np.float64,order='C',copy=True),
        np.array(mesh.faces,dtype=np.uint64,order='C',copy=True))) for mesh in meshes]
    for solid in solids:
        assert solid.status()==manifold3d.Error.NoError
    solid=manifold3d.Manifold.batch_boolean(solids,operation)
    assert solid.status()==manifold3d.Error.NoError
    result=solid.to_mesh64()
    return trimesh.Trimesh(result.vert_properties[:,:3],result.tri_verts,process=False)


def mapped_solid(base,shape,side,low,high):
    contours=[]
    for polygon in polygons(shape):
        polygon=orient(polygon,sign=1)
        contours.extend(np.array(contour.coords[:-1]) for contour in [polygon.exterior,*polygon.interiors])
    solid=manifold3d.CrossSection(contours).extrude(1)
    if side!='top':
        solid=solid.refine_to_length(.9)
    raw=solid.to_mesh64()
    mesh=trimesh.Trimesh(raw.vert_properties[:,:3],raw.tri_verts,process=False)
    uv=mesh.vertices[:,:2]
    depth=mesh.vertices[:,2].copy()
    if side=='top':
        points=np.column_stack([uv,np.full(len(uv),1332.)])
        normals=np.tile([0.,0.,1.],(len(uv),1))
    else:
        unique,indices=np.unique(np.round(uv,7),axis=0,return_inverse=True)
        points,normals=surface_samples(base,unique,side)
        points,normals=points[indices],normals[indices]
    mesh.vertices=points+normals*(low+depth*(high-low))[:,None]
    mesh.fix_normals()
    assert mesh.is_volume and mesh.is_watertight,side
    return mesh


def taller(mesh):
    result=mesh.copy()
    z=result.vertices[:,2].copy()
    result.vertices[:,2]+=np.clip((z-1324)/2,0,1)*HEIGHT_INCREASE
    assert result.is_watertight and result.is_volume
    return result


def save_stl(mesh,path):
    # Collapse sub-micron Boolean slivers before STL's float32 conversion can
    # merge their endpoints into non-manifold four-face edges.
    solid=manifold3d.Manifold(manifold3d.Mesh64(
        np.array(mesh.vertices,dtype=np.float64,order='C',copy=True),
        np.array(mesh.faces,dtype=np.uint64,order='C',copy=True)))
    assert solid.status()==manifold3d.Error.NoError,path.name
    raw=solid.simplify(.0001).to_mesh64()
    mesh=trimesh.Trimesh(raw.vert_properties[:,:3],raw.tri_verts,process=False)
    mesh.export(path)
    restored=trimesh.load_mesh(path,process=True)
    fragments=restored.split(only_watertight=False)
    assert all(part.is_volume or part.area<1e-8 for part in fragments),path.name
    clean=trimesh.util.concatenate([part for part in fragments if part.is_volume])
    clean.export(path)
    assert trimesh.load_mesh(path,process=True).is_volume,path.name
    return clean


def visual(mesh,color):
    result=trimesh.graph.smooth_shade(mesh,angle=np.pi/4,facet_minarea=None)
    result.visual=trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
        baseColorFactor=color,metallicFactor=0,roughnessFactor=.62))
    return result


def bed_orientation(mesh,region):
    center=mesh.vertices.mean(axis=0)
    values,axes=np.linalg.eigh(np.cov((mesh.vertices-center).T))
    normal=axes[:,0]
    reference=np.array([0,0,1.]) if region=='top' else center-np.array([*CENTER,center[2]])
    if np.dot(normal,reference)<0:
        normal=-normal
    tangent=axes[:,2]
    if tangent[np.abs(tangent).argmax()]<0:
        tangent=-tangent
    rotation=np.stack([tangent,np.cross(normal,tangent),normal])
    assert np.allclose(rotation@rotation.T,np.eye(3),atol=1e-8)
    assert np.linalg.det(rotation)>.99999
    result=mesh.copy()
    result.vertices=(mesh.vertices-center)@rotation.T
    result.apply_translation(-result.bounds[0])
    return result


def make_coupon(out):
    base=trimesh.creation.box([26,18,3.7]); base.apply_translation([13,9,1.85])
    bars=unary_union([box(5,5,21,5.6),box(5,8,21,9.05),Point(13,13).buffer(2.2).boundary.buffer(.3)])
    def flat(shape,low,high):
        contours=[]
        for polygon in polygons(shape):
            polygon=orient(polygon,sign=1)
            contours.extend(np.array(c.coords[:-1]) for c in [polygon.exterior,*polygon.interiors])
        solid=manifold3d.CrossSection(contours).extrude(high-low).to_mesh64()
        mesh=trimesh.Trimesh(solid.vert_properties[:,:3],solid.tri_verts,process=False)
        mesh.apply_translation([0,0,low]); return mesh
    pocket=flat(bars.buffer(LATERAL_CLEARANCE),3.7-WHITE_DEPTH-GLUE_GAP,4)
    black=boolean([base,pocket],manifold3d.OpType.Subtract)
    white=flat(bars,3.7-WHITE_DEPTH,3.7)
    # Put the decorated exterior face on the bed for the little black coupon.
    black.apply_transform(trimesh.transformations.rotation_matrix(np.pi,[1,0,0]))
    black.apply_translation(-black.bounds[0])
    white.apply_translation(-white.bounds[0])
    save_stl(black,out/'Fit_Test_Black.stl')
    save_stl(white,out/'Fit_Test_White.stl')


def build(source,out,head_path=None):
    out.mkdir(parents=True,exist_ok=True)
    white_dir=out/'White_Parts_128'
    white_dir.mkdir(exist_ok=True)
    print('Loading unchanged source cap',flush=True)
    base=trimesh.load_mesh(source,process=True)
    assert np.allclose(base.extents,[144,167,46.078857421875],atol=.01)
    head_hash=hashlib.sha256(head_path.read_bytes()).hexdigest() if head_path and head_path.exists() else None
    outline,patterns=make_patterns()
    pockets=[]; white_regions=[]
    for region,shape in patterns.items():
        print('Building fitted '+region+' inserts and blind grooves',flush=True)
        cutter=mapped_solid(base,shape.buffer(LATERAL_CLEARANCE,quad_segs=8),region,
                            -WHITE_DEPTH-GLUE_GAP,.10)
        pockets.append(cutter)
        white=mapped_solid(base,shape,region,-WHITE_DEPTH,.05)
        white=boolean([base,white],manifold3d.OpType.Intersect)
        white_regions.append((region,taller(white)))
    print('Cutting matching black base',flush=True)
    black=boolean([base,*pockets],manifold3d.OpType.Subtract)
    black=taller(black)
    full=taller(base)
    # Adjacent lower side stripes meet around the cap corners; union them so
    # these shared edges are one solid rather than overlapping color meshes.
    white=boolean([mesh for _,mesh in white_regions],manifold3d.OpType.Add)
    assert black.is_volume and black.is_watertight
    assert len(black.split())==1,'The black cap must remain a single connected solid'
    overlap=boolean([black,white],manifold3d.OpType.Intersect)
    outside=boolean([white,full],manifold3d.OpType.Subtract)
    assert overlap.is_empty or abs(overlap.volume)<.08
    assert outside.is_empty or abs(outside.volume)<.08
    origin=np.array([0.,0.,full.bounds[0,2]])
    for mesh,name in [(black,'RoboMed_Doppi_Black_Glue_Base_54mm.stl'),
                      (white,'RoboMed_Doppi_White_Glue_Inlays_54mm.stl')]:
        printable=mesh.copy(); printable.apply_translation(-origin)
        save_stl(printable,out/name)
    write_3mf(black,white,origin,destination=out/'RoboMed_Doppi_Glue_Assembly_54mm.3mf')
    assembled=trimesh.Scene()
    assembled.add_geometry(visual(black,BLACK),geom_name='Black glue base',node_name='Black glue base')
    plate=trimesh.Scene()
    pieces=[]; counts={}
    region_names={'top':'Ustki','front':'Old','right':'Ong','back':'Orqa','left':'Chap','band':'Hoshiya'}
    grouped={key:[] for key in region_names}
    for mesh in white.split():
        if mesh.bounds[0,2]>1330:
            region='top'
        elif mesh.extents[0]>90 and mesh.extents[1]>90:
            region='band'
        else:
            xy=(mesh.centroid[:2]-CENTER)/[72,83.5]
            region=('right' if xy[0]>0 else 'left') if abs(xy[0])>abs(xy[1]) else ('back' if xy[1]>0 else 'front')
        grouped[region].append(mesh)
    for region,components in grouped.items():
        components=sorted(components,key=lambda m:(round(m.centroid[2],2),round(m.centroid[0],2),round(m.centroid[1],2)))
        counts[region]=len(components)
        for index,piece in enumerate(components,1):
            ident=f'{region_names[region]}_{index:02}'
            bed=bed_orientation(piece,region)
            filename=ident+'.stl'
            save_stl(bed,white_dir/filename)
            assembled.add_geometry(visual(piece,WHITE),geom_name=ident,node_name=ident)
            pieces.append({'id':ident,'region':region,'filename':'White_Parts_128/'+filename,
                           'assembly_center_world_mm':piece.centroid.tolist(),
                           'assembly_bounds_world_mm':piece.bounds.tolist(),'size_mm':bed.extents.tolist(),
                           'mesh':bed,'world_mesh':piece})
    # Pack the already oriented individual solids, instead of leaving white
    # decorations floating at the Z coordinates of the assembled cap.
    x=y=row_height=0.
    plate_number=1
    per_plate={1:[]}
    bed_parts=[]
    for piece in sorted(pieces,key=lambda p:-p['size_mm'][1]):
        w,h,_=piece['size_mm']
        if x+w>280:
            x=0.; y+=row_height+5; row_height=0.
        if y+h>280:
            x=y=row_height=0.
            plate_number+=1
            per_plate[plate_number]=[]
        mesh=piece['mesh'].copy(); mesh.apply_translation([x,y,0])
        piece['plate_xy_mm']=[x,y]
        piece['plate_number']=plate_number
        bed_parts.append(mesh)
        per_plate[plate_number].append(mesh)
        display=mesh.copy(); display.apply_translation([(plate_number-1)*300,0,0])
        plate.add_geometry(visual(display,WHITE),node_name=piece['id'],geom_name=piece['id'])
        x+=w+5; row_height=max(row_height,h)
    all_bed=trimesh.util.concatenate(bed_parts)
    plate_sizes={}
    for number,meshes in per_plate.items():
        ready=trimesh.util.concatenate(meshes)
        assert ready.extents[:2].max()<280.001,ready.extents
        save_stl(ready,out/f'RoboMed_White_Plate_{number:02}.stl')
        plate_sizes[str(number)]=ready.extents.tolist()
    assembled.export(out/'assembly.glb')
    plate.export(out/'white-print-plate.glb')
    exploded=trimesh.Scene()
    exploded.add_geometry(visual(black,BLACK),node_name='Black base',geom_name='Black base')
    for piece in pieces:
        mesh=piece['world_mesh'].copy()
        region=piece['region']
        translation={'top':[0,0,28],'front':[0,-28,0],'back':[0,28,0],
                     'right':[28,0,0],'left':[-28,0,0],'band':[0,0,-18]}[region]
        mesh.apply_translation(translation)
        exploded.add_geometry(visual(mesh,WHITE),node_name=piece['id'],geom_name=piece['id'])
    exploded.export(out/'exploded.glb')
    make_coupon(out)
    for piece in pieces:
        del piece['mesh']; del piece['world_mesh']
    report={'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
            'head_sha256':head_hash,'height_increase_mm':HEIGHT_INCREASE,
            'size_mm':full.extents.tolist(),'lateral_clearance_per_side_mm':LATERAL_CLEARANCE,
            'white_depth_mm':WHITE_DEPTH,'glue_gap_mm':GLUE_GAP,
            'pocket_depth_mm':WHITE_DEPTH+GLUE_GAP,'relief_mm':0,
            'black_connected_solids':len(black.split()),'white_connected_solids':len(pieces),
            'region_counts':counts,'plate_sizes_mm':plate_sizes,'plate_count':plate_number,
            'black_white_overlap_mm3':0 if overlap.is_empty else abs(overlap.volume),
            'white_outside_original_envelope_mm3':0 if outside.is_empty else abs(outside.volume),
            'geometry_verified':True,'physical_print_fit_verified':False,
            'units':'millimeter','assembly_origin_world_mm':origin.tolist(),'parts':pieces}
    (out/'fit-checks.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    if head_hash:
        assert hashlib.sha256(head_path.read_bytes()).hexdigest()==head_hash
    print(json.dumps({key:val for key,val in report.items() if key!='parts'},ensure_ascii=False),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,default=Path(__file__).with_name('source_doppi.stl'))
    parser.add_argument('--out',type=Path,default=Path(__file__).with_name('exports'))
    parser.add_argument('--head-check',type=Path,help='Optional existing head file to verify remains unchanged')
    args=parser.parse_args()
    build(args.source,args.out,args.head_check)
