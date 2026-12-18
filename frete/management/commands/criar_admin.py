"""Cria (ou atualiza a senha de) o administrador a partir de ADMIN_USUARIO e ADMIN_SENHA, se definidos."""
import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Cria o administrador inicial com ADMIN_USUARIO e ADMIN_SENHA."

    def handle(self, *args, **options):
        usuario, senha = os.getenv("ADMIN_USUARIO", ""), os.getenv("ADMIN_SENHA", "")
        if not usuario or not senha:
            self.stdout.write("ADMIN_USUARIO/ADMIN_SENHA não definidos: nada a fazer.")
            return
        modelo = get_user_model()
        admin, criado = modelo.objects.get_or_create(username=usuario, defaults={"is_staff": True, "is_superuser": True})
        if criado or not admin.check_password(senha):
            admin.is_staff = admin.is_superuser = True
            admin.set_password(senha)
            admin.save()
        from contas.models import perfil_de
        perfil_de(admin)   # sem conta de cliente; a verificação em duas etapas é configurada no primeiro acesso
        self.stdout.write(f"Administrador {'criado' if criado else 'conferido'}: {usuario}")
