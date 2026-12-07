"""Modelo de dados normalizado de um modelo 3D.

Cada repositório devolve JSON com nomes de campos diferentes. Os adaptadores
traduzem essa resposta para este formato único, para que o resto da aplicação
(pesquisa, interface, exportação) não dependa de nenhum serviço em concreto.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass
class Model:
    """Um modelo 3D pronto a imprimir, já normalizado."""

    source: str                      # identificador da fonte: "printables", "makerworld", ...
    id: str                          # identificador dentro da fonte
    title: str
    url: str                         # página original do modelo
    image: str | None = None         # imagem de capa (URL absoluto)
    author: str | None = None        # nome do autor
    author_url: str | None = None    # perfil do autor na fonte
    license: str | None = None       # licença indicada pela fonte
    likes: int | None = None
    downloads: int | None = None
    published: str | None = None     # data de publicação (texto ISO ou legível)
    category: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)
