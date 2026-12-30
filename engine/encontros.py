"""
Dificuldade dos encontros por Nível de Desafio: "5 monstros de ND 7 são um encontro Impossível para 4
aventureiros de nível 5".

O método é o da calculadora que o Mestre usa (kastark.co.uk/rpgs/encounter-calculator-5th), que segue o Guia do
Mestre de 2014: cada ND tem um peso; o total é multiplicado conforme a quantidade de monstros e o tamanho do
grupo e comparado com os limites do nível. Os pesos são internos: o Mestre e a IA só veem ND, quantidade,
aventureiros e nível. "Impossível" não existe na calculadora: aqui é o que passa do triplo do limite de Letal,
o máximo que ela sugere até para grupos muito experientes.
"""
import itertools

import engine.fichas as fichas
from core.i18n import tc

TRIVIAL, FACIL, MEDIO, DIFICIL, LETAL, IMPOSSIVEL = GRAUS = ("trivial", "facil", "medio", "dificil", "letal", "impossivel")
JOGADORES_PADRAO = 4
VEZES_LETAL_IMPOSSIVEL = 3

PESO_POR_ND = dict(zip(fichas.NIVEIS_DE_DESAFIO, (
    10, 25, 50, 100, 200, 450, 700, 1100, 1800, 2300, 2900, 3900, 5000, 5900, 7200, 8400, 10000, 11500, 13000, 15000, 18000,
    20000, 22000, 25000, 33000, 41000, 50000, 62000, 75000, 90000, 105000, 120000, 135000, 155000)))
# Nível -> limite por aventureiro em que o encontro passa a ser Fácil, Médio, Difícil e Letal
LIMITES_POR_NIVEL = {
    1: (25, 50, 75, 100), 2: (50, 100, 150, 200), 3: (75, 150, 225, 400), 4: (125, 250, 375, 500), 5: (250, 500, 750, 1100),
    6: (300, 600, 900, 1400), 7: (350, 750, 1100, 1700), 8: (450, 900, 1400, 2100), 9: (550, 1100, 1600, 2400),
    10: (600, 1200, 1900, 2800), 11: (800, 1600, 2400, 3600), 12: (1000, 2000, 3000, 4500), 13: (1100, 2200, 3400, 5100),
    14: (1250, 2500, 3800, 5700), 15: (1400, 2800, 4300, 6400), 16: (1600, 3200, 4800, 7200), 17: (2000, 3900, 5900, 8800),
    18: (2100, 4200, 6300, 9500), 19: (2400, 4900, 7300, 10900), 20: (2800, 5700, 8500, 12700)}
# A partir de quantos monstros o encontro sobe um degrau, e o multiplicador de cada degrau. Os dois extremos
# só são usados por grupos grandes (um degrau abaixo) e pequenos (um acima).
DEGRAUS_DE_QUANTIDADE = (1, 2, 3, 7, 11, 15)
MULTIPLICADORES = (0.5, 1, 1.5, 2, 2.5, 3, 4, 5)
QUANTIDADES_NO_PROMPT = (1, 2, 4, 6, 8)
CAPANGAS_NO_PROMPT = (2, 4, 6)


def _nivel(nivel) -> int:
    return min(20, max(1, int(nivel)))


def multiplicador(monstros: int, jogadores: int) -> float:
    """Mais monstros = mais ataques por rodada; grupos de até 2 sofrem mais com isso, e os de 6 ou mais, menos."""
    degrau = sum(monstros >= minimo for minimo in DEGRAUS_DE_QUANTIDADE)
    return MULTIPLICADORES[degrau + (1 if jogadores < 3 else -1 if jogadores >= 6 else 0)]


def dificuldade(criaturas, nivel: int, jogadores: int) -> str:
    """O grau do encontro para [(ND, quantidade)]."""
    grupos = [(fichas.normalizar_nd(nd), max(1, int(quantidade))) for nd, quantidade in criaturas]
    jogadores = max(1, int(jogadores))
    if not grupos:
        return TRIVIAL
    peso = sum(PESO_POR_ND[nd] * n for nd, n in grupos) * multiplicador(sum(n for _, n in grupos), jogadores)
    limites = [limite * jogadores for limite in LIMITES_POR_NIVEL[_nivel(nivel)]]
    if peso > limites[-1] * VEZES_LETAL_IMPOSSIVEL:
        return IMPOSSIVEL
    return GRAUS[sum(peso >= limite for limite in limites)]


def nd_inicial(grau: str, quantidade: int, nivel: int, jogadores: int) -> str:
    """O menor ND em que essa quantidade de monstros iguais chega ao grau ('' se nenhum chega)."""
    return next((nd for nd in fichas.NIVEIS_DE_DESAFIO
                 if GRAUS.index(dificuldade([(nd, quantidade)], nivel, jogadores)) >= GRAUS.index(grau)), "")


def nd_dos_capangas(nd_chefe: str, quantidade: int, nivel: int, jogadores: int, ate: str = DIFICIL) -> str:
    """O maior ND dos capangas para a luta com o chefe não passar do grau 'ate' ('' se já passa com qualquer um)."""
    cabem = [nd for nd in fichas.NIVEIS_DE_DESAFIO
             if GRAUS.index(dificuldade([(nd_chefe, 1), (nd, quantidade)], nivel, jogadores)) <= GRAUS.index(ate)]
    return cabem[-1] if cabem else ""


def ajustar_quantidades(fixos, grupos, nivel: int, jogadores: int, minimo: str, maximo: str) -> list:
    """
    As quantidades de cada grupo [(ND, quantidade)] que põem o encontro entre os graus 'minimo' e 'maximo', mudando o
    mínimo possível. 'fixos' (o chefe) não mudam, nenhum grupo some e há no máximo duas criaturas por aventureiro.
    Se nenhum número serve, devolve o que chega mais perto.
    """
    atuais = [max(1, int(quantidade)) for _, quantidade in grupos]
    vagas = max(1, 2 * max(1, int(jogadores)) - sum(n for _, n in fixos))
    if not grupos or len(grupos) > 3 or len(grupos) > vagas:
        return atuais
    baixo, alto = GRAUS.index(minimo), GRAUS.index(maximo)
    def custo(quantidades):
        grau = GRAUS.index(dificuldade(list(fixos) + [(nd, n) for (nd, _), n in zip(grupos, quantidades)], nivel, jogadores))
        return max(baixo - grau, grau - alto, 0), sum(abs(n - atual) for n, atual in zip(quantidades, atuais)), quantidades
    if custo(atuais)[0] == 0:
        return atuais
    opcoes = (q for q in itertools.product(range(1, vagas + 1), repeat=len(grupos)) if sum(q) <= vagas)
    return list(min(opcoes, key=custo))


# ----------------------------------------------------------------------
# TEXTOS (para a IA e para a aventura)
# ----------------------------------------------------------------------
def _monstros(quantidade: int, nd: str) -> str:
    return tc("encontro.monstro" if quantidade == 1 else "encontro.monstros", quantidade=quantidade, nd=nd)


def texto_do_grupo(jogadores: int, nivel: int) -> str:
    """'4 aventureiros de nível 5'."""
    return tc("encontro.aventureiro" if jogadores == 1 else "encontro.aventureiros", jogadores=jogadores, nivel=_nivel(nivel))


def _tabela(nivel: int, jogadores: int) -> str:
    linhas = []
    for quantidade in QUANTIDADES_NO_PROMPT:
        linhas.append(tc("encontro.prompt_linha", quantidade=quantidade,
                         **{g: nd_inicial(g, quantidade, nivel, jogadores) or "-" for g in (MEDIO, DIFICIL, LETAL, IMPOSSIVEL)}))
    return "\n".join(linhas)


def _chefes(nivel: int, jogadores: int) -> str:
    """Combinações prontas de chefe e capangas que ficam em Difícil, com o chefe perto do nível do grupo."""
    linhas = []
    for nd in range(max(1, nivel - 2), min(30, nivel + 2) + 1):
        opcoes = [(n, nd_dos_capangas(str(nd), n, nivel, jogadores)) for n in CAPANGAS_NO_PROMPT]
        texto = ", ".join(tc("encontro.prompt_capangas", quantidade=n, nd=maximo) for n, maximo in opcoes if maximo)
        if texto:
            linhas.append(tc("encontro.prompt_chefe", nd=nd, capangas=texto))
    return "\n".join(linhas)


def bloco_para_prompt(nivel: int = 0, jogadores: int = 0) -> str:
    """A tabela de ND pronta para a IA: a do grupo ou, sem o nível, um resumo de todos os níveis para ela escolher."""
    jogadores = jogadores or JOGADORES_PADRAO
    if nivel:
        nivel = _nivel(nivel)
        chefes = _chefes(nivel, jogadores)
        return (tc("encontro.prompt_grupo", grupo=texto_do_grupo(jogadores, nivel), tabela=_tabela(nivel, jogadores))
                + (f"\n{tc('encontro.prompt_chefes')}\n{chefes}" if chefes else ""))
    linhas = [f"{n}: " + " | ".join(" / ".join(nd_inicial(g, q, n, jogadores) or "-" for g in (MEDIO, DIFICIL, LETAL)) for q in (1, 4))
              for n in LIMITES_POR_NIVEL]
    return tc("encontro.prompt_tabela", jogadores=jogadores, tabela="\n".join(linhas))


def frase(criaturas, nivel: int, jogadores: int) -> str:
    """'1 monstro de ND 5 + 4 monstros de ND 1/4: encontro **Difícil** para 4 aventureiros de nível 5'."""
    quantidades = {}
    for nd, quantidade in criaturas:
        nd = fichas.normalizar_nd(nd)
        quantidades[nd] = quantidades.get(nd, 0) + max(1, int(quantidade))
    return tc("encontro.frase", monstros=" + ".join(_monstros(n, nd) for nd, n in quantidades.items()),
              grau=tc(f"encontro.{dificuldade(criaturas, nivel, jogadores)}"), grupo=texto_do_grupo(jogadores, nivel))
