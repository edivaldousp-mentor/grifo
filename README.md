# Grifo: extração e tratamento de dados públicos brasileiros (beta 1.0)

De Edivaldo Leite. Licença Apache-2.0 (ver `LICENSE` e `NOTICE`). Para citar, use `CITATION.cff` ou a tela /sobre.

## Como é

![Tela principal do Grifo: origem, base, dado e período](docs/imagens/tela-principal.png)

![Página Sobre do Grifo](docs/imagens/tela-sobre.png)

No celular:

<img src="docs/imagens/tela-celular.png" width="260" alt="Grifo em tela de celular">

## O que faz

Duas etapas independentes, que se comunicam só por arquivos:
1. **API de extração** (`app/`): baixa o dado público e o guarda como a fonte entrega, com mês de referência e hash.
2. **Tratamento declarativo** (`tratamento/`): lê os arquivos brutos e gera tabelas analíticas com documentação automática.

## Instalar (Windows, VS Code)
```
python -m venv C:\venvs\grifo        (só na primeira vez)
C:\venvs\grifo\Scripts\activate
pip install -r requirements.txt
```

## Etapa 1: extrair
```
python -m uvicorn app.main:app --reload
```
Abra http://127.0.0.1:8000/ (a página /sobre explica o projeto): Origem → Base → Dado → Período → Extrair. Documentação técnica em /docs.
Fontes: SCR.data, IF.data (valores e cadastro) e séries SGS, todas do Banco Central.
Pasta de dados: variável `API_DATA_DIR` (padrão `C:\Users\<você>\dados`). O IF.data fica em `if_data\json\<recorte>\dados.json`.

## Dados e licenças das fontes
O Grifo **não distribui dados**: o repositório contém só o código. O Portal de Dados Abertos do Banco Central indica a licença Open Database License (ODbL) para o SCR.data, o IFData e as séries do SGS (consulta em 13/12/2026). Quem publicar dados baixados ou derivados deve citar o Banco Central como fonte e verificar as condições da ODbL (atribuição e compartilhamento pela mesma licença). A licença Apache-2.0 deste repositório vale para o código e a documentação, não para os dados.

A página inicial carrega a fonte Fraunces do Google Fonts; sem internet, usa a Georgia.


## Etapa 2: tratar (IF.data)
Para cada trimestre, extraia na tela os relatórios 8, 11 e 13 (tipo de instituição 2) e o cadastro. Depois:
```
python -m tratamento ifdata --trimestres 202412
```
Várias datas: `--trimestres 202412 202503 202506`. Saída padrão: `dados\tratado\ifdata\`:
- `participacao_macroproduto.csv`, `carteira_total.csv`, `saldo_por_conta.csv` (CSV com `;` e vírgula decimal, abre no Excel);
- `LEIAME_tratamento_ifdata.md`, `linhagem_passos_ifdata.csv`, `dicionario_variaveis_ifdata.csv`, `execucao_ifdata.json`.
O programa imprime os controles Q1 a Q7 e retorna erro se algum falhar.
A classificação de contas em macroprodutos está em `tratamento/mapa_macroproduto.csv` (editável).
`--manter-duplicadas` mantém as instituições individuais que lideram conglomerado (padrão: exclui, para evitar dupla contagem).

## Testes
`python -m pytest` (sem rede). Pastas: `app/` (extração), `tratamento/` (tratamento), `tests/`, `docs/ARQUITETURA.md`.
