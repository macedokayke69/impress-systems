"""Leitura de ficheiros STL (ASCII e binário).

Um STL é uma lista de triângulos sem índices nem unidades declaradas; cada
vérice aparece repetido. Guardamos a lista de triângulos tal como está e
pré-calculamos os vértices já normalizados (centrados na origem e escalados para
que a maior dimensão valha 1), porque é essa a forma usada no desenho.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

Vec3 = tuple[float, float, float]
Triangle = tuple[Vec3, Vec3, Vec3]

_HEADER = 80          # cabeçalho fixo do STL binário
_TRIANGLE = 50        # normal (12 bytes) + 3 vértices (36) + atributo (2)
_RECORD = struct.Struct("<12fH")


class StlError(ValueError):
    """Ficheiro que não é um STL válido."""


@dataclass
class Mesh:
    name: str
    triangles: list[Triangle]
    minimum: Vec3
    maximum: Vec3
    _normalized: tuple[float, ...] | None = field(default=None, repr=False)

    # ---------- informação geométrica ----------

    @property
    def triangle_count(self) -> int:
        return len(self.triangles)

    @property
    def size(self) -> Vec3:
        return tuple(self.maximum[i] - self.minimum[i] for i in range(3))  # type: ignore[return-value]

    @property
    def center(self) -> Vec3:
        return tuple((self.maximum[i] + self.minimum[i]) / 2 for i in range(3))  # type: ignore[return-value]

    def volume_mm3(self) -> float:
        """Volume pelo somatório de tetraedros (só faz sentido em modelos fechados)."""
        total = 0.0
        for a, b, c in self.triangles:
            total += (
                a[0] * (b[1] * c[2] - b[2] * c[1])
                - a[1] * (b[0] * c[2] - b[2] * c[0])
                + a[2] * (b[0] * c[1] - b[1] * c[0])
            )
        return abs(total) / 6.0

    # ---------- vértices prontos a desenhar ----------

    def normalized_vertices(self) -> tuple[float, ...]:
        """Vértices centrados e escalados (maior dimensão = 1), em sequência."""
        if self._normalized is None:
            cx, cy, cz = self.center
            scale = 1.0 / max(self.size or (1.0, 1.0, 1.0))
            flat: list[float] = []
            for triangle in self.triangles:
                for x, y, z in triangle:
                    flat.extend(((x - cx) * scale, (y - cy) * scale, (z - cz) * scale))
            self._normalized = tuple(flat)
        return self._normalized


def load_stl(path: str | Path) -> Mesh:
    """Lê um STL do disco e devolve um Mesh com os triângulos e a caixa envolvente."""
    file_path = Path(path)
    if not file_path.is_file():
        raise StlError(f"Ficheiro não encontrado: {file_path}")
    return load_stl_bytes(file_path.read_bytes(), file_path.name)


def load_stl_bytes(data: bytes, name: str = "modelo.stl") -> Mesh:
    """Lê um STL já em memória.

    É o que permite abrir um ficheiro escolhido pelo seletor quando a plataforma
    só devolve o conteúdo (`bytes`) e não o caminho no disco.
    """
    if len(data) < 96:
        raise StlError("O ficheiro é demasiado pequeno para ser um STL.")

    triangles = _parse_binary(data) if _looks_binary(data) else _parse_ascii(data)
    if not triangles:
        raise StlError("O STL não tem triângulos.")

    xs = [v[0] for tri in triangles for v in tri]
    ys = [v[1] for tri in triangles for v in tri]
    zs = [v[2] for tri in triangles for v in tri]

    return Mesh(
        name=name or "modelo.stl",
        triangles=triangles,
        minimum=(min(xs), min(ys), min(zs)),
        maximum=(max(xs), max(ys), max(zs)),
    )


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
