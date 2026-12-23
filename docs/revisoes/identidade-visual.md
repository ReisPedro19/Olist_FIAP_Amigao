# Revisão de identidade visual
Revisor: `designer-ux-a11y`. Revisão: `product-owner` e `dev-frontend`. Os tokens do Tema_Olist dependem de confirmação da Olist (F-D7).

## Fe 3.8: dado-chave e rótulos dos resumos (A-16)
Requisitos: FE Req 8.2, 7.4 e 3.2. Origem: `docs/decisoes/gate-6-6-prototipo.md` (A-16) e `docs/aceite/resultado-roteiro-aceite.md`.

### Decisões
| # | Ponto | Decisão | Mudança |
|---|---|---|---|
| 1 | Dado-chave que é frase (40 px nos Cards de Mercado) | Número curto continua na escala de indicador (32 a 40 px). Frase, com mais de 20 caracteres, usa a escala de título de seção (`--titulo-secao`, 20 a 24 px). O peso e a cor não mudam. | `Prototipo/components/card.js` (classe `card__dado-chave--frase`, só escolhe o estilo; o texto sai como chegou) e `card.css` |
| 2 | Aparência de controle | "ver como foi calculado" já é botão terciário com seta, então fica como está. "Números da oportunidade" é um `summary` nativo e estava sem marcador (o `display: flex` remove a seta do navegador). Ganha cor de marca, negrito, seta que gira ao abrir e sublinhado no hover, como o botão terciário. A seta é forma, não só cor. | `Prototipo/views/telas.css` (`.tela__detalhes > summary`) |
| 3 | Caixa inicial | Ação (botão ou link) fica em minúscula e começa por verbo: "ver como foi calculado". Nome de seção recolhível fica em caixa de frase, com inicial maiúscula e sem verbo: "Números da oportunidade". Essa é a mesma caixa dos títulos de Card e de seção, e o glossário só regula rótulos de ação. | Texto de `pt-BR.js` mantido. Exceção registrada no diff proposto abaixo |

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

### Diff proposto para o product-owner (não aplicado em `requirements.md`)
Requirement 8, critério 2, acrescentar uma frase:
```diff
 2. THE Painel SHALL organizar cada Card na ordem: cabeçalho com nome do agente e selos, título, dado-chave em destaque, texto explicativo, metadados e ações.
+   WHEN o dado-chave é uma frase, com mais de 20 caracteres, THE Painel SHALL exibi-lo na escala de título de seção (20 px a 24 px) e reservar a escala de indicador (32 px a 40 px) a números curtos.
```
Requirement 7, critério 4, acrescentar uma exceção:
```diff
 4. THE Painel SHALL redigir os rótulos de botões e links em letras minúsculas, ... como "aplicar preço sugerido", "aprovar resposta" e "ver detalhes".
+   Os nomes de seções recolhíveis (elemento de resumo), como "Números da oportunidade", são substantivos em caixa de frase e não seguem esta regra, mas devem ter aparência de controle: cor de marca, seta e alvo de 44 × 44 px.
```
Os critérios 7.4 e 8.2 já estão marcados como "podem mudar" em `design.md` e em `tasks.md`; a regra do glossário (`Prototipo/docs/glossario.md`, "Rótulos de ação") não muda.
