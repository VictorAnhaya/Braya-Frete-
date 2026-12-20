"""Login, trava de tentativas, troca de senha, duas etapas, bloqueio por licença e cabeçalhos."""
from __future__ import annotations

import time

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from contas import totp
from contas.models import Conta, Evento, Perfil, TentativaLogin, perfil_de
from frete.models import Empresa
from frete.tests.fabrica import cliente

SENHA = "SenhaMuitoForte987!"


def codigo_atual(segredo: str, deslocamento: int = 0) -> str:
    return totp._codigo(segredo, totp.passo_atual() + deslocamento)


class LoginTests(TestCase):
    def setUp(self):
        self.conta, self.usuario = cliente()
        Empresa.objects.create(conta=self.conta, nome="Transportes Teste")

    def entrar(self, senha=SENHA, usuario="operador", **extra):
        return self.client.post(reverse("entrar"), {"username": usuario, "password": senha, **extra})

    def test_entra_e_sai(self):
        resposta = self.entrar()
        self.assertEqual(resposta.status_code, 302)
        self.assertTrue(Evento.objects.filter(acao="entrou").exists())
        self.assertEqual(self.client.get(reverse("sair")).status_code, 405)   # sair só por POST (sem CSRF por link)
        self.client.post(reverse("sair"))
        self.assertRedirects(self.client.get(reverse("frete:inicio")), "/entrar/?next=/")

    def test_erro_generico_nao_revela_se_o_usuario_existe(self):
        existe = self.entrar(senha="errada").content.decode()
        nao_existe = self.entrar(usuario="ninguem", senha="errada").content.decode()
        self.assertIn("Usuário ou senha incorretos.", existe)
        self.assertIn("Usuário ou senha incorretos.", nao_existe)

    def test_trava_depois_de_5_falhas_mesmo_com_a_senha_certa(self):
        for _ in range(5):
            self.entrar(senha="errada")
        resposta = self.entrar()
        self.assertContains(resposta, "Muitas tentativas sem sucesso")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(Evento.objects.filter(acao="login_travado", nivel=Evento.ALERTA).exists())

    def test_trava_por_ip(self):
        for i in range(20):
            self.entrar(usuario=f"robo{i}", senha="x")
        self.assertContains(self.entrar(), "Muitas tentativas sem sucesso")

    def test_sucesso_zera_as_falhas_do_usuario(self):
        for _ in range(3):
            self.entrar(senha="errada")
        self.entrar()
        self.assertFalse(TentativaLogin.objects.filter(usuario_nome="operador", sucesso=False).exists())

    def test_next_externo_e_ignorado(self):
        resposta = self.entrar(next="https://site-falso.com/roubo")
        self.assertEqual(resposta.url, reverse("frete:inicio"))

    def test_usuario_bloqueado_nao_entra(self):
        self.usuario.is_active = False
        self.usuario.save()
        self.assertContains(self.entrar(), "Usuário ou senha incorretos.")

    def test_cabecalhos_de_seguranca(self):
        self.client.force_login(self.usuario)
        resposta = self.client.get(reverse("frete:inicio"), follow=True)
        self.assertIn("frame-ancestors 'none'", resposta.headers["Content-Security-Policy"])
        self.assertEqual(resposta.headers["X-Frame-Options"], "DENY")
        self.assertEqual(resposta.headers["Cache-Control"], "no-store")
        self.assertEqual(resposta.headers["X-Content-Type-Options"], "nosniff")


class TrocaDeSenhaTests(TestCase):
    def test_senha_temporaria_obriga_a_trocar_antes_de_tudo(self):
        conta, usuario = cliente()
        perfil = perfil_de(usuario)
        perfil.trocar_senha = True
        perfil.save()
        self.client.force_login(usuario)
        self.assertRedirects(self.client.get(reverse("frete:inicio")), reverse("contas:senha"))
        fraca = self.client.post(reverse("contas:senha"), {"old_password": SENHA, "new_password1": "123456", "new_password2": "123456"})
        self.assertEqual(fraca.status_code, 200)   # validadores do Django recusam senha fraca
        nova = "OutraSenhaBemForte#2027"
        resposta = self.client.post(reverse("contas:senha"), {"old_password": SENHA, "new_password1": nova, "new_password2": nova})
        self.assertRedirects(resposta, reverse("contas:minha_conta"))
        perfil.refresh_from_db()
        self.assertFalse(perfil.trocar_senha)
        self.assertEqual(self.client.get(reverse("frete:inicio")).status_code, 200)


class LicencaTests(TestCase):
    def setUp(self):
        self.conta, self.usuario = cliente()
        self.client.force_login(self.usuario)

    def test_conta_suspensa_bloqueia(self):
        self.conta.situacao = Conta.SUSPENSA
        self.conta.save()
        resposta = self.client.get(reverse("frete:inicio"))
        self.assertContains(resposta, "suspenso", status_code=403)
        self.assertEqual(self.client.get(reverse("contas:minha_conta")).status_code, 200)   # ainda vê a própria conta

    def test_teste_vencido_bloqueia(self):
        self.conta.situacao, self.conta.valido_ate = Conta.TESTE, Conta.objects.get().valido_ate.replace(year=2020)
        self.conta.save()
        self.assertContains(self.client.get(reverse("frete:inicio")), "teste terminou", status_code=403)

    def test_usuario_sem_conta_bloqueia(self):
        sem_conta = get_user_model().objects.create_user("solto", password=SENHA)
        self.client.force_login(sem_conta)
        self.assertEqual(self.client.get(reverse("frete:inicio")).status_code, 403)

    def test_plano_essencial_nao_abre_cte_nem_dre(self):
        self.conta.plano = "essencial"
        self.conta.save()
        empresa = Empresa.objects.create(conta=self.conta, nome="T")
        self.assertEqual(self.client.get(reverse("frete:aba", args=[empresa.pk, "tabela"])).status_code, 200)
        for aba in ("cte", "analise", "subcontratados", "dre", "reforma"):
            with self.subTest(aba=aba):
                self.assertContains(self.client.get(reverse("frete:aba", args=[empresa.pk, aba])), "Profissional"
                                    if aba in ("cte", "analise", "subcontratados") else "Completo", status_code=403)
        resposta = self.client.post(reverse("frete:consultar_subcontratados", args=[empresa.pk]), {"documentos": "11222333000181"})
        self.assertEqual(resposta.status_code, 403)

    def test_limite_de_transportadoras_do_plano(self):
        self.conta.plano = "profissional"   # 1 transportadora
        self.conta.save()
        Empresa.objects.create(conta=self.conta, nome="Primeira")
        self.client.post(reverse("frete:inicio"), {"nome": "Segunda"})
        self.assertEqual(self.conta.empresas.count(), 1)


class DuasEtapasTests(TestCase):
    def setUp(self):
        self.equipe = get_user_model().objects.create_user("equipe", password=SENHA, is_staff=True)

    def ativar(self):
        self.client.get(reverse("contas:dois_fatores"))
        segredo = self.client.session["totp_novo"]
        resposta = self.client.post(reverse("contas:dois_fatores"), {"acao": "ativar", "codigo": codigo_atual(segredo)})
        return segredo, resposta

    def test_equipe_precisa_configurar_antes_do_painel(self):
        self.client.post(reverse("entrar"), {"username": "equipe", "password": SENHA})
        self.assertRedirects(self.client.get(reverse("painel:inicio")), reverse("contas:dois_fatores"))
        segredo, resposta = self.ativar()
        self.assertContains(resposta, "códigos de recuperação")
        perfil = perfil_de(self.equipe)
        self.assertTrue(perfil.totp_ativo)
        self.assertNotIn(segredo, perfil.totp_segredo)           # guardado cifrado
        self.assertEqual(totp.decifrar(perfil.totp_segredo), segredo)
        self.assertEqual(self.client.get(reverse("painel:inicio")).status_code, 200)

    def test_login_pede_codigo_e_nao_aceita_o_mesmo_codigo_duas_vezes(self):
        self.client.force_login(self.equipe)
        segredo, _ = self.ativar()
        self.client.post(reverse("sair"))
        resposta = self.client.post(reverse("entrar"), {"username": "equipe", "password": SENHA})
        self.assertRedirects(resposta, reverse("contas:codigo"))
        self.assertNotIn("_auth_user_id", self.client.session)   # só a senha não basta
        codigo = codigo_atual(segredo, 1)
        self.assertRedirects(self.client.post(reverse("contas:codigo"), {"codigo": codigo}), reverse("painel:inicio"))
        self.client.post(reverse("sair"))
        self.client.post(reverse("entrar"), {"username": "equipe", "password": SENHA})
        self.assertContains(self.client.post(reverse("contas:codigo"), {"codigo": codigo}), "Código inválido ou já usado.")

    def test_codigo_de_recuperacao_vale_uma_vez(self):
        self.client.force_login(self.equipe)
        _, resposta = self.ativar()
        recuperacao = resposta.context["codigos"][0]
        for vez in range(2):
            self.client.post(reverse("sair"))
            self.client.post(reverse("entrar"), {"username": "equipe", "password": SENHA})
            resposta = self.client.post(reverse("contas:codigo"), {"codigo": recuperacao.lower()})
            if vez == 0:
                self.assertRedirects(resposta, reverse("painel:inicio"))
            else:
                self.assertContains(resposta, "Código inválido ou já usado.")
        self.assertEqual(len(perfil_de(self.equipe).codigos_recuperacao), 7)

    def test_codigo_expira_depois_de_5_minutos(self):
        self.client.force_login(self.equipe)
        segredo, _ = self.ativar()
        self.client.post(reverse("sair"))
        self.client.post(reverse("entrar"), {"username": "equipe", "password": SENHA})
        sessao = self.client.session
        sessao["pendente_2fa"] = {**sessao["pendente_2fa"], "quando": time.time() - 301}
        sessao.save()
        self.assertRedirects(self.client.post(reverse("contas:codigo"), {"codigo": codigo_atual(segredo, 1)}), reverse("entrar"))

    def test_qr_code_e_uma_imagem_valida(self):
        from urllib.parse import unquote
        self.client.force_login(self.equipe)
        qr = self.client.get(reverse("contas:dois_fatores")).context["qr"]
        self.assertTrue(qr.startswith("data:image/svg+xml"))
        self.assertIn("xmlns='http://www.w3.org/2000/svg'", unquote(qr))   # sem isso a imagem aparece quebrada

    def test_equipe_nao_desliga_as_duas_etapas(self):
        self.client.force_login(self.equipe)
        segredo, _ = self.ativar()
        self.client.post(reverse("contas:dois_fatores"), {"acao": "desativar", "codigo": codigo_atual(segredo, 1)})
        self.assertTrue(perfil_de(self.equipe).totp_ativo)

    def test_cliente_liga_e_desliga(self):
        conta, usuario = cliente()
        self.client.force_login(usuario)
        segredo, _ = self.ativar()
        self.assertTrue(perfil_de(usuario).totp_ativo)
        self.client.post(reverse("contas:dois_fatores"), {"acao": "desativar", "codigo": codigo_atual(segredo, 1)})
        self.assertFalse(perfil_de(usuario).totp_ativo)

    def test_conferir_totp_rfc6238(self):
        # vetor do RFC 6238 (SHA-1, segredo "12345678901234567890"), truncado a 6 dígitos
        import base64
        segredo = base64.b32encode(b"12345678901234567890").decode()
        self.assertEqual(totp._codigo(segredo, 59 // 30), "287082")
        self.assertEqual(totp.conferir(segredo, "287082", agora=59), 1)
        self.assertIsNone(totp.conferir(segredo, "287082", ultimo_passo=1, agora=59))
        self.assertIsNone(totp.conferir(segredo, "000000", agora=59))


class AdminTecnicoTests(TestCase):
    def test_admin_do_django_exige_login_e_duas_etapas(self):
        from django.conf import settings
        caminho = f"/{settings.ADMIN_CAMINHO}/"
        resposta = self.client.get(caminho, follow=True)
        self.assertEqual(resposta.request["PATH_INFO"], "/entrar/")
        chefe = get_user_model().objects.create_superuser("chefe", password=SENHA)
        Perfil.objects.create(usuario=chefe)
        self.client.force_login(chefe)
        self.assertRedirects(self.client.get(caminho), reverse("contas:dois_fatores"))
