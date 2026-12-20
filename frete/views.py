"""BrayaFrete: telas por empresa (parâmetros, tabela, cotação, CT-e, análise, consulta Simples, DRE e reforma).

As alterações de campo são gravadas uma a uma pelo endpoint `salvar` (fetch, com CSRF); a página então pede a própria
URL de novo e troca só os blocos calculados (ver frete/static/frete/app.js). Importações e ações são formulários comuns.
"""
from __future__ import annotations

import csv
import re
from datetime import date, timedelta
from functools import wraps

from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from django.contrib.auth.decorators import login_required

from . import consulta_cnpj, relatorio_simples, servicos
from .motor import antt, dre as motor_dre, formato, reforma as motor_reforma, rotas as motor_rotas, ufs
from .motor import subcontratacao as motor_sub
from .motor.analise import VISOES
from contas import planos, seguranca
from contas.models import Evento, perfil_de

from .models import Cte, Empresa
from .motor.parametros import RATEIOS, REGIMES, numero_br

LIMITE_ENVIO = 80 * 1024 * 1024
ABAS = [
    ("tabela", "Tabela de frete", ""),
    ("cotacao", "Cotação por UF", ""),
    ("analise", "Análise de fretes", ""),
    ("subcontratados", "Consulta Simples", ""),
    ("dre", "DRE & Equilíbrio", "Módulo"),
    ("reforma", "Reforma Tributária", "Módulo"),
]
CONFIGURACOES = [("parametros", "Parâmetros"), ("cte", "Importar CT-e & De-Para")]
NOMES_ABAS = {**{codigo: nome for codigo, nome, _ in ABAS}, **dict(CONFIGURACOES)}


LIMITE_CONSULTAS_HORA = 30   # Consulta Simples por conta, para não esgotar a consulta pública de CNPJ


def _conta(request):
    return perfil_de(request.user).conta


def _empresas(request):
    """Só as transportadoras da conta de quem está logado: uma conta nunca enxerga a outra."""
    conta = _conta(request)
    return Empresa.objects.filter(conta=conta) if conta else Empresa.objects.none()


def _empresa(request, pk):
    return get_object_or_404(_empresas(request), pk=pk)


def _liberado(request, modulo: str) -> bool:
    conta = _conta(request)
    return bool(conta and modulo in conta.modulos)


def _fora_do_plano(request, modulo: str):
    minimo = planos.plano_minimo(modulo)
    return render(request, "frete/fora_do_plano.html", {
        "modulo": planos.NOMES_MODULOS[modulo], "plano_minimo": minimo, "conta": _conta(request)}, status=403)


def exige_modulo(modulo: str):
    def decorador(view):
        @wraps(view)
        def interna(request, *args, **kwargs):
            if not _liberado(request, modulo):
                return _fora_do_plano(request, modulo)
            return view(request, *args, **kwargs)
        return interna
    return decorador


def log(request, empresa, acao: str, detalhe: str = "") -> None:
    seguranca.registrar(request, acao, f"{empresa.nome}: {detalhe}" if detalhe else empresa.nome, conta=empresa.conta)


def _contexto(request, empresa, aba: str, **extra) -> dict:
    config = servicos.configuracao(empresa)
    params = servicos.parametros(config)
    contexto = {
        "empresa": empresa,
        "empresas": _empresas(request).order_by("nome"),
        "modulos": _conta(request).modulos if _conta(request) else frozenset(),
        "modulo_da_aba": planos.MODULO_DA_ABA,
        "config": config,
        "params": params,
        "rotas": config.rotas,
        "aba": aba,
        "abas": ABAS,
        "configuracoes": CONFIGURACOES,
        "titulo_aba": NOMES_ABAS[aba],
        "primeiro_modulo": next(i for i, (_, _, selo) in enumerate(ABAS) if selo),
        "siglas": [(u.sigla, u.nome) for u in ufs.UFS.values()],
        "nome_uf": {u.sigla: u.nome for u in ufs.UFS.values()},
        "consulta_atual": request.GET.urlencode(),
    }
    contexto.update(extra)
    return contexto


def _data(texto: str) -> date | None:
    try:
        return date.fromisoformat(texto)
    except (TypeError, ValueError):
        return None


@login_required
def inicio(request):
    """Lista as empresas do usuário e cadastra uma nova. Com uma empresa só, vai direto para a tabela."""
    conta = _conta(request)
    if request.method == "POST" and conta:
        nome = request.POST.get("nome", "").strip()[:120]
        cnpj = motor_sub.limpar(request.POST.get("cnpj", ""))
        limite = conta.dados_plano.empresas
        if conta.empresas.count() >= limite:
            messages.error(request, f"O plano {conta.dados_plano.nome} permite {limite} transportadora{'s' if limite > 1 else ''}.")
        elif not nome:
            messages.error(request, "Informe o nome da empresa.")
        elif cnpj and motor_sub.tipo(cnpj) != "cnpj":
            messages.error(request, "CNPJ inválido: confira os dígitos.")
        else:
            nova = Empresa.objects.create(conta=conta, nome=nome, cnpj=cnpj)
            log(request, nova, "empresa_cadastrada")
            messages.success(request, f"{nome} cadastrada. Comece pelos parâmetros.")
            return redirect("frete:aba", pk=nova.pk, aba="parametros")
    empresas = list(_empresas(request).order_by("nome"))
    if request.method == "GET" and len(empresas) == 1 and "todas" not in request.GET:
        return redirect("frete:aba", pk=empresas[0].pk, aba="tabela")
    configuradas = set(servicos.Configuracao.objects.filter(empresa__in=empresas).values_list("empresa_id", flat=True))
    return render(request, "frete/inicio.html", {
        "empresas": empresas, "configuradas": configuradas, "conta": conta,
        "pode_cadastrar": bool(conta) and len(empresas) < conta.dados_plano.empresas})


@login_required
@require_GET
def empresa(request, pk):
    return redirect("frete:aba", pk=_empresa(request, pk).pk, aba="tabela")


@login_required
@require_GET
def aba(request, pk, aba):
    empresa_atual = _empresa(request, pk)
    paginas = {"parametros": _parametros, "tabela": _tabela, "cotacao": _cotacao, "cte": _cte,
               "analise": _analise, "subcontratados": _subcontratados, "dre": _dre, "reforma": _reforma}
    if aba not in paginas:
        return redirect("frete:aba", pk=empresa_atual.pk, aba="tabela")
    if not _liberado(request, planos.MODULO_DA_ABA[aba]):
        return _fora_do_plano(request, planos.MODULO_DA_ABA[aba])
    return paginas[aba](request, empresa_atual)


# Páginas ------------------------------------------------------------------------------------------------------------

def _parametros(request, empresa):
    contexto = _contexto(request, empresa, "parametros")
    params = contexto["params"]
    contexto.update(
        regimes=REGIMES, rateios=RATEIOS, tabelas_antt=antt.TABELAS, tipos_antt=antt.TIPOS,
        eixos_validos=antt.eixos_de(params.antt_tabela, params.antt_tipo), coeficiente=params.coeficiente_antt,
        vigencia_antt=antt.VIGENCIA, tem_dre=servicos.dre_da_empresa(empresa) is not None,
    )
    return render(request, "frete/parametros.html", contexto)


def _linhas_por_regiao(linhas):
    por_destino = {linha.rota.destino: linha for linha in linhas}
    return [(regiao, [por_destino[s] for s in siglas]) for regiao, siglas in ufs.por_regiao()]


def _tabela(request, empresa):
    contexto = _contexto(request, empresa, "tabela")
    params, rotas = contexto["params"], contexto["rotas"]
    linhas = motor_rotas.tabela(params, rotas)
    precificadas = [l for l in linhas if l.preco is not None]
    uf_simulada = ufs.valida(request.GET.get("uf", "")) or (precificadas[0].rota.destino if precificadas else params.origem)
    linha_simulada = next(l for l in linhas if l.rota.destino == uf_simulada)
    preco_proposto = motor_rotas.numero_br(request.GET.get("preco"))
    simulacao = motor_rotas.simular(params, linha_simulada, preco_proposto) if preco_proposto and preco_proposto > 0 else None
    contexto.update(
        grupos=_linhas_por_regiao(linhas), indicadores=motor_rotas.indicadores(linhas), situacoes=motor_rotas.SITUACOES,
        uf_simulada=uf_simulada, linha_simulada=linha_simulada, preco_proposto=preco_proposto, simulacao=simulacao,
        sim_abaixo_da_margem=bool(simulacao and simulacao.margem_resultado is not None
                                  and simulacao.margem_resultado * 100 < linha_simulada.rota.margem - 0.05),
        regioes=ufs.REGIOES,
    )
    return render(request, "frete/tabela.html", contexto)


def _cotacao(request, empresa):
    contexto = _contexto(request, empresa, "cotacao")
    params, rotas = contexto["params"], contexto["rotas"]
    origem = ufs.valida(request.GET.get("origem", "")) or params.origem
    destino = ufs.valida(request.GET.get("destino", "")) or ("SP" if origem != "SP" else "RJ")
    modo = request.GET.get("modo") if request.GET.get("modo") in ("destino", "origem") else "destino"
    alvo = ufs.valida(request.GET.get("alvo", "")) or (destino if modo == "destino" else origem)
    ordem = request.GET.get("ordem") if request.GET.get("ordem") in motor_rotas.ORDENS else "menor_preco"
    lista = (motor_rotas.todas_origens(params, rotas, alvo, ordem) if modo == "destino"
             else motor_rotas.todos_destinos(params, rotas, alvo, ordem))
    maior_vs_piso = max((l.vs_piso for l in lista if l.vs_piso is not None), default=None)
    contexto.update(
        origem=origem, destino=destino, cotacao=motor_rotas.preco(params, rotas, origem, destino),
        modo=modo, alvo=alvo, ordem=ordem, ordens=motor_rotas.ORDENS, lista=lista,
        teto_barra=max(maior_vs_piso or 0, 1.0),
    )
    return render(request, "frete/cotacao.html", contexto)


def _cte(request, empresa):
    contexto = _contexto(request, empresa, "cte")
    contexto.update(
        resumo=servicos.resumo_ctes(empresa), tomadores=servicos.tomadores(empresa),
        rotas_cte=servicos.rotas_ctes(empresa, contexto["params"], contexto["rotas"]),
        tipos_antt=antt.TIPOS, eixos=antt.EIXOS, limite_mb=LIMITE_ENVIO // (1024 * 1024),
    )
    return render(request, "frete/cte.html", contexto)


def _filtros_analise(request) -> dict:
    visao = request.GET.get("visao") if request.GET.get("visao") in VISOES else "uf"
    return {"de": _data(request.GET.get("de", "")), "ate": _data(request.GET.get("ate", "")),
            "ratear": request.GET.get("ratear", "1") == "1", "visao": visao}


def _analise(request, empresa):
    contexto = _contexto(request, empresa, "analise")
    filtros = _filtros_analise(request)
    resultado = servicos.analisar(empresa, contexto["params"], contexto["rotas"], filtros["de"], filtros["ate"], filtros["ratear"])
    grupos = {"uf": resultado.por_uf, "rota": resultado.por_rota, "cliente": resultado.por_cliente}
    contexto.update(
        filtros=filtros, visoes=VISOES, analise=resultado,
        grupos=grupos[filtros["visao"]]() if filtros["visao"] in grupos else None,
        lista_ctes=resultado.por_cte()[:500] if filtros["visao"] == "cte" else None,
        total_ctes_base=servicos.ctes_validos(empresa).count(),
        exportar=reverse("frete:analise_csv", args=[empresa.pk]) + "?" + request.GET.urlencode(),
    )
    return render(request, "frete/analise.html", contexto)


PRESUMIDO_ICMS_PADRAO = 20.0  # Convênio ICMS 106/96: crédito presumido de 20% do ICMS no transporte


def _limitado(texto, minimo, maximo):
    valor = numero_br(texto)
    return None if valor is None or not (minimo <= valor <= maximo) else valor


def _subcontratados(request, empresa, consulta=None):
    """Formulário vazio (GET) ou resultado da consulta (POST em `consultar_subcontratados`)."""
    contexto = _contexto(request, empresa, "subcontratados")
    params = contexto["params"]
    dados = request.POST if consulta is not None else {}
    origem = ufs.valida(dados.get("origem", "")) or params.origem
    destino = ufs.valida(dados.get("destino", "")) or ("SP" if origem != "SP" else "RJ")
    presumido = _limitado(dados.get("presumido_icms"), 0, 100)
    contexto.update(
        origem=origem, destino=destino, documentos_texto=dados.get("documentos", ""),
        frete=_limitado(dados.get("frete"), 0.01, 100_000_000),
        presumido_icms=PRESUMIDO_ICMS_PADRAO if presumido is None else presumido,
        icms_rota=motor_rotas.resolver(params, contexto["rotas"], origem, destino).icms,
        credita_pis_cofins=params.regime == "real", pis_cofins=params.pis + params.cofins,
        regime_contratante=REGIMES.get(params.regime, params.regime),
        limite=motor_sub.LIMITE_DOCUMENTOS, regimes=motor_sub.REGIMES,
        consulta=consulta,
    )
    return render(request, "frete/subcontratados.html", contexto)


def _escolhas(dados, documentos) -> dict:
    escolhas = {}
    for documento in documentos:
        escolhas[documento] = motor_sub.Escolha(
            dentro_do_das=dados.get(f"das_{documento}", "dentro") != "fora",
            rbt12=_limitado(dados.get(f"faturamento_{documento}"), 0.01, 1_000_000_000),
        )
    return escolhas


def _dre(request, empresa):
    contexto = _contexto(request, empresa, "dre")
    dre = servicos.dre_da_empresa(empresa)
    resultado = servicos.resultado_dre(dre)
    linhas = []
    if dre:
        for indice, linha in enumerate(dre.linhas):
            linhas.append({"indice": indice, "conta": linha["conta"], "classe": linha.get("classe", "ignorar"),
                           "valor": motor_dre.valor_da_linha(linha, dre.coluna)})
    params = contexto["params"]
    viagens = []
    if resultado and resultado.tem_receita:
        viagens = motor_dre.viagens_por_uf(params, motor_rotas.tabela(params, contexto["rotas"]), resultado.custo_fixo_mensal)
    contexto.update(dre=dre, resultado=resultado, linhas_dre=linhas, classes=motor_dre.CLASSES, viagens=viagens,
                    colunas=list(enumerate(dre.colunas)) if dre else [])
    return render(request, "frete/dre.html", contexto)


def _reforma(request, empresa):
    contexto = _contexto(request, empresa, "reforma")
    params = contexto["params"]
    premissas = servicos.premissas(contexto["config"])
    linhas = motor_rotas.tabela(params, contexto["rotas"])
    contexto.update(premissas=premissas, anos=motor_reforma.ANOS, linhas_reforma=motor_reforma.tabela(params, premissas, linhas))
    return render(request, "frete/reforma.html", contexto)


# Gravação campo a campo --------------------------------------------------------------------------------------------

@login_required
@require_POST
def salvar(request, pk):
    empresa_atual = _empresa(request, pk)
    dados = request.POST
    alvo, campo, valor = dados.get("alvo", ""), dados.get("campo", ""), dados.get("valor", "")
    modulo = {"reforma": "reforma", "dre": "dre", "cliente": "cte", "rota_cte": "cte"}.get(alvo, "base")
    if not _liberado(request, modulo):
        return JsonResponse({"erro": "Esta parte não está no plano da sua conta."}, status=403)
    try:
        if alvo == "parametro":
            servicos.salvar_parametro(empresa_atual, campo, valor, request.user)
        elif alvo == "rota":
            servicos.salvar_rota(empresa_atual, dados.get("origem", ""), dados.get("destino", ""), campo, valor, request.user)
        elif alvo == "reforma":
            servicos.salvar_reforma(empresa_atual, campo, valor, request.user)
        elif alvo == "cliente":
            servicos.salvar_cliente(empresa_atual, dados.get("documento", ""), campo, valor)
        elif alvo == "rota_cte":
            servicos.salvar_rota_cte(empresa_atual, dados.get("chave", ""), valor)
        elif alvo == "dre":
            servicos.salvar_dre(empresa_atual, campo, valor, dados.get("indice"))
        else:
            return JsonResponse({"erro": "Alteração desconhecida."}, status=400)
    except servicos.AlteracaoInvalida as erro:
        return JsonResponse({"erro": str(erro)}, status=400)
    return JsonResponse({"ok": True, "salvo_em": timezone.localtime().strftime("%H:%M")})


# Importação e ações --------------------------------------------------------------------------------------------------

def _volta(empresa, aba, consulta=""):
    return redirect(reverse("frete:aba", args=[empresa.pk, aba]) + (f"?{consulta}" if consulta else ""))


@login_required
@require_POST
@exige_modulo("cte")
def importar_cte(request, pk):
    empresa_atual = _empresa(request, pk)
    arquivos = request.FILES.getlist("arquivos")
    if not arquivos:
        messages.error(request, "Escolha os XML dos CT-e (ou um .zip com eles).")
        return _volta(empresa_atual, "cte")
    if sum(a.size for a in arquivos) > LIMITE_ENVIO:
        messages.error(request, "O envio passou de 80 MB. Divida os ZIP em partes menores.")
        return _volta(empresa_atual, "cte")
    limite = empresa_atual.conta.dados_plano.ctes_mes
    if limite is not None:
        inicio_mes = timezone.localdate().replace(day=1)
        no_mes = Cte.objects.filter(empresa__conta=empresa_atual.conta, importado_em__date__gte=inicio_mes).count()
        if no_mes >= limite:
            messages.error(request, f"O plano {empresa_atual.conta.dados_plano.nome} importa até {limite} CT-e por mês, "
                                    "e esse limite já foi atingido. Ele volta no dia 1º.")
            return _volta(empresa_atual, "cte")
    resultado = servicos.importar_ctes(empresa_atual, arquivos)
    log(request, empresa_atual, "cte_importados", resultado.texto())
    (messages.success if resultado.novos or not resultado.erros else messages.error)(request, resultado.texto())
    for erro in resultado.erros[:servicos.LIMITE_ERROS_LISTADOS]:
        messages.warning(request, erro)
    return _volta(empresa_atual, "cte")


@login_required
@require_POST
@exige_modulo("cte")
def limpar_cte(request, pk):
    empresa_atual = _empresa(request, pk)
    apagados = servicos.limpar_ctes(empresa_atual)
    log(request, empresa_atual, "cte_apagados", f"{apagados} registros")
    messages.success(request, "Todos os CT-e desta empresa foram retirados da base. O De-Para continua salvo.")
    return _volta(empresa_atual, "cte")


@login_required
@require_POST
@exige_modulo("dre")
def dre_anexar(request, pk):
    empresa_atual = _empresa(request, pk)
    arquivo = request.FILES.get("arquivo")
    texto = request.POST.get("texto", "").strip()
    try:
        if arquivo:
            planilha, nome = motor_dre.ler_arquivo(arquivo.name, arquivo.read()), arquivo.name
        elif texto:
            planilha, nome = motor_dre.ler_texto(texto[:400_000]), "Texto colado"
            if not planilha.linhas:
                raise motor_dre.DreIlegivel("Nenhuma linha com conta e valor (ex.: \"Receita bruta 4.858.200,58\").")
        else:
            raise motor_dre.DreIlegivel("Escolha o arquivo da DRE ou cole o texto.")
    except motor_dre.DreIlegivel as erro:
        messages.error(request, str(erro))
        return _volta(empresa_atual, "dre")
    servicos.anexar_dre(empresa_atual, planilha, nome)
    log(request, empresa_atual, "dre_anexada", f"{nome} · {len(planilha.linhas)} linhas")
    messages.success(request, f"DRE lida: {len(planilha.linhas)} linhas classificadas automaticamente. Revise a classificação.")
    return _volta(empresa_atual, "dre")


@login_required
@require_POST
@exige_modulo("dre")
def dre_acao(request, pk, acao):
    empresa_atual = _empresa(request, pk)
    if acao == "classificar":
        dre = servicos.dre_da_empresa(empresa_atual)
        if dre:
            servicos.reclassificar(dre)
            messages.success(request, "Classificação automática refeita em todas as linhas.")
    elif acao == "aplicar":
        params = servicos.aplicar_dre(empresa_atual, request.user)
        if params is None:
            messages.error(request, "Classifique ao menos uma linha como receita bruta antes de aplicar.")
        else:
            if params.por_indice:
                detalhe = f"índice de custo fixo {formato.porcento(params.indice_custo_fixo / 100)} sobre o preço"
            else:
                detalhe = f"custo fixo {formato.reais(params.custo_fixo_mensal)}/mês em {formato.numero(params.km_mes)} km"
                if servicos.dre_da_empresa(empresa_atual).usar_variavel:
                    detalhe += f" e custo variável {formato.reais(params.custo_variavel_km, 2)}/km"
            log(request, empresa_atual, "dre_aplicada", detalhe)
            messages.success(request, f"Aplicado na tabela de frete: {detalhe}.")
    elif acao == "limpar":
        servicos.apagar_dre(empresa_atual)
        messages.success(request, "DRE retirada. Os parâmetros da tabela continuam como estão.")
    return _volta(empresa_atual, "dre")


@login_required
@require_POST
@exige_modulo("consulta")
def consultar_subcontratados(request, pk):
    empresa_atual = _empresa(request, pk)
    uma_hora = timezone.now() - timedelta(hours=1)
    if Evento.objects.filter(conta=empresa_atual.conta, acao="consulta_simples", quando__gte=uma_hora).count() >= LIMITE_CONSULTAS_HORA:
        messages.error(request, f"Limite de {LIMITE_CONSULTAS_HORA} consultas por hora atingido. Tente de novo mais tarde.")
        return _subcontratados(request, empresa_atual, consulta={})
    leitura = motor_sub.ler_documentos(request.POST.get("documentos", ""))
    if leitura.invalidos:
        messages.warning(request, "Documentos inválidos (CNPJ ou CPF com dígito errado), fora da consulta: "
                         + ", ".join(leitura.invalidos[:10]) + ("…" if len(leitura.invalidos) > 10 else ""))
    if leitura.excedentes:
        messages.warning(request, f"A consulta vai até {motor_sub.LIMITE_DOCUMENTOS} documentos: "
                         f"{leitura.excedentes} ficaram de fora.")
    if not leitura.documentos:
        messages.error(request, "Informe ao menos um CNPJ ou CPF válido.")
        return _subcontratados(request, empresa_atual, consulta={})
    frete = _limitado(request.POST.get("frete"), 0.01, 100_000_000)
    if frete is None:
        messages.error(request, "Informe o valor do frete a comparar (ex.: 10.000,00).")
        return _subcontratados(request, empresa_atual, consulta={})

    config = servicos.configuracao(empresa_atual)
    params = servicos.parametros(config)
    origem = ufs.valida(request.POST.get("origem", "")) or params.origem
    destino = ufs.valida(request.POST.get("destino", "")) or ("SP" if origem != "SP" else "RJ")
    presumido = _limitado(request.POST.get("presumido_icms"), 0, 100)
    opcoes = motor_sub.Opcoes(
        frete=frete,
        icms_rota=motor_rotas.resolver(params, config.rotas, origem, destino).icms,
        presumido_icms=PRESUMIDO_ICMS_PADRAO if presumido is None else presumido,
        pis_cofins=(params.pis + params.cofins) if params.regime == "real" else 0.0,
    )
    cadastros = consulta_cnpj.consultar(leitura.documentos)
    creditos = motor_sub.comparar(list(cadastros.values()), opcoes, _escolhas(request.POST, leitura.documentos))
    consultado_em = consulta_cnpj.ultima_consulta(leitura.documentos)
    if request.POST.get("formato") == "xlsx":
        log(request, empresa_atual, "relatorio_simples", f"{len(leitura.documentos)} documentos · {origem} → {destino}")
        return relatorio_simples.resposta(
            empresa_atual, creditos, opcoes, origem=origem, destino=destino, consultado_em=consultado_em,
            regime_contratante=REGIMES.get(params.regime, params.regime))
    log(request, empresa_atual, "consulta_simples",
        f"{len(leitura.documentos)} documentos · {origem} → {destino}")
    resumo = motor_sub.consolidar(creditos)
    return _subcontratados(request, empresa_atual, consulta={
        "creditos": creditos,
        "resumo": resumo,
        "melhor": resumo["maior"],
        "comparaveis": resumo["comparaveis"],
        "consultado_em": consultado_em,
        "documentos": leitura.documentos,
    })


# Exportação --------------------------------------------------------------------------------------------------------

def _celula_segura(valor):
    """Texto vindo do XML (nome do tomador, município) nunca vira fórmula no Excel: "=…" ganha um apóstrofo."""
    if isinstance(valor, str) and valor and (valor[0] in "=+@\t\r" or (valor[0] == "-" and not re.fullmatch(r"-[\d.,]+", valor))):
        return "'" + valor
    return valor


def _csv(nome: str, cabecalho: list[str], linhas) -> HttpResponse:
    resposta = HttpResponse(content_type="text/csv; charset=utf-8")
    resposta["Content-Disposition"] = f'attachment; filename="{nome}"'
    resposta.write("﻿")
    escritor = csv.writer(resposta, delimiter=";")
    escritor.writerow(cabecalho)
    for linha in linhas:
        escritor.writerow([_celula_segura(valor) for valor in linha])
    return resposta


def _br(valor, casas=2):
    return "" if valor is None else f"{float(valor):.{casas}f}".replace(".", ",")


@login_required
@require_GET
def tabela_csv(request, pk):
    empresa_atual = _empresa(request, pk)
    config = servicos.configuracao(empresa_atual)
    params = servicos.parametros(config)
    linhas = motor_rotas.tabela(params, config.rotas)
    return _csv(
        f"tabela-frete-{params.origem}.csv",
        ["Origem", "UF destino", "Distância km", "Pedágio R$", "Adicionais R$", "ICMS %", "Margem %", "Prazo dias",
         "Km cobrados", "Custo R$", "Tributos %", "Preço viagem R$", "R$/ton", "R$/km", "Piso ANTT R$", "Preço líquido R$",
         "Vs. piso %", "Situação"],
        ([params.origem, l.rota.destino, _br(l.rota.distancia, 0), _br(l.rota.pedagio), _br(l.rota.adicionais), _br(l.rota.icms),
          _br(l.rota.margem), l.rota.prazo or "", _br(l.km_cobrados, 0), _br(l.custo), _br(l.tributos and l.tributos * 100),
          _br(l.preco), _br(l.por_tonelada), _br(l.por_km), _br(l.piso), _br(l.liquido), _br(l.vs_piso and l.vs_piso * 100, 1),
          motor_rotas.SITUACOES[l.situacao]] for l in linhas),
    )


@login_required
@require_GET
@exige_modulo("cte")
def analise_csv(request, pk):
    empresa_atual = _empresa(request, pk)
    config = servicos.configuracao(empresa_atual)
    filtros = _filtros_analise(request)
    resultado = servicos.analisar(empresa_atual, servicos.parametros(config), config.rotas, filtros["de"], filtros["ate"], filtros["ratear"])
    return _csv(
        "analise-fretes.csv",
        ["Data", "CT-e", "Série", "Tipo", "Cliente", "Documento do tomador", "Rota", "UF destino", "Valor R$", "ICMS R$",
         "Peso kg", "Km", "Origem do km", "Custo estimado R$", "Tributos R$", "Resultado R$", "Margem %", "Piso ANTT R$",
         "Abaixo do piso"],
        ([c.cte.emissao.strftime("%d/%m/%Y"), c.cte.numero, c.cte.serie, "Complemento" if c.complemento else "Normal",
          c.cliente, c.cte.tomador_doc, c.rota, c.cte.uf_fim, _br(c.valor), _br(c.icms), _br(c.peso_kg, 0), _br(c.km, 0),
          c.km_fonte, _br(c.custo), _br(c.tributos), _br(c.resultado), _br(c.margem and c.margem * 100),
          _br(c.piso), ("Sim" if c.abaixo_do_piso else "Não") if c.comparado_ao_piso else ""]
         for c in resultado.por_cte()),
    )
