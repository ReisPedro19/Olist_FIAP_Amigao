# Revisão de identidade visual
Revisor: `designer-ux-a11y`. Revisão: `product-owner` e `dev-frontend`. Os tokens do Tema_Olist dependem de confirmação da Olist (F-D7).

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
Requisitos: FE Req 7.4, 8.8, 14.6 e 2.8. Origem: `docs/decisoes/gate-6-6-prototipo.md` (A-14). Decisão tomada pelo `designer-ux-a11y` com autonomia delegada pelo responsável da sprint. Revisada pelo `product-owner` e aplicada na fe 5.6 (issue #182).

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

### Diff aplicado em `requirements.md` na fe 5.6 (issue #182)
Antes, o critério 7.4 não citava a exceção e o 8.8 não dava o texto dos rótulos. O 8.8 aplicado termina com a referência "(revisão fe 3.7, ajuste A-14)".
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

