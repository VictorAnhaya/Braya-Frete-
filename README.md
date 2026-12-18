# BrayaFrete

Consulta Simples dos transportadores subcontratados: cole até 15 CNPJs ou CPFs e veja o regime de cada um
(MEI, Simples Nacional ou regime normal) e quem gera mais crédito de ICMS e de PIS/COFINS para o mesmo frete
e a mesma rota. Uma solução BRAYA Tech.

## Regras de crédito

| Transportador | ICMS | PIS/COFINS (contratante no Lucro Real) |
| --- | --- | --- |
| CPF (autônomo) e MEI | Crédito presumido: % do ICMS da rota (20% de partida, Convênio ICMS 106/96) | 75% das alíquotas (Lei 10.833/2003, art. 3º, §§ 19 e 20) |
| Simples, ICMS dentro do DAS | Alíquota do DAS destacada no CT-e (digitada) | 75% das alíquotas |
| Simples, ICMS fora do DAS | Alíquota da rota | 75% das alíquotas |
| Regime normal (Presumido ou Real) | Alíquota da rota | Integral (9,25%) |

ICMS da rota: 7% saindo do Sul e do Sudeste (menos o ES) para Norte, Nordeste, Centro-Oeste e ES; 12% nos demais
casos; dentro do mesmo estado, a alíquota interna informada na tela. Contratante no Lucro Presumido ou no Simples
não credita PIS/COFINS.

## De onde vêm os dados

A página da Receita (Consulta Optantes) tem captcha e não pode ser automatizada. Os mesmos dados públicos do CNPJ
vêm da [BrasilAPI](https://brasilapi.com.br) (dados abertos da Receita), com a CNPJ.ws pública de reserva.
As respostas ficam na memória por até 7 dias. CPF nunca é consultado nem guardado.

## Rodar no computador

```bash
python -m venv .venv && source .venv/bin/activate   # no Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python wsgi.py            # http://localhost:5000
pytest                    # testes
```

Sem a variável `BRAYA_SENHA` a tela abre sem senha (só para uso local).

## Render (plano gratuito)

O `render.yaml` cria o serviço `braya-frete` no plano gratuito. No primeiro deploy, defina `BRAYA_SENHA`
(a senha de acesso da equipe); a `SECRET_KEY` é gerada sozinha.

Limites do plano gratuito: o serviço hiberna depois de 15 minutos sem acesso e o primeiro acesso depois disso leva
cerca de 1 minuto. Por isso o sistema não usa banco de dados: nada se perde quando ele hiberna.
