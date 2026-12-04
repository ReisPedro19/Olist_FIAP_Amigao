/**
 * Estrutura da página (FE Req 4.1 a 4.7, 5.1 a 5.10, 20.1 a 20.4, tarefa fe 2.1).
 *
 * As funções que devolvem nós (`barraLateral`, `barraAviso`, `cabecalho`, `estruturaDaPagina`)
 * usam lib/elemento.js: nada é montado com `innerHTML` e nada vindo da API vira marcação.
 * `ligarLayout` liga o comportamento (menu sobreposto, avisos, modo da barra) a um
 * documento já montado. O estilo está em components/layout.css e o foco e o título da
 * aba, em a11y.js.
 *
 * Regiões (Req 20.1): `header`, `nav`, `main` e `footer`. O título da tela (`h1`) fica
 * dentro de `main` e é de cada tela. O cabeçalho mostra só o nome da tela, em parágrafo,
 * para haver um único `h1` por tela.
 *
 * Marca (Req 15.2, F-D7): enquanto o uso do logotipo não estiver autorizado, a barra
 * lateral mostra o nome da Plataforma em texto.
 */
import { AGENTES, AVISOS, CONTROLES, NAVEGACAO, PAGINA, formatarData } from "../i18n/pt-BR.js";
import { aoTrocarDeTela, elementosFocaveis, focarTitulo, prenderFoco } from "../a11y.js";
import { el, icone, soLeitor } from "../lib/elemento.js";
import { rodape as rodapeInstitucional } from "./rodape.js";
import { selo, seloModoSimulado } from "./selo.js";
/** Pontos_Quebra do Painel (FE Req 17.1). O CSS usa os mesmos valores em `min-width`. */
export const PONTOS_QUEBRA = Object.freeze({ celular: 360, tablet: 768, desktop: 1024, largo: 1440 });
/** Modo da barra lateral por largura: sobreposta abaixo de 768 px, recolhida de 768 a 1023 px (Req 5.7, 5.8). */
export function modoDaBarra(largura) {
  if (largura < PONTOS_QUEBRA.tablet) return "sobreposta";
  if (largura < PONTOS_QUEBRA.desktop) return "recolhida";
  return "completa";
}
// ---- Telas e navegação ----
const ICONE_DA_TELA = {
  inicio: NAVEGACAO.inicio.icone,
  amigao: AGENTES.amigao.icone,
  reviews: AGENTES.reviews.icone,
  mercado: AGENTES.mercado.icone,
  reativacao: AGENTES.reativacao.icone,
  log: NAVEGACAO.log.icone,
  config: NAVEGACAO.config.icone,
};
const AGENTE_DA_TELA = new Set(["amigao", "reviews", "mercado", "reativacao"]);
/** Nome da tela no cabeçalho e no título da aba. Agentes usam o nome fixo (FE Req 22.1). */
export const nomeDaTela = (id) => AGENTES[id]?.nome ?? NAVEGACAO[id]?.rotulo ?? id;
/** Ordem do Req 37.2 da spec principal. Mercado e Reativação ficam sob Olist Plus (FE Req 5.6). */
const ESTRUTURA_NAVEGACAO = [
  { id: "inicio" },
  { id: "amigao" },
  { id: "reviews" },
  { grupo: "olist_plus", itens: ["mercado", "reativacao"] },
  { id: "log" },
  { id: "config", soAdmin: true },
];
export const ID_DAS_TELAS = Object.freeze(["inicio", "amigao", "reviews", "mercado", "reativacao", "log", "config"]);
function contador(quantidade) {
  if (!Number.isInteger(quantidade) || quantidade <= 0) return null;
  return el(
    "span",
    { class: "nav-item__contador" },
    el("span", { "aria-hidden": "true" }, String(quantidade)),
    soLeitor(PAGINA.pendencias(quantidade)),
  );
}
function itemDeNavegacao(id, { ativa, contadores, sub = false }) {
  const agente = AGENTE_DA_TELA.has(id);
  return el(
    "li",
    {},
    el(
      "a",
      {
        class: ["nav-item", sub && "nav-item--sub"],
        href: `#/${id}`,
        "data-tela": id,
        "data-agente": agente ? id : undefined,
        "data-dica": nomeDaTela(id),
        "aria-current": ativa === id ? "page" : undefined,
      },
      icone(ICONE_DA_TELA[id], { tamanho: 20, classe: agente ? "agente-icone" : "" }),
      el("span", { class: "nav-item__rotulo" }, sub ? NAVEGACAO[id].rotulo : nomeDaTela(id)),
      contador(contadores[id]),
    ),
  );
}
function grupoOlistPlus(ids, opcoes) {
  return el(
    "li",
    { class: "nav-grupo" },
    el(
      "div",
      { role: "group", "aria-labelledby": "nav-grupo-olist-plus" },
      el(
        "p",
        { class: "nav-grupo__titulo", id: "nav-grupo-olist-plus" },
        icone(NAVEGACAO.olist_plus.icone, { tamanho: 20 }),
        el("span", { class: "nav-item__rotulo" }, NAVEGACAO.olist_plus.rotulo),
      ),
      el("ul", { class: "nav-lista nav-lista--sub" }, ids.map((id) => itemDeNavegacao(id, { ...opcoes, sub: true }))),
    ),
  );
}
/** Indicadores de contexto: Data_Referencia, Perfil_LLM e Modo_Simulado (FE Req 4.2). */
export function indicadoresDeContexto({ dataReferencia, perfilLlm, modoSimulado }) {
  return [
    dataReferencia &&
      el(
        "p",
        { class: "cabecalho__data" },
        el("span", { class: "cabecalho__rotulo" }, `${PAGINA.data_referencia}: `),
        el("time", { datetime: dataReferencia }, formatarData(dataReferencia)),
      ),
    perfilLlm &&
      selo({ cor: "info", icone: "info", texto: `${PAGINA.modelo_de_ia}: ${perfilLlm}`, extras: { "data-indicador": "perfil-llm" } }),
    modoSimulado && seloModoSimulado(),
  ];
}
/**
 * Barra lateral (FE Req 5.1 a 5.8). Fundo marinho (`superficie-escura`), nome da Plataforma em texto,
 * itens com ícone e rótulo, `aria-current="page"` no ativo e contador de pendências.
 */
export function barraLateral({ ativa = "inicio", contadores = {}, admin = false, contexto = {} } = {}) {
  const opcoes = { ativa, contadores };
  const itens = ESTRUTURA_NAVEGACAO.filter((i) => !i.soAdmin || admin).map((i) =>
    i.grupo ? grupoOlistPlus(i.itens, opcoes) : itemDeNavegacao(i.id, opcoes),
  );
  return el(
    "div",
    { class: ["barra-lateral", "sidebar", "superficie-escura"], id: "barra-lateral" },
    el(
      "div",
      { class: "barra-lateral__topo" },
      el("p", { class: "marca" }, el("span", { class: "marca__nome" }, "Olist"), " ", el("span", { class: "marca__sub" }, "Intelligent Marketplace")),
      el(
        "button",
        { class: "barra-lateral__fechar", type: "button", "aria-label": CONTROLES.fechar_menu },
        icone("x", { tamanho: 24 }),
      ),
    ),
    el("nav", { "aria-label": PAGINA.navegacao }, el("ul", { class: "nav-lista" }, itens)),
    el("div", { class: "barra-lateral__contexto", role: "group", "aria-label": PAGINA.contexto }, indicadoresDeContexto(contexto)),
  );
}
/**
 * Barra_Aviso (FE Req 4.3 a 4.6). `variante`: "escura" (marinho com texto branco) ou
 * "promocional" (Cor_Promocional com texto marinho). Só o aviso informativo é fechável.
 */
export function barraAviso({ id, variante, texto, icone: nomeIcone = "info", fechavel = false }) {
  if (!["escura", "promocional"].includes(variante)) throw new RangeError(`barraAviso: variante "${variante}" inválida.`);
  return el(
    "div",
    { class: ["barra-aviso", `barra-aviso--${variante}`], "data-aviso": id, "data-fechavel": fechavel ? "sim" : "nao" },
    icone(nomeIcone, { tamanho: 20 }),
    el("p", { class: "barra-aviso__texto" }, texto),
    fechavel &&
      el(
        "button",
        { class: "barra-aviso__fechar", type: "button", "aria-label": CONTROLES.fechar },
        icone("x", { tamanho: 20 }),
      ),
  );
}
/** Avisos do Req 4.3: Modo_Simulado (fixo, sem fechar) e dados de exemplo (informativo, fechável). */
export function avisosGlobais({ modoSimulado = false, dadosDeExemplo = false } = {}) {
  return el(
    "section",
    { class: "avisos", "aria-label": PAGINA.avisos },
    modoSimulado && barraAviso({ id: "modo_simulado", variante: "promocional", texto: AVISOS.modo_simulado, icone: "triangle-alert" }),
    dadosDeExemplo &&
      barraAviso({ id: "dados_de_exemplo", variante: "escura", texto: AVISOS.dados_de_exemplo, icone: "info", fechavel: true }),
  );
}
/** Cabeçalho (FE Req 4.1, 4.2, 4.7): tela atual, seletor de Persona_Seller e indicadores de contexto. */
export function cabecalho({ tela = "inicio", vendedores = [], vendedorId, contexto = {} } = {}) {
  return el(
    "header",
    { class: "cabecalho" },
    el(
      "button",
      {
        class: ["botao", "botao--terciario", "botao--so-icone", "cabecalho__menu"],
        type: "button",
        "aria-label": NAVEGACAO.menu.rotulo,
        "aria-expanded": "false",
        "aria-controls": "barra-lateral",
      },
      icone(NAVEGACAO.menu.icone, { tamanho: 24 }),
    ),
    el("p", { class: "cabecalho__tela", "data-tela-atual": true }, nomeDaTela(tela)),
    el(
      "label",
      { class: "cabecalho__campo" },
      el("span", { class: "cabecalho__rotulo" }, `${PAGINA.vendedor}: `),
      el(
        "select",
        { id: "vendedor", name: "vendedor" },
        vendedores.map((v) => el("option", { value: v.id, selected: v.id === vendedorId }, v.nome)),
      ),
    ),
    el("div", { class: "cabecalho__contexto", role: "group", "aria-label": PAGINA.contexto }, indicadoresDeContexto(contexto)),
  );
}
/**
 * Corpo da página: link "pular para o conteúdo" como primeiro foco (Req 5.10), barra lateral,
 * avisos, cabeçalho fixo, `main` e rodapé. `conteudo` e `rodape` são nós já descritos.
 */
export function estruturaDaPagina({
  tela = "inicio",
  admin = true,
  contadores = {},
  vendedores = [],
  vendedorId,
  contexto = {},
  avisos = {},
  conteudo = [],
  rodape = rodapeInstitucional({ dataReferencia: contexto.dataReferencia }),
} = {}) {
  return [
    el("a", { class: "pular-conteudo", href: "#principal" }, NAVEGACAO.pular.rotulo),
    el(
      "div",
      { class: "app", "data-modo": "completa" },
      el("div", { class: "barra-lateral-fundo", "aria-hidden": "true" }),
      barraLateral({ ativa: tela, contadores, admin, contexto }),
      el(
        "div",
        { class: "conteudo" },
        avisosGlobais(avisos),
        cabecalho({ tela, vendedores, vendedorId, contexto }),
        el("main", { id: "principal", tabindex: "-1" }, conteudo),
        rodape,
      ),
    ),
  ];
}
// ---- Comportamento ----
const chaveDoAviso = (id) => `olist:aviso-oculto:${id}`;
/** Aviso informativo fechado vale até o fim da sessão (FE Req 4.5). `armazenamento` é um `sessionStorage`. */
export const avisoOculto = (armazenamento, id) => armazenamento?.getItem(chaveDoAviso(id)) === "1";
export function ocultarAviso(armazenamento, id) {
  try {
    armazenamento?.setItem(chaveDoAviso(id), "1");
  } catch {
    /* armazenamento indisponível: o aviso some só até recarregar */
  }
}
/**
 * Marca a tela ativa: `aria-current="page"` só no item da tela, nome no cabeçalho, título da aba
 * e, fora da primeira carga, foco no `h1` (FE Req 5.3, 20.3, 20.4).
 */
export function selecionarTela(doc, id, { primeira = false } = {}) {
  for (const a of doc.querySelectorAll(".nav-item[data-tela]")) {
    if (a.dataset.tela === id) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  const nome = nomeDaTela(id);
  const rotuloCabecalho = doc.querySelector("[data-tela-atual]");
  if (rotuloCabecalho) rotuloCabecalho.textContent = nome;
  return aoTrocarDeTela(doc, { tela: nome, primeira });
}
/**
 * Liga o comportamento da estrutura já presente em `doc`. Devolve `{ abrirMenu, fecharMenu, desligar }`.
 * `janela` e `armazenamento` vêm por parâmetro para testar sem navegador.
 */
export function ligarLayout(doc, { janela = doc.defaultView, armazenamento = janela?.sessionStorage, aoFecharAviso } = {}) {
  const app = doc.querySelector(".app");
  const barra = doc.getElementById("barra-lateral");
  const conteudo = doc.querySelector(".conteudo");
  const botaoMenu = doc.querySelector(".cabecalho__menu");
  const botaoFechar = barra.querySelector(".barra-lateral__fechar");
  const desligadores = [];
  let soltarFoco = null;
  const aberto = () => app.hasAttribute("data-menu-aberto");
  function abrirMenu() {
    if (aberto() || app.dataset.modo !== "sobreposta") return;
    app.setAttribute("data-menu-aberto", "");
    barra.classList.add("mov-menu-entrada");
    barra.setAttribute("role", "dialog");
    barra.setAttribute("aria-modal", "true");
    barra.setAttribute("aria-label", PAGINA.menu_sobreposto);
    botaoMenu.setAttribute("aria-expanded", "true");
    conteudo.setAttribute("inert", "");
    soltarFoco = prenderFoco(doc, barra, { aoEsc: () => fecharMenu() });
    (elementosFocaveis(barra)[0] ?? botaoFechar).focus();
  }
  function fecharMenu({ devolverFoco = true } = {}) {
    if (!aberto()) return;
    app.removeAttribute("data-menu-aberto");
    barra.classList.remove("mov-menu-entrada");
    barra.removeAttribute("role");
    barra.removeAttribute("aria-modal");
    barra.removeAttribute("aria-label");
    botaoMenu.setAttribute("aria-expanded", "false");
    conteudo.removeAttribute("inert");
    soltarFoco?.();
    soltarFoco = null;
    if (devolverFoco) botaoMenu.focus();
  }
  function aplicarModo() {
    const modo = modoDaBarra(janela.innerWidth);
    app.dataset.modo = modo;
    if (modo !== "sobreposta") fecharMenu({ devolverFoco: false });
    // Barra recolhida: o rótulo sai da vista e fica na dica e para tecnologias assistivas (Req 5.7).
    for (const a of barra.querySelectorAll(".nav-item[data-dica]")) {
      if (modo === "recolhida") a.setAttribute("title", a.dataset.dica);
      else a.removeAttribute("title");
    }
  }
  const ouvir = (alvo, tipo, fn) => {
    alvo.addEventListener(tipo, fn);
    desligadores.push(() => alvo.removeEventListener(tipo, fn));
  };
  ouvir(botaoMenu, "click", () => (aberto() ? fecharMenu() : abrirMenu()));
  ouvir(botaoFechar, "click", () => fecharMenu());
  ouvir(doc.querySelector(".barra-lateral-fundo"), "click", () => fecharMenu());
  ouvir(barra, "click", (e) => {
    if (e.target.closest?.(".nav-item")) fecharMenu({ devolverFoco: false });
  });
  ouvir(janela, "resize", aplicarModo);
  // Avisos informativos: fecha, lembra até o fim da sessão e leva o foco ao título.
  for (const aviso of doc.querySelectorAll(".barra-aviso[data-fechavel='sim']")) {
    const id = aviso.dataset.aviso;
    if (avisoOculto(armazenamento, id)) {
      aviso.remove();
      continue;
    }
    ouvir(aviso.querySelector(".barra-aviso__fechar"), "click", () => {
      ocultarAviso(armazenamento, id);
      aviso.remove();
      aoFecharAviso?.(id);
      focarTitulo(doc);
    });
  }
  aplicarModo();
  return {
    abrirMenu,
    fecharMenu,
    desligar: () => {
      fecharMenu({ devolverFoco: false });
      for (const d of desligadores) d();
    },
  };
}
