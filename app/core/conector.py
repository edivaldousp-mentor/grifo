"""Contrato que todo conector de fonte pública deve cumprir.

Para adicionar uma fonte nova: criar um arquivo em app/conectores/ com uma classe que herda de
Conector e registrá-la em app/conectores/__init__.py. Nada mais na API precisa mudar.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
import re
from .models import ArquivoBruto, Conjunto, DadoExtraivel, ExtracaoBruta, FonteInfo, Periodo
from .storage import RawStore


class Conector(ABC):
    info: FonteInfo
    pasta: str          # pasta da fonte dentro do armazenamento bruto
    subpasta: str       # subpasta dos arquivos (ex.: 'csv', 'json')

    @abstractmethod
    def conjuntos(self) -> list[Conjunto]: ...

    @abstractmethod
    def extrair_bruto(self, conjunto: str, parametros: dict, store: RawStore,
                      forcar: bool = False) -> ExtracaoBruta: ...

    # --- o que a tela precisa saber (catálogo) ---
    def dados(self) -> list[DadoExtraivel]:
        """Macro dados extraíveis desta fonte. Padrão: um por conjunto."""
        return [DadoExtraivel(id=c.id, nome=c.id, descricao=c.descricao, conjunto=c.id) for c in self.conjuntos()]

    def periodos(self, ano: int) -> list[Periodo]:
        """Períodos de um ano, com disponibilidade. Fontes sem período (granularidade 'nenhum') não precisam implementar."""
        return []

    # --- comportamento comum ---
    def listar_bruto(self, store: RawStore) -> dict:
        return store.manifesto(self.pasta)

    def caminho_arquivo(self, store: RawStore, chave: str, nome: str) -> Path:
        base = (store.base / self.pasta / self.subpasta / str(chave)).resolve()
        alvo = (base / nome).resolve()
        if base not in alvo.parents or not alvo.is_file():
            raise FileNotFoundError(nome)
        return alvo

    def _arquivos(self, store: RawStore, chave: str) -> list[ArquivoBruto]:
        d = store.base / self.pasta / self.subpasta / str(chave)
        if not d.exists():
            return []
        return [ArquivoBruto(nome=p.relative_to(d).as_posix(), bytes=p.stat().st_size)
                for p in sorted(d.rglob("*")) if p.is_file()]

    @staticmethod
    def _meses(arquivos) -> list[str]:
        """Meses (AAAAMM) citados nos nomes dos arquivos salvos (ex.: scrdata_202601.csv)."""
        achados = {m for a in arquivos for m in re.findall(r"(?<!\d)((?:19|20)\d{2}(?:0[1-9]|1[0-2]))(?!\d)", a.nome)}
        return sorted(achados)

    @staticmethod
    def _agora() -> datetime:
        return datetime.now().astimezone()
