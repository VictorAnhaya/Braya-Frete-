"""BrayaFrete: consulta de regime dos transportadores subcontratados e comparação do crédito de cada um.

Sem banco de dados, pensado para o plano gratuito do Render. O acesso é protegido por uma senha única
(variável BRAYA_SENHA). No Render a tela não abre sem ela; no computador local, sem senha, abre direto.
"""
from __future__ import annotations

import os
from datetime import timedelta

from flask import Flask

from . import formato


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    producao = bool(os.getenv("RENDER"))
    segredo = os.getenv("SECRET_KEY", "")
    if not segredo:
        if producao:
            raise RuntimeError("Defina SECRET_KEY no ambiente.")
        segredo = "somente-desenvolvimento-local"
    app.config.update(
        SECRET_KEY=segredo,
        SENHA=os.getenv("BRAYA_SENHA", ""),
        EXIGE_SENHA=producao,  # no Render a tela não abre sem senha definida
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=producao,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    if config:
        app.config.update(config)

    app.jinja_env.filters.update(
        rs=formato.reais, pct=formato.porcento, campo=formato.campo, dinheiro=formato.dinheiro, doc=formato.documento,
    )

    from .rotas import bp
    app.register_blueprint(bp)

    @app.after_request
    def seguranca(resposta):
        resposta.headers.setdefault("X-Content-Type-Options", "nosniff")
        resposta.headers.setdefault("X-Frame-Options", "DENY")
        resposta.headers.setdefault("Referrer-Policy", "same-origin")
        resposta.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; form-action 'self'; frame-ancestors 'none'",
        )
        if producao:
            resposta.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return resposta

    return app
