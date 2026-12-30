"""
Fichas de combate de NPCs, monstros e chefes de aventura, nas regras de D&D 5e de 2024 (SRD 5.2).

A IA escolhe os ingredientes (atributos, dados de vida, dados de dano, proficiências) e o programa faz as
contas: modificadores, testes de resistência, perícias, Iniciativa, Pontos de Vida, Percepção passiva, bônus
de ataque, dano médio, CDs e bônus de proficiência. Assim a ficha nunca sai com a matemática errada. A força da
criatura (proficiência inclusive) e os patamares lendários seguem as tabelas do Mestre, em engine/poder.py.
"""
import re
from fractions import Fraction
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

import engine.poder as poder
from core.i18n import tc
from engine.poder import NIVEIS_DE_DESAFIO

ATRIBUTOS = ("forca", "destreza", "constituicao", "inteligencia", "sabedoria", "carisma")
# SRD 5.2: o dado de vida depende do tamanho da criatura
DADO_POR_TAMANHO = {"miudo": 4, "pequeno": 6, "medio": 8, "grande": 10, "enorme": 12, "colossal": 20}
ATRIBUTO_DA_PERICIA = {
    "atletismo": "forca", "acrobacia": "destreza", "furtividade": "destreza", "prestidigitacao": "destreza",
    "arcanismo": "inteligencia", "historia": "inteligencia", "investigacao": "inteligencia",
    "natureza": "inteligencia", "religiao": "inteligencia", "adestrar_animais": "sabedoria",
    "intuicao": "sabedoria", "medicina": "sabedoria", "percepcao": "sabedoria", "sobrevivencia": "sabedoria",
    "atuacao": "carisma", "enganacao": "carisma", "intimidacao": "carisma", "persuasao": "carisma"}

Atributo = Literal["forca", "destreza", "constituicao", "inteligencia", "sabedoria", "carisma"]
Tamanho = Literal["miudo", "pequeno", "medio", "grande", "enorme", "colossal"]
Pericia = Literal["atletismo", "acrobacia", "furtividade", "prestidigitacao", "arcanismo", "historia", "investigacao",
                  "natureza", "religiao", "adestrar_animais", "intuicao", "medicina", "percepcao", "sobrevivencia",
                  "atuacao", "enganacao", "intimidacao", "persuasao"]


class Habilidade(BaseModel):
    nome: str = Field(description="Nome do traço ou ação, com a recarga ou os usos se houver (ex.: Sopro (Recarga 5–6), Teleporte (3/Dia))")
    descricao: str = Field(description="Texto completo da regra. Onde houver CD, escreva {CD} no lugar do número: o programa calcula")
    atributo_cd: Optional[Atributo] = Field(default=None, description="Atributo da criatura que define a CD (vazio se não houver CD)")
    fonte: str = Field(default="", description="Crédito exato da opção homebrew usada, copiado da lista (vazio se não veio de lá)")


class Ataque(BaseModel):
    nome: str = Field(description="Nome do ataque (ex.: Cimitarra, Mordida, Raio de Fogo)")
    tipo: Literal["corpo_a_corpo", "distancia", "ambos"] = Field(description="Corpo a corpo, à distância ou ambos (armas de arremesso)")
    atributo: Atributo = Field(description="Atributo usado no ataque")
    bonus_magico: int = Field(default=0, description="Bônus de arma mágica, de 0 a 3 (0 se a arma é comum)")
    alcance: str = Field(description="Ex.: 1,5 m; 3 m; 18/36 m")
    dados_dano: str = Field(description="Só os dados de dano, sem o modificador (ex.: 2d6)")
    tipo_dano: str = Field(description="Tipo do dano, como se lê depois da palavra dano (ex.: cortante, de fogo)")
    soma_modificador: bool = Field(default=True, description="True se o atributo soma no dano (armas e ataques naturais); False para magias")
    vezes: int = Field(default=1, description="Quantas vezes este ataque entra no Ataque Múltiplo (1 se a criatura não tem Ataque Múltiplo; 0 se fica fora dele)")
    dados_extra: str = Field(default="", description="Dados do dano adicional de outro tipo (ex.: 1d6), vazio se não houver")
    tipo_extra: str = Field(default="", description="Tipo do dano adicional (ex.: necrótico)")
    efeito: str = Field(default="", description="Efeito além do dano ao acertar (vazio se não houver). Use {CD} no lugar do número da CD")
    atributo_cd: Optional[Atributo] = Field(default=None, description="Atributo da criatura que define a CD do efeito (vazio se não houver CD)")
    fonte: str = Field(default="", description="Crédito exato da opção homebrew usada, copiado da lista (vazio se não veio de lá)")


class PericiaFicha(BaseModel):
    pericia: Pericia = Field(description="Perícia com proficiência")
    especialista: bool = Field(default=False, description="True se tem Especialização (dobra o bônus de proficiência)")


class FichaCombate5e(BaseModel):
    nome: str = Field(description="Nome da criatura ou NPC")
    tamanho: Tamanho = Field(description="Tamanho da criatura (define o dado de vida)")
    tamanho_tipo_alinhamento: str = Field(description="Ex.: Humanoide Médio (humano), Neutro e Mau")
    nivel_de_desafio: str = Field(description="Nível de Desafio no formato do SRD: 0, 1/8, 1/4, 1/2 ou 1 a 30")
    patamar: Literal["comum", "elite", "chefe", "lendario", "epico"] = Field(default="comum", description="Patamar da criatura, com qualquer ND: o programa soma PV, CA, ações lendárias, Resistência Lendária e reações")
    classe_armadura: int = Field(description="Classe de Armadura, sem o bônus do patamar")
    armadura: str = Field(default="", description="De onde vem a CA (ex.: armadura natural, cota de malha)")
    quantidade_dados_vida: int = Field(description="Quantidade de dados de vida (o programa calcula os Pontos de Vida pelo tamanho e pela Constituição)")
    deslocamento: str = Field(description="Ex.: 9 m, voo 18 m")
    iniciativa_proficiente: bool = Field(default=False, description="True se soma a proficiência na Iniciativa (chefes e criaturas rápidas)")
    forca: int = Field(description="Valor de Força (1 a 30)")
    destreza: int = Field(description="Valor de Destreza (1 a 30)")
    constituicao: int = Field(description="Valor de Constituição (1 a 30)")
    inteligencia: int = Field(description="Valor de Inteligência (1 a 30)")
    sabedoria: int = Field(description="Valor de Sabedoria (1 a 30)")
    carisma: int = Field(description="Valor de Carisma (1 a 30)")
    testes_de_resistencia: List[Atributo] = Field(default_factory=list, description="Atributos com proficiência em testes de resistência")
    pericias: List[PericiaFicha] = Field(default_factory=list, description="Perícias com proficiência (o programa calcula o bônus)")
    vulnerabilidades: str = Field(default="", description="Vulnerabilidades a dano (vazio se nenhuma)")
    resistencias: str = Field(default="", description="Resistências a dano (vazio se nenhuma)")
    imunidades: str = Field(default="", description="Imunidades: primeiro os danos, depois as condições (vazio se nenhuma)")
    equipamento: str = Field(default="", description="Equipamento que pode ser recuperado (vazio se nenhum)")
    sentidos: str = Field(default="", description="Ex.: visão no escuro 18 m (sem a Percepção passiva: o programa calcula)")
    idiomas: str = Field(default="", description="Idiomas que fala ou entende")
    tracos: List[Habilidade] = Field(default_factory=list, description="Traços passivos (sem Resistência Lendária: o programa escreve pelo patamar)")
    ataque_multiplo: str = Field(default="", description="Texto do Ataque Múltiplo, citando os ataques pelo nome (vazio se não tem)")
    ataques: List[Ataque] = Field(description="Ataques com rolagem de ataque e dano")
    acoes: List[Habilidade] = Field(default_factory=list, description="Outras ações que não são ataques (sopros, magias, poderes)")
    acoes_bonus: List[Habilidade] = Field(default_factory=list, description="Ações bônus (se houver)")
    reacoes: List[Habilidade] = Field(default_factory=list, description="Reações, com o gatilho e a resposta (se houver)")
    conjuracao: Literal["nenhuma", "truques", "magias"] = Field(default="nenhuma", description="O que a criatura conjura: nada, só truques, ou magias (e truques)")


# ----------------------------------------------------------------------
# CONTAS
# ----------------------------------------------------------------------
def modificador(valor: int) -> int:
    return (int(valor) - 10) // 2


def com_sinal(numero: int) -> str:
    return f"{'+' if numero >= 0 else '-'}{abs(numero)}"


def formatar_mod(valor: int) -> str:
    return f"{valor} ({com_sinal(modificador(valor))})"


def normalizar_nd(nd: str) -> str:
    """'ND 2 (450 XP)' -> '2'; '0.5' -> '1/2'. Valores fora da tabela viram o mais próximo."""
    texto = str(nd).strip()
    achado = re.search(r"\d+\s*/\s*\d+|\d+(?:[.,]\d+)?", texto)
    if not achado:
        return "1"
    bruto = achado.group(0).replace(" ", "").replace(",", ".")
    try:
        valor = Fraction(bruto) if "/" in bruto else Fraction(bruto).limit_denominator(8)
    except (ValueError, ZeroDivisionError):
        return "1"
    candidatos = {k: Fraction(k) for k in NIVEIS_DE_DESAFIO}
    return min(candidatos, key=lambda k: abs(candidatos[k] - valor))


def bonus_proficiencia(nd: str) -> int:
    return poder.TABELA[normalizar_nd(nd)].proficiencia


def dano_com_media(dados: str, bonus: int = 0) -> str:
    """'2d6' e +4 -> '11 (2d6 + 4)'. Um bônus escrito pela IA junto dos dados é ignorado; dano fixo vira só o número."""
    texto = str(dados or "").strip()
    achado = re.search(r"(\d*)\s*d\s*(\d+)", texto, re.IGNORECASE)
    if not achado:
        fixo = re.search(r"\d+", texto)
        return str(max(1, int(fixo.group(0)) + bonus)) if fixo else texto
    quantidade, faces = int(achado.group(1) or 1), int(achado.group(2))
    media = max(1, quantidade * (faces + 1) // 2 + bonus)
    formula = f"{quantidade}d{faces}" + (f" {'+' if bonus > 0 else '-'} {abs(bonus)}" if bonus else "")
    return f"{media} ({formula})"


def danos_com_media(texto: str) -> str:
    """'sofre 4d10 de dano' -> 'sofre 22 (4d10) de dano'. Uma média errada é corrigida; outras rolagens ficam como estão."""
    def media(achado):
        quantidade, faces, sinal, bonus = achado.groups()
        return dano_com_media(f"{quantidade}d{faces}", int(f"{sinal}{bonus}") if bonus else 0)
    return re.sub(r"(?:\b\d+\s*\(\s*)?\b(\d+)d(\d+)(?:\s*([+-])\s*(\d+))?(?:\s*\))?(?=\s+(?:de\s+dano|(?:\w+\s+)?damage)\b)",
                  media, str(texto or ""), flags=re.IGNORECASE)


class Contas:
    """Todos os números derivados de uma ficha."""

    def __init__(self, ficha: FichaCombate5e):
        self.ficha = ficha
        self.nd = normalizar_nd(ficha.nivel_de_desafio)
        self.proficiencia = bonus_proficiencia(self.nd)
        self.patamar = poder.PATAMARES[ficha.patamar]

    def valor(self, atributo: str) -> int:
        return min(30, max(1, int(getattr(self.ficha, atributo))))

    def mod(self, atributo: str) -> int:
        return modificador(self.valor(atributo))

    def resistencia(self, atributo: str) -> int:
        return self.mod(atributo) + (self.proficiencia if atributo in self.ficha.testes_de_resistencia else 0)

    def pericias(self) -> dict:
        """{perícia: bônus}, sem repetição (a Especialização vence)."""
        bonus = {}
        for item in self.ficha.pericias:
            total = self.mod(ATRIBUTO_DA_PERICIA[item.pericia]) + self.proficiencia * (2 if item.especialista else 1)
            bonus[item.pericia] = max(total, bonus.get(item.pericia, total))
        return bonus

    def percepcao_passiva(self) -> int:
        return 10 + self.pericias().get("percepcao", self.mod("sabedoria"))

    def iniciativa(self) -> int:
        return self.mod("destreza") + (self.proficiencia if self.ficha.iniciativa_proficiente else 0)

    def pontos_de_vida(self) -> str:
        """'102 (12d10 + 36)': média dos dados do tamanho, mais a Constituição por dado e o bônus do patamar."""
        quantidade = max(1, int(self.ficha.quantidade_dados_vida))
        return dano_com_media(f"{quantidade}d{DADO_POR_TAMANHO[self.ficha.tamanho]}", quantidade * self.mod("constituicao") + self.patamar.pv)

    def classe_armadura(self) -> int:
        return self.ficha.classe_armadura + self.patamar.ca

    def ataque(self, ataque: Ataque) -> int:
        return self.mod(ataque.atributo) + self.proficiencia + self._magico(ataque)

    def dano(self, ataque: Ataque) -> str:
        return dano_com_media(ataque.dados_dano, (self.mod(ataque.atributo) if ataque.soma_modificador else 0) + self._magico(ataque))

    def dano_medio(self, ataque: Ataque) -> int:
        """O dano médio de um acerto, com o dano extra."""
        partes = [self.dano(ataque)] + ([dano_com_media(ataque.dados_extra)] if ataque.dados_extra.strip() else [])
        return sum(int(achado.group()) for achado in (re.match(r"\d+", parte) for parte in partes) if achado)

    @staticmethod
    def _magico(ataque: Ataque) -> int:
        return min(3, max(0, ataque.bonus_magico))

    def cd(self, atributo: str) -> int:
        """8 + atributo + proficiência, a no máximo 1 ponto da CD da tabela do Mestre (ND 0 a 1/2: só o limite de cima)."""
        referencia = poder.TABELA[self.nd].cd
        minimo = 0 if self.nd in NIVEIS_DE_DESAFIO[:4] else referencia - 1
        return min(max(8 + self.mod(atributo) + self.proficiencia, minimo), referencia + 1)

    def com_cd(self, texto: str, atributo: Optional[str]) -> str:
        """
        Troca {CD} pelo número calculado. Se a IA escreveu o número (uma única CD no texto) e disse o atributo,
        o número é corrigido. Um {CD} sem atributo usa o maior modificador da criatura.
        """
        texto = str(texto or "").strip()
        sigla = tc("ficha.cd")
        marca = re.compile(r"(?:\b(?:CD|DC)\s*:?\s*)?\{\s*(?:CD|DC)\s*\}", re.IGNORECASE)
        if marca.search(texto):
            numero = self.cd(atributo or max(ATRIBUTOS, key=self.mod))
            return marca.sub(f"{sigla} {numero}", texto)
        escritas = re.findall(r"\b(?:CD|DC)\s*\d+", texto)
        if atributo and len(escritas) == 1:
            return texto.replace(escritas[0], f"{sigla} {self.cd(atributo)}")
        return texto


# ----------------------------------------------------------------------
# MARKDOWN
# ----------------------------------------------------------------------
def _fonte(item) -> str:
    return f" *({tc('ficha.fonte', fonte=item.fonte.strip())})*" if item.fonte.strip() else ""


def _linha_habilidade(contas: Contas, item: Habilidade) -> str:
    return f"- **{item.nome.strip().rstrip('.')}.** {danos_com_media(contas.com_cd(item.descricao, item.atributo_cd))}{_fonte(item)}"


def _tipo_de_dano(tipo: str) -> str:
    """'fogo' -> 'de fogo': em português, a IA às vezes esquece a preposição ('de dano fogo')."""
    tipo = tipo.strip()
    nomes = r"fogo|frio|gelo|veneno|for[çc]a|concuss[ãa]o|esmagamento|eletricidade|trov[ãa]o|[áa]cido"
    return f"de {tipo}" if re.fullmatch(nomes, tipo, re.IGNORECASE) else tipo


def _linha_ataque(contas: Contas, ataque: Ataque) -> str:
    dano = tc("ficha.dano", valor=contas.dano(ataque), tipo=_tipo_de_dano(ataque.tipo_dano))
    if ataque.dados_extra.strip():
        dano = tc("ficha.dano_extra", dano=dano,
                  extra=tc("ficha.dano", valor=dano_com_media(ataque.dados_extra), tipo=_tipo_de_dano(ataque.tipo_extra)))
    efeito = danos_com_media(contas.com_cd(ataque.efeito, ataque.atributo_cd))
    return (f"- **{ataque.nome.strip().rstrip('.')}.** "
            + tc("ficha.ataque", tipo=tc(f"ficha.ataque.{ataque.tipo}"), bonus=com_sinal(contas.ataque(ataque)),
                 alcance=ataque.alcance.strip().rstrip("."), dano=dano)
            + (f" {efeito}" if efeito else "") + _fonte(ataque))


def _sentidos(contas: Contas) -> str:
    """Os sentidos da IA, com a Percepção passiva calculada (se a IA escreveu a dela, sai)."""
    texto = re.sub(r"[,;]?\s*(?:percep[çc][ãa]o\s+passiva|passive\s+perception)\s*:?\s*\d*", "", contas.ficha.sentidos,
                   flags=re.IGNORECASE).strip(" ,;.")
    passiva = f"{tc('ficha.percepcao_passiva')} {contas.percepcao_passiva()}"
    return f"{texto}, {passiva}" if texto else passiva


def _tracos(contas: Contas) -> list:
    """Os traços da IA e a Resistência Lendária do patamar (se a IA escreveu uma, sai)."""
    linhas = [_linha_habilidade(contas, h) for h in contas.ficha.tracos
              if not re.search(r"resist[êe]ncia\s+lend[áa]ria|legendary\s+resistance", h.nome, re.IGNORECASE)]
    if contas.patamar.usos:
        linhas.insert(0, "- " + tc("ficha.resistencia_lendaria", usos=contas.patamar.usos))
    return linhas


def _reacoes(contas: Contas) -> list:
    linhas = [_linha_habilidade(contas, h) for h in contas.ficha.reacoes]
    if linhas and contas.patamar.reacoes > 1:
        linhas.insert(0, f"*{tc('ficha.reacoes_por_rodada', quantidade=contas.patamar.reacoes)}*\n")
    return linhas


def _lendarias(contas: Contas) -> list:
    """As opções de ação lendária que cabem nos usos do patamar e que a criatura consegue fazer."""
    ficha, usos = contas.ficha, contas.patamar.usos
    if not usos:
        return []
    tem = {None: True, "reacoes": bool(ficha.reacoes), "acoes": bool(ficha.acoes), "ataque_multiplo": bool(ficha.ataque_multiplo.strip()),
           "truques": ficha.conjuracao != "nenhuma", "magias": ficha.conjuracao == "magias"}
    linhas = [f"*{tc('ficha.usos_lendarios', usos=usos)}*\n"]
    for chave, custo, exige in poder.ACOES_LENDARIAS:
        if custo <= usos and tem[exige]:
            linhas.append("- " + tc(f"ficha.lendaria.{chave}", custo=tc("ficha.lendaria_custo" if custo == 1 else "ficha.lendaria_custos", custo=custo)))
    return linhas


def corpo_da_ficha(ficha: FichaCombate5e) -> str:
    """A ficha em Markdown sem o título da seção (usada também dentro da aventura)."""
    contas = Contas(ficha)
    pv, iniciativa = contas.pontos_de_vida(), contas.iniciativa()
    linhas = [f"*{tc('ficha.regras')}*", "",
              f"**{ficha.nome}** — *{ficha.tamanho_tipo_alinhamento}*", "",
              f"- **{tc('md.aventura.ca')}:** {contas.classe_armadura()}" + (f" ({ficha.armadura})" if ficha.armadura else ""),
              f"- **{tc('ficha.iniciativa')}:** {com_sinal(iniciativa)} ({10 + iniciativa})",
              f"- **{tc('md.aventura.pv')}:** {pv}",
              f"- **{tc('md.aventura.deslocamento')}:** {ficha.deslocamento}", "",
              "| | " + " | ".join(tc(f"ficha.attr.{a}") for a in ATRIBUTOS) + " |",
              "| :--- | " + " | ".join(":---:" for _ in ATRIBUTOS) + " |",
              f"| **{tc('ficha.valor')}** | " + " | ".join(formatar_mod(contas.valor(a)) for a in ATRIBUTOS) + " |",
              f"| **{tc('ficha.resistencia')}** | " + " | ".join(com_sinal(contas.resistencia(a)) for a in ATRIBUTOS) + " |", ""]
    pericias = ", ".join(f"{tc(f'ficha.pericia.{p}')} {com_sinal(b)}" for p, b in contas.pericias().items())
    for chave, valor in (("md.aventura.pericias", pericias), ("ficha.vulnerabilidades", ficha.vulnerabilidades),
                         ("ficha.resistencias", ficha.resistencias), ("ficha.imunidades", ficha.imunidades),
                         ("ficha.equipamento", ficha.equipamento), ("md.aventura.sentidos", _sentidos(contas)),
                         ("ficha.idiomas", ficha.idiomas)):
        if valor.strip():
            linhas.append(f"- **{tc(chave)}:** {valor.strip()}")
    linhas.append(f"- **{tc('md.aventura.nd')}:** {contas.nd} — "
                  f"{tc('ficha.proficiencia')} +{contas.proficiencia}")

    if ficha.patamar != "comum":
        linhas.append(f"- **{tc('ficha.patamar')}:** " + tc("ficha.patamar_texto", nome=tc(f"ficha.patamar.{ficha.patamar}"),
                                                            pv=contas.patamar.pv, ca=contas.patamar.ca))

    acoes = [f"- **{tc('ficha.ataque_multiplo')}.** {ficha.ataque_multiplo.strip()}"] if ficha.ataque_multiplo.strip() else []
    acoes += [_linha_ataque(contas, a) for a in ficha.ataques] + [_linha_habilidade(contas, h) for h in ficha.acoes]
    for chave, bloco in (("ficha.tracos", _tracos(contas)), ("ficha.acoes", acoes),
                         ("ficha.acoes_bonus", [_linha_habilidade(contas, h) for h in ficha.acoes_bonus]),
                         ("ficha.reacoes", _reacoes(contas)),
                         ("ficha.lendarias", _lendarias(contas))):
        if bloco:
            linhas += ["", f"### {tc(chave)}"] + bloco
    return "\n".join(linhas).strip()


def ficha_5e_para_markdown(ficha: FichaCombate5e) -> str:
    return f"## {tc('ficha.titulo')}\n{corpo_da_ficha(ficha)}\n"


# ----------------------------------------------------------------------
# SEÇÃO DA FICHA DENTRO DO ARQUIVO
# ----------------------------------------------------------------------
def _nomes_da_secao() -> list:
    import core.i18n as i18n
    nomes = []
    for idioma in i18n.IDIOMAS:
        titulo = i18n.traduzir("ficha.titulo", idioma, "")
        nome = re.sub(r"[^\w\s]", "", titulo).strip().lower()
        if nome:
            nomes.append(nome)
    return nomes


def substituir_secao_ficha(texto: str, secao_nova: str) -> str:
    """Troca a seção '## Ficha de Combate' existente pela nova; se não houver, acrescenta no fim."""
    linhas = texto.rstrip().splitlines()
    nomes = _nomes_da_secao()
    inicio = next((i for i, l in enumerate(linhas) if l.startswith("## ")
                   and any(n in re.sub(r"[^\w\s]", "", l[3:]).strip().lower() for n in nomes)), None)
    if inicio is None:
        return "\n".join(linhas).rstrip() + "\n\n" + secao_nova.strip() + "\n"
    fim = next((i for i in range(inicio + 1, len(linhas)) if re.match(r"^#{1,2} ", linhas[i])), len(linhas))
    return "\n".join(linhas[:inicio] + secao_nova.strip().splitlines() + ([""] if fim < len(linhas) else []) + linhas[fim:]).rstrip() + "\n"
