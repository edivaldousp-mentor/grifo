"""Camada 1 (dado bruto): pasta local com manifesto de proveniência por fonte.

Layout:  <base>/<pasta_da_fonte>/<subpasta>/<chave>/<arquivos>   +   <base>/<pasta_da_fonte>/manifest.json
O dado bruto NUNCA é alterado: apenas guardado como veio da fonte, com hash e data.
"""
from __future__ import annotations
import identidade as ID
import hashlib
import json
from pathlib import Path


def sha256_arquivo(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for bloco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloco)
    return h.hexdigest()


class RawStore:
    def __init__(self, base: Path):
        self.base = Path(base)

    def pasta(self, nome: str) -> Path:
        d = self.base / nome
        d.mkdir(parents=True, exist_ok=True)
        return d

    def manifesto(self, nome: str) -> dict:
        p = self.base / nome / "manifest.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    def salvar_manifesto(self, nome: str, dados: dict) -> None:
        p = self.pasta(nome) / "manifest.json"
        dados = {**dados, "gerado_por": ID.GERADO_POR}
        p.write_text(json.dumps(dados, indent=2, ensure_ascii=False), encoding="utf-8")
