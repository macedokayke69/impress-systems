"""Leitura de ficheiros STL (ASCII e binário).

Um STL é uma lista de triângulos sem índices nem unidades declaradas; cada
vérice aparece repetido. Guardamos a lista de triângulos tal como está e
pré-calculamos os vértices já normalizados (centrados na origem e escalados para
que a maior dimensão valha 1), porque é essa a forma usada no desenho.
"""

from __future__ import annotations

import struct
from pathlib import Path

from .mesh import Mesh, ModelError, Triangle, Vec3, build_mesh

# Mantido para o código que já usava o nome antigo do erro.
StlError = ModelError

_HEADER = 80          # cabeçalho fixo do STL binário
_TRIANGLE = 50        # normal (12 bytes) + 3 vértices (36) + atributo (2)
_RECORD = struct.Struct("<12fH")


def load_stl(path: str | Path) -> Mesh:
    """Lê um STL do disco e devolve um Mesh com os triângulos e a caixa envolvente."""
    file_path = Path(path)
    if not file_path.is_file():
        raise ModelError(f"Ficheiro não encontrado: {file_path}")
    return load_stl_bytes(file_path.read_bytes(), file_path.name)


def load_stl_bytes(data: bytes, name: str = "modelo.stl") -> Mesh:
    """Lê um STL já em memória.

    É o que permite abrir um ficheiro escolhido pelo seletor quando a plataforma
    só devolve o conteúdo (`bytes`) e não o caminho no disco.
    """
    if len(data) < 96:
        raise ModelError("O ficheiro é demasiado pequeno para ser um STL.")

    triangles = _parse_binary(data) if _looks_binary(data) else _parse_ascii(data)
    return build_mesh(triangles, name or "modelo.stl", "O STL não tem triângulos.")


def _looks_binary(data: bytes) -> bool:
    """Binário se o número de triângulos do cabeçalho bate com o tamanho do ficheiro."""
    declared = struct.unpack_from("<I", data, _HEADER)[0]
    if _HEADER + 4 + declared * _TRIANGLE == len(data):
        return True
    return not data[:5].lower().startswith(b"solid")


def _parse_binary(data: bytes) -> list[Triangle]:
    declared = struct.unpack_from("<I", data, _HEADER)[0]
    limit = min(declared, (len(data) - _HEADER - 4) // _TRIANGLE)
    triangles: list[Triangle] = []
    offset = _HEADER + 4
    for _ in range(limit):
        values = _RECORD.unpack_from(data, offset)
        triangles.append(
            (
                (values[3], values[4], values[5]),
                (values[6], values[7], values[8]),
                (values[9], values[10], values[11]),
            )
        )
        offset += _TRIANGLE
    return triangles


def _parse_ascii(data: bytes) -> list[Triangle]:
    text = data.decode("utf-8", "replace")
    vertices: list[Vec3] = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 4 and parts[0] == "vertex":
            try:
                vertices.append((float(parts[1]), float(parts[2]), float(parts[3])))
            except ValueError:
                continue
    return [
        (vertices[i], vertices[i + 1], vertices[i + 2])
        for i in range(0, len(vertices) - 2, 3)
    ]
