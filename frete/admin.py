from django.contrib import admin

from .models import Empresa


@admin.register(Empresa)
class EmpresaAdmin(admin.ModelAdmin):
    list_display = ("nome", "cnpj", "conta", "criada_em")
    list_filter = ("conta",)
    search_fields = ("nome", "cnpj")
