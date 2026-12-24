# config/agentes

Uma Configuracao_Agente em YAML por agente e por Subagente_IA (Req 28.1, 28.2), por exemplo
`amigao.yaml`, `reviews_alertas.yaml`, `mercado.yaml` e `reativacao.yaml`.
Cada agente herda da Configuracao_Global (`../global.yaml`) os campos que não definir (Req 29.3).
Os quatro arquivos existem desde a tarefa 7.8 (`amigao.yaml`, `reviews_alertas.yaml`, `mercado.yaml` e `reativacao.yaml`). Cada um traz os limiares de decisão do agente como Parametros_Calibraveis (Req 48.2) e o tipo de cada subagente. Todo arquivo de agente tem `tipo: agente`, e os subagentes ficam em `subagentes`. A tabela dos parâmetros para a revisão do PDCA está em `docs/governanca/parametros-calibraveis.md`. Dono: dev-backend, com o engenheiro-ia nos campos de LLM.

## Parâmetros calibráveis novos (tarefa 2.5)
Trechos de exemplo, validados por `contratos/configuracao/configuracao_agente.json`. Os valores são os padrões provisórios do design.

```yaml
# mercado.yaml (Req 16.6, 16.15; D4 aberta para a Olist)
agente: mercado
tipo: agente
ranking:
  limiar_concentracao: 0.675
  corte_por_categoria: 2
  exposicao_minima: 1
  confianca_n_alta: 200                                    # Req 16.8, 16.20; não menor que limites.amostra_minima
  pesos: {demanda: 0.5, espaco: 0.3, concorrencia: 0.2}   # cada peso de 0 a 1, soma igual a 1
```

```yaml
# reviews_alertas.yaml (Req 10.3, D-R3, D23)
agente: reviews_alertas
tipo: agente
severidade:
  limite_baixa_dias: 3
  limite_media_dias: 7
  categorias_criticas: []   # vazia até a Olist definir a lista
```

