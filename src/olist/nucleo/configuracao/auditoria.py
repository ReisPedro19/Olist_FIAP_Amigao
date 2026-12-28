"""Registro das alterações de configuração no Log_Estruturado (tarefa 22.1; Req 44.10, 30.8).

Toda versão nova criada pelo Console_Admin (edição, rollback, Perfis_LLM e Modo_Simulado) grava
o evento ``config_alterada`` com o responsável, o item, a versão criada e, para cada campo que
mudou, o caminho, o valor anterior e o novo.

Segredos nunca entram (Req 32.4, 44.10). A configuração já recusa valor com cara de chave de API
(``segredo_em_configuracao``), mas a omissão vale de novo aqui, em duas camadas:

- o valor de um campo cujo nome é de segredo (``token``, ``api_key``, ``senha``...) vira
  ``[omitido]``, pela mesma regra de nome de ``omitir_segredos``;
- todo texto com formato de chave de API vira ``[omitido]``, pelo padrão do contrato.

``segredo_ref`` é o NOME do segredo e continua visível, como no Console (Req 32.7).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Final

from olist.nucleo.configuracao.versoes import Diferenca, VersaoConfiguracao, diferencas
from olist.observabilidade.log_estruturado import LogEstruturado, omitir_segredos

EVENTO_CONFIG_ALTERADA: Final = "config_alterada"
ACAO_CONFIG_ALTERADA: Final = "alterar_configuracao"


def _ultimo_segmento(caminho: str) -> str:
    """``llm.fallback[0]`` dá ``fallback``, ``perfis[openai].segredo_ref`` dá ``segredo_ref``."""
    folha = caminho.rsplit(".", 1)[-1]
    return folha.split("[", 1)[0] or folha


def valor_sem_segredo(caminho: str, valor: Any) -> Any:
    """Valor de um campo do diff sem segredo, julgando também o nome do campo (Req 44.10)."""
    chave = _ultimo_segmento(caminho)
    return omitir_segredos({chave: valor})[chave]


def diff_sem_segredos(itens: Iterable[Diferenca]) -> list[dict[str, Any]]:
    """Diff no formato do contrato (``caminho``, ``anterior``, ``novo``), sem segredos."""
    return [
        {
            "caminho": d.caminho,
            "anterior": valor_sem_segredo(d.caminho, d.anterior),
            "novo": valor_sem_segredo(d.caminho, d.novo),
        }
        for d in itens
    ]


def registrar_alteracao(
    log: LogEstruturado,
    *,
    correlacao: str,
    ator: str,
    versao: VersaoConfiguracao,
    anterior: Mapping[str, Any],
    origem: str,
    rollback_de: int | None = None,
) -> list[dict[str, Any]]:
    """Grava ``config_alterada`` com os campos que ``versao`` mudou em relação a ``anterior``.

    ``anterior`` é o conteúdo do mesmo item na versão que a nova substituiu. ``origem`` diz qual
    operação do Console criou a versão (``edicao``, ``rollback``, ``perfis_llm`` ou
    ``modo_simulado``). Devolve as alterações gravadas, para quem chamou conferir.
    """
    alteracoes = [
        {"campo": a["caminho"], "anterior": a["anterior"], "novo": a["novo"]}
        for a in diff_sem_segredos(diferencas(anterior, versao.conteudo))
    ]
    log.registrar(
        correlacao=correlacao,
        evento=EVENTO_CONFIG_ALTERADA,
        versao_config=versao.versao,
        acao=ACAO_CONFIG_ALTERADA,
        resultado={"versao_criada": versao.versao},
        detalhes={
            "responsavel": ator,
            "item": versao.agente_id,
            "origem": origem,
            "rollback_de": rollback_de,
            "alteracoes": alteracoes,
        },
    )
    return alteracoes
