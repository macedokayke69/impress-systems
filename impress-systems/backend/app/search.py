"""Motor de pesquisa: consulta todas as fontes em paralelo e agrega resultados."""

from __future__ import annotations

import copy
import time
from concurrent.futures import ThreadPoolExecutor

from .config import settings
from .models import Model
from .sources import SOURCES, Source, SourceError, resolve_sources
from .sources.base import pick_download_files

# Cache em memória das pesquisas: (termo, limite, fontes) -> (instante, resposta).
# Repetir a mesma pesquisa fica instantâneo e poupa os limites de cada serviço.
_CACHE: dict[tuple, tuple[float, dict]] = {}
MAX_CACHE_ENTRIES = 64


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


def _dedupe(models: list[Model]) -> list[Model]:
    """Remove repetidos da mesma fonte (a API pode devolver o mesmo id duas vezes)."""
    seen: set[tuple[str, str]] = set()
    unique: list[Model] = []
    for model in models:
        marker = (model.source, model.id)
        if marker in seen:
            continue
        seen.add(marker)
        unique.append(model)
    return unique


def _cache_key(query: str, limit: int, source_keys: list[str] | None) -> tuple:
    keys = tuple(sorted(key.strip().lower() for key in (source_keys or []) if key.strip()))
    return (query.strip().lower(), limit, keys)


def clear_cache() -> None:
    _CACHE.clear()


def search_all(
    query: str,
    *,
    limit: int = 12,
    source_keys: list[str] | None = None,
    use_cache: bool = True,
) -> dict:
    """Pesquisa em todas as fontes ativas.

    Devolve os resultados normalizados e um relatório por fonte, para que a
    interface possa mostrar o que falhou e porquê (degradação controlada).
    Resultados repetidos dentro do tempo de cache são servidos da memória.
    """
    started = time.perf_counter()
    cache_key = _cache_key(query, limit, source_keys)

    if use_cache and settings.cache_seconds > 0:
        cached = _CACHE.get(cache_key)
        if cached and time.monotonic() - cached[0] < settings.cache_seconds:
            data = copy.deepcopy(cached[1])
            data["cached"] = True
            data["took_ms"] = round((time.perf_counter() - started) * 1000)
            return data

    sources: dict[str, Source] = resolve_sources(source_keys)
    jobs = list(sources.values())

    def run(source: Source) -> tuple[Source, list[Model], str | None, float]:
        begin = time.perf_counter()
        if not source.configured() or not source.supports_keyword_search:
            return source, [], None, (time.perf_counter() - begin) * 1000
        try:
            found = _dedupe(source.search(query, limit))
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

    payload = {
        "query": query,
        "count": len(results),
        "took_ms": round((time.perf_counter() - started) * 1000),
        "results": [m.to_dict() for m in results],
        "sources": reports,
        "cached": False,
    }

    if use_cache and settings.cache_seconds > 0:
        if len(_CACHE) >= MAX_CACHE_ENTRIES:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[cache_key] = (time.monotonic(), copy.deepcopy(payload))

    return payload


def files_for(source_key: str, model_id: str, *, limit: int = 6) -> list[dict]:
    """Ligações de descarregamento dos ficheiros de um modelo.

    A resolução fica no adaptador da fonte, que é o único que conhece as
    ligações reais (a MakerWorld, por exemplo, exige sessão iniciada).
    Depois de resolvidas, ficam só os ficheiros de um formato que a aplicação
    abre (STL, 3MF ou OBJ), no formato mais útil que o modelo tiver.
    """
    source = SOURCES.get((source_key or "").strip().lower())
    if source is None:
        raise SourceError(f"Fonte desconhecida: {source_key or '(vazia)'}")

    files = pick_download_files(source.files(str(model_id)), limit)
    if not files:
        raise SourceError(
            "Este modelo não tem ficheiros num formato que a aplicação abra "
            "(STL, 3MF ou OBJ)."
        )
    return files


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
