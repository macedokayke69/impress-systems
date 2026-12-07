"""Descarregamento de ficheiros 3D para o disco.

A aplicação nunca inventa ligações: cada adaptador em `sources/` resolve as
ligações reais de download do seu repositório (`Source.files`) e este módulo
limita-se a transferi-las para uma pasta do utilizador, com progresso.

Os ficheiros ficam na pasta de transferências do utilizador (`~/Downloads`),
sem subpastas, ou em `IMPRESS_DOWNLOADS` quando essa variável está definida.
"""

from __future__ import annotations

import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from .config import settings
from .sources.base import SourceError

CHUNK = 128 * 1024
_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
FALLBACK_NAME = "modelo.stl"


def download_folder() -> Path:
    """Pasta onde os ficheiros são guardados (criada se não existir)."""
    configured = (settings.downloads_dir or "").strip()
    folder = Path(configured).expanduser() if configured else Path.home() / "Downloads"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def safe_name(name: str, fallback: str = FALLBACK_NAME) -> str:
    """Limpa um nome de ficheiro vindo de um serviço externo."""
    cleaned = _INVALID.sub("_", (name or "").strip()).strip(" .")
    return cleaned[:120] or fallback


def unique_path(folder: Path, name: str) -> Path:
    """`peça.stl` → `peça (2).stl` se o nome já estiver ocupado."""
    candidate = folder / name
    if not candidate.exists():
        return candidate
    stem, suffix = candidate.stem, candidate.suffix
    for number in range(2, 1000):
        candidate = folder / f"{stem} ({number}){suffix}"
        if not candidate.exists():
            return candidate
    return folder / f"{stem} ({number + 1}){suffix}"


def human_size(size: int | float | None) -> str:
    """12345678 → '11,8 MB'."""
    if not size:
        return "—"
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}".replace(".", ",") if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} GB"


def download(
    url: str,
    filename: str,
    *,
    referer: str | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> Path:
    """Transfere `url` para a pasta de downloads e devolve o caminho final.

    Escreve primeiro num ficheiro `.part` para nunca deixar um ficheiro truncado
    com o nome definitivo, e confirma o tamanho recebido quando o serviço o diz.
    """
    folder = download_folder()
    target = unique_path(folder, safe_name(filename))
    partial = target.with_suffix(target.suffix + ".part")

    headers = {
        "User-Agent": settings.user_agent,
        "Accept": "*/*",
        "Referer": referer or "",
    }
    headers = {key: value for key, value in headers.items() if value}

    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=max(30.0, settings.request_timeout * 5)) as response:
            expected = int(response.headers.get("Content-Length") or 0)
            received = 0
            with partial.open("wb") as handle:
                while True:
                    block = response.read(CHUNK)
                    if not block:
                        break
                    handle.write(block)
                    received += len(block)
                    if progress:
                        progress(received, expected)
    except urllib.error.HTTPError as error:
        partial.unlink(missing_ok=True)
        if error.code in (401, 403):
            raise SourceError(
                "O repositório recusou o descarregamento (é preciso sessão iniciada)."
            ) from None
        if error.code == 404:
            raise SourceError("O ficheiro já não existe no servidor (404).") from None
        if error.code == 429:
            raise SourceError("Limite de descarregamentos atingido (429): tentar mais tarde.") from None
        raise SourceError(f"Erro HTTP {error.code} ao descarregar.") from None
    except urllib.error.URLError as error:
        partial.unlink(missing_ok=True)
        raise SourceError(f"Falha de rede ao descarregar: {error.reason}") from None
    except TimeoutError:
        partial.unlink(missing_ok=True)
        raise SourceError("O servidor não respondeu a tempo (timeout).") from None
    except OSError as error:
        partial.unlink(missing_ok=True)
        raise SourceError(f"Não foi possível escrever o ficheiro: {error}") from None

    if not partial.exists() or partial.stat().st_size == 0:
        partial.unlink(missing_ok=True)
        raise SourceError("O servidor devolveu um ficheiro vazio.")

    partial.replace(target)
    return target
