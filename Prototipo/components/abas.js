/**
 * Abas (padrão "tabs" do WAI-ARIA Authoring Practices), usadas no Log/Auditoria (tarefa principal 22.3).
 *
 * Marcação: `role="tablist"` nomeado, cada aba é um `<button role="tab">` com `aria-selected`, `aria-controls`
 * e `tabindex` móvel (só a aba ativa entra na ordem do Tab). Cada painel é `role="tabpanel"`, nomeado pela
 * aba (`aria-labelledby`), focável (`tabindex="0"`) e escondido com `hidden` quando não está ativo.
 *
 * Teclado: setas esquerda e direita andam entre as abas (com volta ao início), Home e End vão à primeira e à
 * última. A aba recebe o foco e é ativada na hora (ativação automática): o conteúdo de cada painel é leve ou
 * mostra o estado "carregando" enquanto a API responde.
 *
 * O estilo fica em components/sinais.css (`.abas__*`), criado com a aba "Análise humana" (fe 4.3).
 * Texto vira nó de texto (lib/elemento.js).
 */
import { el } from "../lib/elemento.js";

/**
 * @param {object} o
 * @param {string} o.id prefixo dos ids (`<id>-aba-<chave>` e `<id>-painel-<chave>`)
 * @param {string} o.rotulo nome acessível da lista de abas
 * @param {Array<{chave:string, rotulo:string, conteudo?:object}>} o.itens na ordem de exibição
 * @param {string} [o.selecionada] chave da aba ativa (padrão: a primeira)
 */
export function abas({ id, rotulo, itens = [], selecionada } = {}) {
  if (!id || !rotulo) throw new TypeError("abas: informe `id` e `rotulo`.");
  if (!Array.isArray(itens) || itens.length === 0) throw new TypeError("abas: informe `itens`.");
  const chaves = itens.map((i) => i.chave);
  if (new Set(chaves).size !== chaves.length) throw new RangeError("abas: `itens` com chave repetida.");
  const ativa = chaves.includes(selecionada) ? selecionada : chaves[0];
  return el(
    "div",
    { class: "abas", id, "data-abas": true },
    el(
      "div",
      { class: "abas__lista", role: "tablist", "aria-label": rotulo },
      itens.map((i) =>
        el(
          "button",
          { class: "abas__aba", type: "button", role: "tab", id: `${id}-aba-${i.chave}`, "aria-selected": String(i.chave === ativa), "aria-controls": `${id}-painel-${i.chave}`, tabindex: i.chave === ativa ? "0" : "-1", "data-aba": i.chave },
          i.rotulo,
        ),
      ),
    ),
    itens.map((i) => el("div", { class: "abas__painel", role: "tabpanel", id: `${id}-painel-${i.chave}`, "aria-labelledby": `${id}-aba-${i.chave}`, hidden: i.chave !== ativa, tabindex: "0", "data-painel": i.chave }, i.conteudo ?? [])),
  );
}

/** Ativa a aba `alvo` dentro de `raiz`. Devolve a aba ativada. */
export function ativarAba(raiz, alvo) {
  const abasDaRaiz = [...raiz.querySelectorAll('[role="tab"]')];
  for (const a of abasDaRaiz) {
    const ativa = a === alvo;
    a.setAttribute("aria-selected", String(ativa));
    a.setAttribute("tabindex", ativa ? "0" : "-1");
    const painel = raiz.querySelector(`#${a.getAttribute("aria-controls")}`);
    if (painel) {
      if (ativa) painel.removeAttribute("hidden");
      else painel.setAttribute("hidden", "");
    }
  }
  return alvo;
}

/** Próxima aba para uma tecla de navegação, ou `null` se a tecla não navega. Função pura. */
export function abaPorTecla(tecla, indiceAtual, total) {
  if (total <= 0) return null;
  if (tecla === "ArrowRight") return (indiceAtual + 1) % total;
  if (tecla === "ArrowLeft") return (indiceAtual - 1 + total) % total;
  if (tecla === "Home") return 0;
  if (tecla === "End") return total - 1;
  return null;
}

/**
 * Liga clique e teclado das abas dentro de `raiz`. `aoAtivar(chave, aba)` roda a cada troca de aba (a tela
 * carrega o painel na primeira vez). Clicar na aba que já está ativa não chama `aoAtivar`. Devolve a função que desliga.
 */
export function ligarAbas(raiz, { aoAtivar } = {}) {
  const ativar = (aba) => {
    const mudou = aba.getAttribute("aria-selected") !== "true";
    ativarAba(raiz, aba);
    if (mudou) aoAtivar?.(aba.getAttribute("data-aba"), aba);
  };
  const aoClicar = (ev) => {
    const aba = ev.target?.closest?.('[role="tab"]');
    if (aba && raiz.contains(aba)) ativar(aba);
  };
  const aoTeclar = (ev) => {
    const aba = ev.target?.closest?.('[role="tab"]');
    if (!aba || !raiz.contains(aba)) return;
    const todas = [...raiz.querySelectorAll('[role="tab"]')];
    const proxima = abaPorTecla(ev.key, todas.indexOf(aba), todas.length);
    if (proxima === null) return;
    ev.preventDefault?.();
    ativar(todas[proxima]);
    todas[proxima].focus?.();
  };
  raiz.addEventListener("click", aoClicar);
  raiz.addEventListener("keydown", aoTeclar);
  return () => {
    raiz.removeEventListener("click", aoClicar);
    raiz.removeEventListener("keydown", aoTeclar);
  };
}
