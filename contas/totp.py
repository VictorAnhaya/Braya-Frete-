"""Verificação em duas etapas por aplicativo (TOTP, RFC 6238): Google Authenticator, Microsoft Authenticator etc.

O segredo fica cifrado no banco (Fernet, chave derivada da SECRET_KEY). Cada código vale uma vez só: o último
passo de tempo aceito é guardado, e um código repetido é recusado mesmo dentro dos 30 segundos.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings

PASSO = 30
DIGITOS = 6
TOLERANCIA = 1   # aceita o código anterior e o seguinte (relógio do celular adiantado ou atrasado)
EMISSOR = "BrayaFrete"


def _cifra() -> Fernet:
    chave = hashlib.sha256(("totp:" + settings.SECRET_KEY).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(chave))


def novo_segredo() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def cifrar(segredo: str) -> str:
    return _cifra().encrypt(segredo.encode()).decode()


def decifrar(cifrado: str) -> str:
    try:
        return _cifra().decrypt(cifrado.encode()).decode()
    except (InvalidToken, ValueError):
        return ""


def _codigo(segredo: str, passo: int) -> str:
    chave = base64.b32decode(segredo + "=" * (-len(segredo) % 8))
    resumo = hmac.new(chave, struct.pack(">Q", passo), hashlib.sha1).digest()
    deslocamento = resumo[-1] & 0x0F
    numero = struct.unpack(">I", resumo[deslocamento:deslocamento + 4])[0] & 0x7FFFFFFF
    return str(numero % 10 ** DIGITOS).zfill(DIGITOS)


def passo_atual(agora: float | None = None) -> int:
    return int((agora if agora is not None else time.time()) // PASSO)


def conferir(segredo: str, codigo: str, ultimo_passo: int | None = None, agora: float | None = None) -> int | None:
    """Devolve o passo aceito (para gravar e impedir reuso) ou None se o código não vale."""
    codigo = "".join(c for c in (codigo or "") if c.isdigit())
    if len(codigo) != DIGITOS or not segredo:
        return None
    atual = passo_atual(agora)
    for passo in range(atual - TOLERANCIA, atual + TOLERANCIA + 1):
        if ultimo_passo is not None and passo <= ultimo_passo:
            continue
        if hmac.compare_digest(_codigo(segredo, passo), codigo):
            return passo
    return None


def uri(segredo: str, conta: str) -> str:
    """Endereço lido pelo aplicativo autenticador (vira QR code na tela)."""
    return f"otpauth://totp/{quote(EMISSOR)}:{quote(conta)}?secret={segredo}&issuer={quote(EMISSOR)}&digits={DIGITOS}&period={PASSO}"


def codigos_de_recuperacao(quantidade: int = 8) -> list[str]:
    return [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}-{secrets.token_hex(2)}".upper() for _ in range(quantidade)]
