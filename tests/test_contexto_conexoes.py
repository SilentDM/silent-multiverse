"""Contexto por conexões: o que cada chamada recebe, o resumo do resto e o segredo dos jogadores."""
import unittest
from unittest import mock

from tests import util

import core.ai_utils as au
import core.cache_gemini as cg
import core.config as cfg
import engine.contexto as contexto
import engine.lore_auditor as auditor
import engine.melhorar as melhorar
import engine.project_utils as pu
import engine.requisicao as requisicao

MUNDO = {
    "Visao.md": "---\ncontexto: sempre\n---\n# Visão\nA cidade de cinzas vive sob um inverno que nunca termina.",
    "Solto.md": "# Solto\nUm arquivo da raiz que não tem ligação com coisa alguma do mundo.",
    "NPCs/Edric Valmor.md": "---\naliases: [O Herdeiro]\n---\n# Edric\nPríncipe que mora no [[Palácio de Vidro]] e teme a irmã.",
    "NPCs/Vizinho.md": "# Vizinho\nMora na mesma pasta e não cita ninguém, nem é citado.",
    "Locais/Palácio de Vidro.md": "# Palácio\nErguido sobre a [[Cripta Funda]], brilha ao amanhecer na colina.",
    "Locais/Cripta Funda.md": "# Cripta\nGuarda a [[Lâmina Final]] desde o primeiro rei da dinastia.",
    "Itens/Lâmina Final.md": "# Lâmina\nEspada forjada com gelo eterno, ninguém a empunha há séculos.\n\nDetalhe longo da lâmina.",
    "Tavernas/O Corvo.md": "# O Corvo\nTaverna onde [[Edric Valmor]] bebe disfarçado nas noites frias.",
    "Tavernas/Serraria da Ponte.md": "# Serraria\nMadeira para navios, tocada por três irmãos muito desconfiados.",
    "Segredos/Traição.md": "---\nstatus: segredo\n---\n# Traição\n[[Edric Valmor]] vai matar o rei com a ajuda do Vizinho.",
}


class TesteContexto(unittest.TestCase):
    def setUp(self):
        self.raiz = util.novo_projeto(MUNDO)
        self.addCleanup(util.apagar, self.raiz)

    def motivos(self, foco, is_dm=True):
        return {a.stem: m for a, m in contexto.selecionar(foco, is_dm).items()}

    def arquivo(self, relativo):
        return self.raiz / relativo

    def test_dois_niveis_basico_e_pasta(self):
        m = self.motivos(contexto.foco_do_arquivo(self.arquivo("NPCs/Edric Valmor.md")))
        self.assertEqual(m, {"Visao": "basico", "Palácio de Vidro": "citado", "O Corvo": "cita", "Traição": "cita",
                             "Vizinho": "pasta", "Cripta Funda": "nivel2"})

    def test_a_raiz_nao_conta_como_pasta(self):
        self.arquivo("Outro.md").write_text("# Outro\nFala do [[Vizinho]] e de mais nada.", encoding="utf-8")
        m = self.motivos(contexto.foco_do_arquivo(self.arquivo("Outro.md")))
        self.assertEqual(m, {"Visao": "basico", "Vizinho": "citado"})

    def test_o_resto_vai_em_resumo_e_o_arquivo_do_pedido_nao_se_repete(self):
        texto = contexto.montar(contexto.foco_do_arquivo(self.arquivo("NPCs/Edric Valmor.md")))
        self.assertIn("- Itens/Lâmina Final.md: Espada forjada com gelo eterno", texto)
        self.assertNotIn("Detalhe longo da lâmina", texto)
        self.assertNotIn("teme a irmã", texto)                       # já está no pedido
        self.assertIn("Guarda a [[Lâmina Final]]", texto)           # nível 2, inteiro
        self.assertIn("Lâmina Final.md", (pu.log_path(contexto.ARQUIVO_ULTIMO)).read_text(encoding="utf-8"))

    def test_nomes_apelidos_e_links_com_titulo(self):
        mundo = contexto.mundo()
        for link in ("Edric Valmor", "O Herdeiro", "Príncipe Edric Valmor", "NPCs/Edric Valmor#Laços|ele", "edric_valmor"):
            self.assertEqual(mundo.resolver(link).stem, "Edric Valmor", link)
        self.assertIsNone(mundo.resolver("Ponte"))                    # nunca adivinha "Serraria da Ponte"
        self.assertEqual({a.stem for a in mundo.citados("o herdeiro entrou na cripta funda.")}, {"Edric Valmor", "Cripta Funda"})

    def test_objetivo_e_referencias_sao_nivel_1(self):
        alvo = self.arquivo("Tavernas/Serraria da Ponte.md")
        req = requisicao.nova("melhorar", alvo, "ligue ao Vizinho", referencias=["Locais/Cripta Funda.md"])
        m = self.motivos(contexto.foco_do_arquivo(alvo, "", req))
        self.assertEqual((m["Vizinho"], m["Cripta Funda"], m["Lâmina Final"]), ("citado", "citado", "nivel2"))

    def test_tag_em_comum(self):
        for nome in ("NPCs/Vizinho.md", "Itens/Lâmina Final.md"):
            arq = self.arquivo(nome)
            arq.write_text("---\ntags: [gelo]\n---\n" + arq.read_text(encoding="utf-8"), encoding="utf-8")
        self.assertEqual(self.motivos(contexto.foco_do_arquivo(self.arquivo("NPCs/Vizinho.md")))["Lâmina Final"], "tag")

    def test_pergunta_procura_por_nome_pasta_e_assunto(self):
        self.assertEqual(self.motivos(contexto.Foco(texto="Onde mora Edric Valmor?"))["Palácio de Vidro"], "nivel2")
        self.assertEqual(self.motivos(contexto.Foco(texto="Liste as tavernas"))["Serraria da Ponte"], "busca")
        self.assertEqual(self.motivos(contexto.Foco(texto="quem forja espada de gelo?"))["Lâmina Final"], "busca")
        self.assertEqual(self.motivos(contexto.Foco(texto="oi", historico="falamos da Cripta Funda"))["Cripta Funda"], "conversa")

    def test_personagem_leva_o_proprio_arquivo(self):
        m = self.motivos(contexto.foco_do_personagem("Edric Valmor", "bom dia"))
        self.assertEqual((m["Edric Valmor"], m["O Corvo"]), ("partida", "cita"))

    def test_sem_pista_vai_o_mundo_inteiro(self):
        self.assertEqual(contexto.montar(contexto.Foco(texto="oi")), "")

    def test_jogador_nao_ve_segredo_nem_pelo_indice(self):
        for pergunta in ("Edric Valmor", "Traição", "quem vai matar o rei?", "quais os segredos?"):
            texto = contexto.montar(contexto.Foco(texto=pergunta), is_dm=False)
            self.assertNotIn("Trai", texto, pergunta)
            self.assertNotIn("matar o rei", texto, pergunta)
            self.assertNotIn("Segredos/", texto, pergunta)
        self.assertIn("Traição", contexto.montar(contexto.Foco(texto="Edric Valmor, Traição")))

    def test_mudanca_no_disco_aparece_na_hora(self):
        foco = contexto.foco_do_arquivo(self.arquivo("Locais/Cripta Funda.md"))
        self.assertNotIn("Serraria da Ponte", self.motivos(foco))
        self.arquivo("Tavernas/Serraria da Ponte.md").write_text("# Serraria\nTem um túnel até a [[Cripta Funda]].", encoding="utf-8")
        self.assertEqual(self.motivos(foco)["Serraria da Ponte"], "cita")

    def test_rascunho_pode_ser_o_ponto_de_partida(self):
        alvo = self.arquivo("Novo.md")
        alvo.write_text("---\nstatus: rascunho\n---\n# Novo\nAmigo de [[Edric Valmor]].", encoding="utf-8")
        self.assertEqual(self.motivos(contexto.foco_do_arquivo(alvo))["Edric Valmor"], "citado")

    def test_chamadas_usam_o_filtro_e_a_auditoria_nao(self):
        alvo = self.arquivo("NPCs/Edric Valmor.md")
        with util.ia_falsa("# Edric\nTexto novo.") as ia, mock.patch.object(cg, "force_rebuild_world_context"):
            melhorar.melhorar_arquivo(alvo, "melhore")
            self.assertIn("Cripta Funda", ia.ultima["contexto_pronto"])
            auditor.executar_auditoria()
            self.assertNotIn("contexto_pronto", ia.ultima)
            self.assertTrue(ia.ultima["use_world_context"])
            cfg.atualizar_configuracoes({"contexto_por_conexoes": False})
            melhorar.melhorar_arquivo(alvo, "melhore")
            self.assertNotIn("contexto_pronto", ia.ultima)

    def test_erro_no_filtro_nao_impede_a_geracao(self):
        with util.ia_falsa("ok") as ia, mock.patch.object(contexto, "montar", side_effect=ValueError("x")):
            self.assertEqual(au.ask_ai(contents="x", foco=contexto.Foco(texto="Edric Valmor")), "ok")
            self.assertNotIn("contexto_pronto", ia.ultima)

    def test_gemini_manda_o_contexto_no_pedido_sem_enviar_arquivo(self):
        import core.ai_gemini as ag
        resposta = mock.Mock(text="ok")
        with mock.patch.dict("os.environ", {"GOOGLE_API_KEY": "chave"}), \
                mock.patch.object(cg, "prepare_world_context") as preparar, \
                mock.patch.object(ag, "generate_content_with_fallback", return_value=resposta) as gerar:
            ag.ask_ai(contents="pergunta", contexto_pronto="MUNDO")
        preparar.assert_not_called()
        self.assertEqual(gerar.call_args.args[0], ["MUNDO", "pergunta"])

    def test_reconstrucao_adiada_so_descarta(self):
        registro = pu.log_path("Gemini_cache_id.json")
        registro.write_text("{}", encoding="utf-8")
        with mock.patch.object(cg, "prepare_world_context") as preparar:
            cg.force_rebuild_world_context(adiar=True)
            self.assertFalse(registro.exists())
            preparar.assert_not_called()
            cg.force_rebuild_world_context()
            preparar.assert_called_once()


if __name__ == "__main__":
    unittest.main()
