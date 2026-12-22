"""Bot do Discord (sem conexão real), dados e memória."""
import types
import unittest

from tests.util import usar_idioma

import bot.dice_roller as dados
import core.memory as me
import engine.project_utils as pu


class TesteDados(unittest.TestCase):
    def test_rolagens_e_uso(self):
        usar_idioma("pt_br")
        for expressao in ("1d20+5", "2d6+3 dano", "2d20kh1+3", "3#1d8+2"):
            self.assertNotIn("Uso", dados.rolar_dados(expressao), expressao)
        self.assertIn("Uso", dados.rolar_dados(""))
        usar_idioma("en_us")
        self.assertIn("Usage", dados.rolar_dados("bananas"))
        usar_idioma("pt_br")

    def test_rolagem_enorme_cabe_numa_mensagem_do_discord(self):
        repetida = dados.rolar_dados("20#50d1000+50d1000")
        self.assertLessEqual(len(repetida), 2000)
        self.assertTrue(repetida.rstrip().endswith("`"))                 # a soma geral continua no fim
        unica = dados.rolar_dados("50d1000+50d1000+50d1000 " + "motivo " * 300)
        self.assertLessEqual(len(unica), 2000)
        self.assertTrue(unica.startswith("`"))                           # o total continua no começo

    def test_erro_inesperado_vai_para_o_log_sem_quebrar(self):
        from unittest import mock
        with mock.patch.object(dados, "avaliar_expressao_composta", side_effect=ValueError("x")):
            self.assertIn("Uso", dados.rolar_dados("1d20"))               # antes: NameError (t sem import)


class TesteRespostas(unittest.TestCase):
    def test_corte_de_frase_preserva_links_e_markdown(self):
        link = "A regra diz que não pode.\n🔗 [Ver no Discord](https://discord.com/x)"
        self.assertEqual(me.trim_incomplete_sentences(link), link)
        lista = "# Título\n\nParágrafo.\n\n- item um\n- item dois"
        self.assertEqual(me.trim_incomplete_sentences(lista), lista)
        cortado = "Frase um.\n\nFrase dois completa. E então o dragão"
        self.assertEqual(me.trim_incomplete_sentences(cortado), "Frase um.\n\nFrase dois completa.")

    def test_intencao_em_portugues_e_ingles(self):
        usar_idioma("pt_br")
        self.assertEqual(pu.detectar_intencao("Onde fica Valia?"), "Foque na localização")
        self.assertEqual(pu.detectar_intencao("Where is Valia?"), "Foque na localização")
        self.assertEqual(pu.detectar_intencao("cômodo antigo"), "")   # não confunde "como" dentro de palavras


class TestePermissaoMestre(unittest.TestCase):
    def test_ids_de_mestre(self):
        try:
            import bot.bot_actions as ba
        except ImportError:
            self.skipTest("discord.py não instalado")
        mensagem = types.SimpleNamespace(author=types.SimpleNamespace(id=123456789012345678, name="gm", roles=[]))
        self.assertTrue(ba.verificar_permissao_mestre(mensagem, {"discord_roles_dm": ""}, "111, 123456789012345678"))
        self.assertFalse(ba.verificar_permissao_mestre(mensagem, {"discord_roles_dm": ""}, "999"))
        cargo = types.SimpleNamespace(name="Mestre")
        mensagem.author.roles = [cargo]
        self.assertTrue(ba.verificar_permissao_mestre(mensagem, {"discord_roles_dm": "Mestre, DM"}, ""))


class TesteModoJogador(unittest.TestCase):
    """[jogador] na mensagem: o Mestre recebe a resposta de jogador, sem o histórico de Mestre."""

    def _perguntar(self, texto, cargos=("Mestre",)):
        import asyncio
        import contextlib
        import importlib
        import os
        import sys
        from unittest import mock
        import bot.bot_actions as ba

        @contextlib.asynccontextmanager
        async def digitando():
            yield

        async def nada(*a, **k):
            return None

        with mock.patch.dict(os.environ, {"DISCORD_TOKEN": "token-de-teste", "MESTRE_DISCORD_ID": ""}), \
                mock.patch("core.credentials.carregar_todas_credenciais"), mock.patch.dict(sys.modules):
            sys.modules.pop("bot.dbot", None)
            dbot = importlib.import_module("bot.dbot")
            canal = types.SimpleNamespace(name="geral", id=1, typing=digitando, send=nada)
            autor = types.SimpleNamespace(id=77, name="gm", roles=[types.SimpleNamespace(name=c) for c in cargos])
            respostas = []

            async def responder(*a, **k):
                respostas.append(k.get("embed"))
            mensagem = types.SimpleNamespace(author=autor, channel=canal, content=texto, reply=responder,
                                             guild=types.SimpleNamespace(id=5, name="Mesa"))
            ia = mock.AsyncMock(return_value="Resposta.")
            config = {"discord_prefix": "!ao", "discord_roles_dm": "Mestre"}
            with mock.patch.object(ba, "processar_mensagem_ia", ia), mock.patch.object(dbot.asyncio, "sleep", nada), \
                    mock.patch.object(dbot.st, "obter_configuracao_servidor", return_value=config):
                asyncio.run(dbot.on_message(mensagem))
        return ia.call_args.kwargs, respostas[0].footer.text

    def test_mestre_com_a_marca_vira_jogador(self):
        usar_idioma("pt_br")
        for texto in ("!Ao [jogador] Como começa?", "!ao [ JOGADOR ] Como começa?", "!ao Como começa? [player]"):
            pedido, rodape = self._perguntar(texto)
            self.assertFalse(pedido["eh_mestre"], texto)
            self.assertEqual(pedido["prompt"], "Como começa?")
            self.assertEqual(pedido["userid"], "77_jogador")
            self.assertIn("Jogador", rodape)

    def test_sem_a_marca_nada_muda(self):
        pedido, rodape = self._perguntar("!ao Como começa?")
        self.assertEqual((pedido["eh_mestre"], pedido["userid"]), (True, "77"))
        self.assertIn("Mestre", rodape)
        pedido, _ = self._perguntar("!ao [jogador] Como começa?", cargos=("Bardo",))     # jogador comum: igual a sempre
        self.assertEqual((pedido["eh_mestre"], pedido["userid"]), (False, "77"))

    def test_historico_de_mestre_nao_entra_no_modo_jogador(self):
        me.salvar_memoria("5", "Mesa", "77", "gm", "oi", "O rei morre no ato 3.")
        self.assertIn("ato 3", me.carregar_memorias("5", "Mesa", "77", "gm"))
        self.assertEqual(me.carregar_memorias("5", "Mesa", "77_jogador", "gm"), "")
        me.salvar_memoria("5", "Mesa", "77_jogador", "gm", "oi", "Lore pública.")
        self.assertNotIn("pública", me.carregar_memorias("5", "Mesa", "77", "gm"))


if __name__ == "__main__":
    unittest.main()
