// Testes de exemplo da tarefa fe 2.10 (FE Req 18.1 a 18.4). O CSS é lido como texto:
// confere as regras que não dependem de navegador.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import {
  DURACAO_MAX_MS,
  DURACAO_MIN_MS,
  comportamentoDeRolagem,
  duracaoEfetiva,
  movimentoReduzido,
} from "../../Prototipo/lib/movimento.js";

const ler = (c) => readFileSync(new URL(`../../Prototipo/${c}`, import.meta.url), "utf8");
const semComentarios = (css) => css.replace(/\/\*[\s\S]*?\*\//g, "");
const mov = semComentarios(ler("theme/movimento.css"));
const tokens = ler("theme/tokens.css");
const ms = (nome) => Number(new RegExp(`${nome}:\\s*(\\d+)ms`).exec(tokens)?.[1]);

test("tokens de duração ficam entre 150 e 300 ms (Req 18.1)", () => {
  for (const nome of ["--duracao-curta", "--duracao-media"]) {
    const v = ms(nome);
    assert.ok(v >= 150 && v <= 300, `${nome} = ${v} ms`);
  }
});

test("movimento.css usa duração só por token, salvo o giro do carregando (Req 18.1)", () => {
  const declaracoes = [...mov.matchAll(/\b(?:animation|transition)\s*:[^;]*;/g)].map((m) => m[0]);
  const literais = declaracoes.filter((d) => /\b\d+(?:\.\d+)?m?s\b/.test(d) && !d.includes("var(--duracao-"));
  assert.deepEqual(literais, ["animation: movimento-girar 1s linear infinite;"]);
  assert.ok(declaracoes.length >= 5);
});

test("o único laço infinito é o giro do carregando e não há paralaxe nem carrossel (Req 18.2)", () => {
  const infinitos = mov.split("}").filter((bloco) => /\binfinite\b/.test(bloco));
  assert.equal(infinitos.length, 1);
  assert.match(infinitos[0], /\.mov-girar/);
  assert.doesNotMatch(mov, /parallax|paralaxe|animation-timeline|scroll-timeline|background-attachment:\s*fixed/i);
});

test("Movimento_Reduzido remove deslocamento, escala e giro (Req 18.3)", () => {
  const bloco = /@media \(prefers-reduced-motion: reduce\)\s*\{([\s\S]*)\}\s*$/.exec(mov)?.[1];
  assert.ok(bloco, "bloco prefers-reduced-motion no fim do arquivo");
  for (const classe of [".mov-menu-entrada", ".mov-modal-entrada", ".mov-girar"]) {
    assert.ok(bloco.includes(classe), classe);
  }
  assert.match(bloco, /animation:\s*none/);
});

test("nenhuma animação alterna opacidade ou cor em ciclo, então nada pisca (Req 18.4)", () => {
  const giro = /@keyframes movimento-girar\s*\{([\s\S]*?\})\s*\}/.exec(mov)?.[1] ?? "";
  assert.match(giro, /rotate/);
  assert.doesNotMatch(giro, /opacity|color|background/);
});

test("duracaoEfetiva limita a 150-300 ms e zera com movimento reduzido", () => {
  assert.equal(duracaoEfetiva(100), 150);
  assert.equal(duracaoEfetiva(500), 300);
  assert.equal(duracaoEfetiva(200), 200);
  assert.equal(duracaoEfetiva(NaN), 150);
  assert.equal(duracaoEfetiva(250, true), 0);
  fc.assert(
    fc.property(fc.double({ noNaN: true }), (n) => {
      const d = duracaoEfetiva(n);
      return d >= DURACAO_MIN_MS && d <= DURACAO_MAX_MS;
    }),
    { numRuns: 100 },
  );
});

test("movimentoReduzido lê matchMedia e assume reduzido sem ele", () => {
  const janela = (matches) => ({ matchMedia: (q) => ({ matches: q.includes("reduce") && matches }) });
  assert.equal(movimentoReduzido(janela(true)), true);
  assert.equal(movimentoReduzido(janela(false)), false);
  assert.equal(movimentoReduzido({}), true);
  assert.equal(movimentoReduzido(undefined), true);
  assert.equal(comportamentoDeRolagem(janela(true)), "auto");
  assert.equal(comportamentoDeRolagem(janela(false)), "smooth");
});
