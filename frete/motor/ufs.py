"""As 27 UFs: região, capital (coordenadas aproximadas) e área, para as estimativas de distância e de ICMS.

As distâncias "estimadas" saem da linha reta entre as capitais × FATOR_ESTRADA (as estradas não são retas),
arredondadas a 10 km. Servem de ponto de partida: a distância real da rota é informada na tabela ou no De-Para.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

FATOR_ESTRADA = 1.25
# Destinos sem ligação rodoviária contínua com o resto do país (trecho de balsa): sem estimativa, informe a distância.
SEM_ESTRADA = {"AM", "AP", "RR"}
LIGADOS_ENTRE_SI = {frozenset({"AM", "RR"})}  # Manaus–Boa Vista pela BR-174
REGIOES = ["Sul", "Sudeste", "Centro-Oeste", "Nordeste", "Norte"]
# ICMS interestadual do transporte (Resolução do Senado nº 22/1989): 7% saindo do Sul e do Sudeste (menos o ES)
# para Norte, Nordeste, Centro-Oeste e ES; 12% nos demais casos.
SUL_SUDESTE_SEM_ES = {"PR", "RS", "SC", "MG", "RJ", "SP"}


@dataclass(frozen=True)
class UF:
    sigla: str
    nome: str
    regiao: str
    capital: str
    lat: float
    lon: float
    area_km2: int


UFS: dict[str, UF] = {u.sigla: u for u in [
    UF("PR", "Paraná", "Sul", "Curitiba", -25.43, -49.27, 199_298),
    UF("RS", "Rio Grande do Sul", "Sul", "Porto Alegre", -30.03, -51.23, 281_707),
    UF("SC", "Santa Catarina", "Sul", "Florianópolis", -27.59, -48.55, 95_730),
    UF("ES", "Espírito Santo", "Sudeste", "Vitória", -20.32, -40.34, 46_074),
    UF("MG", "Minas Gerais", "Sudeste", "Belo Horizonte", -19.92, -43.94, 586_521),
    UF("RJ", "Rio de Janeiro", "Sudeste", "Rio de Janeiro", -22.91, -43.17, 43_750),
    UF("SP", "São Paulo", "Sudeste", "São Paulo", -23.55, -46.63, 248_219),
    UF("DF", "Distrito Federal", "Centro-Oeste", "Brasília", -15.79, -47.88, 5_760),
    UF("GO", "Goiás", "Centro-Oeste", "Goiânia", -16.68, -49.25, 340_203),
    UF("MS", "Mato Grosso do Sul", "Centro-Oeste", "Campo Grande", -20.47, -54.62, 357_146),
    UF("MT", "Mato Grosso", "Centro-Oeste", "Cuiabá", -15.60, -56.10, 903_207),
    UF("AL", "Alagoas", "Nordeste", "Maceió", -9.67, -35.74, 27_830),
    UF("BA", "Bahia", "Nordeste", "Salvador", -12.97, -38.50, 564_760),
    UF("CE", "Ceará", "Nordeste", "Fortaleza", -3.73, -38.53, 148_894),
    UF("MA", "Maranhão", "Nordeste", "São Luís", -2.53, -44.30, 329_642),
    UF("PB", "Paraíba", "Nordeste", "João Pessoa", -7.12, -34.86, 56_467),
    UF("PE", "Pernambuco", "Nordeste", "Recife", -8.05, -34.88, 98_067),
    UF("PI", "Piauí", "Nordeste", "Teresina", -5.09, -42.80, 251_756),
    UF("RN", "Rio Grande do Norte", "Nordeste", "Natal", -5.79, -35.21, 52_809),
    UF("SE", "Sergipe", "Nordeste", "Aracaju", -10.91, -37.07, 21_938),
    UF("AC", "Acre", "Norte", "Rio Branco", -9.97, -67.81, 164_124),
    UF("AM", "Amazonas", "Norte", "Manaus", -3.12, -60.02, 1_559_168),
    UF("AP", "Amapá", "Norte", "Macapá", 0.03, -51.07, 142_470),
    UF("PA", "Pará", "Norte", "Belém", -1.46, -48.50, 1_245_870),
    UF("RO", "Rondônia", "Norte", "Porto Velho", -8.76, -63.90, 237_765),
    UF("RR", "Roraima", "Norte", "Boa Vista", 2.82, -60.67, 223_644),
    UF("TO", "Tocantins", "Norte", "Palmas", -10.18, -48.33, 277_466),
]}
SIGLAS = list(UFS)


def valida(sigla: str) -> str:
    sigla = (sigla or "").strip().upper()
    return sigla if sigla in UFS else ""


def _linha_reta(a: UF, b: UF) -> float:
    raio = 6371.0
    fi1, fi2 = math.radians(a.lat), math.radians(b.lat)
    dfi, dlam = math.radians(b.lat - a.lat), math.radians(b.lon - a.lon)
    h = math.sin(dfi / 2) ** 2 + math.cos(fi1) * math.cos(fi2) * math.sin(dlam / 2) ** 2
    return 2 * raio * math.asin(math.sqrt(h))


def distancia_estimada(origem: str, destino: str) -> int | None:
    """Km estimados de origem a destino; dentro do mesmo estado, uma viagem típica pelo tamanho do estado."""
    a, b = UFS.get(origem), UFS.get(destino)
    if not a or not b:
        return None
    if origem == destino:
        return int(max(50, round(0.9 * math.sqrt(a.area_km2), -1)))
    par = frozenset({origem, destino})
    if (origem in SEM_ESTRADA or destino in SEM_ESTRADA) and par not in LIGADOS_ENTRE_SI:
        return None
    return int(round(_linha_reta(a, b) * FATOR_ESTRADA, -1))


def icms_padrao(origem: str, destino: str, icms_interno: float) -> float:
    if origem == destino:
        return icms_interno
    return 7.0 if origem in SUL_SUDESTE_SEM_ES and destino not in SUL_SUDESTE_SEM_ES else 12.0


def por_regiao(siglas=None) -> list[tuple[str, list[str]]]:
    siglas = siglas or SIGLAS
    return [(regiao, [s for s in siglas if UFS[s].regiao == regiao]) for regiao in REGIOES]
