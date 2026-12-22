// Fluxo "registrar pedido de opt-out do cliente" em navegador real (tarefa fe 4.10; FE Req 12.2, 12.3, 25.8):
// modal com a explicação, axe com o modal aberto, Esc e "cancelar" sem alterar o Card, foco de volta ao botão,
// confirmação que bloqueia o contato (Reviews) e rejeita a mensagem (Reativação), em 360, 768 e 1280 px.
// Requer: npm i --no-save playwright @axe-core/playwright. Uso: node tests/frontend/axe/opt-out-navegador.mjs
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
const axe = async (p, rotulo) => {
  const r = await new AxeBuilder({ page: p }).withTags(TAGS).analyze();
  ok(r.violations.length === 0, `${rotulo}: axe sem violações${r.violations.map((v) => ` ${v.id}(${v.impact}): ${v.nodes.map((n) => n.target.join(" ")).join(",")}`).join(";")}`);
};
const abrirCaso = async (rota, cardId, largura = 1280) => {
  const p = await (await navegador.newContext({ viewport: { width: largura, height: 900 } })).newPage();
  p.erros = [];
  p.on("pageerror", (e) => p.erros.push(e.message));
  await p.goto(`${origem}/index.html#/${rota}`, { waitUntil: "load" });
  await p.waitForSelector(".lista__linha");
  await p.click(cardId ? `.lista__linha[data-item="${cardId}"]` : ".lista__linha");
  await p.waitForSelector('[data-card] button[data-acao="registrar_pedido_opt_out"]');
  return p;
};
const BOTAO = '[data-card] button[data-acao="registrar_pedido_opt_out"]';
const versao = (p, id) => p.evaluate((i) => window.painel.estado.card(i).versao_card, id);
{
  const p = await abrirCaso("reviews", "card-review-0001");
  const v0 = await versao(p, "card-review-0001");
  ok((await p.locator(BOTAO).getAttribute("class")).includes("botao--secundario"), "Reviews: botão secundário");
  await p.focus(BOTAO);
  await p.keyboard.press("Enter");
  ok(await p.locator('[role="dialog"]').isVisible(), "Reviews: o botão abre o modal de confirmação");
  ok((await p.locator(".modal__texto").innerText()).includes("deixará de sugerir contato"), "Reviews: o modal explica o efeito");
  await axe(p, "Reviews: modal de opt-out aberto");
  await p.keyboard.press("Escape");
  ok((await p.locator('[role="dialog"]').count()) === 0 && (await versao(p, "card-review-0001")) === v0, "Reviews: Esc fecha e não altera o Card");
  ok(await p.evaluate(() => document.activeElement?.dataset.acao === "registrar_pedido_opt_out"), "Reviews: foco volta ao botão de origem");
  await p.click(BOTAO);
  await p.click("#modal-cancelar");
  ok((await versao(p, "card-review-0001")) === v0, "Reviews: 'cancelar' mantém o Card sem alteração");
  await p.click(BOTAO);
  await p.click("#modal-confirmar");
  await p.waitForFunction(() => window.painel.estado.card("card-review-0001").corpo.contato?.bloqueio === "opt_out");
  ok((await versao(p, "card-review-0001")) === v0 + 1, "Reviews: confirmar sobe a versão e bloqueia o contato");
  ok((await p.locator(BOTAO).count()) === 0 && (await p.locator('[data-card] [data-acao="aprovar"]').count()) === 0, "Reviews: sem opt-out nem aprovar depois do bloqueio");
  await p.waitForTimeout(1500); // a notificação termina de entrar antes do axe
  await axe(p, "Reviews: depois do opt-out");
  ok(p.erros.length === 0, `Reviews: sem erros no console${p.erros.join(";")}`);
}
{
  const p = await abrirCaso("reativacao", null);
  const id = await p.locator("[data-card]").first().getAttribute("data-card");
  const v0 = await versao(p, id);
  await p.click(BOTAO);
  ok((await p.locator(".modal__texto").innerText()).includes("deixará de sugerir contato"), "Reativação: o modal explica o efeito");
  await p.click("#modal-confirmar");
  await p.waitForFunction((i) => window.painel.estado.card(i).estado === "rejeitada", id);
  ok((await versao(p, id)) === v0 + 1, "Reativação: confirmar rejeita a mensagem e sobe a versão");
  await p.waitForTimeout(1500);
  await axe(p, "Reativação: depois do opt-out");
}
for (const largura of [360, 768]) {
  const p = await abrirCaso("reviews", "card-review-0001", largura);
  await p.click(BOTAO);
  ok(await p.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `${largura} px: sem rolagem horizontal com o modal aberto`);
  await axe(p, `${largura} px com modal`);
}
await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTudo certo." : `\n${falhas} falha(s).`);
process.exit(falhas === 0 ? 0 : 1);
