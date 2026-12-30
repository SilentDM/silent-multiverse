from pydantic import BaseModel, Field
from typing import List, Optional

import engine.encontros as encontros
import engine.srd_monstros as srd_monstros
from engine.fichas import FichaCombate5e, corpo_da_ficha, normalizar_nd

# --- SUB-SCHEMAS DE MECÂNICAS ---

class TabelaResultadosD20(BaseModel):
    cd_base: int = Field(description="Classe de Dificuldade de referência (ex: 12, 14, 15)")
    pericia_ou_atributo: str = Field(description="Perícia e Atributo testados (ex: Sobrevivência (SAB), Arcanismo (INT))")
    ate_5_falha_critica: str = Field(description="Consequência para rolagem <= 5: complicação severa, dano, perda de recurso")
    de_6_a_10_falha_parcial: str = Field(description="Consequência para rolagem 6 a 10: falha padrão ou sucesso com custo")
    de_11_a_15_sucesso: str = Field(description="Consequência para rolagem 11 a 15: sucesso operacional normal")
    de_16_a_20_excelente: str = Field(description="Consequência para rolagem 16 a 20: sucesso rápido com vantagem tática")
    acima_21_critico: str = Field(description="Consequência para rolagem 21+: revelação extraordinária, atalho ou segredo")

class GrupoInimigos(BaseModel):
    nome: str = Field(description="Nome do inimigo neste mundo (ex.: Cultista da Cinza)")
    quantidade: int = Field(description="Quantas criaturas iguais há no encontro")
    nivel_de_desafio: str = Field(description="Nível de Desafio de cada criatura: 0, 1/8, 1/4, 1/2 ou 1 a 30")
    base_srd: str = Field(default="", description="Nome exato, em inglês, da criatura do SRD 5.2 cuja ficha o Mestre usa (ex.: Cultist, Skeleton)")
    papel: str = Field(description="O que fazem na luta: posição, tática e quando fogem ou se rendem, em uma frase")

# --- AS 5 SALAS DA DUNGEON ---

class Sala1Guardiao(BaseModel):
    titulo_sala: str = Field(description="Nome da sala de entrada")
    narracao: str = Field(description="Texto sensorial imersivo de apresentação")
    ameaca_inicial: str = Field(description="Sentinelas, terreno perigoso ou armadilha de entrada")
    inimigos: List[GrupoInimigos] = Field(default_factory=list, description="Sentinelas desta sala (vazio se a ameaça é terreno ou armadilha)")
    teste_d20: TabelaResultadosD20

class Sala2Enigma(BaseModel):
    titulo_sala: str = Field(description="Nome da câmara do puzzle")
    narracao: str = Field(description="Descrição visual do quebra-cabeça ou obstáculo")
    natureza_desafio: str = Field(description="Mecanismo, runas, fenda mortal, abismo ou puzzle")
    teste_d20: TabelaResultadosD20
    recompensa_de_sucesso: str = Field(description="O que ganham se superarem o puzzle com inteligência")

class Sala3Reviravolta(BaseModel):
    titulo_sala: str = Field(description="Nome da câmara de tensão")
    narracao: str = Field(description="Descrição do cenário onde ocorre a quebra de expectativa")
    a_reviravolta: str = Field(description="A complicação inesperada, traição, refém ou revelação")
    dilema_moral: str = Field(description="A escolha difícil entre duas opções conflitantes")
    teste_d20: TabelaResultadosD20


class Sala4Climax(BaseModel):
    titulo_sala: str = Field(description="Nome do covil/câmara do combate principal")
    narracao: str = Field(description="Descrição épica e opressiva do confronto final")
    efeito_ambiental_covil: str = Field(description="Como o covil interfere na luta: quando acontece, quem afeta, CD e efeito")
    capangas: List[GrupoInimigos] = Field(default_factory=list, description="Aliados que lutam ao lado do oponente principal (vazio se ele luta sozinho)")
    interacao_dinamica: str = Field(description="Elementos do cenário que os jogadores podem destruir ou usar")
    teste_d20: TabelaResultadosD20
    mapa_imagem: Optional[str] = Field(default=None, description="Nome do arquivo da imagem gerada do battlemap")

class Sala5Consequencias(BaseModel):
    titulo_sala: str = Field(description="Nome do local de rescaldo/saída")
    narracao: str = Field(description="Sensação do pós-batalha")
    tesouros: List[str] = Field(description="Lista de recompensas (ouro, itens mágicos, documentos)")
    complicacao_fuga: str = Field(description="Perigo ou tensão ao tentar sair da dungeon")
    evolucao_mundo: str = Field(description="Impacto positivo e negativo gerado no mundo pela vitória")
    gancho_futuro: str = Field(description="Semente para a próxima aventura ou local correlato")

# --- MODELO MESTRE DA AVENTURA ---

class ModuloAventura5Rooms(BaseModel):
    titulo_aventura: str = Field(description="Nome épico da Aventura")
    nivel_grupo: int = Field(description="Nível dos personagens (1 a 20)")
    numero_personagens: int = Field(description="Quantidade de personagens no grupo")
    premissa_e_gancho: str = Field(description="Resumo do conflito central e gancho de engajamento")
    localizacao_mundo: str = Field(description="Nome da região ou cidade do projeto (use [[Wikilink]])")
    tom_e_atmosfera: str = Field(description="Clima sensorial e tom do local")
    relogio_de_eventos: str = Field(description="Consequência de demorar ou fazer descanso longo")
    
    oponente_principal: FichaCombate5e = Field(description="Ficha completa do chefe ou antagonista")
    
    sala1: Sala1Guardiao
    sala2: Sala2Enigma
    sala3: Sala3Reviravolta
    sala4: Sala4Climax
    sala5: Sala5Consequencias

def formatar_tabela_d20(t: TabelaResultadosD20, label_contexto: str) -> str:
    from core.i18n import tc
    return "\n".join([
        tc("md.d20.titulo", pericia=t.pericia_ou_atributo, cd=t.cd_base),
        "",
        tc("md.d20.cabecalho", contexto=label_contexto),
        "| :--- | :--- |",
        f"| **{tc('md.d20.falha_critica')}** | {t.ate_5_falha_critica} |",
        f"| **{tc('md.d20.falha_parcial')}** | {t.de_6_a_10_falha_parcial} |",
        f"| **{tc('md.d20.sucesso')}** | {t.de_11_a_15_sucesso} |",
        f"| **{tc('md.d20.excelente')}** | {t.de_16_a_20_excelente} |",
        f"| **{tc('md.d20.critico')}** | {t.acima_21_critico} |",
        "",
    ])


def _narracao(linhas, texto):
    from core.i18n import tc
    linhas.append(tc("md.aventura.narracao"))
    for linha in texto.splitlines():
        linhas.append(f"> {linha}")


def _inimigos(grupos: List[GrupoInimigos]) -> list:
    from core.i18n import tc
    linhas = []
    for grupo in grupos:
        nd = tc("encontro.nd", nd=normalizar_nd(grupo.nivel_de_desafio))
        if grupo.base_srd.strip():
            conhecida = srd_monstros.buscar(grupo.base_srd)
            nd += "; " + tc("encontro.base" if conhecida else "encontro.base_fora", nome=grupo.base_srd.strip())
        linhas.append(f"  - **{max(1, grupo.quantidade)}× {grupo.nome}** ({nd}): {grupo.papel}")
    return linhas


def encontros_da_aventura(adv: ModuloAventura5Rooms) -> dict:
    """{'sala1': [(ND, quantidade)], 'sala4': [...]}: o chefe e os capangas contam juntos no clímax."""
    def pares(grupos):
        return [(g.nivel_de_desafio, g.quantidade) for g in grupos]
    return {"sala1": pares(adv.sala1.inimigos),
            "sala4": [(adv.oponente_principal.nivel_de_desafio, 1)] + pares(adv.sala4.capangas)}


def _dificuldade(adv: ModuloAventura5Rooms, sala: str) -> str:
    from core.i18n import tc
    criaturas = encontros_da_aventura(adv)[sala]
    return f"- **{tc('encontro.titulo')}:** " + encontros.frase(criaturas, adv.nivel_grupo, adv.numero_personagens)


def aventura_5rooms_para_markdown(adv: ModuloAventura5Rooms) -> str:
    """Módulo de aventura em Markdown (com callouts do Obsidian), no idioma ativo."""
    from core.i18n import tc
    linhas = [
        "---",
        tc("md.aventura.fm_tipo"),
        tc("marcador.rascunho"),
        tc("md.aventura.fm_sistema"),
        f"{tc('md.aventura.fm_nivel')}: \"{encontros.texto_do_grupo(adv.numero_personagens, adv.nivel_grupo)}\"",
        "---\n",
        f"# {adv.titulo_aventura}\n",
        tc("md.aventura.visao_geral"),
        f"> - **{tc('md.aventura.premissa')}:** {adv.premissa_e_gancho}",
        f"> - **{tc('md.aventura.localizacao')}:** {adv.localizacao_mundo}",
        f"> - **{tc('md.aventura.tom')}:** {adv.tom_e_atmosfera}",
        f"> - **{tc('md.aventura.relogio')}:** {adv.relogio_de_eventos}\n",
        "---\n",
    ]

    op = adv.oponente_principal
    linhas += [tc("md.aventura.oponentes") + "\n", tc("md.aventura.vilao", nome=op.nome)]
    linhas += [f"> {linha}".rstrip() for linha in corpo_da_ficha(op).splitlines()]
    linhas.append("\n---\n")

    s1 = adv.sala1
    linhas.append(tc("md.aventura.sala1", titulo=s1.titulo_sala))
    _narracao(linhas, s1.narracao)
    linhas.append(f"\n- **{tc('md.aventura.ameaca')}:** {s1.ameaca_inicial}")
    if s1.inimigos:
        linhas += [f"- **{tc('encontro.inimigos')}:**"] + _inimigos(s1.inimigos) + [_dificuldade(adv, "sala1")]
    linhas.append("")
    linhas += [formatar_tabela_d20(s1.teste_d20, tc("md.aventura.rotulo_sala", n=1)), "---\n"]

    s2 = adv.sala2
    linhas.append(tc("md.aventura.sala2", titulo=s2.titulo_sala))
    _narracao(linhas, s2.narracao)
    linhas.append(f"\n- **{tc('md.aventura.natureza')}:** {s2.natureza_desafio}")
    linhas.append(f"- **{tc('md.aventura.recompensa')}:** {s2.recompensa_de_sucesso}\n")
    linhas += [formatar_tabela_d20(s2.teste_d20, tc("md.aventura.rotulo_sala", n=2)), "---\n"]

    s3 = adv.sala3
    linhas.append(tc("md.aventura.sala3", titulo=s3.titulo_sala))
    _narracao(linhas, s3.narracao)
    linhas.append(f"\n- **{tc('md.aventura.reviravolta')}:** {s3.a_reviravolta}")
    linhas.append(f"- **{tc('md.aventura.dilema')}:** {s3.dilema_moral}\n")
    linhas += [formatar_tabela_d20(s3.teste_d20, tc("md.aventura.rotulo_sala", n=3)), "---\n"]

    s4 = adv.sala4
    linhas.append(tc("md.aventura.sala4", titulo=s4.titulo_sala))
    _narracao(linhas, s4.narracao)
    linhas.append("")
    if getattr(s4, "mapa_imagem", None):
        linhas.append(tc("md.aventura.mapa"))
        linhas.append(f"> ![[{s4.mapa_imagem}]]\n")
    linhas.append(_dificuldade(adv, "sala4"))
    if s4.capangas:
        linhas += [f"- **{tc('encontro.capangas', nome=adv.oponente_principal.nome)}:**"] + _inimigos(s4.capangas)
    linhas.append(f"- **{tc('md.aventura.covil')}:** {s4.efeito_ambiental_covil}")
    linhas.append(f"- **{tc('md.aventura.interacao')}:** {s4.interacao_dinamica}\n")
    linhas += [formatar_tabela_d20(s4.teste_d20, tc("md.aventura.rotulo_sala", n=4)), "---\n"]

    s5 = adv.sala5
    linhas.append(tc("md.aventura.sala5", titulo=s5.titulo_sala))
    _narracao(linhas, s5.narracao)
    linhas.append(f"\n- **{tc('md.aventura.tesouros')}:**")
    linhas += [f"  - {tesouro}" for tesouro in s5.tesouros]
    linhas.append(f"- **{tc('md.aventura.fuga')}:** {s5.complicacao_fuga}")
    linhas.append(f"- **{tc('md.aventura.evolucao')}:** {s5.evolucao_mundo}")
    linhas.append(f"- **{tc('md.aventura.gancho')}:** {s5.gancho_futuro}\n")
    return "\n".join(linhas)
