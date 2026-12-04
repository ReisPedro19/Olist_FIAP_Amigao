// Verificações da tela Início (tarefa FE 3.2; FE Req 6.1 a 6.9, 15.6) em navegador real, em 360, 768, 1024 e 1920 px:
// saudação, indicadores (número de 32 px ou mais), destaques na ordem da API, estado vazio, fundo alternado,
// link com o item em foco, axe e ausência de rolagem horizontal.
// Requer: npm i --no-save playwright @axe-core/playwright. Uso: node tests/frontend/axe/inicio-navegador.mjs
import { chromium } from "playwright";
import { AxeBuilder } from "@axe-core/playwright";
import { iniciarServidor } from "./servidor.mjs";
const { servidor, origem } = await iniciarServidor();
const navegador = await chromium.launch();
let falhas = 0;
const ok = (condicao, texto) => {
  console.log(`${condicao ? "ok  " : "FALHA"} ${texto}`);
  if (!condicao) falhas++;
};
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];
const abrir = async (caminho, largura) => {
  const ctx = await navegador.newContext({ viewport: { width: largura, height: 900 } });
  const p = await ctx.newPage();
  p.erros = [];
  p.on("pageerror", (e) => p.erros.push(e.message));
  p.on("console", (m) => m.type() === "error" && p.erros.push(m.text()));
  await p.goto(`${origem}${caminho}`, { waitUntil: "load" });
  await p.waitForFunction(() => window.painel && document.querySelector("main h1"));
  await p.waitForFunction(() => !document.querySelector('[data-estado-tela="carregando"]') && document.querySelector(".inicio, [data-estado-tela]"));
  return p;
};
for (const largura of [360, 768, 1024, 1920]) {
  const r = `${largura}px`;
  const p = await abrir("/index.html#/inicio", largura);
  ok((await p.locator("main h1").innerText()).length > 0 && (await p.locator("main h1").count()) === 1, `${r}: um h1`);
  ok(/^Olá, /.test(await p.locator("#inicio-saudacao").innerText()), `${r}: saudação à Persona_Seller`);
  ok((await p.locator("#inicio-saudacao ~ p time").count()) === 1, `${r}: Data_Referencia na abertura`);
  const n = await p.locator(".indicador").count();
  ok(n >= 1 && n <= 4, `${r}: ${n} Blocos_Indicador (até 4)`);
  const tamanhos = await p.$$eval(".indicador__numero", (ns) => ns.map((x) => parseFloat(getComputedStyle(x).fontSize)));
  ok(tamanhos.every((t) => t >= 32), `${r}: número do indicador com 32 px ou mais (${tamanhos.join(", ")})`);
  ok((await p.locator(".indicador__origem").first().innerText()).includes("17/10/2018"), `${r}: origem do dado com a Data_Referencia`);
  const destaques = await p.$$eval(".destaques .destaque-agente", (ns) => ns.map((x) => x.dataset.agente));
  ok(JSON.stringify(destaques) === JSON.stringify(["reviews", "reativacao", "mercado"]), `${r}: destaques na ordem da API: ${destaques.join(", ")}`);
  ok((await p.locator("[data-secao-agente]").count()) === 4, `${r}: uma Secao_Agente por agente`);
  ok((await p.locator("[data-secao-agente] .previa").count()) === 4, `${r}: prévia do Card em cada Secao_Agente`);
  const fundos = await p.$$eval(".inicio__bloco", (ns) => ns.map((x) => getComputedStyle(x).backgroundColor));
  ok(fundos.every((f, i) => i === 0 || f !== fundos[i - 1]) && new Set(fundos).size === 2, `${r}: fundo alterna entre branco e neutro (${fundos.join(" | ")})`);
  ok(await p.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `${r}: sem rolagem horizontal`);
  const a = await new AxeBuilder({ page: p }).withTags(TAGS).analyze();
  ok(a.violations.length === 0, `${r}: axe sem violações${a.violations.map((v) => ` ${v.id}(${v.impact})`).join(";")}`);
  ok(p.erros.length === 0, `${r}: sem erros no console${p.erros.length ? `: ${p.erros.join(" | ")}` : ""}`);
  await p.context().close();
}
// Link do Destaque_Agente: abre a tela do agente com o item em foco (Req 6.7).
{
  const p = await abrir("/index.html#/inicio", 1280);
  await p.locator('[data-foco="card-review-0002"] a').click();
  await p.waitForFunction(() => document.querySelector('[data-view="reviews"] [data-card]'));
  const ativo = await p.evaluate(() => document.querySelector("[data-card]")?.dataset.card);
  ok(ativo === "card-review-0002", `link do destaque abre o caso em foco (${ativo})`);
  await p.context().close();
}
{
  const p = await abrir("/index.html#/inicio", 1280);
  await p.locator('[data-foco="card-reativacao-0001"] a').click();
  await p.waitForFunction(() => document.querySelector('[data-view="reativacao"] [data-card]'));
  ok((await p.locator('[data-view="reativacao"] [data-card="card-reativacao-0001"]').count()) === 1, "link do destaque abre a mensagem de reativação em foco");
  await p.context().close();
}
// Estado vazio (Req 6.8) e seller sem Olist Plus.
{
  const p = await abrir("/index.html?cenario=vazio#/inicio", 1280);
  ok((await p.locator("#inicio-prioridades ~ .tela__estado").innerText()).includes("Nada pendente por aqui"), "estado vazio: Nada pendente por aqui");
  ok((await p.locator("#inicio-prioridades ~ .tela__estado time").count()) === 1, "estado vazio: Data_Referencia");
  const a = await new AxeBuilder({ page: p }).withTags(TAGS).analyze();
  ok(a.violations.length === 0, `estado vazio: axe sem violações${a.violations.map((v) => ` ${v.id}(${v.impact})`).join(";")}`);
  await p.context().close();
}
{
  const p = await abrir("/index.html?cenario=erro#/inicio", 1280);
  ok((await p.locator('[data-estado-tela="erro"]').count()) === 1, "cenário erro: estado de erro com tentar de novo");
  await p.context().close();
}
await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTudo certo." : `\n${falhas} falha(s).`);
process.exit(falhas === 0 ? 0 : 1);
