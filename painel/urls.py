from django.urls import path

from . import views

app_name = "painel"
urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("contas/", views.contas, name="contas"),
    path("contas/nova/", views.conta_nova, name="conta_nova"),
    path("contas/<int:pk>/", views.conta, name="conta"),
    path("contas/<int:pk>/<str:acao>/", views.conta_acao, name="conta_acao"),
    path("contas/<int:pk>/usuarios/novo/", views.usuario_novo, name="usuario_novo"),
    path("usuarios/<int:pk>/<str:acao>/", views.usuario_acao, name="usuario_acao"),
    path("seguranca/", views.seguranca_view, name="seguranca"),
]
