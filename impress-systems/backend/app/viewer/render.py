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


FILL = 0.92   # fração da largura ou altura ocupada pela peça no enquadramento


def render(
    mesh: Mesh,
    view: View,
    *,
    size: int | tuple[int, int] = 560,
    quality: str = "final",
    background: Color = (14, 17, 23),
    base_color: Color = (94, 234, 212),
    max_triangles: int | None = None,
) -> Image.Image:
    """Desenha o modelo e devolve a imagem.

    `size` pode ser um lado (imagem quadrada) ou `(largura, altura)`, para a
    imagem acompanhar a área do visualizador. A peça é enquadrada e centrada
    na imagem toda, com perspetiva incluída.

    `quality="fast"` usa menos triângulos e não faz suavização: serve para
    arrastar. `quality="final"` desenha tudo em resolução dupla e reduz, o que
    dá contornos suaves.
    """
    vertices = mesh.normalized_vertices()
    total = len(vertices) // 9
    if total == 0:
        raise ValueError("O modelo não tem triângulos.")

    if isinstance(size, (tuple, list)):
        out_width, out_height = int(size[0]), int(size[1])
    else:
        out_width = out_height = int(size)
    out_width = max(1, out_width)
    out_height = max(1, out_height)

    if max_triangles is None:
        max_triangles = 6000 if quality == "fast" else 200_000
    step = max(1, math.ceil(total / max_triangles))

    supersample = 2 if quality == "final" else 1
    width = out_width * supersample
    height = out_height * supersample
    image = Image.new("RGB", (width, height), background)
    draw = ImageDraw.Draw(image)

    yaw = math.radians(view.yaw)
    pitch = math.radians(view.pitch)
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)
    light_x, light_y, light_z = LIGHT
    light_len = math.sqrt(light_x**2 + light_y**2 + light_z**2)
    light_x, light_y, light_z = light_x / light_len, light_y / light_len, light_z / light_len

    # 1.ª passagem: roda e projeta cada triângulo (escala 1, ainda sem
    # enquadramento) e mede a caixa que a peça ocupa no ecrã.
    faces: list[tuple[float, list[tuple[float, float]], int]] = []
    min_x = min_y = math.inf
    max_x = max_y = -math.inf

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
            factor = CAMERA_DISTANCE / distance
            projected.append((rx * factor, rz * factor))
            points.append((rx, ry, rz))
            depth_sum += ry

        if len(projected) != 3:
            continue

        for px, pz in projected:
            if px < min_x:
                min_x = px
            if px > max_x:
                max_x = px
            if pz < min_y:
                min_y = pz
            if pz > max_y:
                max_y = pz

        # normal no espaço da câmara, para o sombreado
        (ax, ay, az), (bx, by, bz), (cx3, cy3, cz3) = points
        ux, uy, uz = bx - ax, by - ay, bz - az
        vx, vy, vz = cx3 - ax, cy3 - ay, cz3 - az
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        n_len = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        shade = abs(nx * light_x + ny * light_y + nz * light_z) / n_len

        faces.append((depth_sum / 3, projected, _shade_color(base_color, shade)))

    if not faces:
        if supersample > 1:
            image = image.resize((out_width, out_height), Image.LANCZOS)
        return image

    # Enquadramento: a peça ocupa FILL da largura ou da altura disponível
    # (a que for mais apertada) e fica centrada na área toda.
    span_x = max(max_x - min_x, 1e-6)
    span_y = max(max_y - min_y, 1e-6)
    scale = FILL * min(width / span_x, height / span_y) * view.zoom
    mid_x = (min_x + max_x) / 2
    mid_y = (min_y + max_y) / 2
    half_width = width / 2
    half_height = height / 2

    # algoritmo do pintor: primeiro o que está mais longe
    faces.sort(key=lambda face: face[0], reverse=True)

    for _, projected, color in faces:
        screen = [
            (half_width + (px - mid_x) * scale, half_height - (pz - mid_y) * scale)
            for px, pz in projected
        ]
        if view.wireframe:
            draw.polygon(screen, outline=color)
        else:
            draw.polygon(screen, fill=color)

    if supersample > 1:
        image = image.resize((out_width, out_height), Image.LANCZOS)

    return image


def _shade_color(base: Color, shade: float) -> Color:
    """Luz ambiente + difusa: evita faces totalmente negras."""
    amount = 0.32 + 0.68 * max(0.0, min(1.0, shade))
    return (
        int(base[0] * amount),
        int(base[1] * amount),
        int(base[2] * amount),
    )


def to_png(image: Image.Image) -> bytes:
    """PNG sem `optimize`: poupa ~80 ms por imagem em modelos densos."""
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", compress_level=3)
    return buffer.getvalue()
