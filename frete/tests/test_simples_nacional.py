"""Faixa e alíquota efetiva do Simples para transporte de cargas (LC 123/2006, art. 18, § 5º-E)."""
from django.test import SimpleTestCase

from frete.motor import simples_nacional as sn


class SimplesNacionalTests(SimpleTestCase):
    def test_exemplo_da_receita_4a_faixa(self):
        # RBT12 de R$ 1.760.000: Anexo III 13,975% (ISS 32,5% = 4,542%); Anexo I 9,42% (ICMS 33,5% = 3,156%)
        a = sn.apurar(1_760_000)
        self.assertEqual(a.faixa, 4)
        self.assertAlmostEqual(a.efetiva_anexo_iii, 13.975, places=3)
        self.assertAlmostEqual(a.efetiva_anexo_i, 9.4216, places=3)
        self.assertAlmostEqual(a.iss_deduzido, 4.5419, places=3)
        self.assertAlmostEqual(a.icms, 3.1562, places=3)
        self.assertAlmostEqual(a.das_transporte, 12.5893, places=3)

    def test_1a_faixa_sem_parcela_a_deduzir(self):
        a = sn.apurar(150_000)
        self.assertEqual((a.faixa, a.efetiva_anexo_i, a.efetiva_anexo_iii), (1, 4.0, 6.0))
        self.assertAlmostEqual(a.icms, 1.36)                 # 4% × 34%
        self.assertAlmostEqual(a.das_transporte, 5.35)       # 6% − 2,01% + 1,36%

    def test_limites_das_faixas(self):
        self.assertEqual([sn.apurar(v).faixa for v in (180_000, 180_000.01, 360_000, 720_000, 1_800_000, 3_600_000, 3_600_000.01)],
                         [1, 2, 2, 3, 4, 5, 6])

    def test_iss_limitado_a_5_por_cento_na_5a_faixa(self):
        a = sn.apurar(3_600_000)    # Anexo III 17,51%; 33,5% disso passaria de 5%
        self.assertEqual(a.iss_deduzido, 5.0)

    def test_sublimite_e_teto(self):
        acima = sn.apurar(4_000_000)
        self.assertFalse(acima.icms_no_das)
        self.assertEqual(acima.icms, 0)
        self.assertIsNone(sn.apurar(4_800_000.01))
        self.assertIsNone(sn.apurar(0))
        self.assertIsNone(sn.apurar(None))
