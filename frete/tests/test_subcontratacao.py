"""Consulta Simples: leitura dos documentos, regime de cada transportador, crédito e a tela."""
import io
import json
import urllib.error
from datetime import timedelta
from unittest import mock

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from frete.models import Empresa
from frete import consulta_cnpj
from frete.models import CadastroCnpj
from frete.motor import subcontratacao as sub

CNPJ_NORMAL = "33000167000101"
CNPJ_SIMPLES = "11444777000161"
CNPJ_MEI = "11222333000181"
CNPJ_BAIXADO = "12ABC34501DE35"   # exemplo oficial de CNPJ alfanumérico
CPF = "52998224725"


def brasilapi(nome, simples=False, mei=False, situacao="ATIVA", regimes=None):
    return {"razao_social": nome, "opcao_pelo_simples": simples, "opcao_pelo_mei": mei,
            "descricao_situacao_cadastral": situacao, "uf": "PR", "regime_tributario": regimes or [],
            "qsa": [{"nome_socio": "NÃO DEVE SER GRAVADO"}]}


OPCOES = sub.Opcoes(frete=10_000, icms_rota=12.0, presumido_icms=20.0, pis_cofins=9.25)


class DocumentosTests(SimpleTestCase):
    def test_aceita_mascara_separadores_e_cnpj_alfanumerico(self):
        leitura = sub.ler_documentos("33.000.167/0001-01, 529.982.247-25\n12.abc.345/01de-35;33000167000101")
        self.assertEqual(leitura.documentos, [CNPJ_NORMAL, CPF, CNPJ_BAIXADO])
        self.assertEqual(leitura.invalidos, [])

    def test_digito_errado_fica_de_fora(self):
        leitura = sub.ler_documentos("33000167000102 11111111111 529.982.247-25")
        self.assertEqual(leitura.documentos, [CPF])
        self.assertEqual(leitura.invalidos, ["33000167000102", "11111111111"])

    def test_limite_de_15(self):
        cnpjs = []
        for n in range(1, 18):
            base = f"{n:08d}0001"
            for tamanho in (12, 13):
                pesos = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)[13 - tamanho:]
                resto = sum(int(d) * p for d, p in zip(base, pesos)) % 11
                base += str(0 if resto < 2 else 11 - resto)
            cnpjs.append(base)
        leitura = sub.ler_documentos("\n".join(cnpjs))
        self.assertEqual(len(leitura.documentos), 15)
        self.assertEqual(leitura.excedentes, 2)


class RegimeTests(SimpleTestCase):
    def test_lucro_presumido_e_real_pela_tributacao_mais_recente(self):
        presumido = sub.cadastro_brasilapi(CNPJ_NORMAL, brasilapi("A", regimes=[
            {"ano": 2023, "forma_de_tributacao": "LUCRO REAL"}, {"ano": 2025, "forma_de_tributacao": "LUCRO PRESUMIDO"}]))
        self.assertEqual((presumido.regime, presumido.tributacao), (sub.PRESUMIDO, "Lucro Presumido · 2025"))
        real = sub.cadastro_brasilapi(CNPJ_NORMAL, brasilapi("A", regimes=[{"ano": 2024, "forma_de_tributacao": "LUCRO REAL"}]))
        self.assertEqual(real.regime, sub.REAL)
        self.assertEqual(sub.cadastro_brasilapi(CNPJ_NORMAL, brasilapi("A")).regime, sub.NORMAL)
        antigo = sub.Cadastro.de_dict(CNPJ_NORMAL, {"regime": "normal", "tributacao": "Lucro Real · 2024"})
        self.assertEqual(antigo.regime, sub.REAL)   # cache gravado antes da separação

    def test_brasilapi(self):
        self.assertEqual(sub.cadastro_brasilapi(CNPJ_MEI, brasilapi("A", simples=True, mei=True)).regime, sub.MEI)
        self.assertEqual(sub.cadastro_brasilapi(CNPJ_SIMPLES, brasilapi("B", simples=True)).regime, sub.SIMPLES)
        normal = sub.cadastro_brasilapi(CNPJ_NORMAL, brasilapi("C", regimes=[
            {"ano": 2024, "forma_de_tributacao": "LUCRO REAL"}, {"ano": 2025, "forma_de_tributacao": "LUCRO PRESUMIDO"}]))
        self.assertEqual(normal.regime, sub.PRESUMIDO)
        self.assertEqual(normal.tributacao, "Lucro Presumido · 2025")
        self.assertNotIn("qsa", normal.como_dict())

    def test_cnpjws(self):
        dados = {"razao_social": "D", "simples": {"simples": "Sim", "mei": "Não"},
                 "estabelecimento": {"situacao_cadastral": "Ativa", "estado": {"sigla": "SC"}}}
        cadastro = sub.cadastro_cnpjws(CNPJ_SIMPLES, dados)
        self.assertEqual((cadastro.regime, cadastro.situacao, cadastro.uf), (sub.SIMPLES, "ATIVA", "SC"))
        self.assertEqual(sub.cadastro_cnpjws(CNPJ_NORMAL, {"razao_social": "E", "simples": None}).regime, sub.NORMAL)


class CreditoTests(SimpleTestCase):
    def test_regime_normal_credito_cheio(self):
        c = sub.calcular(sub.Cadastro(CNPJ_NORMAL, sub.NORMAL, situacao="ATIVA"), OPCOES)
        self.assertEqual((c.icms, c.pis_cofins, c.total), (1200.0, 925.0, 2125.0))

    def test_cpf_e_mei_presumido(self):
        for cadastro in (sub.pessoa_fisica(CPF), sub.Cadastro(CNPJ_MEI, sub.MEI, situacao="ATIVA")):
            c = sub.calcular(cadastro, OPCOES)
            self.assertEqual(c.icms, 240.0)           # 20% de 12% sobre 10.000
            self.assertEqual(c.pis_cofins, 693.75)    # 75% de 9,25%

    def test_simples_dentro_do_das_pela_faixa_do_faturamento(self):
        simples = sub.Cadastro(CNPJ_SIMPLES, sub.SIMPLES, situacao="ATIVA")
        dentro = sub.calcular(simples, OPCOES, sub.Escolha(True, 500_000))
        # 3ª faixa: Anexo I (500.000 × 9,5% − 13.860) / 500.000 = 6,728%; ICMS 33,5% disso = 2,25388%
        self.assertEqual(dentro.apuracao.faixa, 3)
        self.assertAlmostEqual(dentro.icms_aliquota, 2.2539, places=4)
        self.assertEqual((dentro.icms, dentro.pis_cofins), (225.39, 693.75))
        self.assertIn("3ª faixa", dentro.regra_icms)

    def test_simples_sem_faturamento_fica_pendente(self):
        simples = sub.Cadastro(CNPJ_SIMPLES, sub.SIMPLES, situacao="ATIVA")
        pendente = sub.calcular(simples, OPCOES, sub.Escolha(True, None))
        self.assertIsNone(pendente.total)
        self.assertIn("faturamento dos últimos 12 meses", pendente.pendencia)
        acima_do_teto = sub.calcular(simples, OPCOES, sub.Escolha(True, 5_000_000))
        self.assertIn("4,8 milhões", acima_do_teto.pendencia)

    def test_simples_fora_do_das_e_acima_do_sublimite(self):
        simples = sub.Cadastro(CNPJ_SIMPLES, sub.SIMPLES, situacao="ATIVA")
        self.assertEqual(sub.calcular(simples, OPCOES, sub.Escolha(False)).icms, 1200.0)
        sublimite = sub.calcular(simples, OPCOES, sub.Escolha(True, 4_000_000))
        self.assertEqual((sublimite.icms, sublimite.apuracao.faixa), (1200.0, 6))
        self.assertIn("sublimite", sublimite.regra_icms)

    def test_lucro_presumido_e_real_credito_integral(self):
        for regime in (sub.PRESUMIDO, sub.REAL):
            c = sub.calcular(sub.Cadastro(CNPJ_NORMAL, regime, situacao="ATIVA"), OPCOES)
            self.assertEqual((c.icms, c.pis_cofins), (1200.0, 925.0))

    def test_contratante_fora_do_lucro_real_nao_credita_pis_cofins(self):
        opcoes = sub.Opcoes(frete=10_000, icms_rota=12.0, presumido_icms=20.0, pis_cofins=0)
        c = sub.calcular(sub.Cadastro(CNPJ_NORMAL, sub.NORMAL, situacao="ATIVA"), opcoes)
        self.assertEqual(c.pis_cofins, 0)

    def test_ranking(self):
        cadastros = [sub.pessoa_fisica(CPF), sub.Cadastro(CNPJ_NORMAL, sub.NORMAL, situacao="ATIVA"),
                     sub.Cadastro(CNPJ_SIMPLES, sub.SIMPLES, situacao="ATIVA"),
                     sub.Cadastro(CNPJ_BAIXADO, sub.NORMAL, situacao="BAIXADA"), sub.com_erro(CNPJ_MEI, "Fora do ar")]
        creditos = sub.comparar(cadastros, OPCOES, {CNPJ_SIMPLES: sub.Escolha(False)})
        self.assertEqual([c.cadastro.documento for c in creditos[:3]], [CNPJ_NORMAL, CNPJ_SIMPLES, CPF])
        self.assertTrue(creditos[0].maior)
        self.assertEqual(creditos[1].diferenca, 2125.0 - 1893.75)
        resumo = sub.consolidar(creditos)
        self.assertEqual((resumo["comparaveis"], resumo["fora"], resumo["amplitude"]), (3, 2, 2125.0 - 933.75))
        self.assertEqual([c.posicao for c in creditos[3:]], [None, None])
        self.assertIn("BAIXADA", creditos[3].pendencia)


class _Resposta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def abrir_falso(respostas: dict):
    """Abre a URL pedida devolvendo o JSON do CNPJ no fim do endereço; 404 se não houver."""
    chamadas = []

    def abrir(pedido, timeout=None):
        url = pedido.full_url
        chamadas.append(url)
        cnpj = url.rstrip("/").rsplit("/", 1)[-1]
        if "brasilapi" in url and cnpj in respostas:
            return _Resposta(json.dumps(respostas[cnpj]).encode())
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
    abrir.chamadas = chamadas
    return abrir


class ConsultaTests(TestCase):
    def test_consulta_grava_cache_e_nao_consulta_cpf(self):
        abrir = abrir_falso({CNPJ_SIMPLES: brasilapi("SIMPLES LTDA", simples=True)})
        resultado = consulta_cnpj.consultar([CNPJ_SIMPLES, CPF], abrir=abrir)
        self.assertEqual(resultado[CNPJ_SIMPLES].regime, sub.SIMPLES)
        self.assertEqual(resultado[CPF].regime, sub.CPF)
        self.assertEqual(len(abrir.chamadas), 1)
        salvo = CadastroCnpj.objects.get(cnpj=CNPJ_SIMPLES)
        self.assertEqual(salvo.fonte, "BrasilAPI")
        self.assertNotIn("qsa", json.dumps(salvo.dados))
        self.assertFalse(CadastroCnpj.objects.filter(cnpj=CPF).exists())

        consulta_cnpj.consultar([CNPJ_SIMPLES], abrir=abrir)
        self.assertEqual(len(abrir.chamadas), 1)   # veio do cache

    def test_cache_vencido_consulta_de_novo(self):
        CadastroCnpj.objects.create(cnpj=CNPJ_SIMPLES, dados={"regime": "normal"}, fonte="BrasilAPI",
                                    consultado_em=timezone.now() - timedelta(days=8))
        abrir = abrir_falso({CNPJ_SIMPLES: brasilapi("SIMPLES LTDA", simples=True)})
        self.assertEqual(consulta_cnpj.consultar([CNPJ_SIMPLES], abrir=abrir)[CNPJ_SIMPLES].regime, sub.SIMPLES)

    def test_nao_encontrado_e_indisponivel(self):
        resultado = consulta_cnpj.consultar([CNPJ_NORMAL], abrir=abrir_falso({}))
        self.assertEqual(resultado[CNPJ_NORMAL].erro, consulta_cnpj.NAO_ENCONTRADO)

        def fora_do_ar(pedido, timeout=None):
            raise urllib.error.URLError("timeout")
        resultado = consulta_cnpj.consultar([CNPJ_NORMAL], abrir=fora_do_ar)
        self.assertEqual(resultado[CNPJ_NORMAL].erro, consulta_cnpj.INDISPONIVEL)
        self.assertFalse(CadastroCnpj.objects.exists())


class TelaTests(TestCase):
    def setUp(self):
        from frete.tests.fabrica import cliente
        conta, usuario = cliente()
        self.empresa = Empresa.objects.create(conta=conta, nome="Transportes Teste", cnpj="11222333000181")
        self.client.force_login(usuario)
        self.consultar = reverse("frete:consultar_subcontratados", args=[self.empresa.pk])

    def test_aba_abre(self):
        resposta = self.client.get(reverse("frete:aba", args=[self.empresa.pk, "subcontratados"]))
        self.assertContains(resposta, "Consulta Simples: regime e crédito dos subcontratados")

    def test_consulta_mostra_ranking(self):
        respostas = {CNPJ_NORMAL: brasilapi("NORMAL TRANSPORTES SA"), CNPJ_SIMPLES: brasilapi("SIMPLES LTDA", simples=True)}
        with mock.patch("frete.consulta_cnpj.urllib.request.urlopen", abrir_falso(respostas)):
            resposta = self.client.post(self.consultar, {
                "documentos": f"{CNPJ_SIMPLES}\n{CNPJ_NORMAL}\n{CPF}", "frete": "10.000,00", "origem": "PR", "destino": "PR",
                "presumido_icms": "20", f"das_{CNPJ_SIMPLES}": "dentro", f"faturamento_{CNPJ_SIMPLES}": "500.000,00"})
        self.assertEqual(resposta.status_code, 200)
        creditos = resposta.context["consulta"]["creditos"]
        self.assertEqual(creditos[0].cadastro.nome, "NORMAL TRANSPORTES SA")
        self.assertContains(resposta, "Maior crédito")
        self.assertContains(resposta, f'name="faturamento_{CNPJ_SIMPLES}"')
        self.assertContains(resposta, "3ª faixa")
        self.assertContains(resposta, "Baixar relatório")

    def test_relatorio_excel(self):
        from openpyxl import load_workbook
        respostas = {CNPJ_NORMAL: brasilapi("=CMD() TRANSPORTES", regimes=[{"ano": 2025, "forma_de_tributacao": "LUCRO REAL"}]),
                     CNPJ_SIMPLES: brasilapi("SIMPLES LTDA", simples=True)}
        with mock.patch("frete.consulta_cnpj.urllib.request.urlopen", abrir_falso(respostas)):
            resposta = self.client.post(self.consultar, {
                "documentos": f"{CNPJ_SIMPLES}\n{CNPJ_NORMAL}\n{CPF}", "frete": "10.000,00", "origem": "PR", "destino": "SP",
                "presumido_icms": "20", f"faturamento_{CNPJ_SIMPLES}": "500.000,00", "formato": "xlsx"})
        self.assertEqual(resposta["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertIn("comparativo-subcontratados-PR-SP", resposta["Content-Disposition"])
        folha = load_workbook(io.BytesIO(resposta.content)).active
        textos = [c for linha in folha.iter_rows(values_only=True) for c in linha if isinstance(c, str)]
        self.assertIn("Lucro Real · 2025", textos)
        self.assertIn("'=CMD() TRANSPORTES", textos)   # nome da Receita não vira fórmula
        self.assertIn("3ª", textos)

    def test_sem_frete_ou_sem_documento_volta_com_erro(self):
        resposta = self.client.post(self.consultar, {"documentos": CPF, "frete": ""})
        self.assertContains(resposta, "Informe o valor do frete")
        resposta = self.client.post(self.consultar, {"documentos": "123", "frete": "1000"})
        self.assertContains(resposta, "Informe ao menos um CNPJ ou CPF válido")

    def test_get_nao_consulta(self):
        self.assertEqual(self.client.get(self.consultar).status_code, 405)
