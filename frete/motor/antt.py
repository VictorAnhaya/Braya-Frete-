"""Piso mínimo de frete da ANTT (Política Nacional de Pisos Mínimos, Lei 13.703/2018; Resolução ANTT 5.867/2020).

Piso = distância × CCD + CC (art. 5º, § 1º). Retorno vazio obrigatório (contêiner e frotas específicas, dedicadas ou
fidelizadas por razões sanitárias, art. 3º, § 4º) soma 92% do CCD × distância de retorno (art. 5º, § 6º).

Coeficientes da Portaria SUROC nº 22, de 28/09/2026 (DOU de 29/09/2026, vigente desde 30/09/2026; diesel S10 de
referência R$ 7,33/l). Quando a ANTT publicar nova portaria, atualize COEFICIENTES e VIGENCIA.
O piso não inclui tributos nem pedágio. Uso orientativo: confira na calculadora oficial da ANTT antes de contratar.
"""
from __future__ import annotations

from dataclasses import dataclass

VIGENCIA = "Portaria SUROC nº 22/2026, vigente desde 30/09/2026 (diesel S10 de referência R$ 7,33/l)"
FATOR_RETORNO_VAZIO = 0.92

TABELAS = {
    "A": "A · Carga lotação (veículo completo)",
    "B": "B · Só o veículo automotor (cavalo)",
    "C": "C · Lotação de alto desempenho",
    "D": "D · Alto desempenho, só o veículo automotor",
}
TIPOS = {
    "granel_solido": "Granel sólido",
    "granel_liquido": "Granel líquido",
    "frigorificada": "Frigorificada ou aquecida",
    "conteinerizada": "Conteinerizada",
    "carga_geral": "Carga geral",
    "neogranel": "Neogranel",
    "perigosa_granel_solido": "Perigosa (granel sólido)",
    "perigosa_granel_liquido": "Perigosa (granel líquido)",
    "perigosa_frigorificada": "Perigosa (frigorificada ou aquecida)",
    "perigosa_conteinerizada": "Perigosa (conteinerizada)",
    "perigosa_carga_geral": "Perigosa (carga geral)",
    "granel_pressurizada": "Granel pressurizada",
}
EIXOS = [2, 3, 4, 5, 6, 7, 9]

# tabela|tipo|eixos|CCD (R$/km)|CC (R$) — transcrito da Portaria SUROC nº 22/2026 (células vazias = configuração não usada)
_DADOS = """
A|granel_solido|2|4.1056|460.59
A|granel_solido|3|5.2555|552.24
A|granel_solido|4|5.9476|597.00
A|granel_solido|5|6.8548|664.83
A|granel_solido|6|7.5641|680.01
A|granel_solido|7|8.2316|820.34
A|granel_solido|9|9.4318|908.91
A|granel_liquido|2|4.1796|471.98
A|granel_liquido|3|5.3511|569.57
A|granel_liquido|4|6.1019|621.52
A|granel_liquido|5|7.0226|693.08
A|granel_liquido|6|7.7372|709.72
A|granel_liquido|7|8.3700|840.50
A|granel_liquido|9|9.5909|934.76
A|frigorificada|2|4.8234|520.07
A|frigorificada|3|6.1659|623.27
A|frigorificada|4|7.0345|686.63
A|frigorificada|5|8.0623|757.98
A|frigorificada|6|8.8911|772.35
A|frigorificada|7|9.8134|982.76
A|frigorificada|9|11.1479|1067.06
A|conteinerizada|3|5.2282|544.75
A|conteinerizada|4|5.8755|577.15
A|conteinerizada|5|6.7910|647.29
A|conteinerizada|6|7.4986|662.01
A|conteinerizada|7|8.2292|819.69
A|conteinerizada|9|9.3486|886.05
A|carga_geral|2|4.0738|451.84
A|carga_geral|3|5.2177|541.86
A|carga_geral|4|5.9180|588.86
A|carga_geral|5|6.8284|657.56
A|carga_geral|6|7.5347|671.93
A|carga_geral|7|8.2727|831.66
A|carga_geral|9|9.4114|903.32
A|neogranel|2|3.6743|451.84
A|neogranel|3|5.2162|541.44
A|neogranel|4|5.9453|596.35
A|neogranel|5|6.8284|657.56
A|neogranel|6|7.5347|671.93
A|neogranel|7|8.2727|831.66
A|neogranel|9|9.4114|903.32
A|perigosa_granel_solido|2|4.8756|608.79
A|perigosa_granel_solido|3|6.0354|703.16
A|perigosa_granel_solido|4|6.7644|753.03
A|perigosa_granel_solido|5|7.6715|820.86
A|perigosa_granel_solido|6|8.3808|836.04
A|perigosa_granel_solido|7|9.0666|981.39
A|perigosa_granel_solido|9|10.2747|1072.15
A|perigosa_granel_liquido|2|4.9621|632.58
A|perigosa_granel_liquido|3|6.1436|732.90
A|perigosa_granel_liquido|4|6.8986|789.96
A|perigosa_granel_liquido|5|7.8193|861.51
A|perigosa_granel_liquido|6|8.5339|878.16
A|perigosa_granel_liquido|7|9.1849|1013.95
A|perigosa_granel_liquido|9|10.4138|1110.41
A|perigosa_frigorificada|2|5.4315|630.88
A|perigosa_frigorificada|3|6.7869|737.63
A|perigosa_frigorificada|4|7.6718|807.63
A|perigosa_frigorificada|5|8.6996|878.98
A|perigosa_frigorificada|6|9.5284|893.35
A|perigosa_frigorificada|7|10.4745|1110.28
A|perigosa_frigorificada|9|11.8192|1197.43
A|perigosa_conteinerizada|3|5.6126|645.45
A|perigosa_conteinerizada|4|6.2966|682.95
A|perigosa_conteinerizada|5|7.2121|753.10
A|perigosa_conteinerizada|6|7.9198|767.81
A|perigosa_conteinerizada|7|8.6686|930.51
A|perigosa_conteinerizada|9|9.7960|999.06
A|perigosa_carga_geral|2|4.4482|549.81
A|perigosa_carga_geral|3|5.6021|642.55
A|perigosa_carga_geral|4|6.3392|694.66
A|perigosa_carga_geral|5|7.2495|763.36
A|perigosa_carga_geral|6|7.9558|777.73
A|perigosa_carga_geral|7|8.7121|942.48
A|perigosa_carga_geral|9|9.8588|1016.33
A|granel_pressurizada|5|7.1929|757.81
A|granel_pressurizada|6|7.9452|784.82
A|granel_pressurizada|9|9.9531|1052.26
B|granel_solido|4|5.3538|533.40
B|granel_solido|5|6.0900|594.62
B|granel_solido|6|6.7863|608.99
B|granel_solido|7|7.2181|720.31
B|granel_solido|9|8.0379|773.22
B|granel_liquido|4|5.4189|533.40
B|granel_liquido|5|6.1551|594.62
B|granel_liquido|6|6.8514|608.99
B|granel_liquido|7|7.2832|720.31
B|granel_liquido|9|8.1030|773.22
B|frigorificada|4|6.2988|584.04
B|frigorificada|5|7.1428|645.26
B|frigorificada|6|7.9617|659.62
B|frigorificada|7|8.4117|775.96
B|frigorificada|9|9.3892|831.06
B|conteinerizada|4|5.3538|533.40
B|conteinerizada|5|6.0900|594.62
B|conteinerizada|6|6.7863|608.99
B|conteinerizada|7|7.2181|720.31
B|conteinerizada|9|8.0379|773.22
B|carga_geral|4|5.3538|533.40
B|carga_geral|5|6.0900|594.62
B|carga_geral|6|6.7863|608.99
B|carga_geral|7|7.2181|720.31
B|carga_geral|9|8.0379|773.22
B|neogranel|4|5.3538|533.40
B|neogranel|5|6.0900|594.62
B|neogranel|6|6.7863|608.99
B|neogranel|7|7.2181|720.31
B|neogranel|9|8.0379|773.22
B|perigosa_granel_solido|4|6.1705|689.44
B|perigosa_granel_solido|5|6.9067|750.65
B|perigosa_granel_solido|6|7.6030|765.02
B|perigosa_granel_solido|7|8.0530|881.36
B|perigosa_granel_solido|9|8.8808|936.46
B|perigosa_granel_liquido|4|6.2156|701.84
B|perigosa_granel_liquido|5|6.9518|763.06
B|perigosa_granel_liquido|6|7.6481|777.43
B|perigosa_granel_liquido|7|8.0981|893.76
B|perigosa_granel_liquido|9|8.9259|948.87
B|perigosa_frigorificada|4|6.9361|705.04
B|perigosa_frigorificada|5|7.7801|766.25
B|perigosa_frigorificada|6|8.5990|780.62
B|perigosa_frigorificada|7|9.0727|903.48
B|perigosa_frigorificada|9|10.0606|961.43
B|perigosa_conteinerizada|4|5.7749|639.21
B|perigosa_conteinerizada|5|6.5111|700.42
B|perigosa_conteinerizada|6|7.2074|714.79
B|perigosa_conteinerizada|7|7.6574|831.13
B|perigosa_conteinerizada|9|8.4853|886.23
B|perigosa_carga_geral|4|5.7749|639.21
B|perigosa_carga_geral|5|6.5111|700.42
B|perigosa_carga_geral|6|7.2074|714.79
B|perigosa_carga_geral|7|7.6574|831.13
B|perigosa_carga_geral|9|8.4853|886.23
B|granel_pressurizada|5|6.0900|594.62
B|granel_pressurizada|6|6.7863|608.99
B|granel_pressurizada|9|8.0379|773.22
C|granel_solido|2|3.4876|174.38
C|granel_solido|3|4.4476|198.05
C|granel_solido|4|5.0799|215.03
C|granel_solido|5|5.8290|229.64
C|granel_solido|6|6.5029|232.91
C|granel_solido|7|6.8871|270.36
C|granel_solido|9|7.8999|292.59
C|granel_liquido|2|3.5350|176.84
C|granel_liquido|3|4.5028|201.78
C|granel_liquido|4|5.1771|220.31
C|granel_liquido|5|5.9310|235.73
C|granel_liquido|6|6.6068|239.32
C|granel_liquido|7|6.9785|274.70
C|granel_liquido|9|7.9988|298.16
C|frigorificada|2|4.1786|205.65
C|frigorificada|3|5.3115|232.97
C|frigorificada|4|6.0901|256.16
C|frigorificada|5|6.9516|271.54
C|frigorificada|6|7.7470|274.63
C|frigorificada|7|8.2358|329.34
C|frigorificada|9|9.3985|351.60
C|conteinerizada|3|4.4378|196.43
C|conteinerizada|4|5.0540|210.75
C|conteinerizada|5|5.8061|225.87
C|conteinerizada|6|6.4794|229.04
C|conteinerizada|7|6.8862|270.22
C|conteinerizada|9|7.8701|287.67
C|carga_geral|2|3.4762|172.50
C|carga_geral|3|4.4341|195.81
C|carga_geral|4|5.0693|213.27
C|carga_geral|5|5.8195|228.08
C|carga_geral|6|6.4924|231.17
C|carga_geral|7|6.9018|272.80
C|carga_geral|9|7.8926|291.39
C|neogranel|2|3.0767|172.50
C|neogranel|3|4.4335|195.72
C|neogranel|4|5.0791|214.89
C|neogranel|5|5.8195|228.08
C|neogranel|6|6.4924|231.17
C|neogranel|7|6.9018|272.80
C|neogranel|9|7.8926|291.39
C|perigosa_granel_solido|2|4.0241|224.77
C|perigosa_granel_solido|3|4.9948|250.19
C|perigosa_granel_solido|4|5.6653|270.47
C|perigosa_granel_solido|5|6.4144|285.09
C|perigosa_granel_solido|6|7.0883|288.36
C|perigosa_granel_solido|7|7.4921|329.05
C|perigosa_granel_solido|9|8.5135|352.70
C|perigosa_granel_liquido|2|4.0551|229.89
C|perigosa_granel_liquido|3|5.0336|256.60
C|perigosa_granel_liquido|4|5.7135|278.43
C|perigosa_granel_liquido|5|6.4674|293.85
C|perigosa_granel_liquido|6|7.1433|297.43
C|perigosa_granel_liquido|7|7.5346|336.06
C|perigosa_granel_liquido|9|8.5635|360.94
C|perigosa_frigorificada|2|4.6738|253.51
C|perigosa_frigorificada|3|5.8205|283.12
C|perigosa_frigorificada|4|6.6174|310.60
C|perigosa_frigorificada|5|7.4789|325.98
C|perigosa_frigorificada|6|8.2743|329.07
C|perigosa_frigorificada|7|8.7886|388.00
C|perigosa_frigorificada|9|9.9625|412.10
C|perigosa_conteinerizada|3|4.7065|237.75
C|perigosa_conteinerizada|4|5.3608|255.37
C|perigosa_conteinerizada|5|6.1129|270.49
C|perigosa_conteinerizada|6|6.7862|273.66
C|perigosa_conteinerizada|7|7.2127|318.08
C|perigosa_conteinerizada|9|8.2051|336.95
C|perigosa_carga_geral|2|3.7341|212.06
C|perigosa_carga_geral|3|4.7027|237.13
C|perigosa_carga_geral|4|5.3761|257.89
C|perigosa_carga_geral|5|6.1263|272.70
C|perigosa_carga_geral|6|6.7992|275.79
C|perigosa_carga_geral|7|7.2283|320.66
C|perigosa_carga_geral|9|8.2277|340.67
C|granel_pressurizada|5|5.9504|249.68
C|granel_pressurizada|6|6.6398|255.50
C|granel_pressurizada|9|8.0871|323.48
D|granel_solido|4|4.6343|201.32
D|granel_solido|5|5.2278|214.52
D|granel_solido|6|5.8907|217.61
D|granel_solido|7|6.1067|248.80
D|granel_solido|9|6.8223|263.35
D|granel_liquido|4|4.6994|201.32
D|granel_liquido|5|5.2929|214.52
D|granel_liquido|6|5.9558|217.61
D|granel_liquido|7|6.1718|248.80
D|granel_liquido|9|6.8874|263.35
D|frigorificada|4|5.5936|234.06
D|frigorificada|5|6.2949|247.25
D|frigorificada|6|7.0803|250.34
D|frigorificada|7|7.3160|284.78
D|frigorificada|9|8.1899|300.75
D|conteinerizada|4|4.6343|201.32
D|conteinerizada|5|5.2278|214.52
D|conteinerizada|6|5.8907|217.61
D|conteinerizada|7|6.1067|248.80
D|conteinerizada|9|6.8223|263.35
D|carga_geral|4|4.6343|201.32
D|carga_geral|5|5.2278|214.52
D|carga_geral|6|5.8907|217.61
D|carga_geral|7|6.1067|248.80
D|carga_geral|9|6.8223|263.35
D|neogranel|4|4.6343|201.32
D|neogranel|5|5.2278|214.52
D|neogranel|6|5.8907|217.61
D|neogranel|7|6.1067|248.80
D|neogranel|9|6.8223|263.35
D|perigosa_granel_solido|4|5.2197|256.77
D|perigosa_granel_solido|5|5.8131|269.96
D|perigosa_granel_solido|6|6.4760|273.05
D|perigosa_granel_solido|7|6.7117|307.49
D|perigosa_granel_solido|9|7.4359|323.46
D|perigosa_granel_liquido|4|5.2359|259.44
D|perigosa_granel_liquido|5|5.8293|272.63
D|perigosa_granel_liquido|6|6.4922|275.73
D|perigosa_granel_liquido|7|6.7279|310.16
D|perigosa_granel_liquido|9|7.4521|326.13
D|perigosa_frigorificada|4|6.1208|288.50
D|perigosa_frigorificada|5|6.8222|301.69
D|perigosa_frigorificada|6|7.6076|304.78
D|perigosa_frigorificada|7|7.8688|343.44
D|perigosa_frigorificada|9|8.7539|361.25
D|perigosa_conteinerizada|4|4.9411|245.95
D|perigosa_conteinerizada|5|5.5346|259.14
D|perigosa_conteinerizada|6|6.1975|262.23
D|perigosa_conteinerizada|7|6.4332|296.67
D|perigosa_conteinerizada|9|7.1574|312.64
D|perigosa_carga_geral|4|4.9411|245.95
D|perigosa_carga_geral|5|5.5346|259.14
D|perigosa_carga_geral|6|6.1975|262.23
D|perigosa_carga_geral|7|6.4332|296.67
D|perigosa_carga_geral|9|7.1574|312.64
D|granel_pressurizada|5|5.2278|214.52
D|granel_pressurizada|6|5.8907|217.61
D|granel_pressurizada|9|6.8223|263.35
"""


def _carregar() -> dict[tuple[str, str, int], tuple[float, float]]:
    tabela = {}
    for linha in _DADOS.strip().splitlines():
        letra, tipo, eixos, ccd, cc = linha.split("|")
        tabela[(letra, tipo, int(eixos))] = (float(ccd), float(cc))
    return tabela


COEFICIENTES = _carregar()


@dataclass(frozen=True)
class Coeficiente:
    ccd: float
    cc: float


def coeficiente(tabela: str, tipo: str, eixos: int) -> Coeficiente | None:
    valores = COEFICIENTES.get((tabela, tipo, int(eixos or 0)))
    return Coeficiente(*valores) if valores else None


def eixos_de(tabela: str, tipo: str) -> list[int]:
    return [e for e in EIXOS if (tabela, tipo, e) in COEFICIENTES]


def piso(km: float | None, coef: Coeficiente | None, retorno_vazio: bool = False) -> float | None:
    if not km or coef is None:
        return None
    valor = km * coef.ccd + coef.cc
    if retorno_vazio:
        valor += FATOR_RETORNO_VAZIO * coef.ccd * km
    return valor
