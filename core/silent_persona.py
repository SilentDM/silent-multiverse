"""
Silent — a entidade guardiã do Nexus, persona do programa (chat local e bot do Discord).

Antes, o texto das instruções e a montagem do prompt viviam dentro do gui.py.
Agora a interface só chama conversar() e historico_chat().
"""
import io
import os
import re

import core.ai_utils as au
import core.memory as me
import engine.contexto as contexto
import engine.project_utils as pu
from core.i18n import tc
from core.prompts import carregar_prompt

USUARIO_LOCAL_ID = "999999"
USUARIO_LOCAL_NOME = "Silent Dungeon Master"


def _identificadores_chat_local():
    """Memória do chat local isolada por projeto."""
    return (f"desktop_{pu.PASTA_PROJETO}", f"Console_{pu.PASTA_PROJETO}", USUARIO_LOCAL_ID, USUARIO_LOCAL_NOME)


def instrucoes_chat() -> str:
    return carregar_prompt("chat_silent_sistema")


def instrucoes_discord(eh_mestre: bool = True) -> str:
    """Jogadores têm instruções próprias: só conhecimento comum, sem insinuar que existe algo escondido."""
    return carregar_prompt("discord_silent_sistema" if eh_mestre else "discord_silent_jogador_sistema")


EXTENSOES_IMAGEM = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
                    ".gif": "image/gif", ".bmp": "image/bmp"}
LADO_MAXIMO_IMAGEM = 2048          # imagens maiores são reduzidas antes do envio
BYTES_MAXIMOS_IMAGEM = 4 * 1024 * 1024


def eh_imagem(caminho: str) -> bool:
    return os.path.splitext(str(caminho))[1].lower() in EXTENSOES_IMAGEM


def _preparar_imagem(caminho: str) -> dict:
    from PIL import Image
    with open(caminho, "rb") as f:
        dados = f.read()
    mime = EXTENSOES_IMAGEM[os.path.splitext(str(caminho))[1].lower()]
    with Image.open(io.BytesIO(dados)) as imagem:
        tamanho = imagem.size
        if mime == "image/bmp" or max(tamanho) > LADO_MAXIMO_IMAGEM or len(dados) > BYTES_MAXIMOS_IMAGEM:
            copia = imagem.convert("RGB")
            copia.thumbnail((LADO_MAXIMO_IMAGEM, LADO_MAXIMO_IMAGEM))
            saida = io.BytesIO()
            copia.save(saida, format="JPEG", quality=88)
            dados, mime, tamanho = saida.getvalue(), "image/jpeg", copia.size
    return {"nome": os.path.basename(caminho), "tipo": "imagem", "mime": mime, "dados": dados, "tamanho": tamanho}


def preparar_anexo(caminho: str) -> dict:
    """Lê um arquivo (texto ou imagem) para anexar à próxima mensagem do chat."""
    if eh_imagem(caminho):
        return _preparar_imagem(caminho)
    with open(caminho, "r", encoding="utf-8") as f:
        return {"nome": os.path.basename(caminho), "tipo": "texto", "conteudo": f.read().strip()}


def historico_chat() -> list:
    """
    Conversa salva do chat local como lista de (papel, texto),
    papel ∈ {"usuario", "silent", "resumo"}.
    """
    memorias = me.carregar_memorias(*_identificadores_chat_local())
    if not memorias or not memorias.strip():
        return []
    partes = re.split(r'(Prompt Usuário:|Resposta:|Resumo de Memórias:)', memorias)
    papeis = {"Prompt Usuário:": "usuario", "Resposta:": "silent", "Resumo de Memórias:": "resumo"}
    mensagens = []
    for i in range(1, len(partes), 2):
        conteudo = partes[i + 1].strip() if i + 1 < len(partes) else ""
        if conteudo:
            mensagens.append((papeis[partes[i].strip()], conteudo))
    return mensagens


def conversar(mensagem: str, anexos=None) -> str:
    """
    Envia a mensagem a Silent (com o mundo como contexto), salva na memória e devolve a resposta.
    'anexos' é uma lista de preparar_anexo(): textos viram blocos; imagens vão junto da mensagem.
    """
    if isinstance(anexos, dict):
        anexos = [anexos]
    anexos = anexos or []
    guild_id, guild_name, userid, user_name = _identificadores_chat_local()
    memorias = me.carregar_memorias(guild_id, guild_name, userid, user_name)

    blocos = []
    for anexo in anexos:
        if anexo.get("tipo") == "imagem":
            blocos.append(tc("chat.bloco_imagem", nome=anexo["nome"]))
        else:
            blocos.append(tc("chat.bloco_anexo", nome=anexo["nome"], conteudo=anexo["conteudo"]))
    if memorias:
        blocos.append(tc("chat.bloco_historico", historico=memorias))
    blocos.append(tc("chat.bloco_mensagem", mensagem=mensagem))

    resposta = au.ask_ai(
        contents="\n\n".join(blocos),
        system_instruction=instrucoes_chat(),
        temperature=0.6,
        use_world_context=True,
        foco=contexto.Foco(texto=mensagem, historico="\n".join(
            [memorias or ""] + [a["conteudo"] for a in anexos if a.get("tipo") != "imagem"])),
        imagens=[{"mime": a["mime"], "dados": a["dados"]} for a in anexos if a.get("tipo") == "imagem"] or None,
    )
    resposta = me.trim_incomplete_sentences(resposta or "")
    if resposta:
        registro = mensagem
        if anexos:
            registro += "\n" + tc("chat.registro_anexos", nomes=", ".join(a["nome"] for a in anexos))
        me.salvar_memoria(guild_id, guild_name, userid, user_name, registro, resposta)
    return resposta


def conversa_como_texto(limite: int = 12) -> str:
    """As últimas mensagens do chat como texto corrido (para virar a ideia do WorldBuilder)."""
    linhas = []
    for papel, conteudo in historico_chat()[-limite:]:
        if papel == "resumo":
            linhas.append(tc("chat.texto_resumo", texto=conteudo))
        else:
            linhas.append(f"{tc('chat.texto_mestre') if papel == 'usuario' else 'Silent'}: {conteudo}")
    return "\n\n".join(linhas)
