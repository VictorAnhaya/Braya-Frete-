"""Leitura dos XML de CT-e (modelo 57, leiaute 3.00 e 4.00) e dos eventos de cancelamento.

Só extrai dados; quem grava, descarta repetidos e confere o emitente é `frete.servicos`.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from defusedxml import ElementTree as ET

from .arquivos import XmlNaoReconhecido, arquivos_xml

TIPOS = {"0": "Normal", "1": "Complemento", "2": "Anulação", "3": "Substituto"}
EVENTO_CANCELAMENTO = "110111"
EVENTO_HOMOLOGADO = {"135", "136"}
# Unidades de medida da carga (infQ/cUnid): 01 = kg, 02 = tonelada.
UNIDADE_PARA_KG = {"01": Decimal(1), "02": Decimal(1000)}
# toma3/toma: quem paga o frete entre as partes do CT-e.
PAPEL_TOMADOR = {"0": "rem", "1": "exped", "2": "receb", "3": "dest"}


@dataclass(frozen=True)
class CteLido:
    chave: str
    numero: int
    serie: str
    emissao: date
    tipo: str
    emitente_cnpj: str
    emitente_nome: str
    tomador_doc: str
    tomador_nome: str
    mun_ini: str
    uf_ini: str
    mun_fim: str
    uf_fim: str
    valor: Decimal
    valor_receber: Decimal
    icms: Decimal
    pedagio: Decimal
    peso_kg: Decimal
    valor_carga: Decimal


@dataclass(frozen=True)
class CancelamentoLido:
    chave: str


def _local(tag: str) -> str:
    return tag.split("}")[-1]


def _sem_namespace(raiz):
    for no in raiz.iter():
        no.tag = _local(no.tag)
    return raiz


def _texto(no, caminho: str) -> str:
    if no is None:
        return ""
    return (no.findtext(caminho) or "").strip()


def _decimal(texto: str, casas: str = ".01") -> Decimal:
    if not texto:
        return Decimal(0)
    try:
        return Decimal(texto).quantize(Decimal(casas))
    except InvalidOperation:
        raise XmlNaoReconhecido(f"Valor inválido no CT-e: {texto!r}")


def _documento(no) -> str:
    return _texto(no, "CNPJ") or _texto(no, "CPF")


def _tomador(ide, inf) -> tuple[str, str]:
    toma4 = ide.find("toma4")
    if toma4 is not None:
        return _documento(toma4), _texto(toma4, "xNome")
    toma3 = ide.find("toma3")
    if toma3 is None:
        toma3 = ide.find("toma03")  # leiaute 2.00
    papel = PAPEL_TOMADOR.get(_texto(toma3, "toma"), "rem")
    parte = inf.find(papel)
    return _documento(parte), _texto(parte, "xNome")


def _icms(inf) -> Decimal:
    imp = inf.find("imp/ICMS")
    if imp is None:
        return Decimal(0)
    for grupo in imp:
        for campo in ("vICMS", "vICMSSTRet", "vICMSOutraUF"):
            valor = _texto(grupo, campo)
            if valor:
                return _decimal(valor)
    return Decimal(0)


def _peso_kg(inf) -> Decimal:
    """Peso bruto em kg. Sem "peso bruto" declarado, o maior peso informado em kg ou toneladas."""
    pesos = []
    for quantidade in inf.iterfind(".//infCarga/infQ"):
        fator = UNIDADE_PARA_KG.get(_texto(quantidade, "cUnid"))
        if fator is None:
            continue
        kg = _decimal(_texto(quantidade, "qCarga"), ".0001") * fator
        if "BRUTO" in _texto(quantidade, "tpMed").upper():
            return kg.quantize(Decimal(".01"))
        pesos.append(kg)
    return max(pesos, default=Decimal(0)).quantize(Decimal(".01"))


def _pedagio(inf) -> Decimal:
    total = Decimal(0)
    for componente in inf.iterfind("vPrest/Comp"):
        nome = _texto(componente, "xNome").upper()
        if "PEDAG" in nome or "PEDÁG" in nome:
            total += _decimal(_texto(componente, "vComp"))
    return total


def _ler_cte(inf) -> CteLido:
    chave = (inf.get("Id") or "")[-44:]
    if len(chave) != 44 or not chave.isdigit():
        raise XmlNaoReconhecido("CT-e sem chave de acesso válida")
    ide = inf.find("ide")
    if ide is None:
        raise XmlNaoReconhecido("CT-e sem grupo de identificação (ide)")
    if _texto(ide, "mod") not in ("57", ""):
        raise XmlNaoReconhecido("Documento não é CT-e modelo 57 (CT-e OS e GTV-e não entram na tabela de frete)")
    if _texto(ide, "tpAmb") == "2":
        raise XmlNaoReconhecido("CT-e de homologação (ambiente de testes)")
    try:
        emissao = date.fromisoformat((_texto(ide, "dhEmi") or _texto(ide, "dEmi"))[:10])
    except ValueError:
        raise XmlNaoReconhecido("CT-e sem data de emissão válida")
    numero = "".join(c for c in _texto(ide, "nCT") if c.isdigit())
    tomador_doc, tomador_nome = _tomador(ide, inf)
    emit = inf.find("emit")
    carga = inf.find(".//infCarga")
    return CteLido(
        chave=chave, numero=int(numero or 0), serie=_texto(ide, "serie"), emissao=emissao,
        tipo=_texto(ide, "tpCTe") or "0",
        emitente_cnpj=_documento(emit), emitente_nome=_texto(emit, "xNome"),
        tomador_doc=tomador_doc, tomador_nome=tomador_nome or "Tomador sem nome",
        mun_ini=_texto(ide, "xMunIni").upper(), uf_ini=_texto(ide, "UFIni").upper(),
        mun_fim=_texto(ide, "xMunFim").upper(), uf_fim=_texto(ide, "UFFim").upper(),
        valor=_decimal(_texto(inf, "vPrest/vTPrest")), valor_receber=_decimal(_texto(inf, "vPrest/vRec")),
        icms=_icms(inf), pedagio=_pedagio(inf), peso_kg=_peso_kg(inf),
        valor_carga=_decimal(_texto(carga, "vCarga")),
    )


def _ler_evento(raiz) -> CancelamentoLido | None:
    inf = raiz.find(".//infEvento")
    if _texto(inf, "tpEvento") != EVENTO_CANCELAMENTO:
        return None
    retorno = raiz.find(".//retEventoCTe/infEvento")
    if retorno is not None and _texto(retorno, "cStat") not in EVENTO_HOMOLOGADO:
        return None  # pedido de cancelamento rejeitado pela SEFAZ
    chave = _texto(inf, "chCTe")
    return CancelamentoLido(chave) if len(chave) == 44 else None


def ler_xml(dados: bytes) -> CteLido | CancelamentoLido | None:
    """Um CT-e, um cancelamento, ou None para outros eventos (carta de correção, comprovante de entrega...)."""
    try:
        raiz = _sem_namespace(ET.fromstring(dados))
    except ET.ParseError as erro:
        raise XmlNaoReconhecido(f"XML malformado ({erro})")
    if raiz.tag in ("procEventoCTe", "eventoCTe"):
        return _ler_evento(raiz)
    inf = raiz if raiz.tag == "infCte" else raiz.find(".//infCte")
    if inf is not None:
        return _ler_cte(inf)
    if raiz.tag in ("nfeProc", "NFe", "procEventoNFe"):
        raise XmlNaoReconhecido("É uma NF-e, não um CT-e")
    raise XmlNaoReconhecido("Não é CT-e nem evento de CT-e")


def ler_lote(nome: str, dados: bytes):
    """Gera (nome, leitura | None, erro | None) para cada XML do envio, sem derrubar o lote por um arquivo ruim."""
    try:
        for nome_xml, conteudo in arquivos_xml(nome, dados):
            if isinstance(conteudo, Exception):
                yield nome_xml, None, str(conteudo)
                continue
            try:
                yield nome_xml, ler_xml(conteudo), None
            except (XmlNaoReconhecido, ValueError) as erro:
                yield nome_xml, None, str(erro)
    except (XmlNaoReconhecido, ValueError) as erro:
        yield nome, None, str(erro)
