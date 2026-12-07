"""Leitura de ficheiros 3MF (3D Manufacturing Format).

Um 3MF é um ZIP com partes XML. A malha está em `3D/3dmodel.model`: uma lista de
vértices, triângulos por índice e um `<build>` que diz quais os objetos a
imprimir e com que transformação (4×3: as três primeiras colunas rodam/escalam,
a última linha desloca). As unidades do ficheiro (`unit`) são convertidas para
milímetros, para as medidas baterem com o STL.
"""

from __future__ import annotations

import io
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .mesh import Mesh, ModelError, Triangle, Vec3, build_mesh

DEFAULT_PART = "3D/3dmodel.model"
UNIT_TO_MM = {
    "micron": 0.001,
    "millimeter": 1.0,
    "centimeter": 10.0,
    "inch": 25.4,
    "foot": 304.8,
    "meter": 1000.0,
}
IDENTITY = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0)
MAX_DEPTH = 4   # componentes dentro de componentes


def load_3mf(path: str | Path) -> Mesh:
    file_path = Path(path)
    if not file_path.is_file():
        raise ModelError(f"Ficheiro não encontrado: {file_path}")
    return load_3mf_bytes(file_path.read_bytes(), file_path.name)


def load_3mf_bytes(data: bytes, name: str = "modelo.3mf") -> Mesh:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ModelError("O ficheiro não é um pacote 3MF (ZIP) válido.") from None

    parts = [item for item in archive.namelist() if item.lower().endswith(".model")]
    if not parts:
        raise ModelError("O pacote 3MF não tem a parte de malha (.model).")

    part = DEFAULT_PART if DEFAULT_PART in archive.namelist() else parts[0]
    try:
        root = ET.fromstring(archive.read(part))
    except ET.ParseError as error:
        raise ModelError(f"XML inválido no 3MF: {error}") from None

    unit = (root.attrib.get("unit") or "millimeter").strip().lower()
    scale = UNIT_TO_MM.get(unit, 1.0)

    objects: dict[str, ET.Element] = {}
    items: list[ET.Element] = []
    for element in root.iter():
        tag = _tag(element)
        if tag == "object" and element.attrib.get("id"):
            objects[element.attrib["id"]] = element
        elif tag == "item":
            items.append(element)

    triangles: list[Triangle] = []
    if items:
        for item in items:
            target = objects.get(item.attrib.get("objectid", ""))
            if target is not None:
                _collect(target, objects, _transform(item.attrib.get("transform")), 0, triangles)
    else:
        # Sem <build> (raro): usa todos os objetos com malha.
        for element in objects.values():
            _collect(element, objects, IDENTITY, 0, triangles)

    if scale != 1.0:
        triangles = [
            tuple(  # type: ignore[misc]
                (x * scale, y * scale, z * scale) for x, y, z in triangle
            )
            for triangle in triangles
        ]

    return build_mesh(
        triangles, name or "modelo.3mf", "O 3MF não tem triângulos para mostrar."
    )


def _tag(element: ET.Element) -> str:
    """Nome do elemento sem o namespace (`{ns}mesh` → `mesh`)."""
    return element.tag.rsplit("}", 1)[-1]


def _collect(
    node: ET.Element,
    objects: dict[str, ET.Element],
    matrix: tuple[float, ...],
    depth: int,
    output: list[Triangle],
) -> None:
    """Acrescenta a `output` os triângulos de um `<object>`, com a matriz dada."""
    for child in node:
        tag = _tag(child)
        if tag == "mesh":
            vertices: list[Vec3] = []
            indices: list[tuple[int, int, int]] = []
            for element in child.iter():
                inner = _tag(element)
                if inner == "vertex":
                    vertices.append(
                        (
                            _number(element.attrib.get("x")),
                            _number(element.attrib.get("y")),
                            _number(element.attrib.get("z")),
                        )
                    )
                elif inner == "triangle":
                    indices.append(
                        (
                            int(_number(element.attrib.get("v1"))),
                            int(_number(element.attrib.get("v2"))),
                            int(_number(element.attrib.get("v3"))),
                        )
                    )
            points = [_apply(matrix, vertex) for vertex in vertices]
            for a, b, c in indices:
                if 0 <= a < len(points) and 0 <= b < len(points) and 0 <= c < len(points):
                    output.append((points[a], points[b], points[c]))
        elif tag == "components" and depth < MAX_DEPTH:
            for component in child:
                if _tag(component) != "component":
                    continue
                target = objects.get(component.attrib.get("objectid", ""))
                if target is None:
                    continue
                local = _transform(component.attrib.get("transform"))
                _collect(target, objects, _compose(matrix, local), depth + 1, output)


def _number(value: str | None) -> float:
    try:
        return float(value or 0.0)
    except ValueError:
        return 0.0


def _transform(text: str | None) -> tuple[float, ...]:
    """Transformação 3MF (12 valores); identidade se estiver ausente ou inválida."""
    if not text:
        return IDENTITY
    try:
        values = tuple(float(part) for part in text.replace(",", " ").split())
    except ValueError:
        return IDENTITY
    return values if len(values) == 12 else IDENTITY


def _apply(matrix: tuple[float, ...], point: Vec3) -> Vec3:
    """Aplica uma matriz 4×3 a um ponto (a última linha é a translação)."""
    m00, m01, m02, m10, m11, m12, m20, m21, m22, m30, m31, m32 = matrix
    x, y, z = point
    return (
        x * m00 + y * m10 + z * m20 + m30,
        x * m01 + y * m11 + z * m21 + m31,
        x * m02 + y * m12 + z * m22 + m32,
    )


def _linear(matrix: tuple[float, ...], point: Vec3) -> Vec3:
    """Só a rotação/escala da matriz (sem translação)."""
    m00, m01, m02, m10, m11, m12, m20, m21, m22, *_ = matrix
    x, y, z = point
    return (
        x * m00 + y * m10 + z * m20,
        x * m01 + y * m11 + z * m21,
        x * m02 + y * m12 + z * m22,
    )


def _compose(outer: tuple[float, ...], inner: tuple[float, ...]) -> tuple[float, ...]:
    """Matriz equivalente a aplicar `inner` e depois `outer`."""
    c0 = _linear(outer, _linear(inner, (1.0, 0.0, 0.0)))
    c1 = _linear(outer, _linear(inner, (0.0, 1.0, 0.0)))
    c2 = _linear(outer, _linear(inner, (0.0, 0.0, 1.0)))
    t = _apply(outer, _linear(inner, (inner[9], inner[10], inner[11])))
    return (
        c0[0], c0[1], c0[2],
        c1[0], c1[1], c1[2],
        c2[0], c2[1], c2[2],
        t[0], t[1], t[2],
    )
