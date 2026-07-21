import maya.cmds as cmds
import maya.api.OpenMaya as om2
from collections import defaultdict

TRANSFORM = "Denia_table_240x105cm_linen"

shapes = cmds.listRelatives(TRANSFORM, allDescendents=True, type="mesh",
                             noIntermediate=True, fullPath=True) or []

for shape in shapes:
    sel = om2.MSelectionList()
    sel.add(shape)
    dag = sel.getDagPath(0)
    mesh_fn = om2.MFnMesh(dag)
    num_faces = mesh_fn.numPolygons
    if num_faces < 50:
        continue  # skip small parts (legs etc), we want the tabletop

    vertex_uv_variants = defaultdict(list)
    it = om2.MItMeshPolygon(dag)
    while not it.isDone():
        verts = list(it.getVertices())
        for li, vid in enumerate(verts):
            try:
                u, v = it.getUV(li)
            except Exception:
                u, v = None, None
            vertex_uv_variants[vid].append((it.index(), li, u, v))
        it.next(1)

    counts = sorted(vertex_uv_variants.items(), key=lambda kv: -len(kv[1]))
    top_vertex, variants = counts[0]
    print("=== SHAPE:", shape, "faces:", num_faces, "===")
    print("Most-shared vertex id:", top_vertex, "used by", len(variants), "face-corners")
    us = sorted(set(round(u, 5) for (_, _, u, v) in variants if u is not None))
    vs = sorted(set(round(v, 5) for (_, _, u, v) in variants if v is not None))
    print("distinct U values at this vertex:", us)
    print("distinct V values at this vertex:", vs)
    print("first 15 raw entries (face_index, local_index, u, v):")
    for entry in variants[:15]:
        print("  ", entry)
