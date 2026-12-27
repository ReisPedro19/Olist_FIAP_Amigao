/**
 * Descrição de elementos como dados puros, usada pelos componentes (FE Req 21.4).
 *
 * Um nó é `{ tag, attrs, filhos }`. `montar` cria o DOM real e `paraHtml` gera HTML
 * escapado (testes e página de amostra do axe). Os dois só criam texto com
 * `createTextNode` ou escape, nunca com `innerHTML`: textos que vêm da API (por
 * exemplo o nome do perfil de fallback) não viram marcação.
 *
 * Atributos: `true` grava o atributo sem valor, `false`, `null` e `undefined` omitem.
 * `class` aceita texto ou lista. Filhos `null` e `false` são ignorados.
 */

const NS_SVG = "http://www.w3.org/2000/svg";
const TAGS_SVG = new Set(["svg", "use", "rect"]);
/**
 * Caminho do sprite. No navegador sai do endereço deste módulo, para funcionar na raiz
 * do Painel e nas páginas de `amostras/` (achado A2 da fe 5.1). Fora do navegador
 * (testes e `gerar-amostra.mjs`) fica relativo à raiz do protótipo.
 */
export const CAMINHO_SPRITE =
  typeof document === "undefined" ? "icons/sprite.svg" : new URL("../icons/sprite.svg", import.meta.url).pathname;

export function el(tag, attrs = {}, ...filhos) {
  return { tag, attrs, filhos: filhos.flat().filter((f) => f !== null && f !== false && f !== undefined) };
}

function normalizar(attrs) {
  const saida = [];
  for (const [nome, valor] of Object.entries(attrs)) {
    if (valor === false || valor === null || valor === undefined) continue;
    const texto = Array.isArray(valor) ? valor.filter(Boolean).join(" ") : valor;
    if (texto === "") continue;
    saida.push([nome, texto === true ? "" : String(texto)]);
  }
  return saida;
}

/**
 * Ícone do sprite local (icons/README.md). Decorativo por padrão: `aria-hidden` e
 * `focusable="false"`, porque o texto ao lado já diz tudo (FE Req 15.3, 2.7).
 */
export function icone(nome, { tamanho = 16, classe = "", sprite = CAMINHO_SPRITE } = {}) {
  return el(
    "svg",
    { class: ["icone", classe], width: tamanho, height: tamanho, "aria-hidden": "true", focusable: "false" },
    el("use", { href: `${sprite}#${nome}` }),
  );
}

/** Texto só para tecnologias assistivas (`.so-leitor-de-tela`, de theme/base.css). */
export const soLeitor = (texto) => el("span", { class: "so-leitor-de-tela" }, texto);

export function montar(doc, no) {
  if (typeof no === "string") return doc.createTextNode(no);
  const elemento = TAGS_SVG.has(no.tag) ? doc.createElementNS(NS_SVG, no.tag) : doc.createElement(no.tag);
  for (const [nome, valor] of normalizar(no.attrs)) elemento.setAttribute(nome, valor);
  for (const filho of no.filhos) elemento.appendChild(montar(doc, filho));
  return elemento;
}

const escapar = (texto) =>
  String(texto).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

export function paraHtml(no) {
  if (typeof no === "string") return escapar(no);
  const attrs = normalizar(no.attrs)
    .map(([nome, valor]) => (valor === "" ? ` ${nome}` : ` ${nome}="${escapar(valor)}"`))
    .join("");
  return `<${no.tag}${attrs}>${no.filhos.map(paraHtml).join("")}</${no.tag}>`;
}
