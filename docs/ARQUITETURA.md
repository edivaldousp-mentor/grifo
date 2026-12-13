# Arquitetura do Grifo (API consolidadora de dados públicos)

## Camadas
1. **Extração bruta (esta API).** Cada fonte tem um *conector*. O conector baixa o dado como a fonte
   publica, guarda sem alterar e registra a proveniência (URL, data, hash SHA-256, assinatura do servidor).
2. **Tratamento (`tratamento/`, fora da API).** Módulos versionados leem o dado bruto e aplicam o método:
   seleção de campos, harmonização, validação e indicadores. Mesma entrada + mesma versão = mesma saída.
3. **Consulta.** A API devolve o catálogo, a proveniência e amostras do bruto; no futuro, também o dado tratado.

Por que separar: reprodutibilidade (o bruto é a evidência), auditoria (todo número tratado volta ao arquivo
de origem), resiliência (se a fonte muda, só o tratamento muda) e defensabilidade (o método é o produto).
No bruto só se faz normalização técnica sem mudar significado (descompactar, ler encoding).

## Como incluir uma fonte nova
1. Criar `app/conectores/<fonte>.py` com uma classe que herda de `Conector` (`conjuntos()` e `extrair_bruto()`).
2. Registrá-la em `app/conectores/__init__.py`.
3. Escrever testes com `FakeHttp` (sem rede).

## Rotas
| Rota | Função |
|---|---|
| `GET /health` | estado e pasta de dados |
| `GET /fontes` | catálogo com órgão, licença e periodicidade |
| `GET /fontes/{fonte}/conjuntos` | recursos extraíveis e parâmetros |
| `POST /fontes/{fonte}/extracoes` | extrai o bruto (`conjunto`, `parametros`, `forcar`) |
| `GET /fontes/{fonte}/bruto` | o que já foi guardado (manifesto) |
| `GET /fontes/{fonte}/bruto/{chave}/{arquivo}` | amostra de um arquivo guardado |

Pasta de dados: variável `API_DATA_DIR` (padrão `~/dados`). A pasta do SCR.data (`scr_data/`) usa o mesmo
layout do script `scrdata_download.py`, então a base já baixada pode ser reaproveitada.
