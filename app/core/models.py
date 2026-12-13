"""Modelos de dados compartilhados por todos os conectores (contrato comum da API)."""
from __future__ import annotations
from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


class Campo(BaseModel):
    """Campo que a tela mostra para o usuário preencher/escolher (ex.: tipo de instituição, código da série)."""
    nome: str                                   # nome do parâmetro enviado à API
    rotulo: str
    tipo: str = "escolha"                       # 'escolha' (lista) ou 'inteiro'
    valores: list[Any] = Field(default_factory=list)
    padrao: Any = None


class DadoExtraivel(BaseModel):
    """Um 'macro dado' que o usuário pode marcar para extrair (um relatório, o arquivo completo, uma série...)."""
    id: str
    nome: str
    descricao: str = ""
    conjunto: str                               # conjunto do conector que executa a extração
    parametros_fixos: dict[str, Any] = Field(default_factory=dict)
    campos: list[Campo] = Field(default_factory=list)


class Periodo(BaseModel):
    id: str                                     # valor enviado ao parâmetro de período (ex.: '202603' ou '2026')
    rotulo: str
    disponivel: bool | None = None              # True/False; None = não foi possível verificar


class FonteInfo(BaseModel):
    id: str
    nome: str
    orgao: str
    url: str
    licenca: str
    periodicidade: str
    observacao: str = ""
    origem: str = "bcb"                         # agrupador da tela (bcb, rfb, ...)
    granularidade_periodo: str = "nenhum"       # 'ano' (1 arquivo/ano), 'trimestre' ou 'nenhum'
    parametro_periodo: str | None = None        # parâmetro que recebe o id do período
    ano_minimo: int | None = None
    opcoes: list[Campo] = Field(default_factory=list)   # opções da fonte inteira (ex.: tipo de instituição)


class Conjunto(BaseModel):
    """Um recurso extraível de uma fonte (ex.: 'mensal_por_ano') e os parâmetros que ele exige."""
    id: str
    descricao: str
    parametros: list[str]


class ArquivoBruto(BaseModel):
    nome: str
    bytes: int


class PedidoExtracao(BaseModel):
    conjunto: str
    parametros: dict[str, Any] = Field(default_factory=dict)
    forcar: bool = False


class ExtracaoBruta(BaseModel):
    """Registro de proveniência de uma extração bruta (camada 1)."""
    fonte_id: str
    conjunto: str
    parametros: dict[str, Any]
    referencia: str | None = None   # período pedido (AAAAMM ou ano)
    meses: list[str] = Field(default_factory=list)   # meses (AAAAMM) presentes no que foi salvo
    url_origem: str
    extraido_em: datetime
    sha256: str | None
    alterado: bool
    mensagem: str
    arquivos: list[ArquivoBruto]
