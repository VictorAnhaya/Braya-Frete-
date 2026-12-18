"""Telas: entrar, consulta (formulário) e resultado."""
from __future__ import annotations

import hmac
import secrets
import time
from collections import defaultdict, deque
from functools import wraps

from flask import (Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for)

from . import consulta
from .formato import numero_br
from .motor import subcontratacao as sub
from .motor import ufs

bp = Blueprint("braya", __name__)

PRESUMIDO_ICMS_PADRAO = 20.0  # Convênio ICMS 106/96: crédito presumido de 20% do ICMS no transporte
REGIMES_CONTRATANTE = {
    "real": ("Lucro Real", 9.25),          # PIS 1,65% + COFINS 7,6%, não cumulativo: dá crédito
    "presumido": ("Lucro Presumido", 0.0),  # cumulativo: sem crédito de PIS/COFINS
    "simples": ("Simples Nacional", 0.0),
}
TENTATIVAS_LOGIN, JANELA_LOGIN = 5, 15 * 60
_falhas: dict[str, deque] = defaultdict(deque)


# Acesso -----------------------------------------------------------------------------------------------------------

def _token() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


@bp.app_context_processor
def _contexto_global():
    return {"csrf_token": _token, "com_senha": bool(current_app.config["SENHA"])}


@bp.before_app_request
def _proteger_envios():
    esperado = session.get("csrf", "")
    if request.method == "POST" and not (esperado and hmac.compare_digest(request.form.get("csrf", ""), esperado)):
        abort(400, "Formulário expirado. Recarregue a página e tente de novo.")


def exige_acesso(view):
    @wraps(view)
    def interna(*args, **kwargs):
        if current_app.config["EXIGE_SENHA"] and not current_app.config["SENHA"]:
            return render_template("sem_senha.html"), 503
        if current_app.config["SENHA"] and not session.get("entrou"):
            return redirect(url_for("braya.entrar", proximo=request.path))
        return view(*args, **kwargs)
    return interna


def _bloqueado(ip: str) -> bool:
    falhas = _falhas[ip]
    while falhas and time.time() - falhas[0] > JANELA_LOGIN:
        falhas.popleft()
    return len(falhas) >= TENTATIVAS_LOGIN


@bp.route("/entrar", methods=["GET", "POST"])
def entrar():
    senha = current_app.config["SENHA"]
    if not senha or session.get("entrou"):
        return redirect(url_for("braya.inicio"))
    if request.method == "POST":
        ip = request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()
        if _bloqueado(ip):
            flash("Muitas tentativas. Espere 15 minutos e tente de novo.", "erro")
        elif hmac.compare_digest(request.form.get("senha", "").encode(), senha.encode()):
            _falhas.pop(ip, None)
            session.clear()
            session.permanent = True
            session["entrou"] = True
            proximo = request.args.get("proximo", "")
            return redirect(proximo if proximo.startswith("/") and not proximo.startswith("//") else url_for("braya.inicio"))
        else:
            _falhas[ip].append(time.time())
            flash("Senha incorreta.", "erro")
    return render_template("entrar.html")


@bp.post("/sair")
def sair():
    session.clear()
    return redirect(url_for("braya.entrar"))


@bp.get("/saude")
def saude():
    return "ok", 200, {"Content-Type": "text/plain"}


# Consulta ---------------------------------------------------------------------------------------------------------

def _limitado(texto, minimo, maximo):
    valor = numero_br(texto)
    return None if valor is None or not (minimo <= valor <= maximo) else valor


def _formulario(dados) -> dict:
    origem = ufs.valida(dados.get("origem", "")) or "PR"
    destino = ufs.valida(dados.get("destino", "")) or ("SP" if origem != "SP" else "RJ")
    icms_interno = _limitado(dados.get("icms_interno"), 0, 30)
    icms_interno = ufs.ICMS_INTERNO_PADRAO if icms_interno is None else icms_interno
    presumido = _limitado(dados.get("presumido_icms"), 0, 100)
    regime = dados.get("regime") if dados.get("regime") in REGIMES_CONTRATANTE else "real"
    return {
        "documentos_texto": dados.get("documentos", ""),
        "frete": _limitado(dados.get("frete"), 0.01, 100_000_000),
        "origem": origem, "destino": destino, "icms_interno": icms_interno,
        "icms_rota": ufs.icms_padrao(origem, destino, icms_interno),
        "presumido_icms": PRESUMIDO_ICMS_PADRAO if presumido is None else presumido,
        "regime": regime, "pis_cofins": REGIMES_CONTRATANTE[regime][1],
    }


def _pagina(form: dict, resultado: dict | None = None):
    return render_template("consulta.html", f=form, resultado=resultado, ufs=ufs.UFS,
                           regimes=REGIMES_CONTRATANTE, limite=sub.LIMITE_DOCUMENTOS)


@bp.get("/")
@exige_acesso
def inicio():
    return _pagina(_formulario({}))


@bp.post("/consultar")
@exige_acesso
def consultar():
    dados = request.form
    form = _formulario(dados)
    leitura = sub.ler_documentos(dados.get("documentos", ""))
    if leitura.invalidos:
        flash("Documentos inválidos (CNPJ ou CPF com dígito errado), fora da consulta: "
              + ", ".join(leitura.invalidos[:10]) + ("…" if len(leitura.invalidos) > 10 else ""), "aviso")
    if leitura.excedentes:
        flash(f"A consulta vai até {sub.LIMITE_DOCUMENTOS} documentos: {leitura.excedentes} ficaram de fora.", "aviso")
    if not leitura.documentos:
        flash("Informe ao menos um CNPJ ou CPF válido.", "erro")
        return _pagina(form)
    if form["frete"] is None:
        flash("Informe o valor do frete a comparar (ex.: 10.000,00).", "erro")
        return _pagina(form)

    opcoes = sub.Opcoes(frete=form["frete"], icms_rota=form["icms_rota"],
                        presumido_icms=form["presumido_icms"], pis_cofins=form["pis_cofins"])
    escolhas = {
        documento: sub.Escolha(dentro_do_das=dados.get(f"das_{documento}", "dentro") != "fora",
                               aliquota_das=_limitado(dados.get(f"aliquota_{documento}"), 0, 30))
        for documento in leitura.documentos
    }
    cadastros, consultado_em = consulta.consultar(leitura.documentos)
    creditos = sub.comparar(list(cadastros.values()), opcoes, escolhas)
    return _pagina(form, {
        "creditos": creditos,
        "melhor": next((c for c in creditos if c.maior), None),
        "comparaveis": sum(1 for c in creditos if c.posicao),
        "consultado_em": consultado_em,
    })
