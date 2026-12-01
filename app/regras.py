"""Regras do PDV, sem banco e sem web (testadas com pytest). Valores sempre em centavos (int)."""
from __future__ import annotations

import re
import unicodedata

PAGAMENTOS = ("dinheiro", "pix", "credito", "debito")


class ErroDeRegra(ValueError):
    """Erro que a tela mostra para quem está no caixa."""


def para_centavos(texto: str | int | float) -> int:
    """'12,50' | '1.234,56' | '12.5' | 12.5 -> centavos."""
    if isinstance(texto, bool):
        raise ErroDeRegra("Valor inválido.")
    if isinstance(texto, int):
        return texto * 100
    if isinstance(texto, float):
        c = round(texto * 100)
        if abs(texto * 100 - c) > 1e-6:
            raise ErroDeRegra("Use no máximo 2 casas decimais.")
        return c
    s = str(texto).strip().replace("R$", "").replace(" ", "")
    if "," in s:
        if not re.fullmatch(r"\d{1,3}(\.\d{3})*,\d{1,2}|\d+,\d{1,2}", s):
            raise ErroDeRegra(f"Valor inválido: {texto}")
        s = s.replace(".", "").replace(",", ".")
    elif not re.fullmatch(r"\d+(\.\d{1,2})?", s):
        raise ErroDeRegra(f"Valor inválido: {texto}")
    inteiro, _, dec = s.partition(".")
    return int(inteiro) * 100 + int((dec + "00")[:2])


def moeda(centavos: int) -> str:
    sinal = "-" if centavos < 0 else ""
    c = abs(centavos)
    reais = f"{c // 100:,}".replace(",", ".")
    return f"{sinal}R$ {reais},{c % 100:02d}"


def calcular_venda(itens: list[dict], desconto: int = 0, desconto_pct: float = 0,
                   pagamento: str = "dinheiro", recebido: int | None = None) -> dict:
    """itens: [{'preco': centavos, 'qtd': int, 'nome': str}] -> totais, troco e itens com total."""
    if not itens:
        raise ErroDeRegra("A venda está vazia.")
    if pagamento not in PAGAMENTOS:
        raise ErroDeRegra(f"Forma de pagamento inválida: {pagamento}.")
    linhas = []
    for i in itens:
        qtd = i.get("qtd")
        if not isinstance(qtd, int) or qtd <= 0:
            raise ErroDeRegra(f"Quantidade inválida em {i.get('nome', 'item')}.")
        linhas.append({**i, "total": i["preco"] * qtd})
    subtotal = sum(l["total"] for l in linhas)
    if desconto and desconto_pct:
        raise ErroDeRegra("Use desconto em reais ou em %, não os dois.")
    if not 0 <= desconto_pct <= 100:
        raise ErroDeRegra("O desconto em % vai de 0 a 100.")
    valor_desconto = desconto if desconto else round(subtotal * desconto_pct / 100)
    if valor_desconto < 0 or valor_desconto > subtotal:
        raise ErroDeRegra("O desconto não pode passar do valor da venda.")
    total = subtotal - valor_desconto
    troco = 0
    if pagamento == "dinheiro":
        if recebido is None:
            recebido = total
        if recebido < total:
            raise ErroDeRegra(f"Faltam {moeda(total - recebido)} para fechar a venda.")
        troco = recebido - total
    else:
        recebido = total
    return {"itens": linhas, "subtotal": subtotal, "desconto": valor_desconto, "total": total,
            "pagamento": pagamento, "recebido": recebido, "troco": troco}


def troco_em_cedulas(troco: int) -> list[tuple[int, int]]:
    """Sugestão de troco com o menor número de cédulas/moedas brasileiras: [(valor, quantidade)]."""
    resto, saida = troco, []
    for v in (20000, 10000, 5000, 2000, 1000, 500, 200, 100, 50, 25, 10, 5):
        q, resto = divmod(resto, v)
        if q:
            saida.append((v, q))
    if resto:  # centavos que não fecham com moedas (ex.: 1 centavo) ficam como estão
        saida.append((resto, 1))
    return saida


# ---------- Pix copia e cola (BR Code estático, Manual do BR Code do Banco Central) ----------

def _campo(id_: str, valor: str) -> str:
    if len(valor) > 99:
        raise ErroDeRegra(f"Campo {id_} do Pix passou de 99 caracteres.")
    return f"{id_}{len(valor):02d}{valor}"


def crc16(texto: str) -> str:
    crc = 0xFFFF
    for ch in texto.encode("ascii"):
        crc ^= ch << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def _limpar(texto: str, maximo: int) -> str:
    sem = unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^\x20-\x7E]", "", sem).strip()[:maximo]


def pix_copia_e_cola(chave: str, nome: str, cidade: str, valor: int | None = None, txid: str = "***") -> str:
    if not chave:
        raise ErroDeRegra("Chave Pix não configurada.")
    if txid != "***" and not re.fullmatch(r"[A-Za-z0-9]{1,25}", txid):
        raise ErroDeRegra("O txid aceita só letras e números, até 25.")
    conta = _campo("00", "br.gov.bcb.pix") + _campo("01", chave.strip())
    p = _campo("00", "01") + _campo("26", conta) + _campo("52", "0000") + _campo("53", "986")
    if valor is not None:
        if valor <= 0:
            raise ErroDeRegra("O valor do Pix precisa ser maior que zero.")
        p += _campo("54", f"{valor // 100}.{valor % 100:02d}")
    p += _campo("58", "BR") + _campo("59", _limpar(nome, 25) or "LOJA") + _campo("60", _limpar(cidade, 15) or "BRASIL")
    p += _campo("62", _campo("05", txid)) + "6304"
    return p + crc16(p)
