"""
Traz a ficha que a IA montou para a tabela de poder do Mestre (engine/poder.py).

Só muda o que foge da tabela além da folga, e sempre pelos ingredientes (atributo do ataque, dados de vida, dados de
dano), para a ficha continuar fechando as contas. A CD é acertada na própria conta (Contas.cd).
"""
import re

import engine.fichas as fichas
import engine.poder as poder
from core.i18n import t, tc

FOLGA = 0.15             # PV e dano por rodada: 15% para cima ou para baixo
FOLGA_CA = 2
FOLGA_ATAQUE = 1


def _faixa(valores: tuple) -> tuple:
    minimo, maximo = valores
    return (minimo, maximo) if minimo != maximo else (round(minimo * (1 - FOLGA)), round(maximo * (1 + FOLGA)))


def _meta(valores: tuple, atual: int) -> int:
    """O valor da tabela; quando ela dá uma faixa, a ponta mais próxima."""
    return min(max(atual, valores[0]), valores[1])


def _usados(ficha) -> list:
    """Os ataques feitos em um turno: os do Ataque Múltiplo ou, sem ele, só o mais forte."""
    contas = fichas.Contas(ficha)
    if ficha.ataque_multiplo.strip():
        usados = [(a, a.vezes) for a in ficha.ataques if a.vezes > 0]
        if usados:
            return usados
    return [(max(ficha.ataques, key=contas.dano_medio), 1)] if ficha.ataques else []


def dano_por_rodada(ficha) -> int:
    contas = fichas.Contas(ficha)
    return sum(contas.dano_medio(ataque) * vezes for ataque, vezes in _usados(ficha))


def _ajustar_atributos(ficha, linha, fraco: bool) -> list:
    """O atributo de cada ataque dá o bônus da tabela. Criaturas de ND 0 a 1/2 podem ficar abaixo (um camponês)."""
    mudancas = []
    for atributo in dict.fromkeys(a.atributo for a, _ in _usados(ficha)):
        contas = fichas.Contas(ficha)
        ataque = next(a for a in ficha.ataques if a.atributo == atributo)
        diferenca = contas.ataque(ataque) - linha.ataque
        if -FOLGA_ATAQUE <= diferenca <= FOLGA_ATAQUE or (fraco and diferenca < 0):
            continue
        antes = contas.valor(atributo)
        depois = min(30, max(1, 10 + 2 * (contas.mod(atributo) - diferenca)))
        if depois != antes:
            setattr(ficha, atributo, depois)
            mudancas.append(f"{tc(f'ficha.attr.{atributo}')} {antes} → {depois}")
    return mudancas


def _ajustar_ca(ficha, linha, fraco: bool) -> list:
    antes = int(ficha.classe_armadura)
    ficha.classe_armadura = min(max(antes, 5 if fraco else linha.ca - FOLGA_CA), linha.ca + FOLGA_CA)
    return [f"{t('ficha.log_ca')} {antes} → {ficha.classe_armadura}"] if ficha.classe_armadura != antes else []


def _pv(ficha) -> int:
    """PV sem o bônus do patamar."""
    return int(fichas.Contas(ficha.model_copy(update={"patamar": "comum"})).pontos_de_vida().split()[0])


def _ajustar_pv(ficha, linha) -> list:
    ficha.quantidade_dados_vida = max(1, int(ficha.quantidade_dados_vida))
    minimo, maximo = _faixa(linha.pv)
    antes = _pv(ficha)
    if minimo <= antes <= maximo:
        return []
    meta, original = _meta(linha.pv, antes), ficha.quantidade_dados_vida
    por_dado = max(1.0, (fichas.DADO_POR_TAMANHO[ficha.tamanho] + 1) / 2 + fichas.Contas(ficha).mod("constituicao"))
    perto = max(1, round(meta / por_dado))
    opcoes = range(max(1, perto - 3), perto + 4)
    ficha.quantidade_dados_vida = min(opcoes, key=lambda n: (abs(_pv(ficha.model_copy(update={"quantidade_dados_vida": n})) - meta),
                                                             abs(n - original)))
    depois = _pv(ficha)
    return [f"{t('ficha.log_pv')} {antes} → {depois}"] if depois != antes else []


def _ajustar_dano(ficha, linha) -> list:
    """Muda a quantidade de dados dos ataques, guardando a proporção entre eles e o tipo de dado."""
    minimo, maximo = _faixa(linha.dano)
    antes = dano_por_rodada(ficha)
    if not antes or minimo <= antes <= maximo:
        return []
    meta = _meta(linha.dano, antes)
    partes = []                                                                  # (ataque, campo, quantidade, faces, vezes)
    for ataque, vezes in _usados(ficha):
        for campo in ("dados_dano", "dados_extra"):
            achado = re.search(r"(\d*)\s*d\s*(\d+)", getattr(ataque, campo), re.IGNORECASE)
            if achado:
                partes.append((ataque, campo, int(achado.group(1) or 1), int(achado.group(2)), vezes))
    if not partes:
        return []
    dos_dados = sum(n * (faces + 1) / 2 * vezes for _, _, n, faces, vezes in partes)
    escala = max(0.0, (meta - (antes - dos_dados)) / dos_dados)
    quantidades = [max(1, round(n * escala)) for _, _, n, _, _ in partes]

    def aplicar(valores) -> int:
        for (ataque, campo, _, faces, _), n in zip(partes, valores):
            setattr(ataque, campo, f"{n}d{faces}")
        return dano_por_rodada(ficha)

    atual = aplicar(quantidades)
    while not minimo <= atual <= maximo:                                         # acerto fino, um dado por vez
        vizinhos = [quantidades[:i] + [n + passo] + quantidades[i + 1:] for i, n in enumerate(quantidades)
                    for passo in (-1, 1) if n + passo >= 1]
        melhor = min(vizinhos, key=lambda v: abs(aplicar(v) - meta))
        novo = aplicar(melhor)
        if abs(novo - meta) >= abs(atual - meta):
            break
        quantidades, atual = melhor, novo
    depois = aplicar(quantidades)
    return [f"{t('ficha.log_dano')} {antes} → {depois}"] if depois != antes else []


def ajustar(ficha) -> list:
    """Ajusta a ficha à linha do ND dela e devolve o que mudou, em texto ('PV 52 → 98')."""
    nd = fichas.normalizar_nd(ficha.nivel_de_desafio)
    linha, fraco = poder.TABELA[nd], "/" in nd or nd == "0"
    return (_ajustar_atributos(ficha, linha, fraco) + _ajustar_ca(ficha, linha, fraco) + _ajustar_pv(ficha, linha)
            + _ajustar_dano(ficha, linha))
