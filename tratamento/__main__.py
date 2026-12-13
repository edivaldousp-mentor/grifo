"""Linha de comando: python -m tratamento ifdata --trimestres 202412 [--bruto PASTA] [--saida PASTA]"""
import argparse
import os
import sys
from pathlib import Path

from . import ifdata


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m tratamento", description="Tratamento declarativo de dados públicos.")
    p.add_argument("fonte", choices=["ifdata"])
    base = Path(os.environ.get("API_DATA_DIR", Path.home() / "dados"))
    p.add_argument("--trimestres", nargs="+", required=True, help="meses de referência AAAAMM, ex.: 202412")
    p.add_argument("--bruto", default=str(base / "if_data"), help="pasta com json/ gravada pela API de extração")
    p.add_argument("--saida", default=str(base / "tratado" / "ifdata"), help="pasta de saída")
    p.add_argument("--manter-duplicadas", action="store_true", help="não excluir individuais que lideram conglomerado")
    a = p.parse_args(argv)
    controles = ifdata.executar(Path(a.bruto), Path(a.saida), a.trimestres, a.manter_duplicadas)
    for c in controles:
        print(f"{c['id']} {'OK     ' if c['ok'] else 'FALHOU '} {c['descricao']} [{c['detalhe']}]")
    print(f"Saída em {a.saida}")
    return 0 if all(c["ok"] for c in controles) else 1


if __name__ == "__main__":
    sys.exit(main())
