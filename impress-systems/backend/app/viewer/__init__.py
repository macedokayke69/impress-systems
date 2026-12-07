"""Visualizador 3D do Impress Systems (leitura de STL + render por software)."""

from .render import View, render, to_png
from .stl import Mesh, StlError, load_stl

__all__ = ["Mesh", "StlError", "View", "load_stl", "render", "to_png"]
