"""Escolha do leitor certo: STL, 3MF ou OBJ.

A extensão decide; quando não há extensão (ou não é conhecida) o conteúdo é
inspecionado: um 3MF começa por `PK` (ZIP), um STL tem `facet`/`vertex` e um OBJ
tem linhas `v …` e `f …`.
"""

from __future__ import annotations

from pathlib import Path

from .mesh import Mesh, ModelError
from .obj import load_obj, load_obj_bytes
from .stl import load_stl, load_stl_bytes
from .threemf import load_3mf, load_3mf_bytes

SUPPORTED = ("stl", "3mf", "obj")
EXTENSIONS = list(SUPPORTED)
LABELS = {"stl": "STL", "3mf": "3MF", "obj": "OBJ"}


def load_model(path: str | Path) -> Mesh:
    """Lê um ficheiro 3D do disco, seja STL, 3MF ou OBJ."""
    file_path = Path(path)
    if not file_path.is_file():
        raise ModelError(f"Ficheiro não encontrado: {file_path}")
    return load_model_bytes(file_path.read_bytes(), file_path.name)


def load_model_bytes(data: bytes, name: str = "modelo") -> Mesh:
    """Lê um modelo já em memória, escolhendo o leitor pelo nome ou conteúdo."""
    kind = kind_from_name(name) or sniff(data)
    if kind == "stl":
        return load_stl_bytes(data, name or "modelo.stl")
    if kind == "3mf":
        return load_3mf_bytes(data, name or "modelo.3mf")
    if kind == "obj":
        return load_obj_bytes(data, name or "modelo.obj")
    raise ModelError(
        "Formato não reconhecido. Esta versão abre STL, 3MF e OBJ."
    )


def kind_from_name(name: str | None) -> str | None:
    """`peça.STL` → 'stl'; devolve None se a extensão não for suportada."""
    suffix = Path((name or "").strip()).suffix.lower().lstrip(".")
    return suffix if suffix in SUPPORTED else None


def sniff(data: bytes) -> str | None:
    """Adivinha o formato pelo conteúdo do ficheiro."""
    if data[:2] == b"PK":
        return "3mf"
    head = data[:4096].lstrip()
    if head.startswith(b"solid") or b"facet normal" in data[:4096]:
        return "stl"
    lower = data[:4096].lower()
    if b"\nv " in lower or b"\nf " in lower:
        return "obj"
    return None


def label_for(name: str | None) -> str:
    kind = kind_from_name(name)
    return LABELS.get(kind or "", "—")
