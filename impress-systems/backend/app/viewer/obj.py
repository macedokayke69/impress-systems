"""Leitura de ficheiros OBJ (Wavefront).

O OBJ guarda uma lista de vértices (`v x y z`) e faces (`f a b c …`) que
referenciam esses vértices por posição (a partir de 1). As faces podem ter mais
de três vértices, por isso são divididas em triângulos em leque — é o mesmo
resultado que qualquer visualizador mostra.
"""

from __future__ import annotations

from pathlib import Path

from .mesh import Mesh, ModelError, Triangle, Vec3, build_mesh


def load_obj(path: str | Path) -> Mesh:
    file_path = Path(path)
    if not file_path.is_file():
        raise ModelError(f"Ficheiro não encontrado: {file_path}")
    return load_obj_bytes(file_path.read_bytes(), file_path.name)


def load_obj_bytes(data: bytes, name: str = "modelo.obj") -> Mesh:
    vertices: list[Vec3] = []
    triangles: list[Triangle] = []

    for raw in data.decode("utf-8", "replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue

        keyword, _, rest = line.partition(" ")
        if keyword == "v":
            parts = rest.split()
            if len(parts) < 3:
                continue
            try:
                vertices.append((float(parts[0]), float(parts[1]), float(parts[2])))
            except ValueError:
                continue
        elif keyword == "f":
            corners = _corners(rest, vertices)
            for index in range(1, len(corners) - 1):
                triangles.append((corners[0], corners[index], corners[index + 1]))

    return build_mesh(
        triangles, name or "modelo.obj", "O OBJ não tem faces com vértices."
    )


def _corners(rest: str, vertices: list[Vec3]) -> list[Vec3]:
    """Vértices de uma face (`f 1/2/3 4/5/6 …`), já resolvidos."""
    corners: list[Vec3] = []
    for token in rest.split():
        position = token.split("/")[0]
        if not position:
            continue
        try:
            index = int(position)
        except ValueError:
            continue
        # Índices negativos contam a partir do fim da lista.
        index = index - 1 if index > 0 else len(vertices) + index
        if 0 <= index < len(vertices):
            corners.append(vertices[index])
    return corners
