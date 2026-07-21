"""
Generates a custom shelf icon for the Maya -> SketchUp exporter button and
drops it into Maya's user icons folder so `image1="m2skp_icon.png"` resolves
without needing a full path.

Run with plain Python (needs Pillow): python make_icon.py
"""

import math
import os

from PIL import Image, ImageDraw

SIZE = 32
OUT_NAME = "m2skp_icon.png"

# Maya teal (brand-ish) and a warm export-arrow orange, matching the vibe of
# the tools involved without literally copying either app's logo.
TEAL_DARK = (0, 82, 92, 255)
TEAL_MID = (0, 130, 140, 255)
TEAL_LIGHT = (100, 210, 210, 255)
ORANGE = (255, 140, 40, 255)
ORANGE_DARK = (200, 95, 20, 255)


def hexagon_points(cx, cy, r):
    return [
        (cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))
        for a in (270, 330, 30, 90, 150, 210)
    ]


def draw_iso_cube(draw, cx, cy, r):
    """Simple isometric cube: hexagon split into 3 rhombi (classic 'geometry' icon)."""
    top, top_r, bot_r, bot, bot_l, top_l = hexagon_points(cx, cy, r)
    center = (cx, cy)
    draw.polygon([top, top_r, center, top_l], fill=TEAL_LIGHT)      # top face
    draw.polygon([top_r, bot_r, bot, center], fill=TEAL_MID)        # right face
    draw.polygon([center, bot, bot_l, top_l], fill=TEAL_DARK)       # left face
    draw.line([top, top_r, bot_r, bot, bot_l, top_l, top], fill=(0, 40, 45, 255), width=1)
    draw.line([center, top], fill=(0, 40, 45, 180), width=1)
    draw.line([center, bot_r], fill=(0, 40, 45, 180), width=1)
    draw.line([center, bot_l], fill=(0, 40, 45, 180), width=1)


def draw_export_arrow(draw, x0, y0, x1, y1, width=3, color=ORANGE, head=5):
    draw.line([x0, y0, x1, y1], fill=color, width=width)
    angle = math.atan2(y1 - y0, x1 - x0)
    for side in (1, -1):
        a = angle + math.radians(150 * side)
        draw.line(
            [x1, y1, x1 + head * math.cos(a), y1 + head * math.sin(a)],
            fill=color, width=width,
        )


def main():
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    draw_iso_cube(draw, cx=13, cy=14, r=11)
    draw_export_arrow(draw, 16, 22, 27, 9, width=3, color=ORANGE)
    draw_export_arrow(draw, 16, 22, 27, 9, width=1, color=ORANGE_DARK)

    out_dir = os.path.dirname(os.path.abspath(__file__))
    local_path = os.path.join(out_dir, OUT_NAME)
    img.save(local_path)
    print("Wrote {}".format(local_path))

    maya_icons_dir = os.path.join(
        os.path.expanduser("~"), "Documents", "maya", "2018", "prefs", "icons"
    )
    if os.path.isdir(maya_icons_dir):
        maya_path = os.path.join(maya_icons_dir, OUT_NAME)
        img.save(maya_path)
        print("Wrote {}".format(maya_path))


if __name__ == "__main__":
    main()
