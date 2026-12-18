"""Formulários do painel: conta (cliente) e usuário."""
from __future__ import annotations

import re

from django import forms
from django.contrib.auth import get_user_model

from contas.models import Conta
from frete.motor import subcontratacao as documentos


def validar_usuario(valor: str) -> str:
    """Nome de acesso: minúsculo, sem espaço e único."""
    usuario = (valor or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,60}", usuario):
        raise forms.ValidationError("Use de 3 a 60 caracteres: letras, números, ponto, hífen ou sublinhado.")
    if get_user_model().objects.filter(username__iexact=usuario).exists():
        raise forms.ValidationError("Esse usuário já existe.")
    return usuario


class ContaForm(forms.ModelForm):
    documento = forms.CharField(label="CNPJ", max_length=20, required=False)   # aceita com máscara; grava só os dígitos

    class Meta:
        model = Conta
        fields = ["nome", "documento", "plano", "situacao", "valido_ate", "observacoes"]
        labels = {"situacao": "Situação", "observacoes": "Observações (só a equipe vê)"}
        widgets = {"valido_ate": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                   "observacoes": forms.Textarea(attrs={"rows": 3})}

    def clean_documento(self):
        cnpj = documentos.limpar(self.cleaned_data.get("documento", ""))
        if cnpj and documentos.tipo(cnpj) != "cnpj":
            raise forms.ValidationError("CNPJ inválido: confira os dígitos.")
        return cnpj


class NovaContaForm(ContaForm):
    """Conta nova já com o usuário responsável (dono)."""
    dono_nome = forms.CharField(label="Nome do responsável", max_length=150)
    dono_usuario = forms.CharField(label="Usuário de acesso", max_length=60)
    dono_email = forms.EmailField(label="E-mail", required=False)

    class Meta(ContaForm.Meta):
        fields = ["nome", "documento", "plano", "situacao", "valido_ate"]

    def clean_dono_usuario(self):
        return validar_usuario(self.cleaned_data["dono_usuario"])


class UsuarioForm(forms.Form):
    nome = forms.CharField(max_length=150)
    usuario = forms.CharField(max_length=60)
    email = forms.EmailField(required=False)

    def clean_usuario(self):
        return validar_usuario(self.cleaned_data["usuario"])
