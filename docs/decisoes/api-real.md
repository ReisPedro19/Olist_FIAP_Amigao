# API_Painel real no Painel (premissas provisórias)

Tarefa principal 23.3 · Issue #139 · Requisitos 45.9, 46.11, 46.12 e 46.14 (com 37.10, 37.11, 29.9, 36.7 e FE Req 23.5, 25.7) · Properties 29, 44 e 45 (principal) e F4 e F7 (front-end) · Dono: `dev-frontend` · Revisão: `arquiteto-python` (e `seguranca-lgpd` pela identidade).

Nenhuma decisão aberta (D1 a D20, F-D1 a F-D7) bloqueou a tarefa. Os pontos abaixo seguem o ADR-002 (emenda de 2026-12-02), o ADR-004 e o padrão provisório da spec, e ficam como premissas até a confirmação do `product-owner`.

## O que foi feito

| Peça | Onde |
|---|---|
| `criarApiReal`: todas as `OPERACOES` de `api.js`, com uma identidade por página (API-P2), com os mesmos nomes, parâmetros e corpos da simulada, sobre a API_Painel `/v1` | `Prototipo/api-real.js` |
| SSE por `fetch` com leitura do corpo como `ReadableStream` (`lerStream`, `lerQuadroSse`), no chat e em `GET /v1/stream/eventos` | `Prototipo/api-real.js` |
| `criarApi({modo: "real"})` e `modoDaPagina` (`?api=real` ou `data-api="real"` no `<body>`). A simulada continua o padrão do Prototipo_Navegavel e dos testes | `Prototipo/api.js` |
| Papel vindo de `GET /v1/sessao` (`prepararApiReal`, `iniciarApp({sessao})`, `ctx.papel`) e `config.versao_mudou` atualizando o cabeçalho e a barra lateral | `Prototipo/app.js`, `Prototipo/views/config.js` |
| Servidor HTTP falso em Node (127.0.0.1, porta livre) que põe a simulada atrás das rotas do contrato | `tests/frontend/api-falsa-http.mjs` |
| Paridade de operações e formatos, erros, identidade, chat e eventos (fast-check, 100 iterações por propriedade) | `tests/frontend/api-real.test.js`, `tests/frontend/api.test.js` |
| Painel em `?api=real` no Chromium: papel pela sessão, `config.versao_mudou` no cabeçalho, selo, cabeçalhos de identidade, axe e 360 px | `tests/frontend/axe/api-real-navegador.mjs` |

## Premissas

| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| API-P1 | Como o Painel escolhe a implementação | `?api=real` ou `data-api="real"` no `<body>` liga a real, na mesma origem ou em `data-api-base`. Sem pedido, ou com valor desconhecido, vale a simulada, que não usa rede. A real só é baixada nesse modo (`import()`) | Trocar a simulada pela real no `index.html` e manter a simulada só nos testes | 45.9, 46.11 |
| API-P2 | Qual usuário simulado vai no `X-Demo-Usuario` | Uma identidade por página, montada num único ponto (`cabecalhoDeIdentidade`). A página do Administrador manda `admin-demo` em toda requisição, inclusive `GET /v1/sessao`, `GET /v1/log` e `POST /v1/acoes`. A leitura de um seller passa o `seller_id` como parâmetro, onde o contrato o aceita (Cards, Reviews, Mercado, Reativação, Início, contexto, log e stream). O Administrador não age em nome do seller: a ação e a reversão vão como `admin-demo`, o servidor responde 403 `ACESSO_NEGADO` e o componente `acoes` mostra a mensagem de acesso negado, sem nova tentativa e sem perder o texto editado. As telas do seller não mudam. A página do seller manda `seller:<Persona_Seller>` em tudo. O cliente nunca envia papel: o `papel` que as telas passam à simulada é descartado, e o servidor decide o acesso | Esconder os botões de ação na página do Administrador, o que mudaria as telas do seller | ADR-004 (seção 4), 2.5, 23.5, 37.10, 44.9 |
| API-P3 | Origem do papel nas telas | `GET /v1/sessao` decide. `iniciarApp` recebe a sessão e passa `ctx.papel` às telas, e Configurações aparece só com `papel = administrador`. Falha na sessão conta como seller (falha fechada). Na simulada, `?papel=seller` escolhe o usuário simulado e a sessão simulada devolve o papel. `views/config.js` deixou de fixar `papel = "administrador"` e passou a ler `ctx.papel`, sem mudar a tela | Manter o papel fixo na tela e confiar só no 403 do servidor | 37.10, 44.9, ADR-004 |
| API-P4 | Listas paginadas com formato da simulada | `listarCards` e `listarCasosReviews` seguem `proximo_cursor` (limite 100, o máximo do contrato) e devolvem todos os itens, como a simulada. A leitura para em cursor repetido ou em 100 páginas. `consultarLog` e `listarFilaReativacao` devolvem uma página por chamada (`{itens, total, proximo_cursor}`), porque as telas já paginam ("ver mais" da 22.3). `consultarLog` repassa `seller_id`, `agente`, `periodo`, `tipo_evento`, `correlacao`, `limite` e `cursor` | Expor a paginação às demais telas, o que mudaria as telas | 46.14, FE Req 11.7, 22.15 |
| API-P5 | Tempos limite e reconexão | 10 s por requisição JSON e até os cabeçalhos de um stream. 45 s sem nenhum byte (três `: keepalive` de 15 s) é queda. Espera entre reconexões: o `retry` do servidor (3000 ms até ele mandar o dele), limitado de 250 ms a 60 s, ou o `Retry-After` do 429. 400, 401, 403 e 404 na abertura do stream param as tentativas e chegam como evento `erro` | Recuo exponencial sem teto | ADR-002, 46.12 |
| API-P6 | Mapeamento dos erros aos estados de tela | Toda falha é `ErroDaApi` `{status, codigo, mensagem, correlacao, detalhes}` com o código do corpo padronizado quando ele está em `contratos/erro.json`. Sem corpo legível vale o código do status (400, 401, 403, 404, 429) e o resto é `ERRO_INTERNO`. Rede fora do ar é `SEM_CONEXAO` e tempo esgotado é `TEMPO_ESGOTADO`, os dois com `status` 0, que `components/acoes.js` já trata como transitórios. As mensagens são as de `i18n/pt-BR.js` (`ERROS`). O 407 fica fora do teste de propriedade: o `fetch` trata a autenticação de proxy antes do Painel | Código novo por status | 46.12, Property 45 |
| API-P7 | Chat cortado | O contrato não retoma uma resposta de chat. Corpo cortado, quadro ilegível ou silêncio acima do limite chegam como `{tipo: "erro", dado: null}`, e o seller reenvia | Reabrir o `POST` com `Last-Event-ID` | FE Req 23.5 |
| API-P8 | Reconciliação depois de uma queda do stream | A reabertura leva o `Last-Event-ID` do último quadro com `id:` válido. Depois de reabrir, `aoReconectar` faz a tela aberta refazer o `GET`, e o `state.js` só aceita versão maior | Confiar só no reenvio do servidor | FE Req 25.7, Property F4 |
| API-P9 | `config.versao_mudou` (pendência da 22.2) | O Administrador recebe o evento e o Painel relê `GET /v1/contexto` e atualiza os indicadores do cabeçalho e da barra lateral (Data_Referencia, Perfil_LLM e Modo_Simulado), sem recarregar a tela aberta | Recarregar a página | 29.9, 36.7, CA-P12 |
| API-P10 | Selo "dados de exemplo" | Só aparece na simulada. A real serve a carga do Dataset_Olist | Manter o selo nos dois modos | 45.3 |
| API-P11 | Origem do Painel e da API | A real chama a mesma origem (ou `data-api-base`). A API_Painel não serve os arquivos do Painel e não tem CORS, então outra origem exige um proxy local ou CORS no servidor (pendência do `dev-backend`, se o usuário quiser abrir o Painel em outra porta) | Ligar CORS agora | 46.1 |
| API-P12 | Contrato 1.16.0 (tarefa 21.5) | A branch já tem o merge de `origin/main` com a 21.5 e segue o contrato 1.16.0. `consultarLog` só envia `seller_id` quando ele vem, e o Administrador sem `seller_id` recebe todas as entradas. `GET /v1/indicadores` e `GET /v1/admin/pdca` entram como `consultarIndicadores` e `listarPdca`, com o formato da simulada da 22.3 (`{periodo, itens}` e `{itens}`) | Esperar a 22.3 para ligar as duas rotas | 22.8, 22.15, 25, 20.7 |
| API-P13 | Segredos no cliente | Nenhum: o modo simulado do ADR-004 não usa token. O cliente não envia `Authorization` nem cookie (`credentials: "same-origin"`, sem cookie da API), e o teste da Property 44 confere | Token local | 32.4, ADR-004 |
| API-P14 | Operações da 22.3 (PR #436) que esta branch ainda não tinha | `consultarIndicadores` e `listarPdca` entraram em `OPERACOES` e a simulada ganhou as mesmas peças da 22.3, copiadas sem mudança (`api-log-simulada.js`, `dados/log-exemplo.js`, `api-simulada.js`, o trecho de `api.js` e os ajustes de `api.test.js` e `mercado.test.js`). Com o conteúdo idêntico nos dois PRs, o segundo merge não tem conflito nesses arquivos. O teste de paridade cobre todas as operações, inclusive as duas novas | Esperar o merge da 22.3 e só então ligar as rotas na real | 22.15, 45.9, 46.11 |

## Fumaça contra a API real

Roteiro: Carga_CSV em `/tmp`, Dados_Sinteticos e publicação da Vitrine, e depois o `uvicorn` com `OLIST_AMBIENTE=demo`, `OLIST_AUTH_MODO=simulado`, `OLIST_BANCO` (Vitrine) e `OLIST_ESTADO_DIR` em `/tmp`. `PSEUDONIMO_CHAVE` e `REATIVACAO_SALT` foram gerados na hora, só no ambiente do processo. `OLIST_BANCO` não está no `.env.example`: sem ele, a subida falha em `criar_politica_contato` (`sinteticos_optin` não existe). Pendência para o `devops` documentar a variável e o roteiro de três passos.

Resultado da fumaça (2026-12-28, branch no contrato 1.15.0, `api-real.js` chamado do Node contra `127.0.0.1:8123`):

| Resultado | Operações |
|---|---|
| 200 pelo `api-real.js` como Administrador | `consultarMetricas`, `obterConfigAgente`, `obterConfigEfetiva`, `listarVersoesConfig`, `listarPerfisLlm`, `testarPerfilLlm`, `consultarOrcamentoLlm` |
| 200 por `curl` como `admin-demo` com `seller_id` | `GET /v1/inicio`, `/v1/reviews/casos`, `/v1/mercado/oportunidades`, `/v1/reativacao/resumo` |
| Erro padronizado recebido e mapeado (`ErroDaApi`) | todos os demais, com o código do corpo |

Lacunas do back-end achadas na fumaça (pendências do `dev-backend`, fora do escopo desta tarefa):

| # | Lacuna | Efeito no Painel em modo real |
|---|---|---|
| FUM-1 | `GET /v1/sessao`, `GET /v1/categorias`, `GET /v1/cards` e `GET /v1/cards/{card_id}` estão no contrato e no `openapi.json` publicado, mas não têm rota (404) | Sem sessão, o Painel abre como seller (API-P3, falha fechada). Amigão sem categorias e telas sem a lista de Cards |
| FUM-2 | `app_do_ambiente` sobe com `sellers_demo` vazio e não há variável para preenchê-lo: todo `seller:<id>` recebe 401 | Nenhuma rota do seller funciona pela fábrica do roteiro |
| FUM-3 | `GET /v1/sellers`, `GET /v1/contexto` e `GET /v1/stream/eventos` respondem 500 (`Contexto indisponível nesta instalação`) na fábrica do ambiente | O Painel mostra o estado de erro na abertura |
| FUM-4 | `GET /v1/log` e `/v1/analise-humana` davam 404 na fumaça porque as rotas entraram em `main` com a 21.5 | Resolvido: a branch tem o merge de `main` (API-P12). A fumaça não foi refeita |

O Painel em modo real só abre de ponta a ponta depois de FUM-1 a FUM-3. Os testes desta tarefa cobrem o cliente contra o servidor falso, que segue o contrato.
