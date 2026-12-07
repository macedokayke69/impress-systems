"""API HTTP do Impress Systems (FastAPI).

A aplicação é a interface Flet em `app/ui/app.py`, que usa o motor diretamente;
arranca com `python run.py` a partir de `backend/`.
Esta API expõe o mesmo motor por HTTP, para testes, para o relatório e para uma
futura versão móvel.

Endpoints:
    GET /api/health   - estado do serviço
    GET /api/sources  - fontes disponíveis e respetiva configuração
    GET /api/search   - pesquisa agregada de modelos 3D
    GET /api/model    - modelo a partir da ligação (MakerWorld)
"""

from __future__ import annotations

# Permite abrir este ficheiro diretamente (`python app/main.py`): os imports
# relativos resolvem-se como se fosse o módulo `app.main`.
if __package__ in (None, ""):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "app"

from fastapi import FastAPI, Query
from fastapi.responses import JSONResponse

from .search import resolve_url, search_all
from .sources import SOURCES, SourceError, resolve_sources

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


@app.get("/api/model")
def model_detail(url: str = Query(..., description="Ligação do modelo")) -> JSONResponse:
    """Lê um modelo a partir da ligação (ex.: link do MakerWorld)."""
    try:
        return JSONResponse(resolve_url(url))
    except SourceError as error:
        return JSONResponse({"error": str(error)}, status_code=400)


@app.get("/api/sources/{key}")
def source_detail(key: str) -> dict:
    source = resolve_sources([key]).get(key)
    if source is None:
        return {"error": "fonte desconhecida", "known": list(SOURCES)}
    return source.status()

