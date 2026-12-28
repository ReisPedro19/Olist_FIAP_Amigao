# Tela Configurações do Console_Admin (premissas provisórias)

Tarefa principal 22.2 · Issue #134 · Requisitos 44.1 a 44.8, 29.10, 29.12, 32.7, 34.9 e 34.10 (com 29.3, 29.4, 29.9, 34.6, 36.4, 44.9 e 47.8) · Properties 34, 35, 36 e 44 (lado do Painel e da simulação) e F13 · Dono: `dev-frontend` · Revisão: `designer-ux-a11y` e `seguranca-lgpd`.

A tela consome a API administrativa da tarefa 22.1 (contrato 1.13.0, premissas ADM-P1 a ADM-P18 em `docs/decisoes/api-administrativa.md`). No protótipo, quem responde é a API simulada. A troca para a API real é a tarefa 23.3. Nenhuma decisão aberta (D1 a D20, F-D1 a F-D7) bloqueou a tarefa. Os pontos abaixo seguem o padrão provisório da spec e ficam como premissas até a confirmação do `product-owner`.

## O que foi feito

| Peça | Onde |
|---|---|
| Tela: Ambiente com Modo_Simulado, aviso de 80% do orçamento, tabela dos agentes, escolha do item (Global ou agente), edição da configuração e dos Subagentes_IA, configuração efetiva com origem, histórico de versões com diff, restauração com confirmação, Perfis_LLM (listar, cadastrar, editar, ativar, desativar, testar) e uso de IA por agente e modelo | `Prototipo/views/config.js`, `Prototipo/views/telas.css` |
| Servidor simulado do Console_Admin, fiel ao contrato 1.13.0: versões, diff, rollback, herança e efetiva, subconjunto das validações com os mesmos campos e motivos, Perfis_LLM com nome e presença do segredo, teste sem rede, Modo_Simulado com o 422 `sem_perfil_real_ativo`, orçamento e RBAC | `Prototipo/api-admin-simulada.js` |
| Configuração de exemplo (espelha `config/*.yaml`) | `Prototipo/dados/config-exemplo.js` |
| Operações novas na fachada e na simulada, `GET /v1/metricas` simulado, contexto ligado ao estado da configuração | `Prototipo/api.js`, `Prototipo/api-simulada.js` |
| Microcopy da tela | `Prototipo/views/_textos.js` (`TEXTOS.config`) |
| Testes | `tests/frontend/config.test.js` (fast-check e exemplos), `tests/frontend/axe/config-navegador.mjs` (navegador), estados novos em `tests/frontend/axe/a11y-matriz.mjs` |

## Premissas

| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| CA-P1 | De onde vem o papel | A simulada recebe `papel` em cada operação e recusa quem não é `administrador` com 403. A tela só chama a API administrativa quando `app.js` informa Administrador (`?papel=seller` simula o seller, ADR-004). Na API real o papel sai da sessão e o parâmetro some | Ler o papel de `obterSessao` | 44.9, 44.11 |
| CA-P2 | Itens editáveis | A Global e os quatro agentes. O Subagente_IA é editado no bloco `subagentes` do documento do agente (ADM-P14). A efetiva do Subagente_IA aparece recolhida abaixo da efetiva do agente | Um item por subagente no seletor | 44.1, 29.12 |
| CA-P3 | Quais campos o formulário edita | Agente ligado (ou "IA ligada em todos os agentes" na Global), modelo de IA, modelos de reserva, temperatura, máximo de tokens, amostra mínima e máximo de frases. No Subagente_IA, modelo de IA e reserva. Os demais campos (limiares, prompt, guardrails, timeouts, retenção, orçamento) aparecem na efetiva e no diff, e o `PUT` os devolve como vieram | Editor livre do documento (JSON ou YAML) | 44.1, 44.2, 44.4 |
| CA-P4 | Campo vazio e valor herdado | Campo vazio sai do nível e herda do nível acima. Valor igual ao herdado, em campo que o nível não tinha, continua ausente. Assim, salvar sem mudança devolve o mesmo conteúdo e o servidor não cria versão (ADM-P15). O número exibido que não foi tocado volta como veio, sem perder casas | Gravar todo campo em todo nível | 29.3, 30.1 |
| CA-P5 | Ordem da Cadeia_Fallback | Caixas de marcar na ordem da lista de perfis. A cadeia gravada segue essa ordem | Controle de reordenar | 44.2, 33.2 |
| CA-P6 | Erro do 422 sem controle próprio | Junto ao controle quando o `name` casa com o campo (`perfis[i].campo` perde o prefixo e `llm.fallback[i]` perde o índice). Os demais (cadeia, interruptores, `ativo`, campo de outro agente) aparecem no topo do formulário com o caminho técnico, que o Console pode mostrar (FE Req 22.2). Nenhum detalhe some | Só a mensagem geral | 44.8, 44.12 |
| CA-P7 | Ativar e desativar | O botão envia o perfil inteiro com `ativo` (o contrato trata ausente como falso, ADM-P8). `parametros` vazio vai como nulo, para não mudar o conteúdo gravado e o servidor guardar o teste falho no `ultimo_teste` | Rota própria de ativação | 34.6, 44.3 |
| CA-P8 | Dados de exemplo do Console | `dados/config-exemplo.js`: perfis de exemplo de provedores reais (um com segredo ausente, um com transferência internacional), cofre simulado só com nomes, `simulado-reserva` na cadeia da Global (o perfil que os Cards usam no cenário "fallback"), versão 2 do Amigão (limiar do frete de 25% para 20%) e uso de IA sintético de 165.000 tokens, acima de 80% do orçamento | Só o `perfis_llm.yaml` atual, com um perfil | 45.3, 34.9 |
| CA-P9 | Teste de conexão na demonstração | Como `testar_sem_rede` (ADM-P7): `simulado` passa e os demais falham com `teste_indisponivel`. Por isso o Modo_Simulado não desliga no protótipo (422, ADM-P2). Os testes injetam `testarConexao` e `segredosPresentes` para cobrir o caminho de sucesso | Simular sucesso dos provedores reais | 34.5, 36.4 |
| CA-P10 | Impressão da versão | A simulada usa FNV-1a de 32 bits (`sim-xxxxxxxx`), síncrono. O servidor usa SHA-256 (ADM-P17). O Painel só exibe o texto | SHA-256 assíncrono no navegador | 30.9 |
| CA-P11 | Taxa de uso da reserva | `Taxa.valor` chega em [0, 1] e a tela multiplica por 100 só para exibir em percentual ("3,0%"). Sem base, "sem base" | Pedir o valor já em pontos percentuais | 34.10 |
| CA-P12 | Efeito nas outras telas | Depois de salvar ou restaurar, a tela relê `GET /v1/contexto` e atualiza o contexto que as telas recebem: o agente desligado mostra "agente desabilitado" na própria tela, e o Início também. Os indicadores do cabeçalho só mudam ao recarregar a página. Na API real, o evento `config.versao_mudou` cobre isso (23.3) | Recarregar o Painel inteiro | 29.9, 29.10 |
| CA-P13 | Peso da simulação | `api-admin-simulada.js` e `dados/config-exemplo.js` são carregados por `import()` na primeira operação administrativa. As telas do seller não baixam esse código (Início: 2.676 ms de LCP, contra 2.672 ms na `main`) | Import estático com pré-carga | FE 19.1, 19.4 |
| CA-P14 | Métricas na tela | Só o uso de IA (`MetricasAgente.llm`). As demais métricas ficam com a sub-aba Métricas do Log/Auditoria (22.3). A simulada de `GET /v1/metricas` conta a confiança dos Cards de exemplo e devolve as taxas sem base | Todas as métricas aqui | 34.10, 22.3 |
| CA-P15 | Momento do anúncio | A notificação de resultado sai depois de a tela redesenhar, para falar do que já está na tela. O foco volta ao controle usado (salvar, testar, modo) ou ao título do histórico, depois da restauração | Anunciar antes de recarregar | FE 12.6, 20 |
| CA-P16 | Texto da confirmação | Título e rótulo de `CONFIRMACOES.rollback_configuracao`. O texto cita a versão escolhida, porque a restauração pode ir para qualquer versão, e não só a anterior | Texto fixo "volta para a versão anterior" | 44.7 |
| CA-P17 | Registro no log | `config_alterada`, as tentativas negadas e os eventos de perfil são do servidor (22.1). A simulada não os grava no log do seller | Gravar na simulação | 44.9, 44.10 |
| CA-P18 | RIPD na simulação | A simulação é o ambiente `demo` e não exige RIPD (ADM-P11). O motivo `ripd_ausente` tem texto na tela | Exigir na simulação | 47.10 |

## Microcopy nova para o `designer-ux-a11y`

Todos os textos estão em `TEXTOS.config` (`Prototipo/views/_textos.js`). Eles passam em `verificar-microcopy.mjs` e também na versão da fe 5.5, que confere `_textos.js`. Os principais:

- Rótulos de ação: "salvar configuração", "ligar modo simulado", "desligar modo simulado", "restaurar versão N", "testar conexão", "ativar modelo", "desativar modelo", "editar modelo", "cadastrar modelo de IA", "salvar modelo" e "cancelar edição".
- Seções: "Configuração: <nome>", "Editar configuração", "Configuração efetiva", "Histórico de versões", "Modelos de IA" e "Uso de IA por agente e modelo".
- Campos: "Agente ligado", "IA ligada em todos os agentes", "Modelo de IA", "Modelos de reserva", "Temperatura", "Máximo de tokens por resposta", "Amostra mínima", "Máximo de frases", "Etapa de IA <subagente>", "Nome do segredo" (dica "Informe só o nome da variável no cofre, nunca a chave.") e "Executa na infraestrutura da Olist".
- Herança: "Vazio usa <valor>, herdado da Global." e a opção "usar o da Global (<perfil>)".
- Situação do perfil: "presente no cofre", "ausente no cofre", "não usa segredo", "transferência internacional", "ativo", "inativo", "indisponível", "aprovado em <data>, <latência>" e "falhou em <data>: <motivo>".
- Aviso do orçamento: "O consumo de IA chegou a 82,5% do orçamento mensal. Revise o uso antes que o limite acabe."
- Modo simulado recusado: "Para desligar o modo simulado, ative antes um modelo de IA real com o teste de conexão aprovado."
- Uma mensagem por motivo do 422 (`TEXTOS.config.motivos`) e por motivo do teste de conexão (`TEXTOS.config.motivos_teste`).
- Termo "Uso da reserva" no lugar de "taxa de fallback" na coluna de uso, seguindo "modelo de reserva" do glossário.

ID-20 (fe 5.5) foi resolvido aqui: o valor do Modo simulado diz "ligado" com o selo ao lado, e a tabela "Agentes" tem a legenda "Situação, modelo de IA e versão de cada agente". `TEXTOS.config.sim` e `nao` passaram a ser usados nos valores booleanos da efetiva e do diff. O aviso "somente leitura" saiu, porque a tela agora edita.

## Pendências

- **P1 (`dev-frontend`, 23.3).** Implementar as operações administrativas na API real (`fetch` em `/v1/admin/...` e `/v1/metricas`), com o papel tirado da sessão. Ligar o evento `config.versao_mudou` para atualizar o cabeçalho (CA-P12).
- **P2 (`designer-ux-a11y`).** Revisar a microcopy nova, a caixa de marcar (24 px, `accent-color` da marca, alvo de 44 px pelo rótulo) e o termo "Uso da reserva".
- **P3 (`product-owner`).** Confirmar se o Req 44.1 pede o editor de todos os campos da Configuracao_Agente (CA-P3) e se a ordem da cadeia precisa de controle próprio (CA-P5).
- **P4 (`qa-testes`, 22.4 e 22.5).** Os testes de exemplo do Console no back-end (22.4) e o aceite do fluxo F6.4 com o usuário (22.5). `config-navegador.mjs` já percorre o fluxo no protótipo. `telas-navegador.mjs` e `aplicacao-navegador.mjs` passaram a tratar Configurações como o Log/Auditoria na regra de nomes de subagentes (FE Req 22.2).
- **P5 (`seguranca-lgpd`).** Revisar que a tela não tem campo de valor de segredo, que só mostra `segredo_ref` e a presença, e que o valor recusado com cara de chave não fica na página.
- **P6 (`designer-ux-a11y`, fe 5.5).** Marcar ID-20 como corrigido em `docs/revisoes/identidade-visual.md` quando a fe 5.5 entrar na `main`.
- **P7 (`dev-frontend`).** A tela Configurações tem LCP de 4.448 ms no 4G lento (a meta de 2,5 s é da Início, Req 19.1). Duas rodadas de chamadas simuladas de 150 ms e o `import()` da simulação explicam a maior parte. A Início continua com a falha que já existia na `main` (2.676 ms, `docs/decisoes/desempenho-front-end.md`).
