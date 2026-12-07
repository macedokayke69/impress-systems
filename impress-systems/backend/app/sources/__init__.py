"""Adaptador de cada repositório de modelos 3D.

As fontes são registadas em SOURCES. A pesquisa percorre-as em paralelo e
tolera falhas individuais: se um serviço estiver offline ou exigir chave que
não está configurada, essa fonte é assinalada e as restantes continuam.
"""

from __future__ import annotations

from typing import Iterable

from .base import Source, SourceError
from .cults3d import Cults3D
from .makerworld import MakerWorld
from .myminifactory import MyMiniFactory
from .printables import Printables
from .thingiverse import Thingiverse

# A ordem define a prioridade na apresentação dos resultados.
SOURCE_CLASSES: tuple[type[Source], ...] = (
    Printables,
    MakerWorld,
    Thingiverse,
    MyMiniFactory,
    Cults3D,
)


def build_sources() -> dict[str, Source]:
    return {cls.key: cls() for cls in SOURCE_CLASSES}


SOURCES: dict[str, Source] = build_sources()


def resolve_sources(keys: Iterable[str] | None) -> dict[str, Source]:
    """Devolve as fontes pedidas (ou todas, se `keys` for vazio)."""
    if not keys:
        return dict(SOURCES)
    pedidas = [k.strip().lower() for k in keys if k and k.strip()]
    return {k: v for k, v in SOURCES.items() if k in pedidas} or dict(SOURCES)


__all__ = ["SOURCES", "SOURCE_CLASSES", "Source", "SourceError", "build_sources", "resolve_sources"]
