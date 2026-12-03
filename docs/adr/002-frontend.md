# ADR-002: Framework de front-end (D3) e biblioteca de ícones

- **Status:** Aceito (gate 1.5, usuário, 2026-11-17)
- **Data:** 2026-11-16
- **Decisões em aberto tratadas:** D3, framework de front-end (spec principal, design, "Decisões em aberto"); biblioteca de ícones (spec de front-end, tasks.md, "Decisões em aberto")
- **Tarefa:** principal 1.2 (issue #3)
- **Autor:** arquiteto-python
- **Revisão pedida:** dev-frontend, designer-ux-a11y
- **Relacionado:** ADR-001, stack do back-end (PR #183, Aceito, recomenda Python com FastAPI)

## Contexto

O Painel e o Prototipo_Navegavel são a mesma base de código. O design principal diz que o protótipo reutiliza `Prototipo/index.html` e `Prototipo/styles.css` (45.1) e que as telas passam a usar o back-end real sem alteração (45.9). O design de front-end já desenha a arquitetura do cliente: roteador de telas, `views/`, `components/`, `state.js` por `seller_id`, `api.js` com duas implementações de mesmo contrato (simulada e real, REST e SSE), `theme/tokens.css` e `a11y.js`. Os backlogs das duas specs já usam esses caminhos (`Prototipo/components/*.js`, `Prototipo/views/*.js`, `Prototipo/api-simulada.js`, `Prototipo/api-real.js`) e testes em `tests/frontend/*.test.js` com fast-check e axe.

Estado atual do protótipo, conferido no repositório:

- `index.html` tem `lang="pt-BR"`, link "Pular para o conteúdo", `aside` com `aria-label`, `nav` com botões `data-view`, cabeçalho com seletor de vendedor, Data_Referencia e selos de LLM e Modo_Simulado, e `main` focável. É HTML semântico escrito à mão, sem framework.
- `styles.css` tem tokens em variáveis CSS (`--bg`, `--brand` etc.) que a tarefa fe 1.2 substitui pelo Tema_Olist.
- `index.html` carrega `app.js` com `<script src>`, mas `app.js` nunca foi versionado. Não existe lógica JS a migrar, então o custo de troca entre as opções é parecido no código. A diferença está no que cada opção exige de build, de runtime e de controle sobre o HTML.

Requisitos que pesam na escolha:

| Requisito | O que exige do framework |
|---|---|
| Principal 37.1 | Aplicação web, toda em pt-BR |
| Principal 37.5 a 37.9 | Teclado, foco visível, contraste, rótulos, 360 a 1920 px, menu abaixo de 768 px |
| Principal 45.1 | Reaproveitar `index.html` e `styles.css` com a navegação do Req 37 |
| Principal 45.2 | Protótipo sem rede e sem credenciais |
| Principal 45.9 | Trocar o `api.js` simulado pelo real sem mudar as telas |
| FE 19.1 a 19.3 | LCP até 2,5 s em celular intermediário com 4G, CLS até 0,1, INP até 200 ms |
| FE 19.4 | Código de cada tela carregado sob demanda |
| FE 19.5 e 19.6 | Fontes WOFF2 com no máximo dois pesos; ícones vetoriais com dimensões declaradas |
| FE 15.3 a 15.5 | Uma única biblioteca de ícones de traço, 20 e 24 px, ícone fixo por agente, decorativo oculto e controle só com ícone rotulado |
| FE 20.1 a 20.4, 20.7 | Regiões semânticas, um `h1` por tela, título da aba, foco no título ao trocar de tela, axe sem violações críticas ou graves |
| FE 21.3 | Painel e protótipo usam o mesmo `tokens.css` |
| Design principal, testes | fast-check nas funções puras do Painel e axe nas telas |

Restrições: projeto acadêmico, time pequeno de agentes, ambiente Windows, back-end em Python (ADR-001, aceito). Pelo YAGNI do acordo de trabalho, nada de dependência que nenhum requisito peça.

## Opções consideradas

### Framework

- **A. JS puro modular.** ES modules nativos do navegador (`<script type="module">`), sem etapa de build. Roteador por `import()` dinâmico, componentes como funções que recebem dados e devolvem elementos DOM, `state.js` com assinatura simples (publicar e assinar).
- **B. React** (19.x) com Vite e JSX. Exige build e um runtime de React e ReactDOM no navegador.
- **C. Vue** (3.5.x) com Vite e componentes `.vue`. Exige build. Sem build, só com o compilador de templates no navegador, o que aumenta o JS inicial.
- **D. Streamlit.** Interface escrita em Python e renderizada pelo servidor Streamlit, com o navegador ligado por WebSocket.

| Critério | A. JS puro modular | B. React | C. Vue | D. Streamlit |
|---|---|---|---|---|
| Acessibilidade WCAG 2.1 AA (37.5 a 37.9, FE 20) | Controle total do HTML, ARIA e foco. Toda a disciplina fica com o time: foco no título, `aria-current`, regiões vivas, armadilha de foco no modal | Controle total via JSX. Ecossistema de componentes acessíveis, que não seriam usados porque o catálogo é próprio (FE 21.4) | Controle total via templates. Mesma observação do React | Componentes prontos com DOM e ARIA próprios. Sem controle de `aria-current`, foco ao trocar de tela, barra lateral recolhida de 768 a 1023 px (FE 5.7) ou `h1` único por tela. Violações do axe não têm onde ser corrigidas |
| Desempenho (FE 19.1 a 19.4) | Nenhum runtime de framework no JS inicial. `import()` por tela é nativo. Risco: cascata de requisições de módulos pequenos sem bundler, mitigada com `modulepreload` e cache | Runtime do React em toda carga. `React.lazy` e o Vite resolvem 19.4. Atinge as metas, com mais JS inicial que A | Runtime menor que o do React. O Vite resolve 19.4. Atinge as metas | Cada interação reexecuta o script Python no servidor e redesenha a página. Pior caso para INP (19.3) e sem carregamento por tela (19.4). LCP depende do boot do app Streamlit |
| Build e dependências de runtime | Nenhum build. Nenhuma dependência de runtime. Node só para testes, em desenvolvimento | Vite, plugin do React, `package.json` com dependências de runtime. Build obrigatório antes de abrir o protótipo | Vite, plugin do Vue. Build obrigatório | Dependência Python `streamlit` e um segundo servidor. Nada de Node, mas não há fast-check nem axe sem Node |
| Aderência ao protótipo e ao backlog (45.1) | Reaproveita `index.html` e `styles.css` como estão. Os caminhos do backlog (`components/*.js`, `views/*.js`, `api.js`) valem sem mudança | Reescreve `index.html` como raiz do React e os componentes como JSX. Os caminhos do backlog mudam para `.jsx` | Reescreve como `.vue`. Os caminhos do backlog mudam | Descarta `index.html` e `styles.css`. O Tema_Olist só entraria por CSS injetado. Contraria 45.1 e FE 21.1 a 21.3 |
| Troca do `api.js` (45.9) | Um módulo `api.js` reexporta a implementação simulada ou a real. As telas importam só `api.js` | Mesmo padrão, com hook ou contexto | Mesmo padrão, com composable | Não se aplica: não há cliente no navegador. A troca seria no código Python das telas, contrariando 45.9 |
| SSE e `state.js` (design de front-end) | `EventSource` nativo e `state.js` próprio, com a regra de `versao_card` | `EventSource` mais estado em contexto ou biblioteca | `EventSource` mais `reactive` | Sem SSE para o navegador. Atualizações só por polling ou rerun |
| Testabilidade com fast-check e axe | Funções puras (`lib/formatacao.js`, contadores, `acoes`) testadas direto com fast-check. Telas servidas como arquivos estáticos para o axe no navegador | fast-check com o test runner do Vite. axe com Testing Library ou navegador | Igual ao React | fast-check não se aplica, porque a lógica está em Python. axe só sobre o DOM gerado pelo Streamlit |
| Curva de aprendizado e manutenção | Sem API de framework para aprender. Risco de inconsistência entre componentes, que pede convenções escritas | Conhecido, mas exige JSX, hooks e build | Conhecido, exige SFC e build | Menor curva para quem só sabe Python, mas briga com o design visual inteiro |
| Segurança (XSS) | `innerHTML` com dados abre XSS. Exige regra de montar DOM com `textContent` e `createElement` | Escapa por padrão | Escapa por padrão | Escapa por padrão |

### Biblioteca de ícones

Requisitos: traço (FE 15.3), 20 e 24 px, licença livre, ícones para os quatro agentes e para navegação, menu, link externo, IA e feedback. Versões e licenças conferidas no registro do npm em 2026-11-16.

| Critério | Lucide (`lucide-static` 1.73.0) | Tabler Icons (`@tabler/icons` 3.52.0) | Phosphor (`@phosphor-icons/core` 2.1.1) | Heroicons | Material Symbols |
|---|---|---|---|---|---|
| Licença | ISC | MIT | MIT | MIT | Apache-2.0 |
| Estilo de traço (15.3) | Só traço, grade 24, traço 2 | Traço e preenchido | Seis pesos, inclusive traço | Traço e preenchido, conjunto pequeno | Fonte variável. Traço só por eixo da fonte |
| Cobertura dos ícones necessários | Todos os conferidos existem (ver Decisão) | Cobre | Cobre | Sem alguns ícones de domínio | Cobre |
| Inclusão sem CDN e sem build | SVG avulsos no pacote, prontos para copiar | SVG avulsos | SVG avulsos | SVG avulsos | Arquivo de fonte. Uma fonte a mais no carregamento (19.5) e risco de leitor de tela ler a ligadura |
| Risco de misturar estilos | Baixo: um estilo só | Médio: dois estilos no mesmo pacote | Médio: seis pesos | Baixo | Baixo |

## Decisão recomendada

### Framework: JS puro modular, sem build, para o protótipo e para o Painel final

O protótipo vira o Painel. Não há reescrita entre as fases, e é isso que torna 45.9 verificável: as telas do protótipo são as telas do Painel.

Regras de arquitetura:

1. **Módulos ES nativos.** `index.html` passa a carregar `<script type="module" src="app.js">`. Sem bundler, sem transpilação e sem dependência de runtime no navegador.
2. **Carga por tela (FE 19.4).** O roteador carrega cada tela com `import('./views/<tela>.js')` na primeira visita. O carregamento inicial inclui só `app.js`, `api.js`, `state.js`, `a11y.js`, os componentes da tela Início e o CSS. Os módulos da tela inicial recebem `<link rel="modulepreload">` para evitar cascata.
3. **Troca do `api.js` (45.9).** As telas e os componentes importam só de `api.js`. `api.js` escolhe a implementação uma vez, na carga, e reexporta as mesmas funções:

   ```js
   // Prototipo/api.js (esboço; dono: dev-frontend, tarefas 6.3 e 23.3)
   const modo = document.documentElement.dataset.api ?? "simulada"; // "simulada" | "real"
   const impl = await import(modo === "real" ? "./api-real.js" : "./api-simulada.js");
   export const { listarPersonas, obterInicio, criarAnaliseAmigao, enviarAcao, assinarEventos } = impl;
   ```

   Um teste de contrato compara as funções exportadas pelas duas implementações e valida as respostas da simulada contra o OpenAPI e o Esquema_Card 1.1.

4. **Montagem de DOM segura.** Dados da API nunca entram por `innerHTML`. Os componentes usam `createElement` e `textContent`, por meio de um auxiliar pequeno em `lib/`. `innerHTML` só com constantes do próprio código. Isso fecha o risco de XSS apontado na tabela.
5. **Estado.** `state.js` guarda Cards por `card_id` e `versao_card` e avisa os assinantes, como o design de front-end define. Não entra biblioteca de estado.
6. **Servir os arquivos.** Módulos ES não abrem por `file://`. O protótipo roda com `python -m http.server` dentro de `Prototipo/`, sem dependência nova, porque Python já está na stack do ADR-001. No Painel final, a API_Painel serve `Prototipo/` na mesma origem, com os arquivos estáticos do FastAPI, o que evita CORS. Os detalhes ficam para o ADR-003 e para o `dev-backend`.
7. **Ferramentas de teste.** Node.js entra só como ferramenta de desenvolvimento, nunca em produção: um `package.json` com `devDependencies` e sem `dependencies`. Os testes de propriedade usam fast-check (4.x). O axe roda em navegador real (axe-core 4.x pelo `@axe-core/playwright`), porque a regra de contraste do axe não funciona em DOM simulado como o jsdom. A escolha do test runner é do `qa-testes` e do `devops` nas tarefas deles.

Por que não as outras:

- **React e Vue** atendem a todos os requisitos, mas acrescentam build, runtime e reescrita do protótipo sem que nenhum requisito peça isso. O ganho principal deles, a reatividade e o ecossistema de componentes, pesa pouco aqui: são sete telas, o catálogo de componentes é próprio (FE 21.4) e o estado é um mapa de Cards por versão.
- **Streamlit** fica de fora: contraria 45.1, 45.9 e FE 21.1 a 21.3, não dá controle de acessibilidade para cumprir FE 5 e FE 20 e não comporta fast-check nem `api.js`.

### Ícones: Lucide, com SVGs copiados para o repositório e sprite local

- **Biblioteca:** Lucide, pacote `lucide-static` 1.73.0, licença ISC. Um único estilo de traço, o que já cumpre FE 15.3 sem regra extra.
- **Inclusão sem CDN em runtime:** copiar para `Prototipo/icons/` só os SVGs usados e o arquivo `LICENSE` do pacote, e montar um `Prototipo/icons/sprite.svg` com um `<symbol>` por ícone. O uso fica assim:

  ```html
  <svg class="icone" width="20" height="20" aria-hidden="true" focusable="false"><use href="icons/sprite.svg#tag"></use></svg>
  ```

  Os atributos `width` e `height` atendem a FE 19.6 e protegem o CLS (19.2). Com `stroke="currentColor"`, a cor de acento do agente vem do CSS (FE 22.5). O sprite é um arquivo só, com cache, e funciona no HTML estático da barra lateral e nos componentes JS. Nada é baixado de CDN, o que mantém o protótipo sem rede (45.2).
- **Acessibilidade (FE 15.5):** ícone decorativo leva `aria-hidden="true"`. Quando o ícone é o único conteúdo do controle, o rótulo fica no controle (`aria-label` no botão), e não no SVG.
- **Candidatos conferidos no pacote 1.73.0.** O mapa final é da tarefa fe 1.6 (`designer-ux-a11y`):

  | Uso | Ícone Lucide |
  |---|---|
  | Amigão (etiqueta de preço) | `tag` |
  | Reviews + Alertas (balão com alerta) | `message-square-warning` |
  | Olist Plus · Mercado (gráfico de barras) | `chart-column` |
  | Olist Plus · Reativação (seta circular) | `refresh-cw` |
  | Início, Log/Auditoria, Configurações | `house`, `scroll-text`, `settings` |
  | Selo_IA | `sparkles` |
  | Menu abaixo de 768 px (37.9) | `menu` |
  | Link externo (FE 7.9) | `external-link` |
  | Útil e não útil (FE 8.8) | `thumbs-up`, `thumbs-down` |

- **Atualização:** a versão copiada fica registrada em `Prototipo/icons/README.md`. Atualizar é copiar de novo os mesmos nomes.

```mermaid
flowchart LR
  subgraph Navegador
    H[index.html] --> APP[app.js]
    APP --> R[roteador]
    R -- "import() por tela" --> V[views/*.js]
    V --> C[components/*.js]
    V --> S[state.js]
    C --> API[api.js]
    API -- "data-api=simulada" --> SIM[api-simulada.js]
    API -- "data-api=real" --> REAL[api-real.js<br/>fetch + stream, ver emenda de 2026-12-02]
    C -.-> ICO[icons/sprite.svg]
    C -.-> TOK[theme/tokens.css]
  end
  SIM --> DADOS[dados de exemplo locais]
  REAL --> BE["API_Painel /v1 (FastAPI, ADR-001)"]
```

## Consequências

Positivas:

- O protótipo validado com o usuário é o próprio Painel, e 45.9 vira um teste: as telas não mudam entre `data-api="simulada"` e `data-api="real"`.
- Nenhum runtime de framework no JS inicial, o que dá folga para LCP e INP (FE 19.1, 19.3). Carga por tela é nativa (19.4).
- Os caminhos já escritos nos dois backlogs continuam válidos. Nenhuma tarefa precisa mudar de arquivo.
- Uma linguagem a menos no build. Python roda o back-end, e Node só roda testes.

Negativas e riscos:

| Risco | Mitigação |
|---|---|
| Sem reatividade, cada componente precisa redesenhar a si mesmo, e o código pode divergir entre componentes | Convenção única de componente (função que recebe dados e devolve elemento) definida pelo `dev-frontend` na fe 2.1 e revisada pelo arquiteto |
| XSS por `innerHTML` com dados | Regra 4 da Decisão e revisão do `seguranca-lgpd` nas tarefas que exibem texto de review ou de LLM |
| Cascata de requisições de módulos e JS sem minificação | `modulepreload` na tela inicial, compressão no servidor e medição na fe 5.3. Se LCP ou INP falharem, reabrir este ADR |
| Node exigido para quem roda os testes de front-end | Documentado pelo `devops` no script de execução local. A suíte de back-end continua só com Python |
| Ícones copiados ficam desatualizados | Só os ícones usados são copiados, com a versão anotada. Não há dependência de runtime para quebrar |

Critério para reabrir este ADR: a medição da fe 5.3 não atingir FE 19.1 a 19.3, ou o estado de tela crescer além do mapa de Cards (por exemplo, edição colaborativa ou formulários com muitas dependências entre campos).

Trabalho que este ADR gera para os donos, sem alteração neste PR:

- `dev-frontend`: `type="module"`, roteador com `import()` e convenção de componente (fe 2.1); `api.js` e `api-simulada.js` (principal 6.3).
- `designer-ux-a11y`: mapa final de ícones e `Prototipo/icons/` (fe 1.6).
- `devops`: `package.json` só com `devDependencies` e script para servir o protótipo.
- `qa-testes`: runner do fast-check e axe com Playwright (fe 2.13, 2.14, 5.1).
- `dev-backend`: servir `Prototipo/` na mesma origem da API_Painel (a confirmar no ADR-003).

## Requisitos atendidos

- **Principal:** 37.1 (aplicação web em pt-BR, `lang="pt-BR"` já presente), 45.1 (reuso de `index.html` e `styles.css`). Habilita 37.5 a 37.9, 45.2 e 45.9.
- **Front-end, usados como critério:** 19.1 a 19.6, 15.3 a 15.5, 20.1 a 20.4 e 20.7, 21.1 a 21.3, 22.3 e 22.5.
- **Propriedades:** nenhuma.

## Perguntas para o aceite

1. Você aceita JS puro com ES modules e sem build tanto para o protótipo quanto para o Painel final, de modo que o protótipo validado seja o próprio Painel?
2. Você aceita a Lucide (ISC) como única biblioteca de ícones, com os SVGs usados copiados para `Prototipo/icons/` e servidos por sprite local, sem CDN?
3. Você aceita Node.js como ferramenta só de desenvolvimento (fast-check, axe e Playwright), sem Node em produção? Se sim, qual versão fixar? A proposta é a LTS atual, a confirmar pelo `devops`.
4. O Painel final continua em `Prototipo/`, como os backlogs supõem (tarefa 23.3), ou deve mudar de pasta? Essa resposta entra no ADR-003.
5. Você concorda com o critério de reabertura: rever o framework só se a medição de desempenho da fe 5.3 falhar ou se o estado de tela crescer além do mapa de Cards?

## Respostas do aceite (gate 1.5, 2026-11-17)

Decisão do usuário no gate 1.5 (issue #6): "Siga as recomendações". Todas as perguntas acima seguem a recomendação do ADR-002. Registro por pergunta:

1. JS puro com ES modules e sem build para o protótipo e para o Painel final. O protótipo validado é o próprio Painel (recomendação adotada).
2. Lucide (ISC) como única biblioteca de ícones, com SVGs em `Prototipo/icons/` e sprite local, sem CDN (recomendação adotada).
3. Node.js só como ferramenta de desenvolvimento (fast-check, axe, Playwright), sem Node em produção. Versão: LTS atual, a fixar e confirmar pelo `devops` (recomendação adotada).
4. O Painel final continua em `Prototipo/` (recomendação adotada).
5. Critério de reabertura aceito: rever o framework só se a medição de desempenho (FE Req 5.3) falhar ou se o estado de tela crescer além do mapa de Cards (recomendação adotada).

## Emenda de 2026-12-02: cliente SSE com `fetch` e stream

Este ADR cita `EventSource` nativo para o SSE (tabela "SSE e `state.js`" e diagrama de `api-real.js`). O ADR-004 já definiu que o `EventSource` do navegador não envia cabeçalhos próprios, e a API exige o cabeçalho de identidade em `demo` e `sandbox`. Por isso o cliente SSE do Painel usa `fetch` com leitura de stream (`ReadableStream`) em `/v1/stream/eventos` e no streaming do chat, com a mesma interpretação dos eventos (`card.atualizado`, `caso.novo`, `chat.delta`, `chat.fim`). A decisão de framework (JS puro modular, sem build) e a de ícones (Lucide em sprite local) não mudam. A tarefa 23.3 da spec principal segue esta emenda. Registrada na revisão do feedback da Fase 2 (item B5).
