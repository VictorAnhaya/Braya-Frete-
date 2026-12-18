"""Painel administrativo: só a equipe entra, e cada ação fica registrada."""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from contas.models import Conta, Evento, Perfil
from frete.tests.fabrica import cliente

SENHA = "SenhaMuitoForte987!"


def equipe_logada(client):
    usuario = get_user_model().objects.create_user("equipe", password=SENHA, is_staff=True)
    Perfil.objects.create(usuario=usuario, totp_ativo=True, totp_segredo="x")
    client.force_login(usuario)
    sessao = client.session
    sessao["2fa_ok"] = True
    sessao.save()
    return usuario


class AcessoAoPainelTests(TestCase):
    def test_cliente_nao_ve_o_painel(self):
        _, usuario = cliente()
        self.client.force_login(usuario)
        for nome in ("painel:inicio", "painel:contas", "painel:seguranca"):
            self.assertEqual(self.client.get(reverse(nome)).status_code, 404)

    def test_sem_login_vai_para_entrar(self):
        self.assertTrue(self.client.get(reverse("painel:inicio")).url.startswith("/entrar/"))

    def test_equipe_sem_codigo_nesta_sessao_volta_para_duas_etapas(self):
        usuario = equipe_logada(self.client)
        sessao = self.client.session
        sessao["2fa_ok"] = False
        sessao.save()
        self.assertRedirects(self.client.get(reverse("painel:inicio")), reverse("contas:dois_fatores"))
        self.assertTrue(usuario.is_staff)


class PainelTests(TestCase):
    def setUp(self):
        equipe_logada(self.client)

    def test_telas_abrem(self):
        conta, _ = cliente()
        for url in (reverse("painel:inicio"), reverse("painel:contas"), reverse("painel:conta_nova"),
                    reverse("painel:conta", args=[conta.pk]), reverse("painel:seguranca"),
                    reverse("painel:contas") + "?q=cliente&situacao=ativa", reverse("painel:seguranca") + "?nivel=alerta&q=x"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_cria_cliente_e_o_dono_entra_com_a_senha_temporaria(self):
        resposta = self.client.post(reverse("painel:conta_nova"), {
            "nome": "Transportes Novos", "documento": "33.000.167/0001-01", "plano": "profissional",
            "situacao": "teste", "valido_ate": "2099-12-31", "dono_nome": "Maria Souza", "dono_usuario": "Maria.Souza"})
        self.assertContains(resposta, "maria.souza")
        senha = resposta.context["senha"]
        conta = Conta.objects.get(nome="Transportes Novos")
        self.assertEqual(conta.documento, "33000167000101")
        dono = get_user_model().objects.get(username="maria.souza")
        self.assertEqual((dono.perfil.conta, dono.perfil.papel, dono.perfil.trocar_senha), (conta, Perfil.DONO, True))
        self.assertTrue(Evento.objects.filter(acao="painel_conta_criada", conta=conta).exists())
        self.assertNotIn(senha, "".join(Evento.objects.values_list("detalhe", flat=True)))   # senha não vai para o registro
        self.client.post(reverse("sair"))
        self.client.post(reverse("entrar"), {"username": "maria.souza", "password": senha})
        self.assertRedirects(self.client.get(reverse("frete:inicio")), reverse("contas:senha"))

    def test_usuario_repetido_ou_cnpj_invalido(self):
        cliente(usuario="operador")
        resposta = self.client.post(reverse("painel:conta_nova"), {
            "nome": "X", "documento": "123", "plano": "essencial", "situacao": "teste", "valido_ate": "2099-01-01",
            "dono_nome": "Y", "dono_usuario": "operador"})
        self.assertContains(resposta, "Esse usuário já existe.")
        self.assertContains(resposta, "CNPJ inválido")
        self.assertFalse(Conta.objects.filter(nome="X").exists())

    def test_suspender_estender_e_ativar(self):
        conta, usuario = cliente()
        self.client.post(reverse("painel:conta_acao", args=[conta.pk, "suspender"]))
        conta.refresh_from_db()
        self.assertFalse(conta.acesso_liberado)
        validade = conta.valido_ate
        self.client.post(reverse("painel:conta_acao", args=[conta.pk, "estender"]))
        conta.refresh_from_db()
        self.assertEqual(((conta.valido_ate - validade).days, conta.situacao), (30, Conta.ATIVA))
        self.assertEqual(self.client.get(reverse("painel:conta_acao", args=[conta.pk, "suspender"])).status_code, 405)
        self.assertEqual(self.client.post(reverse("painel:conta_acao", args=[conta.pk, "apagar"])).status_code, 404)

    def test_editar_conta(self):
        conta, _ = cliente()
        self.client.post(reverse("painel:conta", args=[conta.pk]), {
            "nome": "Nome Novo", "documento": "", "plano": "essencial", "situacao": "ativa", "valido_ate": "2099-01-01", "observacoes": "pago via pix"})
        conta.refresh_from_db()
        self.assertEqual((conta.nome, conta.plano, conta.observacoes), ("Nome Novo", "essencial", "pago via pix"))

    def test_usuarios_limite_senha_bloqueio_e_2fa(self):
        conta, dono = cliente(plano="essencial")   # 2 usuários
        resposta = self.client.post(reverse("painel:usuario_novo", args=[conta.pk]), {"nome": "Ana Lima", "usuario": "ana"})
        self.assertContains(resposta, "Usuário criado")
        self.client.post(reverse("painel:usuario_novo", args=[conta.pk]), {"nome": "Terceiro", "usuario": "terceiro"})
        self.assertFalse(get_user_model().objects.filter(username="terceiro").exists())

        antiga = dono.password
        resposta = self.client.post(reverse("painel:usuario_acao", args=[dono.pk, "senha"]))
        dono.refresh_from_db()
        self.assertNotEqual(dono.password, antiga)
        self.assertTrue(dono.check_password(resposta.context["senha"]))
        self.assertTrue(dono.perfil.trocar_senha)

        self.client.post(reverse("painel:usuario_acao", args=[dono.pk, "bloquear"]))
        dono.refresh_from_db()
        self.assertFalse(dono.is_active)
        dono.perfil.totp_ativo = True
        dono.perfil.save()
        self.client.post(reverse("painel:usuario_acao", args=[dono.pk, "zerar_2fa"]))
        dono.perfil.refresh_from_db()
        self.assertFalse(dono.perfil.totp_ativo)

    def test_nao_mexe_em_usuario_da_equipe(self):
        outro = get_user_model().objects.create_user("outro_admin", password=SENHA, is_staff=True)
        self.assertEqual(self.client.post(reverse("painel:usuario_acao", args=[outro.pk, "senha"])).status_code, 404)
