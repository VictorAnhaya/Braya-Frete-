"""Preço de cada rota: custo da viagem, tributos, margem, preço por viagem/tonelada/km e comparação com o piso da ANTT.

    km cobrados   = distância × (1 + volta vazia)
    custo         = km cobrados × custo por km + pedágio + adicionais + GRIS × valor da carga
    preço         = custo ÷ (1 − tributos − margem − índice de custo fixo)
    preço líquido = preço × (1 − tributos) − pedágio          (o piso da ANTT não inclui tributos nem pedágio)

As rotas gravadas ficam em {origem: {destino: {distancia, pedagio, adicionais, icms, margem, prazo}}}; o que não foi
informado é estimado (distância entre capitais, pedágio por km, ICMS pela regra interestadual, margem padrão).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import antt, ufs
from .parametros import PRECO_INVIAVEL, Parametros, numero_br

CAMPOS_ROTA = ("distancia", "pedagio", "adicionais", "icms", "margem", "prazo")
ORDENS = {
    "menor_preco": "Menor preço",
    "maior_preco": "Maior preço",
    "menor_distancia": "Menor distância",
    "uf": "UF",
}


@dataclass(frozen=True)
class Rota:
    origem: str
    destino: str
    distancia: float | None
    pedagio: float
    adicionais: float
    icms: float
    margem: float
    prazo: int | None
    # O que veio de estimativa (e não do que foi gravado), para a tela marcar "estimado".
    estimados: frozenset = field(default_factory=frozenset)

    def estimado(self, campo: str) -> bool:
        return campo in self.estimados


@dataclass(frozen=True)
class Preco:
    rota: Rota
    km_cobrados: float | None = None
    custo: float | None = None
    tributos: float | None = None        # fração do preço
    preco: float | None = None
    por_tonelada: float | None = None
    por_km: float | None = None
    piso: float | None = None
    liquido: float | None = None
    vs_piso: float | None = None         # liquido ÷ piso − 1
    situacao: str = "sem_distancia"

    @property
    def abaixo_do_piso(self) -> bool:
        return self.situacao == "abaixo_piso"

    @property
    def valor_tributos(self) -> float | None:
        return self.preco * self.tributos if self.preco is not None and self.tributos is not None else None


SITUACOES = {
    "precificado": "Precificado",
    "abaixo_piso": "Abaixo do piso",
    "sem_distancia": "Informe a distância",
    "inviavel": "Margem + tributos ≥ 100%",
}


def gravada(rotas: dict, origem: str, destino: str) -> dict:
    return ((rotas or {}).get(origem) or {}).get(destino) or {}


def resolver(params: Parametros, rotas: dict, origem: str, destino: str) -> Rota:
    salvo = gravada(rotas, origem, destino)
    estimados = set()

    distancia = _positivo(salvo.get("distancia"))
    if distancia is None:
        distancia = ufs.distancia_estimada(origem, destino)
        estimados.add("distancia")
    pedagio = _nao_negativo(salvo.get("pedagio"))
    if pedagio is None:
        pedagio = round((distancia or 0) * params.pedagio_km, -1)
        estimados.add("pedagio")
    icms = _nao_negativo(salvo.get("icms"))
    if icms is None:
        icms = ufs.icms_padrao(origem, destino, params.icms_interno)
        estimados.add("icms")
    margem = _nao_negativo(salvo.get("margem"))
    if margem is None:
        margem = params.margem
        estimados.add("margem")
    prazo = _positivo(salvo.get("prazo"))
    return Rota(
        origem=origem, destino=destino, distancia=distancia, pedagio=pedagio,
        adicionais=_nao_negativo(salvo.get("adicionais")) or 0.0, icms=min(icms, 30.0), margem=min(margem, 95.0),
        prazo=int(prazo) if prazo else None, estimados=frozenset(estimados),
    )


def custo_viagem(params: Parametros, rota: Rota) -> tuple[float, float] | None:
    """(km cobrados, custo da viagem). No rateio por índice, o custo fixo sai do preço e não do km."""
    if not rota.distancia:
        return None
    km = rota.distancia * (1 + params.volta_vazia / 100)
    custo_km = params.custo_variavel_km if params.por_indice else params.custo_total_km
    custo = km * custo_km + rota.pedagio + rota.adicionais + params.gris / 100 * params.valor_carga
    return km, custo


def calcular(params: Parametros, rota: Rota) -> Preco:
    base = custo_viagem(params, rota)
    if base is None:
        return Preco(rota=rota)
    km, custo = base
    tributos = params.tributos(rota.icms)
    coef = params.coeficiente_antt
    piso = antt.piso(rota.distancia, coef, params.retorno_vazio)
    divisor = 1 - tributos - rota.margem / 100 - params.indice
    if divisor <= 1 - PRECO_INVIAVEL:
        return Preco(rota=rota, km_cobrados=km, custo=custo, tributos=tributos, piso=piso, situacao="inviavel")
    preco = custo / divisor
    liquido = preco * (1 - tributos) - rota.pedagio
    vs_piso = liquido / piso - 1 if piso else None
    return Preco(
        rota=rota, km_cobrados=km, custo=custo, tributos=tributos, preco=preco,
        por_tonelada=preco / params.capacidade_t if params.capacidade_t else None,
        por_km=preco / rota.distancia, piso=piso, liquido=liquido, vs_piso=vs_piso,
        situacao="abaixo_piso" if piso and liquido < piso else "precificado",
    )


def preco(params: Parametros, rotas: dict, origem: str, destino: str) -> Preco:
    return calcular(params, resolver(params, rotas, origem, destino))


def tabela(params: Parametros, rotas: dict) -> list[Preco]:
    """Uma linha por UF de destino, saindo da origem dos parâmetros, na ordem das regiões."""
    return [preco(params, rotas, params.origem, destino) for destino in ufs.SIGLAS]


@dataclass(frozen=True)
class Indicadores:
    com_preco: int
    total: int
    preco_medio: float | None
    menor: Preco | None
    maior: Preco | None
    por_km_medio: float | None
    abaixo_piso: int
    com_piso: int


def indicadores(linhas: list[Preco]) -> Indicadores:
    precificadas = [linha for linha in linhas if linha.preco is not None]
    com_piso = [linha for linha in precificadas if linha.piso]
    return Indicadores(
        com_preco=len(precificadas), total=len(linhas),
        preco_medio=sum(l.preco for l in precificadas) / len(precificadas) if precificadas else None,
        menor=min(precificadas, key=lambda l: l.preco, default=None),
        maior=max(precificadas, key=lambda l: l.preco, default=None),
        por_km_medio=sum(l.por_km for l in precificadas) / len(precificadas) if precificadas else None,
        abaixo_piso=sum(1 for l in com_piso if l.abaixo_do_piso), com_piso=len(com_piso),
    )


@dataclass(frozen=True)
class Simulacao:
    preco_proposto: float
    linha: Preco
    custo: float | None
    tributos: float | None
    resultado: float | None
    margem_resultado: float | None
    diferenca_tabela: float | None
    liquido: float | None
    vs_piso: float | None


def simular(params: Parametros, linha: Preco, preco_proposto: float) -> Simulacao:
    """O preço que se pretende cobrar contra o custo, a tabela e o piso da ANTT."""
    if linha.custo is None or preco_proposto <= 0:
        return Simulacao(preco_proposto, linha, None, None, None, None, None, None, None)
    tributos = preco_proposto * linha.tributos
    fixo_por_indice = preco_proposto * params.indice
    resultado = preco_proposto - tributos - linha.custo - fixo_por_indice
    liquido = preco_proposto - tributos - linha.rota.pedagio
    return Simulacao(
        preco_proposto=preco_proposto, linha=linha, custo=linha.custo + fixo_por_indice, tributos=tributos,
        resultado=resultado, margem_resultado=resultado / preco_proposto,
        diferenca_tabela=preco_proposto / linha.preco - 1 if linha.preco else None,
        liquido=liquido, vs_piso=liquido / linha.piso - 1 if linha.piso else None,
    )


def ordenar(linhas: list[Preco], ordem: str, chave_uf) -> list[Preco]:
    sem_preco = [l for l in linhas if l.preco is None]
    com_preco = [l for l in linhas if l.preco is not None]
    if ordem == "maior_preco":
        com_preco.sort(key=lambda l: -l.preco)
    elif ordem == "menor_distancia":
        com_preco.sort(key=lambda l: l.rota.distancia)
    elif ordem == "uf":
        return sorted(linhas, key=lambda l: ufs.SIGLAS.index(chave_uf(l)))
    else:
        com_preco.sort(key=lambda l: l.preco)
    return com_preco + sorted(sem_preco, key=lambda l: ufs.SIGLAS.index(chave_uf(l)))


def todas_origens(params: Parametros, rotas: dict, destino: str, ordem: str = "menor_preco") -> list[Preco]:
    linhas = [preco(params, rotas, origem, destino) for origem in ufs.SIGLAS]
    return ordenar(linhas, ordem, lambda l: l.rota.origem)


def todos_destinos(params: Parametros, rotas: dict, origem: str, ordem: str = "menor_preco") -> list[Preco]:
    linhas = [preco(params, rotas, origem, destino) for destino in ufs.SIGLAS]
    return ordenar(linhas, ordem, lambda l: l.rota.destino)


def gravar(rotas: dict, origem: str, destino: str, campo: str, valor) -> dict:
    """Nova cópia de `rotas` com um campo alterado; valor vazio volta à estimativa."""
    if campo not in CAMPOS_ROTA or not ufs.valida(origem) or not ufs.valida(destino):
        raise ValueError("Rota ou campo desconhecido")
    numero = numero_br(valor)
    novo = {o: {d: dict(v) for d, v in ds.items()} for o, ds in (rotas or {}).items()}
    destinos = novo.setdefault(origem, {})
    linha = destinos.setdefault(destino, {})
    if numero is None or numero < 0:
        linha.pop(campo, None)
    else:
        teto = {"distancia": 10_000, "pedagio": 100_000, "adicionais": 1_000_000, "icms": 30, "margem": 95, "prazo": 90}[campo]
        linha[campo] = round(min(numero, teto), 2)
    if not linha:
        destinos.pop(destino)
    if not destinos:
        novo.pop(origem)
    return novo


def _positivo(valor) -> float | None:
    numero = numero_br(valor)
    return numero if numero is not None and numero > 0 else None


def _nao_negativo(valor) -> float | None:
    numero = numero_br(valor)
    return numero if numero is not None and numero >= 0 else None
