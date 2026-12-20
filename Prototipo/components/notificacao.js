/**
 * Notificações temporárias (FE Req 12.5 a 12.7, tarefa fe 2.8).
 *
 * - Ficam visíveis por pelo menos 5 s e são anunciadas por região dinâmica (`role="status"`, `aria-live="polite"`).
 * - No máximo `MAX_VISIVEIS` aparecem juntas; as outras entram na fila e só contam o tempo ao aparecer (A-08).
 * - Em ação reversível mostram "desfazer".
 * - O tempo de fechamento automático pausa enquanto o ponteiro ou o foco está sobre a notificação e
 *   continua de onde parou quando os dois saem (Req 12.7). O tempo parado não conta como tempo exibido.
 *
 * `temporizadorPausavel` é puro: o relógio vem por parâmetro, então os testes não esperam tempo real.
 * Os nós usam `lib/elemento.js`; o texto vindo de fora nunca vira marcação.
 */
import { CONTROLES, NOTIFICACAO } from "../i18n/pt-BR.js";
import { el, icone, montar } from "../lib/elemento.js";
import { botao } from "./botao.js";
/** Tempo mínimo de exibição (Req 12.5). */
export const DURACAO_MINIMA_MS = 5000;
/** Padrão provisório: 6 s, um pouco acima do mínimo. */
export const DURACAO_PADRAO_MS = 6000;
/** Notificação com ação ("desfazer" ou "tentar de novo") fica 15 s, para dar tempo de alcançar o botão (WCAG 2.2.1). */
export const DURACAO_COM_ACAO_MS = 15000;
/** Máximo de notificações visíveis ao mesmo tempo (A-08). As demais esperam a sua vez, sem perder os 5 s mínimos. */
export const MAX_VISIVEIS = 3;
export const TIPOS = Object.freeze(["sucesso", "erro", "info"]);
const ICONE_DO_TIPO = { sucesso: "circle-check", erro: "circle-x", info: "info" };
/** Duração efetiva: nunca abaixo de 5 s. Valor inválido usa o padrão. */
export const duracaoDaNotificacao = (ms) => (Number.isFinite(ms) ? Math.max(DURACAO_MINIMA_MS, ms) : DURACAO_PADRAO_MS);
/** Relógio real. Nos testes, passe um relógio falso com a mesma forma. */
export const relogioReal = () => ({
  agora: () => Date.now(),
  esperar: (fn, ms) => setTimeout(fn, ms),
  cancelar: (id) => clearTimeout(id),
});
/**
 * Temporizador que pode pausar e retomar. `aoExpirar` roda uma vez, quando o tempo *em andamento*
 * soma `duracao`. Devolve `{ pausar, retomar, cancelar, restante, ativo }`.
 */
export function temporizadorPausavel({ duracao, aoExpirar, relogio = relogioReal() }) {
  if (!Number.isFinite(duracao) || duracao <= 0) throw new RangeError("temporizadorPausavel: `duracao` deve ser maior que zero.");
  let restante = duracao;
  let inicio = null;
  let id = null;
  let encerrado = false;
  const iniciar = () => {
    inicio = relogio.agora();
    id = relogio.esperar(() => {
      id = null;
      inicio = null;
      restante = 0;
      encerrado = true;
      aoExpirar();
    }, restante);
  };
  iniciar();
  return {
    pausar() {
      if (encerrado || id === null) return;
      relogio.cancelar(id);
      id = null;
      restante = Math.max(0, restante - (relogio.agora() - inicio));
      inicio = null;
    },
    retomar() {
      if (encerrado || id !== null) return;
      iniciar();
    },
    cancelar() {
      if (id !== null) relogio.cancelar(id);
      id = null;
      encerrado = true;
    },
    restante: () => (id === null ? restante : Math.max(0, restante - (relogio.agora() - inicio))),
    ativo: () => id !== null,
  };
}
/** Copia um nó acrescentando atributos (os nós de `lib/elemento.js` são dados simples). */
const comAtributos = (no, attrs) => ({ ...no, attrs: { ...no.attrs, ...attrs } });
/** Nó de uma notificação. `id` identifica a notificação para fechar e para testes. */
export function notificacao({ id, texto, tipo = "sucesso", desfazer = false, rotuloAcao = CONTROLES.desfazer } = {}) {
  if (!texto) throw new TypeError("notificacao: informe `texto`.");
  if (!TIPOS.includes(tipo)) throw new RangeError(`notificacao: tipo "${tipo}" inválido. Use ${TIPOS.join(", ")}.`);
  return el(
    "div",
    { class: ["notificacao", "superficie-escura", "mov-esmaecer", `notificacao--${tipo}`], "data-notificacao": id, "data-tipo": tipo },
    icone(ICONE_DO_TIPO[tipo], { tamanho: 20, classe: "notificacao__icone" }),
    el("p", { class: "notificacao__texto" }, texto),
    desfazer && comAtributos(botao({ rotulo: rotuloAcao, variante: "terciario" }), { "data-acao": "desfazer" }),
    comAtributos(botao({ rotuloAcessivel: CONTROLES.fechar, variante: "terciario", icone: "x" }), { "data-acao": "fechar" }),
  );
}
/** Região que recebe as notificações. Precisa existir antes da primeira, para o leitor de tela anunciá-la. */
export const regiaoDeNotificacoes = () =>
  el("div", { class: "notificacoes", id: "notificacoes", role: "status", "aria-live": "polite", "aria-label": NOTIFICACAO.regiao });
/**
 * Gerenciador de notificações de um documento. `notificar` devolve o `id`. A região é criada na
 * primeira chamada de `criarNotificacoes`. `desligar()` remove os temporizadores.
 */
export function criarNotificacoes(doc, { relogio = relogioReal(), duracao = DURACAO_PADRAO_MS } = {}) {
  let regiao = doc.getElementById("notificacoes");
  if (!regiao) {
    regiao = montar(doc, regiaoDeNotificacoes());
    doc.body.appendChild(regiao);
  }
  const ativas = new Map();
  const fila = [];
  let contador = 0;
  /** Põe a região logo abaixo do cabeçalho fixo, para não cobrir os botões dos Cards (A-08). */
  function posicionar() {
    const base = doc.querySelector?.(".cabecalho")?.getBoundingClientRect?.().bottom;
    if (Number.isFinite(base) && base > 0) regiao.style?.setProperty("--topo-notificacoes", `${Math.ceil(base)}px`);
  }
  function exibirDaFila() {
    while (ativas.size < MAX_VISIVEIS && fila.length > 0) exibir(fila.shift());
  }
  function fechar(id, { devolverFoco = true } = {}) {
    const naFila = fila.findIndex((f) => f.id === id);
    if (naFila >= 0) {
      fila.splice(naFila, 1);
      return;
    }
    const a = ativas.get(id);
    if (!a) return;
    a.temporizador.cancelar();
    const tinhaFoco = a.no.contains(doc.activeElement);
    a.no.remove();
    ativas.delete(id);
    if (tinhaFoco && devolverFoco) a.origem?.focus?.();
    exibirDaFila();
  }
  function notificar({ texto, tipo = "sucesso", aoDesfazer, rotuloAcao } = {}) {
    const id = `n${++contador}`;
    const item = { id, texto, tipo, aoDesfazer, rotuloAcao, origem: doc.activeElement };
    if (ativas.size < MAX_VISIVEIS) exibir(item);
    else fila.push(item);
    return id;
  }
  function exibir({ id, texto, tipo, aoDesfazer, rotuloAcao, origem }) {
    const no = montar(doc, notificacao({ id, texto, tipo, desfazer: typeof aoDesfazer === "function", rotuloAcao }));
    let sobre = false;
    let comFoco = false;
    const temporizador = temporizadorPausavel({ duracao: typeof aoDesfazer === "function" ? DURACAO_COM_ACAO_MS : duracaoDaNotificacao(duracao), aoExpirar: () => fechar(id, { devolverFoco: false }), relogio });
    const atualizar = () => (sobre || comFoco ? temporizador.pausar() : temporizador.retomar());
    no.addEventListener("pointerenter", () => ((sobre = true), atualizar()));
    no.addEventListener("pointerleave", () => ((sobre = false), atualizar()));
    no.addEventListener("focusin", () => ((comFoco = true), atualizar()));
    no.addEventListener("focusout", (e) => {
      if (!no.contains(e.relatedTarget)) {
        comFoco = false;
        atualizar();
      }
    });
    no.addEventListener("keydown", (e) => {
      if (e.key === "Escape") fechar(id);
    });
    no.addEventListener("click", (e) => {
      const b = e.target.closest?.("button");
      if (!b) return;
      if (b.dataset.acao === "fechar") fechar(id);
      else if (b.dataset.acao === "desfazer") {
        fechar(id);
        aoDesfazer?.();
      }
    });
    ativas.set(id, { no, temporizador, origem });
    posicionar();
    regiao.appendChild(no);
  }
  return {
    notificar,
    fechar,
    abertas: () => [...ativas.keys()],
    naFila: () => fila.map((f) => f.id),
    tempoRestante: (id) => ativas.get(id)?.temporizador.restante() ?? 0,
    desligar() {
      fila.length = 0;
      for (const id of [...ativas.keys()]) fechar(id, { devolverFoco: false });
    },
  };
}
