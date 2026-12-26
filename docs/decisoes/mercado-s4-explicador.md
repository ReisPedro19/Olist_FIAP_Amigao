# Mercado S4 Explicador_Mercado: premissas de texto e guardrails
Data: 2026-12-23 · Tarefa principal 18.5 (PR #369), correção da 18.10 (PR #382) · Requisitos 17.1 a 17.4, 17.7 a 17.9, 47.2 e 47.12 · Dono: `engenheiro-ia` · Para confirmar: `product-owner`.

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

| B4 (defeito da 18.10, Req 17.7) | A promessa reprova em qualquer tempo verbal. Antes, `promessa_de_venda` e `promessa_de_receita_ou_lucro` só pegavam o futuro ("vai vender", "venderá") e "vender mais". Passavam "Com isso você vende mais.", "Suas vendas vão crescer nesta UF.", "Os pedidos vão aumentar." e "A receita vai subir." Padrões novos, sobre o texto normalizado (NFKC, sem acento, minúsculas): presente "vende/vendem + mais/muito/bem/bastante/melhor"; perífrase "vai/vão/irá/deve/tende a/poderá + crescer, aumentar, subir, melhorar, dobrar, triplicar, multiplicar, disparar, decolar, explodir"; futuro simples ("crescerá", "aumentarão"); vendas, pedidos ou clientes como sujeito desses verbos no presente ("as vendas crescem"); receita, faturamento, lucro, renda, margem ou ganho como sujeito ("a receita vai subir", "o lucro dobra"); "mais vendas/pedidos/clientes" ou "mais receita/lucro" depois de verbo de resultado (terá, traz, gera, garante, rende, resulta em) ou de "com isso/assim/dessa forma"; dobrar, multiplicar, turbinar ou alavancar antes de "vendas" ou "pedidos". `garantia` (negável) passa a incluir "com certeza" e "certamente". "Você vai ganhar" já caía em `ganh\w+` |
| B5 (falsos positivos avaliados) | Continuam aprovados: "Há N vendedores ..., e os 10% maiores ficam com X% da receita." ("da receita" sem verbo de crescimento), "Registre interesse e volte quando houver mais vendas comparáveis." ("mais vendas" seguido de "comparáveis" fica de fora), "Não há garantia de resultado." (negação), "A UF com mais pedidos aparece primeiro." ("com" não é verbo de resultado), as frases do resumo semanal e os avisos da lista. Efeito aceito: previsão neutra com "vai subir" ou "deve melhorar" (por exemplo, "o frete vai subir") também reprova, porque o S4 não prevê. Cobertura: `tests/agentes/test_mercado_s4_explicador.py` gera os textos legítimos pelas funções reais (`texto_padrao`, `afirmacoes_obrigatorias`, `aviso_da_lista`, `frases_do_resumo` e as constantes do S4, do relatório e do chat) e confere que nenhum cai em `CONTEUDOS_PROIBIDOS_S4`. O chat do Mercado herda os padrões por `config_do_s4` |

Limite conhecido: a categoria "Artigos de Natal" tem nome com data comemorativa. Se o modelo citar o nome da categoria, a saída é reprovada e o texto padrão sai. O título é REGRA e não passa por esse guardrail.

## Correção do defeito achado na 18.11 (Req 17.4)

Registrada pelo `dev-backend`, com autorização do responsável da sprint, como correção mínima no código do dono `engenheiro-ia`.

- Defeito: o `aviso_da_lista` (premissa M2) dizia que as outras oportunidades "ficaram de fora para variar as categorias" sempre que `atingiram_piso` passava das mostradas. Só que `atingiram_piso` conta os pares antes da exclusão "já vende" (D-M3, opção A) e da saída por falta de entrega. A diferença aparecia mesmo com o corte por categoria sem omitir nada.
- Decisão: `aviso_da_lista(mostradas, atingiram_piso, *, omitidas_por_corte)` recebe o `omitidas_por_corte` do `ResultadoRanking` do S3 (premissa 16 de `mercado-s3-ranking.md`). O texto do corte sai só com `omitidas_por_corte > 0`. Nos outros casos sai o texto da contagem já vigente na M2 ("N pares de categoria e UF atingiram o mínimo de vendas comparáveis. Não preenchemos a lista com estimativas."). Ele informa quantos atingiram o piso, como pede o Req 17.4. O parâmetro é obrigatório e só por nome, para nenhum chamador cair num padrão silencioso.
- O resumo do relatório semanal (`frases_do_resumo`) segue o mesmo critério: `TEXTO_LISTA_CURTA_POR_CORTE` só com `omitidas_por_corte > 0`, e `TEXTO_LISTA_CURTA_SEM_OUTROS` nos outros casos.
- Chamadores ajustados: `explicar_ranking` (S4), `ServicoMercado.oportunidades` (`aviso_lista` da API; o protocolo `RankingLido` ganhou `omitidas_por_corte`), `relatorio_semanal` (`resumo`, `montar_conteudo`) e o chat do Mercado (`_piso`).
- Leitura de linha antiga do relatório: a coluna `ranking` guarda o contrato do S3, sem `omitidas_por_corte` (campo interno, Req 16.22). Quando `conteudo_de_leitura` recalcula o resumo ou o aviso de uma linha sem esses textos gravados, ele usa `omitidas_por_corte = 0` e, portanto, o texto sem corte. Linha gravada a partir desta correção já traz os textos certos.
- `scripts/extrair_exemplos.py` passa `omitidas_por_corte = 0`: a lista curta do exemplo é um recorte sintético (cenário `lista_curta`), e não efeito do corte. O `Prototipo/dados/exemplo.json` gerado não mudou (duas gerações idênticas ao arquivo em `main`).
- Pendência do `dev-frontend`: `avisoDaLista` em `Prototipo/api-simulada.js` ainda espelha a regra antiga (piso maior que as mostradas). Os cenários do exemplo não chegam a esse ramo, então a saída do protótipo não muda.
- Teste: `tests/exemplos/test_mercado.py::test_aviso_da_lista_nao_atribui_a_exclusao_ja_vende_ao_corte` (antes `xfail` estrito), mais casos em `tests/agentes/test_mercado_s4_explicador.py`, `tests/exemplos/test_relatorio_semanal.py` e `tests/agentes/test_chat_areas.py`.

## Pendências

- Composição do Mercado (tarefa de montagem): passar `ler_nomes()` em `nomes_categoria`.
- Modo_Simulado: acrescentadas variantes neutras do Mercado em `FRASES_MERCADO` ("Use estes números como ponto de partida para decidir.", "A decisão é sua.", e outras duas), escolhidas por `subagente_id == "explicador_mercado"`. Amigão e Reviews seguem com `FRASES` sem mudança.
- Prompt `prompts/explicador_mercado/v1.md`: editado na v1, pois a v1 ainda não foi publicada em `main`.
