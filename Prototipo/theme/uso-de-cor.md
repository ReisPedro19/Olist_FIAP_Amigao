# Regras de uso de cor por contexto

Tarefa fe 1.3 · FE Req 2.1 a 2.5 e 2.7 · Dono: `designer-ux-a11y` · Quem aplica: `dev-frontend`.

Os valores vêm de `theme/tokens.css`. As razões de contraste de cada combinação estão em `theme/contraste.md`, com o código da combinação (por exemplo, T08). O CSS que aplica estas regras está em `theme/base.css`.

> Os valores de marca dependem de confirmação da Olist (F-D7). Os tokens derivados (`--cor-borda-campo`, `--cor-hover-barra`, `--cor-destaque-escura`, `--cor-marca-clara`, `--cor-atencao-clara`) não são cores oficiais.

## Regra de ouro: cor nunca é a única pista (FE Req 2.7)

Todo estado aparece com a cor e com pelo menos um destes elementos: ícone, texto ou forma. Para validar, olhe a tela em escala de cinza. Se algum estado ficar indistinguível, falta o segundo elemento.

| Estado | Cor | Segundo elemento obrigatório |
|---|---|---|
| Sucesso | `--cor-sucesso` sobre `--cor-sucesso-fundo` | ícone de confirmação e texto do estado |
| Atenção | `--cor-atencao` sobre `--cor-atencao-fundo` | ícone de alerta e texto do estado |
| Erro | `--cor-erro` sobre `--cor-erro-fundo` | ícone de erro e texto da mensagem |
| Informação | `--cor-info` sobre `--cor-info-fundo` | ícone de informação e texto |
| Selo_IA | `--cor-ia` sobre `--cor-ia-fundo` | ícone de brilho e o texto "IA rascunho: requer aprovação humana" |
| Confiança e severidade | Cores_Status | texto "alta", "media" ou "baixa" e ícone |
| Item ativo da navegação | `--cor-marca` | `aria-current="page"` e texto branco sobre o fundo |
| Chip de filtro selecionado | `--cor-marca` | ícone de marcação e `aria-pressed="true"` |
| Linha selecionada em lista | `--cor-info-fundo` | borda lateral de 4 px em `--cor-marca` |
| Campo inválido | borda `--cor-erro` | ícone e mensagem abaixo do campo, ligada por `aria-describedby` |
| Link no meio de texto | `--cor-marca` | sublinhado |
| Gráfico | série em cor | rótulo direto, padrão ou marcador distinto, e tabela alternativa (FE Req 20.6) |

## Regras por token

### `--cor-marinho` (#001647)

- Use como fundo da barra lateral, da Barra_Aviso escura, do Destaque_Agente escuro e da notificação temporária (FE Req 2.1, 4.4, 8.4).
- Use como cor dos títulos e do texto principal sobre fundo claro (T01 a T03, 17,42:1 sobre branco).
- Texto sobre marinho é branco (`--cor-branco`) ou `--cor-texto-sobre-escuro` (E01, E02).
- Não use como cor de borda decorativa de Card. Use `--cor-borda`.

### `--cor-marca` (#0a4ee4) e `--cor-marca-escura` (#0c29d0)

- Use em ação primária, link, item ativo da navegação, mensagem do seller no chat, chip selecionado e anel de foco sobre fundo claro (FE Req 2.2).
- `--cor-marca-escura` serve só para hover e pressionado da ação primária e para texto de ação secundária em hover (B02, T11).
- Texto sobre fundo `--cor-marca` é sempre branco (B01, 6,52:1).
- Não use `--cor-marca` como ícone ou texto sobre marinho: dá 2,67:1 (P05). Sobre marinho use `--cor-marca-clara` para o acento do Amigão (A05) e `--cor-destaque` para o resto.

### `--cor-destaque` (#8dd7d7)

- Só sobre fundo escuro (FE Req 2.4): ícones e itens realçados da barra lateral, links na Barra_Aviso escura, ação "desfazer" na notificação, contador de pendências com texto marinho, anel de foco sobre marinho (E06 a E09, E12, C07).
- Nunca sobre branco ou sobre `--cor-fundo-neutro` (1,64:1 e 1,54:1, P02 e P03).
- Quando o acento do agente Mercado precisa aparecer sobre fundo claro, use `--cor-destaque-escura` (A03, 5,47:1).

### `--cor-promocional` (#f0a028)

- Só como fundo de aviso ou realce, e sempre com texto `--cor-marinho` (E10, 8,10:1). Com texto branco dá 2,15:1 (P01).
- Não use como cor de texto, de ícone ou de borda (P04).
- Não represente nenhum estado com ela. Atenção usa `--cor-atencao` (FE Req 2.6).
- O Painel não usa chamadas promocionais do site de referência (FE Req 14.7). O uso aqui é só para avisos operacionais.

### Fundos neutros

| Token | Onde usar |
|---|---|
| `--cor-branco` | Fundo de Card, campo, modal, cabeçalho e menu (FE Req 2.3) |
| `--cor-fundo-app` | Fundo da área de conteúdo |
| `--cor-fundo-neutro` | Seções alternadas da tela Início, respostas do agente no chat e Destaque_Agente claro |

Texto, links e Cores_Status passam nos três fundos (T01 a T13, S06 a S12).

### `--cor-texto-secundario` (#4d5c7e) e `--cor-borda` (#e5e8ed)

- `--cor-texto-secundario`: texto de apoio, metadados, rótulos auxiliares, placeholder e contador (T04 a T07, 6,17:1 ou mais).
- `--cor-borda`: bordas decorativas de Card, divisores de lista e linhas de tabela. Ela dá 1,23:1 sobre branco e **não pode** ser a borda de um controle (P06).
- Para borda de campo, chip e botão secundário use `--cor-borda-campo` (C01 a C03, 3,38:1 ou mais).

### Cores_Status

- Use sempre o par texto-ícone e fundo do mesmo estado (S01 a S05).
- Sucesso, atenção, erro e informação são distintas de `--cor-promocional` e de `--cor-destaque` (FE Req 2.6).
- Botão destrutivo: `--cor-erro`, hover e pressionado `--cor-erro-escura`. Só para rejeitar, excluir e rollback (FE Req 7.2).
- Selo_IA usa `--cor-ia`, fora das Cores_Status, para a IA nunca parecer um estado de sucesso ou de erro.
- Não invente novas cores de status. Se faltar um estado, abra pedido ao `designer-ux-a11y`.

## Regras por contexto

| Contexto | Fundo | Texto | Ícone e realce | Foco |
|---|---|---|---|---|
| Barra lateral | `--cor-marinho` | `--cor-texto-sobre-escuro` (inativo), branco (hover e ativo) | `--cor-destaque` ou acento do agente sobre escuro. Em hover e ativo o ícone fica branco | `--cor-foco-sobre-escuro` |
| Item de navegação em hover | `--cor-hover-barra` | branco | branco | idem |
| Item de navegação ativo | `--cor-marca` | branco | branco, com `aria-current="page"` | idem |
| Cabeçalho | `--cor-branco`, borda `--cor-borda` | `--cor-texto` | `--cor-marca` em ações | `--cor-foco` |
| Barra_Aviso (modo simulado) | `--cor-marinho` | branco | ícone e texto do aviso | `--cor-foco-sobre-escuro` |
| Barra_Aviso promocional | `--cor-promocional` | `--cor-marinho` | ícone e texto do aviso | `--cor-marinho` |
| Card | `--cor-branco`, borda `--cor-borda` | `--cor-texto`, metadados em `--cor-texto-secundario` | acento do agente só em ícone e borda superior | `--cor-foco` |
| Card clicável em hover e foco | idem | idem | borda `--cor-marca` | `--cor-foco` |
| Destaque_Agente | `--cor-marinho` com texto branco, ou `--cor-fundo-neutro` com texto marinho | idem | acento sobre escuro ou sobre claro, conforme o fundo | conforme o fundo |
| Botão primário | `--cor-marca` (hover `--cor-marca-escura`) | branco | branco | `--cor-foco` com afastamento de 2 px |
| Botão secundário | `--cor-branco`, borda e texto `--cor-marca` | `--cor-marca` | idem | idem |
| Botão terciário | transparente | `--cor-marca` | idem | idem |
| Botão destrutivo | `--cor-erro` | branco | branco | idem |
| Botão desabilitado | `--cor-desabilitado-fundo` | `--cor-desabilitado-texto` | idem | não recebe foco |
| Campo | `--cor-branco`, borda `--cor-borda-campo` | `--cor-texto` | unidade e rótulo em `--cor-texto-secundario` | `--cor-foco` |
| Chat | seller: `--cor-marca`. Agente: `--cor-fundo-neutro` com borda `--cor-borda` | seller: branco. Agente: `--cor-marinho` | nome e ícone do agente | `--cor-foco` |
| Notificação | `--cor-marinho` | branco | ação "desfazer" em `--cor-destaque` | `--cor-foco-sobre-escuro` |
| Linha de lista selecionada | `--cor-info-fundo` | `--cor-texto` | borda lateral `--cor-marca` | `--cor-foco` |

## Acento dos agentes (FE Req 22.3 e 22.5)

A tarefa fe 1.6 define os tokens `--agente-*`. A regra de uso vale desde já:

- o acento aparece só em ícone e na borda superior do Card, nunca em texto e nunca como fundo;
- o nome do agente aparece em texto junto ao ícone (FE Req 22.4). Cor sozinha não identifica o agente;
- sobre fundo claro use a variação para claro e sobre marinho use a variação para escuro. Ambas passam em 3:1 (A01 a A10).

## Como aplicar no CSS

1. Carregue `theme/tokens.css`, depois `theme/base.css`, depois o CSS do componente.
2. Use as classes de `base.css`: `superficie-card`, `superficie-neutra`, `superficie-escura`, `selo--*`, `aviso-status--*`, `barra-aviso--*`, `texto-erro`.
3. Escreva cor em componente só com `var(--cor-...)`. Cor literal (`#...`, `rgb(...)`) é defeito (FE Req 1.3).
4. Antes de criar uma combinação nova de texto e fundo, inclua a linha em `verificar-contraste.mjs` e rode o script. Se reprovar, use a variação do token que passa (FE Req 2.9).

## O que não fazer

- Não mostrar estado só por cor (por exemplo, ponto verde ou vermelho sem texto).
- Não usar `--cor-destaque` ou `--cor-promocional` como texto sobre fundo claro.
- Não usar `--cor-borda` como borda de campo.
- Não usar texto branco sobre `--cor-promocional` ou sobre `--cor-destaque`.
- Não usar `--cor-atencao` ou `--cor-sucesso` como fundo de região grande. Eles são cores de texto e ícone.
- Não criar tema escuro (fora do escopo).
