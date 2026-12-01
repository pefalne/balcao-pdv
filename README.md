# Balcão – PDV

[![CI](https://img.shields.io/github/actions/workflow/status/pefalne/balcao-pdv/ci.yml?branch=main&label=CI)](https://github.com/pefalne/balcao-pdv/actions/workflows/ci.yml) [![CodeQL](https://img.shields.io/github/actions/workflow/status/pefalne/balcao-pdv/codeql.yml?branch=main&label=CodeQL)](https://github.com/pefalne/balcao-pdv/actions/workflows/codeql.yml)

PDV (ponto de venda) simples para loja pequena, feito em **Python (FastAPI)**: leitor de código de barras, estoque, desconto, troco com sugestão de cédulas, Pix copia e cola e fechamento do caixa do dia.

![Tela de venda do Balcão](docs/venda.png)

## O que faz

- **Vender:** passe o leitor (ou digite o código/nome e Enter). O cupom mostra os itens, o subtotal, o desconto (em reais ou em %) e o total. Atalhos: `F2` busca, `F4` cobra, `Esc` limpa.
- **Pagamento:** dinheiro (calcula o troco e sugere as cédulas), Pix (gera o copia e cola com o valor, no padrão do Banco Central), débito ou crédito.
- **Estoque:** cada venda baixa o estoque; não deixa vender mais do que tem; cancelar a venda devolve.
- **Produtos:** cadastro, edição e remoção (as vendas antigas continuam no caixa).
- **Caixa do dia:** total vendido, número de vendas, ticket médio, total por forma de pagamento, descontos, mais vendidos e últimas vendas.
- **API documentada** em `/api/docs`.

## Rodar no computador

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload
```

Abra http://localhost:8000. Sem configurar nada, usa SQLite (`balcao.db`) e já vem com 10 produtos de exemplo.

## Publicar na Vercel

1. Importe o repositório na Vercel (Framework: **Other**). O `vercel.json` manda `/api/*` para a função Python em `api/index.py`; a tela (`index.html`, `app.js`, `style.css`) é servida direto.
2. Em **Storage**, crie um banco **Neon (Postgres)** e conecte ao projeto. A variável `DATABASE_URL` (ou `POSTGRES_URL`) é criada sozinha e o Balcão passa a usar o Postgres.
3. Variáveis opcionais:

| Variável | Para quê |
|---|---|
| `PDV_PIN` | Exige um PIN para usar o caixa (a tela pede uma vez) |
| `PIX_CHAVE`, `PIX_NOME`, `PIX_CIDADE` | Sua chave Pix real. Sem elas, o Pix sai como **demonstração** |
| `BALCAO_DEMO=0` | Não criar os produtos de exemplo |

## Como é por dentro

- `app/regras.py`: regras puras (totais, desconto, troco, cédulas, Pix com CRC16), sem banco nem web.
- `app/db.py`: o mesmo SQL roda no SQLite e no Postgres.
- `app/main.py`: API FastAPI. A baixa de estoque usa `UPDATE ... WHERE estoque >= qtd` para não ficar negativo com duas vendas ao mesmo tempo.
- Valores sempre em **centavos** (inteiros), sem erro de arredondamento.

## Testes

```
.venv/bin/python -m pytest -q
```

15 testes: regras (inclui o exemplo oficial do Pix do Banco Central) e a API inteira com banco temporário.

> Projeto de portfólio. Sem o `PDV_PIN`, qualquer pessoa com o link usa o caixa: para uso real, configure o PIN e um Pix seu.

## Licença

MIT
