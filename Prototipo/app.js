/**
 * Aplicação do Prototipo_Navegavel (tarefa 6.2; Req 37.1 a 37.4, 37.9, 37.10, 45.1, 45.4).
 *
 * - Roteador por hash (`#/inicio`, `#/amigao` ...). Cada tela é um módulo em `views/`, carregado
 *   com `import()` dinâmico (FE Req 19.4). A seção da tela leva `data-view="<id>"`.
 * - Barra lateral, cabeçalho, avisos e rodapé vêm de components/layout.js.
 * - Foco no `h1` e título da aba por a11y.js, via `selecionarTela`.
 * - Trocar a Persona_Seller chama `estado.trocarPersona`; o ouvinte recarrega a tela atual (Req 37.4).
 * - Configurações só aparece, e só abre, para o Administrador (Req 37.10; ADR-004: papel simulado).
 * Nenhuma regra de negócio é calculada aqui.
 */
import { estado as estadoDoPainel } from "./state.js";
import { estruturaDaPagina, ID_DAS_TELAS, indicadoresDeContexto, ligarLayout, selecionarTela } from "./components/layout.js";
import { montar } from "./lib/elemento.js";
import { carregarContexto, criarApi, modoDaPagina } from "./api.js";
export const TELA_INICIAL = "inicio";
/** Carregadores explícitos (um `import()` por tela, para o navegador e para ferramentas estáticas). */
export const CARREGADORES = Object.freeze({
  inicio: () => import("./views/inicio.js"),
  amigao: () => import("./views/amigao.js"),
  reviews: () => import("./views/reviews.js"),
  mercado: () => import("./views/mercado.js"),
  reativacao: () => import("./views/reativacao.js"),
  log: () => import("./views/log.js"),
  config: () => import("./views/config.js"),
});
/** Tela de um hash. `#/amigao` vira "amigao"; hash vazio vira a tela inicial; o resto é `null`. */
export function telaDoHash(hash, { admin = true } = {}) {
  const h = typeof hash === "string" ? hash : "";
  if (h === "" || h === "#" || h === "#/") return TELA_INICIAL;
  const m = /^#\/([a-z]+)\/?$/.exec(h);
  if (!m || !ID_DAS_TELAS.includes(m[1])) return null;
  if (m[1] === "config" && !admin) return null;
  return m[1];
}
export const hashDaTela = (id) => `#/${id}`;
/** Hash que não é de rota (ex.: `#principal`, do link "pular") não troca de tela. */
export const ehHashDeRota = (hash) => typeof hash === "string" && (hash === "" || hash === "#" || hash.startsWith("#/"));
/**
 * Inicia o Painel em `doc`. Devolve `{ irPara, recarregar, desligar, estado }`.
 * Opções: `api` (obrigatória; contrato de api.js), `contexto` (padrão: `carregarContexto(api)`, Req 37.11),
 * `sessao` (corpo de `GET /v1/sessao`), `admin`, `estado`, `carregadores` (testes).
 * Com `sessao`, o papel das telas (`ctx.papel`) e o `admin` vêm dela (ADR-004, tarefa 23.3). Sem ela, valem `admin`
 * e o papel correspondente, como nos testes antigos.
 */
export async function iniciarApp(doc, { api, contexto, sessao = null, admin: adminPedido = true, estado = estadoDoPainel, carregadores = CARREGADORES } = {}) {
  if (!api) throw new TypeError("iniciarApp: informe `api` (api.js).");
  const papel = sessao?.papel ?? (adminPedido ? "administrador" : "seller");
  const admin = papel === "administrador";
  const janela = doc.defaultView;
  const corpo = doc.body;
  // A primeira tela é carregada junto com o contexto e montada no mesmo quadro que a casca: sem isso, o rodapé
  // aparece na área vazia e é empurrado para baixo quando a tela chega (FE Req 19.2, CLS).
  const idInicial = ehHashDeRota(janela.location.hash) ? (telaDoHash(janela.location.hash, { admin }) ?? TELA_INICIAL) : TELA_INICIAL;
  const primeiraTela = carregadores[idInicial]();
  contexto ??= await carregarContexto(api);
  const carregados = new Map([[idInicial, await primeiraTela]]);
  if (estado.sellerId === null) estado.trocarPersona(contexto.vendedores[0]?.id ?? null);
  const nos = estruturaDaPagina({
    tela: TELA_INICIAL,
    admin,
    vendedores: contexto.vendedores,
    vendedorId: estado.sellerId,
    contexto,
    // O selo "dados de exemplo" é do protótipo: a API real serve a carga do Dataset_Olist (Req 45.3).
    avisos: { modoSimulado: contexto.modoSimulado, dadosDeExemplo: api.modo !== "real" },
  });
  for (const no of nos) corpo.appendChild(montar(doc, no));
  const layout = ligarLayout(doc);
  const principal = doc.getElementById("principal");
  let atual = null;
  let versao = 0;
  let primeira = true;
  let desligarTela = () => {};
  /** Monta a tela `id` em `main`. Descarta o resultado se outra troca começou no meio do caminho. */
  async function mostrar(id, { focar }) {
    const minha = ++versao;
    const modulo = carregados.get(id) ?? (await carregadores[id]());
    if (minha !== versao) return;
    const ctxDaTela = { sellerId: estado.sellerId, estado, api, admin, papel, contexto };
    desligarTela();
    principal.replaceChildren(montar(doc, modulo.renderizar(ctxDaTela)));
    // A tela carrega os dados pela API depois de montada e devolve a função que a desliga.
    desligarTela = modulo.aoMontar?.(principal.firstElementChild, ctxDaTela) ?? (() => {});
    atual = id;
    if (focar) selecionarTela(doc, id, { primeira });
    primeira = false;
  }
  async function aoMudarHash() {
    if (!ehHashDeRota(janela.location.hash)) return;
    const id = telaDoHash(janela.location.hash, { admin }) ?? TELA_INICIAL;
    // Hash vazio, desconhecido ou proibido (Configurações sem Administrador): normaliza sem criar histórico.
    if (janela.location.hash !== hashDaTela(id)) janela.history.replaceState(null, "", hashDaTela(id));
    await mostrar(id, { focar: true });
  }
  janela.addEventListener("hashchange", aoMudarHash);
  const seletor = doc.getElementById("vendedor");
  const aoTrocarSeletor = () => estado.trocarPersona(seletor.value);
  seletor.addEventListener("change", aoTrocarSeletor);
  // Troca de persona: recarrega a tela aberta com os dados da nova persona, sem mover o foco (Req 37.4).
  const cancelar = estado.assinar((evento) => {
    if (evento.tipo === "persona" && atual) mostrar(atual, { focar: false });
  });
  /**
   * `config.versao_mudou` (só o Administrador recebe): relê `GET /v1/contexto` e atualiza o objeto de contexto das
   * telas e os indicadores do cabeçalho e da barra lateral, sem recarregar a tela aberta (CA-P12, Req 29.9, 36.7).
   */
  async function atualizarContexto() {
    if (estado.sellerId === null) return;
    const c = await api.obterContexto({ sellerId: estado.sellerId }).catch(() => null);
    if (!c) return;
    Object.assign(contexto, { dataReferencia: c.data_referencia ?? null, perfilLlm: c.perfil_ativo ?? null, modoSimulado: c.modo_simulado !== false, agentes: Object.fromEntries((c.agentes ?? []).map((a) => [a.agente, a.habilitado])) });
    for (const grupo of doc.querySelectorAll(".cabecalho__contexto, .barra-lateral__contexto")) {
      grupo.replaceChildren(...indicadoresDeContexto(contexto).filter(Boolean).map((n) => montar(doc, n)));
    }
  }
  // SSE: `card.atualizado` e `caso.novo` entram no estado, que só aceita versão maior (FE Req 25.7). Depois de uma
  // queda, a API real reabre o stream e chama `aoReconectar`: a tela aberta refaz o GET e reconcilia pela versão.
  let cancelarEventos = () => {};
  const assinarEventos = () => {
    cancelarEventos();
    if (estado.sellerId === null) return;
    cancelarEventos = api.assinarEventos({
      sellerId: estado.sellerId,
      aoEvento: ({ tipo, dado }) => {
        if ((tipo === "card.atualizado" || tipo === "caso.novo") && dado?.card) estado.aplicarCard(dado.card);
        else if (tipo === "config.versao_mudou") atualizarContexto();
      },
      aoReconectar: () => {
        if (atual) mostrar(atual, { focar: false });
      },
    });
  };
  assinarEventos();
  const cancelarPersonaEventos = estado.assinar((e) => e.tipo === "persona" && assinarEventos());
  await aoMudarHash();
  return {
    estado,
    api,
    telaAtual: () => atual,
    irPara: (id) => {
      janela.location.hash = hashDaTela(id);
    },
    recarregar: () => mostrar(atual ?? TELA_INICIAL, { focar: false }),
    desligar: () => {
      janela.removeEventListener("hashchange", aoMudarHash);
      seletor.removeEventListener("change", aoTrocarSeletor);
      cancelar();
      desligarTela();
      cancelarPersonaEventos();
      cancelarEventos();
      layout.desligar();
    },
  };
}
/**
 * Monta a API real e decide o papel pela sessão (ADR-004, tarefa 23.3). `pedidoAdmin` só escolhe qual usuário
 * simulado a página apresenta (`admin-demo` ou `seller:<id>`). Quem diz se é Administrador é `GET /v1/sessao`:
 * Configurações aparece só com `papel = administrador` (Req 37.10). `persona` (`?persona=<seller_id>`) é a
 * Persona_Seller inicial, necessária para abrir como seller, porque `GET /v1/sellers` também exige identidade.
 */
export async function prepararApiReal({ estado = estadoDoPainel, base = "", pedidoAdmin, persona = null, criar = criarApi } = {}) {
  const quem = { administrador: pedidoAdmin === true };
  if (persona && estado.sellerId === null) estado.trocarPersona(persona);
  const api = await criar({ modo: "real", base, identidade: () => ({ sellerId: estado.sellerId, administrador: quem.administrador }) });
  const sessao = await api.obterSessao().catch(() => null);
  quem.administrador = sessao?.papel === "administrador";
  if (!quem.administrador && sessao?.seller_id && estado.sellerId === null) estado.trocarPersona(sessao.seller_id);
  return { api, sessao, admin: quem.administrador, contexto: await carregarContexto(api, estado.sellerId) };
}

// Na página, `index.html` marca o corpo com `data-app`. `?papel=seller` simula quem não é Administrador.
// `?cenario=` troca o cenário geral da simulação e `?mercado=` o da tela do Mercado (tarefa 18.9).
// `?api=real` (ou `data-api="real"` no `<body>`) liga a API real na mesma origem, ou em `data-api-base`.
if (typeof document !== "undefined" && document.body?.hasAttribute("data-app")) {
  const busca = new URLSearchParams(document.defaultView.location.search);
  const pedidoAdmin = busca.get("papel") !== "seller";
  if (modoDaPagina({ busca: document.defaultView.location.search, atributo: document.body.dataset.api ?? null }) === "real") {
    const { api, sessao, admin, contexto } = await prepararApiReal({ base: document.body.dataset.apiBase ?? "", pedidoAdmin, persona: busca.get("persona") });
    window.painel = await iniciarApp(document, { api, sessao: sessao ?? { papel: admin ? "administrador" : "seller" }, contexto });
  } else {
    const cenario = busca.get("cenario") ?? "normal";
    const cenarioMercado = busca.get("mercado") ?? "normal";
    const api = await criarApi({ modo: "simulada", cenario, cenarioMercado, atrasoMs: 150 });
    // Na simulada, `?papel=seller` escolhe o usuário simulado e a sessão simulada devolve o papel (ADR-004).
    const sessao = await api.obterSessao({ papel: pedidoAdmin ? "administrador" : "seller" }).catch(() => ({ papel: "seller" }));
    window.painel = await iniciarApp(document, { api, sessao });
  }
}
