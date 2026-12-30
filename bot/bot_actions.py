# bot/bot_actions.py
import asyncio
import re

import discord

import core.ai_utils as au
import core.silent_persona as silent_persona
import core.memory as memory
import engine.contexto as contexto
import engine.project_utils as pu
from core.i18n import t, tc


def _parse_lista_texto(raw_str: str) -> list[str]:
    if not raw_str:
        return []
    raw_str = raw_str.replace(";", ",")
    return [item.strip().lower() for item in raw_str.split(",") if item.strip()]


def verificar_permissao_mestre(message, config: dict, mestre_ids: str) -> bool:
    userid = str(message.author.id)
    user_name = message.author.name

    # MESTRE_DISCORD_ID aceita um ou vários IDs separados por vírgula/ponto-e-vírgula
    if userid in set(_parse_lista_texto(mestre_ids or "")):
        print(t("bot.log_mestre_id", nome=user_name))
        return True

    cargos_mestre = _parse_lista_texto(config.get("discord_roles_dm", "Mestre, DM, GM"))
    if hasattr(message.author, "roles"):
        cargos_usuario = [r.name.lower() for r in message.author.roles]
        if any(cargo in cargos_usuario for cargo in cargos_mestre):
            print(t("bot.log_mestre_cargo", nome=user_name))
            return True

    print(t("bot.log_jogador", nome=user_name))
    return False


# "[jogador] pergunta": responde como a um jogador, mesmo para o Mestre. Vale em qualquer posição: uma marca
# ignorada por estar no fim da frase mostraria segredos no canal
_MARCA_JOGADOR = re.compile(r"\[\s*(?:jogador(?:es)?|players?)\s*\]", re.IGNORECASE)


def separar_modo_jogador(prompt: str) -> tuple:
    """(pergunta sem a marca, True se havia a marca [jogador] / [player])."""
    limpo, achados = _MARCA_JOGADOR.subn(" ", prompt or "")
    return (re.sub(r"[ \t]{2,}", " ", limpo).strip(), True) if achados else (prompt, False)


def dividir_em_chunks_limpos(texto: str, max_chars: int = 1900) -> list[str]:
    """Divide o texto respeitando parágrafos e quebras de linha para não quebrar links."""
    if len(texto) <= max_chars:
        return [texto]
    chunks = []
    restante = texto
    while len(restante) > max_chars:
        corte = restante.rfind('\n', 0, max_chars)
        if corte == -1 or corte < max_chars // 2:
            corte = max_chars
        chunk = restante[:corte].strip()
        if chunk:
            chunks.append(chunk)
        restante = restante[corte:].strip()
    if restante:
        chunks.append(restante)
    return chunks


# Links de Markdown que não apontam para a web (ex.: "🔗 [Capital.md](Capital.md)"), em sequência ou separados por vírgula
_LINK_LOCAL = re.compile(r"(?:[ \t]*,?[ \t]*🔗?[ \t]*\[[^\]\n]*\]\((?!https?://)[^)\n]*\))+")
_WIKILINK = re.compile(r"\[\[([^\]|#\n]+)(?:#[^\]|\n]*)?(?:\|([^\]\n]+))?\]\]")


def limpar_referencias_a_arquivos(texto: str, ocultos=()) -> str:
    """
    O que vai para o Discord nunca cita arquivos do projeto: tira links para arquivos, troca [[Nome]] por Nome,
    tira o ".md" dos nomes e apaga de vez as citações a arquivos que os jogadores não podem ver ('ocultos').
    Rede de segurança: as instruções já pedem isso, mas um modelo pode desobedecer.
    """
    if not texto:
        return texto or ""
    texto = _LINK_LOCAL.sub("", texto)
    for nome in sorted(set(ocultos), key=len, reverse=True):
        nome_re = re.escape(nome)
        texto = re.sub(r"\[\[\s*" + nome_re + r"\s*(?:[#|][^\]\n]*)?\]\]", "", texto, flags=re.IGNORECASE)
        texto = re.sub(r"[ \t]*\(?\b" + nome_re + r"\.md\b\)?", "", texto, flags=re.IGNORECASE)
    texto = _WIKILINK.sub(lambda m: (m.group(2) or m.group(1)).strip(), texto)
    texto = re.sub(r"(?<!/)\b([^\s/\\()\[\]]+)\.md\b", r"\1", texto)       # Capital_Zephyrus.md -> Capital_Zephyrus
    texto = re.sub(r"[ \t]+([.,;:!?])", r"\1", texto)
    texto = re.sub(r"[ \t]{2,}", " ", texto)
    texto = re.sub(r"\(\s*\)", "", texto)
    return texto.strip()


def _referencias_ocultas(eh_mestre: bool) -> list:
    return [] if eh_mestre else pu.nomes_ocultos_para_jogadores()


async def processar_mensagem_ia(prompt: str, eh_mestre: bool, user_name: str, guild_id: str, guild_name: str, userid: str) -> str:
    extra = pu.detectar_intencao(prompt)
    conhecimento_discord = pu.carregar_conhecimento_discord(guild_id=guild_id)
    ocultos = await asyncio.to_thread(_referencias_ocultas, eh_mestre)
    # Respostas antigas guardadas na memória podem ter nomes de arquivos: limpas antes de voltar para a IA
    memorias = limpar_referencias_a_arquivos(memory.carregar_memorias(guild_id, guild_name, userid, user_name), ocultos)

    blocos = []
    if conhecimento_discord:
        blocos.append(tc("bot.bloco_registros", conteudo=conhecimento_discord))
    if memorias:
        blocos.append(tc("bot.bloco_historico", historico=memorias))
    blocos.append(tc("bot.bloco_mensagem", nome=user_name, mensagem=prompt) + (f" {extra}" if extra else ""))

    if not eh_mestre:
        blocos.append(tc("bot.lembrete_jogador"))      # no fim do pedido: o mundo inteiro vem antes, e a IA pesa mais o final

    print(t("bot.log_consultando", mestre=eh_mestre))
    try:
        resposta = await asyncio.to_thread(
            au.ask_ai,
            contents="\n\n".join(blocos),
            system_instruction=silent_persona.instrucoes_discord(eh_mestre),
            temperature=0.65,
            use_world_context=True,
            is_dm=eh_mestre,
            foco=contexto.Foco(texto=prompt, historico=memorias or ""),
        )
    except Exception as e:
        print(t("bot.log_erro_ia", erro=e))
        resposta = tc("bot.resposta_erro")

    if resposta:
        resposta = memory.trim_incomplete_sentences(limpar_referencias_a_arquivos(resposta, ocultos))
        # Em thread separada: pode chamar a IA para resumir e não pode travar o event loop do Discord
        await asyncio.to_thread(memory.salvar_memoria, guild_id, guild_name, userid, user_name, prompt, resposta)
    return resposta or ""


def criar_embed_resposta(texto_chunk: str, eh_mestre: bool, idx: int, total_chunks: int) -> discord.Embed:
    embed = discord.Embed(description=texto_chunk, color=0x10b981 if eh_mestre else 0x3b82f6)
    if idx == 0:
        embed.set_author(name=tc("bot.autor"))
        embed.set_footer(text=tc("bot.rodape_acesso", acesso=tc("bot.acesso_mestre") if eh_mestre else tc("bot.acesso_jogador")))
    elif idx == total_chunks - 1:
        embed.set_footer(text=tc("bot.rodape_pagina", atual=idx + 1, total=total_chunks))
    return embed


def criar_embed_help(prefixo: str = "!silent") -> discord.Embed:
    embed = discord.Embed(title=tc("bot.ajuda_titulo"), description=tc("bot.ajuda_descricao"), color=0x10b981)
    embed.add_field(name=tc("bot.ajuda_lore_titulo"), value=tc("bot.ajuda_lore", prefixo=prefixo), inline=False)
    embed.add_field(name=tc("bot.ajuda_jogador_titulo"), value=tc("bot.ajuda_jogador", prefixo=prefixo), inline=False)
    embed.add_field(name=tc("bot.ajuda_dados_titulo"), value=tc("bot.ajuda_dados"), inline=False)
    embed.add_field(name=tc("bot.ajuda_sync_titulo"), value=tc("bot.ajuda_sync", prefixo=prefixo), inline=False)
    embed.set_footer(text="Silent Multiverse Console")
    return embed
