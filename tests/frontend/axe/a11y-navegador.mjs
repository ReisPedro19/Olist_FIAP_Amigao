// Verificação automática de acessibilidade em todas as telas e no catálogo (tarefa FE 5.1; FE Req 20.7, 21.4).
// Roda o axe-core (WCAG 2.0 e 2.1, A e AA) em Chromium real sobre cada estado de a11y-matriz.mjs, em 360 e
// 1280 px. Reprova com violação crítica ou grave; violações moderadas ou leves aparecem como aviso. Também
// reprova estado que não abre (passo de preparação quebrado) e erro no console, para não aprovar tela vazia.
// Os scripts *-navegador.mjs por tela continuam com o comportamento e com as larguras 768, 1024 e 1920 px.
// Requer: npm ci e npx playwright install chromium.
// Uso: node tests/frontend/axe/a11y-navegador.mjs [filtro]   (filtro: trecho do id do estado, ex.: "reviews")
import { chromium } from "playwright";
import { AxeBuilder } from "@axe-core/playwright";
import { iniciarServidor } from "./servidor.mjs";
import { ESTADOS, LARGURAS, TAGS, classificar, descrever, pronta } from "./a11y-matriz.mjs";

const filtro = process.argv[2] ?? "";
const estados = ESTADOS.filter((e) => e.id.includes(filtro));
const { servidor, origem } = await iniciarServidor();
const navegador = await chromium.launch();
const total = { execucoes: 0, bloqueantes: 0, avisos: 0, falhas: 0 };
const inicio = Date.now();

/** Espera o fim das animações finitas (esmaecimento de 150 ms): o axe mede a cor final, não a misturada. */
const semAnimacao = (p) => p.evaluate(() => Promise.all(document.getAnimations().filter((a) => a.effect?.getComputedTiming().iterations !== Infinity).map((a) => a.finished.catch(() => {}))));

/** Um estado numa largura. Devolve as linhas do relatório e se reprovou. */
async function verificar(estado, largura) {
  const rotulo = `${estado.id} [${largura} px]`;
  const linhas = [];
  const ctx = await navegador.newContext({ viewport: { width: largura, height: 900 } });
  const p = await ctx.newPage();
  p.setDefaultTimeout(15_000);
  const erros = [];
  const recursos = [];
  p.on("pageerror", (e) => erros.push(e.message));
  // Recurso ausente (404) não é violação do FE Req 20.7: vira aviso com a URL. Os demais erros de console reprovam.
  p.on("console", (m) => m.type() === "error" && !m.text().startsWith("Failed to load resource") && erros.push(m.text()));
  p.on("response", (r) => r.status() >= 400 && recursos.push(`${r.status()} ${new URL(r.url()).pathname}`));
  let reprovou = true;
  try {
    if (estado.relogioFalso) await p.clock.install();
    await p.goto(`${origem}${estado.rota}`, { waitUntil: "load" });
    if (estado.pagina === "index.html" && !estado.relogioFalso) await pronta(p);
    if (estado.preparar) await estado.preparar(p);
    if (estado.marca && !(await p.locator(estado.marca).count())) throw new Error(`a marca do estado não apareceu: ${estado.marca}`);
    await semAnimacao(p);
    const r = await new AxeBuilder({ page: p }).withTags(TAGS).analyze();
    const { bloqueantes, avisos } = classificar(r.violations);
    total.execucoes++;
    total.bloqueantes += bloqueantes.length;
    total.avisos += avisos.length + recursos.length;
    reprovou = bloqueantes.length > 0 || erros.length > 0;
    linhas.push(`${reprovou ? "FALHA" : "ok  "} ${rotulo}: ${bloqueantes.length} crítica(s) ou grave(s), ${avisos.length} aviso(s) do axe, ${r.passes.length} regras aprovadas`);
    for (const v of bloqueantes) linhas.push(`      ${descrever(v)}`);
    for (const v of avisos) linhas.push(`      aviso ${descrever(v)}`);
    for (const u of new Set(recursos)) linhas.push(`      aviso recurso ausente: ${u}`);
    if (erros.length) linhas.push(`      erros no console: ${erros.join(" | ")}`);
  } catch (e) {
    linhas.push(`FALHA ${rotulo}: o estado não abriu (${e.message.split("\n")[0]})`);
  }
  await ctx.close();
  return { linhas, reprovou };
}

// Quatro contextos em paralelo: cada estado abre a própria página, sem estado compartilhado.
const tarefas = estados.flatMap((estado) => (estado.larguras ?? LARGURAS).map((largura) => () => verificar(estado, largura)));
const resultados = new Array(tarefas.length);
let proxima = 0;
await Promise.all(
  Array.from({ length: Math.min(4, tarefas.length) }, async () => {
    while (proxima < tarefas.length) {
      const i = proxima++;
      resultados[i] = await tarefas[i]();
    }
  }),
);
for (const { linhas, reprovou } of resultados) {
  console.log(linhas.join("\n"));
  if (reprovou) total.falhas++;
}
await navegador.close();
servidor.close();
const segundos = ((Date.now() - inicio) / 1000).toFixed(0);
console.log(`\n${estados.length} estados, ${total.execucoes} execuções do axe em ${segundos} s: ${total.bloqueantes} violação(ões) crítica(s) ou grave(s), ${total.avisos} aviso(s).`);
if (estados.length === 0) console.log(`Nenhum estado com o filtro "${filtro}".`);
console.log(total.falhas === 0 && estados.length > 0 ? "Todas as verificações passaram." : `${total.falhas} verificação(ões) falharam.`);
process.exit(total.falhas === 0 && estados.length > 0 ? 0 : 1);
