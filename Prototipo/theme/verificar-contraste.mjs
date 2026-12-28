#!/usr/bin/env node
// Auditoria de contraste do Tema_Olist (FE Req 2.6, 2.8, 2.9).
// Uso: node Prototipo/theme/verificar-contraste.mjs [--md]
//   sem opção: imprime o resumo e sai com código 1 se alguma combinação de uso reprovar;
//   --md: imprime as tabelas em Markdown (usadas em contraste.md).
// Fórmula: WCAG 2.1, luminância relativa e razão (L1 + 0,05) / (L2 + 0,05).
// Sem dependências. Os valores abaixo dependem de confirmação da Olist (F-D7).

import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

/** Paleta auditada. Os nomes são os de `tokens.css` (sem o prefixo `--`). */
export const PALETA = {
  // Marca, extraídos de olist.com (provisório, F-D7)
  "cor-marinho": "#001647",
  "cor-marca": "#0a4ee4",
  "cor-marca-escura": "#0c29d0",
  "cor-destaque": "#8dd7d7",
  "cor-promocional": "#f0a028",
  "cor-fundo-neutro": "#f9f8f4",
  "cor-texto-secundario": "#4d5c7e",
  "cor-borda": "#e5e8ed",
  "cor-branco": "#ffffff",
  // Do design (seção "Design visual"), auditados aqui
  "cor-fundo-app": "#f4f6fa",
  "cor-texto": "#001647",
  "cor-sucesso": "#127a3d",
  "cor-sucesso-fundo": "#e3f5ea",
  "cor-atencao": "#8a5a00",
  "cor-atencao-fundo": "#fff3d6",
  "cor-erro": "#a4210f",
  "cor-erro-fundo": "#fde8e4",
  "cor-info": "#0a4ee4",
  "cor-info-fundo": "#e8eefc",
  "cor-ia": "#5b2aa8",
  "cor-ia-fundo": "#efe6ff",
  // Derivados nesta auditoria (FE Req 2.9). Não são cores oficiais da Olist.
  "cor-borda-campo": "#7a869f",
  "cor-texto-sobre-escuro": "#d5def5",
  "cor-hover-barra": "#52659d",
  "cor-destaque-escura": "#0f766e",
  "cor-erro-escura": "#84190a",
  "cor-desabilitado-texto": "#5f6c89",
  "cor-desabilitado-fundo": "#e5e8ed",
  "cor-marca-clara": "#7fa4ff",
  "cor-atencao-clara": "#f2c36b",
};

const T = "texto"; // mínimo 4,5:1 (FE Req 2.8)
const G = "texto grande"; // mínimo 3:1 (a partir de 24 px, ou 18,66 px em negrito)
const C = "componente"; // mínimo 3:1 (bordas de controle, ícones, foco)

/** Combinações de uso. [id, uso, primeiro plano, fundo, tipo, requisito] */
export const USOS = [
  // Texto sobre fundos claros
  ["T01", "Texto e título padrão sobre Card", "cor-texto", "cor-branco", T, "2.1, 8.1"],
  ["T02", "Texto e título sobre fundo da área de conteúdo", "cor-texto", "cor-fundo-app", T, "2.3"],
  ["T03", "Texto e título sobre seção alternada", "cor-texto", "cor-fundo-neutro", T, "2.3, 6.9"],
  ["T04", "Texto de apoio e metadados sobre Card", "cor-texto-secundario", "cor-branco", T, "8.3, 16.4"],
  ["T05", "Texto de apoio sobre fundo da área de conteúdo", "cor-texto-secundario", "cor-fundo-app", T, "8.3"],
  ["T06", "Texto de apoio sobre seção alternada", "cor-texto-secundario", "cor-fundo-neutro", T, "16.4"],
  ["T07", "Placeholder, rótulo auxiliar e contador de caracteres", "cor-texto-secundario", "cor-branco", T, "10.1, 10.9"],
  ["T08", "Link e ação terciária sobre Card", "cor-marca", "cor-branco", T, "2.2, 7.1"],
  ["T09", "Link sobre fundo da área de conteúdo", "cor-marca", "cor-fundo-app", T, "2.2"],
  ["T10", "Link sobre seção alternada", "cor-marca", "cor-fundo-neutro", T, "2.2"],
  ["T11", "Ação secundária em hover (fundo de realce)", "cor-marca-escura", "cor-info-fundo", T, "7.1, 7.5"],
  ["T12", "Texto de linha selecionada em lista", "cor-texto", "cor-info-fundo", T, "11.2"],
  ["T13", "Link sobre linha selecionada", "cor-marca", "cor-info-fundo", T, "11.2"],
  // Botões e bolhas
  ["B01", "Botão primário (padrão)", "cor-branco", "cor-marca", T, "7.1"],
  ["B02", "Botão primário (hover e pressionado)", "cor-branco", "cor-marca-escura", T, "7.5"],
  ["B03", "Botão secundário (padrão)", "cor-marca", "cor-branco", T, "7.1"],
  ["B04", "Botão destrutivo (padrão)", "cor-branco", "cor-erro", T, "7.2"],
  ["B05", "Botão destrutivo (hover e pressionado)", "cor-branco", "cor-erro-escura", T, "7.5"],
  ["B06", "Botão desabilitado (isento pela WCAG; mantido acima de 3:1)", "cor-desabilitado-texto", "cor-desabilitado-fundo", G, "7.5"],
  ["B07", "Chip de filtro selecionado", "cor-branco", "cor-marca", T, "9.5, 9.6"],
  ["B08", "Mensagem do seller no chat", "cor-branco", "cor-marca", T, "13.1"],
  ["B09", "Resposta do agente no chat", "cor-texto", "cor-fundo-neutro", T, "13.2"],
  // Fundos escuros
  ["E01", "Texto sobre barra lateral e Barra_Aviso escura", "cor-branco", "cor-marinho", T, "4.4, 5.1"],
  ["E02", "Item de navegação inativo", "cor-texto-sobre-escuro", "cor-marinho", T, "5.2"],
  ["E03", "Item de navegação ativo", "cor-branco", "cor-marca", T, "5.3"],
  ["E04", "Item de navegação em hover", "cor-branco", "cor-hover-barra", T, "5.4"],
  ["E05", "Realce de hover contra o fundo da barra", "cor-hover-barra", "cor-marinho", C, "5.4"],
  ["E06", "Ícone e link de realce sobre marinho", "cor-destaque", "cor-marinho", T, "2.4"],
  ["E07", "Contador de pendências (texto sobre destaque)", "cor-marinho", "cor-destaque", T, "5.5"],
  ["E08", "Contador de pendências contra a barra lateral", "cor-destaque", "cor-marinho", C, "5.5"],
  ["E09", "Contador de pendências contra o item ativo", "cor-destaque", "cor-marca", C, "5.3, 5.5"],
  ["E10", "Barra_Aviso promocional", "cor-marinho", "cor-promocional", T, "2.5, 4.4"],
  ["E11", "Notificação temporária (texto)", "cor-branco", "cor-marinho", T, "12.5"],
  // E12 e E12b seguem components/notificacao.css (.notificacao .botao--terciario). E13, o quadro intermediário
  // do esmaecimento, não é combinação de tokens: fica só na nota de contraste.md.
  ["E12", "Ação “desfazer” na notificação (estado padrão)", "cor-branco", "cor-marinho", T, "12.6"],
  ["E12b", "Ação “desfazer” na notificação em hover e pressionado", "cor-branco", "cor-hover-barra", T, "12.6, 5.4"],
  // Cores_Status: texto e ícone sobre o fundo do selo ou aviso
  ["S01", "Sucesso: texto e ícone sobre o fundo do selo", "cor-sucesso", "cor-sucesso-fundo", T, "2.6, 9.1"],
  ["S02", "Atenção: texto e ícone sobre o fundo do selo", "cor-atencao", "cor-atencao-fundo", T, "2.6, 9.1"],
  ["S03", "Erro: texto e ícone sobre o fundo do selo", "cor-erro", "cor-erro-fundo", T, "2.6, 10.6"],
  ["S04", "Informação: texto e ícone sobre o fundo do selo", "cor-info", "cor-info-fundo", T, "2.6"],
  ["S05", "Selo_IA: texto e ícone sobre o fundo do selo", "cor-ia", "cor-ia-fundo", T, "9.3"],
  // Cores_Status: texto direto sobre Card (mensagem de erro de campo, valor de KPI)
  ["S06", "Sucesso sobre Card", "cor-sucesso", "cor-branco", T, "2.6"],
  ["S07", "Atenção sobre Card", "cor-atencao", "cor-branco", T, "2.6"],
  ["S08", "Erro sobre Card (mensagem abaixo do campo)", "cor-erro", "cor-branco", T, "10.6"],
  ["S09", "Selo_IA sobre Card", "cor-ia", "cor-branco", T, "9.3"],
  ["S10", "Erro sobre seção alternada", "cor-erro", "cor-fundo-neutro", T, "10.6"],
  ["S11", "Sucesso sobre seção alternada", "cor-sucesso", "cor-fundo-neutro", T, "2.6"],
  ["S12", "Atenção sobre seção alternada", "cor-atencao", "cor-fundo-neutro", T, "2.6"],
  ["S13", "Erro sobre fundo da área de conteúdo", "cor-erro", "cor-fundo-app", T, "10.6"],
  ["S14", "Sucesso sobre fundo da área de conteúdo", "cor-sucesso", "cor-fundo-app", T, "2.6"],
  ["S15", "Atenção sobre fundo da área de conteúdo", "cor-atencao", "cor-fundo-app", T, "2.6"],
  // Componentes gráficos (3:1)
  ["C01", "Borda de campo, chip e botão secundário contra o Card", "cor-borda-campo", "cor-branco", C, "10.2"],
  ["C02", "Borda de campo contra o fundo da área de conteúdo", "cor-borda-campo", "cor-fundo-app", C, "10.2"],
  ["C03", "Borda de campo contra a seção alternada", "cor-borda-campo", "cor-fundo-neutro", C, "10.2"],
  ["C04", "Anel de foco sobre Card", "cor-marca", "cor-branco", C, "7.8"],
  ["C05", "Anel de foco sobre fundo da área de conteúdo", "cor-marca", "cor-fundo-app", C, "7.8"],
  ["C06", "Anel de foco sobre seção alternada", "cor-marca", "cor-fundo-neutro", C, "7.8"],
  ["C07", "Anel de foco sobre fundo marinho", "cor-destaque", "cor-marinho", C, "7.8"],
  ["C08", "Anel de foco sobre Barra_Aviso promocional", "cor-marinho", "cor-promocional", C, "7.8"],
  ["C09", "Borda de Card clicável em hover e foco", "cor-marca", "cor-branco", C, "8.6"],
  ["C10", "Borda lateral da linha selecionada", "cor-marca", "cor-info-fundo", C, "11.2"],
  ["C11", "Ícone de status sobre Card (sucesso)", "cor-sucesso", "cor-branco", C, "2.7"],
  ["C12", "Ícone de status sobre Card (atenção)", "cor-atencao", "cor-branco", C, "2.7"],
  ["C13", "Ícone de status sobre Card (erro)", "cor-erro", "cor-branco", C, "2.7"],
  ["C14", "Ícone de status sobre Card (informação)", "cor-info", "cor-branco", C, "2.7"],
  // Gráfico de barras (FE Req 20.6, components/grafico.css). O trilho (--cor-borda) é decorativo.
  ["G01", "Preenchimento da barra sobre Card", "cor-marca", "cor-branco", C, "2.8, 20.6"],
  ["G02", "Preenchimento da barra sobre fundo da área de conteúdo", "cor-marca", "cor-fundo-app", C, "2.8, 20.6"],
  ["G03", "Preenchimento da barra contra o trilho", "cor-marca", "cor-borda", C, "2.8, 20.6"],
  // Acento dos agentes (FE Req 22.3 e 22.5)
  ["A01", "Acento do Amigão sobre Card", "cor-marca", "cor-branco", C, "22.3"],
  ["A02", "Acento de Reviews + Alertas sobre Card", "cor-atencao", "cor-branco", C, "22.3"],
  ["A03", "Acento de Mercado sobre Card (variação escura do destaque)", "cor-destaque-escura", "cor-branco", C, "2.9, 22.3"],
  ["A04", "Acento de Reativação sobre Card", "cor-sucesso", "cor-branco", C, "22.3"],
  ["A05", "Acento do Amigão sobre marinho (barra lateral, Destaque_Agente)", "cor-marca-clara", "cor-marinho", C, "22.3"],
  ["A06", "Acento de Reviews + Alertas sobre marinho", "cor-atencao-clara", "cor-marinho", C, "22.3"],
  ["A07", "Acento de Mercado sobre marinho", "cor-destaque", "cor-marinho", C, "22.3"],
  ["A08", "Acento de Reativação sobre marinho", "cor-sucesso", "cor-marinho", C, "22.3"],
  ["A09", "Acento de Mercado sobre seção alternada", "cor-destaque-escura", "cor-fundo-neutro", C, "22.3"],
  ["A10", "Acento de Reviews + Alertas sobre seção alternada", "cor-atencao", "cor-fundo-neutro", C, "22.3"],
];

/** Combinações que o Painel não pode usar. Cada uma deve reprovar, para provar a regra. */
export const PROIBIDOS = [
  ["P01", "Branco sobre Cor_Promocional", "cor-branco", "cor-promocional", T, "2.5"],
  ["P02", "Cor_Destaque sobre Card branco", "cor-destaque", "cor-branco", T, "2.4"],
  ["P03", "Cor_Destaque sobre seção alternada", "cor-destaque", "cor-fundo-neutro", T, "2.4"],
  ["P04", "Cor_Promocional sobre Card branco", "cor-promocional", "cor-branco", T, "2.5"],
  ["P05", "Cor_Marca sobre marinho (ícone da barra lateral)", "cor-marca", "cor-marinho", C, "2.2"],
  ["P06", "Cor_Borda como borda de campo", "cor-borda", "cor-branco", C, "10.2"],
  ["P07", "Cor_Atencao sobre marinho", "cor-atencao", "cor-marinho", C, "22.3"],
];

const MINIMO = { [T]: 4.5, [G]: 3, [C]: 3 };

function canal(v) {
  const c = v / 255;
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

export function luminancia(hex) {
  const n = parseInt(hex.slice(1), 16);
  return 0.2126 * canal(n >> 16) + 0.7152 * canal((n >> 8) & 255) + 0.0722 * canal(n & 255);
}

export function razao(a, b) {
  const x = luminancia(a);
  const y = luminancia(b);
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

function avaliar(linhas) {
  return linhas.map(([id, uso, fg, bg, tipo, req]) => {
    const r = razao(PALETA[fg], PALETA[bg]);
    const minimo = MINIMO[tipo];
    return { id, uso, fg, bg, tipo, req, razao: r, minimo, passa: r >= minimo };
  });
}

const fmt = (n) => n.toFixed(2).replace(".", ",");

function tabela(linhas) {
  const out = [
    "| ID | Uso | Primeiro plano | Fundo | Tipo | Razão | Mínimo | Resultado | FE Req |",
    "|---|---|---|---|---|---|---|---|---|",
  ];
  for (const l of linhas) {
    out.push(
      `| ${l.id} | ${l.uso} | \`${l.fg}\` ${PALETA[l.fg]} | \`${l.bg}\` ${PALETA[l.bg]} | ${l.tipo} | ${fmt(l.razao)}:1 | ${fmt(l.minimo)}:1 | ${l.passa ? "passa" : "reprova"} | ${l.req} |`,
    );
  }
  return out.join("\n");
}

function tabelaPaleta() {
  const out = ["| Token | Valor |", "|---|---|"];
  for (const [k, v] of Object.entries(PALETA)) out.push(`| \`--${k}\` | ${v} |`);
  return out.join("\n");
}

/** Se `tokens.css` existir, confere que cada cor da paleta tem o mesmo valor nele. */
function divergenciasComTokens() {
  const aqui = dirname(fileURLToPath(import.meta.url));
  let css;
  try {
    css = readFileSync(join(aqui, "tokens.css"), "utf8");
  } catch {
    return null;
  }
  const erros = [];
  for (const [nome, valor] of Object.entries(PALETA)) {
    const m = css.match(new RegExp(`--${nome}:\\s*(#[0-9a-fA-F]{6})\\b`));
    if (!m) erros.push(`--${nome} ausente em tokens.css`);
    else if (m[1].toLowerCase() !== valor) erros.push(`--${nome}: tokens.css ${m[1]} difere da auditoria ${valor}`);
  }
  return erros;
}

const usos = avaliar(USOS);
const proibidos = avaliar(PROIBIDOS);
const falhasUso = usos.filter((l) => !l.passa);
const proibidosQuePassam = proibidos.filter((l) => l.passa);
const divergencias = divergenciasComTokens();

if (process.argv.includes("--md")) {
  console.log("### Combinações de uso\n");
  console.log(tabela(usos));
  console.log("\n### Combinações proibidas (devem reprovar)\n");
  console.log(tabela(proibidos));
  console.log("\n### Paleta auditada\n");
  console.log(tabelaPaleta());
} else {
  console.log(`Combinações de uso: ${usos.length}, reprovadas: ${falhasUso.length}`);
  console.log(`Combinações proibidas: ${proibidos.length}, que passariam por engano: ${proibidosQuePassam.length}`);
  for (const l of falhasUso) console.log(`  REPROVA ${l.id} ${l.uso}: ${fmt(l.razao)}:1 (mínimo ${fmt(l.minimo)}:1)`);
  for (const l of proibidosQuePassam) console.log(`  PROIBIDO PASSA ${l.id} ${l.uso}: ${fmt(l.razao)}:1`);
  if (divergencias === null) console.log("tokens.css: ainda não existe, conferência ignorada");
  else if (divergencias.length) divergencias.forEach((e) => console.log(`  TOKENS ${e}`));
  else console.log("tokens.css: todas as cores conferem com a auditoria");
}

const ok = !falhasUso.length && !proibidosQuePassam.length && !(divergencias && divergencias.length);
process.exit(ok ? 0 : 1);
