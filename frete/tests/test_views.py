"""Telas, permissões e gravação da Tabela de Frete."""
import io
import zipfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from frete.models import Empresa
from frete.models import Configuracao, Cte, Dre, RotaCte
from frete.tests.fabrica import cancelamento_xml, cte_xml
from frete.tests.test_motor import DRE_TEXTO

CNPJ = "11222333000181"


def _zip(arquivos: dict) -> bytes:
    dados = io.BytesIO()
    with zipfile.ZipFile(dados, "w") as pacote:
        for nome, conteudo in arquivos.items():
            pacote.writestr(nome, conteudo)
    return dados.getvalue()


class TabelaFreteTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(nome="Transportes Teste", cnpj=CNPJ)
        self.outra = Empresa.objects.create(nome="Outra Transportadora", cnpj="44555666000199")
        self.usuario = get_user_model().objects.create_user("operador", password="SenhaMuitoForte987!")
        self.empresa.usuarios.add(self.usuario)
        self.client.force_login(self.usuario)

    def url(self, aba, empresa=None):
        return reverse("frete:aba", args=[(empresa or self.empresa).pk, aba])

    def salvar(self, **dados):
        return self.client.post(reverse("frete:salvar", args=[self.empresa.pk]), dados)

    def test_todas_as_abas_abrem(self):
        for aba in ("parametros", "tabela", "cotacao", "cte", "analise", "subcontratados", "dre", "reforma"):
            with self.subTest(aba=aba):
                resposta = self.client.get(self.url(aba))
                self.assertEqual(resposta.status_code, 200)
                self.assertContains(resposta, "Tabela de Frete por UF")

    def test_inicio_vai_direto_quando_ha_uma_empresa(self):
        resposta = self.client.get(reverse("frete:inicio"))
        self.assertRedirects(resposta, self.url("tabela"))

    def test_sem_login_vai_para_entrar(self):
        self.client.logout()
        self.assertRedirects(self.client.get(self.url("tabela")), "/entrar/?next=" + self.url("tabela"))
        self.assertEqual(self.salvar(alvo="parametro", campo="margem", valor="20").status_code, 302)

    def test_cadastra_empresa_e_entra_nela(self):
        resposta = self.client.post(reverse("frete:inicio"), {"nome": "Nova Transportes", "cnpj": "33.000.167/0001-01"})
        nova = Empresa.objects.get(nome="Nova Transportes")
        self.assertRedirects(resposta, self.url("parametros", nova))
        self.assertEqual(nova.cnpj, "33000167000101")
        self.assertIn(self.usuario, nova.usuarios.all())
        resposta = self.client.post(reverse("frete:inicio"), {"nome": "Ruim", "cnpj": "123"})
        self.assertContains(resposta, "CNPJ inválido")

    def test_empresa_de_outro_usuario_da_404(self):
        self.assertEqual(self.client.get(self.url("tabela", self.outra)).status_code, 404)
        resposta = self.client.post(reverse("frete:salvar", args=[self.outra.pk]), {"alvo": "parametro", "campo": "margem", "valor": "1"})
        self.assertEqual(resposta.status_code, 404)

    def test_gravar_parametro_e_regime(self):
        self.assertEqual(self.salvar(alvo="parametro", campo="margem", valor="25,5").status_code, 200)
        self.assertEqual(self.salvar(alvo="parametro", campo="regime", valor="presumido").status_code, 200)
        parametros = Configuracao.objects.get(empresa=self.empresa).parametros
        self.assertEqual(parametros["margem"], 25.5)
        self.assertEqual((parametros["pis"], parametros["cofins"], parametros["irpj_csll"]), (0.65, 3.0, 2.28))
        self.assertEqual(self.salvar(alvo="parametro", campo="inexistente", valor="1").status_code, 400)

    def test_gravar_rota_e_ver_na_tabela(self):
        self.salvar(alvo="rota", origem="PR", destino="PR", campo="distancia", valor="420")
        self.assertEqual(Configuracao.objects.get(empresa=self.empresa).rotas, {"PR": {"PR": {"distancia": 420}}})
        self.assertContains(self.client.get(self.url("tabela")), "R$ 8.593")
        self.assertEqual(self.salvar(alvo="rota", origem="PR", destino="ZZ", campo="distancia", valor="1").status_code, 400)

    def test_simulador_e_cotacao(self):
        self.salvar(alvo="rota", origem="PR", destino="SP", campo="distancia", valor="408")
        self.salvar(alvo="parametro", campo="antt_tipo", valor="granel_liquido")
        self.salvar(alvo="parametro", campo="antt_eixos", valor="2")
        resposta = self.client.get(self.url("tabela") + "?uf=SP&preco=7500")
        self.assertContains(resposta, "R$ 1.813 · 24,18%")
        resposta = self.client.get(self.url("cotacao") + "?origem=SC&destino=MG&modo=destino&alvo=MG")
        self.assertContains(resposta, "R$ 23.251")

    def test_reforma(self):
        self.salvar(alvo="reforma", campo="ano", valor="2030")
        self.assertContains(self.client.get(self.url("reforma")), "Informe a alíquota de referência do IBS")
        self.salvar(alvo="reforma", campo="ibs_referencia", valor="17,7")
        self.assertNotContains(self.client.get(self.url("reforma")), "Informe a alíquota de referência do IBS")

    def importar(self, arquivos):
        return self.client.post(reverse("frete:importar_cte", args=[self.empresa.pk]), {"arquivos": arquivos}, follow=True)

    def test_importar_ctes_com_cancelamento_repetido_e_outro_emitente(self):
        pacote = _zip({
            "a/1.xml": cte_xml(1, cnpj_emitente=CNPJ),
            "a/2.xml": cte_xml(2, cnpj_emitente=CNPJ),
            "a/2-copia.xml": cte_xml(2, cnpj_emitente=CNPJ),
            "a/outro.xml": cte_xml(3, cnpj_emitente="77888999000155"),
            "a/canc.xml": cancelamento_xml(2, CNPJ),
            "a/ruim.xml": b"<nada",
        })
        resposta = self.importar([SimpleUploadedFile("ctes.zip", pacote)])
        self.assertContains(resposta, "2 CT-e novos")
        self.assertContains(resposta, "1 de outro CNPJ")
        self.assertEqual(Cte.objects.filter(empresa=self.empresa).count(), 2)
        self.assertTrue(Cte.objects.get(empresa=self.empresa, numero=2).cancelado)
        # Cancelamento antes do CT-e: quando o CT-e chega, entra cancelado.
        self.importar([SimpleUploadedFile("c.xml", cancelamento_xml(9, CNPJ))])
        self.importar([SimpleUploadedFile("9.xml", cte_xml(9, cnpj_emitente=CNPJ))])
        self.assertTrue(Cte.objects.get(empresa=self.empresa, numero=9).cancelado)
        resposta = self.importar([SimpleUploadedFile("1.xml", cte_xml(1, cnpj_emitente=CNPJ))])
        self.assertContains(resposta, "0 CT-e novos · 1 já estava na base")

    def test_de_para_e_analise(self):
        self.importar([SimpleUploadedFile("1.xml", cte_xml(1, cnpj_emitente=CNPJ, mun_ini="PINHAIS", mun_fim="PONTE NOVA", uf_fim="MG"))])
        lido = Cte.objects.get(empresa=self.empresa)
        self.assertEqual(self.salvar(alvo="cliente", documento=lido.tomador_doc, campo="nome_curto", valor="Cliente principal").status_code, 200)
        self.assertEqual(self.salvar(alvo="cliente", documento="00000000000000", campo="nome_curto", valor="x").status_code, 400)
        self.assertEqual(self.salvar(alvo="rota_cte", chave="PINHAIS/PR → PONTE NOVA/MG", valor="1004").status_code, 200)
        self.assertEqual(RotaCte.objects.get(empresa=self.empresa).km, 1004)
        self.assertEqual(self.salvar(alvo="rota_cte", chave="X/PR → Y/SP", valor="10").status_code, 400)
        for visao in ("uf", "rota", "cliente", "cte"):
            with self.subTest(visao=visao):
                resposta = self.client.get(self.url("analise") + f"?visao={visao}")
                self.assertEqual(resposta.status_code, 200)
        self.assertContains(self.client.get(self.url("analise") + "?visao=cliente"), "Cliente principal")
        csv = self.client.get(reverse("frete:analise_csv", args=[self.empresa.pk]))
        self.assertIn("Cliente principal", csv.content.decode("utf-8-sig"))
        self.assertIn("1004", csv.content.decode("utf-8-sig"))
        self.client.post(reverse("frete:limpar_cte", args=[self.empresa.pk]))
        self.assertFalse(Cte.objects.filter(empresa=self.empresa).exists())

    def test_dre_texto_classificacao_e_aplicar(self):
        resposta = self.client.post(reverse("frete:dre_anexar", args=[self.empresa.pk]), {"texto": DRE_TEXTO}, follow=True)
        self.assertContains(resposta, "DRE lida")
        self.salvar(alvo="dre", campo="km", valor="1.200.000")
        dre = Dre.objects.get(empresa=self.empresa)
        self.assertEqual(dre.km, 1200000)
        indice = next(i for i, l in enumerate(dre.linhas) if l["conta"] == "Pedágios")
        self.assertEqual(self.salvar(alvo="dre", campo="classe", indice=str(indice), valor="variavel").status_code, 200)
        self.assertEqual(self.salvar(alvo="dre", campo="classe", indice="999", valor="variavel").status_code, 400)
        self.salvar(alvo="dre", campo="classe", indice=str(indice), valor="ja_na_tabela")
        resposta = self.client.get(self.url("dre"))
        self.assertContains(resposta, "R$ 236.759")
        self.client.post(reverse("frete:dre_acao", args=[self.empresa.pk, "aplicar"]))
        parametros = Configuracao.objects.get(empresa=self.empresa).parametros
        self.assertEqual((parametros["rateio_fixo"], parametros["km_mes"]), ("km", 100000))
        self.assertAlmostEqual(parametros["custo_fixo_mensal"], 54469.5, places=1)

    def test_dre_arquivo_invalido(self):
        arquivo = SimpleUploadedFile("dre.docx", b"nada")
        resposta = self.client.post(reverse("frete:dre_anexar", args=[self.empresa.pk]), {"arquivo": arquivo}, follow=True)
        self.assertContains(resposta, "Envie a DRE em")
        self.assertFalse(Dre.objects.exists())

    def test_csv_da_tabela_neutraliza_formula(self):
        self.importar([SimpleUploadedFile("1.xml", cte_xml(1, cnpj_emitente=CNPJ, tomador="=HYPERLINK(1)"))])
        csv = self.client.get(reverse("frete:analise_csv", args=[self.empresa.pk])).content.decode("utf-8-sig")
        self.assertNotIn(";=HYPERLINK", csv)
        tabela = self.client.get(reverse("frete:tabela_csv", args=[self.empresa.pk]))
        self.assertEqual(tabela.status_code, 200)
        self.assertIn("Preço viagem R$", tabela.content.decode("utf-8-sig"))

    def test_menu_mostra_a_ferramenta(self):
        resposta = self.client.get(self.url("tabela"))
        self.assertContains(resposta, reverse("frete:inicio"))
