"""API HTTP do Impress Systems (FastAPI).

Endpoints:
    GET /api/health   - estado do serviço
    GET /api/sources  - fontes disponíveis e respetiva configuração
    GET /api/search   - pesquisa agregada de modelos 3D

A interface web é servida a partir de ../frontend.
"""

from __future__ import annotations

from fastapi import FastAPI, Query
from fastapi.staticfiles import StaticFiles

from .config import BASE_DIR
from .search import search_all
from .sources import SOURCES, resolve_sources

app = FastAPI(
    title="Impress Systems API",
    version="0.1.0",
    description="Pesquisa agregada de modelos 3D prontos a imprimir (PAP 2026/2027).",
)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/sources")
def list_sources() -> dict:
    return {
        "sources": [source.status() for source in SOURCES.values()],
        "configured": [key for key, source in SOURCES.items() if source.configured()],
    }


@app.get("/api/search")
def search(
    q: str = Query(..., min_length=2, description="Termo de pesquisa"),
    limit: int = Query(12, ge=1, le=30, description="Resultados por fonte"),
    sources: str | None = Query(None, description="Fontes a usar, separadas por vírgula"),
) -> dict:
    keys = sources.split(",") if sources else None
    return search_all(q, limit=limit, source_keys=keys)


@app.get("/api/sources/{key}")
def source_detail(key: str) -> dict:
    source = resolve_sources([key]).get(key)
    if source is None:
        return {"error": "fonte desconhecida", "known": list(SOURCES)}
    return source.status()


# A interface web fica montada na raiz (deve ser o último mount).
FRONTEND_DIR = BASE_DIR / "frontend"
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
