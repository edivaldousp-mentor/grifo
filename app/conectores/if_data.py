"""Conector do IF.data (Banco Central): dados por instituição financeira, trimestrais.

Serviço OData (Olinda): https://olinda.bcb.gov.br/olinda/servico/IFDATA/versao/v1/odata/
Recursos usados:
  - IfDataValores(AnoMes, TipoInstituicao, Relatorio): valores (saldos) por instituição e relatório
  - IfDataCadastro(AnoMes): cadastro (nomes e atributos das instituições)

Esta camada só guarda o JSON bruto, exatamente como a fonte entrega (paginado e concatenado).
Escolher relatório/coluna e calcular market share é tratamento: ver tratamento/market_share.py (fora da API).
"""
from __future__ import annotations
import json
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import quote
from ..core.conector import Conector
from ..core.http import Http, UrllibHttp
from datetime import date
from ..core.models import Campo, Conjunto, DadoExtraivel, ExtracaoBruta, FonteInfo, Periodo
from ..core.storage import RawStore, sha256_arquivo

BASE = "https://olinda.bcb.gov.br/olinda/servico/IFDATA/versao/v1/odata"
PAGINA = 10000
MAX_PAGINAS = 200            # trava de segurança contra loop infinito
TRIMESTRES = ("03", "06", "09", "12")


class IfData(Conector):
    pasta = "if_data"
    subpasta = "json"
    info = FonteInfo(
        id="if_data", nome="IF.data - Dados selecionados de instituições financeiras",
        orgao="Banco Central do Brasil", url="https://www3.bcb.gov.br/ifdata/",
        licenca="Open Data Commons Open Database License (ODbL)", periodicidade="trimestral",
        observacao="Saldos por instituição, trimestrais. Cada relatório é um conjunto de colunas diferente.",
        origem="bcb", granularidade_periodo="trimestre", parametro_periodo="AnoMes", ano_minimo=2000,
        opcoes=[Campo(nome="TipoInstituicao", rotulo="Tipo de instituição", tipo="escolha", valores=[1, 2, 3], padrao=2)])

    def __init__(self, http: Http | None = None):
        self.http = http or UrllibHttp()

    def conjuntos(self) -> list[Conjunto]:
        return [
            Conjunto(id="valores", parametros=["AnoMes", "TipoInstituicao", "Relatorio"],
                     descricao="Valores por instituição de um relatório do IF.data em uma data-base trimestral."),
            Conjunto(id="cadastro", parametros=["AnoMes"],
                     descricao="Cadastro das instituições (nomes) em uma data-base trimestral."),
        ]

    # Relatórios do IF.data. Os nomes de 8, 11 e 13 foram confirmados nos dados reais; os demais seguem a
    # documentação do python-bcb e ainda não foram testados. Rótulos em português simples para a tela.
    RELATORIOS = [
        ("1", "Resumo", False), ("7", "Carteira por indexador", False),
        ("8", "Carteira por nível de risco", True), ("9", "Carteira por região", False),
        ("10", "Clientes e operações", False), ("11", "Carteira Pessoa Física – modalidade e prazo", True),
        ("12", "Carteira Pessoa Jurídica – setor (CNAE)", False), ("13", "Carteira Pessoa Jurídica – modalidade e prazo", True),
        ("14", "Carteira Pessoa Jurídica – porte", False), ("16", "Carteira por instrumento", False)]

    def dados(self) -> list[DadoExtraivel]:
        itens = [DadoExtraivel(id="cadastro", nome="Cadastro das instituições",
                               descricao="Nomes, segmento, UF e vínculo com conglomerados.", conjunto="cadastro")]
        for rel, nome, testado in self.RELATORIOS:
            itens.append(DadoExtraivel(
                id=f"relatorio_{rel}", nome=f"Relatório {rel} – {nome}", conjunto="valores",
                descricao="Testado com dados reais." if testado else "Ainda não testado com dados reais.",
                parametros_fixos={"Relatorio": rel}))
        return itens

    def periodos(self, ano: int) -> list[Periodo]:
        saida = []
        for m, rot in (("03", "1º trimestre"), ("06", "2º trimestre"), ("09", "3º trimestre"), ("12", "4º trimestre")):
            anomes = f"{ano}{m}"
            rotulo = f"{m}/{ano} ({rot})"
            if ano < 2000 or date(ano, int(m), 1) > date.today():
                saida.append(Periodo(id=anomes, rotulo=rotulo, disponivel=False))
                continue
            try:
                with tempfile.TemporaryDirectory() as t:
                    arq = Path(t) / "sonda.json"
                    self.http.download(f"{BASE}/IfDataCadastro(AnoMes=@AnoMes)?@AnoMes={anomes}&$format=json&$top=1", arq)
                    ok = len(json.loads(arq.read_text(encoding="utf-8")).get("value", [])) > 0
            except Exception:
                ok = None
            saida.append(Periodo(id=anomes, rotulo=rotulo, disponivel=ok))
        return saida

    # --- validação e URLs ---
    @staticmethod
    def _anomes(parametros: dict) -> str:
        am = str(parametros.get("AnoMes", "")).strip()
        if not re.fullmatch(r"\d{4}(03|06|09|12)", am):
            raise ValueError("'AnoMes' deve ser AAAAMM de fim de trimestre (03, 06, 09 ou 12). Ex.: 202412")
        return am

    def _url_base(self, conjunto: str, parametros: dict) -> tuple[str, str, dict]:
        """Retorna (url sem paginação, chave de armazenamento, parâmetros normalizados)."""
        if conjunto == "valores":
            am = self._anomes(parametros)
            try:
                tipo = int(parametros["TipoInstituicao"])
            except (KeyError, TypeError, ValueError):
                raise ValueError("'TipoInstituicao' é obrigatório e deve ser inteiro (1, 2 ou 3)")
            if tipo not in (1, 2, 3):
                raise ValueError("'TipoInstituicao' deve ser 1, 2 ou 3")
            rel = str(parametros.get("Relatorio", "")).strip()
            if not re.fullmatch(r"\d{1,3}", rel):
                raise ValueError("'Relatorio' é obrigatório e deve ser numérico (ex.: '11')")
            url = (f"{BASE}/IfDataValores(AnoMes=@AnoMes,TipoInstituicao=@TipoInstituicao,Relatorio=@Relatorio)"
                   f"?@AnoMes={am}&@TipoInstituicao={tipo}&@Relatorio={quote(chr(39) + rel + chr(39))}&$format=json")
            return url, f"valores_{am}_t{tipo}_r{rel}", {"AnoMes": am, "TipoInstituicao": tipo, "Relatorio": rel}
        if conjunto == "cadastro":
            am = self._anomes(parametros)
            url = f"{BASE}/IfDataCadastro(AnoMes=@AnoMes)?@AnoMes={am}&$format=json"
            return url, f"cadastro_{am}", {"AnoMes": am}
        raise ValueError(f"Conjunto desconhecido: {conjunto}")

    # --- extração ---
    def _baixar_paginado(self, url: str, destino: Path, tmp: Path) -> int:
        """Baixa todas as páginas ($top/$skip) e grava um único JSON {'value': [...]}. Retorna nº de linhas."""
        linhas: list = []
        for n in range(MAX_PAGINAS):
            pag = tmp / f"pag_{n}.json"
            self.http.download(f"{url}&$top={PAGINA}&$skip={n * PAGINA}", pag)
            valor = json.loads(pag.read_text(encoding="utf-8")).get("value", [])
            linhas.extend(valor)
            if len(valor) < PAGINA:
                break
        else:
            raise RuntimeError("Limite de páginas atingido; verifique a consulta.")
        destino.write_text(json.dumps({"value": linhas}, ensure_ascii=False), encoding="utf-8")
        return len(linhas)

    def extrair_bruto(self, conjunto: str, parametros: dict, store: RawStore,
                      forcar: bool = False) -> ExtracaoBruta:
        url, chave, norm = self._url_base(conjunto, parametros)
        base = store.pasta(self.pasta)
        manifesto = store.manifesto(self.pasta)
        anterior = manifesto.get(chave, {})
        with tempfile.TemporaryDirectory(dir=base) as t:
            tmp = Path(t)
            arq = tmp / "dados.json"
            n_linhas = self._baixar_paginado(url, arq, tmp)
            if n_linhas == 0:   # recorte ainda não publicado (ou parâmetros sem dados): nada é gravado
                return ExtracaoBruta(fonte_id=self.info.id, conjunto=conjunto, parametros=norm, referencia=norm["AnoMes"], url_origem=url, extraido_em=self._agora(), sha256=None, alterado=False, arquivos=[],
                                     mensagem="Sem dados para este recorte (trimestre ainda não publicado?). Nada foi salvo.")
            digest = sha256_arquivo(arq)
            pasta_chave = base / self.subpasta / chave
            alterado = forcar or anterior.get("sha256") != digest or not pasta_chave.exists()
            if alterado:
                pasta_chave.mkdir(parents=True, exist_ok=True)
                shutil.copy2(arq, pasta_chave / "dados.json")
        manifesto[chave] = {"referencia": norm["AnoMes"], "meses": [norm["AnoMes"]], "url": url, "sha256": digest, "files": ["dados.json"], "linhas": n_linhas,
                            "downloaded_at": self._agora().isoformat(timespec="seconds")}
        store.salvar_manifesto(self.pasta, manifesto)
        aviso = " ATENÇÃO: 0 linhas (confira TipoInstituicao/Relatorio)." if n_linhas == 0 else ""
        return ExtracaoBruta(fonte_id=self.info.id, conjunto=conjunto, parametros=norm, referencia=norm["AnoMes"], meses=[norm["AnoMes"]],
                             url_origem=url, extraido_em=self._agora(), sha256=digest, alterado=alterado,
                             mensagem=(f"{n_linhas} linhas salvas." if alterado
                                       else f"Conteúdo idêntico ao já salvo ({n_linhas} linhas).") + aviso,
                             arquivos=self._arquivos(store, chave))
