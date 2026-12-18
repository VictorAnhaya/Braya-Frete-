"""Entrada do gunicorn no Render (`gunicorn wsgi:app`).

No Render, antes de atender, prepara tudo o que um deploy precisa: arquivos estáticos, migrações do banco e o
administrador inicial (ADMIN_USUARIO/ADMIN_SENHA). Assim o serviço funciona só com o comando de início, sem
depender de comandos extras configurados no painel.
"""
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.core.management import call_command  # noqa: E402
from django.core.wsgi import get_wsgi_application  # noqa: E402

if os.getenv("RENDER"):
    call_command("collectstatic", interactive=False, verbosity=0)
    call_command("migrate", interactive=False, verbosity=1)
    call_command("criar_admin")

app = application = get_wsgi_application()
