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
/**
 * Contexto provisório do Prototipo_Navegavel. A tarefa 6.3 (`api.js` simulado) passa a fornecer
 * estes valores pelo contrato do Req 37.11. Premissa: nomes das personas do protótipo anterior.
 */
export const CONTEXTO_PROVISORIO = Object.freeze({
  vendedores: [
    { id: "a", nome: "Loja Casa & Conforto (SP)" },
    { id: "b", nome: "Esporte Total (MG)" },
    { id: "c", nome: "Beleza Brasil (RJ)" },
  ],
  dataReferencia: "2018-08-29",
  perfilLlm: "perfil_local",
  modoSimulado: true,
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
 * Opções: `contexto` (ver CONTEXTO_PROVISORIO), `admin`, `estado`, `carregadores` (testes).
 */
export async function iniciarApp(doc, { contexto = CONTEXTO_PROVISORIO, admin = true, estado = estadoDoPainel, carregadores = CARREGADORES } = {}) {
  const janela = doc.defaultView;
  const corpo = doc.body;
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
  /** Monta a tela `id` em `main`. Descarta o resultado se outra troca começou no meio do caminho. */
  async function mostrar(id, { focar }) {
    const minha = ++versao;
    const modulo = await carregadores[id]();
    if (minha !== versao) return;
    const no = modulo.renderizar({ sellerId: estado.sellerId, estado });
    principal.replaceChildren(montar(doc, no));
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
  await aoMudarHash();
  return {
    estado,
    telaAtual: () => atual,
    irPara: (id) => {
      janela.location.hash = hashDaTela(id);
    },
    recarregar: () => mostrar(atual ?? TELA_INICIAL, { focar: false }),
    desligar: () => {
      janela.removeEventListener("hashchange", aoMudarHash);
      seletor.removeEventListener("change", aoTrocarSeletor);
      cancelar();
      layout.desligar();
    },
  };
}
// Na página, `index.html` marca o corpo com `data-app`. `?papel=seller` simula quem não é Administrador.
if (typeof document !== "undefined" && document.body?.hasAttribute("data-app")) {
  const admin = new URLSearchParams(document.defaultView.location.search).get("papel") !== "seller";
  window.painel = await iniciarApp(document, { admin });
}
