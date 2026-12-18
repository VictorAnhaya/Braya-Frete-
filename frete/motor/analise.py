"""Análise dos CT-e emitidos: o que foi cobrado de verdade contra a tabela, o custo estimado e o piso da ANTT.

Para cada CT-e:
  km          = De-Para de rotas (município → município); senão a distância da tabela quando o CT-e sai da origem
                da tabela; senão a estimativa entre capitais. Sem nada disso, o CT-e fica sem custo e sem piso.
  custo       = km × (1 + volta vazia) × custo por km + pedágio + GRIS × valor da carga
                (com "ratear pelo peso", a parte do caminhão é proporcional ao peso ÷ capacidade)
  tributos    = ICMS destacado + PIS/COFINS sobre (valor − ICMS) + IRPJ/CSLL sobre a receita (Simples: DAS)
  resultado   = valor − tributos − custo
  piso ANTT   = só para lotação (peso ≥ metade da capacidade): valor − tributos − pedágio contra km × CCD + CC
Complementos (tpCTe 1) entram no faturamento mas não na margem: não são uma viagem nova. Anulações ficam de fora.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from . import antt, rotas as motor_rotas, ufs
from .parametros import Parametros

TIPO_COMPLEMENTO = "1"
TIPO_ANULACAO = "2"
VISOES = {"uf": "Por UF de destino", "rota": "Por rota", "cliente": "Por cliente", "cte": "Por CT-e"}


@dataclass(frozen=True)
class ClienteDePara:
    nome_curto: str = ""
    tipo_carga: str = ""
    eixos: int | None = None


@dataclass
class CteAnalisado:
    cte: object
    cliente: str
    rota: str
    valor: float
    icms: float
    peso_kg: float
    km: float | None = None
    km_fonte: str = ""                 # "rota", "tabela", "estimado" ou ""
    complemento: bool = False
    fracionado: bool = False
    custo: float | None = None
    tributos: float = 0.0
    resultado: float | None = None
    preco_tabela: float | None = None
    piso: float | None = None
    liquido: float | None = None

    @property
    def margem(self) -> float | None:
        return self.resultado / self.valor if self.resultado is not None and self.valor else None

    @property
    def comparado_ao_piso(self) -> bool:
        return self.piso is not None

    @property
    def abaixo_do_piso(self) -> bool:
        return self.piso is not None and self.liquido < self.piso


@dataclass
class Grupo:
    chave: str
    rotulo: str
    detalhe: str = ""
    ctes: list = field(default_factory=list)

    @property
    def quantidade(self) -> int:
        return len(self.ctes)

    @property
    def faturamento(self) -> float:
        return sum(c.valor for c in self.ctes)

    @property
    def icms(self) -> float:
        return sum(c.icms for c in self.ctes)

    @property
    def ticket(self) -> float:
        return self.faturamento / self.quantidade if self.ctes else 0.0

    @property
    def peso_t(self) -> float:
        return sum(c.peso_kg for c in self.ctes) / 1000

    @property
    def por_tonelada(self) -> float | None:
        return self.faturamento / self.peso_t if self.peso_t else None

    @property
    def margem(self) -> float | None:
        com_custo = [c for c in self.ctes if c.resultado is not None]
        receita = sum(c.valor for c in com_custo)
        return sum(c.resultado for c in com_custo) / receita if receita else None

    @property
    def resultado(self) -> float | None:
        com_custo = [c for c in self.ctes if c.resultado is not None]
        return sum(c.resultado for c in com_custo) if com_custo else None

    @property
    def preco_tabela_medio(self) -> float | None:
        precos = [c.preco_tabela for c in self.ctes if c.preco_tabela is not None and not c.complemento]
        return sum(precos) / len(precos) if precos else None

    @property
    def km(self) -> float | None:
        kms = [c.km for c in self.ctes if c.km]
        return sum(kms) / len(kms) if kms else None

    @property
    def km_fonte(self) -> str:
        fontes = {c.km_fonte for c in self.ctes if c.km}
        return fontes.pop() if len(fontes) == 1 else ("misto" if fontes else "")

    @property
    def piso_comparados(self) -> int:
        return sum(1 for c in self.ctes if c.comparado_ao_piso)

    @property
    def piso_abaixo(self) -> int:
        return sum(1 for c in self.ctes if c.abaixo_do_piso)


@dataclass
class Analise:
    ctes: list[CteAnalisado]
    anulacoes: int
    capacidade_t: float
    total: Grupo = field(init=False)

    def __post_init__(self):
        self.total = Grupo("total", "Total", ctes=self.ctes)

    @property
    def sem_km(self) -> int:
        return sum(1 for c in self.ctes if not c.complemento and not c.km)

    @property
    def km_estimado(self) -> int:
        return sum(1 for c in self.ctes if not c.complemento and c.km_fonte == "estimado")

    @property
    def complementos(self) -> int:
        return sum(1 for c in self.ctes if c.complemento)

    @property
    def fracionados(self) -> int:
        return sum(1 for c in self.ctes if c.fracionado and not c.complemento)

    @property
    def periodo(self) -> tuple[date, date] | None:
        datas = [c.cte.emissao for c in self.ctes]
        return (min(datas), max(datas)) if datas else None

    def por_uf(self) -> list[Grupo]:
        return _agrupar(self.ctes, lambda c: c.cte.uf_fim, lambda c: (c.cte.uf_fim, ufs.UFS[c.cte.uf_fim].nome if c.cte.uf_fim in ufs.UFS else ""))

    def por_rota(self) -> list[Grupo]:
        return _agrupar(self.ctes, lambda c: c.rota, lambda c: (c.rota, ""))

    def por_cliente(self) -> list[Grupo]:
        return _agrupar(self.ctes, lambda c: c.cte.tomador_doc or c.cliente, lambda c: (c.cliente, c.cte.tomador_doc))

    def por_cte(self) -> list[CteAnalisado]:
        return sorted(self.ctes, key=lambda c: (c.cte.emissao, c.cte.numero), reverse=True)

    def por_tonelada_tabela(self, grupo: Grupo) -> float | None:
        preco = grupo.preco_tabela_medio
        return preco / self.capacidade_t if preco is not None and self.capacidade_t else None


def _agrupar(ctes, chave, rotulo) -> list[Grupo]:
    grupos: dict[str, Grupo] = {}
    for cte in ctes:
        k = chave(cte)
        if k not in grupos:
            titulo, detalhe = rotulo(cte)
            grupos[k] = Grupo(k, titulo, detalhe)
        grupos[k].ctes.append(cte)
    return sorted(grupos.values(), key=lambda g: -g.faturamento)


def chave_rota(mun_ini: str, uf_ini: str, mun_fim: str, uf_fim: str) -> str:
    return f"{mun_ini}/{uf_ini} → {mun_fim}/{uf_fim}"


def analisar(ctes, params: Parametros, rotas: dict, clientes: dict[str, ClienteDePara] | None = None,
             km_rotas: dict[str, float] | None = None, ratear_pelo_peso: bool = False) -> Analise:
    clientes = clientes or {}
    km_rotas = km_rotas or {}
    precos_tabela: dict[tuple[str, str], motor_rotas.Preco] = {}
    analisados, anulacoes = [], 0
    for cte in ctes:
        if getattr(cte, "cancelado", False):
            continue
        if cte.tipo == TIPO_ANULACAO:
            anulacoes += 1
            continue
        de_para = clientes.get(cte.tomador_doc) or ClienteDePara()
        item = CteAnalisado(
            cte=cte, cliente=de_para.nome_curto or cte.tomador_nome,
            rota=chave_rota(cte.mun_ini, cte.uf_ini, cte.mun_fim, cte.uf_fim),
            valor=float(cte.valor), icms=float(cte.icms), peso_kg=float(cte.peso_kg),
            complemento=cte.tipo == TIPO_COMPLEMENTO,
        )
        item.fracionado = 0 < item.peso_kg < params.capacidade_kg / 2
        item.tributos = _tributos(params, item.valor, item.icms)
        if not item.complemento:
            par = (cte.uf_ini, cte.uf_fim)
            if par not in precos_tabela and ufs.valida(cte.uf_ini) and ufs.valida(cte.uf_fim):
                precos_tabela[par] = motor_rotas.preco(params, rotas, *par)
            tabela = precos_tabela.get(par)
            item.preco_tabela = tabela.preco if tabela else None
            _custear(item, cte, params, tabela, km_rotas, de_para, ratear_pelo_peso)
        analisados.append(item)
    return Analise(analisados, anulacoes, params.capacidade_t)


def _tributos(params: Parametros, valor: float, icms: float) -> float:
    if params.regime == "simples":
        return valor * params.das / 100
    return icms + (params.pis + params.cofins) / 100 * (valor - icms) + params.irpj_csll / 100 * valor


def _custear(item: CteAnalisado, cte, params: Parametros, tabela, km_rotas, de_para: ClienteDePara, ratear: bool):
    km_gravado = km_rotas.get(item.rota)
    if km_gravado:
        item.km, item.km_fonte = float(km_gravado), "rota"
        pedagio_estimado = round(item.km * params.pedagio_km, -1)
    elif tabela and tabela.rota.distancia:
        item.km = float(tabela.rota.distancia)
        # Distância informada na tabela (ou na cotação) para a origem do CT-e; senão, estimativa entre capitais.
        item.km_fonte = "estimado" if tabela.rota.estimado("distancia") else "tabela"
        pedagio_estimado = tabela.rota.pedagio
    else:
        return
    pedagio = float(cte.pedagio) or pedagio_estimado
    km_cobrados = item.km * (1 + params.volta_vazia / 100)
    custo_km = params.custo_variavel_km if params.por_indice else params.custo_total_km
    viagem = km_cobrados * custo_km + pedagio
    if ratear and 0 < item.peso_kg < params.capacidade_kg:
        viagem *= item.peso_kg / params.capacidade_kg
    valor_carga = float(cte.valor_carga) or params.valor_carga
    item.custo = viagem + params.gris / 100 * valor_carga + params.indice * item.valor
    item.resultado = item.valor - item.tributos - item.custo
    if not item.fracionado:
        coef = params.coeficiente_para(de_para.tipo_carga, de_para.eixos)
        item.piso = antt.piso(item.km, coef, params.retorno_vazio)
        if item.piso is not None:
            item.liquido = item.valor - item.tributos - pedagio
