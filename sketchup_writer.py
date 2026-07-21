"""
Pure-Python ctypes wrapper around SketchUpAPI.dll (Trimble SketchUp C SDK).

Lets you build a SketchUp model from raw geometry (vertices/faces/materials)
and save it as a .skp file WITHOUT SketchUp itself being installed or running.

No compiler needed - this loads the SDK's precompiled DLL directly.

Signatures below were read from the real headers in sdk/headers/SketchUpAPI/,
not guessed. Every SU*Ref type in the C API is defined as:

    typedef struct { void* ptr; } SUxxxRef;

so a single ctypes Structure (SURef) models all of them.
"""

import ctypes
import math
import os

# ---------------------------------------------------------------------------
# Locate the DLL
# ---------------------------------------------------------------------------

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DLL_PATH = os.path.join(
    _THIS_DIR, "sdk", "binaries", "sketchup", "x64", "SketchUpAPI.dll"
)


# ---------------------------------------------------------------------------
# C struct definitions (must match the real headers exactly)
# ---------------------------------------------------------------------------

class SURef(ctypes.Structure):
    """Models every opaque SUxxxRef handle (SUModelRef, SUFaceRef, ...)."""
    _fields_ = [("ptr", ctypes.c_void_p)]

    def is_valid(self):
        return bool(self.ptr)


class SUPoint3D(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double), ("z", ctypes.c_double)]


class SUPoint2D(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


class SUVector3D(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double), ("z", ctypes.c_double)]


class SUBoundingBox3D(ctypes.Structure):
    _fields_ = [("min_point", SUPoint3D), ("max_point", SUPoint3D)]


class SUColor(ctypes.Structure):
    _fields_ = [
        ("red", ctypes.c_ubyte),
        ("green", ctypes.c_ubyte),
        ("blue", ctypes.c_ubyte),
        ("alpha", ctypes.c_ubyte),
    ]


class SUMaterialPositionInput(ctypes.Structure):
    _fields_ = [
        ("num_uv_coords", ctypes.c_size_t),
        ("uv_coords", SUPoint2D * 4),
        ("points", SUPoint3D * 4),
        ("material", SURef),
        ("projection", SUVector3D),
    ]


# SketchUp works internally in INCHES. 1 inch = 2.54 cm.
INCHES_PER_CM = 1.0 / 2.54


class SketchUpError(RuntimeError):
    def __init__(self, code, call):
        self.code = code
        # Python 2.7-compatible super() call - Maya 2018 ships Python 2.7.
        super(SketchUpError, self).__init__(
            "{} failed with SU_RESULT={}".format(call, code)
        )


# ---------------------------------------------------------------------------
# Low-level DLL binding
# ---------------------------------------------------------------------------

def _load_dll(dll_path):
    if not os.path.isfile(dll_path):
        # IOError, not FileNotFoundError - the latter doesn't exist in
        # Python 2.7 (Maya 2018's interpreter).
        raise IOError(
            "SketchUpAPI.dll not found at {}. "
            "Pass dll_path= explicitly if the SDK lives elsewhere.".format(dll_path)
        )
    # SketchUpAPI.dll depends on sibling DLLs in the same folder (e.g.
    # SketchUpCommonPreferences.dll). Plain ctypes.CDLL(full_path) does NOT
    # search that folder for dependencies - Windows searches the *host
    # process's* directory (Maya.exe) and the current working directory, not
    # the target DLL's own folder. That's why this loads fine when run
    # standalone from this folder (CWD == this folder) but fails with
    # WinError 126 inside Maya (CWD is wherever Maya started up). Explicitly
    # add the DLL's directory to the search path first.
    dll_dir = os.path.dirname(dll_path)
    try:
        os.add_dll_directory(dll_dir)  # Python 3.8+
    except AttributeError:
        pass  # Python 2.7 (Maya) / older Python 3 - no such function
    os.environ["PATH"] = dll_dir + os.pathsep + os.environ.get("PATH", "")

    dll = ctypes.CDLL(dll_path)

    REF = ctypes.POINTER(SURef)
    SIZE_P = ctypes.POINTER(ctypes.c_size_t)

    dll.SUInitialize.restype = None
    dll.SUInitialize.argtypes = []

    dll.SUTerminate.restype = None
    dll.SUTerminate.argtypes = []

    dll.SUModelCreate.restype = ctypes.c_int
    dll.SUModelCreate.argtypes = [REF]

    dll.SUModelRelease.restype = ctypes.c_int
    dll.SUModelRelease.argtypes = [REF]

    dll.SUModelGetEntities.restype = ctypes.c_int
    dll.SUModelGetEntities.argtypes = [SURef, REF]

    dll.SUModelSaveToFile.restype = ctypes.c_int
    dll.SUModelSaveToFile.argtypes = [SURef, ctypes.c_char_p]

    dll.SUGeometryInputCreate.restype = ctypes.c_int
    dll.SUGeometryInputCreate.argtypes = [REF]

    dll.SUGeometryInputRelease.restype = ctypes.c_int
    dll.SUGeometryInputRelease.argtypes = [REF]

    dll.SUGeometryInputAddVertex.restype = ctypes.c_int
    dll.SUGeometryInputAddVertex.argtypes = [SURef, ctypes.POINTER(SUPoint3D)]

    dll.SULoopInputCreate.restype = ctypes.c_int
    dll.SULoopInputCreate.argtypes = [REF]

    dll.SULoopInputAddVertexIndex.restype = ctypes.c_int
    dll.SULoopInputAddVertexIndex.argtypes = [SURef, ctypes.c_size_t]

    dll.SULoopInputEdgeSetSmooth.restype = ctypes.c_int
    dll.SULoopInputEdgeSetSmooth.argtypes = [SURef, ctypes.c_size_t, ctypes.c_bool]

    dll.SULoopInputEdgeSetSoft.restype = ctypes.c_int
    dll.SULoopInputEdgeSetSoft.argtypes = [SURef, ctypes.c_size_t, ctypes.c_bool]

    dll.SUGeometryInputAddFace.restype = ctypes.c_int
    dll.SUGeometryInputAddFace.argtypes = [SURef, REF, SIZE_P]

    dll.SUGeometryInputFaceSetFrontMaterialByPosition.restype = ctypes.c_int
    dll.SUGeometryInputFaceSetFrontMaterialByPosition.argtypes = [
        SURef, ctypes.c_size_t, ctypes.POINTER(SUMaterialPositionInput)
    ]

    dll.SUEntitiesFill.restype = ctypes.c_int
    dll.SUEntitiesFill.argtypes = [SURef, SURef, ctypes.c_bool]

    dll.SUMaterialCreate.restype = ctypes.c_int
    dll.SUMaterialCreate.argtypes = [REF]

    dll.SUMaterialSetColor.restype = ctypes.c_int
    dll.SUMaterialSetColor.argtypes = [SURef, ctypes.POINTER(SUColor)]

    dll.SUMaterialSetTexture.restype = ctypes.c_int
    dll.SUMaterialSetTexture.argtypes = [SURef, SURef]

    dll.SUMaterialSetName.restype = ctypes.c_int
    dll.SUMaterialSetName.argtypes = [SURef, ctypes.c_char_p]

    dll.SUMaterialSetOpacity.restype = ctypes.c_int
    dll.SUMaterialSetOpacity.argtypes = [SURef, ctypes.c_double]

    dll.SUMaterialSetUseOpacity.restype = ctypes.c_int
    dll.SUMaterialSetUseOpacity.argtypes = [SURef, ctypes.c_bool]

    dll.SUTextureCreateFromFile.restype = ctypes.c_int
    dll.SUTextureCreateFromFile.argtypes = [
        REF, ctypes.c_char_p, ctypes.c_double, ctypes.c_double
    ]

    dll.SUModelAddMaterials.restype = ctypes.c_int
    dll.SUModelAddMaterials.argtypes = [SURef, ctypes.c_size_t, ctypes.POINTER(SURef)]

    dll.SUGroupCreate.restype = ctypes.c_int
    dll.SUGroupCreate.argtypes = [REF]

    dll.SUGroupSetName.restype = ctypes.c_int
    dll.SUGroupSetName.argtypes = [SURef, ctypes.c_char_p]

    dll.SUGroupGetEntities.restype = ctypes.c_int
    dll.SUGroupGetEntities.argtypes = [SURef, REF]

    dll.SUEntitiesAddGroup.restype = ctypes.c_int
    dll.SUEntitiesAddGroup.argtypes = [SURef, SURef]

    dll.SUModelGetRenderingOptions.restype = ctypes.c_int
    dll.SUModelGetRenderingOptions.argtypes = [SURef, REF]

    dll.SURenderingOptionsSetValue.restype = ctypes.c_int
    dll.SURenderingOptionsSetValue.argtypes = [SURef, ctypes.c_char_p, SURef]

    dll.SUTypedValueCreate.restype = ctypes.c_int
    dll.SUTypedValueCreate.argtypes = [REF]

    dll.SUTypedValueRelease.restype = ctypes.c_int
    dll.SUTypedValueRelease.argtypes = [REF]

    dll.SUTypedValueSetInt32.restype = ctypes.c_int
    dll.SUTypedValueSetInt32.argtypes = [SURef, ctypes.c_int32]

    dll.SUTypedValueSetBool.restype = ctypes.c_int
    dll.SUTypedValueSetBool.argtypes = [SURef, ctypes.c_bool]

    dll.SUEntitiesGetBoundingBox.restype = ctypes.c_int
    dll.SUEntitiesGetBoundingBox.argtypes = [SURef, ctypes.POINTER(SUBoundingBox3D)]

    dll.SUModelGetCamera.restype = ctypes.c_int
    dll.SUModelGetCamera.argtypes = [SURef, REF]

    dll.SUCameraSetOrientation.restype = ctypes.c_int
    dll.SUCameraSetOrientation.argtypes = [
        SURef, ctypes.POINTER(SUPoint3D), ctypes.POINTER(SUPoint3D),
        ctypes.POINTER(SUVector3D),
    ]

    dll.SUCameraSetPerspective.restype = ctypes.c_int
    dll.SUCameraSetPerspective.argtypes = [SURef, ctypes.c_bool]

    dll.SUCameraSetPerspectiveFrustumFOV.restype = ctypes.c_int
    dll.SUCameraSetPerspectiveFrustumFOV.argtypes = [SURef, ctypes.c_double]

    dll.SUModelMergeCoplanarFaces.restype = ctypes.c_int
    dll.SUModelMergeCoplanarFaces.argtypes = [SURef]

    return dll


def _check(code, call):
    if code != 0:
        raise SketchUpError(code, call)


# ---------------------------------------------------------------------------
# High-level writer
# ---------------------------------------------------------------------------

class SketchUpWriter:
    """
    Usage:
        with SketchUpWriter() as w:
            mat = w.create_material(color=(200, 50, 50), texture_path="brick.jpg")
            w.add_mesh(vertices, faces, material=mat)
            w.save("output.skp")

    vertices: list of (x, y, z) tuples, already in SketchUp axes/units (inches).
    faces:    list of faces, each a list of vertex indices (3+ per face, planar).
    """

    def __init__(self, dll_path=None, show_edges=False):
        """
        show_edges: SketchUp's default style draws a black wireframe edge on
        top of every face ("Edges" in View > Edge Style). False (the default
        here) bakes the model's rendering options so it opens with edges off,
        instead of relying on whoever opens it to turn that off by hand.
        """
        self._dll = _load_dll(dll_path or DEFAULT_DLL_PATH)
        self._dll.SUInitialize()
        self._model = SURef()
        _check(self._dll.SUModelCreate(ctypes.byref(self._model)), "SUModelCreate")
        self._entities = SURef()
        _check(
            self._dll.SUModelGetEntities(self._model, ctypes.byref(self._entities)),
            "SUModelGetEntities",
        )
        self._materials = []  # keep refs alive until saved
        self.set_edges_visible(show_edges)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()

    def set_edges_visible(self, visible):
        """
        Toggles the model's baked-in "Edges" display style (View > Edge Style
        > Edges in SketchUp). This is a per-model rendering option, not a
        per-object setting - it affects the whole file's default appearance
        on open.
        """
        rendering_options = SURef()
        _check(
            self._dll.SUModelGetRenderingOptions(self._model, ctypes.byref(rendering_options)),
            "SUModelGetRenderingOptions",
        )
        # EdgeDisplayMode: 0 = EdgeDisplayNone, 1 = EdgeDisplayAll.
        value = SURef()
        _check(self._dll.SUTypedValueCreate(ctypes.byref(value)), "SUTypedValueCreate")
        _check(
            self._dll.SUTypedValueSetInt32(value, ctypes.c_int32(1 if visible else 0)),
            "SUTypedValueSetInt32",
        )
        _check(
            self._dll.SURenderingOptionsSetValue(
                rendering_options, b"EdgeDisplayMode", value
            ),
            "SURenderingOptionsSetValue",
        )
        _check(self._dll.SUTypedValueRelease(ctypes.byref(value)), "SUTypedValueRelease")

    def create_material(self, name=None, color=None, texture_path=None,
                         s_scale=1.0, t_scale=1.0, opacity=None):
        """
        color: (r, g, b) or (r, g, b, a) 0-255. texture_path: absolute image path.
        opacity: 0.0 (fully transparent) - 1.0 (fully opaque), or None to leave
                 the material fully opaque. Independent of any alpha channel
                 baked into the texture image itself.
        """
        mat = SURef()
        _check(self._dll.SUMaterialCreate(ctypes.byref(mat)), "SUMaterialCreate")

        if name:
            _check(
                self._dll.SUMaterialSetName(mat, name.encode("utf-8")),
                "SUMaterialSetName",
            )

        if color:
            r, g, b = color[0], color[1], color[2]
            a = color[3] if len(color) > 3 else 255
            su_color = SUColor(red=r, green=g, blue=b, alpha=a)
            _check(
                self._dll.SUMaterialSetColor(mat, ctypes.byref(su_color)),
                "SUMaterialSetColor",
            )

        if opacity is not None:
            _check(
                self._dll.SUMaterialSetOpacity(mat, ctypes.c_double(opacity)),
                "SUMaterialSetOpacity",
            )
            # SUMaterialSetOpacity alone is silently ignored unless this is
            # also set - SketchUp otherwise renders the material fully opaque.
            _check(
                self._dll.SUMaterialSetUseOpacity(mat, ctypes.c_bool(True)),
                "SUMaterialSetUseOpacity",
            )

        if texture_path:
            if not os.path.isfile(texture_path):
                raise SketchUpError(
                    9,  # SU_ERROR_NO_DATA
                    "SUTextureCreateFromFile: texture file does not exist on disk: {}"
                    .format(texture_path),
                )
            texture = SURef()
            _check(
                self._dll.SUTextureCreateFromFile(
                    ctypes.byref(texture),
                    texture_path.encode("utf-8"),
                    ctypes.c_double(s_scale),
                    ctypes.c_double(t_scale),
                ),
                "SUTextureCreateFromFile (file: {})".format(texture_path),
            )
            _check(self._dll.SUMaterialSetTexture(mat, texture), "SUMaterialSetTexture")

        self._materials.append(mat)
        return mat

    def create_group(self, name=None):
        """
        Creates a new group in the model (or in the current group's parent -
        this always nests directly under the root model) and returns an
        entities handle. Pass that handle as `entities=` to add_mesh() so the
        mesh lands inside this group instead of the flat root model.

        Use one group per source object so a multi-object scene doesn't turn
        into one fused blob of faces in SketchUp.
        """
        group = SURef()
        _check(self._dll.SUGroupCreate(ctypes.byref(group)), "SUGroupCreate")
        if name:
            _check(
                self._dll.SUGroupSetName(group, name.encode("utf-8")), "SUGroupSetName"
            )
        entities = SURef()
        _check(
            self._dll.SUGroupGetEntities(group, ctypes.byref(entities)),
            "SUGroupGetEntities",
        )
        _check(self._dll.SUEntitiesAddGroup(self._entities, group), "SUEntitiesAddGroup")
        return entities

    def add_mesh(self, vertices, faces, material=None, entities=None, face_uvs=None,
                 smooth_edges=None):
        """
        vertices: [(x, y, z), ...] in inches, SketchUp axes (Z-up).
        faces:    [[i0, i1, i2, ...], ...] indices into `vertices`, planar, CCW
                   when viewed from the "front" (outside) of the face.
        material: handle returned by create_material(), or None.
        entities: handle returned by create_group(), or None for the root model.
        face_uvs: optional, parallel to `faces` - for each face, a list of
                  (u, v) tuples (same order/length as that face's vertex
                  indices) taken from the source mesh's real UVs. Without this,
                  SketchUp falls back to its own default planar projection,
                  which ignores the source UV layout and commonly produces
                  wrong texture tiling density. Only meaningful when a
                  textured `material` is given; ignored for plain-color
                  materials or when material is None.
        smooth_edges: optional set of frozenset({vertex_a, vertex_b}) pairs
                  (using the same vertex indices as `faces`) that should be
                  rendered with smooth/soft shading across them, matching the
                  source mesh's soft-edge normals. Without this, SketchUp
                  draws every face boundary as a hard facet - fine for actual
                  hard edges, but makes anything meant to look smoothly
                  curved (a cylinder, a rounded fillet) look chunky/faceted.
        """
        target_entities = entities if entities is not None else self._entities
        geom = SURef()
        _check(self._dll.SUGeometryInputCreate(ctypes.byref(geom)), "SUGeometryInputCreate")

        for (x, y, z) in vertices:
            pt = SUPoint3D(x=x, y=y, z=z)
            _check(
                self._dll.SUGeometryInputAddVertex(geom, ctypes.byref(pt)),
                "SUGeometryInputAddVertex",
            )

        for face_index, face in enumerate(faces):
            loop = SURef()
            _check(self._dll.SULoopInputCreate(ctypes.byref(loop)), "SULoopInputCreate")
            for vertex_index in face:
                _check(
                    self._dll.SULoopInputAddVertexIndex(loop, ctypes.c_size_t(vertex_index)),
                    "SULoopInputAddVertexIndex",
                )

            if smooth_edges:
                n = len(face)
                for k in range(n):
                    edge_key = frozenset((face[k], face[(k + 1) % n]))
                    if edge_key in smooth_edges:
                        _check(
                            self._dll.SULoopInputEdgeSetSmooth(
                                loop, ctypes.c_size_t(k), ctypes.c_bool(True)
                            ),
                            "SULoopInputEdgeSetSmooth",
                        )
                        _check(
                            self._dll.SULoopInputEdgeSetSoft(
                                loop, ctypes.c_size_t(k), ctypes.c_bool(True)
                            ),
                            "SULoopInputEdgeSetSoft",
                        )

            added_index = ctypes.c_size_t(0)
            _check(
                self._dll.SUGeometryInputAddFace(
                    geom, ctypes.byref(loop), ctypes.byref(added_index)
                ),
                "SUGeometryInputAddFace",
            )
            # NOTE: `loop` is deallocated internally by SUGeometryInputAddFace on success.

            if material is not None:
                mat_input = SUMaterialPositionInput()
                uvs = face_uvs[face_index] if face_uvs else None
                if uvs:
                    n = min(len(uvs), len(face), 4)
                    mat_input.num_uv_coords = n
                    for k in range(n):
                        vx, vy, vz = vertices[face[k]]
                        u, v = uvs[k]
                        mat_input.points[k] = SUPoint3D(x=vx, y=vy, z=vz)
                        mat_input.uv_coords[k] = SUPoint2D(x=u, y=v)
                else:
                    mat_input.num_uv_coords = 0  # SketchUp's default projection
                mat_input.material = material
                _check(
                    self._dll.SUGeometryInputFaceSetFrontMaterialByPosition(
                        geom, added_index, ctypes.byref(mat_input)
                    ),
                    "SUGeometryInputFaceSetFrontMaterialByPosition",
                )

        _check(
            self._dll.SUEntitiesFill(target_entities, geom, ctypes.c_bool(True)),
            "SUEntitiesFill",
        )
        _check(self._dll.SUGeometryInputRelease(ctypes.byref(geom)), "SUGeometryInputRelease")

    def merge_coplanar_faces(self):
        """
        Merges adjacent faces that lie in the same plane into fewer, larger
        faces. Built into the SketchUp SDK itself - not something we compute.
        Useful for cleaning up meshes exported with lots of internal
        triangulation (e.g. a flat disc modeled as a triangle fan): the
        whole flat region collapses down to one or a few faces instead of
        dozens of little triangles.
        """
        _check(
            self._dll.SUModelMergeCoplanarFaces(self._model), "SUModelMergeCoplanarFaces"
        )

    def frame_camera(self, direction=(0.6, -0.9, 0.5), fov_degrees=35.0, margin=1.3):
        """
        Points the model's default camera at the model's own bounding box
        center, in perspective, from an elevated 3/4 angle - so opening the
        file shows a nice framed view of the model instead of SketchUp's
        default (which can be an arbitrary/top-down view depending on what
        was last active when the model was authored).

        direction:   unit-ish vector (any length) from the model center to
                     the camera eye, in SketchUp axes (Z-up). Default is an
                     elevated front-right 3/4 view.
        fov_degrees: vertical field of view, explicitly set rather than left
                     at whatever SketchUp's default happens to be - the
                     distance below is computed FROM this value via actual
                     perspective trig, so if fov_degrees is left at whatever
                     the app default is instead, the fit math doesn't match
                     what's actually rendered and the model can crop out of
                     frame. This was the bug in an earlier version, which
                     just used a flat multiple of the bounding box diagonal
                     with no FOV term at all.
        margin:      extra breathing room multiplier applied on top of the
                     distance that exactly fits the model's bounding sphere
                     in frame (1.0 = tightest fit, edges touch the frame).
        """
        bbox = SUBoundingBox3D()
        _check(
            self._dll.SUEntitiesGetBoundingBox(self._entities, ctypes.byref(bbox)),
            "SUEntitiesGetBoundingBox",
        )
        cx = (bbox.min_point.x + bbox.max_point.x) / 2.0
        cy = (bbox.min_point.y + bbox.max_point.y) / 2.0
        cz = (bbox.min_point.z + bbox.max_point.z) / 2.0
        dx = bbox.max_point.x - bbox.min_point.x
        dy = bbox.max_point.y - bbox.min_point.y
        dz = bbox.max_point.z - bbox.min_point.z
        diagonal = (dx * dx + dy * dy + dz * dz) ** 0.5
        if diagonal < 1e-6:
            return  # empty/degenerate model - nothing sensible to frame

        dlen = sum(c * c for c in direction) ** 0.5
        ux, uy, uz = (c / dlen for c in direction)

        # Distance at which a sphere of this radius exactly fills the frame
        # vertically, for a perspective camera with this (vertical) FOV:
        # radius = distance * tan(fov/2)  =>  distance = radius / tan(fov/2).
        # Using the full bounding-box diagonal as the radius (rather than a
        # tighter fit) is deliberately conservative so the model can't clip
        # regardless of its aspect ratio or which way it's oriented in view.
        half_fov_rad = math.radians(fov_degrees / 2.0)
        radius = diagonal / 2.0
        distance = (radius / math.tan(half_fov_rad)) * margin

        eye = SUPoint3D(x=cx + ux * distance, y=cy + uy * distance, z=cz + uz * distance)
        target = SUPoint3D(x=cx, y=cy, z=cz)
        up = SUVector3D(x=0.0, y=0.0, z=1.0)

        camera = SURef()
        _check(
            self._dll.SUModelGetCamera(self._model, ctypes.byref(camera)), "SUModelGetCamera"
        )
        _check(
            self._dll.SUCameraSetPerspective(camera, ctypes.c_bool(True)),
            "SUCameraSetPerspective",
        )
        _check(
            self._dll.SUCameraSetPerspectiveFrustumFOV(camera, ctypes.c_double(fov_degrees)),
            "SUCameraSetPerspectiveFrustumFOV",
        )
        _check(
            self._dll.SUCameraSetOrientation(
                camera, ctypes.byref(eye), ctypes.byref(target), ctypes.byref(up)
            ),
            "SUCameraSetOrientation",
        )

    def save(self, file_path):
        code = self._dll.SUModelSaveToFile(self._model, file_path.encode("utf-8"))
        if code == 7:  # SU_ERROR_SERIALIZATION
            raise SketchUpError(
                code,
                "SUModelSaveToFile - could not write '{}'. Most likely the file is "
                "currently open in SketchUp (close it there first) or the folder "
                "isn't writable.".format(file_path),
            )
        _check(code, "SUModelSaveToFile")

    def close(self):
        if self._model.is_valid():
            self._dll.SUModelRelease(ctypes.byref(self._model))
        self._dll.SUTerminate()
