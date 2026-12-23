# D-M4: perfil do assinante (S2) do Mercado
Data: 2026-12-23 · Tarefas principal 18.2 (PR #356), 18.17, 18.18 e 18.3 · Requisitos 16.2, 16.3, 16.17, 16.18 e 16.19 · Dono: `product-owner` · Aprovação do usuário em 2026-12-23 (Req 45.8 e FE 21.5), todas na opção recomendada.

## Decisões aprovadas
| # | Decisão | Critério |
|---|---|---|
| D1 | Os limiares de sazonalidade 0,2 e 0,4 são Parametros_Calibraveis (`sazonalidade.limiar_media` e `sazonalidade.limiar_alta`, já no PR #356). Rejeição `limiar_invalido` quando `limiar_media` não é positivo ou não é menor que `limiar_alta` | 16.3, 16.18 |
| D2 | Perfil sem dados ganha o motivo novo `perfil_insuficiente`, em vez de reaproveitar `amostra_insuficiente`. Muda o contrato do S2 e o resultado do Mercado e do Card. O perfil leva `dados_insuficientes` e não estima ticket médio, ticket p75 nem sazonalidade | 16.19 |
| D3 | O contrato do S2 expõe `n_pedidos` (pedidos `delivered` até a Data_Referencia) e `n_pedidos_janela` (pedidos `delivered` nos 12 meses da janela). Sem piso de pedidos por enquanto (decisão em aberto abaixo) | 16.2 |
| D4 | Texto do critério 16.3 reescrito (limites inclusivos) e critérios novos: 16.17 (cálculo da amplitude relativa, na janela ancorada no último mês com dados, ver DA, mês sem pedido conta 0), 16.18 (limiares como Parametros_Calibraveis) e 16.19 (`perfil_insuficiente`). A lista de Parametros_Calibraveis do 16.14 e do design (tabela de parâmetros, YAML, tabela de erros e matriz, linha 16) e os `_Requirements_` das tarefas 18.2 e 18.3 foram atualizados | 16.3, 16.17 a 16.19 |
| D5 | Front-end: critério novo 8.10 (dado-chave com mais de 20 caracteres usa o tamanho de título de seção, 20 a 24 px; até 20 caracteres usa 32 a 40 px; peso, cor e texto não mudam) e critério novo 7.10 (nome de seção recolhível em caixa de frase, Cor_Marca, seta que muda de direção e alvo de 44 × 44 px, em exceção ao 7.4). Revisão em `docs/revisoes/identidade-visual.md` | FE 8.10, FE 7.10 |

## Premissas do PR #356 registradas como decisões do S2
| # | Decisão |
|---|---|
| 5 | O histórico completo do assinante usa só pedidos `delivered` |
| 6 | Ticket é a soma de `price` por pedido, sem frete |
| 7 | O mix é por pares categoria e UF. Pedido com 2 categorias conta em cada uma |
| 8 | Itens sem categoria ou sem UF ficam fora de volume e de mix, mas entram em ticket e em sazonalidade |
| 10 | Não há amostra mínima no perfil (ver decisão em aberto) |
| 11 | O pipeline chama `verificar_assinatura` antes do S2 (portão de D-M3, 16.16) |

## Contrato da tarefa 18.17 (arquiteto-python)
Contrato versão 1.7.0 da API_Painel. Só acréscimos opcionais. O Esquema_Card continua `1.1`.
| Ponto | Decisão |
|---|---|
| Campos do S2 | `n_pedidos` e `n_pedidos_janela` (inteiros, mínimo 0), `dados_insuficientes` (booleano) e `motivo` (`perfil_insuficiente` ou nulo). Opcionais agora, para o S2 atual continuar válido. A 18.18 os emite e os torna obrigatórios no mesmo PR do código |
| Coerência | `if/then/else` no esquema. Com `dados_insuficientes` verdadeiro: `motivo = perfil_insuficiente`, `ticket_medio`, `ticket_p75`, `sazonalidade` e `amplitude_relativa` nulos, e `n_pedidos` ou `n_pedidos_janela` igual a 0. Falso ou ausente: esses quatro preenchidos, `motivo` nulo e contadores, se presentes, com ao menos 1 |
| Tipos | Os quatro campos passam a aceitar nulo no esquema, o que afrouxa a validação. Só o ramo `dados_insuficientes` verdadeiro os aceita nulos |
| Volume e mix | Livres no perfil insuficiente. Com histórico fora da janela eles podem existir, e a exclusão "já vende" do S3 usa o mix |
| `n_pedidos_janela` ≤ `n_pedidos` | Não cabe em JSON Schema. Fica para o teste do S2 na 18.18 |
| S3 | Campo opcional `perfil_insuficiente` (booleano, ausente vale falso). Verdadeiro quando o S2 devolveu o perfil insuficiente, que significa perfil incompleto (ticket e sazonalidade não estimados), sem desligar a exclusão "já vende" (DB). Quem emite é a 18.3 |
| Lista vazia (Req 42.5) | `perfil_insuficiente` **não** entra em `motivo_vazio` nem em `motivo_lista_vazia`. É motivo do perfil, e as duas listas continuam com `sem_data_referencia`, `sem_carga` e `amostra_insuficiente`. O ranking não depende do perfil: a lista só esvazia por falta de amostra. Por isso o perfil insuficiente nunca vira `amostra_insuficiente` |
| Card | `mercado_oportunidade` não muda. O aviso é da lista e não de cada Card. A API expõe `Oportunidades.perfil_insuficiente` (opcional) para o Painel avisar que o perfil está incompleto (ticket e sazonalidade não estimados). A exclusão "já vende" segue aplicada |
| Configuração | `sazonalidade` na raiz de `mercado.yaml` é aceita por `configuracao_agente.json` só com `agente = mercado` (bloco `$defs/sazonalidade`, `exclusiveMinimum: 0`). O design (YAML da linha 1496 e tabela de parâmetros) usa a mesma estrutura, sem divergência. A ordem `limiar_media < limiar_alta` é do Serviço de Configuração (`limiar_invalido`, documentado em `contratos/configuracao/README.md`) |
| Versão | OpenAPI 1.6.2 para 1.7.0 (campo opcional novo, regra de compatibilidade do Req 46.9) |

Proposta de requisito (não aplicada): o 42.5 e o critério 16.19 já bastam para esta decisão, então o `requirements.md` não muda. Se o product-owner preferir mostrar o perfil insuficiente como quarto motivo de lista vazia, o 42.5 precisaria ganhar `perfil_insuficiente` e o S3 teria de esvaziar a lista com ele. Isso contraria o ranking independente do perfil e não é recomendado.

Exemplos: três válidos no S2 (perfil completo, sem nenhum pedido, com histórico fora da janela), um válido novo no S3 e doze inválidos em `contratos/_exemplos_invalidos/` (dez do S2 e dois do S3).

## Risco: fim do dataset
O Database_Olist tem poucos pedidos em setembro e outubro de 2018. Com a janela original (12 meses civis completos antes do mês da Data_Referencia, outubro de 2017 a setembro de 2018), um mês de setembro quase vazio aumentava a amplitude relativa. A decisão DA, abaixo, substitui essa janela. Assinantes podem ser empurrados para `alta` por causa do dataset, não do negócio. A distribuição foi medida na tarefa 18.18, com a janela ancorada: ver a seção "Medição da tarefa 18.18".

## O que a tarefa 18.3 herda
- A exclusão "categoria que o assinante já vende" (D-M2) usa a mesma base do mix: pares categoria e UF de pedidos `delivered`, com itens sem categoria ou UF fora.
- Unidade do ticket: o ticket do S2 é por pedido, e o preço do S3 é por item (faixa p25 e p75 de `price`). Comparar os dois exige conversão explícita ou rótulo claro no Card.
- Confirmado na 18.3 (engenheiro-dados): o preço p25 e p75 do S3 é por item, `quantile_cont` sobre o `price` de cada linha de `order_items` do par (como `amigao_benchmark.sql`, que lê `v_amigao_vendas`, uma linha por item), enquanto o ticket do S2 é por pedido.
- Os consumidores usam a classe `sazonalidade` do S2 e nunca reclassificam a partir de `amplitude_relativa`.
- A soma dos volumes por categoria pode passar do total de pedidos, porque um pedido de 2 categorias conta em cada uma.
- O S3 aplica a exclusão "já vende" sempre que o mix não está vazio, inclusive com perfil `perfil_insuficiente` (DB). O resultado não pode virar `amostra_insuficiente` por causa do perfil.
- A 18.3 passa a depender também da 18.18.

## Decisões do usuário de 2026-12-23 (Req 45.8)
### DA. Sazonalidade, opção A: janela ancorada no último mês com dados
A janela passa a ser os 12 meses civis que terminam no último mês civil com ao menos um pedido `delivered` (`order_purchase_timestamp`) até o fim do dia da Data_Referencia, inclusive esse mês (que pode estar incompleto) e os 11 anteriores. Mês sem pedido do assinante conta 0. O mês-âncora é calculado sobre todos os pedidos `delivered` da plataforma, não só do assinante, e só depende dos dados e da Data_Referencia (nenhuma data atual).
Isto substitui a redação do critério 16.17 ("12 meses civis completos anteriores ao mês da Data_Referencia"), já reescrito no `requirements.md`, e foi refletido no `design.md`, nas descrições de `n_pedidos_janela` e `amplitude_relativa` do esquema do S2 e em `docs/governanca/decisoes-agentes.md`.
Raciocínio: no Database_Olist o fim do dataset tem meses quase vazios. Ancorar no último mês com dados evita que a janela dependa de a Data_Referencia cair além do fim dos dados, e o contador `n_pedidos_janela` deixa de ser 0 só por isso. Os limiares não mudam.
Medição prévia (anterior a esta decisão): 100% dos assinantes saíram `alta`, mesmo com a janela 2017-09 a 2018-08. A 18.18 deve repetir a medição pelo S2 real com a janela nova (Data_Referencia 2018-10-17) e registrar o resultado aqui. Se a classe seguir próxima de 100% `alta`, a 18.18 escala ao usuário as opções "piso de pedidos" e "classe informativa". Os limiares NÃO são ajustados para "bater".
### DB. M1, opção recomendada: `perfil_insuficiente` significa perfil incompleto
O S3 aplica a exclusão "já vende" (Req 16.4) sempre que o mix do assinante não está vazio. O campo `perfil_insuficiente` do S3 passa a significar "perfil incompleto" (ticket e sazonalidade não estimados) e não desliga a exclusão. Textos ajustados no esquema do S3 (descrição do campo e do arquivo), em `Oportunidades.perfil_insuficiente` do `contratos/openapi.yaml` (versão segue 1.7.0, pois main está em 1.6.2) e neste documento. Coerência dos exemplos: `seller_003` do S2 (`n_pedidos` 12, `n_pedidos_janela` 0, mix `cama_mesa_banho` em SP) tem perfil incompleto com mix preenchido, e o exemplo do S3 com `perfil_insuficiente` verdadeiro traz `cama_mesa_banho` em RJ, par que a exclusão não remove.
M2 (premissa conhecida, sem novo motivo): com mix vazio por itens sem categoria ou UF (premissa 8), nada é excluído por "já vende".
### DC. Rastro nas tarefas
No `tasks.md`, a 18.6, 18.7, 18.8 e 18.9 registram que a flag é guardada junto do ranking, que o relatório semanal a repete em `conteudo` (17.5) e que a tela do Mercado mostra o aviso. Requisitos 16.17 a 16.19 acrescentados nos `_Requirements_` da 18.8 e da 18.9 (16.19 também na 18.6).
### DD. Texto da 18.18
Usar a janela ancorada, consultar volume e mix antes de devolver o perfil insuficiente, obter `n_pedidos` e `n_pedidos_janela` da mesma fonte (sem o filtro `price IS NOT NULL` em `n_pedidos`, ou alinhar ambos), testar `n_pedidos_janela <= n_pedidos` (de preferência Hypothesis com 100 iterações ou mais) e repetir a medição das classes com Data_Referencia 2018-10-17, registrando aqui.
## Tarefa 18.18: o que mudou no S2 (engenheiro-dados)
| Ponto | Implementação |
|---|---|
| Janela ancorada (DA) | `mercado_perfil_sazonalidade.sql` calcula o mês-âncora (último mês civil com pedido `delivered` de qualquer seller em `v_mercado_demanda`, até o fim do dia da Data_Referencia) e usa os 12 meses civis que terminam nele, inclusive. Pedido do assinante depois do fim do dia da Data_Referencia fica fora, mesmo dentro do mês-âncora. Mês sem pedido do assinante conta 0. Sem pedido `delivered` na plataforma, a janela é vazia |
| Perfil insuficiente | `perfil()` deixa de devolver `None`. Com `n_pedidos` ou `n_pedidos_janela` igual a 0 devolve `dados_insuficientes` verdadeiro, motivo `perfil_insuficiente` e ticket, p75, sazonalidade e amplitude nulos |
| Volume e mix | As quatro consultas rodam antes de decidir. No perfil insuficiente com histórico fora da janela, volume e mix saem preenchidos (insumo da exclusão "já vende" do S3) |
| Contadores | Mesma fonte: pedidos `delivered` distintos de `v_mercado_demanda`, sem filtro de `price`. O filtro `price IS NOT NULL` saiu de `mercado_perfil_ticket.sql`. `n_pedidos_janela` é o total mensal da janela. `perfil()` acusa `ErroPerfil` se `n_pedidos_janela > n_pedidos` |
| Preço nulo | Pedido com `price` nulo conta nos contadores e fica fora do ticket. Se todo pedido do assinante tem `price` nulo, o ticket não existe e o S2 levanta `ErroPerfil`, porque o esquema não admite perfil suficiente com ticket nulo. O Database_Olist não tem esse caso (a medição abaixo não levantou erro) |
| Esquema | `n_pedidos`, `n_pedidos_janela`, `dados_insuficientes` e `motivo` agora são obrigatórios. Os três exemplos válidos já os traziam. Três inválidos novos: sem os quatro campos, sem `dados_insuficientes` e sem `motivo` |
| Premissa | O mês-âncora considera pedidos `delivered` com ao menos um item, pois a visão parte de `order_items` |
## Medição da tarefa 18.18
Método: `tests/agentes/test_mercado_s2_medicao_dataset.py` (marcador `dataset`; `OLIST_DATA_DIR` ou `Database_Olist/`; `pytest -m dataset -s tests/agentes/test_mercado_s2_medicao_dataset.py`). Carga_CSV completa, depois `s2_perfil_assinante.perfil` (o S2 real, sem ler CSV direto) para cada seller com pedido `delivered` até 2018-10-17, limiares padrão 0,2 e 0,4. Nenhum limiar foi ajustado.
| Resultado | Valor |
|---|---|
| Data_Referencia | 2018-10-17 |
| Mês-âncora encontrado | 2018-08 (janela de 2017-09 a 2018-08). Setembro e outubro de 2018 não têm pedido `delivered` na visão até a Data_Referencia |
| Sellers medidos | 2.970 (com ao menos um pedido `delivered`) |
| `alta` | 2.612 (87,9%) |
| `media` | 0 |
| `baixa` | 0 |
| `perfil_insuficiente` | 358 (12,1%): têm histórico `delivered`, mas nenhum pedido em 2017-09 a 2018-08 |
| Entre os que têm perfil (2.612) | 100% `alta` |
| Amplitude relativa (quantis, só quem tem perfil) | mínimo 0,6176; p5 1,8824; p25 3,2308; mediana 5,3333; p75 9,0; máximo 12,0 |
| Menores amplitudes (pedidos na janela, amplitude) | (136, 0,6176), (208, 0,6346), (417, 0,777), (1.013, 0,8174), (543, 0,884) |
| Tempo | 150,6 s a 160,8 s em duas execuções para os 2.970 sellers, cerca de 52 ms por seller com as quatro consultas (macOS, DuckDB em arquivo). Inclui só o S2, sem a carga |
Classes por piso de pedidos na janela (sellers com `n_pedidos_janela` maior ou igual ao piso):
| Piso | Sellers | `alta` | `media` | `baixa` |
|---|---|---|---|---|
| 1 (sem piso) | 2.612 | 2.612 | 0 | 0 |
| 5 | 1.553 | 1.553 | 0 | 0 |
| 12 | 962 | 962 | 0 | 0 |
| 24 | 609 | 609 | 0 | 0 |
| 50 | 338 | 338 | 0 | 0 |
| 100 | 152 | 152 | 0 | 0 |
Leitura: a ancoragem resolveu o risco do fim do dataset (o contador `n_pedidos_janela` já não zera por a Data_Referencia cair depois dos dados), mas a classe `alta` segue em 100% dos assinantes com perfil. O piso de pedidos não muda isso: mesmo com 100 pedidos ou mais na janela, nenhum seller tem amplitude abaixo de 0,6176, acima do limiar 0,4. A causa provável não é amostra pequena. Com os 12 meses de 2017-09 a 2018-08 a plataforma cresceu muito, então a razão (máximo - mínimo) ÷ média mensal fica alta para qualquer seller (hipótese, não verificada nesta tarefa).
## Decisão do usuário sobre a classe de sazonalidade (2026-12-23)
**Decidido: classe informativa (opção 2).** O cálculo e a publicação da classe e da amplitude continuam; nenhuma regra de decisão do Mercado usa a classe. Nada muda no critério 16.3 nem nos limiares 0,2 e 0,4. A classe volta à revisão mensal do PDCA (Req 22.12) com a nova distribuição. A 18.3 e o S3 só repassam a classe.

Contexto da decisão. A classe `sazonalidade` não separa os assinantes no Database_Olist. Opções consideradas:
1. **Piso de pedidos** (Parametro_Calibravel, abaixo do qual o perfil vira `perfil_insuficiente`). Pelos números acima, não altera a distribuição entre os que sobram, que seguem 100% `alta`, e só aumenta os insuficientes (de 358 para 1.417 com piso 5 e para 2.008 com piso 12).
2. **Classe informativa**: manter o cálculo e publicar a classe como informação, sem uso em regra de decisão do Mercado, com a amplitude visível no perfil. Nenhuma regra do ranking usa a classe hoje (a 18.3 e o S3 só a repassam), então o efeito é de texto na tela.
3. Fora do escopo das duas opções que o texto da 18.18 pediu: rever o método ou os limiares (por exemplo, amplitude sobre a tendência), o que mudaria o critério 16.3 e os Parametros_Calibraveis. Não foi feito.
A 18.3 pode seguir com qualquer das opções, porque o contrato (`n_pedidos`, `n_pedidos_janela`, `dados_insuficientes`) já suporta o piso depois, sem mudança de esquema.
## Decisão em aberto
- **Sem piso de pedidos no perfil.** Um assinante com 1 pedido `delivered` na janela recebe sazonalidade calculada (provavelmente `alta`). Com `n_pedidos` e `n_pedidos_janela` expostos, o piso pode entrar depois como Parametro_Calibravel, sem mudar o contrato. Responsável: `product-owner`. A medição da 18.18 está acima e mostra 100% `alta` com qualquer piso testado: decisão pendente do usuário.

## Tarefas geradas
18.17 (contrato, `arquiteto-python`), 18.18 (S2 e medição, `engenheiro-dados`), ajuste da 18.3 (depende também da 18.18), fe 3.10 (remover ou usar `amigao.resumo`) e fe 3.11 (roteiro e resultado do aceite).
