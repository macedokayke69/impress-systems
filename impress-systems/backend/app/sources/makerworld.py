"""MakerWorld (Bambu Lab) — endpoints internos, não documentados.

A MakerWorld NÃO publica API oficial nem programa de chaves: o acesso
documentado é reservado a parceiros. O que usamos aqui são os endpoints JSON
que a própria aplicação web e a app Bambu Handy chamam.

Verificado a 7/12/2026:

* **Pesquisa** — ``GET https://api.bambulab.com/v1/search-service/search/design``
  com ``keyword``, ``limit`` e ``offset``. Devolve ``total`` e ``hits`` já com
  id, título, slug, capa, licença, autor, likes e downloads. Funciona sem
  autenticação. O parâmetro tem de ser ``keyword``: com ``q`` a API devolve um
  catálogo genérico (``total: 10000``) sempre igual, independentemente do termo.
* **Detalhe** — ``GET https://makerworld.com/api/v1/design-service/design/{id}``
  (também anónimo) acrescenta a descrição e os **perfis de impressão**, com peso
  de filamento e tempo estimado. É esta a parte usada na resolução por ligação.
* A pesquisa da página web usa ``POST`` com um cookie CSRF que só existe numa
  sessão de browser; não é necessário nem desejável contornar essa proteção.

A chave opcional ``MAKERWORLD_API_KEY`` é enviada como ``Bearer`` nos pedidos,
para o caso de a Bambu passar a autorizar o acesso. Sem chave a aplicação
funciona igual.
"""

from __future__ import annotations

import re
import urllib.parse

from ..config import settings
from ..models import Model
from .base import Source, SourceError, fetch_json

SEARCH_URL = "https://api.bambulab.com/v1/search-service/search/design"
DETAIL_URL = "https://makerworld.com/api/v1/design-service/design/{design_id}?handle=en"

HEADERS = {
    "Referer": "https://makerworld.com/",
    "Origin": "https://makerworld.com",
}

ID_PATTERN = re.compile(r"/models/(\d+)")
MAX_LIMIT = 30


class MakerWorld(Source):
    key = "makerworld"
    label = "MakerWorld"
    homepage = "https://makerworld.com"
    hosts = ("makerworld.com", "bambulab.com")
    supports_download = False
    notes = (
        "API interna (sem documentação): pesquisa por palavra-chave e resolução "
        "por ligação, com peso e tempo de impressão de cada perfil."
    )

    def search(self, query: str, limit: int) -> list[Model]:
        termo = urllib.parse.quote(query.strip())
        count = max(1, min(int(limit), MAX_LIMIT))
        data = fetch_json(
            f"{SEARCH_URL}?keyword={termo}&limit={count}&offset=0",
            headers=HEADERS,
            api_key=settings.makerworld_api_key,
        )

        hits = data.get("hits")
        if hits is None:
            raise SourceError("Resposta sem resultados (o endpoint pode ter mudado).")

        results: list[Model] = []
        for hit in hits:
            design_id = hit.get("id")
            if not design_id or hit.get("nsfw") or hit.get("is_printable") is False:
                continue
            creator = hit.get("designCreator") or {}
            slug = hit.get("slug") or ""
            handle = creator.get("handle") or creator.get("name")
            results.append(
                Model(
                    source=self.key,
                    id=str(design_id),
                    title=hit.get("title") or hit.get("titleTranslated") or "(sem título)",
                    url=f"https://makerworld.com/en/models/{design_id}-{slug}".rstrip("-"),
                    image=hit.get("cover") or None,
                    author=creator.get("name") or handle,
                    author_url=f"https://makerworld.com/en/@{handle}" if handle else None,
                    license=hit.get("license") or None,
                    likes=hit.get("likeCount"),
                    downloads=hit.get("downloadCount"),
                    published=(hit.get("createTime") or "")[:10] or None,
                )
            )
        return results

    def files(self, model_id: str) -> list[dict]:
        """A MakerWorld só entrega ficheiros a sessões autenticadas.

        Verificado a 7/12/2026: o endpoint de download de um perfil devolve
        ``403 {"code":1,"error":"Please log in to download models."}``. Sem uma
        conta Bambu Lab com o modelo na biblioteca não há forma legítima de
        obter os ficheiros; a interface desativa o botão e remete para o browser.
        """
        raise SourceError(
            "A MakerWorld exige sessão iniciada (conta Bambu Lab) para descarregar "
            "ficheiros. Usa «Abrir no browser» e descarrega aí."
        )

    def resolve(self, reference: str) -> dict:
        """Resolve uma ligação (ou id numérico) num modelo com perfis de impressão."""
        match = ID_PATTERN.search(reference)
        if match:
            design_id = match.group(1)
        elif reference.strip().isdigit():
            design_id = reference.strip()
        else:
            raise SourceError(
                "Ligação inválida: esperado algo como "
                "https://makerworld.com/en/models/1717122-statue-of-liberty"
            )

        data = fetch_json(
            DETAIL_URL.format(design_id=design_id),
            headers=HEADERS,
            api_key=settings.makerworld_api_key,
        )
        if "title" not in data:
            raise SourceError("Resposta sem dados do modelo (o endpoint pode ter mudado).")

        creator = data.get("designCreator") or {}
        slug = data.get("slug") or ""
        handle = creator.get("handle")

        model = Model(
            source=self.key,
            id=str(data.get("id") or design_id),
            title=data.get("title") or "(sem título)",
            url=f"https://makerworld.com/en/models/{design_id}-{slug}".rstrip("-"),
            image=data.get("coverUrl"),
            author=creator.get("name") or handle,
            author_url=f"https://makerworld.com/en/@{handle}" if handle else None,
            license=data.get("license") or None,
            likes=data.get("likeCount"),
            downloads=data.get("downloadCount"),
            published=(data.get("createTime") or "")[:10] or None,
        )

        return {
            "source": self.key,
            "model": model.to_dict(),
            "description": _strip_html(data.get("summary") or ""),
            "needs_ams": bool(data.get("needAms")),
            "print_count": data.get("printCount"),
            "profiles": [_profile(item) for item in (data.get("instances") or [])],
        }


def _profile(instance: dict) -> dict:
    """Normaliza um perfil de impressão (peso e tempo são o que interessa)."""
    seconds = instance.get("prediction")
    weight = instance.get("weight")
    filaments = [
        {
            "type": filament.get("type"),
            "color": filament.get("color"),
            "grams": filament.get("usedG"),
        }
        for filament in (instance.get("instanceFilaments") or [])
    ]
    return {
        "title": instance.get("title") or "(perfil sem nome)",
        "profile_id": instance.get("id"),
        "weight_g": round(weight, 1) if isinstance(weight, (int, float)) else None,
        "time_min": round(seconds / 60) if isinstance(seconds, (int, float)) else None,
        "needs_ams": bool(instance.get("needAms")),
        "filaments": filaments,
    }


def _strip_html(text: str) -> str:
    """Remove etiquetas HTML da descrição (a API devolve `<p>…</p>`)."""
    return re.sub(r"<[^>]+>", " ", text).replace("&amp;", "&").strip()[:600]
