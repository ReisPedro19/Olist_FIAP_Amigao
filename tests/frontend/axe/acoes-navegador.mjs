// Verificações do componente `acoes` em navegador real (FE Req 25.1 a 25.6, 12.4): botões = acoes_permitidas,
// confirmação, id_acao novo e reutilizado, 409 com texto mantido, 422 com checks junto ao campo, estado em
// texto e axe. A API é simulada na página. Uso: node tests/frontend/axe/acoes-navegador.mjs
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
const abrir = async (largura = 1024) => {
  const p = await (await navegador.newContext({ viewport: { width: largura, height: 900 } })).newPage();
  await p.goto(`${origem}/amostras/acoes.html`, { waitUntil: "load" });
  await p.waitForFunction(() => window.estado);
  return p;
};
const axe = async (p, rotulo) => {
  const r = await new AxeBuilder({ page: p }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  ok(r.violations.length === 0, `${rotulo}: axe sem violações${r.violations.map((v) => ` ${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(",")}`).join(";")}`);
};
const acoesNaTela = (p) => p.$$eval("#area button[data-acao]", (bs) => bs.map((b) => b.dataset.acao));
{
  const p = await abrir();
  const esperado = ["aprovar", "editar", "rejeitar", "escalar", "registrar_pedido_opt_out", "feedback_util", "feedback_nao_util"];
  ok(JSON.stringify(await acoesNaTela(p)) === JSON.stringify(esperado), `botões = acoes_permitidas (${(await acoesNaTela(p)).length})`);
  ok((await p.locator("#area .acoes__estado").innerText()) === "Estado: aberto", "estado do Card em texto");
  const variantes = await p.$$eval("#area button[data-acao]", (bs) => Object.fromEntries(bs.map((b) => [b.dataset.acao, b.className.match(/botao--(\w+)/)[1]])));
  ok(variantes.aprovar === "primario" && variantes.rejeitar === "destrutivo" && variantes.registrar_pedido_opt_out === "secundario" && Object.values(variantes).filter((v) => v === "primario").length === 1, `variantes: ${JSON.stringify(variantes)}`);
  await axe(p, "Card com ações");
  // Confirmação: cancelar não envia (Req 12.3).
  await p.click('[data-acao="aprovar"]');
  ok(await p.locator('[role="dialog"]').isVisible(), "aprovar abre a confirmação");
  await p.click("#modal-cancelar");
  ok((await p.evaluate(() => window.chamadas.length)) === 0, "cancelar não envia a ação");
  // Ação sem confirmação envia direto, com id, versão e ator.
  await p.click('[data-acao="editar"]');
  await p.waitForFunction(() => window.chamadas.length === 1);
  const c1 = await p.evaluate(() => window.chamadas[0]);
  ok(c1.id_acao === "id-1" && c1.tipo === "editar" && c1.card_id === "card-review-1" && c1.versao_card === 3 && c1.ator.papel === "seller" && c1.payload.texto_editado === "Olá, lamentamos o atraso.", `pedido: ${JSON.stringify(c1)}`);
  await p.waitForFunction(() => window.estado.card("card-review-1").versao_card === 4);
  ok((await p.locator("#area .acoes__estado").innerText()) === "Estado: aprovada", "Card substituído pela resposta (versão 4) e estado atualizado");
  ok(JSON.stringify(await acoesNaTela(p)) === JSON.stringify(["feedback_util", "feedback_nao_util"]), "estado terminal: só feedback (Req 25.3)");
  ok((await p.locator(".notificacao").innerText()).includes("Texto salvo."), "notificação do resultado");
  await axe(p, "estado terminal");
  await p.context().close();
}
{
  // 409 com texto editado (Req 25.5).
  const p = await abrir();
  await p.evaluate(() => window.roteiro.push({ erro: { status: 409, codigo: "CONFLITO_VERSAO", detalhes: [] } }));
  await p.fill("#texto", "Texto que o seller editou.");
  await p.click('[data-acao="editar"]');
  await p.waitForFunction(() => window.ultimo?.resultado === "conflito");
  ok((await p.evaluate(() => window.estado.card("card-review-1").versao_card)) === 9, "409: Card recarregado (versão 9)");
  ok((await p.inputValue("#texto")) === "Texto que o seller editou.", "409: texto editado mantido no campo");
  ok((await p.evaluate(() => window.estado.textoEditado("card-review-1"))) === "Texto que o seller editou.", "409: texto guardado no estado");
  ok((await p.locator(".notificacao").innerText()).includes("Seu texto foi mantido"), "409: avisa que o Card mudou");
  ok((await p.locator("#area .acoes__estado").innerText()) === "Estado: em tratamento", "409: tela mostra o Card atual");
  await p.context().close();
}
{
  // 422 com checks (Req 25.6).
  const p = await abrir();
  await p.evaluate(() => window.roteiro.push({ erro: { status: 422, codigo: "VALIDACAO_TEXTO", detalhes: [{ campo: "texto_editado", motivo: "vazamento_pii" }, { campo: "texto_editado", motivo: "limite_frases" }] } }));
  await p.click('[data-acao="editar"]');
  await p.waitForSelector("#checks-texto");
  const t = await p.locator("#checks-texto").innerText();
  ok(t.includes("O texto traz dado pessoal.") && t.includes("O texto passou do limite de frases."), "422: checks reprovados junto ao campo");
  ok((await p.getAttribute("#checks-texto", "role")) === "alert", "422: anunciado como alerta");
  ok((await p.inputValue("#texto")) === "Olá, lamentamos o atraso." && (await p.evaluate(() => window.estado.card("card-review-1").versao_card)) === 3, "422: texto e Card mantidos");
  await axe(p, "422 com checks");
  await p.context().close();
}
{
  // Nova tentativa depois de falha de rede reutiliza o id_acao; resposta definitiva gera outro (Req 25.4).
  const p = await abrir();
  await p.evaluate(() => window.roteiro.push({ erro: { codigo: "SEM_CONEXAO" } }));
  await p.click('[data-acao="editar"]');
  await p.waitForFunction(() => window.ultimo?.resultado === "tentar_de_novo");
  await p.click('[data-acao="editar"]');
  await p.waitForFunction(() => window.chamadas.length === 2 && window.ultimo?.resultado === "concluida");
  const ids = await p.evaluate(() => window.chamadas.map((c) => c.id_acao));
  ok(ids[0] === ids[1], `mesma ação, nova tentativa: mesmo id_acao (${ids})`);
  await p.click('[data-acao="feedback_util"]');
  await p.waitForFunction(() => window.chamadas.length === 3);
  const id3 = await p.evaluate(() => window.chamadas[2].id_acao);
  ok(id3 !== ids[0], `outra ação: id_acao novo (${id3})`);
  await p.context().close();
}
{
  // Opt-out pede confirmação com a explicação (Req 25.8).
  const p = await abrir();
  await p.click('[data-acao="registrar_pedido_opt_out"]');
  ok((await p.locator(".modal__texto").innerText()).includes("deixará de sugerir contato a esse cliente"), "opt-out: confirmação com a explicação");
  await p.click("#modal-confirmar");
  await p.waitForFunction(() => window.chamadas.length === 1);
  ok((await p.evaluate(() => window.chamadas[0].tipo)) === "registrar_pedido_opt_out", "opt-out enviado depois de confirmar");
  await p.context().close();
}
{
  const p = await abrir(360);
  await axe(p, "360 px");
  ok(!(await p.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)), "360 px: sem rolagem horizontal");
  await p.context().close();
}
await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTudo certo." : `\n${falhas} falha(s).`);
process.exit(falhas === 0 ? 0 : 1);
