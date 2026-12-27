# Auditoria de contraste do Tema_Olist

Tarefa fe 1.1 · FE Req 2.6, 2.8 e 2.9 · Dono: `designer-ux-a11y`.

> **Premissa (F-D7).** As cores de marca foram extraídas do HTML público de olist.com em 13/11/2026 e dependem de confirmação da Olist. Os tokens marcados como "derivado" abaixo não são cores oficiais. Eles foram criados nesta auditoria só para que uma combinação passe no contraste (FE Req 2.9). Se a Olist enviar o guia de marca, rode o script de novo e ajuste a tabela.

## Como reproduzir

```text
node Prototipo/theme/verificar-contraste.mjs        # resumo; sai com código 1 se algo reprovar
node Prototipo/theme/verificar-contraste.mjs --md   # gera as tabelas deste arquivo
```

O script usa a fórmula da WCAG 2.1 (luminância relativa e razão `(L1 + 0,05) / (L2 + 0,05)`), não tem dependências e guarda a lista de combinações de uso. Quando `tokens.css` existe, ele também confere que cada cor da paleta tem o mesmo valor nos dois lugares.

Mínimos aplicados (FE Req 2.8):

- texto comum: 4,5:1;
- texto grande (a partir de 24 px, ou 18,66 px em negrito) e componentes gráficos de interface (bordas de controle, ícones, anel de foco, acento dos agentes): 3:1.

## Resultado

- 76 combinações de uso: todas passam.
- 7 combinações proibidas: todas reprovam, o que confirma as regras de uso de cor (FE Req 2.4 e 2.5).
- Os números abaixo vêm da saída real do script.

## Decisões de cor (FE Req 2.9)

| Situação | Problema medido | Token derivado | Valor | Razão |
|---|---|---|---|---|
| Borda de campo, chip e botão secundário | `--cor-borda` #e5e8ed sobre branco dá 1,23:1 | `--cor-borda-campo` | #7a869f | 3,66:1 sobre branco |
| Fundo de hover na barra lateral (FE Req 5.4 pede 3:1 contra a barra) | O tom do protótipo atual (#1d3160) dá 1,27:1 sobre o fundo da barra | `--cor-hover-barra` | #52659d | 3,07:1 contra o marinho e 5,66:1 com texto branco |
| Acento de Mercado sobre Card claro | `--cor-destaque` sobre branco dá 1,64:1 e a regra 2.4 só o permite sobre fundo escuro | `--cor-destaque-escura` | #0f766e | 5,47:1 sobre branco |
| Acento do Amigão e de Reviews + Alertas sobre fundo marinho | Cor_Marca dá 2,67:1 e Cor_Atencao dá 2,94:1 sobre o marinho | `--cor-marca-clara`, `--cor-atencao-clara` | #7fa4ff, #f2c36b | 7,18:1 e 10,61:1 sobre o marinho |
| Texto de item inativo na barra lateral | Sem token no design | `--cor-texto-sobre-escuro` | #d5def5 | 12,93:1 sobre o marinho |
| Texto de botão desabilitado | Sem token no design. A WCAG isenta componentes desabilitados, mas o valor fica acima de 3:1 | `--cor-desabilitado-texto`, `--cor-desabilitado-fundo` | #5f6c89, #e5e8ed | 4,28:1 |
| Hover e pressionado do botão destrutivo | Sem token no design | `--cor-erro-escura` | #84190a | 9,88:1 com texto branco |

Reativação usa `--cor-sucesso` direto sobre o marinho (3,22:1). A margem é pequena, mas passa em 3:1. Por isso a regra de uso de cor mantém o nome do agente em texto ao lado do ícone (FE Req 22.4 e 22.5).

## Cores_Status

Os valores do design passam todos. Nenhum precisou de ajuste.

| Status | Texto e ícone | Fundo do selo | Razão no selo | Razão sobre Card branco |
|---|---|---|---|---|
| Sucesso | #127a3d | #e3f5ea | 4,78:1 | 5,42:1 |
| Atenção | #8a5a00 | #fff3d6 | 5,37:1 | 5,93:1 |
| Erro | #a4210f | #fde8e4 | 6,36:1 | 7,49:1 |
| Informação | #0a4ee4 | #e8eefc | 5,61:1 | 6,52:1 |
| Selo_IA (fora das Cores_Status) | #5b2aa8 | #efe6ff | 7,45:1 | 8,97:1 |

Sucesso sobre o fundo do selo é a menor razão de texto (4,78:1). Não escureça o fundo `#e3f5ea` nem clareie `#127a3d` sem rodar o script.

## Achados no protótipo atual (`Prototipo/styles.css`)

Estes itens são corrigidos pela tarefa fe 1.2, que troca os tokens antigos:

- contador de pendências: branco sobre #ff4d4f dá 3,27:1, abaixo de 4,5:1 (novo: marinho sobre destaque, 10,64:1);
- borda de campo: #b9c1d1 sobre branco dá 1,81:1, abaixo de 3:1 (novo: `--cor-borda-campo`);
- hover da barra lateral: #1d3160 sobre #12203f dá 1,27:1, abaixo de 3:1 (novo: `--cor-hover-barra`);
- link e botão primário: #0b5fff com branco dá 5,13:1 e passa, mas sai de uso para adotar `--cor-marca` (6,52:1).

## Exceções e limites

- A borda de Card (`--cor-borda` sobre branco, 1,23:1) é decorativa. O Card é identificado pelo conteúdo e pelo espaçamento, e a WCAG 1.4.11 não exige 3:1 nesse caso. Não use `--cor-borda` em controles.
- Componentes desabilitados são isentos pela WCAG. O valor acima segue como meta de legibilidade.
- A auditoria cobre cores sólidas. Imagens e sombras não entram. Cada gráfico precisa de alternativa em tabela (FE Req 20.6) e de verificação própria quando for criado.
- Gráfico de barras (tarefa fe 5.4): o preenchimento entra em G01 a G03. O trilho usa `--cor-borda` (1,23:1 sobre branco, 1,14:1 sobre `--cor-fundo-app`) e é decorativo, porque o valor está escrito ao lado de cada barra. `--cor-fundo-neutro` não serve de trilho: com 1,06:1 sobre branco e 1,02:1 sobre `--cor-fundo-app`, a barra de valor zero ficaria invisível.
- A razão de contraste não substitui a revisão com leitor de tela nem o teste com usuários com baixa visão. Esses passos continuam manuais.
- Cor nunca é o único sinal (FE Req 2.7). As regras estão em `uso-de-cor.md` (tarefa fe 1.3).

## Tabelas geradas pelo script

### Combinações de uso

| ID | Uso | Primeiro plano | Fundo | Tipo | Razão | Mínimo | Resultado | FE Req |
|---|---|---|---|---|---|---|---|---|
| T01 | Texto e título padrão sobre Card | `cor-texto` #001647 | `cor-branco` #ffffff | texto | 17,42:1 | 4,50:1 | passa | 2.1, 8.1 |
| T02 | Texto e título sobre fundo da área de conteúdo | `cor-texto` #001647 | `cor-fundo-app` #f4f6fa | texto | 16,10:1 | 4,50:1 | passa | 2.3 |
| T03 | Texto e título sobre seção alternada | `cor-texto` #001647 | `cor-fundo-neutro` #f9f8f4 | texto | 16,39:1 | 4,50:1 | passa | 2.3, 6.9 |
| T04 | Texto de apoio e metadados sobre Card | `cor-texto-secundario` #4d5c7e | `cor-branco` #ffffff | texto | 6,67:1 | 4,50:1 | passa | 8.3, 16.4 |
| T05 | Texto de apoio sobre fundo da área de conteúdo | `cor-texto-secundario` #4d5c7e | `cor-fundo-app` #f4f6fa | texto | 6,17:1 | 4,50:1 | passa | 8.3 |
| T06 | Texto de apoio sobre seção alternada | `cor-texto-secundario` #4d5c7e | `cor-fundo-neutro` #f9f8f4 | texto | 6,28:1 | 4,50:1 | passa | 16.4 |
| T07 | Placeholder, rótulo auxiliar e contador de caracteres | `cor-texto-secundario` #4d5c7e | `cor-branco` #ffffff | texto | 6,67:1 | 4,50:1 | passa | 10.1, 10.9 |
| T08 | Link e ação terciária sobre Card | `cor-marca` #0a4ee4 | `cor-branco` #ffffff | texto | 6,52:1 | 4,50:1 | passa | 2.2, 7.1 |
| T09 | Link sobre fundo da área de conteúdo | `cor-marca` #0a4ee4 | `cor-fundo-app` #f4f6fa | texto | 6,02:1 | 4,50:1 | passa | 2.2 |
| T10 | Link sobre seção alternada | `cor-marca` #0a4ee4 | `cor-fundo-neutro` #f9f8f4 | texto | 6,13:1 | 4,50:1 | passa | 2.2 |
| T11 | Ação secundária em hover (fundo de realce) | `cor-marca-escura` #0c29d0 | `cor-info-fundo` #e8eefc | texto | 8,05:1 | 4,50:1 | passa | 7.1, 7.5 |
| T12 | Texto de linha selecionada em lista | `cor-texto` #001647 | `cor-info-fundo` #e8eefc | texto | 14,98:1 | 4,50:1 | passa | 11.2 |
| T13 | Link sobre linha selecionada | `cor-marca` #0a4ee4 | `cor-info-fundo` #e8eefc | texto | 5,61:1 | 4,50:1 | passa | 11.2 |
| B01 | Botão primário (padrão) | `cor-branco` #ffffff | `cor-marca` #0a4ee4 | texto | 6,52:1 | 4,50:1 | passa | 7.1 |
| B02 | Botão primário (hover e pressionado) | `cor-branco` #ffffff | `cor-marca-escura` #0c29d0 | texto | 9,36:1 | 4,50:1 | passa | 7.5 |
| B03 | Botão secundário (padrão) | `cor-marca` #0a4ee4 | `cor-branco` #ffffff | texto | 6,52:1 | 4,50:1 | passa | 7.1 |
| B04 | Botão destrutivo (padrão) | `cor-branco` #ffffff | `cor-erro` #a4210f | texto | 7,49:1 | 4,50:1 | passa | 7.2 |
| B05 | Botão destrutivo (hover e pressionado) | `cor-branco` #ffffff | `cor-erro-escura` #84190a | texto | 9,88:1 | 4,50:1 | passa | 7.5 |
| B06 | Botão desabilitado (isento pela WCAG; mantido acima de 3:1) | `cor-desabilitado-texto` #5f6c89 | `cor-desabilitado-fundo` #e5e8ed | texto grande | 4,28:1 | 3,00:1 | passa | 7.5 |
| B07 | Chip de filtro selecionado | `cor-branco` #ffffff | `cor-marca` #0a4ee4 | texto | 6,52:1 | 4,50:1 | passa | 9.5, 9.6 |
| B08 | Mensagem do seller no chat | `cor-branco` #ffffff | `cor-marca` #0a4ee4 | texto | 6,52:1 | 4,50:1 | passa | 13.1 |
| B09 | Resposta do agente no chat | `cor-texto` #001647 | `cor-fundo-neutro` #f9f8f4 | texto | 16,39:1 | 4,50:1 | passa | 13.2 |
| E01 | Texto sobre barra lateral e Barra_Aviso escura | `cor-branco` #ffffff | `cor-marinho` #001647 | texto | 17,42:1 | 4,50:1 | passa | 4.4, 5.1 |
| E02 | Item de navegação inativo | `cor-texto-sobre-escuro` #d5def5 | `cor-marinho` #001647 | texto | 12,93:1 | 4,50:1 | passa | 5.2 |
| E03 | Item de navegação ativo | `cor-branco` #ffffff | `cor-marca` #0a4ee4 | texto | 6,52:1 | 4,50:1 | passa | 5.3 |
| E04 | Item de navegação em hover | `cor-branco` #ffffff | `cor-hover-barra` #52659d | texto | 5,66:1 | 4,50:1 | passa | 5.4 |
| E05 | Realce de hover contra o fundo da barra | `cor-hover-barra` #52659d | `cor-marinho` #001647 | componente | 3,07:1 | 3,00:1 | passa | 5.4 |
| E06 | Ícone e link de realce sobre marinho | `cor-destaque` #8dd7d7 | `cor-marinho` #001647 | texto | 10,64:1 | 4,50:1 | passa | 2.4 |
| E07 | Contador de pendências (texto sobre destaque) | `cor-marinho` #001647 | `cor-destaque` #8dd7d7 | texto | 10,64:1 | 4,50:1 | passa | 5.5 |
| E08 | Contador de pendências contra a barra lateral | `cor-destaque` #8dd7d7 | `cor-marinho` #001647 | componente | 10,64:1 | 3,00:1 | passa | 5.5 |
| E09 | Contador de pendências contra o item ativo | `cor-destaque` #8dd7d7 | `cor-marca` #0a4ee4 | componente | 3,98:1 | 3,00:1 | passa | 5.3, 5.5 |
| E10 | Barra_Aviso promocional | `cor-marinho` #001647 | `cor-promocional` #f0a028 | texto | 8,10:1 | 4,50:1 | passa | 2.5, 4.4 |
| E11 | Notificação temporária (texto) | `cor-branco` #ffffff | `cor-marinho` #001647 | texto | 17,42:1 | 4,50:1 | passa | 12.5 |
| E12 | Ação “desfazer” na notificação (estado padrão, CSS: `.notificacao .botao--terciario`) | `cor-branco` #ffffff | `cor-marinho` #001647 | texto | 17,42:1 | 4,50:1 | passa | 12.6 |
| E12b | Ação “desfazer” na notificação em hover e pressionado (fundo `--cor-hover-barra`) | `cor-branco` #ffffff | `cor-hover-barra` #52659d | texto | 5,66:1 | 4,50:1 | passa | 12.6, 5.4 |
| E13 | Notificação durante a entrada com esmaecimento (medida pelo axe em um quadro intermediário) | `cor-branco` #ffffff misturado (`#f9fafc`) | `cor-marinho` misturado (`#7d89a3`) | texto | 3,36:1 | 4,50:1 | não é cor final | 12.5, 20.7 |
| S01 | Sucesso: texto e ícone sobre o fundo do selo | `cor-sucesso` #127a3d | `cor-sucesso-fundo` #e3f5ea | texto | 4,78:1 | 4,50:1 | passa | 2.6, 9.1 |
| S02 | Atenção: texto e ícone sobre o fundo do selo | `cor-atencao` #8a5a00 | `cor-atencao-fundo` #fff3d6 | texto | 5,37:1 | 4,50:1 | passa | 2.6, 9.1 |
| S03 | Erro: texto e ícone sobre o fundo do selo | `cor-erro` #a4210f | `cor-erro-fundo` #fde8e4 | texto | 6,36:1 | 4,50:1 | passa | 2.6, 10.6 |
| S04 | Informação: texto e ícone sobre o fundo do selo | `cor-info` #0a4ee4 | `cor-info-fundo` #e8eefc | texto | 5,61:1 | 4,50:1 | passa | 2.6 |
| S05 | Selo_IA: texto e ícone sobre o fundo do selo | `cor-ia` #5b2aa8 | `cor-ia-fundo` #efe6ff | texto | 7,45:1 | 4,50:1 | passa | 9.3 |
| S06 | Sucesso sobre Card | `cor-sucesso` #127a3d | `cor-branco` #ffffff | texto | 5,42:1 | 4,50:1 | passa | 2.6 |
| S07 | Atenção sobre Card | `cor-atencao` #8a5a00 | `cor-branco` #ffffff | texto | 5,93:1 | 4,50:1 | passa | 2.6 |
| S08 | Erro sobre Card (mensagem abaixo do campo) | `cor-erro` #a4210f | `cor-branco` #ffffff | texto | 7,49:1 | 4,50:1 | passa | 10.6 |
| S09 | Selo_IA sobre Card | `cor-ia` #5b2aa8 | `cor-branco` #ffffff | texto | 8,97:1 | 4,50:1 | passa | 9.3 |
| S10 | Erro sobre seção alternada | `cor-erro` #a4210f | `cor-fundo-neutro` #f9f8f4 | texto | 7,05:1 | 4,50:1 | passa | 10.6 |
| S11 | Sucesso sobre seção alternada | `cor-sucesso` #127a3d | `cor-fundo-neutro` #f9f8f4 | texto | 5,10:1 | 4,50:1 | passa | 2.6 |
| S12 | Atenção sobre seção alternada | `cor-atencao` #8a5a00 | `cor-fundo-neutro` #f9f8f4 | texto | 5,58:1 | 4,50:1 | passa | 2.6 |
| S13 | Erro sobre fundo da área de conteúdo | `cor-erro` #a4210f | `cor-fundo-app` #f4f6fa | texto | 6,92:1 | 4,50:1 | passa | 10.6 |
| S14 | Sucesso sobre fundo da área de conteúdo | `cor-sucesso` #127a3d | `cor-fundo-app` #f4f6fa | texto | 5,01:1 | 4,50:1 | passa | 2.6 |
| S15 | Atenção sobre fundo da área de conteúdo | `cor-atencao` #8a5a00 | `cor-fundo-app` #f4f6fa | texto | 5,48:1 | 4,50:1 | passa | 2.6 |
| C01 | Borda de campo, chip e botão secundário contra o Card | `cor-borda-campo` #7a869f | `cor-branco` #ffffff | componente | 3,66:1 | 3,00:1 | passa | 10.2 |
| C02 | Borda de campo contra o fundo da área de conteúdo | `cor-borda-campo` #7a869f | `cor-fundo-app` #f4f6fa | componente | 3,38:1 | 3,00:1 | passa | 10.2 |
| C03 | Borda de campo contra a seção alternada | `cor-borda-campo` #7a869f | `cor-fundo-neutro` #f9f8f4 | componente | 3,44:1 | 3,00:1 | passa | 10.2 |
| C04 | Anel de foco sobre Card | `cor-marca` #0a4ee4 | `cor-branco` #ffffff | componente | 6,52:1 | 3,00:1 | passa | 7.8 |
| C05 | Anel de foco sobre fundo da área de conteúdo | `cor-marca` #0a4ee4 | `cor-fundo-app` #f4f6fa | componente | 6,02:1 | 3,00:1 | passa | 7.8 |
| C06 | Anel de foco sobre seção alternada | `cor-marca` #0a4ee4 | `cor-fundo-neutro` #f9f8f4 | componente | 6,13:1 | 3,00:1 | passa | 7.8 |
| C07 | Anel de foco sobre fundo marinho | `cor-destaque` #8dd7d7 | `cor-marinho` #001647 | componente | 10,64:1 | 3,00:1 | passa | 7.8 |
| C08 | Anel de foco sobre Barra_Aviso promocional | `cor-marinho` #001647 | `cor-promocional` #f0a028 | componente | 8,10:1 | 3,00:1 | passa | 7.8 |
| C09 | Borda de Card clicável em hover e foco | `cor-marca` #0a4ee4 | `cor-branco` #ffffff | componente | 6,52:1 | 3,00:1 | passa | 8.6 |
| C10 | Borda lateral da linha selecionada | `cor-marca` #0a4ee4 | `cor-info-fundo` #e8eefc | componente | 5,61:1 | 3,00:1 | passa | 11.2 |
| C11 | Ícone de status sobre Card (sucesso) | `cor-sucesso` #127a3d | `cor-branco` #ffffff | componente | 5,42:1 | 3,00:1 | passa | 2.7 |
| C12 | Ícone de status sobre Card (atenção) | `cor-atencao` #8a5a00 | `cor-branco` #ffffff | componente | 5,93:1 | 3,00:1 | passa | 2.7 |
| C13 | Ícone de status sobre Card (erro) | `cor-erro` #a4210f | `cor-branco` #ffffff | componente | 7,49:1 | 3,00:1 | passa | 2.7 |
| C14 | Ícone de status sobre Card (informação) | `cor-info` #0a4ee4 | `cor-branco` #ffffff | componente | 6,52:1 | 3,00:1 | passa | 2.7 |
| G01 | Preenchimento da barra sobre Card | `cor-marca` #0a4ee4 | `cor-branco` #ffffff | componente | 6,52:1 | 3,00:1 | passa | 2.8, 20.6 |
| G02 | Preenchimento da barra sobre fundo da área de conteúdo | `cor-marca` #0a4ee4 | `cor-fundo-app` #f4f6fa | componente | 6,02:1 | 3,00:1 | passa | 2.8, 20.6 |
| G03 | Preenchimento da barra contra o trilho | `cor-marca` #0a4ee4 | `cor-borda` #e5e8ed | componente | 5,30:1 | 3,00:1 | passa | 2.8, 20.6 |
| A01 | Acento do Amigão sobre Card | `cor-marca` #0a4ee4 | `cor-branco` #ffffff | componente | 6,52:1 | 3,00:1 | passa | 22.3 |
| A02 | Acento de Reviews + Alertas sobre Card | `cor-atencao` #8a5a00 | `cor-branco` #ffffff | componente | 5,93:1 | 3,00:1 | passa | 22.3 |
| A03 | Acento de Mercado sobre Card (variação escura do destaque) | `cor-destaque-escura` #0f766e | `cor-branco` #ffffff | componente | 5,47:1 | 3,00:1 | passa | 2.9, 22.3 |
| A04 | Acento de Reativação sobre Card | `cor-sucesso` #127a3d | `cor-branco` #ffffff | componente | 5,42:1 | 3,00:1 | passa | 22.3 |
| A05 | Acento do Amigão sobre marinho (barra lateral, Destaque_Agente) | `cor-marca-clara` #7fa4ff | `cor-marinho` #001647 | componente | 7,18:1 | 3,00:1 | passa | 22.3 |
| A06 | Acento de Reviews + Alertas sobre marinho | `cor-atencao-clara` #f2c36b | `cor-marinho` #001647 | componente | 10,61:1 | 3,00:1 | passa | 22.3 |
| A07 | Acento de Mercado sobre marinho | `cor-destaque` #8dd7d7 | `cor-marinho` #001647 | componente | 10,64:1 | 3,00:1 | passa | 22.3 |
| A08 | Acento de Reativação sobre marinho | `cor-sucesso` #127a3d | `cor-marinho` #001647 | componente | 3,22:1 | 3,00:1 | passa | 22.3 |
| A09 | Acento de Mercado sobre seção alternada | `cor-destaque-escura` #0f766e | `cor-fundo-neutro` #f9f8f4 | componente | 5,15:1 | 3,00:1 | passa | 22.3 |
| A10 | Acento de Reviews + Alertas sobre seção alternada | `cor-atencao` #8a5a00 | `cor-fundo-neutro` #f9f8f4 | componente | 5,58:1 | 3,00:1 | passa | 22.3 |

### Combinações proibidas (devem reprovar)

| ID | Uso | Primeiro plano | Fundo | Tipo | Razão | Mínimo | Resultado | FE Req |
|---|---|---|---|---|---|---|---|---|
| P01 | Branco sobre Cor_Promocional | `cor-branco` #ffffff | `cor-promocional` #f0a028 | texto | 2,15:1 | 4,50:1 | reprova | 2.5 |
| P02 | Cor_Destaque sobre Card branco | `cor-destaque` #8dd7d7 | `cor-branco` #ffffff | texto | 1,64:1 | 4,50:1 | reprova | 2.4 |
| P03 | Cor_Destaque sobre seção alternada | `cor-destaque` #8dd7d7 | `cor-fundo-neutro` #f9f8f4 | texto | 1,54:1 | 4,50:1 | reprova | 2.4 |
| P04 | Cor_Promocional sobre Card branco | `cor-promocional` #f0a028 | `cor-branco` #ffffff | texto | 2,15:1 | 4,50:1 | reprova | 2.5 |
| P05 | Cor_Marca sobre marinho (ícone da barra lateral) | `cor-marca` #0a4ee4 | `cor-marinho` #001647 | componente | 2,67:1 | 3,00:1 | reprova | 2.2 |
| P06 | Cor_Borda como borda de campo | `cor-borda` #e5e8ed | `cor-branco` #ffffff | componente | 1,23:1 | 3,00:1 | reprova | 10.2 |
| P07 | Cor_Atencao sobre marinho | `cor-atencao` #8a5a00 | `cor-marinho` #001647 | componente | 2,94:1 | 3,00:1 | reprova | 22.3 |

### Paleta auditada

| Token | Valor |
|---|---|
| `--cor-marinho` | #001647 |
| `--cor-marca` | #0a4ee4 |
| `--cor-marca-escura` | #0c29d0 |
| `--cor-destaque` | #8dd7d7 |
| `--cor-promocional` | #f0a028 |
| `--cor-fundo-neutro` | #f9f8f4 |
| `--cor-texto-secundario` | #4d5c7e |
| `--cor-borda` | #e5e8ed |
| `--cor-branco` | #ffffff |
| `--cor-fundo-app` | #f4f6fa |
| `--cor-texto` | #001647 |
| `--cor-sucesso` | #127a3d |
| `--cor-sucesso-fundo` | #e3f5ea |
| `--cor-atencao` | #8a5a00 |
| `--cor-atencao-fundo` | #fff3d6 |
| `--cor-erro` | #a4210f |
| `--cor-erro-fundo` | #fde8e4 |
| `--cor-info` | #0a4ee4 |
| `--cor-info-fundo` | #e8eefc |
| `--cor-ia` | #5b2aa8 |
| `--cor-ia-fundo` | #efe6ff |
| `--cor-borda-campo` | #7a869f |
| `--cor-texto-sobre-escuro` | #d5def5 |
| `--cor-hover-barra` | #52659d |
| `--cor-destaque-escura` | #0f766e |
| `--cor-erro-escura` | #84190a |
| `--cor-desabilitado-texto` | #5f6c89 |
| `--cor-desabilitado-fundo` | #e5e8ed |
| `--cor-marca-clara` | #7fa4ff |
| `--cor-atencao-clara` | #f2c36b |

## Nota sobre E13 (issue #355)

O `mov-esmaecer` leva a notificação de opacidade 0 a 1 em 150 ms. Um axe rodado dentro dessa janela lê a cor misturada (`#f9fafc` sobre `#7d89a3`, 3,36:1) e reporta `color-contrast`. A cor final é a de E11 e E12 (as duas em branco sobre marinho, 17,42:1), então nenhum token mudou. Os scripts `catalogo-navegador.mjs` e `ajustes-gate-navegador.mjs` agora esperam o fim das animações finitas antes de rodar o axe, como os demais scripts de navegador.

## Correção de E12 (follow-up da revisão do PR #370)

A linha E12 dizia que o botão “desfazer” usava `cor-destaque` #8dd7d7 a 10,64:1. O CSS (`components/notificacao.css`, `.notificacao .botao--terciario`) usa `cor-branco` #ffffff sobre `cor-marinho` #001647, 17,42:1. No hover e no estado pressionado o fundo vira `--cor-hover-barra` #52659d e o texto continua branco, 5,66:1 (mesma razão de E04). Razões recalculadas com a fórmula de luminância relativa da WCAG 2.1: 17,417, 5,665 e, para o fundo de hover contra a notificação, 3,075 (E05). Nenhum token mudou. O valor 10,64:1 (#8dd7d7 sobre #001647) continua válido apenas para E06 a E08.
