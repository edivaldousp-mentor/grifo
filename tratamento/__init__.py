"""Camada 2 - TRATAMENTO. Fora da API.

A API (pasta app/) só extrai e guarda o dado puro. Tudo aqui lê os arquivos já baixados em ~/dados e produz
tabelas analíticas e a documentação delas. Nada em app/ importa este pacote, e este pacote não acessa a rede.
Uso: python -m tratamento ifdata --trimestres 202412
"""
