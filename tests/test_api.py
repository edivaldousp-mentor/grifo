import io, json, zipfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.main import app, get_registro, get_store
from app.conectores import construir_registro
from app.core.storage import RawStore


def zip_bytes(nome="202601_exemplo.csv", conteudo="uf;modalidade;saldo\nSP;veiculos;10\nRJ;habitacional;20\n"):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(nome, conteudo.encode("utf-8"))
    return b.getvalue()


class FakeHttp:
    def __init__(self):
        self.anos = {2026: zip_bytes()}
        self.sgs = json.dumps([{"data": "01/01/2026", "valor": "15.00"}]).encode()
        self.baixados = 0

    def head(self, url):
        for ano, dados in self.anos.items():
            if url.endswith(f"scrdata_{ano}.zip"):
                return {"etag": f"e{len(dados)}", "last_modified": None, "content_length": str(len(dados))}
        return None

    def download(self, url, dest: Path):
        self.baixados += 1
        if "scrdata_" in url:
            ano = int(url.rsplit("_", 1)[1].split(".")[0])
            dest.write_bytes(self.anos[ano])
        else:
            dest.write_bytes(self.sgs)


@pytest.fixture
def cliente(tmp_path):
    http = FakeHttp()
    registro = construir_registro(http)
    store = RawStore(tmp_path)
    app.dependency_overrides[get_registro] = lambda: registro
    app.dependency_overrides[get_store] = lambda: store
    yield TestClient(app), http, tmp_path
    app.dependency_overrides.clear()


def test_catalogo(cliente):
    c, *_ = cliente
    assert {f["id"] for f in c.get("/fontes").json()} == {"scr_data", "if_data", "bcb_sgs"}
    assert c.get("/fontes/scr_data/conjuntos").json()[0]["parametros"] == ["ano"]
    assert c.get("/fontes/xxx/conjuntos").status_code == 404


def test_extracao_scr_e_idempotencia(cliente):
    c, http, tmp = cliente
    r = c.post("/fontes/scr_data/extracoes", json={"conjunto": "mensal_por_ano", "parametros": {"ano": 2026}}).json()
    assert r["alterado"] is True and r["arquivos"][0]["nome"] == "202601_exemplo.csv" and r["sha256"]
    assert r["meses"] == ["202601"] and r["referencia"] == "2026"
    assert (tmp / "scr_data" / "csv" / "2026" / "202601_exemplo.csv").exists()
    assert (tmp / "scr_data" / "zip" / "scrdata_2026.zip").exists()
    n = http.baixados
    r2 = c.post("/fontes/scr_data/extracoes", json={"conjunto": "mensal_por_ano", "parametros": {"ano": 2026}}).json()
    assert r2["alterado"] is False and http.baixados == n          # não rebaixou
    r3 = c.post("/fontes/scr_data/extracoes", json={"conjunto": "mensal_por_ano", "parametros": {"ano": 2026}, "forcar": True}).json()
    assert r3["alterado"] is True and http.baixados == n + 1


def test_ano_nao_publicado_e_parametro_invalido(cliente):
    c, *_ = cliente
    r = c.post("/fontes/scr_data/extracoes", json={"conjunto": "mensal_por_ano", "parametros": {"ano": 2030}}).json()
    assert r["alterado"] is False and "404" in r["mensagem"]
    assert c.post("/fontes/scr_data/extracoes", json={"conjunto": "mensal_por_ano", "parametros": {}}).status_code == 422
    assert c.post("/fontes/scr_data/extracoes", json={"conjunto": "nao_existe", "parametros": {}}).status_code == 422


def test_amostra_e_protecao_de_caminho(cliente):
    c, *_ = cliente
    c.post("/fontes/scr_data/extracoes", json={"conjunto": "mensal_por_ano", "parametros": {"ano": 2026}})
    a = c.get("/fontes/scr_data/bruto/2026/202601_exemplo.csv?limite=1").json()
    assert a["colunas"] == ["uf", "modalidade", "saldo"] and a["delimitador"] == ";" and len(a["linhas"]) == 1
    assert c.get("/fontes/scr_data/bruto/2026/..%2F..%2Fmanifest.json").status_code == 404
    assert "2026" in c.get("/fontes/scr_data/bruto").json()


def test_segundo_conector_prova_modularidade(cliente):
    c, _, tmp = cliente
    r = c.post("/fontes/bcb_sgs/extracoes", json={"conjunto": "serie", "parametros": {"codigo": 432}}).json()
    assert r["alterado"] is True and (tmp / "bcb_sgs" / "json" / "432" / "dados.json").exists()
    r2 = c.post("/fontes/bcb_sgs/extracoes", json={"conjunto": "serie", "parametros": {"codigo": 432}}).json()
    assert r2["alterado"] is False


# ---------- IF.data ----------
def _linhas_ifdata():
    cols = [("Carteira", "Carteira de crédito"), ("Inad", "Operações vencidas")]
    dados = {1: (600, 30), 2: (300, 6), 3: (100, 10)}
    return [{"CodInst": cod, "NomeColuna": c, "DescricaoColuna": d, "Saldo": v[i], "AnoMes": 202412}
            for cod, v in dados.items() for i, (c, d) in enumerate(cols)]


def test_ifdata_extracao_paginacao_e_validacao(cliente, monkeypatch):
    from app.conectores import if_data
    monkeypatch.setattr(if_data, "PAGINA", 4)               # força paginação (6 linhas -> 2 páginas)
    c, http, tmp = cliente
    linhas = _linhas_ifdata()
    paginas = []

    def download(url, dest):
        http.baixados += 1
        paginas.append(url)
        skip = int(url.split("$skip=")[1])
        dest.write_text(json.dumps({"value": linhas[skip:skip + 4]}))
    http.download = download
    corpo = {"conjunto": "valores", "parametros": {"AnoMes": "202412", "TipoInstituicao": 2, "Relatorio": "11"}}
    r = c.post("/fontes/if_data/extracoes", json=corpo).json()
    assert r["alterado"] is True and "6 linhas" in r["mensagem"] and len(paginas) == 2 and r["referencia"] == "202412"
    assert c.get("/fontes/if_data/bruto").json()["valores_202412_t2_r11"]["referencia"] == "202412"
    assert "IfDataValores" in r["url_origem"] and "%2711%27" in r["url_origem"]
    assert (tmp / "if_data" / "json" / "valores_202412_t2_r11" / "dados.json").exists()
    assert c.post("/fontes/if_data/extracoes", json=corpo).json()["alterado"] is False
    ruim = {"conjunto": "valores", "parametros": {"AnoMes": "202411", "TipoInstituicao": 2, "Relatorio": "11"}}
    assert c.post("/fontes/if_data/extracoes", json=ruim).status_code == 422


def test_trimestre_sem_dados_nao_grava(cliente):
    c, http, tmp = cliente
    http.download = lambda url, dest: dest.write_text(json.dumps({"value": []}))
    r = c.post("/fontes/if_data/extracoes", json={"conjunto": "valores", "parametros":
               {"AnoMes": "202612", "TipoInstituicao": 2, "Relatorio": "8"}}).json()
    assert r["arquivos"] == [] and r["alterado"] is False and not (tmp / "if_data" / "json").exists()


# ---------- catálogo e períodos (alimentam a tela) ----------
def test_catalogo_origens_bloqueadas_e_dados(cliente):
    c, *_ = cliente
    cat = {o["id"]: o for o in c.get("/catalogo").json()["origens"]}
    assert cat["bcb"]["ativo"] is True and cat["rfb"]["ativo"] is False and cat["rfb"]["fontes"] == []
    fontes = {f["id"]: f for f in cat["bcb"]["fontes"]}
    assert fontes["scr_data"]["granularidade_periodo"] == "ano" and fontes["scr_data"]["dados"][0]["conjunto"] == "mensal_por_ano"
    assert fontes["if_data"]["opcoes"][0]["nome"] == "TipoInstituicao" and fontes["if_data"]["opcoes"][0]["padrao"] == 2
    ids = [d["id"] for d in fontes["if_data"]["dados"]]
    assert "cadastro" in ids and "relatorio_8" in ids and "relatorio_11" in ids
    assert fontes["bcb_sgs"]["dados"][0]["campos"][0]["nome"] == "codigo"
    assert any(f["ativo"] is False for f in cat["bcb"]["fontes"])            # bases 'em breve' travadas


def test_periodos_disponibilidade(cliente):
    c, http, _ = cliente
    scr = c.get("/fontes/scr_data/periodos?ano=2026").json()
    assert scr == [{"id": "2026", "rotulo": "2026 (todos os meses do ano)", "disponivel": True}]
    assert c.get("/fontes/scr_data/periodos?ano=2011").json()[0]["disponivel"] is False

    def download(url, dest):
        publicado = "AnoMes=202503" in url or "AnoMes=202506" in url
        dest.write_text(json.dumps({"value": [{"CodInst": "1"}] if publicado else []}))
    http.download = download
    tri = {p["id"]: p["disponivel"] for p in c.get("/fontes/if_data/periodos?ano=2025").json()}
    assert tri == {"202503": True, "202506": True, "202509": False, "202512": False}
    assert c.get("/fontes/if_data/periodos?ano=2099").json()[0]["disponivel"] is False   # futuro: sem consulta
    assert c.get("/fontes/xxx/periodos?ano=2025").status_code == 404


def test_identidade_sobre_estaticos_e_manifesto(cliente):
    c, _, base = cliente
    sobre = c.get("/sobre")
    assert sobre.status_code == 200 and "Edivaldo Leite" in sobre.text and "Apache-2.0" in sobre.text
    assert c.get("/estatico/favicon.svg").status_code == 200
    assert c.get("/estatico/grifo-simbolo-ouro.svg").status_code == 200
    assert "Grifo" in c.get("/").text
    store = RawStore(base)
    store.salvar_manifesto("teste", {"a": 1})
    assert store.manifesto("teste")["gerado_por"]["autor"] == "Edivaldo Leite"
