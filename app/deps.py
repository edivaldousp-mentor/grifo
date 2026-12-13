"""Dependências compartilhadas (registro de conectores e pasta de dados). Testes sobrescrevem estas funções."""
from __future__ import annotations
import os
from pathlib import Path
from .conectores import construir_registro
from .core.conector import Conector
from .core.storage import RawStore

_registro = construir_registro()
_store = RawStore(Path(os.getenv("API_DATA_DIR", str(Path.home() / "dados"))))


def get_registro() -> dict[str, Conector]:
    return _registro


def get_store() -> RawStore:
    return _store
