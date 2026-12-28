# Revisão de arquitetura da Plataforma (tarefa 23.5)

- Revisor: `arquiteto-python`. Revisão do documento: `product-owner`.
- Issue: #141. Branch `task/principal-23.5-revisao-arquitetura`, base `9e59cef` (`origin/main`, merge do #438).
- Requisitos: Req 1.6, 2.8, 9.5, 20.8, 24.2, 24.3, 24.7.
- Escopo: ADR-001 a ADR-008, `contratos/` (OpenAPI 1.18.0 e JSON Schemas), `src/olist/` (seis camadas e a raiz `olist.composicao`) e `tests/arquitetura`. O Painel (`Prototipo/`) entrou só no que o ADR-002 decide.
- Método: leitura do código e dos ADRs, mais `pytest tests/arquitetura tests/contrato`, `ruff` e `mypy` (seção 8). Nenhum código de produção foi alterado nesta tarefa. As mudanças de código viraram itens de dívida técnica com dono (seção 7).

## 1. Veredito

| Critério da 23.5 | Veredito | Evidência |
|---|---|---|
| O Orquestrador só roteia (Req 1.6) | **Atende** | `nucleo/orquestrador.py`: a única regra é a tabela `AGENTE_POR_EVENTO` (10 eventos para 4 agentes). Ele não lê o payload nem a saída (`saida` é opaca em `ResultadoEncaminhamento`), não importa agentes (regra 2, testada) e só decide "habilitado ou não" pela configuração vigente (Req 29.7). Ressalva DT-03: há três instâncias, e a Reativação não passa por nenhuma |
| Todo agente tem as cinco etapas (Req 2.8) | **Atende, com ressalva na etapa 1 da Reativação** | Tabela da seção 2 |
| Escopo do Amigão (Req 9.5) | **Atende** | `agentes/amigao/acoes.py` só registra a decisão do seller (`registrar_*`), sem gravar preço nem estoque. `verificar_n3` em `tests/arquitetura/test_camadas.py` reprova escrita de preço ou estoque, envio e aprovação em lote, no código, no SQL e no contrato. O `log_de_jornada` chega ao Amigão só como log (Req 20.3) |
| Componentes compartilhados (Req 24.2) | **Atende** | `composicao/app.py::montar_app` monta uma vez e entrega a todos: a conexão DuckDB, a `ConfiguracaoViva`, o `LogEstruturado`, o `GatewayLLM` com um `OrcamentoLLM`, o Barramento e a Fila de Análise Humana, o `RepositorioCardsEmMemoria`, o canal SSE e o Serviço de Ações |
| Novo caminho entre agentes exige PDCA (Req 20.8) | **Atende** | `nucleo/barramento.py`: `TIPOS_AUTORIZADOS` fechado com os 4 sinais e `AGENTE_DO_DESTINO` fixo. Tipo fora da lista é recusado e vai ao log. Regra 4 do teste: agente não importa outro agente |
| Troca de fonte e de provedor sem mexer nos agentes (Req 24.3, como os ADR-001 e ADR-003 o leem) | **Atende** | Agentes só importam `dados.repositorio` (20 imports) e `llm.gateway` (17 imports). `duckdb` só em `dados`, SDK de provedor só em `llm.adaptadores`, FastAPI só em `api` (regras 5 e 6, testadas). A autenticação está atrás da porta `Autenticador` (ADR-004) |
| Um time e um sistema integrado (Req 24.7) | **Atende** | Um repositório, um `pyproject.toml`, uma CI (`.github/workflows/ci.yml`), um processo (`uvicorn olist.composicao:app_do_ambiente --factory`) |

Não encontrei violação da matriz de camadas nem regra de negócio no Orquestrador. Os achados são de aderência fina aos ADRs, de testabilidade da raiz e de contrato de acesso. Os itens P1 da seção 7 devem ser resolvidos ou aceitos pelo usuário antes do aceite final (23.9).

## 2. Cinco etapas por agente (Req 2.8)

| Agente | 1. Gatilho | 2. Determinística (SQL, REGRA) | 3. IA | 4. Validação | 5. Decisão humana |
|---|---|---|---|---|---|
| Amigão | `cadastro_aberto` e `cadastro_editado` pelo `Orquestrador` (`composicao/amigao.py:186`) | S1 normalizador, S2 benchmark, S3 frete, S4 risco, S5 regras de confiança | S6 explicador, pelo `llm.gateway` | Esquema e guardrails no Gateway, Texto_Padrao se a IA falha (`pipeline.py`, linhas 22 a 24) | `acoes.py`: aplicar, ajustar, ignorar, feedback. Nada é gravado no cadastro |
| Reviews_Alertas | `prazo_vencido` pelo `Agendador` e pelo `Orquestrador` (`composicao/reviews.py:202` a `216`) | S1 detector, S2 enriquecimento e Mascarador_PII, S4 roteador, S5 decisor | S3 classificador e S6 redator | S7 validador (`validar_rascunho`) e revalidação do texto editado no Serviço de Ações | `acoes.py` e `rascunhos.py`, com aprovação antes de qualquer envio |
| Mercado | `relatorio_semanal` pelo `Orquestrador` (`composicao/mercado.py:150`) e leitura sob demanda nas rotas | S1 atualidade, S2 perfil, S3 concorrência e ranking | S4 explicador | Guardrails do Gateway e Texto_Padrao | `acoes.py`: seguir, ignorar, registrar interesse, com reversão |
| Reativação | **Leitura sob demanda** em `GET /v1/reativacao/*` (`api/rotas/reativacao.py`, `ServicoReativacao._analise`). `pedido_entregue` e `agendador_diario` não chegam pelo Orquestrador na app real (RAPI-P16, DT-03) | S1 elegibilidade, S2 segmentação, Grupo_Controle, S3 agendador, S4 oferta | S5 redator | S6 validador (`validar_saida_do_s5`) e revalidação do texto editado | `acoes.py`, sem envio (Req 43.6) |

Os testes de exemplo da Reativação (`tests/exemplos/test_reativacao.py:289`) já montam um `Orquestrador` com o agente e passam os dois gatilhos por ele. Falta só a ligação na raiz.

## 3. Aderência a cada ADR

| ADR | Aderência | Divergências encontradas | Ação |
|---|---|---|---|
| 001 Stack do back-end | Atende. Python ≥ 3.11, uv com `uv.lock`, FastAPI, pydantic, DuckDB ≥ 2.0, jsonschema, PyYAML, pytest, Hypothesis, ruff e mypy. Sem pandas, ORM, fila nem framework de agentes | `pydantic-settings` está nas dependências e nenhum módulo o importa. O OpenAPI publicado é o arquivo versionado, e não o gerado pelos modelos, ao contrário do que a seção "Consequências" previa | DT-13 (dependência). Texto do contrato em DT-11 |
| 002 Front-end | Atende. JS puro com módulos ES, `import()` por tela (`Prototipo/app.js:19` a `25`), `modulepreload`, `api.js` com implementação simulada e real, nenhum `innerHTML` com dado da API, Node só em `devDependencies` | Nenhuma | Nenhuma |
| 003 Estrutura e camadas | Atende. A matriz e as regras 2, 4, 5, 6, 8, 9 e 10 são verificadas por AST em `tests/arquitetura/test_camadas.py` (173 testes) | (a) A matriz diz "`nucleo` → `agentes` só pelo contrato `executar`", mas o teste permite qualquer submódulo, e `nucleo/composicao_amigao.py` e `nucleo/composicao_reviews.py` importam `ParametrosAmigao`, `ParametrosReviews` e `LimiaresPadraoAmigao` concretos. (b) A árvore citava `composicao.py` | (a) DT-08. (b) Emendado neste PR |
| 004 Autenticação e papéis | Atende na porta, na trava de ambiente, no 401 e 403 e no log das negativas | (a) A seção 4 dava ao Administrador leitura em "chat" e não citava a Análise do Amigão. O contrato 1.18.0 tem `x-papeis: [seller]` nas duas rotas, e o código usa `exigir_papel(Papel.SELLER)` (`api/rotas/chat.py:252`, `api/rotas/amigao.py:227`). (b) A exceção F-D5 (Administrador encerra caso escalado) foi aceita no gate 1.5 e não está implementada. (c) O ADR citava `autenticacao.py` e pydantic-settings, e o código usa `identidade.py` e `os.environ` na raiz | (a) e (c) Emendados neste PR (tabela alinhada ao contrato). (b) DT-01 |
| 005 `cliente_pseudo` e `cancelar_preco_sugerido` | Atende. `^cp1_[0-9a-f]{32}$` nos esquemas, e `cancelar_preco_sugerido` fora de `acoes_permitidas` e dentro de `tipo_acao` | Nenhuma | Nenhuma |
| 006 Adaptador do estado | Atende no molde (armazém de primitivos em `dados/estado.py`, conversor no dono do tipo) | (a) O item 3 punha a montagem em `api/app.py`, e o ADR-008 a levou para `composicao/ambiente.py`. (b) O item 5 previa o mesmo molde para `log_estruturado`, `acao_registrada` e `card_estado`, mas Cards, ações, feedback e log continuam em memória na app real | (a) Emendado neste PR. (b) DT-14 |
| 007 Estado e pseudonimização | Atende: três arquivos, migrações, chave versionada com bloqueio na divergência, `TEMP VIEW` por conexão, Vitrine exigida fora de `demo` e `sandbox` (`conferir_banco_do_ambiente`) | (a) A seção 4 trazia o SQL anterior ao #405: sem `reclamacao_desde`, sem `escalado`, sem o marcador `{meta}` e sem a divergência por carga sem `chave_id`. (b) A seção 5 restringia a conexão pronta a um construtor de teste, e a produção passa um cursor da conexão única | (a) e (b) Nota "Atualização" neste PR, apontando o SQL em `src/olist/dados/sql/` como fonte da verdade |
| 008 Raiz de composição | Atende nas regras testadas (seção 5) | A raiz virou pacote (#408), o que o ADR previa. Limites e lacunas na seção 5 | Nota "Atualização" neste PR. DT-04, DT-05, DT-06 e DT-09 |

## 4. Acoplamento entre camadas (`tests/arquitetura`)

O teste lê os imports de cada `.py` de `src/olist/` por AST (inclusive `TYPE_CHECKING` e imports relativos) e reprova import dinâmico. Hoje passa sem nenhuma violação. O mapa real de dependências bate com a matriz:

| Quem importa | O que importa de fato |
|---|---|
| `api` | `nucleo`, `observabilidade`, `dados.estado` (só o tipo `LinhaRelatorioSemanal`, `api/rotas/mercado.py:70`) |
| `nucleo` | `observabilidade`, `nucleo.configuracao` e, em dois módulos, tipos concretos de `agentes` (DT-08) |
| `agentes` | `dados.repositorio`, `llm.gateway`, `observabilidade`, `agentes.comum` |
| `llm`, `dados` | `observabilidade` |
| `composicao` | as seis camadas, inclusive `llm.adaptadores`, `dados.cache` e `dados.estado` |

Lacunas do teste, todas pequenas:
1. **`nucleo` → `agentes` mais largo que o ADR-003.** `PERMITIDO["nucleo"]` aceita qualquer `agentes.*`. Depois de DT-08, a linha pode sair da matriz do teste, porque o Orquestrador recebe os agentes por injeção e nenhum outro módulo do `nucleo` precisaria de `agentes`.
2. **Regra 8 só vê `datetime.now`, `utcnow` e `today`.** Referência a `agora_utc` como valor padrão de parâmetro passa, o que é desejado (é injeção). O efeito colateral é que a raiz pode deixar o relógio fixo sem que o teste perceba (DT-04).
3. **Regra 10 conta construções, e não intenção.** `map`, `zip` e `partial` substituem comprehension sem violar a regra (`composicao/mercado_app.py:70` a `72`, `composicao/acoes.py:72`, `90`, `112`, `130` e `182`). Não proponho proibir: ficaria frágil. A defesa é a revisão, e os casos de lógica real estão em DT-09.
4. **Imports privados entre rotas da `api`** (`_seller_da_consulta` de `rotas/reviews.py` em `rotas/mercado.py:69` e `rotas/reativacao.py:60`, e `_erro_de_forma`, `_ler_corpo` e `_limites_de_tamanho` de `rotas/acoes.py` em `rotas/amigao.py:49` e `rotas/chat.py:48`). Não é violação de camada, mas acopla rotas entre si por nomes privados (DT-10).

## 5. Limites do ADR-008 (raiz de composição)

Estado atual: 21 arquivos, 3.928 linhas. O maior é `composicao/app.py` com 289 linhas, perto do limite de 300 por arquivo. Nenhum arquivo tem `class`, laço, `try` ou comprehension. Nenhuma camada importa a raiz. `duckdb`, FastAPI e SDKs não aparecem.

O que a revisão encontrou além do que o teste verifica:

1. **Relógio não injetável pela raiz (DT-04).** `app_do_ambiente` passa `agora_utc` só a `montar_configuracao_viva` (`composicao/__init__.py:149`). `montar_app` (`composicao/app.py:84`) não tem parâmetro de relógio, e os `montar_*` que ela chama usam o padrão `agora_utc` (23 referências no pacote), entre eles `montar_barramento` (linha 111), `montar_servico_amigao` (245), `montar_servico_reviews` (213), `montar_orquestrador_mercado` (161) e `montar_acoes` (181). O mesmo vale para `relogio_monotonico`. Um teste de integração pela app inteira (23.6, "cenário integrado com Data_Referencia fixa") não consegue fixar o horário do log, da fila e das ações, e a DoD pede relógio injetado.
2. **`Callable[..., ...]` em `montar_app` (DT-05).** `montar_acoes: Callable[..., ServicoAcoes]` e `criar: Callable[..., Aplicacao]` (`composicao/app.py:97` e `98`) desligam a checagem de argumentos do mypy no ponto em que todos os serviços entram em `criar_app`. Um `servico_*` com nome trocado só aparece em tempo de execução, e só se o teste "tudo ligado" cobrir o parâmetro. O mesmo padrão está em `conectar: Callable[..., Conexao]` (`composicao/ambiente.py:49`) e no retorno de `montar_servico_eliminacao` (`composicao/eliminacao.py:28`). Como a regra 10 proíbe `class` na raiz, o `Protocol` com `__call__` tipado deve ficar na camada dona (`api.app` para `criar_app`, `nucleo.acoes` para a fábrica do Serviço de Ações).
3. **Cursores abertos e não fechados (DT-06).** `dados/transacao.py` oferece `com_cursor` e `em_transacao`, que fecham o cursor, e o docstring diz que a raiz os usa. Nem todos os pontos usam:
   - `composicao/painel.py:87`: `RepositorioDuckDB("amigao", con.cursor())` no catálogo de categorias. Roda uma vez, na primeira chamada.
   - `composicao/amigao.py:46`: `montar_data_da_carga` abre `con.cursor()` a cada chamada, e ela é a `data_referencia` do Amigão, do chat e de `/v1/contexto`, ou seja, uma vez por requisição.
   - Fábricas de fonte por execução, que entregam um `RepositorioDuckDB` com cursor novo e ninguém o fecha: `composicao/amigao.py:57`, `composicao/reviews.py:90`, `composicao/reativacao.py:92` e `144` e `composicao/mercado.py:73`.
   - Estado: `composicao/reviews_app.py:49`, `57` e `68`. O de `68` grava o opt-out com `con.cursor()` fora de `em_transacao`.
   No CPython o cursor é liberado quando o `RepositorioDuckDB` perde a última referência, então o efeito na demonstração é pequeno. O problema é a regra declarada não valer, e a gravação de opt-out fora da transação única da 18.8.
4. **Lógica na raiz (DT-09).** `montar_validador_texto` (`composicao/acoes.py:158` a `176`) escolhe o validador por `tipo_card` e `_order_id_do_caso` lê `corpo.order_id` do Card. É roteamento de domínio, que cabe no `nucleo.acoes` ou nos pacotes dos agentes. `Path.cwd()` em `composicao/__init__.py:134` amarra o caminho do `lgpd.md` ao diretório de execução. Isso é aceitável para a demonstração e fica anotado.
5. **Várias instâncias de Orquestrador (DT-03).** A raiz monta um `Orquestrador` por agente (Amigão, Reviews e Mercado), cada um com um só agente registrado, e nenhum para a Reativação. Todas usam a mesma tabela e a mesma configuração, então o Req 1.6 continua valendo. Mas a tabela de roteamento só funciona por inteiro em teste, e um evento de outro agente levanta `AgenteNaoRegistrado` em qualquer instância.

## 6. Contrato OpenAPI 1.18.0 e JSON Schemas

- **Cobertura.** O `openapi.yaml` 1.18.0 tem 40 operações, todas com `x-papeis`. `PENDENTES` está vazio em `tests/contrato/test_openapi.py:169`: toda operação tem rota, caso de sucesso e caso sem identidade. Todo status declarado tem caso ou justificativa em `NAO_EXERCITAVEIS`. `GET /v1/openapi.json` publica o arquivo versionado. O SSE confere `retry`, `: keepalive` e o esquema de cada evento de `x-eventos-sse`.
- **Esquema_Card 1.1.** Continua `1.1` desde a 1.3.0. Os Cards de resposta e de SSE são validados contra ele no Modo_Simulado (`test_resposta_200_*_esquema_card_1_1_*`). `cliente_pseudo` usa o formato do ADR-005 em todos os esquemas.
- **Esquemas de subagente, sinais, eventos e configuração.** Há 23 esquemas de subagente (6 do Amigão, 7 do Reviews, 4 do Mercado e 6 da Reativação), 4 sinais mais o envelope de sinal, 10 eventos e 5 de configuração. Cada agente tem um esquema por subagente do pipeline.
- **Papéis.** Os `x-papeis` batem com o código. A tabela do ADR-004 foi alinhada a eles neste PR. As lacunas de acesso estão em DT-01 (F-D5) e DT-02 (portão do Olist Plus em `GET /v1/cards`).
- **Texto desatualizado no contrato (DT-11).** `contratos/openapi.yaml` ainda diz "ADR-001, Proposto" (linha 10) e "ADR-004, Proposto" (linhas 16, 123, 268, 1329, 1572 e 1591). Os dois estão aceitos desde o gate 1.5. A linha 10 diz também que o FastAPI gera o OpenAPI a partir dos modelos, e a app publica o arquivo escrito à mão. São mudanças só de descrição, que entram como 1.18.1 na próxima mudança de contrato, sem pedir versão só para isso.
- **UFs duplicadas (DT-07).** O enum das 27 UFs está em `contratos/comum.json` e `contratos/esquema_card/comum.json` (iguais hoje) e em cinco constantes Python: `agentes/amigao/s1_normalizador.py:51` (`UFS_VALIDAS`), `agentes/amigao/s4_risco_logistico.py:77` (`UFS_DESTINO`, com ordem), `agentes/mercado/acoes.py:61`, `agentes/reviews/padroes.py:103` e `dados/personas.py:23`. Nenhum teste confere que as sete listas são iguais.

## 7. Dívida técnica

Prioridades: **P1** resolver ou aceitar com o usuário antes do aceite final (23.9). **P2** resolver antes do piloto. **P3** resolver quando o arquivo for alterado de novo.

| ID | Item | Onde | Dono | Prioridade | Requisitos |
|---|---|---|---|---|---|
| DT-01 | Encerramento de caso escalado (F-D5) aceito no ADR-004 e sem rota. Sem ele, `escalado` nunca chega a `resolvido`, o caso bloqueia o contato até vencer a validade, e o motivo `atendimento_recentemente_aberto` do S1 da Reativação não aparece pela cadeia real (`docs/decisoes/ciclo-do-caso-review.md`, ponto 1). Proposta já registrada: `POST /v1/reviews/casos/{id}/encerramento`, só Administrador, com log. Alternativa: declarar F-D5 fora do MVP e tirar a exceção do ADR-004 | `api/rotas/reviews.py`, `agentes/reviews/casos.py`, `contratos/openapi.yaml` | `product-owner` (levar ao usuário), depois `arquiteto-python` (contrato 1.19.0) e `dev-backend` (rota) | P1 | Req 41.8, 18.5, 20.14, 2.6 |
| DT-02 | `GET /v1/cards` e `GET /v1/cards/{card_id}` devolvem Cards `mercado_oportunidade` e `reativacao_mensagem` sem o portão do Olist Plus na Data_Referencia e sem conferir se o agente está habilitado. `GET /v1/inicio` já filtra (`api/rotas/indicadores.py:267`). Na demonstração o risco é pequeno, porque o Card só nasce para assinante e o repositório é em memória. Com Cards persistidos (DT-14), um seller que perde a assinatura continua lendo os Cards do Plus. Correção sugerida: `ServicoCards` recebe `assinante(seller_id, data)` e `agente_habilitado(agente)` pela raiz e filtra como o `montar_inicio` | `nucleo/cards.py:110` a `153`, `composicao/painel.py:67` | `dev-backend`, revisão `seguranca-lgpd` | P2 (P1 se DT-14 entrar antes) | Req 42.11, 42.12, 29.7; R-12; F-D2 |
| DT-03 | Reativação fora do Orquestrador na app real: `pedido_entregue` e `agendador_diario` não são encaminhados (RAPI-P16, já registrado como P1 do `scrum-master` em `docs/decisoes/reativacao-api.md:86`). Junto, unificar as três instâncias de `Orquestrador` em uma só, montada em `montar_app` com os quatro agentes | `composicao/app.py`, `composicao/amigao.py:186`, `composicao/reviews.py:209`, `composicao/mercado.py:150`, `composicao/reativacao.py` | `dev-backend` | P2 | Req 1.5, 1.6, 1.11, 48.6 |
| DT-04 | Relógio (`relogio` e `relogio_monotonico`) não injetável por `montar_app` e `app_do_ambiente`. Acrescentar os dois como argumentos nomeados de `montar_app`, repassados a todo `montar_*`, com `agora_utc` e `time.monotonic` só em `app_do_ambiente` | `composicao/app.py:84`, `composicao/__init__.py:149` | `dev-backend`. `qa-testes` usa na 23.6 | P2 | DoD (relógio injetado); Req 48.2 |
| DT-05 | `Callable[..., ...]` em `montar_app` (`montar_acoes`, `criar`), em `montar_conexao_do_ambiente` (`conectar`) e no retorno de `montar_servico_eliminacao`. Trocar por `Protocol` com `__call__` tipado na camada dona | `composicao/app.py:97` e `98`, `composicao/ambiente.py:49`, `composicao/eliminacao.py:28` | `dev-backend` | P3 | ADR-001 (mypy na DoD) |
| DT-06 | Cursores sem fechamento e opt-out fora de `em_transacao`. Leitura pontual: `com_cursor`. Fábricas de fonte: o `RepositorioDuckDB` com cursor emprestado passa a fechá-lo em `close()` (hoje só fecha a conexão própria), e o pipeline fecha a fonte ao fim da execução, ou a fábrica vira gerenciador de contexto. Opt-out: `em_transacao` | `composicao/painel.py:87`, `composicao/amigao.py:46` e `57`, `composicao/reviews.py:90`, `composicao/reativacao.py:92` e `144`, `composicao/mercado.py:73`, `composicao/reviews_app.py:49`, `57` e `68`, `dados/repositorio.py:134` | `dev-backend` (raiz), `engenheiro-dados` (`RepositorioDuckDB.close`) | P2 (`amigao.py:46` e `reviews_app.py:68`), P3 (demais) | ADR-007 seção 5; tarefa 18.8 |
| DT-07 | 27 UFs em sete lugares. Juntar as quatro constantes dos agentes em `agentes/comum/` (a de `s4` mantém a ordem do contrato) e criar um teste de contrato que compara `agentes.comum`, `dados.personas` e os dois `comum.json` | Arquivos da seção 6 | `dev-backend` (constantes), `qa-testes` (teste) | P3 | Req 6.5, 16.4; R-09 |
| DT-08 | `nucleo/composicao_amigao.py` e `nucleo/composicao_reviews.py` importam tipos concretos de agentes, contra a matriz do ADR-003. São montagem (parâmetros por `versao_config`) e cabem na raiz: mover para `composicao/amigao.py` e `composicao/reviews.py`. Depois, tirar `agentes` de `PERMITIDO["nucleo"]` | `nucleo/composicao_*.py`, `tests/arquitetura/test_camadas.py:61` | `dev-backend` (mover), `qa-testes` (teste) | P2 | Req 1.6; ADR-003 |
| DT-09 | Despacho por `tipo_card` e leitura de `corpo.order_id` na raiz. Mover para um `ValidadorTextoPorTipo` em `nucleo.acoes`, com os validadores injetados pela raiz | `composicao/acoes.py:133` a `176` | `dev-backend` | P3 | ADR-008 (sem lógica na raiz); R-13 |
| DT-10 | Imports de funções privadas entre módulos de rota. Mover para um módulo comum da `api` (por exemplo `api/entrada.py`) com nomes públicos | `api/rotas/mercado.py:69`, `api/rotas/reativacao.py:60`, `api/rotas/amigao.py:49`, `api/rotas/chat.py:48` | `dev-backend` | P3 | ADR-003 (coesão) |
| DT-11 | Descrições desatualizadas no OpenAPI ("Proposto" nos ADR-001 e ADR-004, e "FastAPI gera o OpenAPI") | `contratos/openapi.yaml`, linhas 10, 16, 123, 268, 1329, 1572 e 1591 | `arquiteto-python` | P3 (vai na próxima versão do contrato) | Req 46.10 |
| DT-12 | `api` → `dados.estado` só para um tipo. Trocar por `Protocol` local na rota do Mercado e reduzir `SO_SUBMODULOS[("api","dados")]` a `repositorio`, como o ADR-008 previa | `api/rotas/mercado.py:70`, `tests/arquitetura/test_camadas.py:70` | `dev-backend`, `qa-testes` | P3 | ADR-006, ADR-008 |
| DT-13 | `pydantic-settings` declarado e sem uso | `pyproject.toml` | `devops` (remover). `arquiteto-python` ajusta o ADR-001 junto | P3 | ADR-001; YAGNI |
| DT-14 | Cards, ações, feedback, Log_Estruturado e estado do Console (ADM-P4) em memória na app real: tudo se perde no reinício, e a latência p95 e as métricas não têm fonte SQL (`docs/decisoes/metricas-agente.md`, MA-P1). Decidir se o piloto exige persistência. Se exigir, seguir o molde do ADR-006 (armazém em `dados/estado.py`) | `composicao/app.py`, `composicao/__init__.py`, `nucleo/acoes.py`, `observabilidade/log_estruturado.py` | `product-owner` (decisão), `engenheiro-dados` e `dev-backend` | P2 | Req 22.2, 22.5, 38.7; ADR-006 item 5 |

## 8. Verificação

Ambiente: venv `/Users/adrianomartins/FIAP/wt/principal-18.1/.venv`, `PYTHONPATH=src`, sem rede e sem credenciais.

| Comando | Resultado |
|---|---|
| `python -m pytest -q tests/arquitetura tests/contrato` | 580 passed (173 de arquitetura, 407 de contrato) |
| `ruff check src tests/arquitetura tests/contrato` | All checks passed |
| `ruff format --check src` | 181 files already formatted |
| `mypy` | Success: no issues found in 183 source files |

## 9. Emendas de texto feitas neste PR (só alinhamento, sem nova decisão)

- ADR-003: a árvore e a regra 10 citam o pacote `composicao/`.
- ADR-004: a seção 4 ganha a tabela de papéis do contrato 1.18.0 e registra que a exceção F-D5 não está implementada. A seção 5 registra `identidade.py` e a leitura por `os.environ`.
- ADR-006: o item 3 aponta para o ADR-008.
- ADR-007: a seção 4 ganha a nota "Atualização (#405)" com as diferenças do SQL em vigor. A seção 5 registra como a produção usa a conexão única.
- ADR-008: nota sobre a virada para pacote (#408).
