# Reativação S5 Redator_Mensagem: premissas provisórias

Tarefa principal 20.1 · Issue #121 · Requisitos 19.6, 19.7 e 19.12, com os guardrails comuns 2.3, 2.4, 35.1 a 35.7, 47.2 e 47.12 · Property 26 (parte do S5) e Property 14 (família do S5) · Dono: `engenheiro-ia` · Revisão: `designer-ux-a11y` (microcopy e templates), `seguranca-lgpd` (guardrail numérico comum).

O S5 é um Subagente_IA que só redige. O módulo `src/olist/agentes/reativacao/s5_redator.py` escolhe o template aprovado, preenche as variáveis por REGRA e pede ao Gateway_LLM só um complemento curto. O prompt versionado fica em `prompts/redator_mensagem/v1.md`. O S5 não envia a mensagem nem decide o contato (Req 2.5, 19.11). O S6 (tarefa 20.2) valida a mensagem inteira. As premissas abaixo cobrem pontos que a spec não define. Todas usam o padrão provisório e aguardam a confirmação do `product-owner`.

| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| S5-P1 | O que o modelo escreve | Só o `complemento`: no máximo 1 frase e 120 caracteres que fecha a mensagem no tom pedido. `mensagem = template preenchido + " " + complemento`, no molde do Redator_Review (14.5). O modelo nunca reescreve o template | O modelo reescreve o template inteiro | 19.6 |
| S5-P2 | Onde estão os templates | Seis templates novos em `config/sinteticos.yaml` (`templates`), um por tipo de oferta e canal, com `id` `tpl_reativacao_<cross_sell\|cupom>_<canal>`. O template não tem campo de finalidade, então o prefixo `PREFIXO_REATIVACAO` (`agentes/comum/templates.py`) separa os da Reativação. O Redator_Review passou a ignorar os templates com esse prefixo | Bloco próprio `templates_reativacao` nos Dados_Sinteticos, o que muda `dados/sinteticos.py` e a carga (`engenheiro-dados`) | 19.6, D6 |
| S5-P3 | Canais | `email`, `chat` e `marketplace`, os do canal preferido (`sinteticos.canal`). `comentario_publico` é recusado (`ErroRedator`): o contato de reativação é privado | Aceitar o canal público | 19.6, 11.4 |
| S5-P4 | "Tom adaptado ao seller" | Não há dado de tom por seller nem parâmetro no esquema da configuração. O tom entra por argumento, com os valores `neutro`, `formal` e `informal`, e o padrão é `neutro`. Ler o tom da Configuracao_Agente exige um bloco novo no esquema (`arquiteto-python`) | Tabela por canal, como a D18 do Reviews | 19.6 |
| S5-P5 | Variáveis e origem | `categoria`: a `categoria_sugerida` do S4 no cross-sell e a categoria principal do S1 no cupom, com o nome legível de `config/categorias_nome.yaml` em minúscula no meio da frase (sigla como "CDs" fica). `cupom`: o `valor_pct` do S4, em pt-BR ("10%", "7,5%"). Só essas duas têm fonte: qualquer outra variável vira `<falta_X>` (ver S5-P7). Nenhum campo do S2 entra na mensagem: cluster e score são internos, e a janela seria um prazo, proibido pela S5-P9 | Usar a janela do S2 no texto | 19.6, 19.7 |
| S5-P6 | Nome do cliente e PII | O Dataset_Olist não tem nome de cliente, e o cliente só aparece como `cliente_pseudo`. Os templates não têm `{nome_cliente}`. Se um template futuro tiver, a variável vira `<falta_nome_cliente>`. Nenhum valor de variável vai ao Gateway: o prompt leva o template com as chaves abertas, e a substituição acontece depois da resposta, por REGRA | Preencher o nome antes do LLM | 2.3, 35.1 |
| S5-P7 | Variável do seller | Sem fonte por enquanto. O argumento `valores_seller` saiu na revisão do PR #392 (YAGNI): nenhum template usa variável do seller e nenhum chamador passava o argumento. Quando um template precisar de uma, o valor tem de passar por `CONTEUDOS_PROIBIDOS_S5`, pelos termos proibidos da configuração e pela recusa de domínio (`link_ou_endereco`) antes de entrar na mensagem, e nunca substitui `categoria` nem `cupom` | Manter o filtro de caracteres antigo (letras e `.,&'-`), que não barrava promessa, link por extenso nem termo proibido | 19.6, 19.7, 19.12, 47.2 |
| S5-P8 | Variável ausente | Vira o literal `<falta_X>` na mensagem, em `variaveis` e em `faltantes` (sem repetir). O S5 não chama o Gateway nesse caso, porque o S6 vai reprovar a mensagem e o complemento seria gasto à toa. A etapa fica `degradado` com `variavel_ausente`, e `detalhes_log()` leva o `template_id` e os faltantes, sem texto e sem pseudônimo | Chamar o LLM mesmo assim | 19.7 |
| S5-P9 | Conteúdo proibido no complemento | `CONTEUDOS_PROIBIDOS_S5`: promessa de recompra, garantia, oferta além do template (desconto, cupom, brinde, frete, preço), prazo e urgência, ganho, link, pedido de dado pessoal, jargão interno, "!" e caixa alta. Sem negação aceita, como no Redator_Review. Os termos `proibido` dos Dados_Sinteticos continuam valendo. O contexto não tem número, então qualquer número no complemento reprova | Aceitar "!" único, como permite o 19.6 | 19.6, 19.12, 2.4 |
| S5-P10 | Limite de 300 caracteres | O espaço do complemento é `min(120, 300 − len(template preenchido) − 1)` e vai ao esquema do modelo como `maxLength`. Com espaço 0 ou negativo, o LLM não é chamado (`sem_espaco_para_complemento`). O S5 nunca corta o template: se o template preenchido passa de 300, a mensagem segue sem complemento, com `excede_limite`, para o S6 registrar `excede_300` | Cortar a mensagem em 300 | 19.6, 19.9 |
| S5-P11 | Texto_Padrao | O template preenchido, sem complemento. É determinístico e o mesmo em toda degradação (IA desligada, orçamento, falha da cadeia, saída reprovada) | O `texto_padrao` genérico da configuração | 33.8 |
| S5-P12 | Cupom diferente do piso | `ErroRedator` quando `valor_pct` difere do piso ou passa do teto: o S5 nunca oferece mais que o piso (D-A2). Cupom de 0% vira `<falta_cupom>`, para não sugerir um "cupom de 0%" | Deixar para o S6 (`acima_do_teto`) | 19.2, 19.6 |
| S5-P13 | Template como dado | O template vai ao Gateway em `textos_terceiros` (rótulo `template_aprovado`), dentro do bloco de dado, e não no contexto. Ele é configuração, mas um template adulterado não vira instrução | Mandar no contexto, como o `texto_base` do Reviews | 47.2, 47.12 |
| S5-P14 | Sem template ou oferta indisponível | Oferta `indisponivel`: etapa `pulado` com `oferta_indisponivel`, sem mensagem. Sem template do canal e do tipo: `degradado` com `sem_template_aprovado`, sem mensagem. Quem monta o Card decide o que mostrar (20.3 e 20.4) | Usar o template de outro canal | 19.6 |

## Modo_Simulado

`AdaptadorSimulado` ganhou variantes para o `complemento` do `redator_mensagem`, por tom (`neutro`, `formal`, `informal`), sem número, sem promessa e sem "!". Quando a frase não cabe no `maxLength`, o complemento fica vazio. Os outros subagentes não mudam: a variante só vale para `subagente_id = redator_mensagem` e o campo `complemento`.

## Ajuste no guardrail comum

A propriedade do S5 achou um texto que passava como "sem número": o algarismo sobrescrito "¹" não casava com `\d`. `numeros_ausentes` (`src/olist/llm/guardrails.py`) agora aplica NFKC antes da busca, então "¹", "₂", "③" e algarismos de largura plena contam como número (Req 2.4). A mudança é mais restritiva e vale para todos os subagentes. Pede revisão do `seguranca-lgpd`.

## Revisão de segurança do PR #392

Correções aplicadas antes do merge:

- **M1, pedido de dado pessoal.** O padrão exigia um verbo da lista ("informe", "envie"...) antes do objeto, e frases como "Qual é o seu telefone?" passavam. Agora o objeto basta: `cpf`, `rg`, `cnh`, `documento`, `telefone`, `celular`, `whats…`, `zap`, `e-mail`, `endereco`, `cep`, `senha`, `cartao`, `pix`, `conta bancaria`, `codigo`, `nome completo` e `dados`, sobre o texto normalizado sem acento. Os seis templates preenchidos e os complementos do Modo_Simulado não citam nenhum desses termos, então o padrão ficou como a revisão pediu. O teste `test_template_preenchido_nao_cai_nos_conteudos_proibidos_do_s5` confere os templates contra todas as categorias, menos `oferta_fora_do_template` (o template cita o cupom por definição).
- **M2, `valores_seller`.** Removido de `valores_da_regra` e `redigir`, com o filtro `_VALOR_SELLER`, a constante `VARIAVEIS_DA_REGRA` e o comentário que dizia que "outras variáveis vêm de `valores_seller`". Ver S5-P7.
- **M3, NFKC dos dois lados.** `numeros_da_entrada` (`src/olist/llm/guardrails.py`) agora aplica NFKC aos textos da entrada, como `numeros_ausentes` já fazia com a saída. "m²" na entrada libera o "2" de "Preço por m²." na saída. Algarismo sobrescrito na saída, sem o número na entrada, continua reprovando. Vale para todos os subagentes que usam o guardrail numérico.
- **B1, link.** `link_ou_endereco` reprova domínio genérico (`\b\w+\.[a-z]{2,}\b`), barra `/`, "ponto com/br/net/org" e "www". Efeito colateral aceito: "e/ou" e "palavra.palavra" sem espaço também reprovam, o que só leva ao Texto_Padrao.
- **B2, exclamação e caixa alta.** "¡" e "ǃ" (U+01C3) contam como exclamação, porque o NFKC não os leva a "!". Caixa alta com letras separadas por espaço ("G E N T E", 3 letras ou mais) reprova.

Limitações conhecidas, só registradas:

- **B3.** Oferta, urgência e garantia escritas por paráfrase fora das listas ("Leve dois e pague um.", "É a sua chance."), letras separadas por espaço em minúscula ("g a r a n t i a") e número por extenso fora de `_POR_EXTENSO` ("Separamos doze opções.") passam no complemento. Conferido em 10df3ff com `categorias_proibidas`. A defesa em camadas é o limite de 1 frase e 120 caracteres, o Texto_Padrao em caso de dúvida e a validação do S6 (20.2).
- **B4.** Os templates não têm frase de opt-out ("se não quiser mais receber..."). A decisão é do `product-owner` com o `designer-ux-a11y` (D6) e entra quando a Olist fornecer os templates reais.
- **B5.** O S5 não confere o Opt_In do cliente. A montagem do Card (20.3 e 20.4) precisa barrar o contato sem Opt_In antes de mostrar a mensagem.

## Pendências

- O limite de 300 caracteres e o teto do complemento ainda são constantes do módulo. O esquema da configuração não tem parâmetro para eles (pendência da 7.8, `arquiteto-python`).
- O tom por seller (S5-P4) depende de um bloco novo na Configuracao_Agente.
- Os seis templates são provisórios (D6) e pedem revisão de microcopy do `designer-ux-a11y`. A Olist precisa fornecer os templates reais.
- O enum `motivo` do S6 não tem um valor para `<falta_X>`. O corpo do Card diz que a variável faltante reprova no S6. A 20.2 decide o motivo (`arquiteto-python` se mudar o contrato).
