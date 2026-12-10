# Revisão de segurança e LGPD da Sprint 2

Revisor: `seguranca-lgpd`. Branch `task/principal-revisao-seguranca-sprint-2` (base 1e6f72c).
A conformidade LGPD final depende do encarregado de dados da Olist. Este documento registra premissas, não conformidade.

## Parte 1: Mascarador_PII e pseudônimo

Escopo: tarefas 11.1, 11.2 e 11.3 da spec principal (Req 11.1, 11.2, 11.6, 11.8 a 11.12, 21.2, 21.7, 47.11; Properties 2, 3, 4).
Método: leitura do código e dos testes, mais sondagens com entradas sintéticas (nenhum registro do `Database_Olist/` foi usado). Sem `bandit` nem `pip-audit` nesta parte.

### Vereditos

| Tarefa | Veredito | Motivo |
|---|---|---|
| 11.1 Mascarador_PII | **Reprovado** até corrigir o achado 1 | Nenhum vazamento de campo PII no caminho normal, mas o mascarador tem custo quadrático e não limita o tamanho do texto (achado 1). Os achados 2 a 5 não bloqueiam. |
| 11.2 `cliente_pseudo` | **Aprovado com ressalvas** | HMAC-SHA256 com chave do Cofre, falha fechada, sem segredo em mensagem de erro. Ressalvas: achado 9. |
| 11.3 Properties 2, 3, 4 | **Aprovado com ressalvas** | Propriedades presentes, com comentário `Feature:` e perfil Hypothesis respeitado. Os geradores de nome só usam nomes da própria lista (achado 10). |

### Achados

Todos os testes dos achados 1 a 3 estão em `tests/agentes/test_revisao_seguranca_mascarador.py` (`xfail(strict=True)`; 3 xfailed).

1. **Alta. Custo quadrático e sem limite de tamanho (DoS).** `src/olist/observabilidade/padroes_pii.py:23` e `src/olist/agentes/comum/mascarador_pii.py:131`.
   - Causa: `[\w.+-]+@` e `[\w.+-]+\s*(?:\(at\)…)` testam todo ponto de partida e varrem a sequência inteira. `mascarar_texto` não corta o tamanho da entrada.
   - Medido: `"a" * 8000` leva 1,0 s, `"a." * 8000` leva 4,4 s. Em 100 mil caracteres, o tempo passa de minutos. Texto de avaliação do Olist é curto, mas a mensagem do seller no Chat_Agente (Req 39.6) passa pelo mesmo caminho e não achei limite de tamanho (`grep` de `max_length` só acha `seller_id`). Um seller autenticado trava um worker.
   - Correção sugerida: limitar o texto de entrada (por exemplo 5.000 caracteres: acima disso, mascarar tudo ou recusar com erro de validação na API) e limitar os quantificadores (`[\w.+-]{1,64}@`). Teste: `test_achado_1_...`.

2. **Média. `preservar` aceita qualquer valor, inclusive o `customer_id`.** `mascarador_pii.py:407-418` (`_protegidos`) e `:528-577` (`mascarar_registro_cliente`).
   - Causa: o valor passado em `preservar` vira trecho protegido sem conferir o formato e sem comparar com os campos PII do registro. Demonstrado: `preservar=[customer_id]` deixa o `customer_id` em claro no texto. Um erro do chamador (passar a coluna errada) vaza a chave direta ao LLM, e a Property 2 não cobre esse caso.
   - Correção sugerida: em `mascarar_registro_cliente`, descartar de `preservar` todo valor igual a um `_valores_pii` (comparando sem caixa). Em `mascarar_texto`, exigir `fullmatch(r"[0-9a-f]{32}")` para cada item. Teste: `test_achado_2_...`.

3. **Média. Qualquer 32 hexadecimais depois de `cp1_` passa como "pseudônimo".** `mascarador_pii.py:123` (`_PROTEGIDO_FIXO`).
   - Causa: o padrão só confere o formato, sem `(?<![\w])` antes e sem saber se o valor é um pseudônimo conhecido. `cp1_<customer_id>` e `xcp1_<customer_id>` saem em claro. Pouco provável em texto real, mas o texto é controlado por terceiros (cliente, seller).
   - Correção sugerida: proteger só os pseudônimos que o chamador passa (como `preservar`) ou exigir limite de palavra antes de `cp1_`. A segunda opção ainda deixa passar `cp1_<customer_id>` isolado, então a primeira é a mais segura. Teste: `test_achado_3_...`.

4. **Média. `order_id` e `review_id` seguem em claro ao LLM.** `mascarador_pii.py:528-577` (o registro repassa todo campo que não está em `CAMPOS_PII_CLIENTE`).
   - Parecer sobre a decisão do usuário (manter `order_id` do dataset, sem `pedido_ref`): **aceito com ressalva.** Mascarar por padrão 32 hexadecimais soltos no texto e só liberar com `preservar` é o comportamento correto (falha fechada). A inconsistência é o registro: o `order_id` vai ao LLM no campo, mas é mascarado no texto se ninguém o passar em `preservar`. Isso não é vazamento, só texto mais pobre.
   - Risco que sobra: no dataset público, `orders.order_id` liga ao `customer_id`. Quem tem o dataset reverte o mascaramento do `customer_id` a partir do `order_id`. No piloto com dados do Kaggle o dano é pequeno, porque os próprios ids já são opacos e o dataset é público. Com dados reais da Olist, o `order_id` seria dado pessoal pseudonimizado ligável pela Olist. Premissa a confirmar com o encarregado: `order_id` é identificador operacional aceitável no LLM externo.
   - `review_id` não foi decidido pelo usuário e tem o mesmo problema (liga a `order_id`). O desenho é lista de bloqueio (denylist): qualquer campo novo no registro passa em claro.
   - Correção sugerida: o `order_id` só segue ao LLM externo se o encarregado aceitar. Senão, `pedido_ref` por HMAC. Trocar a denylist por lista de campos permitidos (allowlist) em `mascarar_registro_cliente`, e tirar `review_id`.

5. **Média. CEP completo escapa em três formas.** `src/olist/observabilidade/padroes_pii.py:29` e `mascarador_pii.py:143`.
   - Causa: `\d{5}-\d{3}` exige hífen e o padrão com rótulo exige `\d{5}-?\d{3}`. Saem em claro `cep: 01.310-100`, `cep 01310 100` e `01310100` sem rótulo. O CEP de 8 dígitos é mais específico do que o `customer_zip_code_prefix` (5 dígitos) que o Req 11.9 manda mascarar.
   - Correção sugerida: aceitar `\d{2}\.?\d{3}[-\s.]?\d{3}` quando houver o rótulo "cep", e `\d{5}[-\s]?\d{3}` fora dele só junto de uma cidade ou UF, ou mascarar todo número de 8 dígitos seguidos. Sem teste `xfail` (média).

6. **Baixa. Normalização Unicode só em NFC.** `mascarador_pii.py:93-96` (`_limpar`).
   - Causa: letras e símbolos de largura total (`ｊｏão＠ｇｍａｉｌ．ｃｏｍ`) não viram ASCII, então o e-mail passa. Os dígitos de largura total já são tratados em `_plano`.
   - Correção sugerida: usar NFKC em `_limpar`. Cuidado com o tamanho do texto plano: NFKC pode mudar o comprimento (ligaduras), e `_plano` depende de mesmo tamanho.

7. **Baixa. E-mail escrito com espaços ou por extenso sai pela metade.** `mascarador_pii.py:128-135`.
   - `joao.silva @ gmail . com` sai como `<mascarado>.silva @ gmail . com` (o domínio e o sobrenome ficam). `j o a o @ g m a i l . c o m` passa inteiro. `joão (arroba) gmail.com` mascara só o nome.
   - Correção sugerida: tolerar espaço ao redor de `@` e de `.` no padrão de e-mail. Letras separadas por espaço é caso extremo, aceito como risco residual.

8. **Baixa. Telefone fixo de 8 dígitos sem separador.** `padroes_pii.py:26-28` e `mascarador_pii.py:140-141`.
   - `fone: 33334444` passa (com hífen é mascarado). Mascarar todo número de 8 ou 9 dígitos depois de rótulo ("fone", "tel", "cel", "whats") resolve.

9. **Baixa. Pseudônimo: chave validada só pelo tamanho e identificador sem normalização.** `src/olist/agentes/comum/pseudonimo.py:83-87` e `:97-100`.
   - A chave `"k" * 32` (usada no teste) e qualquer valor de 32 bytes passam, inclusive um texto de exemplo do `.env.example`. O `.env.example:22` está com valor vazio, correto. Sugestão: rejeitar chave com poucos caracteres distintos e documentar a geração (`secrets.token_hex(32)`).
   - O `customer_unique_id` não é aparado nem normalizado: `"ABC"` e `"abc"`, ou `" abc"` e `"abc"`, geram pseudônimos diferentes. Se um dia o dado vier com outra caixa, o opt-out (Property 50) deixa de bloquear. Sugestão: definir no contrato que o id é usado exatamente como vem do dataset (hexadecimal minúsculo) e rejeitar valor fora de `[0-9a-f]{32}` no piloto, ou normalizar com `strip().lower()` nos dois módulos de uma vez.
   - Pontos corretos: HMAC-SHA256 truncado em 128 bits (colisão prática só com cerca de 2^64 clientes), chave lida a cada chamada, mensagens de erro sem valor, sem chave padrão, igualdade com `dados.pseudonimo` testada. A rotação de chave segue pendente e registrada em `docs/governanca/lgpd.md`, seção 5.4.

10. **Baixa. Os geradores de teste não medem a cobertura real de nomes.** `tests/geradores/privacidade.py:103-113` e `tests/propriedades/test_privacidade.py:209-300`.
    - Os nomes dos testes vêm das listas `PRENOMES` e `SOBRENOMES` do próprio código. A Property 2 prova então que a lista é aplicada, e não que ela cobre os nomes que aparecem nas avaliações. Nenhum teste cobre `preservar` indevido, texto longo ou as variantes dos achados 5 a 8.
    - Correção sugerida (dono: `qa-testes`): um conjunto de nomes sintéticos fora da lista, com a taxa de acerto registrada como linha de base e revisada no PDCA, mais os casos dos achados 1 a 3.

11. **Média, a confirmar na parte 2. O controle compensatório de nome raro não cobre o chat.** `tests/propriedades/test_privacidade.py:247-300` (fluxo `chat` com perfil `openai-gpt`).
    - O Req 11.12 limita o texto livre de avaliação aos fluxos `dado_sensivel`. A mensagem do seller (Req 39.6) passa pelo mesmo mascarador, mas o fluxo `chat` pode usar perfil externo. Um nome raro digitado pelo seller chega ao LLM externo. O seller digita dado de cliente com menos frequência do que o cliente escreve de si mesmo, mas a possibilidade existe. Não verifiquei o Gateway nesta parte.

### Nome raro fora da lista: decisão

**Aceito com ressalva**, nas condições abaixo.

- O mascarador é por lista e regra, sem NLP, e nenhuma lista cobre todo nome. Em prosa livre, o nome raro sem pista de apresentação, saudação ou assinatura passa (`Entregue p/ Zyxwvutsr Qwerty` sai inteiro). As pistas funcionam: `meu nome é Zyxwv`, `Att, Xavante Quispe` e `Dona Zuleide` foram mascarados. O texto do código já documenta o limite.
- O controle compensatório é correto e verificável: nos fluxos `dado_sensivel`, o texto só vai a Perfil_Local ou Modo_Simulado (Req 11.12; P41). Verificar o bloqueio no Gateway é tarefa da parte 2.
- Condições: (a) o controle vale também para o chat, ou o chat é declarado fora do risco no registro de decisões (achado 11); (b) taxa de acerto para nomes fora da lista medida e revisada no PDCA (achado 10); (c) o encarregado confirma a lista de fluxos `dado_sensivel` (D9).

### Pontos verificados sem achado

- Campos PII do registro: os quatro campos viram `<mascarado>`; PII incompleta mascara tudo, inclusive o texto livre (Req 11.6). Texto nulo, vazio ou só com espaço sai vazio (Property 4).
- `cliente_pseudo` fora do formato levanta `ValueError` sem repetir o valor. O valor mascarado não é aceito de volta como pseudônimo.
- Idempotência e determinismo do mascaramento. Um `customer_id` maiúsculo ou com caractere invisível dentro (categoria Cf) é mascarado. Cidade e CEP do registro são mascarados no texto, com ou sem acento.
- Nenhum log, nenhuma exceção com texto de cliente nos módulos revisados.
- E-mail, CPF, CNPJ, telefone com DDD e `+55`, endereço com número e sem número, URL, usuário de rede social e 32 hexadecimais soltos (em qualquer caixa) são mascarados.
- Propriedades 2, 3 e 4 têm comentário `Feature: olist-ai-agents-marketplace, Property N` e `@example` de regressão.

### Limitações desta parte

- Não rodei `bandit` nem `pip-audit` (previstos para o fechamento da revisão).
- Não medi a taxa de acerto de nomes contra textos reais do dataset, para não manipular dados pessoais de terceiros.
- A cobertura da suíte existente não foi reexecutada: rodei só os testes novos e o `ruff`.
