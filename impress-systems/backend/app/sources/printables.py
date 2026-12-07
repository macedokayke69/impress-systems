"""Printables (Prusa Research) — API GraphQL pública.

Endpoint: POST https://api.printables.com/graphql/
Acesso:   consultas de pesquisa funcionam sem autenticação.
Notas:    a introspeção do schema está fechada; os campos usados abaixo foram
          confirmados por tentativa a 2026-12-07. A API não expõe o URL das
          imagens, apenas o id/nome do ficheiro, por isso `image` fica a None
          e a interface mostra um marcador.
"""

from __future__ import annotations

from ..models import Model
from .base import Source, SourceError, fetch_json

GRAPHQL_URL = "https://api.printables.com/graphql/"

SEARCH_QUERY = """
query Pesquisar($q: String!, $limit: Int!, $offset: Int!) {
  searchPrints2(query: $q, limit: $limit, offset: $offset) {
    items {
      id
      name
      slug
      datePublished
      likesCount
      downloadCount
      ratingAvg
      category { name }
      license { name abbreviation }
      user { id handle }
    }
  }
}
"""


class Printables(Source):
    key = "printables"
    label = "Printables"
    homepage = "https://www.printables.com"
    notes = "GraphQL público; pesquisa sem autenticação. Sem URL de imagem no schema."

    def search(self, query: str, limit: int) -> list[Model]:
        data = fetch_json(
            GRAPHQL_URL,
            payload={"query": SEARCH_QUERY, "variables": {"q": query, "limit": limit, "offset": 0}},
            headers={"Origin": "https://www.printables.com", "Referer": "https://www.printables.com/"},
        )

        if data.get("errors"):
            message = data["errors"][0].get("message", "erro GraphQL")
            raise SourceError(f"GraphQL: {message}")

        items = (((data.get("data") or {}).get("searchPrints2") or {}).get("items")) or []

        results: list[Model] = []
        for item in items:
            print_id = str(item.get("id") or "")
            if not print_id:
                continue
            slug = item.get("slug") or ""
            user = item.get("user") or {}
            handle = user.get("handle")
            license_info = item.get("license") or {}
            results.append(
                Model(
                    source=self.key,
                    id=print_id,
                    title=item.get("name") or "(sem título)",
                    url=f"https://www.printables.com/model/{print_id}-{slug}".rstrip("-"),
                    author=handle,
                    author_url=f"https://www.printables.com/@/{handle}" if handle else None,
                    license=license_info.get("abbreviation") or license_info.get("name"),
                    likes=item.get("likesCount"),
                    downloads=item.get("downloadCount"),
                    published=(item.get("datePublished") or "")[:10] or None,
                    category=(item.get("category") or {}).get("name"),
                )
            )
        return results
