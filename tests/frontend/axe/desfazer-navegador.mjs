// "Desfazer" na notificação em navegador real (tarefa fe 4.12; FE Req 12.6, 12.10, 25.4, 25.7): o botão
// aparece na notificação da ação reversível, por teclado desfaz, o Card volta com as ações, o resultado é
// anunciado na região dinâmica e o foco vai ao botão da ação desfeita. Inclui axe com a notificação aberta.
// Requer: npm i --no-save playwright @axe-core/playwright. Uso: node tests/frontend/axe/desfazer-navegador.mjs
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
const CARD = '[data-card="card-amigao-0001"]';
const p = await (await navegador.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
const erros = [];
p.on("pageerror", (e) => erros.push(e.message));
await p.goto(`${origem}/index.html#/amigao`, { waitUntil: "load" });
await p.waitForSelector(`${CARD} button[data-acao="ignorar_recomendacao"]`);
const versao = () => p.evaluate(() => window.painel.estado.card("card-amigao-0001").versao_card);
const v0 = await versao();
await p.focus(`${CARD} button[data-acao="ignorar_recomendacao"]`);
await p.keyboard.press("Enter");
await p.waitForSelector(`${CARD} [data-estado="decidido"]`);
const desfazer = p.locator('#notificacoes [data-acao="desfazer"]');
ok((await desfazer.count()) === 1, "a notificação da ação reversível mostra 'desfazer' (Req 12.6)");
ok((await p.getAttribute("#notificacoes", "aria-live")) === "polite", "as notificações ficam em região dinâmica");
await p.waitForTimeout(1500); // a notificação termina de entrar antes do axe
const r = await new AxeBuilder({ page: p }).include("#notificacoes").withTags(TAGS).analyze();
ok(r.violations.length === 0, `axe na notificação com 'desfazer'${r.violations.map((v) => ` ${v.id}(${v.impact})`).join(";")}`);
await desfazer.focus();
await p.keyboard.press("Enter");
await p.waitForSelector(`${CARD} [data-estado="analisado"]`);
ok((await versao()) === v0 + 2, "o Card devolvido tem versão nova, maior que a da ação (Req 25.7)");
ok((await p.locator(`${CARD} button[data-acao="aplicar_preco_sugerido"]`).count()) === 1, "as ações voltam ao Card (Req 12.10)");
const anunciado = await p.locator("#notificacoes").innerText();
ok(anunciado.includes("Ação desfeita."), `o resultado é anunciado na região dinâmica: "${anunciado.trim()}"`);
await p.waitForTimeout(100);
ok(await p.evaluate(() => document.activeElement?.dataset.acao === "ignorar_recomendacao"), "o foco vai ao botão da ação desfeita");
ok(erros.length === 0, `sem erros no console${erros.join(";")}`);
await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTudo certo." : `\n${falhas} falha(s).`);
process.exit(falhas === 0 ? 0 : 1);
