# Revisão de segurança e LGPD da Plataforma (tarefa 23.4)

- Tarefa: 23.4 do `tasks.md` da spec principal (issue #140). Dono: `seguranca-lgpd`. Revisão: `arquiteto-python`.
- Requisitos: Req 21.1, 21.5, 21.6, 32.4, 32.5, 35.1, 47.1 a 47.7 e 47.13.
- Base revisada: `origin/main` em `9e59cef` (toda a Sprint 7, exceto a 21.6), branch `task/principal-23.4-revisao-seguranca`.
- Documentos de referência: [`docs/governanca/lgpd.md`](../governanca/lgpd.md) (3.8), [`docs/governanca/ameacas.md`](../governanca/ameacas.md) (3.9), ADR-001 a ADR-008 e [`seguranca-sprint-2.md`](seguranca-sprint-2.md) (achados 1 a 45).
- Este documento registra controles verificados e premissas. Ele **não declara conformidade com a LGPD**. A conformidade final depende do encarregado de dados da Olist (seção 7).

## 1. Veredito

**Aprovado com ressalvas para os ambientes `demo` e `sandbox`.** Nenhum achado crítico ou alto ficou aberto. Os achados médios N-01, N-02 e N-03 e as decisões da seção 7 são **condição para o ambiente `piloto`**: com dado real, a eliminação do Titular precisa alcançar a memória do processo, o log de acesso não pode gravar o pseudônimo e o Log_Estruturado precisa sobreviver ao reinício.

| Severidade | Novos nesta revisão | Herdados da Sprint 2 ainda abertos |
|---|---|---|
| Crítica | 0 | 0 |
| Alta | 0 | 0 |
| Média | 3 (N-01 a N-03) | 6 (4, 15, 28-resíduo, 29, 30, 38) |
| Baixa | 7 (N-04 a N-10) | 9 |
| Informativa | 2 (N-11, N-12) | 0 |

O N-02 é o achado 29 da Sprint 2 reclassificado com evidência nova, por isso ele aparece só uma vez na contagem de novos.

## 2. Método e escopo

Sem rede para sistemas externos (só o índice público do PyPI e do npm para a auditoria de dependências), sem credenciais reais e sem registros do `Database_Olist/`. As sondas usam a Base_Carga sintética das fixtures.

1. Ferramentas automáticas (seção 3).
2. Varredura própria de segredos no código, na configuração e no histórico do Git.
3. RBAC: as 40 operações de `contratos/openapi.yaml` contra o `x-papeis`, primeiro por introspecção das rotas e depois por requisição na app montada pela raiz de composição (seção 4).
4. Leitura do código dos controles listados na 23.4: prompt injection nos chats, política LGPD única, retenção e eliminação, visões, segredos, RBAC, rate limit, interruptor `ia_habilitada` e SSRF.
5. Conferência dos achados baixos já registrados nas revisões de PR das Sprints 4 a 7 e dos achados abertos da Sprint 2.
6. Suítes de segurança existentes, rodadas nesta base.

## 3. Ferramentas automáticas

| Ferramenta | Comando | Resultado |
|---|---|---|
| bandit 1.9.4 | `bandit -r src -c pyproject.toml -ll` | **0 achados de severidade média ou alta.** 38.929 linhas varridas, 54 supressões `# nosec B608` justificadas no `pyproject.toml` (identificadores fixos; todo valor vai por `?`) |
| bandit, todos os níveis | `bandit -r src -c pyproject.toml` | 18 achados baixos, todos B101 (`assert`). Os que guardam autorização estão no N-08 |
| pip-audit 2.10.1, ambiente | `pip-audit` | `No known vulnerabilities found`. Só o próprio pacote (`olist-marketplace-ia`) fica fora, por não estar no PyPI |
| pip-audit 2.10.1, `uv.lock` | `pip-audit -r <79 pacotes exportados do uv.lock> --no-deps --disable-pip` | `No known vulnerabilities found`. A exportação lê `uv.lock` com `tomllib`, porque `uv` não está instalado nesta máquina |
| npm audit | `npm audit --package-lock-only` | `found 0 vulnerabilities`. O Painel não tem dependência de runtime: as três são de desenvolvimento (axe, fast-check, playwright) |
| gitleaks | não instalado nesta máquina | Não rodado localmente. O CI roda o binário 8.30.1 com checksum fixo (job "Varredura de segredos", `.github/workflows/ci.yml:182-207`), com a regra padrão e uma única exceção (`.gitleaks.toml:11`, chave de exemplo da AWS) |
| Varredura própria do histórico | `git log -p --all` com padrões `sk-`, `sk-ant-`, `AKIA`, `AIza`, `ghp_`, `github_pat_`, PEM e `PSEUDONIMO_CHAVE=`/`REATIVACAO_SALT=`/`OPENAI_API_KEY=` com valor | Só valores falsos de fixture: `AKIAABCDEFGHIJKLMNOP` (6), `sk-abcdefghijklmnopqrstuvwxyz0123` e variantes (5), em `tests/` e nesta pasta. Nenhum `.env` entrou no histórico: o único arquivo `.env*` adicionado é o `.env.example`, com todos os segredos vazios |
| Suítes de segurança | `pytest` em 16 arquivos (prompt injection, cofre, guardrails, revisão do Gateway e do Mascarador, Properties 2, 3, 4, 41, 44, 64 e 65, autorização, titulares, eliminação ponta a ponta, limite de taxa, log, chat, espião de envio, interruptor) | **430 passed** em 56 s |
| Sonda desta revisão | `pytest tests/integracao/test_revisao_seguranca_plataforma.py` | **53 passed** (seção 4) |

## 4. RBAC contra o contrato

**Introspecção.** As 40 operações do contrato têm rota montada e nenhuma rota fica fora do contrato. Toda operação `[seller]` usa `exigir_papel(Papel.SELLER)`, toda `[administrador]` usa `exigir_administrador`, e as `[seller, administrador]` usam `obter_principal` com `exigir_acesso_seller` ou o filtro `dono` dentro da rota. O `AutorizacaoAdminMiddleware` (`src/olist/api/autorizacao.py:44-49`) fecha os prefixos `/v1/admin`, `/v1/analise-humana`, `/v1/metricas` e `/v1/indicadores` antes do roteamento.

**Sonda na app real** (`tests/integracao/test_revisao_seguranca_plataforma.py`, novo, 53 casos). A app vem de `app_do_ambiente` em `demo`, sobre a carga sintética do Mercado, com valores plantados em `PSEUDONIMO_CHAVE`, `REATIVACAO_SALT` e `OPENAI_API_KEY`:

- toda operação, para Administrador, seller e requisição sem identidade: 401 `NAO_AUTENTICADO` sem identidade, 403 `ACESSO_NEGADO` para papel fora do `x-papeis`, e nenhum 401 ou 403 para papel permitido;
- as 11 operações `seller` com parâmetro `seller_id`: o seller `s2` que pede `seller_id=s3` recebe 403;
- nenhuma resposta, de qualquer status, traz os valores plantados nem padrão de chave de API.

Card de outro seller dá 404 (`tests/integracao/test_painel_real.py`), o que não revela a existência do recurso (ADR-004). Ação sem ator humano, aprovação em lote e canal de envio ao cliente não existem: `tests/api/test_espiao_envio.py` passa.

## 5. Controles verificados por área

| Área | O que foi verificado | Resultado |
|---|---|---|
| PII ao Gateway_LLM (Property 2, Req 21.7) | Visões sem colunas de cliente (`tests/dados/test_visoes_agentes.py`, `test_publicacao.py:104`). `customer_*` só aparece em `dados/` e no Mascarador. Os subagentes com texto de cliente (Reviews S3 e S6) passam `contem_texto_de_cliente=True` (`s3_classificador.py:468`, `s6_redator.py:518`), o que fecha o resíduo do achado 13 | Conforme |
| Pseudonimização (Property 3) | HMAC-SHA256 com `PSEUDONIMO_CHAVE` do Cofre, falha fechada, mínimo de 32 bytes. O sal do Grupo_Controle igual à `PSEUDONIMO_CHAVE` é recusado na subida (`agentes/reativacao/pipeline.py:207`, confirmado pela sonda) | Conforme. Achado 9 segue aberto (baixa) |
| `dado_sensivel` (Property 41) | O Chat_Agente força `dado_sensivel` em todo agente (`agentes/comum/chat.py:68`, `CLASSIFICACAO_DO_CHAT`): a mensagem do seller só vai a Perfil_Local ou Modo_Simulado. Isso mitiga os achados 11 e 14. A D9 está decidida para o S3 e o S6 do Reviews (Req 11.12); só a extensão ao chat depende do encarregado | Conforme |
| Prompt injection nos chats (T-01, Property 64) | Intenção por REGRA, sem LLM. As ferramentas leem só o Card do seller da requisição (`seller_id` do Principal). A mensagem vai mascarada (limite de 1.000 caracteres) só em `textos_terceiros`, num bloco `<<DADO:{id}>>` com identificador aleatório de 64 bits, e `neutralizar` troca `<<` e `>>` e tira invisíveis (`llm/delimitacao.py`). O `contexto` dos chats e do S6 do Amigão leva só números e rótulos de listas fechadas (`reviews/chat.py:425-445`, `amigao/s6_explicador.py:324-341`). Cada frase passa de novo pelos guardrails (R-14) | Conforme |
| Saída do LLM (R-13) | Esquema e guardrails no Gateway, revalidação por frase no chat e revalidação do `texto_editado` no servidor (`reviews/s7_validador.py:308`, `reativacao/acoes.py:517`). Invisíveis fora de Cf, homóglifos e `1e999` corrigidos (achados 42, 43 e 45: `padroes_pii.py:132-140`, `guardrails.py:747-769`) | Conforme |
| Política LGPD única e opt-out (Property 50) | `v_politica_contato` somente leitura. Opt-out e bloqueio sem identificação sobrevivem ao expurgo e à eliminação. Properties 50 e 65 passam | Conforme |
| Retenção (Req 47.3) | Prazos nulos (`config/global.yaml`), sem expurgo em `demo`/`sandbox`, falha fechada em `piloto` (`dados/retencao.py:394`, `verificar_prazos`) | Conforme ao `lgpd.md` 4.3. Prazos dependem do encarregado |
| Eliminação do Titular (Req 47.4) | A rota existe e está montada (fecha o achado 28). Ela anonimiza `caso_review`, `grupo_reativacao`, `reativacao_mensagem`, `opt_out` e o log em memória | **Lacuna N-01** (memória do processo) |
| Segredos (Property 44, Req 32) | `.env` no `.gitignore`, `.env.example` sem valores, `segredo_ref` de perfil restrito a `nome_segredo_llm` (fecha o achado 17), configuração com padrão de chave recusada, transporte sem a mensagem original da exceção. A sonda não achou segredo em nenhuma resposta | Conforme. Resíduo N-04 |
| SSRF (23.2) | `llm/adaptadores/transporte.py`: só `https` fora do loopback, URL sem credencial, query ou fragmento, todos os IPs resolvidos conferidos (privado, link-local, metadados da nuvem, CGNAT, IPv4 embutido em IPv6), conexão aberta no IP conferido (sem DNS rebinding), redirecionamento não seguido e corpo limitado a 4 MiB | Conforme. Informativo N-11 |
| Rate limit (Req 47.6) | Janela deslizante por `usuario_id`, nulo em `demo`/`sandbox`, falha fechada em `piloto` (`api/limite_taxa.py`). Não conta requisição sem identidade nem limita conexões SSE | Conforme ao `lgpd.md`. Achado 38 e PEND-T7 abertos |
| Interruptor `ia_habilitada` (Req 47.7) | Passo 1 do Gateway (`llm/gateway.py:347-348`), alteração registrada no log (`api/rotas/admin.py:234-245`). `tests/api/test_admin_interruptor.py` passa | Conforme |
| Log_Estruturado | Sem operação de alteração fora da retenção (`tests/observabilidade/test_log_sem_alteracao.py`). `GET /v1/log` filtra por autoria, esconde Grupo_Controle e mascara PII e `cp1_` para o seller | Conforme. Achados N-03 e N-07 |
| Front-end (T-13) | Nenhum `innerHTML`, `insertAdjacentHTML`, `eval` ou `new Function` no `Prototipo/`. Todo texto da API vira nó de texto (`Prototipo/lib/elemento.js`). Sem CORS na API, e o cabeçalho `X-Demo-Usuario` exige pré-voo, o que impede CSRF entre origens | Conforme. Achado N-10 (CSP) |
| Dependências (T-15) | `bandit` e `pip-audit` rodam no CI (`ci.yml:212-235`), o que fecha a PEND-T4 | Conforme |

## 6. Achados

Cada achado traz arquivo e linha, risco, requisito ou propriedade, correção e dono. Os pedidos de correção em código de outros donos estão na seção 8 como rascunho de issue (não abri issue).

### 6.1 Médios

**N-01. Média. A eliminação do Titular não alcança os Cards nem o registro de ações em memória.** Dono: `dev-backend`, com `arquiteto-python`. Estado: aberto (é a PEND-3 do `lgpd.md`).
- Onde: `src/olist/composicao/eliminacao.py:39-46` passa só `tabelas_duckdb(con)` e o log. O `RepositorioCardsEmMemoria` (`src/olist/nucleo/acoes.py:354-380`) e o `RepositorioAcoesEmMemoria` (`:418-420`), que guarda as ações registradas com a resposta, não entram. Os Cards `review_caso` e `reativacao_mensagem` têm `cliente_pseudo` (`contratos/esquema_card/corpo_review_caso.json`, `corpo_reativacao_mensagem.json`).
- Risco: depois de `POST /v1/admin/titulares/{p}/eliminacao`, `GET /v1/cards` e `GET /v1/cards/{id}` continuam devolvendo o pseudônimo e o texto do caso até o processo reiniciar. A resposta da eliminação diz que o Titular foi eliminado, e isso não vale para o que está em memória. Só o seller dono do caso e o Administrador veem, por isso não é alta.
- Viola: Req 47.4, Property 65 (no escopo das tabelas da Plataforma), `lgpd.md` 5.3 passo 3.
- Correção: o serviço de eliminação recebe uma porta `AnonimizavelEmMemoria` com `anonimizar(cliente_pseudo, descartavel) -> int` e a raiz de composição registra nela o repositório de Cards e o de ações. Os Cards do Titular saem do repositório (ou trocam `cliente_pseudo` e anulam o texto) e as contagens entram na resposta. Teste: eliminar e conferir que nenhuma rota devolve o pseudônimo.

**N-02. Média. O pseudônimo do caminho vai ao log de acesso do servidor.** Dono: `devops` (comando de subida), com `dev-backend`. Estado: aberto (achado 29 da Sprint 2 e PEND-5, reclassificados com evidência).
- Onde: `README.md:80` sobe com `uvicorn olist.composicao:app_do_ambiente --factory`, com o log de acesso padrão do uvicorn ligado. Ele escreve o caminho completo. Duas rotas têm `cliente_pseudo` no caminho: `POST /v1/admin/titulares/{cliente_pseudo}/eliminacao` e `GET /v1/reativacao/mensagens/{cliente_pseudo}`.
- Risco: o pseudônimo, que é dado pessoal (PR-5), fica gravado em claro fora do Log_Estruturado, sem retenção e fora da eliminação. No caso da eliminação, o log de acesso guarda justamente o pseudônimo de quem pediu para ser eliminado.
- Viola: Req 47.4, 47.11, `lgpd.md` 5.4 item 3, T-10 vetor a.
- Correção: subir com `--no-access-log`, ou instalar um filtro no logger `uvicorn.access` que troque `cp1_[0-9a-f]{32}` por `<mascarado>`. A segunda opção mantém a trilha de acesso. Teste: requisição à rota de eliminação e conferência do registro de acesso capturado.

**N-03. Média. O Log_Estruturado vive só em memória e some no reinício.** Dono da decisão: `arquiteto-python`, com `dev-backend` e o usuário. Estado: aberto (PEND-T2 do `ameacas.md`).
- Onde: `app_do_ambiente` cria `RepositorioLogEmMemoria` (ADR-008, `docs/adr/008-raiz-de-composicao.md:127`). A eliminação usa `TabelaLog.em_memoria` (`src/olist/dados/retencao.py:382-385`).
- Risco: as negativas de acesso (Req 44.9), as ações (Req 2.9, 23.5) e a reconstituição de decisões (Req 22.8) se perdem a cada reinício. Também não há cópia somente de anexação, então a lacuna do controle 5 da T-07 continua.
- Viola: Req 22.8, 47.5 (auditabilidade), T-07.
- Correção: decidir antes do `piloto` entre (a) gravar o log no Estado (ADR-006 e ADR-007), com a coluna de autoria no expurgo, e (b) cópia periódica para destino somente de anexação. Em `demo` e `sandbox` o risco fica aceito.

### 6.2 Baixos

**N-04. Baixa. `segredo_experimento_ref` aceita nomes de segredo de LLM.** Dono: `arquiteto-python` (contrato), com `dev-backend`. Estado: aberto.
- Onde: `contratos/configuracao/configuracao_agente.json:280-283` usa o `nome_segredo` genérico. `ParametrosGrupoControle` (`src/olist/agentes/reativacao/grupo_controle.py:91-92`) só confere que o nome não é vazio. A trava de `pipeline.py:207` recusa só o sal igual à `PSEUDONIMO_CHAVE`.
- Risco: `segredo_experimento_ref: OPENAI_API_KEY` passa. A chave do provedor vira sal, e o `segredo_id` (`grupo_controle.py:139-142`, 48 bits de HMAC) vai à tabela `grupo_reativacao`. Não revela a chave, mas mistura dois segredos de finalidades diferentes.
- Viola: Req 32.1, a separação de segredos do `.env.example`.
- Correção: `$defs/nome_segredo_experimento` com `^(REATIVACAO_SALT|OLIST_EXPERIMENTO_[A-Z0-9_]{1,40})$`, e o Cofre do Grupo_Controle recusa os nomes de `nome_segredo_llm`.

**N-05. Baixa. As caixas de sinais crescem sem limite.** Dono: `dev-backend`. Estado: aberto.
- Onde: `CaixaDeSinaisDetector` (`src/olist/agentes/reviews/sinais_contexto.py:39-55`) e `CaixaDeSinais` da Reativação (`src/olist/agentes/reativacao/pipeline.py:138-161`) guardam todo sinal recebido numa lista, durante toda a vida do processo. `notas_do_caso` percorre a lista inteira a cada Card.
- Risco: cada análise do Amigão pode emitir `risco_logistico_alto`. Um seller autenticado, dentro do limite de taxa, faz a memória e o custo de montar o Card crescerem de forma linear. A severidade é baixa porque o rate limit e o tamanho pequeno de cada sinal limitam o efeito.
- Viola: T-03 (disponibilidade).
- Correção: `deque(maxlen=...)` com o limite na configuração e deduplicação pela chave do sinal (seller, categoria e Data_Referencia).

**N-06. Baixa. A ativação de perfil roda o teste de conexão segurando a trava.** Dono: `dev-backend`. Estado: aberto.
- Onde: `criar` e `atualizar` (`src/olist/nucleo/configuracao/console_admin.py:270-310`) chamam `_gravar` (`:347`), que chama `_checar_ativacao` (`:380`) e `_testar` (`:394-403`), que abre rede sob `self._trava`. `perfil_ativo` (`:251-261`), consultado pelo Gateway_LLM em toda chamada, espera a mesma trava. O `testar` avulso (`:312-330`) já roda fora da trava.
- Risco: uma ativação com provedor lento trava todas as chamadas de LLM pelo tempo do timeout. Só o Administrador dispara isso.
- Viola: Req 34.6 (o Gateway não espera teste lento, conforme o próprio docstring de `testar`).
- Correção: repetir o padrão de `testar`: copiar o perfil sob a trava, testar fora dela e gravar sob a trava só se o perfil vigente não mudou.

**N-07. Baixa. Identificadores de 32 hexadecimais ficam visíveis ao seller em `GET /v1/log`.** Dono: `dev-backend`. Estado: aberto.
- Onde: `src/olist/api/rotas/log.py:70` tira a categoria `identificador` dos padrões aplicados, e `_PSEUDONIMO` (`:71`) só cobre `cp1_`.
- Risco: `order_id` e qualquer valor gravado sob chave isenta (`chaves_isentas`) saem em claro para o seller. Hoje são ids das próprias requisições do seller, e o `order_id` é identificador operacional aceito (achado 4). O resíduo é um `customer_id` gravado por engano sob chave isenta, que sairia sem máscara.
- Viola: Req 22.15, 38.9 (na leitura de que o seller vê só o necessário).
- Correção: para o seller, mascarar todo 32-hex, menos os campos de uma lista fechada (`order_id`, `card_id`), como o SSE já faz com `CHAVES_ISENTAS_DO_CARD`.

**N-08. Baixa. `assert` guarda o escopo do seller em código de produção (bandit B101).** Dono: `dev-backend`. Estado: aberto.
- Onde: `src/olist/api/rotas/cards.py:95`, `src/olist/api/rotas/stream.py:269` e `src/olist/api/rotas/amigao.py:170`, mais 15 `assert` fora da API.
- Risco: com `python -O` o `assert` some. Em `cards.py`, um `Principal` seller sem `seller_id` (bug de um autenticador futuro, como o OIDC) leria `dono = None`, que é a visão do Administrador, e veria Card de qualquer seller. O `Principal` (`src/olist/api/identidade.py:47-52`) não garante o invariante. Em `stream.py` a falha é fechada (a `Visibilidade` não aceita nada).
- Viola: Req 44.11, T-04.
- Correção: trocar o `assert` por `raise ErroApi(CodigoErro.ACESSO_NEGADO, ...)`, como em `reviews.py:173-174`, ou validar em `Principal.__post_init__` que papel `seller` exige `seller_id`.

**N-09. Baixa. Os textos Plan, Do, Check e Act deixam passar nome de pessoa e endereço abreviado.** Dono: `dev-backend` (PDCA), com `engenheiro-ia` (padrões). Estado: aberto.
- Onde: `_tem_pii` (`src/olist/observabilidade/pdca.py:239-240`, usado em `:673` e `:697`) usa só `categorias_de_pii`, que não detecta nome. Sondado: `"Falei com Maria da Silva Souza sobre o caso"` e `"cliente mora na R. Augusta 500"` passam sem `pii_no_texto`. `"Rua das Flores 123"` e e-mail são recusados.
- Risco: o Administrador grava nome ou endereço de cliente no checkpoint, que fica sem expurgo enquanto o prazo é `<definir>` (`lgpd.md` 4.2, `pdca_checkpoint`).
- Viola: Req 47.3 (minimização) e a premissa PD-P10.
- Correção: aceitar `r\.` e `r ` como abreviação de rua no padrão `endereco`. Para nomes, aplicar as listas e as pistas do Mascarador (`agentes/comum/nomes_pt_br.py`) na composição do PDCA, ou mostrar no Console o aviso "não escreva nome nem endereço de cliente".

**N-10. Baixa. Sem CSP nem `nosniff` na entrega do Painel e sem modelo de PR com a linha "Ameaças".** Dono: `devops`, com `dev-backend`. Estado: aberto (PEND-T3 e PEND-T5).
- Onde: `Prototipo/index.html` não tem `Content-Security-Policy`, e `.github/` não tem `pull_request_template.md`.
- Risco: sem `innerHTML`, o risco de XSS é baixo. A CSP é a segunda barreira se um componente novo errar. Sem o modelo de PR, a revisão de ameaças por mudança de contrato (Req 47.13) depende de memória.
- Correção: `<meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'">` (o `frame-ancestors` só vale em cabeçalho) e o arquivo de modelo de PR com a linha da seção 7 do `ameacas.md`.

### 6.3 Informativos

**N-11. Informativa. O teste de conexão serve de sonda de rede para o Administrador.** O perfil não local aceita qualquer host público e qualquer porta, e o motivo e a latência do resultado distinguem porta aberta de fechada. O SSRF para rede interna e metadados está bloqueado (`transporte.py:164-213`). O risco fica aceito, porque só o Administrador cadastra perfil e o resultado não devolve corpo nem cabeçalho.

**N-12. Informativa. Valores falsos `sk-...` de fixture fora da exceção do gitleaks.** `tests/llm/test_cofre.py:72,137`, `tests/frontend/axe/config-navegador.mjs:195`. A regra padrão do gitleaks não os reconhece como chave da OpenAI, e o job do CI passa. Se uma versão futura da regra passar a reconhecê-los, a exceção entra no `.gitleaks.toml` pelo valor exato.

### 6.4 Achados herdados da Sprint 2

Estado conforme o reteste da Sprint 2 (`seguranca-sprint-2.md`, "Situação dos 41 achados"), atualizado onde esta revisão reverificou. **C** corrigido, **R** risco aceito, **A** aberto.

| Nº | Sev. | Antes | Agora | Evidência desta revisão |
|---|---|---|---|---|
| 13 | Alta | CP | **C** | S3 e S6 do Reviews passam `contem_texto_de_cliente=True`; o chat força `dado_sensivel` |
| 42 | Alta | A | **C** | Invisíveis fora de Cf em `padroes_pii.py:132-140`, usados por guardrails, Mascarador e `neutralizar`. A suíte do Gateway não tem mais `xfail` |
| 43 | Média | A | **C** | Mesma lista de invisíveis no Mascarador e padrão de 32 hexadecimais com hífen (`padroes_pii.py`, `identificador`) |
| 45 | Baixa | A | **C** | `parse_float` com `math.isfinite` (`guardrails.py:747-769`) |
| 17 | Média | A | **C** | `nome_segredo_llm` no contrato e no `CofreLLM` (`llm/cofre.py:36`). Resíduo no N-04 |
| 28 | Média | A | **CP** | Serviço montado (`composicao/eliminacao.py`). Resíduo no N-01 |
| 29 | Média | A | **A** | Virou o N-02 |
| 11, 14 | Média | A | **R** até a D9 | Chat só em Perfil_Local (`CLASSIFICACAO_DO_CHAT`) |
| 16 | Média | A | **R** | Os `contexto` revistos só têm números e rótulos fechados. Reabrir se um `contexto` passar a levar texto livre |
| 25 | Baixa | CP | **C** | Corpo da resposta limitado a 4 MiB no transporte (`transporte.py:38`) |
| 4 | Média | A | A | `order_id` e `review_id` ao LLM. Decisão do encarregado (seção 7) |
| 15 | Média | A | A | O Gateway ainda não varre PII na entrada (`llm/gateway.py` sem `categorias_de_pii`). Depende de cada chamador mascarar |
| 30 | Média | A | não reverificado | `padrao_recorrente` com texto livre sem limite |
| 38 | Média | A | A | Sem limite de conexões SSE (`api/rotas/stream.py`) |
| 9 | Baixa | A | A | Chave de pseudônimo sem checagem de entropia (`agentes/comum/pseudonimo.py:83-87`) |
| 10, 20 | Baixa | A | não reverificado | Geradores de nome e corpus adversarial (`qa-testes`) |
| 18, 21, 22, 31, 34, 39, 40 | Baixa ou média | A | não reverificado | Sem mudança conhecida. Ficam com os donos da Sprint 2 |
| 37, 41 | Média, baixa | R | R | Autenticação simulada e `admin-demo` só em `demo` e `sandbox` (ADR-004). Condição para sair de `demo` |

### 6.5 Ameaças do `ameacas.md` reclassificadas com evidência (seção 7, item 4)

| Ameaça | Severidade no 3.9 | Residual agora | Motivo |
|---|---|---|---|
| T-01 Prompt injection | Alta | Baixa | Delimitação com id aleatório, `neutralizar`, intenção por REGRA, ferramentas só de leitura do Card do seller, guardrails por frase |
| T-02 Saída do LLM vira ação | Alta | Baixa | Ação só por ator humano com `acoes_permitidas` do servidor, sem canal de envio |
| T-03 Abuso de volume | Média | Média | Rate limit nulo em `demo`, sem limite de SSE nem de 401 (achado 38, PEND-T7, N-05) |
| T-04 Rota de outro papel ou seller | Alta | Baixa | Sonda das 40 operações e das 11 com escopo. Resíduo N-08 |
| T-05 Identidade falsificada | Alta | Aceita em `demo` | `X-Demo-Usuario` é forjável por definição. A subida recusa `piloto` sem OIDC (ADR-004) |
| T-07 Adulteração do log | Alta | Média | Sem rota de escrita nem operação de alteração. Log em memória (N-03) |
| T-08 Segredo exposto | Alta | Baixa | Ferramentas e sonda sem achado. Resíduo N-04 |
| T-10 Re-identificação | Alta | Média | `order_id` liga ao dataset (decisão do encarregado) e N-02 |
| T-11 PII ao Gateway | Alta | Baixa | Property 2, chat em `dado_sensivel`, visões sem coluna de cliente. Achado 15 aberto |
| T-13 XSS no Painel | Média | Baixa | Sem `innerHTML`. N-10 |
| T-15 Dependência vulnerável | Média | Baixa | `bandit`, `pip-audit` e `npm audit` sem achado, os dois primeiros no CI |
| T-16 Eliminação incompleta | Média | Média | N-01 |

T-06, T-09, T-12 e T-14 não mudaram de classificação. Esta revisão não os sondou além das suítes existentes.

## 7. O que depende do encarregado de dados da Olist

Nenhum item abaixo foi decidido pelo time. Todos repetem ou ampliam o `lgpd.md` (seções 0.2, 3.1, 10 e 10.1).

1. **Bases legais** de F-01 a F-09 e o teste de legítimo interesse de F-03, F-05 e F-06 (`lgpd.md` 3.1).
2. **Fonte do consentimento real** da Reativação (F-04). No sandbox o Opt_In é sintético (PR-4).
3. **Prazos de retenção** de todas as tabelas de `retencao_dias`, os dois prazos do log (com e sem Titular) e o destino de `pdca_checkpoint`, `indicador_snapshot` e `config_versao` (PR-6).
4. **Bloqueio de opt-out sem prazo** e se o hash do pseudônimo anterior continua sendo dado pessoal (`lgpd.md` 4.4 e 5.4 item 6).
5. **`order_id` depois da eliminação.** O `order_id` some de `caso_review`, mas a Base_Carga liga o pedido ao mesmo pseudônimo nas visões, porque a ponte vem do dataset. O teste `tests/integracao/test_order_id_ponta_a_ponta.py:590` registra o fato como `xfail(strict=True)`, com a `seguranca-lgpd` como dona da decisão. Opções em `lgpd.md` 5.4 item 1 (PEND-4).
6. **`order_id` e `review_id` ao provedor de LLM** (achado 4).
7. **D9: extensão ao chat.** A D9 está decidida para o S3 e o S6 do Reviews (Req 11.12). Só a extensão ao Chat_Agente depende do encarregado: hoje o chat é sempre `dado_sensivel`, e se o encarregado aceitar perfil externo com aviso, a mudança é uma constante (`CLASSIFICACAO_DO_CHAT`).
8. **Dado sensível incidental** no texto de avaliação, tratado hoje só em Perfil_Local.
9. **Limiar de amostra mínima** (`limites.amostra_minima = 30`) da supressão de métricas e indicadores.
10. **Seller pessoa física (MEI)** e a supressão dos indicadores de seller se eles chegarem a um seller.
11. **RIPD e transferência internacional** antes de qualquer Perfil_LLM não local em `piloto`: bloco `ripd` do `lgpd.md` 8.2, mecanismo do art. 33 e retenção no provedor.
12. **Incidentes:** responsável, canal e prazo de comunicação (`lgpd.md` 6.1) e o exercício de mesa antes do piloto (6.5).
13. **Atendimento ao Titular:** canal, prazo do art. 19, ferramenta para calcular o pseudônimo sem expor a chave (PEND-1) e se o acesso e a portabilidade precisam de rota.
14. **Política de backup** do Estado e dos logs (`lgpd.md` 5.4 item 4).
15. **Crianças e adolescentes:** o dataset não tem idade.

## 8. Pedidos de correção a outros donos (rascunho de issue)

Não abri as issues. O `scrum-master` decide quando abrir. Todas levam a label `spec:principal` e citam esta revisão.

### Issue 1. Incorporada na Issue 3 (N-01)

- A eliminação do Titular nos Cards e nas ações em memória (`src/olist/composicao/eliminacao.py:39-46`, `src/olist/nucleo/acoes.py:354` e `:418`) passou para a Issue 3, por decisão do `arquiteto-python`: com `card_estado` e `acao_registrada` no Estado, a anonimização alcança as duas tabelas sem porta em memória.

### Issue 2. Log de acesso do servidor sem o `cliente_pseudo` (N-02)

- Dono: `devops`, com `dev-backend`. Revisão: `seguranca-lgpd`.
- Corpo: o comando de subida (`README.md:80`) usa o log de acesso padrão do uvicorn, que grava o caminho completo de `/v1/admin/titulares/{cliente_pseudo}/eliminacao` e de `/v1/reativacao/mensagens/{cliente_pseudo}`. Instalar um filtro no logger `uvicorn.access` que troque `cp1_[0-9a-f]{32}` por `<mascarado>`, ou subir com `--no-access-log`, e documentar no README. Critério de aceite: teste que faz a requisição e confere o registro de acesso capturado. Req 47.4, 47.11, PEND-5, achado 29 da Sprint 2. Condição para `piloto`.

### Issue 3. Migrar `log_estruturado`, `card_estado` e `acao_registrada` para o Estado antes do piloto (N-01, N-03, DT-14)

- Dono: `dev-backend`, com `arquiteto-python`. Revisão: `seguranca-lgpd`, `qa-testes`.
- Decisão do `arquiteto-python`: a migração é condição de entrada no `piloto`. Esta issue junta N-01, N-03 e DT-14.
- Corpo: o Log_Estruturado é `RepositorioLogEmMemoria` (ADR-008) e se perde no reinício, junto com as negativas de acesso, as ações e a trilha das decisões. Os Cards e as ações também vivem só em memória, fora do alcance da eliminação do Titular. Migrar `log_estruturado`, `card_estado` e `acao_registrada` para o Estado conforme ADR-006 e ADR-007, antes do piloto, com a coluna de autoria no expurgo e as três tabelas na anonimização do Titular. Critério de aceite: depois de reiniciar, o log, os Cards e as ações continuam lá; depois da eliminação, nenhuma rota e nenhuma das três tabelas devolve o pseudônimo, e a resposta conta os Cards e as ações. Req 22.8, 47.4, 47.5, Property 65, PEND-3 do `lgpd.md`, PEND-T2 do `ameacas.md`.

### Issue 4. `segredo_experimento_ref` restrito ao segredo do experimento (N-04)

- Dono: `arquiteto-python` (contrato), com `dev-backend`.
- Corpo: `contratos/configuracao/configuracao_agente.json:280-283` aceita qualquer `nome_segredo`, inclusive `OPENAI_API_KEY`. Criar `$defs/nome_segredo_experimento` (`^(REATIVACAO_SALT|OLIST_EXPERIMENTO_[A-Z0-9_]{1,40})$`), usá-lo no campo e recusar no Cofre do Grupo_Controle os nomes de `nome_segredo_llm`. Acrescentar exemplo inválido em `contratos/_exemplos_invalidos`. Req 32.1.

### Issue 5. Limite nas caixas de sinais do Detector e da Reativação (N-05)

- Dono: `dev-backend`.
- Corpo: `CaixaDeSinaisDetector` (`src/olist/agentes/reviews/sinais_contexto.py:39-55`) e `CaixaDeSinais` (`src/olist/agentes/reativacao/pipeline.py:138-161`) guardam todo sinal numa lista sem limite. Trocar por `deque(maxlen=...)`, com o limite como Parametro_Calibravel, e deduplicar pela chave do sinal. Teste: N+1 sinais mantêm no máximo N. T-03.

### Issue 6. Ativação de perfil testa a conexão fora da trava (N-06)

- Dono: `dev-backend`.
- Corpo: `criar` e `atualizar` do Console_Admin (`src/olist/nucleo/configuracao/console_admin.py:270-310`) chamam o teste de conexão sob `self._trava`, e `perfil_ativo` (`:251`), lido pelo Gateway em toda chamada, espera. Aplicar o mesmo padrão do `testar` (`:312-330`): copiar sob a trava, testar fora e gravar só se o perfil vigente não mudou. Teste: com um testador que bloqueia, `perfil_ativo` responde. Req 34.6.

### Issue 7. `GET /v1/log` mascara 32 hexadecimais para o seller (N-07)

- Dono: `dev-backend`.
- Corpo: `src/olist/api/rotas/log.py:70` tira a categoria `identificador` dos padrões. Para o seller, mascarar todo 32-hex fora de uma lista fechada de campos (`order_id`, `card_id`), como `CHAVES_ISENTAS_DO_CARD` do SSE. Teste: entrada com `customer_id` sob chave isenta sai mascarada para o seller e inteira para o Administrador. Req 22.15.

### Issue 8. Trocar `assert` de autorização por erro explícito (N-08)

- Dono: `dev-backend`.
- Corpo: `src/olist/api/rotas/cards.py:95`, `stream.py:269` e `amigao.py:170` usam `assert` (bandit B101), que some com `python -O`. Em `cards.py`, seller sem `seller_id` leria como Administrador. Levantar `ErroApi(ACESSO_NEGADO)` como em `reviews.py:173-174`, ou validar em `Principal.__post_init__` que papel `seller` exige `seller_id`. Teste: `Principal(papel=seller, seller_id=None)` recebe 403 em `GET /v1/cards/{id}`. Req 44.11.

### Issue 9. PII de nome e endereço abreviado nos textos do PDCA (N-09)

- Dono: `dev-backend`, com `engenheiro-ia`.
- Corpo: `_tem_pii` (`src/olist/observabilidade/pdca.py:239-240`) não detecta nome de pessoa nem `R. Augusta 500`. Acrescentar a abreviação de rua ao padrão `endereco` (`padroes_pii.py`) e aplicar as regras de nome do Mascarador na composição do PDCA, ou registrar a decisão de mostrar um aviso no Console. Teste de exemplo com os dois textos. Req 47.3.

### Issue 10. CSP do Painel e modelo de PR com "Ameaças" (N-10)

- Dono: `devops`, com `dev-backend` e `dev-frontend`.
- Corpo: acrescentar a CSP restritiva ao `Prototipo/index.html` (e como cabeçalho, se o Painel passar a ser servido pela API) e criar `.github/pull_request_template.md` com a linha "Ameaças" da seção 7 do `ameacas.md`. Rodar o axe e os testes do front depois da CSP. PEND-T3, PEND-T5, Req 47.13.

## 9. Limitações desta revisão

- `gitleaks` não está instalado nesta máquina. A varredura local foi feita por padrões próprios. O CI roda o gitleaks em toda branch.
- `uv` não está instalado. O `pip-audit` rodou sobre o ambiente virtual da 18.1 e sobre a lista exportada do `uv.lock`, e os dois deram o mesmo resultado.
- O N-01 vem da leitura da assinatura do serviço, que não recebe os repositórios em memória. Não montei uma eliminação ponta a ponta com Cards.
- O N-02 vem do comportamento padrão do uvicorn e do comando do README. Não subi o servidor.
- Os achados herdados marcados "não reverificado" mantêm o estado do reteste da Sprint 2.
- A sonda de RBAC usa a carga sintética do Mercado. Rotas que respondem 404 ou 400 com os parâmetros sintéticos (`x1`) passam pela autorização, mas não pela leitura de um recurso real.
