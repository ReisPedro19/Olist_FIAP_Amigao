# Resultado da execução do roteiro de aceite do protótipo

Roteiro: `docs/aceite/roteiro-prototipo.md` (tarefa 6.5). Executado por `qa-testes`, de forma automatizada.

- **Ferramenta:** Playwright + Chromium headless (1280×900, salvo onde indicado), axe-core 4.x (WCAG 2.0/2.1 A e AA).
- **Servidor:** `python3 -m http.server 8011` em `Prototipo/` (parado ao final). Nenhum arquivo do repositório foi alterado.
- **Scripts e dados brutos:** `/tmp/qa-rot/*.mjs`, `/tmp/qa-rot/*.json`, `/tmp/qa-rot/corpus.json` (texto de 39 estados de tela).
- **Prints (68):** `/tmp/qa-rot/prints/` (prefixos `f1-` a `f7-` = fluxos, `s4-` estados, `s5-` teclado, `s6-` zoom e 360 px, `s7-` checklist visual).
- **Navegador:** Chromium do Playwright 1255. **Leitor de tela:** não usado.
- **Quem executou / data:** agente `qa-testes`, execução automatizada.

Legenda: **OK** = observado igual ao esperado. **DIVERGÊNCIA** = observado diferente (remete a um ID A-nn da seção 9). "Precisa do usuário" = depende de julgamento humano ou de leitor de tela real.

Resumo: 7 fluxos percorridos, 6 estados vistos, teclado nas 7 telas sem armadilha de foco, axe sem violações nas 7 telas em 1280 e 360 px. Há **16 divergências** (0 Bloqueia, 7 Importante, 9 Detalhe).

---

## Seção 3. Fluxos principais

### F1. Aplicar o preço sugerido (Amigão)

| # | Esperado | Observado | Resultado |
|---|---|---|---|
| 1 | "Suas análises", Card "Análise do preço", preço em destaque | h2 "Suas análises"; Card "Análise do preço"; "R$ 110,65" em destaque | OK |
| 2 | "em resumo" mostra faixa, frete, risco, confiança (texto do roteiro de 2026-12; ver nota de correção de 2026-12-23 abaixo) | O rótulo é "Em resumo" (maiúscula). Mostra faixa R$ 55,00 a R$ 169,90, frete R$ 16,62, risco média, confiança alta | OK |
| 3 | Trilha com etapas, tipo e resultado | 6 etapas "S1 · normalizador · regra · ok" até "S6 · explicador_amigao · IA · ok" | OK |
| 4 | Janela "Aplicar o preço sugerido?" com confirmar e cancelar | Janela com o título certo e botões "cancelar" e "aplicar preço sugerido". Não existe botão "confirmar" | DIVERGÊNCIA (A-01) |
| 5 | Janela fecha, aviso "Preço sugerido aplicado.", Card "Decisão registrada" | Confirmado: janela fecha, toast correto, "Decisão registrada: Preço sugerido aplicado (R$ 110,65)", estado "decidido" | OK |
| 6 | "desfazer" no aviso, se ainda estiver na tela; decisão desfeita | O aviso só tem o botão de fechar. Não há "desfazer" (nenhuma tela passa `aoDesfazer` ao componente). O Card fica sem ações até recarregar a página | DIVERGÊNCIA (A-02) |
| 7 | Ajustar com `92,50` mostra preço ajustado. `abc` mostra erro no campo | `92,50`: "Decisão registrada: Preço ajustado (R$ 92,50)". `abc`: nenhuma mensagem no campo, sem `aria-invalid`. Surge só um toast genérico "Alguns dados enviados estão incorretos… código c-sim-0001" | DIVERGÊNCIA (A-03) |

Prints: `f1-1-amigao.png`, `f1-3-trilha.png`, `f1-4-modal.png`, `f1-5-aplicado.png`, `f1-7b-invalido.png`, `f1-7c-ajustado.png`.

### F2. Tratar um caso (Reviews + Alertas)

| # | Esperado | Observado | Resultado |
|---|---|---|---|
| 1 | Lista de 3 casos com selos de gravidade e situação; primeiro no detalhe | 3 casos com "severidade média/alta" e "aberto/escalado". O primeiro vem selecionado. **A coluna da lista tem só 387 px em 1280 px e o título do caso quebra letra por letra** ("Atr/as/o/na…"). Em 1024 px o título fica com largura 0 | DIVERGÊNCIA (A-04) |
| 2 | Detalhe com resumo, mensagem do cliente com PII ocultada e rascunho editável | Resumo e rascunho editável presentes. O caso 1 (atraso) **não mostra mensagem do cliente**. Ela só aparece no caso 2 ("Mensagem do cliente (dados pessoais ocultados)") | DIVERGÊNCIA (A-05) |
| 3 | Editar e salvar mostra "Texto salvo." e contador de 3 frases | Com texto de até 3 frases: toast "Texto salvo." e contador "3 de 3 frases". Com 4 frases: sem toast, contador "4 de 3 frases" e lista de motivos "O texto passou do limite de frases" | OK |
| 4 | `fale comigo em teste@exemplo.com` recusado com a lista de motivos | "O texto não passou na revisão automática: O texto traz dado pessoal. Remova nomes, e-mails e telefones." (região `role="alert"`). O campo não recebe `aria-invalid` | OK (ver A-03 para `aria-invalid`) |
| 5 | Confirmação; "Texto aprovado."; nada é enviado | Janela "Aprovar este texto?… A Plataforma não envia nada ao cliente." Toast "Texto aprovado." | OK |
| 6 | Caso escalado: aviso de atendimento humano com motivo, sem aprovar nem editar | "Este caso foi para atendimento humano. Motivo: tom severo do cliente." Sem botões de aprovar ou editar | OK |
| 7 | Caso sem autorização: pode editar, sem aprovar | "O cliente não autorizou receber mensagens. Você pode editar o texto, mas não aprovar o uso." Há "editar texto" e não há "aprovar" | OK |
| 8 | Filtros mudam a lista; foco fica no filtro; vazio mostra "Nenhum item com estes filtros" | Filtro "escalado" deixa 1 item e o foco fica no chip. A combinação com "Avaliação baixa" mostra "Nenhum item com estes filtros" | OK |

Prints: `f2-1-caixa.png`, `f2-3-4frases.png`, `f2-4-recusado.png`, `f2-5-confirma.png`, `f2-5-aprovado.png`, `f2-6-escalado.png`, `f2-7-sem-autorizacao.png`, `f2-8-filtro-vazio.png`.

### F3. Seguir uma oportunidade (Mercado)

| # | Esperado | Observado | Resultado |
|---|---|---|---|
| 1 | "Oportunidades da semana", 5 Cards, "atingiram o piso de qualidade", "Relatório semanal" | 5 Cards. Texto "45 oportunidades atingiram o piso de qualidade." A seção "Relatório semanal" existe, mas só traz "Gerado em 17/10/2018." | OK (ver A-06 sobre o relatório vazio) |
| 2 | "Números da oportunidade" com valores em pt-BR | Concorrentes 88, Concentração nos 10 maiores 50,2%, Frete médio R$ 17,90, Prazo médio 6,5 | OK |
| 3 | "Oportunidade seguida." e "Cadastro guiado" com categoria, destino, faixa; preço vazio | Toast correto. Cadastro guiado: categoria `cama_mesa_banho`, destino SP, faixa "R$ 43,99 a R$ 99,99 (17/10/2018)", "O preço fica vazio até você decidir." A categoria aparece com identificador interno (`cama_mesa_banho`) | OK (ver A-07) |
| 4 | Ignorar: aviso e Card muda | Toast "Oportunidade ignorada." Estado "ignorada" | OK |
| 5 | Registrar interesse: "Interesse registrado." | Toast correto. Estado "interesse registrado" | OK |

Prints: `f3-1-mercado.png`, `f3-3-seguir.png`, `f3-5-interesse.png`. Os toasts de 6 s ficam empilhados e cobrem botões do Card ao lado (visto em `f3-3-seguir.png`; ver A-08).

### F4. Aprovar uma mensagem de reativação

| # | Esperado | Observado | Resultado |
|---|---|---|---|
| 1 | "Resumo da fila" e "Elegíveis"; clientes como `····` + 4 caracteres | Elegíveis 1, fora da fila 2. "Cliente ····b670" | OK |
| 2 | Detalhe com "Mensagem sugerida" e "A Plataforma não envia a mensagem" | Presentes ("A Plataforma não envia a mensagem. Você a usa no seu canal.") | OK |
| 3 | Aprovar e confirmar: "Texto aprovado." | Janela de confirmação e toast "Texto aprovado." | OK |
| 4 | Excluídos com motivo e sem mensagem | "Cliente ····5d67" e "····a849", ambos "não autorizou receber mensagens". Sem botão de aprovar | OK |

Prints: `f4-1-reativacao.png`, `f4-2-detalhe.png`, `f4-4-excluidos.png`.

### F5. Trocar de vendedor

| # | Esperado | Observado | Resultado |
|---|---|---|---|
| 1 | A tela recarrega com dados do Seller 002; foco não pula para o topo | Pela teclas (seta no `select`) o foco continua no seletor e o conteúdo recarrega | OK |
| 2 | Amigão com selo "dados insuficientes" | Selo presente | OK |
| 3 | Mercado e Reativação dizem que é para assinantes | "Este recurso é para assinantes do Olist Plus. Assine para ver as oportunidades do seu perfil." nas duas telas | OK |
| 4 | Reviews: "Nenhum caso aberto" | "Nenhum caso aberto. Novos casos aparecem aqui assim que surgirem." | OK |
| 5 | Volta ao 001 sem restos do 002 | Reviews do 001 volta com 3 casos | OK |

Prints: `f5-2-amigao-002.png`, `f5-3-mercado-002.png`.

### F6. Alterar o modelo de IA (Perfil_LLM)

| # | Esperado | Observado | Resultado |
|---|---|---|---|
| 1 | Tela com "Modelo de IA em uso", "Modo simulado", "Autenticação", tabela de agentes | Todos presentes. Modelo `simulado-padrao`, autenticação "simulada", 4 agentes "ligado" | OK |
| 2 | Aviso diz que a edição chega com o Painel final | "No protótipo, esta tela só mostra o estado atual. A edição chega com o Painel final." | OK |
| 3 | `?papel=seller` esconde Configurações; `#/config` volta ao Início | Menu sem Configurações. `#/config` termina em `#/inicio` ("Seu dia em um só lugar") | OK |
| 4 | Anotar o que se espera da tela | Precisa do usuário | Precisa do usuário |

Prints: `f6-1-config.png`, `f6-3-papel-seller.png`.

### F7. Log/Auditoria

| # | Esperado | Observado | Resultado |
|---|---|---|---|
| 1 | Tabela com quando, agente, etapa, evento, ação, resultado, código; aviso de PII ocultada | 7 colunas corretas. 13 linhas após 2 ações (as ações `aplicar_preco_sugerido` e `editar` aparecem). Aviso "Dados pessoais aparecem ocultados" | OK |
| 2 | Filtro por agente | Filtro "Amigão" deixa só 3 linhas do Amigão; foco continua no chip | OK |

Prints: `f7-1-log.png`, `f7-2-log-filtro.png`.

---

## Seção 4. Estados da tela

| Estado | # | Esperado | Observado | Resultado |
|---|---|---|---|---|
| Carregando | 1 | Quadros cinzas no formato de Card; leitor anuncia "Carregando…" uma vez | Dois Cards esqueleto (`aria-busy`), cada um com `role="status"` e "Carregando o item". Há dois anúncios, não um | DIVERGÊNCIA (A-09) |
| Carregando | 2 | O quadro aparece de novo ao trocar de vendedor | Aparece e some ao chegar os dados | OK |
| Vazio | 1 Amigão | "Nenhuma análise de preço por enquanto…" | "Nenhuma análise de preço por enquanto. Quando você cadastrar um produto, a análise aparece aqui." | OK |
| Vazio | 2 Reviews | "Nenhum caso aberto. Novos casos…" | Texto igual | OK |
| Vazio | 3 Mercado | "Ainda não há vendas comparáveis suficientes…" | Texto igual | OK |
| Vazio | 4 Reativação | "Nenhum cliente para reativar agora…" | "Nenhum cliente para reativar agora. A lista é atualizada a cada **Data_Referencia**." (identificador interno no texto) | OK (ver A-10) |
| Vazio | 5 Log | "Nenhum registro para estes filtros." | Texto igual | OK |
| Vazio | 6 Início | "Nada pendente por aqui" | Presente. Indicadores mostram 0 | OK |
| Erro | 1 | Mensagem em duas partes, código e "tentar de novo" | "Não foi possível concluir esta operação. Tente de novo em alguns segundos. Se continuar, informe o código c-sim-0001." + botão | OK |
| Erro | 2 | Tentar de novo carrega e falha sem travar | Esqueleto durante a nova tentativa e erro de novo | OK |
| Erro | 3 | Mesmo comportamento em Reviews, Mercado, Reativação | Confirmado (códigos c-sim-0003, -0005, -0007) | OK |
| Erro | 4 | Código em texto, fácil de copiar | Texto em `<p>`, `user-select: auto` | OK |
| Fallback | 1 | Selo "fallback" com nome do modelo e "Modo simulado" | "fallback: simulado-reserva" e "Modo simulado" | OK |
| Fallback | 2 | Trilha completa | 6 etapas | OK |
| Fallback | 3 | Entender "fallback" sem ajuda | Precisa do usuário. Opinião do QA em A-11 | Precisa do usuário |
| Fallback | 4 | Reviews e Reativação mostram o mesmo selo | Confirmado nas duas | OK |
| Insuficientes | 1 | Selos "dados insuficientes", "texto padrão, sem IA", confiança baixa | Todos presentes (23 vendas comparáveis) | OK |
| Insuficientes | 2 | Aviso "Há poucas vendas comparáveis para este resultado. Use como referência e decida com cuidado." | Frase exata presente no fim do Card | OK |
| Insuficientes | 3 | Sem "aplicar preço sugerido" | Ações: ajustar preço, ignorar recomendação, útil, não útil | OK |
| Sem permissão | 1 | Mensagem de assinantes | Confirmada (ver F5.3) | OK |
| Sem permissão | 2 | `?papel=seller#/config` volta ao Início | `#/inicio`, h1 "Seu dia em um só lugar" | OK |

Prints: `s4-carregando.png`, `s4-carregando-troca.png`, `s4-vazio-*.png` (6), `s4-erro-*.png` (4), `s4-fallback-*.png` (3), `s4-insuficiente.png`.

---

## Seção 5. Navegação por teclado

| # | Esperado | Observado | Resultado |
|---|---|---|---|
| 1 | Tab mostra "pular para o conteúdo" | Primeiro foco no link, visível em (8, 8), 201×60 px | OK |
| 2 | Enter leva ao conteúdo principal | Foco em `main#principal` | OK |
| 3 | Tab percorre tudo em ordem lógica, sem prender | Início: 20 paradas (pular, 7 itens do menu, fechar aviso, vendedor, 3 destaques, 4 botões "conhecer/ver", 3 links do rodapé) e volta ao topo. Nenhuma parada invisível | OK |
| 4 | Contorno visível, também em fundo escuro | `outline` sólido de 3 px com 2 px de afastamento: azul `#0a4ee4` em fundo claro, azul-água `#8dd7d7` na barra marinho. Conferido em 7 tipos de controle | OK |
| 5 | Enter no menu: foco vai ao título e a aba muda | Foco em `h1#titulo-reviews`; título "Reviews + Alertas \| Olist Intelligent Marketplace". Mesmo em Mercado | OK |
| 6 | Enter abre a janela e o foco entra | Foco no botão "cancelar" dentro da janela | OK |
| 7 | Tab e Shift+Tab ficam na janela | 8×Tab e 4×Shift+Tab sempre dentro | OK |
| 8 | Esc fecha e devolve o foco ao botão | Janela fecha; foco volta a "aplicar preço sugerido" | OK |
| 9 | Enter ou Espaço liga o filtro e o foco fica | `aria-pressed` true/false alternando; foco continua no chip | OK |
| 10 | Enter abre o detalhe; em tela estreita, voltar leva à lista | 1280 px: detalhe aberto com foco em "Caso". 360 px: vista "detalhe" e "voltar para a lista" retorna à lista com foco no item | OK |
| 11 | Resultado anunciado sem tirar o foco do lugar | O toast "Texto salvo." vai à região `role="status"` `aria-live="polite"` (correto). O foco sai do botão "editar texto" e vai ao título do Card (`h3`), porque a tela é redesenhada | DIVERGÊNCIA (A-12) |
| 12 | Menu em 360 px abre sobre a tela, prende o foco e fecha com Esc | `aria-expanded` true; 14×Tab dentro da barra; Esc fecha e devolve o foco a "abrir menu" | OK |
| 13 | Nada só funciona com o mouse | Nenhum elemento clicável fora da ordem de foco nas 7 telas (só filhos de botões com `cursor: pointer`) | OK |

Prints: `s5-1-pular.png`, `s5-4-foco-escuro.png`, `s5-4-foco-claro.png`, `s5-10-detalhe-360.png`, `s5-12-menu-aberto.png`.
Extra: axe-core (WCAG 2.1 A e AA) em 7 telas × 2 larguras (1280 e 360): **0 violações**.

---

## Seção 6. Responsividade e zoom

| # | Esperado | Observado | Resultado |
|---|---|---|---|
| 1 | Zoom 200% sem corte nem rolagem horizontal | Simulado com viewport de 640 px (1280 px a 200%). 7 telas com `scrollWidth` = `clientWidth` = 640; nenhum elemento passa da borda (fora de tabelas). Botão de menu visível | OK |
| 2 | 360 px: menu vira botão; lista e detalhe uma tela por vez | 7 telas sem rolagem horizontal. Barra lateral fora da tela e botão "abrir menu" visível. Reviews mostra lista; ao escolher um caso, só o detalhe | OK |
| 3 | Aumentar a letra do navegador mantém legibilidade | Com `html` a 200%: corpo 32 px, h1 64 px, sem rolagem horizontal. A tela ainda usa `rem` | OK |

Prints: `s6-zoom200-<tela>.png` (7), `s6-360-<tela>.png` (7), `s6-360-reviews-lista.png`, `s6-360-reviews-detalhe.png`, `s6-fonte-200.png`. O print de 360 px do log (conferido visualmente) mostra a tabela em formato de cartões, legível.

---

## Seção 7. Checklist visual do Tema_Olist

| # | Esperado | Observado | Resultado |
|---|---|---|---|
| 1 | Marinho no menu e títulos, azul de marca nos botões principais | Barra `rgb(0,22,71)`, h1/h2 `rgb(0,22,71)`, botão primário `rgb(10,78,228)` | OK |
| 2 | Azul-água só sobre fundo escuro | Único uso: ícone de Mercado na barra marinho (`#8dd7d7` sobre `#001647`) | OK |
| 3 | Laranja só com texto marinho | Único uso: barra "Modo simulado" (`#f0a028`) com texto `rgb(0,22,71)` | OK |
| 4 | Fundo da área de conteúdo neutro e claro, sem branco puro em tudo | `body` `rgb(244,246,250)`; Cards brancos sobre ele | OK |
| 5 | Botões em pílula | `border-radius: 100px` (primário e secundário); chips e selos também | OK |
| 6 | Cards com cantos arredondados, borda superior na cor do agente e sombra leve | Raio 16 px; borda superior de 4 px na cor do agente; **`box-shadow: none`** em todos os Cards e listas (0 elementos com sombra) | DIVERGÊNCIA (A-13) |
| 7 | Cor do agente só no ícone e na borda superior | Ícone e borda do Card com a cor do agente (azul, âmbar, verde-água escuro, verde). Título do Card em marinho | OK |
| 8 | Ícone por agente | Amigão `tag`, Reviews `message-square-warning`, Mercado `chart-column`, Reativação `refresh-cw`. Conferido nos Cards e no menu | OK |
| 9 | Estados com cor e ícone ou texto | Todos os `.selo`, `.barra-aviso` e `.notificacao` das 7 telas têm ícone e texto | OK |
| 10 | Plus Jakarta Sans, 16 px, números tabulares | `document.fonts`: Plus Jakarta Sans 400 e 700 carregadas; corpo 16 px; `font-variant-numeric: tabular-nums` nos números | OK |
| 11 | pt-BR: `R$ 1.234,56`, `12,5%`, `17/10/2018` | 21 valores distintos em 39 estados: todos em `R$ 110,65`, `50,2%`, `17/10/2018`. Únicas exceções são as versões "Painel 0.1.0" e "Contrato da API 1.0.0" (não são valores) | OK |
| 12 | Rótulos em minúsculas, começam por verbo, até 4 palavras | 20 rótulos distintos, nenhum com mais de 4 palavras e nenhum com maiúscula, exceto nomes próprios ("conhecer o Amigão", "conhecer o Mercado"). "útil" e "não útil" não começam por verbo | DIVERGÊNCIA (A-14, Detalhe) |
| 13 | "você", sem emoji, sem "!", sem jargão | Nenhum emoji nem "!" em 39 estados; "p25/p75" ausentes. Há o identificador `Data_Referencia` (Reativação vazio) e a palavra "Card" ("Ainda não há Card deste agente.", Início do Seller 002) | DIVERGÊNCIA (A-10) |
| 14 | Sem Lis, ERP, PDV, Envios | Nenhuma ocorrência em 39 estados | OK |
| 15 | Etapas internas só na trilha, log e Configurações | Nenhum identificador `snake_case` fora desses lugares. Ressalva: `cama_mesa_banho` no Cadastro guiado e códigos de ação `aplicar_preco_sugerido` aparecem no log (permitido) | OK (ver A-07) |
| 16 | Sem nome, e-mail, telefone ou código de cliente completo | Nenhum e-mail, telefone, CPF ou ID de 32 caracteres. Clientes só como `····b670`, `····5d67`, `····a849` | OK |
| 17 | Avisos "Modo simulado" e "dados de exemplo" sempre visíveis | Em 1280 px as duas barras e o selo do cabeçalho estão em todas as telas, e o cabeçalho com o selo "Modo simulado" fica fixo ao rolar. Porém: (a) a barra "dados de exemplo" pode ser fechada e só volta ao recarregar; (b) a barra "Modo simulado" rola para fora; (c) em 360 px o selo do cabeçalho não aparece | DIVERGÊNCIA (A-15) |
| 18 | Visual transmite confiança e clareza | Precisa do usuário. Observações do QA em A-16 | Precisa do usuário |

Prints: `s7-17-avisos.png`, `s7-17-rolado.png`, `reviews-1280-viewport.png`, `reviews-640-viewport.png`.

---

## Seção 8. Leitor de tela

Não executada. Exige NVDA ou Orca com uma pessoa. **Precisa do usuário** em todas as 11 linhas. Apoio automatizado (não substitui o teste): axe sem violações; Cards esqueleto com `role="status"`; regiões de aviso `role="status"`/`aria-live="polite"`; botões "útil" e "não útil" com `aria-label="marcar como útil"` e `"marcar como não útil"`; tabelas com `caption` e `th scope`; campo de texto recusado **sem `aria-invalid`** (A-03).

## Seção 10. Fechamento (preenchimento sugerido)

| Pergunta | Resposta |
|---|---|
| Os 7 fluxos da seção 3 foram percorridos? | Sim (F6.4 e a opinião do usuário pendentes) |
| Os 5 estados da seção 4 foram vistos? | Sim (carregando, vazio, erro, fallback, dados insuficientes e sem permissão) |
| A navegação só por teclado funciona nas 7 telas? | Sim, com o ajuste A-12 |
| O leitor de tela foi testado? | Não. Precisa do usuário |
| O protótipo pode virar o Painel final? | **Sim, com ajustes.** A-04 e A-02 devem ser resolvidos antes |

---

## Seção 9. Registro de ajustes

**Quem executou:** `qa-testes` (automatizado) **Data:** execução desta sessão
**Navegador e versão:** Chromium (Playwright 1255), headless **Leitor de tela e versão:** não usado

| ID | Onde (tela, fluxo ou estado) | Passo do roteiro | O que viu | O que quer | Gravidade | Decisão do product-owner |
|---|---|---|---|---|---|---|
| A-01 | Amigão, janela "Aplicar o preço sugerido?" | F1.4 | Botões "cancelar" e "aplicar preço sugerido". O roteiro e o requisito falam em "confirmar" | Alinhar roteiro ou botão: o rótulo repetir a ação é aceitável, mas o roteiro deve dizer isso. Decidir qual vale | Detalhe | |
| A-02 | Amigão, aviso de "Preço sugerido aplicado." | F1.6 | Não há "desfazer". O componente de aviso suporta, mas nenhuma tela passa `aoDesfazer`. Depois de decidir, o Card fica sem ações até recarregar a página | Em ações reversíveis (aplicar preço, ignorar oportunidade), oferecer "desfazer" no aviso (FE Req 12) e devolver as ações ao Card | Importante | |
| A-03 | Amigão (campo de preço) e Reviews (campo de texto) | F1.7, F2.4, 8.7 | Valor inválido `abc` não mostra erro no campo; só um toast genérico "Alguns dados enviados estão incorretos…". Campo sem `aria-invalid` nem mensagem associada, nem no texto recusado de Reviews | Mensagem de erro no próprio campo (ex.: "Digite um valor com vírgula, como 92,50."), `aria-invalid="true"` e `aria-describedby` apontando para ela | Importante | |
| A-04 | Reviews + Alertas, lista de casos, 1024 a 1440 px | F2.1 | Lista com 387 px em 1280 px (285 px em 1024): o título do caso quebra letra por letra ("Atr/as/o/na/ent/reg/a") e o resumo também, pois o selo, a situação e a data ocupam a coluna. Largura do título: 26 px (1280), 0 px (1024), 90 px (1440). Só a partir de 1920 px fica razoável | Reorganizar a linha da lista (selos abaixo do texto, ou lista mais larga) para título e resumo ocuparem a largura inteira. Conferir também Reativação | Importante | |
| A-05 | Reviews, detalhe do caso 1 (atraso) | F2.2 | O detalhe não traz "mensagem do cliente com dados pessoais ocultados". Esse bloco só existe no caso escalado | Ou o roteiro passa a pedir a mensagem no caso 2, ou o caso 1 ganha a mensagem do cliente ocultada | Detalhe | |
| A-06 | Mercado, "Relatório semanal" | F3.1 | A seção só mostra "Gerado em 17/10/2018." sem conteúdo (resumo, top 5 ou link) | Mostrar o conteúdo do relatório ou um texto que explique o que ele traria | Importante | |
| A-07 | Mercado, "Cadastro guiado" | F3.3 | Categoria aparece como `cama_mesa_banho`; o título do Card diz "Cama mesa banho em SP". Texto "Utilidades domesticas" e "Informatica acessorios" sem acento | Mostrar o nome legível da categoria, com acentos | Detalhe | |
| A-08 | Todas as telas com toast | F3 e demais | Os toasts ficam no canto inferior direito e cobrem botões do Card (ex.: "registrar interesse" em `f3-3-seguir.png`). Vários se empilham, pois cada ação cria outro | Posicionar sem cobrir ações ou limitar a pilha. Conferir a regra de 5 s mínimos com pausa ao passar o ponteiro | Importante | |
| A-09 | Carregando (todas as telas) | Carregando 1 | Dois Cards esqueleto com `role="status"` cada: o leitor anuncia "Carregando o item" duas vezes. O roteiro pede uma vez | Um único `role="status"` para o conjunto, ou esqueletos com `aria-hidden` e uma região de anúncio | Detalhe | |
| A-10 | Reativação vazio; Início do Seller 002 | Vazio 4; F5 | Texto mostra o identificador `Data_Referencia` ("A lista é atualizada a cada Data_Referencia.") e a palavra "Card" ("Ainda não há Card deste agente.") | Trocar por linguagem do usuário ("…a cada dia de referência", "Ainda não há análises deste agente.") | Detalhe | |
| A-11 | Selo "fallback: simulado-reserva" | Fallback 3 | O termo "fallback" é inglês e técnico para um vendedor | Sugestão: "modelo de reserva: simulado-reserva". A decisão fica com o usuário | Detalhe | |
| A-12 | Reviews, após "editar texto" | K.11 | Depois de salvar, o foco sai do botão e vai ao título do Card (a tela é redesenhada). O anúncio por `aria-live` funciona | Manter o foco no botão "editar texto" após salvar | Importante | |
| A-13 | Cards (todas as telas) | 7.6 | Sem sombra: `box-shadow: none` | Sombra leve nos Cards, como pede o roteiro, ou ajustar o roteiro e o tema se a decisão for sem sombra | Detalhe | |
| A-14 | Rótulos "útil" e "não útil" | 7.12 | Não começam por verbo | Verificar com o designer (ex.: "marcar útil"); o `aria-label` já está correto | Detalhe | |
| A-15 | Avisos "Modo simulado" e "dados de exemplo" | 7.17 | A barra "dados de exemplo" fecha e só volta ao recarregar. A barra "Modo simulado" rola para fora. Em 360 px o selo do cabeçalho some (sobra só a barra do topo, que rola) | Manter um indicador de modo simulado visível também em tela estreita e depois de rolar, e decidir se "dados de exemplo" pode ser fechada | Importante | |
| A-16 | Mercado e Início (visual geral) | 7.18 | Opinião do QA, sujeita ao seu julgamento: (a) o dado-chave dos Cards de Mercado ("88 concorrentes e 50% da receita nos maiores sellers.") usa 40 px, grande demais para uma frase; (b) os rótulos "Em resumo", "Números da oportunidade" e "ver como foi calculado" parecem texto solto, sem aparência de controle; (c) o botão "ver como foi calculado" começa com minúscula, mas "Em resumo" com maiúscula | Seu julgamento. Sugestão: reduzir o dado-chave de frase e dar aparência de controle aos resumos | Detalhe | |

Contagem: Importante 7 (A-02, A-03, A-04, A-06, A-08, A-12, A-15) · Detalhe 9 (A-01, A-05, A-07, A-09, A-10, A-11, A-13, A-14, A-16) · Bloqueia 0.

Itens que dependem de você: F6.4, Fallback 3, visual geral (7.18), toda a seção 8 (leitor de tela) e a decisão sobre as divergências marcadas como "decidir".

## Nota de correção de 2026-12-23 (FE tarefa 3.11, FE Req 21.5)
O passo F1.2 do roteiro dizia "Abra em resumo". Na tela real do Amigão (`Prototipo/views/_cards.js`, função `numerosDaAnalise`) não existe controle nem rótulo "Em resumo". Os números ficam sempre à vista, numa lista logo abaixo do texto do Card, e a seção "Números da análise" só tem esse nome como `aria-label`, sem título visível. Os rótulos exibidos (`Prototipo/i18n/pt-BR.js`, `AMIGAO.card`) são: Categoria, Base do preço sugerido, Faixa de preço, Metade das vendas, Posição do seu preço, Frete médio, Frete sobre o preço, Risco de atraso na entrega, Confiança e Por que essa confiança. O roteiro foi ajustado para pedir essa lista. O resultado do passo F1.2 acima (OK) e as linhas assinadas não foram reescritos. A observação de A-16(b) sobre "Em resumo" também se refere ao texto da época. Esta correção foi deduzida do código e **não foi conferida no navegador**.
## Caminho dos prints

`/tmp/qa-rot/prints/` (68 arquivos). Scripts em `/tmp/qa-rot/` (`f1.mjs`, `f2.mjs`, `f37.mjs`, `f7.mjs`, `s4.mjs`, `s5.mjs`, `s5b.mjs`, `s6.mjs`, `s7.mjs`, `s7b.mjs`, `s7c.mjs`, `ax.mjs`). Os prints `fullPage` mostram a barra lateral cortada acima do conteúdo: é efeito da captura de página inteira com a barra fixa, não defeito do protótipo.

Entrega
- Tarefa: 6.5 (execução do roteiro de aceite) | Requisitos: Req 45.5, 45.6, 45.7 | Propriedades: nenhuma
- Arquivos alterados: `RESULTADO_ROTEIRO_ACEITE.md` (novo, não rastreado). Nenhum código do repositório alterado
- Verificação: Playwright/Chromium sobre `Prototipo/` na porta 8011 (servidor parado ao final). Seções 3, 4, 5, 6 e as linhas objetivas da 7 executadas. axe-core sem violações em 7 telas × 2 larguras. 16 divergências (0 Bloqueia, 7 Importante, 9 Detalhe). Seção 8, 7.18, F6.4 e Fallback 3 ficam para o usuário
- Pendências e premissas: o zoom 200% foi simulado com viewport de 640 px e o aumento de fonte com `html{font-size:200%}`, e não pelas configurações reais do navegador. O ajuste A-01 parte do pressuposto de que o botão de confirmação deveria se chamar "confirmar"
- Próximo responsável: `product-owner` para classificar A-01 a A-16 na tarefa 6.6. `dev-frontend` e `designer-ux-a11y` para A-02, A-03, A-04, A-08, A-12 e A-15. O usuário para a seção 8 e os itens de julgamento
