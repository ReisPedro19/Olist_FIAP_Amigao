// Testes da tarefa 14.4 (Req 39.1, 39.3, 39.7): chat ligado às quatro áreas de agente, com a API simulada.
// Navegador real (teclado, axe, foco): axe/telas-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { criarApiSimulada } from "../../Prototipo/api-simulada.js";
import { AGENTES, CHAT, ERROS } from "../../Prototipo/i18n/pt-BR.js";
import { criarEstado } from "../../Prototipo/state.js";
import { MAX_MENSAGEM, montarChatDaTela, validarMensagem } from "../../Prototipo/views/_chat.js";
const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
// ---- DOM mínimo para exercitar criarChat sem navegador ----
class No {
  constructor(tag, doc) {
    Object.assign(this, { tagName: tag?.toUpperCase(), ownerDocument: doc, attrs: {}, children: [], parent: null, ouvintes: {}, todosOuvintes: {}, value: "", scrollTop: 0, _texto: null });
  }
  setAttribute(n, v) {
    this.attrs[n] = String(v);
  }
  getAttribute(n) {
    return this.attrs[n] ?? null;
  }
  removeAttribute(n) {
    delete this.attrs[n];
  }
  get disabled() {
    return "disabled" in this.attrs;
  }
  set disabled(v) {
    if (v) this.attrs.disabled = "";
    else delete this.attrs.disabled;
  }
  appendChild(f) {
    f.parent = this;
    this.children.push(f);
    return f;
  }
  replaceChild(novo, velho) {
    const i = this.children.indexOf(velho);
    novo.parent = this;
    this.children[i] = novo;
  }
  replaceChildren(...fs) {
    this.children = [];
    this._texto = null;
    for (const f of fs) this.appendChild(f);
  }
  get textContent() {
    return this._texto ?? this.children.map((c) => c.textContent).join("");
  }
  set textContent(t) {
    this.children = [];
    this._texto = t;
  }
  get scrollHeight() {
    return 1000;
  }
  *todos() {
    for (const c of this.children) {
      if (c instanceof Texto) continue;
      yield c;
      yield* c.todos();
    }
  }
  casa(seletor) {
    const attr = seletor.match(/^\[([\w-]+)\]$/);
    return attr ? attr[1] in this.attrs : this.tagName === seletor.toUpperCase();
  }
  querySelector(s) {
    for (const e of this.todos()) if (e.casa(s)) return e;
    return null;
  }
  querySelectorAll(s) {
    return [...this.todos()].filter((e) => e.casa(s));
  }
  closest(s) {
    for (let e = this; e; e = e.parent) if (e.casa?.(s)) return e;
    return null;
  }
  contains(o) {
    for (let e = o; e; e = e.parent) if (e === this) return true;
    return false;
  }
  addEventListener(t, f) {
    this.ouvintes[t] = f;
    (this.todosOuvintes[t] ??= []).push(f);
  }
  removeEventListener(t, f) {
    this.todosOuvintes[t] = (this.todosOuvintes[t] ?? []).filter((x) => x !== f);
    delete this.ouvintes[t];
  }
  focus() {
    this.ownerDocument.activeElement = this;
  }
  remove() {
    this.parent.children = this.parent.children.filter((c) => c !== this);
  }
}
class Texto {
  constructor(t) {
    this.textContent = t;
  }
}
function documento() {
  const doc = { activeElement: null };
  doc.createElement = (t) => new No(t, doc);
  doc.createElementNS = (_, t) => new No(t, doc);
  doc.createTextNode = (t) => new Texto(t);
  return doc;
}
function montarTela({ agente = "amigao", api, agentes = {}, sellerId = "seller_001" } = {}) {
  const doc = documento();
  const raiz = new No("section", doc);
  const real = api ?? criarApiSimulada({ dados: DADOS, agendaChat: async () => {} });
  const chamadas = [];
  const espiao = { ...real, conversarComAgente: (...a) => (chamadas.push(a[0]), real.conversarComAgente(...a)) };
  const estado = criarEstado({ sellerId });
  const desligar = montarChatDaTela(raiz, { api: espiao, estado, contexto: { agentes } }, agente);
  const q = (s) => raiz.querySelector(s);
  const submeter = (texto) => {
    q("input").value = texto;
    q("[data-chat-formulario]").ouvintes.submit({ preventDefault() {} });
  };
  const todos = () => [...raiz.todos()];
  const ate = async (cond) => {
    for (let i = 0; i < 50 && !cond(); i++) await new Promise((r) => setImmediate(r));
    assert.ok(cond(), "a condição não se cumpriu");
  };
  return { raiz, q, submeter, todos, ate, estado, chamadas, desligar, anuncio: () => q("[data-chat-anuncio]")?.textContent, ultimaResposta: () => raiz.querySelectorAll("li").filter((l) => l.attrs["data-autor"] === "agente").at(-1) };
}
const AGENTES_CHAVES = ["amigao", "reviews", "mercado", "reativacao"];
test("as quatro áreas de agente ganham um chat com título e nome do agente (Req 39.1)", () => {
  for (const agente of AGENTES_CHAVES) {
    const t = montarTela({ agente });
    const secao = t.q("section");
    const titulo = t.todos().find((e) => e.attrs.id === secao.attrs["aria-labelledby"]);
    assert.equal(titulo.textContent, `Conversar com ${AGENTES[agente].nome}`);
    assert.equal(t.q("[data-chat]").attrs["data-agente"], agente);
    assert.equal(t.q("[data-chat]").attrs.id, `chat-${agente}`);
    assert.equal(t.todos().filter((e) => e.attrs["data-sugestao"]).length, CHAT.sugestoes_por_agente[agente].length);
  }
});
test("envia a mensagem ao agente da tela e mostra a resposta ao fim, com anúncio único (Req 39.2, 39.3)", async () => {
  const t = montarTela({ agente: "reviews" });
  t.submeter("Quais casos são urgentes?");
  assert.deepEqual(t.chamadas, [{ agente: "reviews", sellerId: "seller_001", mensagem: "Quais casos são urgentes?" }]);
  await t.ate(() => t.ultimaResposta()?.attrs["data-status"] === "pronta");
  assert.match(t.ultimaResposta().textContent, /Os casos abertos aparecem na tela/);
  assert.match(t.anuncio(), /^Reviews \+ Alertas respondeu: /);
});
test("resposta com Card: Card do agente na conversa, sem ações, com id próprio e no estado (Req 39.7)", async () => {
  for (const agente of AGENTES_CHAVES) {
    const t = montarTela({ agente });
    t.submeter("Mostre o resultado");
    await t.ate(() => t.ultimaResposta()?.attrs["data-status"] === "pronta");
    const cards = t.q("[data-chat-lista]").querySelectorAll("div").filter((d) => d.attrs.class?.includes("chat__cards"));
    assert.equal(cards.length, 1, agente);
    assert.ok(cards[0].children.length >= 1, `${agente}: o Card foi desenhado`);
    assert.equal(t.todos().filter((e) => "data-acao" in e.attrs).length, 0, "sem botões de ação no chat");
    assert.ok(t.todos().every((e) => !e.attrs.id || !/^cartao-card-/.test(e.attrs.id)), "ids do Card da tela não se repetem");
    assert.match(t.anuncio(), /A resposta traz 1 resultado\./);
    assert.ok(t.estado.card(DADOS.cards.filter((c) => c.seller_id === "seller_001" && c.agente === (agente === "reviews" ? "reviews_alertas" : agente)).at(-1).card_id));
  }
});
test("texto substituído (R-14): bolha com texto padrão e aviso trocado no anúncio", async () => {
  const api = criarApiSimulada({ dados: DADOS, agendaChat: async () => {} });
  api.definirCenario("fallback");
  const t = montarTela({ api });
  t.submeter("Por que o frete pesa?");
  await t.ate(() => t.ultimaResposta()?.attrs["data-status"] === "substituida");
  assert.match(t.ultimaResposta().textContent, /Não foi possível explicar com IA agora/);
  assert.match(t.anuncio(), /^A resposta foi trocada por um texto padrão/);
});
test("degradação: erro antes do stream mostra a mensagem do código; erro no stream, a de interrompida (Req 39.7)", async () => {
  const api = criarApiSimulada({ dados: DADOS, agendaChat: async () => {} });
  api.definirCenario("erro");
  const a = montarTela({ api });
  a.submeter("oi");
  await a.ate(() => a.ultimaResposta()?.attrs["data-status"] === "erro");
  assert.match(a.ultimaResposta().textContent, new RegExp(ERROS.ERRO_INTERNO.slice(0, 20)));
  const queda = { ...criarApiSimulada({ dados: DADOS }), conversarComAgente: async (_p, { aoEvento }) => (aoEvento({ tipo: "chat.delta", dado: { texto: "Parte." } }), aoEvento({ tipo: "erro", dado: null })) };
  const b = montarTela({ api: queda });
  b.submeter("oi");
  await b.ate(() => b.ultimaResposta()?.attrs["data-status"] === "erro");
  assert.equal(b.ultimaResposta().textContent.includes(CHAT.interrompida), true);
  const c = montarTela({ api: { ...queda, conversarComAgente: async () => { throw Object.assign(new Error("x"), { codigo: "AGENTE_DESABILITADO" }); } } });
  c.submeter("oi");
  await c.ate(() => c.ultimaResposta()?.attrs["data-status"] === "erro");
  assert.ok(c.ultimaResposta().textContent.includes(ERROS.AGENTE_DESABILITADO));
});
test("mais de 1.000 caracteres: erro no próprio campo, nada enviado, texto mantido (Req 39.1)", () => {
  const t = montarTela();
  const longo = "a".repeat(MAX_MENSAGEM + 1);
  t.submeter(longo);
  const campo = t.q("input");
  const erro = t.q("[data-chat-erro-campo]");
  assert.equal(t.chamadas.length, 0);
  assert.equal(campo.value, longo);
  assert.equal(campo.attrs["aria-invalid"], "true");
  assert.equal(campo.attrs["aria-describedby"], erro.attrs.id);
  assert.equal(erro.attrs.id, `${campo.attrs.id}-erro`);
  assert.equal("hidden" in erro.attrs, false);
  assert.equal(t.q("[data-chat-erro-texto]").textContent, "A mensagem passou de 1.000 caracteres. Reduza o texto e envie de novo.");
  assert.equal(t.raiz.ownerDocument.activeElement, campo);
  campo.ouvintes.input();
  assert.equal("aria-invalid" in campo.attrs, false);
  assert.equal("aria-describedby" in campo.attrs, false);
  assert.equal("hidden" in erro.attrs, true);
});
test("1.000 caracteres passam; o limite conta caracteres, não unidades UTF-16", () => {
  assert.equal(validarMensagem("a".repeat(MAX_MENSAGEM)), null);
  assert.equal(validarMensagem("😀".repeat(MAX_MENSAGEM)), null);
  assert.equal(validarMensagem("😀".repeat(MAX_MENSAGEM + 1)), "A mensagem passou de 1.000 caracteres. Reduza o texto e envie de novo.");
  const t = montarTela();
  t.submeter("a".repeat(MAX_MENSAGEM));
  assert.equal(t.chamadas.length, 1);
  assert.equal("aria-invalid" in t.q("input").attrs, false);
});
test("agente desabilitado: sem chat, com o aviso de agente desabilitado (Req 29.7)", () => {
  const t = montarTela({ agente: "mercado", agentes: { mercado: false } });
  assert.equal(t.q("[data-chat]"), null);
  assert.equal(t.q("input"), null);
  assert.ok(t.todos().some((e) => e.attrs["data-estado-tela"] === "desabilitado"));
  assert.ok(t.raiz.textContent.includes(ERROS.AGENTE_DESABILITADO));
});
test("desligar a tela cancela a resposta: eventos tardios não mudam a conversa", async () => {
  let liberar;
  const travada = new Promise((r) => (liberar = r));
  let sinal;
  const api = { ...criarApiSimulada({ dados: DADOS }), conversarComAgente: async (_p, o) => ((sinal = o.sinal), await travada, o.aoEvento({ tipo: "chat.delta", dado: { texto: "Tarde." } })) };
  const t = montarTela({ api });
  t.submeter("oi");
  t.desligar();
  assert.equal(sinal.aborted, true);
  liberar();
  await new Promise((r) => setImmediate(r));
  assert.equal(t.ultimaResposta().textContent.includes("Tarde."), false);
});
test("Card com `decisoes` dentro do chat abre a lista pelo botão 'por que esta decisão' (Req 39.7)", async () => {
  const t = montarTela();
  t.submeter("mostre o resultado");
  await t.ate(() => t.ultimaResposta()?.attrs["data-status"] === "pronta");
  const gatilho = t.todos().find((n) => "data-decisoes-botao" in n.attrs);
  assert.ok(gatilho, "o Card do chat não trouxe o botão de decisões");
  assert.equal(gatilho.attrs["aria-expanded"], "false");
  for (const f of t.q("[data-chat-raiz]").todosOuvintes.click ?? []) f({ target: gatilho });
  assert.equal(gatilho.attrs["aria-expanded"], "true");
  t.desligar();
  assert.deepEqual(t.q("[data-chat-raiz]").todosOuvintes.click, []);
});
