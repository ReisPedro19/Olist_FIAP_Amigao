// Matriz da verificação automática de acessibilidade (tarefa FE 5.1; FE Req 20.7, 21.4).
// Lista cada página e cada estado relevante do Prototipo_Navegavel que o axe percorre em
// a11y-navegador.mjs. O guarda tests/frontend/a11y.test.js (npm test, sem navegador) falha quando
// uma tela, um cenário da API simulada, um cenário do Mercado, uma persona ou uma página HTML nova
// fica de fora daqui. Este módulo não importa o Playwright: os passos recebem a página por parâmetro.

/** Regras WCAG 2.0 e 2.1, níveis A e AA (as mesmas dos scripts de navegador existentes). */
export const TAGS = Object.freeze(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]);
/** FE Req 20.7: só violações críticas ou graves reprovam. As demais aparecem como aviso. */
export const IMPACTOS_BLOQUEANTES = Object.freeze(["critical", "serious"]);
/** Larguras de celular e de desktop. Os scripts por tela já cobrem 768, 1024 e 1920 px. */
export const LARGURAS = Object.freeze([360, 1280]);

/** Separa o resultado do axe em violações que reprovam (críticas ou graves) e avisos. */
export function classificar(violacoes) {
  const bloqueantes = [];
  const avisos = [];
  for (const v of violacoes ?? []) (IMPACTOS_BLOQUEANTES.includes(v.impact) ? bloqueantes : avisos).push(v);
  return { bloqueantes, avisos };
}

/** Uma linha por violação: regra, impacto e alvos. */
export const descrever = (v) => `${v.id} (${v.impact}): ${v.help} em ${v.nodes.map((n) => n.target.join(" ")).join("; ")}`;

export const TELAS = Object.freeze(["inicio", "amigao", "reviews", "mercado", "reativacao", "log", "config"]);
export const CENARIOS_GERAIS = Object.freeze(["normal", "vazio", "erro", "fallback"]);
export const CENARIOS_MERCADO = Object.freeze(["sem_data_referencia", "sem_carga", "amostra_insuficiente", "perfil_incompleto", "lista_curta"]);
export const PERSONAS = Object.freeze(["seller_001", "seller_002"]);
export const AMOSTRAS = Object.freeze(["acoes", "card", "componentes", "formulario", "grade", "layout", "lista", "modal", "sinais"]);

// ---- Passos reutilizados ----
/** Espera o fim do carregamento da tela aberta (mesmo critério de telas-navegador.mjs). */
export const pronta = (p) =>
  p.waitForFunction(() => window.painel && document.querySelector("main h1") && !document.querySelector('[data-estado-tela="carregando"]') && document.querySelector("[data-conteudo]")?.children.length > 0);
const trocarPersona = async (p, id) => {
  await p.selectOption("#vendedor", id);
  await p.waitForFunction((i) => window.painel.estado.sellerId === i, id);
  await pronta(p);
};
const abrirLinha = async (p, seletor = ".lista__linha") => {
  await p.locator(seletor).first().click();
  await p.waitForSelector("[data-conteudo] [data-card]");
};
const enviarChat = async (p, tela, texto) => {
  const campo = p.locator(`#chat-${tela}-mensagem`);
  await campo.fill(texto);
  await campo.press("Enter");
};
const AMIGAO1 = '[data-card="card-amigao-0001"]';

/**
 * Estados do Painel (index.html). `rota` é o caminho com consulta e hash; `preparar` leva a tela ao estado.
 * `marca` é um seletor que precisa existir antes do axe (garante que o estado certo foi aberto).
 * `relogioFalso` instala o relógio do Playwright antes de abrir a página (o executor não espera o fim do carregamento).
 * `tela` e `cenario`, `mercado` e `persona` servem ao guarda de cobertura.
 */
function estadosDoPainel() {
  const lista = [];
  const add = (e) => lista.push({ pagina: "index.html", ...e });
  // Cada tela em cada cenário geral da API simulada, com a persona assinante (seller_001).
  for (const cenario of CENARIOS_GERAIS)
    for (const tela of TELAS) {
      const consulta = cenario === "normal" ? "" : `?cenario=${cenario}`;
      // A tela Configurações (Console_Admin, 22.2) não tem lista que fique vazia, mas falha no cenário erro como as demais.
      const marca = cenario === "erro" || (cenario === "vazio" && tela !== "config") ? `[data-conteudo] [data-estado-tela="${cenario}"]` : null;
      add({ id: `${tela} · ${cenario}`, tela, cenario, persona: "seller_001", rota: `/index.html${consulta}#/${tela}`, marca });
    }
  // Carregando: com o relógio falso do Playwright, a tela para no esqueleto (a API simulada espera 150 ms).
  for (const tela of TELAS)
    add({ id: `${tela} · carregando`, tela, cenario: "normal", persona: "seller_001", rota: `/index.html#/${tela}`, relogioFalso: true, preparar: async (p) => {
      for (let i = 0; i < 100 && !(await p.locator('[data-estado-tela="carregando"]').count()); i++) await p.clock.runFor(10);
      if (!(await p.locator('[data-estado-tela="carregando"]').count())) throw new Error("a tela não mostrou o estado carregando");
    } });
  // Persona não assinante e com dados insuficientes (seller_002): "para assinantes" no Olist Plus.
  for (const tela of TELAS)
    add({ id: `${tela} · seller_002`, tela, cenario: "normal", persona: "seller_002", rota: `/index.html#/${tela}`, preparar: (p) => trocarPersona(p, "seller_002"), marca: ["mercado", "reativacao"].includes(tela) ? '[data-estado-tela="nao-assinante"]' : null });
  // Papel sem Administrador: Configurações some da navegação, e #/config volta ao Início.
  add({ id: "inicio · papel seller", tela: "inicio", cenario: "normal", persona: "seller_001", rota: "/index.html?papel=seller#/inicio" });
  add({ id: "config · papel seller volta ao início", tela: "inicio", cenario: "normal", persona: "seller_001", rota: "/index.html?papel=seller#/config", marca: '[data-view="inicio"]' });
  // Cenários da tela do Mercado (motivos de lista vazia, perfil incompleto e lista curta).
  for (const m of CENARIOS_MERCADO) add({ id: `mercado · ${m}`, tela: "mercado", cenario: "normal", mercado: m, persona: "seller_001", rota: `/index.html?mercado=${m}#/mercado` });

  // ---- Estados criados por interação ----
  add({ id: "navegação · menu aberto (360 px)", tela: "inicio", rota: "/index.html#/inicio", larguras: [360], preparar: (p) => p.click(".cabecalho__menu").then(() => p.waitForSelector("#barra-lateral", { state: "visible" })) });
  add({ id: "amigao · modal de confirmação", tela: "amigao", rota: "/index.html#/amigao", preparar: async (p) => {
    await p.click(`${AMIGAO1} [data-acao="aplicar_preco_sugerido"]`);
    await p.waitForSelector("[data-modal-fundo]");
  } });
  add({ id: "amigao · Card decidido", tela: "amigao", rota: "/index.html#/amigao", preparar: async (p) => {
    await p.click(`${AMIGAO1} [data-acao="aplicar_preco_sugerido"]`);
    await p.click("[data-modal-fundo] [id$=confirmar]");
    await p.waitForSelector(`${AMIGAO1} [data-estado="decidido"]`);
  } });
  add({ id: "amigao · notificação com desfazer", tela: "amigao", rota: "/index.html#/amigao", preparar: async (p) => {
    await p.click(`${AMIGAO1} [data-acao="ignorar_recomendacao"]`);
    if (await p.locator("[data-modal-fundo] [id$=confirmar]").count()) await p.click("[data-modal-fundo] [id$=confirmar]");
    await p.waitForSelector(".notificacoes .notificacao");
  } });
  add({ id: "amigao · trilha e decisões abertas", tela: "amigao", rota: "/index.html#/amigao", preparar: async (p) => {
    await p.click(`${AMIGAO1} [data-trilha-botao]`);
    await p.click(`${AMIGAO1} [data-decisoes-botao]`);
  } });
  add({ id: "amigao · formulário com erros", tela: "amigao", rota: "/index.html#/amigao", preparar: async (p) => {
    await p.fill("#amigao-preco", "92.50");
    await p.click("#analisar-produto");
    await p.waitForSelector("#amigao-categoria-erro, #amigao-preco-erro");
  } });
  add({ id: "amigao · análise nova", tela: "amigao", rota: "/index.html#/amigao", preparar: async (p) => {
    for (const [c, v] of [["categoria", "Cama, mesa e banho"], ["preco", "60,00"], ["peso_g", "1200"], ["altura_cm", "10"], ["largura_cm", "30"], ["comprimento_cm", "40"], ["uf_vendedor", "SP"]]) await p.fill(`#amigao-${c}`, v);
    await p.press("#amigao-uf_vendedor", "Enter");
    await p.click("#analisar-produto");
    await p.waitForSelector('[data-destaque="sinal-pesa"]');
  } });
  add({ id: "reviews · caso aberto", tela: "reviews", rota: "/index.html#/reviews", preparar: (p) => abrirLinha(p, '.lista__linha[data-item="card-review-0001"]') });
  add({ id: "reviews · checks do 422", tela: "reviews", rota: "/index.html#/reviews", preparar: async (p) => {
    await abrirLinha(p, '.lista__linha[data-item="card-review-0001"]');
    await p.fill("#texto-card-review-0001", "Escreva para joao@exemplo.com");
    await p.click('[data-card="card-review-0001"] [data-acao="editar"]');
    await p.waitForSelector("#checks-card-review-0001");
  } });
  add({ id: "reviews · modal de opt-out", tela: "reviews", rota: "/index.html#/reviews", preparar: async (p) => {
    await abrirLinha(p, '.lista__linha[data-item="card-review-0001"]');
    await p.click('[data-card] button[data-acao="registrar_pedido_opt_out"]');
    await p.waitForSelector('[role="dialog"]');
  } });
  add({ id: "reviews · filtro sem resultado", tela: "reviews", rota: "/index.html#/reviews", preparar: async (p) => {
    await p.click("#filtro-tipo-avaliacao");
    await p.waitForSelector('[data-estado-tela="sem-resultado"]');
  } });
  add({ id: "mercado · números, trilha e decisões abertos", tela: "mercado", rota: "/index.html#/mercado", preparar: async (p) => {
    await p.click('[data-card="card-mercado-0001"] .tela__detalhes > summary');
    await p.click('[data-card="card-mercado-0001"] [data-trilha-botao]');
    await p.click('[data-card="card-mercado-0001"] [data-decisoes-botao]');
  } });
  add({ id: "mercado · cadastro guiado no Amigão", tela: "amigao", rota: "/index.html#/mercado", preparar: async (p) => {
    await p.click('[data-card="card-mercado-0001"] button[data-acao="seguir"]');
    await p.waitForSelector('[data-view="amigao"] .origem-cadastro');
    await pronta(p);
  } });
  add({ id: "reativacao · excluídos", tela: "reativacao", rota: "/index.html#/reativacao", preparar: async (p) => {
    await p.click("#lista-excluido");
    await pronta(p);
  } });
  add({ id: "reativacao · mensagem aberta", tela: "reativacao", rota: "/index.html#/reativacao", preparar: async (p) => {
    await p.locator(".lista__linha").first().click();
    await p.waitForSelector('[data-estado-tela="sem-mensagem"], [data-view="reativacao"] [data-card]');
  } });
  add({ id: "log · filtrado por agente", tela: "log", rota: "/index.html#/log", preparar: async (p) => {
    await p.click("#log-amigao");
    await pronta(p);
  } });
  // Log/Auditoria (tarefa 22.3): cada aba do Administrador, a confirmação da Análise humana, a página seguinte,
  // filtros sem resultado, o erro de uma aba e o seller, que só vê Eventos.
  const abaDoLog = (aba) => async (p) => {
    await p.click(`#log-abas-aba-${aba}`);
    await pronta(p);
  };
  for (const aba of ["metricas", "indicadores", "pdca", "analise"]) add({ id: `log · aba ${aba}`, tela: "log", rota: "/index.html#/log", preparar: abaDoLog(aba), marca: `#log-abas-painel-${aba}:not([hidden]) h2` });
  add({ id: "log · métricas com a tabela do gráfico aberta", tela: "log", rota: "/index.html#/log", preparar: async (p) => {
    await abaDoLog("metricas")(p);
    await p.click("#grafico-confianca summary");
  } });
  add({ id: "log · análise humana com confirmação", tela: "log", rota: "/index.html#/log", preparar: async (p) => {
    await abaDoLog("analise")(p);
    await p.click('#log-abas-painel-analise [data-item="ah-001"] [data-decisao="sem_acao"]');
    await p.waitForSelector("[data-modal-fundo]");
  } });
  add({ id: "log · análise humana decidida", tela: "log", rota: "/index.html#/log", preparar: async (p) => {
    await abaDoLog("analise")(p);
    await p.click('#log-abas-painel-analise [data-item="ah-001"] [data-decisao="piloto_mercado"]');
    await p.click("[data-modal-fundo] [id$=confirmar]");
    await p.waitForSelector('#log-abas-painel-analise [data-item="ah-001"][data-status="decidido"]');
  } });
  add({ id: "log · eventos com ver mais", tela: "log", rota: "/index.html#/log", preparar: async (p) => {
    await p.click("#log-ver-mais");
    await p.waitForFunction(() => document.querySelectorAll("#tabela-log tbody tr").length > 10);
  } });
  add({ id: "log · filtros sem resultado", tela: "log", rota: "/index.html#/log", preparar: async (p) => {
    await p.fill("#log-tipo", "evento_que_nao_existe");
    await p.click("#log-aplicar");
    await p.waitForSelector('[data-estado-tela="sem-resultado"]');
  } });
  add({ id: "log · aba com erro", tela: "log", cenario: "erro", rota: "/index.html?cenario=erro#/log", preparar: async (p) => {
    await abaDoLog("pdca")(p);
    await p.waitForSelector("#tentar-de-novo-pdca");
  } });
  add({ id: "log · papel seller só com eventos", tela: "log", cenario: "normal", persona: "seller_001", rota: "/index.html?papel=seller#/log", marca: '[data-view="log"] #tabela-log' });
  // Console_Admin (tarefa 22.2): erros do 422 junto ao campo, modal de rollback, cadastro de perfil com erros,
  // Modo_Simulado recusado, efetiva de Subagente_IA aberta e um agente com duas etapas de IA no formulário.
  add({ id: "config · formulário com erros do 422", tela: "config", rota: "/index.html#/config", preparar: async (p) => {
    await p.fill("#cfg-llm-temperatura", "5");
    await p.fill("#cfg-limites-amostra_minima", "0");
    await p.click("#config-salvar");
    await p.waitForSelector("#cfg-llm-temperatura-erro");
  } });
  add({ id: "config · erro sem campo próprio no topo do formulário", tela: "config", rota: "/index.html#/config", preparar: async (p) => {
    await p.selectOption("#cfg-llm-perfil", "simulado-reserva");
    await p.check("#cfg-llm-fallback-simulado-reserva");
    await p.click("#config-salvar");
    await p.waitForSelector("#form-config [data-erros-gerais]");
  } });
  add({ id: "config · modal de rollback", tela: "config", rota: "/index.html#/config", preparar: async (p) => {
    await p.click("#reverter-1");
    await p.waitForSelector("[data-modal-fundo]");
  } });
  add({ id: "config · cadastro de perfil com erros", tela: "config", rota: "/index.html#/config", preparar: async (p) => {
    await p.click("#perfil-novo");
    await p.fill("#perfil-id", "anthropic-claude");
    await p.selectOption("#perfil-provedor", "anthropic");
    await p.click("#perfil-salvar");
    await p.waitForSelector("#perfil-segredo_ref-erro");
  } });
  add({ id: "config · modo simulado recusado", tela: "config", rota: "/index.html#/config", preparar: async (p) => {
    await p.click("#config-modo");
    await p.waitForSelector("#config-modo-erro");
  } });
  add({ id: "config · efetiva do subagente aberta", tela: "config", rota: "/index.html#/config", preparar: (p) => p.click('[data-efetiva="explicador_amigao"] summary') });
  add({ id: "config · Reviews + Alertas com etapas de IA", tela: "config", rota: "/index.html#/config", preparar: async (p) => {
    await p.selectOption("#config-item", "reviews_alertas");
    await p.waitForSelector('[data-subagente="redator_review"]');
    await pronta(p);
  } });
  for (const tela of ["amigao", "reviews", "mercado", "reativacao"]) {
    add({ id: `${tela} · chat com erro no campo`, tela, rota: `/index.html#/${tela}`, preparar: async (p) => {
      await enviarChat(p, tela, "a".repeat(1001));
      await p.waitForSelector(`#chat-${tela}-mensagem-erro`);
    } });
    add({ id: `${tela} · chat respondido`, tela, rota: `/index.html#/${tela}`, preparar: async (p) => {
      await enviarChat(p, tela, "Mostre o resultado");
      await p.waitForSelector(`#chat-${tela} [data-status="pronta"]`);
    } });
  }
  add({ id: "amigao · chat com modelo de reserva", tela: "amigao", cenario: "fallback", rota: "/index.html?cenario=fallback#/amigao", preparar: async (p) => {
    await enviarChat(p, "amigao", "Mostre o resultado");
    await p.waitForSelector('#chat-amigao [data-status="pronta"], #chat-amigao [data-status="substituida"]');
  } });
  return lista;
}

/** Catálogo de componentes (FE Req 21.4) e amostras: a página inteira e os estados abertos por interação. */
function estadosDoCatalogo() {
  const lista = [
    { id: "catálogo", pagina: "catalogo.html", rota: "/catalogo.html" },
    { id: "catálogo · modal aberto", pagina: "catalogo.html", rota: "/catalogo.html", preparar: async (p) => {
      await p.click("#abrir-modal");
      await p.waitForSelector("[role=dialog]");
    } },
    { id: "catálogo · notificação ao vivo", pagina: "catalogo.html", rota: "/catalogo.html", preparar: async (p) => {
      await p.click("#avisar-desfazer");
      await p.waitForSelector(".notificacoes .notificacao");
    } },
    { id: "catálogo · chat respondido", pagina: "catalogo.html", rota: "/catalogo.html", preparar: async (p) => {
      await p.locator('[data-chat-exemplo="chat-vazio"] [data-sugestao]').first().click();
      await p.waitForSelector('[data-chat-exemplo="chat-vazio"] [data-status="pronta"]');
    } },
  ];
  for (const a of AMOSTRAS) lista.push({ id: `amostra ${a}`, pagina: `amostras/${a}.html`, rota: `/amostras/${a}.html` });
  return lista;
}

export const ESTADOS = Object.freeze([...estadosDoPainel(), ...estadosDoCatalogo()]);
