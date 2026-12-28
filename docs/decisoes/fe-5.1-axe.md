# Verificação automática com axe em todas as telas e no catálogo (tarefa fe 5.1)

Tarefa FE 5.1 · Issue #177 · FE Req 20.7 (e 21.4 para o catálogo) · Dono: `qa-testes` · Revisão: `designer-ux-a11y`.

## O que foi feito

| Arquivo | Papel |
|---|---|
| `tests/frontend/axe/a11y-matriz.mjs` | Lista de estados: 86 estados do Painel, do catálogo e das amostras. Também a regra de corte (crítica ou grave) |
| `tests/frontend/axe/a11y-navegador.mjs` | Roda o axe-core (WCAG 2.0 e 2.1, A e AA) em Chromium real sobre cada estado, em 360 e 1280 px: 171 execuções em cerca de 40 s, com quatro contextos em paralelo |
| `tests/frontend/a11y.test.js` | Guarda de cobertura no `npm test`, sem navegador. Falha quando uma tela do roteador, um cenário da API simulada, um cenário do Mercado, uma persona ou uma página HTML de `Prototipo/` fica fora da matriz. Testa também a regra de corte |

Os 21 scripts `*-navegador.mjs` que já existiam não mudaram. Eles verificam comportamento (foco, teclado, textos, contraste em hover) e as larguras 768, 1024 e 1920 px, e exigem zero violações. O `a11y-navegador.mjs` acrescenta os estados que nenhum deles passava pelo axe e reúne a cobertura num só lugar.

Estados cobertos:
- Cada uma das 7 telas nos cenários `normal`, `vazio`, `erro` e `fallback` e no estado carregando.
- Cada tela com a persona não assinante e com dados insuficientes (`seller_002`).
- Início com papel sem Administrador.
- Mercado nos 5 cenários de `mercado_cenarios`.
- Estados de interação:
  - menu aberto a 360 px;
  - no Amigão: modal de confirmação, Card decidido, notificação com desfazer, trilha e decisões abertas, formulário com erro, análise nova e cadastro guiado vindo do Mercado;
  - no Reviews: caso aberto, checks do 422, modal de opt-out e filtro sem resultado;
  - no Mercado: números, trilha e decisões abertos;
  - na Reativação: excluídos e mensagem aberta;
  - no Log: filtro por agente;
  - no chat das 4 áreas: erro no campo e resposta, mais o modelo de reserva no Amigão.
- O catálogo, inteiro e com o modal, a notificação e o chat abertos, e as 9 páginas de `amostras/`.

## Premissas

| # | Premissa |
|---|---|
| P1 | **Arquivo da tarefa.** O `tasks.md` cita `tests/frontend/a11y.test.js`. O axe precisa de navegador real porque a regra de contraste não funciona em jsdom (ADR-002, item 7), e o `npm test` continua sem navegador e sem rede. Por isso o `a11y.test.js` é o guarda de cobertura, e o axe fica em `a11y-navegador.mjs`. O job manual `axe` do CI já roda esse script pelo glob `*-navegador.mjs`, sem mudar o workflow |
| P2 | **Corte.** Só violação `critical` ou `serious` reprova, como diz o FE Req 20.7. Violação `moderate` ou `minor` sai como aviso. Na rodada final não houve nenhum aviso do axe |
| P3 | **O que mais reprova.** Reprovam também o estado que não abre (passo quebrado ou marca do estado ausente, por exemplo o `data-estado-tela="erro"` no cenário `erro`) e o erro de JavaScript ou de console. Isso evita aprovar uma tela vazia. Um recurso ausente (HTTP 404) sai como aviso, porque não é violação do FE Req 20.7 |
| P4 | **Configurações** não depende dos cenários `vazio` e `erro` da API simulada. Nesses cenários, a tela é verificada sem exigir a marca do estado |
| P5 | **Carregando.** O relógio falso do Playwright (`page.clock`) congela a espera de 150 ms da API simulada. Assim a tela fica no esqueleto durante o axe, sem depender de corrida |

## Decisão sobre o CI (P6)

**Recomendação: rodar `node tests/frontend/axe/a11y-navegador.mjs` em todo PR. Os 21 scripts de comportamento continuam no job manual.**

- Custo medido localmente (macOS, quatro contextos):
  - `a11y-navegador.mjs` leva 38 s em três rodadas seguidas, sem oscilação;
  - os 21 scripts juntos levam 248 s;
  - o `npm test` leva menos de 1 s.
- Custo estimado no CI, não medido: de 1 a 2 min a mais no job `frontend`. Isso inclui instalar o Chromium com as dependências do sistema, com o mesmo cache de `~/.cache/ms-playwright` do job `axe`, e rodar o script.
- O job `rapido` leva de 10 a 14,6 min e roda em paralelo. Então o PR não fica mais lento no tempo total. Vale subir o `timeout-minutes` do job `frontend` de 10 para 15.
- O FE Req 20.7 é um critério de "sempre". Sem rodar em PR, uma regressão de contraste ou de nome acessível só aparece quando alguém dispara o job manual.

**Situação até o `devops` decidir:** o axe continua manual. Este PR não altera `.github/workflows/`, porque o dono do CI é o `devops`. Fica a pendência para ele: incluir no job `frontend` os passos de cache e instalação do Chromium, que já existem no job `axe`, e o passo `node tests/frontend/axe/a11y-navegador.mjs`.

## Achados da primeira rodada

| # | Achado | Arquivo | Dono | Situação |
|---|---|---|---|---|
| A1 | **Reprova (serious).** Com o menu aberto a 360 px (modo `sobreposta`), o rótulo "Data de referência:" na barra lateral escura tem contraste de 2,61:1 (`#4d5c7e` sobre `#001647`). O mínimo é 4,5:1. A regra `.cabecalho__rotulo` usa `--cor-texto-secundario`, que é token de superfície clara, também dentro de `.barra-lateral__contexto`. Correção esperada: na barra lateral, o rótulo usa um token sobre escuro (ex.: `--cor-texto-sobre-escuro`, `#d5def5`). Nenhum script anterior passava o axe com o menu aberto | `Prototipo/components/layout.css`, linhas 155 a 167 e 302 a 304 | `dev-frontend` | **Corrigido** no commit `4a37492`: `.barra-lateral__contexto .cabecalho__rotulo` usa `--cor-texto-sobre-escuro` (12,93:1 sobre o marinho, E02 de `theme/contraste.md`). Na nova rodada, "navegação · menu aberto (360 px)" sai com 0 violação |
| A2 | **Aviso.** As 9 páginas de `Prototipo/amostras/` pedem `amostras/icons/sprite.svg`, que não existe, e o servidor responde 404. `CAMINHO_SPRITE` (`Prototipo/lib/elemento.js`, linha 15) é relativo à raiz do protótipo. Nas amostras, os ícones não aparecem | `Prototipo/lib/elemento.js` e `Prototipo/amostras/*.html` | `dev-frontend` | **Corrigido** no commit `4a37492`: no navegador, `CAMINHO_SPRITE` sai de `import.meta.url`, e `amostras/componentes.html`, gerado por `gerar-amostra.mjs`, aponta para `../icons/sprite.svg`. Na nova rodada, as 18 execuções das amostras saem sem aviso de 404 |

Rodada depois da correção: `node tests/frontend/axe/a11y-navegador.mjs` com 86 estados e 171 execuções, 0 violação crítica ou grave e 0 aviso. O `npm test` passa com 514 testes.

## Mutações conferidas

| Mutação | Resultado |
|---|---|
| Tirar o `aria-label` do `<button>` em `components/botao.js` | 12 execuções novas reprovam por `button-name (critical)` (botão "fechar" da notificação e outros). Restaurado |
| Tirar o `lang="pt-BR"` de `catalogo.html` | As 8 execuções do catálogo reprovam por `html-has-lang (serious)`. Restaurado |
| Tirar um cenário do Mercado da matriz | O `a11y.test.js` reprova com "Mercado no cenário sem_data_referencia". Restaurado |
| Criar `amostras/nova.html` sem estado na matriz | O `a11y.test.js` reprova no teste das páginas HTML. Removido |
