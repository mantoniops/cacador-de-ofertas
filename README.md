# Caçador de ofertas

Agente que varre lojas e comunidades de ofertas e avisa no Telegram quando um eletrodoméstico,
celular ou item de informática aparece **muito abaixo da mediana de mercado**, incluindo prováveis
bugs de preço. Ele ignora o "de R$ X" das lojas e só alerta quando o vendedor é confiável.

## Como decide

1. **Coleta**: KaBuM (API), lojas oficiais VTEX (Brastemp, Consul, Electrolux, Motorola, Britânia,
   Philco, WebContinental), Amazon (busca), Promobit e Pelando (que cobrem Magalu, Casas Bahia,
   Mercado Livre, Fast Shop etc.). O Mercado Livre direto exige um app gratuito (veja `.env.example`).
2. **Filtro**: só categorias-alvo; descarta acessórios e peças ("capa para iPhone", "placa de
   geladeira"), além de usados, recondicionados, vitrine e importados.
3. **Mesmo produto em várias lojas**: EAN, depois o código do modelo (ex.: BRE66AK) e, por fim,
   a semelhança do título. Armazenamento, litros e polegadas precisam bater, e versões como
   Ultra/Pro/Plus nunca se misturam.
4. **Referência**: mediana do menor preço diário de cada anúncio nos últimos 90 dias. Sem
   histórico suficiente, usa a mediana atual de pelo menos 3 lojas.
5. **Classificação**:
   - 🟢 **boa**: ≥25% abaixo da mediana, fora da variação normal e no menor preço já visto;
   - 🔥 **excelente**: ≥40% abaixo;
   - 🐛 **bug**: ≥60% abaixo da mediana, preço de ~1/10 ou ~1/100 da mediana (erro de vírgula),
     ou o mesmo anúncio visto há poucas horas e agora ≥60% mais barato (funciona desde o 1º dia).
6. **Vendedor** (0 a 100): nota da loja, se é a própria loja que vende, CNPJ ativo e idade da
   empresa (BrasilAPI), pessoa física ou jurídica, reputação no marketplace e há quanto tempo o
   próprio agente vê esse vendedor. Desconto alto com vendedor fraco é tratado como **golpe
   provável** e não é enviado.

Todos os limites ficam em [`config.yaml`](config.yaml).

## Rodar localmente

```powershell
python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python run.py --once --dry-run --force    # só mostra no console
.\.venv\Scripts\python -m unittest discover -s tests       # testes
```

## No seu PC (Agendador de Tarefas do Windows)

```powershell
powershell -ExecutionPolicy Bypass -File instalar_windows.ps1
```

O script cria o ambiente, copia `.env.example` para `.env` (coloque o `TELEGRAM_BOT_TOKEN` nele) e
registra a tarefa "Cacador de Ofertas", que roda a cada 15 minutos sem abrir janela enquanto você
estiver conectado ao Windows. O log fica em `data\agente.log`. Rodando pela internet de casa, o
Pelando e a Amazon também funcionam.

## Na nuvem (gratuito)

O agente roda no GitHub Actions ([`.github/workflows/cacador.yml`](.github/workflows/cacador.yml))
a cada 20 minutos. O histórico de preços fica no cache do Actions. Os secrets usados são
`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` e, opcionalmente, `ML_CLIENT_ID`/`ML_CLIENT_SECRET`.

## Limites conhecidos

- Nos primeiros dias o agente ainda não tem histórico: os alertas dependem da comparação entre
  lojas e das regras de bug. A precisão melhora a partir de cerca de 1 semana.
- Magalu, Casas Bahia, Terabyte e o site do Mercado Livre bloqueiam acesso automatizado. As ofertas
  deles chegam pelo Promobit e pelo Pelando, onde o vendedor exato nem sempre aparece.
- A Amazon limita robôs, sobretudo vindos de servidores de nuvem, então a coleta é de melhor esforço.
- Preço com erro grosseiro pode ser cancelado pela loja (o CDC protege a oferta, mas os tribunais
  aceitam cancelar erro evidente).
