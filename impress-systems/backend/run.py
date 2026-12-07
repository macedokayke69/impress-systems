"""Arranque do Impress Systems num único comando.

    cd backend
    python run.py

Se houver um ambiente virtual na pasta (`backend/.venv`) e o Flet não estiver
instalado no Python que estás a usar, o arranque é repetido com esse Python —
basta ter o ambiente criado uma vez.

A API HTTP (opcional) arranca com:
    uvicorn app.main:app --port 8000
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND))


def _venv_python() -> Path | None:
    """Python do ambiente virtual do projeto, se existir."""
    for name in (".venv", "venv"):
        candidate = BACKEND / name / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if candidate.exists():
            return candidate
    return None


def _in_venv() -> bool:
    return Path(sys.executable).resolve().parent.parent.name in (".venv", "venv")


def _reexec_in_venv() -> bool:
    """Reinicia o arranque com o Python do ambiente virtual (uma só tentativa)."""
    if _in_venv() or os.environ.get("IMPRESS_REEXEC") == "1":
        return False
    venv_python = _venv_python()
    if venv_python is None:
        return False

    print(f"O Flet não está instalado neste Python; a usar o ambiente virtual ({venv_python}).")
    environment = {**os.environ, "IMPRESS_REEXEC": "1"}
    return subprocess.call([str(venv_python), str(Path(__file__).resolve())], env=environment) == 0


def start() -> int:
    try:
        import flet as ft
        from app.ui.app import main
    except ModuleNotFoundError as error:
        if _reexec_in_venv():
            return 0
        print(f"Falta a dependência '{error.name}'.\n")
        print("Instala as dependências (num ambiente virtual):")
        print("  python -m venv .venv")
        print("  .venv/Scripts/activate        # Windows")
        print("  pip install -r requirements.txt")
        return 1

    ft.run(main)
    return 0


if __name__ == "__main__":
    raise SystemExit(start())
