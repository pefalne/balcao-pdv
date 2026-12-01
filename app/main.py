"""API do Balcão (FastAPI). Na Vercel roda como função em api/index.py; no computador: uvicorn app.main:app."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import db
from .regras import ErroDeRegra, calcular_venda, pix_copia_e_cola, troco_em_cedulas

FUSO = timezone(timedelta(hours=-3))  # horário de Brasília (sem horário de verão)
app = FastAPI(title="Balcão – PDV", version="1.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
_preparado = False


def banco():
    global _preparado
    if not _preparado:
        db.preparar()
        _preparado = True


def pin(x_pin: str | None = Header(default=None)):
    esperado = os.environ.get("PDV_PIN")
    if esperado and x_pin != esperado:
        raise HTTPException(401, "PIN do caixa incorreto.")


deps = [Depends(banco), Depends(pin)]


@app.exception_handler(ErroDeRegra)
def erro_de_regra(_, e: ErroDeRegra):
    return JSONResponse({"detail": str(e)}, status_code=422)


class Produto(BaseModel):
    codigo: str = Field(min_length=1, max_length=40)
    nome: str = Field(min_length=1, max_length=80)
    preco: int = Field(gt=0, description="centavos")
    estoque: int = Field(ge=0, default=0)


class ItemPedido(BaseModel):
    produto_id: int
    qtd: int = Field(gt=0, le=9999)


class NovaVenda(BaseModel):
    itens: list[ItemPedido] = Field(min_length=1)
    desconto: int = Field(ge=0, default=0, description="centavos")
    desconto_pct: float = Field(ge=0, le=100, default=0)
    pagamento: str = "dinheiro"
    recebido: int | None = Field(default=None, ge=0, description="centavos (só dinheiro)")


@app.get("/api/saude")
def saude():
    return {"ok": True, "banco": "postgres" if db.POSTGRES else "sqlite"}


@app.get("/api/produtos", dependencies=deps)
def listar_produtos(q: str = Query(default="", max_length=80)):
    with db.conexao() as con:
        termo = f"%{q.strip().lower()}%"
        return db.linhas(db.executar(con, "SELECT * FROM produtos WHERE ativo = TRUE AND (LOWER(nome) LIKE ? OR codigo LIKE ?) "
                                         "ORDER BY nome LIMIT 200", (termo, termo)))


@app.get("/api/produtos/codigo/{codigo}", dependencies=deps)
def produto_por_codigo(codigo: str):
    with db.conexao() as con:
        r = db.linhas(db.executar(con, "SELECT * FROM produtos WHERE codigo = ? AND ativo = TRUE", (codigo.strip(),)))
    if not r:
        raise HTTPException(404, f"Nenhum produto com o código {codigo}.")
    return r[0]


@app.post("/api/produtos", status_code=201, dependencies=deps)
def criar_produto(p: Produto):
    with db.conexao() as con:
        if db.linhas(db.executar(con, "SELECT id FROM produtos WHERE codigo = ?", (p.codigo.strip(),))):
            raise HTTPException(409, f"Já existe produto com o código {p.codigo}.")
        pid = db.inserir(con, "INSERT INTO produtos (codigo, nome, preco, estoque) VALUES (?, ?, ?, ?)",
                         (p.codigo.strip(), p.nome.strip(), p.preco, p.estoque))
    return {"id": pid, **p.model_dump()}


@app.put("/api/produtos/{pid}", dependencies=deps)
def editar_produto(pid: int, p: Produto):
    with db.conexao() as con:
        cur = db.executar(con, "UPDATE produtos SET codigo = ?, nome = ?, preco = ?, estoque = ? WHERE id = ? AND ativo = TRUE",
                          (p.codigo.strip(), p.nome.strip(), p.preco, p.estoque, pid))
        if cur.rowcount == 0:
            raise HTTPException(404, "Produto não encontrado.")
    return {"id": pid, **p.model_dump()}


@app.delete("/api/produtos/{pid}", dependencies=deps)
def desativar_produto(pid: int):
    with db.conexao() as con:
        if db.executar(con, "UPDATE produtos SET ativo = FALSE WHERE id = ?", (pid,)).rowcount == 0:
            raise HTTPException(404, "Produto não encontrado.")
    return {"ok": True}


@app.post("/api/vendas", status_code=201, dependencies=deps)
def registrar_venda(v: NovaVenda):
    with db.conexao() as con:
        itens = []
        for it in v.itens:
            r = db.linhas(db.executar(con, "SELECT * FROM produtos WHERE id = ? AND ativo = TRUE", (it.produto_id,)))
            if not r:
                raise HTTPException(404, f"Produto {it.produto_id} não encontrado.")
            p = r[0]
            if p["estoque"] < it.qtd:
                raise ErroDeRegra(f"Estoque insuficiente de {p['nome']}: tem {p['estoque']}.")
            itens.append({"produto_id": p["id"], "nome": p["nome"], "preco": p["preco"], "qtd": it.qtd})
        c = calcular_venda(itens, v.desconto, v.desconto_pct, v.pagamento, v.recebido)
        agora = datetime.now(FUSO)
        vid = db.inserir(con, "INSERT INTO vendas (criada_em, dia, subtotal, desconto, total, pagamento, recebido, troco) "
                              "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         (agora.isoformat(timespec="seconds"), agora.date().isoformat(), c["subtotal"], c["desconto"],
                          c["total"], c["pagamento"], c["recebido"], c["troco"]))
        for l in c["itens"]:
            db.executar(con, "INSERT INTO itens_venda (venda_id, produto_id, nome, preco, qtd, total) VALUES (?, ?, ?, ?, ?, ?)",
                        (vid, l["produto_id"], l["nome"], l["preco"], l["qtd"], l["total"]))
            # baixa o estoque só se ainda houver (evita estoque negativo com duas vendas ao mesmo tempo)
            if db.executar(con, "UPDATE produtos SET estoque = estoque - ? WHERE id = ? AND estoque >= ?",
                           (l["qtd"], l["produto_id"], l["qtd"])).rowcount == 0:
                raise ErroDeRegra(f"Estoque de {l['nome']} acabou durante a venda.")
    pix = None
    if c["pagamento"] == "pix":
        pix = pix_copia_e_cola(os.environ.get("PIX_CHAVE", "123e4567-e12b-12d1-a456-426655440000"),
                               os.environ.get("PIX_NOME", "Balcao Demo"), os.environ.get("PIX_CIDADE", "Caruaru"),
                               c["total"], f"VENDA{vid}")
    return {"id": vid, **c, "troco_cedulas": troco_em_cedulas(c["troco"]), "pix": pix,
            "pix_demo": c["pagamento"] == "pix" and not os.environ.get("PIX_CHAVE")}


@app.post("/api/vendas/{vid}/cancelar", dependencies=deps)
def cancelar_venda(vid: int):
    with db.conexao() as con:
        r = db.linhas(db.executar(con, "SELECT cancelada FROM vendas WHERE id = ?", (vid,)))
        if not r:
            raise HTTPException(404, "Venda não encontrada.")
        if r[0]["cancelada"]:
            raise ErroDeRegra("Esta venda já foi cancelada.")
        db.executar(con, "UPDATE vendas SET cancelada = TRUE WHERE id = ?", (vid,))
        for i in db.linhas(db.executar(con, "SELECT produto_id, qtd FROM itens_venda WHERE venda_id = ?", (vid,))):
            db.executar(con, "UPDATE produtos SET estoque = estoque + ? WHERE id = ?", (i["qtd"], i["produto_id"]))
    return {"ok": True}


@app.get("/api/caixa", dependencies=deps)
def fechamento(dia: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")):
    dia = dia or datetime.now(FUSO).date().isoformat()
    with db.conexao() as con:
        vendas = db.linhas(db.executar(con, "SELECT * FROM vendas WHERE dia = ? ORDER BY id DESC", (dia,)))
        validas = [v for v in vendas if not v["cancelada"]]
        top = db.linhas(db.executar(con, "SELECT i.nome, SUM(i.qtd) AS qtd, SUM(i.total) AS total FROM itens_venda i "
                                         "JOIN vendas v ON v.id = i.venda_id WHERE v.dia = ? AND v.cancelada = FALSE "
                                         "GROUP BY i.nome ORDER BY total DESC LIMIT 5", (dia,)))
    por_pagamento = {p: sum(v["total"] for v in validas if v["pagamento"] == p) for p in ("dinheiro", "pix", "credito", "debito")}
    total = sum(v["total"] for v in validas)
    return {"dia": dia, "vendas": len(validas), "canceladas": len(vendas) - len(validas), "total": total,
            "ticket_medio": total // len(validas) if validas else 0, "por_pagamento": por_pagamento,
            "descontos": sum(v["desconto"] for v in validas), "mais_vendidos": top, "ultimas": vendas[:20]}


# Tela. Na Vercel, index.html, app.js e style.css (na raiz) são servidos direto como arquivos estáticos;
# no computador, estas rotas fazem o mesmo papel.
RAIZ = Path(__file__).resolve().parent.parent
for _nome, _tipo in (("index.html", "text/html"), ("app.js", "text/javascript"), ("style.css", "text/css")):
    def _servir(nome=_nome, tipo=_tipo):
        return FileResponse(RAIZ / nome, media_type=tipo)
    app.add_api_route("/" if _nome == "index.html" else f"/{_nome}", _servir, include_in_schema=False)
