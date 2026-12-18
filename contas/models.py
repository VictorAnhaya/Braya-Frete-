"""Clientes (contas), o perfil de cada usuário e o registro de segurança.

Cada conta é um cliente que paga uma licença: tem plano, situação e validade. Os usuários e as transportadoras
(empresas) pertencem a uma conta, e uma conta nunca enxerga os dados de outra. A equipe do BrayaFrete (staff)
não pertence a conta nenhuma: administra pelo painel.
"""
from datetime import date, timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from . import planos


class Conta(models.Model):
    TESTE, ATIVA, SUSPENSA, CANCELADA = "teste", "ativa", "suspensa", "cancelada"
    SITUACOES = [(TESTE, "Em teste"), (ATIVA, "Ativa"), (SUSPENSA, "Suspensa"), (CANCELADA, "Cancelada")]

    nome = models.CharField(max_length=120)
    documento = models.CharField("CNPJ", max_length=14, blank=True)
    plano = models.CharField(max_length=20, choices=[(p.codigo, p.nome) for p in planos.PLANOS.values()],
                             default=planos.PLANO_PADRAO)
    situacao = models.CharField(max_length=10, choices=SITUACOES, default=TESTE)
    valido_ate = models.DateField("válido até")
    observacoes = models.TextField(blank=True)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return self.nome

    @property
    def dados_plano(self) -> planos.Plano:
        return planos.plano(self.plano)

    @property
    def modulos(self) -> frozenset:
        return self.dados_plano.modulos

    @property
    def dias_restantes(self) -> int:
        return (self.valido_ate - timezone.localdate()).days

    @property
    def acesso_liberado(self) -> bool:
        return self.situacao in (self.TESTE, self.ATIVA) and self.valido_ate >= timezone.localdate()

    @property
    def motivo_bloqueio(self) -> str:
        if self.situacao == self.SUSPENSA:
            return "O acesso desta conta está suspenso."
        if self.situacao == self.CANCELADA:
            return "Esta conta foi cancelada."
        if self.valido_ate < timezone.localdate():
            return ("O período de teste terminou." if self.situacao == self.TESTE
                    else f"A licença venceu em {self.valido_ate:%d/%m/%Y}.")
        return ""


class Perfil(models.Model):
    DONO, USUARIO = "dono", "usuario"

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil")
    conta = models.ForeignKey(Conta, null=True, blank=True, on_delete=models.CASCADE, related_name="perfis")
    papel = models.CharField(max_length=10, choices=[(DONO, "Dono"), (USUARIO, "Usuário")], default=USUARIO)
    trocar_senha = models.BooleanField(default=False)
    totp_segredo = models.TextField(blank=True)          # cifrado (contas.totp.cifrar)
    totp_ativo = models.BooleanField(default=False)
    totp_ultimo_passo = models.BigIntegerField(null=True, blank=True)
    codigos_recuperacao = models.JSONField(default=list, blank=True)   # hashes, um uso cada

    def __str__(self):
        return f"Perfil · {self.usuario}"


def perfil_de(usuario) -> Perfil:
    perfil, _ = Perfil.objects.get_or_create(usuario=usuario)
    return perfil


class Evento(models.Model):
    """Registro de auditoria: quem fez o quê, de onde e quando. Não guarda senhas, códigos nem CPFs."""
    INFO, ALERTA = "info", "alerta"

    quando = models.DateTimeField(auto_now_add=True, db_index=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    usuario_nome = models.CharField(max_length=150, blank=True)
    conta = models.ForeignKey(Conta, null=True, blank=True, on_delete=models.SET_NULL, related_name="eventos")
    acao = models.CharField(max_length=60, db_index=True)
    detalhe = models.CharField(max_length=300, blank=True)
    ip = models.CharField(max_length=45, blank=True)
    nivel = models.CharField(max_length=10, default=INFO)

    class Meta:
        ordering = ["-quando"]


class TentativaLogin(models.Model):
    quando = models.DateTimeField(auto_now_add=True, db_index=True)
    usuario_nome = models.CharField(max_length=150, db_index=True)
    ip = models.CharField(max_length=45, db_index=True)
    etapa = models.CharField(max_length=10, default="senha")   # senha | codigo
    sucesso = models.BooleanField(default=False)

    class Meta:
        ordering = ["-quando"]


def hoje_mais(dias: int) -> date:
    return timezone.localdate() + timedelta(days=dias)
