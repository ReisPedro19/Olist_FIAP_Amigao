# Mercado S4 Explicador_Mercado: premissas de texto e guardrails
Data: 2026-12-23 · Tarefa principal 18.5 (PR #369) · Requisitos 17.1 a 17.4, 17.7 a 17.9, 47.2 e 47.12 · Dono: `engenheiro-ia` · Para confirmar: `product-owner`.

O responsável da sprint adotou as propostas do `designer-ux-a11y` (microcopy) e do `seguranca-lgpd` (guardrails e entrada). Os textos abaixo são premissas até a confirmação do `product-owner`.

## Microcopy (pt-BR, sem jargão)

| # | Premissa | Onde |
|---|---|---|
| A1 | Título usa o nome legível de `config/categorias_nome.yaml` ("Cama, mesa e banho em RJ"). A Oportunidade do S3 não traz `nome_exibicao`, e a camada `agentes` não importa `olist.dados`. Por isso o S4 recebe `nomes_categoria` (o mapa de `ler_nomes()`) de quem o monta. Sem mapa, vale o fallback determinístico ("Cama mesa banho") | `explicar`, `explicar_ranking` |
| A2 | Dado-chave: "35 vendedores. Os 10% maiores vendedores ficam com 52% da receita." Frase: "Há 35 vendedores neste par de categoria e UF, e os 10% maiores ficam com 52% da receita." | `VisaoOportunidade.dado_chave` |
| A3 | "ticket médio" vira "valor médio dos seus pedidos". Bullet: "O valor médio dos seus pedidos é R$ 154,90." O contexto ao modelo usa `valor_medio_dos_pedidos`. "ticket" entra no guardrail de jargão | `_bullet_do_ticket`, `AVISO_PERFIL_INCOMPLETO` |
| M1 | Plural por `_plural`: "1 venda comparável", "N vendas comparáveis", "1 dia", "N dias" | `_frase_da_confianca` |
| M2 | Lista curta: se `atingiram_piso` > mostradas, "Outros pares atingiram o mínimo, mas ficaram de fora para mostrar categorias variadas." Senão, "N par(es) de categoria e UF atingiu/atingiram o mínimo de vendas comparáveis. Não preenchemos a lista com estimativas." | `aviso_da_lista` |
| B2 | Confiança média ou baixa: "A confiança é média, porque há poucas vendas comparáveis. Use como referência: são N vendas nos últimos 90 dias." Alta mantém "A confiança é alta, com N vendas comparáveis nos últimos 90 dias." | `_frase_da_confianca` |

## Inconsistência resolvida

O texto da A2 (duas frases) somado ao da B2 (duas frases) dá 4 frases em `frases`, e o Req 17.2 limita a 3. Decisão: o Req 17.2 prevalece. O campo `dado_chave` usa o texto da A2 com duas frases, e a frase do dado-chave dentro de `frases` fica em uma frase só, unida por vírgula ("..., e os 10% maiores ficam com 52% da receita"). Total para confiança média ou baixa: 1 + 2 = 3. O `product-owner` pode trocar o Req 17.2 para 4 frases, se preferir o texto da A2 literal em `frases`.

## Guardrails (`CONTEUDOS_PROIBIDOS_S4`)

| # | Mudança |
|---|---|
| M1 (segurança) | UF fora de `[A-Z]{2}` ou confiança desconhecida levanta `ErroEntradaInvalida` (subclasse de `ValueError`, sem o valor na mensagem) em `explicar` e `montar_visao`. `explicar_ranking` descarta só a oportunidade inválida e registra `(posição, "entrada_invalida")` em `ExplicacaoRanking.entradas_invalidas` (interno, fora de `como_dict`). O aviso da lista conta só as mostradas |
| M2 | Canais externos: OLX, TikTok (Shop), Telegram, `ml` isolado, Mercado Livre com espaço, hífen ou sublinhado, loja ou site próprio, "marketplace" genérico, Shopee, Amazon, Magalu, WhatsApp, Instagram e Facebook |
| M3 | Mudança de preço ou estoque: verbo de mudança (alterar, ajustar, mudar, reduzir, abaixar, aumentar, elevar, diminuir, subir, "baixe/baixar") até 3 palavras antes de preço, valor, estoque ou tarifa; "compre/comprar/repor" com a mesma regra; promoção, desconto, liquidação, reposição. Os textos do S4 ("faixa de preço", "frete médio") continuam válidos |
| B1 | Sazonalidade por data: Natal, Black Friday, Cyber Monday, verão, férias, Páscoa, Carnaval, Dia das Mães, dos Pais, das Crianças, dos Namorados, volta às aulas, fim de ano, data comemorativa, festa junina |
| B2 | Promessa de "retorno" sem a palavra "financeiro" ("terá mais retorno", "retorno garantido") |
| B3 | `Data-Referencia`, `Data Referencia`, `Data_Referencia` (`[\s_-]?`) |

Limite conhecido: a categoria "Artigos de Natal" tem nome com data comemorativa. Se o modelo citar o nome da categoria, a saída é reprovada e o texto padrão sai. O título é REGRA e não passa por esse guardrail.

## Pendências

- Composição do Mercado (tarefa de montagem): passar `ler_nomes()` em `nomes_categoria`.
- Modo_Simulado: acrescentadas variantes neutras do Mercado em `FRASES_MERCADO` ("Use estes números como ponto de partida para decidir.", "A decisão é sua.", e outras duas), escolhidas por `subagente_id == "explicador_mercado"`. Amigão e Reviews seguem com `FRASES` sem mudança.
- Prompt `prompts/explicador_mercado/v1.md`: editado na v1, pois a v1 ainda não foi publicada em `main`.
