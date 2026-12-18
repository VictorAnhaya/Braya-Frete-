"""As 27 UFs e a alíquota de ICMS do transporte entre elas.

ICMS interestadual (Resolução do Senado nº 22/1989): 7% saindo do Sul e do Sudeste (menos o ES) para Norte,
Nordeste, Centro-Oeste e ES; 12% nos demais casos. Dentro do mesmo estado vale a alíquota interna, que o usuário
informa (12% de partida).
"""
from __future__ import annotations

UFS = {
    "AC": "Acre", "AL": "Alagoas", "AP": "Amapá", "AM": "Amazonas", "BA": "Bahia", "CE": "Ceará",
    "DF": "Distrito Federal", "ES": "Espírito Santo", "GO": "Goiás", "MA": "Maranhão", "MT": "Mato Grosso",
    "MS": "Mato Grosso do Sul", "MG": "Minas Gerais", "PA": "Pará", "PB": "Paraíba", "PR": "Paraná",
    "PE": "Pernambuco", "PI": "Piauí", "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte",
    "RS": "Rio Grande do Sul", "RO": "Rondônia", "RR": "Roraima", "SC": "Santa Catarina", "SP": "São Paulo",
    "SE": "Sergipe", "TO": "Tocantins",
}
SUL_SUDESTE_SEM_ES = {"PR", "RS", "SC", "MG", "RJ", "SP"}
ICMS_INTERNO_PADRAO = 12.0


def valida(sigla: str) -> str:
    sigla = (sigla or "").strip().upper()
    return sigla if sigla in UFS else ""


def icms_padrao(origem: str, destino: str, icms_interno: float = ICMS_INTERNO_PADRAO) -> float:
    if origem == destino:
        return icms_interno
    return 7.0 if origem in SUL_SUDESTE_SEM_ES and destino not in SUL_SUDESTE_SEM_ES else 12.0
