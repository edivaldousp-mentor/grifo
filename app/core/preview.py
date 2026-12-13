"""Leitura de amostra de um CSV bruto (sem alterar o arquivo)."""
from __future__ import annotations
import csv
from pathlib import Path


def amostra_csv(path: Path, limite: int = 5) -> dict:
    for enc in ("utf-8-sig", "latin-1"):
        try:
            with open(path, encoding=enc, newline="") as f:
                inicio = f.read(4096)
                f.seek(0)
                try:
                    dialeto = csv.Sniffer().sniff(inicio, delimiters=";,\t|")
                except csv.Error:
                    dialeto = csv.excel
                leitor = csv.reader(f, dialeto)
                colunas = next(leitor, [])
                linhas = []
                for i, linha in enumerate(leitor):
                    if i >= limite:
                        break
                    linhas.append(linha)
                return {"encoding": enc, "delimitador": dialeto.delimiter,
                        "colunas": colunas, "linhas": linhas}
        except UnicodeDecodeError:
            continue
    raise ValueError("Não foi possível ler o arquivo com utf-8 nem latin-1")
