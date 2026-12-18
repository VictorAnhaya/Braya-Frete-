"""Consulta do regime de cada CNPJ na base pública da Receita, com cache de 7 dias no banco.

A página da Receita (Consulta Optantes) tem captcha e não pode ser automatizada. Os mesmos dados (opção pelo Simples
e pelo MEI, situação cadastral e forma de tributação) vêm dos dados abertos do CNPJ, publicados pela Receita e
servidos de graça pela BrasilAPI; a CNPJ.ws pública fica de reserva. As consultas pendentes rodam em paralelo para
os 15 documentos caberem no tempo de uma requisição.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from django.utils import timezone

from .models import CadastroCnpj
from .motor import subcontratacao as sub

VALIDADE = timedelta(days=7)
TEMPO_LIMITE = 12
PARALELAS = 5
AGENTE = "BrayaFrete/1.0 (consulta de regime)"
FONTES = (
    ("BrasilAPI", "https://brasilapi.com.br/api/cnpj/v1/{cnpj}", sub.cadastro_brasilapi),
    ("CNPJ.ws", "https://publica.cnpj.ws/cnpj/{cnpj}", sub.cadastro_cnpjws),
)
NAO_ENCONTRADO = "CNPJ não encontrado na base da Receita."
INDISPONIVEL = "A consulta à Receita não respondeu agora. Tente de novo em instantes."


class _NaoEncontrado(Exception):
    pass


def _buscar_json(url: str, abrir) -> dict:
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept": "application/json"})
    try:
        with abrir(pedido, timeout=TEMPO_LIMITE) as resposta:
            return json.loads(resposta.read().decode("utf-8"))
    except urllib.error.HTTPError as erro:
        if erro.code == 404:
            raise _NaoEncontrado from erro
        raise


def _consultar_um(cnpj: str, abrir) -> tuple[sub.Cadastro, str]:
    """Tenta as fontes em ordem; 404 em uma fonte só vale como "não encontrado" se nenhuma outra achar."""
    nao_encontrado = False
    for nome, modelo, ler in FONTES:
        try:
            return ler(cnpj, _buscar_json(modelo.format(cnpj=cnpj), abrir)), nome
        except _NaoEncontrado:
            nao_encontrado = True
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return sub.com_erro(cnpj, NAO_ENCONTRADO if nao_encontrado else INDISPONIVEL), ""


def consultar(documentos: list[str], abrir=None) -> dict[str, sub.Cadastro]:
    """Cadastro de cada documento já validado. CPF não é consultado: é transportador autônomo."""
    abrir = abrir or urllib.request.urlopen
    resultado: dict[str, sub.Cadastro] = {}
    cnpjs = []
    for documento in documentos:
        if sub.tipo(documento) == "cpf":
            resultado[documento] = sub.pessoa_fisica(documento)
        else:
            cnpjs.append(documento)

    limite = timezone.now() - VALIDADE
    em_cache = {c.cnpj: c for c in CadastroCnpj.objects.filter(cnpj__in=cnpjs, consultado_em__gte=limite)}
    for cnpj, salvo in em_cache.items():
        resultado[cnpj] = sub.Cadastro.de_dict(cnpj, salvo.dados)

    pendentes = [c for c in cnpjs if c not in em_cache]
    if pendentes:
        with ThreadPoolExecutor(max_workers=min(PARALELAS, len(pendentes))) as grupo:
            respostas = list(grupo.map(lambda cnpj: _consultar_um(cnpj, abrir), pendentes))
        agora = timezone.now()
        for cnpj, (cadastro, fonte) in zip(pendentes, respostas):
            resultado[cnpj] = cadastro
            if fonte:
                CadastroCnpj.objects.update_or_create(
                    cnpj=cnpj, defaults={"dados": cadastro.como_dict(), "fonte": fonte, "consultado_em": agora})
    return {documento: resultado[documento] for documento in documentos}


def ultima_consulta(documentos: list[str]):
    """Data da consulta mais antiga entre os CNPJs mostrados (para avisar de quando são os dados)."""
    datas = CadastroCnpj.objects.filter(cnpj__in=documentos).values_list("consultado_em", flat=True)
    return min(datas, default=None)
