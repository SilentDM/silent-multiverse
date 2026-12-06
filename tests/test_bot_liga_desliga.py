"""Botão de ligar/desligar o bot do Discord (Opções → Discord), com um cliente falso: sem conexão real."""
import asyncio
import os
import sys
import time
import types
import unittest
from unittest import mock

import tests  # noqa: F401  (isola a pasta de dados)

import bot.runner as runner
import core.config as cfg


class ClienteFalso:
    def __init__(self):
        self.inicios = 0
        self.limpezas = 0
        self.callback_guilds = None
        self._fechado = False
        self._parar = None

    def is_closed(self):
        return self._fechado

    def is_ready(self):
        return not self._fechado

    def clear(self):
        self.limpezas += 1
        self._fechado = False

    async def start(self, token):
        self.inicios += 1
        self._parar = asyncio.Event()
        await self._parar.wait()             # "conectado" até alguém fechar

    async def close(self):
        self._fechado = True
        if self._parar:
            self._parar.set()


def esperar(condicao, limite=5.0):
    fim = time.time() + limite
    while time.time() < fim:
        if condicao():
            return True
        time.sleep(0.02)
    return False


class TesteLigaDesliga(unittest.TestCase):
    def setUp(self):
        self.token = os.environ.get("DISCORD_TOKEN")
        os.environ["DISCORD_TOKEN"] = "token-de-teste"
        self.cliente = ClienteFalso()
        modulo = types.ModuleType("bot.dbot")
        modulo.discordclient = self.cliente
        mock.patch.dict(sys.modules, {"bot.dbot": modulo}).start()
        cfg.atualizar_configuracoes({runner.CHAVE_LIGADO: True})
        self.estados = []
        mock.patch.object(runner.ev, "emitir", side_effect=lambda nome, valor: self.estados.append(valor)).start()

    def tearDown(self):
        runner.parar()
        mock.patch.stopall()
        cfg.atualizar_configuracoes({runner.CHAVE_LIGADO: True})
        if self.token is None:
            os.environ.pop("DISCORD_TOKEN", None)
        else:
            os.environ["DISCORD_TOKEN"] = self.token

    def _conectado(self):
        return esperar(lambda: runner._loop is not None and runner._loop.is_running() and self.cliente.inicios > 0)

    def test_padrao_e_ligado(self):
        self.assertTrue(cfg.DEFAULT_SETTINGS[runner.CHAVE_LIGADO])
        self.assertTrue(runner.ligado())
        runner.iniciar()
        self.assertTrue(self._conectado())
        self.assertEqual(self.estados[-1], runner.CONECTANDO)

    def test_desligar_desconecta_e_fica_salvo(self):
        runner.iniciar()
        self.assertTrue(self._conectado())
        runner.definir_ligado(False)
        self.assertTrue(self.cliente.is_closed())                        # saiu do Discord
        self.assertFalse(runner.rodando())
        self.assertEqual(self.estados[-1], runner.DESLIGADO)
        self.assertFalse(cfg.obter(runner.CHAVE_LIGADO))
        # O programa abre de novo com o bot desligado: nem tenta conectar
        inicios = self.cliente.inicios
        runner.iniciar()
        time.sleep(0.1)
        self.assertEqual(self.cliente.inicios, inicios)
        self.assertEqual(self.estados[-1], runner.DESLIGADO)

    def test_religar_sem_reiniciar_o_programa(self):
        runner.iniciar(ao_descobrir_servidores=lambda servidores: None)
        self.assertTrue(self._conectado())
        runner.definir_ligado(False)
        runner.definir_ligado(True)
        self.assertTrue(esperar(lambda: self.cliente.inicios == 2))
        self.assertEqual(self.cliente.limpezas, 1)                       # o mesmo cliente "reaberto"
        self.assertTrue(runner.rodando())
        self.assertIsNotNone(runner._ao_descobrir)                       # o aviso de servidores continua ligado
        runner.iniciar()                                                 # já rodando: não abre outra conexão
        time.sleep(0.1)
        self.assertEqual(self.cliente.inicios, 2)

    def test_sem_token_fica_desativado(self):
        os.environ.pop("DISCORD_TOKEN", None)
        runner.definir_ligado(True)
        self.assertEqual(self.estados[-1], runner.DESATIVADO)
        self.assertEqual(self.cliente.inicios, 0)


if __name__ == "__main__":
    unittest.main()
