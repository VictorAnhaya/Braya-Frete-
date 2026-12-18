from django.conf import settings
from django.contrib import admin
from django.http import HttpResponse
from django.shortcuts import redirect
from django.utils.http import urlencode
from django.urls import include, path, re_path

from contas import views as contas

admin.site.site_header = admin.site.site_title = "BrayaFrete · administração técnica"
admin.site.index_title = "Dados do sistema"


def _login_do_admin(request, extra_context=None):
    """O admin técnico não tem tela de login própria: passa pela nossa (trava de tentativas e duas etapas)."""
    return redirect("/entrar/?" + urlencode({"next": request.GET.get("next", f"/{settings.ADMIN_CAMINHO}/")}))


admin.site.login = _login_do_admin   # antes de admin.site.urls, que guarda a referência


urlpatterns = [
    path("entrar/", contas.entrar, name="entrar"),
    path("sair/", contas.sair, name="sair"),
    path("conta/", include("contas.urls")),
    path("painel/", include("painel.urls")),
    re_path(r"^saude/?$", lambda request: HttpResponse("ok", content_type="text/plain")),
    path(f"{settings.ADMIN_CAMINHO}/", admin.site.urls),
    path("", include("frete.urls")),
]
