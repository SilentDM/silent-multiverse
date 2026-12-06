"""
Spoilers pelo Discord: a resposta nunca cita arquivos do projeto, os jogadores nem ficam sabendo o nome dos
arquivos secretos, e um parecer da revisão nunca toma o lugar do texto de um arquivo. Sem rede.
"""
import asyncio
import json
import unittest
from unittest import mock

from tests.util import novo_projeto, apagar, ia_falsa, usar_idioma

import bot.bot_actions as actions
import core.config as cfg
import engine.expander as ex
import engine.project_utils as pu

# Do jeito que o modelo respondeu em 05/12/2026 (com nomes inventados)
RESPOSTA_COM_ARQUIVOS = (
    "Este mundo chama-se **Valia** 🔗 [Aventureiros.md](Aventureiros.md) — um continente marcado por guerras "
    "🔗 [Roteiro Oculto.md](Roteiro%20Oculto.md).\n\n"
    "O epicentro é a **Capital** 🔗 [Capital.md](Capital.md), sob o rei [[Rei Aldren|Aldren]].\n\n"
    "Vocês entram em cena 🔗 [Aventureiros.md](Aventureiros.md), 🔗 [Roteiro Oculto.md](Roteiro%20Oculto.md). "
    "Mais detalhes no canal: 🔗 [Ver no Discord](https://discord.com/channels/1/2/3). "
    "Veja também Capital.md e (Roteiro Oculto.md)."
)


class TesteRespostaDoBot(unittest.TestCase):
    def test_sem_links_nem_nomes_de_arquivo(self):
        limpo = actions.limpar_referencias_a_arquivos(RESPOSTA_COM_ARQUIVOS, ocultos=["Roteiro Oculto"])
        self.assertNotIn(".md", limpo)
        self.assertNotIn("Roteiro Oculto", limpo)                         # o nome do arquivo secreto some de vez
        self.assertNotIn("[[", limpo)
        self.assertIn("**Valia** — um continente marcado por guerras.", limpo)
        self.assertIn("sob o rei Aldren.", limpo)
        self.assertIn("Vocês entram em cena.", limpo)
        self.assertIn("🔗 [Ver no Discord](https://discord.com/channels/1/2/3)", limpo)   # link do Discord fica
        self.assertIn("Veja também Capital e.", limpo)

    def test_mestre_ve_os_nomes_mas_sem_formato_de_arquivo(self):
        limpo = actions.limpar_referencias_a_arquivos(RESPOSTA_COM_ARQUIVOS)
        self.assertNotIn(".md", limpo)
        self.assertNotIn("](", limpo.replace("](https://", ""))
        self.assertIn("(Roteiro Oculto)", limpo)

    def test_resposta_e_memoria_passam_pela_limpeza(self):
        raiz = novo_projeto({"Capital.md": "# Capital\nA cidade.",
                             "Roteiro Oculto.md": "---\nstatus: segredo\n---\n# Roteiro\nO rei morre."})
        try:
            with mock.patch.object(actions.memory, "carregar_memorias",
                                   return_value="Resposta: veja 🔗 [Roteiro Oculto.md](Roteiro%20Oculto.md)"), \
                    mock.patch.object(actions.memory, "salvar_memoria") as salvar, \
                    ia_falsa(RESPOSTA_COM_ARQUIVOS) as ia:
                resposta = asyncio.run(actions.processar_mensagem_ia("O que é Valia?", False, "ana", "g1", "Mesa", "9"))
            self.assertNotIn("Roteiro Oculto", ia.ultima["contents"])          # a memória antiga também
            self.assertNotIn("Roteiro Oculto", resposta)
            self.assertNotIn(".md", resposta)
            self.assertNotIn("Roteiro Oculto", salvar.call_args.args[5])         # a memória guarda a versão limpa
        finally:
            apagar(raiz)


class TesteContextoDosJogadores(unittest.TestCase):
    def setUp(self):
        usar_idioma("pt_br")
        self.raiz = novo_projeto({
            "Capital.md": "# Capital\nA cidade do rei.\n\nO plano está em [[Roteiro Oculto]].\n\nOs muros são altos.",
            "Mansao.md": "# Mansão\nUma casa antiga.\n\n2. Veja Roteiro Oculto.md para o assassinato.",
            "Roteiro Oculto.md": "---\nstatus: segredo\n---\n# Roteiro\nO rei morre no ato 3.",
        })

    def tearDown(self):
        apagar(self.raiz)

    def test_nome_do_arquivo_secreto_nao_aparece_para_jogadores(self):
        self.assertEqual(pu.nomes_ocultos_para_jogadores(), ["Roteiro Oculto"])
        jogadores = pu.montar_contexto_mundo(is_dm=False)
        self.assertNotIn("Roteiro Oculto", jogadores)
        self.assertNotIn("assassinato", jogadores)                          # o parágrafo que cita sai inteiro
        self.assertIn("Os muros são altos.", jogadores)                     # o resto do arquivo fica
        self.assertIn("Uma casa antiga.", jogadores)
        mestre = pu.montar_contexto_mundo(is_dm=True)
        self.assertIn("[[Roteiro Oculto]]", mestre)                         # o Mestre vê tudo
        self.assertIn("O rei morre no ato 3.", mestre)


class TesteRevisaoDoExpander(unittest.TestCase):
    def setUp(self):
        usar_idioma("pt_br")
        self.raiz = novo_projeto({"Mansao.md": "# Mansão\nUma casa antiga. <-- TODO: descreva os salões"})
        self.alvo = self.raiz / "Mansao.md"

    def tearDown(self):
        apagar(self.raiz)

    def test_parecer_no_lugar_do_texto_nao_e_gravado(self):
        escrito = "# Mansão\nUma casa antiga.\n\n## Salões\n" + "Colunas de mármore e tapeçarias. " * 30
        parecer = "Como Editor de Lore, revisei o arquivo **Mansao.md**. O texto está consistente com o roteiro."

        def resposta(chamada):
            if chamada.get("response_schema"):
                return json.dumps({"aprovado": True, "critica": "ok", "texto_final": parecer})
            return escrito
        with ia_falsa(resposta):
            ex.processar_arquivo_unico(self.alvo)
        texto = self.alvo.read_text(encoding="utf-8")
        self.assertIn("Colunas de mármore", texto)
        self.assertNotIn("Editor de Lore", texto)


if __name__ == "__main__":
    unittest.main()
