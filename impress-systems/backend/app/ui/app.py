"""Aplicação desktop do Impress Systems, feita em Flet.

Duas vistas:
  * Pesquisa — procura modelos em vários repositórios (todos de uma vez ou um
    separador por repositório) e descarrega os ficheiros 3D para o computador,
    abrindo-os logo no visualizador.
  * Visualizador 3D — abre um modelo STL, 3MF ou OBJ (do disco ou descarregado)
    e deixa rodar e ampliar a peça.

O motor de pesquisa e o renderizador são importados diretamente do backend, por
isso a aplicação corre como um único processo, sem servidor à parte.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

# Permite abrir este ficheiro diretamente (`python app/ui/app.py`).
if __package__ in (None, ""):
    import sys
    from pathlib import Path as _Path

    sys.path.insert(0, str(_Path(__file__).resolve().parents[2]))
    __package__ = "app.ui"

import flet as ft

from ..downloads import download, download_folder, human_size
from ..search import files_for, resolve_url, search_all
from ..sources import SOURCES, SourceError
from ..viewer import (
    EXTENSIONS,
    Mesh,
    ModelError,
    View,
    load_model,
    load_model_bytes,
    render,
    to_png,
)

# ---------- paleta ----------

BG = "#0a0e15"
SURFACE = "#121924"
SURFACE_2 = "#18212e"
SURFACE_3 = "#1f2a39"
BORDER = "#232f3f"
BORDER_HOVER = "#33475f"
TEXT = "#e9eff8"
MUTED = "#8798af"
ACCENT = "#5eead4"
ACCENT_SOFT = "#113634"
ACCENT_DARK = "#1f8f83"
WARN = "#f5c451"
ERROR = "#f87171"

SOURCE_ORDER = ["printables", "makerworld", "thingiverse", "myminifactory", "cults3d"]
SOURCE_COLOR = {
    "printables": "#fb7a3a",
    "makerworld": "#2dd4bf",
    "thingiverse": "#3b82f6",
    "myminifactory": "#f59e0b",
    "cults3d": "#f87171",
}

VIEWER_SIZE = (1000, 480)  # tamanho inicial até o canvas ser medido
VIEWER_MAX_SIDE = 1100     # lado maior do desenho final, em pixels
DRAG_SIZE = 680            # lado maior durante o arrasto, para responder depressa
MAX_FILE_DOWNLOADS = 6   # por modelo, para não encher o disco por engano


# ---------- utilitários ----------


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
    """Deslocamento vertical da roda do rato."""
    delta = getattr(event, "scroll_delta", None)
    if delta is not None:
        y = getattr(delta, "y", None)
        if y is not None:
            return float(y)
        if isinstance(delta, (tuple, list)) and len(delta) >= 2:
            return float(delta[1])
    for name in ("scroll_delta_y", "scroll_dy", "delta_y"):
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


def _license_color(license: str | None) -> str:
    """Cor do marcador de licença: verde para domínio público, amarelo se restritiva."""
    text = (license or "").lower()
    if not text:
        return MUTED
    if "public domain" in text or "cc0" in text:
        return ACCENT
    if "noncommercial" in text or " nc" in text or "-nc" in text or "personal" in text:
        return WARN
    return "#8fb8ff"


def _dot(color: str, size: int = 6) -> ft.Control:
    return ft.Container(width=size, height=size, bgcolor=color, border_radius=size)


class ImpressApp:
    """Estado e interface da aplicação."""

    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.launcher = ft.UrlLauncher()
        self.picker = ft.FilePicker()
        page.services.append(self.launcher)
        page.services.append(self.picker)

        self.active_tab = "all"     # "all" = todos os repositórios
        self.tabs: dict[str, dict] = {}
        self.picking = False
        self.downloading = False
        self._download_button: ft.Control | None = None
        self._nav_index = 0
        self.nav_items: list[dict] = []

        # --- pesquisa ---
        self.query_field = ft.TextField(
            hint_text="Ex.: suporte de telemóvel, caixa, engrenagem…",
            autofocus=True,
            expand=True,
            color=TEXT,
            text_size=13,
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
        self.grid = ft.GridView(
            max_extent=268,
            child_aspect_ratio=0.85,
            spacing=14,
            run_spacing=14,
            padding=0,
            expand=True,
        )
        self.empty = ft.Container(visible=True, padding=40, alignment=ft.Alignment.CENTER)

        # --- descarregamentos ---
        self.dl_text = ft.Text("", size=11, color=ACCENT, visible=False)
        self.dl_bar = ft.ProgressBar(
            visible=False, color=ACCENT, bgcolor=SURFACE_2, bar_height=4, border_radius=4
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
        self.open_models: list[Mesh] = []
        self.view = View()
        self.viewport_width, self.viewport_height = (
            float(VIEWER_SIZE[0]),
            float(VIEWER_SIZE[1]),
        )
        self._final_task: asyncio.Task | None = None
        self._redraw_seq = 0
        self.canvas_placeholder = ft.Column(
            spacing=10,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
            controls=[
                ft.Container(
                    width=56,
                    height=56,
                    border_radius=28,
                    bgcolor=SURFACE_2,
                    alignment=ft.Alignment.CENTER,
                    content=ft.Icon(ft.Icons.VIEW_IN_AR, size=26, color=MUTED),
                ),
                ft.Text("Abre um modelo 3D para começar", size=13, color=TEXT),
                ft.Text(
                    "Ou descarrega um modelo na pesquisa — abre aqui automaticamente.",
                    size=11,
                    color=MUTED,
                    text_align=ft.TextAlign.CENTER,
                ),
            ],
        )
        self.canvas_placeholder = ft.Container(
            alignment=ft.Alignment.CENTER,
            content=self.canvas_placeholder,
        )
        # Sem `alignment`: o conteúdo recebe as restrições todas do canvas e
        # a imagem ocupa a área inteira (o placeholder centra-se por dentro).
        self.canvas = ft.Container(
            bgcolor=SURFACE,
            border=ft.Border.all(1, BORDER),
            border_radius=16,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            content=self.canvas_placeholder,
            on_size_change=self.on_canvas_resize,
            size_change_interval=100,
        )
        self.dims_text = ft.Text("", size=10, color=TEXT)
        self.dims_overlay = ft.Container(
            visible=False,
            left=14,
            bottom=14,
            bgcolor="#0a0e15cc",
            border=ft.Border.all(1, BORDER),
            border_radius=10,
            padding=10,
            content=ft.Row(spacing=8, controls=[_dot(ACCENT), self.dims_text]),
        )
        self.viewer_info = ft.Text("Nenhum modelo carregado.", size=11, color=MUTED)
        self.model_selector = ft.Dropdown(
            visible=False,
            width=360,
            text_size=11,
            border_color=BORDER,
            focused_border_color=ACCENT_DARK,
            on_select=self.on_select_model,
        )
        self.wireframe = ft.Switch(
            label="Arame",
            value=False,
            active_color=ACCENT,
            on_change=self.on_wireframe,
        )
        self.zoom_label = ft.Text("100%", size=11, color=MUTED, width=44)

        self.body = ft.Container(expand=True)
        # Os separadores têm de existir antes da vista: `_tabs_bar()` copia os
        # controlos no momento em que é chamado.
        self._build_tabs()
        self.search_page = self._search_view()
        self.viewer_page = self._viewer_view()

    # ---------- montagem ----------

    def start(self) -> None:
        sidebar = self._sidebar()
        self._select_tab_style("all")
        self._set_nav(0)
        self.body.content = self.search_page
        self.page.add(
            ft.Row(
                controls=[sidebar, self.body],
                expand=True,
                spacing=0,
            )
        )

    def _nav_item(self, index: int, icon, label: str) -> ft.Container:
        icon_control = ft.Icon(icon, size=18, color=MUTED)
        text_control = ft.Text(label, size=13, color=MUTED)
        container = ft.Container(
            data=index,
            on_click=self.on_nav_click,
            border_radius=10,
            padding=12,
            content=ft.Row(spacing=10, controls=[icon_control, text_control]),
        )
        self.nav_items.append(
            {"container": container, "icon": icon_control, "text": text_control}
        )
        return container

    def _sidebar(self) -> ft.Control:
        brand = ft.Row(
            spacing=10,
            controls=[
                ft.Container(
                    width=38,
                    height=38,
                    border_radius=11,
                    bgcolor=ACCENT,
                    alignment=ft.Alignment.CENTER,
                    content=ft.Icon(ft.Icons.VIEW_IN_AR, size=20, color=BG),
                ),
                ft.Column(
                    spacing=0,
                    controls=[
                        ft.Text("Impress", size=15, weight=ft.FontWeight.BOLD, color=TEXT),
                        ft.Text("Systems", size=15, weight=ft.FontWeight.BOLD, color=ACCENT),
                    ],
                ),
            ],
        )

        return ft.Container(
            width=212,
            bgcolor=SURFACE,
            padding=18,
            content=ft.Column(
                expand=True,
                spacing=18,
                controls=[
                    brand,
                    ft.Column(
                        spacing=6,
                        controls=[
                            self._nav_item(0, ft.Icons.SEARCH, "Pesquisa"),
                            self._nav_item(1, ft.Icons.VIEW_IN_AR, "Visualizador 3D"),
                        ],
                    ),
                    ft.Container(expand=True),
                    ft.Column(
                        spacing=6,
                        controls=[
                            ft.Row(spacing=6, controls=[_dot(ACCENT), ft.Text(
                                "Printables + MakerWorld", size=9, color=MUTED
                            )]),
                            ft.Text("PAP 2026/2027 · AEPBS", size=9, color=MUTED),
                        ],
                    ),
                ],
            ),
        )

    def _set_nav(self, index: int) -> None:
        self._nav_index = index
        for position, item in enumerate(self.nav_items):
            active = position == index
            item["container"].bgcolor = ACCENT_SOFT if active else None
            item["icon"].color = ACCENT if active else MUTED
            item["text"].color = TEXT if active else MUTED
            item["text"].weight = ft.FontWeight.W_600 if active else ft.FontWeight.W_400

    def on_nav_click(self, event) -> None:
        index = int(getattr(event.control, "data", 0) or 0)
        self.body.content = self.search_page if index == 0 else self.viewer_page
        self._set_nav(index)
        self.page.update()

    def _section_title(self, title: str, subtitle: str, eyebrow: str) -> ft.Control:
        return ft.Column(
            spacing=4,
            controls=[
                ft.Row(
                    spacing=8,
                    controls=[
                        ft.Text(eyebrow.upper(), size=10, color=ACCENT),
                        ft.Container(width=22, height=1, bgcolor=BORDER),
                    ],
                ),
                ft.Text(title, size=24, weight=ft.FontWeight.BOLD, color=TEXT),
                ft.Text(subtitle, size=12, color=MUTED),
            ],
        )

    def _search_view(self) -> ft.Control:
        search_bar = ft.Container(
            bgcolor=SURFACE,
            border=ft.Border.all(1, BORDER),
            border_radius=14,
            padding=8,
            content=ft.Row(
                spacing=10,
                controls=[
                    ft.Container(
                        width=34,
                        height=34,
                        border_radius=9,
                        bgcolor=SURFACE_2,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Icon(ft.Icons.SEARCH, size=17, color=MUTED),
                    ),
                    self.query_field,
                    self.search_button,
                ],
            ),
        )

        link_bar = ft.Container(
            bgcolor=SURFACE,
            border=ft.Border.all(1, BORDER),
            border_radius=12,
            padding=6,
            expand=True,
            content=ft.Row(
                spacing=8,
                controls=[
                    ft.Container(width=28, height=28, border_radius=8, bgcolor=SURFACE_2,
                                 alignment=ft.Alignment.CENTER,
                                 content=ft.Icon(ft.Icons.LINK, size=15, color=MUTED)),
                    self.link_field,
                    self.link_button,
                    self.link_progress,
                ],
            ),
        )

        return ft.Container(
            expand=True,
            padding=26,
            content=ft.Column(
                expand=True,
                spacing=14,
                controls=[
                    self._section_title(
                        "Pesquisa de modelos 3D",
                        "Um separador por repositório, ou «Todos» para procurar em todos ao "
                        "mesmo tempo.",
                        "Pesquisa",
                    ),
                    search_bar,
                    self._tabs_bar(),
                    ft.Row(spacing=10, controls=[self.progress, self.hint]),
                    ft.Column(spacing=4, controls=[self.dl_text, self.dl_bar]),
                    ft.Row(
                        spacing=10,
                        controls=[
                            ft.Text("Abrir pela ligação:", size=10, color=MUTED),
                            link_bar,
                        ],
                    ),
                    self.link_panel,
                    self.grid,
                    self.empty,
                ],
            ),
        )

    def _viewer_view(self) -> ft.Control:
        toolbar = ft.Row(
            spacing=10,
            wrap=True,
            controls=[
                ft.FilledButton(
                    content="Abrir modelo", icon=ft.Icons.FOLDER_OPEN, on_click=self.on_pick_file
                ),
                ft.OutlinedButton(
                    content="Repor vista", icon=ft.Icons.RESTART_ALT, on_click=self.on_reset_view
                ),
                self.wireframe,
            ],
        )

        return ft.Container(
            expand=True,
            padding=26,
            content=ft.Column(
                expand=True,
                spacing=14,
                controls=[
                    self._section_title(
                        "Visualizador 3D",
                        "Abre STL, 3MF e OBJ. Arrasta para rodar, usa a roda do rato para "
                        "ampliar — o desenho é feito por software próprio, sem GPU.",
                        "Visualizador",
                    ),
                    toolbar,
                    ft.Row(
                        spacing=18,
                        expand=True,
                        controls=[
                            ft.GestureDetector(
                                expand=True,
                                drag_interval=35,
                                on_pan_update=self.on_drag,
                                on_pan_end=self.on_drag_end,
                                on_scroll=self.on_scroll,
                                content=ft.Stack(
                                    fit=ft.StackFit.EXPAND,
                                    controls=[self.canvas, self.dims_overlay],
                                ),
                            )
                        ],
                    ),
                    ft.Row(
                        spacing=12,
                        controls=[
                            ft.Container(
                                expand=True,
                                bgcolor=SURFACE,
                                border=ft.Border.all(1, BORDER),
                                border_radius=12,
                                padding=12,
                                content=ft.Column(
                                    spacing=6,
                                    controls=[
                                        ft.Text("Modelo", size=10, color=ACCENT),
                                        self.viewer_info,
                                        self.model_selector,
                                    ],
                                ),
                            ),
                            ft.Container(
                                expand=True,
                                bgcolor=SURFACE,
                                border=ft.Border.all(1, BORDER),
                                border_radius=12,
                                padding=12,
                                content=ft.Column(
                                    spacing=4,
                                    controls=[
                                        ft.Text("Como usar", size=10, color=ACCENT),
                                        ft.Text(
                                            "Arrasta para rodar · roda do rato para ampliar · "
                                            "«Arame» mostra a malha.",
                                            size=11,
                                            color=MUTED,
                                        ),
                                    ],
                                ),
                            ),
                            ft.Container(
                                padding=12,
                                content=ft.Row(
                                    spacing=8,
                                    controls=[
                                        ft.Text("Zoom", size=10, color=MUTED),
                                        self.zoom_label,
                                    ],
                                ),
                            ),
                        ],
                    ),
                ],
            ),
        )

    # ---------- separadores por repositório ----------

    def _build_tabs(self) -> None:
        """Cria um separador por repositório, mais o separador «Todos»."""
        for key in ["all", *SOURCE_ORDER]:
            if key != "all" and key not in SOURCES:
                continue
            color = ACCENT if key == "all" else SOURCE_COLOR.get(key, MUTED)
            label = ft.Text(
                "Todos" if key == "all" else SOURCES[key].label, size=11, color=MUTED
            )
            dot = _dot(MUTED, 7)
            container = ft.Container(
                data=key,
                on_click=self.on_tab_click,
                tooltip="Pesquisar em todos os repositórios" if key == "all" else SOURCES[key].notes,
                border_radius=9,
                padding=ft.Padding(left=12, top=8, right=12, bottom=8),
                content=ft.Row(
                    spacing=7,
                    tight=True,
                    alignment=ft.MainAxisAlignment.CENTER,
                    controls=[dot, label],
                ),
            )
            self.tabs[key] = {
                "container": container,
                "dot": dot,
                "label": label,
                "color": color,
            }

    def _tabs_bar(self) -> ft.Control:
        return ft.Container(
            bgcolor=SURFACE,
            border=ft.Border.all(1, BORDER),
            border_radius=12,
            padding=4,
            content=ft.Row(
                spacing=4,
                wrap=True,
                controls=[tab["container"] for tab in self.tabs.values()],
            ),
        )

    def _select_tab_style(self, active_key: str) -> None:
        for key, tab in self.tabs.items():
            active = key == active_key
            tab["container"].bgcolor = ACCENT_SOFT if active else None
            tab["container"].border = (
                ft.Border.all(1, ACCENT_DARK) if active else None
            )
            tab["label"].color = ACCENT if active else MUTED
            tab["label"].weight = ft.FontWeight.W_600 if active else ft.FontWeight.W_400
            tab["dot"].bgcolor = tab["color"] if active else MUTED

    async def on_tab_click(self, event) -> None:
        key = str(getattr(event.control, "data", "") or "")
        if not key or key == self.active_tab:
            return

        self.active_tab = key
        self._select_tab_style(key)
        self.page.update()

        query = (self.query_field.value or "").strip()
        if len(query) >= 2:
            await self._search(query)
        else:
            # Muda de repositório sem pesquisa: limpa o que estava de outro.
            self.grid.controls = []
            self.empty.visible = True
            self.hint.value = ""
            self._show_empty(
                "Pesquisa um modelo neste repositório.",
                "Escreve o nome da peça na barra de pesquisa e prime Enter.",
            )
            self.page.update()

    # ---------- pesquisa ----------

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

        keys = None if self.active_tab == "all" else [self.active_tab]
        try:
            data = await asyncio.to_thread(search_all, query, limit=12, source_keys=keys)
        except Exception as error:  # falha inesperada: mostra e continua
            self.progress.visible = False
            self.search_button.disabled = False
            self.hint.value = ""
            self._show_empty(
                f"Erro na pesquisa: {error}",
                "Verifica a ligação à internet e tenta de novo.",
                error=True,
            )
            self.page.update()
            return

        labels = {source.key: source.label for source in SOURCES.values()}
        self.grid.controls = [
            self._card(model, labels.get(model["source"], model["source"]))
            for model in data["results"]
        ]

        if data["count"]:
            self.hint.value = f"{data['count']} resultados em {data['took_ms']} ms"
            if data.get("cached"):
                self.hint.value += " · cache"
            self.empty.visible = False
        else:
            message, detail = self._empty_message(query, data)
            self.hint.value = message
            self._show_empty(message, detail)
        self.progress.visible = False
        self.search_button.disabled = False
        self.page.update()

    def _empty_message(self, query: str, data: dict) -> tuple[str, str]:
        """Motivo da lista vazia: depende do separador escolhido."""
        if self.active_tab != "all":
            report = next(
                (item for item in data["sources"] if item["key"] == self.active_tab), None
            )
            if report:
                if report["status"] == "not_configured":
                    return (
                        f"{report['label']} precisa de uma chave de API.",
                        "Define a chave no ficheiro .env do projeto e reinicia a aplicação.",
                    )
                if report["status"] == "limited":
                    return (
                        f"{report['label']} só funciona por ligação.",
                        "Cola o endereço do modelo na barra «Abrir pela ligação».",
                    )
                if report["status"] == "error":
                    return (
                        f"{report['label']}: {report['error'] or 'erro'}.",
                        "Tenta de novo dentro de momentos ou muda de separador.",
                    )
                return (
                    f"{report['label']} não devolveu modelos para “{query}”.",
                    "Tenta outra palavra ou escolhe o separador «Todos».",
                )
        return (
            f"Sem resultados para “{query}”.",
            "Tenta outra palavra ou muda de repositório nos separadores.",
        )

    def _show_empty(self, message: str, detail: str = "", error: bool = False) -> None:
        self.empty.visible = True
        self.empty.content = ft.Column(
            spacing=10,
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Container(
                    width=54,
                    height=54,
                    border_radius=27,
                    bgcolor=SURFACE_2,
                    alignment=ft.Alignment.CENTER,
                    content=ft.Icon(
                        ft.Icons.INFO_OUTLINE, size=24, color=ERROR if error else MUTED
                    ),
                ),
                ft.Text(message, size=13, color=ERROR if error else TEXT,
                        text_align=ft.TextAlign.CENTER, width=420),
                ft.Text(detail, size=11, color=MUTED, visible=bool(detail),
                        text_align=ft.TextAlign.CENTER, width=420),
            ],
        )

    # ---------- cartões ----------

    def _thumbnail(self, model: dict) -> ft.Control:
        """Miniatura a toda a largura do cartão.

        A imagem vai como fundo do `Container` (`DecorationImage`), não como
        `Image`: um `Image` dentro de um `Container` fica no tamanho próprio e
        deixava uma faixa vazia ao lado. O `Row` é o que dá ao `Container` a
        largura toda do cartão.
        """
        thumb = ft.Container(
            height=132,
            expand=True,
            bgcolor=SURFACE_2,
            alignment=ft.Alignment.CENTER,
            border_radius=10,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        )
        if model.get("image"):
            # O `content` é desenhado por cima do fundo, por isso as iniciais só
            # entram quando o modelo não tem imagem nenhuma.
            thumb.image = ft.DecorationImage(
                src=model["image"], fit=ft.BoxFit.COVER
            )
        else:
            thumb.content = ft.Text(
                _initials(model["title"]),
                size=24,
                weight=ft.FontWeight.BOLD,
                color=BORDER_HOVER,
            )
        return ft.Row(spacing=0, controls=[thumb])

    def _download_hint(self, source_key: str) -> str:
        source = SOURCES.get(source_key)
        if source is None:
            return "Fonte desconhecida."
        if not source.supports_download:
            if source_key == "makerworld":
                return "A MakerWorld exige sessão iniciada no browser."
            return f"A API da {source.label} não dá acesso aos ficheiros."
        if not source.configured():
            return f"Falta a chave de API da {source.label} (.env)."
        return "Descarregar os ficheiros do modelo"

    def _card(self, model: dict, label: str) -> ft.Control:
        color = SOURCE_COLOR.get(model["source"], MUTED)
        can_download = bool(
            SOURCES.get(model["source"])
            and SOURCES[model["source"]].supports_download
            and SOURCES[model["source"]].configured()
        )

        facts = [f"por {model['author']}" if model.get("author") else label]
        if model.get("downloads"):
            facts.append(f"{model['downloads']} downloads")

        download_button = ft.IconButton(
            icon=ft.Icons.FILE_DOWNLOAD,
            tooltip=self._download_hint(model["source"]),
            disabled=not can_download,
            data={
                "source": model["source"],
                "id": model["id"],
                "title": model["title"],
            },
            on_click=self.on_download,
        )

        return ft.Container(
            bgcolor=SURFACE,
            border=ft.Border.all(1, BORDER),
            border_radius=14,
            padding=10,
            data=model["url"],
            on_click=self.on_card_click,
            on_hover=self.on_card_hover,
            content=ft.Column(
                spacing=7,
                controls=[
                    self._thumbnail(model),
                    ft.Text(
                        model["title"],
                        size=12,
                        weight=ft.FontWeight.W_600,
                        color=TEXT,
                        max_lines=2,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                    ft.Text(
                        " · ".join(facts),
                        size=10,
                        color=MUTED,
                        max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                    ft.Row(
                        spacing=4,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            _dot(color, 6),
                            ft.Text(label, size=9, color=color),
                            ft.Text("·", size=9, color=BORDER_HOVER),
                            ft.Text(
                                model.get("license") or "licença não indicada",
                                size=9,
                                color=_license_color(model.get("license")),
                                max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS,
                                expand=True,
                            ),
                        ],
                    ),
                    ft.Row(
                        spacing=0,
                        controls=[
                            ft.Text("Abrir página ↗", size=10, color=ACCENT, expand=True),
                            download_button,
                        ],
                    ),
                ],
            ),
        )

    def on_card_hover(self, event) -> None:
        card = event.control
        hovered = str(getattr(event, "data", "")).lower() == "true"
        card.border = ft.Border.all(1, BORDER_HOVER if hovered else BORDER)
        card.bgcolor = SURFACE_2 if hovered else SURFACE
        try:
            card.update()
        except Exception:  # durante o fecho da janela a página pode já não existir
            pass

    async def on_card_click(self, event) -> None:
        """Abre a página original do modelo no browser do utilizador."""
        url = str(getattr(event.control, "data", "") or "")
        if url:
            await self.launcher.launch_url(url)

    # ---------- descarregamento ----------

            self.page.update()

    def _reset_download_ui(self) -> None:
        self.downloading = False
        self.dl_bar.visible = False
        self.dl_bar.value = None
        self.dl_text.visible = False
        self.dl_text.value = ""
        if self._download_button is not None:
            self._download_button.disabled = False
            self._download_button = None
        self.page.update()

    async def on_download(self, event) -> None:
        data = getattr(event.control, "data", None) or {}
        source_key = str(data.get("source") or "")
        model_id = str(data.get("id") or "")
        title = str(data.get("title") or "modelo")
        if not source_key or not model_id or self.downloading:
            return

        self.downloading = True
        self._download_button = event.control
        event.control.disabled = True
        self.dl_text.visible = True
        self.dl_text.value = f"A procurar ficheiros de “{title}”…"
        self.dl_bar.visible = True
        self.dl_bar.value = None
        self.page.update()

        try:
            files = await asyncio.to_thread(
                files_for, source_key, model_id, limit=MAX_FILE_DOWNLOADS
            )
        except SourceError as error:
            self._reset_download_ui()
            self._notify(str(error))
            return
        except Exception as error:
            self._reset_download_ui()
            self._notify(f"Erro ao procurar ficheiros: {error}")
            return

        if not files:
            self._reset_download_ui()
            self._notify("Este modelo não tem ficheiros para descarregar.")
            return

        referer = SOURCES[source_key].homepage if source_key in SOURCES else None
        saved: list[Path] = []
        failures: list[str] = []
        for index, item in enumerate(files, start=1):
            size = f" ({human_size(item.get('size'))})" if item.get("size") else ""
            self.dl_text.value = f"{index}/{len(files)} · {item['name']}{size}"
            self.page.update()
            try:
                path = await asyncio.to_thread(
                    download, item["url"], item["name"], referer=referer
                )
                saved.append(path)
            except SourceError as error:
                failures.append(f"{item['name']}: {error}")
            except Exception as error:
                failures.append(f"{item['name']}: {error}")

        self._reset_download_ui()

        if saved:
            message = (
                f"{len(saved)} ficheiro(s) guardados em {download_folder()}"
            )
            if failures:
                message += f" · {len(failures)} falharam"
            self._notify(message)

            viewable = next(
                (
                    path
                    for path in saved
                    if path.suffix.lower().lstrip(".") in EXTENSIONS
                ),
                None,
            )
            if viewable is not None:
                await self._open_file(str(viewable), None, viewable.name)
                self.body.content = self.viewer_page
                self._set_nav(1)
                self.page.update()
        else:
            self._notify(failures[0] if failures else "Não foi possível descarregar.")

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
            border_radius=10,
            alignment=ft.Alignment.CENTER,
            content=ft.Text(_initials(model["title"]), size=16, color=BORDER_HOVER),
        )
        if model.get("image"):
            thumb = ft.Image(
                src=model["image"], width=64, height=64, fit=ft.BoxFit.COVER, border_radius=10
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
                                f"{profile['weight_g']:.0f} g"
                                if profile["weight_g"] is not None
                                else None,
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

        can_download = bool(
            SOURCES.get(data["source"])
            and SOURCES[data["source"]].supports_download
        )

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
                    ft.IconButton(
                        icon=ft.Icons.FILE_DOWNLOAD,
                        tooltip=self._download_hint(data["source"]),
                        disabled=not can_download,
                        data={
                            "source": data["source"],
                            "id": model["id"],
                            "title": model["title"],
                        },
                        on_click=self.on_download,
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
            body.append(
                ft.Text("Este modelo não tem perfis de impressão.", size=11, color=MUTED)
            )

        return ft.Container(
            bgcolor=SURFACE,
            border=ft.Border.all(1, ACCENT_DARK),
            border_radius=14,
            padding=14,
            content=ft.Column(spacing=8, controls=body),
        )

    # ---------- visualizador ----------

    async def on_pick_file(self, event=None) -> None:
        """Abre o seletor nativo e carrega o modelo escolhido (STL, 3MF ou OBJ).

        `FilePicker.pick_files()` **devolve** a seleção; o evento `on_result` só
        é emitido pela ação `PickFiles`, por isso o resultado é tratado aqui.
        Como numa plataforma nativa o caminho pode vir a `None`, pede-se também
        o conteúdo do ficheiro (`with_data=True`) como alternativa.
        """
        if self.picking:
            return
        self.picking = True
        try:
            files = await self.picker.pick_files(
                dialog_title="Abrir modelo 3D",
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=list(EXTENSIONS),
                allow_multiple=True,
                with_data=True,
            )
        except Exception as error:
            self._notify(f"Não foi possível abrir o seletor de ficheiros: {error}")
            return
        finally:
            self.picking = False

        if not files:
            return
        first_new_model = len(self.open_models)
        for chosen in files:
            await self._open_file(
                chosen.path, getattr(chosen, "bytes", None), chosen.name, show=False
            )
        if len(self.open_models) > first_new_model:
            self._show_mesh(self.open_models[first_new_model], first_new_model)

    async def _open_file(
        self, path: str | None, data: bytes | None, name: str, *, show: bool = True
    ) -> None:
        """Lê um modelo 3D (do disco ou dos bytes do seletor) e desenha-o."""
        try:
            if path:
                mesh = await asyncio.to_thread(load_model, path)
            elif data:
                mesh = await asyncio.to_thread(load_model_bytes, data, name)
            else:
                self._notify(
                    "O seletor não devolveu o conteúdo nem o caminho do ficheiro."
                )
                return
        except ModelError as error:
            self._notify(f"Não foi possível ler “{name}”: {error}")
            return
        except Exception as error:
            self._notify(f"Erro ao abrir “{name}”: {error}")
            return

        self.open_models.append(mesh)
        if show:
            self._show_mesh(mesh, len(self.open_models) - 1)

    def _show_mesh(self, mesh, model_index: int | None = None) -> None:
        if model_index is None:
            model_index = len(self.open_models) - 1
        self.mesh = mesh
        self.model_selector.options = [
            ft.DropdownOption(key=str(index), text=model.name)
            for index, model in enumerate(self.open_models)
        ]
        self.model_selector.value = str(model_index) if self.open_models else None
        self.model_selector.visible = len(self.open_models) > 1
        self.view = View()
        self.zoom_label.value = "100%"
        self._describe()
        self._redraw("final")
        self.page.update()

    def on_select_model(self, event) -> None:
        value = getattr(event.control, "value", None)
        if value is None:
            return
        index = int(value)
        if 0 <= index < len(self.open_models):
            self._show_mesh(self.open_models[index], index)

    def _describe(self) -> None:
        mesh = self.mesh
        if mesh is None:
            return
        width, depth, height = mesh.size
        volume = mesh.volume_mm3() / 1000.0
        triangles = f"{mesh.triangle_count:,}".replace(",", " ")
        self.viewer_info.value = f"{mesh.name} · {triangles} triângulos"
        self.dims_text.value = (
            f"{width:.1f} × {depth:.1f} × {height:.1f} mm · {volume:.1f} cm³"
        )
        self.dims_overlay.visible = True

    def on_canvas_resize(self, event) -> None:
        """Guarda o tamanho real da área do visualizador e redesenha nela."""
        width = float(getattr(event, "width", 0) or 0)
        height = float(getattr(event, "height", 0) or 0)
        if width < 2 or height < 2:
            return
        if (
            abs(width - self.viewport_width) < 2
            and abs(height - self.viewport_height) < 2
        ):
            return
        self.viewport_width, self.viewport_height = width, height
        if self.mesh is not None:
            self._redraw("final")

    def _render_size(self, quality: str) -> tuple[int, int]:
        """Tamanho da imagem com o formato da área do visualizador."""
        width = max(1.0, self.viewport_width)
        height = max(1.0, self.viewport_height)
        longer = max(width, height)
        limit = VIEWER_MAX_SIDE if quality == "final" else DRAG_SIZE
        factor = min(1.0, limit / longer)
        return max(1, round(width * factor)), max(1, round(height * factor))

    def _redraw(self, quality: str) -> None:
        """Desenha o modelo na área do visualizador.

        `fast` é leve e corre já, para acompanhar o arrasto. `final` corre numa
        thread: modelos com dezenas de milhar de triângulos levam ~1 s a
        desenhar e a janela não pode ficar parada.
        """
        if self.mesh is None:
            return
        self._redraw_seq += 1
        seq = self._redraw_seq
        mesh = self.mesh
        view = View(
            yaw=self.view.yaw,
            pitch=self.view.pitch,
            zoom=self.view.zoom,
            wireframe=self.view.wireframe,
        )
        size = self._render_size(quality)

        if quality == "fast":
            self._apply_render(seq, render(mesh, view, size=size, quality="fast"))
            return

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop is None:
            self._apply_render(seq, render(mesh, view, size=size, quality="final"))
            return
        loop.create_task(self._render_final(seq, mesh, view, size))

    async def _render_final(self, seq, mesh, view, size) -> None:
        try:
            image = await asyncio.to_thread(
                render, mesh, view, size=size, quality="final"
            )
        except Exception:
            return
        self._apply_render(seq, image)

    def _apply_render(self, seq, image) -> None:
        if seq != self._redraw_seq or self.mesh is None:
            return  # já há um desenho mais recente
        self.canvas.content = ft.Image(
            src=to_png(image),
            expand=True,
            fit=ft.BoxFit.FILL,
        )
        self.canvas_placeholder.visible = False
        try:
            self.page.update()
        except Exception:  # janela fechada durante o desenho
            pass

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
        self._apply_zoom(self.view.zoom * factor, quality="fast")
        self._schedule_final()

    def _schedule_final(self) -> None:
        """Redesenha em qualidade final pouco depois da última roda do rato."""
        if self._final_task is not None and not self._final_task.done():
            self._final_task.cancel()
        self._final_task = asyncio.get_running_loop().create_task(self._delayed_final())

    async def _delayed_final(self) -> None:
        try:
            await asyncio.sleep(0.25)
        except asyncio.CancelledError:
            return
        if self.mesh is not None:
            self._redraw("final")

    async def on_zoom_step(self, event) -> None:
        step = int(getattr(event.control, "data", 0) or 0)
        self._apply_zoom(self.view.zoom * (1.15 if step > 0 else 1 / 1.15))

    def _apply_zoom(self, value: float, quality: str = "final") -> None:
        value = max(0.4, min(2.5, value))
        self.view.zoom = value
        self.zoom_label.value = f"{value * 100:.0f}%"
        self._redraw(quality)

    async def on_wireframe(self, event) -> None:
        self.view.wireframe = bool(self.wireframe.value)
        self._redraw("final")

    async def on_reset_view(self, event=None) -> None:
        self.view = View(wireframe=self.view.wireframe)
        self._apply_zoom(1.0)
        if self.mesh is None:
            self.page.update()

    # ---------- utilidades ----------

    def _notify(self, message: str) -> None:
        self.page.show_dialog(
            ft.SnackBar(
                content=ft.Text(message, size=12, color=TEXT),
                bgcolor=SURFACE_3,
                width=560,
            )
        )


def main(page: ft.Page) -> None:
    page.title = "Impress Systems"
    page.theme_mode = ft.ThemeMode.DARK
    page.theme = ft.Theme(color_scheme_seed=ACCENT, use_material3=True)
    page.bgcolor = BG
    page.padding = 0
    page.window.width = 1280
    page.window.height = 880
    page.window.min_width = 1080
    page.window.min_height = 760

    ImpressApp(page).start()


if __name__ == "__main__":
    ft.run(main)
