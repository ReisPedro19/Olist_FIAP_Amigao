# Requirements Document

## Introduction

Este documento extrai os requisitos do Relatório Executivo da Fase 2 do Tech Challenge (Olist Intelligent Marketplace). A solução é uma plataforma integrada de agentes de IA para sellers do marketplace Olist, composta por três agentes: Amigão (A2), Reviews + Alertas (A3) e Olist Plus (A4, com os módulos M1 Mercado e M2 Reativação).

Os três agentes respondem a três problemas conectados: (1) cadastro e precificação com poucas referências, (2) atrasos que geram avaliações negativas sem tratamento e (3) baixa recorrência de compra (96,9% dos clientes compram uma única vez).

Princípios transversais da solução: números são sempre calculados por SQL e regras determinísticas; a IA (LLM) apenas explica, classifica e redige; toda decisão crítica permanece com um humano; dados pessoais são mascarados antes de chegar ao LLM; e os agentes se comunicam somente por quatro sinais estruturados.

Os requisitos estão agrupados por camada, nesta ordem: transversal (governança e princípios), back-end de dados e ingestão, back-end de agentes e subagentes, back-end de integração, governança e observabilidade, back-end de configuração e Gateway_LLM, contrato de API (fronteira entre front-end e back-end), front-end (Painel e telas) e metas de negócio e requisitos não funcionais. Os números dos requisitos e dos critérios foram mantidos, pois o design.md e a Matriz de rastreabilidade referenciam os IDs no formato N.M. Por isso, os requisitos podem aparecer fora da ordem numérica dentro dos grupos. Os limiares numéricos vêm do relatório. Itens que o relatório marca como "a definir" aparecem como premissas em aberto no final.

A separação entre camadas segue esta regra. O back-end faz cálculos, aplica regras, chama o LLM pelo Gateway_LLM, guarda e trata os dados e grava o Log_Estruturado. O front-end (Painel) cuida da apresentação e da interação e não calcula números de negócio: o Painel só exibe valores recebidos da API_Painel, e os únicos cálculos feitos no Painel são contadores de caracteres e de frases e a formatação de valores para exibição. O contrato da API_Painel (Requirement 46) é a fronteira entre as duas camadas. Quando um critério antigo exige comportamento das duas camadas, o requisito ganhou critérios novos no fim, com numeração em sequência, que citam o critério original e deixam explícita a parte de cada camada. A identidade visual e os componentes detalhados da interface ficam no spec olist-frontend-identidade-visual, que complementa os Requisitos 37 a 45.

A base de dados real foi adicionada à pasta Database_Olist, na raiz do workspace, em oito arquivos CSV (customers, geolocation, orders, order_items, order_payments, order_reviews, products e sellers). Como a base é histórica (2016–2018), todas as janelas temporais ("últimos 90 dias", "últimos 12 meses") são relativas a uma Data_Referencia configurável, cujo valor padrão é a data máxima do dataset, e não à data atual. A base não contém o arquivo product_category_name_translation, Opt_In, cupons e Alçada, lista de termos críticos, templates aprovados nem canal preferido do cliente. Esses itens são derivados dos dados ou fornecidos como Dados_Sinteticos configuráveis, conforme registrado em "Premissas e itens em aberto". Rotas, prazos e atrasos são derivados pela junção de orders, customers, order_items e sellers.

As palavras-chave EARS (WHEN, WHILE, IF, THEN, WHERE, THE, SHALL) permanecem em inglês por padrão do formato. O restante do texto está em português do Brasil.

## Classificação por camada

Legenda: BE = back-end; FE = front-end (Painel, Console_Admin e Prototipo_Navegavel); API = contrato da API_Painel; TR = transversal (princípio que vale para todas as camadas); NF = não funcional. Critérios acrescentados para separar a parte de cada camada aparecem na coluna de observação.

| Requisito | Camada | Responsável pela verificação | Observação |
|---|---|---|---|
| 1 Painel único e orquestração de eventos | TR (misto FE/BE) | Back-end e front-end | 1.2 a 1.6 são BE (Orquestrador); 1.1 e 1.7 são mistos. Novos: 1.8 e 1.11 (BE), 1.9 e 1.10 (FE). |
| 2 Decisão humana e papel da IA | TR | Governança de IA | Princípio para todos os agentes. Novos: 2.9 (BE) e 2.10 (FE) para o critério 2.5. |
| 3 Normalização do cadastro (Amigão S1) | BE | Back-end | Exibição do motivo em 40.3 e 40.12. |
| 4 Benchmark de preço (Amigão S2) | BE | Back-end | Cálculo por SQL e regra. |
| 5 Estimativa de frete (Amigão S3) | BE | Back-end | Destaque visual de sinal_pesa em 40.7. |
| 6 Risco logístico (Amigão S4) | BE | Back-end | — |
| 7 Regras e confiança (Amigão S5) | BE | Back-end e governança de IA | — |
| 8 Explicação e card do Amigão (S6) | BE | Back-end e governança de IA | Texto gerado pelo Subagente_IA; exibição em 40.2. |
| 9 Latência e limites do Amigão | BE (misto em 9.2 e 9.7) | Back-end e front-end | Novos: 9.8 (BE) e 9.9 (FE, remete a 40.4, 40.5 e 40.9). |
| 10 Detecção de atrasos (Reviews S1) | BE | Back-end | — |
| 11 Mascaramento de PII (Reviews S2) | BE | Back-end e privacidade | Novo: 11.12 (BE, fluxos dado_sensivel). 11.9 alterado (remoção de identificadores do texto). |
| 12 Classificação (Reviews S3) | BE | Back-end e governança de IA | Novo: 12.9 (BE, tom_agressivo). |
| 13 Roteamento e escalonamento (Reviews S4 e S5) | BE | Back-end | — |
| 14 Resumo, resposta e validação (Reviews S6 e S7) | BE | Back-end e governança de IA | Revalidação de resposta editada em 41.13. |
| 15 Avaliações baixas e consentimento | BE (misto em 15.1 e 15.2) | Back-end e front-end | Novos: 15.5 e 15.7 (BE), 15.6 (FE). |
| 16 Módulo Mercado: ranking (M1 S1 a S3) | BE | Back-end | Novo: 16.15 (BE, pesos do score_comb). 16.4 e 16.6 alterados. Decisão D-M4 (2026-12-23): 16.3 reescrito e novos 16.17 a 16.19 (BE, sazonalidade e perfil_insuficiente). |
| 17 Módulo Mercado: explicação e relatório (M1 S4) | BE (misto em 17.6) | Back-end e front-end | Novos: 17.10 (BE) e 17.11 (FE, remete a 42.2). Gate 6.6: 17.12 (BE, conteúdo do relatório semanal, A-06). |
| 18 Módulo Reativação: elegibilidade (M2 S1 a S3) | BE | Back-end | — |
| 19 Módulo Reativação: oferta e aprovação (M2 S4 a S6) | BE (19.10 é FE) | Back-end e front-end | Novos: 19.16 e 19.17 (BE). Interface em 43.3 a 43.8. |
| 20 Integração entre agentes por sinais | BE/TR | Back-end e arquitetura | Novos: 20.13 (BE) para 20.11 e 42.7, 20.14 (BE, validade do sinal). |
| 21 LGPD e política única de privacidade | BE/TR | Privacidade | Exibição mascarada em 38.3 e 38.9. Novos: 21.8 (API) e 21.9 (FE) para o opt-out registrado pelo seller (21.4). |
| 22 Observabilidade, auditoria e melhoria contínua | BE/TR | Back-end e governança de IA | Novos: 22.13 e 22.14 (BE), 22.15 (FE, tela Log/Auditoria). |
| 23 Controle de riscos operacionais | BE/TR | Governança de IA | Exibição de 23.4 em 40.2. |
| 24 Dados, arquitetura e implantação | BE/TR | Arquitetura e back-end | — |
| 25 Indicadores e metas de negócio | TR | Produto e negócio | Linhas de base calculadas no BE. |
| 26 Requisitos não funcionais de qualidade | NF | Back-end | — |
| 27 Ingestão e qualidade dos dados | BE | Back-end (dados) | — |
| 28 Configuração declarativa e versionada | BE | Back-end | Edição pela interface em 44.1. |
| 29 Herança e restrições da configuração | BE (misto em 29.7 e 29.8) | Back-end e front-end | Novos: 29.9 e 29.11 (BE), 29.10 e 29.12 (FE). |
| 30 Versionamento, rollback e recarga a quente | BE | Back-end | Novo: 30.9 (BE). Interface em 44.6 e 44.7. |
| 31 Gateway_LLM agnóstico de provedor | BE | Back-end | — |
| 32 Segredos e credenciais | BE (32.7 é FE) | Back-end e segurança | — |
| 33 Fallback, timeout e degradação graciosa | BE (33.6 e 33.8 são FE) | Back-end e front-end | Novo: 33.10 (BE). |
| 34 Observabilidade, custo e teste de conexão | BE (misto em 34.4 e 34.7) | Back-end e front-end | Novos: 34.8 (BE), 34.9 e 34.10 (FE). |
| 35 Validação de saída e privacidade | BE | Back-end e privacidade | — |
| 36 Modo_Simulado | BE (36.5 é FE) | Back-end e front-end | Novo: 36.7 (BE). |
| 37 Estrutura, navegação e acessibilidade do Painel | FE | Front-end e acessibilidade | Novo: 37.11 (BE) para 37.3 e 37.4. |
| 38 Transparência, estados e feedback | FE | Front-end | Novo: 38.9 (BE). Registro do feedback em 22.13. |
| 39 Chat_Agente | FE (39.2, 39.4, 39.6 e 39.9 são BE) | Front-end e back-end | Streaming definido em 46.2. |
| 40 Interface do Amigão | FE | Front-end | Novos: 40.11, 40.12 e 40.13 (BE). |
| 41 Interface do Reviews + Alertas | FE | Front-end | Novos: 41.10, 41.11, 41.12 e 41.13 (BE) e 41.14 (API, ordem da caixa de entrada). |
| 42 Interface do Olist Plus: Mercado | FE | Front-end | Novo: 42.8 (BE). Registro das ações em 17.10. Gate 6.6: 42.9 e 42.10 (FE, relatório semanal, A-06). |
| 43 Interface do Olist Plus: Reativação | FE | Front-end | Novos: 43.9 e 43.10 (BE) e 43.11 (API, ordem da fila). |
| 44 Console_Admin | FE | Front-end e segurança | Novos: 44.11 e 44.12 (BE). |
| 45 Protótipo navegável de front-end | FE | Front-end e produto | Novo: 45.9 (FE/API). |
| 46 Contrato de API entre front-end e back-end | API | Back-end e front-end | Fronteira entre as camadas. Novos: 46.12 e 46.14 (FE), 46.13 (BE). Gate 6.6: 46.15 (API, desfazer, A-02) e 46.16 (API, nome de exibição da categoria, A-07). |
| 47 Governança, segurança e conformidade com a LGPD | TR | Segurança e privacidade | BE: 47.1 a 47.5, 47.7 a 47.12. API: 47.6. NF: 47.9, 47.10 e 47.13 (documentação e processo). |
| 48 Critérios de decisão, priorização e explicação | TR | Governança de IA, back-end e front-end | BE: 48.1, 48.2, 48.6, 48.7, 48.9 a 48.11. API: 48.3 a 48.5 e 48.8. A exibição fica no spec de front-end. |

## Glossary

- **Plataforma**: Sistema integrado de agentes de IA para sellers da Olist, acessado por um painel único.
- **Painel**: Interface única do lojista na qual os três agentes exibem seus resultados.
- **Orquestrador**: Componente central que apenas encaminha eventos aos agentes e não toma decisões.
- **Seller**: Lojista do marketplace Olist, usuário principal da Plataforma. Também chamado de lojista.
- **Assinante**: Seller que contrata o Olist Plus e consulta o módulo M1.
- **Amigão**: Agente A2 de apoio ao cadastro e à precificação.
- **Reviews_Alertas**: Agente A3 de reputação, com modo proativo (atrasos) e reativo (avaliações e mensagens).
- **Olist_Plus**: Agente A4, composto pelos módulos Mercado (M1) e Reativação (M2).
- **Modulo_Mercado**: Módulo M1 de inteligência de mercado por categoria e UF.
- **Modulo_Reativacao**: Módulo M2 de reativação da segunda compra.
- **Subagente**: Componente de um agente, classificado como SQL, REGRA ou IA.
- **Subagente_SQL**: Subagente que calcula métricas por consulta SQL sobre o schema permitido.
- **Subagente_Regra**: Subagente que aplica política determinística e auditável, sem LLM.
- **Subagente_IA**: Subagente que usa o LLM apenas para tarefas de linguagem.
- **Gateway_LLM**: Camada que recebe contexto pequeno, estruturado e auditável e o encaminha ao LLM.
- **Normalizador**: Subagente S1 do Amigão que valida e padroniza o cadastro.
- **Benchmark_Preco**: Subagente S2 do Amigão que calcula a faixa histórica de preço.
- **Estimador_Frete**: Subagente S3 do Amigão que estima o frete e sua razão com o preço.
- **Risco_Logistico**: Subagente S4 do Amigão que classifica o risco de atraso por rota.
- **Regras_Confianca**: Subagente S5 do Amigão que consolida a confiança do resultado.
- **Explicador_Amigao**: Subagente S6 do Amigão que redige o card de resumo.
- **Detector_Atraso**: Subagente S1 do Reviews_Alertas que detecta pedidos atrasados ou iminentes.
- **Mascarador_PII**: Subagente S2 do Reviews_Alertas que enriquece o contexto e mascara dados pessoais.
- **Classificador**: Subagente S3 do Reviews_Alertas que classifica motivo, sentimento e severidade.
- **Roteador_Risco**: Subagente S4 do Reviews_Alertas que decide se o risco é alto.
- **Decisor_Escalonamento**: Subagente S5 do Reviews_Alertas que decide o escalonamento ao atendimento humano.
- **Redator_Review**: Subagente S6 do Reviews_Alertas que resume o caso e sugere uma resposta.
- **Validador_Review**: Subagente S7 do Reviews_Alertas que valida o card antes da exibição.
- **Card**: Saída estruturada apresentada ao seller no Painel.
- **PII**: Dados pessoais identificáveis, protegidos pela LGPD.
- **LGPD**: Lei Geral de Proteção de Dados Pessoais.
- **Opt_In**: Consentimento explícito do cliente para receber contato.
- **Amostra_Minima**: Número mínimo de observações comparáveis (30) para gerar resultado confiável.
- **Dados_Insuficientes**: Estado informado quando a Amostra_Minima não é atingida.
- **Alcada**: Faixa aprovada de valores de cupom, com piso e teto.
- **Janela_Tipica**: Intervalo, em dias após a compra, em que a categoria costuma ter recompra, definido por abre_em_dias e encerra_em_dias (exemplo do relatório: 14 e 26).
- **Segunda_Janela**: Janela de reativação seguinte à janela vigente. A Janela_Tipica se repete em ciclos de duração D = encerra_em_dias − abre_em_dias + 1, contados a partir da última compra, e a janela k corresponde ao intervalo [abre_em_dias + (k−1)·D, encerra_em_dias + (k−1)·D] em dias. Quando o cliente tem reclamação em aberto durante a janela vigente, o envio fica bloqueado nessa janela e só pode ocorrer na janela seguinte (Segunda_Janela) se a reclamação estiver resolvida.
- **Preco_Alvo**: Preço sugerido pelo Amigão, calculado de forma determinística como o p50 (mediana) do Benchmark_Preco da Categoria_Canonica nos 90 dias anteriores à Data_Referencia, arredondado a 2 casas decimais. É nulo, com motivo, quando há dados insuficientes.
- **Parametro_Calibravel**: Valor padrão de configuração sem número definido no relatório, revisado no checkpoint mensal de PDCA.
- **RFM**: Recência, frequência e valor monetário do cliente.
- **Grupo_Controle**: Grupo de clientes elegíveis que não recebe a reativação, usado para medir ganho incremental.
- **PDCA**: Ciclo Plan-Do-Check-Act usado para versionar e revisar políticas e regras.
- **Log_Estruturado**: Registro auditável de eventos, sinais, decisões e resultados.
- **Sinal**: Mensagem estruturada entre agentes. Os únicos sinais autorizados são risco_logistico_alto, log_de_jornada, atendimento_recentemente_aberto e padrao_recorrente.
- **Dataset_Olist**: Base pública da Olist (2016–2018) fornecida como os oito arquivos CSV da pasta Database_Olist: olist_customers_dataset, olist_geolocation_dataset, olist_orders_dataset, olist_order_items_dataset, olist_order_payments_dataset, olist_order_reviews_dataset, olist_products_dataset e olist_sellers_dataset. O arquivo product_category_name_translation não faz parte da base fornecida.
- **Data_Referencia**: Data configurável que substitui a data atual em todos os cálculos de janela temporal e de atraso. O valor padrão é a data máxima de order_purchase_timestamp do Dataset_Olist.
- **Carga_CSV**: Processo que lê os arquivos do Dataset_Olist, valida os dados e os grava no schema da Plataforma.
- **Relatorio_Qualidade**: Registro gerado pela Carga_CSV com contagens de linhas lidas, aceitas, rejeitadas, nulos por campo e violações de integridade referencial.
- **Dados_Sinteticos**: Dados configuráveis e identificados como fictícios, usados para o que o Dataset_Olist não contém: Opt_In, cupons e Alcada, termos críticos, termos proibidos, templates aprovados e canal preferido do cliente.
- **Categoria_Canonica**: Nome padronizado de categoria de produto, derivado de product_category_name por tabela de sinonímia e, quando fornecida, pela tradução para inglês.
- **Cliente_Unico**: Pessoa identificada por customer_unique_id, que pode ter vários customer_id em pedidos distintos.
- **Rota**: Par formado pela UF do seller (seller_state) e pela UF do cliente (customer_state), derivado da junção de orders, order_items, sellers e customers.
- **Configuracao_Agente**: Documento declarativo e versionado (YAML ou JSON), validado por esquema, que define o comportamento de um agente ou Subagente: habilitação, Perfil_LLM, parâmetros do LLM, prompt, limites, idioma e flags de guardrails.
- **Configuracao_Global**: Configuracao_Agente padrão da qual os agentes e Subagentes herdam valores.
- **Versao_Configuracao**: Registro imutável de uma Configuracao_Agente com número de versão, data e responsável.
- **Recarga_Quente**: Aplicação de uma Configuracao_Agente validada sem reiniciar a Plataforma.
- **Provedor_LLM**: Fornecedor de modelo de linguagem suportado pela Plataforma: OpenAI, Anthropic, Google Gemini, Azure OpenAI, AWS Bedrock, Ollama ou modelo local com endpoint compatível com a API da OpenAI, e Modo_Simulado.
- **Perfil_LLM**: Conjunto nomeado formado por Provedor_LLM, modelo, endpoint, referência de segredo e parâmetros do LLM.
- **Perfil_Local**: Perfil_LLM cujo endpoint é executado na infraestrutura controlada pela Olist, sem envio de dados a terceiros.
- **Adaptador_LLM**: Interface única e agnóstica de provedor, exposta pelo Gateway_LLM, que traduz requisições e respostas para cada Provedor_LLM.
- **Cadeia_Fallback**: Lista ordenada de Perfis_LLM tentados em sequência quando um perfil falha por erro, timeout ou limite de taxa.
- **Cofre_Segredos**: Armazenamento seguro de chaves de API e credenciais, incluindo variáveis de ambiente do servidor.
- **Modo_Simulado**: Modo de operação com resposta determinística gerada localmente, sem chamada de rede, usado em demonstração e testes.
- **Texto_Padrao**: Texto fixo, derivado de template e dos números já calculados, usado quando nenhum Perfil_LLM da Cadeia_Fallback responde.
- **Degradacao_Graciosa**: Comportamento em que a falha do LLM mantém a exibição dos números calculados por SQL e regras, substituindo apenas o texto por Texto_Padrao.
- **Orcamento_LLM**: Limite configurável de tokens ou de custo por agente em um período.
- **Chat_Agente**: Área de conversa em linguagem natural associada a um agente no Painel.
- **Console_Admin**: Área de Configurações do Painel para administrar Configuracao_Agente, Perfis_LLM e o Modo_Simulado.
- **Administrador**: Usuário autorizado a usar o Console_Admin.
- **Persona_Seller**: Seller do Dataset_Olist selecionado no cabeçalho do Painel para representar o usuário na demonstração.
- **API_Painel**: Interface de comunicação entre o front-end e o back-end da Plataforma.
- **Esquema_Card**: Esquema JSON validável que descreve a estrutura de cada tipo de Card trocado pela API_Painel.
- **Prototipo_Navegavel**: Aplicação web interativa de front-end, executada com Modo_Simulado e dados de exemplo derivados do Dataset_Olist, para validação com o usuário antes da implementação.
- **Selo_IA**: Indicação visual "IA rascunho: requer aprovação humana" exibida em conteúdo gerado por LLM.
- **Matriz_Decisao**: Tabela por agente com cada decisão, o subagente, o tipo (SQL, REGRA, IA ou humano), o critério, o limiar, o parâmetro de configuração e o Nivel_Autonomia.
- **Nivel_Autonomia**: Classificação do que o agente faz sozinho: N0 (cálculo e classificação determinísticos), N1 (efeito interno com regra fechada e log), N2 (sugestão que exige aprovação humana) e N3 (proibido, sem caminho no código).
- **ROPA**: Registro das operações de tratamento de dados pessoais, com finalidade, base legal proposta, dados, retenção e responsável por fluxo.
- **RIPD**: Relatório de Impacto à Proteção de Dados Pessoais, exigido antes do piloto com Perfil_LLM não local.
- **Retencao**: Prazo, em dias contados a partir da Data_Referencia, durante o qual um registro com dado pessoal é mantido antes do expurgo (parâmetro retencao_dias).
- **Titular**: Pessoa a quem os dados pessoais se referem, identificada na Plataforma por cliente_pseudo.
- **Tom_Agressivo**: Indicador booleano tom_agressivo devolvido pelo Classificador (S3) quando o texto do cliente tem tom agressivo.
- **Categorias_Criticas**: Lista categorias_criticas da Configuracao_Agente do Reviews_Alertas, vazia por padrão, que eleva a severidade do atraso a "alta".
- **Score_Comb**: Pontuação provisória das oportunidades do Modulo_Mercado, soma ponderada de demanda, espaço de entrada e concorrência (critério 16.6).

## Requirements

### Requirement 1: Painel único e orquestração de eventos

**User Story:** Como seller, quero acessar todos os agentes em um único painel, para que eu receba análises em um só lugar e mantenha a decisão final.

#### Acceptance Criteria

1. THE Plataforma SHALL disponibilizar ao seller um Painel único no qual os três agentes exibem seus Cards.
2. WHEN um seller abre ou edita o cadastro de um produto, THE Orquestrador SHALL encaminhar o evento ao Amigão.
3. WHEN o prazo de entrega de um pedido vence, uma nova avaliação é registrada ou uma mensagem do cliente é recebida, THE Orquestrador SHALL encaminhar o evento ao Reviews_Alertas.
4. WHEN um assinante consulta o chat, a base de dados é atualizada ou o relatório semanal é gerado, THE Orquestrador SHALL encaminhar o evento ao Modulo_Mercado.
5. WHEN um pedido é entregue ou o agendador diário é executado, THE Orquestrador SHALL encaminhar o evento ao Modulo_Reativacao.
6. THE Orquestrador SHALL encaminhar eventos e sinais validados sem tomar decisões de negócio.
7. WHEN um agente conclui o processamento, THE Plataforma SHALL devolver a saída ao Painel.
8. WHEN um agente conclui o processamento, THE API_Painel SHALL entregar ao Painel o Card do agente validado pelo Esquema_Card, para atender aos critérios 1.1 e 1.7.
9. WHEN a API_Painel entrega um Card, THE Painel SHALL exibir o Card na área do agente de origem, para atender aos critérios 1.1 e 1.7.
10. WHEN o seller abre ou envia o formulário de cadastro de um produto, THE Painel SHALL enviar o evento correspondente à API_Painel, para atender ao critério 1.2.
11. WHEN a API_Painel recebe um evento do Painel, THE API_Painel SHALL repassar o evento ao Orquestrador, para atender aos critérios 1.2 e 1.4.

### Requirement 2: Decisão humana e papel da IA

**User Story:** Como gestor de governança de IA, quero que a IA apenas organize e explique resultados calculados, para que as decisões críticas permaneçam humanas.

#### Acceptance Criteria

1. THE Plataforma SHALL calcular todos os números, faixas e gatilhos por Subagente_SQL ou Subagente_Regra.
2. THE Gateway_LLM SHALL restringir o uso do LLM a tarefas de linguagem: resumir, classificar, redigir rascunho e explicar números já calculados.
3. WHEN um Subagente_IA recebe entrada, THE Gateway_LLM SHALL fornecer apenas contexto estruturado e pequeno, sem dados pessoais.
4. IF um Subagente_IA precisa citar um número ausente da entrada estruturada, THEN THE Subagente_IA SHALL omitir o trecho correspondente.
5. THE Plataforma SHALL exigir aprovação humana antes de qualquer envio ao cliente.
6. THE Plataforma SHALL manter a decisão final com o humano em todos os fluxos do Amigão, do Reviews_Alertas e do Olist_Plus.
7. WHEN um Subagente_IA gera um texto, THE Plataforma SHALL versionar o rascunho e registrar o comportamento fora do esperado no Log_Estruturado.
8. THE Plataforma SHALL aplicar a mesma estrutura de cinco etapas a cada agente: gatilho, processamento determinístico, processamento por IA quando agrega valor, validação e decisão humana.
9. WHEN o Painel informa a aprovação humana de um conteúdo destinado ao cliente, THE API_Painel SHALL registrar a aprovação no Log_Estruturado antes de liberar qualquer envio, para atender ao critério 2.5.
10. THE Painel SHALL exibir um controle explícito de aprovação em todo conteúdo destinado ao cliente, para atender ao critério 2.5.

### Requirement 3: Normalização do cadastro (Amigão S1)

**User Story:** Como seller, quero que meu cadastro seja validado e padronizado, para que a análise de preço use dados consistentes.

#### Acceptance Criteria

1. WHEN o seller abre ou edita o cadastro de um produto, THE Normalizador SHALL validar tipos e presença dos campos de entrada.
2. WHEN a validação detecta inconsistência grave, THE Normalizador SHALL retornar status "invalido" com o motivo_invalido correspondente.
3. THE Normalizador SHALL mapear a categoria informada para a Categoria_Canonica por tabela de sinonímia derivada dos valores distintos de product_category_name do Dataset_Olist.
4. IF a categoria informada não possui mapeamento, THEN THE Normalizador SHALL retornar status "categoria_nao_mapeada" e interromper a cadeia do Amigão.
5. THE Normalizador SHALL padronizar o peso em gramas, as dimensões em centímetros e o preço em BRL com duas casas decimais.
6. THE Normalizador SHALL calcular a dimensão em cm³ como (altura × largura × comprimento) dividido pelo fator de cubagem.
7. IF o fator de cubagem está ausente ou é zero, THEN THE Normalizador SHALL registrar o aviso "cubagem_indefinida" e prosseguir.
8. IF o preço pretendido é menor ou igual a zero, THEN THE Normalizador SHALL retornar motivo_invalido "preco_nao_positivo".
9. IF a UF do vendedor é inválida, THEN THE Normalizador SHALL retornar motivo_invalido "uf_invalida".
10. THE Normalizador SHALL registrar avisos sem alterar os valores originais informados.
11. WHEN o mesmo id_formulario é reenviado, THE Normalizador SHALL retornar o mesmo resultado (idempotência).
12. THE Normalizador SHALL mapear os campos product_weight_g, product_length_cm, product_height_cm e product_width_cm do Dataset_Olist para peso e dimensões do cadastro.
13. THE Normalizador SHALL tratar product_name_lenght e product_description_lenght como nomes de campo do Dataset_Olist, preservando a grafia "lenght" na Carga_CSV.
14. IF peso ou dimensão do produto está nulo no Dataset_Olist, THEN THE Normalizador SHALL registrar o aviso "dimensao_ausente" e excluir o produto do cálculo de faixa de cubagem.

### Requirement 4: Benchmark de preço (Amigão S2)

**User Story:** Como seller, quero comparar meu preço com o histórico de mercado, para que eu avalie se estou dentro da faixa praticada.

#### Acceptance Criteria

1. WHEN o cadastro é normalizado com status "valido" ou "com_avisos", THE Benchmark_Preco SHALL calcular p25, p50, p75 e n dos valores de price de olist_order_items_dataset da Categoria_Canonica nos 90 dias anteriores à Data_Referencia, considerando apenas pedidos com order_status "delivered".
2. THE Benchmark_Preco SHALL calcular o percentil do preço pretendido na distribuição, de 0 a 100.
3. THE Benchmark_Preco SHALL classificar a posição como "abaixo_da_faixa", "dentro_da_faixa" ou "acima_da_faixa".
4. THE Benchmark_Preco SHALL incluir a Data_Referencia utilizada e n em todo resultado.
5. IF n é menor que 30 ou não há vendas válidas no período, THEN THE Benchmark_Preco SHALL retornar dados_insuficientes verdadeiro com o motivo e sem classificar a posição.
6. IF a categoria não existe no schema, THEN THE Benchmark_Preco SHALL retornar p25, p50 e p75 iguais a 0, n igual a 0 e motivo "categoria_ausente".
7. WHEN dados_insuficientes é falso, THE Benchmark_Preco SHALL calcular o Preco_Alvo como o p50 dos valores de price da Categoria_Canonica nos 90 dias anteriores à Data_Referencia, arredondado a 2 casas decimais.
8. IF dados_insuficientes é verdadeiro, THEN THE Benchmark_Preco SHALL retornar o Preco_Alvo nulo com o motivo correspondente.
9. THE Benchmark_Preco SHALL incluir junto ao Preco_Alvo a base de cálculo, formada por n e Data_Referencia.
10. THE Benchmark_Preco SHALL calcular o Preco_Alvo por Subagente_SQL ou Subagente_Regra, sem uso de LLM.

### Requirement 5: Estimativa de frete (Amigão S3)

**User Story:** Como seller, quero saber o peso do frete sobre o preço, para que eu perceba o impacto no valor final ao cliente.

#### Acceptance Criteria

1. WHEN o cadastro é normalizado, THE Estimador_Frete SHALL calcular frete_medio e frete_p75 a partir de freight_value de olist_order_items_dataset, filtrando por seller_state de origem, Categoria_Canonica e faixa de cubagem nos 90 dias anteriores à Data_Referencia.
2. THE Estimador_Frete SHALL calcular frete_sobre_preco_pct como (frete_medio ÷ preço pretendido) × 100.
3. THE Estimador_Frete SHALL calcular o desvio do frete em relação à mediana da categoria.
4. WHEN frete_sobre_preco_pct é maior que 20, THE Estimador_Frete SHALL ativar o sinal_pesa.
5. IF n é menor que 30, THEN THE Estimador_Frete SHALL marcar amostra_baixa verdadeiro.
6. IF o preço pretendido é zero, THEN THE Estimador_Frete SHALL retornar frete_sobre_preco_pct igual a 0 e sinal_pesa falso.
7. THE Estimador_Frete SHALL manter cache por categoria, UF de origem e faixa de peso com TTL de 24 horas.
8. THE Estimador_Frete SHALL abster-se de recomendar região de destino.

### Requirement 6: Risco logístico (Amigão S4)

**User Story:** Como seller, quero conhecer o risco de atraso da minha rota, para que eu decida com mais segurança.

#### Acceptance Criteria

1. WHEN o cadastro é normalizado, THE Risco_Logistico SHALL calcular prazo_medio_dias e prob_atraso por Rota nos 12 meses anteriores à Data_Referencia, derivando a UF de origem de seller_state e a UF de destino de customer_state pela junção de orders, order_items, sellers e customers.
2. THE Risco_Logistico SHALL considerar atraso quando order_delivered_customer_date excede order_estimated_delivery_date em pelo menos 1 dia.
3. THE Risco_Logistico SHALL classificar o risco como "baixa" para prob_atraso até 5%, "media" entre 5% e 15% e "alta" acima de 15%.
4. THE Risco_Logistico SHALL classificar confianca_rota como "alta" para n maior ou igual a 200, "media" para n entre 30 e 199 e "baixa" para n menor que 30.
5. THE Risco_Logistico SHALL cobrir as 27 UFs de destino.
6. IF a rota não possui dados, THEN THE Risco_Logistico SHALL retornar prob_atraso 0, classe "baixa", confianca_rota "baixa" e um aviso.
7. THE Risco_Logistico SHALL manter cache com TTL de 12 horas.
8. THE Risco_Logistico SHALL calcular prazo_medio_dias como a diferença entre order_delivered_customer_date e order_purchase_timestamp, considerando apenas pedidos com order_delivered_customer_date preenchida.
9. IF order_delivered_customer_date ou order_estimated_delivery_date está nula, THEN THE Risco_Logistico SHALL excluir o pedido do cálculo de prob_atraso e contabilizá-lo no Relatorio_Qualidade.

### Requirement 7: Regras e confiança (Amigão S5)

**User Story:** Como gestor de governança de IA, quero uma política fixa de confiança, para que o resultado seja auditável.

#### Acceptance Criteria

1. THE Regras_Confianca SHALL calcular n_min como o menor n entre Benchmark_Preco, Estimador_Frete e Risco_Logistico.
2. THE Regras_Confianca SHALL classificar confianca_agente como "alta" para n_min maior ou igual a 30, "media" para n_min entre 10 e 29 e "baixa" para n_min menor que 10.
3. IF qualquer subagente S2, S3 ou S4 indica dados insuficientes, THEN THE Regras_Confianca SHALL marcar dados_insuficientes verdadeiro.
4. THE Regras_Confianca SHALL ativar limites_ativos.fora_faixa quando a posição for diferente de "dentro_da_faixa".
5. THE Regras_Confianca SHALL ativar limites_ativos.sinal_pesa conforme o sinal do Estimador_Frete.
6. THE Regras_Confianca SHALL listar até 3 motivos curtos de confiança baixa.
7. IF o Risco_Logistico retorna classe "alta" com confianca_rota "baixa", THEN THE Regras_Confianca SHALL manter o risco explícito.
8. WHEN a política de confiança muda, THE Plataforma SHALL registrar a mudança por PDCA com versão, data e responsável.

### Requirement 8: Explicação e card do Amigão (S6)

**User Story:** Como seller, quero um resumo curto e claro da análise, para que eu entenda e decida rapidamente.

#### Acceptance Criteria

1. WHEN as saídas de S1 a S5 estão consolidadas, THE Explicador_Amigao SHALL gerar até 3 frases e de 1 a 3 bullets de recomendação, com cerca de 350 caracteres no total.
2. WHILE confianca_agente é "alta", THE Explicador_Amigao SHALL usar tom direto.
3. WHILE confianca_agente é "media" ou "baixa", ou dados_insuficientes é verdadeiro, THE Explicador_Amigao SHALL usar tom neutro-conservador.
4. WHEN sinal_pesa é verdadeiro, THE Explicador_Amigao SHALL mencionar que o frete pesa sobre o preço, sem prescrever ação.
5. WHEN fora_faixa é verdadeiro, THE Explicador_Amigao SHALL mencionar que o preço está fora da faixa dos últimos 90 dias e citar como valor exato somente o Preco_Alvo recebido na entrada estruturada.
6. WHEN dados_insuficientes é verdadeiro, THE Explicador_Amigao SHALL informar "dados insuficientes" e sugerir acumular mais vendas comparáveis.
7. THE Explicador_Amigao SHALL escrever em português do Brasil, sem emojis e sem jargões técnicos.
8. THE Explicador_Amigao SHALL gerar o card_resumo com Preco_Alvo, faixa, frete, risco e confiança.
9. THE Explicador_Amigao SHALL omitir promessas de prazo, troca ou reembolso, atribuição de culpa, recomendação de região ou canal externo e qualquer valor de preço diferente do Preco_Alvo recebido na entrada estruturada.
10. WHEN o Preco_Alvo recebido não é nulo, THE Explicador_Amigao SHALL citar o Preco_Alvo com o valor exato do JSON de entrada.
11. IF o Preco_Alvo recebido é nulo, THEN THE Explicador_Amigao SHALL informar o motivo recebido e omitir qualquer valor de preço sugerido.

### Requirement 9: Latência e limites do Amigão

**User Story:** Como seller, quero a análise em poucos segundos e sem alterações automáticas, para que eu mantenha o controle.

#### Acceptance Criteria

1. WHEN o seller abre ou edita o cadastro, THE Amigão SHALL entregar o card completo em até 3 segundos.
2. THE Amigão SHALL preencher o campo de preço com o Preco_Alvo somente após o seller acionar "aplicar preço sugerido" e confirmar.
3. THE Amigão SHALL usar apenas dados do schema da plataforma, sem fontes externas.
4. WHEN o seller aceita o preço sugerido, ajusta o preço ou ignora a recomendação, THE Amigão SHALL registrar a ação e a utilidade percebida no Log_Estruturado.
5. THE Amigão SHALL limitar-se ao cadastro e à precificação.
6. THE Amigão SHALL usar cache determinístico, sem substituir cache por inferência.
7. WHEN o campo de preço é preenchido com o Preco_Alvo, THE Amigão SHALL permitir ao seller editar o valor antes de salvar o cadastro.
8. WHEN o Painel informa a confirmação, o ajuste ou a recusa do preço sugerido, THE API_Painel SHALL registrar a ação do seller no Log_Estruturado, para atender aos critérios 9.2 e 9.4.
9. THE Painel SHALL atender à parte de interface dos critérios 9.2 e 9.7 conforme os critérios 40.4, 40.5, 40.6 e 40.9.

### Requirement 10: Detecção de atrasos (Reviews S1)

**User Story:** Como operações, quero identificar pedidos em risco antes da avaliação, para que o seller aja de forma preventiva.

#### Acceptance Criteria

1. WHEN o prazo de um pedido vence, THE Detector_Atraso SHALL calcular dias_diff como a Data_Referencia menos order_estimated_delivery_date, ou como order_delivered_customer_date menos order_estimated_delivery_date quando o pedido já foi entregue.
2. WHEN dias_diff é maior ou igual a 1, THE Detector_Atraso SHALL marcar o pedido como "atrasado".
3. THE Detector_Atraso SHALL atribuir severidade provisória "baixa" para atraso de 1 a 3 dias, "media" de 4 a 7 dias e "alta" acima de 7 dias ou quando a Categoria_Canonica do pedido consta na lista categorias_criticas da Configuracao_Agente do Reviews_Alertas. A lista categorias_criticas é um Parametro_Calibravel e vem vazia por padrão até a Olist defini-la. Os limites de 3 e 7 dias também são Parametros_Calibraveis. O vocabulário de severidade é único em toda a Plataforma: "baixa", "media" e "alta" (o valor "leve" deixa de existir).
4. WHEN dias_diff está entre -1 (inclusive) e 1 (exclusive) e o p95 do prazo real da rota excede o prazo previsto, THE Detector_Atraso SHALL marcar o pedido como "iminente".
5. THE Detector_Atraso SHALL descartar pedidos no prazo e pedidos com order_status "delivered", "canceled" ou "unavailable" sem entrega registrada.
6. IF order_estimated_delivery_date está ausente, THEN THE Detector_Atraso SHALL descartar o pedido com aviso.
7. IF a Data_Referencia não está configurada, THEN THE Detector_Atraso SHALL usar a data máxima de order_purchase_timestamp do Dataset_Olist.
8. WHEN um pedido é marcado como atrasado ou iminente, THE Reviews_Alertas SHALL alertar o seller antes da avaliação do cliente.
9. IF o pedido possui order_delivered_customer_date nula e order_status diferente de "delivered", THEN THE Detector_Atraso SHALL tratar o pedido como não entregue e aplicar as regras de atraso e iminência sobre a Data_Referencia.

### Requirement 11: Mascaramento de PII e enriquecimento (Reviews S2)

**User Story:** Como encarregado de privacidade, quero que nenhum dado pessoal chegue ao LLM, para que a Plataforma cumpra a LGPD.

#### Acceptance Criteria

1. WHEN um caso é aberto, THE Mascarador_PII SHALL substituir os campos PII por "<mascarado>".
2. THE Mascarador_PII SHALL atribuir um cliente_pseudo por hash determinístico, estável entre eventos.
3. THE Mascarador_PII SHALL montar o contexto do pedido estruturado e o histórico mascarado com agregados, sem lista nominal.
4. THE Mascarador_PII SHALL definir o canal preferido do cliente a partir de Dados_Sinteticos, pois o Dataset_Olist não contém canal preferido.
5. WHEN há reclamação anterior em aberto, THE Mascarador_PII SHALL marcar tem_reclamacao_anterior verdadeiro.
6. IF a PII está incompleta, THEN THE Mascarador_PII SHALL mascarar todos os campos com "<mascarado>".
7. IF não há histórico, THEN THE Mascarador_PII SHALL retornar agregados zerados.
8. THE Gateway_LLM SHALL receber somente textos já mascarados.
9. THE Mascarador_PII SHALL tratar como PII os campos customer_id, customer_unique_id, customer_zip_code_prefix e customer_city e substituí-los por "<mascarado>" ou por cliente_pseudo antes de qualquer envio ao Gateway_LLM. THE Mascarador_PII SHALL remover de review_comment_title e review_comment_message os identificadores e-mail, telefone, CPF, nomes de pessoa e endereço, substituindo cada ocorrência por "<mascarado>", antes de qualquer envio ao Gateway_LLM. O texto livre resultante só pode seguir ao Gateway_LLM nos fluxos do critério 11.12.
10. THE Mascarador_PII SHALL gerar cliente_pseudo por hash determinístico de customer_unique_id.
11. IF review_comment_message ou review_comment_title está nulo ou vazio, THEN THE Mascarador_PII SHALL repassar o campo como texto vazio, sem preenchimento artificial.
12. THE Configuracao_Global SHALL classificar como "dado_sensivel" os fluxos Reviews_Alertas S3 (Classificador) e S6 (Redator_Review), de modo que o texto de avaliação e de mensagem do cliente só seja processado por Perfil_Local ou por Modo_Simulado, conforme os critérios 35.5 e 35.6. Essa classificação resolve a decisão em aberto D9 para esses fluxos.

### Requirement 12: Classificação de avaliações e mensagens (Reviews S3)

**User Story:** Como atendimento, quero que avaliações sejam classificadas por motivo, sentimento e severidade, para que eu priorize os casos.

#### Acceptance Criteria

1. WHEN uma avaliação ou mensagem mascarada é recebida, THE Classificador SHALL atribuir um motivo entre "atraso", "embalagem", "produto", "frete", "atendimento" e "outros".
2. THE Classificador SHALL atribuir sentimento entre "positivo", "neutro" e "negativo".
3. THE Classificador SHALL atribuir severidade entre "baixa", "media" e "alta".
4. THE Classificador SHALL calcular confianca_clf entre 0,0 e 1,0 e compor uma observacao_curta de uma frase.
5. WHEN tem_reclamacao_anterior é verdadeiro e a severidade é "baixa", THE Classificador SHALL elevar a severidade para "media" sem alterar o motivo. A elevação altera a severidade exibida, e o ponto de reincidência do critério 13.1 é contado à parte no score do Roteador_Risco. Essa contagem em dois pontos é intencional.
6. IF o comentário está vazio, THEN THE Classificador SHALL retornar motivo "outros", confianca_clf 0,2 e severidade "baixa".
7. IF o texto é contraditório, THEN THE Classificador SHALL retornar confianca_clf menor que 0,6 e registrar a nota na observacao_curta.
8. THE Classificador SHALL classificar sem decidir escalonamento, redigir resposta ou prometer qualquer ação ao cliente.
9. THE Classificador SHALL devolver o campo booleano tom_agressivo, que indica se o texto do cliente tem tom agressivo. A classificação é tarefa de linguagem permitida ao LLM, e a decisão que usa o campo é da regra, conforme os critérios 13.7 e 23.1.

### Requirement 13: Roteamento de risco e escalonamento (Reviews S4 e S5)

**User Story:** Como atendimento, quero que casos críticos cheguem a uma pessoa, para que nenhum caso grave seja tratado só pela IA.

#### Acceptance Criteria

1. WHEN a classificação é concluída, THE Roteador_Risco SHALL calcular o score somando 2 para severidade "alta", 1 para motivo "atendimento" com sentimento "negativo" e 1 para reclamação anterior com severidade final diferente de "baixa". A severidade final é a recebida do Classificador depois da elevação do critério 12.5. A reclamação anterior contribui, portanto, com 1 ponto sempre que tem_reclamacao_anterior é verdadeiro, e essa contagem é intencional. Exemplo: um caso de severidade "baixa" com reclamação anterior vira "media", soma 1 ponto e não atinge o limiar 2.
2. WHEN o score é maior ou igual a 2, THE Roteador_Risco SHALL marcar risco_alto verdadeiro.
3. IF confianca_clf é menor que 0,4, THEN THE Roteador_Risco SHALL manter o score em 0.
4. IF a classificação está ausente, THEN THE Roteador_Risco SHALL assumir severidade "baixa" e score 0.
5. WHEN risco_alto é verdadeiro, THE Decisor_Escalonamento SHALL escalar ao atendimento humano com motivo "risco_alto".
6. WHEN o comentário contém termo crítico de lista fechada ou envolve fraude, questão jurídica, dano ou ameaça, THE Decisor_Escalonamento SHALL escalar ao atendimento humano.
7. WHEN o Classificador devolve tom_agressivo verdadeiro, ou o texto mascarado contém termo da lista de termos agressivos dos Dados_Sinteticos, THE Decisor_Escalonamento SHALL escalar ao atendimento humano com motivo "tom_severo". O opt-out preventivo exige as duas condições ao mesmo tempo, conforme o critério 23.1.
8. IF já existe atendimento humano aberto para o cliente, THEN THE Decisor_Escalonamento SHALL escalar ao atendimento humano.
9. IF há dúvida sobre a necessidade de escalonar, THEN THE Decisor_Escalonamento SHALL escalar ao atendimento humano. Há dúvida quando o texto é contraditório (critério 12.7), quando confianca_clf é menor que 0,6 ou quando a classificação está ausente. O limiar 0,6 é um Parametro_Calibravel.
10. WHEN uma reclamação grave é escalada, THE Reviews_Alertas SHALL encaminhá-la também ao Jurídico.
11. THE Roteador_Risco SHALL aplicar regras fixas, sem uso de LLM.

### Requirement 14: Resumo, resposta sugerida e validação (Reviews S6 e S7)

**User Story:** Como seller, quero um resumo do caso e um rascunho de resposta empática, para que eu responda rápido e com segurança.

#### Acceptance Criteria

1. WHEN um caso não é escalado, THE Redator_Review SHALL gerar um resumo de até 2 frases e uma resposta sugerida de até 4 frases para revisão do seller.
2. THE Redator_Review SHALL recomendar o tom "empatico", "neutro" ou "formal" conforme o canal.
3. WHEN o comentário é positivo, THE Redator_Review SHALL usar tom neutro e agradecer.
4. THE Redator_Review SHALL omitir promessa de reembolso, troca, prazo ou decisão final e omitir atribuição de culpa.
5. THE Redator_Review SHALL utilizar somente o conteúdo permitido dentro de template de mensagem aprovado.
6. THE Redator_Review SHALL entregar o rascunho ao seller sem enviar mensagem direta ao cliente.
7. WHEN um rascunho é gerado, THE Validador_Review SHALL detectar vazamento de PII por expressão regular.
8. IF o Validador_Review detecta vazamento de PII, THEN THE Validador_Review SHALL descartar o card com o check "vazamento_pii".
9. IF o Validador_Review detecta termo proibido ou tom agressivo no rascunho, THEN THE Validador_Review SHALL reprovar o card com o check "termo_proibido" ou "tom_agressivo", sem reescrever o texto. O Validador_Review só aprova ou reprova. O Redator_Review, e não o Validador_Review, gera uma nova versão do rascunho quando o seller pede (R-19).
10. THE Validador_Review SHALL verificar o limite de 2 frases no resumo e 4 frases na resposta.
11. IF o card é ilegível, THEN THE Validador_Review SHALL descartá-lo com o check "card_ilegivel".

### Requirement 15: Tratamento de avaliações baixas e consentimento

**User Story:** Como seller, quero que avaliações baixas sejam tratadas, para que minha reputação seja protegida.

#### Acceptance Criteria

1. WHEN uma avaliação de uma ou duas estrelas é registrada, THE Reviews_Alertas SHALL classificá-la e apresentar o card ao seller.
2. THE Reviews_Alertas SHALL registrar o tempo até a primeira resposta de cada caso.
3. WHERE o contato com o cliente é necessário, THE Reviews_Alertas SHALL verificar o Opt_In explícito do cliente antes de preparar a sugestão de contato e antes de liberar a aprovação do seller. A Plataforma não envia mensagens, e o seller realiza o contato fora dela.
4. WHEN um caso é tratado, THE Reviews_Alertas SHALL registrar no Log_Estruturado as edições, rejeições e resultados do atendimento.
5. WHEN uma avaliação de uma ou duas estrelas é classificada, THE API_Painel SHALL emitir o evento "novo caso" com o Card do caso, para atender ao critério 15.1.
6. WHEN o Painel recebe o evento "novo caso", THE Painel SHALL incluir o caso na caixa de entrada do Requirement 41, para atender ao critério 15.1.
7. WHEN o Painel informa a primeira ação do seller em um caso, THE API_Painel SHALL registrar a data e a hora dessa ação, para atender ao critério 15.2.

### Requirement 16: Módulo Mercado — perfil, concorrência e ranking (M1 S1 a S3)

**User Story:** Como assinante, quero oportunidades de categoria e UF ordenadas por demanda, espaço de entrada e concorrência, com a confiança informada em cada uma, para que eu decida o que e onde vender.

#### Acceptance Criteria

1. WHEN um gatilho do Modulo_Mercado ocorre, THE Modulo_Mercado SHALL verificar a atualidade dos dados, a referência utilizada e o tamanho mínimo da amostra antes da análise.
2. THE Modulo_Mercado SHALL calcular o perfil do assinante com volume histórico por categoria, ticket médio, ticket p75, sazonalidade e mix de categoria e UF. O perfil expõe n_pedidos (pedidos distintos com order_status 'delivered' do assinante até o fim do dia da Data_Referencia) e n_pedidos_janela (os mesmos pedidos dentro da janela de 12 meses do critério 16.17), sem piso mínimo de pedidos por enquanto (decisão em aberto registrada em `docs/decisoes/d-m4-perfil-do-assinante.md`).
3. THE Modulo_Mercado SHALL classificar a sazonalidade como "alta" para amplitude relativa acima de 0,4, "media" de 0,2 a 0,4, com os dois limites inclusivos, e "baixa" abaixo de 0,2.
4. THE Modulo_Mercado SHALL calcular, por par Categoria_Canonica e UF de destino (customer_state), concorrentes ativos (seller_id distintos), concentração da receita do top 10%, faixa de preço p25 e p75, frete médio e prazo médio nos 90 dias anteriores à Data_Referencia. O universo de candidatos é formado pelos pares com n_amostra maior ou igual a 30 (critério 16.5), excluídos os pares cuja Categoria_Canonica o assinante já vende na mesma UF de destino. Preço e frete são calculados por item vendido (price e freight_value de cada linha de order_items) e o prazo médio por pedido.
4a. THE Modulo_Mercado SHALL definir n_amostra de um par Categoria_Canonica e UF de destino como o número de pedidos distintos com order_status 'delivered' e order_purchase_timestamp entre (Data_Referencia − 90 dias) e o fim do dia da Data_Referencia.
5. IF n_amostra é menor que 30, THEN THE Modulo_Mercado SHALL marcar amostra_baixa e dados_insuficientes e excluir a oportunidade do ranking.
6. THE Modulo_Mercado SHALL ordenar as oportunidades por score_comb decrescente com duas casas decimais e limitar o resultado a 5. O score_comb é, em caráter provisório (decisão D4 em aberto com a Olist), a soma ponderada de três fatores calculados sobre os candidatos elegíveis do critério 16.4: demanda, igual ao volume de pedidos do par normalizado por min-max de 0 a 1, com peso 0,5; espaço de entrada, igual a 1 menos concentracao_top10pct, com peso 0,3; e concorrência, igual a 1 menos o número de concorrentes normalizado por min-max de 0 a 1, com peso 0,2. Quando o máximo e o mínimo de um fator coincidem, o fator normalizado vale 0 (convenção provisória). Os pesos são Parametros_Calibraveis (critério 16.15). O arredondamento é meio para cima.
7. THE Modulo_Mercado SHALL desempatar priorizando maior volume e, depois, menor concentração. Persistindo o empate, SHALL ordenar por Categoria_Canonica e, depois, por UF, em ordem alfabética crescente.
8. THE Modulo_Mercado SHALL classificar a confiança como "alta" para n_amostra maior ou igual a ranking.confianca_n_alta (padrão 200), "media" de limites.amostra_minima (padrão 30) até ranking.confianca_n_alta − 1 e "baixa" abaixo de limites.amostra_minima.
9. IF a lista de oportunidades está vazia, THEN THE Modulo_Mercado SHALL retornar o motivo "amostra_insuficiente". Nota (decisão D-M3, opção A): o S1 conta os pares com n_amostra maior ou igual à Amostra_Minima antes da exclusão do critério 16.4 (categoria que o assinante já vende na UF). Por isso o S1 pode devolver "apto" e o S3 devolver "amostra_insuficiente" depois da exclusão.
10. THE Modulo_Mercado SHALL calcular todas as métricas por SQL e regras, sem fontes externas.
11. THE Modulo_Mercado SHALL comparar a concentracao_top10pct, em fração exata (receita do topo dividida pela receita total do par, sem arredondamento), com o limiar_concentracao (valor padrão 0,675), e SHALL classificar o par Categoria_Canonica e UF como "baixa_concentracao" somente quando ela for estritamente menor. Exemplo: 0,675 exato não é "baixa_concentracao" e 0,6749 é.
12. THE Modulo_Mercado SHALL incluir no máximo corte_por_categoria oportunidades da mesma Categoria_Canonica no ranking de 5, com valor padrão 2. IF o corte por categoria deixa menos de 5 oportunidades, THEN THE Modulo_Mercado SHALL retornar a lista menor, sem completar com par que viole o corte, e SHALL registrar no Log_Estruturado a quantidade omitida pelo corte.
13. WHEN o ranking de 5 tem menos de exposicao_minima pares "baixa_concentracao" (valor padrão 1) e existe par elegível de fora cuja entrada respeita o corte do critério 16.12, THE Modulo_Mercado SHALL trocar o par não "baixa_concentracao" de pior posição pelo par "baixa_concentracao" de melhor posição de fora. IF nenhum par cabe no corte, THEN THE Modulo_Mercado SHALL manter o ranking e registrar exposicao_atendida falso. O critério 16.12 prevalece sobre o 16.13.
14. THE Modulo_Mercado SHALL ler limiar_concentracao, corte_por_categoria e exposicao_minima da Configuracao_Agente como Parametros_Calibraveis. Os limiares de sazonalidade (sazonalidade.limiar_media e sazonalidade.limiar_alta) também são Parametros_Calibraveis, conforme o critério 16.18. THE Modulo_Mercado SHALL rejeitar com o motivo "limiar_invalido" a configuração em que limiar_concentracao fica fora de 0 a 1, corte_por_categoria não é inteiro maior ou igual a 1 ou exposicao_minima não é inteiro maior ou igual a 0.
15. THE Modulo_Mercado SHALL ler da Configuracao_Agente os pesos peso_demanda (padrão 0,5), peso_espaco (padrão 0,3) e peso_concorrencia (padrão 0,2) do score_comb como Parametros_Calibraveis, e SHALL rejeitar a configuração com o motivo "limiar_invalido" quando um peso é negativo ou a soma dos pesos difere de 1.
16. WHEN um gatilho do Modulo_Mercado ocorre, THE Modulo_Mercado SHALL verificar antes do critério 16.1 se o seller tem assinatura do Olist Plus vigente na Data_Referencia (ativo_desde menor ou igual à Data_Referencia e ativo_ate nulo ou maior ou igual a ela, limites inclusivos, qualquer plano). IF não tem, THEN THE Modulo_Mercado SHALL abster-se de executar a análise. Premissa registrada: sem Data_Referencia o portão não bloqueia e o S1 responde "sem_data_referencia".
17. THE Modulo_Mercado SHALL calcular a amplitude relativa como (máximo − mínimo) dividido pela média mensal do número de pedidos distintos com order_status 'delivered', agrupados pelo mês de order_purchase_timestamp, nos 12 meses civis que terminam no último mês civil com ao menos um pedido 'delivered' (order_purchase_timestamp) de qualquer seller da plataforma até o fim do dia da Data_Referencia, inclusive esse mês-âncora, que pode estar incompleto, e os 11 anteriores, contando 0 para o mês sem pedido do assinante. O mês-âncora só depende dos pedidos e da Data_Referencia, nunca da data atual.
18. THE Modulo_Mercado SHALL ler sazonalidade.limiar_media (padrão 0,2) e sazonalidade.limiar_alta (padrão 0,4) da Configuracao_Agente como Parametros_Calibraveis, e SHALL rejeitar a configuração com o motivo "limiar_invalido" quando limiar_media não é positivo ou não é menor que limiar_alta.
19. IF o assinante não tem pedido 'delivered' até a Data_Referencia ou nenhum nos 12 meses da janela da sazonalidade, THEN THE Modulo_Mercado SHALL marcar dados_insuficientes no perfil com o motivo "perfil_insuficiente" e SHALL abster-se de estimar ticket médio, ticket p75 e sazonalidade. Esse perfil é incompleto, não vazio: a exclusão do critério 16.4 continua aplicada sempre que o mix do assinante não está vazio, e o resultado do S3 repete o aviso `perfil_insuficiente`.
20. THE Modulo_Mercado SHALL ler ranking.confianca_n_alta (padrão 200) da Configuracao_Agente como Parametro_Calibravel, e SHALL rejeitar a configuração com o motivo "limiar_invalido" quando for menor que limites.amostra_minima. WHERE ranking.confianca_n_alta não está configurado, THE Modulo_Mercado SHALL usar 200, e o Serviço de Configuração SHALL rejeitar na gravação, com o motivo "limiar_invalido", a configuração em que limites.amostra_minima é maior que o valor efetivo de confianca_n_alta (a Configuracao_Global e o subagente entram na comparação); em execução, o Mercado mantém a versão válida anterior e não publica ranking parcial.
21. IF um par com n_amostra maior ou igual à Amostra_Minima não tem preço, frete, prazo médio ou receita calculáveis, THEN THE Modulo_Mercado SHALL excluí-lo do ranking e do min-max, mantê-lo na contagem de pares que atingiram o piso e registrar a quantidade excluída no Log_Estruturado, para atender ao critério 26.4.

22. THE Modulo_Mercado SHALL registrar no Log_Estruturado, a cada execução do S3, limiar_concentracao, corte_por_categoria e exposicao_minima efetivos, o total de pares "baixa_concentracao" no universo e no top 5, as substituições, as omitidas por corte e exposicao_atendida, e o motivo de inclusão ("ranking" ou "exposicao") de cada item.

### Requirement 17: Módulo Mercado — explicação e relatório semanal (M1 S4)

**User Story:** Como assinante, quero cards claros e um relatório semanal, para que eu acompanhe as oportunidades.

#### Acceptance Criteria

1. WHEN o ranking é produzido, THE Modulo_Mercado SHALL gerar para cada oportunidade um título curto, dado-chave em uma linha, confiança, origem e próximo passo.
2. THE Modulo_Mercado SHALL limitar cada card a 3 frases e até 3 bullets, em português do Brasil e sem emojis.
3. THE Modulo_Mercado SHALL incluir data_referencia e n_amostra na origem de cada oportunidade.
4. WHEN o ranking possui menos de 5 oportunidades, THE Modulo_Mercado SHALL informar quantas atingiram o piso combinado, sem completar com inferência.
5. WHEN a Data_Referencia corresponde a uma quinta-feira, THE Modulo_Mercado SHALL gerar o relatório semanal para os assinantes.
6. WHEN o assinante recebe uma oportunidade, THE Modulo_Mercado SHALL permitir seguir, ignorar ou registrar interesse para análise posterior.
7. THE Modulo_Mercado SHALL omitir promessa de receita ou venda e omitir recomendação de marketplace paralelo ou região sem amostra suficiente.
8. THE Modulo_Mercado SHALL abster-se de alterar preços e níveis de estoque.
9. THE Modulo_Mercado SHALL deixar o cadastro de produtos sob responsabilidade exclusiva do Amigão.
10. WHEN o Painel informa a ação seguir, ignorar ou registrar interesse em uma oportunidade, THE API_Painel SHALL registrar a ação no Log_Estruturado, para atender aos critérios 17.6 e 42.3.
11. THE Painel SHALL atender à parte de interface do critério 17.6 conforme os critérios 42.2 e 42.3.
12. WHEN o relatório semanal é gerado, THE Modulo_Mercado SHALL compor o relatório com um resumo da semana em até 3 frases, as oportunidades do ranking com título e dado-chave, a quantidade de oportunidades que atingiram o piso combinado e a origem com data_referencia e n_amostra (gate 6.6, ajuste A-06).

### Requirement 18: Módulo Reativação — elegibilidade e segmentação (M2 S1 a S3)

**User Story:** Como seller, quero identificar clientes elegíveis à segunda compra, para que eu reative quem aceitou ser contatado.

#### Acceptance Criteria

1. WHEN um pedido é entregue ou o agendador diário é executado, THE Modulo_Reativacao SHALL avaliar a elegibilidade dos Clientes Únicos de primeira compra, identificados por customer_unique_id.
2. IF o Cliente_Unico possui pedidos em mais de um customer_id distinto, THEN THE Modulo_Reativacao SHALL excluí-lo com o motivo "ja_comprou_mais_de_uma_vez".
3. IF o cliente não possui Opt_In válido nos Dados_Sinteticos de consentimento, THEN THE Modulo_Reativacao SHALL excluí-lo com o motivo "sem_opt_in".
4. IF o Opt_In expirou, THEN THE Modulo_Reativacao SHALL excluí-lo com o motivo "opt_in_expirado".
5. IF o cliente possui reclamação em aberto durante a janela vigente, THEN THE Modulo_Reativacao SHALL bloquear o envio nessa janela com o motivo "reclamacao_em_aberto" e reavaliar o cliente na Segunda_Janela.
6. IF a categoria não possui Janela_Tipica, THEN THE Modulo_Reativacao SHALL excluir o cliente com o motivo "categoria_sem_janela".
7. IF o sinal atendimento_recentemente_aberto está ativo, THEN THE Modulo_Reativacao SHALL excluir o cliente com o motivo "atendimento_recentemente_aberto".
8. WHERE o cliente compra em múltiplas categorias, THE Modulo_Reativacao SHALL definir a categoria principal como a de maior gasto nos últimos 12 meses.
9. THE Modulo_Reativacao SHALL calcular o cluster RFM a partir de order_purchase_timestamp e payment_value, o score de propensão por coorte histórica (30 a 90 dias) e a Janela_Tipica por categoria, todos relativos à Data_Referencia.
10. IF o tamanho da coorte é menor que 30, THEN THE Modulo_Reativacao SHALL marcar cohort_insuficiente verdadeiro.
11. IF não há coorte histórica, THEN THE Modulo_Reativacao SHALL atribuir score de propensão 0.
12. IF a janela de reativação não está aberta, THEN THE Modulo_Reativacao SHALL agendar o próximo disparo para a abertura da janela, sem envio imediato.
13. THE Modulo_Reativacao SHALL abster-se de usar a nota de avaliação como sinal de intenção de recompra.
14. THE Modulo_Reativacao SHALL calcular a janela k do cliente como o intervalo [abre_em_dias + (k−1)·D, encerra_em_dias + (k−1)·D] em dias após a última compra, com D = encerra_em_dias − abre_em_dias + 1, conforme a definição de Segunda_Janela.
15. WHEN a Segunda_Janela abre e a reclamação do cliente está resolvida, THE Modulo_Reativacao SHALL reavaliar a elegibilidade do cliente.
16. IF a reclamação do cliente permanece em aberto na abertura da Segunda_Janela, THEN THE Modulo_Reativacao SHALL manter o bloqueio com o motivo "reclamacao_em_aberto" e reavaliar o cliente na janela seguinte.

### Requirement 19: Módulo Reativação — oferta, mensagem e aprovação (M2 S4 a S6)

**User Story:** Como seller, quero revisar e aprovar a mensagem de reativação, para que eu controle o contato com meu cliente.

#### Acceptance Criteria

1. WHEN o cliente é elegível e a janela está aberta, THE Modulo_Reativacao SHALL selecionar uma oferta de cross-sell com amostra de coocorrência maior ou igual a 30. Havendo mais de um cross-sell elegível, THE Modulo_Reativacao SHALL escolher o de maior coocorrência n e, em caso de empate, o da categoria de maior gasto médio.
2. IF não há cross-sell elegível, THEN THE Modulo_Reativacao SHALL propor um cupom dentro da Alcada definida em Dados_Sinteticos, com valor igual ao piso da Alcada.
3. IF o piso da Alcada excede o teto da Alcada, THEN THE Modulo_Reativacao SHALL marcar a oferta como "indisponivel".
4. IF o cliente já recebeu mensagem no mês, THEN THE Modulo_Reativacao SHALL registrar o motivo "ja_enviado_no_mes" e bloquear novo envio.
5. IF não há cupons disponíveis, THEN THE Modulo_Reativacao SHALL registrar o motivo "cupom_zerado".
6. THE Modulo_Reativacao SHALL gerar a mensagem a partir de template aprovado, com no máximo 300 caracteres, tom adaptado ao seller e sem emojis, caixa alta ou "!" repetido.
7. IF uma variável obrigatória do template está ausente, THEN THE Modulo_Reativacao SHALL registrar "<falta_X>" explícito.
8. WHEN a mensagem é gerada, THE Modulo_Reativacao SHALL validar o limite de 300 caracteres, o cupom dentro da Alcada, a ausência de PII e a autorização de URL.
9. IF a validação falha, THEN THE Modulo_Reativacao SHALL registrar o motivo ("excede_300" ou "acima_do_teto") e impedir a exibição para aprovação.
10. WHEN a mensagem é validada, THE Painel SHALL apresentar ao seller as opções de aprovar, editar ou rejeitar.
11. THE Modulo_Reativacao SHALL preparar a sugestão, e o seller SHALL realizar o contato com o cliente.
12. THE Modulo_Reativacao SHALL omitir promessa de recompra garantida.
13. THE Modulo_Reativacao SHALL limitar o envio a frequencia_mensal_max mensagens de reativação por Cliente_Unico por mês civil, com valor padrão 1.
14. THE Modulo_Reativacao SHALL ler a frequencia_mensal_max da Configuracao_Agente como Parametro_Calibravel.
15. THE Modulo_Reativacao SHALL obter piso, teto e cupons disponíveis da Alcada exclusivamente de Dados_Sinteticos até a Olist fornecer os valores reais.
16. THE API_Painel SHALL entregar ao Painel para aprovação somente mensagens aprovadas na validação do critério 19.8, com o estado de validação e o motivo de falha, para atender aos critérios 19.9 e 19.10.
17. WHEN o Painel informa a decisão aprovar, editar ou rejeitar uma mensagem, THE API_Painel SHALL registrar a decisão no Log_Estruturado sem enviar a mensagem ao cliente, para atender aos critérios 19.10 e 19.11.

### Requirement 20: Integração entre agentes por sinais

**User Story:** Como arquiteto da solução, quero que os agentes se comuniquem apenas por sinais definidos, para que não haja sobreposição de decisões.

#### Acceptance Criteria

1. THE Plataforma SHALL permitir comunicação entre agentes somente pelos sinais risco_logistico_alto, log_de_jornada, atendimento_recentemente_aberto e padrao_recorrente.
2. WHEN o Risco_Logistico do Amigão classifica um item com risco alto, THE Plataforma SHALL enviar o sinal risco_logistico_alto ao Detector_Atraso com classe de risco, confiança da rota e identificador do item.
3. WHEN o Reviews_Alertas registra um evento observado, THE Plataforma SHALL gravar o sinal log_de_jornada para o Amigão apenas como log, sem alterar a decisão de preço.
4. WHEN o Reviews_Alertas escala um caso por fraude, questão jurídica, linguagem agressiva ou reclamação em aberto, THE Plataforma SHALL enviar o sinal atendimento_recentemente_aberto ao Modulo_Reativacao.
5. WHEN o Modulo_Reativacao recebe atendimento_recentemente_aberto, THE Modulo_Reativacao SHALL registrar motivo_exclusao e bloquear qualquer cupom ao mesmo cliente.
6. WHEN o Amigão ou o Reviews_Alertas identifica padrão recorrente de falha logística por seller, UF ou categoria, THE Plataforma SHALL gerar o sinal padrao_recorrente para análise humana.
7. WHEN o sinal padrao_recorrente é gerado, THE Plataforma SHALL encaminhá-lo a um humano que decide sobre pilotos do Modulo_Mercado ou revisão PDCA, sem acionar outro agente diretamente.
8. THE Plataforma SHALL exigir aprovação em checkpoint PDCA para qualquer novo caminho de comunicação entre agentes.
9. THE Reviews_Alertas SHALL abster-se de publicar decisões de preço do Amigão.
10. WHILE houver falha recorrente de prazo na rota ou categoria do item, THE Amigão SHALL manter o Preco_Alvo inalterado e apenas sinalizar o caso para análise humana.
11. WHEN uma oportunidade aceita no Modulo_Mercado origina um cadastro, THE Plataforma SHALL oferecer ao Amigão um cadastro guiado com os campos reaproveitados.
12. WHEN uma reativação é confirmada no Modulo_Reativacao, THE Plataforma SHALL registrá-la no log do Reviews_Alertas.
13. WHEN o seller segue uma oportunidade, THE API_Painel SHALL entregar ao Painel os campos reaproveitados para o cadastro guiado (Categoria_Canonica, UF de destino e faixa de preço p25 e p75), para atender aos critérios 20.11 e 42.7.
14. THE Plataforma SHALL considerar o sinal atendimento_recentemente_aberto ativo por 30 dias contados a partir da Data_Referencia em que foi gerado, valor que é Parametro_Calibravel provisório (`<definir>`, F-D4). A validade do sinal risco_logistico_alto é outro parâmetro, hoje de 90 dias.

### Requirement 21: LGPD, consentimento e política única de privacidade

**User Story:** Como encarregado de privacidade, quero uma política única de proteção de dados, para que todos os agentes cumpram a LGPD.

#### Acceptance Criteria

1. THE Plataforma SHALL aplicar uma única política de LGPD a todos os agentes e sinais.
2. THE Plataforma SHALL mascarar PII antes de qualquer processamento por LLM.
3. WHEN uma ação de reativação ou contato com o cliente é preparada, THE Plataforma SHALL verificar o Opt_In válido, obtido de Dados_Sinteticos de consentimento, antes de preparar a sugestão e antes de liberar a aprovação do seller. A Plataforma não envia mensagens ao cliente.
4. WHEN o seller registra no Painel o pedido do cliente de deixar de receber contato, recebido fora da Plataforma, THE Plataforma SHALL registrar o opt-out do cliente, impedir novas sugestões de mensagem a ele e registrar a ação no Log_Estruturado. O opt-out também pode ser registrado pela regra do critério 23.1.
5. THE Plataforma SHALL manter os dados em um conjunto único da Olist, com visões particionadas por agente.
6. THE Amigão SHALL mascarar dados pessoais em sua versão atual.
7. THE Plataforma SHALL manter customer_id, customer_unique_id, customer_zip_code_prefix e customer_city fora de qualquer saída enviada ao Gateway_LLM. THE Plataforma SHALL enviar os textos de avaliação e de mensagem do cliente ao Gateway_LLM somente depois da remoção de identificadores do critério 11.9 e somente nos fluxos "dado_sensivel" do critério 11.12.
8. WHEN o Painel informa a ação de registrar o pedido de opt-out do cliente, THE API_Painel SHALL registrar o opt-out, gravar a ação no Log_Estruturado e atualizar o bloqueio de contato, para atender ao critério 21.4.
9. THE Painel SHALL oferecer a ação "registrar pedido de opt-out do cliente" na área Reativação e na área Reviews + Alertas, para atender ao critério 21.4.

### Requirement 22: Observabilidade, auditoria e melhoria contínua

**User Story:** Como gestor de governança de IA, quero rastrear e calibrar o sistema, para que as regras evoluam com evidência.

#### Acceptance Criteria

1. THE Plataforma SHALL registrar no Log_Estruturado o prompt, os dados, a resposta, o modelo, a decisão humana, a ação e o resultado, todos com data e hora.
2. THE Plataforma SHALL registrar o feedback do seller como útil, não útil, interesse, edição ou rejeição.
3. THE Plataforma SHALL monitorar confiança, precisão, adoção e escalonamento por agente.
4. THE Plataforma SHALL executar um checkpoint mensal de PDCA nos primeiros meses de operação.
5. WHEN uma regra, política ou prompt muda, THE Plataforma SHALL versionar a mudança com data e responsável.
6. THE Plataforma SHALL manter Grupo_Controle (holdout A/B) para medir o ganho incremental do Modulo_Reativacao.
7. THE Plataforma SHALL acompanhar entrega, clique, compra e opt-out dos grupos de tratamento e controle do Modulo_Reativacao.
8. THE Plataforma SHALL permitir a reconstituição de cada decisão a partir do Log_Estruturado.
9. THE Plataforma SHALL alocar ao Grupo_Controle a proporcao_controle dos clientes elegíveis do Modulo_Reativacao, com valor padrão de 10%, lida da Configuracao_Agente como Parametro_Calibravel.
10. THE Plataforma SHALL manter cada Cliente_Unico no mesmo grupo de tratamento ou controle durante todo o período de medição.
11. WHEN um cliente elegível pertence ao Grupo_Controle, THE Modulo_Reativacao SHALL registrar o cliente no Log_Estruturado sem preparar mensagem de reativação.
12. THE Plataforma SHALL revisar no checkpoint mensal de PDCA todos os Parametros_Calibraveis e registrar o valor mantido ou alterado.
13. WHEN o Painel envia um feedback do seller, THE API_Painel SHALL gravar o feedback no Log_Estruturado com o identificador do Card, para atender aos critérios 22.2 e 38.7.
14. THE API_Painel SHALL expor a consulta ao Log_Estruturado com filtros por agente, período e tipo de evento, para atender ao critério 22.8 e à tela Log/Auditoria do critério 37.2.
15. THE Painel SHALL exibir na tela Log/Auditoria os registros recebidos da API_Painel, com PII mascarada e com os filtros por agente, período e tipo de evento, para atender ao critério 22.8.

### Requirement 23: Controle de riscos operacionais

**User Story:** Como gestor de governança de IA, quero controles para os riscos identificados, para que a solução seja segura.

#### Acceptance Criteria

1. WHEN o Classificador devolve tom_agressivo verdadeiro E o texto mascarado contém termo da lista de termos agressivos dos Dados_Sinteticos, THE Reviews_Alertas SHALL escalar ao atendimento humano, registrar o opt-out preventivo para evitar insistência e permitir o reenquadramento pelo Jurídico. Com apenas uma das duas condições, THE Reviews_Alertas SHALL escalar conforme o critério 13.7 e SHALL abster-se de registrar o opt-out.
2. THE Modulo_Mercado SHALL aplicar ao ranking puro o corte por categoria e a exposição mínima definidos nos critérios 16.11 a 16.13, e a Plataforma SHALL revisar mensalmente o viés de concentração em sellers grandes.
3. IF o cliente possui reclamação em aberto durante a janela vigente, THEN THE Modulo_Reativacao SHALL bloquear o envio de mensagem e de cupom até a Segunda_Janela, conforme os critérios 18.5, 18.15 e 18.16.
4. WHEN o seller define preço fora da faixa, THE Amigão SHALL exibir a análise e registrar a decisão do seller, sem insistência automatizada.
5. THE Plataforma SHALL tratar como etapas não automatizadas as decisões dos humanos (lojista, assinante e atendimento), e qualquer automação futura SHALL exigir solicitação formal da Olist e critérios de aceite próprios.

### Requirement 24: Dados, arquitetura e implantação

**User Story:** Como time de produto e tecnologia, quero uma arquitetura compartilhada e um piloto controlado, para que a solução escale com segurança.

#### Acceptance Criteria

1. THE Plataforma SHALL usar como base de dados da demonstração e do piloto inicial os arquivos CSV do Dataset_Olist presentes na pasta Database_Olist, carregados pela Carga_CSV.
2. THE Plataforma SHALL compartilhar dataset, ambiente de execução (runtime), Gateway_LLM, guardrails e observabilidade entre os três agentes.
3. THE Plataforma SHALL apoiar-se no stack atual da Olist sem substituí-lo.
4. THE Plataforma SHALL passar cada agente por sandbox antes da expansão, seguindo um único roadmap de piloto.
5. WHEN o piloto avança para dados produtivos, THE Plataforma SHALL reavaliar os resultados, pois o Dataset_Olist cobre apenas 2016–2018.
6. THE Plataforma SHALL tratar disponibilidade real de estoque, calendário promocional vivo e base de segmentos vivos como itens da Fase 3.
7. THE Plataforma SHALL manter um único time responsável pelo sistema integrado.
8. THE Plataforma SHALL carregar o olist_geolocation_dataset, de cerca de 58 MB, por leitura em blocos, sem exigir o arquivo inteiro em memória.
9. THE Plataforma SHALL carregar Dados_Sinteticos de uma fonte de configuração separada do Dataset_Olist e identificar cada registro sintético como tal.

### Requirement 25: Indicadores e metas de negócio

**User Story:** Como executivo da Olist, quero metas e indicadores por agente, para que eu acompanhe o impacto esperado.

#### Acceptance Criteria

1. THE Plataforma SHALL medir a taxa de recompra, com meta de elevar de 3,1% para pelo menos 12% em 12 meses.
2. THE Plataforma SHALL medir a participação da receita de clientes recorrentes, com meta de elevar de 5,9% para pelo menos 20% em 12 meses.
3. THE Plataforma SHALL medir para o Amigão: tempo de resposta em até 3 segundos, amostra mínima de 30 vendas comparáveis, taxa de aceitação do preço sugerido, percentual de anúncios com "dados insuficientes" e qualidade percebida pelo seller.
4. THE Plataforma SHALL medir para o Reviews_Alertas: pedidos atrasados detectados antes da nota, notas de 1 a 2 estrelas tratadas, tempo até a primeira resposta e casos críticos encaminhados a humanos.
5. THE Plataforma SHALL medir para o Olist_Plus: assinantes ativos em Mercado e Reativação, retenção dos assinantes, adesão às oportunidades e cupons, diversificação de sellers e recompra por coorte de 30, 60 e 90 dias.
6. THE Plataforma SHALL acompanhar a nota média dos pedidos atrasados (base de 2,57) e o percentual de avaliações baixas sem tratamento (base de cerca de 14%).
7. THE Plataforma SHALL revisar os indicadores mensalmente.
8. THE Plataforma SHALL calcular as linhas de base sobre o Dataset_Olist completo, sem filtro de Data_Referencia.
9. THE Plataforma SHALL calcular a linha de base da taxa de recompra como a quantidade de customer_unique_id com mais de um order_id distinto dividida pela quantidade total de customer_unique_id distintos, pela junção de orders e customers, com valor de referência 3,1% (2.997 de 96.096).
10. THE Plataforma SHALL calcular a linha de base de clientes de compra única como a quantidade de customer_unique_id com exatamente um order_id dividida pela quantidade total de customer_unique_id distintos, com valor de referência 96,9%.
11. THE Plataforma SHALL calcular a linha de base da receita de clientes recorrentes como a soma de payment_value dos pedidos de customer_unique_id com mais de um order_id dividida pela soma total de payment_value, com valor de referência 5,9%.
12. THE Plataforma SHALL calcular a linha de base de pedidos entregues como a quantidade de order_id com order_status "delivered" dividida pela quantidade total de order_id, com valor de referência 97,0%.
13. THE Plataforma SHALL calcular a nota média dos pedidos atrasados como a média de review_score dos pedidos com order_status "delivered" e order_delivered_customer_date posterior a order_estimated_delivery_date, com valor de referência 2,57 (n = 7.661 pedidos). Cada order_id conta uma vez, com a média das suas notas. O dataset tem 7.700 linhas de avaliação desses pedidos, porque 39 pedidos têm duas avaliações (7.700 − 7.661 = 39).
14. THE Plataforma SHALL calcular a nota média dos pedidos no prazo como a média de review_score dos pedidos com order_status "delivered" e order_delivered_customer_date igual ou anterior a order_estimated_delivery_date, com valor de referência 4,29.
15. THE Plataforma SHALL calcular a linha de base de avaliações baixas em atrasos como a quantidade de pedidos atrasados, conforme o critério 25.13, com review_score igual a 1 ou 2, dividida pela quantidade de pedidos atrasados com avaliação, com valor de referência 54%.
16. THE Plataforma SHALL calcular a linha de base de concentração como a soma de price dos 10% de seller_id com maior soma de price dividida pela soma total de price de olist_order_items_dataset, com valor de referência 67,5% (310 de 3.095 sellers).
17. THE Plataforma SHALL registrar como linha de base declarada pelo relatório o valor de cerca de 14% de avaliações baixas sem tratamento.
18. THE Plataforma SHALL medir o percentual de avaliações baixas sem tratamento como a quantidade de casos do Reviews_Alertas com avaliação de 1 ou 2 estrelas sem primeira resposta registrada dividida pela quantidade total de casos do Reviews_Alertas com avaliação de 1 ou 2 estrelas.
19. WHEN a Carga_CSV é concluída, THE Plataforma SHALL recalcular as linhas de base dos critérios 25.9 a 25.16 e registrar no Relatorio_Qualidade a diferença em relação aos valores de referência.

### Requirement 26: Requisitos não funcionais de qualidade

**User Story:** Como time de produto e tecnologia, quero metas de qualidade verificáveis, para que a solução seja confiável e testável.

#### Acceptance Criteria

1. THE Amigão SHALL entregar o card completo com latência inferior a 3 segundos.
2. THE Plataforma SHALL produzir resultados determinísticos para a mesma entrada nos subagentes SQL e regra.
3. THE Plataforma SHALL gerar saídas dos subagentes em JSON com esquema definido e validável.
4. IF os dados são insuficientes para uma análise confiável, THEN THE Plataforma SHALL informar "dados insuficientes" em vez de estimar.
5. THE Plataforma SHALL gerar todos os textos voltados ao usuário em português do Brasil.
6. THE Plataforma SHALL manter cache com TTL de 24 horas para frete e 12 horas para risco logístico.
7. THE Plataforma SHALL expor os resultados sempre com nível de confiança e data de referência.
8. FOR ALL entradas JSON válidas de um subagente, serializar a saída e desserializá-la SHALL produzir um objeto equivalente (propriedade round-trip).
9. THE Plataforma SHALL produzir o mesmo resultado para a mesma entrada e a mesma Data_Referencia, independentemente da data de execução.
10. THE Plataforma SHALL incluir a Data_Referencia em todo resultado exposto ao seller.

### Requirement 27: Ingestão e qualidade dos dados

**User Story:** Como time de produto e tecnologia, quero carregar e validar os CSVs reais da Olist, para que os agentes calculem métricas sobre dados íntegros e rastreáveis.

#### Acceptance Criteria

1. WHEN a Carga_CSV é iniciada, THE Plataforma SHALL ler os oito arquivos do Dataset_Olist da pasta Database_Olist e gravá-los no schema da Plataforma com os nomes de coluna originais.
2. IF um dos oito arquivos está ausente ou sem as colunas esperadas, THEN THE Carga_CSV SHALL interromper a carga e informar o arquivo e as colunas faltantes.
3. THE Carga_CSV SHALL converter order_purchase_timestamp, order_approved_at, order_delivered_carrier_date, order_delivered_customer_date, order_estimated_delivery_date, shipping_limit_date, review_creation_date e review_answer_timestamp para data e hora, mantendo valores vazios como nulos.
4. THE Carga_CSV SHALL converter price, freight_value e payment_value para valores numéricos decimais.
5. IF um valor de data ou de número não pode ser convertido, THEN THE Carga_CSV SHALL gravar o campo como nulo e registrar a linha no Relatorio_Qualidade.
6. THE Carga_CSV SHALL verificar a integridade referencial entre orders, customers, order_items, products, sellers, order_payments e order_reviews e registrar no Relatorio_Qualidade as linhas órfãs.
7. THE Carga_CSV SHALL gerar o Relatorio_Qualidade com linhas lidas, aceitas e rejeitadas, quantidade de nulos por campo e duplicidades de chave por arquivo.
8. IF order_delivered_customer_date é anterior a order_purchase_timestamp, THEN THE Carga_CSV SHALL marcar o pedido como inconsistente no Relatorio_Qualidade e excluí-lo dos cálculos de prazo.
9. THE Carga_CSV SHALL aceitar a Data_Referencia como parâmetro de configuração e, na ausência do parâmetro, usar a data máxima de order_purchase_timestamp.
10. THE Carga_CSV SHALL derivar a tabela de Categoria_Canonica e sinonímia dos valores distintos de product_category_name, registrando a quantidade de produtos com categoria nula.
11. WHERE o arquivo product_category_name_translation é fornecido, THE Carga_CSV SHALL usá-lo para associar a tradução em inglês a cada Categoria_Canonica.
12. THE Carga_CSV SHALL produzir o mesmo conteúdo no schema da Plataforma quando executada novamente sobre os mesmos arquivos (idempotência).
13. FOR ALL linhas válidas de cada arquivo, ler o CSV, gravar e reler a linha no schema SHALL produzir valores equivalentes (propriedade round-trip).
14. THE Plataforma SHALL identificar cada registro de Dados_Sinteticos com origem "sintetico" para distingui-lo do Dataset_Olist.

### Requirement 28: Configuração declarativa e versionada dos agentes

**User Story:** Como Administrador, quero configurar cada agente e cada Subagente_IA de forma declarativa, para que eu ajuste o comportamento sem alterar código.

#### Acceptance Criteria

1. THE Plataforma SHALL manter uma Configuracao_Agente para cada agente (Amigão, Reviews_Alertas, Modulo_Mercado e Modulo_Reativacao) e para cada Subagente_IA.
2. THE Plataforma SHALL armazenar cada Configuracao_Agente em arquivo YAML ou JSON.
3. THE Configuracao_Agente SHALL conter os campos: habilitado, Perfil_LLM associado, temperatura, max_tokens, timeout em milissegundos, número de retentativas, prompt ou template com versão, limites, idioma e flags de guardrails.
4. THE Configuracao_Agente SHALL conter nos limites os valores de amostra mínima (padrão 30) e de máximo de frases por saída.
5. WHEN uma Configuracao_Agente é carregada, THE Plataforma SHALL validá-la contra um esquema definido.
6. IF uma Configuracao_Agente não satisfaz o esquema, THEN THE Plataforma SHALL rejeitá-la, manter a versão em uso e informar o campo e o motivo da violação.
7. THE Configuracao_Agente SHALL usar "pt-BR" como idioma padrão.
8. WHEN uma Configuracao_Agente é serializada e desserializada, THE Plataforma SHALL produzir uma configuração equivalente (propriedade round-trip).

### Requirement 29: Herança e restrições da configuração

**User Story:** Como Administrador, quero valores padrão com herança, para que eu configure apenas o que difere do padrão.

#### Acceptance Criteria

1. THE Plataforma SHALL fornecer uma Configuracao_Global com valores padrão para todos os campos obrigatórios da Configuracao_Agente.
2. THE Plataforma SHALL resolver cada valor de configuração na ordem de herança Configuracao_Global, depois agente, depois Subagente, prevalecendo o nível mais específico.
3. WHEN um campo está ausente em um nível, THE Plataforma SHALL usar o valor do nível imediatamente superior.
4. WHERE a Configuracao_Agente pertence a um Subagente_SQL ou a um Subagente_Regra, THE Plataforma SHALL manter o uso de LLM desabilitado.
5. IF uma configuração tenta associar Perfil_LLM ou habilitar LLM em um Subagente_SQL ou Subagente_Regra, THEN THE Plataforma SHALL rejeitar a configuração com o motivo "llm_nao_permitido".
6. IF uma configuração define limiar de amostra mínima menor que 1, THEN THE Plataforma SHALL rejeitar a configuração com o motivo "limiar_invalido".
7. WHEN um agente está desabilitado, THE Orquestrador SHALL deixar de encaminhar eventos a esse agente e THE Painel SHALL exibir o estado "agente desabilitado".
8. THE Plataforma SHALL permitir exibir a configuração efetiva resolvida de cada agente e Subagente com a origem de cada valor.
9. WHEN um agente está desabilitado, THE API_Painel SHALL informar ao Painel o estado "desabilitado" do agente, para atender ao critério 29.7.
10. WHEN a API_Painel informa o estado "desabilitado" de um agente, THE Painel SHALL exibir "agente desabilitado" na área do agente e desabilitar o Chat_Agente e os formulários dessa área, para atender ao critério 29.7.
11. THE API_Painel SHALL expor a configuração efetiva resolvida de cada agente e Subagente com a origem de cada valor, para atender ao critério 29.8.
12. THE Console_Admin SHALL exibir a configuração efetiva recebida da API_Painel com a origem de cada valor, para atender ao critério 29.8.

### Requirement 30: Versionamento, rollback e recarga a quente

**User Story:** Como gestor de governança de IA, quero versionar e reverter configurações, para que toda mudança seja auditável e reversível.

#### Acceptance Criteria

1. WHEN uma Configuracao_Agente é alterada, THE Plataforma SHALL criar uma Versao_Configuracao com número sequencial, data, hora e responsável.
2. WHEN uma alteração é submetida, THE Plataforma SHALL validar a nova configuração antes de aplicá-la.
3. WHEN a validação é concluída com sucesso, THE Plataforma SHALL aplicar a configuração por Recarga_Quente sem reiniciar a Plataforma.
4. IF a validação falha, THEN THE Plataforma SHALL manter a Versao_Configuracao anterior ativa.
5. WHEN o Administrador solicita rollback, THE Plataforma SHALL reativar a Versao_Configuracao anterior selecionada e registrar o rollback como nova versão com o responsável.
6. THE Plataforma SHALL manter o histórico de todas as Versoes_Configuracao com a possibilidade de comparar duas versões.
7. WHILE uma requisição está em processamento durante uma Recarga_Quente, THE Plataforma SHALL concluí-la com a Versao_Configuracao vigente no início da requisição.
8. THE Plataforma SHALL registrar no Log_Estruturado a Versao_Configuracao usada em cada decisão.
9. THE API_Painel SHALL expor as operações de listagem, comparação e rollback de Versoes_Configuracao, para atender aos critérios 30.5, 30.6, 44.6 e 44.7.

### Requirement 31: Gateway_LLM agnóstico de provedor

**User Story:** Como time de tecnologia, quero trocar o LLM por configuração, para que os agentes não dependam de um único fornecedor.

#### Acceptance Criteria

1. THE Gateway_LLM SHALL expor uma interface única, o Adaptador_LLM, independente de Provedor_LLM.
2. THE Gateway_LLM SHALL suportar na configuração inicial os Provedores_LLM OpenAI, Anthropic, Google Gemini, Azure OpenAI, AWS Bedrock, Ollama ou modelo local com endpoint compatível com a API da OpenAI, e Modo_Simulado.
3. WHEN o Perfil_LLM de um agente é alterado na Configuracao_Agente, THE Gateway_LLM SHALL passar a usar o novo perfil sem alteração de código dos agentes.
4. THE Perfil_LLM SHALL conter Provedor_LLM, modelo, endpoint, referência de segredo e parâmetros do LLM.
5. THE Plataforma SHALL permitir um Perfil_LLM distinto por agente e por Subagente_IA.
6. THE Adaptador_LLM SHALL normalizar a resposta de cada Provedor_LLM para um formato comum com texto, motivo de término, tokens de entrada e tokens de saída.
7. IF o Provedor_LLM de um Perfil_LLM não é suportado, THEN THE Plataforma SHALL rejeitar o perfil com o motivo "provedor_nao_suportado".

### Requirement 32: Segredos e credenciais dos provedores

**User Story:** Como encarregado de segurança, quero que as chaves de API fiquem protegidas, para que não vazem em arquivos, logs ou no front-end.

#### Acceptance Criteria

1. THE Plataforma SHALL obter chaves de API e credenciais exclusivamente do Cofre_Segredos ou de variáveis de ambiente do servidor.
2. THE Perfil_LLM SHALL referenciar o segredo por nome, sem conter o valor da chave.
3. IF um arquivo de configuração contém um valor que corresponde a um padrão de chave de API, THEN THE Plataforma SHALL rejeitar o arquivo com o motivo "segredo_em_configuracao".
4. THE Log_Estruturado SHALL omitir chaves de API e credenciais.
5. THE API_Painel SHALL omitir chaves de API e credenciais em todas as respostas enviadas ao front-end.
6. IF o segredo referenciado por um Perfil_LLM não existe no Cofre_Segredos, THEN THE Plataforma SHALL marcar o perfil como "indisponivel" e informar o nome do segredo ausente.
7. WHERE o Administrador exibe um Perfil_LLM no Console_Admin, THE Console_Admin SHALL mostrar apenas o nome do segredo e o indicador de presença.

### Requirement 33: Fallback, timeout e degradação graciosa

**User Story:** Como seller, quero receber a análise mesmo quando o LLM falha, para que eu continue decidindo com os números calculados.

#### Acceptance Criteria

1. THE Configuracao_Agente SHALL permitir definir uma Cadeia_Fallback com ordem de prioridade de Perfis_LLM.
2. IF o Perfil_LLM ativo retorna erro, excede o timeout ou retorna limite de taxa, THEN THE Gateway_LLM SHALL tentar o próximo perfil da Cadeia_Fallback após esgotar as retentativas configuradas.
3. THE Gateway_LLM SHALL limitar o tempo total de todas as tentativas de uma chamada ao timeout total definido na Configuracao_Agente.
4. WHERE o agente é o Amigão, THE Plataforma SHALL exigir que a soma dos timeouts da Cadeia_Fallback não exceda o orçamento de 3 segundos do Requirement 9, descontado o tempo dos subagentes SQL e regra.
5. IF a Configuracao_Agente do Amigão viola o orçamento de 3 segundos, THEN THE Plataforma SHALL rejeitar a configuração com o motivo "orcamento_latencia_excedido".
6. WHEN um Card é gerado por um perfil que não é o primeiro da Cadeia_Fallback, THE Painel SHALL indicar no Card o perfil de fallback usado.
7. IF todos os Perfis_LLM da Cadeia_Fallback falham, THEN THE Plataforma SHALL exibir o Card com os números calculados por SQL e regras e com o Texto_Padrao.
8. WHEN o Card usa Texto_Padrao, THE Painel SHALL indicar "texto padrão, sem IA".
9. WHEN ocorre fallback ou Degradacao_Graciosa, THE Plataforma SHALL registrar o evento no Log_Estruturado com o perfil de origem, o perfil de destino e o motivo.
10. THE API_Painel SHALL incluir em cada Card o perfil usado, a indicação de fallback e a indicação de uso de Texto_Padrao, para atender aos critérios 33.6 e 33.8.

### Requirement 34: Observabilidade, custo e teste de conexão dos perfis

**User Story:** Como gestor de governança de IA, quero rastrear uso e custo do LLM e testar perfis, para que eu controle a operação.

#### Acceptance Criteria

1. WHEN uma chamada ao LLM é concluída, THE Gateway_LLM SHALL registrar no Log_Estruturado o Provedor_LLM, o modelo, a versão do prompt, a latência em milissegundos e os tokens de entrada e de saída.
2. THE Configuracao_Agente SHALL permitir definir um Orcamento_LLM de tokens ou de custo por agente e por período.
3. IF o Orcamento_LLM de um agente é atingido, THEN THE Gateway_LLM SHALL interromper novas chamadas ao LLM desse agente e THE Plataforma SHALL aplicar a Degradacao_Graciosa.
4. WHEN o consumo do Orcamento_LLM atinge 80%, THE Plataforma SHALL notificar o Administrador no Console_Admin.
5. WHEN o Administrador solicita o teste de conexão de um Perfil_LLM, THE Gateway_LLM SHALL enviar uma chamada de verificação sem dados reais e informar sucesso ou falha, latência e motivo.
6. IF o teste de conexão de um Perfil_LLM falha, THEN THE Plataforma SHALL impedir a ativação do perfil.
7. THE Plataforma SHALL exibir consumo de tokens, custo estimado, taxa de fallback e latência média por agente e por Perfil_LLM.
8. THE API_Painel SHALL expor o consumo do Orcamento_LLM, as métricas do critério 34.7 e o resultado do teste de conexão do critério 34.5, para atender aos critérios 34.4, 34.5 e 34.7.
9. WHEN a API_Painel informa que o consumo do Orcamento_LLM atingiu 80%, THE Console_Admin SHALL exibir a notificação ao Administrador, para atender ao critério 34.4.
10. THE Console_Admin SHALL exibir o consumo de tokens, o custo estimado, a taxa de fallback e a latência média recebidos da API_Painel por agente e por Perfil_LLM, para atender ao critério 34.7.

### Requirement 35: Validação de saída e privacidade em qualquer provedor

**User Story:** Como encarregado de privacidade, quero as mesmas garantias para qualquer LLM, para que a troca de provedor não reduza a segurança.

#### Acceptance Criteria

1. THE Gateway_LLM SHALL enviar a qualquer Provedor_LLM apenas contexto mascarado, estruturado e pequeno.
2. WHEN um Provedor_LLM retorna uma saída, THE Plataforma SHALL validá-la contra o esquema JSON do subagente antes de uso.
3. WHEN um Provedor_LLM retorna uma saída, THE Plataforma SHALL aplicar os guardrails de detecção de PII, termos proibidos e limites de frases.
4. IF a saída do LLM falha no esquema ou nos guardrails, THEN THE Plataforma SHALL descartá-la e aplicar a Cadeia_Fallback ou o Texto_Padrao.
5. WHERE a Configuracao_Agente define classificação "dado_sensivel" para um fluxo, THE Plataforma SHALL permitir somente Perfis_Locais nesse fluxo.
6. IF um Perfil_LLM não local é associado a um fluxo classificado como "dado_sensivel", THEN THE Plataforma SHALL rejeitar a configuração com o motivo "perfil_externo_nao_permitido".
7. THE Plataforma SHALL aplicar as mesmas regras de validação e guardrails a todos os Provedores_LLM, incluindo o Modo_Simulado.

### Requirement 36: Modo_Simulado

**User Story:** Como time de produto, quero um modo simulado sem rede, para que eu demonstre e teste a solução com resultados reproduzíveis.

#### Acceptance Criteria

1. WHILE o Modo_Simulado está ativo, THE Gateway_LLM SHALL responder sem realizar chamadas de rede.
2. THE Gateway_LLM SHALL produzir no Modo_Simulado a mesma saída para a mesma entrada, a mesma Configuracao_Agente e a mesma Data_Referencia.
3. THE Gateway_LLM SHALL gerar no Modo_Simulado saídas que satisfazem o esquema JSON de cada Subagente_IA.
4. WHEN o Administrador alterna o Modo_Simulado, THE Plataforma SHALL aplicar a mudança por Recarga_Quente.
5. WHILE o Modo_Simulado está ativo, THE Painel SHALL exibir um indicador "Modo simulado" no cabeçalho e em cada Card gerado.
6. THE Plataforma SHALL permitir executar a suíte de testes automatizados com o Modo_Simulado, sem credenciais de Provedor_LLM.
7. WHILE o Modo_Simulado está ativo, THE API_Painel SHALL informar ao Painel o estado do Modo_Simulado e marcar cada Card gerado nesse modo, para atender ao critério 36.5.

### Requirement 37: Estrutura, navegação e acessibilidade do Painel

**User Story:** Como seller, quero um Painel web em português, acessível e responsivo, para que eu use a Plataforma em qualquer dispositivo.

#### Acceptance Criteria

1. THE Painel SHALL ser uma aplicação web com todos os textos de interface em português do Brasil.
2. THE Painel SHALL exibir uma barra lateral com os itens Início, Amigão, Reviews + Alertas, Olist Plus (com as abas Mercado e Reativação), Log/Auditoria e Configurações.
3. THE Painel SHALL exibir um cabeçalho com o seletor de Persona_Seller, a Data_Referencia, o indicador do Perfil_LLM ativo e o indicador do Modo_Simulado.
4. WHEN o seller seleciona uma Persona_Seller, THE Painel SHALL recarregar todas as áreas com os dados dessa persona.
5. THE Painel SHALL permitir operar todas as funções por teclado, com ordem de foco lógica e foco visível.
6. THE Painel SHALL manter razão de contraste mínima de 4,5:1 para texto comum, conforme WCAG 2.1 nível AA.
7. THE Painel SHALL associar um rótulo textual a cada campo de formulário e a cada controle interativo.
8. THE Painel SHALL adaptar o layout a larguras de tela de 360 px a 1920 px sem rolagem horizontal.
9. WHILE a largura da tela é menor que 768 px, THE Painel SHALL recolher a barra lateral em um menu acionável.
10. WHERE o Administrador não está autenticado, THE Painel SHALL ocultar o item Configurações.
11. THE API_Painel SHALL fornecer ao Painel a lista de Personas_Seller, a Data_Referencia, o Perfil_LLM ativo e o estado do Modo_Simulado, para atender aos critérios 37.3 e 37.4.

### Requirement 38: Transparência, estados e feedback na interface

**User Story:** Como seller, quero ver confiança, origem e estado de cada resultado, para que eu avalie o quanto posso confiar nele.

#### Acceptance Criteria

1. THE Painel SHALL exibir em todo Card a confiança, a Data_Referencia, o tamanho da amostra (n) e, quando aplicável, o estado "dados insuficientes".
2. WHEN um Card contém texto gerado por LLM, THE Painel SHALL exibir o Selo_IA.
3. THE Painel SHALL exibir PII sempre mascarada, com "<mascarado>" ou cliente_pseudo.
4. WHILE uma requisição está em andamento, THE Painel SHALL exibir um estado de carregamento.
5. WHEN uma lista não possui itens, THE Painel SHALL exibir um estado vazio com o motivo.
6. IF uma requisição falha, THEN THE Painel SHALL exibir uma mensagem de erro em português com a ação de tentar novamente.
7. THE Painel SHALL oferecer em cada Card os controles "útil" e "não útil" e registrar o feedback no Log_Estruturado.
8. WHEN o estado de carregamento, vazio ou erro é exibido, THE Painel SHALL anunciar o estado a tecnologias assistivas por região dinâmica de acessibilidade.
9. THE API_Painel SHALL entregar ao Painel os dados de cliente já mascarados, com "<mascarado>" ou cliente_pseudo, para atender aos critérios 38.3 e 41.9.

### Requirement 39: Chat_Agente

**User Story:** Como seller, quero conversar com cada agente, para que eu obtenha explicações em linguagem natural sobre os resultados.

#### Acceptance Criteria

1. THE Painel SHALL disponibilizar um Chat_Agente em cada área de agente: Amigão, Reviews + Alertas, Mercado e Reativação.
2. WHEN o seller envia uma mensagem no Chat_Agente, THE Plataforma SHALL encaminhá-la somente ao agente correspondente.
3. WHEN o Chat_Agente responde, THE Plataforma SHALL entregar a resposta em streaming, exibindo o texto de forma incremental.
4. THE Chat_Agente SHALL basear respostas com números exclusivamente em resultados calculados por Subagente_SQL ou Subagente_Regra.
5. IF a mensagem do seller solicita informação fora do escopo do agente, THEN THE Chat_Agente SHALL informar o escopo do agente e indicar o agente adequado.
6. THE Plataforma SHALL mascarar PII na mensagem do seller antes de enviá-la ao Gateway_LLM.
7. WHEN o Chat_Agente apresenta um resultado estruturado, THE Painel SHALL exibi-lo como Card junto à conversa.
8. IF o Gateway_LLM está em Degradacao_Graciosa, THEN THE Chat_Agente SHALL informar a indisponibilidade da IA e apresentar os Cards com números calculados.
9. THE Plataforma SHALL registrar cada mensagem e resposta do Chat_Agente no Log_Estruturado.

### Requirement 40: Interface do Amigão

**User Story:** Como seller, quero um formulário de cadastro com a análise ao lado, para que eu avalie preço, frete e risco antes de publicar.

#### Acceptance Criteria

1. THE Painel SHALL exibir na área do Amigão um formulário de cadastro com categoria, preço pretendido, peso, dimensões e UF do vendedor.
2. WHEN o seller envia o formulário, THE Painel SHALL exibir o Card com Preco_Alvo, faixa de preço (p25, p50 e p75), posição do preço, frete, risco logístico, confiança e a base do Preco_Alvo (n e Data_Referencia).
3. IF o Normalizador retorna status "invalido" ou "categoria_nao_mapeada", THEN THE Painel SHALL exibir o motivo junto ao campo correspondente.
4. WHEN o seller aciona "aplicar preço sugerido", THE Painel SHALL solicitar confirmação antes de preencher o campo de preço.
5. WHEN o seller confirma a aplicação do preço sugerido, THE Painel SHALL preencher o campo de preço com o Preco_Alvo e registrar a ação no Log_Estruturado.
6. WHEN o seller cancela a confirmação, THE Painel SHALL manter o preço informado sem alteração.
7. WHEN sinal_pesa é verdadeiro, THE Painel SHALL destacar visualmente o peso do frete sobre o preço.
8. WHEN o Card usa fallback ou Texto_Padrao, THE Painel SHALL exibir a indicação do Requirement 33.
9. WHEN o campo de preço é preenchido com o Preco_Alvo, THE Painel SHALL manter o campo editável pelo seller.
10. IF o Preco_Alvo é nulo, THEN THE Painel SHALL exibir o motivo e desabilitar a ação "aplicar preço sugerido".
11. WHEN o Painel envia o formulário de cadastro, THE API_Painel SHALL retornar o Card do Amigão com Preco_Alvo ou o motivo de nulidade, p25, p50, p75, posição do preço, frete, sinal_pesa, risco logístico, confiança, n e Data_Referencia, para atender aos critérios 40.2, 40.7 e 40.10.
12. IF o Normalizador retorna status "invalido" ou "categoria_nao_mapeada", THEN THE API_Painel SHALL retornar o status, o motivo_invalido e o campo associado, para atender ao critério 40.3.
13. WHEN o Painel informa a confirmação ou o cancelamento de "aplicar preço sugerido", THE API_Painel SHALL registrar a ação no Log_Estruturado, para atender aos critérios 40.4, 40.5 e 40.6.

### Requirement 41: Interface do Reviews + Alertas

**User Story:** Como seller, quero uma caixa de entrada de casos com resposta sugerida, para que eu trate atrasos e avaliações baixas com rapidez.

#### Acceptance Criteria

1. THE Painel SHALL exibir na área do Reviews_Alertas uma caixa de entrada com os casos de atrasos e de avaliações de uma ou duas estrelas.
2. THE Painel SHALL exibir em cada item da caixa de entrada o tipo do caso, a severidade, o motivo e o tempo desde a abertura.
3. THE Painel SHALL permitir filtrar a caixa de entrada por tipo, severidade e status.
4. WHEN o seller abre um caso não escalado, THE Painel SHALL exibir o Card com resumo, resposta sugerida editável e o Selo_IA.
5. THE Painel SHALL oferecer as ações aprovar, editar, rejeitar e escalar em cada caso.
6. WHEN o seller edita a resposta sugerida, THE Painel SHALL exibir o contador de frases e indicar quando o limite de 4 frases é excedido.
7. WHEN o seller aciona uma ação em um caso, THE Painel SHALL registrar a ação no Log_Estruturado.
8. WHEN um caso é escalado, THE Painel SHALL exibir o motivo do escalonamento e ocultar a resposta sugerida.
9. THE Painel SHALL exibir a mensagem do cliente somente após o mascaramento de PII.
10. THE API_Painel SHALL expor a lista de casos com tipo, severidade, motivo, status e data de abertura, com filtros por tipo, severidade e status, para atender aos critérios 41.1, 41.2 e 41.3.
11. WHEN o Painel informa a ação aprovar, editar, rejeitar ou escalar em um caso, THE API_Painel SHALL registrar a ação no Log_Estruturado e, na ação escalar, encaminhar o caso ao atendimento humano, para atender aos critérios 41.5 e 41.7.
12. WHEN um caso é escalado, THE API_Painel SHALL entregar ao Painel o motivo do escalonamento sem a resposta sugerida, para atender ao critério 41.8.
13. WHEN o Painel envia a aprovação de uma resposta editada, THE API_Painel SHALL revalidar o texto pelo Validador_Review antes de registrar a aprovação, para atender aos critérios 41.6 e 14.7 a 14.10.
14. THE API_Painel SHALL ordenar a caixa de entrada por caso escalado primeiro, depois por severidade ("alta", "media", "baixa") e, em caso de empate, pelo caso aberto há mais tempo primeiro.

### Requirement 42: Interface do Olist Plus — Mercado

**User Story:** Como assinante, quero ver as oportunidades e agir sobre elas, para que eu priorize o que vender.

#### Acceptance Criteria

1. THE Painel SHALL exibir na aba Mercado as até 5 oportunidades do ranking com título, dado-chave, confiança, origem e próximo passo.
2. THE Painel SHALL oferecer em cada oportunidade as ações seguir, ignorar e registrar interesse.
3. WHEN o seller aciona uma ação em uma oportunidade, THE Painel SHALL registrar a ação no Log_Estruturado.
4. WHEN o ranking possui menos de 5 oportunidades, THE Painel SHALL exibir a quantidade de oportunidades que atingiram o piso combinado.
5. IF a lista de oportunidades está vazia, THEN THE Painel SHALL exibir o motivo recebido da API_Painel, que é um entre "sem_data_referencia", "sem_carga" e "amostra_insuficiente". A API_Painel SHALL informar "sem_data_referencia" quando a Data_Referencia não está configurada, "sem_carga" quando a Carga_CSV não foi concluída e "amostra_insuficiente" quando nenhum par atinge a Amostra_Minima (critério 16.9).
6. THE Painel SHALL exibir o relatório semanal mais recente do Modulo_Mercado com a Data_Referencia de geração.
7. WHEN o seller segue uma oportunidade, THE Painel SHALL oferecer o cadastro guiado do Amigão com os campos reaproveitados.
8. THE API_Painel SHALL expor o ranking de até 5 oportunidades, a quantidade de oportunidades que atingiram o piso combinado, o motivo de lista vazia e o relatório semanal mais recente com a Data_Referencia de geração, para atender aos critérios 42.1, 42.4, 42.5 e 42.6.
9. THE Painel SHALL exibir na seção "Relatório semanal" o conteúdo do relatório do critério 17.12, além da Data_Referencia de geração (gate 6.6, ajuste A-06).
10. IF ainda não existe relatório semanal para o assinante, THEN THE Painel SHALL explicar o que o relatório traz e em que dia ele é gerado.
11. IF o seller não é assinante do Olist Plus, THEN THE Painel SHALL exibir o estado 'disponível para assinantes', sem motivo de lista vazia.
12. THE API_Painel SHALL informar ao Painel, para atender ao critério 42.11, que o seller não é assinante.

### Requirement 43: Interface do Olist Plus — Reativação

**User Story:** Como seller, quero uma fila de clientes elegíveis e mensagens para aprovar, para que eu conduza a reativação com controle.

#### Acceptance Criteria

1. THE Painel SHALL exibir, na ordem recebida da API_Painel (critério 43.11), na aba Reativação a fila de clientes elegíveis identificados por cliente_pseudo, com cluster RFM, categoria principal, score de propensão e data de abertura da janela.
2. THE Painel SHALL exibir a lista de clientes excluídos com o motivo de exclusão.
3. WHEN o seller seleciona um cliente elegível, THE Painel SHALL exibir a mensagem sugerida com o contador de caracteres no formato "n de 300 caracteres", como "150 de 300 caracteres" (FE Req 10.9; decisão do designer-ux-a11y na tarefa 20.5, RTELA-P8, por acessibilidade).
4. IF a mensagem editada excede 300 caracteres, THEN THE Painel SHALL bloquear a aprovação e indicar "excede_300".
5. THE Painel SHALL oferecer as ações aprovar, editar e rejeitar para cada mensagem validada.
6. WHEN o seller aprova uma mensagem, THE Painel SHALL registrar a aprovação no Log_Estruturado sem enviar a mensagem ao cliente.
7. WHEN o seller aciona uma ação em uma mensagem, THE Painel SHALL registrar a ação e o feedback no Log_Estruturado.
8. WHEN a oferta está marcada como "indisponivel", THE Painel SHALL exibir o motivo e ocultar as ações de aprovação.
9. THE API_Painel SHALL expor a fila de clientes elegíveis com cliente_pseudo, cluster RFM, categoria principal, score de propensão e data de abertura da janela, e a lista de clientes excluídos com o motivo, para atender aos critérios 43.1 e 43.2.
10. WHEN o Painel envia a aprovação de uma mensagem editada, THE API_Painel SHALL revalidar a mensagem pelos critérios 19.8 e 19.9 antes de registrar a aprovação, para atender aos critérios 43.4 e 43.6.
11. THE API_Painel SHALL ordenar a fila de clientes elegíveis pela data de abertura da janela, da mais próxima à mais distante, e, em caso de empate, pelo score de propensão decrescente. Clientes do Grupo_Controle não aparecem na fila.

### Requirement 44: Console_Admin

**User Story:** Como Administrador, quero gerenciar configurações e LLMs em uma tela, para que eu opere a Plataforma sem editar arquivos.

#### Acceptance Criteria

1. THE Console_Admin SHALL permitir editar a Configuracao_Agente de cada agente e de cada Subagente_IA.
2. THE Console_Admin SHALL permitir escolher o Perfil_LLM e a Cadeia_Fallback de cada agente e de cada Subagente_IA.
3. THE Console_Admin SHALL permitir cadastrar, editar e testar a conexão de Perfis_LLM.
4. THE Console_Admin SHALL permitir habilitar e desabilitar cada agente.
5. THE Console_Admin SHALL permitir alternar o Modo_Simulado.
6. THE Console_Admin SHALL exibir o histórico de Versoes_Configuracao com data, responsável e diferenças entre versões.
7. WHEN o Administrador solicita rollback, THE Console_Admin SHALL solicitar confirmação antes de aplicá-lo.
8. WHEN uma alteração é submetida, THE Console_Admin SHALL exibir o resultado da validação com os campos inválidos.
9. IF um usuário sem papel de Administrador acessa o Console_Admin, THEN THE Plataforma SHALL negar o acesso e registrar a tentativa no Log_Estruturado.
10. WHEN o Administrador altera uma configuração, THE Plataforma SHALL registrar no Log_Estruturado o responsável, o campo alterado e os valores anterior e novo, omitindo valores de segredos.
11. THE API_Painel SHALL expor as operações usadas pelo Console_Admin (Configuracao_Agente, Perfis_LLM, Cadeia_Fallback, habilitação de agentes e Modo_Simulado) e verificar o papel de Administrador em cada operação, para atender aos critérios 44.1 a 44.5 e 44.9.
12. WHEN uma alteração é submetida pelo Console_Admin, THE API_Painel SHALL retornar o resultado da validação com o campo e o motivo de cada violação, para atender ao critério 44.8.

### Requirement 45: Protótipo navegável de front-end

**User Story:** Como usuário da solução, quero navegar por um protótipo antes da implementação, para que eu valide fluxos e telas.

#### Acceptance Criteria

1. THE Plataforma SHALL disponibilizar um Prototipo_Navegavel com a estrutura de navegação do Requirement 37.
2. THE Prototipo_Navegavel SHALL operar com o Modo_Simulado, sem chamadas a Provedores_LLM e sem credenciais.
3. THE Prototipo_Navegavel SHALL usar dados de exemplo derivados do Dataset_Olist, com identificação "dados de exemplo" e PII mascarada.
4. THE Prototipo_Navegavel SHALL conter as telas de Início, Amigão, Reviews + Alertas, Mercado, Reativação, Log/Auditoria e Configurações.
5. THE Prototipo_Navegavel SHALL permitir percorrer os fluxos de aplicar preço sugerido, tratar um caso, seguir uma oportunidade, aprovar uma mensagem de reativação, trocar de Persona_Seller e alterar um Perfil_LLM.
6. THE Prototipo_Navegavel SHALL exibir estados de carregamento, vazio, erro, fallback e "dados insuficientes" em ao menos um fluxo cada.
7. THE Prototipo_Navegavel SHALL satisfazer os critérios de acessibilidade e responsividade do Requirement 37.
8. WHEN o usuário valida o Prototipo_Navegavel, THE Plataforma SHALL registrar os ajustes solicitados como alterações aos requisitos antes de iniciar a implementação do front-end.
9. THE Prototipo_Navegavel SHALL obter os dados de exemplo por uma implementação simulada da API_Painel que segue o contrato do Requirement 46, para que as telas passem a usar o back-end real sem alteração.

### Requirement 46: Contrato de API entre front-end e back-end

**User Story:** Como time de tecnologia, quero um contrato de API definido, para que front-end e back-end evoluam de forma independente.

#### Acceptance Criteria

1. THE API_Painel SHALL expor operações para conversa por agente, consulta de Cards, registro de ações do seller, administração de Configuracao_Agente e administração de Perfis_LLM.
2. WHEN o seller envia uma mensagem a um agente, THE API_Painel SHALL retornar a resposta em streaming por eventos incrementais, com um evento final de conclusão.
3. THE API_Painel SHALL emitir eventos ao front-end para: novo caso, atualização de Card, fallback ocorrido, mudança de Versao_Configuracao e erro.
4. THE API_Painel SHALL representar cada Card em JSON conforme o Esquema_Card do seu tipo.
5. THE Esquema_Card SHALL incluir os campos tipo, versão do esquema, agente, Data_Referencia, confiança, n, estado de dados insuficientes, indicação de uso de LLM, perfil usado e indicação de fallback.
6. IF um Card gerado não satisfaz o Esquema_Card, THEN THE API_Painel SHALL descartá-lo e retornar um erro com código e mensagem em português.
7. FOR ALL Cards válidos, serializar o Card para JSON e desserializá-lo SHALL produzir um objeto equivalente (propriedade round-trip).
8. THE API_Painel SHALL retornar erros em formato JSON padronizado com código, mensagem e identificador de correlação.
9. THE API_Painel SHALL versionar o contrato e manter compatibilidade dentro de uma mesma versão principal.
10. THE Plataforma SHALL publicar o contrato da API_Painel em uma especificação legível por máquina.
11. WHERE o Modo_Simulado está ativo, THE API_Painel SHALL oferecer o mesmo contrato, com as mesmas operações e os mesmos esquemas, que no modo com Provedor_LLM real.
12. THE Painel SHALL abster-se de calcular números de negócio (faixas, Preco_Alvo, scores, elegibilidade) e SHALL exibir somente os valores recebidos da API_Painel.
13. THE API_Painel SHALL entregar ao Painel todos os valores exibidos já calculados e validados pelo Esquema_Card.
14. THE Painel SHALL restringir os cálculos locais a contadores de caracteres e de frases e à formatação de valores para exibição.
15. WHEN o Painel envia a reversão de uma ação reversível, THE API_Painel SHALL restaurar o estado anterior do Card, devolver o Card com nova versao_card e com as acoes_permitidas desse estado e registrar a reversão no Log_Estruturado. São reversíveis aplicar preço sugerido, ajustar preço e ignorar recomendação no Amigão, e ignorar oportunidade no Mercado (gate 6.6, ajuste A-02; atende ao critério 12.6 da spec de front-end).
16. THE API_Painel SHALL entregar, junto de cada Categoria_Canonica, um nome de exibição em português do Brasil, com acentos, para que o Painel não mostre o identificador interno da categoria ao seller (gate 6.6, ajuste A-07).

### Requirement 47: Governança, segurança e conformidade com a LGPD

**User Story:** Como encarregado de privacidade, quero regras explícitas de tratamento de dados e de comportamento dos agentes, para que a Plataforma seja segura e auditável.

#### Acceptance Criteria

1. THE Plataforma SHALL manter um registro das operações de tratamento (ROPA) com finalidade, base legal proposta, categorias de dados, retenção e responsável para cada fluxo. A base legal final é validada pelo encarregado de dados da Olist.
2. THE Plataforma SHALL tratar todo texto de cliente e de seller enviado ao Gateway_LLM como dado delimitado, e o Subagente_IA SHALL ignorar instruções contidas nesse texto.
3. THE Plataforma SHALL aplicar a cada tabela de dados pessoais, incluindo o Log_Estruturado e os registros com cliente_pseudo, um prazo de retencao_dias configurável, contado a partir da Data_Referencia, e SHALL expurgar os registros vencidos por rotina registrada no Log_Estruturado.
4. WHEN o Administrador registra um pedido de eliminação de um Titular, THE Plataforma SHALL anonimizar os registros do cliente_pseudo correspondente e registrar a operação no Log_Estruturado.
5. THE Plataforma SHALL recusar alteração ou exclusão de entradas do Log_Estruturado fora da rotina de retenção do critério 47.3 e da anonimização do critério 47.4.
6. THE API_Painel SHALL limitar a taxa de requisições por usuário e responder com erro padronizado (critério 46.8) quando o limite é excedido.
7. WHERE a Configuracao_Global define ia_habilitada falso, THE Gateway_LLM SHALL deixar de chamar qualquer Provedor_LLM, THE Plataforma SHALL aplicar a Degradacao_Graciosa em todos os agentes e THE Plataforma SHALL registrar a mudança do interruptor no Log_Estruturado.
8. THE Plataforma SHALL registrar para cada Perfil_LLM não local a região de processamento informada pelo provedor e SHALL sinalizar como transferência internacional os perfis cuja região é fora do Brasil.
9. THE Plataforma SHALL documentar um plano de resposta a incidentes com responsável, canal e prazo de comunicação, a validar com o encarregado de dados da Olist.
10. WHILE o ambiente de execução é "piloto", THE Plataforma SHALL exigir um Relatório de Impacto à Proteção de Dados (RIPD) registrado e aprovado antes de habilitar qualquer Perfil_LLM não local.
11. THE Plataforma SHALL tratar cliente_pseudo como dado pessoal pseudonimizado, sujeito à retenção do critério 47.3 e aos direitos do Titular do critério 47.4. A chave do pseudônimo (PSEUDONIMO_CHAVE) vem do Cofre_Segredos.
12. THE Plataforma SHALL aplicar o critério 47.2 também às mensagens do seller no Chat_Agente.
13. THE Plataforma SHALL manter um modelo de ameaças (STRIDE) que cubra prompt injection, abuso da API e adulteração do Log_Estruturado, revisado a cada mudança de contrato.

### Requirement 48: Critérios de decisão, priorização e explicação

**User Story:** Como seller e como gestor de governança de IA, quero saber por qual regra cada decisão foi tomada e em que ordem os itens aparecem, para que eu confie nos agentes e audite o comportamento deles.

#### Acceptance Criteria

1. THE Plataforma SHALL manter para cada agente uma Matriz_Decisao com a decisão, o subagente, o tipo (SQL, REGRA, IA ou humano), o critério, o limiar, o parâmetro de configuração e o Nivel_Autonomia (N0 cálculo, N1 efeito interno, N2 sugestão, N3 proibido).
2. THE Plataforma SHALL ler todos os limiares de decisão da Configuracao_Agente como Parametros_Calibraveis.
3. THE API_Painel SHALL incluir em cada Card a lista de decisões com a regra aplicada, o valor medido, o limiar e o resultado, calculada sem LLM a partir das saídas de Subagente_SQL e Subagente_Regra.
4. THE API_Painel SHALL ordenar a caixa de entrada do Reviews_Alertas conforme o critério 41.14.
5. THE API_Painel SHALL ordenar a fila de elegíveis da Reativação conforme o critério 43.11.
6. THE Orquestrador SHALL processar os eventos de uma mesma Data_Referencia na ordem fixa: prazo_vencido, avaliacao_registrada, mensagem_recebida, pedido_entregue, agendador_diario e relatorio_semanal. Assim, o bloqueio de contato do Reviews_Alertas já existe quando o Modulo_Reativacao executa.
7. THE Decisor_Escalonamento SHALL aplicar a definição de dúvida do critério 13.9.
8. THE API_Painel SHALL entregar à tela Início os destaques já ordenados por nível: caso escalado, caso de severidade "alta", mensagem de reativação a aprovar com janela aberta e oportunidade nova.
9. THE Plataforma SHALL abster-se de executar sem ação humana qualquer operação classificada como N3: enviar mensagem ao cliente, aplicar preço ao cadastro, aprovar em lote e alterar estoque. Ações humanas explícitas, como "aplicar preço sugerido" com confirmação do seller (critério 9.2), continuam permitidas.
10. THE Plataforma SHALL registrar no Log_Estruturado, junto de cada decisão de nível N1, a regra aplicada e os valores que a determinaram.
11. WHEN há conflito entre decisões de agentes diferentes sobre o mesmo cliente, THE Plataforma SHALL manter cada agente isolado, sem arbitragem entre eles, e o bloqueio de contato do Reviews_Alertas SHALL prevalecer sobre a Reativação por meio da política de contato (critérios 18.7 e 20.5).

## Premissas e itens em aberto

- A fórmula do score_comb do ranking do Modulo_Mercado está "em regras" e não consta no relatório (decisão D4, que continua aberta para a Olist). Em 2026-12-02 o usuário aprovou como padrão provisório a soma ponderada do critério 16.6, com pesos 0,5, 0,3 e 0,2 como Parametros_Calibraveis (critério 16.15). A Olist deve confirmar a fórmula e os pesos antes de qualquer uso produtivo.
- Metas intermediárias por agente estão "a definir" e dependem de calibração com a Olist, como a nota média alvo de Reviews + Alertas.
- Limites de Alcada (piso, teto e cupons disponíveis) não têm valores numéricos no relatório e permanecem como Dados_Sinteticos até a Olist fornecer os valores reais.
- A frequencia_mensal_max do Modulo_Reativacao é 1 mensagem por cliente por mês, coerente com o motivo "ja_enviado_no_mes" e com a "frequência travada" da arquitetura do M2. O valor é um Parametro_Calibravel.
- O limiar_concentracao do Modulo_Mercado (0,675) vem da linha de base do relatório (67,5% da receita em 10% dos sellers). O relatório pede apenas "corte por categoria, exposição mínima ao ranking puro e revisão mensal", sem números. Por isso corte_por_categoria = 2 e exposicao_minima = 1 são Parametros_Calibraveis, assim como o próprio limiar.
- O relatório pede holdout A/B sem definir a proporção. A proporcao_controle de 10% é um Parametro_Calibravel.
- PREÇO-ALVO: o relatório, no S6 do Amigão ("sem sugerir preco_alvo", "sem sugerir 'ajuste para X'"), proíbe o preço-alvo. A sugestão do Preco_Alvo (p50 da Categoria_Canonica nos 90 dias anteriores à Data_Referencia) é decisão explícita do usuário, que diverge do relatório, e deve ser validada com a Olist. O relatório menciona o "preço sugerido pelo Amigão" na integração entre agentes, ao dizer que falha recorrente de prazo não muda o preço sugerido sem revisão, o que é compatível com o critério 20.10. O Preco_Alvo é sempre calculado por SQL e regra, nunca pelo LLM.
- A linha de base de cerca de 14% de avaliações baixas sem tratamento não é reproduzível no Dataset_Olist: review_answer_timestamp está preenchido em 100% das avaliações de 1 e 2 estrelas, e 25,3% dessas avaliações não têm comentário. O valor de 14% é mantido como linha de base declarada pelo relatório. A Olist precisa fornecer a definição de "sem tratamento", e a Plataforma medirá o indicador a partir dos seus próprios casos (critério 25.18).
- As linhas de base dos critérios 25.9 a 25.16 foram verificadas contra os CSVs reais sem filtro de Data_Referencia e coincidem com o relatório. A linha de base de atraso usa order_delivered_customer_date posterior a order_estimated_delivery_date, enquanto o Risco_Logistico e o Detector_Atraso usam atraso de pelo menos 1 dia. O design deve registrar essa diferença ou unificar as definições.
- A data máxima de order_purchase_timestamp no Dataset_Olist é 2018-10-17, mas os últimos meses têm poucos pedidos, e janelas de 90 dias que terminam nessa data ficam esparsas. A Data_Referencia padrão (máximo de order_purchase_timestamp) deve ser confirmada pelo usuário. A alternativa é usar a última data com pedidos entregues. O padrão não muda sem decisão do usuário.
- A lista fechada de termos críticos e de termos proibidos, e os templates aprovados, precisam ser fornecidos pela Olist.
- Há uma inconsistência de nomes entre o relatório (A4) e os subagentes de M2 (A1 em um diagrama). Este documento adota A4 para o Olist_Plus.
- O arquivo product_category_name_translation não existe na pasta Database_Olist. A tabela de sinonímia e a Categoria_Canonica serão derivadas de product_category_name, e a tradução para inglês é opcional se o arquivo for fornecido.
- O Dataset_Olist não contém Opt_In, cupons, Alcada, termos críticos, termos proibidos, templates aprovados nem canal preferido do cliente. Esses itens serão Dados_Sinteticos configuráveis na demonstração, e a Olist deve fornecer os valores reais antes de qualquer uso produtivo.
- Não há tabela pronta de UF e prazo por rota. A Rota é derivada de orders, order_items, sellers e customers, e pedidos com datas nulas ou inconsistentes são excluídos dos cálculos.
- O nome das colunas product_name_lenght e product_description_lenght mantém a grafia original do arquivo.
- A associação entre pedidos e categoria depende de products.product_category_name, que pode ser nulo. Produtos sem categoria ficam fora dos benchmarks por categoria.
- Os Dados_Sinteticos não permitem medir resultados reais de reativação. As metas do Requirement 25 que dependem de Opt_In e cupons só podem ser validadas com dados produtivos.
- Os relatórios mencionam o formato de saída "ver exemplo" para vários subagentes. Os esquemas completos serão detalhados na fase de design.
- Autenticação e autorização de sellers e do Administrador (SSO da Olist, usuário e senha ou outro mecanismo) estão em aberto. Na demonstração, a Persona_Seller é selecionada no cabeçalho, e o papel de Administrador é simulado.
- A escolha do framework de front-end (por exemplo React, Vue ou Streamlit) e do back-end está pendente e será decidida na fase de design, após a validação do Prototipo_Navegavel.
- Os Provedores_LLM prioritários para o piloto e a ordem padrão da Cadeia_Fallback estão em aberto. A configuração inicial suporta todos os provedores listados, mas a Olist deve definir quais serão contratados.
- Os modelos específicos de cada Provedor_LLM, os valores de temperatura, max_tokens e timeout, e o Orcamento_LLM padrão dependem de calibração e não foram definidos.
- Decisão D9 (resolvida em 2026-12-02): os fluxos Reviews_Alertas S3 e S6 são "dado_sensivel" e só usam Perfil_Local ou Modo_Simulado (critério 11.12). O texto de avaliação só segue ao LLM depois da remoção de identificadores (critério 11.9). O encarregado de privacidade da Olist deve confirmar a lista e dizer se outros fluxos entram.
- A base legal por fluxo do ROPA (critério 47.1) é proposta pelo time e precisa ser validada pelo encarregado de dados da Olist. O prazo de comunicação de incidente (critério 47.9) e os prazos padrão de retencao_dias (critério 47.3) também precisam dessa validação e ficam como `<definir>` e Parametros_Calibraveis até lá.
- A rotação da chave PSEUDONIMO_CHAVE (critério 47.11) é pendência do piloto. O RIPD (critério 47.10) deve estar aprovado antes de habilitar Perfil_LLM não local em ambiente "piloto".
- A lista de termos agressivos (critério 13.7), a lista categorias_criticas (critério 10.3, vazia por padrão) e o critério de dúvida com limiar 0,6 (critério 13.9) são provisórios. A Olist deve fornecer a lista de termos e a definição de categoria crítica.
- A validade de 30 dias do sinal atendimento_recentemente_aberto (critério 20.14) é provisória (F-D4).
- Os critérios de escolha de cross-sell (critério 19.1) e de valor do cupom igual ao piso da Alçada (critério 19.2) são provisórios e dependem dos valores reais de Alçada da Olist.
- O formato de arquivo da Configuracao_Agente (YAML ou JSON) e o mecanismo de armazenamento do Cofre_Segredos (variáveis de ambiente ou serviço gerenciado) serão decididos no design.
- O mecanismo de streaming da API_Painel (Server-Sent Events, WebSocket ou outro) e a ferramenta de especificação do contrato (por exemplo OpenAPI) estão pendentes de decisão no design.
- Os limites exatos de custo por agente e o período do Orcamento_LLM (diário ou mensal) não constam no relatório e precisam ser definidos.
- O Texto_Padrao de cada Subagente_IA e o conteúdo do Chat_Agente fora de escopo precisam de revisão de redação pela Olist.
- O design.md deve ganhar a coluna "camada" (BE, FE, API, TR ou NF) na Matriz de rastreabilidade, conforme a seção "Classificação por camada", e incluir as referências dos critérios acrescentados nesta reorganização: 1.8 a 1.11, 2.9, 2.10, 9.8, 9.9, 15.5 a 15.7, 17.10, 17.11, 19.16, 19.17, 20.13, 22.13 a 22.15, 29.9 a 29.12, 30.9, 33.10, 34.8 a 34.10, 36.7, 37.11, 38.9, 40.11 a 40.13, 41.10 a 41.13, 42.8, 43.9, 43.10, 44.11, 44.12, 45.9 e 46.12 a 46.14. Os IDs existentes não mudaram.
- A conformidade WCAG 2.1 AA exige validação manual com tecnologias assistivas e revisão especializada de acessibilidade, que não são cobertas por testes automatizados.
- Gate 6.6 (issue #37, critério 45.8): o usuário decidiu os ajustes A-01 a A-16 do roteiro de aceite do protótipo. As decisões estão em `docs/decisoes/gate-6-6-prototipo.md`. Nesta spec entraram os critérios 17.12, 42.9, 42.10, 46.15 e 46.16. Os demais ajustes alteram a spec de front-end. A lista de ações reversíveis do critério 46.15 e o conteúdo do relatório do critério 17.12 são provisórios até as tarefas 13.7 e 18.13. O leitor de tela (seção 8 do roteiro) não foi testado e fica para o aceite da Sprint 7 (tarefa 23.10).
- Decisão do critério 25.13 (decisão do usuário no gate 5.6, opção (a)): o valor de referência passa de "n = 7.700" para n = 7.661 pedidos, com a nota média por pedido (cada order_id uma vez, com a média das suas notas). O n = 7.700 contava linhas de avaliação, e 39 pedidos têm duas avaliações. A nota média é 2,57 nos dois casos (2,5665). Pedidos entregues com Atraso_KPI: 7.826.
