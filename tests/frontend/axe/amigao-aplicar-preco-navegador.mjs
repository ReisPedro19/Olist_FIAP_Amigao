// Fluxo "aplicar preço sugerido" em navegador real (tarefa 14.2; Req 40.4 a 40.6, 40.9, 40.10): modal com o
// preço, axe com o modal aberto, Esc e "cancelar" sem alterar nada, foco de volta ao botão, campo editável
// depois de aplicar e ação desabilitada com motivo. Requer: npm i --no-save playwright @axe-core/playwright.
// Uso: node tests/frontend/axe/amigao-aplicar-preco-navegador.mjs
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
const abrir = async (largura = 1280) => {
  const p = await (await navegador.newContext({ viewport: { width: largura, height: 900 } })).newPage();
  p.erros = [];
  p.on("pageerror", (e) => p.erros.push(e.message));
  await p.goto(`${origem}/index.html#/amigao`, { waitUntil: "load" });
  await p.waitForSelector('[data-card="card-amigao-0001"] button[data-acao="aplicar_preco_sugerido"]');
  return p;
};
const BOTAO = '[data-card="card-amigao-0001"] button[data-acao="aplicar_preco_sugerido"]';
const versao = (p) => p.evaluate(() => window.painel.estado.card("card-amigao-0001").versao_card);
{
  const p = await abrir();
  const v0 = await versao(p);
  await p.focus(BOTAO);
  await p.keyboard.press("Enter");
  ok(await p.locator('[role="dialog"]').isVisible(), "o botão abre o modal de confirmação");
  const texto = await p.locator(".modal__texto").innerText();
  ok(texto.includes("R$ 110,65"), `o modal mostra o preço sugerido: "${texto}"`);
  await axe(p, "modal de aplicar preço aberto");
  await p.keyboard.press("Escape");
  ok((await p.locator('[role="dialog"]').count()) === 0 && (await versao(p)) === v0, "Esc fecha e não altera o Card");
  ok(await p.evaluate(() => document.activeElement?.dataset.acao === "aplicar_preco_sugerido"), "o foco volta ao botão de origem");
  await p.click(BOTAO);
  await p.click("#modal-cancelar");
  ok((await versao(p)) === v0 && (await p.locator('[data-card="card-amigao-0001"] [data-estado="analisado"]').count()) === 1, "'cancelar' mantém o Card sem alteração");
  ok(await p.evaluate(() => document.activeElement?.dataset.acao === "aplicar_preco_sugerido"), "foco de volta ao botão depois de cancelar");
  await p.fill("#preco-card-amigao-0001", "abc");
  await p.click('[data-card="card-amigao-0001"] button[data-acao="ajustar_preco"]');
  ok((await p.getAttribute("#preco-card-amigao-0001", "aria-invalid")) === "true" && (await versao(p)) === v0, "preço fora do formato: erro no campo e nada enviado");
  await p.fill("#preco-card-amigao-0001", "");
  await p.click(BOTAO);
  await p.click("#modal-confirmar");
  await p.waitForSelector('[data-card="card-amigao-0001"] [data-estado="decidido"]');
  ok((await versao(p)) === v0 + 1, "confirmar sobe a versão do Card");
  const campo = p.locator("#preco-card-amigao-0001");
  ok((await campo.inputValue()) === "110,65" && (await campo.isEditable()), "o campo mostra o preço aplicado e continua editável");
  await campo.fill("120,00");
  ok((await campo.inputValue()) === "120,00", "o seller consegue editar o campo");
  await p.waitForTimeout(1500); // a notificação termina de entrar (transição de opacidade) antes do axe
  await axe(p, "Card decidido");
  ok(p.erros.length === 0, `sem erros no console${p.erros.join(";")}`);
}
{
  const p = await abrir();
  await p.selectOption("#vendedor", "seller_002");
  await p.waitForSelector('[data-card="card-amigao-0002"]');
  const ind = p.locator('[data-card="card-amigao-0002"] [data-acao-indisponivel]');
  const b = ind.locator("button");
  ok(await b.isDisabled(), "Preco_Alvo nulo: o botão fica desabilitado");
  const motivo = await ind.locator("p").innerText();
  ok(motivo.startsWith("Indisponível:") && (await b.getAttribute("aria-describedby")) === (await ind.locator("p").getAttribute("id")), `o motivo está escrito e ligado ao botão: "${motivo}"`);
  await axe(p, "Card sem Preco_Alvo");
}
for (const largura of [360, 768]) {
  const p = await abrir(largura);
  await p.click(BOTAO);
  ok(await p.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `${largura} px: sem rolagem horizontal com o modal aberto`);
  await axe(p, `${largura} px com modal`);
}
await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTudo certo." : `\n${falhas} falha(s).`);
process.exit(falhas === 0 ? 0 : 1);
