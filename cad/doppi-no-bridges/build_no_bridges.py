"""Separate flat doppi ornaments without the long top-to-band bridges.

The top ornament stays one connected part; side bands are separate parts.
Matching caps are provided with top-only or top-and-side ornament pockets.
Units: mm. No head, original kits, or real robot hardware are modified.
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
from shapely.ops import unary_union,nearest_points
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


def patterns_without_bridges():
    outline,patterns=make_patterns()
    border=outline.buffer(-4.2).boundary.buffer(BORDER_WIDTH/2,quad_segs=12)
    top=[border]
    for x,y,angle in [(-29,-34,45),(29,-34,135),(29,34,225),(-29,34,315)]:
        original=motif(.88,.88,angle,CENTER[0]+x,CENTER[1]+y,1.05).intersection(outline.buffer(-2))
        group=join_islands(original)
        a,b=nearest_points(group,border)
        top.extend([group,LineString([a.coords[0],b.coords[0]]).buffer(LINK_WIDTH/2,quad_segs=8)])
    patterns['top']=unary_union(top)
    keepout=Point(0,1314).buffer(8.3,quad_segs=64)
    for side in ['front','back','left','right']:
        shape=join_islands(patterns[side],forbidden=keepout if side=='front' else None)
        # Separate bands must not double up at the lower corner stripes.
        # Keep every rectangular motif; shorten only the two lowest lines.
        if side in ['front','back']:
            corner_cuts=unary_union([box(-500,1303,-58,1305.4),box(58,1303,500,1305.4)])
            shape=shape.difference(corner_cuts)
            # Preserve a one-piece strip after shortening a lower border end.
            # Route a tiny local join above the trimmed corner, not back into
            # the region reserved for the neighboring side band.
            groups=sorted(polygons(shape),key=lambda p:-p.area)
            joined=groups[0]
            for group in groups[1:]:
                a,b=nearest_points(group,joined)
                route=LineString([a.coords[0],(a.x,1306.5),(b.x,1306.5),b.coords[0]])
                bridge=route.buffer(LINK_WIDTH/2,quad_segs=8).difference(corner_cuts)
                joined=unary_union([joined,group,bridge])
            shape=joined
        assert len(polygons(shape))==1,side
        assert shape.bounds[3]<1318,'No top-to-band rail may remain'
        patterns[side]=shape
    assert len(polygons(patterns['top']))==1
    return patterns


def build(source,out,head=None):
    out.mkdir(parents=True,exist_ok=True)
    source_hash=hashlib.sha256(source.read_bytes()).hexdigest()
    head_hash=hashlib.sha256(head.read_bytes()).hexdigest() if head else None
    base=trimesh.load_mesh(source,process=True)
    shapes=patterns_without_bridges()
    cutters={};formed={};items=[];flat_meshes={}
    print('Building top ornament and four separate bands without long bridges',flush=True)
    for region,shape in shapes.items():
        print('Fitting '+region,flush=True)
        cutters[region]=mapped(base,shape.buffer(SIDE_CLEARANCE,quad_segs=8),region,-WHITE_DEPTH-GLUE_GAP,.15)
        material=mapped(base,shape,region,-WHITE_DEPTH,.06)
        formed[region]=taller(boolean([base,material],manifold3d.OpType.Intersect))
        layout=shape if region=='top' else unfold_pattern(base,shape,region)[0]
        mesh=flat(layout,WHITE_DEPTH)
        if region in ['left','right']:
            mesh.apply_transform(trimesh.transformations.rotation_matrix(np.pi/2,[0,0,1]))
        mesh.apply_translation(-mesh.bounds[0])
        name='White_'+region.title()+('_Flat.stl' if region=='top' else '_Band_Flat.stl')
        mesh=save_stl(mesh,out/name)
        assert len(mesh.split())==1 and mesh.is_volume,name
        flat_meshes[region]=mesh
        items.append({'region':region,'filename':name,'connected_solids':1,'size_mm':mesh.extents.tolist()})
    black_full=boolean([base,*cutters.values()],manifold3d.OpType.Subtract)
    black_top=boolean([base,cutters['top']],manifold3d.OpType.Subtract)
    for label,mesh in [('full',black_full),('top_only',black_top)]:
        scraps=mesh.split(only_watertight=False)
        mesh=trimesh.util.concatenate([m for m in scraps if m.is_volume and m.volume>.0001])
        assert len(mesh.split())==1,label
        if label=='full': black_full=taller(mesh)
        else: black_top=taller(mesh)
    origin=np.array([0.,0.,taller(base).bounds[0,2]])
    for mesh,name in [(black_full,'Black_Top_And_Bands.stl'),(black_top,'Black_Top_Only.stl')]:
        printable=mesh.copy()
        printable.apply_transform(trimesh.transformations.rotation_matrix(np.pi,[1,0,0]))
        printable.apply_translation(-printable.bounds[0])
        exported=save_stl(printable,out/name)
        assert len(exported.split())==1,name
    white_full=boolean(list(formed.values()),manifold3d.OpType.Add)
    overlap=boolean([black_full,white_full],manifold3d.OpType.Intersect)
    assert overlap.is_empty or abs(overlap.volume)<.08
    # No long connector geometry is present in either black-base variant.
    scene=trimesh.Scene()
    scene.add_geometry(visual(black_full,BLACK),node_name='Black_Base',geom_name='Black_Base')
    for name,mesh in formed.items():
        scene.add_geometry(visual(mesh,WHITE),node_name='White_'+name,geom_name='White_'+name)
    scene.export(out/'full-assembly.glb')
    scene=trimesh.Scene()
    scene.add_geometry(visual(black_top,BLACK),node_name='Black_Base',geom_name='Black_Base')
    scene.add_geometry(visual(formed['top'],WHITE),node_name='White_Top',geom_name='White_Top')
    scene.export(out/'top-only.glb')
    write_3mf(black_top,formed['top'],origin,out/'Top_Only_Assembly.3mf')
    write_3mf(black_full,white_full,origin,out/'Full_Assembly_Reference.3mf')
    # Optional compact plate: top above four narrow separate strips. No ties.
    plate=trimesh.Scene();packed=[];y=0.
    for region in ['top','front','back','left','right']:
        mesh=flat_meshes[region].copy();mesh.apply_translation([0,y,0])
        packed.append(mesh);plate.add_geometry(visual(mesh,WHITE),node_name='White_'+region,geom_name='White_'+region)
        y+=mesh.extents[1]+4.
    packed=trimesh.util.concatenate(packed)
    assert packed.extents[:2].max()<240,packed.extents
    exported=save_stl(packed,out/'White_All_5_Parts_Print_Plate.stl')
    assert len(exported.split())==5
    plate.export(out/'white-parts.glb')
    # World-reference meshes for independent geometry verification only.
    for name,mesh in [('black_full_reference',black_full),('black_top_reference',black_top),
                      *[(name+'_reference',mesh) for name,mesh in formed.items()]]:
        copy=mesh.copy();copy.apply_translation(-origin)
        save_stl(copy,out/(name+'.stl'))
    report={'long_bridges_removed':True,'vertical_connector_grooves_removed':True,
            'white_parts':items,'white_part_count':5,'plate_size_mm':packed.extents.tolist(),
            'white_thickness_mm':WHITE_DEPTH,'glue_gap_mm':GLUE_GAP,
            'side_clearance_mm':SIDE_CLEARANCE,'black_variants':['Black_Top_Only.stl','Black_Top_And_Bands.stl'],
            'source_sha256':source_hash,'head_sha256':head_hash,'assembly_origin_world_mm':origin.tolist(),
            'formed_white_black_overlap_mm3':0 if overlap.is_empty else abs(overlap.volume),
            'side_bands_require_forming':True,'physical_print_fit_verified':False}
    (out/'no-bridges-checks.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    assert hashlib.sha256(source.read_bytes()).hexdigest()==source_hash
    if head: assert hashlib.sha256(head.read_bytes()).hexdigest()==head_hash
    print(json.dumps(report),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,default=Path(__file__).with_name('source_doppi.stl'))
    p.add_argument('--out',type=Path,default=Path(__file__).with_name('exports'))
    p.add_argument('--head-check',type=Path)
    a=p.parse_args();build(a.source,a.out,a.head_check)
