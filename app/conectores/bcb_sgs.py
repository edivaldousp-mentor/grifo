"""Conector das séries do SGS (Banco Central): JSON por código de série.

Exemplo de uso do contrato com outro formato de fonte (JSON em vez de ZIP/CSV).
Ex.: 432 (meta Selic), 433 (IPCA mensal), 20539 (saldo da carteira de crédito total).
"""
from __future__ import annotations
import shutil
import tempfile
from pathlib import Path
from ..core.conector import Conector
from ..core.http import Http, UrllibHttp
from ..core.models import Campo, Conjunto, DadoExtraivel, ExtracaoBruta, FonteInfo
from ..core.storage import RawStore, sha256_arquivo

URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados?formato=json"


class BcbSgs(Conector):
    pasta = "bcb_sgs"
    subpasta = "json"
    info = FonteInfo(
        id="bcb_sgs", nome="SGS - Sistema Gerenciador de Séries Temporais", orgao="Banco Central do Brasil",
        url="https://dadosabertos.bcb.gov.br", licenca="Dados abertos do BCB (confirmar termos de uso)",
        periodicidade="varia por série", origem="bcb", granularidade_periodo="nenhum")

    def __init__(self, http: Http | None = None):
        self.http = http or UrllibHttp()

    def conjuntos(self) -> list[Conjunto]:
        return [Conjunto(id="serie", parametros=["codigo"], descricao="Série completa pelo código do SGS.")]

    def dados(self) -> list[DadoExtraivel]:
        return [DadoExtraivel(id="serie", nome="Série temporal completa",
                              descricao="Histórico completo de uma série do SGS, pelo código (ex.: 432 = meta Selic).",
                              conjunto="serie", campos=[Campo(nome="codigo", rotulo="Código da série", tipo="inteiro")])]

    def extrair_bruto(self, conjunto: str, parametros: dict, store: RawStore,
                      forcar: bool = False) -> ExtracaoBruta:
        if conjunto != "serie":
            raise ValueError(f"Conjunto desconhecido: {conjunto}")
        try:
            codigo = int(parametros["codigo"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("Parâmetro 'codigo' é obrigatório e deve ser inteiro")
        url, chave = URL.format(codigo=codigo), str(codigo)
        base = store.pasta(self.pasta)
        manifesto = store.manifesto(self.pasta)
        anterior = manifesto.get(chave, {})
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            tmp_arq = Path(tmp) / "dados.json"
            self.http.download(url, tmp_arq)
            digest = sha256_arquivo(tmp_arq)
            pasta_serie = base / self.subpasta / chave
            alterado = forcar or anterior.get("sha256") != digest or not pasta_serie.exists()
            if alterado:
                pasta_serie.mkdir(parents=True, exist_ok=True)
                shutil.copy2(tmp_arq, pasta_serie / "dados.json")
        manifesto[chave] = {"url": url, "sha256": digest, "files": ["dados.json"],
                            "downloaded_at": self._agora().isoformat(timespec="seconds")}
        store.salvar_manifesto(self.pasta, manifesto)
        return ExtracaoBruta(fonte_id=self.info.id, conjunto=conjunto, parametros={"codigo": codigo},
                             url_origem=url, extraido_em=self._agora(), sha256=digest, alterado=alterado,
                             mensagem="Série salva." if alterado else "Conteúdo idêntico ao já salvo.",
                             arquivos=self._arquivos(store, chave))
