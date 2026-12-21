"""Entrar (senha e, se ativada, código do aplicativo), sair, minha conta, troca de senha e duas etapas."""
from __future__ import annotations

import time

import segno
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.hashers import check_password, make_password
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import seguranca, totp
from .models import Evento, perfil_de

VALIDADE_CODIGO = 300   # segundos entre a senha certa e o código do aplicativo
MENSAGEM_FALHA = "Usuário ou senha incorretos."
MENSAGEM_TRAVA = "Muitas tentativas sem sucesso. Espere 15 minutos e tente de novo."


def _destino(request, proximo: str) -> str:
    if proximo and url_has_allowed_host_and_scheme(proximo, {request.get_host()}, require_https=request.is_secure()):
        return proximo
    return reverse("painel:inicio") if request.user.is_staff else reverse("frete:inicio")


def _concluir(request, usuario, proximo: str, com_codigo: bool):
    login(request, usuario)
    request.session["2fa_ok"] = com_codigo
    seguranca.registrar(request, "entrou", "com código do aplicativo" if com_codigo else "só com senha", usuario=usuario)
    return redirect(_destino(request, proximo))


def entrar(request):
    if request.user.is_authenticated:
        return redirect(_destino(request, ""))
    proximo = request.POST.get("next") or request.GET.get("next", "")
    nome = ""
    if request.method == "POST":
        nome = request.POST.get("username", "").strip()[:150]
        ip = seguranca.ip_de(request)
        if seguranca.travado(nome, ip):
            seguranca.registrar(request, "login_travado", f"usuário {nome}", nivel=Evento.ALERTA)
            messages.error(request, MENSAGEM_TRAVA)
        else:
            usuario = authenticate(request, username=nome, password=request.POST.get("password", ""))
            if usuario is None:
                seguranca.anotar_tentativa(nome, ip, False)
                seguranca.registrar(request, "login_falhou", f"usuário {nome}", nivel=Evento.ALERTA)
                messages.error(request, MENSAGEM_FALHA)
            elif perfil_de(usuario).totp_ativo:
                request.session.cycle_key()
                request.session["pendente_2fa"] = {"id": usuario.pk, "quando": time.time(), "proximo": proximo}
                return redirect("contas:codigo")
            else:
                seguranca.anotar_tentativa(nome, ip, True)
                return _concluir(request, usuario, proximo, com_codigo=False)
    return render(request, "contas/entrar.html", {"next": proximo, "nome": nome})


def codigo(request):
    pendente = request.session.get("pendente_2fa")
    if not pendente or time.time() - pendente["quando"] > VALIDADE_CODIGO:
        request.session.pop("pendente_2fa", None)
        messages.error(request, "Entre de novo com usuário e senha.")
        return redirect("entrar")
    from django.contrib.auth import get_user_model
    usuario = get_user_model().objects.filter(pk=pendente["id"], is_active=True).first()
    if usuario is None:
        return redirect("entrar")
    if request.method == "POST":
        ip = seguranca.ip_de(request)
        if seguranca.travado(usuario.username, ip):
            messages.error(request, MENSAGEM_TRAVA)
            return render(request, "contas/codigo.html", {"nome_conta": usuario.username})
        perfil = perfil_de(usuario)
        digitado = request.POST.get("codigo", "").strip()
        passo = totp.conferir(totp.decifrar(perfil.totp_segredo), digitado, perfil.totp_ultimo_passo)
        usou_recuperacao = False
        if passo is None:
            limpo = digitado.upper().replace(" ", "").replace("-", "")
            for i, guardado in enumerate(perfil.codigos_recuperacao):
                if check_password(limpo, guardado):
                    perfil.codigos_recuperacao = perfil.codigos_recuperacao[:i] + perfil.codigos_recuperacao[i + 1:]
                    usou_recuperacao = True
                    break
        if passo is None and not usou_recuperacao:
            seguranca.anotar_tentativa(usuario.username, ip, False, etapa="codigo")
            seguranca.registrar(request, "codigo_errado", "", usuario=usuario, nivel=Evento.ALERTA)
            messages.error(request, "Código inválido ou já usado.")
            return render(request, "contas/codigo.html", {"nome_conta": usuario.username})
        if passo is not None:
            perfil.totp_ultimo_passo = passo
        perfil.save(update_fields=["totp_ultimo_passo", "codigos_recuperacao"])
        seguranca.anotar_tentativa(usuario.username, ip, True, etapa="codigo")
        request.session.pop("pendente_2fa", None)
        if usou_recuperacao:
            seguranca.registrar(request, "codigo_recuperacao_usado", f"restam {len(perfil.codigos_recuperacao)}",
                                usuario=usuario, nivel=Evento.ALERTA)
            messages.warning(request, f"Você usou um código de recuperação. Restam {len(perfil.codigos_recuperacao)}.")
        return _concluir(request, usuario, pendente.get("proximo", ""), com_codigo=True)
    return render(request, "contas/codigo.html", {"nome_conta": usuario.username})


@require_POST
def sair(request):
    if request.user.is_authenticated:
        seguranca.registrar(request, "saiu")
    logout(request)
    return redirect("entrar")


@login_required
def minha_conta(request):
    perfil = perfil_de(request.user)
    return render(request, "contas/minha_conta.html", {"perfil": perfil, "conta": perfil.conta})


@login_required
def senha(request):
    perfil = perfil_de(request.user)
    formulario = PasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and formulario.is_valid():
        usuario = formulario.save()
        update_session_auth_hash(request, usuario)   # mantém esta sessão; as outras caem
        perfil.trocar_senha = False
        perfil.save(update_fields=["trocar_senha"])
        seguranca.registrar(request, "senha_trocada")
        messages.success(request, "Senha trocada.")
        return redirect("contas:minha_conta")
    return render(request, "contas/senha.html", {"form": formulario, "obrigatoria": perfil.trocar_senha})


def _qr(texto: str) -> str:
    """QR code como data URI. O svg_data_uri inclui o xmlns, sem o qual o navegador não mostra SVG dentro de <img>."""
    return segno.make(texto, error="m").svg_data_uri(scale=5, dark="#16212b", light="#ffffff", border=2)


@login_required
def dois_fatores(request):
    """Ativar (ler o QR e confirmar com um código) ou desativar a verificação em duas etapas."""
    perfil = perfil_de(request.user)
    acao = request.POST.get("acao", "")
    if request.method == "POST" and acao == "ativar":
        segredo = request.session.get("totp_novo", "")
        passo = totp.conferir(segredo, request.POST.get("codigo", ""))
        if passo is None:
            messages.error(request, "Código não confere. Confira a hora do celular e digite o código atual.")
        else:
            codigos = totp.codigos_de_recuperacao()
            perfil.totp_segredo = totp.cifrar(segredo)
            perfil.totp_ativo = True
            perfil.totp_ultimo_passo = passo
            perfil.codigos_recuperacao = [make_password(c.replace("-", "")) for c in codigos]
            perfil.save()
            request.session.pop("totp_novo", None)
            request.session["2fa_ok"] = True
            seguranca.registrar(request, "2fa_ativado")
            return render(request, "contas/codigos_recuperacao.html", {"codigos": codigos})
    elif request.method == "POST" and acao == "desativar":
        if request.user.is_staff:
            messages.error(request, "Para a equipe do BrayaFrete a verificação em duas etapas é obrigatória.")
        elif totp.conferir(totp.decifrar(perfil.totp_segredo), request.POST.get("codigo", ""), perfil.totp_ultimo_passo) is None:
            messages.error(request, "Código não confere.")
        else:
            perfil.totp_segredo, perfil.totp_ativo, perfil.codigos_recuperacao = "", False, []
            perfil.save()
            seguranca.registrar(request, "2fa_desativado", nivel=Evento.ALERTA)
            messages.success(request, "Verificação em duas etapas desativada.")
            return redirect("contas:minha_conta")
    elif request.method == "POST" and acao == "confirmar_sessao":
        passo = totp.conferir(totp.decifrar(perfil.totp_segredo), request.POST.get("codigo", ""), perfil.totp_ultimo_passo)
        if passo is None:
            messages.error(request, "Código não confere.")
        else:
            perfil.totp_ultimo_passo = passo
            perfil.save(update_fields=["totp_ultimo_passo"])
            request.session["2fa_ok"] = True
            return redirect(_destino(request, ""))

    contexto = {"perfil": perfil, "obrigatoria": request.user.is_staff, "sessao_ok": bool(request.session.get("2fa_ok")),
                "nome_conta": request.user.username}
    if not perfil.totp_ativo:
        segredo = request.session.get("totp_novo") or totp.novo_segredo()
        request.session["totp_novo"] = segredo
        contexto.update(segredo=" ".join(segredo[i:i + 4] for i in range(0, len(segredo), 4)),
                        qr=_qr(totp.uri(segredo, request.user.username)))
    return render(request, "contas/dois_fatores.html", contexto)
