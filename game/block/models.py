
from __future__ import annotations

MODELS = {
    "cube": {
        "face_front": [0, 0, 0.5, 0, 0, 0, True],
        "face_back": [0, 0, -0.5, 0, 180, 0, True],
        "face_bottom": [0, 0.5, 0, -90, 0, 0, True],
        "face_top": [0, -0.5, 0, 90, 0, 0, True],
        "face_right": [0.5, 0, 0, 0, 90, 0, True],
        "face_left": [-0.5, 0, 0, 0, -90, 0, True],
    },
    "cross": {
        "face_front": [0, 0, 0, 0, 45, 0, False],
        "face_back": [0, 0, 0, 0, -45, 0, False],
    },
    "liquid": {
        "face_top": [0, 0.375, 0, -90, 0, 0, False],
    },
    "torch": {
        "face_front": [0, -0.1, 0, 0, 45, 0, False],
        "face_back": [0, -0.1, 0, 0, -45, 0, False],
    },
    "ladder": {
        "face_front": [0, 0, -0.4375, 0, 0, 0, False],
    },
    "rail": {
        "face_top": [0, -0.4375, 0, -90, 0, 0, False],
    },
    "farmland": {
        "face_front": [0, -0.03125, 0.5, 0, 0, 0, True],
        "face_back": [0, -0.03125, -0.5, 0, 180, 0, True],
        "face_bottom": [0, 0.4375, 0, -90, 0, 0, True],
        "face_top": [0, -0.5, 0, 90, 0, 0, True],
        "face_right": [0.5, -0.03125, 0, 0, 90, 0, True],
        "face_left": [-0.5, -0.03125, 0, 0, -90, 0, True],
    },
    "fire": {
        "plane_a": [0, 0, 0, 0, 45, 0, False],
        "plane_b": [0, 0, 0, 0, -45, 0, False],
    },
    "portal": {
        "portal": [0, 0, 0, 0, 0, 0, False],
        "plane_a_back": [0, 0, 0, 0, 45, 180, False],
        "plane_b_back": [0, 0, 0, 0, -45, 180, False],
    },
    "slab": {
        "face_front": [0, -0.25, 0.5, 0, 0, 0, True],
        "face_back": [0, -0.25, -0.5, 0, 180, 0, True],
        "face_bottom": [0, 0.5, 0, -90, 0, 0, True],
        "face_top": [0, 0.0, 0, 90, 0, 0, True],
        "face_right": [0.5, -0.25, 0, 0, 90, 0, True],
        "face_left": [-0.5, -0.25, 0, 0, -90, 0, True],
    },
    "redstone_wire": {},
    "button": {},
}
