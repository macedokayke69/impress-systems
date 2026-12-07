"""Visualizador 3D do Impress Systems (STL/3MF/OBJ + render por software)."""

from .formats import EXTENSIONS, SUPPORTED, kind_from_name, load_model, load_model_bytes
from .mesh import Mesh, ModelError, Triangle, Vec3
from .obj import load_obj, load_obj_bytes
from .render import View, render, to_png
from .stl import StlError, load_stl, load_stl_bytes
from .threemf import load_3mf, load_3mf_bytes

__all__ = [
    "EXTENSIONS",
    "Mesh",
    "ModelError",
    "SUPPORTED",
    "StlError",
    "Triangle",
    "Vec3",
    "View",
    "kind_from_name",
    "load_3mf",
    "load_3mf_bytes",
    "load_model",
    "load_model_bytes",
    "load_obj",
    "load_obj_bytes",
    "load_stl",
    "load_stl_bytes",
    "render",
    "to_png",
]
