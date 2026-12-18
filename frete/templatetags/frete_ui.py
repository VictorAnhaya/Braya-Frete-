"""Filtros da Tabela de Frete: reais, percentuais e valores de campo no formato brasileiro."""
import re

from django import template

from frete.motor import formato

register = template.Library()


@register.filter
def rs(valor, casas=0):
    return formato.reais(valor, int(casas))


@register.filter
def num(valor, casas=0):
    return formato.numero(valor, int(casas))


@register.filter
def pct(fracao, casas=2):
    return formato.porcento(fracao, int(casas))


@register.filter
def pct_sinal(fracao, casas=1):
    return formato.porcento(fracao, int(casas), sinal=True)


@register.filter
def pct_de(valor, casas=2):
    """Percentual já em pontos (12 → "12%")."""
    return formato.porcento(None if valor is None else float(valor) / 100, int(casas))


@register.filter
def campo(valor, casas_min=0):
    return formato.campo(valor, int(casas_min))


@register.filter
def item(dicionario, chave):
    return dicionario.get(chave) if isinstance(dicionario, dict) else None


@register.filter
def barra(fracao, teto=3):
    """Largura (0–100) da barrinha "vs. piso": +300% ou mais enche a barra."""
    if fracao is None:
        return 0
    return max(0, min(100, round(float(fracao) / float(teto) * 100)))


@register.filter
def doc(valor):
    """CNPJ ou CPF com máscara."""
    v = "".join(c for c in str(valor or "") if c.isalnum()).upper()
    if re.fullmatch(r"[0-9A-Z]{12}\d{2}", v) and sum(c.isdigit() for c in v) >= 8:  # CNPJ, também o alfanumérico
        return f"{v[:2]}.{v[2:5]}.{v[5:8]}/{v[8:12]}-{v[12:]}"
    if re.fullmatch(r"\d{11}", v):
        return f"{v[:3]}.{v[3:6]}.{v[6:9]}-{v[9:]}"
    return valor or ""


@register.filter
def razao(a, b):
    """a ÷ b − 1 (variação de a sobre b)."""
    try:
        return float(a) / float(b) - 1
    except (TypeError, ValueError, ZeroDivisionError):
        return None


@register.filter
def razao_total(parte, total):
    try:
        return float(parte) / float(total)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


@register.filter
def por_tonelada_tabela(grupo, analise):
    return analise.por_tonelada_tabela(grupo)
