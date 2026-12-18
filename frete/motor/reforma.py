"""Reforma Tributária (EC 132/2023 e LC 214/2025): o preço de cada rota, ano a ano, com CBS e IBS cobrados por fora.

    2026        ano de teste: CBS 0,9% e IBS 0,1% destacados e compensados com PIS/COFINS (o preço não muda)
    2027–2028   PIS/COFINS extintos; CBS = referência − 0,1 p.p.; IBS 0,1%; ICMS cheio
    2029–2032   ICMS cai para 90%, 80%, 70% e 60% da alíquota; IBS sobe para 10%, 20%, 30% e 40% da referência
    2033        ICMS extinto; IBS integral

    valor do serviço = custo ÷ (1 − ICMS do ano − margem − IRPJ/CSLL − índice de custo fixo)
    CBS e IBS        = (valor do serviço − ICMS) × alíquota do ano      (por fora, fora da própria base)
    total cobrado    = valor do serviço + CBS + IBS
O tomador que toma crédito de CBS/IBS tem como custo só o valor do serviço.
"""
from __future__ import annotations

from dataclasses import dataclass

from .parametros import Parametros, numero_br

ANOS = list(range(2026, 2034))
CBS_REFERENCIA_PADRAO = 11.3   # cálculo do TCU para 2027 (28/10/2026), ainda pendente de resolução do Senado
FATOR_ICMS = {2026: 1.0, 2027: 1.0, 2028: 1.0, 2029: 0.9, 2030: 0.8, 2031: 0.7, 2032: 0.6, 2033: 0.0}
FATOR_IBS = {2029: 0.1, 2030: 0.2, 2031: 0.3, 2032: 0.4, 2033: 1.0}
TESTE_2026 = {"cbs": 0.9, "ibs": 0.1}


@dataclass(frozen=True)
class Premissas:
    ano: int = 2027
    cbs_referencia: float = CBS_REFERENCIA_PADRAO
    ibs_referencia: float | None = None

    @classmethod
    def de_dict(cls, dados: dict | None) -> "Premissas":
        dados = dados or {}
        try:
            ano = int(dados.get("ano") or cls.ano)
        except (TypeError, ValueError):
            ano = cls.ano
        cbs = numero_br(dados.get("cbs_referencia"))
        ibs = numero_br(dados.get("ibs_referencia"))
        return cls(
            ano=ano if ano in ANOS else cls.ano,
            cbs_referencia=min(max(cbs, 0.0), 40.0) if cbs is not None else CBS_REFERENCIA_PADRAO,
            ibs_referencia=min(max(ibs, 0.0), 40.0) if ibs is not None else None,
        )

    def como_dict(self) -> dict:
        return {"ano": self.ano, "cbs_referencia": self.cbs_referencia, "ibs_referencia": self.ibs_referencia}

    @property
    def teste(self) -> bool:
        return self.ano == 2026

    @property
    def fator_icms(self) -> float:
        return FATOR_ICMS[self.ano]

    @property
    def cbs(self) -> float:
        if self.teste:
            return TESTE_2026["cbs"]
        return max(self.cbs_referencia - 0.1, 0.0) if self.ano <= 2028 else self.cbs_referencia

    @property
    def ibs(self) -> float | None:
        if self.teste:
            return TESTE_2026["ibs"]
        if self.ano <= 2028:
            return 0.1
        return self.ibs_referencia * FATOR_IBS[self.ano] if self.ibs_referencia is not None else None

    @property
    def precisa_ibs(self) -> bool:
        return self.ibs is None

    @property
    def pis_cofins(self) -> str:
        return "mantidos" if self.teste else "extintos"


@dataclass(frozen=True)
class LinhaReforma:
    uf: str
    preco_atual: float | None
    valor_servico: float | None = None
    icms: float | None = None
    cbs: float | None = None
    ibs: float | None = None
    total: float | None = None
    pendente: bool = False

    @property
    def vs_atual(self) -> float | None:
        return self.total / self.preco_atual - 1 if self.total is not None and self.preco_atual else None

    @property
    def custo_tomador(self) -> float | None:
        return self.valor_servico

    @property
    def vs_tomador(self) -> float | None:
        return self.valor_servico / self.preco_atual - 1 if self.valor_servico is not None and self.preco_atual else None


def linha(params: Parametros, premissas: Premissas, preco) -> LinhaReforma:
    uf = preco.rota.destino
    if preco.preco is None:
        return LinhaReforma(uf, None)
    if premissas.teste:
        icms = preco.preco * preco.rota.icms / 100
        base = preco.preco - icms
        return LinhaReforma(uf, preco.preco, preco.preco, icms, base * premissas.cbs / 100, base * premissas.ibs / 100, preco.preco)
    if premissas.precisa_ibs:
        return LinhaReforma(uf, preco.preco, pendente=True)
    aliquota_icms = preco.rota.icms / 100 * premissas.fator_icms
    outros = 0.0 if params.regime == "simples" else params.irpj_csll / 100
    divisor = 1 - aliquota_icms - preco.rota.margem / 100 - outros - params.indice
    if divisor <= 0.005:
        return LinhaReforma(uf, preco.preco)
    valor = preco.custo / divisor
    icms = valor * aliquota_icms
    base = valor - icms
    cbs, ibs = base * premissas.cbs / 100, base * premissas.ibs / 100
    return LinhaReforma(uf, preco.preco, valor, icms, cbs, ibs, valor + cbs + ibs)


def tabela(params: Parametros, premissas: Premissas, precos) -> list[LinhaReforma]:
    return [linha(params, premissas, preco) for preco in precos]
