# contratos/configuracao

JSON Schemas (draft 2020-12) da configuração declarativa. Dono: arquiteto-python. Tarefa 2.3 (Req 28.3, 28.4, 31.4, 32.2, 33.1, 34.2).

| Arquivo | Valida |
|---|---|
| `configuracao_global.json` | `config/global.yaml`. Exige todos os campos obrigatórios (Req 29.1). |
| `configuracao_agente.json` | `config/agentes/<agente>.yaml`. Campos opcionais (herança, Req 29.3). `#/$defs/efetiva` valida a configuração já resolvida. |
| `perfil_llm.json` | Um Perfil_LLM. |
| `perfis_llm.json` | `config/perfis_llm.yaml` (lista de `perfil_llm.json`). |
| `comum.json` | `$defs` reutilizados. Não valida documentos. |

Os `$id` apontam para o caminho do arquivo em `main` no GitHub, e os `$ref` entre arquivos são relativos a eles. Para carregar sem rede, registre os cinco arquivos no `referencing.Registry` pelo `$id` (ver `jsonschema` 4.x).

## Regras que o JSON Schema não expressa

O Serviço de Configuração (tarefa 9.x) aplica estas regras depois do esquema. A coluna Motivo traz o código de rejeição do design.

| Regra | Motivo | Req. |
|---|---|---|
| `llm.perfil` e cada item de `llm.fallback` existem em `perfis_llm`, sem repetir o perfil ativo | (a definir pelo dev-backend) | 33.1 |
| Fluxo com `classificacao_dado: dado_sensivel` só aceita perfil e fallback com `local: true`. O esquema do perfil impede que provedor de nuvem se declare local | `perfil_externo_nao_permitido` | 35.5, 35.6 |
| `timeout_total_ms >= timeout_ms` | (a definir) | 33.3 |
| Amigão: soma de `timeout_total_ms` da cadeia do S6 mais `tempo_estimado_sql_regra_ms` <= 3000 ms | `orcamento_latencia_excedido` | 33.4, 33.5 |
| Ids de `perfis` únicos | (a definir) | 31.4 |
| Varredura de todos os valores do arquivo por padrão de chave de API (o esquema cobre só os campos de texto livre e de referência) | `segredo_em_configuracao` | 32.3 |
| Falha de `minimum` em `limites.amostra_minima` | `limiar_invalido` | 29.6 |
| Provedor fora do `enum` | `provedor_nao_suportado` | 31.7 |
| Chave presente em `llm`, `prompt`, `guardrails` etc. de subagente SQL ou REGRA | `llm_nao_permitido` | 29.5 |
| Segredo referenciado ausente no Cofre_Segredos | perfil `indisponivel` | 32.6 |
| Teste de conexão falho | ativação impedida | 34.6 |
