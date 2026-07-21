# Maya → SketchUp Direct Exporter

A Maya shelf tool that writes native `.skp` files directly from a Maya scene —
no SketchUp installation, no intermediate FBX, no third-party import plugin
in the loop.

## Why

The usual workflow for getting a textured Maya model into SketchUp is: export
FBX → import through a plugin (e.g. Skimp) inside SketchUp → save. That's
three tools and a manual round trip for something that happens dozens of
times a week. This tool collapses it to one click inside Maya: select an
object (or nothing, for the whole scene), pick a save path, get a `.skp`
file.

It talks to Trimble's official **SketchUp C SDK** (`SketchUpAPI.dll`)
directly through Python's `ctypes` — no C++ compiler involved, no SketchUp
process needs to be running.

## What it transfers

- Geometry, converted to SketchUp's units/axes (inches, Z-up).
- Materials — solid color or texture, read straight off the Maya shader.
- Real per-face UV coordinates (not SketchUp's default planar projection).
- Material opacity/transparency.
- Soft/hard edge flags from Maya, mapped to SketchUp's smooth/soft edge
  shading — the closest equivalent SketchUp's renderer offers to Maya's
  vertex-normal smoothing (SketchUp has no true smooth-shaded curved
  surfaces; see *Notable engineering problems* below for why).
- Each selected top-level object becomes its own SketchUp group.
- A sensible default camera framing the model, instead of opening on a
  random view.

## Notable engineering problems solved along the way

- **UV correspondence bug on n-gons.** SketchUp's `SUMaterialPositionInput`
  only accepts up to 4 point/UV correspondences per face. For triangles and
  quads that's an exact match; for a genuine n-gon (5+ vertices) it silently
  used only the first 4 vertices, dropping the rest — which showed up as
  texture tiling that looked right in some spots and stretched in others.
  Fixed with a fan-triangulation pass that only touches faces with more than
  4 vertices, splitting them into triangles with exact per-vertex UV
  interpolation, while leaving already-clean triangles/quads untouched (no
  unnecessary geometry growth on well-modeled meshes).
- **Camera framing math.** The initial camera distance formula ignored field
  of view entirely, so models routinely opened cropped. Fixed by setting an
  explicit FOV and deriving distance from actual perspective trigonometry
  (`distance = (diagonal / 2) / tan(fov / 2) * margin`), verified with a
  standalone save → reload → read-back test.
- **SketchUp has no per-vertex normal interpolation.** Unlike Maya/most
  real-time renderers, SketchUp always shades a face as a single flat plane
  from its true geometric normal — there is no shader-level curvature fake.
  Confirmed by reading through the full public SDK header set: every
  normal-related function is a getter (`SUFaceGetNormal`,
  `SUMeshHelperGetNormals`, ...), there is no setter anywhere. The
  smooth/soft edge flags this tool transfers are the entire available lever
  — they blend the seam between adjacent faces, they cannot curve a face's
  interior. Genuinely reducing facet visibility means denser source geometry,
  not more exporter cleverness.
- **Windows Python 2/3 split.** Maya 2018 ships Python 2.7.11: no f-strings,
  no `FileNotFoundError`, `reload()` is a builtin instead of an
  `importlib` function, and non-ASCII characters anywhere in the source
  (even in comments) break parsing without an explicit encoding. Handled
  with `try/except NameError` fallbacks and keeping the whole codebase
  ASCII-only, rather than dropping Python 2.7 support.
- **`MItMeshPolygon`/`MItMeshEdge` iterator convention mismatch.** Different
  Maya API versions disagree on whether `.next()` takes an argument.
  Wrapped in a small `_iter_next()` helper that tries both, instead of
  hardcoding one convention.
- **File-lock-safe saving.** Writing to a `.skp` file that's currently open
  in SketchUp itself fails with an OS-level exclusive-lock error
  (`SU_ERROR_SERIALIZATION`) that can't be overridden from an external
  process. Instead of failing the export, it automatically falls back to an
  adjacent filename (`name_2.skp`, `name_3.skp`, ...).

## Structure

- `sketchup_writer.py` — the `ctypes` wrapper around `SketchUpAPI.dll`.
  Every opaque `SU*Ref` type in the C SDK is defined identically
  (`typedef struct { void* ptr; } SUxxxRef;`), which makes a single ctypes
  `Structure` enough to model all of them. Handles model/geometry/material
  creation, UV correspondence, edge smoothing, camera framing, and saving.
- `maya_export_to_skp.py` — the Maya-side half. Reads scene geometry via
  `maya.api.OpenMaya`, resolves materials/UVs/opacity from shading networks,
  triangulates only where needed, and drives `sketchup_writer`.
- `install_shelf_button.py` — adds the shelf button and persists it so it
  survives a Maya restart.
- `make_icon.py` — generates the custom shelf icon (Pillow).
- `test_write_cube.py` — a standalone smoke test that exercises the writer
  without Maya running.

## Setup

This repo does **not** include Trimble's `SketchUpAPI.dll` — it's a
third-party binary redistributed under Trimble's own SDK license, not this
project's to publish. To run this yourself:

1. Get the SketchUp C SDK from Trimble's developer site.
2. Place the Windows x64 build at `sdk/binaries/sketchup/x64/SketchUpAPI.dll`
   relative to this folder (or pass `dll_path=` explicitly when constructing
   `SketchUpWriter`).
3. Copy this folder into a location on Maya's Python path (e.g.
   `Documents/maya/scripts/`) and run `install_shelf_button.install()` once
   from Maya's Script Editor.

## Known limitations

- SketchUp accepts at most 4 texture correspondence points per face; the
  fan-triangulation pass handles this for n-gons, but extremely non-planar,
  non-rectangular topology can still show minor seams at face boundaries.
- Materials are read from `color`/`baseColor`/`diffuseColor`/`opacity`/
  `transparency` attributes — covers Lambert/Blinn/Phong/StandardSurface;
  exotic shading networks (layered textures, triplanar projections) aren't
  resolved.
- Windows-only (the SDK binary is a native Windows x64 build).

## License

Code in this repository is MIT-licensed. The SketchUp SDK itself is
Trimble's and is not included here — see *Setup* above.
