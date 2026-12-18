"""Regras de gravação do BrayaFrete: liga o banco (por empresa) ao motor de cálculo em `motor/`."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from django.db import transaction
from django.db.models import Count, Max, Min, Sum

from .models import CancelamentoCte, ClienteFrete, Configuracao, Cte, Dre, RotaCte
from .motor import analise as motor_analise
from .motor import antt, cte as leitura_cte, dre as motor_dre, rotas as motor_rotas, ufs
from .motor.parametros import TRIBUTOS_DO_REGIME, Parametros, numero_br
from .motor.reforma import Premissas

LIMITE_ERROS_LISTADOS = 8
LOTE = 500


class AlteracaoInvalida(ValueError):
    pass


# Configuração (parâmetros, rotas e premissas da reforma) -----------------------------------------------------------

def configuracao(empresa) -> Configuracao:
    return Configuracao.objects.get_or_create(empresa=empresa)[0]


def parametros(config: Configuracao) -> Parametros:
    return Parametros.de_dict(config.parametros)


def premissas(config: Configuracao) -> Premissas:
    return Premissas.de_dict(config.reforma)


@transaction.atomic
def salvar_parametro(empresa, campo: str, valor, usuario) -> Parametros:
    config = Configuracao.objects.select_for_update().get_or_create(empresa=empresa)[0]
    atual = Parametros.de_dict(config.parametros)
    if campo not in atual.como_dict():
        raise AlteracaoInvalida("Parâmetro desconhecido")
    mudancas = {campo: valor}
    if campo == "regime" and valor in TRIBUTOS_DO_REGIME and valor != atual.regime:
        mudancas.update(TRIBUTOS_DO_REGIME[valor])  # sugestão do regime; o usuário ajusta depois se precisar
    novo = Parametros.de_dict({**atual.como_dict(), **mudancas})
    config.parametros = novo.como_dict()
    config.atualizado_por = usuario
    config.save(update_fields=["parametros", "atualizado_em", "atualizado_por"])
    return novo


@transaction.atomic
def aplicar_parametros(empresa, mudancas: dict, usuario) -> Parametros:
    config = Configuracao.objects.select_for_update().get_or_create(empresa=empresa)[0]
    novo = Parametros.de_dict({**Parametros.de_dict(config.parametros).como_dict(), **mudancas})
    config.parametros = novo.como_dict()
    config.atualizado_por = usuario
    config.save(update_fields=["parametros", "atualizado_em", "atualizado_por"])
    return novo


@transaction.atomic
def salvar_rota(empresa, origem: str, destino: str, campo: str, valor, usuario) -> None:
    config = Configuracao.objects.select_for_update().get_or_create(empresa=empresa)[0]
    try:
        config.rotas = motor_rotas.gravar(config.rotas, ufs.valida(origem), ufs.valida(destino), campo, valor)
    except ValueError as erro:
        raise AlteracaoInvalida(str(erro))
    config.atualizado_por = usuario
    config.save(update_fields=["rotas", "atualizado_em", "atualizado_por"])


@transaction.atomic
def salvar_reforma(empresa, campo: str, valor, usuario) -> Premissas:
    if campo not in ("ano", "cbs_referencia", "ibs_referencia"):
        raise AlteracaoInvalida("Premissa desconhecida")
    config = Configuracao.objects.select_for_update().get_or_create(empresa=empresa)[0]
    novo = Premissas.de_dict({**Premissas.de_dict(config.reforma).como_dict(), campo: valor})
    config.reforma = novo.como_dict()
    config.atualizado_por = usuario
    config.save(update_fields=["reforma", "atualizado_em", "atualizado_por"])
    return novo


# CT-e --------------------------------------------------------------------------------------------------------------

@dataclass
class ResultadoImportacao:
    novos: int = 0
    repetidos: int = 0
    cancelados: int = 0
    de_outro_emitente: int = 0
    ignorados: int = 0
    erros: list[str] = field(default_factory=list)

    def texto(self) -> str:
        partes = [f"{self.novos} CT-e novo{'s' if self.novos != 1 else ''}"]
        if self.repetidos:
            partes.append(f"{self.repetidos} já estava{'m' if self.repetidos != 1 else ''} na base")
        if self.cancelados:
            partes.append(f"{self.cancelados} cancelamento{'s' if self.cancelados != 1 else ''} aplicado{'s' if self.cancelados != 1 else ''}")
        if self.de_outro_emitente:
            partes.append(f"{self.de_outro_emitente} de outro CNPJ (não entraram)")
        if self.ignorados:
            partes.append(f"{self.ignorados} evento{'s' if self.ignorados != 1 else ''} sem efeito ignorado{'s' if self.ignorados != 1 else ''}")
        if self.erros:
            partes.append(f"{len(self.erros)} arquivo{'s' if len(self.erros) != 1 else ''} com erro")
        return " · ".join(partes) + "."


def raizes(empresa) -> set[str]:
    """Raízes de CNPJ aceitas como emitente: a raiz (8 primeiros caracteres) vale para a matriz e as filiais."""
    return {empresa.cnpj[:8]} if empresa.cnpj and len(empresa.cnpj) == 14 else set()


def importar_ctes(empresa, arquivos) -> ResultadoImportacao:
    def leituras():
        for arquivo in arquivos:
            yield from leitura_cte.ler_lote(arquivo.name, arquivo.read())

    return registrar(empresa, leituras())


def registrar(empresa, leituras) -> ResultadoImportacao:
    resultado = ResultadoImportacao()
    aceitas = raizes(empresa)
    novos: dict[str, leitura_cte.CteLido] = {}
    cancelamentos: set[str] = set()
    for nome, lido, erro in leituras:
        if erro:
            resultado.erros.append(f"{nome}: {erro}")
        elif lido is None:
            resultado.ignorados += 1
        elif isinstance(lido, leitura_cte.CancelamentoLido):
            cancelamentos.add(lido.chave)
        elif aceitas and lido.emitente_cnpj[:8] not in aceitas:
            resultado.de_outro_emitente += 1
        elif lido.chave in novos:
            resultado.repetidos += 1
        else:
            novos[lido.chave] = lido

    with transaction.atomic():
        chaves = list(novos)
        existentes = set()
        for inicio in range(0, len(chaves), LOTE):
            existentes.update(Cte.objects.filter(empresa=empresa, chave__in=chaves[inicio:inicio + LOTE]).values_list("chave", flat=True))
        ja_cancelados = set()
        for inicio in range(0, len(chaves), LOTE):
            ja_cancelados.update(CancelamentoCte.objects.filter(empresa=empresa, chave__in=chaves[inicio:inicio + LOTE]).values_list("chave", flat=True))
        criar = [
            Cte(empresa=empresa, cancelado=chave in cancelamentos or chave in ja_cancelados, **_campos(lido))
            for chave, lido in novos.items() if chave not in existentes
        ]
        Cte.objects.bulk_create(criar, batch_size=LOTE)
        resultado.novos = len(criar)
        resultado.repetidos += len(existentes)

        if cancelamentos:
            lista = list(cancelamentos)
            for inicio in range(0, len(lista), LOTE):
                parte = lista[inicio:inicio + LOTE]
                resultado.cancelados += Cte.objects.filter(empresa=empresa, chave__in=parte, cancelado=False).update(cancelado=True)
            conhecidos = set()
            for inicio in range(0, len(lista), LOTE):
                conhecidos.update(Cte.objects.filter(empresa=empresa, chave__in=lista[inicio:inicio + LOTE]).values_list("chave", flat=True))
            CancelamentoCte.objects.bulk_create(
                [CancelamentoCte(empresa=empresa, chave=c) for c in cancelamentos - conhecidos], ignore_conflicts=True)
            resultado.cancelados += sum(1 for c in criar if c.cancelado)
    return resultado


def _campos(lido: leitura_cte.CteLido) -> dict:
    campos = dict(lido.__dict__)
    campos["tomador_nome"] = campos["tomador_nome"][:160]
    campos["emitente_nome"] = campos["emitente_nome"][:160]
    campos["mun_ini"], campos["mun_fim"] = campos["mun_ini"][:80], campos["mun_fim"][:80]
    return campos


def ctes_validos(empresa):
    return Cte.objects.filter(empresa=empresa, cancelado=False)


@dataclass(frozen=True)
class ResumoCtes:
    quantidade: int
    inicio: date | None
    fim: date | None
    faturamento: float
    cancelados: int
    emitentes: list[str]


def resumo_ctes(empresa) -> ResumoCtes:
    validos = ctes_validos(empresa).exclude(tipo=motor_analise.TIPO_ANULACAO)
    totais = validos.aggregate(n=Count("id"), inicio=Min("emissao"), fim=Max("emissao"), valor=Sum("valor"))
    emitentes = list(Cte.objects.filter(empresa=empresa).values_list("emitente_nome", flat=True).distinct().order_by("emitente_nome")[:5])
    return ResumoCtes(totais["n"], totais["inicio"], totais["fim"], float(totais["valor"] or 0),
                      Cte.objects.filter(empresa=empresa, cancelado=True).count(), emitentes)


def limpar_ctes(empresa) -> int:
    with transaction.atomic():
        apagados = Cte.objects.filter(empresa=empresa).delete()[0]
        CancelamentoCte.objects.filter(empresa=empresa).delete()
    return apagados


# De-Para -----------------------------------------------------------------------------------------------------------

def clientes_de_para(empresa) -> dict[str, motor_analise.ClienteDePara]:
    return {c.documento: motor_analise.ClienteDePara(c.nome_curto, c.tipo_carga, c.eixos)
            for c in ClienteFrete.objects.filter(empresa=empresa)}


def km_rotas(empresa) -> dict[str, int]:
    return dict(RotaCte.objects.filter(empresa=empresa).values_list("chave", "km"))


@dataclass(frozen=True)
class TomadorLinha:
    documento: str
    nome: str
    quantidade: int
    faturamento: float
    de_para: motor_analise.ClienteDePara


def tomadores(empresa) -> list[TomadorLinha]:
    de_para = clientes_de_para(empresa)
    linhas = (ctes_validos(empresa).values("tomador_doc").annotate(n=Count("id"), valor=Sum("valor"), nome=Max("tomador_nome"))
              .order_by("-valor"))
    return [TomadorLinha(l["tomador_doc"], l["nome"], l["n"], float(l["valor"] or 0), de_para.get(l["tomador_doc"]) or motor_analise.ClienteDePara())
            for l in linhas]


@dataclass(frozen=True)
class RotaCteLinha:
    chave: str
    origem: str
    destino: str
    quantidade: int
    faturamento: float
    km: int | None
    sugestao: str          # o que a análise usa se o km ficar em branco: "UF: 1004", "≈ 1220" ou "informe"


def rotas_ctes(empresa, params: Parametros, rotas: dict) -> list[RotaCteLinha]:
    gravados = km_rotas(empresa)
    linhas = (ctes_validos(empresa).exclude(tipo__in=[motor_analise.TIPO_COMPLEMENTO, motor_analise.TIPO_ANULACAO])
              .values("mun_ini", "uf_ini", "mun_fim", "uf_fim").annotate(n=Count("id"), valor=Sum("valor")).order_by("-valor"))
    saida = []
    for l in linhas:
        chave = motor_analise.chave_rota(l["mun_ini"], l["uf_ini"], l["mun_fim"], l["uf_fim"])
        sugestao = "informe"
        if ufs.valida(l["uf_ini"]) and ufs.valida(l["uf_fim"]):
            rota = motor_rotas.resolver(params, rotas, l["uf_ini"], l["uf_fim"])
            if rota.distancia:
                sugestao = f"≈ {rota.distancia:.0f}" if rota.estimado("distancia") else f"UF: {rota.distancia:.0f}"
        saida.append(RotaCteLinha(chave, f"{l['mun_ini']}/{l['uf_ini']}", f"{l['mun_fim']}/{l['uf_fim']}", l["n"],
                                  float(l["valor"] or 0), gravados.get(chave), sugestao))
    return saida


def salvar_cliente(empresa, documento: str, campo: str, valor) -> None:
    if campo not in ("nome_curto", "tipo_carga", "eixos"):
        raise AlteracaoInvalida("Campo desconhecido")
    if not Cte.objects.filter(empresa=empresa, tomador_doc=documento).exists():
        raise AlteracaoInvalida("Tomador não encontrado nos CT-e desta empresa")
    valor = str(valor or "").strip()
    if campo == "tipo_carga" and valor and valor not in antt.TIPOS:
        raise AlteracaoInvalida("Tipo de carga desconhecido")
    if campo == "eixos":
        valor = int(valor) if valor.isdigit() and int(valor) in antt.EIXOS else None
    if campo == "nome_curto":
        valor = valor[:60]
    ClienteFrete.objects.update_or_create(empresa=empresa, documento=documento, defaults={campo: valor})


def _rota_existe(empresa, chave: str) -> bool:
    """A chave precisa ser de uma rota dos CT-e desta empresa ("MUN/UF → MUN/UF")."""
    inicio, seta, fim = chave.partition(" → ")
    mun_ini, _, uf_ini = inicio.rpartition("/")
    mun_fim, _, uf_fim = fim.rpartition("/")
    if not seta or not all((mun_ini, uf_ini, mun_fim, uf_fim)):
        return False
    return Cte.objects.filter(empresa=empresa, mun_ini=mun_ini, uf_ini=uf_ini, mun_fim=mun_fim, uf_fim=uf_fim).exists()


def salvar_rota_cte(empresa, chave: str, valor) -> None:
    if not chave or len(chave) > 200 or not _rota_existe(empresa, chave):
        raise AlteracaoInvalida("Rota desconhecida")
    km = numero_br(valor)
    if km is None or km <= 0:
        RotaCte.objects.filter(empresa=empresa, chave=chave).delete()
        return
    RotaCte.objects.update_or_create(empresa=empresa, chave=chave, defaults={"km": int(round(min(km, 10_000)))})


# Análise -----------------------------------------------------------------------------------------------------------

def analisar(empresa, params: Parametros, rotas: dict, inicio: date | None, fim: date | None, ratear: bool):
    ctes = ctes_validos(empresa)
    if inicio:
        ctes = ctes.filter(emissao__gte=inicio)
    if fim:
        ctes = ctes.filter(emissao__lte=fim)
    return motor_analise.analisar(ctes.order_by("emissao", "numero"), params, rotas, clientes_de_para(empresa),
                                  km_rotas(empresa), ratear_pelo_peso=ratear)


# DRE ---------------------------------------------------------------------------------------------------------------

def dre_da_empresa(empresa) -> Dre | None:
    return Dre.objects.filter(empresa=empresa).first()


def anexar_dre(empresa, planilha: motor_dre.Planilha, nome: str) -> Dre:
    classes = motor_dre.classificar(planilha.linhas)
    linhas = [{**linha, "classe": classe} for linha, classe in zip(planilha.linhas, classes)]
    dre, _ = Dre.objects.update_or_create(empresa=empresa, defaults={
        "arquivo_nome": nome[:160], "linhas": linhas, "colunas": planilha.colunas, "coluna": motor_dre.COLUNA_ULTIMA})
    return dre


def reclassificar(dre: Dre) -> None:
    classes = motor_dre.classificar(dre.linhas)
    dre.linhas = [{**linha, "classe": classe} for linha, classe in zip(dre.linhas, classes)]
    dre.save(update_fields=["linhas", "atualizado_em"])


@transaction.atomic
def salvar_dre(empresa, campo: str, valor, indice=None) -> None:
    dre = Dre.objects.select_for_update().filter(empresa=empresa).first()
    if dre is None:
        raise AlteracaoInvalida("Anexe a DRE primeiro")
    if campo == "classe":
        try:
            posicao = int(indice)
            linha = dre.linhas[posicao]
        except (TypeError, ValueError, IndexError):
            raise AlteracaoInvalida("Linha desconhecida")
        if valor not in motor_dre.CLASSES:
            raise AlteracaoInvalida("Classificação desconhecida")
        linha["classe"] = valor
        dre.save(update_fields=["linhas", "atualizado_em"])
        return
    if campo == "coluna":
        validas = {motor_dre.COLUNA_ULTIMA, *map(str, range(len(dre.colunas)))}
        dre.coluna = valor if valor in validas else motor_dre.COLUNA_ULTIMA
    elif campo == "meses":
        numero = numero_br(valor)
        dre.meses = int(min(max(numero or 12, 1), 60))
    elif campo == "km":
        numero = numero_br(valor)
        dre.km = int(min(numero, 1_000_000_000)) if numero and numero > 0 else None
    elif campo == "usar_variavel":
        dre.usar_variavel = str(valor).lower() in ("1", "true", "on", "sim")
    else:
        raise AlteracaoInvalida("Campo desconhecido")
    dre.save()


def resultado_dre(dre: Dre | None) -> motor_dre.ResultadoDre | None:
    if dre is None:
        return None
    return motor_dre.resultado(dre.linhas, [l.get("classe", "ignorar") for l in dre.linhas], dre.coluna, dre.meses, dre.km)


def aplicar_dre(empresa, usuario) -> Parametros | None:
    dre = dre_da_empresa(empresa)
    resultado = resultado_dre(dre)
    if resultado is None or not resultado.tem_receita:
        return None
    return aplicar_parametros(empresa, resultado.parametros_para_aplicar(dre.usar_variavel), usuario)


def apagar_dre(empresa) -> None:
    Dre.objects.filter(empresa=empresa).delete()
