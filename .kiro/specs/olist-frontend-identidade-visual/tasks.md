# Implementation Plan

Backlog da spec de identidade visual e front-end do Painel, alinhado ao roteiro de sprints de `.kiro/steering/time-agil.md`. Este arquivo cobre o Tema_Olist, os componentes, o tom de voz, a responsividade, o movimento, o desempenho, a acessibilidade visual, a trilha do pipeline, a interface dos sinais, o ciclo de vida dos Cards no Painel e as Properties F1 a F16.

As telas funcionais, a API_Painel, os pipelines dos agentes, o Esquema_Card 1.1 e o Serviço de Ações (R-15) são implementados em `../olist-ai-agents-marketplace/tasks.md`, referenciado aqui como `principal N.M`. As tarefas da spec principal que usam componentes deste arquivo citam `fe N.M`.

Legenda:

- `- [ ] N.M`: subtarefa obrigatória. `- [ ]*`: teste extra, opcional.
- `Dono`, `Revisão` e `Depende de` seguem a mesma convenção da spec principal. O `qa-testes` revisa todas as tarefas de código.
- `GATE`: decisão do usuário.
- `_Requirements_` cita os IDs desta spec. Quando o critério é da spec principal, aparece como `principal Req N.M` no texto da tarefa.
- Os testes de propriedade usam no mínimo 100 iterações e trazem o comentário `Feature: olist-frontend-identidade-visual, Property FN: <texto>`.

## Sprint 1: Tema_Olist, componentes base e protótipo

- [ ] 1. Sprint 1: Tema_Olist
  - [x] 1.1 Auditoria de contraste e definição das Cores_Status
    - Calcular a razão de contraste de cada combinação de cor usada e ajustar os tokens que não passam. Registrar a tabela de contraste no catálogo.
    - Arquivos: `Prototipo/theme/contraste.md`
    - Dono: designer-ux-a11y
    - Revisão: dev-frontend
    - Depende de: principal 1.5
    - _Requirements: 2.6, 2.8, 2.9_
  - [x] 1.2 Arquivo único `theme/tokens.css`
    - Definir cores, tipografia, espaçamento, raios, sombras e durações, com `prefers-reduced-motion` e a nota de que os tokens dependem de confirmação da Olist (F-D7). Substituir os tokens antigos de `Prototipo/styles.css`.
    - Arquivos: `Prototipo/theme/tokens.css`, `Prototipo/styles.css`
    - Dono: designer-ux-a11y
    - Revisão: dev-frontend
    - Depende de: 1.1
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 21.2, 21.3_
  - [x] 1.3 Regras de uso de cor por contexto
    - Documentar e aplicar no CSS base o uso de marinho, marca, destaque, promocional e Cores_Status, sempre com um segundo elemento além da cor.
    - Arquivos: `Prototipo/theme/base.css`, `Prototipo/theme/uso-de-cor.md`
    - Dono: designer-ux-a11y
    - Revisão: dev-frontend
    - Depende de: 1.2
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.7_
  - [x] 1.4 Tipografia: fontes WOFF2, escalas e altura de linha
    - Usar Plus Jakarta Sans com no máximo 2 pesos e Soleil só com licença, `font-display: swap`, títulos fluidos, algarismos tabulares e zoom de 200%.
    - Arquivos: `Prototipo/theme/tipografia.css`, `Prototipo/fonts/`
    - Dono: designer-ux-a11y
    - Revisão: dev-frontend
    - Depende de: 1.2
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.9, 3.10, 19.5_
  - [x] 1.5 Glossário de interface e guia de microcopy
    - Cobrir o tom de voz, os rótulos de ação, os termos sem jargão com dica e os modelos de mensagem de erro.
    - Arquivos: `Prototipo/docs/glossario.md`, `Prototipo/i18n/pt-BR.js`
    - Dono: designer-ux-a11y
    - Revisão: product-owner
    - Depende de: —
    - _Requirements: 14.1, 14.2, 14.3, 14.4, 14.5, 14.6, 14.7_
  - [x] 1.6 Biblioteca de ícones e identidade dos agentes
    - Usar a biblioteca de ícones decidida no ADR-002 (Lucide, em sprite SVG local), definir o ícone e a cor de acento de cada agente e as regras de ícone decorativo e rotulado.
    - Arquivos: `Prototipo/icons/`, `Prototipo/theme/agentes.css`
    - Dono: designer-ux-a11y
    - Revisão: dev-frontend
    - Depende de: 1.2, principal 1.2
    - _Requirements: 15.3, 15.4, 15.5, 22.1, 22.3, 22.5_

- [ ] 2. Sprint 1: Componentes base
  - [x] 2.1 Estrutura da página
    - Montar a barra lateral (marinho, recolhida de 768 a 1023 px, overlay abaixo de 768 px), o cabeçalho fixo, a Barra_Aviso, o link "pular para o conteúdo", as regiões semânticas, o título da aba e o foco no título ao trocar de tela.
    - Arquivos: `Prototipo/components/layout.js`, `Prototipo/components/layout.css`, `Prototipo/a11y.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 1.3, 1.6
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8, 5.9, 5.10, 20.1, 20.2, 20.3, 20.4_
  - [x] 2.2 Rodapé institucional e marca
    - Incluir os links de privacidade, as versões do Painel e do contrato, a Data_Referencia, o aviso de protótipo e o nome da Plataforma em texto enquanto o uso do logotipo não estiver autorizado.
    - Arquivos: `Prototipo/components/rodape.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y, seguranca-lgpd
    - Depende de: 2.1
    - _Requirements: 16.1, 16.2, 16.3, 16.4, 15.1, 15.2, 15.7_
  - [x] 2.3 Grade responsiva e pontos de quebra
    - Arquivos: `Prototipo/theme/layout.css`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 2.1
    - _Requirements: 17.1, 17.2, 17.3, 17.4, 17.5, 17.6, 17.7_
  - [x] 2.4 Card, Destaque_Agente e esqueleto de carregamento
    - Seguir a ordem interna do Card, colocar os metadados do principal Req 38 no rodapé e incluir os botões "útil" e "não útil", o acento e o nome do agente e o Card clicável e focável.
    - Arquivos: `Prototipo/components/card.js`, `Prototipo/components/card.css`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 1.6, 2.5, 2.12
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7, 8.8, 22.4_
  - [x] 2.5 Selos e chips
    - Cobrir confiança, severidade com 3 valores (baixa, media e alta; "leve" não existe mais), Selo_IA, "Modo simulado", "texto padrão, sem IA", "fallback: <perfil>" e o chip de filtro com `aria-pressed`.
    - Arquivos: `Prototipo/components/selo.js`, `Prototipo/components/chip.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 1.3
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6_
  - [x] 2.6 Formulários
    - Usar rótulo visível, campos de 44 px, unidades, seleção com busca, erro com `aria-describedby`, resumo de erros, vírgula decimal e contador com região dinâmica.
    - Arquivos: `Prototipo/components/formulario.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 1.3, 2.11
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 10.9_
  - [x] 2.7 Listas, tabelas e caixa de entrada
    - Usar linhas de 56 px, lista e detalhe a partir de 1024 px, tabela semântica com cabeçalho fixo, linhas como Cards abaixo de 768 px e paginação acima de 20 itens.
    - Arquivos: `Prototipo/components/lista.js`, `Prototipo/components/tabela.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 2.3
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7_
  - [x] 2.8 Modais de confirmação e notificações
    - Prender o foco no modal, fechar com Esc, usar confirmação nas ações críticas e exibir notificação de pelo menos 5 s, com "desfazer" e pausa ao receber ponteiro ou foco.
    - Arquivos: `Prototipo/components/modal.js`, `Prototipo/components/notificacao.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 2.10, 2.12
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.7_
  - [x] 2.9 Componente `acoes` e estado do Card
    - Renderizar só `acoes_permitidas`, mostrar o estado em texto e apenas feedback no estado terminal, gerar e reutilizar `id_acao` e tratar 409 `CONFLITO_VERSAO` e 422 `VALIDACAO_TEXTO`. No `state.js`, substituir o Card só quando a versão recebida for maior.
    - Arquivos: `Prototipo/components/acoes.js`, `Prototipo/state.js`
    - Dono: dev-frontend
    - Revisão: arquiteto-python, designer-ux-a11y
    - Depende de: 2.4, 2.8, principal 2.1
    - _Requirements: 25.1, 25.2, 25.3, 25.4, 25.5, 25.6, 25.7_
  - [x] 2.10 Movimento e animação
    - Usar durações de 150 a 300 ms, sem laços automáticos nem paralaxe, com `prefers-reduced-motion` e nada que pisque mais de 3 vezes por segundo.
    - Arquivos: `Prototipo/theme/movimento.css`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 1.2
    - _Requirements: 18.1, 18.2, 18.3, 18.4_
  - [x] 2.11 Funções de formatação pt-BR
    - Formatar moeda, percentual e data e interpretar números com vírgula decimal, como funções puras.
    - Arquivos: `Prototipo/lib/formatacao.js`
    - Dono: dev-frontend
    - Revisão: qa-testes
    - Depende de: —
    - _Requirements: 3.8_
  - [x] 2.12 Botao_Pilula
    - Implementar as variantes primário, secundário, terciário e destrutivo, todos os estados, o carregando com largura mantida, alvos de 44×44 px, foco de 2 px e indicação de link externo.
    - Arquivos: `Prototipo/components/botao.js`, `Prototipo/components/botao.css`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 1.3
    - _Requirements: 7.1, 7.2, 7.4, 7.5, 7.6, 7.7, 7.8, 7.9_
  - [x] 2.13 Testes de propriedade das funções de formatação com fast-check
    - Cobrir o round-trip de moeda e número com vírgula e os formatos "R$ 1.234,56", "12,5%" e "dd/mm/aaaa".
    - Arquivos: `tests/frontend/formatacao.property.test.js`
    - Dono: qa-testes
    - Revisão: dev-frontend
    - Depende de: 2.11
    - _Requirements: 3.8, 10.8_
  - [x] 2.14 Teste de propriedade do componente `acoes`: Property F8
    - Incluir `registrar_pedido_opt_out` entre as ações geradas, sem contar o diálogo de confirmação dele na comparação.
    - Arquivos: `tests/frontend/acoes.property.test.js`
    - Dono: qa-testes
    - Revisão: dev-frontend
    - Depende de: 2.9
    - _Requirements: 25.1_

- [ ] 3. Sprint 1: Catálogo, tela Início e aplicação no protótipo
  - [x] 3.1 Página de catálogo de componentes com todos os estados
    - Arquivos: `Prototipo/catalogo.html`, `Prototipo/catalogo.js`
    - Dono: designer-ux-a11y
    - Revisão: dev-frontend
    - Depende de: 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.12
    - _Requirements: 21.4_
  - [x] 3.2 Tela Início
    - Montar a saudação, até 4 Blocos_Indicador, as Secoes_Agente com prévia, até 3 Destaques_Agente na ordem de níveis recebida da API (caso escalado, severidade alta, mensagem a aprovar, oportunidade nova, sem reordenar no Painel), o estado vazio "Nada pendente por aqui" e o fundo alternado. Usar dados simulados até a principal 21.3.
    - Arquivos: `Prototipo/views/inicio.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y, product-owner
    - Depende de: 2.3, 2.4, principal 6.3
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 6.9, 15.6_
  - [x] 3.3 Aplicar o Tema_Olist e os componentes em todas as telas do protótipo
    - Garantir no máximo uma ação primária por contexto e os nomes de subagentes só na trilha, no log e no console.
    - Arquivos: `Prototipo/index.html`, `Prototipo/views/*.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 3.1, principal 6.4
    - _Requirements: 21.1, 7.3, 22.2_

## Sprint 2: Ajustes do gate do protótipo (principal 6.6)

- [ ] 3. Sprint 2: Ajustes aceitos e adiados no gate do protótipo (continuação do grupo 3)
  - [x] 3.4 Layout e componentes: lista larga, avisos, carregando e indicador de Modo_Simulado (A-04, A-08, A-09, A-15)
    - Lista: título e resumo na largura toda, com selos, situação e data numa linha abaixo, em Reviews e Reativação, de 1024 a 1920 px. Avisos: fora da área das ações, no máximo 3 visíveis, fechando o mais antigo, mantendo os 5 s mínimos e a pausa com ponteiro ou foco. Carregando: um único `role="status"` para o conjunto e esqueletos com `aria-hidden="true"`. Modo_Simulado: indicador visível em 360 px e ao rolar; "dados de exemplo" continua fechável. Rodar o axe nas telas alteradas.
    - Arquivos: `Prototipo/components/lista.css`, `Prototipo/components/lista.js`, `Prototipo/components/notificacao.js`, `Prototipo/components/notificacao.css`, `Prototipo/components/card.js`, `Prototipo/components/layout.js`, `Prototipo/components/layout.css`, `tests/frontend/*.test.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: principal 6.6
    - _Requirements: 11.8, 12.8, 8.9, 4.8, 4.9_
    - Evidência: código em `main` (PRs #228 e #340): `MAX_VISIVEIS = 3` em `Prototipo/components/notificacao.js` e teste em `tests/frontend/ajustes-gate-6-6.test.js`. Rodado no worktree da branch: `npm ci && npm test` deu 406 testes, 406 passam, 0 falham. O script `ajustes-gate-navegador.mjs` deu 67 ok e 1 FALHA, e a falha é da A-12 (tarefa 3.6); as verificações de A-04, A-08, A-09 e A-15 (esta tarefa) passam, com axe sem violações (A-04 em Reviews e Reativação a 1024 px, A-08 com avisos, A-15 a 360, 768 e 1280 px).
  - [x] 3.5 Textos e tema: linguagem do seller, "modelo de reserva" e Cards sem sombra (A-10, A-11, A-13)
    - Trocar "Data_Referencia" e "Card" nos textos do seller ("…a cada dia de referência", "Ainda não há análises deste agente."), trocar o selo "fallback: <perfil>" por "modelo de reserva: <perfil>", atualizar o glossário e o verificador de microcopy, e tirar do tema o token `--sombra-leve` se ele não tiver uso.
    - Arquivos: `Prototipo/i18n/pt-BR.js`, `Prototipo/i18n/verificar-microcopy.mjs`, `Prototipo/docs/glossario.md`, `Prototipo/components/selo.js`, `Prototipo/theme/tokens.css`
    - Dono: designer-ux-a11y
    - Revisão: dev-frontend, product-owner
    - Depende de: principal 6.6
    - _Requirements: 14.8, 14.6, 9.4, 1.7_
    - Evidência: código em `main` (PRs #228 e #340): "modelo de reserva" em `Prototipo/i18n/pt-BR.js` e `Prototipo/components/selo.js`, com teste em `tests/frontend/ajustes-gate-6-6.test.js`. O token `--sombra-leve` foi mantido, porque `Prototipo/components/botao.css` e `Prototipo/catalogo.html` ainda o usam (conferido com grep), o que atende a condição "se ele não tiver uso". Rodado: `npm test` com 406 testes, 406 passam, 0 falham; `node Prototipo/i18n/verificar-microcopy.mjs` deu "398 textos e 37 rótulos verificados, 0 problema(s)"; no script de navegador, A-10 e A-11 passam (A-10: Início, Reativação e "Ainda não há análises deste agente."; A-11: selo). "modelo de reserva" está em `Prototipo/i18n/pt-BR.js` e `Prototipo/docs/glossario.md`; `verificar-microcopy.mjs` não cita o termo, pois lê os textos de `pt-BR.js`.
  - [x] 3.6 Foco no controle de origem depois de redesenhar o Card (A-12)
    - Depois de uma ação que redesenha o Card ou a tela (como "editar texto"), devolver o foco ao controle que a acionou ou ao equivalente mais próximo, sem perder o anúncio por `aria-live`. Cobrir com teste de exemplo.
    - Arquivos: `Prototipo/a11y.js`, `Prototipo/components/acoes.js`, `Prototipo/views/reviews.js`, `tests/frontend/foco.test.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: principal 6.6
    - _Requirements: 20.8, 20.4_
    - Evidência: `tests/frontend/foco.test.js` não existe. A cobertura do A-12 está em `tests/frontend/ajustes-gate-6-6.test.js` e em `tests/frontend/axe/ajustes-gate-navegador.mjs`. `npm test`: 406 testes, 406 passam. No script de navegador, "A-12: foco continua no botão \"editar texto\"" passa, mas "A-12 Reviews depois de salvar: axe sem violações" FALHA com `color-contrast` (serious). Por isso a tarefa voltou para `[ ]`: precisa de correção de contraste (dono: dev-frontend, com designer-ux-a11y) e novo axe sem violações.
    - Evidência (issue #355): a causa era o axe medir a notificação no meio do esmaecimento de 150 ms (`#f9fafc` sobre `#7d89a3`, 3,36:1); as cores finais passam (E11 e E12 em branco sobre marinho, 17,42:1; E12b no hover, branco sobre #52659d, 5,66:1; valor de E12 corrigido na fe 3.7) e nenhum token mudou. Os scripts `catalogo-navegador.mjs` e `ajustes-gate-navegador.mjs` passaram a esperar o fim das animações antes do axe. Rodado: `catalogo-navegador.mjs` 47 ok e 0 FALHA (axe 0 violações a 360, 768, 1024 e 1920 px); `ajustes-gate-navegador.mjs` 68 ok e 0 FALHA (A-12 axe sem violações); `npm test` 412 testes, 412 passam, 0 falham. Antes, na `main`: 4 FALHA no catálogo (um por largura) e 1 FALHA no gate (A-12).
  - [x] 3.7 Revisão de microcopy dos rótulos "útil" e "não útil" (A-14, adiado)
    - Decidir se os rótulos passam a começar por verbo (ex.: "marcar útil") ou se ficam como exceção registrada ao critério 7.4. Se o critério mudar, propor o diff ao `product-owner` antes de alterar. O `aria-label` atual ("marcar como útil") continua.
    - Arquivos: `Prototipo/docs/glossario.md`, `Prototipo/i18n/pt-BR.js`
    - Dono: designer-ux-a11y
    - Revisão: product-owner
    - Depende de: principal 6.6
    - _Requirements: 7.4, 8.8, 14.6_
    - Evidência (issue #349): decisão = manter "útil" e "não útil" como exceção registrada ao critério 7.4 (WCAG 2.5.3: "marcar útil" não está contido em "marcar como útil"; grupo e ícone dão o contexto). Nome do grupo trocado de "Este resultado ajudou?" para "Esta análise foi útil?" (critério 14.6). Diff proposto para 7.4 e 8.8 em `docs/revisoes/identidade-visual.md` (`requirements.md` não alterado; aguarda o `product-owner`). Rodado: `npm test` 412 testes, 412 passam, 0 falham; `node Prototipo/i18n/verificar-microcopy.mjs` 405 textos e 37 rótulos, 0 problema(s). Não rodados: scripts de navegador (axe) e NVDA.
  - [x] 3.8 Revisão visual do dado-chave e dos rótulos dos resumos (A-16, adiado)
    - Avaliar o tamanho do dado-chave quando ele é uma frase (hoje 40 px nos Cards de Mercado), a aparência de controle de "Em resumo", "Números da oportunidade" e "ver como foi calculado" e a caixa inicial desses rótulos. Registrar a decisão no catálogo e propor ao `product-owner` o diff do critério 8.2, se for preciso.
    - Arquivos: `Prototipo/catalogo.html`, `Prototipo/components/card.css`, `docs/revisoes/identidade-visual.md`
    - Dono: designer-ux-a11y
    - Revisão: product-owner, dev-frontend
    - Depende de: principal 6.6
    - _Requirements: 8.2, 8.10, 7.4, 7.10, 3.2_
  - [x] 3.9 Registrar as Properties F9 a F16 no design e na rastreabilidade
    - Incluir em "Correctness Properties" as Properties F9 a F15 já testadas em `tests/frontend/formatacao.property.test.js` (moeda, round-trip, percentual, data, ausência de NaN e "Invalid Date", data relativa só pela Data_Referencia, singular e plural) e a F16 de `tests/frontend/selo-cadastro-guiado.test.js` (cadastro guiado), com o "Validates" de cada uma, e acrescentá-las à tabela "Property → tarefa". Renomear o segundo teste "Property F9" (caso BUG-FMT-1) para caso de regressão da F9.
    - Arquivos: `.kiro/specs/olist-frontend-identidade-visual/design.md`, `.kiro/specs/olist-frontend-identidade-visual/tasks.md`
    - Dono: product-owner
    - Revisão: qa-testes
    - Depende de: 2.13, 4.4
    - _Requirements: 3.8, 10.8, 24.3_

  - [x] 3.10 Remover ou usar os textos "em resumo" que nenhuma tela mostra (A-16, achado da 3.8)
    - Conferir por grep que `amigao.resumo` e `amigao.resumo_rotulos` de `Prototipo/views/_textos.js` não têm uso e removê-los. Se algum uso aparecer, redigir o texto conforme o critério 7.10 (substantivo em caixa de frase, seta, Cor_Marca e alvo de 44 × 44 px). Rodar `npm test` e `node Prototipo/i18n/verificar-microcopy.mjs`.
    - Arquivos: `Prototipo/views/_textos.js`, `Prototipo/views/amigao.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 3.8
    - _Requirements: 7.10, 7.4_
  - [x] 3.11 Atualizar o roteiro e o resultado do aceite com a tela real do Amigão (A-16, achado da 3.8)
    - Ajustar o passo "Abra em resumo" (linha 53 de `docs/aceite/roteiro-prototipo.md`) e a menção em `docs/aceite/resultado-roteiro-aceite.md` ao que a tela mostra de fato (seção "Números da análise" sem título visível), sem alterar o resultado já registrado do aceite.
    - Arquivos: `docs/aceite/roteiro-prototipo.md`, `docs/aceite/resultado-roteiro-aceite.md`
    - Dono: qa-testes
    - Revisão: designer-ux-a11y
    - Depende de: 3.8
    - _Requirements: 7.10, 21.5_
## Sprints 2 a 6: Componentes de transparência e interações entre agentes

- [ ] 4. Sprints 2 a 6: Chat, trilha, sinais e testes de ciclo de vida
  - [x] 4.1 Aparência do Chat_Agente e texto substituído (Sprint 3)
    - Usar bolhas do seller e do agente, indicador de digitação, anúncio só ao final, chips de sugestão, o mesmo componente de Card e o campo fixo na base. Quando `chat.fim` trouxer `substituido`, trocar pelo texto final e anunciar a troca.
    - Arquivos: `Prototipo/components/chat.css`, `Prototipo/components/chat.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 2.4, 2.5
    - _Requirements: 13.1, 13.2, 13.3, 13.4, 13.5, 13.6, 23.5_
  - [x] 4.2 Trilha_Pipeline recolhível (Sprint 3)
    - Mostrar "ver como foi calculado", a lista ordenada com subagente, tipo, status e motivo, e "texto padrão, sem IA" na etapa degradada.
    - Arquivos: `Prototipo/components/trilha.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 2.4, principal 10.2
    - _Requirements: 23.1, 23.2, 23.3, 23.4_
  - [x] 4.3 Nota de sinal e interações entre agentes na interface (Sprint 4)
    - Mostrar a nota com o agente de origem, o motivo de exclusão vindo do Reviews, a identificação só por `cliente_pseudo`, `log_de_jornada` só no Log/Auditoria, a quantidade do grupo de controle e a aba "Análise humana" para o Administrador.
    - Arquivos: `Prototipo/components/sinais.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y, seguranca-lgpd
    - Depende de: 2.4, principal 9.2
    - _Requirements: 24.1, 24.2, 24.4, 24.5, 24.6, 24.7_
  - [x] 4.4 Selo de cadastro guiado no Amigão (Sprint 5)
    - Mostrar o selo "a partir de oportunidade do Olist Plus · Mercado" e os campos reaproveitados.
    - Arquivos: `Prototipo/components/selo.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 2.5
    - _Requirements: 24.3_
  - [x] 4.5 Testes de propriedade do back-end: Properties F1, F2, F3, F4 e F5 (Sprint 6)
    - Cobrir trilha completa, ciclo de vida, idempotência, concorrência de versão e revalidação do texto editado sobre o Serviço de Ações e o Montador de Card.
    - Feito: um teste por Property, para os quatro tipos de Card. F2 a F4 saíram de `tests/propriedades/test_acoes.py`. F5 usa o S7 do Reviews e o S6 da Reativação reais. Defeito aberto, em `xfail(strict=True)`: o Card `invalido` do Amigão traz só o S1 na trilha (F1). A Reativação entra na F1 só pelo Montador até o pipeline dela chegar à `main`.
    - Arquivos: `tests/propriedades/test_ciclo_de_vida.py`
    - Dono: qa-testes
    - Revisão: dev-backend
    - Depende de: principal 10.5, principal 16.3, principal 20.2
    - _Requirements: 23.1, 23.2, 25.1, 25.2, 25.3, 25.4, 25.5, 25.6_
  - [x] 4.6 Teste de propriedade dos sinais sem PII: Property F6 (Sprint 4)
    - Arquivos: `tests/propriedades/test_sinais_sem_pii.py`
    - Dono: qa-testes
    - Revisão: seguranca-lgpd
    - Depende de: principal 9.2, principal 15.3
    - _Requirements: 24.4_
  - [x] 4.7 Teste de propriedade do streaming validado: Property F7 (Sprint 3)
    - Arquivos: `tests/propriedades/test_streaming_validado.py`
    - Dono: qa-testes
    - Revisão: engenheiro-ia
    - Depende de: principal 14.3
    - _Requirements: 23.5_
  - [x] 4.8 Teste de integração do cenário integrado com Data_Referencia fixa (Sprint 6)
    - Arquivos: `tests/integracao/test_cenario_integrado.py`
    - Dono: qa-testes
    - Revisão: dev-backend, dev-frontend
    - Depende de: principal 20.4, 4.3
    - _Requirements: 24.1, 24.2, 24.3_
  - [x] 4.9 "Por que esta decisão" (`decisoes`) e aviso de dado sensível no Card (Sprint 3)
    - Mostrar, junto à trilha, a ação "por que esta decisão" com a lista recebida em `decisoes` (regra, valor, limiar e resultado, só em texto formatado, sem cálculo no Painel) e o aviso "dado sensível: processado só em modelo local ou simulado" quando o Card indicar `dado_sensivel`. Usar dados simulados no `api.js` até a principal 10.2.
    - Arquivos: `Prototipo/components/decisoes.js`, `Prototipo/components/card.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y, seguranca-lgpd
    - Depende de: 2.4, 4.2, principal 2.5
    - _Requirements: 23.6, 23.7_
  - [x] 4.10 Ação "registrar pedido de opt-out do cliente" com confirmação (Sprint 4 no Reviews e Sprint 6 na Reativação)
    - Exibir a ação como botão secundário quando estiver em `acoes_permitidas`, pedir confirmação com a explicação de que a Plataforma deixará de sugerir contato ao cliente e enviar com `id_acao` novo, sem tratar `opt_out` como ação pública.
    - Arquivos: `Prototipo/components/acoes.js`, `Prototipo/views/reviews.js`, `Prototipo/views/reativacao.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y, seguranca-lgpd
    - Depende de: 2.8, 2.9, principal 2.5, principal 16.5
    - _Requirements: 25.8_
  - [x] 4.11 Testes de exemplo de `decisoes`, aviso de dado sensível e opt-out (Sprint 6)
    - Verificar que o Painel exibe exatamente os valores recebidos em `decisoes` sem recalcular, que o aviso aparece só com `dado_sensivel` verdadeiro e que a ação de opt-out pede confirmação e envia um `id_acao` reutilizado em nova tentativa.
    - Arquivos: `tests/frontend/decisoes.test.js`, `tests/frontend/opt-out.test.js`
    - Dono: qa-testes
    - Revisão: dev-frontend
    - Depende de: 4.9, 4.10
    - _Requirements: 23.6, 23.7, 25.8_
  - [x] 4.12 "desfazer" na notificação de ações reversíveis (Sprint 3, gate 6.6, A-02)
    - Passar `aoDesfazer` ao componente de notificação nas ações reversíveis do Amigão (e do Mercado na Sprint 5), enviar a reversão definida na principal 13.7 com `id_acao` novo, trocar o Card pela versão devolvida com as ações de volta e anunciar o resultado. Usar a reversão simulada no `api.js` até a principal 13.8. Cobrir com teste de exemplo.
    - Arquivos: `Prototipo/components/notificacao.js`, `Prototipo/components/acoes.js`, `Prototipo/views/amigao.js`, `Prototipo/api-simulada.js`, `tests/frontend/desfazer.test.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y, arquiteto-python
    - Depende de: 2.8, 2.9, principal 13.7
    - _Requirements: 12.6, 12.10, 25.4, 25.7_

## Sprint 7: Acessibilidade, desempenho e consistência

- [ ] 5. Sprint 7: Acessibilidade, desempenho e consistência
  - [x] 5.1 Verificação automática com axe em todas as telas e no catálogo
    - Arquivos: `tests/frontend/a11y.test.js`
    - Dono: qa-testes
    - Revisão: designer-ux-a11y
    - Depende de: 3.3
    - _Requirements: 20.7_
  - [x] 5.2 Roteiro manual de acessibilidade
    - Cobrir NVDA, teclado, zoom de 200%, espaçamento de texto e contraste em uso. A execução fica com o usuário, porque a validação manual é obrigatória.
    - Entregue (issue #178): roteiro com registro da execução (leitor, versão, navegador, sistema, commit), teclas de NVDA e Orca, passos numerados por tela (casca C1 a C14, Início, Amigão, Reviews + Alertas, Mercado, Reativação, Log/Auditoria e Configurações) com o que deve ser ouvido, matriz por tela de zoom de 200% e 400% (WCAG 1.4.10), espaçamento de texto (favorito com os valores do FE Req 20.5) e contraste em uso com os IDs de `Prototipo/theme/contraste.md`, registro de falhas e fechamento para o gate 23.10 (#410). Inclui as 11 linhas da seção 8 de `docs/aceite/roteiro-prototipo.md`, marcadas "(8.n)", e os achados conhecidos: contador acima de 300 e "aprovar mensagem" desabilitado (RTELA-P7, P8), checks do S6 e `aria-describedby` do campo da mensagem, "ver mais" (RTELA-P9), chat, desfazer e A-12. Não executado: a execução com leitor de tela é do usuário no gate 23.10.
    - Arquivos: `docs/aceite/roteiro-acessibilidade.md`
    - Dono: designer-ux-a11y
    - Revisão: qa-testes
    - Depende de: 3.3
    - _Requirements: 20.5, 3.10, 2.8, 7.8_
  - [ ] 5.3 Desempenho
    - Aplicar `import()` por tela, imagens e ícones vetoriais com dimensões declaradas e carregamento do Amigão em até 100 ms, e medir LCP, CLS e INP em perfil móvel 4G.
    - Arquivos: `Prototipo/app.js`, `docs/aceite/desempenho.md`
    - Dono: dev-frontend
    - Revisão: qa-testes
    - Depende de: 3.3
    - _Requirements: 19.1, 19.2, 19.3, 19.4, 19.6, 19.7_
    - Evidência (issue #179): `node tests/frontend/medir-desempenho.mjs`, com HTTP/2, gzip, CPU 4× e mediana de 3 repetições. Mudanças: casca e primeira tela montadas juntas (`app.js`), mais `modulepreload` e pré-carga da tela do endereço (`index.html`). CLS de 0,20 a 0,31 caiu para 0,000 em todas as telas. INP de 40 a 56 ms. Carregamento do Amigão em 17 ms. Nenhuma tela não visitada é baixada. LCP da Início: no 4G rápido, 1524 ms antes e 1052 ms depois. No 4G lento (Lighthouse), 4292 ms antes e **2660 ms depois, acima da meta de 2,5 s**; sem o atraso da API simulada, 2224 ms. A decisão sobre o perfil do critério 19.1 está em aberto para o `product-owner` em `docs/decisoes/desempenho-front-end.md`. `npm test`: 517 testes, 517 passam. Os 21 scripts `*-navegador.mjs` dão código 0.
  - [x] 5.4 Gráficos com alternativa textual em tabela
    - Arquivos: `Prototipo/components/grafico.js`, `Prototipo/components/grafico.css`, `tests/frontend/grafico.test.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 2.7
    - _Requirements: 20.6_
  - [x] 5.5 Revisão de identidade e microcopy em todas as telas
    - Conferir nomes dos agentes, ícones, tom de voz e ausência de nomes de produto e de textos promocionais do site.
    - Entregue (issue #181): seção "Fe 5.5" de `docs/revisoes/identidade-visual.md`, com os achados ID-01 a ID-24 das 7 telas. Corrigidos pelo designer-ux-a11y: ícone próprio do grupo Olist Plus (`badge-plus`), termos do glossário no Início, `opt_out` e `fora_da_janela` fora de `SINAIS.exclusao.motivos`, termo e dica de "chance de nova compra" (RTELA-P4), E12 e E12b alinhados entre `verificar-contraste.mjs` e `contraste.md`, e o verificador de microcopy cobrindo `views/_textos.js`. O restante ficou como pendência com dono no documento.
    - Evidência: `verificar-microcopy.mjs` com 592 textos e 44 rótulos, 0 problemas; `verificar-contraste.mjs` com 77 combinações de uso, 0 reprovadas; `npm test` com 513 testes, 513 passam; `telas-navegador.mjs` com 147 ok e 0 FALHA (`a11y-navegador.mjs` ainda não existe nesta base); `catalogo-navegador.mjs`, `layout-navegador.mjs`, `reativacao-navegador.mjs` e `sinais-navegador.mjs` com 0 FALHA.
    - Arquivos: `docs/revisoes/identidade-visual.md`
    - Dono: designer-ux-a11y
    - Revisão: product-owner
    - Depende de: 3.3
    - _Requirements: 14.1, 14.5, 14.7, 15.7, 22.1, 22.2_
  - [ ] 5.6 GATE: ajustes visuais da validação do protótipo registrados nesta spec
    - Registrar os pedidos do usuário como alterações a `requirements.md` e `design.md` desta spec antes do Painel final.
    - Os ajustes do gate 6.6 (A-01 a A-16) já foram registrados nesta spec na principal 6.6. Falta registrar o resultado das revisões 3.7 e 3.8 e o que surgir no aceite final.
    - Parte 1 feita (issue #182): os ajustes aceitos nas revisões 3.7 e 3.8 e nas tarefas seguintes entraram na spec. `requirements.md`: critérios 7.4 e 8.8 alterados pelo diff da 3.7, critério novo 10.11 (contador "n de 300 caracteres", RTELA-P8 da principal 20.5) e premissas atualizadas. `design.md`: linha A-14 resolvida, seção "Ajustes visuais aceitos depois do gate 6.6" e seção "Premissas pendentes de confirmação do usuário (fe 5.6)" (RAPI-P1 a P17, RTELA-P1 a P11, RCHAT-P1 a P12, MA-P1 a MA-P15, k sem limite no S3, Grupo_Controle ao longo do tempo e gatilhos da Reativação). Na spec principal, o critério 43.3 e a linha 43.3 do design passaram a "n de 300 caracteres".
    - Parte 2 pendente, por isso a tarefa continua `[ ]`: registrar os achados do aceite do usuário nos gates principal 22.5, 23.10 e 23.9 como alterações a esta spec, depois que esses gates rodarem.
    - Arquivos: `.kiro/specs/olist-frontend-identidade-visual/requirements.md`, `design.md`
    - Dono: product-owner
    - Revisão: designer-ux-a11y
    - Depende de: principal 6.6
    - _Requirements: 21.5_

## Cobertura

### Requisito → tarefas

| Requisito | Tarefas |
|---|---|
| 1 Tokens de design | 1.2, 3.5 |
| 2 Paleta e uso por contexto | 1.1, 1.3, 5.2 |
| 3 Tipografia | 1.4, 2.11, 2.13, 3.8, 3.9, 5.2 |
| 4 Cabeçalho e Barra_Aviso | 2.1, 3.4 |
| 5 Barra lateral e navegação | 2.1 |
| 6 Tela Início | 3.2 |
| 7 Botões e links | 2.12, 3.3, 3.7, 3.8, 3.10, 3.11, 5.2, 5.6 |
| 8 Cards e Destaque_Agente | 2.4, 3.4, 3.7, 3.8, 5.6 |
| 9 Selos e chips | 2.5, 3.5 |
| 10 Formulários | 2.6, 2.13, 3.9, principal 14.6 (10.10), principal 20.5 e 5.6 (10.11) |
| 11 Listas, tabelas e caixa de entrada | 2.7, 3.4 |
| 12 Modais e notificações | 2.8, 3.4, 4.12 (12.9 já atendido pelo protótipo, principal 6.4) |
| 13 Chat_Agente: aparência | 4.1 |
| 14 Tom de voz e microcopy | 1.5, 3.5, 3.7, 5.5, principal 14.7 (14.9) |
| 15 Ícones, ilustrações e marca | 1.6, 2.2, 3.2, 5.5 |
| 16 Rodapé institucional | 2.2 |
| 17 Layout responsivo | 2.3 |
| 18 Movimento e animação | 2.10 |
| 19 Desempenho de front-end | 1.4, 5.3 |
| 20 Acessibilidade visual complementar | 2.1, 3.6, 5.1, 5.2, 5.4, principal 23.10 |
| 21 Consistência entre protótipo e Painel | 1.2, 3.1, 3.3, 5.6, principal 6.6 |
| 22 Nomes e identidade dos agentes | 1.6, 2.4, 3.3, 5.5 |
| 23 Trilha do pipeline | 4.1, 4.2, 4.5, 4.7, 4.9, 4.11 |
| 24 Interações entre agentes | 3.9, 4.3, 4.4, 4.6, 4.8 |
| 25 Ações e ciclo de vida | 2.9, 2.14, 4.5, 4.10, 4.11, 4.12 |

### Property → tarefa

| Property | Tarefa |
|---|---|
| F1 Trilha completa | 4.5 (`tests/propriedades/test_ciclo_de_vida.py`) |
| F2 Ações permitidas seguem o ciclo de vida | 4.5 (`tests/propriedades/test_ciclo_de_vida.py`) |
| F3 Idempotência das ações | 4.5 (`tests/propriedades/test_ciclo_de_vida.py`) |
| F4 Concorrência de versão | 4.5 (`tests/propriedades/test_ciclo_de_vida.py`) |
| F5 Texto editado sempre revalidado | 4.5 (`tests/propriedades/test_ciclo_de_vida.py`) |
| F6 Sinais com chave sem PII | 4.6 |
| F7 Streaming só com frases validadas | 4.7 |
| F8 Painel não exibe ação fora da lista | 2.14 |
| F9 Moeda no formato R$ 1.234,56 | 2.13 |
| F10 Round-trip de moeda e de número com vírgula | 2.13 |
| F11 Percentual no formato 12,5% | 2.13 |
| F12 Data no formato dd/mm/aaaa | 2.13 |
| F13 Nenhuma saída com valor técnico | 2.13 |
| F14 Data relativa só pela Data_Referencia | 2.13 |
| F15 Singular só para 1 | 2.13 |
| F16 Cadastro guiado mostra só o que o rascunho traz | 4.4 |

## Decisões em aberto que afetam o backlog

| Decisão | Padrão provisório usado no backlog | Tarefas afetadas |
|---|---|---|
| D3 Framework de front-end (spec principal) | JS puro com ES modules | todas as tarefas de `Prototipo/` |
| Biblioteca de ícones | Decidida no ADR-002: Lucide em sprite SVG local | 1.6, 2.1, 2.4 |
| Campos aditivos `decisoes` e `dado_sensivel` do Card, e nome da ação `registrar_pedido_opt_out` | Simulados no `api.js` até a principal 2.5 fixar o contrato | 4.9, 4.10, 4.11 |
| F-D7 Tokens oficiais, fonte Soleil e logotipo | Tokens extraídos do olist.com, Plus Jakarta Sans e nome em texto | 1.2, 1.4, 2.2 |
| F-D1 a F-D6 | Ver a spec principal. F-D4 agora distingue `risco_logistico_alto` (90 dias) de `atendimento_recentemente_aberto` (30 dias, provisório) | 4.3, 4.5, 4.6 |
| Hospedagem (FE Req 19) | Medição local em perfil 4G simulado | 5.3 |
| Limite da pilha de avisos (FE 12.8, gate 6.6) | Até 3 avisos visíveis | 3.4 |
| Rótulos "útil" e "não útil" e dado-chave (A-14, A-16) | Resolvidos: critérios 7.10 e 8.10 (3.8) e 7.4 e 8.8 (3.7, registrados na 5.6) | 3.7, 3.8, 5.6 |
| Premissas das tarefas principais 19.4, 19.3, 20.4, 20.5, 20.7 e 21.1 (RAPI, RTELA, RCHAT, MA, k do S3, Grupo_Controle, gatilhos da Reativação) | Padrões provisórios listados no `design.md`, "Premissas pendentes de confirmação do usuário (fe 5.6)". Aguardam o usuário | 5.6 (parte 2), principal 21.4, 23.3, 23.6 |
