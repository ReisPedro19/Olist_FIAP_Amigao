# Roteiro de piloto: Sandbox → Piloto → Expansão por agente

Tarefa principal 23.8 · Issue #144 · Requisitos 24.4, 24.5 e 24.6 (com 9.1, 22.4, 22.6, 22.12, 23.2, 23.5, 25, 26.1, 36, 47.9, 47.10) · Decisão D17 · Dono: `product-owner` · Revisão: `arquiteto-python`, `scrum-master`.

Status: **proposta para aprovação do usuário no gate 23.9.** Este roteiro usa o padrão provisório do design principal (seção "Implantação", "Ambientes e roteiro único de piloto"): critérios qualitativos por agente, com os valores numéricos `<definir>` com a Olist (D17). Os valores numéricos que aparecem como "proposta" nas tabelas abaixo não estão em vigor. Eles só passam a valer se o usuário escolher a opção (b) da seção 7.

## 1. Escopo

- Um único roteiro de piloto vale para os três agentes, e o Olist Plus entra com os dois módulos separados (24.4). A ordem é Amigão, Reviews + Alertas, Mercado e Reativação, a do design: cada agente depende de menos Dados_Sinteticos que o seguinte.
- Cada agente muda de ambiente sozinho. Um agente não espera o outro para avançar, mas também não avança antes do anterior na ordem, salvo decisão do usuário registrada no checkpoint PDCA.
- A passagem de um ambiente para o próximo exige duas coisas: os critérios do agente (seções 4 e 5) e o checkpoint PDCA do mês fechado com a aprovação do Administrador (22.4, 22.12, tarefa 21.4).
- Toda decisão de passagem é humana (23.5). Nenhum componente muda de ambiente sozinho, e a mudança de `OLIST_AMBIENTE` é feita por quem opera a Plataforma.
- Fora de escopo: os itens da Fase 3 de produto (seção 8).

## 2. Ambientes

| Ambiente | `OLIST_AMBIENTE` | Dados | LLM | Usuários | Pré-condições técnicas já no código |
|---|---|---|---|---|---|
| Sandbox | `demo` ou `sandbox` | Dataset_Olist (CSV de 2016 a 2018) pela Carga_CSV, mais Dados_Sinteticos de `config/sinteticos.yaml` (24.1, 24.9) | Modo_Simulado (padrão, ADM-P1). Perfil real só para teste de conexão (23.2) | Personas_Seller simuladas (`OLIST_SELLERS_DEMO`) e `admin-demo` (ADR-004) | Autenticação simulada aceita só em `demo` e `sandbox` (`.env.example`, ADR-004 seção 5.2) |
| Piloto | `piloto` | Começa com o Dataset_Olist pela Carga_CSV, como na demonstração (design, "Implantação", "Escopo e integração", 24.1), restrito aos sellers selecionados. Os dados produtivos da Olist entram depois, por um repositório de leitura no lugar do DuckDB do dataset (24.3), e disparam a reavaliação da seção 6 (24.5). Opt_In, cupons, Alçada, termos e templates reais substituem os sintéticos quando a Olist os fornecer (D5, D6) | Perfil_LLM real conforme a configuração, com Cadeia_Fallback e Orcamento_LLM. Reviews S3 e S6 só em Perfil_Local ou Modo_Simulado (D9, 11.12) | Sellers do piloto autenticados pelo mecanismo real (D2) e Administrador da Olist | O processo recusa subir em `piloto` com autenticação simulada (ADR-004, seção 5). Perfil_LLM não local exige RIPD aprovado (47.10, ADM-P11). Região fora do Brasil sinalizada (47.8). O Estado precisa existir e ter as migrações conferidas com as do código, sem criação automática (`src/olist/dados/estado.py:269`, ADR-007). A linha `Registro D9:` precisa estar em `docs/governanca/lgpd.md` (`estado.py:70`). Nenhum prazo de retenção pode ser nulo (`src/olist/dados/retencao.py:71`) |
| Expansão | `expansao` (ADR-004, seção 5; ADR-007) | Base ampliada de sellers, com os dados produtivos da Olist | Igual ao Piloto, com o orçamento recalibrado | Base ampliada | As mesmas do Piloto. O código trata `expansao` como `piloto` nessas checagens (`estado.py:15`, `estado.py:70`, `estado.py:269`, `retencao.py:71`) |

A premissa PI-P5 (seção 9) registra quando os dados produtivos substituem os CSVs dentro do Piloto, porque o design não fixa esse momento.

## 3. Critérios comuns a todos os agentes

### 3.1 Sandbox → Piloto

| # | Critério | Evidência esperada no gate | Situação em 2026-12 |
|---|---|---|---|
| C1 | Aceite final do usuário (gate 23.9) com os critérios EARS do agente verificados | `docs/aceite/aceite-final.md` | Pendente (23.9) |
| C2 | Revisão de segurança e LGPD sem achado alto aberto | `docs/revisoes/seguranca-lgpd.md` | Pendente (23.4) |
| C3 | Revisão de arquitetura: Orquestrador só roteia, cinco etapas por agente, componentes compartilhados (24.2) | `docs/revisoes/arquitetura.md` (PR #442, ainda fora da `main`) | Pendente (23.5) |
| C4 | Testes de integração da Plataforma passando, com Data_Referencia fixa. O relógio é injetável na raiz de composição (DT-04 da revisão de arquitetura) | `tests/integracao/test_plataforma.py` e o relógio recebido pela raiz de composição | Pendente (23.6, DT-04) |
| C5 | Painel final pela API real, sem as lacunas FUM-1 a FUM-3 de `docs/decisoes/api-real.md` | Fumaça refeita contra a API real | 23.3 entregue no cliente; FUM-1 a FUM-3 abertas no back-end |
| C6 | Teste com leitor de tela e fluxo F6.4 de Configurações aceitos | `docs/aceite/aceite-final.md` | Pendentes (23.10 e 22.5) |
| C7 | Autenticação real definida e ligada (D2) | ADR-004 emendado | Aberta |
| C8 | ROPA, retenção e direitos do Titular validados pelo encarregado (D21) e plano de incidentes com prazo (D22, 47.9) | `docs/governanca/lgpd.md` | Abertas |
| C9 | RIPD aprovado antes de qualquer Perfil_LLM não local (47.10) | Bloco RIPD do `lgpd.md` com o perfil em `perfis_cobertos` | Aberta |
| C10 | Provedores, modelos e Orcamento_LLM definidos (D7, D8), com o teste de conexão aprovado contra o provedor real (23.2). A 23.1 deixou a validação contra o provedor real para o piloto | Resultado do `POST /v1/admin/perfis-llm/{id}/testar` | Aberta |
| C11 | Carga do Piloto conferida: Relatorio_Qualidade sem falha bloqueante. A carga produtiva e o recálculo das linhas de base ficam para o critério E6 (PI-P5) | Relatorio_Qualidade da carga do Piloto | Pendente |
| C12 | Suíte completa verde em Modo_Simulado, sem rede e sem credenciais (36.6) | `ruff`, `mypy`, `pytest`, `npm test` e axe no CI | O CI roda a cada PR (`.github/workflows/ci.yml`). Conferir o resultado da `main` no gate |
| C13 | Cards, ações, feedback e Log_Estruturado persistidos no Estado, sem perda ao reiniciar o processo (DT-14, N-01 e N-03 da revisão de arquitetura). Decisão do `arquiteto-python`: exigido antes do piloto, sem ADR novo, pelo ADR-006 (item 5) e pelo ADR-007 | Tabelas e migrações no Estado e teste de reinício | Pendente. Hoje o Log_Estruturado fica em memória (P4 de `docs/decisoes/consulta-ao-log.md`) |
| C14 | Log de acesso sem pseudônimo (N-02 da revisão de arquitetura) | Teste sobre o log de acesso | Pendente |
| C15 | Portão do Olist Plus aplicado também em `GET /v1/cards` (DT-02 da revisão de arquitetura; 16.16, F-D2) | Teste de contrato de `GET /v1/cards` | Pendente |

### 3.2 Piloto → Expansão

| # | Critério |
|---|---|
| E1 | O agente cumpriu os critérios de Piloto da seção 4 durante todo o período, sem incidente de parada (seção 5) |
| E2 | Pelo menos um checkpoint PDCA mensal fechado com o agente no piloto, com todos os Parametros_Calibraveis registrados como mantidos ou alterados (22.12, PD-P6) |
| E3 | Os Parametros_Calibraveis do agente foram recalibrados com os dados produtivos (seção 6.3) e a nova Versao_Configuracao tem data e responsável (30.1) |
| E4 | Metas intermediárias do agente definidas com a Olist (hoje `a definir`, Req 25 e requisitos, "Premissas e itens em aberto") |
| E5 | Orcamento_LLM sem estouro no mês, com o alerta de 80% tratado (34.4) |
| E6 | Carga produtiva conferida: Relatorio_Qualidade sem falha bloqueante e linhas de base recalculadas em `qualidade_linha_base` (seção 6, 24.5, PI-P5). Depende do acesso aos dados da Olist |

## 4. Critérios por agente

A coluna "Padrão provisório (design)" é o que vale enquanto a D17 estiver aberta. A coluna "Proposta numérica" é a opção (b) da seção 7, para o usuário aprovar ou recusar.

### 4.1 Amigão

| Passagem | Padrão provisório (design) | Proposta numérica (D17, não vigente) | Fonte da medida |
|---|---|---|---|
| Sandbox → Piloto | Latência p95 abaixo de 3 s sobre o dataset real (9.1, 26.1) | p95 < 3 s em pelo menos 200 análises com Data_Referencia fixa | Teste de integração 9.1. O p95 ainda não tem fonte em SQL (pendência da 21.1) |
| Sandbox → Piloto | Properties 5 a 15 e 59 a 62 passando | Todas com pelo menos 100 iterações | `tests/propriedades/` (12.6, 13.5) |
| Sandbox → Piloto | Nenhuma alteração de preço sem confirmação (9.2, 48.9) | 0 ocorrências | Property 56 e teste de arquitetura da 48.9 |
| Sandbox → Piloto | Nenhum texto com preço diferente do Preco_Alvo em amostra auditada (2.1, 8.9 a 8.11) | 0 ocorrências em amostra de 100 Cards. Com 0 falhas em 100, o limite superior da taxa de erro é cerca de 3% com 95% de confiança (regra de três) | Auditoria manual dos Cards no Log/Auditoria |
| Piloto → Expansão | Critérios do piloto mantidos e PDCA aprovado | `aceitacao_preco`, `dados_insuficientes`, `amostra_suficiente` e `precisao` medidos no primeiro mês do piloto viram linha de base. A Expansão exige não piorar além de `<definir>` p.p. no mês seguinte | `v_metricas_agente` (21.1), `GET /v1/metricas` |

### 4.2 Reviews + Alertas

| Passagem | Padrão provisório (design) | Proposta numérica (D17, não vigente) | Fonte da medida |
|---|---|---|---|
| Sandbox → Piloto | Nenhum vazamento de PII em amostra auditada (11, 21, 35) | 0 vazamentos em 100 Cards e 100 rascunhos | Auditoria manual e Properties 2, 3 e 4 |
| Sandbox → Piloto | Todo caso com `risco_alto` ou termo crítico escalado (13.7, 23.1) | `criticos_encaminhados` = 100% | `v_metricas_agente` (MA-P7: severidade `alta`) |
| Sandbox → Piloto | Properties 2 e 16 a 21 passando | Também 47 e 50 (15.6, 16.6), com pelo menos 100 iterações | `tests/propriedades/test_reviews_*.py` |
| Sandbox → Piloto | (não está no design) Lista de termos agressivos, `categorias_criticas` e limiar de dúvida 0,6 calibrados com a Olist (D23) | Lista real carregada | Configuração versionada |
| Piloto → Expansão | Critérios do piloto mantidos e PDCA aprovado | `avaliacoes_baixas_sem_tratamento` abaixo da base declarada de 14% (25.17, 25.18); `tempo_primeira_resposta` e `atrasados_antes_da_nota` com meta `<definir>` | `v_indicadores` (21.3), `v_metricas_agente` |

### 4.3 Olist Plus · Mercado

| Passagem | Padrão provisório (design) | Proposta numérica (D17, não vigente) | Fonte da medida |
|---|---|---|---|
| Sandbox → Piloto | Ranking reproduzível para a mesma Data_Referencia (26.9) | Property 23 com pelo menos 100 iterações | `tests/propriedades/test_mercado.py` (18.10) |
| Sandbox → Piloto | Revisão de viés aprovada no PDCA (23.2) | Resumo do viés do mês (PD-P13) revisado e D-M5 (`limiar_concentracao` 0,675) recalculado com a base produtiva | Retrato do checkpoint PDCA |
| Sandbox → Piloto | (não está no design) Fórmula do `score_comb` validada pela Olist (D4) | Pesos 0,5, 0,3 e 0,2 confirmados ou alterados | `config/agentes/mercado.yaml` |
| Piloto → Expansão | Critérios do piloto mantidos e PDCA aprovado | `adocao` (seguir e registrar interesse) e `herfindahl_sellers` (base 0,0040 no dataset) medidos no primeiro mês viram linha de base | `v_metricas_agente`, `v_indicadores` |

### 4.4 Olist Plus · Reativação

| Passagem | Padrão provisório (design) | Proposta numérica (D17, não vigente) | Fonte da medida |
|---|---|---|---|
| Sandbox → Piloto | Grupo_Controle ativo (22.6) | `proporcao_controle` 0,10 (22.9) e os dois grupos acima de `limites.amostra_minima` (MA-P15) | `v_metricas_agente`, `GET /v1/reativacao/resumo` |
| Sandbox → Piloto | Nenhuma mensagem sem Opt_In (18.3, 21.3) | 0 ocorrências | Property 24 e `v_politica_contato` |
| Sandbox → Piloto | Nenhum envio automático (2.5, 19.11, 48.9) | 0 ocorrências | Property 56 e teste de arquitetura da 48.9 |
| Sandbox → Piloto | Properties 24 a 27 e 49 a 51 passando | Também 58, com pelo menos 100 iterações | `tests/propriedades/test_reativacao_*.py` (19.6, 20.6) |
| Sandbox → Piloto | (não está no design) Opt_In, Alçada e cupons reais no lugar dos Dados_Sinteticos (D5, D6). Os sintéticos não medem resultado real de reativação (requisitos, "Premissas e itens em aberto") | Fonte real de consentimento ligada a `v_politica_contato` | Carga produtiva |
| Piloto → Expansão | Critérios do piloto mantidos e PDCA aprovado | `ganho_incremental` medido com a janela de 90 dias fechada (MA-P11, MA-P13), ou seja, pelo menos 90 dias depois da primeira atribuição do período; `opt_out` do tratamento até `<definir>` | `v_metricas_agente` |

## 5. Critérios de parada (qualquer agente, qualquer ambiente)

Qualquer um dos eventos abaixo suspende o agente até a análise no PDCA:

| Evento | Ação imediata (humana) | Mecanismo já existente |
|---|---|---|
| PII em texto enviado ao LLM ou exibido ao seller | Desligar a IA da Plataforma e abrir incidente (47.9) | `ia_habilitada = false` (47.7): Texto_Padrao em todos os agentes |
| Mensagem ou cupom enviado ao cliente sem aprovação, ou preço aplicado sem confirmação | Desabilitar o agente | `habilitado = false` no Console_Admin (29.7), com versão e responsável |
| Número no texto diferente da saída SQL ou REGRA | Desabilitar o Subagente_IA ou voltar ao Modo_Simulado | Guardrails (35), `PUT /v1/admin/modo-simulado` |
| Caso crítico não escalado | Desabilitar o Reviews + Alertas | `habilitado = false` |
| Estouro do Orcamento_LLM | Seguir com Texto_Padrao e revisar o orçamento | Degradacao_Graciosa (33) |

O retorno ao ambiente depende de nova passagem pelos critérios da seção 4.

## 6. Reavaliação das linhas de base com dados produtivos (24.5)

O Dataset_Olist cobre só 2016 a 2018. Ao passar para dados produtivos, o piloto recalcula as linhas de base, recalibra limiares e amostras mínimas e reavalia os resultados num checkpoint PDCA antes de continuar (design, "Escopo e integração").

### 6.1 Linhas de base a recalcular

Valores medidos no Dataset_Olist completo, sem Data_Referencia (design, "Testing Strategy", e `docs/decisoes/indicadores.md`):

| Linha de base | Critério | Valor no dataset | O que fazer com dados produtivos |
|---|---|---|---|
| Recompra | 25.9 | 3,12% (2.997 de 96.096) | Recalcular. É o ponto de partida da meta de 12% em 12 meses (25.1) |
| Compra única | 25.10 | 96,88% | Recalcular |
| Receita recorrente | 25.11 | 5,90% | Recalcular. Ponto de partida da meta de 20% (25.2) |
| Pedidos entregues | 25.12 | 97,0% | Recalcular |
| Nota média dos atrasados | 25.13 | 2,57 (n = 7.661 pedidos) | Recalcular |
| Nota média no prazo | 25.14 | 4,29 | Recalcular |
| Avaliações 1 e 2 entre atrasados | 25.15 | 54,0% | Recalcular |
| Concentração do top 10% de sellers | 25.16 | 67,6% (310 de 3.095; relatório: 67,5%) | Recalcular. O `limiar_concentracao` 0,675 do Mercado vem deste valor (D-M5) e precisa ser revisto junto |
| Avaliações baixas sem tratamento | 25.17, 25.18 | ~14%, só declarado (o dataset não reproduz) | A Olist define "sem tratamento". Depois, a medida passa a ser a dos casos do próprio Reviews (25.18) |
| Herfindahl da receita por seller (90 dias) | 25.5, IN-P4 | 0,0040 sobre 1.478 sellers | Medir no primeiro mês do piloto |
| Recompra por coorte de 30, 60 e 90 dias | 25.5, IN-P5 | 0,59%, 1,14% e 1,59% | Medir no primeiro mês do piloto |

Mecanismo: a Carga_CSV (ou o repositório de leitura produtivo) recalcula as linhas de base e grava as diferenças em `qualidade_linha_base` (25.19). O checkpoint PDCA grava o retrato do mês em `indicador_snapshot` (IN-P13, PD-P4).

### 6.2 Metas do Requisito 25

As metas de 12 meses (recompra de 3,1% para pelo menos 12% e receita recorrente de 5,9% para pelo menos 20%) foram definidas sobre o dataset. Com a nova linha de base, o usuário e a Olist confirmam se a meta continua absoluta (12% e 20%) ou passa a ser relativa ao novo ponto de partida. Até lá, vale a meta absoluta do Req 25. As metas intermediárias continuam `a definir`.

### 6.3 Parametros_Calibraveis a recalibrar

| Parâmetro | Padrão atual | Por que muda com dados produtivos |
|---|---|---|
| `limites.amostra_minima` | 30 | Volume por categoria e UF diferente do dataset |
| `ranking.confianca_n_alta` (Mercado) | 200 | Idem |
| `limiar_concentracao`, `corte_por_categoria`, `exposicao_minima` (Mercado) | 0,675, 2 e 1 | Vêm da concentração do dataset (25.16) |
| Pesos do `score_comb` (D4) | 0,5, 0,3 e 0,2 | Validação da Olist |
| `sazonalidade.limiar_media` e `limiar_alta` | 0,2 e 0,4 | Sazonalidade real |
| `proporcao_controle` (Reativação) | 0,10 | Tamanho real da carteira. A troca abre período de medição novo (GC-P4) |
| `frequencia_mensal_max` (Reativação) | 1 | Política de contato da Olist |
| Janelas típicas por categoria | Dataset | Recompra real por categoria |
| Limites de 3 e 7 dias e `categorias_criticas` (Reviews) | 3, 7 e lista vazia | D23 |
| Limiar de dúvida do Classificador | 0,6 | D23 |
| Limiares do `padrao_recorrente` | 3 análises; 5 casos e 20% em 30 dias | F-D3 |
| Validade dos sinais | 90 e 30 dias | F-D4, D24 |
| Cross-sell e cupom igual ao piso da Alçada | Valores do design | D24, D5 |

### 6.4 Data_Referencia em produção

O princípio não muda: todo cálculo temporal usa a Data_Referencia, nunca a data atual. No dataset, o padrão é o máximo de `order_purchase_timestamp` (2018-10-17, D19). Com dados produtivos, a Data_Referencia passa a ser a data de corte de cada carga. Essa troca é premissa deste roteiro e entra no mesmo pedido de decisão da D19.

## 7. D17: proposta para o gate 23.9

| Opção | O que significa | A favor | Contra |
|---|---|---|---|
| (a) Manter só os critérios qualitativos do design até a calibração com a Olist (padrão provisório atual) | As colunas "Padrão provisório" das seções 4.1 a 4.4 valem. Nenhum número novo | Não inventa valores sem dados produtivos (24.5) | A decisão de passagem fica sujeita a interpretação ("amostra auditada" sem tamanho) |
| (b) Adotar as colunas "Proposta numérica" como provisórias, revistas no primeiro checkpoint PDCA do piloto | Tamanho de amostra auditada (100), tolerância zero nos critérios de segurança e linhas de base do primeiro mês para as metas de negócio | Critério de passagem verificável. Os números de segurança já são binários. As metas de negócio continuam `<definir>` até haver dado produtivo | Os 100 Cards auditados custam revisão manual por agente |
| (c) Esperar os números da Olist antes de qualquer passagem | Nada passa ao Piloto até a Olist responder | Alinhamento total com a Olist | Trava o piloto inteiro numa resposta externa |

Recomendação do `product-owner`: opção (b). Ela fixa só o que já é zero por requisito (PII, envio, preço sem confirmação, caso crítico não escalado) e o tamanho da amostra auditada, e deixa as metas de negócio para o primeiro mês do piloto, como pede o 24.5. A escolha é do usuário. Até ela, vale a opção (a).

## 8. Itens da Fase 3 (fora de escopo, 24.6)

| Item | Situação neste trabalho | Efeito no piloto |
|---|---|---|
| Disponibilidade real de estoque | Nenhum componente lê estoque. O Mercado não altera estoque (17.8) e alterar estoque é N3 (48.9) | O Mercado sugere categoria e UF sem saber se o seller tem estoque. O seller decide |
| Calendário promocional vivo | A sazonalidade vem do histórico de pedidos (16.17). Não há fonte de datas promocionais | Janelas e sazonalidade não sabem de promoções futuras |
| Base de segmentos vivos | Os clusters RFM e as coortes são calculados por SQL sobre a carga (18.9) | Segmentos mudam só a cada carga |

Nenhum componente do design depende desses itens. As entregas acadêmicas da "Fase 3 do Tech Challenge" (tarefas 24.1 a 24.3) são outra coisa e não entram aqui.

## 9. Premissas deste roteiro

| # | Premissa | Alternativa |
|---|---|---|
| PI-P2 | Os Cards auditados são lidos no Log/Auditoria e no Painel pelo Administrador. A auditoria é manual | Amostra sorteada por script |
| PI-P3 | O Amigão abre o piloto. Mercado e Reativação dependem da assinatura do Olist Plus (F-D2, RAPI-P3) e de Dados_Sinteticos trocados por dados reais | Piloto simultâneo dos quatro |
| PI-P4 | A tarefa 23.6 (testes de integração) ainda não foi entregue. Este roteiro define os critérios, e a evidência é conferida no gate 23.9 | Esperar a 23.6 para escrever o roteiro |
| PI-P5 | O Piloto começa com os CSVs pela Carga_CSV, como diz o design ("Escopo e integração", 24.1). Os dados produtivos entram pelo repositório de leitura (24.3) ainda dentro do Piloto, num checkpoint PDCA, antes da Expansão. A Expansão já roda sobre dados produtivos | Dados produtivos desde o primeiro dia do Piloto, o que exige mudar o texto do design |

## Apêndice: decisões em aberto para o aceite

Pontos em aberto que o usuário precisa ver no gate 23.9. Nenhum foi decidido pelo `product-owner`. Cada um segue com o padrão provisório da coluna 3 até a decisão.

### A. Pontos levantados nas Sprints 6 e 7

| # | Ponto | Padrão provisório em uso | O que bloqueia | Opções e recomendação |
|---|---|---|---|---|
| A1 | D17, critérios numéricos de passagem (este documento) | Critérios qualitativos do design | A passagem de qualquer agente ao Piloto | Seção 7. Recomendação: (b) |
| A2 | Perfil 4G do FE Req 19.1 (fe 5.3, `docs/decisoes/desempenho-front-end.md`) | O script mede o 4G lento do Lighthouse (padrão) e o Fast 4G. LCP da Início: 2660 ms no 4G lento (meta 2500 ms), 2224 ms sem o atraso da API simulada e 1052 ms no Fast 4G | O fechamento da fe 5.3 (continua `[ ]`) e o aceite do FE Req 19.1 | (a) definir qual perfil vale; (b) aceitar a diferença como efeito da API simulada e medir de novo com a API real depois de FUM-1 a FUM-3; (c) pedir build, o que muda o ADR-002. Recomendação: (b), porque os 150 ms por chamada da API simulada não existem na API real e o ADR-002 continua sem build |
| A3 | CR-1 a CR-6, ciclo do caso do Reviews (`docs/decisoes/ciclo-do-caso-review.md`, linhas 15 a 20) | CR-1 a CR-6 provisórias: `aberto`, `em_tratamento` e `escalado` bloqueiam o contato (CR-2), e o bloqueio vence 30 dias depois da última mudança de estado (CR-3, CR-4). O caso escalado não tem como ser encerrado: a F-D5 prevê o encerramento pelo Administrador, mas não há rota para isso (DT-01 da revisão de arquitetura) e `acoes_permitidas` é vazio para `escalado` | O aceite do Req 18.16: a CR-3 troca o bloqueio "enquanto a reclamação permanece em aberto" por um prazo (ponto 2, linha 27). O cenário integrado (23.6) depende dessa definição | O usuário decide: (a) aceitar o prazo da CR-3 e emendar o Req 18.16; (b) manter o bloqueio sem prazo enquanto o caso estiver aberto, o que exige o encerramento do caso escalado (rota nova da DT-01, dono `dev-backend`). Recomendação: (b), porque segue o texto do 18.16 e fecha a F-D5 |
| A4 | MA-P15 e IN-P6, limiar de supressão de célula pequena (`docs/decisoes/metricas-agente.md`, `docs/decisoes/indicadores.md`) | `limites.amostra_minima` (30). Abaixo dele, valor nulo com `amostra_baixa`. Indicadores de seller não são suprimidos | A publicação das métricas da Reativação por grupo e dos indicadores por cliente no piloto. Precisa também do encarregado de dados (LGPD) | Manter 30; limiar próprio (por exemplo k = 10); suprimir também a contagem de clientes |
| A5 | Premissas RAPI-P1 a P17 (API da Reativação, `docs/decisoes/reativacao-api.md`) | As da tabela do documento | Nada na demonstração. No piloto: RAPI-P2 (dono do cliente é o seller de maior gasto), RAPI-P3 (exige assinatura, F-D2), RAPI-P4 (mensagem preparada só quando o seller abre) e RAPI-P5 (um Card por seller, cliente e mês civil) | Confirmar ou pedir a alternativa de cada linha |
| A6 | RTELA-P1 a P11 (tela da Reativação, `docs/decisoes/reativacao-tela.md`) | As da tabela. A RTELA-P8 já entrou no FE 10.11 | O Painel final usa as mesmas regras | Em especial RTELA-P3, P4, P5, P7 e P9 |
| A7 | RCHAT-P1 a P12 (chat da Reativação, `docs/decisoes/reativacao-chat.md`) | As da tabela | Nada na demonstração. A RCHAT-P9 escreve "n/300" no contexto do modelo, diferente do FE 10.11 | Em especial RCHAT-P2, P3, P4 e P7 |
| A8 | ADM-P1 a P18 (API administrativa, `docs/decisoes/api-administrativa.md`) | Modo_Simulado na Configuracao_Global, estado `ativo` do perfil em memória, RIPD exigido fora de `demo` e `sandbox`, tabela de regiões do Brasil proposta | O desligamento do Modo_Simulado no piloto (ADM-P2, P3 e P5 dependiam das 23.1 e 23.2, já entregues; conferir no gate) e a persistência do estado dos perfis (ADM-P4) | Confirmar. ADM-P12 depende da validação da tabela de regiões pelo encarregado |
| A9 | ML-P1 a P11 (métricas de LLM, `docs/decisoes/metricas-llm.md`) | Mês pela Data_Referencia, preço vigente na consulta, moeda pendente (D8) | A leitura de custo no piloto. ML-P11 (eventos do Gateway no Log_Estruturado) precisa do `seguranca-lgpd` | Confirmar |
| A10 | IN-P1 a P13 (indicadores, `docs/decisoes/indicadores.md`) | Período acumulado (IN-P2), Herfindahl (IN-P4), coorte (IN-P5), Início pelos Cards já emitidos (IN-P8) | A leitura dos indicadores do Req 25 no PDCA | Em especial IN-P2, P4, P5 e P8 |
| A11 | LOG-P1 a LOG-P9 da 21.5 (`GET /v1/log`, `docs/decisoes/consulta-ao-log.md`, linhas 23 a 31) | As da tabela do documento | A pendência P4 (linha 95: Log_Estruturado em memória, PD-P13 conta só desde a subida) já foi decidida pelo `arquiteto-python` como N-03 e DT-14: o log vai para o Estado antes do piloto (critério C13) | Confirmar LOG-P1 a LOG-P9. LOG-P2 e LOG-P4 a LOG-P6 também precisam do `seguranca-lgpd` (P2 do documento) |
| A12 | PD-P1 a P14 (checkpoint PDCA, `docs/decisoes/pdca-checkpoint.md`) | Abertura na leitura do `GET /v1/admin/pdca` (PD-P1), só o último mês vencido (PD-P3), o checkpoint registra e o Administrador aplica (PD-P5) | A rotina mensal do piloto (critérios E2 e E3) | Em especial PD-P1, P3 e P5 |
| A13 | LA-P1 a P14 (tela Log/Auditoria, `docs/decisoes/log-auditoria-tela.md`) | As da tabela | A auditoria manual da amostra (PI-P2) usa esta tela | Confirmar |
| A14 | API-P1 a P14 e FUM-1 a FUM-3 (Painel real, `docs/decisoes/api-real.md`) | Simulada por padrão, `?api=real` liga a real, papel por `GET /v1/sessao` | O critério C5. Sem FUM-1 a FUM-3, o Painel em modo real não abre de ponta a ponta | Confirmar as premissas. FUM-1 a FUM-3 são correção do `dev-backend`, não decisão |
| A15 | Grupo_Controle ao longo do tempo (GC-P4, GC-P7, GC-P9, MA-P11, MA-P14) | Período de medição é o trio (`versao_regra`, `proporcao_controle`, `segredo_id`), vale a primeira atribuição e o desfecho conta 90 dias. GC-P4 está nos temas em aberto do PDCA (PD-P11) | A ligação do período com o PDCA e a leitura do `ganho_incremental` (critério de Expansão da Reativação) | O pedido citou D9, mas na spec a D9 trata dos fluxos `dado_sensivel` (decidida) e a proporção (D16) foi resolvida pelo 22.9. O usuário confirma a qual decisão o tema pertence e como o período se liga ao PDCA |
| A16 | Gatilhos `pedido_entregue` e `agendador_diario` da Reativação (RAPI-P16, pendência P1 da 20.4) | A fila é calculada sob demanda pela Data_Referencia da carga, com o mesmo resultado do `agendador_diario` no dia | O aceite do Req 18.1 e o cenário integrado (23.6) | A 20.6 registra exemplos dos dois gatilhos pelo Agendador e pelo Orquestrador na raiz de composição. A pendência P1 do `reativacao-api.md` não foi baixada no documento. A revisão de arquitetura registra a Reativação fora do Orquestrador (DT-03). O `qa-testes` confirma na 23.6 se a ligação existe na aplicação, e o `scrum-master` atribui a correção da DT-03 ao `dev-backend` |
| A17 | `OLIST_SELLERS_DEMO` com assinantes para a demo | Vazio: o seletor usa os 5 sellers com mais pedidos na carga (`.env.example`) | Se nenhum desses for assinante em `sinteticos_assinatura`, Mercado e Reativação mostram "disponível para assinantes" no roteiro do gate 23.9 e no vídeo (24.3) | Preencher `OLIST_SELLERS_DEMO` com pelo menos um assinante. Exemplo medido: `955fee9216a65b617aa5c0531780ce60`, assinante com a maior carteira na medição da 20.4. Dono: `devops` (roteiro de subida), com conferência do `engenheiro-dados` |
| A18 | Rótulo "Apoio" de testes de propriedade sem número | Testes que apoiam uma Property sem ser ela levam "Apoio à Property N" (20.1, 20.2 e 18.10). Os sem Property no design levam "Sem número" (21.2, 21.4) | A conferência da DoD no gate 23.9, que pede o comentário `Feature: <spec>, Property N: <texto>`, e a Property → tarefa da matriz de rastreabilidade | (a) aceitar "Apoio à Property N" e "Sem número" como forma válida na DoD; (b) numerar Properties 69 em diante no design para as sem número (calendário e fechamento do PDCA, SQL de `v_metricas_llm`); (c) converter em testes de exemplo. Recomendação: (a) para os de apoio, e (b) só se o usuário quiser rastrear 22.4 e 22.12 por Property |

### B. Decisões da spec que bloqueiam a passagem ao Piloto

Já estão na tabela "Decisões em aberto que afetam o backlog" do `tasks.md`. Aqui ficam só as que travam o piloto.

| Decisão | Padrão provisório | Bloqueia |
|---|---|---|
| D2 Autenticação real | Persona simulada (ADR-004) | Todos os agentes (C7) |
| D4 e D-M5 `score_comb` e `limiar_concentracao` | Pesos 0,5, 0,3 e 0,2; 0,675 | Mercado |
| D5 e D6 Alçada, cupons, termos e templates | Dados_Sinteticos | Reviews e Reativação |
| D7 e D8 Provedores, modelos e orçamento | Modo_Simulado, valores `<definir>` | Perfil real em qualquer agente (C10) |
| D19 Data_Referencia padrão | 2018-10-17 no dataset; data de corte da carga em produção (seção 6.4) | Todos os agentes |
| D20 Preco_Alvo | p50 por SQL, divergente do relatório | Amigão |
| D21 e D22 ROPA, retenção, incidentes e RIPD | Proposta do time, prazos `<definir>` | Todos os agentes (C8, C9) |
| D23 Termos agressivos, `categorias_criticas` e limiar 0,6 | Lista sintética, vazia e 0,6 | Reviews |
| D24 Cross-sell, cupom = piso e validade dos sinais | Valores do design | Reativação |
| F-D1 Abertura de caso | Nota 1 ou 2, ou qualquer nota com comentário | Reviews |
| F-D2 Assinatura para a Reativação | Exigida | Reativação |
| F-D3 e F-D4 | Limiares do `padrao_recorrente` e validade dos sinais | Reviews, Amigão e Reativação |
| F-D5 Encerramento do caso escalado | Nenhum em uso. O design prevê o encerramento pelo Administrador, mas não há rota (DT-01 da revisão de arquitetura). Hoje o caso escalado só deixa de bloquear pelo prazo da CR-3 (A3) | Reviews e Reativação (Req 18.16) |
