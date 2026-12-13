"""Núcleo do tratamento declarativo: operações reutilizáveis, registro de passos e geração da documentação.

Regras do núcleo (valem para qualquer fonte):
  - valor vazio ou inválido permanece vazio (None); nunca vira zero;
  - divisão por zero resulta em vazio;
  - soma por grupo: grupo apenas com vazios continua vazio;
  - junção recusa chave repetida na tabela da direita;
  - este módulo não acessa a rede.
"""
from __future__ import annotations
import identidade as ID

import csv
import hashlib
import inspect
import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable


# ---------------------------------------------------------------- operações reutilizáveis

def para_numero(x):
    """Converte texto ou número em float. Aceita vírgula decimal. Vazio ou inválido -> None (nunca zero)."""
    if x is None or isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).strip().replace(" ", "")
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def dividir(a, b):
    """a / b; vazio se algum for vazio ou se b for zero."""
    if a is None or b is None or b == 0:
        return None
    return a / b


def somar(valores):
    """Soma ignorando vazios; se só houver vazios, o resultado é vazio."""
    v = [x for x in valores if x is not None]
    return sum(v) if v else None


def soma_por_grupo(linhas: list[dict], chaves: tuple[str, ...], valor: str) -> list[dict]:
    grupos: dict[tuple, list] = defaultdict(list)
    for r in linhas:
        grupos[tuple(r[c] for c in chaves)].append(r[valor])
    return [dict(zip(chaves, k), **{valor: somar(v)}) for k, v in grupos.items()]


def juntar(esq: list[dict], dir_: list[dict], chave: str, campos: tuple[str, ...]) -> list[dict]:
    """Left join por chave única na direita; recusa chave repetida."""
    idx: dict = {}
    for r in dir_:
        k = r[chave]
        if k in idx:
            raise ValueError(f"Chave repetida na tabela da direita: {chave}={k!r}")
        idx[k] = r
    return [dict(l, **{c: idx.get(l[chave], {}).get(c) for c in campos}) for l in esq]


def calcular_participacao(linhas: list[dict], valor: str, grupo: tuple[str, ...] = (), pct: str = "participacao_pct") -> None:
    """Participação (%) = valor / soma dos valores positivos do grupo × 100. Valor vazio ou não positivo -> vazio."""
    soma: dict[tuple, float] = defaultdict(float)
    for r in linhas:
        if r[valor] is not None and r[valor] > 0:
            soma[tuple(r[c] for c in grupo)] += r[valor]
    for r in linhas:
        v = r[valor]
        p = dividir(v, soma[tuple(r[c] for c in grupo)]) if v is not None and v > 0 else None
        r[pct] = None if p is None else p * 100


def posicao_acumulada(linhas: list[dict], valor: str, pct: str, grupo: tuple[str, ...] = (),
                      pos: str = "posicao", acum: str = "participacao_acum_pct") -> None:
    """Posição (1 = maior) e participação acumulada dentro do grupo. Desempate pelo código. Altera in loco."""
    por_grupo: dict[tuple, list[dict]] = defaultdict(list)
    for r in linhas:
        por_grupo[tuple(r[c] for c in grupo)].append(r)
    for rs in por_grupo.values():
        rs.sort(key=lambda r: (r[pct] is None, -(r[pct] or 0.0), str(r.get("codigo", ""))))
        a = 0.0
        for i, r in enumerate(rs, 1):
            if r[pct] is None:
                r[pos], r[acum] = None, None
            else:
                a += r[pct]
                r[pos], r[acum] = i, a


def sha256_arquivo(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


# ---------------------------------------------------------------- registro declarativo de passos

@dataclass
class Passo:
    id: str
    operacao: str
    descricao: str
    entrada: str
    saida: str
    formula: str = ""
    justificativa: str = ""
    decisao: str = ""            # decisão de método que precisa de validação do autor
    fn: Callable = field(default=None, repr=False)
    linhas_in: int | None = None
    linhas_out: int | None = None
    obs: str = ""


@dataclass
class Coluna:
    arquivo: str
    nome: str
    descricao: str
    tipo: str                    # texto | inteiro | reais | percentual
    unidade: str
    origem: str                  # variável do dado bruto (ou "derivada")
    passos: tuple[str, ...]
    formula: str = ""


class Definicao:
    """Lista ordenada de passos. A mesma lista executa o cálculo e gera a documentação."""

    def __init__(self, fonte: str, versao: str):
        self.fonte, self.versao = fonte, versao
        self.passos: list[Passo] = []

    def passo(self, id: str, operacao: str, descricao: str, entrada: str, saida: str, formula: str = "",
              justificativa: str = "", decisao: str = ""):
        def deco(fn):
            if any(p.id == id for p in self.passos):
                raise ValueError(f"Passo duplicado: {id}")
            self.passos.append(Passo(id, operacao, descricao, entrada, saida, formula, justificativa, decisao, fn))
            return fn
        return deco

    def hash(self) -> str:
        """Hash da definição: metadados e código de cada passo."""
        h = hashlib.sha256()
        h.update(self.versao.encode())
        for p in self.passos:
            h.update(json.dumps([p.id, p.operacao, p.descricao, p.entrada, p.saida, p.formula, p.justificativa,
                                 p.decisao], ensure_ascii=False).encode())
            h.update(inspect.getsource(p.fn).encode())
        return h.hexdigest()

    def executar(self, ctx: dict) -> None:
        for p in self.passos:
            r = p.fn(ctx)
            p.linhas_in, p.linhas_out, p.obs = r if r else (None, None, "")

    def validar_colunas(self, colunas: list[Coluna], saidas: dict[str, list[dict]]) -> None:
        ids = {p.id for p in self.passos}
        for c in colunas:
            faltam = [p for p in c.passos if p not in ids]
            if faltam:
                raise ValueError(f"Coluna {c.arquivo}.{c.nome} cita passo inexistente: {faltam}")
            if c.arquivo not in saidas:
                raise ValueError(f"Arquivo declarado não foi produzido: {c.arquivo}")
            if saidas[c.arquivo] and c.nome not in saidas[c.arquivo][0]:
                raise ValueError(f"Coluna declarada não existe no arquivo: {c.arquivo}.{c.nome}")
        for arq, linhas in saidas.items():
            if linhas:
                sem_decl = set(linhas[0]) - {c.nome for c in colunas if c.arquivo == arq}
                if sem_decl:
                    raise ValueError(f"Colunas sem declaração em {arq}: {sorted(sem_decl)}")


# ---------------------------------------------------------------- escrita

def _fmt(v, tipo: str) -> str:
    if v is None:
        return ""
    if tipo == "reais":
        return f"{v:.2f}".replace(".", ",")
    if tipo == "percentual":
        return f"{v:.6f}".replace(".", ",")
    if tipo == "inteiro":
        return str(int(v))
    return str(v)


def gravar_csv(caminho: Path, linhas: list[dict], colunas: list[Coluna]) -> None:
    """CSV com ';', vírgula decimal e UTF-8 com BOM (abre direto no Excel)."""
    tipos = {c.nome: c.tipo for c in colunas}
    nomes = [c.nome for c in colunas]
    with open(caminho, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(nomes)
        for r in linhas:
            w.writerow([_fmt(r.get(n), tipos[n]) for n in nomes])


def gravar_documentacao(pasta: Path, d: Definicao, colunas: list[Coluna], brutos: dict[str, str],
                        gerados: dict[str, str], controles: list[dict], titulo: str, resumo: str) -> None:
    f = d.fonte
    with open(pasta / f"linhagem_passos_{f}.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["passo", "operacao", "descricao", "entrada", "saida", "formula", "justificativa",
                    "decisao_a_validar", "linhas_entrada", "linhas_saida", "observacao_da_execucao"])
        for p in d.passos:
            w.writerow([p.id, p.operacao, p.descricao, p.entrada, p.saida, p.formula, p.justificativa, p.decisao,
                        "" if p.linhas_in is None else p.linhas_in, "" if p.linhas_out is None else p.linhas_out, p.obs])
    with open(pasta / f"dicionario_variaveis_{f}.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["arquivo", "coluna", "descricao", "tipo", "unidade", "origem_no_dado_bruto", "formula", "passos"])
        for c in colunas:
            w.writerow([c.arquivo, c.nome, c.descricao, c.tipo, c.unidade, c.origem, c.formula, ",".join(c.passos)])
    L = [f"# {titulo}", "", resumo, "", f"Gerado pelo {ID.NOME} {ID.VERSAO}, de {ID.AUTOR} ({ID.LICENCA}). Como citar: {ID.COMO_CITAR}", "", f"Versão da definição: {d.versao}. Hash da definição: `{d.hash()[:16]}`.", "",
         "## Arquivos brutos lidos (SHA-256)", ""]
    L += [f"- `{n}`: `{h}`" for n, h in brutos.items()]
    L += ["", "## Decisões de método a validar pelo autor", ""]
    dec = [p for p in d.passos if p.decisao]
    L += [f"- **{p.id}**: {p.decisao}" for p in dec] or ["- nenhuma"]
    L += ["", "## Passo a passo", ""]
    for p in d.passos:
        io = "" if p.linhas_in is None else f" ({p.linhas_in} → {p.linhas_out} linhas)"
        L.append(f"- **{p.id}** [{p.operacao}] {p.descricao}{io}. Fórmula/regra: {p.formula or '-'}. "
                 f"Justificativa: {p.justificativa or '-'}." + (f" Observação: {p.obs}." if p.obs else ""))
    L += ["", "## Controles de qualidade", ""]
    L += [f"- **{c['id']}** {'APROVADO' if c['ok'] else 'REPROVADO'}: {c['descricao']} ({c['detalhe']})" for c in controles]
    L += ["", "## Arquivos gerados e suas colunas", ""]
    for arq in dict.fromkeys(c.arquivo for c in colunas):
        L.append(f"### {arq}")
        L += [f"- `{c.nome}` ({c.tipo}; {c.unidade}): {c.descricao} Origem: {c.origem}. Passos: {', '.join(c.passos)}."
              for c in colunas if c.arquivo == arq]
        L.append("")
    (pasta / f"LEIAME_tratamento_{f}.md").write_text("\n".join(L), encoding="utf-8")
    exec_ = {"fonte": f, "versao": d.versao, "executado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
             "hash_definicao": d.hash(), "arquivos_brutos_sha256": brutos, "arquivos_gerados_sha256": gerados,
             "controles": controles, "gerado_por": ID.GERADO_POR}
    (pasta / f"execucao_{f}.json").write_text(json.dumps(exec_, ensure_ascii=False, indent=2), encoding="utf-8")
