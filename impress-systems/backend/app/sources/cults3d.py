"""Cults3D — API GraphQL oficial.

Endpoint: POST https://cults3d.com/graphql
Acesso:   HTTP Basic Auth: utilizador = nickname da conta, password = chave de
          API criada em https://cults3d.com/en/api/keys
Notas:    a API não dá acesso aos ficheiros 3D (ficam alojados na Cults), apenas
          a metadados e ligações. Limites de utilização dinâmicos, indicados nos
          cabeçalhos x-ratelimit-limit / x-ratelimit-remaining / x-ratelimit-reset.
"""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request

from ..config import settings
from ..models import Model
from .base import NotConfigured, Source, SourceError

GRAPHQL_URL = "https://cults3d.com/graphql"

QUERY = """
query Pesquisar($q: String!, $limit: Int!) {
  creations(query: $q, limit: $limit) {
    name
    url
    likesCount
    downloadsCount
    license { name }
    creator { nick url }
    illustrations { url }
  }
}
"""

# Versão mínima usada se o schema real não tiver algum dos campos acima.
QUERY_MINIMA = """
query Pesquisar($q: String!, $limit: Int!) {
  creations(query: $q, limit: $limit) {
    name
    url
    creator { nick }
  }
}
"""


class Cults3D(Source):
    key = "cults3d"
    label = "Cults3D"
    homepage = "https://cults3d.com"
    notes = "GraphQL oficial com HTTP Basic (nickname + chave de API)."
    supports_download = False

    def configured(self) -> bool:
        return bool(settings.cults3d_username and settings.cults3d_key)

    def _post(self, query: str, variables: dict) -> dict:
        credentials = f"{settings.cults3d_username}:{settings.cults3d_key}".encode()
        request = urllib.request.Request(
            GRAPHQL_URL,
            data=json.dumps({"query": query, "variables": variables}).encode(),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": "Basic " + base64.b64encode(credentials).decode(),
                "User-Agent": settings.user_agent,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=settings.request_timeout) as response:
                return json.loads(response.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                raise SourceError("Credenciais recusadas (nickname/chave de API inválidos).") from None
            if error.code == 429:
                raise SourceError("Limite de pedidos atingido (429).") from None
            raise SourceError(f"Erro HTTP {error.code}.") from None
        except urllib.error.URLError as error:
            raise SourceError(f"Falha de rede: {error.reason}") from None

    def files(self, model_id: str) -> list[dict]:
        """A API da Cults3D não dá acesso aos ficheiros 3D, só a metadados."""
        raise SourceError(
            "A API da Cults3D não disponibiliza os ficheiros 3D: o descarregamento "
            "tem de ser feito na página do modelo."
        )

    def search(self, query: str, limit: int) -> list[Model]:
        if not self.configured():
            raise NotConfigured("Definir CULTS3D_USERNAME e CULTS3D_KEY no ficheiro .env.")

        variables = {"q": query, "limit": limit}
        data = self._post(QUERY, variables)
        if data.get("errors"):
            # Schema pode divergir; tenta a consulta mínima antes de desistir.
            data = self._post(QUERY_MINIMA, variables)
            if data.get("errors"):
                raise SourceError(f"GraphQL: {data['errors'][0].get('message', 'erro')}")

        creations = ((data.get("data") or {}).get("creations")) or []
        results: list[Model] = []
        for item in creations:
            url = item.get("url") or ""
            if not url:
                continue
            creator = item.get("creator") or {}
            illustrations = item.get("illustrations") or []
            results.append(
                Model(
                    source=self.key,
                    id=url.rstrip("/").rsplit("-", 1)[-1] or url,
                    title=item.get("name") or "(sem título)",
                    url=url,
                    image=(illustrations[0] or {}).get("url") if illustrations else None,
                    author=creator.get("nick"),
                    author_url=creator.get("url"),
                    license=(item.get("license") or {}).get("name"),
                    likes=item.get("likesCount"),
                    downloads=item.get("downloadsCount"),
                )
            )
        return results
