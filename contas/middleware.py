"""Portões de acesso e cabeçalhos de segurança, aplicados em toda requisição."""
from __future__ import annotations

from django.conf import settings
from django.shortcuts import redirect, render
from django.urls import reverse

from .models import perfil_de

LIVRES = ("/entrar/", "/sair/", "/saude", "/static/", "/conta/codigo/")
POLITICA = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'self'; object-src 'none'"
)


class AcessoMiddleware:
    """Depois do login, nesta ordem:
    1. senha temporária → troca obrigatória;
    2. equipe (staff) → verificação em duas etapas configurada e feita nesta sessão;
    3. cliente → conta com acesso liberado (situação e validade).
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        caminho = request.path
        usuario = request.user
        if not usuario.is_authenticated or caminho.startswith(LIVRES):
            return self.get_response(request)
        perfil = perfil_de(usuario)
        request.perfil = perfil
        senha = reverse("contas:senha")
        dois_fatores = reverse("contas:dois_fatores")
        if perfil.trocar_senha and caminho != senha:
            return redirect(senha)
        if usuario.is_staff and caminho not in (senha, dois_fatores):
            if not perfil.totp_ativo or not request.session.get("2fa_ok"):
                return redirect(dois_fatores)
        if not usuario.is_staff and not caminho.startswith(("/conta/",)):
            conta = perfil.conta
            if conta is None or not conta.acesso_liberado:
                motivo = conta.motivo_bloqueio if conta else "Seu usuário não está ligado a nenhuma conta."
                return render(request, "contas/bloqueio.html", {"motivo": motivo, "conta": conta}, status=403)
        return self.get_response(request)


class CabecalhosMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        resposta = self.get_response(request)
        if not request.path.startswith(f"/{settings.ADMIN_CAMINHO}/"):
            resposta.headers.setdefault("Content-Security-Policy", POLITICA)
        resposta.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        resposta.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if request.user.is_authenticated:
            resposta.headers.setdefault("Cache-Control", "no-store")   # tela com dados do cliente não fica em cache
        return resposta
