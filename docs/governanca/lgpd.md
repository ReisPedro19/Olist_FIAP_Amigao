# Política de privacidade e governança de dados (LGPD)

- Tarefa: 3.8 do `tasks.md` da spec principal (issue #202). Dono: `seguranca-lgpd`. Revisão: `product-owner`.
- Requisitos: Req 47.1, 47.3, 47.4, 47.8, 47.9, 47.10, 47.11. Apoio: Req 11, 21, 23, 32, 35 e 48.9.
- Status deste documento: **rascunho 0.1, proposto pelo time**. Nada aqui foi validado pelo encarregado de dados da Olist nem pelo jurídico.
- Documento irmão: [`ameacas.md`](ameacas.md) (tarefa 3.9, modelo de ameaças STRIDE). O RIPD da seção 8 usa os riscos de lá.

## 0. Como ler este documento

### 0.1 O que este documento não afirma

Este documento propõe controles, bases legais e prazos. Ele **não declara conformidade com a LGPD**. Toda base legal, todo prazo, o canal de comunicação e o texto das respostas ao Titular dependem de validação do encarregado de dados da Olist e do jurídico. Os pontos que dependem dessa validação levam a marca **[VALIDAR]**. Os valores que a spec deixa em aberto levam `<definir>` e não foram preenchidos.

### 0.2 Premissas registradas

| id | Premissa | Origem | Quem confirma |
|---|---|---|---|
| PR-1 | A Olist é a controladora dos dados. O time FIAP age como operador de um sandbox acadêmico. No piloto, a divisão de papéis (controlador, operador, suboperador) precisa ser formalizada em contrato. | Design, "Governança, segurança e LGPD" | Jurídico da Olist |
| PR-2 | O ambiente atual é `sandbox`/`demo`, com o `Database_Olist/` somente leitura. Esse dataset é público e já vem pseudonimizado pela Olist. Ainda assim, a Plataforma o trata como dado pessoal de terceiros, porque `customer_unique_id`, CEP e cidade permitem inferência quando cruzados. | Regras comuns do time, Req 21.7 | Encarregado |
| PR-3 | A Plataforma **não envia mensagem ao cliente**. O seller faz o contato fora dela (Req 21.3, 23.5, 48.9). Por isso não existe canal de saída que o tratamento precise proteger. | Req 2.5, 21.3 | Product-owner |
| PR-4 | O Opt_In vem de Dados_Sinteticos (`sinteticos_optin`). Não existe consentimento real no sandbox. Antes do piloto, a Olist precisa indicar a fonte do consentimento real. | Req 21.3, Premissas da spec | Encarregado, product-owner |
| PR-5 | O `cliente_pseudo` é dado pessoal pseudonimizado, e não anonimizado, porque o `PSEUDONIMO_CHAVE` e o próprio dataset permitem reverter ou cruzar (seção 5.3). | Req 47.11 | Encarregado |
| PR-6 | Prazos de retenção, limite de taxa e prazos de comunicação seguem `<definir>`. Ver seção 4.3 para o comportamento proposto enquanto estão nulos. | Req 47.3, 47.6, 47.9 | Encarregado |

### 0.3 Vocabulário

- **Titular**: pessoa a quem os dados se referem, identificada na Plataforma por `cliente_pseudo` (Req glossário).
- **`cliente_pseudo`**: `cp1_` mais 32 hexadecimais, calculado por HMAC-SHA256 de `customer_unique_id` com `PSEUDONIMO_CHAVE` do Cofre_Segredos (decisão A, `docs/decisoes/sprint-0-pendencias-contrato.md`, item #193-P12).
- **Data_Referencia**: data única de referência de todo cálculo temporal. Prazos de retenção contam a partir dela, e nunca da data atual (Req 47.3).

## 1. Inventário de dados pessoais tratados

| Categoria | Campos | Onde entra | Onde pode chegar |
|---|---|---|---|
| Identificadores do cliente | `customer_id`, `customer_unique_id` | `customers` (CSV) | Nunca ao Gateway_LLM (Req 21.7, Property 2) |
| Localização do cliente | `customer_zip_code_prefix`, `customer_city`, `customer_state` | `customers`, `geolocation` | CEP e cidade nunca ao Gateway_LLM. A UF entra em agregados |
| Texto livre do cliente | `review_comment_title`, `review_comment_message`, mensagens | `order_reviews`, `sinteticos_mensagem` | Só mascarado e só em fluxo `dado_sensivel` com Perfil_Local ou Modo_Simulado (Req 11.9, 11.12, 35.5, 35.6) |
| Pseudônimo | `cliente_pseudo` | `caso_review`, `grupo_reativacao`, `reativacao_mensagem`, `opt_out`, Cards, sinais, log | Painel (só o seller dono do caso). Ver restrição para perfil não local na seção 7.3 |
| Identificadores de pedido | `order_id` | Todas as tabelas de pedido, `caso_review` | Painel. É um quase identificador: cruza com o dataset (seção 5.3) |
| Dados de usuário da Plataforma | `usuario_id`, `papel`, `seller_id`, `responsavel` | `acao_registrada`, `log_estruturado`, `config_versao`, `pdca_checkpoint`, `analise_humana`, `juridico_fila` | Painel (Administrador). Em `GET /v1/log`, o seller vê só as entradas das próprias requisições (tarefa 21.5). Nunca ao Gateway_LLM (ADR-004, seção 6) |
| Dados do seller | `seller_id`, CEP e cidade do seller, preços, categoria | `sellers`, `order_items`, `rascunho_cadastro`, `interesse_mercado` | Gateway_LLM só em campos de negócio sem identificação pessoal. **[VALIDAR]** se algum seller é pessoa física |
| Consentimento | `opt_in`, `validade`, `opt_out` | `sinteticos_optin`, `opt_out` | Só leitura via `v_politica_contato` (Req 21.3) |

**[VALIDAR]** com o encarregado: o texto livre de avaliação pode conter, por descuido do cliente, dado pessoal sensível (art. 5º, II, da LGPD), por exemplo saúde. O Mascarador_PII remove identificadores diretos (Req 11.9), mas não classifica esse tipo de conteúdo. O time propõe tratar todo texto de avaliação como potencialmente sensível, mantê-lo em Perfil_Local e fora da retenção longa.

## 2. Papéis e responsabilidades

| Papel | Quem (papel no time) | Responsabilidade neste documento |
|---|---|---|
| Controlador | Olist | Decide finalidade e base legal. Responde ao Titular e à ANPD |
| Encarregado de dados | `<definir>` (indicado pela Olist) | Valida ROPA, bases legais, prazos e RIPD. Recebe incidentes |
| Dono do documento | `seguranca-lgpd` | Mantém ROPA, retenção, procedimento, plano de incidentes, registro de transferência e roteiro de RIPD |
| Dono do produto | `product-owner` | Responde pela finalidade de cada fluxo e pelas decisões D9 e F-D* que tocam dados |
| Implementação dos controles | `dev-backend` (retenção, eliminação, rate limit, log), `engenheiro-ia` (mascaramento, pseudônimo, Gateway_LLM, Cofre) | Código dos controles citados |
| Verificação | `qa-testes` | Testes de propriedade e de exemplo citados |
| Administrador da Plataforma | Papel `administrador` (ADR-004) | Executa a eliminação do Titular e liga ou desliga `ia_habilitada` |

## 3. Registro das operações de tratamento (ROPA, Req 47.1)

A base legal abaixo é **proposta pelo time** e parte do design principal (seção "ROPA resumida por fluxo"). O encarregado da Olist decide a base final **[VALIDAR]**. O prazo de retenção de cada fluxo está na seção 4.

### 3.1 Fluxos, finalidade e base legal proposta

| id | Fluxo | Finalidade | Base legal proposta (LGPD, art. 7º) | Categorias de dados | Titulares | Responsável (papel) | Status |
|---|---|---|---|---|---|---|---|
| F-01 | Benchmark e frete do Amigão | Apoiar a precificação do seller | Legítimo interesse (IX) | Pedidos e itens agregados por categoria e UF. Sem dado de cliente (Req 21.6) | Nenhum titular direto. Sellers como usuários | `product-owner`, com o encarregado | **[VALIDAR]** |
| F-02 | Mercado | Indicar oportunidades ao assinante do Olist Plus | Execução de contrato (V) | Agregados por categoria e UF, perfil do seller | Sellers | `product-owner` | **[VALIDAR]** |
| F-03 | Reviews + Alertas (atrasos e avaliações) | Tratar atrasos e avaliações para proteger a reputação do seller | Legítimo interesse (IX) | Pedido, `order_id`, `cliente_pseudo`, texto de avaliação com identificadores removidos | Clientes finais | `seguranca-lgpd`, com o atendimento | **[VALIDAR]** |
| F-04 | Reativação | Sugerir ao seller um contato com cliente que deu Opt_In | Consentimento (I), via Opt_In | `cliente_pseudo`, categoria, janela, Opt_In, opt-out | Clientes finais | `seguranca-lgpd` | **[VALIDAR]** |
| F-05 | Grupo_Controle e medição | Medir o ganho incremental da reativação | Legítimo interesse (IX) | `cliente_pseudo`, grupo, período (`versao_regra`, `proporcao_controle`, `segredo_id`), Data_Referencia. Desfechos (entrega, compra, opt-out) sem coluna própria: a macro `v_metricas_agente` os deriva por `cliente_pseudo` de `reativacao_mensagem`, `orders` e `opt_out`, na janela de 90 dias cortada na Data_Referencia (tarefa 21.1, MA-P11). Clique sem fonte (`sem_fonte`, MA-P12) | Clientes finais | `product-owner` | **[VALIDAR]**. Tabela `grupo_reativacao`: retenção pela chave `retencao_dias.grupo_reativacao`, prazo `<definir>`; a eliminação do Titular anonimiza por `cliente_pseudo` (seção 4.2). Saída da medição (`GET /v1/metricas`, só Administrador): só agregados por grupo e período, sem `cliente_pseudo` e sem `segredo_id` (ML-P8). Grupo com menos de `limites.amostra_minima` clientes (padrão 30) tem os desfechos suprimidos com `amostra_baixa` (MA-P15). O limiar precisa do aceite do encarregado |
| F-06 | Log_Estruturado | Auditoria, segurança e reconstituição de decisões | Legítimo interesse (IX) e cumprimento de obrigação de prestação de contas | Prompt e resposta mascarados, ação, ator (`usuario_id`), `cliente_pseudo`, autoria da requisição (`papel` e `seller_id` de quem a fez, tarefa 21.5). Metadados das chamadas ao Gateway_LLM (`llm_chamada`, `llm_fallback`, `llm_degradacao`, `llm_saida_descartada`, `llm_orcamento_alerta`): agente, subagente, perfil, provedor, modelo, referência do prompt (id e versão), tokens, latência, motivo, nomes das regras violadas, `rascunho_id` e Data_Referencia. Esses eventos não trazem texto de prompt, de resposta, de cliente nem `cliente_pseudo` (tarefas 8.8 e 21.2, ML-P11) | Clientes finais, usuários da Plataforma | `seguranca-lgpd` | **[VALIDAR]**. Acesso por `GET /v1/log` (Req 22.14, 22.15): o Administrador vê todas as entradas e o `cliente_pseudo` (Req 38.9). O seller vê só as entradas cuja autoria é ele, sem as de Grupo_Controle, com `cliente_pseudo` e padrões de PII trocados por `<mascarado>`. Os eventos do Gateway_LLM são gravados pelo `LogEstruturado` (tarefa 21.2) e herdam a autoria da requisição que os causou; os de fora de uma requisição da API_Painel (Agendador, varredura) ficam sem autoria, como as demais entradas sem autoria, e só o Administrador os vê. `prompt`, `resposta`, `detalhes` e `entrada_hash` nunca saem na rota. Os metadados do Gateway alimentam `v_metricas_llm` e o Orcamento_LLM (Req 34.1, 34.7), e a saída é só agregada por agente, mês e perfil. A autoria vive na entrada e segue o prazo de `log_estruturado` (seção 4.2). Quando o log for para o DuckDB, a coluna de autoria precisa entrar no expurgo; ela não tem `cliente_pseudo` e fica fora da anonimização do Titular |
| F-07 | Chat_Agente | Responder dúvidas do seller | Execução de contrato (V) | Mensagem do seller, mascarada | Sellers | `product-owner` | **[VALIDAR]** |
| F-08 | Ações do seller e do Administrador | Registrar quem decidiu o quê (Req 2.9, 23.5, 44.10) | Legítimo interesse (IX) e execução de contrato (V) | `usuario_id`, papel, ação, alvo, data | Usuários da Plataforma | `dev-backend`, `seguranca-lgpd` | **[VALIDAR]**. Fluxo acrescentado por este documento: o design principal não o lista |
| F-09 | Expurgo e eliminação | Cumprir retenção e pedidos do Titular (Req 47.3, 47.4) | Cumprimento de obrigação legal (II) e exercício de direitos (art. 18) | `cliente_pseudo`, contagens por tabela | Clientes finais | `seguranca-lgpd` | **[VALIDAR]**. Fluxo acrescentado por este documento |

**Pontos para o encarregado decidir, sem pressupor resposta:**

1. **Legítimo interesse (F-03, F-05, F-06).** Exige teste de proporcionalidade (avaliação do legítimo interesse) com a Olist. O time não o elaborou.
2. **Consentimento (F-04).** Só vale se a Olist tiver consentimento específico para esta finalidade. No sandbox o Opt_In é sintético (PR-4).
3. **Ações automatizadas.** Nenhum agente decide sozinho nada que afete o Titular: o contato é sempre ação humana do seller e o N3 é proibido (Req 48.9). O direito de revisão do art. 20 fica atendido pela trilha e pelas `decisoes` do Card (Req 48.3), **[VALIDAR]** se isso basta.
4. **Crianças e adolescentes.** O dataset não traz idade. A Plataforma não consegue excluir menores. **[VALIDAR]**.

### 3.2 Fluxos que enviam dados ao Gateway_LLM

Só o texto e os campos abaixo podem sair para um provedor de LLM. Tudo passa pelo Mascarador_PII antes (Req 11.8, Property 2).

| Fluxo | Subagente_IA | Classificação | Perfil permitido | O que sai |
|---|---|---|---|---|
| F-01 | Amigão S6 (Explicador_Amigao) | normal | Qualquer perfil | Valores já calculados por SQL e REGRA, sem dado de cliente |
| F-02 | Mercado (explicação do ranking) | normal | Qualquer perfil | Agregados por categoria e UF |
| F-03 | Reviews S3 (Classificador) e S6 (Redator_Review) | `dado_sensivel` (D9) | **Só Perfil_Local ou Modo_Simulado** (Property 41, Req 35.6) | Texto de avaliação com identificadores removidos |
| F-04 | Reativação S5 (Redator_Mensagem) | normal | Qualquer perfil | Contexto mascarado. **Proposta:** sem `cliente_pseudo` em perfil não local (seção 7.3) |
| F-07 | Chat_Agente | `dado_sensivel` (provisório, D9 em aberto: `decisoes-agentes.md`, 8.2) | **Só Perfil_Local ou Modo_Simulado** | Pergunta do seller, mascarada, com limite de 1.000 caracteres |

## 4. Política de retenção (Req 47.3, 47.11)

### 4.1 Regras

1. Cada tabela com dado pessoal, `cliente_pseudo` ou dado de usuário tem prazo `retencao_dias` na Configuracao_Global, em dias contados da Data_Referencia (nunca da data atual).
2. A rotina de expurgo roda no agendador diário. Ela registra no Log_Estruturado a tabela, a quantidade removida e a Data_Referencia (Req 47.3). É o único caminho, junto com a anonimização do Titular, que reescreve o log (Req 47.5).
3. Os prazos são **`<definir>`** com o encarregado e são Parametros_Calibraveis, revisados no PDCA mensal.
4. O contrato do Esquema (tarefa 2.5, branch `task/principal-2.5-aplicar-nos-contratos-os-itens-agora-pendente`) já traz `retencao_dias` na Configuracao_Global, com `null` igual a "a definir", para quatro tabelas. As demais tabelas da lista abaixo precisam entrar no mesmo objeto (pendência PEND-2).

### 4.2 Retenção por tabela

Legenda da coluna "Chave `retencao_dias`": **contrato** = já existe no contrato da 2.5. **proposta** = falta no contrato e vira pedido ao `arquiteto-python`. **n/a** = fora da rotina.

| Tabela | Dado pessoal ou pseudônimo | Chave `retencao_dias` | Prazo | Ação ao vencer | Observação |
|---|---|---|---|---|---|
| `customers`, `orders`, `order_items`, `order_payments`, `order_reviews`, `products`, `sellers`, `geolocation` | Sim (dataset de entrada, já pseudonimizado pela Olist) | n/a | Definido pela Olist, fora da Plataforma | Nenhuma. O `Database_Olist/` é somente leitura | O DuckDB é recriado a cada Carga_CSV (Property 32) e não é versionado (`.gitignore`). A eliminação do dado de origem é processo da Olist |
| `log_estruturado` | Sim (`cliente_pseudo`, ator, prompt e resposta mascarados) | contrato | `<definir>` | Expurgo por data. Ver restrição abaixo | A rotina é a única que remove entradas (Req 47.5) |
| `caso_review` | Sim (`cliente_pseudo`, `order_id`) | contrato | `<definir>` | Expurgo | |
| `grupo_reativacao` | Sim (`cliente_pseudo`) | contrato (`retencao_dias.grupo_reativacao`) | `<definir>` | Expurgo pela coluna `data_referencia` (DATE, Data_Referencia da primeira atribuição no período). O dia do corte não vence. Expirar uma atribuição não grava bloqueio | Na rotina desde a tarefa 19.3 (`EspecTabela` em `src/olist/dados/retencao.py`). A eliminação do Titular anonimiza por `cliente_pseudo`, trocando-o por `anon_<32 hex>` (aceito pelo CHECK da migração 007) em todos os períodos, e grava o bloqueio sem identificação quando o Titular existe na tabela. Os desfechos não têm coluna: são derivados na leitura por `v_metricas_agente` (tarefa 21.1, MA-P11), então a eliminação e o expurgo das tabelas de origem já os removem |
| `reativacao_mensagem` | Sim (`cliente_pseudo`, `texto_aprovado` já validado pelo S6, sem PII) | contrato (`retencao_dias.reativacao_mensagem`) | `<definir>` | Expurgo pela coluna `data_referencia` (DATE, Data_Referencia do Card). O dia do corte não vence | Desde a tarefa 20.3 (migração 008). A eliminação do Titular troca o pseudônimo por `anon_<32 hex>`, anula `texto_aprovado` e grava o bloqueio sem identificação. O Grupo_Controle nunca tem linha aqui |
| `opt_out` | Sim (`cliente_pseudo`) | contrato | `<definir>` | **Ver 4.4: o bloqueio não pode sumir** | O pedido do Titular precisa continuar valendo |
| `feedback` | Indireto (`card_id`) | proposta | `<definir>` | Expurgo | A eliminação do Titular já o inclui (OpenAPI 2.5) |
| `card_estado` | Sim (`conteudo` pode trazer `cliente_pseudo` e texto) | proposta | `<definir>` | Expurgo ou anonimização do conteúdo | **Lacuna:** a eliminação do OpenAPI 2.5 não lista esta tabela (PEND-3) |
| `acao_registrada` | Sim (`ator`, `resposta` com conteúdo do Card) | proposta | `<definir>` | Expurgo | Mesma lacuna da `card_estado` (PEND-3) |
| `juridico_fila` | Indireto (`caso_id`, `responsavel`) | proposta | `<definir>` | Expurgo | Liga-se ao `caso_review` |
| `analise_humana` | Dado de usuário (`responsavel`) | proposta | `<definir>` | Expurgo | O sinal `padrao_recorrente` não traz cliente |
| `config_versao` | Dado de usuário (`responsavel`) | proposta | `<definir>` | Expurgo ou manter por auditoria **[VALIDAR]** | Histórico de configuração serve à auditoria (Req 22.8, 30.8) |
| `pdca_checkpoint` | Dado de usuário (`responsavel` do checkpoint e de cada parâmetro revisado: o `usuario_id` do Administrador). O `retrato` só tem agregados (indicadores, métricas por agente, contagens do viés de concentração e caminhos de sinais), sem `cliente_pseudo`, `order_id` nem `seller_id`. Os textos Plan, Do, Check e Act e o `novo_valor` em texto passam pelos padrões de PII e são recusados com `pii_no_texto` | proposta | `<definir>` | Manter por auditoria do PDCA (Req 22.4, 22.12, 7.8), sem expurgo enquanto o prazo é `<definir>` **[VALIDAR]** | Tabela do Estado (migração 011, tarefa 21.4). Uma linha por mês, persiste entre cargas. Fora da eliminação do Titular: não há linha nem coluna por pessoa. O `responsavel` é dado de usuário da Plataforma, como em `config_versao` (premissa PD-P10 em `docs/decisoes/pdca-checkpoint.md`) |
| `rascunho_cadastro`, `interesse_mercado`, `relatorio_semanal` | Dado de seller (`seller_id`) | proposta | `<definir>` | Expurgo | Sem dado de cliente |
| `rota_pedido`, `qualidade_*`, `categoria_canonica` | Não (`order_id` como quase identificador em `rota_pedido`) | n/a | Reconstruídas a cada carga | Recriação | Sem rotina própria |
| `indicador_snapshot` | Não. Só agregados por período e indicador (`n`, `valor`, `motivo`, base e meta), sem `cliente_pseudo`, `order_id` nem `seller_id`. Indicador contado por cliente, pedido ou caso com população de 1 a `limites.amostra_minima − 1` sai com `valor` nulo e `amostra_baixa` (IN-P6) | proposta | `<definir>` | Expurgo ou manter por auditoria do PDCA **[VALIDAR]** | Tabela do Estado (migração 010, tarefa 21.3). Persiste entre cargas e não é recriada. Fora da eliminação do Titular: não há linha por pessoa, e o snapshot já gravado não muda depois de um pedido de eliminação (dado agregado, art. 12, **[VALIDAR]**). Os indicadores de seller (`assinantes_ativos`, `retencao_assinantes`, `herfindahl_sellers`) não têm supressão e só saem em `GET /v1/indicadores`, que é só do Administrador. Se algum dia chegarem a um seller, a supressão passa a valer para eles, porque seller pode ser pessoa natural (MEI) e `retencao_assinantes` com `n = 1` revela a saída de um seller |
| `sinteticos_*` | Sintético (`origem = 'sintetico'`), com `customer_unique_id` em `sinteticos_optin` e `sinteticos_canal` | n/a | Vive em `config/sinteticos.yaml` | Substituição por consentimento real no piloto | Antes do piloto, trocar por fonte real (PR-4) |

### 4.3 Comportamento proposto enquanto o prazo é `null`

O contrato da 2.5 deixa em aberto o que a rotina faz sem prazo. **Proposta da `seguranca-lgpd`** (o `dev-backend` confirma na tarefa 9.7 e o usuário confirma por ser regra de falha):

| Ambiente (`OLIST_AMBIENTE`) | Prazo nulo |
|---|---|
| `demo`, `sandbox` | Sem expurgo automático. O Console_Admin mostra "a definir". O agendador registra no log um aviso por tabela com prazo nulo |
| `piloto`, `expansao` | O processo **não sobe** se alguma tabela com dado de cliente tiver prazo nulo (falha fechada, igual à trava do ADR-004, seção 5) |

Justificativa: guardar sem prazo definido é o oposto do que o Req 47.3 pede. No sandbox o dado é público, e no piloto não há dado real sem prazo aprovado.

### 4.4 Conflito entre retenção e bloqueio de contato

Se o registro de `opt_out` for expurgado no prazo, o cliente que pediu para não ser contatado volta à fila da Reativação. O design já trata o caso na eliminação do Titular, que preserva o opt-out como bloqueio sem identificação (hash do pseudônimo anterior). **Proposta:** aplicar a mesma preservação ao expurgo por prazo, e nunca remover o bloqueio. **[VALIDAR]** com o encarregado a base legal para manter esse bloqueio (finalidade: respeitar o pedido do Titular).

### 4.5 Log_Estruturado: expurgo versus auditoria

O prazo do log precisa equilibrar auditoria (reconstituir decisões, Req 22.8) e minimização. O time propõe que o log mantenha o `cliente_pseudo` só pelo prazo `log_estruturado` e que entradas de configuração e de ação (sem Titular) possam ter prazo maior. Isso exige **dois prazos** no log, o que o contrato da 2.5 não prevê (PEND-2). **[VALIDAR]**.

## 5. Direitos do Titular (Req 47.4, 47.11)

### 5.1 Como o pedido chega

O Titular não usa a Plataforma. Ele fala com a Olist pelo canal de atendimento ao Titular (`<definir>`, **[VALIDAR]**). A Olist verifica a identidade e encaminha o pedido ao Administrador da Plataforma. O seller não recebe nem atende pedido de Titular pela Plataforma.

### 5.2 Direitos, resposta da Plataforma e situação

Os direitos seguem o art. 18 da LGPD. A coluna "Situação" diz o que existe hoje.

| Direito | Como a Plataforma atende | Situação |
|---|---|---|
| Confirmação e acesso | O Administrador localiza os registros do `cliente_pseudo` por leitura restrita ao Administrador (design, "Retenção, expurgo e direitos do Titular") | **Sem rota no OpenAPI.** Só a eliminação existe (PEND-1) |
| Correção | Os dados vêm do dataset da Olist. A correção é feita na origem pela Olist. A Plataforma recalcula na carga seguinte | Processo da Olist. Sem controle na Plataforma |
| Anonimização, bloqueio ou eliminação | `POST /v1/admin/titulares/{cliente_pseudo}/eliminacao`, só Administrador (contrato 2.5, `operationId: eliminar_titular`) | Contrato definido. Implementação na tarefa 9.7. Lacunas em 5.4 |
| Portabilidade | Exportação dos registros do `cliente_pseudo` em formato estruturado | **Não prevista.** Depende de regulamentação e de decisão da Olist **[VALIDAR]** |
| Informação sobre compartilhamento | A seção 7 lista os perfis de LLM e as regiões. Nenhum dado de cliente é compartilhado com outro agente (Req 21.5) | Documentado aqui |
| Oposição e revogação do consentimento | `registrar_pedido_opt_out` na área Reativação e na área Reviews + Alertas (Req 21.4, 21.8, 21.9). Bloqueia novas sugestões (Property 50) | Contrato e telas previstos |
| Revisão de decisão automatizada (art. 20) | Os agentes só sugerem. A decisão é do seller e fica no log. O Card mostra a regra, o valor e o limiar (Req 48.3) | **[VALIDAR]** se atende |

### 5.3 Procedimento de eliminação, passo a passo

1. **Receber.** A Olist abre o pedido e registra o protocolo. Prazo de resposta ao Titular: `<definir>` **[VALIDAR]** (o jurídico confirma o prazo do art. 19 da LGPD).
2. **Obter o `cliente_pseudo`.** A Olist informa o `customer_unique_id` do Titular ao Administrador, por canal interno. O Administrador calcula o pseudônimo com o mesmo HMAC e a chave `PSEUDONIMO_CHAVE`, sem digitar a chave. **Falta a ferramenta:** não existe rota nem script para isso, e ele não pode expor a chave nem o pseudônimo em tela comum (PEND-1).
3. **Eliminar.** O Administrador chama a rota de eliminação. A rotina troca o `cliente_pseudo` por valor aleatório descartável e apaga campos de texto em `caso_review`, `grupo_reativacao`, `reativacao_mensagem` (`texto_aprovado`), `opt_out`, `feedback` e no Log_Estruturado (OpenAPI 2.5).
4. **Preservar o bloqueio.** O opt-out fica como bloqueio sem identificação (hash do pseudônimo anterior), para o cliente não voltar à fila (seção 4.4).
5. **Registrar.** A operação grava no log quem pediu, quando (Data_Referencia) e quantos registros mudaram por tabela, **sem o pseudônimo em claro**. A resposta traz as contagens e também não o repete.
6. **Repetir é seguro.** A segunda chamada devolve 200 com contagens zero. A API não devolve 404, para não distinguir "nunca existiu" de "já eliminado".
7. **Responder ao Titular.** A Olist responde com o texto aprovado pelo encarregado. A Plataforma não envia nada ao Titular.

### 5.4 Limites e lacunas da eliminação

Estes pontos precisam de decisão. O time não os resolveu.

1. **`order_id` mantém o vínculo.** `caso_review` guarda `order_id`. Quem tem o dataset liga `order_id` a `customer_id` e a `customer_unique_id`. Trocar só o `cliente_pseudo` não impede a reidentificação por esse caminho. Opções: (a) apagar ou substituir `order_id` no registro anonimizado, (b) aceitar o vínculo porque o dado de origem fica com a Olist e não sai dela, (c) eliminar também o pedido na origem. A escolha é do encarregado e do `arquiteto-python` (PEND-4).
2. **Tabelas fora da lista.** `card_estado.conteudo` e `acao_registrada.resposta` carregam o conteúdo dos Cards, com `cliente_pseudo` e texto. Elas não estão na lista de tabelas da eliminação (PEND-3).
3. **O pseudônimo aparece na URL.** A rota recebe o `cliente_pseudo` no caminho. Logs de acesso de servidor e de proxy registram o caminho. Isso grava o pseudônimo em claro fora do Log_Estruturado. Controle proposto: mascarar o segmento no log de acesso (PEND-5). Ver T-10, vetor a, em `ameacas.md`.
4. **Backups e cópias.** O DuckDB é recriado a cada carga e não é versionado. Qualquer cópia ou backup feito fora desse ciclo fica fora da rotina. A política de backup é `<definir>` **[VALIDAR]**.
5. **Rotação da chave.** Trocar `PSEUDONIMO_CHAVE` muda todos os pseudônimos e exige reprocessar os registros. É pendência do piloto (tarefa 11.2). Antes dela, pedidos feitos após a rotação não encontram os registros antigos.
6. **O hash do opt-out.** O hash do pseudônimo anterior continua sendo identificador estável. **[VALIDAR]** se ele permanece como dado pessoal sujeito ao art. 18.

## 6. Plano de resposta a incidentes (Req 47.9)

Responsável, canal e prazo seguem **`<definir>`**, a validar com o encarregado de dados da Olist. O time não os escolheu.

### 6.1 Papéis

| Função | Quem | Observação |
|---|---|---|
| Quem detecta | Monitoria do Log_Estruturado (tentativas `ACESSO_NEGADO`, rajadas de `LIMITE_EXCEDIDO`, `segredo_em_configuracao`, falhas de guardrail de PII), CI com gitleaks, relatório de `bandit` e `pip-audit`, relato de usuário | Alertas automáticos ainda não existem. Dependem das tarefas 9.4 e 10.9 |
| Quem decide a contenção | `seguranca-lgpd`, junto com o `<definir>` (encarregado) | Decisão registrada no log |
| Quem executa a contenção técnica | Administrador da Plataforma, com apoio do `dev-backend` e do `engenheiro-ia` | |
| Quem comunica | `<definir>` (a lei atribui a comunicação à ANPD e ao Titular ao controlador, com o encarregado) | |
| Canal de comunicação | `<definir>` | |
| Prazo de comunicação | `<definir>`. **Referência para o jurídico confirmar, sem valor de decisão deste documento:** a Resolução CD/ANPD nº 15/2024 fixa 3 dias úteis a contar do conhecimento de que o incidente afetou dados pessoais ([ANPD](https://www.gov.br/anpd/pt-br/assuntos/noticias/anpd-aprova-o-regulamento-de-comunicacao-de-incidente-de-seguranca), [resumo em Migalhas](https://www.migalhas.com.br/depeso/408328/implementacao-da-comunicacao-de-incidente-de-seguranca)) | **[VALIDAR]** com o jurídico |

### 6.2 Classificação provisória

A tabela é uma proposta do time para o encarregado ajustar.

| Nível | Exemplos | Resposta |
|---|---|---|
| Crítico | PII em claro enviada a perfil não local. Segredo vazado. Acesso de Administrador por pessoa não autorizada. Adulteração do Log_Estruturado | Contenção imediata (6.3) e avaliação de comunicação |
| Alto | Falha repetida de guardrail de PII. Eliminação do Titular falhou. Rate limit ausente em produção | Contenção do agente afetado e correção prioritária |
| Médio | Pico de `ACESSO_NEGADO` sem acesso indevido. Dependência com vulnerabilidade conhecida | Correção no ciclo normal, registro no PDCA |
| Baixo | Alerta sem impacto confirmado | Registro |

### 6.3 Passos mínimos

1. **Conter.** Conforme a causa:
   - qualquer vazamento por LLM: `ia_habilitada = false` na Configuracao_Global (Req 47.7). Os Cards passam a Texto_Padrao, e a mudança grava responsável e valor anterior;
   - agente específico: desabilitar o agente (`habilitado = false`);
   - perfil de provedor específico: tirar o perfil da Cadeia_Fallback;
   - segredo exposto: revogar a chave no provedor e substituir o valor no ambiente (o Cofre_Segredos lê variável de ambiente, D10);
   - `PSEUDONIMO_CHAVE` exposta: tratar como incidente crítico. A rotação exige reprocessar registros (seção 5.4, item 5);
   - credencial de Administrador: trocar o modo de autenticação e invalidar a sessão (no sandbox, parar o servidor).
2. **Preservar.** Copiar o Log_Estruturado e os logs de acesso antes de qualquer expurgo. Suspender a rotina de retenção enquanto durar a apuração. Não apagar nada.
3. **Avaliar.** Quais dados, de quantos Titulares, por quanto tempo, com que probabilidade de dano. Usar o inventário da seção 1 e as ameaças de `ameacas.md`.
4. **Comunicar.** Responsável, canal e prazo de 6.1, a partir da decisão do encarregado.
5. **Registrar.** Preencher o registro de incidente (6.4) e levar o aprendizado ao próximo checkpoint PDCA (Req 22.4).
6. **Corrigir e testar.** Todo incidente gera um teste que o reproduz, na área do dono da correção.

### 6.4 Registro de incidente (modelo)

| Campo | Conteúdo |
|---|---|
| Identificador | `INC-<AAAA>-<nn>` |
| Data de conhecimento (Data_Referencia e hora real) | |
| Descrição, sem PII e sem segredo | |
| Dados e quantidade de Titulares afetados | |
| Causa raiz | |
| Contenção aplicada e hora | |
| Decisão de comunicar (sim ou não, por quem, por quê) | |
| Comunicação à ANPD e aos Titulares (data, canal) | |
| Correção e teste criado | |
| Aprendizado levado ao PDCA | |

### 6.5 Antes do piloto

Fazer um exercício de mesa com o cenário "PII chegou a um perfil não local" e um com "segredo vazou no repositório". Resultado registrado no PDCA. **[VALIDAR]** quem participa pela Olist.

## 7. Transferência internacional por Perfil_LLM não local (Req 47.8)

### 7.1 Regra

Cada Perfil_LLM não local traz `regiao_processamento`, informada pelo provedor (contrato 2.5, `perfil_llm.json`). O Serviço de Configuração compara a região com uma tabela de regiões do Brasil e marca como **transferência internacional** a região que não é do Brasil. Região não encontrada na tabela, ou `regiao-a-definir`, também conta como transferência internacional (regra conservadora do contrato da 2.5). O Console_Admin mostra a região e o aviso.

A tabela de regiões do Brasil é da `seguranca-lgpd`, com o `engenheiro-ia` (README do contrato, premissa 3). Proposta inicial, a confirmar com cada provedor: `br`, `sa-east-1` (AWS), `brazilsouth` (Azure), `southamerica-east1` (Google Cloud). O time não verificou a documentação de cada provedor. **[VALIDAR]** na criação de cada perfil.

### 7.2 Registro

| Perfil (`id`) | Provedor | `local` | `regiao_processamento` | Transferência internacional | Mecanismo legal (LGPD, art. 33) | RIPD cobre | Fluxos permitidos |
|---|---|---|---|---|---|---|---|
| `simulado-padrao` | simulado | Sim | n/a | Não | n/a | n/a | Todos, inclusive `dado_sensivel` |
| Exemplo do design: `ollama-local` | ollama | Sim | n/a (loopback) | Não | n/a | n/a | Todos, inclusive `dado_sensivel` |
| Exemplo do design: `openai-gpt` | openai | Não | `regiao-a-definir` | **Sim (presumida)** | `<definir>` | Não | Só fluxos `normal` (F-01, F-02, F-04, F-07) |
| Perfil futuro: `anthropic`, `gemini`, `azure_openai`, `bedrock`, `openai_compativel` | | Não | `<definir>` | A apurar | `<definir>` | Não | Só fluxos `normal` |

Hoje só o `simulado-padrao` existe em `config/perfis_llm.yaml`. As linhas de exemplo ficam aqui para a primeira ativação de perfil externo já partir de um registro. Cada nova linha entra no mesmo PR que cria o perfil.

### 7.3 Controles que valem para todo perfil não local

1. **Nunca `dado_sensivel`.** Fluxo `dado_sensivel` com perfil não local é rejeitado com `perfil_externo_nao_permitido` (Property 41, Req 35.6).
2. **Só texto mascarado** (Property 2). Segredo e identidade do usuário nunca vão ao prompt (ADR-004, seção 6).
3. **Proposta, sem decisão:** o Gateway_LLM não inclui `cliente_pseudo` no prompt enviado a perfil não local, porque o pseudônimo continua sendo dado pessoal e a transferência o levaria para fora do Brasil sem necessidade. O Property 2 hoje aceita `cliente_pseudo` no payload. A mudança exige decisão do `engenheiro-ia` e do `arquiteto-python` (PEND-6).
4. **Em ambiente `piloto`,** ativar perfil não local exige o RIPD aprovado (seção 8). Sem ele, a configuração é rejeitada com `ripd_ausente`.
5. **Mecanismo de transferência** (cláusulas, adequação ou outra base do art. 33) e contrato com o provedor: `<definir>` com o jurídico da Olist **[VALIDAR]**. Sem esse registro preenchido, o perfil não é ativado em `piloto`.
6. **Retenção no provedor.** Se o provedor guarda prompts para treino ou monitoramento, isso precisa constar do registro e ser desligado por contrato quando possível. O time não verificou os termos de nenhum provedor.

## 8. Roteiro de RIPD para o ambiente `piloto` (Req 47.10)

### 8.1 Regra

Enquanto `OLIST_AMBIENTE = piloto`, a Plataforma exige RIPD **registrado e aprovado** antes de habilitar qualquer Perfil_LLM não local. Sem ele, a ativação é rejeitada com o motivo `ripd_ausente` (design principal, "Interruptor global da IA e perfis externos"). Em `sandbox` e `demo` a regra não se aplica, porque o dado é o dataset público e o provedor padrão é o simulado.

### 8.2 Registro (lido pelo Serviço de Configuração)

O Serviço de Configuração consulta o bloco abaixo (regra cruzada de validação, tarefa 7.2, `dev-backend`). A mudança de `status` exige PR revisado pelo encarregado e por `seguranca-lgpd`.

```yaml
ripd:
  status: ausente        # ausente | em_elaboracao | em_revisao | aprovado
  versao: null
  aprovado_por: null     # papel do encarregado, sem nome de pessoa
  data_referencia_aprovacao: null
  perfis_cobertos: []    # ids de Perfil_LLM não local cobertos pelo RIPD aprovado
  documento: null        # caminho do RIPD completo, fora deste arquivo se tiver PII
  proxima_revisao: null
```

Proposta de regra de leitura, para o `dev-backend` confirmar: o perfil não local só ativa em `piloto` se `status = aprovado` e o `id` do perfil estiver em `perfis_cobertos`. Qualquer outra leitura (arquivo ausente, bloco malformado, `status` desconhecido) conta como `ausente`, o que falha de forma fechada.

### 8.3 Roteiro de elaboração

| Passo | Atividade | Responsável | Insumo |
|---|---|---|---|
| 1 | Definir escopo: quais fluxos e perfis o RIPD cobre | `seguranca-lgpd`, `product-owner` | Seções 3 e 7 |
| 2 | Descrever o tratamento: tipos de dados, volume, origem, fluxo ao provedor, retenção | `seguranca-lgpd`, `engenheiro-ia` | Seções 1, 3.2 e 4 |
| 3 | Avaliar necessidade e proporcionalidade, e a base legal de cada fluxo | Encarregado, `product-owner` | Seção 3.1 |
| 4 | Identificar riscos aos Titulares e avaliar probabilidade e impacto | `seguranca-lgpd`, `arquiteto-python` | `ameacas.md` |
| 5 | Descrever as medidas e salvaguardas e o risco residual | `seguranca-lgpd`, `dev-backend`, `engenheiro-ia` | Controles do `ameacas.md` e seção 9 |
| 6 | Anexar o registro de transferência internacional e o mecanismo legal | Jurídico da Olist | Seção 7 |
| 7 | Parecer do encarregado | Encarregado | Passos 1 a 6 |
| 8 | Aprovação e registro (`status = aprovado`, `perfis_cobertos`) | Controlador (Olist) | Parecer |
| 9 | Revisão periódica | `seguranca-lgpd` | Gatilhos de 8.4 |

O conteúdo mínimo segue o art. 38, parágrafo único, da LGPD: descrição dos tipos de dados, metodologia de coleta e garantia de segurança, e análise do controlador sobre medidas, salvaguardas e mitigação. **[VALIDAR]** com o jurídico se a ANPD ou a Olist exigem formato próprio.

### 8.4 Gatilhos de revisão do RIPD

- Novo Perfil_LLM não local, ou mudança de região de um perfil coberto.
- Novo fluxo que envie dado ao Gateway_LLM, ou mudança de classificação `dado_sensivel`.
- Mudança de contrato que afete campos de cliente (o `ameacas.md` é revisado junto).
- Incidente de nível crítico ou alto.
- Passagem de agente de `sandbox` para `piloto`, e de `piloto` para `expansao` (design, "Ambientes e roteiro único de piloto").

## 9. Controles técnicos que sustentam esta política

Os controles citam a tarefa que os implementa e o teste que os verifica. Situação conferida na revisão final da tarefa 23.4 ([`docs/revisoes/seguranca-lgpd.md`](../revisoes/seguranca-lgpd.md)), sobre `main` em `9e59cef`.

| Controle | Req | Tarefa | Teste | Situação (23.4) |
|---|---|---|---|---|
| Mascaramento de PII antes do Gateway_LLM | 11.8, 21.2, 21.7 | 11.1 | Property 2 em `tests/propriedades/test_privacidade.py`, `test_chat_areas.py`, `test_chat_reativacao.py` | Existe e passa |
| `cliente_pseudo` por HMAC com chave do Cofre | 11.2, 11.10, 47.11 | 11.2 | Property 3 em `tests/propriedades/test_privacidade.py` | Existe e passa. Entropia da chave: achado 9, aberto |
| Texto vazio permanece vazio | 11.11 | 11.1 | Property 4 em `tests/propriedades/test_privacidade.py` | Existe e passa |
| Retenção, expurgo e eliminação | 47.3, 47.4, 47.5, 47.11 | 9.7 | Property 65 em `tests/propriedades/test_privacidade.py`, `tests/api/test_eliminacao_estado_e2e.py` | Existe e passa. A eliminação não alcança os Cards e as ações em memória (N-01, PEND-3) |
| Opt_In antes de preparar contato, opt-out bloqueia | 21.3, 21.4, 21.8, 23.1 | 5.3, 16.5, 20.3 | Property 50 em `tests/propriedades/test_reviews_ia.py`, `test_contato_bloqueado_efeitos.py`, `test_ciclo_do_caso_contato.py` | Existe e passa |
| Dado sensível só em Perfil_Local | 35.5, 35.6 | 8.7 | Property 41 em `tests/propriedades/test_gateway_llm.py`, `tests/llm/test_gateway_dado_sensivel.py` | Existe e passa. O Chat_Agente é sempre `dado_sensivel` até a D9 |
| Segredos fora de log, resposta e configuração | 32.3, 32.4, 32.5 | 8.2, 9.4 | Property 44 em `tests/propriedades/test_consulta_log.py`, `test_teste_conexao.py`, `tests/llm/test_rede_bloqueada.py`; sonda `tests/integracao/test_revisao_seguranca_plataforma.py` | Existe e passa |
| Rate limit | 47.6 | 10.9 | `tests/api/test_limite_taxa.py` | Existe e passa. Sem limite de SSE nem de 401 (achado 38, PEND-T7) |
| Log sem operação de alteração | 47.5 | 10.9 | `tests/observabilidade/test_log_sem_alteracao.py` | Existe e passa. O log vive só em memória (N-03) |
| Interruptor `ia_habilitada` | 47.7 | 10.9, 8.10 | `tests/exemplos/test_prompt_injection.py`, `tests/api/test_admin_interruptor.py` | Existe e passa |
| Região e `ripd_ausente` | 47.8, 47.10 | 7.2, 22.1 | `tests/api/test_admin_console.py`, `tests/frontend/config.test.js` | Existe e passa |
| RBAC de todas as operações do contrato | 44.9, 44.11 | 10.6, 23.4 | `tests/api/test_autorizacao.py`, sonda `tests/integracao/test_revisao_seguranca_plataforma.py` | Existe e passa |

## 10. Pendências, decisões abertas e pedidos a outros donos

Eu não altero código nem contratos. Cada pendência abaixo vai ao dono pelo `scrum-master`. A lista completa de achados e os rascunhos de issue da revisão final estão em [`docs/revisoes/seguranca-lgpd.md`](../revisoes/seguranca-lgpd.md), seções 6 e 8. A seção 7 de lá amplia as perguntas da 10.1.

| id | Pendência | Dono | Quando | Situação (23.4) |
|---|---|---|---|---|
| PEND-1 | Rota ou script para localizar registros de um Titular (acesso) e para calcular o `cliente_pseudo` a partir de `customer_unique_id` sem expor a chave | `arquiteto-python` (contrato), `dev-backend` (9.7) | Sprint 2 | Aberta. Só a eliminação tem rota |
| PEND-2 | Acrescentar ao objeto `retencao_dias` as tabelas da seção 4.2 marcadas como "proposta" e prever dois prazos no log (com e sem Titular) | `arquiteto-python` | Antes da 9.7 | Em parte: `retencao_dias` cobre as cinco tabelas da rotina (`config/global.yaml`). As tabelas marcadas como "proposta" e os dois prazos do log seguem sem contrato |
| PEND-3 | Incluir `card_estado` e `acao_registrada` na eliminação do Titular e na retenção | `arquiteto-python`, `dev-backend` | Antes da 9.7 | Aberta: os Cards e as ações vivem em memória e ficam fora da eliminação (N-01 da 23.4) |
| PEND-4 | Decidir o que fazer com `order_id` no registro anonimizado (seção 5.4, item 1) | Encarregado, `arquiteto-python` | Antes do piloto | Aberta, decisão do encarregado. `caso_review.order_id` é anulado, mas as visões ligam o pedido ao pseudônimo (`xfail` em `tests/integracao/test_order_id_ponta_a_ponta.py:590`) |
| PEND-5 | Mascarar o `cliente_pseudo` do caminho nos logs de acesso do servidor | `dev-backend` | 10.1 e 9.7 | Aberta: log de acesso do uvicorn (N-02 da 23.4) |
| PEND-6 | Decidir se `cliente_pseudo` sai do prompt de perfil não local | `engenheiro-ia`, `arquiteto-python` | 8.10 | Aberta, mas sem caso hoje: os subagentes de fluxo `normal` (Amigão S6, Mercado S4, Reativação S5) não citam `cliente_pseudo`, e o chat é sempre `dado_sensivel` |
| PEND-7 | Criar testes para rate limit e log sem alteração, hoje sem teste na 10.9 | `qa-testes` | 10.9 | Fechada: `tests/api/test_limite_taxa.py` e `tests/observabilidade/test_log_sem_alteracao.py` |
| PEND-8 | Criar teste para `ripd_ausente` e para a região como transferência internacional | `qa-testes`, `dev-backend` | Antes da 22.1 | Fechada: `tests/api/test_admin_console.py` |
| PEND-9 | Confirmar o comportamento de prazo nulo da seção 4.3 | `dev-backend`, usuário | 9.7 | Implementada como na seção 4.3 (`verificar_prazos` em `src/olist/dados/retencao.py`). A confirmação do usuário não está registrada |
| PEND-10 | Indicar o encarregado, o canal de atendimento ao Titular, o canal e o prazo de incidentes, e os prazos de retenção | Olist, via `product-owner` | Antes do piloto | Aberta, depende da Olist |

### 10.1 Perguntas para o encarregado de dados da Olist

1. A base legal de cada fluxo da seção 3.1 está adequada? Existe teste de legítimo interesse para F-03, F-05 e F-06?
2. Qual é a fonte do consentimento real para a Reativação (F-04)?
3. Quais são os prazos de retenção por tabela e para o log, com e sem Titular?
4. O bloqueio de opt-out pode ser mantido sem prazo, e com que base?
5. A eliminação precisa tratar `order_id` e os dados de origem?
6. Quais são o canal, o responsável e o prazo de incidente e de atendimento ao Titular?
7. Texto de avaliação com dado sensível incidental: a Olist aceita tratá-lo só em Perfil_Local?
8. Algum seller é pessoa física, o que traz mais dados pessoais a proteger?

## 11. Rastreabilidade

| Requisito | Seção deste documento |
|---|---|
| 47.1 (ROPA) | 3 |
| 47.3 (retenção) | 4 |
| 47.4 (eliminação do Titular) | 5 |
| 47.8 (transferência internacional) | 7 |
| 47.9 (incidentes) | 6 |
| 47.10 (RIPD no piloto) | 8 |
| 47.11 (`cliente_pseudo` como dado pessoal) | 0.2 (PR-5), 4, 5 |

## 12. Fontes

- `.kiro/specs/olist-ai-agents-marketplace/requirements.md`: Req 11, 21, 23, 32, 35, 47 e 48.9.
- `.kiro/specs/olist-ai-agents-marketplace/design.md`: "Governança, segurança e LGPD (Requisito 47)", "Data Models", Properties 2, 3, 4, 41, 44, 50, 64, 65.
- `docs/adr/001-stack-backend.md` a `004-autenticacao-papeis.md`.
- `docs/decisoes/sprint-0-pendencias-contrato.md` (decisão A do `cliente_pseudo`).
- `docs/revisoes/revisao-spec-feedback-fase2.md` (G1 a G7) e `Feedback_Professor_Fase2.md`.
- Contratos em `main`: `contratos/configuracao/comum.json`, `contratos/configuracao/perfil_llm.json`, `contratos/openapi.yaml` (`eliminar_titular`), `contratos/README.md`.
- Revisão final de segurança e LGPD (tarefa 23.4): `docs/revisoes/seguranca-lgpd.md`.
- Lei nº 13.709/2018 (LGPD), arts. 5º, 7º, 11, 18, 19, 20, 33 e 38, citados de memória e sem consulta ao texto. O jurídico confere.
- ANPD, Resolução CD/ANPD nº 15/2024, consultada por resumo público (links na seção 6.1). Conteúdo parafraseado.
