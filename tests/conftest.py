import pytest

from app import consulta, create_app


@pytest.fixture(autouse=True)
def cache_limpo():
    consulta.CACHE.limpar()
    yield
    consulta.CACHE.limpar()


@pytest.fixture
def app():
    return create_app({"TESTING": True, "SECRET_KEY": "teste", "SENHA": ""})


@pytest.fixture
def cliente(app):
    return app.test_client()


def token(cliente) -> str:
    cliente.get("/entrar", follow_redirects=True)
    with cliente.session_transaction() as sessao:
        return sessao["csrf"]
