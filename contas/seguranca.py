"""Auditoria, trava de tentativas e senhas temporárias."""
from __future__ import annotations

import secrets
import string
from datetime import timedelta

from django.utils import timezone

from .models import Evento, TentativaLogin

JANELA_TRAVA = timedelta(minutes=15)
FALHAS_POR_USUARIO = 5
FALHAS_POR_IP = 20


def ip_de(request) -> str:
    """No Render o proxy acrescenta o IP real ao fim do X-Forwarded-For; o começo pode ter sido forjado."""
    encaminhado = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if encaminhado:
        return encaminhado.split(",")[-1].strip()[:45]
    return (request.META.get("REMOTE_ADDR") or "")[:45]


def registrar(request, acao: str, detalhe: str = "", conta=None, nivel: str = Evento.INFO, usuario=None) -> Evento:
    usuario = usuario or (request.user if request is not None and request.user.is_authenticated else None)
    if conta is None and usuario is not None:
        conta = getattr(getattr(usuario, "perfil", None), "conta", None)
    return Evento.objects.create(
        usuario=usuario, usuario_nome=getattr(usuario, "username", "")[:150], conta=conta, acao=acao[:60],
        detalhe=detalhe[:300], ip=ip_de(request) if request is not None else "", nivel=nivel,
    )


def travado(usuario_nome: str, ip: str) -> bool:
    desde = timezone.now() - JANELA_TRAVA
    falhas = TentativaLogin.objects.filter(quando__gte=desde, sucesso=False)
    return (falhas.filter(usuario_nome__iexact=usuario_nome).count() >= FALHAS_POR_USUARIO
            or falhas.filter(ip=ip).count() >= FALHAS_POR_IP)


def anotar_tentativa(usuario_nome: str, ip: str, sucesso: bool, etapa: str = "senha") -> None:
    TentativaLogin.objects.create(usuario_nome=usuario_nome[:150], ip=ip, sucesso=sucesso, etapa=etapa)
    if sucesso:
        TentativaLogin.objects.filter(usuario_nome__iexact=usuario_nome, sucesso=False).delete()


def senha_temporaria() -> str:
    """14 caracteres com letras, números e símbolo; a pessoa troca no primeiro acesso."""
    alfabeto = string.ascii_letters + string.digits
    while True:
        senha = "".join(secrets.choice(alfabeto) for _ in range(12)) + secrets.choice("!@#$%&*") + secrets.choice(string.digits)
        if any(c.islower() for c in senha) and any(c.isupper() for c in senha):
            return senha
