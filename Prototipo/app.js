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
import { estruturaDaPagina, ID_DAS_TELAS, ligarLayout, selecionarTela } from "./components/layout.js";
import { montar } from "./lib/elemento.js";
import { carregarContexto, criarApi } from "./api.js";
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
 * `admin`, `estado`, `carregadores` (testes).
 */
export async function iniciarApp(doc, { api, contexto, admin = true, estado = estadoDoPainel, carregadores = CARREGADORES } = {}) {
  if (!api) throw new TypeError("iniciarApp: informe `api` (api.js).");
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
    avisos: { modoSimulado: contexto.modoSimulado, dadosDeExemplo: true },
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
    const ctxDaTela = { sellerId: estado.sellerId, estado, api, admin, contexto };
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
  // SSE simulado: `card.atualizado` e `caso.novo` entram no estado, que só aceita versão maior (FE Req 25.7).
  let cancelarEventos = () => {};
  const assinarEventos = () => {
    cancelarEventos();
    if (estado.sellerId === null) return;
    cancelarEventos = api.assinarEventos({
      sellerId: estado.sellerId,
      aoEvento: ({ tipo, dado }) => {
        if (tipo === "card.atualizado" || tipo === "caso.novo") estado.aplicarCard(dado.card);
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
// Na página, `index.html` marca o corpo com `data-app`. `?papel=seller` simula quem não é Administrador.
// `?cenario=` troca o cenário geral da simulação e `?mercado=` o da tela do Mercado (tarefa 18.9).
if (typeof document !== "undefined" && document.body?.hasAttribute("data-app")) {
  const admin = new URLSearchParams(document.defaultView.location.search).get("papel") !== "seller";
  const cenario = new URLSearchParams(document.defaultView.location.search).get("cenario") ?? "normal";
  const cenarioMercado = new URLSearchParams(document.defaultView.location.search).get("mercado") ?? "normal";
  const api = await criarApi({ modo: "simulada", cenario, cenarioMercado, atrasoMs: 150 });
  window.painel = await iniciarApp(document, { api, admin });
}
