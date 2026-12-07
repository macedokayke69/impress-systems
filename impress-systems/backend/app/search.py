"""Motor de pesquisa: consulta todas as fontes em paralelo e agrega resultados."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

from .models import Model
from .sources import SOURCES, Source, SourceError, resolve_sources


def _interleave(lists: list[list[Model]]) -> list[Model]:
    """Alterna resultados das várias fontes, para nenhuma dominar a página."""
    merged: list[Model] = []
    index = 0
    while any(index < len(lst) for lst in lists):
        for lst in lists:
            if index < len(lst):
                merged.append(lst[index])
        index += 1
    return merged


def search_all(
    query: str,
    *,
    limit: int = 12,
    source_keys: list[str] | None = None,
) -> dict:
    """Pesquisa em todas as fontes ativas.

    Devolve os resultados normalizados e um relatório por fonte, para que a
    interface possa mostrar o que falhou e porquê (degradação controlada).
    """
    started = time.perf_counter()
    sources: dict[str, Source] = resolve_sources(source_keys)
    jobs = list(sources.values())

    def run(source: Source) -> tuple[Source, list[Model], str | None, float]:
        begin = time.perf_counter()
        if not source.configured() or not source.supports_keyword_search:
            return source, [], None, (time.perf_counter() - begin) * 1000
        try:
            found = source.search(query, limit)
            return source, found, None, (time.perf_counter() - begin) * 1000
        except SourceError as error:
            return source, [], str(error), (time.perf_counter() - begin) * 1000
        except Exception as error:  # falha inesperada de um adaptador não derruba a app
            return source, [], f"Erro inesperado: {error}", (time.perf_counter() - begin) * 1000

    reports: list[dict] = []
    per_source: list[list[Model]] = []

    with ThreadPoolExecutor(max_workers=len(jobs) or 1) as pool:
        for source, found, error, elapsed in pool.map(run, jobs):
            per_source.append(found)
            if error:
                status = "error"
            elif not source.configured():
                status = "not_configured"
            elif not source.supports_keyword_search:
                status = "limited"
            else:
                status = "ok"
            reports.append(
                {
                    "key": source.key,
                    "label": source.label,
                    "status": status,
                    "count": len(found),
                    "took_ms": round(elapsed),
                    "error": error,
                    "notes": source.notes,
                }
            )

    results = _interleave(per_source)

    return {
        "query": query,
        "count": len(results),
        "took_ms": round((time.perf_counter() - started) * 1000),
        "results": [m.to_dict() for m in results],
        "sources": reports,
    }


def resolve_url(reference: str) -> dict:
    """Interpreta a ligação de um modelo e devolve o detalhe da fonte certa."""
    for source in SOURCES.values():
        if any(host in reference for host in source.hosts):
            return source.resolve(reference)
    raise SourceError(
        "Repositório não reconhecido. Nesta versão: "
        + ", ".join(s.label for s in SOURCES.values() if s.hosts)
        + "."
    )
