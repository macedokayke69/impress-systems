"""Renderizador 3D por software para pré-visualizar modelos.

Não usa GPU nem bibliotecas 3D: aplica uma rotação, projeta os triângulos em
perspetiva, ordena-os por profundidade (algoritmo do pintor) e desenha-os com
sombreado plano. O resultado é uma imagem PNG que a interface mostra — e que se
consegue testar sem abrir janela nenhuma.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass

from PIL import Image, ImageDraw

from .mesh import Mesh

Color = tuple[int, int, int]


@dataclass
class View:
    """Estado da câmara (o que o utilizador muda ao arrastar)."""

    yaw: float = 32.0      # rotação em torno do eixo vertical (graus)
    pitch: float = -24.0   # inclinação (graus)
    zoom: float = 1.0      # 1.0 = modelo a preencher a vista
    wireframe: bool = False


# Câmara: o modelo cabe num cubo de lado 1 centrado na origem.
CAMERA_DISTANCE = 3.0
LIGHT = (-0.45, -0.7, 0.55)   # direção da luz, no espaço da câmara


def render(
    mesh: Mesh,
    view: View,
    *,
    size: int = 560,
    quality: str = "final",
    background: Color = (14, 17, 23),
    base_color: Color = (94, 234, 212),
    max_triangles: int | None = None,
) -> Image.Image:
    """Desenha o modelo e devolve a imagem.

    `quality="fast"` usa menos triângulos e não faz suavização: serve para
    arrastar. `quality="final"` desenha tudo em resolução dupla e reduz, o que
    dá contornos suaves.
    """
    vertices = mesh.normalized_vertices()
    total = len(vertices) // 9
    if total == 0:
        raise ValueError("O modelo não tem triângulos.")

    if max_triangles is None:
        max_triangles = 6000 if quality == "fast" else 200_000
    step = max(1, math.ceil(total / max_triangles))

    supersample = 2 if quality == "final" else 1
    width = height = size * supersample
    image = Image.new("RGB", (width, height), background)
    draw = ImageDraw.Draw(image)

    yaw = math.radians(view.yaw)
    pitch = math.radians(view.pitch)
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)

    # Enquadramento: mede a extensão real da peça já rodada (uma esfera e um
    # cubo do mesmo tamanho não precisam da mesma escala) e ocupa ~90% da área.
    reach = _screen_reach(vertices, total, cy, sy, cp, sp)
    scale = 0.45 * width / reach * view.zoom if reach > 0 else width
    half = width / 2
    light_x, light_y, light_z = LIGHT
    light_len = math.sqrt(light_x**2 + light_y**2 + light_z**2)
    light_x, light_y, light_z = light_x / light_len, light_y / light_len, light_z / light_len

    faces: list[tuple[float, list[tuple[float, float]], int]] = []

    for triangle_index in range(0, total, step):
        offset = triangle_index * 9
        projected: list[tuple[float, float]] = []
        depth_sum = 0.0
        points: list[tuple[float, float, float]] = []

        for vertex in range(3):
            x = vertices[offset + vertex * 3]
            y = vertices[offset + vertex * 3 + 1]
            z = vertices[offset + vertex * 3 + 2]

            # rotação em torno do eixo vertical (Z)
            rx = x * cy - y * sy
            ry = x * sy + y * cy
            # inclinação em torno do eixo X
            ry, rz = ry * cp - z * sp, ry * sp + z * cp

            distance = CAMERA_DISTANCE - ry
            if distance < 0.35:  # atrás da câmara
                break
            factor = scale * CAMERA_DISTANCE / distance
            projected.append((half + rx * factor, half - rz * factor))
            points.append((rx, ry, rz))
            depth_sum += ry

        if len(projected) != 3:
            continue

        # normal no espaço da câmara, para o sombreado
        (ax, ay, az), (bx, by, bz), (cx3, cy3, cz3) = points
        ux, uy, uz = bx - ax, by - ay, bz - az
        vx, vy, vz = cx3 - ax, cy3 - ay, cz3 - az
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        n_len = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        shade = abs(nx * light_x + ny * light_y + nz * light_z) / n_len

        faces.append((depth_sum / 3, projected, _shade_color(base_color, shade)))

    # algoritmo do pintor: primeiro o que está mais longe
    faces.sort(key=lambda face: face[0], reverse=True)

    for _, points, color in faces:
        if view.wireframe:
            draw.polygon(points, outline=color)
        else:
            draw.polygon(points, fill=color)

    if supersample > 1:
        image = image.resize((size, size), Image.LANCZOS)

    return image


def _screen_reach(
    vertices: tuple[float, ...],
    total: int,
    cy: float,
    sy: float,
    cp: float,
    sp: float,
) -> float:
    """Maior distância à origem no plano do ecrã, depois de rodar os vértices."""
    step = max(1, total // 2000)
    reach = 0.0
    for triangle_index in range(0, total, step):
        offset = triangle_index * 9
        for vertex in range(3):
            x = vertices[offset + vertex * 3]
            y = vertices[offset + vertex * 3 + 1]
            z = vertices[offset + vertex * 3 + 2]
            rx = x * cy - y * sy
            ry = x * sy + y * cy
            ry, rz = ry * cp - z * sp, ry * sp + z * cp
            reach = max(reach, abs(rx), abs(rz))
    return reach


def _shade_color(base: Color, shade: float) -> Color:
    """Luz ambiente + difusa: evita faces totalmente negras."""
    amount = 0.32 + 0.68 * max(0.0, min(1.0, shade))
    return (
        int(base[0] * amount),
        int(base[1] * amount),
        int(base[2] * amount),
    )


def to_png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()
