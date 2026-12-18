"""Números no formato brasileiro, para as telas e para o CSV."""
from __future__ import annotations


def _milhar(texto: str) -> str:
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def numero(valor, casas: int = 0) -> str:
    if valor is None:
        return "—"
    try:
        return _milhar(f"{float(valor):,.{casas}f}")
    except (TypeError, ValueError):
        return "—"


def reais(valor, casas: int = 0) -> str:
    if valor is None:
        return "—"
    negativo = round(float(valor), casas) < 0
    return ("-R$ " if negativo else "R$ ") + numero(abs(float(valor)), casas)


def porcento(fracao, casas: int = 2, sinal: bool = False) -> str:
    """0.2014 → "20,14%"; com sinal, 2.063 → "+206,3%"."""
    if fracao is None:
        return "—"
    valor = float(fracao) * 100
    texto = f"{valor:.{casas}f}".replace(".", ",")
    return ("+" if sinal and valor > 0 else "") + texto + "%"


def campo(valor, casas_min: int = 0) -> str:
    """Valor para dentro de um campo de digitação: sem milhar, vírgula decimal, sem zeros sobrando (3,2 → "3,20")."""
    if valor is None or valor == "":
        return ""
    numero_float = float(valor)
    if numero_float.is_integer() and not casas_min:
        return str(int(numero_float))
    texto = f"{numero_float:.4f}".rstrip("0")
    inteiro, _, decimais = texto.partition(".")
    decimais = decimais.ljust(casas_min, "0")
    return inteiro + ("," + decimais if decimais else "")
