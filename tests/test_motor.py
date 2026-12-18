"""Leitura dos documentos, regime de cada transportador e cálculo do crédito."""
from app.motor import subcontratacao as sub
from app.motor import ufs

CNPJ_NORMAL = "33000167000101"
CNPJ_SIMPLES = "11444777000161"
CNPJ_MEI = "11222333000181"
CNPJ_ALFA = "12ABC34501DE35"   # exemplo oficial de CNPJ alfanumérico
CPF = "52998224725"
OPCOES = sub.Opcoes(frete=10_000, icms_rota=12.0, presumido_icms=20.0, pis_cofins=9.25)


def brasilapi(nome, simples=False, mei=False, situacao="ATIVA", regimes=None):
    return {"razao_social": nome, "opcao_pelo_simples": simples, "opcao_pelo_mei": mei,
            "descricao_situacao_cadastral": situacao, "uf": "PR", "regime_tributario": regimes or [],
            "qsa": [{"nome_socio": "NÃO DEVE SER GUARDADO"}]}


def _cnpj(n: int) -> str:
    base = f"{n:08d}0001"
    for tamanho in (12, 13):
        pesos = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)[13 - tamanho:]
        resto = sum(int(d) * p for d, p in zip(base, pesos)) % 11
        base += str(0 if resto < 2 else 11 - resto)
    return base


# Documentos -------------------------------------------------------------------------------------------------------

def test_aceita_mascara_separadores_e_cnpj_alfanumerico():
    leitura = sub.ler_documentos("33.000.167/0001-01, 529.982.247-25\n12.abc.345/01de-35;33000167000101")
    assert leitura.documentos == [CNPJ_NORMAL, CPF, CNPJ_ALFA]
    assert leitura.invalidos == []


def test_digito_errado_fica_de_fora():
    leitura = sub.ler_documentos("33000167000102 11111111111 529.982.247-25")
    assert leitura.documentos == [CPF]
    assert leitura.invalidos == ["33000167000102", "11111111111"]


def test_limite_de_15():
    leitura = sub.ler_documentos("\n".join(_cnpj(n) for n in range(1, 18)))
    assert len(leitura.documentos) == 15
    assert leitura.excedentes == 2


# Regime -----------------------------------------------------------------------------------------------------------

def test_regime_pela_brasilapi():
    assert sub.cadastro_brasilapi(CNPJ_MEI, brasilapi("A", simples=True, mei=True)).regime == sub.MEI
    assert sub.cadastro_brasilapi(CNPJ_SIMPLES, brasilapi("B", simples=True)).regime == sub.SIMPLES
    normal = sub.cadastro_brasilapi(CNPJ_NORMAL, brasilapi("C", regimes=[
        {"ano": 2024, "forma_de_tributacao": "LUCRO REAL"}, {"ano": 2025, "forma_de_tributacao": "LUCRO PRESUMIDO"}]))
    assert normal.regime == sub.NORMAL
    assert normal.tributacao == "Lucro Presumido · 2025"
    assert "qsa" not in normal.como_dict()


def test_regime_pela_cnpjws():
    dados = {"razao_social": "D", "simples": {"simples": "Sim", "mei": "Não"},
             "estabelecimento": {"situacao_cadastral": "Ativa", "estado": {"sigla": "SC"}}}
    cadastro = sub.cadastro_cnpjws(CNPJ_SIMPLES, dados)
    assert (cadastro.regime, cadastro.situacao, cadastro.uf) == (sub.SIMPLES, "ATIVA", "SC")
    assert sub.cadastro_cnpjws(CNPJ_NORMAL, {"razao_social": "E", "simples": None}).regime == sub.NORMAL


# Crédito ----------------------------------------------------------------------------------------------------------

def test_regime_normal_credito_cheio():
    c = sub.calcular(sub.Cadastro(CNPJ_NORMAL, sub.NORMAL, situacao="ATIVA"), OPCOES)
    assert (c.icms, c.pis_cofins, c.total) == (1200.0, 925.0, 2125.0)


def test_cpf_e_mei_presumido():
    for cadastro in (sub.pessoa_fisica(CPF), sub.Cadastro(CNPJ_MEI, sub.MEI, situacao="ATIVA")):
        c = sub.calcular(cadastro, OPCOES)
        assert c.icms == 240.0          # 20% de 12% sobre 10.000
        assert c.pis_cofins == 693.75   # 75% de 9,25%


def test_simples_dentro_e_fora_do_das():
    simples = sub.Cadastro(CNPJ_SIMPLES, sub.SIMPLES, situacao="ATIVA")
    dentro = sub.calcular(simples, OPCOES, sub.Escolha(True, 3.5))
    assert (dentro.icms, dentro.pis_cofins) == (350.0, 693.75)
    assert sub.calcular(simples, OPCOES, sub.Escolha(False)).icms == 1200.0
    sem_aliquota = sub.calcular(simples, OPCOES, sub.Escolha(True, None))
    assert sem_aliquota.total is None
    assert "alíquota" in sem_aliquota.pendencia


def test_contratante_fora_do_lucro_real_nao_credita_pis_cofins():
    opcoes = sub.Opcoes(frete=10_000, icms_rota=12.0, presumido_icms=20.0, pis_cofins=0)
    assert sub.calcular(sub.Cadastro(CNPJ_NORMAL, sub.NORMAL, situacao="ATIVA"), opcoes).pis_cofins == 0


def test_ranking():
    cadastros = [sub.pessoa_fisica(CPF), sub.Cadastro(CNPJ_NORMAL, sub.NORMAL, situacao="ATIVA"),
                 sub.Cadastro(CNPJ_SIMPLES, sub.SIMPLES, situacao="ATIVA"),
                 sub.Cadastro(CNPJ_ALFA, sub.NORMAL, situacao="BAIXADA"), sub.com_erro(CNPJ_MEI, "Fora do ar")]
    creditos = sub.comparar(cadastros, OPCOES, {CNPJ_SIMPLES: sub.Escolha(True, 3.5)})
    assert [c.cadastro.documento for c in creditos[:3]] == [CNPJ_NORMAL, CNPJ_SIMPLES, CPF]
    assert creditos[0].maior
    assert creditos[1].diferenca == 2125.0 - 1043.75
    assert [c.posicao for c in creditos[3:]] == [None, None]
    assert "BAIXADA" in creditos[3].pendencia


def test_icms_da_rota():
    assert ufs.icms_padrao("PR", "BA") == 7.0
    assert ufs.icms_padrao("BA", "PR") == 12.0
    assert ufs.icms_padrao("PR", "SP") == 12.0
    assert ufs.icms_padrao("PR", "PR", 19.5) == 19.5
