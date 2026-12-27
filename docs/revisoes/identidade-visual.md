# Revisão de identidade visual
Revisor: `designer-ux-a11y`. Revisão: `product-owner` e `dev-frontend`. Os tokens do Tema_Olist dependem de confirmação da Olist (F-D7).

## Fe 5.5: identidade e microcopy em todas as telas
Issue #181. Requisitos: FE Req 14.1, 14.5, 14.7, 15.7, 22.1 e 22.2 (com 14.3, 14.6, 14.8, 15.4, 22.3 e 2.8 nos achados). Revisão: `product-owner`.
### Como foi feita
- Leitura de `Prototipo/i18n/pt-BR.js`, `Prototipo/views/_textos.js`, `Prototipo/theme/` e das 7 telas do protótipo (Início, Amigão, Reviews + Alertas, Olist Plus · Mercado, Olist Plus · Reativação, Log/Auditoria e Configurações).
- Texto visível, `aria-label`, `title` e ícones de cada tela extraídos no Chromium (Playwright, 1280 px, vendedor 001), com interações: caso com rascunho, cliente da Reativação, lista de excluídos, modal e notificação do Amigão, números, trilha e decisões do Mercado.
- `verificar-microcopy.mjs` passou a cobrir também `views/_textos.js` e a recusar termos internos (`Card`, `Data_Referencia`, `seller`, `fallback`, `opt-in` e `opt-out`) fora das dicas.
- Estados que não foram abertos no navegador nesta revisão: não assinante, agente desligado, lista vazia, erro e modelo de reserva. Os textos deles estão em `pt-BR.js` e `_textos.js` e passam no verificador.
### Resultado geral
| Critério | Resultado |
|---|---|
| 22.1 Nomes dos agentes | Os quatro nomes estão certos em Cards, Destaques_Agente, Secoes_Agente, chat, log e configurações. A barra lateral e os botões "conhecer o Mercado" e "conhecer a Reativação" usam o nome curto (ID-09) |
| 22.2 Subagentes só na trilha, no log e no console | Conforme. `telas-navegador.mjs` confere nas 7 telas, e o texto extraído só tem `S1 · atualidade` e similares dentro da trilha |
| 15.4 e 22.3 Ícone fixo por agente | Conforme na barra lateral, no Card e no Destaque_Agente. O grupo Olist Plus repetia o ícone do Mercado (ID-01, corrigido). O Chat_Agente não mostra o ícone do agente (ID-10) |
| 14.1 e 14.5 pt-BR, "você", até 20 palavras, sem emoji, exclamação ou caixa alta | Conforme nos textos de interface: 592 textos e 44 rótulos passam no verificador. Textos que vêm dos dados de exemplo estão em ID-11 a ID-13 |
| 14.7 e 15.7 Sem texto promocional e sem nomes de produto do site | Conforme. Nenhuma ocorrência de Lis, ERP, PDV, Envios, "grátis", "promoção" ou "Black Friday". "Oferta" na Reativação é o cupom ou o cross-sell que o seller oferece ao próprio cliente e fica como exceção no verificador (ID-08) |
### Achados por tela
Situação "corrigido" indica o commit desta tarefa. "Pendência" indica o dono que corrige.
| ID | Tela | Elemento | Achado | Critério | Situação |
|---|---|---|---|---|---|
| ID-01 | Todas (barra lateral) | Grupo "Olist Plus" | O grupo usava `chart-column`, o ícone do Mercado, logo acima do item Mercado. O ícone deixava de identificar um único agente | FE 15.4, 22.3 | Corrigido: ícone `badge-plus` (Lucide 1.73.0, copiado do pacote e conferido com `tag.svg`), `NAVEGACAO.olist_plus.icone` e sprite regenerado |
| ID-02 | Início | Descrição do Amigão | "faixa de mercado" e "risco de entrega" fora do glossário | FE 14.6 | Corrigido: "faixa de preço" e "risco de atraso na entrega" |
| ID-03 | Início | Descrição da Reativação | "Escolha quais clientes receber uma mensagem" sem verbo conjugado | FE 14.1 | Corrigido: "Escolha quais clientes vão receber uma mensagem" |
| ID-04 | Início | Prévia da Reativação | Mostra "recente alto valor" (o `cluster_rfm` com `_` trocado por espaço). A fila da Reativação mostra "comprou há pouco e está na metade que mais gastou" para o mesmo dado | FE 14.3, 14.6 | Pendência `dev-frontend`: usar `TEXTOS.reativacao.clusters` em `views/inicio.js` (`previaDoCard`) |
| ID-05 | Reativação | Linha do elegível | "chance de nova compra: 0,40%" sem dica (RTELA-P4) | FE 14.3 | Texto corrigido: `TERMOS.chance_de_nova_compra` e linha no glossário. Pendência `dev-frontend`: ligar a dica à linha, como a faixa de preço do Mercado |
| ID-06 | Reativação | Selo "janela fechada" | Usa cor de atenção e `triangle-alert`, como "limite do mês atingido". A janela fechada é só espera, com data de abertura, e não pede ação do seller | FE 2.7, 9.1 | Pendência `dev-frontend`: em `views/reativacao.js` (`selos`), `janela_fechada` com `cor: "info"` e `icone: "info"`. "limite do mês atingido" continua em atenção. Contraste: S04 5,61:1 |
| ID-07 | Reativação e sinais | `SINAIS.exclusao.motivos` | Trazia `opt_out` e `fora_da_janela`, que não são valores de `motivo_exclusao` (contrato, Req 18.9) | FE 14.6 | Corrigido. Novo teste em `reativacao.test.js` exige os 6 motivos do contrato também no glossário de sinais |
| ID-08 | Reativação | "Oferta: cupom de 10% de desconto." | O verificador recusava "oferta" (FE 14.7). Aqui é o termo do domínio (S4 Oferta) para o que o seller oferece ao cliente, sem chamada de venda | FE 14.7 | Decisão do `designer-ux-a11y`: manter. Exceção no verificador só para `TEXTOS.reativacao.*`. Revisão do `product-owner` |
| ID-09 | Todas (barra lateral) e Início | "Mercado", "Reativação", "conhecer o Mercado", "conhecer a Reativação" | Nome curto, sem "Olist Plus ·". Na barra lateral o item fica dentro do grupo "Olist Plus", e o nome completo cabe pela hierarquia. Nos botões, o nome completo passaria de 4 palavras (FE 7.4) | FE 22.1, 7.4 | Pendência `product-owner`: registrar a exceção no critério 22.1 (subitem do grupo e rótulo de ação na Secao_Agente do próprio agente) |
| ID-10 | Amigão, Reviews, Mercado e Reativação | Título do Chat_Agente | "Conversar com Amigão" só em texto, sem o ícone do agente | FE 15.4, 22.3 | Pendência `dev-frontend`: ícone do agente (`AGENTES.<chave>.icone`, 20 px, `aria-hidden`) no `h2` de `views/_chat.js`, com `.agente-id`. O mesmo vale para o `h3` da Secao_Agente no Início (`views/inicio.js`), por consistência |
| ID-11 | Início e Mercado | Dado-chave do Mercado | "88 concorrentes e 50% da receita nos maiores sellers." usa "sellers". O S4 do back-end já escreve "vendedores" e "Os 10% maiores vendedores ficam com…" | FE 14.6 | Catálogo corrigido. Pendência `engenheiro-dados`: alinhar `scripts/extrair_exemplos.py` (dado-chave do Mercado) ao texto do S4 e regenerar `Prototipo/dados/exemplo.json` |
| ID-12 | Amigão | "Por que essa confiança" | "Amostra de 651 pedidos nos últimos 90 dias." usa "pedidos". O glossário e o back-end usam "vendas comparáveis" | FE 14.3, 14.6 | Pendência `engenheiro-dados`: `scripts/extrair_exemplos.py` (motivos de confiança) |
| ID-13 | Início e Reviews | Resumo do caso de atraso | "Pedido está 174 dias após a estimativa de entrega." está sem artigo e soa técnico | FE 14.1 | Pendência `engenheiro-dados`: em `scripts/extrair_exemplos.py`, proposta "O pedido está 174 dias atrasado." (o texto do back-end do Reviews não foi conferido nesta revisão) |
| ID-14 | Amigão | Metadados e "Base do preço sugerido" | O mesmo Card mostra "574 vendas comparáveis" (`card.n`) e "651 vendas comparáveis até 17/10/2018" (`base_preco_alvo.n`). São dois números com o mesmo termo | FE 14.6 | Pendência `dev-backend` e `engenheiro-dados`: confirmar o que cada `n` conta. Se forem bases diferentes, o `product-owner` decide o rótulo (proposta: metadado sem número no Amigão, porque a base já aparece nos números da análise) |
| ID-15 | Reviews e Reativação | Metadados do Card | "1 venda comparável" num caso de atraso e "179 vendas comparáveis" na mensagem de reativação. `CARD.amostra` serve para Amigão e Mercado, mas não descreve caso nem cliente | FE 14.6, 8.3 | Pendência `dev-frontend`: em `components/card.js`, mostrar a amostra só nos Cards de Amigão e Mercado. O texto fica em `pt-BR.js` |
| ID-16 | Reativação (excluídos) | Detalhe vazio | Na lista de excluídos o detalhe diz "Escolha um cliente na lista para ver a mensagem sugerida.", mas excluído não tem mensagem | FE 14.1 | Pendência `dev-frontend`: texto próprio para a lista de excluídos. Proposta: "Escolha um cliente na lista para ver o motivo da exclusão." |
| ID-17 | Reviews | Chips de filtro | Tipo e severidade em caixa de frase ("Atraso na entrega", "Alta"), situação em minúsculas ("aberto"), na mesma barra | FE 14.6 | Pendência `dev-frontend`: chips de situação em caixa de frase ("Aberto", "Em tratamento"), sem mudar os selos de estado. `reviews-navegador.mjs` confere os rótulos de severidade |
| ID-18 | Todas (cabeçalho) e Configurações | "Modelo de IA: simulado-padrao" | Identificador do Perfil_LLM sem acento | FE 14.3, 14.8 | Pendência `engenheiro-ia` e `dev-frontend`: nome de exibição do perfil (proposta: "simulado (padrão)") e o identificador só no Console_Admin e no log |
| ID-19 | Todas (seletor de vendedor) | "Seller de exemplo 001 (…)" | "Seller" na interface. O glossário usa "vendedor" | FE 14.6 | Pendência `engenheiro-dados`: `nome_exibicao` como "Vendedor de exemplo 001 (…)" em `scripts/extrair_exemplos.py`. Os roteiros em `docs/aceite/` mudam junto (`qa-testes`) |
| ID-20 | Configurações | "Modo simulado" | O termo aparece no rótulo e no valor (selo), sem dizer se está ligado. A tabela "Agentes" repete o título como legenda | FE 14.1 | Pendência `dev-frontend` (baixa): valor "ligado" com o selo ao lado. `TEXTOS.config.sim` e `nao` não são usados e podem sair |
| ID-21 | Log/Auditoria | Coluna "Evento" | Mostra `card.criado`. O log aceita termos técnicos (FE 22.2), mas o seller também vê esta tela | FE 14.8 | Pendência `product-owner`: decidir se o log do seller traduz o evento ("análise criada"). Sem decisão, fica como está |
| ID-22 | Reviews (lista) | `aria-label` da região da lista | "Lista" está fixo em `components/lista.js`, fora de `pt-BR.js` | FE 14.6 | Pendência `dev-frontend`: mover para `LISTA` em `pt-BR.js` |
| ID-23 | Spec | "dia de referência" | O critério 14.8 e o ajuste A-10 citam "dia de referência". O glossário (T20) e as 7 telas usam "data de referência" | FE 14.6, 14.8 | Pendência `product-owner`: trocar o exemplo do 14.8 por "data de referência" |
| ID-24 | Contraste | E12, E12b e E13 | `verificar-contraste.mjs` tinha E12 como `cor-destaque` sobre marinho (10,64:1), e `contraste.md` tinha E12 em branco (17,42:1), E12b e E13 escritas à mão | FE 2.8, 12.6 | Corrigido: o script tem E12 (branco sobre marinho, 17,42:1) e E12b (branco sobre `--cor-hover-barra`, 5,66:1), iguais a `components/notificacao.css`. As tabelas de `contraste.md` foram regeneradas pelo script (77 combinações de uso). E13 não é combinação de tokens e ficou só na nota |
### Verificação
- `node Prototipo/i18n/verificar-microcopy.mjs`: 592 textos e 44 rótulos, 0 problemas.
- `node Prototipo/theme/verificar-contraste.mjs`: 77 combinações de uso, 0 reprovadas; 7 proibidas, 0 passam; `tokens.css` confere.
- `node Prototipo/icons/gerar-sprite.mjs --check`: sprite em dia, 23 ícones.
- `npm test`: 513 testes, 513 passam.
- `node tests/frontend/axe/telas-navegador.mjs`: 147 ok, 0 FALHA. `a11y-navegador.mjs` ainda não existe nesta base.
- `catalogo-navegador.mjs` (53 ok), `layout-navegador.mjs` (59 ok), `reativacao-navegador.mjs` (57 ok) e `sinais-navegador.mjs` (35 ok), todos com 0 FALHA.
- Não verificado: leitura em NVDA, que o usuário executa. Roteiro: na barra lateral, confirmar que o NVDA lê "Olist Plus" no grupo e "Mercado" e "Reativação" nos subitens (ID-09).
## Fe 3.8: dado-chave e rótulos dos resumos (A-16)
Requisitos: FE Req 8.2, 7.4 e 3.2. Origem: `docs/decisoes/gate-6-6-prototipo.md` (A-16) e `docs/aceite/resultado-roteiro-aceite.md`.

### Decisões
| # | Ponto | Decisão | Mudança |
|---|---|---|---|
| 1 | Dado-chave que é frase (40 px nos Cards de Mercado) | Número curto continua na escala de indicador (32 a 40 px). Frase, com mais de 20 caracteres, usa a escala de título de seção (`--titulo-secao`, 20 a 24 px). O peso e a cor não mudam. | `Prototipo/components/card.js` (classe `card__dado-chave--frase`, só escolhe o estilo; o texto sai como chegou) e `card.css` |
| 2 | Aparência de controle | "ver como foi calculado" já é botão terciário com seta, então fica como está. "Números da oportunidade" é um `summary` nativo e estava sem marcador (o `display: flex` remove a seta do navegador). Ganha cor de marca, negrito, seta que gira ao abrir e sublinhado no hover, como o botão terciário. A seta é forma, não só cor. | `Prototipo/views/telas.css` (`.tela__detalhes > summary`) |
| 3 | Caixa inicial | Ação (botão ou link) fica em minúscula e começa por verbo: "ver como foi calculado". Nome de seção recolhível fica em caixa de frase, com inicial maiúscula e sem verbo: "Números da oportunidade". Essa é a mesma caixa dos títulos de Card e de seção, e o glossário só regula rótulos de ação. | Texto de `pt-BR.js` mantido. Exceção registrada nos critérios finais abaixo (7.10) |

Achado: o texto "Em resumo" (`Prototipo/views/_textos.js`, `amigao.resumo` e `amigao.resumo_rotulos`) não é usado por nenhuma tela. O Amigão mostra a seção "Números da análise" só como `aria-label`, sem título visível. O roteiro e o resultado do aceite ainda falam em "em resumo". Pedido ao `dev-frontend`: remover os dois textos ou usá-los; ao `qa-testes`: atualizar o passo 2 do bloco do Amigão em `docs/aceite/roteiro-prototipo.md` (linha 53). Se "Em resumo" voltar a aparecer, segue a decisão 3 (caixa de frase).

Req 3.2 (Plus Jakarta Sans como Fonte_Titulo sem licença da Soleil): a mudança usa `--fonte-titulo` já existente e não troca de fonte.

### Verificação (Playwright com Chromium, tela Mercado do protótipo, e `catalogo.html`)
| Largura | Dado-chave | Rolagem horizontal | axe (wcag2a, 2aa, 21a, 21aa) |
|---|---|---|---|
| 1280 px (100%) | 24 px, 2 linhas (58 px de altura) | não | 0 violações |
| 640 px (zoom de 200%) | 22,08 px | não | 0 violações |
| 320 px (zoom de 400%) | 20 px, 72 px de altura | não | 0 violações |

- `summary` com 44 px de altura (alvo mínimo) nas três larguras.
- `catalogo.html`: axe com 0 violações, com os 3 itens novos.
- Contraste calculado: `--cor-marca` #0a4ee4 sobre branco 6,52:1 e sobre `--cor-fundo-neutro` 6,13:1; hover `--cor-marca-escura` sobre `--cor-fundo-neutro` 8,81:1; `--cor-marinho` sobre branco 17,42:1. Todos passam em 4,5:1. Nenhum token de cor foi alterado (contraste das Cores_Status é a issue #355).
- `tests/frontend/axe/catalogo-navegador.mjs` falha de forma intermitente em 1 a 3 larguras com `color-contrast` nas notificações (`.notificacao__texto`, botão "desfazer"). Também falha na `main` sem as mudanças desta tarefa (conferido com `git stash`), então não vem dela; pertence à revisão de contraste da issue #355.
- Não verificado: leitor de tela (NVDA), que o usuário executa, e o esqueleto do Card de Mercado, que ainda reserva a altura de indicador (40 px) e pode mudar 1 a 2 linhas ao virar o Card final. Pendência para o `dev-frontend`, se o usuário notar o salto.

### Critérios finais (aprovado pelo usuário em 2026-12-23, aplicado no PR de critérios)
O texto abaixo substitui o diff proposto. Os dois critérios entram em `.kiro/specs/olist-frontend-identidade-visual/requirements.md` como critérios novos, e o 8.2 e o 7.4 ficam como estavam.
Requirement 8, critério 10 (novo):
> 10. WHEN o dado-chave do Card tem mais de 20 caracteres, THE Painel SHALL exibi-lo no tamanho de título de seção do critério 3.5 (20 px a 24 px). WHEN o dado-chave tem até 20 caracteres, THE Painel SHALL exibi-lo com 32 px a 40 px. THE Painel SHALL manter o peso e a cor do dado-chave nos dois casos, sem alterar o texto recebido.
Requirement 7, critério 10 (novo):
> 10. THE Painel SHALL redigir o nome de uma seção recolhível (elemento de resumo) como substantivo em caixa de frase, com inicial maiúscula, como "Números da oportunidade", em exceção ao critério 7.4. THE Painel SHALL exibir esse nome com texto na Cor_Marca, um indicador de seta que muda de direção quando a seção abre ou fecha, e área de toque mínima de 44 × 44 px (critério 7.7).

## Fe 3.7: rótulos "útil" e "não útil" (A-14)
Requisitos: FE Req 7.4, 8.8, 14.6 e 2.8. Origem: `docs/decisoes/gate-6-6-prototipo.md` (A-14). Decisão tomada pelo `designer-ux-a11y` com autonomia delegada pelo responsável da sprint. Revisão pendente: `product-owner`.

### Decisão
Manter os rótulos visíveis "útil" e "não útil" como exceção registrada ao critério 7.4. O `aria-label` continua "marcar como útil" e "marcar como não útil".

### Motivos
| # | Motivo | Evidência |
|---|---|---|
| 1 | Label in Name (WCAG 2.5.3): o nome acessível precisa conter o texto visível. "marcar útil" não é trecho de "marcar como útil". Rótulo com verbo exigiria trocar também o `aria-label`, contra o pedido de mantê-lo | `Prototipo/components/botao.js` rejeita rótulo visível fora do nome acessível (`tests/frontend/botao.test.js`, RangeError) |
| 2 | Contexto para leitor de tela: o grupo (`role="group"`) tem o nome "Esta análise foi útil?". Leitura esperada: "Esta análise foi útil?, grupo, marcar como útil, botão" | `Prototipo/components/card.js` (`controlesDeFeedback`), `tests/frontend/card.test.js` |
| 3 | Contexto visual: ícone de polegar (`thumbs-up`, `thumbs-down`) ao lado do texto, então o significado não depende só de cor (FE Req 2.8) | `Prototipo/components/card.js` |
| 4 | Um verbo no rótulo visível repetiria em todo Card uma ação que o polegar já comunica | |

### Mudança de microcopy ligada ao critério 14.6
O nome do grupo era "Este resultado ajudou?". O glossário e o critério 14.8 usam "análise" para o Card. Passou a "Esta análise foi útil?" em `Prototipo/i18n/pt-BR.js` (`CARD.feedback`). O nome só é lido por tecnologia assistiva, sem efeito visual.

### Diff proposto para o `product-owner` (não aplicado; `requirements.md` não foi alterado)
Hoje o critério 7.4 não cita a exceção e o 8.8 não dá o texto dos rótulos.
```diff
 Requirement 7, critério 4:
-4. THE Painel SHALL redigir os rótulos de botões e links em letras minúsculas, exceto nomes próprios e siglas, iniciados por verbo e com até 4 palavras, como "aplicar preço sugerido", "aprovar resposta" e "ver detalhes".
+4. THE Painel SHALL redigir os rótulos de botões e links em letras minúsculas, exceto nomes próprios e siglas, iniciados por verbo e com até 4 palavras, como "aplicar preço sugerido", "aprovar resposta" e "ver detalhes", com as exceções dos critérios 7.10 e 8.8.

 Requirement 8, critério 8:
-8. THE Painel SHALL exibir os controles "útil" e "não útil" do Requirement 38 da spec principal como botões terciários com ícone e rótulo acessível.
+8. THE Painel SHALL exibir os controles "útil" e "não útil" do Requirement 38 da spec principal como botões terciários com ícone, com os rótulos visíveis "útil" e "não útil" (sem verbo, em exceção ao critério 7.4), o rótulo acessível "marcar como útil" e "marcar como não útil" contendo o texto visível, e agrupados sob o nome acessível "Esta análise foi útil?".
```
O critério 14.6 não muda.

### Verificação
Ver "Evidência" da fe 3.7 em `.kiro/specs/olist-frontend-identidade-visual/tasks.md`. Não verificado: leitura em NVDA, que o usuário executa. Roteiro: com o foco no grupo de feedback de um Card, confirmar que o NVDA anuncia o nome do grupo e, em cada botão, "marcar como útil" e "marcar como não útil".

