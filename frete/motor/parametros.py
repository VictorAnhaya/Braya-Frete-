"""Parâmetros da transportadora: custos do veículo, regime tributário, margem, volta vazia e piso da ANTT.

Valem para todas as telas (tabela, cotação, análise dos CT-e, ponto de equilíbrio e reforma). São gravados por
empresa como JSON; `Parametros.de_dict` aceita qualquer coisa vinda do formulário e devolve valores dentro dos limites.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields

from . import antt, ufs

REGIMES = {
    "real": "Lucro Real",
    "presumido": "Lucro Presumido",
    "simples": "Simples Nacional",
}
# PIS, COFINS e IRPJ+CSLL sobre a receita, sugeridos ao trocar o regime (o usuário pode ajustar).
# Presumido no transporte de carga: IRPJ 15% × 8% = 1,2% e CSLL 9% × 12% = 1,08%.
TRIBUTOS_DO_REGIME = {
    "real": {"pis": 1.65, "cofins": 7.6, "irpj_csll": 0.0},
    "presumido": {"pis": 0.65, "cofins": 3.0, "irpj_csll": 2.28},
    "simples": {"pis": 0.0, "cofins": 0.0, "irpj_csll": 0.0},
}
RATEIOS = {"km": "Por km rodado", "indice": "Índice no preço"}
PRECO_INVIAVEL = 0.995  # margem + tributos (+ índice) a partir daqui não deixam preço possível


@dataclass(frozen=True)
class Campo:
    minimo: float
    maximo: float


LIMITES = {
    "custo_variavel_km": Campo(0, 100),
    "indice_custo_fixo": Campo(0, 90),
    "custo_fixo_mensal": Campo(0, 100_000_000),
    "km_mes": Campo(0, 10_000_000),
    "gris": Campo(0, 10),
    "valor_carga": Campo(0, 100_000_000),
    "pis": Campo(0, 30),
    "cofins": Campo(0, 30),
    "irpj_csll": Campo(0, 50),
    "das": Campo(0, 33),
    "icms_interno": Campo(0, 30),
    "margem": Campo(0, 95),
    "volta_vazia": Campo(0, 100),
    "capacidade_kg": Campo(0, 200_000),
    "pedagio_km": Campo(0, 10),
}


@dataclass(frozen=True)
class Parametros:
    origem: str = "PR"
    # Custos do veículo
    custo_variavel_km: float = 3.20
    rateio_fixo: str = "km"
    indice_custo_fixo: float = 0.0
    custo_fixo_mensal: float = 45_000.0
    km_mes: float = 12_000.0
    gris: float = 0.30
    valor_carga: float = 150_000.0
    # Tributos sobre o frete
    regime: str = "real"
    pis: float = 1.65
    cofins: float = 7.6
    irpj_csll: float = 0.0
    das: float = 0.0
    icms_interno: float = 12.0
    # Operação e margem
    margem: float = 30.0
    volta_vazia: float = 30.0
    capacidade_kg: float = 27_000.0
    pedagio_km: float = 0.10
    # Piso mínimo ANTT
    antt_tabela: str = "A"
    antt_tipo: str = "carga_geral"
    antt_eixos: int = 5
    retorno_vazio: bool = False

    @classmethod
    def de_dict(cls, dados: dict | None) -> "Parametros":
        dados = dados or {}
        padrao = cls()
        valores = {}
        for campo in fields(cls):
            bruto = dados.get(campo.name, getattr(padrao, campo.name))
            valores[campo.name] = _coagir(campo.name, bruto, getattr(padrao, campo.name))
        valores["origem"] = ufs.valida(valores["origem"]) or padrao.origem
        if valores["regime"] not in REGIMES:
            valores["regime"] = padrao.regime
        if valores["rateio_fixo"] not in RATEIOS:
            valores["rateio_fixo"] = padrao.rateio_fixo
        if valores["antt_tabela"] not in antt.TABELAS:
            valores["antt_tabela"] = padrao.antt_tabela
        if valores["antt_tipo"] not in antt.TIPOS:
            valores["antt_tipo"] = padrao.antt_tipo
        validos = antt.eixos_de(valores["antt_tabela"], valores["antt_tipo"])
        if valores["antt_eixos"] not in validos:
            # Configuração que não existe nesta tabela: fica com a mais próxima (ex.: 2 eixos não há em contêiner).
            valores["antt_eixos"] = min(validos, key=lambda e: abs(e - valores["antt_eixos"])) if validos else padrao.antt_eixos
        return cls(**valores)

    def como_dict(self) -> dict:
        return asdict(self)

    def com(self, **mudancas) -> "Parametros":
        return Parametros.de_dict({**self.como_dict(), **mudancas})

    # Derivados
    @property
    def por_indice(self) -> bool:
        return self.rateio_fixo == "indice"

    @property
    def custo_fixo_km(self) -> float:
        if self.por_indice or not self.km_mes:
            return 0.0
        return self.custo_fixo_mensal / self.km_mes

    @property
    def custo_total_km(self) -> float:
        return self.custo_variavel_km + self.custo_fixo_km

    @property
    def indice(self) -> float:
        """Fração do preço reservada ao custo fixo quando o rateio é por índice (DRE)."""
        return self.indice_custo_fixo / 100 if self.por_indice else 0.0

    @property
    def capacidade_t(self) -> float:
        return self.capacidade_kg / 1000

    @property
    def coeficiente_antt(self) -> antt.Coeficiente | None:
        return antt.coeficiente(self.antt_tabela, self.antt_tipo, self.antt_eixos)

    def coeficiente_para(self, tipo: str = "", eixos: int | None = None) -> antt.Coeficiente | None:
        """Coeficiente com o tipo de carga e eixos de um cliente (De-Para); em branco, os dos parâmetros."""
        tipo = tipo if tipo in antt.TIPOS else self.antt_tipo
        eixos = eixos or self.antt_eixos
        return antt.coeficiente(self.antt_tabela, tipo, eixos) or antt.coeficiente(self.antt_tabela, tipo, self.antt_eixos)

    def tributos(self, icms: float) -> float:
        """Fração do preço que vai para tributos, com o ICMS da rota.

        PIS e COFINS não incidem sobre o ICMS (Tema 69 do STF), por isso multiplicam (1 − ICMS).
        No Simples, a alíquota efetiva do DAS já traz o ICMS.
        """
        if self.regime == "simples":
            return self.das / 100
        aliquota_icms = icms / 100
        return aliquota_icms + (self.pis + self.cofins) / 100 * (1 - aliquota_icms) + self.irpj_csll / 100

    def divisor(self, icms: float, margem: float | None = None) -> float:
        margem = self.margem if margem is None else margem
        return 1 - self.tributos(icms) - margem / 100 - self.indice


def _coagir(nome: str, bruto, padrao):
    if isinstance(padrao, bool):
        if isinstance(bruto, str):
            return bruto.strip().lower() in ("1", "true", "on", "sim")
        return bool(bruto)
    if isinstance(padrao, int):
        numero = numero_br(bruto)
        return int(numero) if numero is not None else padrao
    if isinstance(padrao, float):
        numero = numero_br(bruto)
        if numero is None:
            return padrao
        limite = LIMITES.get(nome)
        return min(max(numero, limite.minimo), limite.maximo) if limite else numero
    return str(bruto or "").strip()[:40] or padrao


def numero_br(texto) -> float | None:
    """Aceita 1234.5, "1.234,50", "3,20", "R$ 45.000" e "12%". Devolve None quando não é número."""
    if texto is None or isinstance(texto, bool):
        return None
    if isinstance(texto, (int, float)):
        return float(texto) if texto == texto and abs(texto) != float("inf") else None
    limpo = str(texto).strip().replace("R$", "").replace("%", "").replace(" ", "").replace(" ", "")
    if not limpo:
        return None
    negativo = limpo.startswith("-") or (limpo.startswith("(") and limpo.endswith(")"))
    limpo = limpo.strip("-()")
    if "," in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    elif limpo.count(".") > 1 or (limpo.count(".") == 1 and len(limpo.split(".")[1]) == 3 and len(limpo.split(".")[0]) <= 3
                                  and limpo.split(".")[0] not in ("0", "")):
        limpo = limpo.replace(".", "")  # 45.000 → 45000 (milhar), mas 3.20 e 0.300 continuam decimais
    try:
        valor = float(limpo)
    except ValueError:
        return None
    if valor != valor or abs(valor) == float("inf"):
        return None
    return -valor if negativo else valor
