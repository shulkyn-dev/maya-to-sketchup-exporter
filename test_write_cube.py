"""
Smoke test for sketchup_writer.py - run this BEFORE touching Maya at all.

Builds a simple 10x10x10 cm colored cube and saves it as test_cube.skp.
If this produces a file that opens correctly in SketchUp, the DLL wrapper
is proven to work end-to-end.

Run:  python test_write_cube.py
"""

import os
from sketchup_writer import SketchUpWriter, INCHES_PER_CM

OUTPUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_cube.skp")
GROUPED_OUTPUT_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "test_two_grouped_cubes.skp"
)


def cm(v):
    return v * INCHES_PER_CM


def cube_geometry(size, offset=(0, 0, 0)):
    ox, oy, oz = offset
    v = [
        (ox, oy, oz), (ox + size, oy, oz), (ox + size, oy + size, oz), (ox, oy + size, oz),
        (ox, oy, oz + size), (ox + size, oy, oz + size),
        (ox + size, oy + size, oz + size), (ox, oy + size, oz + size),
    ]
    faces = [
        [0, 1, 2, 3],  # bottom
        [7, 6, 5, 4],  # top
        [0, 4, 5, 1],  # front
        [1, 5, 6, 2],  # right
        [2, 6, 7, 3],  # back
        [3, 7, 4, 0],  # left
    ]
    return v, faces


def main():
    size = cm(10.0)  # 10 cm cube, converted to inches for SketchUp
    v, faces = cube_geometry(size)

    with SketchUpWriter() as writer:
        red = writer.create_material(name="TestRed", color=(200, 50, 50))
        writer.add_mesh(v, faces, material=red)
        writer.save(OUTPUT_PATH)
    print("OK - wrote {}".format(OUTPUT_PATH))

    # Second test: two separate cubes, each in its own SketchUp group -
    # proves objects stay independent instead of fusing into one mesh.
    with SketchUpWriter() as writer:
        red = writer.create_material(name="TestRed", color=(200, 50, 50))
        blue = writer.create_material(name="TestBlue", color=(50, 50, 200))

        v1, f1 = cube_geometry(size, offset=(0, 0, 0))
        group1 = writer.create_group(name="CubeOne")
        writer.add_mesh(v1, f1, material=red, entities=group1)

        v2, f2 = cube_geometry(size, offset=(cm(20.0), 0, 0))
        group2 = writer.create_group(name="CubeTwo")
        writer.add_mesh(v2, f2, material=blue, entities=group2)

        writer.save(GROUPED_OUTPUT_PATH)
    print("OK - wrote {}".format(GROUPED_OUTPUT_PATH))


if __name__ == "__main__":
    main()
