"""Motor da Tabela de Frete: confere as contas com os números do modelo de referência (Lucro Real, origem PR)."""
from datetime import date
from types import SimpleNamespace

from django.test import SimpleTestCase

from frete.motor import analise, antt, cte, dre, reforma, rotas, ufs
from frete.motor.parametros import Parametros, numero_br
from frete.tests.fabrica import cancelamento_xml, cte_xml

# Modelo de referência: carga granel líquido, 2 eixos (tabela A), demais parâmetros no padrão.
REFERENCIA = Parametros().com(antt_tipo="granel_liquido", antt_eixos=2)
ROTAS_PR = {"PR": {"PR": {"distancia": 420}, "SP": {"distancia": 408}, "RS": {"distancia": 711}}}


class ParametrosTests(SimpleTestCase):
    def test_padroes_e_derivados(self):
        p = Parametros()
        self.assertAlmostEqual(p.custo_fixo_km, 3.75)
        self.assertAlmostEqual(p.custo_total_km, 6.95)
        self.assertEqual(p.capacidade_t, 27)

    def test_tributos_lucro_real_com_icms_12_e_7(self):
        self.assertAlmostEqual(Parametros().tributos(12) * 100, 20.14, places=2)
        self.assertAlmostEqual(Parametros().tributos(7) * 100, 15.60, places=2)

    def test_simples_usa_o_das(self):
        self.assertAlmostEqual(Parametros().com(regime="simples", das=11.5).tributos(12), 0.115)

    def test_de_dict_limita_e_corrige_valores(self):
        p = Parametros.de_dict({"margem": "300", "origem": "xx", "regime": "outro", "custo_variavel_km": "3,45",
                                "antt_tipo": "conteinerizada", "antt_eixos": "2", "retorno_vazio": "on"})
        self.assertEqual(p.margem, 95)
        self.assertEqual(p.origem, "PR")
        self.assertEqual(p.regime, "real")
        self.assertAlmostEqual(p.custo_variavel_km, 3.45)
        self.assertEqual(p.antt_eixos, 3)  # contêiner não tem 2 eixos: fica na configuração mais próxima
        self.assertTrue(p.retorno_vazio)

    def test_numero_br(self):
        self.assertEqual(numero_br("45.000"), 45000)
        self.assertEqual(numero_br("1.234,56"), 1234.56)
        self.assertEqual(numero_br("0.30"), 0.3)
        self.assertEqual(numero_br("R$ -2,5"), -2.5)
        self.assertEqual(numero_br("(831.691,19)"), -831691.19)
        self.assertIsNone(numero_br("abc"))
        self.assertIsNone(numero_br(float("nan")))


class AnttTests(SimpleTestCase):
    def test_coeficientes_e_piso(self):
        coef = antt.coeficiente("A", "granel_liquido", 2)
        self.assertEqual((coef.ccd, coef.cc), (4.1796, 471.98))
        self.assertAlmostEqual(antt.piso(420, coef), 2227.41, places=2)
        self.assertAlmostEqual(antt.piso(100, coef, retorno_vazio=True), 100 * 4.1796 + 471.98 + 0.92 * 4.1796 * 100)

    def test_todas_as_tabelas_tem_carga_geral_de_5_eixos(self):
        for tabela in antt.TABELAS:
            self.assertIsNotNone(antt.coeficiente(tabela, "carga_geral", 5), tabela)
        self.assertEqual(antt.eixos_de("A", "granel_pressurizada"), [5, 6, 9])


class UfsTests(SimpleTestCase):
    def test_estimativas(self):
        self.assertEqual(ufs.distancia_estimada("SC", "MG"), 1220)
        self.assertIsNone(ufs.distancia_estimada("PR", "AM"))
        self.assertIsNotNone(ufs.distancia_estimada("AM", "RR"))
        self.assertIsInstance(ufs.distancia_estimada("PR", "PR"), int)

    def test_icms_interestadual(self):
        self.assertEqual(ufs.icms_padrao("PR", "BA", 12), 7)
        self.assertEqual(ufs.icms_padrao("PR", "ES", 12), 7)
        self.assertEqual(ufs.icms_padrao("ES", "PR", 12), 12)
        self.assertEqual(ufs.icms_padrao("PR", "SP", 12), 12)
        self.assertEqual(ufs.icms_padrao("PR", "PR", 19), 19)


class RotasTests(SimpleTestCase):
    def test_pr_420_km(self):
        linha = rotas.preco(REFERENCIA, ROTAS_PR, "PR", "PR")
        self.assertEqual(linha.km_cobrados, 546)
        self.assertEqual(round(linha.custo), 4285)
        self.assertEqual(round(linha.preco), 8593)
        self.assertEqual(round(linha.por_tonelada), 318)
        self.assertAlmostEqual(linha.por_km, 20.46, places=2)
        self.assertEqual(round(linha.piso), 2227)
        self.assertEqual(round(linha.liquido), 6823)
        self.assertAlmostEqual(linha.vs_piso * 100, 206.3, places=1)
        self.assertEqual(linha.situacao, "precificado")
        self.assertEqual(linha.rota.pedagio, 40)
        self.assertTrue(linha.rota.estimado("pedagio"))
        self.assertFalse(linha.rota.estimado("distancia"))

    def test_sp_408_km(self):
        linha = rotas.preco(REFERENCIA, ROTAS_PR, "PR", "SP")
        self.assertEqual(round(linha.custo), 4176)
        self.assertEqual(round(linha.preco), 8376)
        self.assertEqual(round(linha.piso), 2177)

    def test_cotacao_estimada_sc_mg(self):
        linha = rotas.preco(REFERENCIA, ROTAS_PR, "SC", "MG")
        self.assertEqual((linha.rota.distancia, linha.rota.pedagio, linha.rota.icms), (1220, 120, 12))
        self.assertEqual(round(linha.km_cobrados), 1586)
        self.assertEqual(round(linha.custo), 11593)
        self.assertEqual(round(linha.preco), 23251)
        self.assertEqual(round(linha.piso), 5571)

    def test_simulador(self):
        simulacao = rotas.simular(REFERENCIA, rotas.preco(REFERENCIA, ROTAS_PR, "PR", "SP"), 7500)
        self.assertAlmostEqual(simulacao.tributos, 1510.5, places=1)
        self.assertEqual(round(simulacao.resultado), 1813)
        self.assertAlmostEqual(simulacao.margem_resultado * 100, 24.18, places=2)
        self.assertAlmostEqual(simulacao.diferenca_tabela * 100, -10.5, places=1)
        self.assertAlmostEqual(simulacao.vs_piso * 100, 173.3, places=1)

    def test_sem_estrada_fica_sem_preco(self):
        linha = rotas.preco(REFERENCIA, {}, "PR", "AM")
        self.assertIsNone(linha.preco)
        self.assertEqual(linha.situacao, "sem_distancia")

    def test_margem_inviavel(self):
        linha = rotas.preco(REFERENCIA.com(margem=85), ROTAS_PR, "PR", "SP")
        self.assertIsNone(linha.preco)
        self.assertEqual(linha.situacao, "inviavel")

    def test_rateio_por_indice(self):
        p = REFERENCIA.com(rateio_fixo="indice", indice_custo_fixo=13.45)
        linha = rotas.preco(p, ROTAS_PR, "PR", "SP")
        custo = 530.4 * 3.20 + 40 + 450
        self.assertAlmostEqual(linha.custo, custo)
        self.assertAlmostEqual(linha.preco, custo / (1 - 0.2014 - 0.30 - 0.1345), places=0)

    def test_indicadores_da_tabela(self):
        linhas = rotas.tabela(REFERENCIA, ROTAS_PR)
        ind = rotas.indicadores(linhas)
        self.assertEqual((ind.com_preco, ind.total), (24, 27))  # AM, AP e RR sem estimativa
        self.assertEqual(ind.abaixo_piso, 0)
        self.assertEqual(ind.menor.rota.destino, "SC")

    def test_gravar_rota_e_voltar_a_estimativa(self):
        novo = rotas.gravar({}, "PR", "SP", "distancia", "408")
        self.assertEqual(novo, {"PR": {"SP": {"distancia": 408}}})
        self.assertEqual(rotas.gravar(novo, "PR", "SP", "distancia", ""), {})
        with self.assertRaises(ValueError):
            rotas.gravar({}, "PR", "XX", "distancia", "1")

    def test_todas_origens_para_um_destino(self):
        linhas = rotas.todas_origens(REFERENCIA, ROTAS_PR, "MG")
        precos = [l.preco for l in linhas if l.preco is not None]
        self.assertEqual(precos, sorted(precos))
        self.assertEqual({l.rota.origem for l in linhas}, set(ufs.SIGLAS))


class ReformaTests(SimpleTestCase):
    def test_2027_pr(self):
        linha = reforma.linha(REFERENCIA, reforma.Premissas(ano=2027), rotas.preco(REFERENCIA, ROTAS_PR, "PR", "PR"))
        self.assertEqual([round(v) for v in (linha.valor_servico, linha.icms, linha.cbs, linha.ibs, linha.total)],
                         [7387, 886, 728, 7, 8122])
        self.assertAlmostEqual(linha.vs_atual * 100, -5.5, places=1)
        self.assertAlmostEqual(linha.vs_tomador * 100, -14.0, places=1)

    def test_2030_com_ibs_informado(self):
        premissas = reforma.Premissas(ano=2030, ibs_referencia=17.7)
        linha = reforma.linha(REFERENCIA, premissas, rotas.preco(REFERENCIA, ROTAS_PR, "PR", "PR"))
        self.assertEqual([round(v) for v in (linha.valor_servico, linha.icms, linha.cbs, linha.ibs)], [7094, 681, 725, 227])

    def test_2029_sem_ibs_fica_pendente(self):
        linha = reforma.linha(REFERENCIA, reforma.Premissas(ano=2029), rotas.preco(REFERENCIA, ROTAS_PR, "PR", "PR"))
        self.assertTrue(linha.pendente)

    def test_2026_nao_muda_o_preco(self):
        preco = rotas.preco(REFERENCIA, ROTAS_PR, "PR", "PR")
        linha = reforma.linha(REFERENCIA, reforma.Premissas(ano=2026), preco)
        self.assertEqual(linha.total, preco.preco)

    def test_premissas_de_dict(self):
        p = reforma.Premissas.de_dict({"ano": "2040", "cbs_referencia": "11,8", "ibs_referencia": ""})
        self.assertEqual((p.ano, p.cbs_referencia, p.ibs_referencia), (2027, 11.8, None))
        self.assertAlmostEqual(p.cbs, 11.7)


DRE_TEXTO = """DEMONSTRAÇÃO DO RESULTADO DO EXERCÍCIO
Período: 01/01/2025 - 31/12/2025
RECEITA BRUTA 4.858.200,58
SERVICOS DE TRANSPORTE 4.858.200,58
DEDUÇÕES -831.691,19
(-) ICMS -233.846,60
(-) ISS -6.702,10
(-) COFINS -335.598,37
(-) PIS -72.860,17
(-) ICMS ANTECIPADO -182.683,95
RECEITA LÍQUIDA 4.026.509,39
CUSTOS DOS SERVIÇOS PRESTADOS -3.012.817,00
Combustíveis e lubrificantes -1.650.000,00
Pneus e recapagens -310.000,00
Manutenção da frota -548.817,00
Fretes de terceiros (agregados) -400.000,00
Pedágios -104.000,00
DESPESAS OPERACIONAIS -653.634,00
Salários e encargos -420.000,00
Aluguel do pátio -96.000,00
Depreciação de veículos -137.634,00
LUCRO LÍQUIDO 360.058,39
"""


class DreTests(SimpleTestCase):
    def test_leitura_e_classificacao_automatica(self):
        planilha = dre.ler_texto(DRE_TEXTO)
        classes = dict(zip((l["conta"] for l in planilha.linhas), dre.classificar(planilha.linhas)))
        self.assertNotIn("Período: 01/01/2025 - 31/12/2025", classes)  # datas não viram valor
        self.assertEqual(classes["RECEITA BRUTA"], "receita")
        self.assertEqual(classes["SERVICOS DE TRANSPORTE"], "ignorar")
        self.assertEqual(classes["DEDUÇÕES"], "subtotal")
        self.assertEqual(classes["(-) ICMS ANTECIPADO"], "deducao")
        self.assertEqual(classes["RECEITA LÍQUIDA"], "subtotal")
        self.assertEqual(classes["Combustíveis e lubrificantes"], "variavel")
        self.assertEqual(classes["Pedágios"], "ja_na_tabela")
        self.assertEqual(classes["Salários e encargos"], "fixo")
        self.assertEqual(classes["Depreciação de veículos"], "fixo")
        self.assertEqual(classes["LUCRO LÍQUIDO"], "subtotal")

    def test_resultado_e_ponto_de_equilibrio(self):
        planilha = dre.ler_texto(DRE_TEXTO)
        r = dre.resultado(planilha.linhas, dre.classificar(planilha.linhas), meses=12, km=1_200_000)
        self.assertEqual(round(r.receita), 4858201)
        self.assertEqual(round(r.deducoes), 831691)
        self.assertEqual(round(r.variaveis), 2908817)
        self.assertEqual(round(r.fixos), 653634)
        self.assertAlmostEqual(r.margem_contribuicao * 100, 23.01, places=2)
        self.assertEqual(round(r.custo_fixo_mensal), 54470)
        self.assertEqual(round(r.equilibrio_mensal), 236759)
        self.assertAlmostEqual(r.margem_seguranca * 100, 41.5, places=1)
        self.assertAlmostEqual(r.indice_custo_fixo * 100, 13.45, places=2)
        self.assertAlmostEqual(r.variavel_km, 2.42, places=2)
        self.assertAlmostEqual(r.fixo_km, 0.54, places=2)
        aplicar = r.parametros_para_aplicar(usar_variavel=True)
        self.assertEqual((aplicar["rateio_fixo"], aplicar["km_mes"]), ("km", 100000))
        self.assertAlmostEqual(aplicar["custo_variavel_km"], 2.424, places=3)

    def test_sem_km_aplica_indice(self):
        planilha = dre.ler_texto(DRE_TEXTO)
        r = dre.resultado(planilha.linhas, dre.classificar(planilha.linhas))
        self.assertEqual(r.parametros_para_aplicar(False)["rateio_fixo"], "indice")
        self.assertEqual(r.parametros_para_aplicar(False)["indice_custo_fixo"], 13.45)

    def test_viagens_por_uf(self):
        linha = rotas.preco(REFERENCIA, ROTAS_PR, "PR", "PR")
        viagens = dre.viagens_por_uf(REFERENCIA, [linha], 54469)[0]
        self.assertEqual(round(viagens.margem_contribuicao), 4626)
        self.assertAlmostEqual(viagens.viagens_mes, 11.8, places=1)

    def test_planilha_excel(self):
        import io
        from openpyxl import Workbook
        livro = Workbook()
        aba = livro.active
        aba.append(["Conta", "2024", "2025"])
        aba.append(["Receita bruta", 4000000, 4858200.58])
        aba.append(["Combustível", -1500000, "-1.650.000,00"])
        dados = io.BytesIO()
        livro.save(dados)
        planilha = dre.ler_arquivo("dre.xlsx", dados.getvalue())
        self.assertEqual(planilha.colunas, ["2024", "2025"])
        self.assertEqual(planilha.linhas[1]["valores"], [-1500000, -1650000])
        self.assertEqual(dre.valor_da_linha(planilha.linhas[0], "ultima"), 4858200.58)
        self.assertEqual(dre.valor_da_linha(planilha.linhas[0], "0"), 4000000)

    def test_formato_desconhecido(self):
        with self.assertRaises(dre.DreIlegivel):
            dre.ler_arquivo("dre.docx", b"x")


class CteTests(SimpleTestCase):
    def test_leitura_completa(self):
        lido = cte.ler_xml(cte_xml(1778, uf_fim="MG", mun_fim="EXTREMA", valor="6600.00", icms="792.00", peso_kg="5120.0000"))
        self.assertEqual(lido.numero, 1778)
        self.assertEqual(len(lido.chave), 44)
        self.assertEqual((lido.uf_ini, lido.mun_fim, lido.uf_fim), ("PR", "EXTREMA", "MG"))
        self.assertEqual((float(lido.valor), float(lido.icms), float(lido.pedagio), float(lido.peso_kg)), (6600, 792, 40, 5120))
        self.assertEqual(lido.tomador_nome, "CLIENTE 01 LTDA")
        self.assertEqual(lido.emissao, date(2025, 5, 20))

    def test_tomador_destinatario_e_toma4(self):
        self.assertEqual(cte.ler_xml(cte_xml(1, tomador_papel="3", tomador="DEST SA")).tomador_nome, "DEST SA")
        self.assertEqual(cte.ler_xml(cte_xml(2, toma4=True, tomador="OUTRO")).tomador_nome, "OUTRO")

    def test_cancelamento_e_homologacao(self):
        self.assertIsInstance(cte.ler_xml(cancelamento_xml(5)), cte.CancelamentoLido)
        self.assertIsNone(cte.ler_xml(cancelamento_xml(5, homologado=False)))
        with self.assertRaises(cte.XmlNaoReconhecido):
            cte.ler_xml(cte_xml(3, amb="2"))
        with self.assertRaises(cte.XmlNaoReconhecido):
            cte.ler_xml(b"<nfeProc/>")


def _registro(numero, **campos):
    lido = cte.ler_xml(cte_xml(numero, **campos))
    return SimpleNamespace(**lido.__dict__, cancelado=False)


class AnaliseTests(SimpleTestCase):
    def test_margem_piso_e_complemento(self):
        ctes = [
            _registro(1, uf_fim="SP", valor="8000.00", icms="960.00", peso_kg="26000"),
            _registro(2, uf_fim="SP", valor="900.00", icms="108.00", peso_kg="1000"),
            _registro(3, uf_fim="SP", valor="200.00", icms="24.00", tipo="1"),
            _registro(4, uf_fim="AM", mun_fim="MANAUS", valor="16700.00", icms="1169.00"),
        ]
        resultado = analise.analisar(ctes, REFERENCIA, ROTAS_PR)
        lotacao, fracionado, complemento, sem_km = resultado.ctes
        self.assertEqual(lotacao.km_fonte, "tabela")
        self.assertEqual(lotacao.km, 408)
        custo = 408 * 1.3 * 6.95 + 40 + 450
        self.assertAlmostEqual(lotacao.custo, custo)
        tributos = 960 + 0.0925 * (8000 - 960)
        self.assertAlmostEqual(lotacao.resultado, 8000 - tributos - custo)
        self.assertTrue(lotacao.comparado_ao_piso)
        self.assertFalse(lotacao.abaixo_do_piso)
        self.assertTrue(fracionado.fracionado)
        self.assertFalse(fracionado.comparado_ao_piso)
        self.assertIsNone(complemento.custo)
        self.assertIsNone(sem_km.custo)
        self.assertEqual((resultado.sem_km, resultado.complementos, resultado.fracionados), (1, 1, 1))
        self.assertEqual(resultado.total.faturamento, 8000 + 900 + 200 + 16700)

    def test_de_para_de_rota_e_rateio_pelo_peso(self):
        registro = _registro(1, mun_ini="PINHAIS", mun_fim="PONTE NOVA", uf_fim="MG", peso_kg="13500", pedagio=None)
        km_rotas = {analise.chave_rota("PINHAIS", "PR", "PONTE NOVA", "MG"): 1004}
        resultado = analise.analisar([registro], REFERENCIA, {}, km_rotas=km_rotas, ratear_pelo_peso=True)
        item = resultado.ctes[0]
        self.assertEqual((item.km, item.km_fonte), (1004, "rota"))
        viagem = (1004 * 1.3 * 6.95 + 100) * 0.5
        self.assertAlmostEqual(item.custo, viagem + 450)

    def test_cliente_de_para_muda_nome_e_piso(self):
        registro = _registro(1, uf_fim="SP", peso_kg="26000")
        clientes = {registro.tomador_doc: analise.ClienteDePara("Cliente principal", "frigorificada", 5)}
        item = analise.analisar([registro], REFERENCIA, ROTAS_PR, clientes=clientes).ctes[0]
        self.assertEqual(item.cliente, "Cliente principal")
        self.assertAlmostEqual(item.piso, 408 * 8.0623 + 757.98)

    def test_cancelado_e_anulacao_ficam_fora(self):
        cancelado = _registro(1)
        cancelado.cancelado = True
        resultado = analise.analisar([cancelado, _registro(2, tipo="2")], REFERENCIA, ROTAS_PR)
        self.assertEqual((len(resultado.ctes), resultado.anulacoes), (0, 1))

    def test_agrupamentos(self):
        ctes = [_registro(1, uf_fim="SP"), _registro(2, uf_fim="SP"), _registro(3, uf_fim="RS", tomador="OUTRO", tomador_cnpj="99000000000202")]
        resultado = analise.analisar(ctes, REFERENCIA, ROTAS_PR)
        self.assertEqual([g.chave for g in resultado.por_uf()], ["SP", "RS"])
        self.assertEqual(len(resultado.por_cliente()), 2)
        self.assertEqual(len(resultado.por_rota()), 2)
        self.assertEqual(resultado.por_cte()[0].cte.numero, 3)
