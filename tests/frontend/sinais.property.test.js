// Propriedades da tarefa fe 4.3 (FE Req 24.1, 24.4, 24.5, 24.6, 24.7), com fast-check e no mínimo 100 execuções.
// A Property F6 (payload do sinal sem PII, back-end) é da tarefa 4.6; aqui as propriedades cobrem a interface.
import { test } from "node:test";
import assert from "node:assert/strict";
import fc from "fast-check";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { abaPorTecla, abasDoLog, grupoDeControle, motivoDeExclusao, notasDeSinais, ocultarPii, painelAnaliseHumana, TIPOS_DE_SINAL } from "../../Prototipo/components/sinais.js";

const RUNS = { numRuns: 200 };
const ORIGENS = ["amigao", "reviews_alertas", "mercado", "reativacao"];
const resumoArb = fc.stringMatching(/^[A-Za-zÀ-ú][A-Za-zÀ-ú ,.]{2,60}$/);
const sinalArb = fc.record({ tipo: fc.constantFrom(...TIPOS_DE_SINAL), origem: fc.constantFrom(...ORIGENS), resumo: resumoArb });
const notas = (h) => (h.match(/<li class="nota-sinal/g) ?? []).length;

test("Feature: olist-frontend-identidade-visual, Req 24.1 e 24.6: o Card mostra uma nota por sinal, exceto log_de_jornada", () => {
  fc.assert(
    fc.property(fc.array(sinalArb, { maxLength: 8 }), (sinais) => {
      const no = notasDeSinais(sinais);
      const esperadas = sinais.filter((s) => s.tipo !== "log_de_jornada");
      if (esperadas.length === 0) return no === null;
      const h = paraHtml(no);
      return notas(h) === esperadas.length && !h.includes("log_de_jornada") && esperadas.every((s) => h.includes(s.resumo.replace(/&/g, "&amp;")));
    }),
    RUNS,
  );
});

test("Feature: olist-frontend-identidade-visual, Req 24.4: e-mail, CPF e telefone nunca chegam à tela", () => {
  const email = fc.emailAddress().filter((e) => /^[\w.+-]+@[\w-]+(\.[\w-]+)+$/.test(e));
  const cpf = fc.tuple(fc.integer({ min: 100, max: 999 }), fc.integer({ min: 100, max: 999 }), fc.integer({ min: 100, max: 999 }), fc.integer({ min: 10, max: 99 })).map(([a, b, c, d]) => `${a}.${b}.${c}-${d}`);
  const tel = fc.tuple(fc.integer({ min: 11, max: 99 }), fc.integer({ min: 1000, max: 9999 }), fc.integer({ min: 1000, max: 9999 })).map(([d, a, b]) => `(${d}) 9${a}-${b}`);
  fc.assert(
    fc.property(fc.oneof(email, cpf, tel), resumoArb, (pii, texto) => {
      const entrada = `${texto} ${pii} fim`;
      const saida = ocultarPii(entrada);
      const h = paraHtml(notasDeSinais([{ tipo: "padrao_recorrente", origem: "amigao", resumo: entrada }]));
      return !saida.includes(pii) && !h.includes(pii) && saida.includes("dado oculto");
    }),
    RUNS,
  );
});

test("Feature: olist-frontend-identidade-visual, Req 24.4: o cliente aparece só em forma curta, nunca o cliente_pseudo inteiro", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^cp1_[0-9a-f]{32}$/), fc.constantFrom("sem_opt_in", "opt_in_expirado", "atendimento_recentemente_aberto", "reclamacao_em_aberto"), fc.constantFrom(null, "reviews_alertas"), (pseudo, motivo, origem) => {
      const h = paraHtml(motivoDeExclusao({ clientePseudo: pseudo, motivo, origem }));
      return !h.includes(pseudo) && h.includes(`····${pseudo.slice(-4)}`);
    }),
    RUNS,
  );
});

test("Feature: olist-frontend-identidade-visual, Req 24.2: atendimento recente sempre aponta Reviews + Alertas", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^cp1_[0-9a-f]{32}$/), fc.constantFrom(null, "amigao", "mercado", "reviews_alertas"), (pseudo, origem) => paraHtml(motivoDeExclusao({ clientePseudo: pseudo, motivo: "atendimento_recentemente_aberto", origem })).includes("Origem: Reviews + Alertas")),
    RUNS,
  );
});

test("Feature: olist-frontend-identidade-visual, Req 24.7: o grupo de controle mostra a quantidade e nenhuma lista", () => {
  fc.assert(
    fc.property(fc.integer({ min: 0, max: 1_000_000 }), (n) => {
      const h = paraHtml(grupoDeControle(n));
      return h.includes(`${n.toLocaleString("pt-BR")} ${n === 1 ? "cliente" : "clientes"} no grupo de comparação`) && !/<(ul|ol|li|table|a)\b/.test(h);
    }),
    RUNS,
  );
});

test("Feature: olist-frontend-identidade-visual, Req 24.5: aba e fila só para o Administrador, com três decisões por item pendente", () => {
  const itemArb = fc.record({
    id: fc.stringMatching(/^ah-[0-9]{3}$/),
    sinal: fc.record({ origem: fc.constantFrom("amigao", "reviews_alertas"), dimensao: fc.constantFrom("seller", "uf", "categoria"), valor: fc.constantFrom("AM", "SP", "moveis_decoracao"), contagem: fc.integer({ min: 0, max: 99 }), janela_dias: fc.integer({ min: 1, max: 90 }), limiar: fc.integer({ min: 0, max: 20 }), evidencias: fc.constant([]) }),
    status: fc.constantFrom("pendente", "decidido"),
    decisao: fc.constantFrom("piloto_mercado", "revisao_pdca", "sem_acao"),
  });
  const registro = { tag: "div", attrs: {}, filhos: ["registro"] };
  fc.assert(
    fc.property(fc.array(itemArb, { maxLength: 5 }), (itens) => {
      const seller = abasDoLog({ administrador: false, painelRegistro: registro, itens });
      const admin = paraHtml(abasDoLog({ administrador: true, painelRegistro: registro, itens }));
      const pendentes = itens.filter((i) => i.status === "pendente").length;
      const botoes = (admin.match(/data-decisao=/g) ?? []).length;
      return seller === registro && admin.includes("Análise humana") && botoes === pendentes * 3 && (admin.match(/role="tab"/g) ?? []).length === 2 && paraHtml(painelAnaliseHumana({ itens })).includes("Padrões recorrentes");
    }),
    RUNS,
  );
});

test("Feature: olist-frontend-identidade-visual, Req 24.5: a navegação por setas é circular e reversível", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 12 }).chain((total) => fc.tuple(fc.constant(total), fc.integer({ min: 0, max: total - 1 }))), ([total, i]) => {
      const dir = abaPorTecla("ArrowRight", i, total);
      return abaPorTecla("ArrowLeft", dir, total) === i && abaPorTecla("Home", i, total) === 0 && abaPorTecla("End", i, total) === total - 1;
    }),
    RUNS,
  );
});
