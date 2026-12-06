"""
Ciclo de vida do bot do Discord dentro do programa (antes vivia no gui.py).

iniciar() sobe o bot numa thread própria com seu event loop; o estado é
publicado por callbacks e pelo evento "discord.estado" ("desativado" = sem token,
"desligado" = o Mestre desligou nas Opções, "conectando", "online", "erro").
parar() encerra a conexão. definir_ligado() liga/desliga sem reiniciar o programa.
"""
import asyncio
import os
import threading

import core.config as cfg
import core.eventos as ev
import core.tarefas as tarefas
from core.i18n import t

DESATIVADO, DESLIGADO, CONECTANDO, ONLINE, ERRO = "desativado", "desligado", "conectando", "online", "erro"
CHAVE_LIGADO = "discord_bot_ligado"

_loop = None
_thread = None
_estado = DESATIVADO
_ao_descobrir = None                 # callback da interface, guardado para religar o bot depois
_trava_liga = threading.Lock()       # um liga/desliga por vez (cliques rápidos no botão)


def estado() -> str:
    return _estado


def _definir_estado(novo):
    global _estado
    _estado = novo
    ev.emitir("discord.estado", novo)


def token_configurado() -> bool:
    return bool(os.getenv("DISCORD_TOKEN", "").strip())


def ligado() -> bool:
    """O Mestre quer o bot respondendo? (Opções → Discord; o padrão é ligado)"""
    return bool(cfg.obter(CHAVE_LIGADO, True))


def rodando() -> bool:
    return _thread is not None and _thread.is_alive()


def iniciar(ao_descobrir_servidores=None):
    """
    Inicia o bot em segundo plano (se houver DISCORD_TOKEN e ele estiver ligado nas Opções).
    ao_descobrir_servidores([(id, nome)]) roda na interface.
    """
    global _ao_descobrir, _thread
    if ao_descobrir_servidores is not None:
        _ao_descobrir = ao_descobrir_servidores
    if not token_configurado():
        _definir_estado(DESATIVADO)
        return
    if not ligado():
        _definir_estado(DESLIGADO)
        ev.log(t("discord.log_desligado"))
        return
    if rodando():
        return

    def _rodar():
        global _loop
        if not ligado():                       # desligado entre o pedido e o início da thread
            return
        try:
            ev.log(t("discord.log_iniciando"))
            from bot.dbot import discordclient

            def _servidores(guilds_info):
                _definir_estado(ONLINE)
                ev.log(t("discord.log_online"))
                if _ao_descobrir:
                    tarefas.na_interface(_ao_descobrir, guilds_info)

            discordclient.callback_guilds = _servidores
            if discordclient.is_closed():
                discordclient.clear()          # desligado antes: o mesmo cliente volta a conectar
            _loop = asyncio.new_event_loop()
            asyncio.set_event_loop(_loop)
            _definir_estado(CONECTANDO)
            _loop.run_until_complete(discordclient.start(os.getenv("DISCORD_TOKEN", "").strip()))
        except Exception as e:
            ev.log(t("discord.log_erro", erro=e))
            _definir_estado(ERRO)
        finally:
            if _loop is not None and not _loop.is_running():
                try:
                    _loop.close()
                except Exception:
                    pass

    _thread = threading.Thread(target=_rodar, daemon=True, name="bot-discord")
    _thread.start()


def parar(timeout: float = 3.0):
    """Encerra a conexão com o Discord (se estiver rodando)."""
    try:
        if _loop and _loop.is_running():
            from bot.dbot import discordclient
            futuro = asyncio.run_coroutine_threadsafe(discordclient.close(), _loop)
            futuro.result(timeout=timeout)
        if _thread is not None:
            _thread.join(timeout=timeout)
    except Exception as e:
        ev.log(t("discord.log_erro_encerrar", erro=e))


def definir_ligado(ativo: bool):
    """
    Liga ou desliga o bot e guarda a escolha (vale também na próxima vez que o programa abrir).
    Desligado, o bot sai do Discord (aparece offline) e ninguém recebe respostas. Pode demorar alguns segundos:
    chame em segundo plano.
    """
    with _trava_liga:
        cfg.atualizar_configuracoes({CHAVE_LIGADO: bool(ativo)})
        if ativo:
            iniciar()
            return
        parar()
        if token_configurado():
            _definir_estado(DESLIGADO)
            ev.log(t("discord.log_desligado"))


def sincronizar_canais(servidor_id: str, ao_concluir=None, ao_falhar=None) -> bool:
    """
    Relê agora os canais de conhecimento configurados. ao_concluir((canais, mensagens)).
    Devolve False se o bot não estiver conectado.
    """
    try:
        from bot.dbot import discordclient
        import bot.discord_scraper as scraper
    except Exception:
        return False
    if not discordclient or not discordclient.is_ready():
        return False

    futuro = asyncio.run_coroutine_threadsafe(
        scraper.varrer_e_salvar_canais_conhecimento(discordclient, cfg.obter_configuracao_servidor(servidor_id)),
        discordclient.loop,
    )

    def _fim(f):
        try:
            resultado = f.result()
        except Exception as erro:
            ev.log(t("discord.log_erro_sync", erro=erro))
            if ao_falhar:
                tarefas.na_interface(ao_falhar, erro)
            return
        if ao_concluir:
            tarefas.na_interface(ao_concluir, resultado)

    futuro.add_done_callback(_fim)
    return True
