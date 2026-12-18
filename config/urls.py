from django.contrib import admin
from django.contrib.auth import views as auth
from django.http import HttpResponse
from django.urls import include, path, re_path

urlpatterns = [
    path("entrar/", auth.LoginView.as_view(redirect_authenticated_user=True), name="entrar"),
    path("sair/", auth.LogoutView.as_view(), name="sair"),
    re_path(r"^saude/?$", lambda request: HttpResponse("ok", content_type="text/plain")),
    path("administracao/", admin.site.urls),
    path("", include("frete.urls")),
]
admin.site.site_header = admin.site.site_title = "BrayaFrete · administração"
admin.site.index_title = "Usuários e empresas"
