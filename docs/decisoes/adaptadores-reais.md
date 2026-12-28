# Adaptadores reais de Provedor_LLM: premissas provisórias

Tarefa principal 23.1 · Issue #137 · Requisitos 31.2 e 31.3, com 31.1, 31.6, 32.1, 32.4, 32.6, 33.2 e 33.3 · Properties 38, 39 e 44 · Dono: `engenheiro-ia` · Revisão: `seguranca-lgpd` (segredos, transporte e mapeamento de erros) e `arquiteto-python` (módulo novo na raiz de composição).

Os sete provedores reais têm adaptador em `src/olist/llm/adaptadores/`: `openai.py` (OpenAI, Azure OpenAI e `openai_compativel`), `anthropic.py`, `gemini.py`, `bedrock.py` e `ollama.py`. A base comum fica em `base.py`, e o transporte HTTP em `transporte.py`. A raiz de composição liga um adaptador por provedor em `src/olist/composicao/llm.py` (`montar_adaptadores_llm` e `montar_gateway_llm`), e `composicao/app.py` passa a usar `montar_gateway_llm()`. A configuração atual só tem o perfil `simulado-padrao`, então nenhuma chamada sai da máquina até um perfil real entrar em `config/perfis_llm.yaml` e o segredo existir no ambiente.

## Validação contra o provedor real fica para o piloto

Os testes usam só respostas gravadas, em `tests/fixtures/provedores_llm/<provedor>.json`. Elas foram escritas a partir da documentação oficial de cada provedor (lista em `fonte` de cada arquivo), sem chamada real. Nenhuma fixture traz cabeçalho de autenticação, chave ou token. O nome do cabeçalho fica em `tests/llm/apoio_provedores.py` (`AUTENTICACAO`), e o valor é fictício.

A conferência contra cada provedor real (formato aceito, nomes de campo, contagem de tokens, latência e erros reais) fica para o piloto. Ela depende dos modelos e das chaves (D7, D8) e do teste de conexão de perfis da tarefa 23.2. Até lá, um desvio entre a documentação e o provedor aparece como `erro` no Gateway, e a Cadeia_Fallback segue para o próximo perfil ou para o Texto_Padrao.

## Premissas

| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| AR-P1 | Biblioteca HTTP | `http.client` da biblioteca padrão, sem SDK e sem `httpx`. O `pyproject.toml` não tem cliente HTTP nas dependências de produção (o `requests` do `uv.lock` é transitivo do grupo `dev`). Nenhuma dependência nova | `httpx` ou os SDKs oficiais, com pedido ao `arquiteto-python` | 31.2 |
| AR-P2 | Streaming | Nenhum adaptador usa streaming. `AdaptadorLLM.chamar` devolve a resposta inteira, o Gateway valida a saída completa e o Chat_Agente valida frase a frase depois (F7). O Ollama recebe `"stream": false` explícito, porque o padrão dele é streaming | Streaming por provedor, com validação incremental no Gateway | 31.1, 35.2 |
| AR-P3 | Mapeamento de erros | 429 → `limite_taxa`; 408 e 504 → `timeout`; 401, 403, outros 4xx e 5xx (inclusive 529 da Anthropic) → `erro`; timeout de socket → `timeout`; conexão recusada, URL recusada e corpo acima do limite → `erro`; corpo que não é JSON, campo ausente, tipo errado e motivo de término desconhecido (por exemplo `tool_calls`) → `erro`. O Gateway só conhece esses três motivos, então 401 também passa pela retentativa | Motivo novo `nao_autorizado`, sem retentativa, o que muda `MotivoFalha` e o `ExecutorCadeia`. **Adotada na tarefa 23.2** (TC-P8 de `teste-de-conexao.md`): 401 e 403 viram `nao_autorizado` e vão ao próximo perfil sem retentativa | 33.2 |
| AR-P4 | Filtro de conteúdo do provedor | Vira `motivo_termino = "filtro"`, que o executor já descarta sem retentativa: `content_filter` e `refusal` (OpenAI, Azure e compatíveis), 400 com `error.code = "content_filter"` (Azure), `refusal` (Anthropic), `SAFETY`, `RECITATION`, `LANGUAGE`, `BLOCKLIST`, `PROHIBITED_CONTENT`, `SPII` e `promptFeedback.blockReason` (Gemini), `guardrail_intervened` e `content_filtered` (Bedrock). O Ollama não tem filtro | Tratar como `erro`, com retentativa | 35.2, 35.4 |
| AR-P5 | `Retry-After` | Ignorado. A espera entre tentativas é a do `ExecutorCadeia` (`espera_retentativa_ms`, zero por padrão), dentro do `timeout_total_ms` | Respeitar o cabeçalho, o que pode passar do orçamento de 3 s do Amigão | 33.3, 33.4 |
| AR-P6 | Timeout | O socket recebe `timeout_ms` da tentativa (já limitado pelo tempo restante do `timeout_total_ms`). Esse limite vale por operação de socket, não para a resposta inteira. O `ExecutorCadeia` já trata como `timeout` toda tentativa que passa do limite | Prazo total por tentativa com leitura em partes | 33.3 |
| AR-P7 | Endpoint | `endpoint` é a URL base com a versão da API, como no exemplo do contrato: `https://api.openai.com/v1`, `https://api.anthropic.com/v1`, `https://generativelanguage.googleapis.com/v1beta`, `http://localhost:11434` (Ollama) e a URL do servidor compatível com `/v1`. Sem `endpoint`, valem esses padrões. Azure: a URL do recurso, com ou sem `/openai/v1` (API v1, sem `api-version`). Bedrock: sem `endpoint`, a URL sai de `regiao_processamento`, que precisa ter a forma de região da AWS (`sa-east-1`); `regiao-a-definir` reprova sem chamada | Endpoint completo com o caminho da operação | 31.4 |
| AR-P8 | Autenticação | OpenAI e `openai_compativel` com segredo: `Authorization: Bearer`. Azure: `api-key`. Anthropic: `x-api-key` e `anthropic-version: 2023-06-01`. Gemini: `x-goog-api-key`, nunca `?key=` na URL. Bedrock: chave de API do Bedrock em `Authorization: Bearer`, sem SigV4 e sem SDK da AWS. Ollama: sem autenticação, ou Bearer quando o perfil tem `segredo_ref` (proxy local). Entra ID do Azure e credenciais IAM da AWS ficam de fora | SigV4 próprio ou `boto3`; Entra ID com `azure-identity` | 32.1 |
| AR-P9 | Limite de saída | OpenAI e Azure: `max_completion_tokens` (o `max_tokens` está descontinuado na OpenAI). `openai_compativel`: `max_tokens`, que é o campo que vLLM, LM Studio e llama.cpp aceitam. Anthropic: `max_tokens`. Gemini: `maxOutputTokens`. Bedrock: `inferenceConfig.maxTokens`. Ollama: `options.num_predict`. A temperatura vai sempre. Modelos de raciocínio que recusam `temperature` respondem 400 e viram `erro` até a calibração (D8) | Omitir a temperatura por modelo | 31.4, D8 |
| AR-P10 | Tokens ausentes | Quando o provedor não informa a contagem (por exemplo `prompt_eval_count` do Ollama com prompt em cache), vale a estimativa do Gateway: 1 token a cada 4 caracteres do prompt ou do texto. Contagem negativa, fracionária ou booleana é resposta malformada. O `thoughtsTokenCount` do Gemini entra nos tokens de saída | Registrar zero, o que subestimaria o Orcamento_LLM | 34.1, 34.2 |
| AR-P11 | JSON entre cercas de código | Com `esquema_saida`, uma cerca ```` ```json ... ``` ```` que envolve a resposta inteira é retirada antes da validação. Sem esquema, o texto fica igual. O modo JSON de cada provedor (`response_format`, `responseMimeType`, `format`) não é usado: o esquema e os guardrails do Gateway continuam sendo a validação | Ligar o modo JSON por provedor | 35.2 |
| AR-P12 | Texto com várias partes | Anthropic e Bedrock: junta os blocos de texto, sem separador, e ignora os outros tipos (`thinking`, `tool_use`). Gemini: ignora as partes com `thought: true`. Bedrock com `guardrail_intervened` mantém o texto de substituição do provedor, mas o `filtro` o descarta | Usar só o primeiro bloco | 31.6 |
| AR-P13 | Transporte seguro | Só `https`, e `http` apenas em loopback (na 23.2, só em loopback de Perfil_Local, com o destino conferido depois do DNS: TC-P9 a TC-P11 de `teste-de-conexao.md`). URL sem usuário, senha, query string nem fragmento. Redirecionamento não é seguido. Corpo da resposta limitado a 4 MiB. Uma conexão por pedido, sem pool | Pool de conexões para reduzir latência, se a medição do piloto pedir | 32.1, 32.4 |
| AR-P14 | Segredo em exceção | Toda exceção do adaptador e do transporte é levantada fora do bloco `except`, sem `__context__` e sem `__cause__`. A mensagem traz só o motivo (`Falha do provedor: erro.`). Isso cobre o `ValueError` do `http.client`, que põe o valor do cabeçalho inválido na mensagem, e o corpo de erro do provedor que ecoa a chave | Filtrar a mensagem por padrão de chave, que não pega chave opaca | 32.4, Property 44 |
| AR-P15 | Segredo ausente na hora da chamada | `montar_cadeia` já marca o perfil como `indisponivel` antes da chamada (Req 32.6). Se o segredo some entre a montagem e a chamada, o adaptador levanta `erro` sem abrir conexão. Provedor de nuvem sem `segredo_ref` também reprova sem conexão | Marcar o perfil como indisponível dentro do adaptador | 32.6 |
| AR-P16 | Modo_Simulado e perfil inativo no Gateway (B1 da revisão do PR #421) | O Gateway_LLM de produção recebe `modo_simulado` (Configuracao_Global vigente) e `perfil_ativo` (`ServicoConsoleAdmin.perfil_ativo`), lidos a cada chamada. Perfil inativo sai da cadeia. Com o modo ligado, a cadeia só tem perfis `simulado`: os da cadeia configurada ou, se não houver, os simulados ativos do catálogo. Cadeia vazia degrada com `cadeia_vazia`, sem chamada. Perfil fora da configuração vigente conta como inativo. A raiz passa o mesmo `modo_simulado` aos serviços, então o Card diz `modo_simulado` conforme a Global | Trocar o adaptador de todo perfil pelo simulado, o que registraria provedor e modelo reais numa resposta simulada | 36.1, 36.5, 36.7, 34.6, 47.10 |
| AR-P17 | Lista de nomes de segredo de LLM (B2 da revisão do PR #421) | `segredo_ref` de Perfil_LLM só com prefixo `OLIST_LLM_` ou com o nome padrão de um provedor (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `AZURE_OPENAI_API_KEY`, `AWS_BEARER_TOKEN_BEDROCK`). A regra está no contrato (`nome_segredo_llm`, recusa no Console_Admin com `formato_invalido`) e em três camadas do `cofre.py`: `CofreLLM` (envolve o cofre da Plataforma em todo adaptador e no Gateway), `segredo_do_perfil` e `situacao_do_perfil`. Nome fora da lista conta como segredo ausente, sem ler o valor | Lista de nomes proibidos (`PSEUDONIMO_CHAVE`, `REATIVACAO_SALT`), que não cobre um segredo novo da Plataforma | 32.1, 32.6, Property 3, Property 44 |

## Mutação

Mutações manuais nos adaptadores, no transporte e na raiz, rodadas contra `tests/llm/test_adaptadores_reais.py`, `tests/llm/test_transporte_http.py` e `tests/propriedades/test_adaptadores_reais.py`. Todas as 28 foram mortas.

| # | Arquivo | Mutação | Resultado | Teste que matou |
|---|---|---|---|---|
| M1 | `base.py` | 429 vira `erro` | Morta | `test_resposta_gravada_vira_resposta_normalizada_ou_erro_do_gateway` |
| M2 | `base.py` | 504 sai de `STATUS_TIMEOUT` | Morta | `test_resposta_gravada_...` (`gateway_timeout_504`) |
| M3 | `base.py` | não tira a cerca de código com esquema | Morta | `test_resposta_gravada_...` (`json_em_cerca`) |
| M4 | `base.py` | tokens de saída ausentes viram 0 | Morta | `test_resposta_gravada_...` (`sem_usage`) |
| M5 | `base.py` | exceção levantada dentro do `except` (com `__context__`) | Morta | `test_segredo_ausente_no_momento_da_chamada_nao_abre_conexao` |
| M6 | `base.py` | timeout de transporte vira `erro` | Morta | `test_falha_de_transporte_vira_motivo_do_gateway` |
| M7 | `base.py` | exceção genérica do transporte vira `timeout` | Morta | `test_falha_de_transporte_vira_motivo_do_gateway` |
| M8 | `openai.py` | ignora `message.refusal` | Morta | `test_resposta_gravada_...` (`recusa_do_modelo`) |
| M9 | `openai.py` | `content_filter` vira `stop` | Morta | `test_resposta_gravada_...` (`filtro_de_conteudo`) |
| M10 | `openai.py` | Azure 400 `content_filter` vira `erro` | Morta | `test_resposta_gravada_...` (`filtro_no_prompt_400`) |
| M11 | `openai.py` | `openai_compativel` manda `max_completion_tokens` | Morta | `test_pedido_segue_o_formato_documentado[openai_compativel]` |
| M12 | `openai.py` | `Authorization` sem `Bearer` | Morta | `test_pedido_segue_o_formato_documentado[openai]` |
| M13 | `anthropic.py` | junta blocos que não são `text` | Morta | `test_resposta_gravada_...` (`varios_blocos`) |
| M14 | `gemini.py` | inclui partes `thought` | Morta | `test_resposta_gravada_...` (`com_pensamento`) |
| M15 | `gemini.py` | não soma `thoughtsTokenCount` | Morta | `test_resposta_gravada_...` (`com_pensamento`) |
| M16 | `gemini.py` | chave na query string (`?key=`) | Morta | `test_pedido_segue_o_formato_documentado[gemini]` |
| M17 | `gemini.py` | modelo sem codificação no caminho | Morta | `test_gemini_codifica_o_modelo_no_caminho` |
| M18 | `bedrock.py` | região conferida por `match` (aceita `sa-east-1.evil.com`) | Morta | `test_bedrock_recusa_regiao_que_mudaria_o_host` |
| M19 | `bedrock.py` | `guardrail_intervened` vira `stop` | Morta | `test_resposta_gravada_...` (`guardrail`) |
| M20 | `ollama.py` | aceita `done: false` | Morta | `test_resposta_gravada_...` (`incompleta`) |
| M21 | `ollama.py` | `done_reason` ausente deixa de ser `stop` | Morta | `test_resposta_gravada_...` (`sem_done_reason`) |
| M22 | `transporte.py` | aceita `http` fora do loopback | Morta | `test_url_recusada[http://api.openai.com/...]` |
| M23 | `transporte.py` | encadeia a exceção original (`from e`) | Morta | `test_conexao_recusada_vira_conexao` |
| M24 | `transporte.py` | sem limite de corpo | Morta | `test_corpo_acima_do_limite` |
| M25 | `transporte.py` | aceita usuário na URL | Morta (depois do caso `https://usuario@...`) | `test_url_recusada[https://usuario@api.openai.com/v1]` |
| M26 | `base.py` | não confere `perfil.provedor` | Morta | `test_perfil_sem_modelo_ou_de_outro_provedor_nao_chama` |
| M27 | `composicao/llm.py` | tira o Bedrock da raiz | Morta | `test_raiz_liga_um_adaptador_por_provedor_suportado` |
| M28 | `anthropic.py` | outra `anthropic-version` | Morta | `test_pedido_segue_o_formato_documentado[anthropic]` |

### Mutação dos bloqueantes B1 e B2

Rodadas contra `tests/llm/test_rede_bloqueada.py`. Das 13, 12 foram mortas. M5 sobreviveu sozinha porque é equivalente: o `segredo_do_perfil` ainda protege. M5b, que tira as duas camadas do adaptador, foi morta.

| # | Arquivo | Mutação | Resultado | Teste que matou |
|---|---|---|---|---|
| B-M1 | `cofre.py` | `CofreLLM.presente` sem a lista | Morta | `test_b2_cada_camada_recusa_o_segredo_da_plataforma` |
| B-M2 | `cofre.py` | `CofreLLM.obter` sem a lista | Morta | `test_b2_cada_camada_recusa_o_segredo_da_plataforma` |
| B-M3 | `cofre.py` | `segredo_do_perfil` sem a lista | Morta | `test_b2_cada_camada_recusa_o_segredo_da_plataforma` |
| B-M4 | `cofre.py` | `situacao_do_perfil` volta a `nome_segredo_valido` | Morta | `test_b2_cada_camada_recusa_o_segredo_da_plataforma` |
| B-M5 | `adaptadores/base.py` | adaptador sem `CofreLLM` | Viva (equivalente) | nenhum |
| B-M5b | `adaptadores/base.py` | adaptador sem `CofreLLM` e lendo `cofre.obter` direto | Morta | `test_b2_adaptador_nao_envia_segredo_da_plataforma_no_authorization`, `test_property_44_so_nome_permitido_chega_ao_authorization` |
| B-M6 | `cofre.py` | lista aceita `PSEUDONIMO_CHAVE` e `REATIVACAO_SALT` | Morta | `test_b2_adaptador_nao_envia_segredo_da_plataforma_no_authorization`, `test_b2_padrao_do_cofre_e_o_do_contrato`, `test_property_44_so_nome_permitido_chega_ao_authorization` |
| B-M7 | `perfil_llm.json` | `segredo_ref` volta a `nome_segredo` | Morta | `test_b2_console_admin_recusa_o_perfil_com_segredo_da_plataforma` |
| B-M8 | `gateway.py` | ignora `modo_simulado` | Morta | `test_b1_modo_simulado_ligado_nao_chama_o_perfil_real_da_cadeia` |
| B-M9 | `gateway.py` | ignora `perfil_ativo` | Morta | `test_b1_desligar_o_modo_libera_o_perfil_real_ativo_e_inativar_bloqueia_de_novo` |
| B-M10 | `gateway.py` | no modo, o catálogo entra sem filtrar o provedor | Morta | `test_b1_modo_ligado_sem_simulado_no_catalogo_degrada_sem_chamada` |
| B-M11 | `console_admin.py` | `perfil_ativo` sempre verdadeiro | Morta | `test_b1_desligar_o_modo_libera_o_perfil_real_ativo_e_inativar_bloqueia_de_novo` |
| B-M12 | `composicao/llm.py` | não repassa `modo_simulado` ao Gateway | Morta | `test_b1_modo_simulado_ligado_nao_chama_o_perfil_real_da_cadeia` |

M25 sobreviveu na primeira rodada: o único caso com credencial na URL tinha usuário e senha, e a checagem da senha bastava. O caso só com usuário entrou em `test_url_recusada`.

## Pendências

- `seguranca-lgpd`: revisar o transporte (AR-P13), o tratamento de exceções (AR-P14) e a autenticação por provedor (AR-P8).
- `arquiteto-python`: revisar o módulo novo `src/olist/composicao/llm.py` (ADR-008) e decidir se AR-P3 pede um motivo `nao_autorizado` no Gateway.
- `dev-backend`: a raiz passa aos serviços o `modo_simulado` da Global (AR-P16). Se o Card precisar dizer qual perfil atendeu cada chamada, o valor sai do `perfil_usado` da resposta do Gateway.
- `dev-backend` e `arquiteto-python`: revisar as mudanças fora da área de IA feitas para o B1 e o B2: `ServicoConsoleAdmin.perfil_ativo`, a ordem de montagem em `composicao/app.py`, o `modo_simulado` repassado em `composicao/reativacao.py`, `nome_segredo_llm` no contrato e a troca de `tipo_invalido` por `formato_invalido` em `tests/api/test_admin_console.py`.
- `seguranca-lgpd`: revisar a lista de nomes de AR-P17.
- `engenheiro-ia` (tarefa 23.2): o teste de conexão de perfis usa estes adaptadores e é o primeiro ponto em que o formato real de cada provedor é conferido.
- `product-owner`: modelos, temperaturas e regiões continuam `<definir>` (D7, D8).
- O gitleaks não está instalado nesta máquina. As fixtures foram conferidas por teste (`test_fixtures_nao_trazem_autenticacao_chave_nem_token`), e o CI roda o gitleaks.
