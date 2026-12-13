"""Registro de conectores. Para incluir uma fonte nova, importe a classe e adicione em construir_registro()."""
from ..core.conector import Conector
from ..core.http import Http
from .bcb_sgs import BcbSgs
from .if_data import IfData
from .scr_data import ScrData


def construir_registro(http: Http | None = None) -> dict[str, Conector]:
    conectores = [ScrData(http), IfData(http), BcbSgs(http)]
    return {c.info.id: c for c in conectores}
