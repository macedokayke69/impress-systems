"""MakerWorld (Bambu Lab) — API interna, não documentada.

A MakerWorld NÃO publica API oficial nem programa de chaves. O que existe são os
endpoints internos usados pela própria aplicação web e pela app Bambu Handy.

O que foi confirmado por testes (7/12/2026):

* ``GET /api/v1/design-service/design/{id}`` funciona **anonimamente** e devolve
  título, capa, autor, licença, contadores e os perfis de impressão com peso de
  filamento e tempo estimado. É esta a funcionalidade usada aqui.
* ``GET /api/v1/search-service/select/design`` **ignora o termo de pesquisa**:
  devolve sempre o mesmo catálogo genérico (``total: 10000``) qualquer que seja o
  ``q``. Com ``keyword`` devolve zero resultados.
* A pesquisa real faz-se por ``POST`` com ``{"keyword": ...}``, mas o servidor
  responde ``403 CSRF error: missing_cookie`` e o cookie só é emitido para uma
  sessão de browser. Não é possível, nem desejável, contornar essa proteção.

Conclusão: a MakerWorld entra no Impress Systems como **fonte de resolução por
ligação** (o utilizador cola o endereço de um modelo), e não como fonte de
pesquisa por palavra-chave.
"""

from __future__ import annotations

import re

from ..models import Model
from .base import Source, SourceError, fetch_json

DETAIL_URL = "https://makerworld.com/api/v1/design-service/design/{design_id}?handle=en"

HEADERS = {
    "Referer": "https://makerworld.com/",
    "Origin": "https://makerworld.com",
}

ID_PATTERN = re.compile(r"/models/(\d+)")


class MakerWorld(Source):
    key = "makerworld"
    label = "MakerWorld"
    homepage = "https://makerworld.com"
    hosts = ("makerworld.com", "bambulab.com")
    supports_keyword_search = False
    notes = (
        "Sem API oficial. Pesquisa por palavra-chave exige sessão de browser (CSRF); "
        "a aplicação resolve modelos por ligação e lê peso e tempo de impressão."
    )

    def search(self, query: str, limit: int) -> list[Model]:
        raise SourceError(
            "A pesquisa por palavra-chave na MakerWorld exige sessão de browser "
            "(cookie CSRF) e não está disponível. Cola a ligação do modelo."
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

        data = fetch_json(DETAIL_URL.format(design_id=design_id), headers=HEADERS)
        if "title" not in data:
            raise SourceError("Resposta sem dados do modelo (o endpoint pode ter mudado).")

        creator = data.get("designCreator") or {}
        slug = data.get("slug") or ""

        model = Model(
            source=self.key,
            id=str(data.get("id") or design_id),
            title=data.get("title") or "(sem título)",
            url=f"https://makerworld.com/en/models/{design_id}-{slug}".rstrip("-"),
            image=data.get("coverUrl"),
            author=creator.get("name") or creator.get("handle"),
            author_url=(
                f"https://makerworld.com/en/@user_{creator.get('uid')}"
                if creator.get("uid") else None
            ),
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
