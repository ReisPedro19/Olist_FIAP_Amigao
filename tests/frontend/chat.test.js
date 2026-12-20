// Testes da tarefa fe 4.1 (FE Req 13.1 a 13.6, 23.5): aparência do Chat_Agente e texto substituído.
// Axe, contraste e campo fixo em navegador real: axe/catalogo-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { card } from "../../Prototipo/components/card.js";
import { CHAT, SELOS } from "../../Prototipo/i18n/pt-BR.js";
import { MAX_SUGESTOES, chat, conteudoDaConversa, criarChat, estadoInicial, juntarFrases, reduzirChat, respondendo } from "../../Prototipo/components/chat.js";

const desenharCard = (c) => card({ agente: "amigao", id: `chat-${c.card_id}`, titulo: "Análise do preço", nivelTitulo: 4, confianca: c.confianca, dataReferencia: c.data_referencia, n: c.n, feedback: false });
const CARD_API = { card_id: "c-9", confianca: "alta", data_referencia: "2018-08-29", n: 42 };
const aplicar = (estado, ...eventos) => eventos.reduce(reduzirChat, estado);
const inicial = () => estadoInicial({ agente: "amigao" });
const html = (estado, sugestoes = []) => paraHtml(chat({ id: "t", estado, sugestoes, desenharCard }));

// ---- DOM mínimo para exercitar criarChat sem navegador ----
class No {
  constructor(tag, doc) {
    Object.assign(this, { tagName: tag?.toUpperCase(), ownerDocument: doc, attrs: {}, children: [], parent: null, ouvintes: {}, value: "", scrollTop: 0, _texto: null });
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
  }
  removeEventListener(t) {
    delete this.ouvintes[t];
  }
  focus() {
    this.ownerDocument.activeElement = this;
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
function montarChat(opcoes = {}) {
  const doc = documento();
  const raiz = new No("div", doc);
  const enviados = [];
  const c = criarChat(raiz, { agente: "amigao", sugestoes: ["qual preço devo usar?", "como calculou?"], desenharCard, aoEnviar: (t) => enviados.push(t), ...opcoes });
  const q = (s) => raiz.querySelector(s);
  const submeter = (texto) => {
    q("input").value = texto;
    q("[data-chat-formulario]").ouvintes.submit({ preventDefault() {} });
  };
  return { c, doc, raiz, q, enviados, submeter, anuncio: () => q("[data-chat-anuncio]").textContent, lista: () => q("[data-chat-lista]") };
}

// ---- Função pura ----
test("estado inicial vazio e agente validado", () => {
  assert.deepEqual(inicial().mensagens, []);
  assert.throws(() => estadoInicial({ agente: "subagente_x" }), RangeError);
});

test("mensagem vazia ou durante uma resposta não entra na conversa", () => {
  const e = inicial();
  assert.equal(reduzirChat(e, { tipo: "seller", texto: "   " }), e);
  const r = aplicar(e, { tipo: "seller", texto: "oi" }, { tipo: "inicio" });
  assert.equal(respondendo(r), true);
  assert.equal(reduzirChat(r, { tipo: "seller", texto: "outra" }), r);
});

test("deltas acumulam frases e não anunciam nada; fim anuncia a resposta completa (Req 13.3)", () => {
  let e = aplicar(inicial(), { tipo: "seller", texto: "Por que o frete pesa?" }, { tipo: "inicio" });
  assert.equal(e.mensagens.at(-1).status, "digitando");
  e = aplicar(e, { tipo: "delta", texto: "O frete pesa sobre o preço." }, { tipo: "delta", texto: "Ele equivale a 18% do valor." });
  assert.equal(e.mensagens.at(-1).texto, "O frete pesa sobre o preço. Ele equivale a 18% do valor.");
  assert.equal(e.anuncio.texto, "");
  e = reduzirChat(e, { tipo: "fim", texto_final: "O frete pesa sobre o preço. Ele equivale a 18% do valor.", substituido: false, cards: [] });
  assert.equal(e.mensagens.at(-1).status, "pronta");
  assert.equal(e.anuncio.texto, "Amigão respondeu: O frete pesa sobre o preço. Ele equivale a 18% do valor.");
  assert.equal(respondendo(e), false);
});

test("substituido = true troca o texto pelo texto_final e anuncia a troca (Req 23.5)", () => {
  const e = aplicar(inicial(), { tipo: "inicio" }, { tipo: "delta", texto: "Frase aprovada." }, { tipo: "fim", texto_final: "Texto padrão do Amigão.", substituido: true, cards: [] });
  assert.equal(e.mensagens.at(-1).texto, "Texto padrão do Amigão.");
  assert.equal(e.mensagens.at(-1).status, "substituida");
  assert.equal(e.anuncio.texto, CHAT.anuncio_substituido("Texto padrão do Amigão."));
});

test("texto_final vale mesmo sem substituição, e fim sem início abre a resposta", () => {
  const e = aplicar(inicial(), { tipo: "fim", texto_final: "Só o final.", substituido: false, cards: [CARD_API] });
  assert.equal(e.mensagens.length, 1);
  assert.equal(e.mensagens[0].texto, "Só o final.");
  assert.match(e.anuncio.texto, /A resposta traz 1 resultado\.$/);
});

test("erro no meio do stream mostra a mensagem e libera um novo envio", () => {
  const e = aplicar(inicial(), { tipo: "inicio" }, { tipo: "delta", texto: "Começo." }, { tipo: "erro" });
  assert.equal(e.mensagens.at(-1).status, "erro");
  assert.equal(e.mensagens.at(-1).texto, CHAT.interrompida);
  assert.equal(e.anuncio.texto, CHAT.interrompida);
  assert.equal(respondendo(e), false);
});

test("limpar volta à conversa vazia", () => {
  const e = aplicar(inicial(), { tipo: "seller", texto: "oi" }, { tipo: "limpar" });
  assert.deepEqual(e.mensagens, []);
});

test("juntarFrases só insere espaço entre frases", () => {
  assert.equal(juntarFrases("", "A."), "A.");
  assert.equal(juntarFrases("A.", "B."), "A. B.");
  assert.equal(juntarFrases("A. ", "B."), "A. B.");
});

// ---- Aparência (nós) ----
test("histórico rolável é group focável e o indicador diz 'Escrevendo a resposta…' (Req FE 13.2, 13.6)", () => {
  const h = html(aplicar(inicial(), { tipo: "inicio" }));
  assert.match(h, /class="chat__rolagem" role="group" tabindex="0"/);
  assert.ok(h.includes("Escrevendo a resposta…"));
});
test("conversa vazia mostra no máximo 4 chips de sugestão (Req 13.4)", () => {
  const h = html(inicial(), ["a?", "b?", "c?", "d?", "e?", "f?"]);
  assert.equal((h.match(/data-sugestao=/g) ?? []).length, MAX_SUGESTOES);
  assert.match(h, /role="group" aria-label="Sugestões de pergunta"/);
  assert.ok(h.includes(CHAT.vazio));
  assert.ok(!h.includes('data-sugestao="e?"'));
});

test("bolha do seller à direita e do agente com nome e ícone (Req 13.1, 13.2)", () => {
  const e = aplicar(inicial(), { tipo: "seller", texto: "Qual preço?" }, { tipo: "fim", texto_final: "Use R$ 92,50.", substituido: false, cards: [] });
  const h = html(e);
  assert.match(h, /<li class="chat__mensagem chat__mensagem--seller"[^>]*><span class="so-leitor-de-tela">Você: <\/span><p class="chat__bolha">Qual preço\?<\/p>/);
  assert.match(h, /chat__mensagem--agente[^>]*data-status="pronta"/);
  assert.match(h, /<span class="agente-id" data-agente="amigao"><svg[^>]*><use href="icons\/sprite.svg#tag"><\/use><\/svg><span>Amigão<\/span>/);
});

test("indicador de digitação só com resposta em andamento, e a lista não é região dinâmica (Req 13.3)", () => {
  const digitando = html(aplicar(inicial(), { tipo: "inicio" }));
  assert.match(digitando, /data-chat-digitando/);
  assert.match(digitando, /aria-busy="true"/);
  assert.ok(digitando.includes(CHAT.digitando));
  assert.doesNotMatch(digitando, /<ol[^>]*aria-live/);
  assert.doesNotMatch(digitando, /role="log"/);
  assert.match(digitando, /role="status" aria-live="polite" aria-atomic="true"/);
  const pronta = html(aplicar(inicial(), { tipo: "inicio" }, { tipo: "fim", texto_final: "Ok.", substituido: false, cards: [] }));
  assert.doesNotMatch(pronta, /data-chat-digitando|aria-busy/);
});

test("resposta substituída mostra o texto final e o selo de texto padrão", () => {
  const h = html(aplicar(inicial(), { tipo: "inicio" }, { tipo: "delta", texto: "Frase reprovada depois." }, { tipo: "fim", texto_final: "Texto padrão.", substituido: true, cards: [] }));
  assert.ok(h.includes("Texto padrão."));
  assert.ok(!h.includes("Frase reprovada depois."));
  assert.ok(h.includes(SELOS.texto_padrao));
});

test("Cards da resposta usam o mesmo componente de Card (Req 13.5)", () => {
  const e = aplicar(inicial(), { tipo: "fim", texto_final: "Veja a análise.", substituido: false, cards: [CARD_API] });
  const h = paraHtml(conteudoDaConversa(e, { desenharCard }));
  assert.match(h, /chat__mensagem--com-cards/);
  assert.ok(h.includes(paraHtml(desenharCard(CARD_API))));
  assert.throws(() => chat({ estado: e }), TypeError);
});

test("campo de mensagem com rótulo, fora da área rolável (Req 13.6)", () => {
  const h = html(inicial());
  assert.match(h, /<label class="so-leitor-de-tela" for="t-mensagem">Sua mensagem<\/label><input class="chat__entrada" id="t-mensagem"/);
  assert.match(h, /<\/div><div class="so-leitor-de-tela" role="status"[^>]*><\/div><form class="chat__formulario"/);
  assert.match(h, /<button class="botao botao--primario" type="submit" data-chat-enviar>/);
  assert.match(html(aplicar(inicial(), { tipo: "inicio" })), /type="submit" disabled data-chat-enviar/);
});

test("texto vindo da API não vira marcação", () => {
  const h = html(aplicar(inicial(), { tipo: "seller", texto: "<img src=x onerror=alert(1)>" }, { tipo: "fim", texto_final: "<b>negrito</b>", substituido: false, cards: [] }));
  assert.ok(!h.includes("<img") && !h.includes("<b>"));
  assert.ok(h.includes("&lt;img") && h.includes("&lt;b&gt;negrito&lt;/b&gt;"));
});

// ---- Controlador no DOM ----
test("enviar pelo formulário: limpa o campo, mantém o foco e chama aoEnviar", () => {
  const { q, doc, enviados, submeter, lista } = montarChat();
  submeter("  Qual preço devo usar?  ");
  assert.deepEqual(enviados, ["Qual preço devo usar?"]);
  assert.equal(q("input").value, "");
  assert.equal(doc.activeElement, q("input"));
  assert.equal(lista().children.length, 1);
  assert.equal(q("[data-chat-vazio]"), null);
  submeter("   ");
  assert.equal(enviados.length, 1);
});

test("chip de sugestão envia a pergunta (Req 13.4)", () => {
  const { q, enviados, lista } = montarChat();
  const chip = q("[data-sugestao]");
  q("[data-chat-rolagem]").ouvintes.click({ target: chip });
  assert.deepEqual(enviados, ["qual preço devo usar?"]);
  assert.equal(lista().children.length, 1);
});

test("stream no DOM: anúncio só no fim, botão bloqueado durante a resposta (Req 13.3)", () => {
  const { c, q, anuncio, lista, submeter } = montarChat();
  submeter("Por que o frete pesa?");
  c.iniciarResposta();
  assert.equal(q("[data-chat-enviar]").disabled, true);
  c.aplicarDelta("O frete pesa sobre o preço.");
  c.aplicarDelta("Ele equivale a 18% do valor.");
  assert.equal(anuncio(), "");
  assert.match(lista().children[1].textContent, /O frete pesa sobre o preço\. Ele equivale a 18% do valor\./);
  submeter("outra pergunta");
  assert.equal(lista().children.length, 2);
  c.finalizar({ texto_final: "O frete pesa sobre o preço. Ele equivale a 18% do valor.", substituido: false, cards: [] });
  assert.equal(anuncio(), "Amigão respondeu: O frete pesa sobre o preço. Ele equivale a 18% do valor.");
  assert.equal(q("[data-chat-enviar]").disabled, false);
  assert.equal(q("[data-chat-rolagem]").scrollTop, 1000);
});

test("substituído no DOM: a bolha troca para o texto_final e a troca é anunciada (Req 23.5)", () => {
  const { c, lista, anuncio } = montarChat();
  c.enviar("Como calculou?");
  c.iniciarResposta();
  c.aplicarDelta("Frase aprovada.");
  c.finalizar({ texto_final: "Texto padrão do Amigão.", substituido: true, cards: [] });
  const bolha = lista().children[1];
  assert.equal(bolha.getAttribute("data-status"), "substituida");
  assert.ok(bolha.textContent.includes("Texto padrão do Amigão."));
  assert.ok(!bolha.textContent.includes("Frase aprovada."));
  assert.equal(anuncio(), CHAT.anuncio_substituido("Texto padrão do Amigão."));
});

test("só a mensagem que mudou é redesenhada", () => {
  const { c, lista } = montarChat();
  c.enviar("Primeira?");
  const primeira = lista().children[0];
  c.iniciarResposta();
  c.aplicarDelta("Resposta.");
  assert.equal(lista().children[0], primeira);
});

test("com Card, a resposta desenha o Card na conversa; limpar volta às sugestões", () => {
  const { c, q, lista } = montarChat();
  c.enviar("Qual preço?");
  c.finalizar({ texto_final: "Veja a análise.", substituido: false, cards: [CARD_API] });
  assert.ok(lista().children[1].querySelector("[data-agente]"));
  assert.ok(lista().children[1].querySelectorAll("article").length === 1);
  c.limpar();
  assert.ok(q("[data-chat-vazio]"));
  assert.equal(q("[data-chat-anuncio]").textContent, "");
});

test("desligar remove os ouvintes", () => {
  const { c, q } = montarChat();
  c.desligar();
  assert.equal(q("[data-chat-formulario]").ouvintes.submit, undefined);
  assert.equal(q("[data-chat-rolagem]").ouvintes.click, undefined);
});
