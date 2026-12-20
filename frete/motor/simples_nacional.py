"""Faixa e alíquota efetiva do Simples Nacional para transporte intermunicipal e interestadual de cargas.

Pela LC 123/2006, art. 18, § 5º-E, o transporte de cargas é tributado pelo Anexo III, deduzida a parcela do ISS e
acrescida a parcela do ICMS prevista no Anexo I. Com a receita bruta dos últimos 12 meses (RBT12) do fornecedor:

    alíquota efetiva = (RBT12 × alíquota nominal − parcela a deduzir) / RBT12      (Anexo I e Anexo III)
    ICMS no DAS      = efetiva do Anexo I × % do ICMS na repartição da faixa
    ISS deduzido     = efetiva do Anexo III × % do ISS na repartição, limitado a 5% (nota do Anexo III)
    DAS do transporte = efetiva do Anexo III − ISS deduzido + ICMS no DAS

Acima do sublimite (R$ 3,6 milhões) o ICMS sai do DAS e é apurado por fora; acima do teto (R$ 4,8 milhões) a empresa
deixa o Simples. Tabelas da LC 155/2016, em vigor desde 2018.
"""
from __future__ import annotations

from dataclasses import dataclass

SUBLIMITE = 3_600_000.0
TETO = 4_800_000.0
ISS_MAXIMO = 5.0


@dataclass(frozen=True)
class Faixa:
    ate: float           # receita bruta em 12 meses
    aliquota: float      # % nominal
    deduzir: float       # parcela a deduzir (R$)
    reparticao: float    # % do imposto que interessa (ICMS no Anexo I, ISS no Anexo III) dentro da alíquota efetiva


ANEXO_I = (   # comércio: só a parcela do ICMS entra no cálculo do transporte
    Faixa(180_000, 4.00, 0, 34.00),
    Faixa(360_000, 7.30, 5_940, 34.00),
    Faixa(720_000, 9.50, 13_860, 33.50),
    Faixa(1_800_000, 10.70, 22_500, 33.50),
    Faixa(3_600_000, 14.30, 87_300, 33.50),
    Faixa(4_800_000, 19.00, 378_000, 0.00),     # 6ª faixa: ICMS fora do DAS (sublimite)
)
ANEXO_III = (   # serviços: a parcela do ISS sai do cálculo do transporte
    Faixa(180_000, 6.00, 0, 33.50),
    Faixa(360_000, 11.20, 9_360, 32.00),
    Faixa(720_000, 13.50, 17_640, 32.50),
    Faixa(1_800_000, 16.00, 35_640, 32.50),
    Faixa(3_600_000, 21.00, 125_640, 33.50),
    Faixa(4_800_000, 33.00, 648_000, 0.00),     # 6ª faixa: ISS fora do DAS
)


@dataclass(frozen=True)
class Apuracao:
    rbt12: float
    faixa: int                # 1 a 6
    efetiva_anexo_i: float    # %
    efetiva_anexo_iii: float  # %
    iss_deduzido: float       # % da receita
    icms: float               # % da receita: parcela do ICMS dentro do DAS (0 acima do sublimite)
    das_transporte: float     # % da receita: alíquota efetiva do DAS do transporte

    @property
    def icms_no_das(self) -> bool:
        return self.rbt12 <= SUBLIMITE


def _efetiva(faixa: Faixa, rbt12: float) -> float:
    return (rbt12 * faixa.aliquota / 100 - faixa.deduzir) / rbt12 * 100


def numero_da_faixa(rbt12: float) -> int:
    return next(i for i, faixa in enumerate(ANEXO_III, start=1) if rbt12 <= faixa.ate)


def apurar(rbt12: float | None) -> Apuracao | None:
    """None quando o faturamento não serve (vazio, zero ou acima do teto de R$ 4,8 milhões)."""
    if rbt12 is None or rbt12 <= 0 or rbt12 > TETO:
        return None
    numero = numero_da_faixa(rbt12)
    anexo_i, anexo_iii = ANEXO_I[numero - 1], ANEXO_III[numero - 1]
    efetiva_i, efetiva_iii = _efetiva(anexo_i, rbt12), _efetiva(anexo_iii, rbt12)
    iss = min(efetiva_iii * anexo_iii.reparticao / 100, ISS_MAXIMO)
    icms = efetiva_i * anexo_i.reparticao / 100
    return Apuracao(rbt12, numero, round(efetiva_i, 4), round(efetiva_iii, 4), round(iss, 4), round(icms, 4),
                    round(efetiva_iii - iss + icms, 4))
