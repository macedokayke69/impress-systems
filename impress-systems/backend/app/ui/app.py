"""Aplicação desktop do Impress Systems, feita em Flet.

Duas vistas:
  * Pesquisa — procura modelos em vários repositórios ao mesmo tempo.
  * Visualizador 3D — abre um ficheiro STL local e deixa rodar/ampliar a peça.

O motor de pesquisa e o renderizador são importados diretamente do backend, por
isso a aplicação corre como um único processo, sem servidor à parte.
"""

from __future__ import annotations

import asyncio

# Permite abrir este ficheiro diretamente (`python app/ui/app.py`).
if __package__ in (None, ""):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "app.ui"

import flet as ft

from ..search import resolve_url, search_all
from ..sources import SOURCES, SourceError
from ..viewer import StlError, View, load_stl, render, to_png

# ---------- paleta ----------

BG = "#0e1117"
SURFACE = "#161b24"
SURFACE_2 = "#1d2530"
BORDER = "#263041"
TEXT = "#e6edf5"
MUTED = "#8d9bb0"
ACCENT = "#5eead4"
ACCENT_DARK = "#0f766e"
WARN = "#fbbf24"
ERROR = "#f87171"

SOURCE_ORDER = ["printables", "makerworld", "thingiverse", "myminifactory", "cults3d"]
VIEWER_SIZE = 540
DRAG_SIZE = 380  # menor durante o arrasto, para responder depressa


def _initials(title: str) -> str:
    words = [w for w in title.split() if w[:1].isalnum()][:2]
    return "".join(w[0] for w in words).upper() or "?"


def _delta(event) -> tuple[float, float]:
    """Extrai o deslocamento de um evento de arrasto (a API mudou entre versões)."""
    movement = getattr(event, "local_delta", None)
    if movement is None:
        movement = getattr(event, "primary_delta", None)
    if movement is None:
        return 0.0, 0.0

    x = getattr(movement, "x", None)
    y = getattr(movement, "y", None)
    if x is None and isinstance(movement, (tuple, list)) and len(movement) >= 2:
        x, y = movement[0], movement[1]
    return float(x or 0.0), float(y or 0.0)


def _scroll_delta(event) -> float:
    """Deslocamento vertical da roda do rato (o nome do campo variou na API)."""
    for name in ("scroll_delta_y", "scroll_dy", "delta_y", "scrollDeltaY"):
        value = getattr(event, name, None)
        if value is not None:
            return float(value)
    return 0.0


def _format_time(minutes: int | None) -> str:
    """138 → '2 h 18 min'."""
    if not minutes:
        return "—"
    hours, rest = divmod(int(minutes), 60)
    return f"{hours} h {rest:02d} min" if hours else f"{rest} min"


class ImpressApp:
    """Estado e interface da aplicação."""

    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.launcher = ft.UrlLauncher()
        self.picker = ft.FilePicker(on_result=self.on_file_picked)
        page.services.append(self.launcher)
        page.services.append(self.picker)

        self.active_sources: set[str] = set()
        self.chips: dict[str, ft.Chip] = {}

        # --- pesquisa ---
        self.query_field = ft.TextField(
            hint_text="Ex.: suporte de telemóvel, caixa, engrenagem…",
            autofocus=True,
            expand=True,
            color=TEXT,
            border={
                ft.ControlState.DEFAULT: ft.OutlineInputBorder(side=ft.BorderSide(1, BORDER)),
                ft.ControlState.FOCUSED: ft.OutlineInputBorder(side=ft.BorderSide(1, ACCENT_DARK)),
            },
            on_submit=self.on_search,
        )
        self.search_button = ft.FilledButton(
            content="Pesquisar", icon=ft.Icons.SEARCH, on_click=self.on_search
        )
        self.progress = ft.ProgressRing(
            width=16, height=16, stroke_width=2, color=ACCENT, visible=False
        )
        self.hint = ft.Text("", size=12, color=MUTED)
        self.status_row = ft.Row(wrap=True, spacing=8)
        self.grid = ft.GridView(
            max_extent=268,
            child_aspect_ratio=0.72,
            spacing=14,
            run_spacing=14,
            padding=0,
            expand=True,
        )
        self.empty = ft.Container(
            visible=True,
            padding=40,
            alignment=ft.Alignment.CENTER,
            content=ft.Text(
                "Pesquisa um modelo para começar.", color=MUTED, size=14
            ),
        )

        # --- abrir um modelo pela ligação (MakerWorld) ---
        self.link_field = ft.TextField(
            hint_text="https://makerworld.com/en/models/…",
            expand=True,
            color=TEXT,
            text_size=12,
            border={
                ft.ControlState.DEFAULT: ft.OutlineInputBorder(side=ft.BorderSide(1, BORDER)),
                ft.ControlState.FOCUSED: ft.OutlineInputBorder(side=ft.BorderSide(1, ACCENT_DARK)),
            },
            on_submit=self.on_resolve,
        )
        self.link_button = ft.OutlinedButton(
            content="Abrir", icon=ft.Icons.LINK, on_click=self.on_resolve
        )
        self.link_progress = ft.ProgressRing(
            width=16, height=16, stroke_width=2, color=ACCENT, visible=False
        )
        self.link_panel = ft.Container(visible=False)

        # --- visualizador ---
        self.mesh = None
        self.view = View()
        # Container, e n\u00e3o Image: a imagem s\u00f3 existe depois de haver um modelo
        # desenhado, e ft.Image exige sempre um src.
        self.canvas = ft.Container(
            width=VIEWER_SIZE,
            height=VIEWER_SIZE,
            bgcolor=SURFACE,
            border=ft.Border.all(1, BORDER),
            border_radius=10,
            alignment=ft.Alignment.CENTER,
            content=ft.Text("Abre um ficheiro STL para ver o modelo.", color=MUTED, size=13),
        )
        self.viewer_info = ft.Text(
            "Nenhum modelo carregado.", size=12, color=MUTED
        )
        self.wireframe = ft.Switch(
            label="Arame", value=False, on_change=self.on_wireframe
        )
        self.zoom = ft.Slider(
            min=0.4, max=2.5, value=1.0, divisions=21, label="{value}", on_change=self.on_zoom
        )

        self.body = ft.Container(expand=True)
        self.rail = ft.NavigationRail(
            selected_index=0,
            label_type=ft.NavigationRailLabelType.ALL,
            bgcolor=SURFACE,
            indicator_color="#134e4a",
            destinations=[
                ft.NavigationRailDestination(
                    icon=ft.Icons.SEARCH, selected_icon=ft.Icons.SEARCH, label="Pesquisa"
                ),
                ft.NavigationRailDestination(
                    icon=ft.Icons.VIEW_IN_AR,
                    selected_icon=ft.Icons.VIEW_IN_AR,
                    label="Visualizador 3D",
                ),
            ],
            on_change=self.on_navigate,
        )

    # ---------- montagem ----------

    def start(self) -> None:
        self._build_chips()
        self.body.content = self._search_view()
        self.page.add(
            ft.Row(
                controls=[
                    self.rail,
                    ft.VerticalDivider(width=1, color=BORDER),
                    self.body,
                ],
                expand=True,
                spacing=0,
            )
        )

    def _build_chips(self) -> None:
        ordered = [SOURCES[k] for k in SOURCE_ORDER if k in SOURCES]
        for source in ordered:
            chip = ft.Chip(
                label=source.label,
                selected=False,
                tooltip=source.notes,
                on_click=self.on_chip_click,
            )
            chip.data = source.key
            self.chips[source.key] = chip

    def _chips_row(self) -> ft.Row:
        return ft.Row(controls=list(self.chips.values()), wrap=True, spacing=8)

    def _search_view(self) -> ft.Control:
        return ft.Container(
            expand=True,
            padding=28,
            content=ft.Column(
                expand=True,
                spacing=16,
                controls=[
                    ft.Column(
                        spacing=4,
                        controls=[
                            ft.Text("Pesquisa de modelos 3D", size=22, weight=ft.FontWeight.BOLD, color=TEXT),
                            ft.Text(
                                "Vários repositórios ao mesmo tempo, com autor e licença de cada modelo.",
                                size=13,
                                color=MUTED,
                            ),
                        ],
                    ),
                    ft.Row(spacing=10, controls=[self.query_field, self.search_button]),
                    self._chips_row(),
                    ft.Row(spacing=10, controls=[self.progress, self.hint]),
                    self.status_row,
                    ft.Text("Ou abre um modelo pela ligação:", size=11, color=MUTED),
                    ft.Row(spacing=10, controls=[self.link_field, self.link_button, self.link_progress]),
                    self.link_panel,
                    self.grid,
                    self.empty,
                ],
            ),
        )

    def _viewer_view(self) -> ft.Control:
        return ft.Container(
            expand=True,
            padding=28,
            content=ft.Column(
                expand=True,
                spacing=14,
                controls=[
                    ft.Column(
                        spacing=4,
                        controls=[
                            ft.Text("Visualizador 3D", size=22, weight=ft.FontWeight.BOLD, color=TEXT),
                            ft.Text(
                                "Abre um ficheiro STL e arrasta para rodar. Usa a roda do rato ou o "
                                "cursor abaixo para ampliar.",
                                size=13,
                                color=MUTED,
                            ),
                        ],
                    ),
                    ft.Row(
                        spacing=10,
                        controls=[
                            ft.FilledButton(
                                content="Abrir STL",
                                icon=ft.Icons.FOLDER_OPEN,
                                on_click=self.on_pick_file,
                            ),
                            ft.OutlinedButton(
                                content="Repor vista",
                                icon=ft.Icons.RESTART_ALT,
                                on_click=self.on_reset_view,
                            ),
                            self.wireframe,
                        ],
                    ),
                    ft.GestureDetector(
                        drag_interval=35,
                        on_pan_update=self.on_drag,
                        on_pan_end=self.on_drag_end,
                        on_scroll=self.on_scroll,
                        content=self.canvas,
                    ),
                    ft.Text("Zoom", size=11, color=MUTED),
                    self.zoom,
                    self.viewer_info,
                ],
            ),
        )

    # ---------- navegação ----------

    def on_navigate(self, event) -> None:
        index = int(getattr(event.control, "selected_index", 0) or 0)
        self.body.content = self._search_view() if index == 0 else self._viewer_view()
        self.page.update()

    # ---------- pesquisa ----------

    async def on_chip_click(self, event) -> None:
        chip = event.control
        key = str(chip.data)
        chip.selected = not chip.selected
        if chip.selected:
            self.active_sources.add(key)
        else:
            self.active_sources.discard(key)
        chip.update()
        query = (self.query_field.value or "").strip()
        if len(query) >= 2:
            await self._search(query)

    async def on_search(self, event=None) -> None:
        query = (self.query_field.value or "").strip()
        if len(query) < 2:
            self._notify("Escreve pelo menos 2 caracteres.")
            return
        await self._search(query)

    async def _search(self, query: str) -> None:
        self.search_button.disabled = True
        self.progress.visible = True
        self.hint.value = f"A pesquisar “{query}”…"
        self.empty.visible = False
        self.page.update()

        keys = sorted(self.active_sources) or None
        try:
            data = await asyncio.to_thread(
                search_all, query, limit=12, source_keys=keys
            )
        except Exception as error:  # falha inesperada: mostra e continua
            self.progress.visible = False
            self.search_button.disabled = False
            self.hint.value = ""
            self.empty.visible = True
            self.empty.content = ft.Text(f"Erro na pesquisa: {error}", color=ERROR)
            self.page.update()
            return

        labels = {source.key: source.label for source in SOURCES.values()}
        self.grid.controls = [
            self._card(model, labels.get(model["source"], model["source"]))
            for model in data["results"]
        ]
        self._render_status(data)

        if data["count"]:
            self.hint.value = f"{data['count']} resultados em {data['took_ms']} ms"
            if data.get("cached"):
                self.hint.value += " (cache)"
        else:
            self.hint.value = f"Sem resultados para “{query}”."
        self.empty.visible = data["count"] == 0
        self.empty.content = ft.Text(
            "Nenhum repositório respondeu. Verifica a ligação à Internet.",
            color=MUTED,
            size=14,
        )
        self.progress.visible = False
        self.search_button.disabled = False
        self.page.update()

    def _render_status(self, data: dict) -> None:
        badges: list[ft.Control] = []
        for report in data["sources"]:
            status = report["status"]
            if status == "ok":
                color, text = ACCENT, f"{report['label']}: {report['count']} · {report['took_ms']} ms"
            elif status == "limited":
                color, text = WARN, f"{report['label']}: só por ligação"
            elif status == "not_configured":
                color, text = WARN, f"{report['label']}: falta chave"
            else:
                color, text = ERROR, f"{report['label']}: {(report['error'] or 'erro')[:60]}"

            badges.append(
                ft.Container(
                    bgcolor=SURFACE,
                    border=ft.Border.all(1, color),
                    border_radius=20,
                    padding=8,
                    content=ft.Text(text, size=10, color=color),
                )
            )
        self.status_row.controls = badges

    def _card(self, model: dict, label: str) -> ft.Control:
        if model.get("image"):
            thumb: ft.Control = ft.Image(
                src=model["image"],
                fit=ft.BoxFit.COVER,
                height=136,
                border_radius=10,
            )
        else:
            thumb = ft.Container(
                height=136,
                bgcolor=SURFACE_2,
                alignment=ft.Alignment.CENTER,
                border_radius=10,
                content=ft.Text(
                    _initials(model["title"]),
                    size=22,
                    weight=ft.FontWeight.BOLD,
                    color="#3f4d63",
                ),
            )

        details = [f"por {model['author']}" if model.get("author") else None]
        if model.get("downloads"):
            details.append(f"{model['downloads']} downloads")
        meta = " · ".join(part for part in details if part) or label

        return ft.Container(
            bgcolor=SURFACE,
            border=ft.Border.all(1, BORDER),
            border_radius=12,
            padding=10,
            data=model["url"],
            on_click=self.on_card_click,
            content=ft.Column(
                spacing=8,
                controls=[
                    thumb,
                    ft.Text(
                        model["title"],
                        size=12,
                        weight=ft.FontWeight.W_600,
                        color=TEXT,
                        max_lines=2,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                    ft.Text(meta, size=10, color=MUTED, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(
                        model.get("license") or "licença não indicada",
                        size=9,
                        color=MUTED,
                        max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                    ft.Text(f"{label} · abrir ↗", size=10, color=ACCENT),
                ],
            ),
        )

    async def on_card_click(self, event) -> None:
        """Abre a p\u00e1gina original do modelo no browser do utilizador."""
        url = str(getattr(event.control, "data", "") or "")
        if url:
            await self.launcher.launch_url(url)

    # ---------- resolução por ligação ----------

    async def on_resolve(self, event=None) -> None:
        reference = (self.link_field.value or "").strip()
        if not reference:
            self._notify("Cola a ligação de um modelo da MakerWorld.")
            return

        self.link_progress.visible = True
        self.page.update()
        try:
            data = await asyncio.to_thread(resolve_url, reference)
        except SourceError as error:
            self.link_progress.visible = False
            self.link_panel.visible = False
            self.page.update()
            self._notify(str(error))
            return
        except Exception as error:
            self.link_progress.visible = False
            self.link_panel.visible = False
            self.page.update()
            self._notify(f"Erro ao abrir a ligação: {error}")
            return

        self.link_progress.visible = False
        self.link_panel.visible = True
        self.link_panel.content = self._model_panel(data)
        self.page.update()

    def _model_panel(self, data: dict) -> ft.Control:
        """Detalhe de um modelo: autor, licença, descrição e perfis de impressão."""
        model = data["model"]
        profiles = data.get("profiles") or []

        thumb: ft.Control = ft.Container(
            width=64,
            height=64,
            bgcolor=SURFACE_2,
            border_radius=8,
            alignment=ft.Alignment.CENTER,
            content=ft.Text(_initials(model["title"]), size=16, color="#3f4d63"),
        )
        if model.get("image"):
            thumb = ft.Image(
                src=model["image"], width=64, height=64, fit=ft.BoxFit.COVER, border_radius=8
            )

        facts = [
            f"por {model['author']}" if model.get("author") else None,
            f"licença {model['license']}" if model.get("license") else None,
            f"{model['downloads']} downloads" if model.get("downloads") else None,
        ]

        rows = [
            ft.Row(
                spacing=12,
                controls=[
                    ft.Text(
                        profile["title"],
                        size=11,
                        color=TEXT,
                        expand=True,
                        max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                    ft.Text(
                        " · ".join(
                            part
                            for part in (
                                f"{profile['weight_g']:.0f} g" if profile["weight_g"] is not None else None,
                                _format_time(profile["time_min"]),
                                "AMS" if profile.get("needs_ams") else None,
                            )
                            if part
                        )
                        or "—",
                        size=11,
                        color=ACCENT,
                    ),
                ],
            )
            for profile in profiles[:6]
        ]

        body: list[ft.Control] = [
            ft.Row(
                spacing=12,
                controls=[
                    thumb,
                    ft.Column(
                        spacing=2,
                        expand=True,
                        controls=[
                            ft.Text(
                                model["title"],
                                size=14,
                                weight=ft.FontWeight.BOLD,
                                color=TEXT,
                                max_lines=2,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                            ft.Text(
                                " · ".join(part for part in facts if part) or "—",
                                size=11,
                                color=MUTED,
                            ),
                        ],
                    ),
                    ft.TextButton(
                        content="Abrir no browser",
                        icon=ft.Icons.OPEN_IN_NEW,
                        data=model["url"],
                        on_click=self.on_card_click,
                    ),
                ],
            )
        ]

        if data.get("description"):
            body.append(
                ft.Text(
                    data["description"],
                    size=11,
                    color=MUTED,
                    max_lines=3,
                    overflow=ft.TextOverflow.ELLIPSIS,
                )
            )

        if profiles:
            body.append(
                ft.Text(
                    f"{len(profiles)} perfis de impressão (peso e tempo estimado):",
                    size=11,
                    color=ACCENT,
                )
            )
            body.extend(rows)
        else:
            body.append(ft.Text("Este modelo não tem perfis de impressão.", size=11, color=MUTED))

        return ft.Container(
            bgcolor=SURFACE,
            border=ft.Border.all(1, ACCENT_DARK),
            border_radius=12,
            padding=14,
            content=ft.Column(spacing=8, controls=body),
        )

    # ---------- visualizador ----------

    async def on_pick_file(self, event=None) -> None:
        await self.picker.pick_files(
            dialog_title="Abrir modelo 3D",
            allowed_extensions=["stl"],
            allow_multiple=False,
        )

    async def on_file_picked(self, event) -> None:
        files = getattr(event, "files", None) or []
        if not files:
            return
        path = files[0].path
        if not path:
            return

        try:
            mesh = await asyncio.to_thread(load_stl, path)
        except StlError as error:
            self._notify(f"Não foi possível ler o ficheiro: {error}")
            return

        self.mesh = mesh
        self.view = View()
        self.zoom.value = 1.0
        self._describe()
        self._redraw("final")

    def _describe(self) -> None:
        mesh = self.mesh
        if mesh is None:
            return
        width, depth, height = mesh.size
        volume = mesh.volume_mm3() / 1000.0
        self.viewer_info.value = (
            f"{mesh.name} · {mesh.triangle_count} triângulos · "
            f"{width:.1f} × {depth:.1f} × {height:.1f} mm · {volume:.1f} cm³"
        )

    def _redraw(self, quality: str) -> None:
        if self.mesh is None:
            return
        size = VIEWER_SIZE if quality == "final" else DRAG_SIZE
        image = render(self.mesh, self.view, size=size, quality=quality)
        self.canvas.content = ft.Image(
            src=to_png(image),
            width=VIEWER_SIZE,
            height=VIEWER_SIZE,
            fit=ft.BoxFit.CONTAIN,
            border_radius=10,
        )
        self.page.update()

    async def on_drag(self, event) -> None:
        if self.mesh is None:
            return
        dx, dy = _delta(event)
        self.view.yaw += dx * 0.6
        self.view.pitch = max(-89.0, min(89.0, self.view.pitch - dy * 0.6))
        self._redraw("fast")

    async def on_drag_end(self, event) -> None:
        """Ao largar o modelo, redesenha com qualidade final (imagem nítida)."""
        if self.mesh is not None:
            self._redraw("final")

    async def on_scroll(self, event) -> None:
        """Roda do rato: amplia e reduz em torno da vista atual."""
        if self.mesh is None:
            return
        delta = _scroll_delta(event)
        if not delta:
            return
        factor = 1.1 if delta > 0 else 1 / 1.1
        value = max(0.4, min(2.5, self.view.zoom * factor))
        self.view.zoom = value
        self.zoom.value = value
        self._redraw("fast")

    async def on_zoom(self, event) -> None:
        if self.mesh is None:
            return
        self.view.zoom = float(self.zoom.value or 1.0)
        self._redraw("final")

    async def on_wireframe(self, event) -> None:
        self.view.wireframe = bool(self.wireframe.value)
        self._redraw("final")

    async def on_reset_view(self, event=None) -> None:
        self.view = View(wireframe=self.view.wireframe)
        self.zoom.value = 1.0
        self._redraw("final")

    # ---------- utilidades ----------

    def _notify(self, message: str) -> None:
        self.page.show_dialog(ft.SnackBar(content=ft.Text(message)))


def main(page: ft.Page) -> None:
    page.title = "Impress Systems"
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = BG
    page.padding = 0
    page.window.width = 1200
    page.window.height = 860

    ImpressApp(page).start()


if __name__ == "__main__":
    ft.run(main)
