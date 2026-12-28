// DOM mínimo para montar o Painel inteiro em Node, sem navegador (tarefa principal 23.7). Cobre só o que
// `app.js`, `components/` e `views/` usam: árvore de elementos e texto, atributos, `dataset`, `classList`, valor de
// campos, foco, eventos com propagação até a janela, `location.hash` com `hashchange` e um motor de seletores com
// tag, `#id`, `.classe`, `[atributo]`, `[atributo=valor]`, `:not()`, `:is()`, descendente, `>` e listas com vírgula.
// Não há layout: `getBoundingClientRect` devolve zeros e só `hidden` e `display` não contam como "visível".
// O comportamento em navegador real continua nos scripts `axe/*-navegador.mjs`.

const camelParaKebab = (s) => s.replace(/[A-Z]/g, (m) => `-${m.toLowerCase()}`);
const kebabParaCamel = (s) => s.replace(/-([a-z])/g, (_, c) => c.toUpperCase());

// ---- Seletores ----

function dividir(texto, separador) {
  const partes = [];
  let nivel = 0;
  let aspas = null;
  let atual = "";
  for (const c of texto) {
    if (aspas) {
      if (c === aspas) aspas = null;
    } else if (c === '"' || c === "'") aspas = c;
    else if (c === "(" || c === "[") nivel++;
    else if (c === ")" || c === "]") nivel--;
    else if (c === separador && nivel === 0) {
      partes.push(atual);
      atual = "";
      continue;
    }
    atual += c;
  }
  partes.push(atual);
  return partes.map((p) => p.trim()).filter((p) => p !== "");
}

/** `a > b c` vira `[{composto:"a"}, {comb:">", composto:"b"}, {comb:" ", composto:"c"}]`. */
function partesComplexas(sel) {
  const saida = [];
  let nivel = 0;
  let aspas = null;
  let atual = "";
  let comb = null;
  const fechar = () => {
    if (atual.trim()) {
      saida.push({ comb: saida.length ? (comb ?? " ") : null, composto: atual.trim() });
      comb = null;
    }
    atual = "";
  };
  for (const c of sel) {
    if (aspas) {
      atual += c;
      if (c === aspas) aspas = null;
      continue;
    }
    if (c === '"' || c === "'") aspas = c;
    if (c === "(" || c === "[") nivel++;
    if (c === ")" || c === "]") nivel--;
    if (nivel === 0 && (c === " " || c === ">")) {
      fechar();
      if (c === ">") comb = ">";
      continue;
    }
    atual += c;
  }
  fechar();
  return saida;
}

function testarComposto(el, composto) {
  let i = 0;
  const m = /^(\*|[a-zA-Z][a-zA-Z0-9-]*)/.exec(composto);
  if (m) {
    if (m[1] !== "*" && el.tagName !== m[1].toUpperCase()) return false;
    i = m[1].length;
  }
  while (i < composto.length) {
    const resto = composto.slice(i);
    let r;
    if ((r = /^#([\w-]+)/.exec(resto))) {
      if (el.getAttribute("id") !== r[1]) return false;
    } else if ((r = /^\.([\w-]+)/.exec(resto))) {
      if (!el.classList.contains(r[1])) return false;
    } else if ((r = /^\[\s*([\w-]+)\s*(?:([~^$*|]?=)\s*(?:"([^"]*)"|'([^']*)'|([^\]\s]+)))?\s*\]/.exec(resto))) {
      const valor = el.getAttribute(r[1]);
      if (valor === null) return false;
      const esperado = r[3] ?? r[4] ?? r[5];
      if (r[2] === "=" && valor !== esperado) return false;
      if (r[2] === "^=" && !valor.startsWith(esperado)) return false;
      if (r[2] === "~=" && !valor.split(/\s+/).includes(esperado)) return false;
      if (r[2] === "*=" && !valor.includes(esperado)) return false;
    } else if ((r = /^:(not|is|where)\(/.exec(resto))) {
      let nivel = 1;
      let j = r[0].length;
      while (nivel > 0 && j < resto.length) {
        if (resto[j] === "(") nivel++;
        if (resto[j] === ")") nivel--;
        j++;
      }
      const dentro = resto.slice(r[0].length, j - 1);
      const casa = combina(el, dentro);
      if (r[1] === "not" ? casa : !casa) return false;
      i += j;
      continue;
    } else throw new SyntaxError(`dom-minimo: seletor não suportado: "${composto}"`);
    i += r[0].length;
  }
  return true;
}

function testarComplexo(el, partes, k = partes.length - 1) {
  if (!testarComposto(el, partes[k].composto)) return false;
  if (k === 0) return true;
  const comb = partes[k].comb;
  let pai = el.parentElement;
  if (comb === ">") return pai ? testarComplexo(pai, partes, k - 1) : false;
  while (pai) {
    if (testarComplexo(pai, partes, k - 1)) return true;
    pai = pai.parentElement;
  }
  return false;
}

export function combina(el, seletor) {
  return dividir(seletor, ",").some((s) => testarComplexo(el, partesComplexas(s)));
}

// ---- Nós ----

class Evento {
  constructor(type, opcoes = {}) {
    Object.assign(this, { bubbles: true, cancelable: true, ...opcoes, type, defaultPrevented: false, parado: false, target: null, currentTarget: null });
  }
  preventDefault() {
    this.defaultPrevented = true;
  }
  stopPropagation() {
    this.parado = true;
  }
  stopImmediatePropagation() {
    this.parado = true;
  }
}

class Alvo {
  constructor() {
    this._ouvintes = new Map();
  }
  addEventListener(tipo, fn) {
    if (!fn) return;
    if (!this._ouvintes.has(tipo)) this._ouvintes.set(tipo, []);
    if (!this._ouvintes.get(tipo).includes(fn)) this._ouvintes.get(tipo).push(fn);
  }
  removeEventListener(tipo, fn) {
    const lista = this._ouvintes.get(tipo);
    if (lista) this._ouvintes.set(tipo, lista.filter((f) => f !== fn));
  }
  _chamar(ev) {
    ev.currentTarget = this;
    for (const fn of [...(this._ouvintes.get(ev.type) ?? [])]) {
      typeof fn === "function" ? fn.call(this, ev) : fn.handleEvent(ev);
    }
  }
  /** Caminho de propagação: o próprio alvo e os ancestrais, até o documento e a janela. */
  _caminho() {
    return [this];
  }
  dispatchEvent(ev) {
    ev.target = this;
    for (const alvo of this._caminho()) {
      alvo._chamar(ev);
      if (ev.parado || !ev.bubbles) break;
    }
    return !ev.defaultPrevented;
  }
}

class No extends Alvo {
  constructor(doc) {
    super();
    this.ownerDocument = doc;
    this.parentNode = null;
    this.childNodes = [];
  }
  get parentElement() {
    return this.parentNode instanceof Elemento ? this.parentNode : null;
  }
  get isConnected() {
    let n = this;
    while (n.parentNode) n = n.parentNode;
    return n === this.ownerDocument;
  }
  _caminho() {
    const c = [];
    for (let n = this; n; n = n.parentNode) c.push(n);
    if (c.at(-1) === this.ownerDocument && this.ownerDocument.defaultView) c.push(this.ownerDocument.defaultView);
    return c;
  }
  get textContent() {
    return this.childNodes.map((n) => n.textContent).join("");
  }
  set textContent(t) {
    this.replaceChildren(...(t === "" || t === null || t === undefined ? [] : [this.ownerDocument.createTextNode(String(t))]));
  }
  appendChild(n) {
    return this.insertBefore(n, null);
  }
  insertBefore(n, ref) {
    n.parentNode?.removeChild(n);
    const i = ref ? this.childNodes.indexOf(ref) : -1;
    if (i < 0) this.childNodes.push(n);
    else this.childNodes.splice(i, 0, n);
    n.parentNode = this;
    return n;
  }
  removeChild(n) {
    const i = this.childNodes.indexOf(n);
    if (i >= 0) this.childNodes.splice(i, 1);
    n.parentNode = null;
    const doc = this.ownerDocument;
    if (doc && doc._ativo && (doc._ativo === n || n.contains?.(doc._ativo))) doc._ativo = null;
    return n;
  }
  append(...nos) {
    for (const n of nos) this.appendChild(typeof n === "string" ? this.ownerDocument.createTextNode(n) : n);
  }
  prepend(...nos) {
    const primeiro = this.childNodes[0] ?? null;
    for (const n of nos) this.insertBefore(typeof n === "string" ? this.ownerDocument.createTextNode(n) : n, primeiro);
  }
  replaceChildren(...nos) {
    for (const n of [...this.childNodes]) this.removeChild(n);
    this.append(...nos);
  }
  remove() {
    this.parentNode?.removeChild(this);
  }
  replaceWith(...nos) {
    const pai = this.parentNode;
    if (!pai) return;
    for (const n of nos) pai.insertBefore(typeof n === "string" ? this.ownerDocument.createTextNode(n) : n, this);
    pai.removeChild(this);
  }
  contains(n) {
    for (let x = n; x; x = x.parentNode) if (x === this) return true;
    return false;
  }
  get children() {
    return this.childNodes.filter((n) => n instanceof Elemento);
  }
  get firstElementChild() {
    return this.children[0] ?? null;
  }
  get lastElementChild() {
    return this.children.at(-1) ?? null;
  }
  get firstChild() {
    return this.childNodes[0] ?? null;
  }
  *_descendentes() {
    for (const n of this.childNodes) {
      if (n instanceof Elemento) {
        yield n;
        yield* n._descendentes();
      }
    }
  }
  querySelectorAll(sel) {
    return [...this._descendentes()].filter((e) => combina(e, sel));
  }
  querySelector(sel) {
    for (const e of this._descendentes()) if (combina(e, sel)) return e;
    return null;
  }
}

class Texto extends No {
  constructor(doc, dado) {
    super(doc);
    this.nodeType = 3;
    this.data = String(dado);
  }
  get textContent() {
    return this.data;
  }
  set textContent(t) {
    this.data = String(t);
  }
}

const CAMPOS = new Set(["INPUT", "TEXTAREA", "SELECT"]);

class Elemento extends No {
  constructor(doc, tag) {
    super(doc);
    this.nodeType = 1;
    this.tagName = tag.toUpperCase();
    this._attrs = new Map();
    this._valor = null;
    this._marcado = null;
    this.style = { setProperty() {}, removeProperty() {}, getPropertyValue: () => "" };
    const el = this;
    this.dataset = new Proxy(
      {},
      {
        get: (_, k) => (typeof k === "string" ? (el.getAttribute(`data-${camelParaKebab(k)}`) ?? undefined) : undefined),
        set: (_, k, v) => (el.setAttribute(`data-${camelParaKebab(k)}`, v), true),
        deleteProperty: (_, k) => (el.removeAttribute(`data-${camelParaKebab(k)}`), true),
        has: (_, k) => el.hasAttribute(`data-${camelParaKebab(k)}`),
        ownKeys: () => [...el._attrs.keys()].filter((a) => a.startsWith("data-")).map((a) => kebabParaCamel(a.slice(5))),
        getOwnPropertyDescriptor: (_, k) => (el.hasAttribute(`data-${camelParaKebab(k)}`) ? { enumerable: true, configurable: true, value: el.getAttribute(`data-${camelParaKebab(k)}`) } : undefined),
      },
    );
    this.classList = {
      contains: (c) => (el.getAttribute("class") ?? "").split(/\s+/).includes(c),
      add: (...cs) => el.setAttribute("class", [...new Set([...(el.getAttribute("class") ?? "").split(/\s+/).filter(Boolean), ...cs])].join(" ")),
      remove: (...cs) =>
        el.setAttribute(
          "class",
          (el.getAttribute("class") ?? "")
            .split(/\s+/)
            .filter((c) => c && !cs.includes(c))
            .join(" "),
        ),
      toggle: (c, forcar) => {
        const ter = forcar === undefined ? !el.classList.contains(c) : Boolean(forcar);
        ter ? el.classList.add(c) : el.classList.remove(c);
        return ter;
      },
    };
  }
  get nodeName() {
    return this.tagName;
  }
  get localName() {
    return this.tagName.toLowerCase();
  }
  getAttribute(n) {
    return this._attrs.has(n) ? this._attrs.get(n) : null;
  }
  setAttribute(n, v) {
    this._attrs.set(n, String(v));
  }
  removeAttribute(n) {
    this._attrs.delete(n);
  }
  hasAttribute(n) {
    return this._attrs.has(n);
  }
  toggleAttribute(n, forcar) {
    const ter = forcar === undefined ? !this.hasAttribute(n) : Boolean(forcar);
    ter ? this.setAttribute(n, "") : this.removeAttribute(n);
    return ter;
  }
  getAttributeNames() {
    return [...this._attrs.keys()];
  }
  get id() {
    return this.getAttribute("id") ?? "";
  }
  set id(v) {
    this.setAttribute("id", v);
  }
  get className() {
    return this.getAttribute("class") ?? "";
  }
  get name() {
    return this.getAttribute("name") ?? "";
  }
  get type() {
    return this.getAttribute("type") ?? (this.tagName === "BUTTON" ? "submit" : this.tagName === "INPUT" ? "text" : "");
  }
  get href() {
    return this.getAttribute("href") ?? "";
  }
  get tabIndex() {
    return Number(this.getAttribute("tabindex") ?? -1);
  }
  get title() {
    return this.getAttribute("title") ?? "";
  }
  get labels() {
    const id = this.getAttribute("id");
    const doc = this.ownerDocument;
    return [...(id ? doc.querySelectorAll(`label[for="${id}"]`) : []), ...[this.closest("label")].filter(Boolean)];
  }
  _booleano(n, v) {
    v ? this.setAttribute(n, "") : this.removeAttribute(n);
  }
  get hidden() {
    return this.hasAttribute("hidden");
  }
  set hidden(v) {
    this._booleano("hidden", v);
  }
  get disabled() {
    return this.hasAttribute("disabled");
  }
  set disabled(v) {
    this._booleano("disabled", v);
  }
  get checked() {
    return this._marcado ?? this.hasAttribute("checked");
  }
  set checked(v) {
    this._marcado = Boolean(v);
  }
  get selected() {
    return this.hasAttribute("selected");
  }
  set selected(v) {
    this._booleano("selected", v);
  }
  get options() {
    return this.querySelectorAll("option");
  }
  get value() {
    if (this.tagName === "SELECT") {
      const ops = this.options;
      const sel = this._valor !== null ? ops.find((o) => o.value === this._valor) : (ops.find((o) => o.selected) ?? ops[0]);
      return sel ? sel.value : "";
    }
    if (this.tagName === "OPTION") return this.getAttribute("value") ?? this.textContent;
    if (this._valor !== null) return this._valor;
    if (this.tagName === "TEXTAREA") return this.textContent;
    return this.getAttribute("value") ?? (this.type === "checkbox" || this.type === "radio" ? "on" : "");
  }
  set value(v) {
    this._valor = String(v);
  }
  get elements() {
    return this.querySelectorAll("input, select, textarea, button");
  }
  get form() {
    return this.closest("form");
  }
  closest(sel) {
    for (let n = this; n instanceof Elemento; n = n.parentNode) if (combina(n, sel)) return n;
    return null;
  }
  matches(sel) {
    return combina(this, sel);
  }
  focus() {
    if (!this.isConnected) return;
    this.ownerDocument._ativo = this;
  }
  blur() {
    if (this.ownerDocument._ativo === this) this.ownerDocument._ativo = null;
  }
  click() {
    if (this.disabled && (this.tagName === "BUTTON" || CAMPOS.has(this.tagName))) return;
    if (this.tagName === "INPUT" && (this.type === "checkbox" || this.type === "radio")) this.checked = this.type === "radio" ? true : !this.checked;
    const ev = new Evento("click");
    const seguir = this.dispatchEvent(ev);
    if (!seguir) return;
    // Ação padrão do navegador: link de rota troca o hash; botão de envio envia o formulário.
    const link = this.closest("a[href]");
    const href = link?.getAttribute("href") ?? "";
    if (href.startsWith("#")) this.ownerDocument.defaultView.location.hash = href;
    else if (this.closest("button")?.type === "submit") this.closest("form")?.dispatchEvent(new Evento("submit"));
  }
  getBoundingClientRect() {
    return { top: 0, bottom: 0, left: 0, right: 0, width: 0, height: 0, x: 0, y: 0 };
  }
  getClientRects() {
    for (let n = this; n instanceof Elemento; n = n.parentNode) if (n.hidden) return [];
    return [this.getBoundingClientRect()];
  }
  scrollIntoView() {}
  scrollTo() {}
}

class Documento extends No {
  constructor() {
    super(null);
    this.ownerDocument = this;
    this.nodeType = 9;
    this.title = "";
    this._ativo = null;
    this.documentElement = this.createElement("html");
    this.documentElement.setAttribute("lang", "pt-BR");
    this.head = this.createElement("head");
    this.body = this.createElement("body");
    this.appendChild(this.documentElement);
    this.documentElement.appendChild(this.head);
    this.documentElement.appendChild(this.body);
    this.defaultView = null;
  }
  get isConnected() {
    return true;
  }
  get activeElement() {
    return this._ativo && this._ativo.isConnected ? this._ativo : this.body;
  }
  createElement(tag) {
    return new Elemento(this, tag);
  }
  createElementNS(_ns, tag) {
    return new Elemento(this, tag);
  }
  createTextNode(t) {
    return new Texto(this, t);
  }
  getElementById(id) {
    return this.querySelector(`[id="${id}"]`);
  }
  _caminho() {
    return [this, this.defaultView].filter(Boolean);
  }
}

class Armazenamento {
  constructor() {
    this._m = new Map();
  }
  getItem(k) {
    return this._m.has(k) ? this._m.get(k) : null;
  }
  setItem(k, v) {
    this._m.set(k, String(v));
  }
  removeItem(k) {
    this._m.delete(k);
  }
}

class Janela extends Alvo {
  constructor(doc, { largura, hash }) {
    super();
    this.document = doc;
    this.innerWidth = largura;
    this.innerHeight = 900;
    this.sessionStorage = new Armazenamento();
    const janela = this;
    let atual = hash;
    this.location = {
      get hash() {
        return atual;
      },
      set hash(v) {
        const novo = v === "" || String(v).startsWith("#") ? String(v) : `#${v}`;
        if (novo === atual) return;
        atual = novo;
        // Como no navegador, o `hashchange` chega depois, numa tarefa nova.
        setTimeout(() => janela.dispatchEvent(new Evento("hashchange", { bubbles: false })), 0);
      },
      search: "",
      pathname: "/index.html",
    };
    this.history = {
      replaceState: (_estado, _titulo, url) => {
        const i = String(url).indexOf("#");
        if (i >= 0) atual = String(url).slice(i);
      },
      pushState() {},
    };
  }
  matchMedia(consulta) {
    // Movimento reduzido ligado: sem animação nos testes.
    return { matches: /reduce/.test(consulta), media: consulta, addEventListener() {}, removeEventListener() {} };
  }
  /** Muda a largura e avisa como o navegador (`resize`). */
  redimensionar(largura) {
    this.innerWidth = largura;
    this.dispatchEvent(new Evento("resize", { bubbles: false }));
  }
}

/** Documento novo, com janela de `largura` px e o hash inicial. */
export function criarDocumento({ largura = 1280, hash = "#/inicio" } = {}) {
  const doc = new Documento();
  doc.defaultView = new Janela(doc, { largura, hash });
  return doc;
}

/** Dispara um evento qualquer (`change`, `input`, `keydown` ...) em `alvo`. */
export function disparar(alvo, tipo, extras = {}) {
  return alvo.dispatchEvent(new Evento(tipo, extras));
}
