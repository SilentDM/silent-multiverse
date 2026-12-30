"""
Geradores estruturados sobre um arquivo (nível médio):
  - Aventura 5-Room (com ficha do oponente e mapa de batalha da sala final)
  - Testes de Conhecimento
  - Ficha de Combate de NPC ou monstro (a IA escolhe os ingredientes, o programa faz as contas do SRD 5.2)

Usados pela aba Requisições e pelo WorldBuilder. Todos recebem a Requisição (estilo,
diretrizes extras, referências, dados de mesa...) e preservam a seção "Notas do Mestre".
Prompts em locale/<idioma>/prompts/wb_aventura_*.md, wb_conhecimento_*.md e ficha_*.md.
"""
import re
import shutil
from pathlib import Path

import core.ai_image as aimg
import core.ai_utils as au
import core.eventos as ev
import engine.calibrar as calibrar
import engine.contexto as contexto
import engine.dnd_schemas as dnd
import engine.encontros as encontros
import engine.expander as ex
import engine.fichas as fichas
import engine.historico as hist
import engine.homebrew as homebrew
import engine.knowledge_schemas as ks
import engine.notas as notas
import engine.poder as poder
import engine.project_utils as pu
import engine.srd_monstros as srd_monstros
from core.i18n import t, tc
from core.prompts import carregar_prompt


def _contexto_requisicao(arquivo: Path, requisicao):
    """(corpo do arquivo, seção de notas, bloco da requisição, bloco das notas, escolhas de estilo)."""
    corpo, secao = notas.separar(arquivo.read_text(encoding="utf-8", errors="ignore"))
    return (corpo, secao, requisicao.bloco_prompt() if requisicao else "",
            notas.bloco_para_prompt(arquivo, secao), requisicao.escolhas_estilo() if requisicao else None)


def _tabela_de_nd(requisicao) -> str:
    """A tabela de dificuldade por ND para o prompt (nível e jogadores da Requisição, se informados)."""
    return encontros.bloco_para_prompt(requisicao.nivel_grupo if requisicao else 0, requisicao.jogadores if requisicao else 0)


def _ajustar_grupo(aventura, requisicao):
    """O nível e o número de jogadores que o Mestre informou valem mais que os da IA."""
    aventura.nivel_grupo = min(20, max(1, (requisicao.nivel_grupo if requisicao else 0) or aventura.nivel_grupo))
    aventura.numero_personagens = max(1, (requisicao.jogadores if requisicao else 0) or aventura.numero_personagens)


# O Mestre pediu uma luta letal ("chefe letal", "deadly encounter"), e não só citou uma armadilha letal
_LUTA = r"(?:luta|encontro|combate|batalha|chefe|cl[ií]max|dificuldade|fight|encounter|combat|battle|boss|difficulty)"
_PEDIU_LETAL = re.compile(rf"\b{_LUTA}\b[^.\n]{{0,30}}\b(?:letal|mortal|deadly)\b|\b(?:letal|mortal|deadly)\s+{_LUTA}\b", re.IGNORECASE)


_ND = r"\b(?:ND|CR|N[ií]vel de Desafio|Challenge Rating)\s*:?\s*(\d+\s*/\s*\d+|\d+)"
_CHEFE = r"\b(?:chefe|vil[ãa]o?|oponente|boss|villain|opponent)\b"
_ND_DO_CHEFE = rf"{_CHEFE}[^.\n]{{0,40}}?{_ND}"


def _respeitar_nd(ficha, pedido: str, padrao: str = _ND):
    """O ND que o Mestre escreveu no pedido vale mais que o da IA (se ele citou mais de um, não dá para saber qual é)."""
    pedidos = {fichas.normalizar_nd(nd) for nd in re.findall(padrao, pedido or "", re.IGNORECASE)}
    if len(pedidos) != 1:
        return
    antes, nd = fichas.normalizar_nd(ficha.nivel_de_desafio), pedidos.pop()
    ficha.nivel_de_desafio = nd
    if antes != nd:
        ev.log(t("ficha.log_nd_pedido", nome=ficha.nome, antes=antes, depois=nd))


# Palavra do patamar no pedido do Mestre, do maior para o menor ("chefe" sozinho é comum demais: só vale como "patamar chefe")
_PATAMARES = (("epico", r"[ée]pic[oa]?"), ("lendario", r"lend[áa]ri[oa]|legendary"), ("elite", r"elite"), ("chefe", r"chefe|boss"))
# "aventura épica", "espada lendária", "legendary actions": aqui o adjetivo não é da criatura
_COISAS = (r"(?:aventura|hist[óo]ria|batalha|luta|campanha|tom|clima|narrativa|fantasia|cena|final|miss[ãa]o|jornada|espada|arma|armadura|item|"
           r"artefato|tesouro|rel[íi]quia|a[çc][ãa]o|a[çc][õo]es|resist[êe]ncias?|adventure|story|battle|fight|campaign|tone|fantasy|scene|"
           r"quest|sword|weapon|armor|artifact|treasure|relic|actions?|resistances?)")


def _respeitar_patamar(ficha, pedido: str, so_do_chefe: bool = False):
    """
    O patamar que o Mestre escreveu ("goblin épico", "patamar elite") vale mais que o da IA. Em uma aventura
    ('so_do_chefe'), a palavra precisa estar perto do chefe: o pedido fala de muito mais coisas.
    """
    texto = re.sub(rf"\b{_COISAS}\s+(?:[ée]pic[oa]?s?|lend[áa]ri[oa]s?)\b|\b(?:epic|legendary)\s+{_COISAS}\b", " ", pedido or "", flags=re.IGNORECASE)
    for patamar, palavra in _PATAMARES:
        padroes = [rf"\b(?:patamar|tier)\W+(?:{palavra})\b"]
        if patamar != "chefe":
            padroes += [rf"{_CHEFE}[^.\n]{{0,30}}\b(?:{palavra})\b", rf"\b(?:{palavra})\s+{_CHEFE}"] if so_do_chefe else [rf"\b(?:{palavra})\b"]
        if any(re.search(padrao, texto, re.IGNORECASE) for padrao in padroes):
            if ficha.patamar != patamar:
                ev.log(t("ficha.log_patamar_pedido", nome=ficha.nome, patamar=tc(f"ficha.patamar.{patamar}")))
                ficha.patamar = patamar
            return


def _calibrar(ficha):
    """Traz a ficha para a tabela de poder do Mestre e conta no log o que mudou."""
    mudancas = calibrar.ajustar(ficha)
    if mudancas:
        ev.log(t("ficha.log_ajuste", nome=ficha.nome, nd=fichas.normalizar_nd(ficha.nivel_de_desafio), mudancas="; ".join(mudancas)))


def _equilibrar(aventura, pedido: str):
    """
    Confere o que a IA costuma errar, sem gastar outra chamada: o ND dos capangas (pela lista do SRD), a força do chefe (pela tabela do Mestre) e a
    quantidade de inimigos (sala 1: Fácil a Médio; clímax: Difícil, ou Letal se o Mestre pediu). Tudo o que muda vai para o log.
    """
    for grupo in aventura.sala1.inimigos + aventura.sala4.capangas:
        grupo.quantidade = max(1, grupo.quantidade)
        achado = srd_monstros.buscar(grupo.base_srd)
        if not achado:
            if grupo.base_srd.strip():
                ev.log(t("encontro.log_fora_do_srd", nome=grupo.nome, base=grupo.base_srd.strip()))
            continue
        antes, (grupo.base_srd, nd) = fichas.normalizar_nd(grupo.nivel_de_desafio), achado
        grupo.nivel_de_desafio = nd
        if antes != nd:
            ev.log(t("encontro.log_nd", nome=grupo.nome, base=grupo.base_srd, antes=antes, depois=nd))

    chefe = aventura.oponente_principal
    _respeitar_nd(chefe, pedido, _ND_DO_CHEFE)
    _respeitar_patamar(chefe, pedido, so_do_chefe=True)
    _calibrar(chefe)
    climax = encontros.LETAL if _PEDIU_LETAL.search(pedido or "") else encontros.DIFICIL
    nivel, jogadores = aventura.nivel_grupo, aventura.numero_personagens
    for sala, fixos, grupos, minimo, maximo in (
            (1, [], aventura.sala1.inimigos, encontros.FACIL, encontros.MEDIO),
            (4, [(chefe.nivel_de_desafio, 1)], aventura.sala4.capangas, climax, climax)):
        if not fixos and not grupos:
            continue
        quantidades = encontros.ajustar_quantidades(fixos, [(g.nivel_de_desafio, g.quantidade) for g in grupos],
                                                    nivel, jogadores, minimo, maximo)
        for grupo, quantidade in zip(grupos, quantidades):
            if grupo.quantidade != quantidade:
                ev.log(t("encontro.log_quantidade", sala=sala, nome=grupo.nome, antes=grupo.quantidade, depois=quantidade))
                grupo.quantidade = quantidade
        grau = encontros.dificuldade(fixos + [(g.nivel_de_desafio, g.quantidade) for g in grupos], nivel, jogadores)
        if grau == encontros.IMPOSSIVEL:
            ev.log(t("encontro.log_impossivel", sala=sala))
        elif not encontros.GRAUS.index(minimo) <= encontros.GRAUS.index(grau) <= encontros.GRAUS.index(maximo):
            ev.log(t("encontro.log_fora_da_meta", sala=sala, grau=tc(f"encontro.{grau}"), meta=tc(f"encontro.{maximo}")))


def _gravar(arquivo: Path, texto: str, secao_notas: str, requisicao):
    """Grava o que o gerador escreveu mantendo as propriedades (YAML) que o arquivo já tinha."""
    original = arquivo.read_text(encoding="utf-8", errors="ignore") if arquivo.exists() else None
    hist.arquivar_versao_para_historico(arquivo)
    pu.gravar_markdown(arquivo, notas.reanexar(texto, secao_notas), original=original,
                       segredo=True if requisicao and requisicao.segredo else None,
                       rascunho=requisicao.status_rascunho() if requisicao else None)


def gerar_aventura_completa(path, reason=None, requisicao=None):
    arquivo = Path(path)
    reason = reason or (requisicao.objetivo if requisicao else "") or tc("acoes.padrao_aventura", nome=arquivo.name)
    ev.log(t("wb.log_aventura", caminho=path, objetivo=reason))
    if not arquivo.is_file():
        ev.log(t("wb.log_arquivo_invalido", caminho=arquivo))
        return False

    ex.marcar_processamento(arquivo, True)
    try:
        corpo, secao, bloco_req, bloco_notas, escolhas = _contexto_requisicao(arquivo, requisicao)
        resposta = au.ask_ai(
            contents=carregar_prompt("wb_aventura_usuario", arquivo=arquivo.name, objetivo=reason, conteudo=corpo,
                                     encontro=_tabela_de_nd(requisicao), requisicao=bloco_req, notas=bloco_notas),
            system_instruction=carregar_prompt("wb_aventura_sistema", poder=poder.bloco_para_prompt(), estilo=ex.carregar_diretrizes_estilo(escolhas)),
            temperature=requisicao.temperatura(0.7) if requisicao else 0.7,
            response_schema=dnd.ModuloAventura5Rooms, use_world_context=True,
            foco=contexto.foco_do_arquivo(arquivo, reason, requisicao))
        if not resposta:
            ev.log(t("wb.log_retorno_vazio", nome=arquivo.name))
            return False
        aventura = dnd.ModuloAventura5Rooms.model_validate_json(ex.remover_markdown_fences(str(resposta)))

        _ajustar_grupo(aventura, requisicao)
        _equilibrar(aventura, f"{reason or ''}\n{requisicao.objetivo if requisicao else ''}\n{requisicao.diretrizes_extras if requisicao else ''}")

        # Battlemap da Sala 4 (clímax), copiado para a pasta da aventura
        try:
            sala4 = aventura.sala4
            sala4.mapa_imagem = None          # a IA às vezes inventa um nome: só vale a imagem que existe
            ev.log(t("wb.log_battlemap", sala=sala4.titulo_sala))
            mapa = aimg.gerar_battlemap_boss(nome_sala=sala4.titulo_sala, descricao_ambiente=sala4.narracao)
            if mapa and Path(mapa).exists():
                shutil.copy2(mapa, arquivo.parent / Path(mapa).name)
                sala4.mapa_imagem = Path(mapa).name
                ev.log(t("wb.log_battlemap_ok", nome=Path(mapa).name))
        except Exception as e:
            ev.log(t("wb.log_battlemap_erro", erro=e))

        _gravar(arquivo, dnd.aventura_5rooms_para_markdown(aventura), secao, requisicao)
        ev.log(t("wb.log_aventura_ok", nome=arquivo.name))
        return True
    except Exception as e:
        ev.log(t("wb.log_aventura_erro", erro=e))
        return False
    finally:
        ex.marcar_processamento(arquivo, False)


def gerar_tabelas_de_conhecimento(path, foco_especifico=None, requisicao=None):
    foco_especifico = foco_especifico or (requisicao.objetivo if requisicao else "") or tc("acoes.padrao_conhecimento")
    ev.log(t("wb.log_conhecimento", caminho=path))
    arquivo = Path(path)
    if not arquivo.is_file():
        ev.log(t("wb.log_arquivo_invalido", caminho=arquivo))
        return False
    try:
        corpo, secao, bloco_req, bloco_notas, escolhas = _contexto_requisicao(arquivo, requisicao)
        resposta = au.ask_ai(
            contents=carregar_prompt("wb_conhecimento_usuario", arquivo=arquivo.name, conteudo=corpo, foco=foco_especifico,
                                     requisicao=bloco_req, notas=bloco_notas),
            system_instruction=carregar_prompt("wb_conhecimento_sistema", estilo=ex.carregar_diretrizes_estilo(escolhas)),
            temperature=requisicao.temperatura(0.5) if requisicao else 0.5,
            response_schema=ks.CompendioConhecimento, use_world_context=True,
            foco=contexto.foco_do_arquivo(arquivo, foco_especifico, requisicao))
        if not resposta:
            ev.log(t("wb.log_retorno_vazio", nome=arquivo.name))
            return False
        compendio = ks.CompendioConhecimento.model_validate_json(ex.remover_markdown_fences(str(resposta)))
        _gravar(arquivo, corpo.rstrip() + "\n" + ks.compendio_para_markdown(compendio) + "\n", secao, requisicao)
        ev.log(t("wb.log_conhecimento_ok", nome=arquivo.name))
        return True
    except Exception as e:
        ev.log(t("wb.log_conhecimento_erro", erro=e))
        return False


def gerar_ficha(path, foco=None, requisicao=None, tipo: str = "npc") -> bool:
    """Gera (ou refaz) a seção 'Ficha de Combate' do arquivo nas regras de D&D 5e de 2024."""
    arquivo = Path(path)
    foco = foco or (requisicao.objetivo if requisicao else "") or ""
    ev.log(t("ficha.log_inicio", nome=arquivo.name))
    if not arquivo.is_file():
        ev.log(t("wb.log_arquivo_invalido", caminho=arquivo))
        return False

    ex.marcar_processamento(arquivo, True)
    try:
        corpo, secao, bloco_req, bloco_notas, escolhas = _contexto_requisicao(arquivo, requisicao)
        resposta = au.ask_ai(
            contents=carregar_prompt("ficha_usuario", arquivo=arquivo.name, conteudo=corpo, foco=foco,
                                     tipo=tc(f"ficha.tipo.{'monstro' if tipo == 'monstro' else 'npc'}"),
                                     homebrew=homebrew.bloco_para_prompt(corpo),
                                     encontro=_tabela_de_nd(requisicao) if requisicao and requisicao.nivel_grupo else "",
                                     requisicao=bloco_req, notas=bloco_notas),
            system_instruction=carregar_prompt("ficha_sistema", poder=poder.bloco_para_prompt(), estilo=ex.carregar_diretrizes_estilo(escolhas)),
            temperature=requisicao.temperatura(0.4) if requisicao else 0.4,
            response_schema=fichas.FichaCombate5e, use_world_context=True,
            foco=contexto.foco_do_arquivo(arquivo, foco, requisicao))
        if not resposta or not str(resposta).strip():
            ev.log(t("wb.log_retorno_vazio", nome=arquivo.name))
            return False
        ficha = fichas.FichaCombate5e.model_validate_json(ex.remover_markdown_fences(str(resposta)))
        pedido = f"{foco}\n{requisicao.diretrizes_extras if requisicao else ''}"
        _respeitar_nd(ficha, pedido)
        _respeitar_patamar(ficha, pedido)
        _calibrar(ficha)
        secao_ficha = fichas.ficha_5e_para_markdown(ficha)
        _gravar(arquivo, fichas.substituir_secao_ficha(corpo, secao_ficha), secao, requisicao)
        ev.log(t("ficha.log_ok", nome=arquivo.name))
        return True
    except Exception as e:
        ev.log(t("ficha.log_erro", nome=arquivo.name, erro=e))
        return False
    finally:
        ex.marcar_processamento(arquivo, False)
