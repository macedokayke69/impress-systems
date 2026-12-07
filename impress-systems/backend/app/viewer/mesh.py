"""Malha triangulada partilhada pelos leitores de STL, 3MF e OBJ.

Os três formatos acabam na mesma estrutura: uma lista de triângulos com as
dimensões da caixa envolvente já calculadas. Assim o desenho, o zoom e o
cálculo do volume são iguais para qualquer formato.
"""

from __future__ import annotations

from dataclasses import dataclass, field

Vec3 = tuple[float, float, float]
Triangle = tuple[Vec3, Vec3, Vec3]


class ModelError(ValueError):
    """Ficheiro que a aplicação não consegue interpretar."""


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


def build_mesh(triangles: list[Triangle], name: str, empty_message: str) -> Mesh:
    """Cria o Mesh a partir dos triângulos, calculando a caixa envolvente."""
    if not triangles:
        raise ModelError(empty_message)

    xs = [v[0] for tri in triangles for v in tri]
    ys = [v[1] for tri in triangles for v in tri]
    zs = [v[2] for tri in triangles for v in tri]

    return Mesh(
        name=name,
        triangles=triangles,
        minimum=(min(xs), min(ys), min(zs)),
        maximum=(max(xs), max(ys), max(zs)),
    )
