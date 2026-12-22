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
import core.secret_filter as sf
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


class TesteRespostaParaJogador(unittest.TestCase):
    NPC = ("# Rei Aldren\n## 📜 Visão Geral\nRei da Capital.\n\n## 🧠 Personalidade & Motivação\nConsumido pela paranoia.\n\n"
           "### Medos\nO escuro.\n\n## Aparência\nBarba branca.\n\n## Segredos\nMatou o irmão.\n\n"
           "## Informações para o Mestre (DM)\nUse no ato 2.\n\n## Rumores\nDizem que há um segredo no poço.")

    def test_secoes_pessoais_e_do_mestre_ficam_de_fora(self):
        usar_idioma("pt_br")
        raiz = novo_projeto({"Rei Aldren.md": self.NPC})
        try:
            jogadores, mestre = pu.montar_contexto_mundo(is_dm=False), pu.montar_contexto_mundo(is_dm=True)
        finally:
            apagar(raiz)
        for trecho in ("paranoia", "O escuro", "Matou o irmão", "ato 2"):
            self.assertNotIn(trecho, jogadores)
            self.assertIn(trecho, mestre)
        for trecho in ("Rei da Capital", "Barba branca", "um segredo no poço"):      # a palavra solta não esconde nada
            self.assertIn(trecho, jogadores)

    def test_titulos(self):
        for titulo in ("🤫 Segredos & Crimes", "Resumo para o Mestre", "Visão Geral (para você como Mestre)", "Checklist do Mestre (antes)",
                       "🧠 Personality & Motivation", "GM Summary", "Overview (for you as the GM)", "Secrets"):
            self.assertTrue(sf.titulo_do_mestre(titulo), titulo)
        for titulo in ("Mestre Igor, O Carrasco", "Mestre Portuário Harlen Drax", "Aparência & Comportamento", "Rumores", "Conexões & Relações",
                       "A Oficina do Mestre Ferreiro", "Dogmas"):
            self.assertFalse(sf.titulo_do_mestre(titulo), titulo)

    def test_instrucoes_proprias_para_jogador(self):
        for idioma, trecho in (("pt_br", "NUNCA diga nem insinue"), ("en_us", "NEVER say or hint")):
            usar_idioma(idioma)
            for eh_mestre in (False, True):
                with ia_falsa("Ok.") as ia, mock.patch.object(actions.memory, "salvar_memoria"), \
                        mock.patch.object(actions.memory, "carregar_memorias", return_value=""):
                    asyncio.run(actions.processar_mensagem_ia("Quais os segredos do rei?", eh_mestre, "ana", "g1", "Mesa", "9"))
                self.assertEqual(trecho in ia.ultima["system_instruction"], not eh_mestre)
                self.assertEqual(ia.ultima["contents"].endswith(actions.tc("bot.lembrete_jogador")), not eh_mestre)
        usar_idioma("pt_br")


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
