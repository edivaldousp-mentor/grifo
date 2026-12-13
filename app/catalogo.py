"""Catálogo que alimenta a tela: origem -> base -> dados extraíveis -> períodos.

Para ativar uma nova origem ou base: crie o conector (app/conectores/) com `origem` e `dados()` preenchidos.
Itens listados abaixo como 'em breve' aparecem travados na tela, sem precisar de código novo na interface.
"""
from __future__ import annotations
from .core.conector import Conector

ORIGENS = [
    {"id": "bcb", "nome": "Banco Central do Brasil", "descricao": "Crédito, instituições financeiras e séries econômicas",
     "em_breve": ["Balancetes das instituições (COSIF)", "Taxas de juros por instituição", "Crédito rural (MDCR)",
                  "SCR por sub-região", "Desenrola Brasil"]},
    {"id": "rfb", "nome": "Receita Federal", "descricao": "Cadastro de empresas (CNPJ)", "em_breve": []},
    {"id": "agro", "nome": "Agropecuária", "descricao": "Dados do setor agro", "em_breve": []},
    {"id": "ibge", "nome": "IBGE", "descricao": "Estatísticas e cadastros", "em_breve": []},
]


def montar(registro: dict[str, Conector]) -> dict:
    origens = []
    for o in ORIGENS:
        fontes = []
        for c in registro.values():
            if c.info.origem != o["id"]:
                continue
            d = c.info.model_dump()
            fontes.append({"id": d["id"], "nome": d["nome"], "descricao": d["observacao"], "periodicidade": d["periodicidade"],
                           "granularidade_periodo": d["granularidade_periodo"], "parametro_periodo": d["parametro_periodo"],
                           "ano_minimo": d["ano_minimo"], "opcoes": d["opcoes"], "ativo": True, "subpasta": c.subpasta, "pasta": c.pasta, "url": d["url"],
                           "licenca": d["licenca"], "dados": [x.model_dump() for x in c.dados()]})
        fontes += [{"id": f"{o['id']}_breve_{i}", "nome": n, "ativo": False} for i, n in enumerate(o["em_breve"])]
        origens.append({"id": o["id"], "nome": o["nome"], "descricao": o["descricao"],
                        "ativo": any(f["ativo"] for f in fontes), "fontes": fontes})
    return {"origens": origens}
