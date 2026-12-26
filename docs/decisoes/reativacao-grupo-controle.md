# Reativação: Grupo_Controle por hash e tabela `grupo_reativacao`

Tarefa principal 19.3 · Issue #117 · Requisitos 22.6, 22.9, 22.10 e 22.11 (R-16) · Property 49 · Dono: `engenheiro-dados` · Revisão: `seguranca-lgpd`.

O módulo `src/olist/agentes/reativacao/grupo_controle.py` é REGRA. Ele atribui cada cliente segmentado pelo S2 a tratamento ou controle e grava a atribuição no Estado da Plataforma, na tabela `grupo_reativacao` (migração `007_grupo_reativacao.sql`, armazém `ArmazemGrupoReativacao` em `src/olist/dados/estado.py`). Cada cliente de controle gera uma entrada `grupo_controle` no Log_Estruturado. As premissas abaixo cobrem pontos que a spec não define. Todas seguem o padrão provisório e aguardam a confirmação do `seguranca-lgpd` e do `product-owner`.

| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| GC-P1 | Entrada do hash | `cliente_pseudo`, e não `customer_unique_id`, como pede a R-16 e o ADR-007: a camada `agentes` só vê o pseudônimo. O pseudônimo é uma função fixa do `customer_unique_id` para a mesma `PSEUDONIMO_CHAVE`, então a atribuição continua dependendo só do cliente e do sal. Trocar a `PSEUDONIMO_CHAVE` muda os grupos, e essa troca já exige reprocessar o Estado (`verificar_chave`) | Hash do `customer_unique_id` na camada `dados`, que exporia o identificador bruto fora das visões | 22.9, 22.10, R-16 |
| GC-P2 | Função de hash | `HMAC-SHA256(sal, "olist.grupo_controle.v1:" + cliente_pseudo)`, primeiros 8 bytes como inteiro sem sinal, `mod 10000`. HMAC em vez de `hash(sal + id)` evita extensão de comprimento e segue o mesmo padrão do pseudônimo | SHA-256 simples da concatenação, como está escrito no design | 22.9 |
| GC-P3 | Proporção com mais de 4 casas | `limiar_baldes = round(proporcao_controle × 10000)`, meio para cima. A proporção efetiva tem resolução de 0,01 p.p. e é gravada com 4 casas (0,10 vira 1.000 baldes e `0.1000`) | Comparar com a proporção exata, sem baldes inteiros | 22.9 |
| GC-P4 | O que é o período de medição | O trio (`versao_regra = gc1`, `proporcao_controle`, `segredo_id`). Trocar a proporção ou o sal grava outro período, como manda o design (22.10). O vínculo do período com o checkpoint PDCA fica para a tarefa do PDCA | Coluna `periodo_id` ligada a `pdca_checkpoint`, que ainda não existe | 22.10, 22.12 |
| GC-P5 | Identificar o sal sem gravá-lo | `segredo_id = hex(HMAC-SHA256(sal, "olist.grupo_controle.segredo_id.v1"))[:12]`, a mesma construção do `chave_id` da `PSEUDONIMO_CHAVE`. O sal nunca vai à tabela nem ao log | Gravar só a proporção e perder a troca de sal | 22.10, 32.2 |
| GC-P6 | Sal ausente ou curto | Falha fechada com `ErroGrupoControle`, que cita só o NOME `REATIVACAO_SALT`. Piso de 32 bytes, o mesmo da `PSEUDONIMO_CHAVE`. Nada é gravado nem registrado no log | Seguir sem Grupo_Controle, o que quebraria a medição (22.6) | 22.6, 32.2 |
| GC-P7 | Reexecução no mesmo período | A chave primária é `(cliente_pseudo, versao_regra, proporcao_controle, segredo_id)` e a gravação usa `ON CONFLICT DO NOTHING`: vale a primeira atribuição, com a Data_Referencia dela. Se o grupo gravado divergir do calculado, a execução para com erro e nada vai ao log | Sobrescrever a linha a cada execução | 22.10 |
| GC-P8 | Log de cada execução | Cada execução registra uma entrada `grupo_controle` por cliente de controle avaliado nela, com `cliente_pseudo`, versão da regra, proporção, `segredo_id` e Data_Referencia em `detalhes`, e `mensagem_preparada = false` em `resultado` | Registrar só na primeira atribuição | 22.8, 22.11 |
| GC-P9 | Quem é atribuído | Os clientes que o S2 segmenta: os elegíveis e os bloqueados por `reclamacao_em_aberto`. O bloqueado que volta a ser elegível na Segunda_Janela já tem o grupo do período | Atribuir só os elegíveis da janela vigente | 22.9, 18.5 |
| GC-P10 | Colunas de desfecho | A tabela grava só a atribuição (`cliente_pseudo`, `chave_id`, `grupo`, `versao_regra`, `proporcao_controle`, `segredo_id`, `data_referencia`). Entrega, clique, compra e opt-out (22.7) entram por outra migração na tarefa das métricas da Reativação | Criar as colunas agora, sem quem as preencha (YAGNI) | 22.7 |

Com o mesmo sal, aumentar a proporção só move clientes do tratamento para o controle, porque o balde do cliente não muda. Um teste de propriedade confere isso.

## Pendências

- **Retenção e eliminação: fechada (dev-backend, revisão `seguranca-lgpd`; Req 47.3, 47.4, 47.11, 22.6; tarefa 9.7, Property 65).** `ESPECIFICACOES` de `src/olist/dados/retencao.py` inclui `EspecTabela("grupo_reativacao", coluna_data="data_referencia", coluna_pseudo="cliente_pseudo")`.
  - Expurgo: vence a linha com `data_referencia < Data_Referencia - retencao_dias.grupo_reativacao`. A coluna é DATE e o corte compara datas, então o dia do corte não vence. Prazo `null` (`<definir>`) não expurga e avisa no log. Expirar uma atribuição não grava bloqueio.
  - Eliminação do Titular: troca `cliente_pseudo` por `anon_<32 hex>`, aceito pelo CHECK da migração 007, em todas as linhas do Titular. O mesmo descartável vale para os vários períodos, e a chave primária continua única porque o período de cada linha não muda. Grupo, período e data ficam, então a contagem agregada do período não muda.
  - Bloqueio: `TabelaBloqueio` usa as tabelas presentes de `ESPECIFICACOES` como fontes, então o Titular que só aparece em `grupo_reativacao` também ganha o hash em `bloqueio_contato`.
  - A resposta de `POST /v1/admin/titulares/{cliente_pseudo}/eliminacao` passa a citar `grupo_reativacao`. Testes: `tests/dados/test_retencao.py`, `tests/api/test_titulares.py`, Property 65 em `tests/propriedades/test_privacidade.py`.
  - Premissa: depois da eliminação, o Titular continua no Dataset_Olist com o mesmo `cliente_pseudo`. O bloqueio faz `v_politica_contato` marcar opt-out, o S1 o exclui e o S2 não o segmenta, então uma nova execução não o grava de novo em `grupo_reativacao` (GC-P9).
- **Raiz de composição.** O serviço `GrupoControleReativacao` recebe o armazém, o Log_Estruturado, o Cofre_Segredos e a função `chave_id` por injeção (ADR-008). A ligação no pipeline da Reativação, entre o S2 e o S3, é da tarefa do pipeline.
- **`docs/governanca/lgpd.md`** (seção 4.2 e ROPA F-05) descreve a retenção e a eliminação de `grupo_reativacao`. Os desfechos entram no texto, pelo `seguranca-lgpd`, quando as colunas existirem.

## Medição no Dataset_Olist

Data_Referencia 2018-10-17, S1 e S2 reais, sal de teste, Estado num arquivo temporário. Saída de `tests/agentes/test_reativacao_grupo_controle_dataset.py` com `-s`:

| Grupo | Clientes | % |
|---|---|---|
| tratamento | 57.344 | 90,11% |
| controle | 6.294 | 9,89% |

A proporção observada fica 0,11 p.p. abaixo dos 10% configurados (tolerância da Property 49: 2 p.p.). A primeira execução grava os 63.638 clientes em 0,38 s. A segunda, com a lista em ordem inversa, devolve os mesmos grupos em 0,28 s e não grava nenhuma linha nova.
