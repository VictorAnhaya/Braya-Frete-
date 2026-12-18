"""BrayaFrete: empresas e, por empresa, parâmetros e rotas (JSON), CT-e importados, De-Para de clientes e rotas,
DRE; e o cache da consulta pública de CNPJ."""
from django.conf import settings
from django.db import models


class Empresa(models.Model):
    """Transportadora cadastrada por um cliente. Todos os usuários da conta veem e alteram os dados dela."""
    conta = models.ForeignKey("contas.Conta", on_delete=models.CASCADE, related_name="empresas")
    nome = models.CharField(max_length=120)
    cnpj = models.CharField(max_length=14, blank=True)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return self.nome


class Configuracao(models.Model):
    empresa = models.OneToOneField(Empresa, on_delete=models.CASCADE, related_name="configuracao")
    parametros = models.JSONField(default=dict, blank=True)
    rotas = models.JSONField(default=dict, blank=True)     # {origem: {destino: {distancia, pedagio, ...}}}
    reforma = models.JSONField(default=dict, blank=True)   # {ano, cbs_referencia, ibs_referencia}
    atualizado_em = models.DateTimeField(auto_now=True)
    atualizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    def __str__(self):
        return f"Configuração · {self.empresa}"


class Cte(models.Model):
    empresa = models.ForeignKey(Empresa, on_delete=models.CASCADE, related_name="ctes")
    chave = models.CharField(max_length=44)
    numero = models.PositiveIntegerField()
    serie = models.CharField(max_length=3, blank=True)
    emissao = models.DateField()
    tipo = models.CharField(max_length=1, default="0")
    emitente_cnpj = models.CharField(max_length=14)
    emitente_nome = models.CharField(max_length=160, blank=True)
    tomador_doc = models.CharField(max_length=14, blank=True)
    tomador_nome = models.CharField(max_length=160, blank=True)
    mun_ini = models.CharField(max_length=80)
    uf_ini = models.CharField(max_length=2)
    mun_fim = models.CharField(max_length=80)
    uf_fim = models.CharField(max_length=2)
    valor = models.DecimalField(max_digits=14, decimal_places=2)
    valor_receber = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    icms = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    pedagio = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    peso_kg = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    valor_carga = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    cancelado = models.BooleanField(default=False)
    importado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa", "chave"], name="cte_unico_por_empresa")]
        indexes = [models.Index(fields=["empresa", "emissao"])]
        ordering = ["-emissao", "-numero"]

    def __str__(self):
        return f"CT-e {self.numero} · {self.empresa}"


class CancelamentoCte(models.Model):
    """Cancelamento lido antes do CT-e: quando o CT-e chegar, já entra cancelado."""
    empresa = models.ForeignKey(Empresa, on_delete=models.CASCADE, related_name="+")
    chave = models.CharField(max_length=44)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa", "chave"], name="cancelamento_cte_unico")]


class ClienteFrete(models.Model):
    """De-Para de clientes: nome curto e tipo de carga/eixos usados no piso da ANTT dos CT-e deste tomador."""
    empresa = models.ForeignKey(Empresa, on_delete=models.CASCADE, related_name="+")
    documento = models.CharField(max_length=14)
    nome_curto = models.CharField(max_length=60, blank=True)
    tipo_carga = models.CharField(max_length=40, blank=True)
    eixos = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa", "documento"], name="cliente_frete_unico")]


class RotaCte(models.Model):
    """De-Para de rotas: km de município a município (o CT-e não traz a distância)."""
    empresa = models.ForeignKey(Empresa, on_delete=models.CASCADE, related_name="+")
    chave = models.CharField(max_length=200)   # "PINHAIS/PR → PONTE NOVA/MG"
    km = models.PositiveIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["empresa", "chave"], name="rota_cte_unica")]


class Dre(models.Model):
    empresa = models.OneToOneField(Empresa, on_delete=models.CASCADE, related_name="dre")
    arquivo_nome = models.CharField(max_length=160, blank=True)
    linhas = models.JSONField(default=list)       # [{"conta", "valores", "classe"}]
    colunas = models.JSONField(default=list)
    coluna = models.CharField(max_length=10, default="ultima")
    meses = models.PositiveSmallIntegerField(default=12)
    km = models.PositiveIntegerField(null=True, blank=True)
    usar_variavel = models.BooleanField(default=False)
    atualizado_em = models.DateTimeField(auto_now=True)


class CadastroCnpj(models.Model):
    """Cache da consulta pública de CNPJ (regime, situação e razão social), compartilhado por todas as empresas.

    Guarda só o que a tela usa: nada do quadro de sócios. CPF nunca é consultado nem gravado.
    """
    cnpj = models.CharField(max_length=14, unique=True)
    dados = models.JSONField(default=dict)
    fonte = models.CharField(max_length=20)
    consultado_em = models.DateTimeField()

    def __str__(self):
        return f"Cadastro {self.cnpj}"
