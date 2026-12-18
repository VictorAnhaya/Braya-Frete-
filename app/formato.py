"""Números e documentos no formato brasileiro, para as telas."""
from __future__ import annotations

import re


def numero_br(texto) -> float | None:
    """Aceita 1234.5, "1.234,50", "3,20", "R$ 45.000" e "12%". Devolve None quando não é número."""
    if texto is None or isinstance(texto, bool):
        return None
    if isinstance(texto, (int, float)):
        return float(texto)
    limpo = str(texto).strip().replace("R$", "").replace("%", "").replace(" ", "").replace("\xa0", "")
    if not limpo:
        return None
    if "," in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    elif limpo.count(".") > 1 or (limpo.count(".") == 1 and len(limpo.split(".")[1]) == 3):
        limpo = limpo.replace(".", "")  # 45.000 → 45000 (milhar); 3.20 continua decimal
    try:
        return float(limpo)
    except ValueError:
        return None


def _milhar(texto: str) -> str:
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def reais(valor, casas: int = 2) -> str:
    if valor is None:
        return "—"
    negativo = round(float(valor), casas) < 0
    return ("-R$ " if negativo else "R$ ") + _milhar(f"{abs(float(valor)):,.{casas}f}")


def porcento(valor, casas: int = 2) -> str:
    """Percentual já em pontos: 12 → "12%", 6.9375 → "6,94%"."""
    if valor is None:
        return "—"
    texto = f"{float(valor):.{casas}f}".rstrip("0").rstrip(".") if casas else f"{float(valor):.0f}"
    return texto.replace(".", ",") + "%"


def dinheiro(valor) -> str:
    """Valor em reais para dentro de um campo: 10000 → "10.000,00"."""
    return "" if valor is None or valor == "" else _milhar(f"{float(valor):,.2f}")


def campo(valor) -> str:
    """Valor para dentro de um campo: vírgula decimal, sem zeros sobrando (3.5 → "3,5")."""
    if valor is None or valor == "":
        return ""
    numero = float(valor)
    if numero.is_integer():
        return str(int(numero))
    return f"{numero:.4f}".rstrip("0").replace(".", ",")


def documento(valor) -> str:
    """CNPJ (também o alfanumérico) ou CPF com máscara."""
    v = re.sub(r"[^0-9A-Za-z]", "", str(valor or "")).upper()
    if re.fullmatch(r"[0-9A-Z]{12}\d{2}", v):
        return f"{v[:2]}.{v[2:5]}.{v[5:8]}/{v[8:12]}-{v[12:]}"
    if re.fullmatch(r"\d{11}", v):
        return f"{v[:3]}.{v[3:6]}.{v[6:9]}-{v[9:]}"
    return str(valor or "")
