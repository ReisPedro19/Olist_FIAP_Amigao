# contratos

Fonte da verdade dos contratos entre front-end e back-end. Dono: arquiteto-python. O teste de fumaça `tests/fumaca/test_contratos.py` (tarefa 3.6) valida tudo aqui sem rede: compila os JSON Schemas (draft 2020-12), resolve os `$ref`, valida os `examples`, exige que cada arquivo de `_exemplos_invalidos/` seja rejeitado e valida o `openapi.yaml` (OpenAPI 3.1).

| Pasta ou arquivo | O que é |
|---|---|
| `esquema_card/` | Esquema_Card 1.1: `card.json`, corpos por tipo, `trilha`, `sinais_contexto`, `decisoes`, `acoes_permitidas` e `ciclo_de_vida` |
| `subagentes/` | Saída de cada subagente (S1 a S7) |
| `sinais/` | Payloads dos quatro sinais do Barramento |
| `eventos/` | Os 10 eventos do Orquestrador: `{tipo, identificador, seller_id, payload}`. Ordem de processamento em `src/olist/nucleo/ordem_eventos.py` (Req 48.6) |
| `configuracao/` | Configuracao_Global, Configuracao_Agente e Perfil_LLM (ver o README da pasta) |
| `comum.json`, `envelope.json`, `resultado_etapa.json` | Tipos comuns, envelope de execução e resultado de etapa |
| `erro.json` | Erro padronizado `{codigo, mensagem, correlacao, detalhes}` |
| `openapi.yaml` | API_Painel `/v1`, versão 1.18.0 |
| `reversao_requisicao.json`, `reversao_resposta.json` | Corpo e resposta de `POST /v1/acoes/{id_acao_revertida}/reversao` ("desfazer"), e a oferta `reversao` de `AcaoResposta` |
| `_exemplos_invalidos/` | Documentos que o esquema `<schema>__<caso>.json` deve rejeitar |

## Tarefa 2.5: o que mudou

A versão principal do Esquema_Card continua `1.1`. Os campos novos do Card são opcionais. As mudanças que quebram um consumidor estão marcadas com **(quebra)**, e todas valem porque nenhum cliente consome o contrato ainda.

### Esquema_Card e corpos (dev-frontend, dev-backend)

| Mudança | Onde | Requisitos |
|---|---|---|
| `falhou` sai do status da trilha do Card **(quebra)**. Falha de etapa SQL ou REGRA não emite Card. `resultado_etapa.json` e o log mantêm `falhou` | `esquema_card/trilha.json` | R-21, Property F1 |
| `cliente_pseudo` vira `^cp1_[0-9a-f]{32}$` em todas as cópias **(quebra)** | `esquema_card/comum.json`, exemplos | 11.2, 11.10, 47.11 |
| Severidade com três valores: `leve` sai **(quebra)** do Card, de `classificacao`, do S1 Detector_Atraso e do sinal `log_de_jornada` | `esquema_card/comum.json`, `comum.json`, `subagentes/reviews_alertas_s1_*`, `sinais/log_de_jornada.json` | 10.3, 12.3 |
| `decisoes: [{regra, valor, limiar, resultado}]`, opcional, lista vazia por padrão. `valor` e `limiar` são número, texto sem PII ou nulo | `esquema_card/decisoes.json`, `card.json` | 48.3 |
| `dado_sensivel` (booleano, opcional). Verdadeiro só em `review_caso` | `card.json` | 11.12 |
| `sinais_contexto` aceita os quatro tipos do Barramento, com a origem coerente com o tipo (já era assim, agora com exemplos e testes) | `esquema_card/sinais_contexto.json` | 20.1, A18 |
| Corpo `invalido` do Amigão traz `status` (`invalido` ou `categoria_nao_mapeada`) e `motivo_invalido`. `erros[].campo` e `erros[].motivo` viram enums, com o campo coerente com o motivo. O S1 usa os mesmos enums **(quebra)** | `corpo_amigao.json`, `subagentes/amigao_s1_normalizador.json` | 40.3, 40.12, 3.2 |
| `tempos.aberto_ha_dias` (inteiro, obrigatório) no caso de review **(quebra)**. O servidor calcula sobre a Data_Referencia, o Painel só formata | `corpo_review_caso.json` | 41.2, 26.9 |
| Ação `registrar_pedido_opt_out` no lugar de `opt_out` **(quebra)** em `tipo_acao` e `acao_card`. Aparece em `review_caso` com contato liberado (`contato.bloqueio` nulo), em `reativacao_mensagem` `sugerida` e `aprovada`. Não aparece com contato bloqueado nem em caso escalado | `acoes_permitidas.json`, `ciclo_de_vida.json` | 21.4, 21.8, 21.9 |

### Subagentes e sinais (dev-backend, engenheiro-ia)

| Mudança | Onde | Requisitos |
|---|---|---|
| `tom_agressivo` (booleano, obrigatório) na classificação do S3. O S4 repete a classificação. Sempre falso com `origem = regra_proativa` **(quebra)** | `comum.json#/$defs/classificacao` | 12.9, 13.7, 23.1 |
| `motivo_vazio` do Mercado S3 aceita `sem_data_referencia`, `sem_carga` e `amostra_insuficiente` | `subagentes/mercado_s3_concorrencia_ranking.json` | 42.5, 42.8 |

### Configuração (dev-backend, engenheiro-ia, seguranca-lgpd)

| Mudança | Onde | Requisitos |
|---|---|---|
| `ia_habilitada` (booleano, padrão verdadeiro), `retencao_dias` (por tabela) e `rate_limit.requisicoes_por_minuto` na Configuracao_Global | `configuracao/configuracao_global.json`, `config/global.yaml` | 47.3, 47.6, 47.7 |
| `regiao_processamento` no Perfil_LLM. Obrigatória em perfil não local | `configuracao/perfil_llm.json` | 47.8 |
| `ranking.pesos` do `score_comb` (Mercado) e `severidade.{limite_baixa_dias, limite_media_dias, categorias_criticas}` (Reviews) | `configuracao/configuracao_agente.json`, `config/agentes/README.md` | 16.6, 16.15, 10.3 |

### API_Painel: a definir versão no merge (correção P1 a P6 da integração final, tarefa 23.6: dev-backend, para revisão do arquiteto-python e do seguranca-lgpd)
Só descrição e comportamento já previsto no contrato. Nenhum esquema muda, `info.version` fica em `1.18.0` até o merge e o Esquema_Card continua `1.1`. Achados em `docs/aceite/integracao-final.md`.
| Mudança | Onde | Requisitos |
|---|---|---|
| `GET /v1/log` mostra inteiros os identificadores da Plataforma quando chave e formato batem (`observabilidade/identificadores.py`): `seller_id` (32 hexadecimais), `usuario_id` do seller (`seller:` mais o `seller_id`), `card_id` (formato de cada agente) e `id_acao` (UUID em minúsculas). Outro valor sob a mesma chave continua com a omissão de segredo e o mascaramento de PII. Antes, o `seller_id` saía `[omitido]` e trechos do `card_id` saíam `<mascarado>` | `openapi.yaml` (descrição de `GET /v1/log`) | 22.8, 22.14, 32.5 |
| `config.versao_mudou` passa a ser publicado no SSE a cada versão nova que entra em vigor (edição no Console_Admin ou rollback), com os campos de `EventoConfigVersaoMudou`, só para o Administrador. Conteúdo igual ao ativo não gera versão nem evento. O evento já estava no contrato | nenhum arquivo (comportamento) | 46.3, 30.3, 30.5 |
| `caso.novo` do Reviews passa a sair pelo canal SSE da app, inclusive o do caso reativo aberto por `avaliacao_registrada`. O evento já estava no contrato | nenhum arquivo (comportamento) | 46.3, 15.1, 15.5 |

### API_Painel 1.18.0 (tarefa 21.4, checkpoint PDCA: dev-backend, para revisão do arquiteto-python e do product-owner)
Um afrouxamento e um estreitamento que valem como menor (nenhum cliente consome as rotas ainda; o simulador do Console_Admin não envia lista de números) e descrições. O Esquema_Card continua `1.1`. Premissas em `docs/decisoes/pdca-checkpoint.md`.
| Mudança | Onde | Requisitos |
|---|---|---|
| Plan, Do, Check e Act com `maxLength: 2000` em `PdcaRegistro.decisoes` e `CheckpointPdca.decisoes`. Estreitamento pela mesma exceção. Acima do limite, 400 `REQUISICAO_INVALIDA` sem eco do texto | `openapi.yaml`, `PdcaRegistro`, `CheckpointPdca` | 22.4 |
| `ValorParametroCalibravel` aceita lista de números além de lista de textos. O catálogo tem `amigao.parametros_amigao.faixas_cubagem` (`[4000, 12837]`), que o esquema anterior recusava | `openapi.yaml`, `ValorParametroCalibravel` | 22.12, 48.2 |
| Descrições: abertura idempotente na leitura (primeiro dia útil do mês seguinte, corte no último dia do mês), ordem da lista, chaves do `retrato_metricas`, a rota não muda configuração (o Administrador aplica o `alterado` por `PUT /v1/admin/agentes/{id}/config`), conferência no fechamento, `versoes_aprovadas`, motivos do 422 e 404 | `openapi.yaml`, `listar_pdca`, `registrar_pdca`, `CheckpointPdca` | 22.4, 22.5, 22.12, 7.8, 20.8, 23.2, 25.7 |
### API_Painel 1.17.0 (tarefa 23.2, teste de conexão de perfis: engenheiro-ia, para revisão do dev-backend, do arquiteto-python e do seguranca-lgpd)
Só descrição. Nenhum esquema muda, e o Esquema_Card continua `1.1`. Premissas em `docs/decisoes/teste-de-conexao.md`.
| Mudança | Onde | Requisitos |
|---|---|---|
| `ResultadoTeste.motivo` lista a lista fechada de motivos: `segredo_ausente`, `provedor_nao_suportado`, `configuracao_invalida`, `endpoint_recusado`, `sem_conexao`, `timeout`, `nao_autorizado`, `limite_taxa`, `erro_provedor`, `resposta_invalida`, `teste_indisponivel` e `falha_desconhecida`. O campo continua `string` ou nulo, sem `enum`, para não apertar a validação dentro de `/v1` | `openapi.yaml` (`ResultadoTeste`) | 34.5, 34.8 |
| `ResultadoTeste.latencia_ms` é nula quando nenhuma conexão foi aberta | `openapi.yaml` (`ResultadoTeste`) | 34.5 |

### API_Painel 1.16.0 (tarefa 21.5, consulta ao log e Análise humana: dev-backend, para revisão do arquiteto-python e do seguranca-lgpd)
Um afrouxamento e um estreitamento que valem como menor (nenhum cliente consome a rota ainda) e descrições. O Esquema_Card continua `1.1`. Premissas em `docs/decisoes/consulta-ao-log.md`.
| Mudança | Onde | Requisitos |
|---|---|---|
| `GET /v1/log`: `seller_id` do Administrador fica opcional (sem ele, todas as entradas). Afrouxa a validação; vale como menor porque nenhum cliente consome a rota ainda (o Painel é a tarefa 22.3) | `openapi.yaml`, `consultar_log` (parâmetro próprio no lugar de `SellerIdOpcional`) | 22.14, 22.15 |
| `GET /v1/log`: `tipo_evento`, `correlacao` e `seller_id` com `maxLength: 128`. Estreitamento, pela mesma exceção | `openapi.yaml`, `consultar_log` | 22.14 |
| Descrições: quem vê o quê (seller só as próprias requisições, sem Grupo_Controle), `periodo` pelo mês UTC do `ts`, `prompt` e `resposta` fora da resposta, `cliente_pseudo` mascarado para o seller; ordem da fila, `responsavel` da identidade, 404 e `ja_decidido` na decisão | `openapi.yaml`, `consultar_log`, `listar_analise_humana`, `decidir_analise_humana`, `EntradaLog` | 22.8, 22.15, 20.7, 32.5, 38.9 |
### API_Painel 1.15.0 (tarefa 21.3, indicadores e tela Início: engenheiro-dados, para revisão do arquiteto-python e do product-owner)
Só acréscimos compatíveis e descrições. O Esquema_Card continua `1.1`. Premissas em `docs/decisoes/indicadores.md`.
| Mudança | Onde | Requisitos |
|---|---|---|
| `Indicador.motivo` aceita `amostra_baixa`, além de `sem_base` (valor novo de enumeração em resposta). Indicador contado por cliente, pedido ou caso abaixo de `limites.amostra_minima` | `openapi.yaml`, `components/schemas/Indicador` | 25.1, 25.2, 25.18, 22.11 |
| `GET /v1/indicadores` documenta o mês padrão, o corte do período e as respostas sem medição (`itens` vazio). Só descrição | `openapi.yaml`, `consultar_indicadores` | 25.7 |
| `GET /v1/inicio` documenta a ordem de níveis das prioridades (48.8, D-I1), as fontes, o portão do Olist Plus, a prévia sem rascunho do caso escalado e o 404. Só descrição | `openapi.yaml`, `obter_inicio` | 48.8, 37.2, 41.8 |
### API_Painel 1.14.0 (tarefa 21.2, métricas e Orcamento_LLM: engenheiro-dados, para revisão do arquiteto-python e do engenheiro-ia)
Só acréscimos compatíveis. O Esquema_Card continua `1.1`. Premissas em `docs/decisoes/metricas-llm.md`.
| Mudança | Onde | Requisitos |
|---|---|---|
| `Taxa.motivo` aceita `sem_fonte` e `amostra_baixa`, além de `sem_base` (valor novo de enumeração em resposta). Vêm de `v_metricas_agente`: clique sem fonte e grupo da Reativação abaixo da amostra mínima | `openapi.yaml`, `components/schemas/Taxa` | 22.7, 22.11 |
| `GET /v1/admin/orcamento-llm` aceita `agente` (opcional, `AgenteFiltro`) e responde 400 (parâmetro fora do domínio) e 404 `RECURSO_NAO_ENCONTRADO` (agente sem Orcamento_LLM) | `openapi.yaml`, `consultar_orcamento_llm` | 34.2, 34.4, 34.8 |
| `OrcamentoLlm.agente` (opcional): o agente descrito. Sem o parâmetro, a resposta é a do agente em alerta com maior consumo relativo | `openapi.yaml`, `components/schemas/OrcamentoLlm` | 34.4, 34.9 |
| `GET /v1/metricas` documenta o mês padrão (o da Data_Referencia) e a resposta sem Data_Referencia (`periodo` nulo, `agentes` vazio). Só descrição | `openapi.yaml`, `consultar_metricas` | 34.7, 34.8 |
### Configuração: segredo de Perfil_LLM (tarefa 23.1, engenheiro-ia, para revisão do arquiteto-python e do seguranca-lgpd)

Só restrição. Não muda a versão da API_Painel: o `segredo_ref` de `PerfilLlmEntrada` não tem padrão no `openapi.yaml`, e a recusa sai no 422 `CONFIG_INVALIDA` que já existe. O Esquema_Card continua `1.1`. Premissas em `docs/decisoes/adaptadores-reais.md` (AR-P16 e AR-P17).

| Mudança | Onde | Requisitos |
|---|---|---|
| `$defs/nome_segredo_llm`: `nome_segredo` restrito ao prefixo `OLIST_LLM_` ou aos nomes padrão dos provedores (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `AZURE_OPENAI_API_KEY`, `AWS_BEARER_TOKEN_BEDROCK`). O `segredo_ref` do Perfil_LLM passa a usá-lo. Segredo da Plataforma (`PSEUDONIMO_CHAVE`, `REATIVACAO_SALT`) é recusado com `formato_invalido`, e o `segredo_ref` em minúsculas também passa a sair com `formato_invalido` (antes `tipo_invalido`). O `segredo_experimento_ref` da Reativação continua em `nome_segredo` | `configuracao/comum.json`, `configuracao/perfil_llm.json`, `_exemplos_invalidos/perfil_llm__segredo_ref_da_plataforma.json` | 32.1, 32.2, Property 3, Property 44 |

### API_Painel 1.13.0 (tarefa 22.1, API administrativa: dev-backend, para revisão do arquiteto-python e do seguranca-lgpd)
Só acréscimos e descrições. O Esquema_Card continua `1.1`. Premissas em `docs/decisoes/api-administrativa.md`.
| Mudança | Onde | Requisitos |
|---|---|---|
| Campo opcional `modo_simulado` (booleano, padrão verdadeiro, só na Global) | `openapi.yaml` (`ConfiguracaoAgente`), `configuracao/configuracao_global.json` | 36.4, 44.5 |
| `POST /v1/admin/perfis-llm` passa a referenciar `Erro422Perfil`, que acrescenta `PERFIL_INDISPONIVEL` ao 422 (cadastro com `ativo = true` e segredo ausente) | `openapi.yaml` | 32.6, 44.3 |
| Descrições: id de subagente dá 404 em config, versões e rollback; rollback e cadastro idempotentes; ativação com teste na hora (`teste_conexao_falhou`); `id_divergente`; desligar o Modo_Simulado exige perfil real ativo (`sem_perfil_real_ativo`) | `openapi.yaml` | 30.9, 34.6, 36.4, 44.12 |
### API_Painel 1.12.0 (tarefa 20.7, chat da Reativação: engenheiro-ia, para revisão do arquiteto-python e do seguranca-lgpd)
Só descrição. Nenhum esquema muda e o Esquema_Card continua `1.1`. Premissas em `docs/decisoes/reativacao-chat.md`.
| Mudança | Onde | Requisitos |
|---|---|---|
| `POST /v1/agentes/{agente}/chat` documenta a Reativação: lê o resumo e o topo da fila pela mesma leitura das rotas da Reativação, nunca prepara mensagem, cita o cliente só pela posição e o Grupo_Controle só pela quantidade, e cita o Card `reativacao_mensagem` que já existe | `openapi.yaml` | 39.1 a 39.9, 43.11, 22.11, R-16, F-D2 |
### API_Painel 1.11.0 (tarefa 20.4, API da Reativação: dev-backend, para revisão do arquiteto-python e do dev-frontend)
Só acréscimos opcionais. O Esquema_Card continua `1.1`. Premissas em `docs/decisoes/reativacao-api.md`.
| Mudança | Onde | Requisitos |
|---|---|---|
| `assinante` (booleano, opcional) em `FilaReativacao` e `ResumoReativacao`: falso para quem não assina o Olist Plus, com lista vazia e quantidades zero | `openapi.yaml` | F-D2, R-12 |
| `motivo_agendamento` (opcional) em `ItemFilaReativacao`: `janela_fechada`, `ja_enviado_no_mes` ou nulo, só em elegível | `openapi.yaml` | 18.12, 19.4, 43.9 |
| `por_motivo_exclusao`, `por_agendamento` e `por_estado_mensagem` (opcionais, só contagens) em `ResumoReativacao` | `openapi.yaml` | 22.6, 43.1, 43.2 |
| 409 `AGENTE_DESABILITADO` em `GET /v1/reativacao/resumo` e `GET /v1/reativacao/mensagens/{cliente_pseudo}`, como já havia na fila | `openapi.yaml` | 29.7 |
| Descrições: ordem D-A3 com `cliente_pseudo` como último desempate, controle fora das duas listas e o mesmo 404 para todo cliente sem mensagem | `openapi.yaml` | 43.11, 48.5, R-16, 19.16 |
### API_Painel 1.10.0 (tarefa 20.3, ações da Reativação: dev-backend, para revisão do arquiteto-python e do seguranca-lgpd)
Só acréscimos opcionais. O Esquema_Card continua `1.1` e `POST /v1/acoes` não muda. A tabela nova `reativacao_mensagem` (migração 008) guarda `cliente_pseudo`, então entra na retenção e na eliminação do Titular como as demais. Premissas em `docs/decisoes/reativacao-acoes.md`.
| Mudança | Onde | Requisitos |
|---|---|---|
| `retencao_dias.reativacao_mensagem` (dias ou nulo, `<definir>`), contado da `data_referencia` do Card. Em `piloto` e `expansao` o processo não sobe com o prazo nulo, como nas outras tabelas | `configuracao/comum.json`, `configuracao/configuracao_global.json` (exemplo), `openapi.yaml` (`ConfiguracaoAgente.retencao_dias`) | 47.3, 47.11 |
| `EliminacaoTitular.anonimizados.reativacao_mensagem` (contagem, opcional como as outras): a eliminação troca o pseudônimo e anula `texto_aprovado` | `openapi.yaml` | 47.4, 47.5 |
### Contrato do S6 da Reativação (tarefa 20.2, Validador_Mensagem: engenheiro-ia, para revisão do arquiteto-python e do seguranca-lgpd)
Só acréscimos. A API_Painel continua `1.9.0` e o Esquema_Card continua `1.1`: `ValidacaoAcao.checks` e `detalhes[].motivo` já aceitam qualquer código, e o `openapi.yaml` não muda. Premissas em `docs/decisoes/reativacao-s6-validador.md`.
| Mudança | Onde | Requisitos |
|---|---|---|
| `motivo` ganha `variavel_ausente` (`<falta_X>` ou `{X}` sem preencher), `cupom_divergente`, `promessa_proibida`, `termo_proibido`, `formato_proibido` e `mensagem_vazia`, depois dos quatro do Req 19.9. `motivo` é o primeiro check reprovado nessa ordem | `subagentes/reativacao_s6_validador_mensagem.json`, `esquema_card/corpo_reativacao_mensagem.json` (`validacao.motivo`) | 19.7, 19.8, 19.9, 19.12 |
| `checks` (opcional): todos os checks reprovados, na ordem do enum, sem repetição. Vazio com `valida = true` e ao menos um com `valida = false`. Exemplos inválidos: `__checks_em_mensagem_valida`, `__reprovada_sem_checks`, `__check_repetido` e `__motivo_desconhecido` | `subagentes/reativacao_s6_validador_mensagem.json` | 19.9, 43.10 |
| Correção: o exemplo válido "Olá! Que tal conhecer nossas utilidades domésticas?" tem 51 caracteres, e não 52 | `subagentes/reativacao_s6_validador_mensagem.json` | 19.8 |
| Descrição: em `VALIDACAO_TEXTO` da Reativação, `detalhes[].motivo` é um check do S6 | `erro.json` | 43.10, R-13 |
### API_Painel 1.9.0 (tarefa 18.13, conteúdo do relatório semanal: dev-backend, para revisão do arquiteto-python e do product-owner)
Acréscimos opcionais e um estreitamento em `RelatorioSemanal.conteudo`. O Esquema_Card continua `1.1`. O estreitamento (`additionalProperties: false`) vale como menor pela mesma exceção das versões 1.5.0 e 1.6.0: os produtores são o servidor e o `api-simulada.js` do Prototipo; o segundo envia hoje só `oportunidades`, chave declarada. A tarefa 18.14 fará o simulador enviar os campos novos. O servidor monta a visão do `conteudo` só com as chaves declaradas.
| Mudança | Onde | Requisitos |
|---|---|---|
| `resumo`: lista de até 3 frases pt-BR, por REGRA a partir do ranking (sem LLM), com os guardrails do S4 aplicados como verificação. Linha antiga com `resumo` em texto ganha a lista calculada na leitura | `openapi.yaml` | 17.12, 17.7 |
| `janela {inicio, fim}`, `data_referencia`, `atingiram_piso` (contagem, nulo quando o S3 não rodou, como em `Oportunidades`), `motivo_lista_vazia` (mesmos três valores de `Oportunidades`) e `aviso_lista` (texto do S4 ou nulo) | `openapi.yaml` | 17.4, 17.5, 42.4, 42.5 |
| `origem {data_referencia, n_amostra}`: `n_amostra` é a base somada das oportunidades mostradas, não a base de `atingiram_piso`. A de cada oportunidade está na `origem` do Card | `openapi.yaml` | 17.3, 42.8 |
| `explicacoes` (S4) não sai na resposta: fica gravada no `conteudo` para montar o texto dos Cards, que já trazem título, dado-chave, frases, bullets e próximo passo. A 1.8.0 a enviava sem declarar, e nenhum cliente a lê | `openapi.yaml` | 17.2, 17.3 |
| `conteudo` passa a `additionalProperties: false` | `openapi.yaml` | 46.9 |
### API_Painel 1.8.0 (tarefa 18.8, API do Mercado: dev-backend, para revisão do arquiteto-python)
Um afrouxamento e três acréscimos. O Esquema_Card continua `1.1`. O afrouxamento (`data_referencia` nula) não é só acréscimo: vale como menor pela mesma exceção das versões 1.1.0, 1.2.0 e 1.5.0, porque nenhum cliente consome `Oportunidades` ainda (o Painel é a tarefa 18.9).
| Mudança | Onde | Requisitos |
|---|---|---|
| Afrouxamento: `Oportunidades.data_referencia` aceita nulo quando `motivo_lista_vazia = sem_data_referencia` (assinante sem Data_Referencia configurada) ou quando o seller não assina e não há Data_Referencia | `openapi.yaml` | 42.5, 42.8 |
| `Oportunidades.ocultas_por_ignorar` (contagem): quantas oportunidades da Data_Referencia o seller ignorou e estão ocultas. Sempre presente para o assinante (0 sem ignoradas), nulo para o não assinante. `itens` vazio, `motivo_lista_vazia` nulo e `ocultas_por_ignorar > 0` querem dizer "todas ignoradas" | `openapi.yaml` | 17.10, 42.5 |
| `Oportunidades.aviso_lista` (texto ou nulo): o aviso de lista curta do S4, calculado sobre a lista do ranking antes de ocultar as ignoradas. Nulo com 5 oportunidades, sem nenhuma e para o não assinante | `openapi.yaml` | 17.4, 42.4 |
| `RelatorioSemanal.conteudo.perfil_insuficiente` (booleano, opcional) repete a flag guardada com o ranking | `openapi.yaml` | 17.5, 16.19 |
| Descrição: o 404 de `GET /v1/mercado/relatorio-semanal` vale também para o não assinante e para a assinatura vencida | `openapi.yaml` | 42.11, 42.12 |
### API_Painel 1.7.0 e contrato do S2 do Mercado (tarefa 18.17, D-M4: arquiteto-python)
Só acréscimos opcionais. O Esquema_Card continua `1.1` e o corpo `mercado_oportunidade` não muda.
| Mudança | Onde | Requisitos |
|---|---|---|
| S2: `n_pedidos`, `n_pedidos_janela`, `dados_insuficientes` e `motivo` (`perfil_insuficiente` ou nulo), opcionais até a 18.18. `ticket_medio`, `ticket_p75`, `sazonalidade` e `amplitude_relativa` aceitam nulo, e só com `dados_insuficientes` verdadeiro. Regra de coerência por `if/then/else` | `subagentes/mercado_s2_perfil_assinante.json` | 16.2, 16.19, 26.4 |
| S3: `perfil_insuficiente` (booleano, opcional; perfil incompleto, sem desligar a exclusão "já vende"). `motivo_vazio` mantém os três valores | `subagentes/mercado_s3_concorrencia_ranking.json` | 16.19, 42.5 |
| `Oportunidades.perfil_insuficiente` (booleano, opcional; perfil incompleto). `motivo_lista_vazia` mantém os três valores | `openapi.yaml` | 16.19, 42.5 |
| Doze exemplos inválidos novos e três válidos | `_exemplos_invalidos/`, `examples` | 16.19 |
Os campos novos do S2 viram obrigatórios na 18.18, quando o S2 passa a emiti-los. A rejeição `limiar_invalido` de 16.18 está em `configuracao/README.md`.
### API_Painel 1.6.2 e `ciclo_de_vida.json` (correção do #331, item 5 do #324: arquiteto-python)
O Esquema_Card continua `1.1`: a regra de `acoes_permitidas` do Card `review_caso` fica mais estrita, sem mudar a forma de nenhum campo. Em `aberto` e `em_tratamento`, com `contato.bloqueio` não nulo, `gerar_rascunho` sai com qualquer bloqueio (como `aprovar`), e `registrar_pedido_opt_out` sai só com `bloqueio == "opt_out"`. Com `sem_opt_in` o pedido continua. `editar`, `rejeitar` e `escalar` não mudam. O OpenAPI sobe para 1.6.2 só na descrição: `GET /v1/reviews/casos` diz que a página pode ter menos itens que `limite` (Card inválido é descartado) e que o Administrador precisa de `seller_id`. Exemplos: o inválido `card__gerar_rascunho_com_contato_bloqueado.json` e o válido `card-review-0004` (`sem_opt_in` com o pedido de opt-out presente). O `card__opt_out_com_contato_bloqueado.json` continua válido como inválido, agora só para `bloqueio: "opt_out"`.
### API_Painel 1.6.1 (correção de documentação do #324: arquiteto-python)

Só a descrição de `Erro422Acao` e o `info.version`. `ACAO_NAO_PERMITIDA` passa a citar o motivo `contato_bloqueado`, que `aprovar`, `editar` e `gerar_rascunho` do Card `review_caso` recebem quando a política de contato do cliente bloqueia a ação. Nenhum campo, rota ou enum muda.

### API_Painel 1.6.0 (correção de contrato da revisão do #300 e do #301: arquiteto-python)
Um acréscimo (`tom_agressivo`) e um estreitamento (formatos dos sinais). O Esquema_Card continua `1.1`.
| Mudança | Onde |
|---|---|
| Check `tom_agressivo` no S7 e em `rascunho.checks` do Card `review_caso` (Req 14.9). Dispara só com termo da lista `termos.agressivo`. Caixa alta e exclamação continuam `termo_proibido`. `VALIDACAO_TEXTO` passa a ter cinco motivos de check | `subagentes/reviews_alertas_s7_validador_review.json`, `esquema_card/corpo_review_caso.json` (quarto exemplo válido), `erro.json` |
| `risco_logistico_alto.seller_id` e `categoria_canonica` usam `$defs/seller_id` e `$defs/categoria_canonica` (M4). O exemplo `seller_001` virou um seller_id de 32 hexadecimais | `sinais/risco_logistico_alto.json`, `sinais/sinal.json` |
| Novo `$defs/correlacao`, `^[A-Za-z0-9._:-]{1,64}$`, nos quatro sinais e no envelope (M5). Fica mais largo que `c-<12 hex>` porque o Orquestrador gera 12 hexadecimais, a API_Painel gera 16 e o chamador pode injetar a correlação | `comum.json`, `sinais/*.json`, `envelope.json` |
| Todos os padrões de identificador terminam em `(?!\n)$` (B4): o `$` do `jsonschema` do Python aceita `\n` final, o do ECMA-262 não. O lookahead rejeita nos dois. Atinge `cliente_pseudo` (também a cópia do Esquema_Card), `caso_id`, `seller_id`, `categoria_canonica`, `id_formulario` e `correlacao`, com os espelhos inline de `SinalPadraoRecorrente` | `comum.json`, `esquema_card/comum.json`, `openapi.yaml` |
| Quatorze exemplos inválidos novos (`\n` final, `seller_001`, correlação com espaço ou acima de 64) | `_exemplos_invalidos/` |

**Premissa para o usuário (compatibilidade).** O estreitamento tem a mesma premissa da 1.5.0: em rigor exigiria `/v2` (Req 46.9), mas os produtores são internos e nenhum emite valor fora dos formatos. O `tom_agressivo` do S7 é aditivo. **Pendente (engenheiro-ia):** o S7 em `src/` ainda não emite o check. **Pendente (dev-frontend):** `Prototipo/api-simulada.js` (linha 87) dispara `tom_agressivo` com caixa alta (duas palavras de 4+ letras) ou `!!`, o oposto da semântica fixada aqui. **Fora do contrato:** o padrão de `src/olist/dados/pseudonimo.py` e de `src/olist/agentes/comum/pseudonimo.py` segue com `$` simples; vale `fullmatch` ou o mesmo lookahead.

### API_Painel 1.5.0 (correção de contrato da revisão do #296: arquiteto-python)
Fecha a lacuna de PII em `padrao_recorrente` (R-09). O Esquema_Card continua `1.1`.
| Mudança | Onde |
|---|---|
| Quatro `$defs` novos em `comum.json`: `caso_id`, `seller_id`, `categoria_canonica` e `id_formulario`, com os formatos que `olist.agentes.reviews.padroes` já valida na emissão | `comum.json` |
| `padrao_recorrente.valor` segue a `dimensao` (seller, uf, categoria) e `evidencias[]` aceita só `caso_id` ou `id_formulario` | `sinais/padrao_recorrente.json`, `openapi.yaml` (`SinalPadraoRecorrente`) |
| `log_de_jornada` e `atendimento_recentemente_aberto` usam os mesmos `$defs` em `seller_id`, `categoria_canonica` e `caso_id` | `sinais/log_de_jornada.json`, `sinais/atendimento_recentemente_aberto.json` |

**Premissa para o usuário (compatibilidade).** A mudança só estreita valores e, em rigor, exigiria `/v2` (Req 46.9). Entra como versão menor pela mesma exceção das versões 1.1.0 e 1.2.0: os produtores do sinal são internos (Reviews_Alertas e Amigão) e nenhum emite valor fora desses formatos. Se algum consumidor externo emitir `padrao_recorrente`, a decisão volta ao usuário. Fora desta correção: `risco_logistico_alto.seller_id` e `caso_id` do Esquema_Card seguem sem formato.

### API_Painel 1.4.0 (tarefa 15.5, F-D3: arquiteto-python)
Só campos opcionais novos (Req 46.9). O Esquema_Card continua `1.1`.

| Mudança | Onde |
|---|---|
| `casos_minimos` (inteiro, mínimo 1) e `proporcao_minima` (número de 0 a 1) opcionais no payload de `padrao_recorrente`. `limiar` fica como alias de compatibilidade, igual a `casos_minimos` quando presente. Novos consumidores leem `casos_minimos`; a remoção de `limiar` só entra em `/v2` | `sinais/padrao_recorrente.json`, `openapi.yaml` |

### Correção 1.3.1 (pendências de contrato da Sprint 3: arquiteto-python)
Só documentação do que o código já faz. O Esquema_Card continua `1.1`.

| Mudança | Onde |
|---|---|
| `maxLength: 1000` em `ChatRequisicao.mensagem` e motivos `mensagem_vazia` e `mensagem_longa_demais` no 400 de `POST /v1/agentes/{agente}/chat` | `openapi.yaml` |
| `ia_desabilitada` aceito como motivo de `degradado` (IA desligada por `ia_habilitada = false`, Req 47.7) | `resultado_etapa.json` |

### API_Painel 1.3.0 (tarefa 13.7, gate 6.6 A-02: arquiteto-python; dev-backend na 13.8, dev-frontend na fe 4.12)
Só mudanças compatíveis. O Esquema_Card continua `1.1`, e `tipo_acao`, `acoes_permitidas` e `ciclo_de_vida.json` não mudam.
| Mudança | Requisitos |
|---|---|
| Rota nova `POST /v1/acoes/{id_acao_revertida}/reversao`. Corpo `{id_acao, versao_card, ator}`, resposta `{aceita, id_acao, id_acao_revertida, card}`. Reversíveis: `aplicar_preco_sugerido`, `ajustar_preco`, `ignorar_recomendacao` (Amigão) e `ignorar` (Mercado). A reversão não é reversível | 46.15, FE 12.6, FE 12.10, 2.5 |
| Campo opcional `AcaoResposta.reversao = {reversivel_ate}`, preenchido só nas ações reversíveis. É o que o Painel usa para mostrar "desfazer" na notificação | 46.15, FE 12.6 |
| Motivos novos de `ACAO_NAO_PERMITIDA` em `detalhes[].motivo`: `acao_nao_reversivel`, `acao_ja_revertida`, `janela_vencida`, `card_mudou_depois`. Valor novo em campo que já é texto livre, sem mudar o enum de `codigo` | 46.15, 46.8 |
| Entrada nova `reversao_registrada` no Log_Estruturado, gravada antes do Card | 2.9, 46.15 |
Por que rota e não `tipo` nem item de `acoes_permitidas`: a reversibilidade depende da ação desfeita e da janela, e não do estado do Card. Colocar `desfazer` em `acoes_permitidas` quebraria a regra "a lista deriva só do estado" (Property F2 e F8) e daria ação a Cards terminais. A decisão e as alternativas estão no `design.md`, seção "Reversão de ações".
Premissas da 13.7 para o product-owner: (1) a janela de 15 minutos é provisória (`<definir>`); (2) com o relógio fixo na Data_Referencia da demonstração a janela nunca vence, só os testes com relógio injetado a exercitam; (3) o Mercado só ganha a reversão na 18.15, mas o contrato já a prevê; (4) o Painel só oferece "desfazer" na notificação, então depois de recarregar a tela a oferta some, embora a rota continue válida até `reversivel_ate`.
### API_Painel 1.2.0 (Sprint 2: dev-backend, seguranca-lgpd, arquiteto-python)
| Mudança | Requisitos |
|---|---|
| `EliminacaoTitular.anonimizados`: as cinco tabelas ficam opcionais. A resposta cita só as que existem na instalação (`grupo_reativacao` e `feedback` ainda não têm DDL) e `total` soma só o que cita **(quebra)** | 47.4, 47.5 |
| `ParametroCalibravelRevisao.nome` passa de enum a padrão por prefixo, para cobrir todo o catálogo de `docs/governanca/parametros-calibraveis.md`. Nomes antigos que não seguem o padrão deixam de valer na requisição **(quebra)** | 22.12, 48.2 |
| `valor_efetivo` e `novo_valor` aceitam booleano, nulo, lista e texto, além de número | 22.12, 48.2 |

Versão menor e não maior, apesar das duas quebras, pela mesma regra da 1.1.0: nenhum cliente usa esses campos (o Painel não os consome). Do 1.0 em diante, uma quebra assim pede versão maior.

### API_Painel 1.1.0 (dev-frontend, dev-backend, seguranca-lgpd)

| Mudança | Requisitos |
|---|---|
| `GET /v1/metricas` e `GET /v1/indicadores` só para administrador (Decisão B). Seller recebe 403 e, sem identidade, 401 | 22.3, 22.6, 22.10, 25, 34.7, 34.10 |
| Paginação em `/v1/cards`, `/v1/reviews/casos`, `/v1/log` e `/v1/reativacao/fila`: `limite` (20, máximo 100), `cursor`, `total` e `proximo_cursor`. A ordem de cada lista está na descrição da rota | 41.14, 43.11, 48.4, 48.5 |
| `oportunidade_id` sai do `payload` de `seguir`, `ignorar` e `registrar_interesse` **(quebra)**. O servidor lê do Card pelo `card_id` | 42.2, 17.6 |
| `registrar_pedido_opt_out` em `POST /v1/acoes`, com exemplo | 21.4, 21.8 |
| `id_acao` reutilizado com conteúdo diferente: 422 `ACAO_NAO_PERMITIDA` com `detalhes[].motivo = id_acao_reutilizado`. A chave de idempotência é `(usuario_id, id_acao)`, e só respostas 200 ficam guardadas | Property F3, 2.9 |
| `GET /v1/categorias`: `{itens: [{valor, rotulo}]}`, sem paginação, em ordem alfabética do `rotulo` | 40.1, 27.10 |
| `ItemFilaReativacao` ganha `card_id`, `estado`, `abertura_janela` e `motivo_exclusao` em enum. Todos obrigatórios, com nulo quando não se aplicam | 43.1, 43.2, 43.9 |
| `Oportunidades.motivo_lista_vazia` com os três motivos | 42.5, 42.8 |
| Erro 429 `LIMITE_EXCEDIDO` em toda rota autenticada, com `Retry-After` | 47.6, 46.8 |
| `POST /v1/admin/titulares/{cliente_pseudo}/eliminacao` (só administrador). Resposta com as contagens por tabela, sem repetir o pseudônimo | 47.4, 47.5, 47.11 |
| Perfil_LLM com `regiao_processamento` e `transferencia_internacional` (derivado pelo servidor). Motivo `ripd_ausente` na ativação de perfil não local em ambiente `piloto` | 47.8, 47.10 |
| `ConfiguracaoAgente` aceita `ia_habilitada`, `retencao_dias` e `rate_limit` quando `id = global` | 47.3, 47.6, 47.7 |
| SSE: `retry: 3000` na abertura, `: keepalive` periódico, reconexão e reconciliação por `versao_card` pelo Painel | 46.3, FE 25.7 |

## Premissas desta tarefa (levar ao usuário ou ao dono)

1. **A18.** A coluna "decisão" de A18 em `docs/decisoes/sprint-0-pendencias-contrato.md` diz "restringir a 2 tipos", mas o título do item, a tarefa 2.5 e o pedido dizem "os 4 tipos". Mantive os 4 tipos, que é o que o Req 20.1 e o design de sinais preveem. O product-owner confirma.
2. **`retencao_dias` e `rate_limit` com `null`.** Os valores são `<definir>`, e o contrato não inventa número. `null` quer dizer "a definir", e o Console mostra isso. O dev-backend e a seguranca-lgpd decidem o que a rotina faz enquanto o prazo é nulo (sem expurgo? bloqueia a subida?) e o que a API faz sem limite. O `config/global.yaml` traz `null`. Os números dos `examples` (365, 730, 120) só ilustram a forma.
3. **Região do Perfil_LLM.** `regiao_processamento` é texto livre no identificador do provedor (`sa-east-1`, `br`) ou `regiao-a-definir`. `transferencia_internacional` não é gravado: o servidor compara com uma tabela de regiões do Brasil e trata região fora da tabela como transferência internacional. A tabela é da seguranca-lgpd com o engenheiro-ia.
4. **`ripd_ausente`.** É regra do Serviço de Configuração (depende de `OLIST_AMBIENTE=piloto` e de `docs/governanca/lgpd.md`), por isso entra como motivo documentado e exemplo, não como campo de esquema.
5. **Opt-out e bloqueio de contato.** `registrar_pedido_opt_out` só deixa de aparecer com `contato.bloqueio == "opt_out"`, porque o pedido já está registrado. Com `sem_opt_in` a ação continua. Em `review_caso` sem rascunho, vale a mesma regra, e `gerar_rascunho` sai com qualquer bloqueio (#331).
6. **Eliminação de Titular.** Sem corpo na requisição. Repetir o pedido devolve 200 com contagens zero, e não 404, para não revelar se o pseudônimo existia.
7. **SSE.** Intervalo do `keepalive` de 15 s e `retry` de 3000 ms são provisórios, a calibrar pelo dev-backend.
8. **`iminente`.** Sem regra explícita no Req 10.3, o pedido iminente tem severidade provisória `baixa` (antes era `leve`), salvo categoria crítica.
9. **`decisoes[].regra`.** Código em snake_case, conjunto aberto. A Matriz_Decisao de cada agente (tarefa 3.10) lista os códigos.
10. **Versão do OpenAPI.** Subiu para 1.1.0. Dois itens removem valor ou campo (`opt_out`, `oportunidade_id` no payload) e só passam como menor porque nenhum cliente existe.

## Itens "agora" do documento de pendências que ficaram fora da 2.5

O pedido da tarefa lista os itens da 2.5. Estes itens do mesmo documento continuam sem aplicação e precisam de tarefa ou de decisão do PO:

- A1 (`cancelar_preco_sugerido` fora de `acoes_permitidas`), A2 (regra de `versao_card`), A14 (`trilha[].motivo` em enum), A16 (`null` em `faixa` e `frete`), A20 (enum de checks de `VALIDACAO_TEXTO`), A21 (`card_atual` obrigatório em `CONFLITO_VERSAO`), A25 (`EntradaLog` por papel).
- #193-P7 do lado do Card (`motivos` com `maxItems: 3` em `corpo_amigao.json`), `classificacao.origem` do Card (`regra`) diferente do S4 (`regra_proativa`).
- #196-P1 (`$ref` em `ConfiguracaoAgente`), P3 (`GET /v1/sellers` só em `simulado`), P6 (`{id}` e `?subagente=`), P7 (`ativo` do Perfil_LLM), P8 (`periodo` padrão).
- Texto do design: `oportunidade_id` no `payload` de `seguir` (linhas 387 e 676) e a tabela de ações do design ainda citam o campo que saiu. ADR-002 (`fetch` em vez de `EventSource`) e emenda do ADR-004.
