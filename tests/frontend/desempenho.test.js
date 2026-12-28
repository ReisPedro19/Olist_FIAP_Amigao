// Testes da tarefa fe 5.3 (FE Req 19.1, 19.4): pré-carga em index.html sem trazer código de telas não visitadas.
// As métricas (LCP, CLS, INP, bytes) são medidas em navegador por tests/frontend/medir-desempenho.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join, normalize, relative } from "node:path";
import { fileURLToPath } from "node:url";
import fc from "fast-check";
import { telaDoHash, TELA_INICIAL } from "../../Prototipo/app.js";
import { ID_DAS_TELAS } from "../../Prototipo/components/layout.js";

const RAIZ = fileURLToPath(new URL("../../Prototipo/", import.meta.url));
const HTML = readFileSync(join(RAIZ, "index.html"), "utf8");

/** Fecho dos imports estáticos de `arquivo` (caminhos relativos a Prototipo/). */
function grafo(arquivo, vistos = new Set()) {
  if (vistos.has(arquivo)) return vistos;
  vistos.add(arquivo);
  const fonte = readFileSync(join(RAIZ, arquivo), "utf8");
  for (const [, alvo] of fonte.matchAll(/^(?:import|export)\s[^"]*?from\s+"([^"]+)"|^import\s+"([^"]+)"/gm)) {
    if (alvo) grafo(relative(RAIZ, normalize(join(RAIZ, dirname(arquivo), alvo))), vistos);
  }
  return vistos;
}

const preCarregados = () => [...HTML.matchAll(/<link rel="modulepreload" href="([^"]+)"/g)].map((m) => m[1]);

test("index.html pré-carrega os imports estáticos de app.js e os componentes comuns a todas as telas (FE Req 19.1)", () => {
  const base = grafo("app.js");
  base.delete("app.js");
  const telas = ID_DAS_TELAS.map((id) => [...grafo(`views/${id}.js`)].filter((f) => !base.has(f)));
  const comuns = telas[0].filter((f) => telas.every((t) => t.includes(f)));
  assert.deepEqual(preCarregados().sort(), [...base, ...comuns].sort());
});

test("nenhum módulo de tela é pré-carregado de forma fixa (FE Req 19.4)", () => {
  for (const id of ID_DAS_TELAS) assert.ok(!preCarregados().includes(`views/${id}.js`), id);
});

/** Executa o script embutido de index.html com `location` simulado e devolve os links que ele criou. */
function rodarScriptDaPagina(hash, search) {
  const script = /<script>([\s\S]*?)<\/script>/.exec(HTML)[1];
  const links = [];
  const document = { createElement: () => ({}), head: { appendChild: (l) => links.push(l) } };
  new Function("location", "document", "URLSearchParams", script)({ hash, search }, document, URLSearchParams);
  return links;
}

test("o script de pré-carga escolhe a mesma tela que app.js (FE Req 19.1, 19.4)", () => {
  const hashes = fc.oneof(
    fc.constantFrom("", "#", "#/", "#principal", "#/config", "#/amigao/", "#/Amigao", "#/desconhecida"),
    fc.constantFrom(...ID_DAS_TELAS).map((id) => `#/${id}`),
    fc.string().map((s) => `#/${s}`),
    fc.string(),
  );
  fc.assert(
    fc.property(hashes, fc.boolean(), (hash, admin) => {
      const links = rodarScriptDaPagina(hash, admin ? "" : "?papel=seller");
      const esperado = telaDoHash(hash, { admin }) ?? TELA_INICIAL;
      assert.equal(links.length, 1);
      assert.equal(links[0].rel, "modulepreload");
      assert.equal(links[0].href, `views/${esperado}.js`);
    }),
    { numRuns: 200 },
  );
});

test("o script de pré-carga fica antes das folhas de estilo e do app.js", () => {
  const script = HTML.indexOf("<script>");
  assert.ok(script > 0 && script < HTML.indexOf('rel="stylesheet"') && script < HTML.indexOf('src="app.js"'));
});
