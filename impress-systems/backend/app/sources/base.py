"""Classe base dos adaptadores e utilitário HTTP partilhado."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from ..config import settings
from ..models import Model

# Cabeçalhos "de browser": alguns serviços (Cloudflare) recusam clientes HTTP
# sem User-Agent realista.
DEFAULT_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "pt-PT,pt;q=0.9,en;q=0.8",
}


class SourceError(RuntimeError):
    """Falha controlada numa fonte (rede, autenticação, limites, formato)."""


class NotConfigured(SourceError):
    """A fonte precisa de uma chave de API que não está definida no .env."""


def fetch_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    payload: dict | None = None,
    method: str | None = None,
    api_key: str | None = None,
) -> dict:
    """GET/POST JSON com tratamento de erros uniforme."""
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    all_headers = {"User-Agent": settings.user_agent, **DEFAULT_HEADERS, **(headers or {})}
    if api_key:
        all_headers.setdefault("Authorization", f"Bearer {api_key}")
    if body is not None:
        all_headers["Content-Type"] = "application/json"

    request = urllib.request.Request(
        url,
        data=body,
        headers=all_headers,
        method=method or ("POST" if body is not None else "GET"),
    )

    try:
        with urllib.request.urlopen(request, timeout=settings.request_timeout) as response:
            raw = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8", "replace")
        if error.code == 401:
            raise SourceError("Autenticação necessária (chave de API em falta ou inválida).") from None
        if error.code == 403:
            raise SourceError("Acesso recusado (403): proteção anti-bot ou termos de utilização.") from None
        if error.code == 404:
            raise SourceError("Recurso não encontrado (404): o endpoint pode ter mudado.") from None
        if error.code == 429:
            raise SourceError("Limite de pedidos atingido (429): tentar mais tarde.") from None
        raise SourceError(f"Erro HTTP {error.code}. Detalhe: {raw[:120]}") from None
    except urllib.error.URLError as error:
        raise SourceError(f"Falha de rede: {error.reason}") from None
    except TimeoutError:
        raise SourceError("O serviço não respondeu a tempo (timeout).") from None

    if raw.lstrip().startswith("<"):
        raise SourceError("Resposta HTML em vez de JSON (página de proteção anti-bot).")

    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise SourceError("Resposta inválida: JSON malformado.") from None


def file_kind(name: str) -> str:
    """Extensão de um ficheiro: 'peca.STL' → 'stl'."""
    name = (name or "").strip().lower()
    return name.rsplit(".", 1)[-1] if "." in name else ""


class Source:
    """Interface que todos os adaptadores implementam."""

    key: str = ""                          # usado em URLs e no parâmetro `sources`
    label: str = ""                        # nome mostrado na interface
    homepage: str = ""
    notes: str = ""                        # como foi obtido o acesso (documentação da PAP)
    hosts: tuple[str, ...] = ()            # domínios que esta fonte sabe resolver
    supports_keyword_search: bool = True   # False = só resolução por ligação
    supports_download: bool = False        # True = `files()` devolve ligações reais

    def configured(self) -> bool:
        """True se a fonte puder ser usada com a configuração atual."""
        return True

    def status(self) -> dict:
        return {
            "key": self.key,
            "label": self.label,
            "homepage": self.homepage,
            "configured": self.configured(),
            "supports_keyword_search": self.supports_keyword_search,
            "needs_key": type(self).configured is not Source.configured,
            "can_resolve": type(self).resolve is not Source.resolve,
            "can_download": getattr(self, "supports_download", False),
            "notes": self.notes,
        }

    def search(self, query: str, limit: int) -> list[Model]:  # pragma: no cover - interface
        raise NotImplementedError

    def resolve(self, reference: str) -> dict:  # pragma: no cover - interface
        """Interpreta uma ligação/id de modelo e devolve metadados detalhados."""
        raise SourceError(f"A fonte '{self.label}' não suporta resolução por ligação.")

    def files(self, model_id: str) -> list[dict]:  # pragma: no cover - interface
        """Ligações de descarregamento reais dos ficheiros de um modelo.

        Cada item: ``{"name": str, "url": str, "kind": str, "size": int|None}``.
        """
        raise SourceError(
            f"A fonte '{self.label}' não permite descarregar ficheiros diretamente."
        )
