# Modelação e Simulação de Bike Sharing

Simulação baseada em agentes, em Python e Mesa, de uma única cidade. Pergunta principal: **como é que a redistribuição de bicicletas afeta a procura satisfeita, para diferentes tamanhos da frota?**

## Estado atual

Cenário sem redistribuição: estações reais, pedidos sintéticos com horas de ponta e fluxos assimétricos periferia↔centro, viagens e devoluções. Inclui uma interface gráfica Mesa/Solara. Ainda não inclui veículos, manutenção, preços ou meteorologia.

### Últimas alterações

- **Procura ao longo do dia:** a simulação começa às 00:00; quase não há pedidos de madrugada e há picos por volta das 8h e das 17h–18h (`--profile peaks`). A média diária mantém-se em `--demand-rate`.
- **Fluxos assimétricos:** de manhã as viagens saem mais da periferia para o centro; ao fim da tarde, o contrário (`--asymmetry`, de 0 a 1). Isto esvazia umas estações e enche outras, que é o desequilíbrio que a redistribuição deve corrigir.
- **Indicadores mais detalhados:** além da média da cidade, o resumo e a interface mostram o atendimento nas horas de ponta e fora delas, a pior estação, as devoluções falhadas e as horas com estações vazias ou cheias. Num dia típico, a média ronda 88%, mas a pior estação fica abaixo de 60%.
- **Interface:** relógio do dia, gráfico da procura esperada por hora, coluna de centralidade e controlos para o perfil e a assimetria.
- **Testes:** 13 verificações automáticas (eram 5).

### Próximo passo

Adicionar **um veículo de redistribuição** (etapa 3): um agente com capacidade limitada, que se desloca entre estações com tempos de viagem explícitos, recolhe bicicletas das estações cheias e leva-as às vazias. Depois disso, comparar o cenário sem redistribuição com horários fixos e com limiares de ocupação, mantendo a mesma procura e a mesma frota (etapa 4).

## Dados

`data/stations.csv` contém 13 192 registos e 266 valores distintos de `city_id`. A cidade inicial é **442**, com 15 estações e soma de `bike_racks` de 183. Todas têm capacidade positiva.

Usam-se `id`, `name`, `lat`, `lon` e `bike_racks`. A interpretação de `bike_racks` como capacidade e a identidade/área geográfica da cidade devem ser confirmadas na fonte. Cidades com capacidades nulas são rejeitadas até revisão dos dados.

O dataset não contém viagens, procura histórica ou ocupações. Os resultados são cenários com pressupostos, ainda sem calibração para prever a operação real.

## Executar

Requer Python 3.11 ou superior. No PowerShell, na raiz do projeto:

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe main.py
```

Se `venv` já existir, não é necessário recriá-lo. Usa-se Mesa 3.3.1, a versão presente no ambiente inicial.

```powershell
.\venv\Scripts\python.exe main.py --city 442 --minutes 1440 --occupancy 0.5 --demand-rate 0.02 --speed-kmh 15 --seed 42 --profile peaks --asymmetry 0.7 --output results/baseline
```

| Opção | Valor inicial | Significado |
|---|---|---|
| `--city` | 442 | Cidade do CSV |
| `--minutes` | 1440 | Duração em minutos |
| `--occupancy` | 0.5 | Fração inicial de bicicletas em cada estação |
| `--demand-rate` | 0.02 | Pedidos por estação por minuto, em média ao longo do dia |
| `--speed-kmh` | 15 | Velocidade constante assumida |
| `--seed` | 42 | Semente de aleatoriedade |
| `--profile` | peaks | `peaks`: horas de ponta de manhã e ao fim da tarde; `uniform`: procura constante |
| `--asymmetry` | 0.7 | 0 = destinos ao acaso; 1 = nas horas de ponta as viagens vão fortemente periferia↔centro |
| `--output` | results/baseline | Diretório de saída |

Reutilizar um diretório de saída substitui os resultados anteriores. Para comparar cenários, escolhe diretórios diferentes.

## Interface gráfica Mesa

Depois de instalar as dependências, executa na raiz do projeto:

```powershell
.\venv\Scripts\solara.exe run app.py
```

Abre http://localhost:8765 no navegador. A interface usa o SolaraViz do Mesa, com Play/Pause, Step e Reset. Cada passo representa um minuto. Podes ajustar a ocupação inicial, procura, perfil horário, assimetria, velocidade e semente; usa Reset para aplicar os parâmetros a uma nova simulação.

Inclui uma vista das estações por latitude/longitude (sem mapa de ruas), cores pela ocupação, tamanho pela capacidade, gráfico da procura esperada por hora, tabela das estações, indicadores e gráficos da procura acumulada e da distribuição da frota. Os números na vista correspondem às linhas da tabela. A cidade inicial continua a ser 442.

A interface executa uma nova simulação em memória; os CSV de `results/baseline` continuam a ser gerados pelo comando `main.py`.

## Modelo e pressupostos

- `BikeSharingModel`: relógio, geração de pedidos e recolha com `DataCollector`.
- `StationAgent`: localização, capacidade, bicicletas e métricas locais.
- `UserAgent`: viagem ativa transportando uma bicicleta; removido após devolução. Pedidos recusados são contados sem agentes persistentes.
- As bicicletas são contadores nas estações e estão associadas aos utilizadores em viagem; não são agentes individuais.

Cada passo representa **um minuto**. Processam-se primeiro as devoluções previstas, em ordem aleatória; depois os pedidos nas estações, também em ordem aleatória. Por fim medem-se ocupações e verificam-se invariantes. Uma bicicleta devolvida pode ser levantada no mesmo passo.

1. Bicicletas iniciais por estação: `int(capacidade * occupancy)`. O arredondamento é para baixo em cada estação.
2. Pedidos seguem uma distribuição de Poisson. A simulação começa às 00:00 e a taxa de cada estação é `demand_rate × perfil[hora] × peso_origem`:
   - **Perfil horário** (`peaks`): pico às 8h e às 17h–18h, quase nada de madrugada. Está normalizado para média 1, logo `demand_rate` continua a ser a média diária (0,02 ≈ 1,2 pedidos por estação por hora, ≈ 29 por estação por dia). `uniform` mantém a taxa constante.
   - **Centralidade**: cada estação recebe um valor de 0 (mais longe do centro) a 1 (mais perto), pela distância ao ponto médio das estações. É uma aproximação, não um dado real de zonas residenciais ou de emprego.
   - **Assimetria**: entre as 6h e as 11h as viagens saem mais da periferia e vão mais para o centro; entre as 16h e as 21h, o contrário; nas outras horas não há preferência. O peso é `(1 − assimetria) + assimetria × viés / média(viés)`, que mantém a média 1 e por isso não altera a procura total.
3. Sem bicicleta, o utilizador desiste imediatamente. Não existem filas nem métricas de espera para levantamento.
4. Destino sorteado entre as outras estações, com os pesos de destino da hora atual (uniforme fora das horas de ponta ou com `asymmetry=0`).
5. Viagem calculada por distância geográfica em linha reta e velocidade constante, arredondada para cima, com mínimo de um minuto. Não usa rede viária.
6. Se o destino estiver cheio, conta-se uma tentativa falhada e segue-se para a estação mais próxima com espaço naquele instante. Não há reserva de lugar.
7. Se todas estiverem cheias, tenta-se novamente no destino um minuto depois. Uma viagem pode ter várias tentativas falhadas.
8. Viagens em curso no final permanecem em curso; não se força a devolução.

O perfil horário e a assimetria são pressupostos plausíveis, não calibrados com dados de viagens. Com `--profile uniform --asymmetry 0` recupera-se o cenário uniforme original.

Comparação de um dia, média de 10 sementes (0–9), com os restantes valores iniciais:

| Cenário | Pedidos atendidos | Pedidos falhados/dia | Horas-estação vazias |
|---|---|---|---|
| Uniforme | 93,6% | 27,4 | 22,9 |
| Picos, sem assimetria | 94,7% | 22,6 | 17,0 |
| Picos + assimetria 0,7 | 88,7% | 47,6 | 26,7 |

Os fluxos assimétricos esvaziam umas estações e enchem outras, quase duplicando as falhas. É este desequilíbrio que a redistribuição deverá corrigir.

## Resultados e verificações

São criados três ficheiros:

- `metrics.csv`: série temporal com estado inicial no minuto zero; hora do dia, pedidos e falhas acumulados, viagens concluídas, bicicletas em uso e estações vazias/cheias.
- `stations.csv`: coordenadas, centralidade, capacidade, bicicletas finais, pedidos, levantamentos, falhas e minutos vazia/cheia por estação.
- `summary.json`: parâmetros e resumo. As taxas são `null` quando não existem pedidos.
  - `service_rate`: fração de pedidos com levantamento bem-sucedido na cidade.
  - `peak_service_rate` / `offpeak_service_rate`: o mesmo, só nas horas de ponta (6h–11h e 16h–21h) ou fora delas.
  - `worst_station` / `worst_station_service_rate`: estação com a menor taxa de atendimento e essa taxa. A média da cidade esconde estas estações.
  - `failed_return_attempts` / `stations_with_failed_returns`: tentativas de devolução numa estação cheia e quantas estações as tiveram.
  - `empty_station_hours` / `full_station_hours`: soma, em horas, do tempo que cada estação passou vazia ou cheia.
  - `trips_per_bike`: levantamentos por bicicleta da frota durante a simulação.

  A interface mostra os mesmos indicadores no topo.

O tempo vazio/cheio é observado no fim de cada minuto. As falhas de devolução contam tentativas, não utilizadores distintos. `served` conta levantamentos, não viagens concluídas.

Em cada passo verifica-se:

```text
0 <= bicicletas na estação <= capacidade
bicicletas nas estações + bicicletas em viagem = frota inicial
pedidos = levantamentos satisfeitos + pedidos recusados
levantamentos satisfeitos = viagens concluídas + viagens em curso
```

Executar os testes:

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Organização

```text
app.py                  # Interface interativa Mesa/Solara
main.py                 # Comandos e resumo da execução
bike_sharing/model.py   # Modelo, agentes e exportação
data/stations.csv       # Dataset original
data/DataAnalysis.py    # Análise exploratória original
tests/test_model.py     # Verificações do modelo
requirements.txt        # Dependências
results/                # Resultados locais, ignorados pelo Git
```

## Próximas etapas

1. Confirmar a fonte, capacidades e área geográfica escolhida.
2. ~~Introduzir procura por estação/período e probabilidades origem-destino.~~ Feito (perfil horário e assimetria periferia↔centro).
3. Adicionar um veículo com capacidade e tempos de deslocação explícitos.
4. Comparar ausência de redistribuição, horários fixos e limiares de ocupação, mantendo procura e frota iguais.
5. Variar a frota e repetir experiências com várias sementes, apresentando médias e variabilidade.
6. Acrescentar visualização, custos e manutenção conforme a pergunta de investigação.

O documento conceptual original encontra-se na pasta `BikeSharing/`.
