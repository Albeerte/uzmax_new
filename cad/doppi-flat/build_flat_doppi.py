"""A genuinely flat connected white net and a matching black doppi cap.

Visible fine connecting lines join the traditional ornament. A rear relief
in the side band helps installation. Physical print/assembly remains untested.
All dimensions are mm. Side wings require forming for installation; the
formed assembly is a reference, not the white printing file. The source head
and previous kits are never modified.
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
from shapely.ops import unary_union, nearest_points
import trimesh

CENTER=np.array([-.0035743578,-.5])
BLACK=[21,23,25,255]
WHITE=[247,246,240,255]
HEIGHT_INCREASE=8.
WHITE_DEPTH=.6
SIDE_CLEARANCE=.15
GLUE_GAP=.2
LINK_WIDTH=.95
BORDER_WIDTH=1.3
RAIL_WIDTH=1.6
BACK_RELIEF=3.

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
    selected = (normal[:, axis] * direction > .2) & (triangles[:, :, 2].min(axis=1) <= 1332)
    selected &= triangles[:, :, 2].max(axis=1) > 1300
    faces = np.flatnonzero(selected)
    triangles = triangles[selected]
    vertex_normals=np.array(base.vertex_normals,copy=True)
    source_faces=np.asarray(base.faces)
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
        # Interpolate vertex normals instead of jumping between flat face
        # normals. Offsetting a deep groove by discontinuous normals folds
        # its inner surface near the rounded cap corners.
        face_id=faces[ids[chosen]]
        weights=np.array([1-u1[chosen]-v1[chosen],u1[chosen],v1[chosen]])
        smooth_normal=weights@vertex_normals[source_faces[face_id]]
        normals.append(smooth_normal/np.linalg.norm(smooth_normal))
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
    assert all(part.is_volume or abs(part.volume)<.0001 for part in fragments),path.name
    clean=trimesh.util.concatenate([part for part in fragments if part.is_volume and part.volume>=.0001])
    clean.export(path)
    assert trimesh.load_mesh(path,process=True).is_volume,path.name
    return clean

def visual(mesh,color):
    result=trimesh.graph.smooth_shade(mesh,angle=np.pi/4,facet_minarea=None)
    result.visual=trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
        baseColorFactor=color,metallicFactor=0,roughnessFactor=.62))
    return result


def join_islands(shape,width=LINK_WIDTH,forbidden=None):
    """A short visible embroidery bridge joins every disconnected contour."""
    parts=polygons(shape)
    if len(parts)==1:
        return shape
    edges=[]
    for a in range(len(parts)):
        for b in range(a):
            start,end=nearest_points(parts[a],parts[b])
            bridge=LineString([start.coords[0],end.coords[0]]).buffer(width/2,quad_segs=8)
            if forbidden is not None and bridge.intersects(forbidden):
                continue
            edges.append((start.distance(end),a,b,bridge))
    parents=list(range(len(parts)))
    def root(i):
        while parents[i]!=i:
            parents[i]=parents[parents[i]]
            i=parents[i]
        return i
    links=[]
    for _,a,b,bridge in sorted(edges,key=lambda e:e[0]):
        ra,rb=root(a),root(b)
        if ra!=rb:
            parents[ra]=rb
            links.append(bridge)
    connected=unary_union([shape,*links])
    assert len(polygons(connected))==1,'Could not connect pattern without obstructing sensor'
    return connected


def connected_patterns(base):
    outline,patterns=make_patterns()
    border=outline.buffer(-4.2).boundary.buffer(BORDER_WIDTH/2,quad_segs=12)
    top=[border]
    for x,y,angle in [(-29,-34,45),(29,-34,135),(29,34,225),(-29,34,315)]:
        original=motif(.88,.88,angle,CENTER[0]+x,CENTER[1]+y,1.05).intersection(outline.buffer(-2))
        group=join_islands(original)
        a,b=nearest_points(group,border)
        top.extend([group,LineString([a.coords[0],b.coords[0]]).buffer(LINK_WIDTH/2,quad_segs=8)])
    patterns['top']=unary_union(top)
    sensor_keepout=Point(0,1314).buffer(8.3,quad_segs=64)
    for side in ['front','back','left','right']:
        patterns[side]=join_islands(patterns[side],forbidden=sensor_keepout if side=='front' else None)
    # Six visible fine ribs carry the top ornament into the side band. The
    # side band joins around the corners, so every ring and dot shares one body.
    for side in ['front','back','left','right']:
        for x in ([-44,44] if side in ['front','back'] else [0]):
            rail=box(x-RAIL_WIDTH/2,1303.9,x+RAIL_WIDTH/2,1332)
            patterns[side]=unary_union([patterns[side],rail])
            point,_=surface_samples(base,np.array([[x,1332.]]),side)
            end=Point(point[0,:2])
            start,_=nearest_points(border,end)
            bridge=LineString([start.coords[0],end.coords[0]]).buffer(RAIL_WIDTH/2,quad_segs=12)
            patterns['top']=unary_union([patterns['top'],bridge])
    # This gap is deliberate: a closed rigid ring below the widest part of the
    # cap would be trapped during assembly. Both rear ends still connect via
    # the upper frame and side ribs; the white component remains one solid.
    # Reconnect each half after the relief cut; otherwise the central nested
    # outlines can become detached half-rings when their joining stem is cut.
    rear=patterns['back'].difference(box(-BACK_RELIEF/2,1300,BACK_RELIEF/2,1333))
    patterns['back']=unary_union([
        join_islands(rear.intersection(box(-500,1300,-BACK_RELIEF/2,1332))),
        join_islands(rear.intersection(box(BACK_RELIEF/2,1300,500,1332)))]).difference(
            box(-BACK_RELIEF/2,1300,BACK_RELIEF/2,1333))
    assert not patterns['front'].intersects(Point(0,1314).buffer(6.5))
    assert len(polygons(patterns['top']))==1
    return patterns


def mapped(base,shape,side,low,high):
    if side!='top':
        shape=shape.intersection(box(-500,1300,500,1332))
    contours=[]
    for polygon in polygons(shape):
        polygon=orient(polygon,sign=1)
        contours.extend(np.array(c.coords[:-1]) for c in [polygon.exterior,*polygon.interiors])
    cross=manifold3d.CrossSection(contours).extrude(1)
    if side!='top':
        cross=cross.refine_to_length(.9)
    raw=cross.to_mesh64()
    mesh=trimesh.Trimesh(raw.vert_properties[:,:3],raw.tri_verts,process=False)
    uv=mesh.vertices[:,:2]
    t=mesh.vertices[:,2].copy()
    if side=='top':
        points=np.column_stack([uv,np.full(len(uv),1332.)])
        normal=np.tile([0.,0.,1.],(len(uv),1))
    else:
        samples,indices=np.unique(np.round(uv,7),axis=0,return_inverse=True)
        points,normal=surface_samples(base,samples,side)
        points,normal=points[indices],normal[indices]
    mesh.vertices=points+normal*(low+t*(high-low))[:,None]
    mesh.fix_normals()
    assert mesh.is_volume and mesh.is_watertight,side
    return mesh


def flat(shape,height):
    contours=[]
    for polygon in polygons(shape):
        polygon=orient(polygon,sign=1)
        contours.extend(np.array(c.coords[:-1]) for c in [polygon.exterior,*polygon.interiors])
    raw=manifold3d.CrossSection(contours).extrude(height).to_mesh64()
    return trimesh.Trimesh(raw.vert_properties[:,:3],raw.tri_verts,process=False)


def coupon(out):
    pattern=unary_union([box(4,4,22,4.95),box(4,8,22,9.05),
                         Point(13,13).buffer(2.4).boundary.buffer(.45),box(12.5,4,13.5,13)])
    white=flat(pattern,WHITE_DEPTH)
    assert len(white.split())==1
    base=trimesh.creation.box([26,18,3.7]); base.apply_translation([13,9,1.85])
    cut=flat(pattern.buffer(SIDE_CLEARANCE),1.7)
    cut.apply_translation([0,0,3.7-WHITE_DEPTH-GLUE_GAP])
    black=boolean([base,cut],manifold3d.OpType.Subtract)
    black.apply_transform(trimesh.transformations.rotation_matrix(np.pi,[1,0,0]))
    black.apply_translation(-black.bounds[0])
    save_stl(white,out/'Fit_Test_White_One_Piece.stl')
    save_stl(black,out/'Fit_Test_Black.stl')


def build(source,out,head_path=None):
    out.mkdir(parents=True,exist_ok=True)
    source_hash=hashlib.sha256(source.read_bytes()).hexdigest()
    head_hash=hashlib.sha256(head_path.read_bytes()).hexdigest() if head_path else None
    base=trimesh.load_mesh(source,process=True)
    assert base.is_volume and np.allclose(base.extents,[144,166.99961853,46.07885742],atol=.001)
    print('Joining ornament with fine visible lines and a top border',flush=True)
    patterns=connected_patterns(base)
    cuts=[]; inserts=[]
    for side,shape in patterns.items():
        print('Fitting '+side+' as part of the single white body',flush=True)
        inserts.append(mapped(base,shape,side,-WHITE_DEPTH,.06))
        cuts.append(mapped(base,shape.buffer(SIDE_CLEARANCE,quad_segs=8),side,-WHITE_DEPTH-GLUE_GAP,.15))
    print('Creating single connected white and black solids',flush=True)
    white=boolean(inserts,manifold3d.OpType.Add)
    white=boolean([base,white],manifold3d.OpType.Intersect)
    black=boolean([base,*cuts],manifold3d.OpType.Subtract)
    # Sub-micron cutter intersections leave near-zero-volume corner flakes.
    # Discard only these numerical residues, never a real ornament component.
    fragments=black.split(only_watertight=False)
    numerical_residue=sum(abs(m.volume) for m in fragments if abs(m.volume)<.0001)
    black=trimesh.util.concatenate([m for m in fragments if abs(m.volume)>=.0001])
    white,black,full=taller(white),taller(black),taller(base)
    assert white.is_volume and black.is_volume
    print('Connected bodies before export: white',len(white.split()),'black',len(black.split()),flush=True)
    for label,mesh in [('white',white),('black',black)]:
        if len(mesh.split())!=1:
            print(label+' component diagnostics '+json.dumps([
                {'volume_mm3':m.volume,'bounds_mm':m.bounds.tolist()} for m in mesh.split()]),flush=True)
    assert len(white.split())==1,'White must be physically one connected body'
    assert len(black.split())==1,'Black base must remain one connected body'
    origin=np.array([0.,0.,full.bounds[0,2]])
    for mesh,name in [(white,'RoboMed_Doppi_White_ONE_PIECE_54mm.stl'),
                      (black,'RoboMed_Doppi_Black_ONE_PIECE_Base_54mm.stl')]:
        printable=mesh.copy(); printable.apply_translation(-origin)
        exported=save_stl(printable,out/name)
        assert len(exported.split())==1,name
    white_print=white.copy()
    white_print.apply_transform(trimesh.transformations.rotation_matrix(np.pi,[1,0,0]))
    white_print.apply_translation(-white_print.bounds[0])
    black_print=black.copy()
    black_print.apply_transform(trimesh.transformations.rotation_matrix(np.pi,[1,0,0]))
    black_print.apply_translation(-black_print.bounds[0])
    save_stl(white_print,out/'White_ONE_PIECE_Print_Orientation.stl')
    save_stl(black_print,out/'Black_Base_Print_Orientation.stl')
    write_3mf(black,white,origin,out/'RoboMed_Doppi_Two_Parts_54mm.3mf')
    assembly=trimesh.Scene()
    assembly.add_geometry(visual(black,BLACK),node_name='Black_Base',geom_name='Black_Base')
    assembly.add_geometry(visual(white,WHITE),node_name='White_ONE_PIECE',geom_name='White_ONE_PIECE')
    assembly.export(out/'assembly.glb')
    exploded=trimesh.Scene()
    exploded.add_geometry(visual(black,BLACK),node_name='Black_Base',geom_name='Black_Base')
    lifted=white.copy(); lifted.apply_translation([0,0,65])
    exploded.add_geometry(visual(lifted,WHITE),node_name='White_ONE_PIECE',geom_name='White_ONE_PIECE')
    exploded.export(out/'exploded.glb')
    white_scene=trimesh.Scene(visual(white,WHITE)); white_scene.export(out/'white.glb')
    coupon(out)
    report={'source_sha256':source_hash,'head_sha256':head_hash,
            'size_mm':full.extents.tolist(),'white_one_connected_body':True,
            'black_one_connected_body':True,'white_components':1,'black_components':1,
            'white_depth_mm':WHITE_DEPTH,'side_clearance_each_mm':SIDE_CLEARANCE,
            'glue_gap_mm':GLUE_GAP,'pocket_depth_mm':WHITE_DEPTH+GLUE_GAP,
            'connecting_line_width_mm':LINK_WIDTH,'top_border_width_mm':BORDER_WIDTH,
            'side_rib_width_mm':RAIL_WIDTH,'side_rib_count':6,'rear_installation_relief_mm':BACK_RELIEF,
            'relief_mm':0,'ornament_changed':'Fine visible joining lines, upper border, six side ribs and rear relief',
            'source_128_piece_kit_unchanged':True,'assembly_origin_world_mm':origin.tolist(),
            'removed_numerical_black_fragments_mm3':numerical_residue,
            'groove_offset_normals':'smooth barycentric unit vertex normals',
            'white_volume_mm3':white.volume,'black_volume_mm3':black.volume,
            'geometry_verified':True,'physical_print_fit_verified':False,
            'material_assumption':'PLA/PETG; dry-fit and verify flexibility before gluing'}
    (out/'one-piece-checks.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    assert hashlib.sha256(source.read_bytes()).hexdigest()==source_hash
    if head_path:
        assert hashlib.sha256(head_path.read_bytes()).hexdigest()==head_hash
    print(json.dumps(report,ensure_ascii=False),flush=True)


def unfold_pattern(base,shape,side):
    # The lattice is developed into four flat side wings. The horizontal
    # coordinate follows side arc length; the vertical coordinate follows a
    # reference meridian after the existing 8 mm crown-height adjustment.
    from shapely.ops import transform
    limit=64 if side in ['front','back'] else 72
    us=np.linspace(-limit,limit,1001)
    # Sample above the front thermal opening; sampling through that opening
    # would jump to an internal surface and inflate the developed length.
    xyz,_=surface_samples(base,np.column_stack([us,np.full(len(us),1321.)]),side)
    length=np.r_[0,np.cumsum(np.linalg.norm(np.diff(xyz,axis=0),axis=1))]
    length-=np.interp(0,us,length)
    zs=np.linspace(1303.35,1332.,601)
    reference=44. if side in ['front','back'] else 0.
    meridian,_=surface_samples(base,np.column_stack([np.full(len(zs),reference),zs]),side)
    meridian[:,2]+=np.clip((meridian[:,2]-1324)/2,0,1)*HEIGHT_INCREASE
    distance=np.r_[0,np.cumsum(np.linalg.norm(np.diff(meridian,axis=0),axis=1))]
    distance=distance[-1]-distance
    edge=meridian[-1,1 if side in ['front','back'] else 0]
    def mapping(u,z,unused=None):
        lateral=np.interp(u,us,length)
        down=np.interp(z,zs,distance)
        if side=='front': return lateral+CENTER[0],edge-down
        if side=='back': return lateral+CENTER[0],edge+down
        if side=='left': return edge-down,lateral+CENTER[1]
        return edge+down,lateral+CENTER[1]
    return transform(mapping,shape),mapping


def make_flat(source,out,head_path=None):
    # The formed assembly remains a reference for glue placement. The white
    # printing file delivered below is instead genuinely flat at Z=0..0.6.
    build(source,out,head_path)
    base=trimesh.load_mesh(source,process=True)
    patterns=connected_patterns(base)
    shapes=[patterns['top']]
    roots=[]
    for side in ['front','back','left','right']:
        wing,mapping=unfold_pattern(base,patterns[side],side)
        shapes.append(wing)
        for u in ([-44,44] if side in ['front','back'] else [0]):
            x,y=mapping(u,1332.)
            end=Point(float(x),float(y))
            start,_=nearest_points(patterns['top'],end)
            shapes.append(LineString([start.coords[0],end.coords[0]]).buffer(RAIL_WIDTH/2,quad_segs=10))
            roots.append([float(x),float(y),side])
    net=unary_union(shapes)
    assert len(polygons(net))==1,'The flat layout must be one connected part'
    printable=flat(net,WHITE_DEPTH)
    printable.apply_translation(-printable.bounds[0])
    assert printable.is_volume and len(printable.split())==1
    assert np.allclose(np.unique(printable.vertices[:,2]),[0.,WHITE_DEPTH])
    assert printable.extents[:2].max()<280,printable.extents
    exported=save_stl(printable,out/'RoboMed_White_FLAT_ONE_PIECE.stl')
    assert len(exported.split())==1
    trimesh.Scene(visual(exported,WHITE)).export(out/'white-flat.glb')
    # Match the new shallower 0.6 mm white ornament with this cap, rather than
    # supplying the previous 1.2 mm-deep black base by accident.
    import shutil
    shutil.copy2(out/'Black_Base_Print_Orientation.stl',out/'RoboMed_Black_Base_For_FLAT_Net.stl')
    def path(shape):
        commands=[]
        for p in polygons(shape):
            for contour in [p.exterior,*p.interiors]:
                commands.append('M '+' L '.join(f'{x:.5f},{-y:.5f}' for x,y in contour.coords)+' Z')
        return ' '.join(commands)
    xmin,ymin,xmax,ymax=net.bounds
    svg=(f'<svg xmlns="http://www.w3.org/2000/svg" width="{xmax-xmin+20:.3f}mm" height="{ymax-ymin+20:.3f}mm" '
         f'viewBox="{xmin-10:.5f} {-ymax-10:.5f} {xmax-xmin+20:.5f} {ymax-ymin+20:.5f}">'
         f'<rect x="{xmin-10}" y="{-ymax-10}" width="{xmax-xmin+20}" height="{ymax-ymin+20}" fill="#173640"/>'
         f'<path fill="#f7f6f0" fill-rule="evenodd" d="{path(net)}"/>'
         +''.join(f'<circle cx="{x}" cy="{-y}" r="2.6" fill="none" stroke="#ffb34a" stroke-width=".4"/>' for x,y,_ in roots)
         +'</svg>')
    (out/'Flat_Net_Folding_Guide.svg').write_text(svg,encoding='utf-8')
    result={'flat_white_connected_solids':1,'flat_z_min_mm':float(exported.bounds[0,2]),
            'flat_z_max_mm':float(exported.bounds[1,2]),'white_thickness_mm':WHITE_DEPTH,
            'flat_size_mm':exported.extents.tolist(),'side_wings':4,'flexible_connections':6,
            'folding_root_markers_xy':roots,'flat_xy_origin':[-xmin,-ymin],
            'forming_required_for_installation':True,
            'forming_method':'Fit side wings gradually to cap; PLA/PETG forming must be trialed, do not force cold bends',
            'flat_print_supports_required':False,'physical_forming_fit_verified':False,
            'side_layout':'Reference arc-length development of an open lattice; not a certified isometric sheet flattening',
            'matching_black_white_depth_mm':WHITE_DEPTH,'matching_black_pocket_depth_mm':WHITE_DEPTH+GLUE_GAP}
    (out/'flat-checks.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,default=Path(__file__).with_name('source_doppi.stl'))
    p.add_argument('--out',type=Path,default=Path(__file__).with_name('exports'))
    p.add_argument('--head-check',type=Path)
    a=p.parse_args()
    make_flat(a.source,a.out,a.head_check)
