from django.contrib import admin

from .models import Empresa


@admin.register(Empresa)
class EmpresaAdmin(admin.ModelAdmin):
    list_display = ("nome", "cnpj", "criada_em")
    search_fields = ("nome", "cnpj")
    filter_horizontal = ("usuarios",)
