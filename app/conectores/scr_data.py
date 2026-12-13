"""Conector do SCR.data (Banco Central do Brasil, versão 2): um ZIP por ano, com CSVs mensais.

Fonte:  https://dadosabertos.bcb.gov.br/dataset/scr_data
Arquivo: https://www.bcb.gov.br/pda/desig/scrdata_{ano}.zip
A pasta de destino usa o mesmo layout do script scrdata_download.py (csv/<ano>, zip/, manifest.json).
"""
from __future__ import annotations
import shutil
import tempfile
import zipfile
from pathlib import Path
from ..core.conector import Conector
from ..core.http import Http, UrllibHttp
from datetime import date
from ..core.models import Conjunto, DadoExtraivel, ExtracaoBruta, FonteInfo, Periodo
from ..core.storage import RawStore, sha256_arquivo

URL = "https://www.bcb.gov.br/pda/desig/scrdata_{ano}.zip"


class ScrData(Conector):
    pasta = "scr_data"
    subpasta = "csv"
    info = FonteInfo(
        id="scr_data", nome="SCR.data (versão 2)", orgao="Banco Central do Brasil",
        url="https://dadosabertos.bcb.gov.br/dataset/scr_data",
        licenca="Dados abertos do BCB (confirmar termos de uso)", periodicidade="mensal",
        observacao="Dados agregados do Sistema de Informações de Crédito; um ZIP por ano com um CSV por mês.",
        origem="bcb", granularidade_periodo="ano", parametro_periodo="ano", ano_minimo=2012)

    def __init__(self, http: Http | None = None):
        self.http = http or UrllibHttp()

    def conjuntos(self) -> list[Conjunto]:
        return [Conjunto(id="mensal_por_ano", parametros=["ano"],
                         descricao="CSVs mensais de um ano (ZIP completo do ano).")]

    def dados(self) -> list[DadoExtraivel]:
        return [DadoExtraivel(id="base_completa", nome="Base completa mensal",
                              descricao="Todas as colunas do SCR.data v2: um arquivo CSV por mês dentro do ano escolhido.",
                              conjunto="mensal_por_ano")]

    def periodos(self, ano: int) -> list[Periodo]:
        rotulo = f"{ano} (todos os meses do ano)"
        if ano < 2012 or ano > date.today().year:
            return [Periodo(id=str(ano), rotulo=rotulo, disponivel=False)]
        try:
            return [Periodo(id=str(ano), rotulo=rotulo, disponivel=self.http.head(URL.format(ano=ano)) is not None)]
        except Exception:
            return [Periodo(id=str(ano), rotulo=rotulo, disponivel=None)]

    def extrair_bruto(self, conjunto: str, parametros: dict, store: RawStore,
                      forcar: bool = False) -> ExtracaoBruta:
        if conjunto != "mensal_por_ano":
            raise ValueError(f"Conjunto desconhecido: {conjunto}")
        try:
            ano = int(parametros["ano"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("Parâmetro 'ano' é obrigatório e deve ser inteiro")
        url = URL.format(ano=ano)
        chave = str(ano)

        def resposta(alterado: bool, msg: str, sha: str | None) -> ExtracaoBruta:
            arqs = self._arquivos(store, chave)
            return ExtracaoBruta(fonte_id=self.info.id, conjunto=conjunto, parametros={"ano": ano},
                                 referencia=chave, meses=self._meses(arqs), url_origem=url,
                                 extraido_em=self._agora(), sha256=sha, alterado=alterado, mensagem=msg, arquivos=arqs)

        assinatura = self.http.head(url)
        if assinatura is None:
            return resposta(False, "Arquivo desse ano ainda não publicado (404).", None)

        base = store.pasta(self.pasta)
        manifesto = store.manifesto(self.pasta)
        anterior = manifesto.get(chave, {})
        pasta_ano = base / self.subpasta / chave
        if (anterior.get("signature") == assinatura and any(assinatura.values())
                and pasta_ano.exists() and not forcar):
            return resposta(False, "Sem mudança no servidor; nada a fazer.", anterior.get("sha256"))

        with tempfile.TemporaryDirectory(dir=base) as tmp:
            zip_tmp = Path(tmp) / f"scrdata_{ano}.zip"
            self.http.download(url, zip_tmp)
            if not zipfile.is_zipfile(zip_tmp):
                raise RuntimeError(f"{url} não retornou um ZIP válido")
            digest = sha256_arquivo(zip_tmp)
            if anterior.get("sha256") == digest and pasta_ano.exists() and not forcar:
                manifesto[chave] = {**anterior, "signature": assinatura,
                                    "checked_at": self._agora().isoformat(timespec="seconds")}
                store.salvar_manifesto(self.pasta, manifesto)
                return resposta(False, "Conteúdo idêntico ao já salvo.", digest)

            destino = Path(tmp) / "extract"
            raiz = destino.resolve()
            with zipfile.ZipFile(zip_tmp) as z:
                if z.testzip():
                    raise RuntimeError("ZIP corrompido")
                for m in z.infolist():
                    if raiz not in (destino / m.filename).resolve().parents:
                        raise RuntimeError(f"Caminho suspeito no ZIP: {m.filename}")
                z.extractall(destino)
            arquivos = sorted(p.relative_to(destino).as_posix() for p in destino.rglob("*") if p.is_file())
            if not arquivos:
                raise RuntimeError("ZIP sem arquivos")
            if pasta_ano.exists():
                shutil.rmtree(pasta_ano)
            pasta_ano.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(destino), str(pasta_ano))
            (base / "zip").mkdir(exist_ok=True)
            shutil.copy2(zip_tmp, base / "zip" / f"scrdata_{ano}.zip")

        manifesto[chave] = {"referencia": chave, "meses": self._meses([type("A", (), {"nome": a}) for a in arquivos]),
                            "url": url, "signature": assinatura, "sha256": digest, "files": arquivos,
                            "downloaded_at": self._agora().isoformat(timespec="seconds")}
        store.salvar_manifesto(self.pasta, manifesto)
        return resposta(True, f"{len(arquivos)} arquivo(s) salvo(s).", digest)
