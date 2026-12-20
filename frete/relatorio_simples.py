"""Relatório comparativo da Consulta Simples em Excel: ranking, regra aplicada a cada um e premissas."""
from __future__ import annotations

import io
import re
from datetime import datetime

from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .motor import subcontratacao as sub

GRAFITE, VERDE, CINZA_LINHA, DESTAQUE = "16212B", "1E8A76", "DDE3E4", "E8F4EE"
REAIS = '"R$" #,##0.00'
PORCENTO = '0.00"%"'


def _texto(valor: str) -> str:
    """Nome vindo da Receita nunca vira fórmula no Excel."""
    return "'" + valor if valor[:1] in ("=", "+", "-", "@") else valor


def _documento(documento: str) -> str:
    if len(documento) == 11:
        return f"{documento[:3]}.{documento[3:6]}.{documento[6:9]}-{documento[9:]}"
    return f"{documento[:2]}.{documento[2:5]}.{documento[5:8]}/{documento[8:12]}-{documento[12:]}"


def _arquivo(origem: str, destino: str, quando: datetime) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "", f"comparativo-subcontratados-{origem}-{destino}-{quando:%Y%m%d-%H%M}.xlsx")


def montar(empresa, creditos: list[sub.Credito], opcoes: sub.Opcoes, *, origem: str, destino: str,
           consultado_em, regime_contratante: str, agora: datetime | None = None) -> Workbook:
    agora = timezone.localtime(agora or timezone.now())
    resumo = sub.consolidar(creditos)
    livro = Workbook()
    folha = livro.active
    folha.title = "Comparativo"
    folha.sheet_view.showGridLines = False
    fino = Side(style="thin", color=CINZA_LINHA)

    folha["A1"] = "Relatório comparativo de crédito dos subcontratados"
    folha["A1"].font = Font(size=15, bold=True, color=GRAFITE)
    folha["A2"] = f"{empresa.nome} · gerado em {agora:%d/%m/%Y às %H:%M} · BrayaFrete"
    folha["A2"].font = Font(size=10, color="5B6B76")

    premissas = [
        ("Valor do frete comparado", opcoes.frete, REAIS),
        ("Rota", f"{origem} → {destino} ({'operação interna' if origem == destino else 'interestadual'})", None),
        ("ICMS da rota", opcoes.icms_rota, PORCENTO),
        ("Regime da contratante", regime_contratante, None),
        ("PIS/COFINS da contratante", opcoes.pis_cofins if opcoes.pis_cofins > 0 else "Sem crédito (fora do Lucro Real)",
         PORCENTO if opcoes.pis_cofins > 0 else None),
        ("Crédito presumido de ICMS (CPF e MEI)", opcoes.presumido_icms, '0.00"% do ICMS da rota"'),
        ("Dados da Receita consultados em", timezone.localtime(consultado_em).strftime("%d/%m/%Y %H:%M") if consultado_em else "Só CPF", None),
    ]
    linha = 4
    for rotulo, valor, formato in premissas:
        folha.cell(linha, 1, rotulo).font = Font(color="5B6B76")
        celula = folha.cell(linha, 3, valor)
        celula.font = Font(bold=True, color=GRAFITE)
        celula.alignment = Alignment(horizontal="left")
        if formato:
            celula.number_format = formato
        linha += 1

    linha += 1
    maior = resumo["maior"]
    destaques = [
        ("Maior crédito", f"{_nome(maior)} · R$ {maior.total:,.2f}" if maior else "Nenhum transportador comparável"),
        ("Diferença entre o maior e o menor", f"R$ {resumo['amplitude']:,.2f}" if resumo["amplitude"] is not None else "—"),
        ("Comparados", f"{resumo['comparaveis']} de {len(creditos)}"),
    ]
    for rotulo, valor in destaques:
        folha.cell(linha, 1, rotulo).font = Font(color="5B6B76")
        folha.cell(linha, 3, valor.replace(",", "X").replace(".", ",").replace("X", ".")).font = Font(bold=True, color=VERDE)
        linha += 1

    linha += 1
    cabecalho = ["Posição", "Transportador", "CNPJ/CPF", "UF", "Enquadramento", "Situação na Receita",
                 "Recolhimento do ICMS", "Faturamento 12 meses", "Faixa", "Alíquota efetiva do DAS", "ICMS no DAS",
                 "Regra do ICMS", "Alíquota ICMS", "Crédito ICMS", "Regra PIS/COFINS", "Alíquota PIS/COFINS",
                 "Crédito PIS/COFINS", "Crédito total", "% do frete", "Abaixo do maior", "Pendência"]
    inicio_tabela = linha
    for coluna, titulo in enumerate(cabecalho, start=1):
        celula = folha.cell(linha, coluna, titulo)
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor=GRAFITE)
        celula.alignment = Alignment(vertical="center", wrap_text=True)
    folha.row_dimensions[linha].height = 32

    for credito in creditos:
        linha += 1
        cadastro, apuracao = credito.cadastro, credito.apuracao
        recolhimento = ""
        if cadastro.regime == sub.SIMPLES:
            recolhimento = "Dentro do DAS" if credito.escolha.dentro_do_das else "Fora do DAS (apuração regular)"
            if apuracao and not apuracao.icms_no_das:
                recolhimento = "Fora do DAS (acima do sublimite)"
        valores = [
            credito.posicao or "—", _texto(_nome(credito)), _documento(cadastro.documento), cadastro.uf,
            _enquadramento(cadastro),
            "Não consultada (CPF)" if cadastro.regime == sub.CPF else (cadastro.situacao or "—").capitalize(),
            recolhimento,
            credito.escolha.rbt12 if cadastro.regime == sub.SIMPLES and credito.escolha.dentro_do_das else None,
            f"{apuracao.faixa}ª" if apuracao else None,
            apuracao.das_transporte if apuracao else None,
            apuracao.icms if apuracao and apuracao.icms_no_das else None,
            credito.regra_icms, credito.icms_aliquota, credito.icms, credito.regra_pis_cofins,
            credito.pis_cofins_aliquota, credito.pis_cofins, credito.total,
            credito.total / opcoes.frete * 100 if credito.total is not None else None,
            credito.diferenca if credito.posicao and not credito.maior else None,
            credito.pendencia,
        ]
        for coluna, valor in enumerate(valores, start=1):
            celula = folha.cell(linha, coluna, valor)
            celula.border = Border(bottom=fino)
            celula.alignment = Alignment(vertical="top", wrap_text=coluna in (2, 5, 12, 15, 21))
            if credito.maior:
                celula.fill = PatternFill("solid", fgColor=DESTAQUE)
        for coluna in (8, 14, 17, 18, 20):
            folha.cell(linha, coluna).number_format = REAIS
        for coluna in (10, 11, 13, 16, 19):
            folha.cell(linha, coluna).number_format = PORCENTO
        folha.cell(linha, 18).font = Font(bold=True)

    larguras = [9, 34, 20, 6, 26, 16, 22, 16, 7, 13, 11, 40, 11, 14, 26, 12, 15, 15, 10, 14, 40]
    for coluna, largura in enumerate(larguras, start=1):
        folha.column_dimensions[get_column_letter(coluna)].width = largura
    folha.freeze_panes = folha.cell(inicio_tabela + 1, 3)
    folha.auto_filter.ref = f"A{inicio_tabela}:{get_column_letter(len(cabecalho))}{linha}"

    linha += 2
    for nota in NOTAS:
        folha.cell(linha, 1, nota).font = Font(size=9, color="5B6B76")
        linha += 1
    folha.page_setup.orientation = "landscape"
    folha.page_setup.fitToWidth = 1
    folha.sheet_properties.pageSetUpPr.fitToPage = True
    return livro


NOTAS = (
    "Como o crédito é calculado, por enquadramento:",
    "• Simples Nacional dentro do DAS: faixa e alíquota efetiva pelo faturamento de 12 meses do fornecedor (LC 123/2006, "
    "art. 18, § 5º-E: Anexo III sem o ISS, mais o ICMS do Anexo I); o crédito de ICMS é a parcela do ICMS dentro do DAS.",
    "• Simples Nacional fora do DAS (apuração regular ou acima do sublimite de R$ 3,6 milhões): ICMS pela alíquota da rota.",
    "• Lucro Presumido e Lucro Real: ICMS destacado pela alíquota da rota e PIS/COFINS integral.",
    "• Simples, MEI e pessoa física: PIS/COFINS presumido de 75% das alíquotas (Lei 10.833/2003, art. 3º, §§ 19 e 20).",
    "• MEI e pessoa física: ICMS por crédito presumido, no % do ICMS da rota informado acima.",
    "Valores estimados para comparar transportadores. O crédito efetivo depende do CT-e, da escrituração e da legislação "
    "da UF; confirme com a contabilidade.",
)


def _enquadramento(cadastro: sub.Cadastro) -> str:
    if not cadastro.tributacao:
        return cadastro.nome_regime
    if cadastro.tributacao.startswith(cadastro.nome_regime):
        return cadastro.tributacao                                  # "Lucro Real · 2025"
    return f"{cadastro.nome_regime} ({cadastro.tributacao})"      # ex.: "… (Lucro Arbitrado · 2024)"


def _nome(credito: sub.Credito | None) -> str:
    if credito is None:
        return ""
    return credito.cadastro.nome or ("Transportador autônomo" if credito.cadastro.regime == sub.CPF else credito.cadastro.documento)


def resposta(empresa, creditos, opcoes, *, origem, destino, consultado_em, regime_contratante) -> HttpResponse:
    agora = timezone.now()
    livro = montar(empresa, creditos, opcoes, origem=origem, destino=destino, consultado_em=consultado_em,
                   regime_contratante=regime_contratante, agora=agora)
    dados = io.BytesIO()
    livro.save(dados)
    resposta_http = HttpResponse(
        dados.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resposta_http["Content-Disposition"] = f'attachment; filename="{_arquivo(origem, destino, timezone.localtime(agora))}"'
    return resposta_http
