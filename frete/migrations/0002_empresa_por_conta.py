"""Empresas passam a pertencer a uma conta (cliente). As empresas que já existem vão para uma conta inicial,
junto com os usuários que tinham acesso a elas."""
from datetime import timedelta

import django.db.models.deletion
from django.db import migrations, models
from django.utils import timezone


def para_conta_inicial(apps, schema_editor):
    Empresa = apps.get_model("frete", "Empresa")
    Conta = apps.get_model("contas", "Conta")
    Perfil = apps.get_model("contas", "Perfil")
    if not Empresa.objects.exists():
        return
    conta = Conta.objects.create(nome="Conta inicial", plano="completo", situacao="ativa",
                                 valido_ate=timezone.localdate() + timedelta(days=30))
    usuarios = set()
    for empresa in Empresa.objects.all():
        empresa.conta = conta
        empresa.save(update_fields=["conta"])
        usuarios.update(empresa.usuarios.filter(is_staff=False).values_list("pk", flat=True))   # a equipe não pertence a cliente
    for pk in usuarios:
        perfil, _ = Perfil.objects.get_or_create(usuario_id=pk)
        if perfil.conta_id is None:
            perfil.conta = conta
            perfil.papel = "dono"
            perfil.save(update_fields=["conta", "papel"])


class Migration(migrations.Migration):
    dependencies = [("frete", "0001_inicial"), ("contas", "0001_inicial")]

    operations = [
        migrations.AddField("empresa", "conta", models.ForeignKey(
            null=True, on_delete=django.db.models.deletion.CASCADE, related_name="empresas", to="contas.conta")),
        migrations.RunPython(para_conta_inicial, migrations.RunPython.noop),
        migrations.RemoveField("empresa", "usuarios"),
        migrations.AlterField("empresa", "conta", models.ForeignKey(
            on_delete=django.db.models.deletion.CASCADE, related_name="empresas", to="contas.conta")),
    ]
