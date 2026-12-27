#!/usr/bin/env node
// Gera Prototipo/icons/sprite.svg a partir dos SVGs avulsos desta pasta (ADR-002).
// Uso: node Prototipo/icons/gerar-sprite.mjs          (grava sprite.svg)
//      node Prototipo/icons/gerar-sprite.mjs --check  (falha se sprite.svg estiver desatualizado)
// Sem dependências. Para adicionar um ícone: copie o SVG do pacote lucide-static na versão
// registrada em README.md, inclua o nome em ICONES e rode o script.

import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const pasta = dirname(fileURLToPath(import.meta.url));

/** Ícones usados no Painel. Mantenha em ordem alfabética. */
export const ICONES = [
  "arrow-left",
  "badge-plus",
  "chart-column",
  "check",
  "chevron-down",
  "circle-check",
  "circle-x",
  "external-link",
  "house",
  "info",
  "loader-circle",
  "menu",
  "message-square-warning",
  "refresh-cw",
  "scroll-text",
  "send",
  "settings",
  "sparkles",
  "tag",
  "thumbs-down",
  "thumbs-up",
  "triangle-alert",
  "x",
];

const ATRIBUTOS_DO_TRACO =
  'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"';

function simbolo(nome) {
  const bruto = readFileSync(join(pasta, `${nome}.svg`), "utf8");
  const m = bruto.match(/<svg[^>]*>([\s\S]*)<\/svg>/);
  if (!m) throw new Error(`${nome}.svg não parece um SVG`);
  const miolo = m[1]
    .replace(/<!--[\s\S]*?-->/g, "")
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean)
    .map((l) => `    ${l}`)
    .join("\n");
  return `  <symbol id="${nome}" viewBox="0 0 24 24" ${ATRIBUTOS_DO_TRACO}>\n${miolo}\n  </symbol>`;
}

export function montarSprite() {
  const ordenados = [...ICONES].sort();
  if (JSON.stringify(ordenados) !== JSON.stringify(ICONES)) throw new Error("ICONES precisa estar em ordem alfabética");
  return [
    '<svg xmlns="http://www.w3.org/2000/svg" style="display:none">',
    "  <!-- Sprite gerado por gerar-sprite.mjs. Não edite à mão. Ícones: Lucide (ISC), ver LICENSE e README.md. -->",
    ...ICONES.map(simbolo),
    "</svg>",
    "",
  ].join("\n");
}

const destino = join(pasta, "sprite.svg");
const novo = montarSprite();
if (process.argv.includes("--check")) {
  let atual = "";
  try {
    atual = readFileSync(destino, "utf8");
  } catch {
    /* ausente */
  }
  if (atual !== novo) {
    console.error("sprite.svg está desatualizado. Rode: node Prototipo/icons/gerar-sprite.mjs");
    process.exit(1);
  }
  console.log(`sprite.svg em dia (${ICONES.length} ícones)`);
} else {
  writeFileSync(destino, novo);
  console.log(`sprite.svg gerado com ${ICONES.length} ícones`);
}
