"""Planos do BrayaFrete: preço, telas liberadas e limites. Ficam no código (versionados), não no banco."""
from __future__ import annotations

from dataclasses import dataclass

# Telas da tabela de frete e o módulo a que cada uma pertence.
MODULO_DA_ABA = {
    "parametros": "base", "tabela": "base", "cotacao": "base",
    "cte": "cte", "analise": "cte", "subcontratados": "consulta",
    "dre": "dre", "reforma": "reforma",
}
NOMES_MODULOS = {"base": "Tabela e cotação", "cte": "CT-e e análise", "consulta": "Consulta Simples",
                 "dre": "DRE e equilíbrio", "reforma": "Reforma tributária"}


@dataclass(frozen=True)
class Plano:
    codigo: str
    nome: str
    preco: float              # R$ por mês
    modulos: frozenset
    usuarios: int
    empresas: int
    ctes_mes: int | None      # None = sem limite


PLANOS = {p.codigo: p for p in (
    Plano("essencial", "Essencial", 149.90, frozenset({"base"}), usuarios=2, empresas=1, ctes_mes=0),
    Plano("profissional", "Profissional", 297.90, frozenset({"base", "cte", "consulta"}), usuarios=5, empresas=1, ctes_mes=500),
    Plano("completo", "Completo", 497.90, frozenset({"base", "cte", "consulta", "dre", "reforma"}), usuarios=10, empresas=3, ctes_mes=None),
)}
PLANO_PADRAO = "profissional"
DIAS_DE_TESTE = 7


def plano(codigo: str) -> Plano:
    return PLANOS.get(codigo) or PLANOS[PLANO_PADRAO]


def plano_minimo(modulo: str) -> Plano:
    """O plano mais barato que libera o módulo (para mostrar "disponível no plano X")."""
    return min((p for p in PLANOS.values() if modulo in p.modulos), key=lambda p: p.preco)
