"""Leitura segura dos arquivos enviados: XML soltos ou dentro de ZIP, e planilhas .xlsx.

Um .zip ou .xlsx é um arquivo compactado: poucos MB podem se expandir em GB e derrubar o servidor. Os limites são
conferidos antes de abrir qualquer coisa.
"""
from __future__ import annotations

import io
import zipfile

MAX_ENTRADAS_ZIP = 20_000
MAX_EXPANDIDO_ZIP = 600 * 1024 * 1024
MAX_XML = 5 * 1024 * 1024
MAX_EXPANDIDO_XLSX = 250 * 1024 * 1024
MAX_ENTRADAS_XLSX = 5000


class XmlNaoReconhecido(ValueError):
    pass


def _abrir_zip(dados: bytes) -> zipfile.ZipFile:
    try:
        pacote = zipfile.ZipFile(io.BytesIO(dados))
    except zipfile.BadZipFile:
        raise XmlNaoReconhecido("ZIP corrompido")
    entradas = pacote.infolist()
    if len(entradas) > MAX_ENTRADAS_ZIP or sum(i.file_size for i in entradas) > MAX_EXPANDIDO_ZIP:
        raise XmlNaoReconhecido("ZIP acima do limite (20.000 arquivos ou 600 MB descompactados). Divida em partes.")
    if any(i.file_size > MAX_XML * 4 or (i.compress_size and i.file_size / i.compress_size > 300) for i in entradas):
        raise XmlNaoReconhecido("ZIP com arquivo fora dos limites de segurança")
    return pacote


def arquivos_xml(nome: str, dados: bytes):
    """Percorre um envio (XML solto ou ZIP com XML em qualquer pasta) e entrega (nome, bytes) de cada XML.

    Um XML fora do limite vem como (nome, XmlNaoReconhecido) para virar erro só daquele arquivo.
    """
    if nome.lower().endswith(".zip"):
        pacote = _abrir_zip(dados)
        for info in pacote.infolist():
            base = info.filename.rsplit("/", 1)[-1]
            if info.is_dir() or base.startswith((".", "~$")) or "__MACOSX/" in info.filename:
                continue
            if base.lower().endswith(".xml"):
                if info.file_size > MAX_XML:
                    yield info.filename, XmlNaoReconhecido("XML maior que 5 MB")
                else:
                    yield info.filename, pacote.read(info)
            elif base.lower().endswith(".zip"):
                yield from arquivos_xml(info.filename, pacote.read(info))
    elif nome.lower().endswith(".xml"):
        yield nome, dados
    else:
        raise XmlNaoReconhecido("Envie arquivos .xml ou .zip")


def conferir_xlsx(conteudo: bytes) -> None:
    """Recusa .xlsx que se expandiria além do que o servidor aguenta. Arquivo que não é ZIP segue para a leitura."""
    if not conteudo.startswith(b"PK"):
        return
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as pacote:
            entradas = pacote.infolist()
    except zipfile.BadZipFile:
        return
    if len(entradas) > MAX_ENTRADAS_XLSX or sum(e.file_size for e in entradas) > MAX_EXPANDIDO_XLSX:
        raise ValueError("A planilha é grande demais depois de descompactada (limite de 250 MB).")
