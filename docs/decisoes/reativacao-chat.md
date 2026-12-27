# Reativação: Chat_Agente (premissas provisórias)
Tarefa principal 20.7 · Issue #348 · Requisitos 39.2, 39.3, 39.4, 39.5, 39.6, 39.8, 39.9, 46.2, 47.12, 21.3, 22.11 e 43.11 (com R-14, R-16, F-D2) · Properties 2, 14, 41, 43, 49 (parte do chat), 64 e F7 · Dono: `engenheiro-ia` · Revisão: `dev-backend`, `seguranca-lgpd` (e `arquiteto-python` pelo contrato 1.12.0).
Nenhuma decisão aberta (D1 a D20, F-D1 a F-D7) bloqueou a tarefa. Os pontos abaixo seguem o padrão provisório da spec e o molde da 18.16 (`docs/decisoes/chat-mercado-e-reviews.md`) e ficam como premissas até a confirmação do `product-owner`.
## O que foi feito
| Peça | Onde |
|---|---|
| `PerfilChat` da Reativação: intenções por REGRA, respostas fixas, ferramentas de leitura, guardrails do chat, porta `FonteReativacao` e a fábrica real `FonteReativacaoDoServico` | `src/olist/agentes/reativacao/chat.py` |
| Prompt versionado `chat_reativacao` v1 | `prompts/chat_reativacao/v1.md` |
| Motor comum: `LeituraDoCard.cards` (Cards citados escolhidos pela ferramenta; `None` mantém o comportamento das outras áreas) | `src/olist/agentes/comum/chat.py` |
| Frases neutras do Modo_Simulado para `chat_reativacao` | `src/olist/llm/adaptadores/simulado.py` |
| `montar_servico_chat` com a Reativação (`servico_reativacao`, `fonte_reativacao`, `nomes_categoria`) e `montar_fonte_reativacao` | `src/olist/composicao/chat.py`, `src/olist/composicao/__init__.py` |
| Contrato 1.12.0 (só descrição) | `contratos/openapi.yaml`, `contratos/README.md` |
## Premissas
| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| RCHAT-P1 | De onde o chat lê a fila | Dos métodos públicos do `ServicoReativacao` (`resumo` e `fila`, primeira página), a mesma leitura das rotas da 20.4, e dos Cards já gravados no `RepositorioCards`. A leitura calcula S1 a S3 e o Grupo_Controle sob demanda pela Data_Referencia (RAPI-P16), como a tela, e fica guardada pela marca do Estado (RAPI-P12). O chat nunca chama `mensagem`, então S4 a S6 (e o LLM do S5) nunca rodam pelo chat. A primeira leitura grava a atribuição do Grupo_Controle, que é idempotente no período (22.10), como ao abrir a tela | Método só de leitura do guardado no `ServicoReativacao` (arquivo do `dev-backend`), que não calcularia a fila | 39.4, 43.11, 30.7 |
| RCHAT-P2 | Card citado quando a análise não é um Card | `LeituraDoCard.cards`, campo novo e opcional do motor. A ferramenta da Reativação cita o Card `reativacao_mensagem` do primeiro elegível da fila que já tem Card no `RepositorioCards`, ou nenhum. Excluídos e controle nunca têm Card (RAPI-P10). O mapa `fonte_card` devolve a leitura da fila (`tipo = reativacao_fila`), que nunca é citada nem logada | Exigir Card e responder "sem análise" enquanto nenhuma mensagem foi aberta | 39.7, 39.8 |
| RCHAT-P3 | Quanto da fila vai ao modelo | O topo de cada lista, `ITENS_NO_CONTEXTO = 5` (premissa a calibrar), mais as contagens do resumo. Fica bem abaixo do `max_contexto_tokens` (1500, D8) | Fila inteira | 39.4, 35.x |
| RCHAT-P4 | Pergunta sobre um cliente específico | O chat não procura cliente. O `cliente_pseudo` colado na mensagem é trocado por `<mascarado>` pelo Mascarador_PII (padrão do mascarador, sem `pseudonimos`), e o contexto mostra os clientes só pela posição. A pergunta sobre um cliente do controle, sobre um excluído, sobre um elegível ou sobre um pseudônimo desconhecido chega igual ao roteador e ao modelo, e a resposta é a mesma (R-16). O motivo por cliente continua na lista de excluídos da tela (43.2) | Busca por pseudônimo com a mesma resposta para controle e desconhecido | 22.11, 47.12, R-16 |
| RCHAT-P5 | Grupo_Controle no chat | Só a quantidade, e só nas intenções do resumo e do controle, com uma frase fixa de como funciona (sorteio fixo, sem mensagem, para medir o ganho). Nenhuma lista o separa (RAPI-P7) | Não citar nem a quantidade | 22.6, R-16 |
| RCHAT-P6 | Conteúdos que o chat não escreve | Recomendação de contato (contatar, ligar, chamar, procurar, oferecer, mandar, enviar, disparar, "entre em contato", "fale com"), recomendação de ação (aprovar, editar, rejeitar, confirmar, registrar, reativar e afins), confirmação de ação (1ª pessoa no passado, ou foi/foram com particípio de ação), promessa de compra, exclamação e identificador de cliente (`cp1_` ou 12 hexadecimais seguidos). Mais os comuns do Gateway (PII, números só do contexto, vazamento do prompt). Consequência: o modelo escreve "a mensagem está aprovada", e não "foi aprovada" | Lista menor, como a do Mercado | 39.4, 21.3, R-14 |
| RCHAT-P7 | Pedido de ação | Por REGRA, antes do modelo: aprovar, editar, rejeitar, enviar, confirmar reativação, registrar opt-out, contatar, tirar do controle e afins. "Reativar" no infinitivo não conta ("quantos clientes posso reativar?" é pergunta), "reative" conta. Efeito colateral aceito: "posso contatar?" recebe a resposta fixa | Lista do Reviews | 39.4, 39.5 |
| RCHAT-P8 | Sem fila | Não assinante (F-D2, `assinante = false`), agente desabilitado ou falha de etapa (o `ErroApi` da leitura, já registrado no Log_Estruturado pela API) dão a resposta fixa "Ainda não há fila de reativação para explicar.", sem modelo e sem estimativa (R-21). A rota do chat já responde 409 antes do stream quando o agente está desabilitado | Mensagem diferente para cada caso | F-D2, R-21 |
| RCHAT-P9 | Números do contexto | Só os do resumo e da fila da API, formatados por REGRA: datas `dd/mm/aaaa`, `score_propensao` em percentual sem arredondar ("21,43%"), cupom em percentual, Janela_Tipica "de N a M dias depois da compra" e o tamanho "n/300". A validação por frase (R-14) usa esse contexto | Números crus | 39.4, 2.4 |
| RCHAT-P10 | Bloco `chat` em `config/agentes/reativacao.yaml` | Não precisa: `max_contexto_tokens` e a Cadeia_Fallback vêm da Global, e o motor força `dado_sensivel` em todo chat (18.16, item 11) | Bloco novo | 48.2 |
| RCHAT-P11 | Nomes de categoria | `ler_nomes()` dentro de `montar_servico_chat` quando a raiz não passa `nomes_categoria`. `app_do_ambiente` não passa porque `composicao/__init__.py` está no limite de 300 linhas do ADR-008 | Passar o mapa já lido | ADR-008 |
| RCHAT-P12 | Correlação da leitura | A leitura da fila usa `correlacao_aleatoria()`, como a do Mercado: o evento `reativacao_fila_calculada` da primeira leitura não leva a correlação da mensagem do chat | Passar a correlação pela porta | 22.1 |
## Contrato 1.12.0
Só descrição: `POST /v1/agentes/{agente}/chat` documenta a leitura da Reativação, o Card citado e a regra do Grupo_Controle. Nenhum esquema muda e o Esquema_Card continua `1.1`. O caso 404 do teste de contrato passou a usar uma instalação sem o chat da Reativação (`chat_sem`), porque os quatro agentes têm chat.
## Conferência por mutação
Script local (fora do repositório) que aplica cada mutação, roda primeiro só `tests/propriedades/test_chat_reativacao.py` e depois todos os testes da tarefa (`tests/propriedades/test_chat_reativacao.py`, `tests/agentes/test_chat_reativacao.py`, `tests/composicao/test_chat.py`, `tests/integracao/test_chat.py`) com `-x`, e restaura o arquivo. A coluna mostra o primeiro teste que falhou.
| # | Mutação | Só propriedades | Todos os testes |
|---|---|---|---|
| M1 | motor sem validação por frase | morta (Property F7) | morta |
| M2 | perfil sem os conteúdos proibidos do chat | morta (Property F7) | morta |
| M3 | elegíveis do contexto com o número de excluídos | morta (Property 49, contagens do resumo) | morta |
| M4 | mensagem do seller sem Mascarador_PII | morta (Property 2) | morta |
| M5 | pseudônimo do elegível no lugar da categoria | morta (Property 2) | morta |
| M6 | chat sem forçar `dado_sensivel` | morta (Property 41) | morta |
| M7 | regra de recomendação de contato desligada | morta (Property F7) | morta |
| M8 | Modo_Simulado da Reativação com exclamação | morta (Property 43) | morta |
| M9 | Mascarador preserva o pseudônimo da pergunta (busca por cliente) | morta (Property 49, controle igual a desconhecido) | morta |
| M10 | fila do contexto em ordem invertida | morta (Property 49, topo da fila da API) | morta |
| M11 | quantidade do controle no contexto da fila | morta (Property 49, topo da fila da API) | morta |
| M12 | quantidade do controle com outro número | morta (Property 14) | morta |
| M13 | motor cita a leitura em vez dos Cards da ferramenta | sobrevive | morta (`test_contexto_sem_pseudonimo_sem_card_id_e_sem_seller`) |
| M14 | roteador sem a regra de pedido de ação | morta (Property 64, pedido de ação) | morta |
| M15 | fonte aceita Card de outro seller | sobrevive | morta (`test_fonte_do_servico_cita_so_card_do_seller_e_do_tipo_certo`) |
| M16 | fonte sem o portão de assinatura | sobrevive | morta (`test_fonte_do_servico_sem_assinatura_ou_com_erro_nao_tem_fila`) |
As 16 mutações morrem com todos os testes. Na primeira rodada, M5 acrescentava o pseudônimo numa chave que a ferramenta não projeta (mutação equivalente, sem efeito no contexto) e sobreviveu. Ela foi trocada por M5 acima. M14 sobreviveu às propriedades na primeira rodada; a propriedade `test_property_64_pedido_de_acao_nunca_chega_ao_modelo` foi acrescentada e passou a matá-la. M13, M15 e M16 são da porta e da citação do Card, que não têm propriedade numerada, e morrem pelos exemplos.
## Limites conhecidos
- Os guardrails são listas de padrões, com os mesmos limites da 18.16 (letras separadas por espaço, nome próprio raro). Nenhuma frase aprovada executa ação, porque o chat não tem ferramenta de escrita.
- A intenção por REGRA é uma lista de palavras. Pergunta sem nenhuma delas cai em `fora_de_escopo` e informa o escopo (Req 39.5).
- O chat cita um Card só (o do primeiro elegível com Card).
## Pendências
- **P1 (seguranca-lgpd):** revisar RCHAT-P4 (sem busca por cliente, pseudônimo mascarado na pergunta), RCHAT-P5 (quantidade do controle no chat) e a lista de RCHAT-P6.
- **P2 (dev-backend):** revisar o uso de `ServicoReativacao.resumo` e `fila` pelo chat (RCHAT-P1) e decidir se a API ganha uma leitura só do guardado, com a correlação da mensagem (RCHAT-P12).
- **P3 (product-owner):** confirmar RCHAT-P2 (Card citado), RCHAT-P3 (topo de 5), RCHAT-P4 e RCHAT-P7.
- **P4 (arquiteto-python):** confirmar o contrato 1.12.0 e o campo novo `LeituraDoCard.cards` do motor comum.
