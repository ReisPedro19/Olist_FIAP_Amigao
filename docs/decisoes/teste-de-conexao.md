# Teste de conexão de Perfil_LLM e bloqueio da ativação (premissas provisórias)
Tarefa principal 23.2 · Issue #138 · Requisitos 34.5 e 34.6, com 32.1, 32.4, 32.6, 33.2, 33.9, 34.8, 35.5 e 36.1 · Properties 39 e 44 · Dono: `engenheiro-ia` · Revisão: `dev-backend` (Console_Admin e rota), `seguranca-lgpd` (SSRF, segredos, rede com o Modo_Simulado ligado) e `arquiteto-python` (motivo novo no Gateway e descrição do contrato).

Nenhuma decisão aberta (D1 a D20, F-D1 a F-D7) bloqueou a tarefa. Modelos, temperaturas e regiões continuam `<definir>` (D7, D8). Os pontos abaixo seguem o padrão provisório da spec.

## O que foi feito
| Peça | Onde |
|---|---|
| `VerificadorConexao`: chamada de verificação ao adaptador do provedor, com prompt mínimo fixo, uma tentativa, timeout curto e resultado de lista fechada | `src/olist/llm/teste_conexao.py` |
| Testador real ligado ao Console_Admin no lugar de `testar_sem_rede` (pendência P1 de `api-administrativa.md`) | `src/olist/composicao/console_admin.py` (`montar_teste_conexao`, `montar_console_admin`) |
| Motivo `nao_autorizado` (HTTP 401 e 403), sem retentativa na Cadeia_Fallback | `src/olist/llm/adaptador.py`, `adaptadores/base.py`, `fallback.py` |
| Destino conferido depois do DNS e conexão no IP conferido (SSRF) | `src/olist/llm/adaptadores/transporte.py`, `adaptadores/base.py` (`PedidoHTTP.local`) |
| Descrição de `ResultadoTeste` com a lista fechada de motivos. `info.version` 1.17.0 | `contratos/openapi.yaml`, `contratos/README.md` |

A ativação já era impedida pelo `ServicoConsoleAdmin` quando o testador falha (ADM-P6 da 22.1). Esta tarefa troca o testador, então a regra passa a valer com o provedor real.

## Premissas
| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| TC-P1 | Chamada de verificação | Sempre a mesma `RequisicaoAdaptador` (`requisicao_de_teste`): instrução "Teste de conexão do Console_Admin. Responda só com a palavra ok.", mensagem "ok", tarefa `resumir`, temperatura 0, `max_tokens` 16, sem contexto nem esquema. A data é a constante `2000-01-01`, que só alimenta o hash do Modo_Simulado e não é a Data_Referencia | Prompt configurável por perfil | 34.5 |
| TC-P2 | Timeout e tentativas | Uma tentativa, `timeout_ms` de 5000 ms. É curto, mas fica acima dos 1500 ms do Amigão, porque a primeira chamada inclui DNS, TLS e, no Ollama, a carga do modelo. Resposta acima do limite é `timeout`, mesmo que tenha chegado | 1500 ms, igual ao `timeout_ms` do Gateway | 34.5, 33.3 |
| TC-P3 | O que é sucesso | O provedor respondeu com `motivo_termino` `stop` ou `length`. O texto é descartado e não é validado: o teste confere conexão, credencial e formato, não a qualidade. `filtro` e `erro` são `resposta_invalida` | Exigir o texto "ok" | 34.5 |
| TC-P4 | Lista fechada de motivos | `segredo_ausente`, `provedor_nao_suportado`, `configuracao_invalida`, `endpoint_recusado`, `sem_conexao`, `timeout`, `nao_autorizado`, `limite_taxa`, `erro_provedor` e `resposta_invalida`. O núcleo ainda pode gravar `teste_indisponivel` (testador padrão sem rede) e `falha_desconhecida`. O contrato lista os doze na descrição e mantém `string`, sem `enum`, porque um `enum` aperta a validação dentro de `/v1` | `enum` no contrato, que exige `/v2` pela regra do 46.9 | 34.5, 34.8, 46.9 |
| TC-P5 | Latência | Medida pelo relógio monotônico injetado, a maior entre a medida e a do adaptador. Nula quando nenhuma conexão foi aberta (`segredo_ausente`, `provedor_nao_suportado`, `configuracao_invalida`, `endpoint_recusado`) | Zero nesses casos | 34.5 |
| TC-P6 | Teste e Gateway_LLM | O teste usa os mesmos adaptadores do Gateway, mas não passa pelo `GatewayLLM.completar`: não consome Orcamento_LLM, não usa Cadeia_Fallback e não exige `perfil_ativo`, porque é ele que libera a ativação. O resultado vai ao log pelo evento `perfil_llm_testado` da rota (ok, motivo, latência) | Método `testar_conexao` no `GatewayLLM` | 34.1, 34.5 |
| TC-P7 | Rede com o Modo_Simulado ligado | O teste de um perfil real abre conexão mesmo com o Modo_Simulado ligado. Sem isso nenhum perfil real ficaria ativo, e o ADM-P2 nunca deixaria desligar o modo. É uma ação explícita do Administrador, sem dado real. O evento `perfil_llm_testado` registra o `modo_simulado` vigente nos detalhes. Os Cards e o chat continuam sem rede com o modo ligado (AR-P16) | Exigir o modo desligado para testar, o que trava a ativação | 36.1, 36.4, 34.6 |
| TC-P8 | `nao_autorizado` no Gateway (recomendação do `arquiteto-python`) | 401 e 403 viram `nao_autorizado` em todos os adaptadores, inclusive o 403 de região não suportada da OpenAI. O `ExecutorCadeia` passa ao próximo perfil sem retentativa, e o evento `llm_fallback` (ou `llm_degradacao`, no último perfil) leva `motivo = nao_autorizado`. Substitui o AR-P3 da 23.1 | Manter `erro` com retentativa | 33.2, 33.9 |
| TC-P9 | SSRF (achado médio da `seguranca-lgpd`) | O transporte resolve o host e confere todos os endereços antes de conectar. Perfil não local: só endereço público (`is_global`, sem multicast), também no IPv4 embutido em `::ffff:`, 6to4, Teredo e NAT64 (`64:ff9b::/96`). Recusa RFC 1918, loopback, link-local (`169.254.169.254`), CGNAT, ULA e reservados, e também, de forma explícita, IPv4-compatível (`::/96`), site-local (`fec0::/10`) e endereço ou host com zona (`%`), que o `is_global` do Python aceita. Perfil_Local: só loopback, como o `perfil_llm.json` e o T-09 pedem, então o Ollama local continua aceito. Um endereço proibido entre os resolvidos basta para recusar. Falha de DNS é `sem_conexao`. A regra vale no teste e em toda chamada do Gateway, porque o transporte é o mesmo | Conferir só no teste, o que deixa o Gateway exposto a DNS rebinding depois da ativação | 32.1, 35.5, T-09 |
| TC-P10 | DNS rebinding | A conexão abre no IP conferido, e não no nome. O TLS valida o certificado e manda o SNI pelo nome do host. Só o primeiro endereço é tentado, sem alternar entre IPv4 e IPv6 | Resolver de novo no `http.client`, o que abre a janela de rebinding | 32.1 |
| TC-P11 | `http` | Só para loopback de Perfil_Local. Antes valia para qualquer host de loopback, inclusive de perfil não local | Manter a regra pelo texto do host | 32.1 |
| TC-P12 | Segredo | O resultado só tem booleano, inteiro e um motivo da lista. O texto do provedor, a URL, os cabeçalhos e as mensagens de exceção ficam de fora, inclusive quando o provedor ecoa a chave no corpo do 401 | Mensagem do provedor no resultado | 32.4, Property 44 |
| TC-P13 | Perfil simulado | Testado pelo adaptador simulado, sem rede. A latência é a sintética do simulador (5 a 25 ms), no lugar do 0 do `testar_sem_rede` | Manter 0 | 36.1 |

## Conferência por mutação
Cada mutante foi aplicado no código de produção por um roteiro em `/tmp`, fora do repositório. A suíte da tarefa rodou com `-x` (`tests/llm/test_teste_conexao.py`, `tests/api/test_admin_teste_conexao.py`, `tests/propriedades/test_teste_conexao.py`, `tests/llm/test_transporte_http.py`, `tests/llm/test_adaptadores_reais.py`, `tests/propriedades/test_adaptadores_reais.py` e `tests/propriedades/test_gateway_llm.py`), e o arquivo voltou ao original. Resultado: 25 de 25 mortos.

| Mutante | Arquivo | Mudança | Morto por |
|---|---|---|---|
| M1 | `teste_conexao.py` | Qualquer `motivo_termino` vale como sucesso | `test_cada_resposta_gravada_vira_ok_ou_motivo_da_lista_fechada[openai-filtro_de_conteudo]` |
| M2 | `teste_conexao.py` | Resposta acima do timeout vale como sucesso | `test_resposta_lenta_acima_do_timeout_curto_e_timeout` |
| M3 | `teste_conexao.py` | Sem conferir o segredo | `test_segredo_ausente_nao_chama_o_provedor` |
| M4 | `teste_conexao.py` | `destino_recusado` vira `sem_conexao` | `test_falha_de_transporte_vira_motivo_do_teste[...destino_recusado...]` |
| M5 | `teste_conexao.py` | Timeout fixo de 30 s no lugar do curto | `test_chamada_de_verificacao_leva_so_o_prompt_minimo_fixo[openai]` |
| M6 | `teste_conexao.py` | Latência preenchida sem conexão | `test_falha_de_transporte_vira_motivo_do_teste[...url_recusada...]` |
| M7 | `teste_conexao.py` | Resposta 200 malformada vira `erro_provedor` | `test_cada_resposta_gravada_...[openai-chamada_de_ferramenta]` |
| M8 | `teste_conexao.py` | Recusa do adaptador antes da rede vira `erro_provedor` | `test_perfil_que_o_adaptador_recusa_nao_abre_conexao[perfil1-...]` |
| M9 | `teste_conexao.py` | Prompt muda com a chamada | `test_requisicao_de_teste_nao_tem_contexto_nem_esquema` |
| M10 | `base.py` | 403 volta a ser `erro` | `test_cada_resposta_gravada_...[openai-proibido_403]` |
| M11 | `fallback.py` | `nao_autorizado` com retentativa | `test_property_39_credencial_recusada_vai_ao_proximo_perfil_sem_retentativa` |
| M12 | `transporte.py` | Sem conferir o destino depois do DNS | `test_endpoint_nao_local_que_resolve_para_rede_interna_e_recusado[enderecos0]` |
| M13 | `transporte.py` | Ignora o IPv4 embutido no IPv6 | `test_endpoint_nao_local_..._recusado[enderecos11]` |
| M14 | `transporte.py` | Ignora o NAT64 | `test_endpoint_nao_local_..._recusado[enderecos11]` |
| M15 | `transporte.py` | Confere só o primeiro endereço resolvido | `test_endpoint_nao_local_..._recusado[enderecos17]` |
| M16 | `transporte.py` | Perfil_Local aceita qualquer endereço | `test_perfil_local_so_fala_com_loopback[enderecos0]` |
| M17 | `transporte.py` | `http` conecta pelo nome, não pelo IP conferido | `test_perfil_local_em_loopback_conecta_no_endereco_conferido` |
| M18 | `transporte.py` | `https` conecta pelo nome, não pelo IP conferido | `test_conexao_abre_no_ip_resolvido_e_nao_resolve_o_nome_de_novo` |
| M19 | `transporte.py` | `http` aceito em perfil não local | `test_url_recusada[http://api.openai.com/v1/chat/completions]` |
| M20 | `transporte.py` | Perfil_Local aceita host fora do loopback | `test_url_recusada[http://api.openai.com/v1/chat/completions]` |
| M21 | `transporte.py` | Falha de DNS vira `destino_recusado` | `test_falha_de_dns_e_sem_conexao_sem_mensagem_do_resolvedor` |
| M22 | `base.py` | O adaptador não repassa `local` ao transporte | `test_chamada_de_verificacao_leva_so_o_prompt_minimo_fixo[ollama]` |
| M23 | `composicao/console_admin.py` | A montagem volta ao `testar_sem_rede` | `test_montagem_de_producao_liga_o_teste_real_ao_console` |
| M24 | `transporte.py` | Multicast público aceito | `test_req_32_1_um_endereco_interno_entre_os_resolvidos_recusa_o_destino` |
| M25 | `teste_conexao.py` | Toda falha de transporte vira `sem_conexao` | `test_falha_de_transporte_vira_motivo_do_teste[...timeout...]` |

## Pendências
- **Resolvido pelo `dev-backend` (bloqueantes da revisão).** Cadastrar, editar e testar perfil rodam em `run_in_threadpool` nas rotas de `admin.py`, fora do laço de eventos. `ServicoConsoleAdmin.testar` lê o perfil com a trava, testa sem ela e grava o `ultimo_teste` com a trava só se o perfil vigente ainda for o testado. O `perfil_ativo` do Gateway_LLM não espera um teste lento (`test_teste_lento_nao_segura_perfil_ativo_do_gateway` e `test_resultado_do_teste_nao_e_gravado_se_o_perfil_mudou_no_meio`, ambos mortos pelo código anterior).
- **Pendência aceita (`dev-backend`).** A ativação (`_gravar`, por `criar` ou `atualizar` com `ativo = true`) ainda testa com a trava presa, para a versão gravada e o teste não se desencontrarem. Durante uma ativação lenta, o `perfil_ativo` e as outras operações do Console esperam até o timeout do teste (5 s). Ativação é rara e feita pelo Administrador.
- **`seguranca-lgpd`.** Revisar a política de destino (TC-P9, TC-P10, TC-P11) e a rede com o Modo_Simulado ligado (TC-P7).
- **`arquiteto-python`.** Revisar o motivo `nao_autorizado` no `MotivoFalha` (TC-P8) e a versão do contrato no merge (TC-P4).
- **`dev-frontend` (22.2 e 23.3).** O Console pode mostrar os motivos da lista com texto em pt-BR. Microcopy com o `designer-ux-a11y`.
- **Piloto.** A conferência contra o provedor real continua dependendo dos modelos e das chaves (D7, D8). O teste de conexão é o ponto em que um desvio de formato aparece primeiro, como `resposta_invalida`.
