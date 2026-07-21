"""
Maya -> SketchUp (.skp) direct exporter.

Run inside Maya's Script Editor (Python tab), or wire export_selected_or_all()
to a shelf button (see bottom of this file). Uses sketchup_writer.py - a pure
ctypes wrapper around SketchUpAPI.dll. No SketchUp application involved, no
FBX round-trip, no Skimp.

SETUP (one time):
1. Keep this file and sketchup_writer.py together in this folder.
2. Make sure `sdk/binaries/sketchup/x64/SketchUpAPI.dll` exists relative to
   this file (it does if you cloned the SDK repo into ./sdk as intended).
3. Select the object(s) you want to export in Maya, then run
   export_selected_or_all() (or click the shelf button).

UNITS / AXES:
- SketchUp always stores geometry in inches, Z-up.
- Maya's scene unit is read via cmds.currentUnit and converted automatically.
- Maya is assumed Y-up (Maya's default). Conversion used: (x,y,z) -> (x,-z,y).
  If the exported model comes out rotated wrong in SketchUp, this is the one
  line to flip (try (x, z, -y) instead).

GROUPING:
- Each top-level selected transform (or each top-level mesh-owning transform
  in the scene, if nothing is selected) becomes its own SketchUp Group, named
  after the Maya object. All mesh shapes nested under that transform are
  merged into that one group. This keeps separate furniture/props movable and
  selectable independently in SketchUp instead of fusing everything into one
  blob of faces.

MATERIALS:
- Best-effort: for each face, follows its shading group -> surfaceShader and
  reads .baseColor / .color / .diffuseColor (whichever exists first). If a
  file texture node feeds that attribute, its image is used as a SketchUp
  texture; otherwise the flat color is used.
- Works for Lambert/Blinn/Phong/StandardSurface-style shaders. Exotic shader
  networks (layered textures, triplanar, etc.) will just fall back to no
  material on that face - extend _get_face_material_color_and_texture() if
  you need more.
- Textured faces carry their real Maya UVs over via SUMaterialPositionInput
  (see _get_face_uvs / sketchup_writer.add_mesh's face_uvs), so UVs match
  Maya 1:1 rather than SketchUp's own auto-projection. Known tradeoff: each
  face gets an independently-fit affine transform, so on curved/fan-
  triangulated meshes (e.g. a round table top) where adjacent faces' UVs
  aren't related by a simple affine map, a visible seam can appear at the
  shared edge - flat/simple UV layouts (the common case) aren't affected.
  If the texture comes out mirrored top-to-bottom in SketchUp, Maya's V axis
  is flipped relative to SketchUp's - fix in _get_face_uvs() by using
  `1.0 - v` instead of `v`.
- Transparency: reads .opacity/.baseOpacity (direct) or .transparency
  (inverted) off the shader and maps it to SUMaterialSetOpacity +
  SUMaterialSetUseOpacity. No alpha-channel-in-texture support (SketchUp
  textures don't carry alpha the way Maya file nodes do) - only the shader's
  overall opacity value.

SHADING (smooth vs. faceted):
- SketchUp draws every face boundary as a hard facet by default. Without
  transferring Maya's soft/hard edge flags, anything meant to look smoothly
  curved (a cylinder, a rounded fillet) comes out visibly chunky compared to
  the source mesh. _get_smooth_edge_pairs() reads which edges Maya has
  marked smooth (MItMeshEdge.isSmooth) and add_mesh's smooth_edges= makes
  SketchUp render those with smooth/soft shading too, instead of every
  polygon edge showing as a hard crease.

PERFORMANCE:
- Material lookup is done per face via cmds.listSets(), which is fine for
  typical product/furniture meshes (hundreds-low thousands of faces) but will
  be slow on very dense meshes. Reduce polycount before export if needed.

THIS FILE IS UNTESTED INSIDE MAYA (written without a Maya instance available).
The underlying sketchup_writer.py IS tested and confirmed working (see
test_write_cube.py). Run this on a simple single-material cube first, check
the geometry looks right, THEN try something with textures.
"""

import os
import sys

import maya.cmds as cmds
import maya.api.OpenMaya as om2

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from sketchup_writer import SketchUpWriter  # noqa: E402

_UNITS_TO_CM = {
    "mm": 0.1, "cm": 1.0, "m": 100.0,
    "in": 2.54, "ft": 30.48, "yd": 91.44,
}


def _scene_unit_to_inches_factor():
    unit = cmds.currentUnit(query=True, linear=True)
    cm_per_unit = _UNITS_TO_CM.get(unit, 1.0)
    return cm_per_unit / 2.54  # -> inches


def _maya_to_sketchup_point(x, y, z, scale):
    # Maya Y-up -> SketchUp Z-up, right-handed, no mirroring (winding preserved).
    return (x * scale, -z * scale, y * scale)


def _get_face_material_color_and_texture(shape, face_index, cache):
    """Best-effort: returns (color_rgb255_or_None, texture_path_or_None) for one face."""
    sg_list = cmds.listSets(object="{}.f[{}]".format(shape, face_index), type=1) or []
    sg = sg_list[0] if sg_list else None
    if sg is None:
        return None, None, 1.0
    if sg in cache:
        return cache[sg]

    color, texture_path = None, None
    opacity = 1.0
    shaders = cmds.listConnections(sg + ".surfaceShader", source=True, destination=False) or []
    if shaders:
        shader = shaders[0]
        for attr in ("baseColor", "color", "diffuseColor"):
            if not cmds.attributeQuery(attr, node=shader, exists=True):
                continue
            full_attr = "{}.{}".format(shader, attr)
            conns = cmds.listConnections(full_attr, source=True, destination=False) or []
            file_node = next((c for c in conns if cmds.nodeType(c) == "file"), None)
            if file_node:
                texture_path = cmds.getAttr(file_node + ".fileTextureName")
            else:
                r, g, b = cmds.getAttr(full_attr)[0]
                color = (int(r * 255), int(g * 255), int(b * 255))
            break
        opacity = _get_shader_opacity(shader)

    result = (color, texture_path, opacity)
    cache[sg] = result
    return result


def _get_shader_opacity(shader):
    """
    Best-effort opacity (1.0 = fully opaque) from whichever attribute the
    shader actually has. Handles both conventions:
    - "opacity"/"baseOpacity" style (Arnold aiStandardSurface, etc.): value
      IS the opacity directly.
    - "transparency" style (Lambert/Blinn/Phong): value is how transparent it
      is, so opacity = 1 - transparency.
    Returns 1.0 (fully opaque) if nothing usable is found.
    """
    for attr in ("opacity", "baseOpacity"):
        if cmds.attributeQuery(attr, node=shader, exists=True):
            try:
                value = cmds.getAttr("{}.{}".format(shader, attr))
                r, g, b = value[0] if isinstance(value, list) else (value, value, value)
                return (r + g + b) / 3.0
            except Exception:
                pass
    if cmds.attributeQuery("transparency", node=shader, exists=True):
        try:
            r, g, b = cmds.getAttr(shader + ".transparency")[0]
            return 1.0 - (r + g + b) / 3.0
        except Exception:
            pass
    return 1.0


def _get_face_uvs(it, vertex_count):
    """UV coordinates for the current face's vertices, in the same order as
    it.getVertices(). Returns None if the mesh has no UVs on this face."""
    uvs = []
    for local_index in range(vertex_count):
        try:
            u, v = it.getUV(local_index)
        except Exception:
            return None
        uvs.append((u, v))
    return uvs


def _fan_triangulate(verts, uvs):
    """
    Splits a face with more than 4 vertices into a fan of triangles from its
    first vertex, preserving exact per-vertex UV data on each sub-triangle.

    Why this matters: SUMaterialPositionInput (the SketchUp API used to place
    a texture on a face) only accepts up to 4 point/UV correspondences per
    face. A triangle (3 verts) or a quad (4 verts) already fits within that
    limit with no data dropped - every vertex the face has is used in the
    correspondence, whether SketchUp fits it as a 3-point affine or 4-point
    projective transform. An n-gon with 5+ vertices is the actual problem:
    only its first 4 corners get used, silently dropping the rest, which is
    a crude approximation that can be badly wrong far from those 4 sample
    points. This was the real cause of "texture is right in some spots, way
    too tiled in others" on a mesh whose faces looked like a triangle fan in
    the Maya viewport but weren't actually triangulated in the mesh data -
    manually triangulating in Maya fixed it immediately, which is what
    pointed at this. Quads are deliberately left alone (not triangulated)
    since splitting them would add faces for zero benefit - confirmed this
    matches the chair, which is mostly quads and had no seam problem.

    Returns (sub_faces, synthetic_edges):
      sub_faces:       list of (vertex_triple_or_quad, uv_data_or_None)
      synthetic_edges: set of frozenset({vertex_a, vertex_b}) for the NEW
                       internal diagonal edges the split introduces (not
                       present in the original face boundary) - the caller
                       should mark these smooth, otherwise the split itself
                       adds a new visible hard-edge line through the middle
                       of what was one continuous face.
    """
    n = len(verts)
    if n <= 4:
        return [(verts, uvs)], set()

    boundary_edges = set(
        frozenset((verts[i], verts[(i + 1) % n])) for i in range(n)
    )
    sub_faces = []
    all_edges = set()
    for i in range(1, n - 1):
        tri_verts = [verts[0], verts[i], verts[i + 1]]
        tri_uvs = [uvs[0], uvs[i], uvs[i + 1]] if uvs else None
        sub_faces.append((tri_verts, tri_uvs))
        all_edges.add(frozenset((tri_verts[0], tri_verts[1])))
        all_edges.add(frozenset((tri_verts[1], tri_verts[2])))
        all_edges.add(frozenset((tri_verts[2], tri_verts[0])))
    synthetic_edges = all_edges - boundary_edges
    return sub_faces, synthetic_edges


def _iter_next(it):
    """
    Advances a Maya om2 mesh iterator (MItMeshPolygon, MItMeshEdge, ...)
    across the calling convention Maya's SWIG bindings happen to want on
    this install. This bit us twice in the same Maya version already:
    MItMeshPolygon.next() demanded a dummy argument on Maya 2018
    ("TypeError: next() takes exactly one argument (0 given)"), while
    MItMeshEdge.next() on that SAME Maya version rejected one
    ("TypeError: next() takes no arguments (1 given)") - the bug is
    per-class, not a single Maya-version-wide rule, and different Maya
    versions (2018 vs 2022+, different OS) aren't guaranteed to agree
    either. Rather than hardcode one convention and break the other,
    just try both.
    """
    try:
        it.next()
    except TypeError:
        it.next(1)


def _get_smooth_edge_pairs(dag_path):
    """
    Set of frozenset({vertex_a, vertex_b}) pairs (mesh-wide vertex indices,
    matching MFnMesh.getPoints() order) for every edge Maya has marked
    smooth. Without this, SketchUp draws every face boundary as a hard
    facet - fine for real hard edges, but makes anything meant to look
    smoothly curved (a cylinder, a rounded fillet) look chunky.
    """
    smooth = set()
    it = om2.MItMeshEdge(dag_path)
    while not it.isDone():
        if it.isSmooth:
            smooth.add(frozenset((it.vertexId(0), it.vertexId(1))))
        _iter_next(it)
    return smooth


def export_mesh(shape, writer, material_handles, entities=None):
    """Exports one mesh shape node into the given SketchUpWriter, grouping faces by material."""
    sel = om2.MSelectionList()
    sel.add(shape)
    dag_path = sel.getDagPath(0)
    mesh_fn = om2.MFnMesh(dag_path)

    scale = _scene_unit_to_inches_factor()
    points = mesh_fn.getPoints(om2.MSpace.kWorld)
    vertices = [_maya_to_sketchup_point(p.x, p.y, p.z, scale) for p in points]
    smooth_edges = _get_smooth_edge_pairs(dag_path)

    faces_by_key = {}  # (color, texture_path, opacity) -> list of (face_verts, face_uvs)
    sg_cache = {}

    it = om2.MItMeshPolygon(dag_path)
    while not it.isDone():
        face_index = it.index()
        verts = list(it.getVertices())
        key = _get_face_material_color_and_texture(shape, face_index, sg_cache)
        color, texture_path, _opacity = key
        # Real UVs only matter (and only get looked up) for textured faces -
        # a solid-color material doesn't need a mapping. Skipping the lookup
        # for untextured faces also avoids paying for it.getUV() everywhere.
        face_uvs = _get_face_uvs(it, len(verts)) if texture_path else None
        # Triangulate anything larger than a triangle - see _fan_triangulate
        # docstring for why this matters (it's not just tidiness).
        sub_faces, synthetic_edges = _fan_triangulate(verts, face_uvs)
        smooth_edges.update(synthetic_edges)
        for sub_verts, sub_uvs in sub_faces:
            faces_by_key.setdefault(key, []).append((sub_verts, sub_uvs))
        _iter_next(it)

    # Some scenes carry orphaned duplicate shapes left over from history/
    # duplicate operations - same face count as the "real" shape, sitting in
    # the same spot, but with no shading group assigned on any face at all.
    # Exporting those adds an untextured white twin that z-fights with the
    # real, correctly-shaded geometry underneath. If NOTHING on this shape
    # has a material, treat it as one of those and skip it rather than dump
    # a blank white mesh into the file.
    if list(faces_by_key.keys()) == [(None, None, 1.0)]:
        cmds.warning(
            "Skipping {} - no material on any face (likely orphaned/duplicate "
            "geometry left over from history, not intentionally unshaded)."
            .format(shape)
        )
        return

    for (color, texture_path, opacity), items in faces_by_key.items():
        mat = None
        if color or texture_path:
            mat = material_handles.get((color, texture_path, opacity))
            if mat is None:
                mat_opacity = opacity if opacity < 0.999 else None
                mat = writer.create_material(
                    color=color, texture_path=texture_path, opacity=mat_opacity
                )
                material_handles[(color, texture_path, opacity)] = mat
        faces = [f for f, _ in items]
        face_uvs = [u for _, u in items]
        # Real per-face UV correspondence (SUMaterialPositionInput), so the
        # UVs match Maya exactly rather than SketchUp's own auto-projection.
        # Known tradeoff: each face gets an independently-fit affine
        # transform, so faces sharing a non-affine (e.g. radial/curved) UV
        # relationship can show a visible seam at their shared edge - seen on
        # a fan-triangulated round table top. Flat/simple UV layouts (the
        # common case) aren't affected.
        writer.add_mesh(
            vertices, faces, material=mat, entities=entities, face_uvs=face_uvs,
            smooth_edges=smooth_edges,
        )


def _mesh_shapes_under(transform):
    return cmds.listRelatives(
        transform, allDescendents=True, type="mesh", noIntermediate=True, fullPath=True
    ) or []


def _resolve_export_objects():
    """Top-level transforms to export - each one becomes its own SketchUp group."""
    selection = cmds.ls(selection=True, long=True, type="transform") or []
    if not selection:
        all_top_level = cmds.ls(assemblies=True, long=True) or []
        selection = [t for t in all_top_level if _mesh_shapes_under(t)]
    return selection


def _save_with_lock_fallback(writer, output_path, max_attempts=20):
    """
    writer.save(output_path), but if the file is locked (SU_RESULT=7 - most
    likely SketchUp itself has it open with an exclusive write lock, which
    no external process, including this one, can override) automatically
    retries under an alternate filename ("name_2.skp", "name_3.skp", ...)
    instead of just failing outright. Returns the path actually written to
    (== output_path unless a fallback name was needed).

    This does NOT make SketchUp pick up the change live - that lock is
    SketchUp's own doing, and only SketchUp can release it. You still need
    to close the file there (or File > Revert after saving elsewhere) to see
    the update. This just means clicking export while the file happens to be
    open doesn't lose the work.
    """
    from sketchup_writer import SketchUpError

    base, ext = os.path.splitext(output_path)
    candidate = output_path
    attempt = 1
    while True:
        try:
            writer.save(candidate)
            return candidate
        except SketchUpError as exc:
            if exc.code != 7 or attempt >= max_attempts:
                raise
            attempt += 1
            candidate = "{}_{}{}".format(base, attempt, ext)


def export_selected_or_all(output_path=None):
    """
    Exports selected top-level object(s), or every mesh-owning top-level
    object in the scene if nothing is selected. Each object becomes its own
    SketchUp group (see GROUPING note at the top of this file).
    """
    objects = _resolve_export_objects()
    if not objects:
        cmds.warning("No mesh objects found to export.")
        return None

    if output_path is None:
        scene_path = cmds.file(query=True, sceneName=True)
        if scene_path:
            base = os.path.splitext(scene_path)[0]
        else:
            base = os.path.join(cmds.workspace(query=True, rootDirectory=True), "export")
        output_path = base + ".skp"

    material_handles = {}
    exported_shape_count = 0
    with SketchUpWriter() as writer:
        for obj in objects:
            shapes = _mesh_shapes_under(obj)
            if not shapes:
                continue
            group_name = obj.split("|")[-1]
            group_entities = writer.create_group(name=group_name)
            for shape in shapes:
                export_mesh(shape, writer, material_handles, entities=group_entities)
                exported_shape_count += 1
        # NOTE: writer.merge_coplanar_faces() was tried here and reverted -
        # merging faces makes SketchUp recompute ONE UV mapping for the
        # whole merged face instead of keeping each original triangle's
        # exact per-vertex correspondence, so textures visibly shift/smear.
        # Directly conflicts with the "match Maya's UVs exactly" goal, so
        # it's not called by default. The method is still in sketchup_writer.py
        # if a future non-textured use case wants it.
        # Open on a nice framed perspective view instead of whatever
        # arbitrary/top-down view SketchUp defaults to.
        writer.frame_camera()
        output_path = _save_with_lock_fallback(writer, output_path)

    print("Exported {} object(s), {} mesh shape(s) total, to {}".format(
        len(objects), exported_shape_count, output_path
    ))
    return output_path


_LAST_DIR_OPTION_VAR = "m2skpLastExportDir"


def _suggested_export_name():
    """Name of the currently selected object, for pre-filling the save dialog -
    falls back to the scene's file name, then to a generic default."""
    selection = cmds.ls(selection=True, long=True, type="transform") or []
    if selection:
        return selection[0].split("|")[-1]
    scene_path = cmds.file(query=True, sceneName=True)
    if scene_path:
        return os.path.splitext(os.path.basename(scene_path))[0]
    return "export"


def export_with_dialog():
    """
    Same as export_selected_or_all(), but prompts with a normal Maya
    Save-As-style file browser first (defaulting to wherever you saved to
    last time, with the File name field pre-filled from the current
    selection) instead of silently overwriting a fixed path. This is what
    the shelf button calls.
    """
    if cmds.optionVar(exists=_LAST_DIR_OPTION_VAR):
        start_dir = cmds.optionVar(query=_LAST_DIR_OPTION_VAR)
    else:
        scene_path = cmds.file(query=True, sceneName=True)
        start_dir = os.path.dirname(scene_path) if scene_path else cmds.workspace(
            query=True, rootDirectory=True
        )

    # fileDialog2 has no separate "default file name" argument - passing the
    # suggested name as part of startingDirectory is the documented way to
    # pre-fill the File name field (works with the native Windows dialog).
    starting_path = os.path.join(start_dir, _suggested_export_name() + ".skp")

    result = cmds.fileDialog2(
        fileMode=0,  # any file, doesn't need to exist yet (save-style)
        fileFilter="SketchUp Files (*.skp)",
        startingDirectory=starting_path,
        caption="Export to SketchUp (.skp)",
        okCaption="Export",
    )
    if not result:
        return None  # user cancelled

    output_path = result[0]
    if not output_path.lower().endswith(".skp"):
        output_path += ".skp"

    cmds.optionVar(stringValue=(_LAST_DIR_OPTION_VAR, os.path.dirname(output_path)))

    try:
        exported_path = export_selected_or_all(output_path=output_path)
    except Exception as exc:
        _notify(
            "Export FAILED: {}".format(exc), color="#FF5555", position="midCenter", ok=False
        )
        # print() only reaches the Script Editor history. The actual field
        # next to the Command Line input at the bottom of the main Maya
        # window - the one that shows "// Result: ... //" after a native
        # File > Export - is driven by MGlobal.displayInfo/displayError, not
        # stdout. This is what actually reaches that field.
        om2.MGlobal.displayError("Export FAILED: {}".format(exc))
        print("// Error: {} //".format(exc))
        raise

    if exported_path:
        _notify(
            "Exported to {}".format(os.path.basename(exported_path)),
            color="#4BC351", position="midCenterTop", ok=True,
        )
        om2.MGlobal.displayInfo("// Result: {} //".format(exported_path))
        print("// Result: {} //".format(exported_path))
    return exported_path


def _notify(message, color, position, ok):
    """
    On-screen viewport toast so success/failure is obvious without having to
    check the Script Editor. Falls back to cmds.warning if inViewMessage
    isn't available for some reason (older Maya, batch mode, etc.).
    """
    try:
        cmds.inViewMessage(
            amg='<span style="color:{color};">{icon} {message}</span>'.format(
                color=color, icon=("OK" if ok else "FAILED"), message=message
            ),
            pos=position,
            fade=True,
            fadeStayTime=3000,
            fadeOutTime=800,
            alpha=0.9,
        )
    except Exception:
        cmds.warning(message)


# ---------------------------------------------------------------------------
# Shelf button setup:
#   Preferred: run install_shelf_button.install() once (see that file) - it
#   sets up the button with the icon and cleans up old copies automatically.
#
#   Manual alternative - this file lives in Documents/maya/scripts, which is
#   already on Maya's Python path, so no sys.path setup is needed:
#
#      import maya_export_to_skp
#      try:
#          reload(maya_export_to_skp)  # Python 2 (Maya 2018 and older) - builtin
#      except NameError:
#          import importlib
#          importlib.reload(maya_export_to_skp)  # Python 3 (Maya 2022+)
#      maya_export_to_skp.export_with_dialog()
# ---------------------------------------------------------------------------
