# Ícones do Painel

Biblioteca única de ícones de traço: **Lucide**, pacote `lucide-static` **1.73.0** (ADR-002), licença **ISC**. O arquivo `LICENSE` do pacote acompanha os SVGs e deve continuar nesta pasta. Ele também cita ícones derivados do Feather, sob licença MIT, que o mesmo arquivo cobre. Nada é baixado de CDN em tempo de execução.

- `*.svg`: os ícones usados, copiados sem alteração do pacote.
- `sprite.svg`: um `<symbol>` por ícone, gerado por `node Prototipo/icons/gerar-sprite.mjs`. Para conferir se está em dia: `node Prototipo/icons/gerar-sprite.mjs --check`.
- `gerar-sprite.mjs`: lista os ícones usados (`ICONES`). Para incluir um novo, copie o SVG da mesma versão do pacote, acrescente o nome em ordem alfabética e rode o script.

**Sirva o protótipo por HTTP** (por exemplo, `python -m http.server` dentro de `Prototipo/`). Abrir `index.html` por `file://` não mostra os ícones, porque o navegador bloqueia `<use>` apontando para outro arquivo. O texto continua legível, mas o ícone some.

## Mapa de ícones

| Uso | Nome no sprite | Requisito |
|---|---|---|
| Amigão (etiqueta de preço) | `tag` | FE 15.4, 22.1 |
| Reviews + Alertas (balão com alerta) | `message-square-warning` | FE 15.4, 22.1 |
| Grupo Olist Plus na barra lateral (selo com sinal de mais; não é ícone de agente, fe 5.5) | `badge-plus` | FE 15.4, 5.1 |
| Olist Plus · Mercado (gráfico de barras) | `chart-column` | FE 15.4, 22.1 |
| Olist Plus · Reativação (seta circular) | `refresh-cw` | FE 15.4, 22.1 |
| Início | `house` | FE 5.2 |
| Log/Auditoria | `scroll-text` | FE 5.2 |
| Configurações | `settings` | FE 5.2 |
| Selo_IA | `sparkles` | FE 9.3 |
| Menu abaixo de 768 px | `menu` | FE 5.8 |
| Link externo | `external-link` | FE 7.9 |
| Útil e não útil | `thumbs-up`, `thumbs-down` | FE 8.8 |
| Sucesso, atenção, erro, informação | `circle-check`, `triangle-alert`, `circle-x`, `info` | FE 2.7, 9.1, 9.2 |
| Chip selecionado | `check` | FE 9.6 |
| Fechar aviso, modal ou notificação | `x` | FE 4.5, 12 |
| Expandir trilha e detalhes | `chevron-down` | FE 23.1 |
| Voltar para a lista | `arrow-left` | FE 11.4 |
| Enviar mensagem no chat | `send` | FE 13 |
| Botão carregando | `loader-circle` | FE 7.6 |

## Identidade dos agentes

Nome e ícone são fixos em todas as telas (FE Req 22.1 e 22.3). O nome sempre aparece em texto junto ao ícone. O acento (variação para fundo claro e para fundo marinho) aparece só no ícone e na borda superior do Card. Os tokens estão em `theme/tokens.css` e as classes em `theme/agentes.css`.

| Nome na interface | `data-agente` | Ícone | Acento sobre claro | Acento sobre marinho |
|---|---|---|---|---|
| Amigão | `amigao` | `tag` | `--cor-marca` (6,52:1) | `--cor-marca-clara` (7,18:1) |
| Reviews + Alertas | `reviews` | `message-square-warning` | `--cor-atencao` (5,93:1) | `--cor-atencao-clara` (10,61:1) |
| Olist Plus · Mercado | `mercado` | `chart-column` | `--cor-destaque-escura` (5,47:1) | `--cor-destaque` (10,64:1) |
| Olist Plus · Reativação | `reativacao` | `refresh-cw` | `--cor-sucesso` (5,42:1) | `--cor-sucesso` (3,22:1) |

Reviews + Alertas e Reativação usam as mesmas cores de atenção e sucesso. Por isso o nome em texto é obrigatório e o acento não aparece em selos de estado.

## Regras de uso (FE Req 15.3 a 15.5)

1. **Tamanho:** 20 px por padrão e 24 px em destaque (cabeçalho de Card e de Destaque_Agente). Declare `width` e `height` no `<svg>` (evita deslocamento de layout, FE Req 19.2 e 19.6). Selos e links em linha podem usar 16 px, junto de texto.
2. **Cor:** o traço usa `currentColor`. Escolha a cor pela classe do contexto, nunca no SVG.
3. **Decorativo** (o texto ao lado já diz tudo): `aria-hidden="true"` e `focusable="false"`.
   ```html
   <svg class="icone" width="20" height="20" aria-hidden="true" focusable="false"><use href="icons/sprite.svg#tag"></use></svg>
   ```
4. **Único conteúdo de um controle** (botão só com ícone): o rótulo fica no controle, com `aria-label` em minúsculas e começando por verbo. O SVG continua `aria-hidden`. A área de toque é de pelo menos 44 × 44 px.
   ```html
   <button class="btn sec" aria-label="marcar como útil"><svg class="icone" width="20" height="20" aria-hidden="true" focusable="false"><use href="icons/sprite.svg#thumbs-up"></use></svg></button>
   ```
5. **Link externo:** ícone `external-link` decorativo mais texto `<span class="so-leitor-de-tela">(abre em outra aba)</span>` (FE Req 7.9).
6. **Estado:** o ícone nunca substitui o texto do estado. Ele soma com a cor e o texto (FE Req 2.7).
7. **Um conjunto só:** não misture outra biblioteca, fonte de ícones ou imagem raster de ícone.
