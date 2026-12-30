"""
Regras da casa do Mestre para a força das criaturas (não são do SRD):
  - TABELA: os valores de referência de uma criatura forte para o ND dela;
  - PATAMARES: o que uma criatura lendária ganha por cima da tabela, com qualquer ND (dá para ter um goblin épico em
    uma aventura de nível baixo).

Para mudar as regras, basta mudar os números aqui: o prompt, as contas e as correções da ficha usam estas tabelas.
"""
from typing import NamedTuple

from core.i18n import tc

NIVEIS_DE_DESAFIO = ("0", "1/8", "1/4", "1/2") + tuple(str(n) for n in range(1, 31))


class Poder(NamedTuple):
    proficiencia: int
    ca: int
    pv: tuple            # (mínimo, máximo) de referência; iguais quando a tabela dá um número só
    ataque: int
    dano: tuple          # dano por rodada (mínimo, máximo)
    cd: int


_FRACO = Poder(2, 13, (1, 50), 4, (1, 8), 13)
_LINHAS = {          # ND: proficiência, CA, PV, bônus de ataque, dano por rodada, CD
    1: (3, 14, 35, 6, 10, 14), 2: (3, 14, 50, 6, 20, 14), 3: (3, 14, 75, 6, 30, 14), 4: (3, 14, 100, 8, 40, 14),
    5: (4, 15, 140, 9, 50, 15), 6: (4, 15, 150, 9, 55, 16), 7: (4, 15, 180, 10, 65, 16), 8: (4, 15, 200, 10, 70, 16),
    9: (5, 16, 230, 12, 75, 16), 10: (5, 17, 250, 12, 80, 17), 11: (5, 18, 260, 12, 85, 18), 12: (5, 18, 270, 12, 90, 18),
    13: (6, 19, 280, 12, 95, 18), 14: (6, 19, 290, 12, 100, 18), 15: (6, 19, 300, 12, 130, 18), 16: (7, 20, 310, 13, 135, 19),
    17: (7, 22, 320, 13, 140, 19), 18: (7, 22, 340, 13, 145, 19), 19: (8, 23, 380, 13, 150, 19), 20: (8, 23, 500, 15, 180, 19),
    21: (8, 24, 550, 15, 185, 21), 22: (9, 24, 600, 16, 190, 21), 23: (9, 24, 650, 16, 195, 21), 24: (9, 25, 700, 17, 200, 22),
    25: (10, 25, 725, 17, 220, 22), 26: (10, 26, 750, 17, 240, 22), 27: (10, 26, 800, 18, 260, 23), 28: (11, 27, 900, 19, 280, 23),
    29: (11, 27, 1000, 20, 300, 23), 30: (12, 28, 1200, 22, 350, 30)}
TABELA = {nd: _FRACO for nd in NIVEIS_DE_DESAFIO[:4]}
TABELA.update({str(nd): Poder(p, ca, (pv, pv), ataque, (dano, dano), cd) for nd, (p, ca, pv, ataque, dano, cd) in _LINHAS.items()})


class Patamar(NamedTuple):
    usos: int            # ações lendárias por rodada e Resistências Lendárias por dia
    pv: int
    ca: int
    reacoes: int         # reações por rodada


PATAMARES = {"comum": Patamar(0, 0, 0, 1), "elite": Patamar(1, 30, 1, 1), "chefe": Patamar(2, 60, 2, 1),
             "lendario": Patamar(3, 90, 3, 2), "epico": Patamar(4, 150, 3, 3)}

# (chave do texto, custo em ações lendárias, o que a criatura precisa ter para a opção aparecer)
ACOES_LENDARIAS = (("ataque", 1, None), ("mover", 1, None), ("reacao", 1, "reacoes"), ("truque", 1, "truques"),
                   ("habilidade", 2, "acoes"), ("ataque_multiplo", 2, "ataque_multiplo"), ("magia", 2, "magias"),
                   ("com_tudo", 3, "ataque_multiplo"), ("turno_completo", 4, None))


def bloco_para_prompt() -> str:
    """A tabela para a IA. O bônus de ataque vira o valor do atributo, que é o que ela escolhe."""
    def texto(faixa):
        return str(faixa[0]) if faixa[0] == faixa[1] else f"{faixa[0]}-{faixa[1]}"
    linhas = [f"{nd}: {p.ca} | {texto(p.pv)} | {10 + 2 * (p.ataque - p.proficiencia)} | {texto(p.dano)}"
              for nd, p in [("0-1/2", _FRACO)] + [(str(n), TABELA[str(n)]) for n in _LINHAS]]
    return tc("poder.prompt", tabela="\n".join(linhas))
