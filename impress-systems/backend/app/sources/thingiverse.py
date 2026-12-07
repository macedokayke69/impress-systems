"""Thingiverse (MakerBot) — API REST v2 oficial.

Endpoint: GET https://api.thingiverse.com/search/{termo}?per_page=&page=
Acesso:   OAuth2 / token pessoal (THINGIVERSE_TOKEN). Todas as chamadas exigem
          autenticação; a chave obtém-se em https://www.thingiverse.com/apps/create.
Limites:  300 pedidos por cada 5 minutos.
Notas:    a API está protegida por Cloudflare; sem um token válido a resposta é
          uma página HTML de desafio, que aqui é reportada como erro da fonte.
"""

from __future__ import annotations

import urllib.parse

from ..config import settings
from ..models import Model
from .base import NotConfigured, Source, SourceError, fetch_json, file_kind

API_URL = "https://api.thingiverse.com"


class Thingiverse(Source):
    key = "thingiverse"
    label = "Thingiverse"
    homepage = "https://www.thingiverse.com"
    notes = "REST v2 oficial; exige token pessoal. 300 pedidos / 5 minutos."
    supports_download = True

    def configured(self) -> bool:
        return bool(settings.thingiverse_token)

    def search(self, query: str, limit: int) -> list[Model]:
        if not self.configured():
            raise NotConfigured("Definir THINGIVERSE_TOKEN no ficheiro .env.")

        url = f"{API_URL}/search/{urllib.parse.quote(query)}?per_page={limit}&page=1&sort=relevant"
        data = fetch_json(url, headers={"Authorization": f"Bearer {settings.thingiverse_token}"})

        things = data if isinstance(data, list) else []
        if not things:
            raise SourceError("Nenhum resultado devolvido (ou token sem permissões).")

        results: list[Model] = []
        for thing in things:
            thing_id = thing.get("id")
            if not thing_id:
                continue
            creator = thing.get("creator") or {}
            results.append(
                Model(
                    source=self.key,
                    id=str(thing_id),
                    title=thing.get("name") or "(sem título)",
                    url=thing.get("public_url") or f"https://www.thingiverse.com/thing:{thing_id}",
                    image=thing.get("thumbnail"),
                    author=creator.get("name"),
                    author_url=creator.get("public_url"),
                    license=thing.get("license"),
                    likes=thing.get("like_count"),
                    downloads=thing.get("download_count"),
                    published=(thing.get("added") or "")[:10] or None,
                    category=thing.get("category") if isinstance(thing.get("category"), str) else None,
                )
            )
        return results

    def files(self, model_id: str) -> list[dict]:
        """Ficheiros de um Thing: `GET /things/{id}/files` (exige token)."""
        if not self.configured():
            raise NotConfigured("Definir THINGIVERSE_TOKEN no ficheiro .env para descarregar.")

        data = fetch_json(
            f"{API_URL}/things/{model_id}/files",
            headers={"Authorization": f"Bearer {settings.thingiverse_token}"},
        )
        items = data if isinstance(data, list) else (data or {}).get("files") or []

        files: list[dict] = []
        for item in items:
            url = item.get("download_url") or item.get("url")
            name = item.get("name") or f"thingiverse-{model_id}.stl"
            if not url:
                continue
            files.append(
                {"name": name, "url": url, "kind": file_kind(name), "size": item.get("size")}
            )
        if not files:
            raise SourceError("Este modelo não tem ficheiros disponíveis para descarregar.")
        return files
