from django.urls import path

from . import views

app_name = "contas"
urlpatterns = [
    path("", views.minha_conta, name="minha_conta"),
    path("senha/", views.senha, name="senha"),
    path("dois-fatores/", views.dois_fatores, name="dois_fatores"),
    path("codigo/", views.codigo, name="codigo"),
]
