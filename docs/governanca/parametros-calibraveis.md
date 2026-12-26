# Parametros_Calibraveis e revisão mensal do PDCA

Tarefa principal 7.8. Dono: `dev-backend`. Revisão: `product-owner` e `seguranca-lgpd`.
Requisitos: 48.2, 22.12, 16.14, 16.15, 19.14, 10.3, 13.9, 20.14, 47.3, 47.6, 47.7.

Todo limiar de decisão dos agentes é lido da Configuracao_Agente (Req 48.2). Nenhum aparece como literal no código: o teste `tests/nucleo/configuracao/test_parametros_calibraveis.py` confere isso. Os valores moram em `config/global.yaml` e `config/agentes/*.yaml`, e esta tabela os registra para a revisão mensal. O checkpoint PDCA (tarefa 21.4, Req 22.12) lista cada linha abaixo, com o valor efetivo e a origem (`nucleo/configuracao/parametros.py`), e só fecha com todas registradas como mantidas ou alteradas, com responsável. Valor alterado vira Versao_Configuracao (Req 22.5, 30.1).

A coluna "Padrão" é o valor dos arquivos de `config/`. Um teste confere que ela, o catálogo em `parametros.py` e os YAML dizem a mesma coisa. "Estado" mostra se o valor vem do requisito (**requisito**) ou é provisório e depende de decisão aberta (**provisório**).

Fora desta lista, por serem premissas técnicas e não limiares de decisão: temperatura, `max_tokens`, timeouts, retentativas e `orcamento_llm` da Configuracao_Global (D8). Eles seguem o mesmo fluxo de versão, mas a revisão do PDCA os trata como configuração operacional.

## Tabela

| Config | Caminho | Padrão | Requisito | Estado |
|---|---|---|---|---|
| global | `limites.amostra_minima` | `30` | 28.4, 29.6 | requisito |
| global | `ia_habilitada` | `true` | 47.7 | requisito |
| global | `retencao_dias.log_estruturado` | `null` | 47.3 | provisório (`<definir>`, encarregado de dados) |
| global | `retencao_dias.caso_review` | `null` | 47.3 | provisório (`<definir>`) |
| global | `retencao_dias.grupo_reativacao` | `null` | 47.3 | provisório (`<definir>`) |
| global | `retencao_dias.reativacao_mensagem` | `null` | 47.3 | provisório (`<definir>`) |
| global | `retencao_dias.opt_out` | `null` | 47.3 | provisório (`<definir>`) |
| global | `rate_limit.requisicoes_por_minuto` | `null` | 47.6 | provisório (`<definir>`) |
| amigao | `limites.amostra_minima` | `30` | 4.7, 5.5, 28.4 | requisito (herdado da Global) |
| amigao | `risco.prob_atraso_media` | `0.05` | 6.3 | requisito |
| amigao | `risco.prob_atraso_alta` | `0.15` | 6.3 | requisito |
| amigao | `frete.sinal_pesa_pct` | `20` | 5.4 | requisito |
| amigao | `confianca.n_alta` | `30` | 7.3 | requisito |
| amigao | `confianca.n_media` | `10` | 7.3 | requisito |
| amigao | `confianca.rota_alta` | `200` | 6.4 | requisito |
| amigao | `confianca.rota_media` | `30` | 6.4 | requisito |
| amigao | `sinais.validade_risco_logistico_alto_dias` | `90` | 20.14, F-D4 | provisório (`<definir>`) |
| amigao | `sinais.validade_atendimento_recentemente_aberto_dias` | `30` | 20.14, D-O2, F-D4 | provisório (`<definir>`) |
| amigao | `padrao_recorrente.janela_dias` | `30` | R-10 | provisório (`<definir>`) |
| amigao | `padrao_recorrente.limiar_analises_risco_alto` | `3` | R-10, F-D3 | provisório (`<definir>`) |
| amigao | `parametros_amigao.fator_cubagem` | `6000` | 3.6, 3.7 | requisito |
| amigao | `parametros_amigao.tempo_estimado_sql_regra_ms` | `1000` | 9, 33.4 | requisito |
| amigao | `parametros_amigao.faixas_cubagem` | `[4000, 12837]` | 5.1, 3.12 | provisório (`<definir>`, o product-owner confirma) |
| reviews_alertas | `limites.max_frases` | `4` | 14.1, 14.10 | requisito |
| reviews_alertas | `severidade.limite_baixa_dias` | `3` | 10.3 | requisito |
| reviews_alertas | `severidade.limite_media_dias` | `7` | 10.3 | requisito |
| reviews_alertas | `severidade.categorias_criticas` | `[]` | 10.3, D-R3, D23 | provisório (lista vazia até a Olist definir) |
| reviews_alertas | `roteamento.score_limiar` | `2` | 13.2 | requisito |
| reviews_alertas | `roteamento.confianca_zera_score` | `0.4` | 13.3 | requisito |
| reviews_alertas | `roteamento.limiar_duvida_confianca` | `0.6` | 13.9, 48.7, D-R1, D23 | provisório |
| reviews_alertas | `padrao_recorrente.janela_dias` | `30` | R-10 | provisório (`<definir>`) |
| reviews_alertas | `padrao_recorrente.limiar_casos` | `5` | R-10, F-D3 | provisório (`<definir>`) |
| reviews_alertas | `padrao_recorrente.limiar_taxa_atraso` | `0.2` | R-10, F-D3 | provisório (`<definir>`) |
| mercado | `limites.amostra_minima` | `30` | 16.4, 28.4 | requisito (herdado da Global) |
| mercado | `ranking.limiar_concentracao` | `0.675` | 16.11, 16.14 | requisito |
| mercado | `ranking.corte_por_categoria` | `2` | 16.12, 16.14 | requisito |
| mercado | `ranking.exposicao_minima` | `1` | 16.13, 16.14 | requisito |
| mercado | `ranking.confianca_n_alta` | `200` | 16.8, 16.20 | requisito |
| mercado | `ranking.pesos.demanda` | `0.5` | 16.6, 16.15, D-M1 | provisório (D4) |
| mercado | `ranking.pesos.espaco` | `0.3` | 16.6, 16.15, D-M1 | provisório (D4) |
| mercado | `ranking.pesos.concorrencia` | `0.2` | 16.6, 16.15, D-M1 | provisório (D4) |
| mercado | `sazonalidade.limiar_media` | `0.2` | 16.3 | requisito |
| mercado | `sazonalidade.limiar_alta` | `0.4` | 16.3 | requisito |
| reativacao | `frequencia_mensal_max` | `1` | 19.13, 19.14 | requisito |
| reativacao | `grupo_controle.proporcao_controle` | `0.1` | 22.9, D16 | requisito |
| reativacao | `oferta.coocorrencia_minima` | `30` | 19.1, D-A1 | requisito |
| reativacao | `oferta.cupom` | `"piso_da_alcada"` | 19.2, D-A2, D24 | provisório |

## Regras de coerência aplicadas na validação

O Serviço de Configuração rejeita com `limiar_invalido` (`regras.py`): `limite_baixa_dias` maior ou igual a `limite_media_dias` (10.3), `prob_atraso_media` maior ou igual a `prob_atraso_alta` (6.3), `n_media` maior ou igual a `n_alta` (7.3), `rota_media` maior ou igual a `rota_alta` (6.4), `limiar_media` maior ou igual a `limiar_alta` da sazonalidade (16.3), pesos do `score_comb` negativos ou de soma diferente de 1 (16.15) `amostra_minima` menor que 1 (29.6) e `confianca_n_alta` menor que a `amostra_minima` efetiva, incluindo a da Global e a do subagente (16.20).

## Pendências desta tarefa

- Resolvido pelo `arquiteto-python`: `ParametroCalibravelRevisao.nome` do OpenAPI (`/v1/admin/pdca`) deixou de ser enum de seis nomes. É o caminho completo `<id da configuração>.<caminho>` (por exemplo `mercado.ranking.limiar_concentracao`, `global.limites.amostra_minima`), conferido por padrão de texto. `valor_efetivo` e `novo_valor` aceitam número, booleano, texto, lista de textos e nulo. O servidor (tarefa 21.4) responde 422 `CONFIG_INVALIDA` para nome fora de `PARAMETROS_CALIBRAVEIS`. Os 45 itens do catálogo casam com o padrão. Os nomes curtos antigos deixam de valer, e nenhum consumidor os usava.
- O resumo de até 2 frases do Redator_Review (14.1) e o limite de 300 caracteres da mensagem de reativação (19.6) ainda não têm campo próprio no esquema. `limites.max_frases` do Reviews vale 4, o da resposta sugerida.
- Os pontos do score de risco (2, 1 e 1, Req 13.1) são regra fixa do requisito, e não parâmetro.
- `<definir>` para o `product-owner` (achado 35): `limites_requisicao.max_texto_editado` (padrão provisório 2000 caracteres) e `limites_requisicao.max_corpo_bytes` (padrão provisório 16384 bytes) limitam `POST /v1/acoes`. Ficam em `config/global.yaml` e no contrato `comum.json`, fora do catálogo `PARAMETROS_CALIBRAVEIS` até a confirmação. O `arquiteto-python` precisa registrar no OpenAPI a resposta 422 `REQUISICAO_INVALIDA` de `/v1/acoes` (hoje o contrato reserva 400 para erro de forma).
- `<definir>` para o `product-owner` (tarefa 13.8): `reversao.janela_minutos` (padrão provisório 15 minutos) é a janela do "desfazer" de `POST /v1/acoes/{id_acao_revertida}/reversao`, medida no relógio injetado. Fica em `config/global.yaml` e no contrato `comum.json`, fora do catálogo `PARAMETROS_CALIBRAVEIS` até a confirmação.
