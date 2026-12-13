"""Tratamento declarativo do IF.data: participação (market share) das instituições por macroproduto de crédito.

Entrada: JSON bruto gravado pela API de extração (camada 1) em <bruto>/json/<recorte>/dados.json.
Saída: três tabelas em CSV, mais LEIAME, linhagem dos passos, dicionário de variáveis e registro da execução.
Nada aqui acessa a rede.

Escolhas de método declaradas (campo "decisao" dos passos), para validação do autor:
  P08/P09  instituições individuais que lideram conglomerado presente nos mesmos dados (dupla contagem);
  P12      agrupamento das contas de modalidade em macroprodutos (arquivo mapa_macroproduto.csv);
  P19/P22  carteira doméstica = total geral menos operações no exterior.
"""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from .nucleo import (Coluna, Definicao, calcular_participacao, dividir, gravar_csv, gravar_documentacao, juntar,
                     para_numero, posicao_acumulada, sha256_arquivo, soma_por_grupo, somar)

VERSAO = "1.0"
MAPA = Path(__file__).with_name("mapa_macroproduto.csv")
TOL_REAIS = 1.0          # tolerância dos controles de soma (arredondamento do órgão)
D = Definicao("ifdata", VERSAO)


def _ler_json(caminho: Path) -> list[dict]:
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    return dados["value"] if isinstance(dados, dict) else dados


def _chave(tri, cod):
    return (tri, cod)


# ------------------------------------------------------------------ leitura e tipos (P01 a P05)

@D.passo("P01", "ler_json", "Lê o cadastro das instituições de cada trimestre.", "cadastro_AAAAMM/dados.json",
         "cadastro", justificativa="O saldo vem só com o código; o nome e o líder do conglomerado estão no cadastro.")
def p01(ctx):
    ctx["cadastro"] = []
    for t in ctx["trimestres"]:
        ctx["cadastro"] += _ler_json(ctx["bruto"] / "json" / f"cadastro_{t}" / "dados.json")
    return len(ctx["cadastro"]), len(ctx["cadastro"]), ""


def _ler_rel(ctx, num: str, chave: str):
    ctx[chave] = []
    for t in ctx["trimestres"]:
        ctx[chave] += _ler_json(ctx["bruto"] / "json" / f"valores_{t}_t2_r{num}" / "dados.json")
    return len(ctx[chave]), len(ctx[chave]), ""


@D.passo("P02", "ler_json", "Lê o relatório 8 (carteira por nível de risco; traz Total Geral e Total Exterior).",
         "valores_AAAAMM_t2_r8/dados.json", "r8")
def p02(ctx):
    return _ler_rel(ctx, "8", "r8")


@D.passo("P03", "ler_json", "Lê o relatório 11 (carteira de pessoa física por modalidade).",
         "valores_AAAAMM_t2_r11/dados.json", "r11")
def p03(ctx):
    return _ler_rel(ctx, "11", "r11")


@D.passo("P04", "ler_json", "Lê o relatório 13 (carteira de pessoa jurídica por modalidade).",
         "valores_AAAAMM_t2_r13/dados.json", "r13")
def p04(ctx):
    return _ler_rel(ctx, "13", "r13")


@D.passo("P05", "converter_tipos", "Junta os relatórios em uma tabela de saldos; códigos viram texto e Saldo vira número.",
         "r8, r11, r13", "valores", formula="saldo_rs = número(Saldo); vazio permanece vazio",
         justificativa="Código de instituição e de conta é identificador, não número (preserva zeros à esquerda). "
                       "Valor vazio nunca vira zero, para não inventar saldo.")
def p05(ctx):
    v, vazios = [], 0
    for rel, chave in (("8", "r8"), ("11", "r11"), ("13", "r13")):
        for r in ctx[chave]:
            s = para_numero(r.get("Saldo"))
            vazios += s is None
            v.append({"trimestre": str(r["AnoMes"]), "tipo_instituicao": str(r["TipoInstituicao"]),
                      "codigo": str(r["CodInst"]), "relatorio": str(r["NumeroRelatorio"]), "conta": str(r["Conta"]),
                      "grupo": r.get("Grupo") or "", "nome_coluna": r.get("NomeColuna") or "", "saldo_rs": s})
    ctx["valores"] = v
    ctx["chaves_repetidas"] = sum(c - 1 for c in Counter((r["trimestre"], r["tipo_instituicao"], r["codigo"],
                                  r["relatorio"], r["conta"], r["grupo"]) for r in v).values() if c > 1)
    n = sum(len(ctx[k]) for k in ("r8", "r11", "r13"))
    return n, len(v), f"{vazios} saldos vazios mantidos como vazio"


# ------------------------------------------------------------------ identificação das instituições (P06 a P09)

@D.passo("P06", "mapear_nomes", "Nome das instituições individuais, a partir do cadastro.", "cadastro", "nomes",
         formula="nome[(trimestre, CodInst)] = NomeInstituicao",
         justificativa="Mostra o nome do banco em lugar do código.")
def p06(ctx):
    ctx["nomes"] = {(str(r["Data"]), str(r["CodInst"])): r.get("NomeInstituicao") for r in ctx["cadastro"]
                    if r.get("NomeInstituicao")}
    return len(ctx["cadastro"]), len(ctx["nomes"]), ""


@D.passo("P07", "mapear_nomes", "Nome dos conglomerados financeiros (códigos 'C...' nos saldos), pelo nome da líder.",
         "cadastro, nomes", "nomes",
         formula="nome[(trimestre, 'C...')] = nome da instituição em CnpjInstituicaoLider; se faltar, o do primeiro membro",
         justificativa="No saldo o conglomerado aparece só por código; o cadastro não o nomeia.")
def p07(ctx):
    membros = defaultdict(list)
    for r in ctx["cadastro"]:
        if r.get("CodConglomeradoFinanceiro"):
            membros[(str(r["Data"]), r["CodConglomeradoFinanceiro"])].append(r)
    ctx["lider_do_conglomerado"] = {}
    novos = 0
    for (t, cong), ms in membros.items():
        lider = next((m["CnpjInstituicaoLider"] for m in ms if m.get("CnpjInstituicaoLider")), None)
        ctx["lider_do_conglomerado"][(t, cong)] = str(lider) if lider else None
        nome = ctx["nomes"].get((t, str(lider))) if lider else None
        nome = nome or ctx["nomes"].get((t, str(ms[0]["CodInst"])))
        if nome and (t, cong) not in ctx["nomes"]:
            ctx["nomes"][(t, cong)] = nome
            novos += 1
    return len(membros), novos, f"{novos} conglomerados nomeados"


@D.passo("P08", "marcar", "Marca instituições individuais que também lideram um conglomerado presente nos saldos.",
         "valores, lider_do_conglomerado", "duplicadas",
         formula="duplicada se: conglomerado C e sua líder L têm, ambos, Total Geral positivo no mesmo trimestre",
         justificativa="Contar a líder e o conglomerado somaria o mesmo saldo duas vezes.",
         decisao="Tratar como duplicada a individual que lidera conglomerado presente nos saldos (o piloto mantém o "
                 "conglomerado). Validar caso a caso.")
def p08(ctx):
    tot = {(r["trimestre"], r["codigo"]): r["saldo_rs"] for r in ctx["valores"]
           if r["relatorio"] == "8" and r["conta"] == ctx["conta_total_geral"]}
    dup = set()
    for (t, cong), lider in ctx["lider_do_conglomerado"].items():
        if lider and (tot.get((t, cong)) or 0) > 0 and (tot.get((t, lider)) or 0) > 0:
            dup.add((t, lider))
    ctx["duplicadas"] = dup
    nomes = sorted(str(ctx["nomes"].get(k, k[1])) for k in dup)
    return len(tot), len(dup), f"{len(dup)} instituições marcadas: {'; '.join(nomes)}"


@D.passo("P09", "excluir", "Exclui as instituições marcadas em P08 de todos os saldos (a menos que se peça mantê-las).",
         "valores, duplicadas", "valores", formula="remove linhas cuja (trimestre, codigo) está em duplicadas",
         justificativa="Evita dupla contagem; o conglomerado permanece.",
         decisao="Há opção para manter ambas (--manter-duplicadas).")
def p09(ctx):
    n = len(ctx["valores"])
    if not ctx["manter_duplicadas"]:
        ctx["valores"] = [r for r in ctx["valores"] if (r["trimestre"], r["codigo"]) not in ctx["duplicadas"]]
    return n, len(ctx["valores"]), "mantidas" if ctx["manter_duplicadas"] else ""


# ------------------------------------------------------------------ mapa de produtos (P10 a P14)

@D.passo("P10", "ler_csv", "Lê o mapa editável de contas e macroprodutos.", "mapa_macroproduto.csv", "mapa",
         justificativa="A classificação fica em arquivo CSV fora do código: visível e reversível; entra na documentação com seu hash.")
def p10(ctx):
    with open(ctx["mapa_caminho"], encoding="utf-8-sig", newline="") as f:
        ctx["mapa"] = list(csv.DictReader(f, delimiter=";"))
    ctx["conta_do_mapa"] = {(m["relatorio"], m["conta"]): m for m in ctx["mapa"]}
    return len(ctx["mapa"]), len(ctx["mapa"]), ""


@D.passo("P11", "filtrar", "Mantém só as contas do mapa (totais de modalidade, totais da carteira e exterior).",
         "valores, mapa", "contas_usadas", formula="(relatorio, conta) em mapa",
         justificativa="O relatório traz subtotais por prazo; apenas a conta 'Total' de cada modalidade entra, "
                       "para não somar duas vezes.")
def p11(ctx):
    ctx["contas_usadas"] = [dict(r) for r in ctx["valores"] if (r["relatorio"], r["conta"]) in ctx["conta_do_mapa"]]
    return len(ctx["valores"]), len(ctx["contas_usadas"]), ""


@D.passo("P12", "classificar", "Atribui a cada conta o papel (macroproduto, total ou exterior) e o macroproduto.",
         "contas_usadas, mapa", "contas_usadas", formula="macroproduto = mapa[(relatorio, conta)].macroproduto",
         justificativa="Agrupa 20 contas de modalidade em 12 macroprodutos comparáveis entre pessoa física e jurídica.",
         decisao="Mapa de macroprodutos: Imobiliário = habitação (PF) + habitacional (PJ); Agro = rural de PF e PJ; "
                 "Crédito pessoal = consignado + não consignado; Outros créditos = PF + PJ; não há veículos para PJ "
                 "neste relatório.")
def p12(ctx):
    for r in ctx["contas_usadas"]:
        m = ctx["conta_do_mapa"][(r["relatorio"], r["conta"])]
        r["papel"], r["macroproduto"] = m["papel"], m["macroproduto"]
    return len(ctx["contas_usadas"]), len(ctx["contas_usadas"]), ""


@D.passo("P13", "verificar", "Confere que cada conta do mapa existe em cada trimestre lido.", "contas_usadas, mapa",
         "contas_usadas", justificativa="Detecta mudança de código de conta entre trimestres (resultado no controle Q3).")
def p13(ctx):
    existentes = {(r["trimestre"], r["relatorio"], r["conta"]) for r in ctx["contas_usadas"]}
    ctx["contas_ausentes"] = sorted((t, m["relatorio"], m["conta"]) for t in ctx["trimestres"] for m in ctx["mapa"]
                                    if (t, m["relatorio"], m["conta"]) not in existentes)
    return len(ctx["mapa"]) * len(ctx["trimestres"]), len(ctx["contas_ausentes"]), f"{len(ctx['contas_ausentes'])} ausências"


@D.passo("P14", "soma_por_grupo", "Soma o saldo por instituição e macroproduto.", "contas_usadas", "saldo_macro",
         formula="saldo = soma(saldo_rs) por (trimestre, codigo, macroproduto); grupo só com vazios fica vazio",
         justificativa="Uma modalidade de PF e uma de PJ podem pertencer ao mesmo macroproduto.")
def p14(ctx):
    base = [r for r in ctx["contas_usadas"] if r["papel"] == "macroproduto"]
    ctx["saldo_macro"] = soma_por_grupo(base, ("trimestre", "codigo", "macroproduto"), "saldo_rs")
    return len(base), len(ctx["saldo_macro"]), ""


# ------------------------------------------------------------------ participação por produto (P15 e P16)

@D.passo("P15", "participacao", "Participação da instituição no macroproduto.", "saldo_macro", "saldo_macro",
         formula="participacao_pct = saldo da instituição ÷ soma dos saldos positivos do macroproduto no trimestre × 100",
         justificativa="Base doméstica: os macroprodutos não incluem operações no exterior.")
def p15(ctx):
    calcular_participacao(ctx["saldo_macro"], "saldo_rs", ("trimestre", "macroproduto"), "participacao_pct")
    return len(ctx["saldo_macro"]), len(ctx["saldo_macro"]), ""


@D.passo("P16", "posicao_acumulada", "Posição no ranking e participação acumulada dentro do macroproduto.",
         "saldo_macro", "saldo_macro", formula="posição 1 = maior participação; acumulada = soma das participações até a posição",
         justificativa="Mostra a concentração do mercado em cada produto.")
def p16(ctx):
    posicao_acumulada(ctx["saldo_macro"], "saldo_rs", "participacao_pct", ("trimestre", "macroproduto"))
    return len(ctx["saldo_macro"]), len(ctx["saldo_macro"]), ""


# ------------------------------------------------------------------ carteira total (P17 a P23)

def _pivot(ctx, papel: str) -> dict:
    return {(r["trimestre"], r["codigo"]): r["saldo_rs"] for r in ctx["contas_usadas"] if r["papel"] == papel}


@D.passo("P17", "transpor", "Monta a tabela de totais por instituição: total geral, pessoa física e pessoa jurídica.",
         "contas_usadas", "totais", formula="uma linha por (trimestre, codigo); colunas lidas das contas de papel total_*",
         justificativa="Base para a participação no mercado total.")
def p17(ctx):
    tg, pf, pj = _pivot(ctx, "total_geral"), _pivot(ctx, "total_pf"), _pivot(ctx, "total_pj")
    chaves = sorted(set(tg) | set(pf) | set(pj))
    ctx["totais"] = [{"trimestre": t, "codigo": c, "total_geral_rs": tg.get((t, c)), "total_pf_rs": pf.get((t, c)),
                      "total_pj_rs": pj.get((t, c))} for t, c in chaves]
    return len(ctx["contas_usadas"]), len(ctx["totais"]), ""


@D.passo("P18", "juntar", "Acrescenta o nome, o tipo e as operações no exterior de cada instituição.", "totais, nomes, contas_usadas",
         "totais", formula="exterior_rs = conta Total Exterior (relatório 8); tipo = conglomerado se o código começa com 'C'",
         justificativa="O Total Geral do IF.data inclui operações realizadas no exterior.")
def p18(ctx):
    ext = _pivot(ctx, "exterior")
    for r in ctx["totais"]:
        k = (r["trimestre"], r["codigo"])
        r["instituicao"] = ctx["nomes"].get(k)
        r["tipo"] = "conglomerado" if r["codigo"].startswith("C") else "individual"
        r["exterior_rs"] = ext.get(k)
    return len(ctx["totais"]), len(ctx["totais"]), ""


@D.passo("P19", "aritmetica", "Carteira doméstica = total geral menos operações no exterior.", "totais", "totais",
         formula="domestica_rs = total_geral_rs − exterior_rs (vazio se algum for vazio)",
         justificativa="Operações no exterior não competem no mercado doméstico.",
         decisao="Definir se a base padrão da participação é a total ou a doméstica (o piloto apresenta ambas).")
def p19(ctx):
    for r in ctx["totais"]:
        a, b = r["total_geral_rs"], r["exterior_rs"]
        r["domestica_rs"] = None if a is None or b is None else a - b
    return len(ctx["totais"]), len(ctx["totais"]), ""


@D.passo("P20", "soma_por_grupo", "Soma dos macroprodutos por instituição (usada para conferir o total).", "saldo_macro, totais",
         "totais", formula="soma_macroprodutos_rs = soma(saldo dos macroprodutos); vazio se não houver nenhum",
         justificativa="Controle Q5: macroprodutos + exterior devem fechar com o total geral.")
def p20(ctx):
    s = {(r["trimestre"], r["codigo"]): r["saldo_rs"] for r in
         soma_por_grupo(ctx["saldo_macro"], ("trimestre", "codigo"), "saldo_rs")}
    for r in ctx["totais"]:
        r["soma_macroprodutos_rs"] = s.get((r["trimestre"], r["codigo"]))
    return len(ctx["saldo_macro"]), len(ctx["totais"]), ""


@D.passo("P21", "participacao", "Participação no mercado total.", "totais", "totais",
         formula="participacao_total_pct = total_geral_rs ÷ soma dos totais positivos do trimestre × 100",
         justificativa="Inclui operações no exterior, como publicado pelo Banco Central.")
def p21(ctx):
    calcular_participacao(ctx["totais"], "total_geral_rs", ("trimestre",), "participacao_total_pct")
    return len(ctx["totais"]), len(ctx["totais"]), ""


@D.passo("P22", "participacao", "Participação no mercado doméstico.", "totais", "totais",
         formula="participacao_domestica_pct = domestica_rs ÷ soma das carteiras domésticas positivas do trimestre × 100",
         justificativa="Base de comparação entre instituições no mercado brasileiro.")
def p22(ctx):
    calcular_participacao(ctx["totais"], "domestica_rs", ("trimestre",), "participacao_domestica_pct")
    return len(ctx["totais"]), len(ctx["totais"]), ""


@D.passo("P23", "posicao_acumulada", "Posição e participação acumulada no mercado total.", "totais", "totais",
         formula="posição 1 = maior total_geral_rs; acumulada = soma das participações até a posição",
         justificativa="Concentração do sistema.")
def p23(ctx):
    posicao_acumulada(ctx["totais"], "total_geral_rs", "participacao_total_pct", ("trimestre",),
                      "posicao_total", "participacao_acum_total_pct")
    ctx["totais"].sort(key=lambda r: (r["trimestre"], r["posicao_total"] is None, r["posicao_total"] or 0, r["codigo"]))
    return len(ctx["totais"]), len(ctx["totais"]), ""


# ------------------------------------------------------------------ colunas declaradas

_P_ID = ("P05",)
COLUNAS = [
    # participacao_macroproduto
    Coluna("participacao_macroproduto", "trimestre", "Trimestre de referência (AAAAMM).", "texto", "AAAAMM", "AnoMes", ("P05",)),
    Coluna("participacao_macroproduto", "codigo", "Código da instituição ou do conglomerado, como no IF.data.", "texto", "-", "CodInst", ("P05",)),
    Coluna("participacao_macroproduto", "instituicao", "Nome da instituição ou da líder do conglomerado.", "texto", "-", "NomeInstituicao (cadastro)", ("P06", "P07")),
    Coluna("participacao_macroproduto", "tipo", "conglomerado (código 'C...') ou individual.", "texto", "-", "CodInst", ("P18",)),
    Coluna("participacao_macroproduto", "macroproduto", "Macroproduto de crédito.", "texto", "-", "mapa_macroproduto.csv", ("P10", "P12")),
    Coluna("participacao_macroproduto", "saldo_rs", "Saldo da carteira do macroproduto.", "reais", "R$", "Saldo", ("P05", "P11", "P14"),
           "soma dos saldos 'Total' das modalidades do macroproduto"),
    Coluna("participacao_macroproduto", "participacao_pct", "Participação no macroproduto.", "percentual", "%", "derivada", ("P15",),
           "saldo ÷ soma dos saldos positivos do macroproduto × 100"),
    Coluna("participacao_macroproduto", "posicao", "Posição no macroproduto (1 = maior).", "inteiro", "-", "derivada", ("P16",)),
    Coluna("participacao_macroproduto", "participacao_acum_pct", "Participação acumulada até a posição.", "percentual", "%", "derivada", ("P16",)),
    # carteira_total
    Coluna("carteira_total", "trimestre", "Trimestre de referência (AAAAMM).", "texto", "AAAAMM", "AnoMes", ("P05",)),
    Coluna("carteira_total", "codigo", "Código da instituição ou do conglomerado.", "texto", "-", "CodInst", ("P05",)),
    Coluna("carteira_total", "instituicao", "Nome da instituição ou da líder do conglomerado.", "texto", "-", "NomeInstituicao (cadastro)", ("P06", "P07", "P18")),
    Coluna("carteira_total", "tipo", "conglomerado ou individual.", "texto", "-", "CodInst", ("P18",)),
    Coluna("carteira_total", "total_geral_rs", "Carteira de crédito ativa total, incluindo exterior.", "reais", "R$", "Saldo (relatório 8, conta Total Geral)", ("P17",)),
    Coluna("carteira_total", "total_pf_rs", "Carteira total de pessoa física.", "reais", "R$", "Saldo (relatório 11, Total da Carteira de Pessoa Física)", ("P17",)),
    Coluna("carteira_total", "total_pj_rs", "Carteira total de pessoa jurídica.", "reais", "R$", "Saldo (relatório 13, Total da Carteira de Pessoa Jurídica)", ("P17",)),
    Coluna("carteira_total", "exterior_rs", "Operações realizadas no exterior.", "reais", "R$", "Saldo (relatório 8, Total Exterior)", ("P18",)),
    Coluna("carteira_total", "domestica_rs", "Carteira doméstica.", "reais", "R$", "derivada", ("P19",), "total_geral_rs − exterior_rs"),
    Coluna("carteira_total", "soma_macroprodutos_rs", "Soma dos saldos dos macroprodutos.", "reais", "R$", "derivada", ("P20",), "soma dos macroprodutos"),
    Coluna("carteira_total", "participacao_total_pct", "Participação no mercado total.", "percentual", "%", "derivada", ("P21",),
           "total_geral_rs ÷ soma dos totais positivos × 100"),
    Coluna("carteira_total", "participacao_domestica_pct", "Participação no mercado doméstico.", "percentual", "%", "derivada", ("P22",),
           "domestica_rs ÷ soma das domésticas positivas × 100"),
    Coluna("carteira_total", "posicao_total", "Posição no mercado total (1 = maior).", "inteiro", "-", "derivada", ("P23",)),
    Coluna("carteira_total", "participacao_acum_total_pct", "Participação acumulada no mercado total.", "percentual", "%", "derivada", ("P23",)),
    # saldo_por_conta
    Coluna("saldo_por_conta", "trimestre", "Trimestre de referência (AAAAMM).", "texto", "AAAAMM", "AnoMes", ("P05",)),
    Coluna("saldo_por_conta", "codigo", "Código da instituição ou do conglomerado.", "texto", "-", "CodInst", ("P05",)),
    Coluna("saldo_por_conta", "instituicao", "Nome da instituição ou da líder.", "texto", "-", "NomeInstituicao (cadastro)", ("P06", "P07")),
    Coluna("saldo_por_conta", "relatorio", "Número do relatório do IF.data.", "texto", "-", "NumeroRelatorio", ("P05",)),
    Coluna("saldo_por_conta", "conta", "Código da conta no IF.data.", "texto", "-", "Conta", ("P05",)),
    Coluna("saldo_por_conta", "grupo", "Grupo (modalidade) da conta.", "texto", "-", "Grupo", ("P05",)),
    Coluna("saldo_por_conta", "nome_coluna", "Nome da coluna no IF.data.", "texto", "-", "NomeColuna", ("P05",)),
    Coluna("saldo_por_conta", "papel", "Papel da conta no tratamento (macroproduto, total_geral, total_pf, total_pj, exterior).", "texto", "-", "mapa_macroproduto.csv", ("P12",)),
    Coluna("saldo_por_conta", "macroproduto", "Macroproduto, quando a conta é de modalidade.", "texto", "-", "mapa_macroproduto.csv", ("P12",)),
    Coluna("saldo_por_conta", "saldo_rs", "Saldo bruto da conta, convertido para número.", "reais", "R$", "Saldo", ("P05", "P11")),
]


# ------------------------------------------------------------------ controles de qualidade

def _controles(ctx, tot, macro) -> list[dict]:
    def c(id_, ok, desc, det):
        return {"id": id_, "ok": bool(ok), "descricao": desc, "detalhe": det}
    out = [c("Q1", ctx["chaves_repetidas"] == 0, "Cada saldo bruto aparece uma única vez (trimestre, tipo, instituição, relatório, conta e grupo).",
             f"{ctx['chaves_repetidas']} chaves repetidas")]
    rep = [k for k, n in Counter((r["trimestre"], r["codigo"]) for r in tot).items() if n > 1]
    out.append(c("Q2", not rep, "Uma única linha por instituição e trimestre na tabela de totais.", f"{len(rep)} repetidas"))
    out.append(c("Q3", not ctx["contas_ausentes"], "Todas as contas do mapa existem em todos os trimestres lidos.",
                 f"{len(ctx['contas_ausentes'])} ausências"))
    q4 = [r for r in tot if None not in (r["total_pf_rs"], r["total_pj_rs"], r["total_geral_rs"])
          and abs(r["total_pf_rs"] + r["total_pj_rs"] - r["total_geral_rs"]) > TOL_REAIS]
    n4 = sum(None not in (r["total_pf_rs"], r["total_pj_rs"], r["total_geral_rs"]) for r in tot)
    out.append(c("Q4", not q4, "Pessoa física + pessoa jurídica = total geral, em todas as instituições.",
                 f"{len(q4)} divergentes em {n4} conferidas (tolerância R$ {TOL_REAIS:.0f})"))
    q5 = [r for r in tot if None not in (r["soma_macroprodutos_rs"], r["exterior_rs"], r["total_geral_rs"])
          and abs(r["soma_macroprodutos_rs"] + r["exterior_rs"] - r["total_geral_rs"]) > TOL_REAIS]
    n5 = sum(None not in (r["soma_macroprodutos_rs"], r["exterior_rs"], r["total_geral_rs"]) for r in tot)
    det5 = f"{len(q5)} divergentes em {n5} conferidas (tolerância R$ {TOL_REAIS:.0f})"
    if q5:
        pior = max(q5, key=lambda r: abs(r["soma_macroprodutos_rs"] + r["exterior_rs"] - r["total_geral_rs"]))
        det5 += f"; maior diferença R$ {pior['soma_macroprodutos_rs'] + pior['exterior_rs'] - pior['total_geral_rs']:,.0f} em {pior['codigo']}"
    out.append(c("Q5", not q5, "Soma dos macroprodutos + operações no exterior = total geral, em todas as instituições.", det5))
    s6 = defaultdict(float)
    for r in macro:
        if r["participacao_pct"] is not None:
            s6[(r["trimestre"], r["macroproduto"])] += r["participacao_pct"]
    bad6 = [k for k, v in s6.items() if abs(v - 100) > 1e-6]
    out.append(c("Q6", s6 and not bad6, "As participações de cada macroproduto somam 100% em cada trimestre.",
                 f"{len(s6)} grupos conferidos, {len(bad6)} fora"))
    s7 = defaultdict(float)
    for r in tot:
        if r["participacao_total_pct"] is not None:
            s7[r["trimestre"]] += r["participacao_total_pct"]
    bad7 = [k for k, v in s7.items() if abs(v - 100) > 1e-6]
    out.append(c("Q7", s7 and not bad7, "As participações no mercado total somam 100% em cada trimestre.",
                 f"{len(s7)} trimestres conferidos, {len(bad7)} fora"))
    return out


# ------------------------------------------------------------------ execução

def executar(bruto: Path, saida: Path, trimestres: list[str], manter_duplicadas: bool = False,
             mapa_caminho: Path = MAPA) -> list[dict]:
    """Roda o tratamento e grava tabelas e documentação em `saida`. Devolve a lista de controles."""
    bruto, saida = Path(bruto).expanduser(), Path(saida).expanduser()
    saida.mkdir(parents=True, exist_ok=True)
    ctx = {"bruto": bruto, "trimestres": list(trimestres), "manter_duplicadas": manter_duplicadas,
           "mapa_caminho": Path(mapa_caminho), "conta_total_geral": "24454"}
    arquivos = {}
    for t in trimestres:
        for pasta in (f"cadastro_{t}", f"valores_{t}_t2_r8", f"valores_{t}_t2_r11", f"valores_{t}_t2_r13"):
            arquivos[f"{pasta}/dados.json"] = bruto / "json" / pasta / "dados.json"
    arquivos["mapa_macroproduto.csv"] = Path(mapa_caminho)
    D.executar(ctx)

    inst = {(r["trimestre"], r["codigo"]): ctx["nomes"].get((r["trimestre"], r["codigo"])) for r in ctx["contas_usadas"]}
    tot = ctx["totais"]
    tipo = lambda cod: "conglomerado" if cod.startswith("C") else "individual"
    macro = [dict(r, instituicao=inst.get((r["trimestre"], r["codigo"])), tipo=tipo(r["codigo"])) for r in ctx["saldo_macro"]]
    macro.sort(key=lambda r: (r["trimestre"], r["macroproduto"], r["posicao"] is None, r["posicao"] or 0, r["codigo"]))
    conta = [dict(r, instituicao=inst.get((r["trimestre"], r["codigo"]))) for r in ctx["contas_usadas"]]
    conta.sort(key=lambda r: (r["trimestre"], r["codigo"], r["relatorio"], r["conta"]))
    saidas = {"participacao_macroproduto": macro, "carteira_total": tot, "saldo_por_conta": conta}
    sel = {a: [c for c in COLUNAS if c.arquivo == a] for a in saidas}
    saidas = {a: [{c.nome: r.get(c.nome) for c in sel[a]} for r in linhas] for a, linhas in saidas.items()}
    D.validar_colunas(COLUNAS, saidas)

    gerados = {}
    for a, linhas in saidas.items():
        caminho = saida / f"{a}.csv"
        gravar_csv(caminho, linhas, sel[a])
        gerados[caminho.name] = sha256_arquivo(caminho)
    controles = _controles(ctx, tot, ctx["saldo_macro"])
    resumo = (f"Trimestres: {', '.join(trimestres)}. Linhas brutas lidas: {len(ctx['valores']) + 0} após exclusões; "
              f"participação por macroproduto: {len(macro)} linhas; instituições na carteira total: {len(tot)}.")
    gravar_documentacao(saida, D, COLUNAS, {k: sha256_arquivo(v) for k, v in arquivos.items()}, gerados, controles,
                        "Tratamento do IF.data: participação por macroproduto de crédito", resumo)
    ctx["_saidas"] = {a: len(l) for a, l in saidas.items()}
    return controles
