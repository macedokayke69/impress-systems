"""Configuração central do Impress Systems.

Lê variáveis de ambiente (e um ficheiro .env na raiz do projeto, se existir).
Nenhuma chave é obrigatória: sem chaves a aplicação funciona com os
repositórios de acesso público (Printables e MakerWorld).
"""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]


def _load_dotenv(path: Path) -> None:
    """Carrega um .env simples (CHAVE=valor) sem dependências externas."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(BASE_DIR / ".env")


class Settings:
    """Valores de configuração lidos uma única vez no arranque."""

    # Identificação enviada nos pedidos HTTP (boas práticas: dizer quem somos).
    user_agent: str = os.getenv(
        "IMPRESS_USER_AGENT",
        "ImpressSystems/0.1 (PAP 2026/2027 - AEPBS)",
    )
    request_timeout: float = float(os.getenv("IMPRESS_TIMEOUT", "12"))

    # Thingiverse - https://www.thingiverse.com/apps/create
    thingiverse_token: str = os.getenv("THINGIVERSE_TOKEN", "").strip()

    # MyMiniFactory - https://www.myminifactory.com/settings/developer/application
    myminifactory_token: str = os.getenv("MYMINIFACTORY_TOKEN", "").strip()

    # Cults3D - https://cults3d.com/en/api/keys
    cults3d_username: str = os.getenv("CULTS3D_USERNAME", "").strip()
    cults3d_key: str = os.getenv("CULTS3D_KEY", "").strip()

    # MakerWorld — a pesquisa pública funciona sem chave; esta chave (se
    # existir) segue como Bearer nos pedidos, para o caso de a Bambu autorizar
    # o acesso à API oficial de parceiros.
    makerworld_api_key: str = os.getenv("MAKERWORLD_API_KEY", "").strip()

    # Cache das pesquisas, em segundos (0 desliga). Evita repetir pedidos
    # iguais e poupa os limites dos serviços.
    cache_seconds: float = float(os.getenv("IMPRESS_CACHE_SECONDS", "300"))

    # Fonte ativa por omissão (lista separada por vírgulas; vazio = todas).
    default_sources: str = os.getenv("IMPRESS_SOURCES", "").strip()

    # Pasta dos ficheiros descarregados (vazio = ~/Downloads/Impress Systems).
    downloads_dir: str = os.getenv("IMPRESS_DOWNLOADS", "").strip()


settings = Settings()
