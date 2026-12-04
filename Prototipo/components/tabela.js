/**
 * Tabela (FE Req 11.5, 11.6, tarefa fe 2.7).
 *
 * Marcação semântica de tabela: `caption`, `thead` com `th scope="col"`, a primeira coluna como
 * `th scope="row"` e colunas numéricas alinhadas à direita (`tabela__num`). O cabeçalho fica fixo durante
 * a rolagem (`position: sticky` dentro da região rolável, em tabela.css).
 *
 * Abaixo de 768 px cada linha vira um Card empilhado, com rótulo e valor em cada célula. Ao trocar
 * `display`, os navegadores perdem a semântica de tabela. Por isso cada elemento leva `role` explícito
 * (`table`, `row`, `columnheader`, `rowheader`, `cell`) e cada célula leva `data-rotulo`, o texto que o CSS
 * mostra antes do valor.
 *
 * O componente só mostra o que recebe. Os valores já chegam formatados da API ou de `lib/formatacao.js`.
 */
import { LISTA } from "../i18n/pt-BR.js";
import { el } from "../lib/elemento.js";
/**
 * @param {object} o
 * @param {string} o.id
 * @param {string} o.legenda texto do `caption` e nome da região rolável
 * @param {Array<{id:string, rotulo:string, numerica?:boolean}>} o.colunas a primeira é o identificador da linha
 * @param {Array<{id:string, celulas:Record<string,string|number|object>}>} o.linhas
 */
export function tabela({ id, legenda, colunas, linhas = [] } = {}) {
  if (!id || !legenda) throw new TypeError("tabela: informe `id` e `legenda`.");
  if (!Array.isArray(colunas) || colunas.length === 0) throw new TypeError("tabela: informe `colunas`.");
  const ids = colunas.map((c) => c.id);
  if (new Set(ids).size !== ids.length) throw new RangeError("tabela: `colunas` com id repetido.");
  const classeDa = (c) => (c.numerica ? "tabela__num" : undefined);
  return el(
    "div",
    { class: "tabela", id: `${id}-regiao`, role: "region", "aria-label": `${legenda} (${LISTA.tabela_rolavel})`, tabindex: "0" },
    el(
      "table",
      { class: "tabela__tabela", id, role: "table" },
      el("caption", { class: "tabela__legenda" }, legenda),
      el(
        "thead",
        { role: "rowgroup" },
        el("tr", { role: "row" }, colunas.map((c) => el("th", { scope: "col", role: "columnheader", class: classeDa(c) }, c.rotulo))),
      ),
      el(
        "tbody",
        { role: "rowgroup" },
        linhas.map((l) =>
          el(
            "tr",
            { role: "row", "data-linha": l.id },
            colunas.map((c, i) => {
              const bruto = l.celulas?.[c.id] ?? "";
              const valor = typeof bruto === "number" ? String(bruto) : bruto;
              return i === 0
                ? el("th", { scope: "row", role: "rowheader", "data-rotulo": c.rotulo, class: classeDa(c) }, valor)
                : el("td", { role: "cell", "data-rotulo": c.rotulo, class: classeDa(c) }, valor);
            }),
          ),
        ),
      ),
    ),
  );
}
