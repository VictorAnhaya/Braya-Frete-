"""Painel administrativo do BrayaFrete: clientes (contas), planos, validade, usuários e segurança.

Só a equipe (staff) entra, e o middleware de acesso já exige a verificação em duas etapas nesta sessão.
Toda ação fica no registro de auditoria.
"""
from __future__ import annotations

from datetime import timedelta
from functools import wraps

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from contas import planos, seguranca
from contas.models import Conta, Evento, Perfil, TentativaLogin
from frete.models import Cte

from .forms import ContaForm, NovaContaForm, UsuarioForm

Usuario = get_user_model()


def equipe(view):
    @login_required
    @wraps(view)
    def interna(request, *args, **kwargs):
        if not request.user.is_staff:
            raise Http404
        return view(request, *args, **kwargs)
    return interna


def _receita(contas) -> float:
    return sum(planos.plano(c.plano).preco for c in contas)


@equipe
def inicio(request):
    hoje = timezone.localdate()
    contas = list(Conta.objects.all())
    liberadas = [c for c in contas if c.acesso_liberado]
    ativas = [c for c in liberadas if c.situacao == Conta.ATIVA]
    vencendo = sorted((c for c in liberadas if c.valido_ate <= hoje + timedelta(days=7)), key=lambda c: c.valido_ate)
    dia = timezone.now() - timedelta(hours=24)
    por_plano = [(p, sum(1 for c in ativas if c.plano == p.codigo)) for p in planos.PLANOS.values()]
    return render(request, "painel/inicio.html", {
        "aba": "inicio",
        "ativas": len(ativas), "em_teste": sum(1 for c in liberadas if c.situacao == Conta.TESTE),
        "bloqueadas": len(contas) - len(liberadas), "receita": _receita(ativas), "por_plano": por_plano,
        "vencendo": vencendo, "falhas_24h": TentativaLogin.objects.filter(quando__gte=dia, sucesso=False).count(),
        "alertas": Evento.objects.filter(nivel=Evento.ALERTA).select_related("conta")[:8],
        "usuarios": Usuario.objects.filter(is_staff=False, is_active=True).count(),
    })


@equipe
def contas(request):
    busca, situacao = request.GET.get("q", "").strip(), request.GET.get("situacao", "")
    lista = Conta.objects.annotate(n_usuarios=Count("perfis", distinct=True), n_empresas=Count("empresas", distinct=True))
    if busca:
        lista = lista.filter(Q(nome__icontains=busca) | Q(documento__icontains=busca.replace(".", "").replace("/", "").replace("-", "")))
    if situacao in dict(Conta.SITUACOES):
        lista = lista.filter(situacao=situacao)
    return render(request, "painel/contas.html", {"aba": "contas", "contas": lista, "busca": busca, "situacao": situacao,
                                                  "situacoes": Conta.SITUACOES})


def _credencial(request, conta, usuario, senha, titulo):
    """Mostra a senha temporária uma única vez (a página não é guardada em cache nem em mensagem)."""
    return render(request, "painel/credencial.html", {"aba": "contas", "conta": conta, "novo": usuario,
                                                      "senha": senha, "titulo": titulo})


def _criar_usuario(conta, nome, usuario, email, papel):
    senha = seguranca.senha_temporaria()
    primeiro, _, resto = nome.strip().partition(" ")
    novo = Usuario.objects.create_user(username=usuario, email=email or "", password=senha,
                                       first_name=primeiro[:150], last_name=resto[:150])
    Perfil.objects.create(usuario=novo, conta=conta, papel=papel, trocar_senha=True)
    return novo, senha


@equipe
def conta_nova(request):
    inicial = {"plano": planos.PLANO_PADRAO, "situacao": Conta.TESTE,
               "valido_ate": timezone.localdate() + timedelta(days=planos.DIAS_DE_TESTE)}
    formulario = NovaContaForm(request.POST or None, initial=inicial)
    if request.method == "POST" and formulario.is_valid():
        with transaction.atomic():
            conta = formulario.save()
            dados = formulario.cleaned_data
            novo, senha = _criar_usuario(conta, dados["dono_nome"], dados["dono_usuario"], dados["dono_email"], Perfil.DONO)
        seguranca.registrar(request, "painel_conta_criada", f"{conta.nome} · plano {conta.plano} · dono {novo.username}", conta=conta)
        return _credencial(request, conta, novo, senha, "Conta criada")
    return render(request, "painel/conta_nova.html", {"aba": "contas", "form": formulario, "planos": planos.PLANOS.values()})


@equipe
def conta(request, pk):
    conta_atual = get_object_or_404(Conta, pk=pk)
    formulario = ContaForm(request.POST or None, instance=conta_atual)
    if request.method == "POST" and formulario.is_valid():
        mudou = ", ".join(formulario.changed_data)
        formulario.save()
        seguranca.registrar(request, "painel_conta_alterada", f"{conta_atual.nome}: {mudou or 'sem mudança'}", conta=conta_atual)
        messages.success(request, "Conta salva.")
        return redirect("painel:conta", pk=pk)
    perfis = Perfil.objects.filter(conta=conta_atual).select_related("usuario").order_by("-papel", "usuario__username")
    inicio_mes = timezone.localdate().replace(day=1)
    empresas = conta_atual.empresas.annotate(n_ctes=Count("ctes")).order_by("nome")
    return render(request, "painel/conta.html", {
        "aba": "contas", "conta": conta_atual, "form": formulario, "perfis": perfis, "empresas": empresas,
        "ctes_mes": Cte.objects.filter(empresa__conta=conta_atual, importado_em__date__gte=inicio_mes).count(),
        "eventos": conta_atual.eventos.all()[:12], "usuario_form": UsuarioForm(),
        "pode_criar_usuario": perfis.filter(usuario__is_active=True).count() < conta_atual.dados_plano.usuarios,
    })


@equipe
@require_POST
def conta_acao(request, pk, acao):
    conta_atual = get_object_or_404(Conta, pk=pk)
    hoje = timezone.localdate()
    if acao == "estender":
        base = max(conta_atual.valido_ate, hoje)
        conta_atual.valido_ate = base + timedelta(days=30)
        if conta_atual.situacao in (Conta.SUSPENSA, Conta.CANCELADA):
            conta_atual.situacao = Conta.ATIVA
        mensagem = f"Validade estendida até {conta_atual.valido_ate:%d/%m/%Y}."
    elif acao == "ativar":
        conta_atual.situacao = Conta.ATIVA
        if conta_atual.valido_ate < hoje:
            conta_atual.valido_ate = hoje + timedelta(days=30)
        mensagem = "Conta ativada."
    elif acao == "suspender":
        conta_atual.situacao = Conta.SUSPENSA
        mensagem = "Conta suspensa: os usuários dela não entram até ser reativada."
    else:
        raise Http404
    conta_atual.save()
    seguranca.registrar(request, f"painel_conta_{acao}", f"{conta_atual.nome} · até {conta_atual.valido_ate:%d/%m/%Y}",
                        conta=conta_atual, nivel=Evento.ALERTA if acao == "suspender" else Evento.INFO)
    messages.success(request, mensagem)
    return redirect("painel:conta", pk=pk)


@equipe
@require_POST
def usuario_novo(request, pk):
    conta_atual = get_object_or_404(Conta, pk=pk)
    ativos = Perfil.objects.filter(conta=conta_atual, usuario__is_active=True).count()
    if ativos >= conta_atual.dados_plano.usuarios:
        messages.error(request, f"O plano {conta_atual.dados_plano.nome} permite {conta_atual.dados_plano.usuarios} usuários.")
        return redirect("painel:conta", pk=pk)
    formulario = UsuarioForm(request.POST)
    if not formulario.is_valid():
        for erros in formulario.errors.values():
            for erro in erros:
                messages.error(request, erro)
        return redirect("painel:conta", pk=pk)
    dados = formulario.cleaned_data
    novo, senha = _criar_usuario(conta_atual, dados["nome"], dados["usuario"], dados["email"], Perfil.USUARIO)
    seguranca.registrar(request, "painel_usuario_criado", f"{novo.username} em {conta_atual.nome}", conta=conta_atual)
    return _credencial(request, conta_atual, novo, senha, "Usuário criado")


@equipe
@require_POST
def usuario_acao(request, pk, acao):
    alvo = get_object_or_404(Usuario, pk=pk, is_staff=False)
    perfil = alvo.perfil
    conta_atual = perfil.conta
    if acao == "senha":
        senha = seguranca.senha_temporaria()
        alvo.set_password(senha)        # derruba as sessões abertas do usuário
        alvo.save()
        perfil.trocar_senha = True
        perfil.save(update_fields=["trocar_senha"])
        seguranca.registrar(request, "painel_senha_redefinida", alvo.username, conta=conta_atual, nivel=Evento.ALERTA)
        return _credencial(request, conta_atual, alvo, senha, "Senha redefinida")
    if acao == "zerar_2fa":
        perfil.totp_segredo, perfil.totp_ativo, perfil.codigos_recuperacao = "", False, []
        perfil.save()
        mensagem = f"Verificação em duas etapas de {alvo.username} desligada. Ele pode configurar de novo em Minha conta."
    elif acao == "bloquear":
        alvo.is_active = False
        alvo.save(update_fields=["is_active"])
        mensagem = f"{alvo.username} bloqueado."
    elif acao == "desbloquear":
        ativos = Perfil.objects.filter(conta=conta_atual, usuario__is_active=True).count()
        if conta_atual and ativos >= conta_atual.dados_plano.usuarios:
            messages.error(request, "O plano desta conta já está no limite de usuários ativos.")
            return redirect("painel:conta", pk=conta_atual.pk)
        alvo.is_active = True
        alvo.save(update_fields=["is_active"])
        mensagem = f"{alvo.username} desbloqueado."
    else:
        raise Http404
    seguranca.registrar(request, f"painel_usuario_{acao}", alvo.username, conta=conta_atual, nivel=Evento.ALERTA)
    messages.success(request, mensagem)
    return redirect("painel:conta", pk=conta_atual.pk) if conta_atual else redirect("painel:contas")


@equipe
def seguranca_view(request):
    nivel, busca = request.GET.get("nivel", ""), request.GET.get("q", "").strip()
    eventos = Evento.objects.select_related("conta")
    if nivel in (Evento.INFO, Evento.ALERTA):
        eventos = eventos.filter(nivel=nivel)
    if busca:
        eventos = eventos.filter(Q(usuario_nome__icontains=busca) | Q(acao__icontains=busca) | Q(ip__icontains=busca)
                                 | Q(conta__nome__icontains=busca) | Q(detalhe__icontains=busca))
    pagina = Paginator(eventos, 50).get_page(request.GET.get("pagina"))
    dia = timezone.now() - timedelta(hours=24)
    falhas = (TentativaLogin.objects.filter(quando__gte=dia, sucesso=False).values("usuario_nome", "ip")
              .annotate(n=Count("id")).order_by("-n")[:15])
    return render(request, "painel/seguranca.html", {"aba": "seguranca", "pagina": pagina, "nivel": nivel,
                                                     "busca": busca, "falhas": falhas})
