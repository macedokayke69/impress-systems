"""Visualizador 3D do Impress Systems (leitura de STL + render por software)."""

from .render import View, render, to_png
from .stl import Mesh, StlError, load_stl, load_stl_bytes

__all__ = ["Mesh", "StlError", "View", "load_stl", "load_stl_bytes", "render", "to_png"]
