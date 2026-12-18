# BrayaFrete

Tabela de frete por UF para transportadoras: custo real, tributos do regime, margem e piso mínimo da ANTT para
qualquer rota entre os 27 estados, com análise dos CT-e emitidos, DRE e ponto de equilíbrio, simulação da reforma
tributária e a consulta de regime dos subcontratados (Consulta Simples).

## Telas

| Tela | O que faz |
| --- | --- |
| Parâmetros | Custos do veículo, regime tributário, margem, volta vazia e piso da ANTT |
| Tabela de frete | Preço por viagem, por tonelada e por km nas 27 UFs, com simulador de preço |
| Cotação por UF | Uma rota na hora, ou todas as origens para um destino |
| Importar CT-e & De-Para | XML soltos ou em .zip; repetidos e cancelados tratados sozinhos |
| Análise de fretes | O que foi cobrado contra a tabela e o piso, por UF, rota, cliente e CT-e |
| Consulta Simples | Regime de até 15 CNPJs ou CPFs e quem gera mais crédito de ICMS e PIS/COFINS |
| DRE & Equilíbrio | A DRE vira custo por km; faturamento mínimo e viagens por mês |
| Reforma Tributária | Preço de cada UF ano a ano até 2033, com CBS e IBS por fora |

## Regras de crédito da Consulta Simples

| Transportador | ICMS | PIS/COFINS (contratante no Lucro Real) |
| --- | --- | --- |
| CPF (autônomo) e MEI | Crédito presumido: % do ICMS da rota (20% de partida, Convênio ICMS 106/96) | 75% das alíquotas (Lei 10.833/2003, art. 3º, §§ 19 e 20) |
| Simples, ICMS dentro do DAS | Alíquota do DAS destacada no CT-e (digitada) | 75% das alíquotas |
| Simples, ICMS fora do DAS | Alíquota da rota | 75% das alíquotas |
| Regime normal (Presumido ou Real) | Alíquota da rota | Integral |

Os dados de regime vêm da base pública de CNPJ da Receita (BrasilAPI, com a CNPJ.ws de reserva), guardados por
7 dias. CPF nunca é consultado nem gravado.

## Rodar no computador

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export DEBUG=true                                    # Windows: set DEBUG=true
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver                           # http://localhost:8000
python manage.py test frete                          # testes
```

## Render

O serviço web roda `gunicorn wsgi:app`; no Render, o `wsgi.py` aplica as migrações, junta os arquivos estáticos
e cria o administrador antes de atender. Variáveis:

| Variável | Para quê |
| --- | --- |
| `DATABASE_URL` | Postgres (o gratuito expira em 30 dias; o pago entra sem mudar código) |
| `SECRET_KEY` | Chave do Django |
| `ADMIN_USUARIO` / `ADMIN_SENHA` | Administrador inicial; os outros usuários são criados em /administracao/ |

## Segurança e painel administrativo

- **Clientes (contas):** cada cliente tem plano, situação (teste, ativa, suspensa, cancelada) e validade. Usuários e
  transportadoras pertencem a uma conta, e uma conta nunca vê os dados de outra. Conta vencida ou suspensa fica bloqueada.
- **Planos:** `contas/planos.py` define preço, telas liberadas e limites (usuários, transportadoras, CT-e por mês).
- **Login:** trava de 15 minutos depois de 5 falhas por usuário ou 20 por IP; mensagem de erro genérica; senhas com Argon2.
- **Duas etapas (TOTP):** obrigatória para a equipe e opcional para os clientes (Minha conta). Segredo cifrado no banco,
  código de uso único e 8 códigos de recuperação. Atenção: trocar a `SECRET_KEY` invalida as duas etapas já configuradas.
- **Senha temporária:** criada pelo painel, mostrada uma vez e trocada no primeiro acesso.
- **Auditoria:** logins, ações nas transportadoras e tudo o que a equipe faz no painel (sem senhas nem códigos).
- **Cabeçalhos:** HTTPS obrigatório com HSTS, CSP sem script de terceiros, `X-Frame-Options: DENY`, `no-store` em telas logadas.
- **Painel:** `/painel/` (só equipe) — visão geral (receita, testes vencendo, alertas), clientes, usuários e segurança.
- **Admin técnico do Django:** em `/admin-tecnico/` (mude com `ADMIN_CAMINHO`), passa pelo mesmo login com duas etapas.

Testes: `DEBUG=true TESTES_RAPIDOS=1 python manage.py test`
