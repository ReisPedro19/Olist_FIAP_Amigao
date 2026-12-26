# Reativação S6 Validador_Mensagem: premissas provisórias
Tarefa principal 20.2 · Issue #122 · Requisitos 19.8, 19.9 e 43.10, com 19.6, 19.7, 19.12 e R-13 · Property 26 (parte do S6; a 20.6 consolida) · Dono: `engenheiro-ia` · Revisão: `seguranca-lgpd` (PII, URL e termos), `arquiteto-python` (acréscimos de contrato).

O S6 é um Subagente_REGRA, sem LLM, como diz o design ("S6 Validador_Mensagem | REGRA | Limite, Alçada, PII, URL"). O módulo `src/olist/agentes/reativacao/s6_validador.py` só aprova ou reprova: nunca reescreve, corta nem mascara a mensagem. A mesma função (`validar_mensagem`) valida a mensagem do S5 (`validar_saida_do_s5`, contra a oferta do S4) e o texto editado pelo seller (`revalidar_texto_editado`, contra `corpo.oferta` do Card). A raiz de composição liga o S6 ao `editar` de `POST /v1/acoes` em `montar_validador_texto`, para `tipo_card = reativacao_mensagem`. Texto reprovado devolve 422 `VALIDACAO_TEXTO` com um detalhe por check, e o Card fica na versão anterior. As premissas abaixo cobrem pontos que a spec não define. Todas usam o padrão provisório e aguardam a confirmação do `product-owner`.

| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| S6-P1 | Motivo para `<falta_X>` (pendência da 20.1) | Motivo novo `variavel_ausente`, acrescentado ao enum de forma aditiva. Dispara com `<falta_X>` no texto, com chave `{X}` sem preencher ou com `faltantes` não vazio na saída do S5 (falha fechada) | Reusar `pii` ou outro motivo existente | 19.7, 19.9 |
| S6-P2 | Um motivo ou vários | `motivo` continua único: é o primeiro check reprovado na ordem do enum. O campo novo e opcional `checks` lista todos os reprovados, na mesma ordem, sem repetição. O 422 `VALIDACAO_TEXTO` leva um detalhe por check. Ordem: `excede_300`, `acima_do_teto`, `pii`, `url_nao_autorizada` (os do Req 19.8 e 19.9), depois `variavel_ausente`, `cupom_divergente`, `promessa_proibida`, `termo_proibido`, `formato_proibido` e `mensagem_vazia` | Só o primeiro motivo, sem lista | 19.9, 43.10 |
| S6-P3 | Contagem de caracteres | `len` do texto, em code points, sem aparar espaço. É a contagem do S5 e do `contarCaracteres` do Painel. Até 300 passa, 301 reprova | Contar grafemas | 19.6, 19.8 |
| S6-P4 | "Autorização de URL" | Não há lista de URLs autorizadas na spec nem na configuração, então nenhuma URL é autorizada: `https:`, `www`, domínio (`.com`, `.br`, `.net`, `.org`, `.io`, `.ly` e outros), encurtador e chamada para link ("clique", "link", "site") reprovam com `url_nao_autorizada`. Quando a Olist definir a lista, ela entra como parâmetro da configuração | Aceitar o domínio da loja | 19.8 |
| S6-P5 | Exclamação | Só "!" repetido ("!!", "! !") reprova, como dizem o Req 19.6 e a Property 26. Um "!" passa. O exemplo válido do contrato do S6 ("Olá! Que tal...") continua válido. O complemento do S5 continua sem nenhum "!" (S5-P9): a regra mais estrita do S5 vale só para o que o modelo escreve | Reprovar qualquer "!", como o S5 | 19.6 |
| S6-P6 | Cupom no texto | Todo percentual escrito ("10%", "7,5 %", "10 por cento") tem de ser igual ao piso da Alçada e ao `valor_pct` do S4 (D-A2). Acima do teto: `acima_do_teto`. Abaixo do teto e diferente do piso: `cupom_divergente`. "%" ou "por cento" sem número, valor em reais, brinde, frete grátis, cashback, voucher, bônus e crédito também são `cupom_divergente`, porque a Alçada não os cobre. Sem oferta de cupom (cross-sell), qualquer percentual ou menção a cupom ou desconto reprova. Texto que cita o cupom sem número passa | Conferir só o teto | 19.2, 19.8 |
| S6-P7 | Oferta ilegível no Card | `corpo.oferta` ausente, que não é cupom ou com número inválido (booleano, texto, NaN) conta como "sem cupom". Assim, qualquer percentual ou menção a cupom reprova (falha fechada) | Levantar erro | 19.8, 43.10 |
| S6-P8 | Conteúdo proibido do S5 no texto inteiro | Valem as categorias de `CONTEUDOS_PROIBIDOS_S5`, exceto `oferta_fora_do_template` (o template de cupom fala em "cupom de 10% de desconto", e a oferta é conferida pela S6-P6) e `exclamacao` (S6-P5). Promessa de recompra, garantia, prazo e urgência e ganho viram `promessa_proibida`. Pedido de dado pessoal e jargão interno viram `termo_proibido`. Link vira `url_nao_autorizada`. Caixa alta vira `formato_proibido`. Os marcadores `<falta_X>` e `{X}` saem só da busca de jargão e de oferta | Aplicar o S5 inteiro | 19.12, 2.4 |
| S6-P9 | Termos da configuração | Os termos `proibido` de `config/sinteticos.yaml` (`sinteticos_termos`) entram por `ConfigValidadorMensagem`, montada na raiz de composição (`montar_config_validador_mensagem`). São os mesmos do S7. Nada literal no módulo | Lista própria da Reativação | 13.6, 19.12 |
| S6-P10 | Formato | Emoji, caractere invisível, caixa alta (3 letras maiúsculas seguidas, a regra do S5) e "!" repetido são `formato_proibido`. A sigla de categoria "CDs" passa | Um motivo por formato | 19.6 |
| S6-P11 | Texto vazio | Texto vazio ou só com espaço reprova com `mensagem_vazia`. O Serviço de Ações já recusa texto vazio antes, então o check protege a mensagem do S5 | Deixar passar | 19.8 |
| S6-P12 | Falso positivo de categoria | "presente" não entra na lista de oferta fora da Alçada: a categoria real "relógios e presentes" entra no template e reprovaria toda mensagem dela. Um teste confere as 73 categorias nos seis templates | Manter "presente" e trocar o nome da categoria | 19.6 |

## O que o S6 não faz
- Não chama o Gateway_LLM e não lê o relógio. Não manda o texto ao log: `detalhes_log()` leva só `valida`, `motivo`, `checks` e `caracteres`. A exceção `ErroValidadorMensagem` não traz o texto.
- Não decide o estado do Card. Quem monta o Card (20.3 e 20.4) grava `validacao = {valida, motivo}` (`validacao_do_card()`) e só mostra para aprovação a mensagem válida (Req 19.16).
- Não limita frases: o Req 19.6 não pede limite de frases para a mensagem de reativação.

## Pendências
- O limite de 300 caracteres continua constante do S5 (pendência da 7.8, `arquiteto-python`).
- A lista de URLs autorizadas (S6-P4) depende da Olist.
- O exemplo `card-reativacao-0001` de `contratos/esquema_card/card.json` e o primeiro exemplo de `corpo_reativacao_mensagem.json` têm cupom de 10% com piso 5. Pela D-A2 o valor é o piso, e o texto do exemplo reprova no S6 com `cupom_divergente`. O teste `tests/composicao/test_acoes_reativacao.py` registra a divergência. Corrigir o exemplo (piso 10) é do `arquiteto-python`.
- O Painel (`Prototipo/`) ainda não tem microcopy para os motivos novos (`dev-frontend` e `designer-ux-a11y`, na 20.5).
- O `nucleo` grava `validacao = {valida: true, motivo: null}` no `editar` aceito sem olhar o S6. Está correto, porque o S6 já aprovou o texto, mas a 20.3 pode querer gravar o resultado do S6.
## Revisão de segurança da 20.2
A revisão do `seguranca-lgpd` reprovou a primeira versão: o S6 dependia dos padrões do S5 (`CONTEUDOS_PROIBIDOS_S5`), feitos para o complemento curto, e deixava passar pedido de dado pessoal, URL disfarçada e número fora do cupom. O S6 é a última barreira antes de o seller aprovar a mensagem, então ganhou padrões próprios em `src/olist/agentes/reativacao/s6_validador.py`, com falha fechada. Os padrões do S5 continuam somados aos do S6 (defesa em profundidade), mas os exemplos da revisão reprovam só com os do S6 (`checks_proprios`, teste `test_os_padroes_proprios_do_s6_reprovam_sem_o_s5`). Antes da correção, a branch recebeu as correções da 20.1 (`pedido_de_dado_pessoal` sem verbo, NFKC, domínio genérico e "¡" no S5) e a `main`, sem conflito.
Os padrões rodam sobre o texto normalizado (`normalizar` do Gateway: NFKC, minúsculas, sem acento, sem invisível, homóglifos trocados) e sobre uma segunda versão com as letras isoladas juntadas: "c p f", "C.P.F." e "G.a.r.a.n.t.i.d.o" viram "cpf" e "garantido". Espaço duplo ou ". " dentro da sequência separa palavras, para "P A R A  V O C Ê. G a r a n t i m o s" virar "PARA VOCÊ Garantimos".
| # | Achado | Correção | Check |
|---|---|---|---|
| A1 | Pedido de dado pessoal | (a) `seu`, `sua`, `teu`, `tua`, `seus`, `suas`, `qual`, `quais`, `me` ou `nos` seguido, em até 3 palavras, de substantivo sensível (CPF, RG, CNH, documento, telefone, celular, número, WhatsApp, zap, e-mail, endereço, CEP, senha, cartão, Pix, chave, conta, agência, código, dados, nascimento, nome completo). (b) Verbo de pedido (informe, envie, mande, manda, passe, passa, compartilhe, diga, conte, preencha, responda, confirme, digite) seguido do mesmo substantivo. (c) Letras isoladas juntadas antes | `termo_proibido` |
| A2 | URL e canal fora da plataforma | Domínio genérico, `/`, IPv4, esquema (`javascript:`, `mailto:`, `tel:` e qualquer `palavra:` colada no texto seguinte), "ponto com", "olist . com", "com barra", "www", "link", "clique", "site", `@perfil`, WhatsApp, zap, insta, Telegram e link em markdown | `url_nao_autorizada` |
| M1 | Número fora do cupom | Todo número escrito com algarismos (qualquer sistema Unicode, depois de NFKC) tem de ser o cupom da Alçada (piso, D-A2). Sem cupom (cross-sell), qualquer número reprova. Vírgula é o separador decimal. Número com ponto ("10.000", "1.234,50") é ambíguo e reprova. Somam-se "off", "pct", "free", "leve N pague" e "por nossa conta" | `cupom_divergente` (`acima_do_teto` para percentual acima do teto) |
| M2 | Prazo e promessa | "até" com dia da semana, "assegur…", "garant…", "prometemos", "reserve", "já" depois de imperativo, "compra segura", "entrega rápida". Datas "dd/mm" e "48h" caem no M1 e, a data, também no A2 (`/`) | `promessa_proibida` |
| B1 | Termo da configuração com letras separadas | Os termos `proibido` também rodam sobre a versão com as letras juntadas ("p a l a v r a o") | `termo_proibido` |
| B2 | Exclamações espalhadas | Conta "!", "¡" e U+01C3 no texto inteiro, depois de NFKC. Mais de uma reprova. Uma só continua aceita (S6-P5) | `formato_proibido` |
| B3 | Marcador incompleto | `<falta` com espaço ou `_`, fechado ou não, e qualquer chave `{...}`. O marcador sem fechar vai só até o fim da palavra, para não esconder o resto do texto das outras buscas | `variavel_ausente` |
| B5 | HTML | `<` seguido de letra, `/` ou `!` (fora dos marcadores `<falta_X>`) | `formato_proibido` |
| B6 | Cupom fora da faixa no Card | `valor_pct`, `piso` ou `teto` fora de 0 a 100 no corpo do Card contam como "sem cupom" | `cupom_divergente` |
| S6-P13 | Disfarce por letras isoladas | Três ou mais letras isoladas seguidas ("c p f e o") reprovam como formato, mesmo que a palavra juntada não bata com nenhum padrão | `formato_proibido` |
| S6-P14 | Categoria com algarismo | "Casa e conforto (linha 2)" e "Eletrodomésticos (linha 2)" são nomes reais. A raiz de composição passa os nomes de `config/categorias_nome.yaml` (`montar_config_validador_mensagem`), e o S6 tira só esses nomes exatos antes de contar os números. Sem a lista, a mensagem reprova (falha fechada). Outro número no mesmo texto continua reprovando | `cupom_divergente` |
### Falsos positivos avaliados
- Os seis templates de `config/sinteticos.yaml` preenchidos com o cupom de 10% e as 73 categorias continuam aprovados (`test_as_73_categorias_nos_seis_templates_passam`), assim como a saída do S5 em Modo_Simulado nos três canais.
- O "%" do cupom não conta como número extra: o percentual é o próprio cupom. "10 %" e "10,0%" passam. Percentual acima do teto continua `acima_do_teto`, sem `cupom_divergente` junto.
- "a sua próxima compra de telefonia", "suas opções", "o cupom é seu", "Conte com a gente" e "instrumentos musicais" passam (`test_textos_legitimos_continuam_aprovados`). O possessivo só reprova perto de um substantivo sensível, e "telefonia" não é "telefone".
- "insta" ficou como `\binsta(?:gram)?s?\b`, e não `insta\w*`, porque `insta\w*` reprovaria "instalação" e "instantâneo". "@lojax" e "Instagram" continuam reprovando.
- O esquema genérico (`palavra:`) só reprova quando o texto segue colado depois dos dois pontos. "Cupom: 20 de desconto" reprova pelo número, e não por URL.
- Falsos positivos aceitos (falha fechada): "e/ou", "compra.Fique" sem espaço, "de A a Z" (três letras isoladas), "10.5%" com ponto decimal, qualquer ano ou quantidade no texto ("Desde 2017") e "responda este e-mail". Todos levam o seller a reescrever, e nenhum aparece nos templates aprovados.
### Conferência por mutação
Cada mutação desliga um padrão e roda `tests/agentes/test_reativacao_s6_validador.py`, `tests/propriedades/test_reativacao_s6_validador.py` e `tests/composicao/test_acoes_reativacao.py` (186 testes).
| Mutação | Resultado |
|---|---|
| A1: desliga o padrão próprio de pedido de dado | 4 testes falham (exemplos e Property 26) |
| A1: tira a junção de letras isoladas | 10 falham |
| A1: tira só o ramo do possessivo e interrogativo | 1 falha |
| A1: desliga só o `pedido_de_dado_pessoal` do S5 | nenhum falha: o S6 reprova sozinho |
| A2: desliga o padrão próprio de URL e canal | 11 falham |
| A2: tira só o domínio genérico | 1 falha (exemplos "loja.shop" e "minhaloja.com.br", acrescentados porque a primeira rodada não pegou a mutação) |
| A2: desliga só o `link_ou_endereco` do S5 e o `_URL_EXTRA` | nenhum falha: o S6 reprova sozinho |
| M1: ignora número sem "%" | 10 falham |
| M1: tira "off", "pct", "leve N pague" e "por nossa conta" | 2 falham |
| M1: aceita ponto como separador decimal | 1 falha ("10.000%") |
### Só registrados (sem correção nesta tarefa)
- **B4, nome próprio e telefone por extenso.** "Fale com a Maria" ou "onze nove oito sete…" não reprovam. Detectar nome próprio pede lista de nomes ou NER, e número por extenso pede um analisador próprio. Os dois ficam para o `seguranca-lgpd` decidir, com o Mascarador_PII.
- **B7.** Fica registrado, sem correção nesta tarefa, como pede a revisão. O pedido de correção não descreve o achado, então o texto dele fica no relatório do `seguranca-lgpd`.
- A sequência de letras isoladas junta todas as letras de uma palavra disfarçada, mas não separa palavras com espaço simples ("g a r a n t i a d e …" vira uma palavra só). O S6-P13 reprova esse caso como formato.
## Revalidação de segurança da 20.2
A revalidação do `seguranca-lgpd` aprovou com ressalvas e pediu R1 a R4 antes do merge. Os textos citados, com cupom de 10% e Alçada de 10 a 30, passavam no S6 e agora reprovam. Eles estão parametrizados em `tests/agentes/test_reativacao_s6_validador.py` (`R1_DOMINIOS`, `R2_CANAIS`, `R3_DADOS` e `R4_OFERTAS`) e entraram como famílias novas em `tests/geradores/validador_mensagem.py` (Property 26). Os padrões de R1, R2 e R3 são do próprio S6 (`checks_proprios`), sem depender do S5.
| # | Achado | Correção | Check |
|---|---|---|---|
| R1 | Domínio disfarçado | Antes da busca de URL, U+3002, U+FF61 e U+FE12, "(.)", "[.]", "{.}", "(dot)" e " dot " viram "." (`_PONTO_DISFARCADO`). "ponto" seguido de qualquer palavra de 2 a 24 letras reprova, exceto conectivo (`_CONECTIVO`: de, do, da, e, a, o, em, para, por, que e outros), para "ponto de encontro" passar. "barra" seguido de palavra que não é conectivo ("olist barra promo"). Vírgula colada a com, br, net, org, shop, store, site, online, app ou io ("minhaloja,com"). "cama, mesa" tem espaço e passa. Encurtador sem ponto ("tinyurl", "bitly", "bit ly") e "hxxp"/"hxxps" | `url_nao_autorizada` |
| R2 | Canal fora da plataforma | "privado", "pv", "inbox", "dm", "direct", "mensagem direta", "wpp", `zap\w*` sem limite de palavra à esquerda ("zapzap", "uatizapi"), "face" e "facebook", "tiktok", "signal", "liga", "ligar", "ligue", "liguem", "ligamos", "qr", "google" e "busque/procure/pesquise ... na web/internet" | `url_nao_autorizada` |
| R3 | Pedido de dado por paráfrase | `_SENSIVEL` ganhou identidade, `cadastr\w*`, contato, "informações pessoais", `localizac\w*`, aniversário, mãe e login. Verbos de pedido novos: atualize, deixe, confirmar e informar. "conta" saiu da janela de 3 palavras do possessivo e vale só colada a ele ("sua conta", "qual a conta") ou depois de verbo de pedido | `termo_proibido` |
| R4 | Oferta somada | Mais de um percentual no texto reprova (`_MAX_PERCENTUAIS = 1`). `_OFERTA_FORA_DA_ALCADA` ganhou "dobro", "N vezes" (palavra antes de "vezes"), `acumul\w*`, `vitalic\w*`, "para sempre", "segunda/segundo compra, item, unidade, produto ou pedido" e "mais/outro/extra" seguido de número por extenso de dois a cem ("mais quinze") | `cupom_divergente` |
Mudanças de teste por causa da correção: "Ligue (11) 98765-4321" agora também reprova como `url_nao_autorizada`, e "<falta_categoria ... Leve 60%" também como `cupom_divergente` (segundo percentual). No gerador da Property 26, o número solto passou de "Conte N vezes conosco" para "Separamos N opções", porque "vezes" agora reprova sozinho, e o percentual extra sobre o template de cupom passou a ser `cupom_divergente`.
### Falsos positivos da revalidação
- Continuam aprovados: os seis templates com as 73 categorias (`test_as_73_categorias_nos_seis_templates_passam`), `test_textos_legitimos_continuam_aprovados`, "Conte com a gente se precisar de ajuda.", "Fique à vontade para conhecer quando quiser.", "opções de telefonia", "instrumentos musicais", "cama, mesa e banho", "relógios e presentes", "Às vezes vale conhecer..." e "um ponto de encontro" (`test_revalidacao_falsos_positivos_continuam_aprovados`).
- **Corrigido:** "Sua opinião conta: cupom de 10%." reprovava como `termo_proibido`, porque "conta" caía na janela de 3 palavras depois de "sua". Agora passa.
- **Documentado, sem correção:** "O cupom de 10% é seu, aproveite na próxima compra de instrumentos musicais." reprova como `promessa_proibida` pelo padrão `prazo_ou_urgencia` do S5 (`\baproveite\b`), que o S6 soma por defesa em profundidade (S6-P8). Os padrões próprios do S6 não reprovam o texto (`test_revalidacao_aproveite_continua_reprovado_pelo_s5`). Tirar "aproveite" só no S6 pediria copiar e editar o padrão do S5, e a decisão sobre "aproveite" como urgência é do S5 (20.1). Falha fechada: o seller reescreve sem "aproveite".
- Falsos positivos novos aceitos (falha fechada): "ponto" ou "barra" seguido de palavra que não é conectivo ("ponto alto", "barra lateral", "ponto final"), "face" e "liga" como substantivo, "Google" e "Facebook" citados como marca, "mãe" perto de possessivo ("o presente da sua mãe"), "às vezes" passa mas "muitas vezes" reprova, e "segunda compra" mesmo sem oferta.
### Conferência por mutação da revalidação
Cada mutação altera `s6_validador.py`, roda as três suítes do S6 (249 testes) e restaura o arquivo.
| Mutação | Resultado |
|---|---|
| R1: desliga `_PONTO_DISFARCADO` | 8 falham |
| R1: tira só os pontos ideográficos | 5 falham |
| R1: tira só "(.)" e "[.]" | 2 falham |
| R1: tira só " dot " | 1 falha |
| R1: volta "ponto" só com com, br, net e org | 2 falham |
| R1: volta "barra" só com TLD ou www | 1 falha |
| R1: tira a vírgula com TLD | 3 falham |
| R1: tira encurtador sem ponto e "hxxp" | 5 falham |
| R2: desliga os canais novos e volta `\bzap\b` | 18 falham |
| R2: volta só `\bzap\b` | 3 falham |
| R2: tira só "liga/ligue" | 3 falham |
| R2: tira só "google" | 1 falha |
| R3: tira os substantivos novos | 10 falham |
| R3: tira só "conta" colada ao possessivo | 1 falha ("Qual a sua conta?", acrescentado porque a primeira rodada não pegou a mutação) |
| R3: devolve "conta" à janela do possessivo | 2 falham (falso positivo "Sua opinião conta") |
| R4: aceita qualquer número de percentuais | 4 falham |
| R4: tira os termos novos de `_OFERTA_FORA_DA_ALCADA` | 8 falham |
| R4: "vezes" sem a exceção de "às vezes" | 1 falha (falso positivo) |
### Só registrados (R5 a R7)
- **R5, R6 e R7.** Ficam registrados, sem correção nesta tarefa, como pede a revalidação. O pedido de correção não descreve os achados, então o texto deles fica no relatório do `seguranca-lgpd`.
- Número por extenso fora do padrão "mais/outro/extra + número" ("quinze reais de volta" pega por "reais"; "ganhe quinze" pega pelo S5; "são quinze opções" passa) segue com o B4.
