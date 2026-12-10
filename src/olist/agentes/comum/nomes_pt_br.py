"""Listas de apoio à detecção de nomes de pessoa no texto livre (Req 11.9; design, Reviews S2).

O design manda detectar nomes por "lista de padrões e regras de capitalização", sem NLP externo,
e revisar a lista no PDCA. Estas listas são o ponto de revisão: acrescentar ou tirar uma palavra
não exige mexer na lógica do Mascarador_PII.

Todas as palavras estão em minúsculas e sem acento (o Mascarador normaliza o texto do mesmo jeito
antes de comparar).

Origem da lista inicial: prenomes e sobrenomes brasileiros comuns, mais os prenomes que aparecem
em assinaturas e apresentações no texto livre das avaliações do Dataset_Olist. Nenhum nome
completo de cliente do dataset é guardado aqui, só o prenome, porque o prenome sozinho não
identifica ninguém.

Quatro conjuntos de nomes, por risco de confundir nome com palavra comum:

* ``PRENOMES``: viram máscara em qualquer caixa e em qualquer posição ("joão", "João", "JOÃO").
* ``PRENOMES_AMBIGUOS``: também são palavras comuns ("clara", "rosa", "marina", "tais"). Só viram
  máscara com maiúscula (e sem estar toda em maiúsculas) e com outro nome ao lado, ou depois de uma
  pista de nome ("Olá", "Att"). Sozinhas ficam, porque "cor Rosa" e "5 DIAS" são comuns.
* ``SOBRENOMES``: viram máscara quando começam com maiúscula.
* ``SOBRENOMES_AMBIGUOS``: também são palavras comuns ("costa", "dias", "lima", "rocha"). Mesma
  regra dos prenomes ambíguos.

Nada disso vale depois de "São", "Santo" e "Santa" (``LUGARES_SANTOS``): "São Paulo" é lugar.

``NAO_NOMES`` lista palavras que, escritas com maiúscula, não devem ser tomadas por nome quando
só a capitalização indica o nome (depois de "olá", "obrigado", "att" e de uma lista parcial de
nomes). Saiu das palavras com maiúscula mais frequentes no texto livre do dataset (verbos de
abertura de frase, elogios, lojas e transportadoras).
"""

from __future__ import annotations

from typing import Final


def _palavras(texto: str) -> frozenset[str]:
    return frozenset(texto.split())


PRENOMES: Final[frozenset[str]] = _palavras(
    """
    adao adelaide ademir adriana adriano alan alberto aldo alessandra alex alexandra
    alexandre alice aline alisson amanda amaury ana anderson andre andrea andreia andressa
    angela aninha anita antonia antonio aparecida arlete arquimedes augusto beatriz benedito
    bernardo bianca bruna bruno caio camila camilo carla carlos carolina cassia catarina
    cecilia celia celso cesar cintia claudia claudio cleber cleide cristiane cristiano
    cristina daiane daniel daniela davi debora deise denise diego diogo douglas edgar
    edilson edmilson edna edson eduardo elaine elenice eliana eliane eliani elias elisa
    elisangela elizabete elizabeth elizane elton elza emerson emilia enedina erica erick
    estevao eunice evelyn everton fabiana fabio fabricio fagner fatima felipe fernanda
    fernando flavia flavio francisca francisco gabriel gabriela gabrielle george geraldina
    geraldo gerson gilberto gilmar gilson giovana gisele guilherme gustavo heitor helder
    helena helio henrique hilda hugo igor ilsa ingrid irene isabel isabela isabella israel
    ivan ivete ivo ivone jair janaina jandira janieide jaqueline jeferson jefferson jessica
    joana joao joaquim joice jonas jonathan jorge jose josiane julia juliana julio junior
    jussara kamila karina katia kelly kleber larissa laudenir laura leandro leila leonardo
    leticia lilian liliane lincoln livia lourdes lucas lucia luciana luciano luciene luis
    luisa luiz luiza luzia magda manoel manuel mara marcela marcelo marcia maria
    mariana marilia mario marlene marta mateus matheus mauricio mauro mayara meire melissa
    michel michele milena milton miriam mirley moises monica nadia nair nataila natalia
    natanael nayara nelma nelson neusa nicole nilton nilza noemi olga osvaldo otavio pamela
    paola patricia patrick paula paulino paulo pedro priscila rafael rafaela raimundo ramon
    raquel raul rebeca regina reinaldo renan renata renato ricardo rita roberta roberto
    rodrigo rogerio ronaldo ronan rosana rosangela rosemeire rosimeire rubens rute sabrina
    salete samara samuel sandra sandro sara saulo sebastiao selma sergio sheila sileda
    sileide silvana silvania silvia silvio silzete simone sirlei soila solange sonia stela
    sueli suzana talita tania tatiana tatiane teresa terezinha thais thamires thiago
    tiago valdir valdirene valeria vanderlei vanessa vilma vinicius vitor viviana viviane
    wagner waleska walter wanderson wanessa washington welington wellington wesley william
    wilson yara yasmin yuri zelia zilda zuleica
    """
)

PRENOMES_AMBIGUOS: Final[frozenset[str]] = _palavras(
    """
    margarida tais bela branca carmo clara cristal dom esperanca flor gloria graca iris jesus
    lua luz marcos marina mel paz perola pilar rosa sol vera vitoria
    """
)

SOBRENOMES: Final[frozenset[str]] = _palavras(
    """
    albuquerque almeida alves andrade araujo azevedo barbosa batista bezerra borges cardoso
    carvalho cavalcante cavalcanti correia duarte fernandes ferreira freitas gomes goncalves
    guimaraes lopes marques martins medeiros mello melo mendes miranda monteiro moreira
    moura nascimento nogueira nunes oliveira pereira pires resende rezende ribeiro rodrigues
    santos silva siqueira soares sousa souza tavares teixeira vieira xavier
    """
)

SOBRENOMES_AMBIGUOS: Final[frozenset[str]] = _palavras(
    """
    barros campos castro coelho costa cruz cunha dias farias franco lacerda lima lins
    machado moraes morais neves pacheco pinto ramos reis rocha santana
    """
)

#: Palavras com maiúscula que não são nome (ver o texto do módulo). Inclui as palavras de pista,
#: para que "Obrigado" ou "Att" não sejam tomadas pelo nome que vem depois delas.
NAO_NOMES: Final[frozenset[str]] = _palavras(
    """
    abraco abracos abs achei adorei adoro agradeco aguardando aguardo ainda alem amazon amei
    americana americanas antes apenas apesar aqui ate atenciosamente atendeu atendimento att
    beijo beijos bem boa bom brasil cancelei chegou cliente com como compra comprei compro
    conforme cordialmente correios cumpriu demora demorou dentro depois deu dia embora
    empresa entrega entregaram entregou entregue era esperava espero essa esse esta estao
    estou excelente falta faltou fiquei fiz foi fui gostaria gostei gosto grata grato houve
    indico justica linda lindo livre loja lojas magalu mais mas material melhor mercado
    mercadoria meu minha mto muita muito nada nao natal noite nota nunca obg obgd obgda
    obrigada obrigado oi ola olist otima otimo pac paguei para parabens pedi pedido pelo
    pessima pessimo poderia por prazo preciso preco primeira procon produto produtos
    qualidade quando quero rapida rapidez rapido realizei recebi recebido recomendo
    satisfeita satisfeito sedex sem sempre servico shopee show sim site solicitei sou super
    tarde tive top tudo uma valeu vcs veio vendedor vou
    """
)

#: Palavras que encerram o nome dito depois de "meu nome é", "me chamo" etc.
FIM_DE_APRESENTACAO: Final[frozenset[str]] = _palavras(
    """
    ainda aqui com comprei e estou eu fiz gostaria mas nao para pedi pois por porem porque
    pra que queria recebi sem sou tenho venho
    """
)

#: Partículas que ligam partes de um nome ("Maria da Silva").
PARTICULAS: Final[frozenset[str]] = frozenset({"de", "da", "do", "das", "dos"})

#: Palavra que, antes de um nome, indica lugar: "São Paulo", "Santa Maria", "Santo André".
LUGARES_SANTOS: Final[frozenset[str]] = frozenset({"sao", "santo", "santa"})
