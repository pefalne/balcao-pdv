"""Banco: SQLite no computador; Postgres (Neon) em produção quando DATABASE_URL existir."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager

URL = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or ""
POSTGRES = URL.startswith(("postgres://", "postgresql://"))
CAMINHO_SQLITE = os.environ.get("BALCAO_SQLITE", "balcao.db")

ESQUEMA = [
    """CREATE TABLE IF NOT EXISTS produtos (
        id {pk}, codigo TEXT UNIQUE NOT NULL, nome TEXT NOT NULL, preco INTEGER NOT NULL CHECK (preco > 0),
        estoque INTEGER NOT NULL DEFAULT 0, ativo BOOLEAN NOT NULL DEFAULT TRUE)""",
    """CREATE TABLE IF NOT EXISTS vendas (
        id {pk}, criada_em TEXT NOT NULL, dia TEXT NOT NULL, subtotal INTEGER NOT NULL, desconto INTEGER NOT NULL,
        total INTEGER NOT NULL, pagamento TEXT NOT NULL, recebido INTEGER NOT NULL, troco INTEGER NOT NULL,
        cancelada BOOLEAN NOT NULL DEFAULT FALSE)""",
    """CREATE TABLE IF NOT EXISTS itens_venda (
        id {pk}, venda_id INTEGER NOT NULL REFERENCES vendas(id), produto_id INTEGER NOT NULL REFERENCES produtos(id),
        nome TEXT NOT NULL, preco INTEGER NOT NULL, qtd INTEGER NOT NULL, total INTEGER NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS idx_vendas_dia ON vendas(dia)",
]

DEMO = [
    ("7891000100103", "Café torrado 500 g", 1890, 40), ("7891000053508", "Açúcar cristal 1 kg", 549, 60),
    ("7896004000015", "Arroz branco 5 kg", 2790, 25), ("7896006716115", "Feijão carioca 1 kg", 849, 50),
    ("7891910000197", "Leite integral 1 L", 589, 80), ("7896036090247", "Pão de forma", 899, 20),
    ("7891025101604", "Manteiga 200 g", 1290, 15), ("7896045505800", "Refrigerante 2 L", 999, 30),
    ("7896102000048", "Biscoito recheado", 349, 70), ("2000000000015", "Banana prata (kg)", 699, 100),
]


def _sql(q: str) -> str:
    return q.replace("?", "%s") if POSTGRES else q


@contextmanager
def conexao():
    if POSTGRES:
        import psycopg
        from psycopg.rows import dict_row
        con = psycopg.connect(URL, row_factory=dict_row)
    else:
        con = sqlite3.connect(CAMINHO_SQLITE)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def executar(con, q: str, params: tuple = ()):
    return con.execute(_sql(q), params)


def linhas(cur) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]


def inserir(con, q: str, params: tuple) -> int:
    """INSERT que devolve o id nos dois bancos."""
    if POSTGRES:
        return executar(con, q + " RETURNING id", params).fetchone()["id"]
    return executar(con, q, params).lastrowid


def preparar(semear: bool = True) -> None:
    pk = "SERIAL PRIMARY KEY" if POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"
    with conexao() as con:
        for q in ESQUEMA:
            con.execute(q.format(pk=pk))
        if semear and os.environ.get("BALCAO_DEMO", "1") == "1":
            n = executar(con, "SELECT COUNT(*) AS n FROM produtos").fetchone()
            if (n["n"] if isinstance(n, dict) or hasattr(n, "keys") else n[0]) == 0:
                for d in DEMO:
                    executar(con, "INSERT INTO produtos (codigo, nome, preco, estoque) VALUES (?, ?, ?, ?)", d)
