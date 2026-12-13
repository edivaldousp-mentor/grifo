"""Chamada de amostra do IF.data: baixa o bruto e lista as colunas de cada relatório.

Rode na raiz do projeto, com o venv ativo:   python scripts/amostra_ifdata.py
Parâmetros opcionais:  python scripts/amostra_ifdata.py 202412 2 11 13 8
(AnoMes, TipoInstituicao, relatórios...). Os arquivos vão para ~/dados/if_data (ou API_DATA_DIR).
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.conectores.if_data import IfData            # noqa: E402
from app.core.storage import RawStore                # noqa: E402
from tratamento.market_share import carregar, listar_colunas  # noqa: E402

args = sys.argv[1:]
anomes = args[0] if args else "202412"
tipo = int(args[1]) if len(args) > 1 else 2
relatorios = args[2:] or ["11", "13", "8"]

store = RawStore(Path(os.getenv("API_DATA_DIR", str(Path.home() / "dados"))))
c = IfData()

r = c.extrair_bruto("cadastro", {"AnoMes": anomes}, store)
print("cadastro:", r.mensagem)
cad = carregar(c.caminho_arquivo(store, f"cadastro_{anomes}", "dados.json"))
if cad:
    print("  campos do cadastro:", sorted(cad[0].keys()))

for rel in relatorios:
    r = c.extrair_bruto("valores", {"AnoMes": anomes, "TipoInstituicao": tipo, "Relatorio": rel}, store)
    print(f"\nrelatório {rel}:", r.mensagem)
    if not r.arquivos:
        continue
    val = carregar(c.caminho_arquivo(store, f"valores_{anomes}_t{tipo}_r{rel}", "dados.json"))
    print("  campos:", sorted(val[0].keys()) if val else "-")
    for col in sorted(listar_colunas(val), key=lambda x: -x["soma"])[:25]:
        print(f'  {col["NomeColuna"]!s:38} n={col["n_instituicoes"]:<4} {col["DescricaoColuna"]}')
