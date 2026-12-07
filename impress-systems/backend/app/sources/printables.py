"""Printables (Prusa Research) — API GraphQL pública.

Endpoint: POST https://api.printables.com/graphql/
Acesso:   consultas de pesquisa funcionam sem autenticação.
Notas:    a introspeção do schema está fechada; os campos usados abaixo foram
          confirmados por tentativa a 2026-12-07. A API não expõe o URL das
          imagens, apenas o id/nome do ficheiro, por isso `image` fica a None
          e a interface mostra um marcador.

Descarregamento (verificado a 7/12/2026)
----------------------------------------
`stls` lista os ficheiros (`id`, `name`, `fileSize`) mas **não** tem URL. A
ligação real vem da mutação `getDownloadLink` que o próprio botão "Download all"
do site usa: devolve um URL assinado no CDN `files.printables.com`, válido 24 h.
Funciona sem sessão iniciada nos modelos públicos (testado com o 3DBenchy:
`ok: true`, 11 MB, 225 706 triângulos). Modelos privados devolvem
`files_cannot_be_downloaded`.
"""

from __future__ import annotations

from ..models import Model
from .base import Source, SourceError, fetch_json

GRAPHQL_URL = "https://api.printables.com/graphql/"
MAX_FILES = 12

HEADERS = {"Origin": "https://www.printables.com", "Referer": "https://www.printables.com/"}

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

FILES_QUERY = """
query Ficheiros($id: ID!) {
  print(id: $id) {
    id
    name
    stls { id name fileSize }
  }
}
"""

# Mutação usada pela página do modelo para obter o URL assinado do CDN.
LINK_MUTATION = """
mutation Ligacao($printId: ID!, $ids: [ID!]!, $ft: DownloadFileTypeEnum!) {
  getDownloadLink(printId: $printId, source: model_detail, files: [{fileType: $ft, ids: $ids}]) {
    ok
    output { link count ttl }
    errors { field messages code }
  }
}
"""


class Printables(Source):
    key = "printables"
    label = "Printables"
    homepage = "https://www.printables.com"
    notes = "GraphQL público; pesquisa e descarregamento de STL sem autenticação."
    supports_download = True

    def _graphql(self, query: str, variables: dict) -> dict:
        data = fetch_json(GRAPHQL_URL, payload={"query": query, "variables": variables}, headers=HEADERS)
        if data.get("errors"):
            message = data["errors"][0].get("message", "erro GraphQL")
            raise SourceError(f"GraphQL: {message}")
        return data

    def search(self, query: str, limit: int) -> list[Model]:
        data = self._graphql(
            SEARCH_QUERY, {"q": query, "limit": limit, "offset": 0}
        )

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

    def files(self, model_id: str) -> list[dict]:
        """Lista os STL do modelo e resolve o URL assinado de cada um."""
        listing = self._graphql(FILES_QUERY, {"id": str(model_id)})
        model = (listing.get("data") or {}).get("print")
        if not model:
            raise SourceError("Modelo não encontrado na Printables.")

        stls = model.get("stls") or []
        if not stls:
            raise SourceError(
                "Este modelo não tem STL (pode ter apenas 3MF ou G-code, que o "
                "visualizador ainda não abre)."
            )

        files: list[dict] = []
        for stl in stls[:MAX_FILES]:
            file_id = stl.get("id")
            if not file_id:
                continue
            files.append(
                {
                    "name": stl.get("name") or f"printables-{model_id}-{file_id}.stl",
                    "url": self._download_link(model_id, file_id),
                    "kind": "stl",
                    "size": stl.get("fileSize"),
                }
            )
        if not files:
            raise SourceError("A Printables não devolveu nenhuma ligação de descarregamento.")
        return files

    def _download_link(self, print_id: str, file_id: str) -> str:
        data = self._graphql(
            LINK_MUTATION,
            {"printId": str(print_id), "ids": [str(file_id)], "ft": "stl"},
        )
        result = (data.get("data") or {}).get("getDownloadLink") or {}
        link = (result.get("output") or {}).get("link")
        if not result.get("ok") or not link:
            detail = ""
            errors = result.get("errors")
            if isinstance(errors, list) and errors:
                detail = str(errors[0].get("messages") or errors[0].get("code") or "").strip("[]'\" ")
            raise SourceError(
                "A Printables recusou o descarregamento"
                + (f": {detail}" if detail else " (modelo privado ou removido).")
            )
        return str(link)
