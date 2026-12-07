"""Leitura de ficheiros 3MF (3D Manufacturing Format).

Um 3MF é um ZIP com partes XML. A malha está num `<mesh>` (lista de vértices e
triângulos por índice) e o `<build>` diz quais os objetos a imprimir e com que
transformação (4×3: as três primeiras colunas rodam/escalam, a última linha
desloca).

Alguns programas (Bambu Studio, OrcaSlicer, PrusaSlicer) guardam cada peça numa
parte separada — `/3D/Objects/object_2.model` — e deixam no `3dmodel.model` só
`<components>` com `p:path` para essa parte. Nesses ficheiros o objeto é
procurado no ficheiro indicado, e não no principal; sem isso não aparecia
nenhum triângulo.

As unidades do ficheiro (`unit`) são convertidas para milímetros, para as
medidas baterem com o STL.
"""

from __future__ import annotations

import io
import posixpath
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
MAX_DEPTH = 6   # componentes dentro de componentes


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

    model_parts = [item for item in archive.namelist() if item.lower().endswith(".model")]
    if not model_parts:
        raise ModelError("O pacote 3MF não tem a parte de malha (.model).")

    package = _Package(archive)
    root = package.part(DEFAULT_PART) or package.part(model_parts[0])
    if root is None:
        raise ModelError("O pacote 3MF não tem a parte de malha (.model).")

    triangles: list[Triangle] = []
    for item in root.root.iter():
        if _tag(item) != "item":
            continue
        part = _part_for(package, root, item)
        target = part.objects.get(item.attrib.get("objectid", "")) if part else None
        if target is not None:
            _collect(
                target, part, package,
                _transform(item.attrib.get("transform")), root.scale, 0, triangles,
            )

    if not triangles:
        # `<build>` vazio ou sem objetos válidos: procura malhas em todas as
        # partes do pacote, em vez de desistir.
        for part_name in model_parts:
            part = package.part(part_name)
            if part is None:
                continue
            for element in part.objects.values():
                _collect(element, part, package, IDENTITY, root.scale, 0, triangles)

    if root.scale != 1.0:
        scale = root.scale
        triangles = [
            tuple(  # type: ignore[misc]
                (x * scale, y * scale, z * scale) for x, y, z in triangle
            )
            for triangle in triangles
        ]

    return build_mesh(
        triangles, name or "modelo.3mf", "O 3MF não tem triângulos para mostrar."
    )


class _Part:
    """Uma parte `.model` do pacote: os objetos que define e a sua unidade."""

    def __init__(self, name: str, root: ET.Element) -> None:
        self.name = name
        self.root = root
        unit = (root.attrib.get("unit") or "millimeter").strip().lower()
        self.scale = UNIT_TO_MM.get(unit, 1.0)
        self.objects: dict[str, ET.Element] = {}
        for element in root.iter():
            if _tag(element) == "object" and element.attrib.get("id"):
                self.objects.setdefault(element.attrib["id"], element)


class _Package:
    """As partes do ZIP, lidas do disco/memória só quando são precisas."""

    def __init__(self, archive: zipfile.ZipFile) -> None:
        self.archive = archive
        self.names = {
            name.replace("\\", "/").lstrip("/").lower(): name
            for name in archive.namelist()
        }
        self._parts: dict[str, _Part | None] = {}

    def part(self, name: str | None) -> _Part | None:
        if not name:
            return None
        key = name.replace("\\", "/").lstrip("/").lower()
        if key in self._parts:
            return self._parts[key]

        real = self.names.get(key)
        if real is None:   # caminho escrito de outra forma: procura pelo nome do ficheiro
            basename = key.rsplit("/", 1)[-1]
            real = next(
                (value for candidate, value in self.names.items()
                 if candidate.rsplit("/", 1)[-1] == basename),
                None,
            )

        parsed: _Part | None = None
        if real is not None:
            try:
                parsed = _Part(real, ET.fromstring(self.archive.read(real)))
            except (ET.ParseError, KeyError, zipfile.BadZipFile):
                parsed = None
        self._parts[key] = parsed
        return parsed


def _tag(element: ET.Element) -> str:
    """Nome do elemento sem o namespace (`{ns}mesh` → `mesh`)."""
    return element.tag.rsplit("}", 1)[-1]


def _attribute(element: ET.Element, name: str) -> str:
    """Valor de um atributo sem o namespace (`p:path` → `path`)."""
    for key, value in element.attrib.items():
        if key.rsplit("}", 1)[-1] == name:
            return (value or "").strip()
    return ""


def _part_for(package: _Package, current: _Part, element: ET.Element) -> _Part | None:
    """Parte onde vive o objeto referido por um `<item>`/`<component>`."""
    path = _attribute(element, "path")
    if not path:
        return current

    path = path.replace("\\", "/")
    if path.startswith("/"):
        return package.part(path) or current

    base = posixpath.dirname(current.name.replace("\\", "/"))
    found = package.part(posixpath.join(base, path)) if base else None
    return found or package.part(path) or current


def _collect(
    node: ET.Element,
    part: _Part,
    package: _Package,
    matrix: tuple[float, ...],
    root_scale: float,
    depth: int,
    output: list[Triangle],
) -> None:
    """Acrescenta a `output` os triângulos de um `<object>`, com a matriz dada."""
    ratio = part.scale / root_scale if root_scale else 1.0

    for child in node:
        tag = _tag(child)
        if tag == "mesh":
            vertices, indices = _read_mesh(child)
            points = [
                _apply(matrix, (x * ratio, y * ratio, z * ratio)) for x, y, z in vertices
            ]
            for a, b, c in indices:
                if 0 <= a < len(points) and 0 <= b < len(points) and 0 <= c < len(points):
                    output.append((points[a], points[b], points[c]))
        elif tag == "components" and depth < MAX_DEPTH:
            for component in child:
                if _tag(component) != "component":
                    continue
                target_part = _part_for(package, part, component)
                if target_part is None:
                    continue
                target = target_part.objects.get(component.attrib.get("objectid", ""))
                if target is None:
                    continue
                local = _transform(component.attrib.get("transform"))
                _collect(
                    target, target_part, package,
                    _compose(matrix, local), root_scale, depth + 1, output,
                )


def _read_mesh(node: ET.Element) -> tuple[list[Vec3], list[tuple[int, int, int]]]:
    """Vértices e triângulos de um `<mesh>`."""
    vertices: list[Vec3] = []
    indices: list[tuple[int, int, int]] = []
    for element in node.iter():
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
    return vertices, indices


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
