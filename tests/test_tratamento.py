"""Testes do tratamento declarativo (sem rede; dados sintéticos)."""
import json
from pathlib import Path

import pytest

from tratamento import ifdata
from tratamento.nucleo import (Coluna, calcular_participacao, dividir, juntar, para_numero, posicao_acumulada, somar,
                               soma_por_grupo)


def test_para_numero_aceita_virgula_e_nunca_vira_zero():
    assert para_numero("1.234,50") == 1234.5
    assert para_numero("12,5") == 12.5 and para_numero(3) == 3.0
    assert para_numero("") is None and para_numero(None) is None and para_numero("abc") is None


def test_divisao_por_zero_e_soma_de_vazios():
    assert dividir(1, 0) is None and dividir(None, 2) is None and dividir(1, 4) == 0.25
    assert somar([None, None]) is None and somar([None, 2, 3]) == 5


def test_soma_por_grupo_vazio_continua_vazio():
    r = soma_por_grupo([{"g": "a", "v": None}, {"g": "a", "v": None}, {"g": "b", "v": 2}, {"g": "b", "v": None}], ("g",), "v")
    assert {x["g"]: x["v"] for x in r} == {"a": None, "b": 2}


def test_juncao_recusa_chave_repetida():
    with pytest.raises(ValueError):
        juntar([{"k": 1}], [{"k": 1, "x": 1}, {"k": 1, "x": 2}], "k", ("x",))
    assert juntar([{"k": 1}, {"k": 2}], [{"k": 1, "x": 9}], "k", ("x",)) == [{"k": 1, "x": 9}, {"k": 2, "x": None}]


def test_participacao_posicao_e_acumulada():
    L = [{"g": "t", "codigo": "a", "v": 60.0}, {"g": "t", "codigo": "b", "v": 40.0}, {"g": "t", "codigo": "c", "v": None},
         {"g": "t", "codigo": "d", "v": -5.0}]
    calcular_participacao(L, "v", ("g",), "p")
    posicao_acumulada(L, "v", "p", ("g",), "pos", "ac")
    d = {r["codigo"]: r for r in L}
    assert d["a"]["p"] == 60 and d["b"]["pos"] == 2 and d["b"]["ac"] == 100
    assert d["c"]["p"] is None and d["d"]["p"] is None and d["d"]["pos"] is None


# ---- IF.data sintético: 3 instituições + 1 conglomerado cuja líder (111) também aparece como individual

def _bruto(tmp_path: Path, pf_extra=0.0) -> Path:
    def v(cod, rel, conta, col, saldo, grupo=None):
        return {"TipoInstituicao": 2, "CodInst": cod, "AnoMes": "202412", "NumeroRelatorio": rel, "Conta": conta,
                "NomeColuna": col, "Grupo": grupo, "Saldo": saldo}
    r8, r11, r13 = [], [], []
    for cod, tg, ext, cartao, giro in (("111", 90.0, 10.0, 40.0, 50.0), ("222", 300.0, 0.0, 100.0, 200.0),
                                        ("C001", 100.0, 20.0, 50.0, 50.0)):
        r8 += [v(cod, "8", "24454", "Total Geral", tg), v(cod, "8", "23383", "Total Exterior", ext)]
        r11 += [v(cod, "11", "24452", "Total PF", cartao + 0 + pf_extra), v(cod, "11", "23243", "Total", cartao, "Cartão de Crédito")]
        r13 += [v(cod, "13", "24453", "Total PJ", giro), v(cod, "13", "23283", "Total", giro - ext, "Capital de Giro")]
    cad = [{"CodInst": "111", "Data": "202412", "NomeInstituicao": "BANCO LIDER", "CodConglomeradoFinanceiro": "C001", "CnpjInstituicaoLider": "111"},
           {"CodInst": "222", "Data": "202412", "NomeInstituicao": "BANCO B", "CodConglomeradoFinanceiro": None, "CnpjInstituicaoLider": None},
           {"CodInst": "333", "Data": "202412", "NomeInstituicao": "MEMBRO", "CodConglomeradoFinanceiro": "C001", "CnpjInstituicaoLider": "111"}]
    for pasta, dados in (("cadastro_202412", cad), ("valores_202412_t2_r8", r8), ("valores_202412_t2_r11", r11),
                         ("valores_202412_t2_r13", r13)):
        d = tmp_path / "json" / pasta
        d.mkdir(parents=True)
        (d / "dados.json").write_text(json.dumps({"value": dados}), encoding="utf-8")
    return tmp_path


def test_execucao_completa_e_controles(tmp_path):
    out = tmp_path / "out"
    controles = ifdata.executar(_bruto(tmp_path / "raw"), out, ["202412"])
    ok = {c["id"]: c["ok"] for c in controles}
    # Q3 reprova de propósito: os dados sintéticos têm só 2 das contas do mapa (o controle detecta contas ausentes)
    assert not ok.pop("Q3") and all(ok.values()), controles
    for nome in ("participacao_macroproduto.csv", "carteira_total.csv", "saldo_por_conta.csv", "LEIAME_tratamento_ifdata.md",
                 "linhagem_passos_ifdata.csv", "dicionario_variaveis_ifdata.csv", "execucao_ifdata.json"):
        assert (out / nome).exists()
    carteira = (out / "carteira_total.csv").read_text(encoding="utf-8-sig").splitlines()
    codigos = [l.split(";")[1] for l in carteira[1:]]
    assert "111" not in codigos and "C001" in codigos and "222" in codigos      # líder individual excluída (P08/P09)
    assert "BANCO LIDER" in "\n".join(carteira)                                  # conglomerado recebe o nome da líder (P07)
    ex = json.loads((out / "execucao_ifdata.json").read_text(encoding="utf-8"))
    assert len(ex["hash_definicao"]) == 64 and "mapa_macroproduto.csv" in ex["arquivos_brutos_sha256"]


def test_manter_duplicadas(tmp_path):
    ifdata.executar(_bruto(tmp_path / "raw"), tmp_path / "out", ["202412"], manter_duplicadas=True)
    carteira = (tmp_path / "out" / "carteira_total.csv").read_text(encoding="utf-8-sig")
    assert ";111;" in carteira


def test_controle_q4_detecta_divergencia(tmp_path):
    controles = ifdata.executar(_bruto(tmp_path / "raw", pf_extra=500.0), tmp_path / "out", ["202412"])
    assert not {c["id"]: c["ok"] for c in controles}["Q4"]


def test_coluna_declarada_inexistente_falha():
    cols = [Coluna("a", "x", "d", "texto", "-", "o", ("P99",))]
    with pytest.raises(ValueError):
        ifdata.D.validar_colunas(cols, {"a": [{"x": 1}]})
    with pytest.raises(ValueError):
        ifdata.D.validar_colunas([Coluna("a", "y", "d", "texto", "-", "o", ("P05",))], {"a": [{"x": 1}]})


def test_autoria_e_como_citar_nos_arquivos_gerados(tmp_path):
    out = tmp_path / "out"
    ifdata.executar(_bruto(tmp_path / "raw"), out, ["202412"])
    leiame = (out / "LEIAME_tratamento_ifdata.md").read_text(encoding="utf-8")
    assert "Edivaldo Leite" in leiame and "Como citar" in leiame
    ex = json.loads((out / "execucao_ifdata.json").read_text(encoding="utf-8"))
    assert ex["gerado_por"]["autor"] == "Edivaldo Leite" and ex["gerado_por"]["licenca"] == "Apache-2.0"
