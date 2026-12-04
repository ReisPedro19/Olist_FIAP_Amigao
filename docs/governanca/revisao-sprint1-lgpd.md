# Revisão de segurança e LGPD: Sprint 1 (dados, visões, protótipo)

Revisor: `seguranca-lgpd`. Revisão somente leitura: nenhum código foi alterado.
Base: `main` em `e2930be`. Branches empilhadas, então cada uma contém as anteriores.

| Item | Branch revisada (HEAD) |
|---|---|
| 4.7 pseudonimização e sintéticos | `task/principal-4.7-*` (`b8dfd76`) |
| 5.2 repositório e visões | `task/principal-5.2-*` (`7cb98ac`) |
| 5.3 política de contato e opt-out | `task/principal-5.3-*` (`3d9d47e`) |
| 6.1 exemplos mascarados | `task/principal-6.1-*` (`69bd3b7`) |
| Protótipo (views, componentes) | `task/principal-6.5-*` (`e2b1def`), que inclui 6.1 a 6.4 e as `fe-*` |

Requisitos de referência: Req 11, 21, 23, 32, 35; Properties 2, 3, 4, 44, 50; R-08, R-09, R-13.

## Veredito

**Reprovado**, por um achado alto que bloqueia o merge da 6.1 (e, por empilhamento, de 6.2 a 6.5).
As tarefas 4.7, 5.2, 5.3 e as views do protótipo podem entrar, com as ressalvas listadas em "O que bloqueia".

## Método e limites

- Leitura de `src/olist/dados/**`, `scripts/extrair_exemplos.py`, `config/`, `.env.example`, `.gitignore`, `Prototipo/**` e contratos.
- Varredura de segredos em todos os 141 commits (todas as refs) por padrões de chave (OpenAI `sk-`, AWS `AKIA`, GitHub `ghp_`, Slack, chave privada PEM, Google `AIza`) e por atribuições `chave/senha/token/salt = "valor"`. Também verifiquei se algum arquivo `.env`, `.pem`, `.key` ou `.duckdb` já foi adicionado. Resultado: nenhum segredo e nenhum desses arquivos. O `gitleaks` não está instalado aqui; o CI o roda sobre o histórico (`ci.yml:146`).
- `bandit -r src scripts` (uvx): 17 médios (todos B608), 7 baixos (B101), 0 altos.
- `pip-audit` sobre o `uv.lock` da 6.5: nenhuma vulnerabilidade conhecida.
- Teste de reversão dos pseudônimos de exemplo contra o `Database_Olist` (achado A1/M2). Só contagens foram registradas, nenhum registro foi copiado.
- Não avaliei o Mascarador_PII, o Gateway_LLM nem o Serviço de Ações, porque ainda não existem nas branches.

## Achados

### Alta

**A1. O Card aceita um `customer_unique_id` bruto como `cliente_pseudo`; os exemplos da 6.1 saem sem o prefixo `cp1_`**
- Onde: `contratos/esquema_card/comum.json:79` (`"pattern": "^[0-9a-f]+$"`) na `main`. A descrição na linha 80 diz o contrário: "prefixo `cp1_`... Um customer_unique_id bruto de 32 hexadecimais não casa". `scripts/extrair_exemplos.py:94-101` (`pseudonimo_no_card` remove o `cp1_`) e `Prototipo/dados/exemplo.json` (os 6 `cliente_pseudo` são 32 hex puros; nenhum tem `cp1_`).
- Risco: um id bruto do dataset tem exatamente 32 hex. O JSON Schema do Card passa a validá-lo, então a defesa de schema contra vazamento de identificador (F6, FE Req 24.4) não existe. `contratos/comum.json` (sinais) exige `cp1_`, o que cria dois contratos divergentes para o mesmo campo.
- Violado: Req 11.2, 11.10, 21.5; Property 3 (e o invariante F6).
- Correção: no `esquema_card/comum.json`, usar `^cp1_[0-9a-f]{32}$` (igual a `contratos/comum.json`), regenerar `exemplo.json` com o prefixo, remover `pseudonimo_no_card` e adicionar um teste que rejeita 32 hex sem prefixo no Card. Dono: `arquiteto-python` (contrato) e `engenheiro-dados` (script). Já existe uma branch local `task/contratos-alinhar-cliente-pseudo-e-cancelar-preco`, não enviada ao remoto, com mudanças ainda sem commit em `wt/contratos-fix`. Não toquei nela.

### Média

**M1. Texto livre da avaliação chega a qualquer leitura do agente Reviews, sem máscara e sem barreira**
- Onde: `src/olist/dados/sql/visoes_reviews.sql:121-132` (`review_comment_title`, `review_comment_message`); `visoes.py:41-46` (a visão está em `reviews_alertas`); `repositorio.py:163-166` (`colunas=None` devolve todas as colunas).
- Risco: o comentário sem máscara fica a um `ler("v_reviews_avaliacao")` de qualquer subagente de Reviews e do caminho do Gateway_LLM. No `Database_Olist`, 42.687 de 99.224 avaliações têm texto, e uma regex simples já acha URL (2), telefone (2) e sequência de 11 dígitos (1). Nomes e endereços (Req 11.9) não são detectáveis por regex. O comentário no SQL diz "só o Mascarador_PII lê", mas nada no código impõe isso.
- Violado: Req 11.8, 11.9, 21.2, 21.7; Property 2.
- Correção: no repositório, exigir pedido explícito das colunas de texto livre (omitidas por padrão) e permitir a leitura só para o papel `mascarador` (parâmetro do construtor ou classe separada). Adicionar teste: `ler("v_reviews_avaliacao")` sem colunas não traz texto. O teste de Property 2 do Gateway_LLM deve entrar na Sprint 4.
- Bloqueio: não bloqueia a 5.2. É condição para fechar a Sprint 4.

**M2. Pseudônimos de exemplo são reversíveis, e o `exemplo.json` afirma o contrário**
- Onde: `scripts/extrair_exemplos.py:60-61` (chave constante pública), `:88-91` e `:104-106` (HMAC de `customer_unique_id` e `order_id`); `exemplo.json` `meta.pseudonimizacao`; docstring `:15-22` ("não ligam a nenhum dado real").
- Risco: `customer_unique_id` e `order_id` são públicos no dataset de origem. Calculei o HMAC com a chave pública sobre o `olist_customers_dataset.csv` e o `olist_orders_dataset.csv`: reverti 6 de 6 `cliente_pseudo` e 3 de 3 `order_id`. Na prática o protótipo publica ids reversíveis por força bruta de 96 mil entradas. O dataset já é público e anonimizado pela Olist, então o dano é baixo. O problema é a afirmação de privacidade, que é falsa, e o precedente para os dados do piloto.
- Violado: Req 38.3, 45.3; R-09 (intenção).
- Correção: gerar os aliases pelo ordinal (`cliente_001`, `ped_001`, como já é feito para `seller_001`), derivando o hex do ordinal com um sal fixo de exemplo, sem usar nenhum id do dataset. Isso mantém os bytes determinísticos e elimina a constante `CHAVE_EXEMPLOS` e o `gitleaks:allow`. Se mantiver o HMAC, corrigir o texto de `meta.pseudonimizacao` e da docstring.

**M3. Opt-out some silenciosamente se a chave de pseudonimização mudar**
- Onde: `sql/politica_contato.sql:7-12` (`opt_out` guarda só `cliente_pseudo`), `:36-51` (a visão une `opt_out` a `sinteticos_optin`); `sinteticos.py:375-378` (recria `cliente_pseudonimo` e `sinteticos_*` a cada carga com a chave atual).
- Risco: ao trocar a `PSEUDONIMO_CHAVE`, os pseudônimos novos não casam com as linhas antigas de `opt_out`. O cliente que pediu opt-out volta com `opt_in = true` (70% dos sintéticos). É o único controle contra contato indevido (Req 21.4). O teste `test_opt_out_sobrevive_a_nova_carga` cobre só recarga com a mesma chave. O estado também fica no mesmo `.duckdb` que é descartável (`.gitignore`, que cita Req 28.2): apagar o arquivo apaga todos os opt-outs.
- Violado: Req 21.4, 23.1; Property 50.
- Correção: guardar o estado da Plataforma (`opt_out`, `caso_review`) em um banco separado do analítico, e registrar a versão da chave junto de cada opt-out (ou falhar a carga quando existir `opt_out` com pseudônimos que não casam com a ponte). Adicionar teste com chave trocada. Decisão de arquitetura: `arquiteto-python`.
- Bloqueio: não bloqueia 5.3. É condição antes do Serviço de Ações gravar opt-out reais (Sprint 4).

**M4. `v_politica_contato` pode ser lida como "autorizado" com Opt_In vencido ou ausente**
- Onde: `sql/politica_contato.sql:41-42` e `:4-5` (a validade não é aplicada na visão).
- Risco: `opt_in = true` com `opt_in_validade` já passada. Um consumidor que esquecer de comparar com a Data_Referencia autoriza contato com consentimento vencido. Cliente sem linha na visão é "sem Opt_In", e essa regra de falha fechada não está escrita em lugar nenhum.
- Violado: Req 21.3; Property 50.
- Correção: expor uma macro de tabela com a Data_Referencia (mesmo padrão de `v_rota_p95`), por exemplo `v_politica_contato_em(?)`, que devolve `opt_in_valido`. Documentar que ausência de linha é bloqueio.

**M5. `caso_review` é criada pela carga, com esquema sem restrições**
- Onde: `sql/politica_contato.sql:14-28`.
- Risco: a tabela pertence ao Serviço de Ações (`dev-backend`). Com `CREATE TABLE IF NOT EXISTS`, o esquema da carga prevalece sobre o do dono e a divergência passa sem erro. Não há chave primária nem `NOT NULL` em `id`, `cliente_pseudo` e `estado`. A tabela guarda `cliente_pseudo` e `order_id` juntos, e é estado da Plataforma dentro do banco regenerável (ver M3).
- Violado: Req 21.5 (visões mínimas), regra de donos do `time-agil.md`.
- Correção: o `dev-backend` cria `caso_review` por migração própria. Se a visão precisar existir antes, a carga cria uma tabela temporária de teste fora do banco de produção, ou a visão trata a ausência da tabela.

**M6. Ponte cliente real ↔ pseudônimo e dados brutos no mesmo arquivo que os agentes abrem; `order_id` bruto convive com `cliente_pseudo`**
- Onde: `sinteticos.py:75-76` e `:375-378` (`cliente_pseudonimo` guarda `customer_unique_id` e `cliente_pseudo`); `repositorio.py:125-132` (aceita uma conexão já aberta, sem `read_only`); `sql/visoes_reviews.sql:96-107` (`order_id` + `cliente_pseudo` + `uf_destino` + timestamps); `visoes_mercado.sql`, `visoes_amigao.sql` (`order_id` bruto).
- Risco: o isolamento por visão vale só no código. Quem recebe a conexão lê `customers` (CEP, cidade) e a ponte. Além disso, `order_id` é público no dataset, e quem vê `order_id` e `cliente_pseudo` juntos (Card, log, resposta de API) recupera o `customer_unique_id` real pelo `orders.csv`. Isso desfaz a pseudonimização. O protótipo já pseudonimiza `order_id` (`ped_...`), então a decisão para a Plataforma está em aberto.
- Violado: Req 21.5, 21.6; R-09.
- Correção: (a) o `RepositorioDuckDB` só aceita caminho e abre `read_only`, ou recebe uma conexão só para teste; (b) a ponte e as tabelas brutas ficam fora do arquivo que os agentes abrem, ou a ponte é descartada depois de gravar os sintéticos; (c) o `arquiteto-python` e o encarregado decidem se `order_id` sai em claro nos Cards e logs. Premissa a registrar até lá.
- Bloqueio: não bloqueia 5.2. A decisão (c) precisa existir antes da Sprint 4.

### Baixa

**B1. A chave de pseudonimização aceita valores fracos**
`src/olist/dados/pseudonimo.py:78-95`: só confere comprimento ≥ 32 bytes. Passa `"a"*32`, e os testes usam esse tipo de valor (`tests/dados/test_sinteticos.py:283`). Também não há identificador de versão da chave. Correção: rejeitar chave com poucos caracteres distintos (ou exigir hex de 64 caracteres, como o `.env.example` orienta) e guardar um `chave_id` não secreto.

**B2. Protótipo sem CSP e sem lista de esquemas para `href`**
Onde: `Prototipo/index.html` (nenhum `Content-Security-Policy`), `lib/elemento.js:50` (`setAttribute` com qualquer nome de atributo, inclusive `on*`), `components/botao.js:93-99`, `card.js:127` e `:175`, `lista.js:48` (aceitam `href` sem validar). Hoje todos os chamadores passam rotas estáticas (`#/...`), então não há exploração. Correção: em `normalizar`, recusar atributos `on*` e `style` vindos de dados, aceitar `href` só com `#`, caminho relativo ou `https:`, e adicionar `<meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none'">` (testar com as fontes e o sprite locais). Dono: `dev-frontend`.

**B3. `Database_Olist/` está versionado no Git**
Decisão registrada do usuário (`.gitignore`). O conjunto traz CEP (prefixo) e cidade do cliente e o texto livre de 42.687 avaliações, que podem conter nomes. É anonimizado pela Olist, mas é dado pessoal de terceiros pela regra do projeto. Premissa a levar ao encarregado: base legal e licença de redistribuição do dataset (confirmar a licença na fonte). Se o repositório virar público, rever a decisão.

**B4. Ferramentas de segurança fora do CI**
`bandit` não está no CI nem no pre-commit. Os 17 B608 são falsos positivos (f-strings só com constantes do módulo ou nomes conferidos contra lista fechada, como `repositorio.py:88-92` e `:171`), e os 7 B101 são `assert` de tipo (`sinteticos.py:447`, `qualidade.py:171-173`, entre outros). Correção: adicionar `bandit` com `# nosec B608` justificado (ou `[tool.bandit]` no `pyproject.toml`) e `pip-audit` no CI. Dono: `devops`.

**B5. Opt_In e canal são sintéticos**
`config/sinteticos.yaml` (`percentual_com_optin: 70`) não é consentimento real. Já está marcado como PROVISÓRIO. Registrar como premissa nos relatórios e no protótipo: nenhuma conclusão de conformidade vale para consentimento de verdade (D5/D6, encarregado).

## O que está correto (verificado)

- **Pseudonimização (4.7):** HMAC-SHA256 com chave só do ambiente (`pseudonimo.py:78-95`), prefixo `cp1_`, 128 bits, mensagem de erro sem o valor da chave. `balde()` usa o pseudônimo, não o id. `ler_config` usa `yaml.safe_load` (`sinteticos.py:276`). Cada tabela sintética tem `origem = 'sintetico'` com `CHECK`.
- **Visões (5.2):** nenhuma expõe `customer_id`, `customer_unique_id`, CEP ou cidade (`test_nenhuma_visao_expoe_identificador_de_cliente`). `uf_destino` vem de `customer_state` e só alimenta Rota e Mercado, como pedem Req 6.1 e 16.4, e não vem com outro dado do cliente. `v_reativacao_*` não tem `review_score` nem texto livre. `ErroAcessoVisao` bloqueia visão de outro agente e coluna fora do esquema. Valores de filtro são parametrizados, e identificadores passam por `_ident` depois de conferidos contra o esquema real.
- **Política de contato (5.3):** `opt_out` tem `CHECK` em `origem` (`cliente`, `tom_agressivo`) e `responsavel NOT NULL`. A visão aplica o opt-out sobre o `opt_in` e cobre também clientes que só existem em `opt_out` ou em caso aberto. É somente leitura para os agentes.
- **Exemplos (6.1):** `exemplo.json` não tem e-mail, URL, CPF, telefone, CEP, cidade nem nome. Nenhum dos 6 `cliente_pseudo` coincide com id bruto do dataset. `seller_id` virou alias. A única mensagem de cliente é sintética. O script confere PII e ids brutos antes de gravar.
- **XSS no protótipo:** nenhum uso de `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `eval`, `new Function`, `srcdoc` em `Prototipo/**/*.js|html` (as ocorrências de `innerHTML` são só comentários que proíbem o uso). `lib/elemento.js` monta texto com `createTextNode` e `paraHtml` escapa `& < > "` (atributos sempre entre aspas duplas). `mensagem_cliente` e `rascunho.resposta` entram como nós de texto (`views/_cards.js:132`, `:123`). `cliente_pseudo` aparece abreviado (`clienteCurto`).
- **Segredos:** `.env.example` só tem nomes, sem valores. `.gitignore` cobre `.env`, `.env.*`, `*.pem`, `*.key`, `*.duckdb`, com exceção para `.env.example`. `perfis_llm.yaml` guarda só `segredo_ref`. Pre-commit e CI rodam gitleaks com versão e checksum fixos. Nenhum segredo nos 141 commits.

## O que bloqueia merge

| Item | Situação |
|---|---|
| 6.1 (e 6.2 a 6.5, que a incluem) | **Bloqueada por A1.** Corrigir o padrão do Card e regenerar o `exemplo.json` com `cp1_`. Recomendado junto: M2. |
| 5.2 e 5.3 | **Podem entrar.** M1, M3, M4, M5 e M6 viram pendências com dono e prazo (antes de Sprint 4 gravar casos e opt-outs reais). |
| 4.7 | **Pode entrar.** B1 e B5 como melhorias. |
| Views e componentes do protótipo (`fe-*`, 6.2 a 6.5) | **Sem bloqueio de segurança** além de herdarem o `exemplo.json` da 6.1. B2 em tarefa própria. |

## Pedidos aos donos

| Dono | Pedido |
|---|---|
| `arquiteto-python` | A1 (padrão do Card), M3 (estado da Plataforma em banco separado, versão da chave), M6(c) (`order_id` em claro nos Cards e logs). |
| `engenheiro-dados` | A1 e M2 (`extrair_exemplos.py`), M1 (colunas de texto livre fora do padrão), M4 (macro com Data_Referencia), M5 (sair da criação de `caso_review`), M6(a, b). |
| `dev-backend` | M5: criar `caso_review` por migração; gravar `opt_out` com versão da chave. |
| `dev-frontend` | B2. |
| `devops` | B4 (bandit e pip-audit no CI). |
| `qa-testes` | Testes: Card rejeita 32 hex sem prefixo; `ler("v_reviews_avaliacao")` sem texto por padrão; opt-out com chave trocada. |

## Premissas

- A conformidade LGPD final depende do encarregado de dados da Olist. Esta revisão cobre controles técnicos.
- O `Database_Olist` é tratado como dado pessoal pseudonimizado de terceiros. Nenhum registro foi copiado para este documento.
- O Mascarador_PII, o Gateway_LLM, o RBAC e o Serviço de Ações não existem nas branches revisadas. Os controles de Req 11, 23 e 35 que dependem deles não foram avaliados.

```text
Entrega
- Tarefa: revisão de segurança/LGPD da Sprint 1 (tasks 4.7, 5.2, 5.3, 6.1 e views do protótipo) | Requisitos: 11, 21, 23, 32, 35 | Propriedades: 2, 3, 4, 44, 50
- Arquivos alterados: docs/governanca/revisao-sprint1-lgpd.md (único arquivo; nenhum código alterado)
- Verificação: varredura de segredos nos 141 commits (nenhum achado); bandit -r src scripts (0 alto, 17 médio B608 falsos positivos, 7 baixo B101); pip-audit no uv.lock (sem vulnerabilidades); teste de reversão dos pseudônimos de exemplo (6/6 clientes e 3/3 pedidos revertidos); grep de sinks de XSS no Prototipo (nenhum uso). gitleaks não instalado localmente (roda no CI).
- Pendências e premissas: A1 bloqueia a 6.1; M1 a M6 e B1 a B5 sem dono confirmado; conformidade final depende do encarregado
- Próximo responsável: arquiteto-python para corrigir o padrão do Card (A1) e decidir M3/M6; engenheiro-dados para regenerar o exemplo.json (A1, M2)
```
