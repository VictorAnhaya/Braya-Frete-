"""Consulta de regime dos subcontratados: quanto crédito a transportadora recupera com cada um.

Para o mesmo frete e a mesma rota, compara até 15 transportadores (CNPJ ou CPF) pelo crédito de ICMS e de
PIS/COFINS que a contratação gera. Fluxo: validar os documentos → consultar o cadastro na Receita → identificar o
enquadramento → aplicar a regra de cada um → consolidar, comparar e ordenar.

- Simples Nacional, dentro do DAS: o fornecedor informa o faturamento dos últimos 12 meses (RBT12); com ele saem a
  faixa e a alíquota efetiva, e o crédito de ICMS é a parcela do ICMS dentro do DAS (`simples_nacional`).
- Simples Nacional, fora do DAS (apuração regular do ICMS, ou faturamento acima do sublimite): alíquota da rota.
- Simples e MEI: PIS/COFINS presumido de 75% das alíquotas (Lei 10.833/2003, art. 3º, §§ 19 e 20).
- Lucro Presumido e Lucro Real: ICMS pela alíquota da rota e PIS/COFINS integral. O regime do fornecedor não muda a
  alíquota do crédito da contratante; os dois ficam separados para o relatório mostrar o enquadramento de cada um.
- MEI: ICMS por crédito presumido, um % do ICMS da rota informado pelo usuário.
- Pessoa física (transportador autônomo): ICMS presumido como o MEI e PIS/COFINS presumido de 75% (§ 19, I).

O crédito de PIS/COFINS só existe quando a contratante está no Lucro Real (não cumulativo).
Este módulo só calcula: a consulta à Receita fica em `frete.consulta_cnpj`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from . import simples_nacional as sn

LIMITE_DOCUMENTOS = 15
FRACAO_PIS_COFINS_PRESUMIDO = 0.75

CPF, MEI, SIMPLES, PRESUMIDO, REAL, NORMAL, ERRO = "cpf", "mei", "simples", "presumido", "real", "normal", "erro"
REGIMES = {
    SIMPLES: "Simples Nacional",
    PRESUMIDO: "Lucro Presumido",
    REAL: "Lucro Real",
    NORMAL: "Lucro Presumido ou Real",   # fora do Simples, sem forma de tributação declarada na base pública
    MEI: "MEI",
    CPF: "Pessoa física (autônomo)",
    ERRO: "Não identificado",
}
REGIMES_NORMAIS = (PRESUMIDO, REAL, NORMAL)

_SEPARADORES = re.compile(r"[\s,;]+")
_PESOS_CNPJ = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)


# Documentos ----------------------------------------------------------------------------------------------------------

def limpar(texto: str) -> str:
    """Tira máscara e espaços; o CNPJ alfanumérico (a partir de jul/2026) mantém as letras, em maiúsculas."""
    return re.sub(r"[^0-9A-Za-z]", "", texto or "").upper()


def _cpf_valido(cpf: str) -> bool:
    if not re.fullmatch(r"\d{11}", cpf) or len(set(cpf)) == 1:
        return False
    for tamanho in (9, 10):
        soma = sum(int(cpf[i]) * (tamanho + 1 - i) for i in range(tamanho))
        if (soma * 10 % 11) % 10 != int(cpf[tamanho]):
            return False
    return True


def _cnpj_valido(cnpj: str) -> bool:
    """CNPJ numérico ou alfanumérico (IN RFB 2.229/2024): cada caractere vale o código ASCII − 48; DVs numéricos."""
    if not re.fullmatch(r"[0-9A-Z]{12}\d{2}", cnpj) or len(set(cnpj)) == 1:
        return False
    valores = [ord(c) - 48 for c in cnpj]
    for tamanho in (12, 13):
        pesos = _PESOS_CNPJ[13 - tamanho:]
        resto = sum(v * p for v, p in zip(valores[:tamanho], pesos)) % 11
        if (0 if resto < 2 else 11 - resto) != valores[tamanho]:
            return False
    return True


def tipo(documento: str) -> str:
    """"cpf", "cnpj" ou "" (inválido)."""
    if len(documento) == 11 and _cpf_valido(documento):
        return "cpf"
    if len(documento) == 14 and _cnpj_valido(documento):
        return "cnpj"
    return ""


@dataclass
class Leitura:
    documentos: list[str] = field(default_factory=list)
    invalidos: list[str] = field(default_factory=list)
    excedentes: int = 0


def ler_documentos(texto: str) -> Leitura:
    """Separa por linha, vírgula, ponto e vírgula ou espaço; tira repetidos; para em 15."""
    leitura = Leitura()
    for pedaco in _SEPARADORES.split(texto or ""):
        if not pedaco:
            continue
        documento = limpar(pedaco)
        if not tipo(documento):
            leitura.invalidos.append(pedaco)
        elif documento not in leitura.documentos:
            if len(leitura.documentos) < LIMITE_DOCUMENTOS:
                leitura.documentos.append(documento)
            else:
                leitura.excedentes += 1
    return leitura


# Cadastro ------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Cadastro:
    documento: str
    regime: str
    nome: str = ""
    situacao: str = ""          # situação cadastral na Receita (ATIVA, BAIXADA, INAPTA...)
    tributacao: str = ""        # última forma de tributação declarada (ex.: "Lucro Presumido · 2025")
    uf: str = ""
    erro: str = ""

    @property
    def ativo(self) -> bool:
        return self.regime == CPF or self.situacao == "ATIVA"

    @property
    def nome_regime(self) -> str:
        return REGIMES[self.regime]

    def como_dict(self) -> dict:
        return {"regime": self.regime, "nome": self.nome, "situacao": self.situacao, "tributacao": self.tributacao,
                "uf": self.uf}

    @classmethod
    def de_dict(cls, documento: str, dados: dict) -> "Cadastro":
        regime = dados.get("regime") if dados.get("regime") in REGIMES else ERRO
        if regime == NORMAL:   # cache gravado antes da separação entre Presumido e Real
            regime = _regime_da_tributacao(str(dados.get("tributacao", "")))
        return cls(documento, regime, str(dados.get("nome", "")), str(dados.get("situacao", "")),
                   str(dados.get("tributacao", "")), str(dados.get("uf", "")))


def pessoa_fisica(cpf: str) -> Cadastro:
    return Cadastro(cpf, CPF)


def com_erro(documento: str, mensagem: str) -> Cadastro:
    return Cadastro(documento, ERRO, erro=mensagem)


def _sim(valor) -> bool:
    return valor is True or str(valor).strip().upper() in ("SIM", "S", "TRUE")


def _ultima_tributacao(regimes) -> str:
    """Forma de tributação do ano mais recente declarado à Receita (ex.: "Lucro Presumido · 2025")."""
    anos = [r for r in regimes or [] if isinstance(r, dict) and r.get("forma_de_tributacao")]
    if not anos:
        return ""
    ultimo = max(anos, key=lambda r: r.get("ano") or 0)
    palavras = str(ultimo["forma_de_tributacao"]).strip().lower().split()
    forma = " ".join(p if p in ("de", "do", "da", "dos", "das") else p.capitalize() for p in palavras)
    return f"{forma} · {ultimo['ano']}" if ultimo.get("ano") else forma


def _regime_da_tributacao(tributacao: str) -> str:
    texto = tributacao.upper()
    if texto.startswith("LUCRO REAL"):
        return REAL
    if texto.startswith("LUCRO PRESUMIDO"):
        return PRESUMIDO
    return NORMAL


def cadastro_brasilapi(cnpj: str, dados: dict) -> Cadastro:
    """Resposta de https://brasilapi.com.br/api/cnpj/v1/{cnpj} (base pública de CNPJ da Receita)."""
    if _sim(dados.get("opcao_pelo_mei")):
        regime = MEI
    elif _sim(dados.get("opcao_pelo_simples")):
        regime = SIMPLES
    else:
        regime = NORMAL
    tributacao = "" if regime != NORMAL else _ultima_tributacao(dados.get("regime_tributario"))
    if regime == NORMAL:
        regime = _regime_da_tributacao(tributacao)
    return Cadastro(
        cnpj, regime, nome=str(dados.get("razao_social") or ""),
        situacao=str(dados.get("descricao_situacao_cadastral") or "").upper(),
        tributacao=tributacao, uf=str(dados.get("uf") or ""),
    )


def cadastro_cnpjws(cnpj: str, dados: dict) -> Cadastro:
    """Resposta de https://publica.cnpj.ws/cnpj/{cnpj}, usada quando a BrasilAPI não responde."""
    simples = dados.get("simples") or {}
    estabelecimento = dados.get("estabelecimento") or {}
    if _sim(simples.get("mei")):
        regime = MEI
    elif _sim(simples.get("simples")):
        regime = SIMPLES
    else:
        regime = NORMAL
    return Cadastro(
        cnpj, regime, nome=str(dados.get("razao_social") or ""),
        situacao=str(estabelecimento.get("situacao_cadastral") or "").upper(),
        uf=str((estabelecimento.get("estado") or {}).get("sigla") or ""),
    )


# Crédito -------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Opcoes:
    """Escolhas da tela que valem para todos: o frete comparado, a rota e as regras de crédito."""
    frete: float
    icms_rota: float                 # % da rota (interna ou interestadual)
    presumido_icms: float            # % do ICMS da rota que vira crédito para CPF e MEI
    pis_cofins: float                # % cheio de PIS+COFINS da contratante (0 fora do Lucro Real)


@dataclass(frozen=True)
class Escolha:
    """Por transportador do Simples: forma de recolhimento do ICMS e o faturamento de 12 meses pedido a ele."""
    dentro_do_das: bool = True
    rbt12: float | None = None


@dataclass(frozen=True)
class Credito:
    cadastro: Cadastro
    escolha: Escolha
    icms_aliquota: float | None      # % aplicado sobre o frete
    icms: float | None
    pis_cofins_aliquota: float | None
    pis_cofins: float | None
    regra_icms: str
    regra_pis_cofins: str
    pendencia: str = ""
    apuracao: sn.Apuracao | None = None   # faixa e alíquota efetiva do Simples (dentro do DAS)
    posicao: int | None = None
    diferenca: float | None = None   # quanto fica abaixo do maior crédito

    @property
    def total(self) -> float | None:
        if self.icms is None or self.pis_cofins is None:
            return None
        return self.icms + self.pis_cofins

    @property
    def comparavel(self) -> bool:
        return self.total is not None and self.cadastro.ativo and not self.pendencia

    @property
    def maior(self) -> bool:
        return self.posicao == 1


def _fmt(valor: float) -> str:
    texto = f"{valor:.4f}".rstrip("0").rstrip(".")
    return texto.replace(".", ",") + "%"


def calcular(cadastro: Cadastro, opcoes: Opcoes, escolha: Escolha | None = None) -> Credito:
    escolha = escolha or Escolha()
    if cadastro.regime == ERRO:
        return Credito(cadastro, escolha, None, None, None, None, "", "", pendencia=cadastro.erro or "Regime não identificado.")

    pendencia, apuracao = "", None
    if cadastro.regime in (CPF, MEI):
        icms_aliquota = opcoes.icms_rota * opcoes.presumido_icms / 100
        regra_icms = f"Presumido: {_fmt(opcoes.presumido_icms)} do ICMS da rota ({_fmt(opcoes.icms_rota)})"
    elif cadastro.regime == SIMPLES and escolha.dentro_do_das:
        icms_aliquota, regra_icms, pendencia, apuracao = _simples_dentro_do_das(escolha.rbt12, opcoes)
    elif cadastro.regime == SIMPLES:
        icms_aliquota = opcoes.icms_rota
        regra_icms = f"Fora do DAS: apuração regular, alíquota da rota ({_fmt(opcoes.icms_rota)})"
    else:
        icms_aliquota = opcoes.icms_rota
        regra_icms = f"Destacado no CT-e: alíquota da rota ({_fmt(opcoes.icms_rota)})"

    if opcoes.pis_cofins <= 0:
        pis_cofins_aliquota, regra_pis_cofins = 0.0, "Sem crédito: contratante fora do Lucro Real"
    elif cadastro.regime in REGIMES_NORMAIS:
        pis_cofins_aliquota, regra_pis_cofins = opcoes.pis_cofins, f"Integral ({_fmt(opcoes.pis_cofins)})"
    else:
        pis_cofins_aliquota = opcoes.pis_cofins * FRACAO_PIS_COFINS_PRESUMIDO
        regra_pis_cofins = f"75% de {_fmt(opcoes.pis_cofins)}"

    icms = None if icms_aliquota is None else round(opcoes.frete * icms_aliquota / 100, 2)
    pis_cofins = round(opcoes.frete * pis_cofins_aliquota / 100, 2)
    if not cadastro.ativo and not pendencia:
        pendencia = f"Situação na Receita: {cadastro.situacao or 'não informada'}. Não entra na comparação."
    return Credito(cadastro, escolha, icms_aliquota, icms, pis_cofins_aliquota, pis_cofins, regra_icms, regra_pis_cofins,
                   pendencia, apuracao)


def _simples_dentro_do_das(rbt12: float | None, opcoes: Opcoes):
    """ICMS dentro do DAS: faixa e alíquota efetiva pelo faturamento de 12 meses informado pelo fornecedor."""
    if rbt12 is None:
        return None, "Dentro do DAS", "Solicite ao fornecedor o faturamento dos últimos 12 meses (RBT12).", None
    apuracao = sn.apurar(rbt12)
    if apuracao is None:
        return (None, "Dentro do DAS", "Faturamento acima de R$ 4,8 milhões: o fornecedor não cabe no Simples. "
                "Confirme o regime com ele.", None)
    if not apuracao.icms_no_das:
        return (opcoes.icms_rota, f"{apuracao.faixa}ª faixa, acima do sublimite: ICMS fora do DAS, alíquota da rota "
                f"({_fmt(opcoes.icms_rota)})", "", apuracao)
    return (apuracao.icms, f"{apuracao.faixa}ª faixa · ICMS de {_fmt(round(apuracao.icms, 2))} dentro do DAS de "
            f"{_fmt(round(apuracao.das_transporte, 2))}", "", apuracao)


def consolidar(creditos: list[Credito]) -> dict:
    """Resumo do comparativo: o maior e o menor crédito, a diferença entre eles e quantos ficaram de fora."""
    ranqueados = [c for c in creditos if c.posicao]
    maior = ranqueados[0] if ranqueados else None
    menor = ranqueados[-1] if len(ranqueados) > 1 else None
    por_regime: dict[str, int] = {}
    for credito in creditos:
        por_regime[credito.cadastro.nome_regime] = por_regime.get(credito.cadastro.nome_regime, 0) + 1
    return {
        "maior": maior, "menor": menor, "comparaveis": len(ranqueados), "fora": len(creditos) - len(ranqueados),
        "amplitude": round(maior.total - menor.total, 2) if maior and menor else None,
        "por_regime": por_regime,
    }


def comparar(cadastros: list[Cadastro], opcoes: Opcoes, escolhas: dict[str, Escolha] | None = None) -> list[Credito]:
    """Ordena do maior para o menor crédito total; quem tem pendência ou não está ativo vai para o fim, sem posição."""
    escolhas = escolhas or {}
    creditos = [calcular(c, opcoes, escolhas.get(c.documento)) for c in cadastros]
    comparaveis = sorted((c for c in creditos if c.comparavel), key=lambda c: -c.total)
    outros = [c for c in creditos if not c.comparavel]
    maior = comparaveis[0].total if comparaveis else None
    ordenados = [replace(c, posicao=i, diferenca=round(maior - c.total, 2)) for i, c in enumerate(comparaveis, start=1)]
    return ordenados + outros
