import pytest

from app.regras import (ErroDeRegra, calcular_venda, crc16, moeda, para_centavos, pix_copia_e_cola,
                        troco_em_cedulas)

ITENS = [{"nome": "Café 500g", "preco": 1890, "qtd": 2}, {"nome": "Pão de forma", "preco": 899, "qtd": 1}]


def test_para_centavos_formatos_brasileiros():
    assert para_centavos("12,50") == 1250
    assert para_centavos("1.234,56") == 123456
    assert para_centavos("R$ 3") == 300
    assert para_centavos("19.9") == 1990
    assert para_centavos(7) == 700
    for ruim in ["", "abc", "1,234", "1.2.3", True]:
        with pytest.raises(ErroDeRegra):
            para_centavos(ruim)


def test_moeda():
    assert moeda(123456) == "R$ 1.234,56"
    assert moeda(5) == "R$ 0,05"
    assert moeda(-250) == "-R$ 2,50"


def test_venda_em_dinheiro_com_troco():
    v = calcular_venda(ITENS, pagamento="dinheiro", recebido=5000)
    assert v["subtotal"] == 4679 and v["total"] == 4679 and v["troco"] == 321
    assert v["itens"][0]["total"] == 3780


def test_desconto_em_reais_e_porcentagem():
    assert calcular_venda(ITENS, desconto=679, pagamento="pix")["total"] == 4000
    assert calcular_venda(ITENS, desconto_pct=10, pagamento="debito")["desconto"] == 468  # 467,9 arredonda
    with pytest.raises(ErroDeRegra):
        calcular_venda(ITENS, desconto=100, desconto_pct=5)
    with pytest.raises(ErroDeRegra):
        calcular_venda(ITENS, desconto=99999)


def test_erros_comuns_do_caixa():
    with pytest.raises(ErroDeRegra, match="vazia"):
        calcular_venda([])
    with pytest.raises(ErroDeRegra, match="Faltam R\\$ 6,79"):
        calcular_venda(ITENS, recebido=4000)
    with pytest.raises(ErroDeRegra, match="Quantidade"):
        calcular_venda([{"nome": "x", "preco": 100, "qtd": 0}])
    with pytest.raises(ErroDeRegra, match="pagamento"):
        calcular_venda(ITENS, pagamento="cheque")


def test_cartao_e_pix_nao_tem_troco():
    v = calcular_venda(ITENS, pagamento="credito", recebido=999999)
    assert v["recebido"] == v["total"] and v["troco"] == 0


def test_troco_em_cedulas():
    assert troco_em_cedulas(321) == [(200, 1), (100, 1), (10, 2), (1, 1)]
    assert troco_em_cedulas(18750) == [(10000, 1), (5000, 1), (2000, 1), (1000, 1), (500, 1), (200, 1), (50, 1)]
    assert troco_em_cedulas(0) == []


def test_pix_reproduz_exemplo_oficial_do_banco_central():
    oficial = ("00020126580014br.gov.bcb.pix0136123e4567-e12b-12d1-a456-4266554400005204000053039865802BR"
               "5913Fulano de Tal6008BRASILIA62070503***63041D3D")
    assert crc16(oficial[:-4]) == "1D3D"
    assert pix_copia_e_cola("123e4567-e12b-12d1-a456-426655440000", "Fulano de Tal", "BRASILIA") == oficial


def test_pix_com_valor_e_acento():
    p = pix_copia_e_cola("loja@exemplo.com", "Mercadinho São João", "Caruaru", valor=4679, txid="VENDA42")
    assert "54054679" not in p and "540546.79" in p
    assert "Mercadinho Sao Joao" in p
    assert p[-4:] == crc16(p[:-4])
