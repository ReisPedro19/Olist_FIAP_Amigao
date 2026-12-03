// Gera Prototipo/amostras/componentes.html a partir dos componentes (sem innerHTML, via
// lib/elemento.js). A página serve ao axe (rodar-axe.mjs) e à revisão visual do designer.
// Uso: node tests/frontend/axe/gerar-amostra.mjs
import { writeFileSync } from "node:fs";
import { paraHtml, el } from "../../../Prototipo/lib/elemento.js";
import {
  seloConfianca,
  seloFallback,
  seloIA,
  seloModoSimulado,
  seloSeveridade,
  seloTextoPadrao,
} from "../../../Prototipo/components/selo.js";
import { chipFiltro, chipSugestao } from "../../../Prototipo/components/chip.js";

const lista = (...itens) => el("div", { class: "amostra__linha" }, ...itens);
const secao = (titulo, ...filhos) => el("section", { class: "amostra__secao" }, el("h2", {}, titulo), ...filhos);

export const SECOES = [
  secao(
    "Selos de confiança",
    lista(...["alta", "media", "baixa"].map((n) => seloConfianca(n))),
  ),
  secao(
    "Selos de severidade",
    lista(...["baixa", "media", "alta"].map((n) => seloSeveridade(n))),
  ),
  secao("Selos informativos", lista(seloIA(), seloModoSimulado(), seloTextoPadrao(), seloFallback("perfil_local"))),
  secao(
    "Chips",
    lista(chipFiltro({ rotulo: "todas" }), chipFiltro({ rotulo: "alta", selecionado: true }), chipFiltro({ rotulo: "baixa" })),
    lista(chipSugestao({ rotulo: "qual preço devo cobrar?" }), chipSugestao({ rotulo: "e o frete?" })),
  ),
];

export const CSS = ["theme/tokens.css", "theme/tipografia.css", "theme/base.css", "theme/agentes.css", "components/chip.css"];

export function pagina(secoes = SECOES, css = CSS) {
  const links = css.map((c) => `    <link rel="stylesheet" href="../${c}">`).join("\n");
  return `<!doctype html>
<html lang="pt-BR">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Componentes | Olist Intelligent Marketplace</title>
${links}
    <style>
      .amostra { max-width: 960px; margin: 0 auto; padding: var(--esp-6) var(--esp-4); }
      .amostra__linha { display: flex; flex-wrap: wrap; gap: var(--esp-3); align-items: center; margin-block: var(--esp-3); }
    </style>
  </head>
  <body>
    <main id="conteudo" class="amostra">
      <h1>Componentes base</h1>
${secoes.map((s) => "      " + paraHtml(s)).join("\n")}
    </main>
  </body>
</html>
`;
}

if (import.meta.url === `file://${process.argv[1]}`) {
  writeFileSync(new URL("../../../Prototipo/amostras/componentes.html", import.meta.url), pagina());
  console.log("Prototipo/amostras/componentes.html gerado");
}
