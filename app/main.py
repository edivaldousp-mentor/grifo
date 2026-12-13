"""Grifo: extração de dados públicos brasileiros - camada de acesso (extração bruta + consulta ao que foi guardado)."""
from __future__ import annotations
from pathlib import Path
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import identidade as ID
from .core.conector import Conector
from .catalogo import montar as montar_catalogo
from .core.models import ExtracaoBruta, FonteInfo, Conjunto, PedidoExtracao, Periodo
from .core.preview import amostra_csv
from .core.storage import RawStore
from .deps import get_registro, get_store

app = FastAPI(
    title="Grifo: extração de dados públicos",
    version=ID.VERSAO,
    description="Baixa dados abertos do governo e organiza o que foi baixado. "
                f"Por {ID.AUTOR}. Licença {ID.LICENCA}. Sobre o projeto e como citar: [/sobre](/sobre). "
                "**Para usar de forma simples, abra a tela inicial em [/](/).** Esta API só extrai e guarda o dado puro; o tratamento é feito à parte. "
                "Esta página (/docs) é a documentação técnica, para quem quer integrar por código.")


app.mount("/estatico", StaticFiles(directory=Path(__file__).parent / "web" / "estatico"), name="estatico")


@app.get("/", include_in_schema=False)
def tela_inicial():
    return FileResponse(Path(__file__).parent / "web" / "index.html")


@app.get("/sobre", include_in_schema=False)
def sobre():
    return FileResponse(Path(__file__).parent / "web" / "sobre.html")


def _conector(fonte: str, registro: dict[str, Conector]) -> Conector:
    if fonte not in registro:
        raise HTTPException(404, f"Fonte desconhecida: {fonte}")
    return registro[fonte]


@app.get("/health", tags=["Sistema"], summary="Confere se a API está no ar e mostra onde os dados são salvos")
def health(store: RawStore = Depends(get_store)):
    return {"status": "ok", "pasta_dados": str(store.base)}


@app.get("/catalogo", tags=["Fontes"], summary="Catálogo completo: origens, bases, dados extraíveis e opções (alimenta a tela)")
def catalogo(registro=Depends(get_registro)):
    return montar_catalogo(registro)


@app.get("/fontes/{fonte}/periodos", tags=["Fontes"], response_model=list[Periodo],
         summary="Períodos de um ano e se estão disponíveis na fonte")
def periodos(fonte: str, ano: int = Query(..., ge=1990, le=2100), registro=Depends(get_registro)):
    return _conector(fonte, registro).periodos(ano)


@app.get("/fontes", tags=["Fontes"], summary="Lista as fontes de dados disponíveis", response_model=list[FonteInfo])
def fontes(registro=Depends(get_registro)):
    return [c.info for c in registro.values()]


@app.get("/fontes/{fonte}/conjuntos", tags=["Fontes"], summary="Mostra o que dá para baixar de uma fonte", response_model=list[Conjunto])
def conjuntos(fonte: str, registro=Depends(get_registro)):
    return _conector(fonte, registro).conjuntos()


@app.post("/fontes/{fonte}/extracoes", tags=["Download"], summary="Baixa e guarda os dados brutos de uma fonte", response_model=ExtracaoBruta)
def extrair(fonte: str, pedido: PedidoExtracao, registro=Depends(get_registro), store=Depends(get_store)):
    c = _conector(fonte, registro)
    try:
        return c.extrair_bruto(pedido.conjunto, pedido.parametros, store, pedido.forcar)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:
        raise HTTPException(502, f"Falha ao extrair da fonte: {e}")


@app.get("/fontes/{fonte}/bruto", tags=["Dados baixados"], summary="Lista o que já foi baixado de uma fonte")
def bruto(fonte: str, registro=Depends(get_registro), store=Depends(get_store)):
    return _conector(fonte, registro).listar_bruto(store)


@app.get("/fontes/{fonte}/bruto/{chave}/{nome:path}", tags=["Dados baixados"], summary="Mostra uma amostra de um arquivo baixado")
def amostra(fonte: str, chave: str, nome: str, limite: int = Query(5, ge=1, le=100),
            registro=Depends(get_registro), store=Depends(get_store)):
    c = _conector(fonte, registro)
    try:
        caminho = c.caminho_arquivo(store, chave, nome)
    except FileNotFoundError:
        raise HTTPException(404, "Arquivo não encontrado")
    if caminho.suffix.lower() == ".json":
        return {"arquivo": nome, "bytes": caminho.stat().st_size}
    return amostra_csv(caminho, limite)
