"""MyMiniFactory — API REST v2 oficial.

Endpoint: GET https://www.myminifactory.com/api/v2/search?q=&per_page=
Acesso:   OAuth2. Sem token a API devolve 401 "Authentication required".
          A app cria-se em https://www.myminifactory.com/settings/developer/application
Notas:    o campo de autenticação é um Bearer token. Sem fluxo de autorização
          completo (login do utilizador), usa-se um token de aplicação em
          MYMINIFACTORY_TOKEN.
"""

from __future__ import annotations

import urllib.parse

from ..config import settings
from ..models import Model
from .base import NotConfigured, Source, SourceError, fetch_json, file_kind

API_URL = "https://www.myminifactory.com/api/v2"


class MyMiniFactory(Source):
    key = "myminifactory"
    label = "MyMiniFactory"
    homepage = "https://www.myminifactory.com"
    notes = "REST v2 oficial com OAuth2; exige token de aplicação."
    supports_download = True

    def configured(self) -> bool:
        return bool(settings.myminifactory_token)

    def search(self, query: str, limit: int) -> list[Model]:
        if not self.configured():
            raise NotConfigured("Definir MYMINIFACTORY_TOKEN no ficheiro .env.")

        termo = urllib.parse.quote_plus(query)
        url = f"{API_URL}/search?q={termo}&per_page={limit}&page=1"
        data = fetch_json(url, headers={"Authorization": f"Bearer {settings.myminifactory_token}"})

        objects = (data or {}).get("objects") or []
        if not objects:
            raise SourceError("Nenhum resultado devolvido (verificar o token).")

        results: list[Model] = []
        for item in objects:
            object_id = item.get("id")
            if not object_id:
                continue
            images = item.get("images") or []
            image = (images[0] or {}).get("thumbnail_url") if images else item.get("thumbnail")
            creator = item.get("creator") or {}
            results.append(
                Model(
                    source=self.key,
                    id=str(object_id),
                    title=item.get("name") or "(sem título)",
                    url=item.get("url") or f"https://www.myminifactory.com/object/{object_id}",
                    image=image,
                    author=creator.get("name") or creator.get("username"),
                    author_url=creator.get("profile_url"),
                    license=item.get("license") if isinstance(item.get("license"), str) else None,
                    likes=item.get("likes_count"),
                    downloads=item.get("downloads_count"),
                    published=(item.get("published_at") or "")[:10] or None,
                )
            )
        return results

    def files(self, model_id: str) -> list[dict]:
        """Ficheiros de um objeto: `GET /objects/{id}/files` (exige token)."""
        if not self.configured():
            raise NotConfigured("Definir MYMINIFACTORY_TOKEN no ficheiro .env para descarregar.")

        data = fetch_json(
            f"{API_URL}/objects/{model_id}/files",
            headers={"Authorization": f"Bearer {settings.myminifactory_token}"},
        )
        items = data if isinstance(data, list) else (data or {}).get("items") or []

        files: list[dict] = []
        for item in items:
            url = item.get("download_url") or item.get("url")
            name = item.get("name") or f"myminifactory-{model_id}.stl"
            if not url:
                continue
            files.append(
                {"name": name, "url": url, "kind": file_kind(name), "size": item.get("size")}
            )
        if not files:
            raise SourceError(
                "Este objeto não expõe ficheiros para descarregar (pode exigir login do utilizador)."
            )
        return files
