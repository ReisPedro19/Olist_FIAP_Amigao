# Gate 15.7: critérios do Reviews + Alertas (D-R1 a D-R5)

Tarefa principal 15.7 · issue #210 · Requisitos 10.3, 13.7, 13.9, 23.1 e 41.14 · Dono: `product-owner` · Revisão: `seguranca-lgpd`.

Entrada: critérios provisórios do design principal, replicados em `docs/governanca/decisoes-agentes.md` (seção 6). A decisão abaixo é do usuário.

Resultado do gate: o usuário **aceitou os critérios D-R1 a D-R5 como estão**, os provisórios do design, sem mudança. Nenhum requisito, design ou contrato muda por este gate. A tarefa 15.3 (S4 e S5 do Reviews) pode começar.

| ID | Tema | Critério aceito | Requisitos e propriedades | Onde o valor vive |
|---|---|---|---|---|
| D-R1 | Dúvida | O S5 escala por dúvida quando `contraditorio = true`, ou `confianca_clf < 0,6`, ou a classificação está ausente | 13.9, 48.7, Property 18 | `reviews_alertas.roteamento.limiar_duvida_confianca` (0,6) |
| D-R2 | Tom agressivo | O S3 devolve `tom_agressivo`. O S5 escala com `tom_severo` quando `tom_agressivo = true` OU o texto mascarado contém termo da lista `agressivo`. O opt-out preventivo automático exige os dois ao mesmo tempo | 13.7, 23.1, Property 50 | Termos: `config/sinteticos.yaml`, `termos.agressivo` (tabela `sinteticos_termos`, tipo `agressivo`) |
| D-R3 | Categoria crítica | `categorias_criticas` fica vazia por padrão até a Olist definir. Categoria da lista eleva a severidade do atraso a "alta" | 10.3 | `categorias_criticas` em `config/agentes/reviews_alertas.yaml` (tarefa 7.8) |
| D-R4 | Severidade | Três valores: `baixa` (1 a 3 dias), `media` (4 a 7) e `alta` (acima de 7 ou categoria crítica). `leve` vira `baixa` | 10.3, FE Req 9.2, Property 16 | `reviews_alertas.severidade` (limites de 3 e 7 dias) |
| D-R5 | Caixa de entrada | Ordem: `escalado` primeiro, depois severidade (`alta`, `media`, `baixa`), depois o caso aberto há mais tempo | 41.14, 48.4, Property 67 | Regra de ordenação da caixa, sem parâmetro. Testada pela Property 67 |

## Calibração antes do piloto (D23)

Os valores abaixo seguem como padrão provisório e ficam abertos na D23 de `docs/governanca/decisoes-agentes.md` (seção 8):

- a lista de termos agressivos (`termos.agressivo`), fechada como provisória para a demonstração;
- `categorias_criticas`, vazia até a Olist definir;
- o limiar de dúvida 0,6.

A mudança de qualquer um desses valores passa pelo Serviço de Configuração: gera nova versão, com comparação e rollback (Req 30). Não exige mudança de código.

## Fora deste gate

D-R4 e D-R5 são regras de vocabulário e de ordem, sem calibração prevista. Uma mudança nelas altera requisito e exige nova aprovação do usuário (Req 45.8).
