"""
One-time installer: adds a "M->SKP" button to your currently active Maya shelf.

This file lives in Documents/maya/scripts, which Maya automatically puts on
its Python path - so just running:

    import install_shelf_button
    install_shelf_button.install()

...in the Script Editor works with no sys.path setup needed, from any Maya
version on this machine. If you ever copy this whole folder somewhere else,
PROJECT_DIR below re-derives itself from this file's own location, so nothing
needs to be edited by hand.

After that, clicking the shelf button exports the current selection (or the
whole scene if nothing is selected) straight to .skp next to your Maya file.
"""

import os

import maya.cmds as cmds
import maya.mel as mel

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))

BUTTON_COMMAND = """import sys
sdk_dir = r"{project_dir}"
if sdk_dir not in sys.path:
    sys.path.insert(0, sdk_dir)
import sketchup_writer
import maya_export_to_skp
try:
    reload(sketchup_writer)  # Python 2 (Maya 2018 and older) - builtin
    reload(maya_export_to_skp)
except NameError:
    import importlib
    importlib.reload(sketchup_writer)  # Python 3 (Maya 2022+)
    importlib.reload(maya_export_to_skp)
maya_export_to_skp.export_with_dialog()
""".format(project_dir=PROJECT_DIR)


ICON_NAME = "m2skp_icon.png"


def install():
    top_shelf = mel.eval("$tmp = $gShelfTopLevel;")
    current_shelf = cmds.tabLayout(top_shelf, query=True, selectTab=True)

    # Remove any previous copy of this button on the current shelf first, so
    # re-running install() (e.g. after a fix) replaces it instead of piling
    # up duplicates.
    for child in cmds.shelfLayout(current_shelf, query=True, childArray=True) or []:
        try:
            label = cmds.shelfButton(child, query=True, label=True)
        except Exception:
            continue
        if label == "M->SKP":
            cmds.deleteUI(child)

    cmds.shelfButton(
        parent=current_shelf,
        label="M->SKP",
        annotation="Export selected/all meshes from Maya directly to a SketchUp .skp file",
        image1=ICON_NAME,
        sourceType="python",
        command=BUTTON_COMMAND,
    )

    # Adding a shelf button only changes the live in-memory UI - it is NOT
    # written to disk until shelves are saved, which otherwise only happens
    # on a clean Maya exit. If Maya crashes, gets force-closed, or you never
    # quit normally, the button silently vanishes next launch even though
    # this script "succeeded". Save explicitly so it survives regardless.
    mel.eval("saveAllShelves $gShelfTopLevel;")

    print("Installed 'M->SKP' button on shelf: {} (shelf saved to disk)".format(current_shelf))


if __name__ == "__main__":
    install()
