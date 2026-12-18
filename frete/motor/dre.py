"""DRE da transportadora → custo por km, índice de custo fixo e ponto de equilíbrio.

Lê a DRE contábil ou gerencial (Excel, CSV, PDF com texto ou texto colado), separa conta e valores e classifica cada
linha (receita, dedução, custo variável, custo fixo, já na tabela, subtotal ou ignorar). A classificação automática
é um ponto de partida: a tela deixa revisar linha a linha.

    MC%                   = (receita − deduções − variáveis) ÷ receita
    custo fixo mensal     = fixos ÷ meses
    índice de custo fixo  = fixos ÷ receita
    faturamento de equilíbrio por mês = custo fixo mensal ÷ MC%
    margem de segurança   = (receita mensal − equilíbrio) ÷ receita mensal
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass

from .parametros import numero_br

CLASSES = {
    "receita": "Receita bruta",
    "deducao": "Dedução da receita",
    "variavel": "Custo variável",
    "fixo": "Custo/despesa fixa",
    "ja_na_tabela": "Já na tabela",
    "subtotal": "Subtotal/total",
    "ignorar": "Ignorar",
}
COLUNA_ULTIMA = "ultima"
MAX_LINHAS = 1500
MAX_COLUNAS = 40
MAX_PAGINAS_PDF = 40
MAX_ARQUIVO = 15 * 1024 * 1024


class DreIlegivel(ValueError):
    pass


@dataclass(frozen=True)
class Planilha:
    linhas: list[dict]      # [{"conta": str, "valores": [float | None, ...]}]
    colunas: list[str]


def _normal(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", sem_acento).strip().lower()


# Conta com código contábil na frente ("3.1.01 - Combustíveis"): o código sai do nome.
_CODIGO = re.compile(r"^\s*[\d.]+\s*[-–]?\s+(?=\D)")
_NUMERO_TEXTO = re.compile(r"(?<![\d/])\(?-?\s*(?:R\$\s*)?-?\d{1,3}(?:\.\d{3})*,\d{1,2}\)?(?:\s*[DC]\b)?|(?<![\d/])\(?-?\s*(?:R\$\s*)?-?\d+,\d{1,2}\)?(?:\s*[DC]\b)?")


def _limpa_conta(texto: str) -> str:
    texto = re.sub(r"\s+", " ", str(texto or "")).strip()
    return _CODIGO.sub("", texto)[:160]


def _valor_texto(token: str) -> float | None:
    token = re.sub(r"\s*[DC]$", "", token.strip())
    return numero_br(token)


def ler_texto(texto: str) -> Planilha:
    """DRE colada ou extraída de PDF: cada linha é "nome da conta ... 1.234,56 [2.345,67]"."""
    linhas = []
    for bruta in (texto or "").splitlines()[: MAX_LINHAS * 2]:
        achados = list(_NUMERO_TEXTO.finditer(bruta))
        if not achados:
            continue
        conta = _limpa_conta(bruta[: achados[0].start()].rstrip(" .:-–|\t"))
        if not re.search(r"[A-Za-zÀ-ú]", conta):
            continue
        linhas.append({"conta": conta, "valores": [_valor_texto(a.group()) for a in achados][:MAX_COLUNAS]})
        if len(linhas) >= MAX_LINHAS:
            break
    largura = max((len(l["valores"]) for l in linhas), default=0)
    for linha in linhas:
        linha["valores"] += [None] * (largura - len(linha["valores"]))
    return Planilha(linhas, [f"Valor {i + 1}" for i in range(largura)])


def _de_tabela(linhas_brutas) -> Planilha:
    """Planilha: a conta é o primeiro texto da linha; números em qualquer coluna à direita dela."""
    registros, cabecalho, colunas_com_numero = [], {}, set()
    for linha in linhas_brutas:
        celulas = list(linha)[:MAX_COLUNAS]
        conta, numeros = "", {}
        for indice, celula in enumerate(celulas):
            if celula is None or (isinstance(celula, str) and not celula.strip()):
                continue
            numero = celula if isinstance(celula, (int, float)) and not isinstance(celula, bool) else None
            if numero is None and isinstance(celula, str) and re.fullmatch(r"\s*\(?-?\s*(R\$)?\s*-?[\d.]+(,\d+)?\)?\s*[DC]?\s*", celula):
                numero = _valor_texto(celula)
            if numero is not None and conta:
                numeros[indice] = float(numero)
            elif numero is None and not conta:
                conta = _limpa_conta(str(celula))
            elif numero is None and not numeros:
                cabecalho.setdefault(indice, str(celula).strip()[:30])
        if conta and numeros and not registros and all(float(v).is_integer() and 1900 <= v <= 2100 for v in numeros.values()):
            cabecalho.update({i: str(int(v)) for i, v in numeros.items()})  # linha de títulos com os anos
        elif conta and numeros:
            registros.append((conta, numeros))
            colunas_com_numero.update(numeros)
        elif conta and not numeros and not registros:
            for indice, celula in enumerate(celulas):
                if isinstance(celula, (str, int)) and str(celula).strip() and indice:
                    cabecalho[indice] = str(celula).strip()[:30]
        if len(registros) >= MAX_LINHAS:
            break
    ordem = sorted(colunas_com_numero)
    linhas = [{"conta": conta, "valores": [numeros.get(i) for i in ordem]} for conta, numeros in registros]
    return Planilha(linhas, [cabecalho.get(i) or f"Coluna {i + 1}" for i in ordem])


def ler_arquivo(nome: str, dados: bytes) -> Planilha:
    if len(dados) > MAX_ARQUIVO:
        raise DreIlegivel("Arquivo maior que 15 MB")
    extensao = nome.lower().rsplit(".", 1)[-1] if "." in nome else ""
    try:
        if extensao in ("xlsx", "xlsm"):
            from openpyxl import load_workbook

            from .arquivos import conferir_xlsx
            try:
                conferir_xlsx(dados)  # bomba de descompressão: recusa antes de abrir
            except ValueError as erro:
                raise DreIlegivel(str(erro))
            livro = load_workbook(io.BytesIO(dados), read_only=True, data_only=True)
            planilha = _de_tabela(livro.worksheets[0].iter_rows(max_row=MAX_LINHAS * 2, values_only=True))
            livro.close()
        elif extensao == "xls":
            import xlrd
            livro = xlrd.open_workbook(file_contents=dados)
            aba = livro.sheet_by_index(0)
            planilha = _de_tabela(aba.row_values(i) for i in range(min(aba.nrows, MAX_LINHAS * 2)))
        elif extensao in ("csv", "txt"):
            texto = _decodificar(dados)
            if extensao == "txt":
                planilha = ler_texto(texto)
            else:
                try:
                    dialeto = csv.Sniffer().sniff(texto[:4096], delimiters=";,\t")
                except csv.Error:
                    dialeto = csv.excel
                    dialeto.delimiter = ";"
                planilha = _de_tabela(csv.reader(io.StringIO(texto), dialeto))
        elif extensao == "pdf":
            from pypdf import PdfReader
            leitor = PdfReader(io.BytesIO(dados))
            texto = "\n".join((pagina.extract_text() or "") for pagina in leitor.pages[:MAX_PAGINAS_PDF])
            planilha = ler_texto(texto)
        else:
            raise DreIlegivel("Envie a DRE em .xlsx, .xls, .csv ou .pdf (ou cole o texto)")
    except DreIlegivel:
        raise
    except Exception as erro:  # arquivo corrompido ou protegido: a mensagem vai para a tela, sem detalhes internos
        raise DreIlegivel(f"Não foi possível ler {nome}: arquivo corrompido, protegido ou em formato diferente") from erro
    if not planilha.linhas:
        raise DreIlegivel("Nenhuma linha com conta e valor encontrada. Se o PDF for imagem (escaneado), cole o texto da DRE.")
    return planilha


def _decodificar(dados: bytes) -> str:
    for codificacao in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return dados.decode(codificacao)
        except UnicodeDecodeError:
            continue
    return dados.decode("latin-1", errors="replace")


# Classificação automática ------------------------------------------------------------------------------------------

_TOTAL_RECEITA = re.compile(r"receita (operacional )?bruta|faturamento bruto|receita bruta (de|com) (vendas|servicos|fretes)")
_REGRAS = [
    ("ignorar", re.compile(r"imposto de renda|contribuicao social|\birpj\b|\bcsll\b|provisao para (o )?ir|receitas? financeiras?|"
                           r"rendimentos? de aplica|outras receitas|receitas? nao operaciona|venda de (ativo|imobilizado)")),
    ("subtotal", re.compile(r"^\(?=\)?|receita (operacional )?liquida|lucro|prejuizo|resultado|^total|\btotal\b|ebitda|lajida|"
                            r"margem (bruta|de contribuicao)|^(deducoes|deducoes da receita( bruta)?|custos?|despesas|"
                            r"custos? (dos|de) servicos( prestados)?|custos? operacionais|despesas operacionais|"
                            r"despesas (gerais e )?administrativas( e gerais)?|despesas com vendas|despesas financeiras liquidas)$")),
    ("receita", re.compile(_TOTAL_RECEITA.pattern + r"|receitas? (de|com) (fretes?|servicos|transportes?)|prestacao de servicos de transporte")),
    ("deducao", re.compile(r"deduc|devoluc|abatimento|\bicms\b|\biss\b|\bpis\b|cofins|simples nacional|\bdas\b|"
                           r"impostos? (sobre|incidentes)|tributos sobre (a receita|vendas|servicos)|cancelamentos?|descontos? concedidos")),
    ("ja_na_tabela", re.compile(r"pedagi|vale.?pedagio|seguro (de|da|das) cargas?|\brctr|gerenciamento de risco|\bgris\b|ad valorem")),
    ("variavel", re.compile(r"combustiv|diesel|gasolina|oleo|lubrific|\barla\b|pneu|recapag|manutenc|pecas|oficina|lavage|"
                            r"comiss|fretes? (de |com )?terceiros|agregad|subcontrat|carreteiro|diarias?|hospedag|alimentac|"
                            r"viage|estadia|carga e descarga|\bchapa|descarga|balsa|travessia")),
    ("fixo", re.compile(r"salari|ordenado|folha|encargo|\binss\b|\bfgts\b|ferias|13|decimo|pro.?labore|beneficio|vale.?(transporte|refeicao|alimentacao)|"
                        r"plano de saude|aluguel|arrendament|deprecia|amortiza|seguro|\bipva\b|licenciament|rastreament|monitorament|"
                        r"administrativ|contab|honorario|telefon|internet|energia|agua|software|sistema|juros|financeir|tarifa|"
                        r"bancari|leasing|consorcio|despesas gerais|material de (escritorio|consumo|expediente)|limpeza|vigilanc|"
                        r"seguranca|marketing|publicidade|condominio|\biptu\b|taxas?\b|pessoal|treinament|uniforme|epi\b|"
                        r"medicina|exames|cursos|viagens administrativas|despesas diversas|outras despesas")),
]


def classificar(linhas: list[dict]) -> list[str]:
    """Classe sugerida para cada linha. Contas que não casam com nenhuma regra herdam a seção em que estão
    (debaixo de "Custos", custo variável; debaixo de "Despesas", fixo) e, fora delas, ficam em "Ignorar"."""
    classes, secao = [], ""
    tem_total_receita = any(_TOTAL_RECEITA.search(_normal(l["conta"])) for l in linhas)
    for linha in linhas:
        nome = _normal(re.sub(r"^\(?[-+=]\)?\s*", "", linha["conta"])) or _normal(linha["conta"])
        original = _normal(linha["conta"])
        classe = next((c for c, regra in _REGRAS if regra.search(nome) or (c == "subtotal" and regra.search(original))), "")
        if classe == "subtotal":
            if re.search(r"^(custos?|custos? (dos|de) servicos|custos? operacionais)", nome):
                secao = "variavel"
            elif re.search(r"^despesas", nome):
                secao = "fixo"
            elif re.search(r"deduc", nome):
                secao = "deducao"
            elif re.search(r"lucro|resultado|receita (operacional )?liquida", nome):
                secao = ""
        elif classe == "receita" and tem_total_receita and not _TOTAL_RECEITA.search(nome):
            classe = "ignorar"  # detalhe da receita bruta, que já está somada na linha total
        if not classe:
            classe = secao if secao in ("variavel", "fixo", "deducao") else "ignorar"
        classes.append(classe)
    return classes


# Resultado ---------------------------------------------------------------------------------------------------------

def valor_da_linha(linha: dict, coluna) -> float | None:
    valores = linha.get("valores") or []
    if coluna == COLUNA_ULTIMA or coluna in (None, ""):
        return next((v for v in reversed(valores) if v is not None), None)
    try:
        return valores[int(coluna)]
    except (ValueError, IndexError, TypeError):
        return None


@dataclass(frozen=True)
class ResultadoDre:
    receita: float
    deducoes: float
    variaveis: float
    fixos: float
    ja_na_tabela: float
    meses: int
    km: float | None

    @property
    def tem_receita(self) -> bool:
        return self.receita > 0

    @property
    def variavel_sobre_receita(self) -> float | None:
        return self.variaveis / self.receita if self.receita else None

    @property
    def custo_fixo_mensal(self) -> float:
        return self.fixos / self.meses if self.meses else 0.0

    @property
    def indice_custo_fixo(self) -> float | None:
        return self.fixos / self.receita if self.receita else None

    @property
    def variavel_km(self) -> float | None:
        return self.variaveis / self.km if self.km else None

    @property
    def fixo_km(self) -> float | None:
        return self.fixos / self.km if self.km else None

    @property
    def total_km(self) -> float | None:
        return self.variavel_km + self.fixo_km if self.km else None

    @property
    def receita_mensal(self) -> float:
        return self.receita / self.meses if self.meses else 0.0

    @property
    def margem_contribuicao(self) -> float | None:
        return (self.receita - self.deducoes - self.variaveis) / self.receita if self.receita else None

    @property
    def equilibrio_mensal(self) -> float | None:
        mc = self.margem_contribuicao
        return self.custo_fixo_mensal / mc if mc and mc > 0 else None

    @property
    def margem_seguranca(self) -> float | None:
        equilibrio = self.equilibrio_mensal
        if equilibrio is None or not self.receita_mensal:
            return None
        return (self.receita_mensal - equilibrio) / self.receita_mensal

    def parametros_para_aplicar(self, usar_variavel: bool) -> dict:
        """O que o botão "Aplicar na tabela de frete" grava nos parâmetros."""
        if self.km:
            mudancas = {"rateio_fixo": "km", "custo_fixo_mensal": round(self.custo_fixo_mensal, 2),
                        "km_mes": round(self.km / self.meses), "indice_custo_fixo": 0.0}
            if usar_variavel:
                mudancas["custo_variavel_km"] = round(self.variavel_km, 4)
            return mudancas
        return {"rateio_fixo": "indice", "indice_custo_fixo": round((self.indice_custo_fixo or 0) * 100, 2),
                "custo_fixo_mensal": round(self.custo_fixo_mensal, 2)}


def resultado(linhas: list[dict], classes: list[str], coluna=COLUNA_ULTIMA, meses: int = 12, km: float | None = None) -> ResultadoDre:
    somas = {classe: 0.0 for classe in CLASSES}
    for linha, classe in zip(linhas, classes):
        valor = valor_da_linha(linha, coluna)
        if valor is not None and classe in somas:
            somas[classe] += abs(valor)
    return ResultadoDre(
        receita=somas["receita"], deducoes=somas["deducao"], variaveis=somas["variavel"], fixos=somas["fixo"],
        ja_na_tabela=somas["ja_na_tabela"], meses=max(1, int(meses or 12)), km=km if km and km > 0 else None,
    )


@dataclass(frozen=True)
class ViagensUF:
    uf: str
    preco: float
    margem_contribuicao: float
    viagens_mes: float | None


def viagens_por_uf(params, linhas_tabela, custo_fixo_mensal: float) -> list[ViagensUF]:
    """Quantas viagens por mês cobrem o custo fixo se a frota rodasse só aquela rota.

    Margem de contribuição da viagem = preço − tributos − custo variável da viagem (sem a parte fixa por km)."""
    saida = []
    for linha in linhas_tabela:
        if linha.preco is None or linha.km_cobrados is None:
            continue
        variavel = linha.custo - linha.km_cobrados * params.custo_fixo_km
        mc = linha.preco - linha.preco * linha.tributos - variavel
        saida.append(ViagensUF(linha.rota.destino, linha.preco, mc, custo_fixo_mensal / mc if mc > 0 else None))
    return saida
