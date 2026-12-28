// Tarefa FE 5.1 (FE Req 20.7, 21.4): verificação automática com axe em todas as telas e no catálogo.
// O axe roda em Chromium real em tests/frontend/axe/a11y-navegador.mjs, porque a regra de contraste não
// funciona em jsdom (ADR-002, item 7). Este arquivo roda no `npm test` (sem navegador, sem rede) e garante
// que a matriz tests/frontend/axe/a11y-matriz.mjs cobre toda tela, todo cenário da API simulada, todo cenário
// do Mercado, toda persona e toda página HTML do Prototipo_Navegavel, e que só crítica ou grave reprova.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { CARREGADORES } from "../../Prototipo/app.js";
import { CENARIOS } from "../../Prototipo/api-simulada.js";
import {
  AMOSTRAS,
  CENARIOS_GERAIS,
  CENARIOS_MERCADO,
  ESTADOS,
  IMPACTOS_BLOQUEANTES,
  LARGURAS,
  PERSONAS,
  TAGS,
  TELAS,
  classificar,
  descrever,
} from "./axe/a11y-matriz.mjs";

const PROTOTIPO = new URL("../../Prototipo/", import.meta.url);
const DADOS = JSON.parse(readFileSync(new URL("dados/exemplo.json", PROTOTIPO), "utf8"));
const telaDaRota = (rota) => /#\/([a-z]+)$/.exec(rota)?.[1] ?? null;
const ids = (lista) => lista.map((e) => e.id).join(", ");

test("FE Req 20.7: só violação crítica ou grave reprova; moderada e leve viram aviso", () => {
  assert.deepEqual([...IMPACTOS_BLOQUEANTES].sort(), ["critical", "serious"]);
  const v = (id, impact) => ({ id, impact, help: id, nodes: [{ target: [`#${id}`] }] });
  const { bloqueantes, avisos } = classificar([v("a", "critical"), v("b", "serious"), v("c", "moderate"), v("d", "minor")]);
  assert.deepEqual(bloqueantes.map((x) => x.id), ["a", "b"]);
  assert.deepEqual(avisos.map((x) => x.id), ["c", "d"]);
  assert.deepEqual(classificar([]), { bloqueantes: [], avisos: [] });
  assert.equal(descrever(v("image-alt", "critical")), "image-alt (critical): image-alt em #image-alt");
});

test("FE Req 20.7: regras WCAG 2.0 e 2.1 nos níveis A e AA, em largura de celular e de desktop", () => {
  assert.deepEqual([...TAGS].sort(), ["wcag21a", "wcag21aa", "wcag2a", "wcag2aa"]);
  assert.ok(LARGURAS.includes(360) && LARGURAS.some((l) => l >= 1024), `larguras: ${LARGURAS}`);
});

test("FE Req 20.7: a matriz tem toda tela do roteador, todo cenário da API simulada e todo cenário do Mercado", () => {
  assert.deepEqual([...TELAS].sort(), Object.keys(CARREGADORES).sort());
  assert.deepEqual([...CENARIOS_GERAIS].sort(), [...CENARIOS].sort());
  assert.deepEqual([...CENARIOS_MERCADO].sort(), Object.keys(DADOS.mercado_cenarios).sort());
  const painel = ESTADOS.filter((e) => e.pagina === "index.html" && !e.preparar && !e.rota.includes("papel="));
  for (const tela of TELAS)
    for (const cenario of CENARIOS_GERAIS) {
      const achou = painel.filter((e) => e.tela === tela && e.cenario === cenario && !e.mercado && telaDaRota(e.rota) === tela);
      assert.equal(achou.length, 1, `${tela} no cenário ${cenario}`);
      if (cenario !== "normal") assert.ok(achou[0].rota.includes(`cenario=${cenario}`), `${tela} · ${cenario}: a rota abre o cenário`);
    }
  for (const m of CENARIOS_MERCADO)
    assert.ok(ESTADOS.some((e) => e.mercado === m && e.rota.includes(`mercado=${m}`) && telaDaRota(e.rota) === "mercado"), `Mercado no cenário ${m}`);
});

test("FE Req 20.7: toda tela no estado carregando e com cada persona", () => {
  assert.deepEqual([...PERSONAS].sort(), DADOS.personas.map((p) => p.seller_id).sort());
  const naoAssinante = DADOS.personas.find((p) => !p.assinante_olist_plus)?.seller_id;
  assert.ok(naoAssinante, "existe persona não assinante");
  for (const tela of TELAS) {
    assert.ok(ESTADOS.some((e) => e.tela === tela && e.relogioFalso && e.id.endsWith("carregando")), `${tela} carregando`);
    for (const persona of PERSONAS) assert.ok(ESTADOS.some((e) => e.tela === tela && e.persona === persona), `${tela} com ${persona}`);
  }
  for (const tela of ["mercado", "reativacao"]) {
    const e = ESTADOS.find((x) => x.tela === tela && x.persona === naoAssinante);
    assert.equal(e.marca, '[data-estado-tela="nao-assinante"]', `${tela}: não assinante confere o estado "para assinantes"`);
  }
  assert.ok(ESTADOS.some((e) => e.rota.includes("papel=seller")), "papel sem Administrador");
});

test("FE Req 20.7: estados de interação (modal, notificação, erro de campo, trilha, chat e menu) estão na matriz", () => {
  const exigidos = [
    "navegação · menu aberto",
    "amigao · modal de confirmação",
    "amigao · Card decidido",
    "amigao · notificação com desfazer",
    "amigao · trilha e decisões abertas",
    "amigao · formulário com erros",
    "reviews · checks do 422",
    "reviews · modal de opt-out",
    "reviews · filtro sem resultado",
    "mercado · números, trilha e decisões abertos",
    "mercado · cadastro guiado no Amigão",
    "reativacao · excluídos",
    "reativacao · mensagem aberta",
    "log · filtrado por agente",
    "log · aba metricas",
    "log · aba indicadores",
    "log · aba pdca",
    "log · aba analise",
    "log · análise humana com confirmação",
    "log · eventos com ver mais",
    "log · aba com erro",
    "config · formulário com erros do 422",
    "config · erro sem campo próprio no topo do formulário",
    "config · modal de rollback",
    "config · cadastro de perfil com erros",
    "config · modo simulado recusado",
    "config · efetiva do subagente aberta",
    "config · Reviews + Alertas com etapas de IA",
  ];
  for (const t of ["amigao", "reviews", "mercado", "reativacao"]) exigidos.push(`${t} · chat com erro no campo`, `${t} · chat respondido`);
  for (const id of exigidos) assert.ok(ESTADOS.some((e) => e.id.startsWith(id) && typeof e.preparar === "function"), `estado "${id}"`);
});

test("FE Req 20.7 e 21.4: toda página HTML do Prototipo_Navegavel, inclusive o catálogo e as amostras, está na matriz", () => {
  const paginas = [
    ...readdirSync(PROTOTIPO).filter((f) => f.endsWith(".html")),
    ...readdirSync(new URL("amostras/", PROTOTIPO)).filter((f) => f.endsWith(".html")).map((f) => `amostras/${f}`),
  ].sort();
  assert.deepEqual([...AMOSTRAS].map((a) => `amostras/${a}.html`).sort(), paginas.filter((f) => f.startsWith("amostras/")));
  const cobertas = new Set(ESTADOS.map((e) => e.pagina));
  for (const pagina of paginas) assert.ok(cobertas.has(pagina), `página ${pagina}`);
  for (const id of ["catálogo · modal aberto", "catálogo · notificação ao vivo", "catálogo · chat respondido"]) assert.ok(ESTADOS.some((e) => e.id === id), id);
});

test("a matriz é consistente: ids únicos, rota da página certa e larguras válidas", () => {
  const vistos = new Set();
  const repetidos = ESTADOS.filter((e) => vistos.size === vistos.add(e.id).size);
  assert.equal(repetidos.length, 0, `ids repetidos: ${ids(repetidos)}`);
  for (const e of ESTADOS) {
    assert.ok(e.rota.startsWith(`/${e.pagina}`), `${e.id}: rota ${e.rota} abre ${e.pagina}`);
    if (e.pagina === "index.html") assert.ok(TELAS.includes(telaDaRota(e.rota)), `${e.id}: rota com tela válida`);
    for (const l of e.larguras ?? LARGURAS) assert.ok(Number.isInteger(l) && l >= 320, `${e.id}: largura ${l}`);
  }
});
