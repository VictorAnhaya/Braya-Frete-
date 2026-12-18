from django.urls import path

from . import views

app_name = "frete"
urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("<int:pk>/", views.empresa, name="empresa"),
    path("<int:pk>/salvar/", views.salvar, name="salvar"),
    path("<int:pk>/cte/importar/", views.importar_cte, name="importar_cte"),
    path("<int:pk>/cte/limpar/", views.limpar_cte, name="limpar_cte"),
    path("<int:pk>/dre/anexar/", views.dre_anexar, name="dre_anexar"),
    path("<int:pk>/dre/<str:acao>/", views.dre_acao, name="dre_acao"),
    path("<int:pk>/subcontratados/consultar/", views.consultar_subcontratados, name="consultar_subcontratados"),
    path("<int:pk>/tabela.csv", views.tabela_csv, name="tabela_csv"),
    path("<int:pk>/analise.csv", views.analise_csv, name="analise_csv"),
    path("<int:pk>/<slug:aba>/", views.aba, name="aba"),
]
