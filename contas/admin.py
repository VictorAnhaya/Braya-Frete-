from django.contrib import admin

from .models import Conta, Evento, Perfil


@admin.register(Conta)
class ContaAdmin(admin.ModelAdmin):
    list_display = ("nome", "plano", "situacao", "valido_ate")
    list_filter = ("plano", "situacao")
    search_fields = ("nome", "documento")


@admin.register(Perfil)
class PerfilAdmin(admin.ModelAdmin):
    list_display = ("usuario", "conta", "papel", "totp_ativo", "trocar_senha")
    exclude = ("totp_segredo", "codigos_recuperacao")


@admin.register(Evento)
class EventoAdmin(admin.ModelAdmin):
    list_display = ("quando", "usuario_nome", "conta", "acao", "ip", "nivel")
    list_filter = ("nivel", "acao")
    readonly_fields = [f.name for f in Evento._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
