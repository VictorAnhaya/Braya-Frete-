"""Consulta do regime de cada CNPJ na base pública da Receita, com cache em memória.

A página da Receita (Consulta Optantes) tem captcha e não pode ser automatizada. Os mesmos dados (opção pelo Simples
e pelo MEI, situação cadastral e forma de tributação) vêm dos dados abertos do CNPJ, publicados pela Receita e
servidos de graça pela BrasilAPI; a CNPJ.ws pública fica de reserva.

Sem banco de dados (o plano gratuito do Render apaga o disco e o Postgres gratuito expira): as respostas ficam na
memória do processo por até 7 dias, ou até o serviço hibernar. As consultas pendentes rodam em paralelo para os 15
documentos caberem no tempo de uma requisição.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo

from .motor import subcontratacao as sub

VALIDADE_SEGUNDOS = 7 * 24 * 3600
LIMITE_CACHE = 5000
TEMPO_LIMITE = 12
PARALELAS = 5
AGENTE = "BrayaFrete/1.0 (consulta de regime)"
FONTES = (
    ("BrasilAPI", "https://brasilapi.com.br/api/cnpj/v1/{cnpj}", sub.cadastro_brasilapi),
    ("CNPJ.ws", "https://publica.cnpj.ws/cnpj/{cnpj}", sub.cadastro_cnpjws),
)
NAO_ENCONTRADO = "CNPJ não encontrado na base da Receita."
FUSO = ZoneInfo("America/Sao_Paulo")
INDISPONIVEL = "A consulta à Receita não respondeu agora. Tente de novo em instantes."


class _NaoEncontrado(Exception):
    pass


class Cache:
    """Cadastros por CNPJ com data da consulta. Só guarda o que a tela usa (nada do quadro de sócios)."""

    def __init__(self, validade: float = VALIDADE_SEGUNDOS, limite: int = LIMITE_CACHE, relogio=time.time):
        self._itens: dict[str, tuple[float, sub.Cadastro]] = {}
        self._trava = threading.Lock()
        self.validade, self.limite, self.relogio = validade, limite, relogio

    def obter(self, cnpj: str) -> tuple[float, sub.Cadastro] | None:
        with self._trava:
            item = self._itens.get(cnpj)
            if item and self.relogio() - item[0] <= self.validade:
                return item
            self._itens.pop(cnpj, None)
            return None

    def guardar(self, cnpj: str, cadastro: sub.Cadastro) -> None:
        with self._trava:
            if len(self._itens) >= self.limite:
                mais_antigo = min(self._itens, key=lambda chave: self._itens[chave][0])
                self._itens.pop(mais_antigo)
            self._itens[cnpj] = (self.relogio(), cadastro)

    def limpar(self) -> None:
        with self._trava:
            self._itens.clear()


CACHE = Cache()


def _buscar_json(url: str, abrir) -> dict:
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept": "application/json"})
    try:
        with abrir(pedido, timeout=TEMPO_LIMITE) as resposta:
            return json.loads(resposta.read().decode("utf-8"))
    except urllib.error.HTTPError as erro:
        if erro.code == 404:
            raise _NaoEncontrado from erro
        raise


def _consultar_um(cnpj: str, abrir) -> tuple[sub.Cadastro, bool]:
    """Tenta as fontes em ordem; 404 em uma fonte só vale como "não encontrado" se nenhuma outra achar."""
    nao_encontrado = False
    for _nome, modelo, ler in FONTES:
        try:
            return ler(cnpj, _buscar_json(modelo.format(cnpj=cnpj), abrir)), True
        except _NaoEncontrado:
            nao_encontrado = True
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return sub.com_erro(cnpj, NAO_ENCONTRADO if nao_encontrado else INDISPONIVEL), False


def consultar(documentos: list[str], abrir=None, cache: Cache | None = None) -> tuple[dict[str, sub.Cadastro], datetime | None]:
    """Cadastro de cada documento já validado e a data da consulta mais antiga mostrada.

    CPF não é consultado nem guardado: é transportador autônomo.
    """
    abrir = abrir or urllib.request.urlopen
    cache = cache or CACHE
    resultado: dict[str, sub.Cadastro] = {}
    datas: list[float] = []
    pendentes = []
    for documento in documentos:
        if sub.tipo(documento) == "cpf":
            resultado[documento] = sub.pessoa_fisica(documento)
        elif (item := cache.obter(documento)) is not None:
            datas.append(item[0])
            resultado[documento] = item[1]
        else:
            pendentes.append(documento)

    if pendentes:
        with ThreadPoolExecutor(max_workers=min(PARALELAS, len(pendentes))) as grupo:
            respostas = list(grupo.map(lambda cnpj: _consultar_um(cnpj, abrir), pendentes))
        for cnpj, (cadastro, achou) in zip(pendentes, respostas):
            resultado[cnpj] = cadastro
            if achou:
                cache.guardar(cnpj, cadastro)
                datas.append(cache.obter(cnpj)[0])
    consultado_em = datetime.fromtimestamp(min(datas), FUSO) if datas else None
    return {documento: resultado[documento] for documento in documentos}, consultado_em
