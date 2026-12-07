"""Printables (Prusa Research) — API GraphQL pública.

Endpoint: POST https://api.printables.com/graphql/
Acesso:   consultas de pesquisa funcionam sem autenticação.
Notas:    a introspeção do schema está fechada; os campos usados abaixo foram
          confirmados por tentativa a 2026-12-07.

Imagens de capa (verificado a 7/12/2026)
----------------------------------------
Cada resultado traz `image { filePath }`, um caminho relativo ao CDN
(`media/prints/{id}/images/{imageId}_{uuid}/{ficheiro}`). O campo homólogo das
listas de STL não existe (`filePath` é recusado em `STLType`), mas em
`PrintImageType` está exposto — é o que permite mostrar a capa nos cartões.

O ficheiro original pode ter vários MB, por isso usa-se a miniatura do próprio
CDN: `…/thumbs/cover/800x800/{ext}/{ficheiro}` (~70 KB). O servidor só aceita
um conjunto fixo de tamanhos e recusa nomes `.jpeg` no caminho da miniatura,
por isso só os `.jpg`/`.png` são reduzidos; os restantes usam o original.

Descarregamento (verificado a 7/12/2026)
----------------------------------------
`stls` lista os ficheiros (`id`, `name`, `fileSize`) mas **não** tem URL. A
ligação real vem da mutação `getDownloadLink` que o próprio botão "Download all"
do site usa: devolve um URL assinado no CDN `files.printables.com`, válido 24 h.
Funciona sem sessão iniciada nos modelos públicos (testado com o 3DBenchy:
`ok: true`, 11 MB, 225 706 triângulos). Modelos privados devolvem
`files_cannot_be_downloaded`.

Atenção: `stls` é a lista **de todos** os ficheiros do modelo, não só STL —
inclui `.3mf`, `.blend`, `.step`, `.scad`, `.f3d` e G-code. O campo `fileType` da
mutação é uma categoria grosseira (`stl`, `gcode`, `other`): o valor `stl`
resolve qualquer ficheiro do modelo. Por isso o tipo real de cada ficheiro é
lido do **nome**, e só se mantêm os formatos que o visualizador abre.
"""

from __future__ import annotations

import unicodedata

from ..models import Model
from .base import MODEL_KINDS, Source, SourceError, fetch_json, file_kind

GRAPHQL_URL = "https://api.printables.com/graphql/"
MAX_FILES = 12   # por formato; o modelo pode ter dezenas de ficheiros de que só alguns servem
MAX_LOOKUP = 40  # resultados pedidos antes de filtrar (a pesquisa também devolve autores)

HEADERS = {"Origin": "https://www.printables.com", "Referer": "https://www.printables.com/"}

# Servidor de imagens (o mesmo que a página do modelo usa).
MEDIA_URL = "https://media.printables.com/"
THUMB_SIZE = "800x800"
THUMB_KINDS = ("jpg", "png")   # o CDN recusa `.jpeg` no caminho das miniaturas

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
      tags { name }
      image { filePath }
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


def _media_url(file_path: str | None) -> str | None:
    """URL absoluto da imagem de capa a partir do `filePath` da API.

    Sempre que o formato é `jpg` ou `png`, aponta-se para a miniatura 800×800 do
    CDN (o original pode ter vários MB); nos restantes casos usa-se o ficheiro
    tal como está.
    """
    path = (file_path or "").strip().lstrip("/")
    if not path:
        return None
    folder, _, name = path.rpartition("/")
    kind = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if folder and kind in THUMB_KINDS:
        return f"{MEDIA_URL}{folder}/thumbs/cover/{THUMB_SIZE}/{kind}/{name}"
    return f"{MEDIA_URL}{path}"


def _fold(text: str | None) -> str:
    """Minúsculas e sem acentos, para comparar termos de pesquisa."""
    decomposed = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _tokens(query: str) -> list[str]:
    return [token for token in _fold(query).split() if token]


def _matches(text: str | None, tokens: list[str]) -> bool:
    folded = _fold(text)
    return bool(folded) and any(token in folded for token in tokens)


def _matches_model(item: dict, tokens: list[str]) -> bool:
    """Diz se o resultado tem a ver com a pesquisa e não só com o autor.

    `searchPrints2` devolve também modelos de utilizadores cujo nome contém o
    termo pesquisado (pesquisar `pau` dava o "iphone 19" do utilizador
    `pau_5455625`). O nome e as etiquetas do modelo passam a ser o critério;
    quando o autor também não corresponde, o resultado é mantido (veio da
    descrição).
    """
    if not tokens:
        return True
    if _matches(item.get("name"), tokens):
        return True
    if any(_matches((tag or {}).get("name"), tokens) for tag in (item.get("tags") or [])):
        return True
    handle = ((item.get("user") or {}).get("handle")) or ""
    return not _matches(handle, tokens)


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
        # Pede alguns resultados a mais do que o pedido: parte deles aparece só
        # por causa do nome do autor e é descartada a seguir.
        wanted = min(max(limit, 1) * 2, MAX_LOOKUP)
        data = self._graphql(
            SEARCH_QUERY, {"q": query, "limit": wanted, "offset": 0}
        )

        items = (((data.get("data") or {}).get("searchPrints2") or {}).get("items")) or []

        tokens = _tokens(query)
        results: list[Model] = []
        authors_only: list[Model] = []
        for item in items:
            print_id = str(item.get("id") or "")
            if not print_id:
                continue
            slug = item.get("slug") or ""
            user = item.get("user") or {}
            handle = user.get("handle")
            license_info = item.get("license") or {}
            model = (
                Model(
                    source=self.key,
                    id=print_id,
                    title=item.get("name") or "(sem título)",
                    url=f"https://www.printables.com/model/{print_id}-{slug}".rstrip("-"),
                    image=_media_url((item.get("image") or {}).get("filePath")),
                    author=handle,
                    author_url=f"https://www.printables.com/@/{handle}" if handle else None,
                    license=license_info.get("abbreviation") or license_info.get("name"),
                    likes=item.get("likesCount"),
                    downloads=item.get("downloadCount"),
                    published=(item.get("datePublished") or "")[:10] or None,
                    category=(item.get("category") or {}).get("name"),
                )
            )
            if _matches_model(item, tokens):
                results.append(model)
            else:
                authors_only.append(model)

        # Quando o termo pesquisado é o nome de um utilizador, nada corresponde
        # ao modelo em si: nesse caso os resultados não são descartados.
        return (results or authors_only)[:limit]

    def files(self, model_id: str) -> list[dict]:
        """Lista os STL do modelo e resolve o URL assinado de cada um."""
        listing = self._graphql(FILES_QUERY, {"id": str(model_id)})
        model = (listing.get("data") or {}).get("print")
        if not model:
            raise SourceError("Modelo não encontrado na Printables.")

        stls = model.get("stls") or []
        if not stls:
            raise SourceError("Este modelo não tem ficheiros para descarregar.")

        # Só interessam os formatos que o visualizador abre; o resto (.blend,
        # .step, .scad, G-code…) é ignorado em vez de ir para o disco.
        usable = [item for item in stls if file_kind(item.get("name") or "") in MODEL_KINDS]
        if not usable:
            raise SourceError(
                "Este modelo não tem ficheiros num formato que a aplicação abra "
                "(STL, 3MF ou OBJ)."
            )

        # Fica só o melhor formato presente (STL > 3MF > OBJ): cada ligação é
        # uma mutação GraphQL, não vale a pena resolvê-las para ficheiros que
        # depois seriam descartados.
        best = min(MODEL_KINDS.index(file_kind(item.get("name") or "")) for item in usable)
        usable = [
            item for item in usable
            if MODEL_KINDS.index(file_kind(item.get("name") or "")) == best
        ][:MAX_FILES]

        files: list[dict] = []
        for item in usable:
            file_id = item.get("id")
            if not file_id:
                continue
            name = item.get("name") or f"printables-{model_id}-{file_id}.stl"
            files.append(
                {
                    "name": name,
                    "url": self._download_link(model_id, file_id),
                    "kind": file_kind(name),
                    "size": item.get("fileSize"),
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
