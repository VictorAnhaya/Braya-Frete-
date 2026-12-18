"""Consulta à Receita (com cache em memória), acesso por senha e a tela."""
import io
import json
import urllib.error
from unittest import mock

from app import consulta, create_app, formato
from app.motor import subcontratacao as sub
from tests.conftest import token
from tests.test_motor import CNPJ_NORMAL, CNPJ_SIMPLES, CPF, brasilapi


class _Resposta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def abrir_falso(respostas: dict):
    """Responde só pela BrasilAPI com o JSON do CNPJ no fim do endereço; 404 para o resto."""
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


# Consulta ---------------------------------------------------------------------------------------------------------

def test_consulta_guarda_em_cache_e_nao_consulta_cpf():
    abrir = abrir_falso({CNPJ_SIMPLES: brasilapi("SIMPLES LTDA", simples=True)})
    resultado, consultado_em = consulta.consultar([CNPJ_SIMPLES, CPF], abrir=abrir)
    assert resultado[CNPJ_SIMPLES].regime == sub.SIMPLES
    assert resultado[CPF].regime == sub.CPF
    assert consultado_em is not None
    assert len(abrir.chamadas) == 1
    consulta.consultar([CNPJ_SIMPLES], abrir=abrir)
    assert len(abrir.chamadas) == 1   # veio do cache
    assert consulta.CACHE.obter(CPF) is None


def test_cache_vence():
    agora = [1000.0]
    cache = consulta.Cache(validade=10, relogio=lambda: agora[0])
    cache.guardar(CNPJ_NORMAL, sub.Cadastro(CNPJ_NORMAL, sub.NORMAL))
    assert cache.obter(CNPJ_NORMAL) is not None
    agora[0] += 11
    assert cache.obter(CNPJ_NORMAL) is None


def test_cache_tem_limite():
    cache = consulta.Cache(limite=2)
    for doc in ("a", "b", "c"):
        cache.guardar(doc, sub.Cadastro(doc, sub.NORMAL))
    assert cache.obter("c") is not None
    assert len(cache._itens) == 2


def test_nao_encontrado_e_indisponivel():
    resultado, _ = consulta.consultar([CNPJ_NORMAL], abrir=abrir_falso({}))
    assert resultado[CNPJ_NORMAL].erro == consulta.NAO_ENCONTRADO

    def fora_do_ar(pedido, timeout=None):
        raise urllib.error.URLError("timeout")
    resultado, _ = consulta.consultar([CNPJ_NORMAL], abrir=fora_do_ar)
    assert resultado[CNPJ_NORMAL].erro == consulta.INDISPONIVEL
    assert consulta.CACHE.obter(CNPJ_NORMAL) is None


def test_documento_com_mascara():
    assert formato.documento("12ABC34501DE35") == "12.ABC.345/01DE-35"
    assert formato.documento(CPF) == "529.982.247-25"
    assert formato.documento("JOAO DA SILVA") == "JOAO DA SILVA"
    assert formato.numero_br("10.000,00") == 10000.0
    assert formato.numero_br("45.000") == 45000.0


# Tela -------------------------------------------------------------------------------------------------------------

def test_tela_abre(cliente):
    resposta = cliente.get("/")
    assert resposta.status_code == 200
    assert "Quem gera mais crédito" in resposta.get_data(as_text=True)
    assert "Content-Security-Policy" in resposta.headers


def test_consulta_mostra_ranking(cliente):
    respostas = {CNPJ_NORMAL: brasilapi("NORMAL TRANSPORTES SA"), CNPJ_SIMPLES: brasilapi("SIMPLES LTDA", simples=True)}
    with mock.patch("app.consulta.urllib.request.urlopen", abrir_falso(respostas)):
        resposta = cliente.post("/consultar", data={
            "csrf": token(cliente), "documentos": f"{CNPJ_SIMPLES}\n{CNPJ_NORMAL}\n{CPF}", "frete": "10.000,00",
            "origem": "PR", "destino": "PR", "regime": "real", "presumido_icms": "20",
            f"das_{CNPJ_SIMPLES}": "dentro", f"aliquota_{CNPJ_SIMPLES}": "3,5"})
    html = resposta.get_data(as_text=True)
    assert resposta.status_code == 200
    assert html.index("NORMAL TRANSPORTES SA") < html.index("SIMPLES LTDA") < html.index("Transportador autônomo")
    assert "Maior crédito" in html
    assert f'name="aliquota_{CNPJ_SIMPLES}"' in html
    assert "R$ 2.125,00" in html


def test_erros_do_formulario(cliente):
    csrf = token(cliente)
    assert "Informe o valor do frete" in cliente.post("/consultar", data={"csrf": csrf, "documentos": CPF}).get_data(as_text=True)
    resposta = cliente.post("/consultar", data={"csrf": csrf, "documentos": "123", "frete": "1000"})
    assert "Informe ao menos um CNPJ ou CPF válido" in resposta.get_data(as_text=True)


def test_post_sem_token_e_recusado(cliente):
    assert cliente.post("/consultar", data={"documentos": CPF, "frete": "1000"}).status_code == 400


def test_senha_protege_a_tela():
    app = create_app({"TESTING": True, "SECRET_KEY": "teste", "SENHA": "segredo-forte"})
    cliente = app.test_client()
    assert cliente.get("/").status_code == 302
    csrf = token(cliente)
    assert "Senha incorreta" in cliente.post("/entrar", data={"csrf": csrf, "senha": "errada"}).get_data(as_text=True)
    resposta = cliente.post("/entrar", data={"csrf": csrf, "senha": "segredo-forte"})
    assert resposta.status_code == 302
    assert cliente.get("/").status_code == 200


def test_saude(cliente):
    assert cliente.get("/saude").get_data(as_text=True) == "ok"


def test_producao_sem_senha_nao_abre():
    app = create_app({"TESTING": True, "SECRET_KEY": "teste", "SENHA": "", "EXIGE_SENHA": True})
    resposta = app.test_client().get("/")
    assert resposta.status_code == 503
    assert "BRAYA_SENHA" in resposta.get_data(as_text=True)
