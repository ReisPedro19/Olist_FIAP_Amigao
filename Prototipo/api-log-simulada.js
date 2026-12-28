/**
 * Servidor simulado das leituras administrativas da tela Log/Auditoria (tarefa principal 22.3).
 *
 * Faz, sem rede, o papel de `GET /v1/indicadores` (contrato 1.16.0) e de `GET /v1/admin/pdca` (PR #433,
 * `docs/decisoes/pdca-checkpoint.md`). `api-simulada.js` junta estas operações às demais e só baixa este módulo
 * na primeira chamada (`import()`), como faz com `api-admin-simulada.js`. Cada operação devolve o corpo da
 * resposta 200 e os erros rejeitam com `ErroDaApi`.
 *
 * Referência: `src/olist/api/rotas/indicadores.py` e, no PR #433, `src/olist/api/rotas/pdca.py`. A simulação
 * repete só o que a tela mostra:
 *  - só o Administrador: outro papel dá 403 `ACESSO_NEGADO` (Decisão B);
 *  - `periodo` fora de `AAAA-MM` dá 400 `REQUISICAO_INVALIDA` com `{campo: "periodo", motivo: "formato_invalido"}`;
 *  - sem `periodo`, vale o mês da Data_Referencia. O exemplo só tem esse mês: outro mês responde `itens` vazio
 *    (premissa LA-P8). O servidor mede os meses anteriores;
 *  - a lista do PDCA vem do mês mais recente ao mais antigo, com o retrato gravado na abertura (PD-P4). A
 *    simulação não abre checkpoint novo: a Data_Referencia do exemplo não muda;
 *  - cenário "vazio": listas sem itens.
 *
 * Nenhum cálculo usa a data atual: a Data_Referencia vem do exemplo.
 */
import { INDICADORES_EXEMPLO, PDCA_EXEMPLO } from "./dados/log-exemplo.js";

const PERIODO = /^\d{4}-(0[1-9]|1[0-2])$/;
const clonar = (o) => structuredClone(o);

/**
 * @param {object} o
 * @param {(codigo:string, mensagem:string, detalhes?:Array)=>Error} o.erro fábrica de `ErroDaApi`
 * @param {(fn:Function)=>Promise} o.ler envelope de leitura da simulação (atraso, cenário "erro", cópia)
 * @param {()=>boolean} o.vazio verdadeiro no cenário "vazio"
 * @param {string|null} o.dataReferencia Data_Referencia do exemplo (`AAAA-MM-DD`)
 */
export function criarLogSimulado({ erro, ler, vazio = () => false, dataReferencia }) {
  const exigirAdmin = (papel) => {
    if (papel !== "administrador") throw erro("ACESSO_NEGADO", "Seu perfil não tem acesso a este recurso.");
  };
  const mesDaReferencia = typeof dataReferencia === "string" ? dataReferencia.slice(0, 7) : null;
  const indicadores = INDICADORES_EXEMPLO.map((i) => ({ ...clonar(i), data_referencia: dataReferencia }));
  return {
    operacoes: {
      /** `GET /v1/indicadores` (`consultar_indicadores`). */
      consultarIndicadores: ({ papel, periodo } = {}) =>
        ler(() => {
          exigirAdmin(papel);
          if (periodo !== undefined && (typeof periodo !== "string" || !PERIODO.test(periodo))) throw erro("REQUISICAO_INVALIDA", "O período não é válido.", [{ campo: "periodo", motivo: "formato_invalido" }]);
          const efetivo = periodo ?? mesDaReferencia;
          const temDados = efetivo !== null && efetivo === mesDaReferencia && !vazio();
          return { periodo: efetivo, itens: temDados ? clonar(indicadores) : [] };
        }),
      /** `GET /v1/admin/pdca` (`listar_pdca`). */
      listarPdca: ({ papel } = {}) =>
        ler(() => {
          exigirAdmin(papel);
          return { itens: vazio() ? [] : clonar(PDCA_EXEMPLO) };
        }),
    },
  };
}
