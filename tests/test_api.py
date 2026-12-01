import importlib
import os

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def cliente(tmp_path, monkeypatch):
    monkeypatch.setenv("BALCAO_SQLITE", str(tmp_path / "teste.db"))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("PDV_PIN", raising=False)
    from app import db, main
    importlib.reload(db)
    importlib.reload(main)
    return TestClient(main.app)


def test_produtos_de_exemplo_e_busca(cliente):
    assert cliente.get("/api/saude").json()["banco"] == "sqlite"
    todos = cliente.get("/api/produtos").json()
    assert len(todos) == 10
    cafe = cliente.get("/api/produtos", params={"q": "café"}).json()
    assert [p["nome"] for p in cafe] == ["Café torrado 500 g"]
    assert cliente.get("/api/produtos/codigo/7891000100103").json()["preco"] == 1890
    assert cliente.get("/api/produtos/codigo/000").status_code == 404


def test_cadastro_edicao_e_codigo_repetido(cliente):
    r = cliente.post("/api/produtos", json={"codigo": "123", "nome": "Ovos (dúzia)", "preco": 1200, "estoque": 5})
    assert r.status_code == 201
    assert cliente.post("/api/produtos", json={"codigo": "123", "nome": "x", "preco": 1}).status_code == 409
    pid = r.json()["id"]
    assert cliente.put(f"/api/produtos/{pid}", json={"codigo": "123", "nome": "Ovos", "preco": 1300, "estoque": 5}).status_code == 200
    assert cliente.post("/api/produtos", json={"codigo": "9", "nome": "x", "preco": 0}).status_code == 422


def test_venda_baixa_estoque_e_cancelar_devolve(cliente):
    cafe = cliente.get("/api/produtos/codigo/7891000100103").json()
    r = cliente.post("/api/vendas", json={"itens": [{"produto_id": cafe["id"], "qtd": 2}], "pagamento": "dinheiro", "recebido": 5000})
    assert r.status_code == 201, r.text
    v = r.json()
    assert v["total"] == 3780 and v["troco"] == 1220 and v["troco_cedulas"] == [[1000, 1], [200, 1], [10, 2]]
    assert cliente.get("/api/produtos/codigo/7891000100103").json()["estoque"] == 38
    caixa = cliente.get("/api/caixa").json()
    assert caixa["vendas"] == 1 and caixa["por_pagamento"]["dinheiro"] == 3780 and caixa["mais_vendidos"][0]["qtd"] == 2
    assert cliente.post(f"/api/vendas/{v['id']}/cancelar").status_code == 200
    assert cliente.get("/api/produtos/codigo/7891000100103").json()["estoque"] == 40
    assert cliente.get("/api/caixa").json()["canceladas"] == 1
    assert cliente.post(f"/api/vendas/{v['id']}/cancelar").status_code == 422


def test_estoque_insuficiente_e_dinheiro_a_menos(cliente):
    manteiga = cliente.get("/api/produtos/codigo/7891025101604").json()
    r = cliente.post("/api/vendas", json={"itens": [{"produto_id": manteiga["id"], "qtd": 99}]})
    assert r.status_code == 422 and "Estoque insuficiente" in r.json()["detail"]
    r = cliente.post("/api/vendas", json={"itens": [{"produto_id": manteiga["id"], "qtd": 1}], "recebido": 100})
    assert r.status_code == 422 and "Faltam" in r.json()["detail"]


def test_pix_gera_copia_e_cola(cliente):
    pao = cliente.get("/api/produtos/codigo/7896036090247").json()
    v = cliente.post("/api/vendas", json={"itens": [{"produto_id": pao["id"], "qtd": 1}], "pagamento": "pix"}).json()
    assert v["pix"].startswith("000201") and "54048.99" in v["pix"] and v["pix_demo"] is True


def test_pin_do_caixa(cliente, monkeypatch):
    monkeypatch.setenv("PDV_PIN", "4321")
    assert cliente.get("/api/produtos").status_code == 401
    assert cliente.get("/api/produtos", headers={"X-PIN": "4321"}).status_code == 200
