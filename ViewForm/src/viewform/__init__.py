# SPDX-License-Identifier: GPL-3.0-or-later
"""ViewForm for Blender. Importing the package alone does not touch a scene."""

bl_info = {
    "name": "ViewForm • 视角驱动面部修形",
    "author": "porfeng × GPT 6.3 Astra",
    "version": (0, 1, 1),
    "blender": (5, 0, 0),
    "location": "3D View > Sidebar > ViewForm",
    "category": "Animation",
    "description": "Bind camera-angle corrective shape keys without an autoexec dependency",
}


def register():
    from . import ui

    ui.register()


def unregister():
    from . import ui

    ui.unregister()
