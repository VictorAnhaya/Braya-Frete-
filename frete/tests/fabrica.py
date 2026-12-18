"""XML de CT-e e de evento de cancelamento para os testes (leiaute 4.00, com os grupos que a leitura usa)."""
from __future__ import annotations

from datetime import date

NS = "http://www.portalfiscal.inf.br/cte"


def chave(numero: int, cnpj: str = "11222333000181", uf: str = "41", serie: int = 1) -> str:
    base = f"{uf}2505{cnpj}57{serie:03d}{numero:09d}1{numero:08d}"
    return (base + "0")[:44]


def cte_xml(numero: int, *, emissao: date = date(2025, 5, 20), cnpj_emitente: str = "11222333000181",
            emitente: str = "TRANSPORTES TESTE LTDA", tomador_cnpj: str = "99000000000101", tomador: str = "CLIENTE 01 LTDA",
            mun_ini: str = "CURITIBA", uf_ini: str = "PR", mun_fim: str = "SAO PAULO", uf_fim: str = "SP",
            valor: str = "8000.00", icms: str = "960.00", pedagio: str | None = "40.00", peso_kg: str = "26000.0000",
            valor_carga: str = "150000.00", tipo: str = "0", tomador_papel: str = "0", amb: str = "1",
            toma4: bool = False) -> bytes:
    chave_cte = chave(numero, cnpj_emitente)
    tomador_grupo = (f"<toma4><toma>4</toma><CNPJ>{tomador_cnpj}</CNPJ><xNome>{tomador}</xNome></toma4>" if toma4
                     else f"<toma3><toma>{tomador_papel}</toma></toma3>")
    componente = f"<Comp><xNome>PEDAGIO</xNome><vComp>{pedagio}</vComp></Comp>" if pedagio else ""
    corpo = "<infCteComp><chCTe>" + chave(numero - 1, cnpj_emitente) + "</chCTe></infCteComp>" if tipo == "1" else (
        f"<infCTeNorm><infCarga><vCarga>{valor_carga}</vCarga><proPred>DIVERSOS</proPred>"
        f"<infQ><cUnid>01</cUnid><tpMed>PESO BRUTO</tpMed><qCarga>{peso_kg}</qCarga></infQ>"
        f"<infQ><cUnid>03</cUnid><tpMed>VOLUMES</tpMed><qCarga>12.0000</qCarga></infQ></infCarga></infCTeNorm>")
    partes = {"rem": tomador if tomador_papel == "0" else "REMETENTE QUALQUER", "dest": tomador if tomador_papel == "3" else "DESTINATARIO QUALQUER"}
    docs = {"rem": tomador_cnpj if tomador_papel == "0" else "55444333000122", "dest": tomador_cnpj if tomador_papel == "3" else "66555444000133"}
    xml = (
        f'<?xml version="1.0" encoding="UTF-8"?><cteProc xmlns="{NS}" versao="4.00"><CTe xmlns="{NS}">'
        f'<infCte Id="CTe{chave_cte}" versao="4.00"><ide><cUF>41</cUF><CFOP>6352</CFOP><natOp>PRESTACAO DE SERVICO</natOp>'
        f"<mod>57</mod><serie>1</serie><nCT>{numero}</nCT><dhEmi>{emissao.isoformat()}T10:00:00-03:00</dhEmi>"
        f"<tpAmb>{amb}</tpAmb><tpCTe>{tipo}</tpCTe><modal>01</modal><tpServ>0</tpServ>"
        f"<xMunIni>{mun_ini}</xMunIni><UFIni>{uf_ini}</UFIni><xMunFim>{mun_fim}</xMunFim><UFFim>{uf_fim}</UFFim>"
        f"{tomador_grupo}</ide>"
        f"<emit><CNPJ>{cnpj_emitente}</CNPJ><xNome>{emitente}</xNome></emit>"
        f"<rem><CNPJ>{docs['rem']}</CNPJ><xNome>{partes['rem']}</xNome></rem>"
        f"<dest><CNPJ>{docs['dest']}</CNPJ><xNome>{partes['dest']}</xNome></dest>"
        f"<vPrest><vTPrest>{valor}</vTPrest><vRec>{valor}</vRec>{componente}</vPrest>"
        f"<imp><ICMS><ICMS00><CST>00</CST><vBC>{valor}</vBC><pICMS>12.00</pICMS><vICMS>{icms}</vICMS></ICMS00></ICMS></imp>"
        f"{corpo}</infCte></CTe><protCTe versao=\"4.00\"><infProt><chCTe>{chave_cte}</chCTe><cStat>100</cStat></infProt></protCTe></cteProc>"
    )
    return xml.encode()


def cancelamento_xml(numero: int, cnpj_emitente: str = "11222333000181", homologado: bool = True) -> bytes:
    chave_cte = chave(numero, cnpj_emitente)
    status = "135" if homologado else "573"
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><procEventoCTe xmlns="{NS}" versao="4.00"><eventoCTe versao="4.00">'
        f"<infEvento><chCTe>{chave_cte}</chCTe><tpEvento>110111</tpEvento></infEvento></eventoCTe>"
        f"<retEventoCTe versao=\"4.00\"><infEvento><cStat>{status}</cStat><chCTe>{chave_cte}</chCTe></infEvento></retEventoCTe></procEventoCTe>"
    ).encode()


def cliente(nome: str = "Cliente Teste", *, plano: str = "completo", situacao: str = "ativa", dias: int = 30,
            usuario: str | None = "operador", senha: str = "SenhaMuitoForte987!", papel: str = "dono"):
    """Conta de cliente com um usuário dono (sem troca de senha pendente). Devolve (conta, usuario)."""
    from django.contrib.auth import get_user_model

    from contas.models import Conta, Perfil, hoje_mais

    conta = Conta.objects.create(nome=nome, plano=plano, situacao=situacao, valido_ate=hoje_mais(dias))
    pessoa = None
    if usuario:
        pessoa = get_user_model().objects.create_user(usuario, password=senha)
        Perfil.objects.create(usuario=pessoa, conta=conta, papel=papel)
    return conta, pessoa
