// Ajustes do gate 6.6 (RESULTADO_ROTEIRO_ACEITE.md, seção 9): A-04, A-08, A-09, A-10, A-11, A-12, A-15.
// O comportamento em navegador real está em axe/ajustes-gate-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { esqueletoDeCard } from "../../Prototipo/components/card.js";
import { seloFallback, seloModoSimulado } from "../../Prototipo/components/selo.js";
import { MAX_VISIVEIS, DURACAO_MINIMA_MS } from "../../Prototipo/components/notificacao.js";
import { estadoCarregando } from "../../Prototipo/views/_comum.js";
import { TEXTOS } from "../../Prototipo/views/_textos.js";
import { SELOS } from "../../Prototipo/i18n/pt-BR.js";
const ler = (c) => readFileSync(new URL(`../../Prototipo/${c}`, import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const contar = (texto, re) => (texto.match(re) ?? []).length;

test("A-09: o carregando tem um único role=status e os esqueletos ficam aria-hidden", () => {
  for (const quantos of [1, 2, 4]) {
    const h = paraHtml(estadoCarregando("reviews", quantos));
    assert.equal(contar(h, /role="status"/g), 1);
    assert.equal(contar(h, /card--esqueleto[^>]*aria-hidden="true"/g), quantos);
    assert.ok(h.includes("Carregando"));
  }
  // O esqueleto isolado continua anunciando a si mesmo (padrão).
  assert.equal(contar(paraHtml(esqueletoDeCard({ agente: "amigao" })), /role="status"/g), 1);
  assert.equal(contar(paraHtml(esqueletoDeCard({ agente: "amigao", anunciar: false })), /role="status"/g), 0);
});

test("A-10: mensagens ao usuário não usam Data_Referencia nem Card", () => {
  const textos = JSON.stringify(TEXTOS);
  assert.doesNotMatch(textos, /Data_Referencia|\bCards?\b/);
  assert.ok(TEXTOS.reativacao.vazio.includes("data de referência")); // termo único do glossário (18.9)
  assert.doesNotMatch(textos, /dia de referência/);
  assert.ok(/análises/.test(TEXTOS.inicio?.sem_previa ?? JSON.stringify(TEXTOS)));
});

test("A-11: o selo diz \"modelo de reserva\" e a chave técnica fallback continua no código", () => {
  assert.equal(SELOS.fallback("simulado-reserva"), "modelo de reserva: simulado-reserva");
  assert.ok(paraHtml(seloFallback("simulado-reserva")).endsWith("modelo de reserva: simulado-reserva</span>"));
  assert.doesNotMatch(paraHtml(seloFallback("x")), /fallback/);
  assert.match(ler("views/_cards.js"), /fallbackPerfil: c\.fallback/);
});

test("A-04: a linha da lista põe título e resumo na largura inteira e os selos abaixo", () => {
  const css = ler("components/lista.css");
  const linha = css.match(/\.lista__linha \{[^}]*\}/)[0];
  assert.match(linha, /flex-direction:\s*column/);
  assert.doesNotMatch(linha, /justify-content:\s*space-between/);
  assert.match(css.match(/\.lista__lateral \{[^}]*\}/)[0], /justify-content:\s*flex-start/);
});

test("A-08: avisos no topo sob o cabeçalho, no máximo 3 visíveis e 5 s mínimos mantidos", () => {
  const css = ler("components/notificacao.css");
  const regiao = css.match(/\.notificacoes \{[^}]*\}/)[0];
  assert.match(regiao, /top:/);
  assert.doesNotMatch(regiao, /bottom:/);
  assert.ok(MAX_VISIVEIS >= 1 && MAX_VISIVEIS <= 3);
  assert.equal(DURACAO_MINIMA_MS, 5000);
});

test("A-12: o redesenho devolve o foco ao botão de ação em que estava", () => {
  assert.match(ler("views/_comum.js"), /button\[data-acao="\$\{botaoAtivo\}"\]/);
});

test("A-15: o selo Modo simulado tem marca própria e continua visível no cabeçalho estreito", () => {
  assert.match(paraHtml(seloModoSimulado()), /data-indicador="modo-simulado"/);
  const css = ler("components/layout.css");
  assert.match(css, /\.cabecalho__contexto > :not\(\[data-indicador="modo-simulado"\]\)/);
  assert.doesNotMatch(css, /\.app\[data-modo="sobreposta"\] \.cabecalho__contexto \{\s*display:\s*none/);
});
