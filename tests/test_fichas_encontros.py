"""
Fichas de D&D 5e de 2024 (as contas são do programa, não da IA) e equilíbrio de encontros. IA falsa, sem rede.
"""
import unittest
from unittest import mock

from tests.util import novo_projeto, apagar, usar_idioma, ia_falsa
from tests.test_ia_idioma import aventura
from tests.test_requisicoes_notas import ficha_5e

import engine.calibrar as calibrar
import engine.dnd_schemas as dnd
import engine.encontros as encontros
import engine.fichas as fichas
import engine.geradores as geradores
import engine.homebrew as homebrew
import engine.poder as poder
import engine.requisicao as requisicao
import engine.srd_monstros as srd


def montar(**extra) -> fichas.FichaCombate5e:
    return fichas.FichaCombate5e.model_validate_json(ficha_5e(**extra))


class TesteContas(unittest.TestCase):
    def setUp(self):
        usar_idioma("pt_br")

    def tearDown(self):
        usar_idioma("pt_br")

    def test_numeros_derivados(self):
        ficha = montar(testes_de_resistencia=["constituicao"], iniciativa_proficiente=True,
                       pericias=[{"pericia": "percepcao"}, {"pericia": "furtividade", "especialista": True}])
        contas = fichas.Contas(ficha)
        self.assertEqual(contas.pontos_de_vida(), "102 (12d10 + 36)")            # Grande = d10, CON 16
        self.assertEqual(contas.proficiencia, 4)                                 # a tabela do Mestre, não a do SRD
        self.assertEqual((contas.resistencia("constituicao"), contas.resistencia("forca")), (7, 4))
        self.assertEqual(contas.pericias(), {"percepcao": 4, "furtividade": 10})
        self.assertEqual((contas.percepcao_passiva(), contas.iniciativa(), contas.cd("constituicao")), (14, 6, 15))
        self.assertEqual((contas.ataque(ficha.ataques[0]), contas.dano(ficha.ataques[0])), (8, "11 (2d6 + 4)"))

    def test_dado_de_vida_de_cada_tamanho(self):
        esperado = {"miudo": "5 (2d4)", "pequeno": "7 (2d6)", "medio": "9 (2d8)", "grande": "11 (2d10)",
                    "enorme": "13 (2d12)", "colossal": "21 (2d20)"}
        for tamanho, pv in esperado.items():
            ficha = montar(tamanho=tamanho, quantidade_dados_vida=2, constituicao=10)
            self.assertEqual(fichas.Contas(ficha).pontos_de_vida(), pv, tamanho)
        fraco = montar(tamanho="miudo", quantidade_dados_vida=1, constituicao=1)
        self.assertEqual(fichas.Contas(fraco).pontos_de_vida(), "1 (1d4 - 5)")   # nunca menos de 1 PV

    def test_dano(self):
        self.assertEqual(fichas.dano_com_media("1d8", 3), "7 (1d8 + 3)")
        self.assertEqual(fichas.dano_com_media("2d6 + 9", 4), "11 (2d6 + 4)")    # bônus inventado pela IA é ignorado
        self.assertEqual(fichas.dano_com_media("8d6"), "28 (8d6)")
        self.assertEqual(fichas.dano_com_media("1", 0), "1")
        magia = dict(nome="Raio", tipo="distancia", atributo="carisma", alcance="36 m", dados_dano="2d10",
                     tipo_dano="de fogo", soma_modificador=False)
        ficha = montar(carisma=18, ataques=[magia, dict(magia, soma_modificador=True, bonus_magico=1)])
        contas = fichas.Contas(ficha)
        self.assertEqual([contas.dano(a) for a in ficha.ataques], ["11 (2d10)", "16 (2d10 + 5)"])
        self.assertEqual([contas.ataque(a) for a in ficha.ataques], [8, 9])

    def test_dano_nas_descricoes(self):
        for antes, depois in (("sofre 4d10 de dano necrótico", "sofre 22 (4d10) de dano necrótico"),
                              ("Falha: 30 (8d6) de dano de fogo", "Falha: 28 (8d6) de dano de fogo"),
                              ("2d6 + 3 de dano", "10 (2d6 + 3) de dano"), ("takes 2d8 Fire damage", "takes 9 (2d8) Fire damage"),
                              ("convoca 1d4 esqueletos", "convoca 1d4 esqueletos")):
            self.assertEqual(fichas.danos_com_media(antes), depois)

    def test_tipo_de_dano_com_preposicao(self):
        toque = dict(nome="Toque", tipo="corpo_a_corpo", atributo="forca", alcance="1,5 m", dados_dano="2d6", tipo_dano="fogo",
                     dados_extra="1d6", tipo_extra="necrótico")
        self.assertIn("de dano de fogo mais 3 (1d6) de dano necrótico", fichas.ficha_5e_para_markdown(montar(ataques=[toque])))

    def test_cd_calculada_ou_corrigida(self):
        contas = fichas.Contas(montar())                                         # ND 5, CON 16: CD 15; FOR 18: CD 16
        self.assertEqual(contas.com_cd("Destreza: {CD}, cone.", "constituicao"), "Destreza: CD 15, cone.")
        self.assertEqual(contas.com_cd("Destreza: CD {CD}, cone.", "constituicao"), "Destreza: CD 15, cone.")
        self.assertEqual(contas.com_cd("Destreza: CD 19, cone.", "constituicao"), "Destreza: CD 15, cone.")
        self.assertEqual(contas.com_cd("Destreza: {CD}.", None), "Destreza: CD 16.")
        self.assertEqual(contas.com_cd("CD 12 para escapar, CD 19 para resistir.", "constituicao"),
                         "CD 12 para escapar, CD 19 para resistir.")             # duas CDs: não dá para saber qual é qual
        usar_idioma("en_us")
        self.assertEqual(contas.com_cd("Dexterity: {DC}.", "constituicao"), "Dexterity: DC 15.")

    def test_markdown_no_formato_de_2024(self):
        extra = dict(ataque_multiplo="Faz dois ataques de Toque.", sentidos="visão no escuro 18 m, Percepção passiva 19",
                     acoes_bonus=[{"nome": "Salto", "descricao": "Move-se."}],
                     reacoes=[{"nome": "Faísca", "descricao": "Destreza: {CD}.", "atributo_cd": "constituicao",
                               "fonte": "Livro — Autora"}],
                     patamar="lendario", tracos=[{"nome": "Resistência Lendária (3/Dia)", "descricao": "Da IA."}])
        texto = fichas.ficha_5e_para_markdown(montar(**extra))
        for trecho in ("SRD 5.2", "**Iniciativa:** +2 (12)", "| **Resistência** | +4 | +2 | +3 | -2 | +0 | -2 |",
                       "visão no escuro 18 m, Percepção passiva 10\n", "- **Ataque Múltiplo.** Faz dois ataques",
                       "- **Toque.** *Jogada de Ataque Corpo a Corpo:* +8, alcance 1,5 m. *Acerto:* 11 (2d6 + 4) de dano de fogo.",
                       "### Ações Bônus", "Destreza: CD 15. *(Fonte: Livro — Autora)*", "**Classe de Armadura:** 18", "**Pontos de Vida:** 192 (12d10 + 126)",
                       "Ações lendárias por rodada: 3.", "**Resistência Lendária (3/Dia).** Se falhar", "até 2 reações por rodada"):
            self.assertIn(trecho, texto)
        self.assertNotIn("passiva 19", texto)
        self.assertNotIn("Da IA.", texto)                                        # a Resistência Lendária é do patamar
        self.assertNotIn("ficha.", texto)                                        # nenhuma chave sem tradução
        usar_idioma("en_us")
        ingles = fichas.ficha_5e_para_markdown(montar(**extra))
        self.assertIn("*Melee Attack Roll:* +8", ingles)
        self.assertNotIn("ficha.", ingles)


class TestePoder(unittest.TestCase):
    """A tabela de poder por ND e os patamares do Mestre."""
    def setUp(self):
        usar_idioma("pt_br")

    def test_tabela_completa_e_possivel(self):
        self.assertEqual(list(poder.TABELA), list(fichas.NIVEIS_DE_DESAFIO))
        self.assertEqual(poder.TABELA["5"], (4, 15, (140, 140), 9, (50, 50), 15))
        self.assertEqual(poder.TABELA["30"], (12, 28, (1200, 1200), 22, (350, 350), 30))
        self.assertIs(poder.TABELA["1/2"], poder.TABELA["0"])
        for nd, linha in poder.TABELA.items():                                   # o bônus de ataque cabe em um atributo de até 30
            self.assertTrue(10 <= 10 + 2 * (linha.ataque - linha.proficiencia) <= 30, nd)
        pedido = poder.bloco_para_prompt()
        self.assertIn("0-1/2: 13 | 1-50 | 14 | 1-8\n", pedido)
        self.assertIn("5: 15 | 140 | 20 | 50\n", pedido)

    def test_qualquer_ficha_chega_na_linha_do_nd(self):
        arma = dict(nome="Garra", tipo="corpo_a_corpo", atributo="forca", alcance="1,5 m", tipo_dano="cortante")
        for nd in range(1, 31):
            linha = poder.TABELA[str(nd)]
            for dados, atributo, vezes, extra in ((1, 8, 2, ""), (40, 30, 3, "9d6")):    # fraca demais e forte demais
                ficha = montar(nivel_de_desafio=str(nd), quantidade_dados_vida=dados, tamanho="medio", forca=atributo, classe_armadura=dados,
                               ataque_multiplo="Ataca.", ataques=[dict(arma, dados_dano="1d6", dados_extra=extra, vezes=vezes)])
                calibrar.ajustar(ficha)
                contas, caso = fichas.Contas(ficha), (nd, dados)
                self.assertLessEqual(abs(contas.ataque(ficha.ataques[0]) - linha.ataque), 1, caso)
                self.assertLessEqual(abs(contas.classe_armadura() - linha.ca), 2, caso)
                self.assertLessEqual(abs(contas.cd("carisma") - linha.cd), 1, caso)
                self.assertLessEqual(abs(calibrar._pv(ficha) - linha.pv[0]), linha.pv[0] * 0.16, caso)
                if nd > 2:                       # com 2 ou 3 ataques, o ND 1 e o 2 não conseguem descer: um dado mais o atributo já passa
                    self.assertLessEqual(abs(calibrar.dano_por_rodada(ficha) - linha.dano[0]), linha.dano[0] * 0.16, caso)

    def test_nao_mexe_no_que_ja_combina(self):
        ficha = montar(forca=20, quantidade_dados_vida=16, ataque_multiplo="Dois Toques.",
                       ataques=[dict(nome="Toque", tipo="corpo_a_corpo", atributo="forca", alcance="1,5 m", dados_dano="5d6",
                                     tipo_dano="de fogo", vezes=2)])
        self.assertEqual(calibrar.ajustar(ficha), [])
        campones = montar(nivel_de_desafio="0", quantidade_dados_vida=1, forca=10, classe_armadura=10,
                          ataques=[dict(nome="Porrete", tipo="corpo_a_corpo", atributo="forca", alcance="1,5 m", dados_dano="1d4", tipo_dano="de concussão")])
        self.assertEqual(calibrar.ajustar(campones), [])

    def test_goblin_epico_de_nd_baixo(self):
        base = dict(nome="Goblin", nivel_de_desafio="1", tamanho="pequeno", quantidade_dados_vida=6, constituicao=14, classe_armadura=14,
                    ataque_multiplo="Dois ataques.", acoes=[{"nome": "Bomba", "descricao": "Explode."}],
                    reacoes=[{"nome": "Esquiva", "descricao": "Esquiva."}], conjuracao="magias")
        opcoes = {}
        for patamar, (usos, pv, ca, reacoes) in poder.PATAMARES.items():
            ficha = montar(patamar=patamar, **base)
            contas, texto = fichas.Contas(ficha), fichas.ficha_5e_para_markdown(ficha)
            self.assertEqual((contas.pontos_de_vida().split()[0], contas.classe_armadura()), (str(33 + pv), 14 + ca))
            self.assertEqual((f"Resistência Lendária ({usos}/Dia)" in texto, "### Ações Lendárias" in texto, "**Patamar:**" in texto), (usos > 0,) * 3)
            self.assertEqual(f"até {reacoes} reações" in texto, reacoes > 1)
            opcoes[patamar] = texto.partition("### Ações Lendárias")[2].count("\n- **")
        self.assertEqual(opcoes, {"comum": 0, "elite": 4, "chefe": 7, "lendario": 8, "epico": 9})
        simples = fichas.ficha_5e_para_markdown(montar(patamar="epico", nivel_de_desafio="1"))      # só o que ela consegue fazer
        for fora in ("Conjurar", "**Reação", "Habilidade Especial", "Com Tudo"):
            self.assertNotIn(fora, simples)
        self.assertIn("**Turno Completo (custa 4 ações).**", simples)


class TesteSRD(unittest.TestCase):
    def test_lista_e_busca(self):
        self.assertEqual(len(srd.criaturas()), 331)
        self.assertTrue(set(srd.criaturas().values()) <= set(fichas.NIVEIS_DE_DESAFIO))
        self.assertTrue(set(srd._NOMES_ANTIGOS.values()) <= set(srd.criaturas()))
        for nome, esperado in (("Wight", ("Wight", "3")), ("wolves", ("Wolf", "1/4")), ("Thug", ("Tough", "1/2")),
                               ("Giant Bat", ("Giant Bat", "1/4")), ("Zombie (SRD 5.2)", ("Zombie", "1/4")), ("Mineiro", None), ("", None)):
            self.assertEqual(srd.buscar(nome), esperado, nome)


class TesteEncontros(unittest.TestCase):
    """Os graus vêm da calculadora do Mestre (kastark.co.uk); os resultados abaixo foram lidos nela."""
    def test_mesmos_graus_da_calculadora(self):
        for jogadores, nivel, criaturas, grau in (
                (4, 5, [("7", 1)], "medio"), (4, 5, [("7", 2)], "letal"), (4, 5, [("5", 1), ("1/4", 4)], "dificil"),
                (4, 3, [("3", 1), ("1/4", 4)], "letal"), (6, 5, [("7", 1)], "trivial"), (2, 5, [("3", 1)], "medio")):
            self.assertEqual(encontros.dificuldade(criaturas, nivel, jogadores), grau, (jogadores, nivel, criaturas))

    def test_impossivel_e_acima_do_triplo_de_letal(self):
        self.assertEqual(encontros.dificuldade([("ND 7", 5)], 5, 4), "impossivel")
        self.assertEqual(encontros.dificuldade([("7", 2)], 5, 4), "letal")
        self.assertEqual(encontros.dificuldade([], 5, 4), "trivial")

    def test_tabelas_do_prompt_batem_com_o_calculo(self):
        self.assertEqual([len(encontros.PESO_POR_ND), len(encontros.LIMITES_POR_NIVEL)], [34, 20])
        nds, graus = fichas.NIVEIS_DE_DESAFIO, encontros.GRAUS
        for nivel in (1, 5, 11, 20):
            for quantidade in (1, 4, 8):
                nd = encontros.nd_inicial("letal", quantidade, nivel, 4)
                self.assertGreaterEqual(graus.index(encontros.dificuldade([(nd, quantidade)], nivel, 4)), 4)
                if nd != "0":
                    anterior = nds[nds.index(nd) - 1]
                    self.assertLess(graus.index(encontros.dificuldade([(anterior, quantidade)], nivel, 4)), 4)
            capanga = encontros.nd_dos_capangas(str(nivel), 4, nivel, 4)
            if capanga:
                self.assertLessEqual(graus.index(encontros.dificuldade([(str(nivel), 1), (capanga, 4)], nivel, 4)), 3)

    def test_frase(self):
        usar_idioma("pt_br")
        self.assertEqual(encontros.frase([("7", 3), ("ND 7", 2)], 5, 4),
                         "5 monstros de ND 7: encontro **⚠️ Impossível** para 4 aventureiros de nível 5")


class TesteGeracao(unittest.TestCase):
    def setUp(self):
        usar_idioma("pt_br")
        self.raiz = novo_projeto({"Mina.md": "# Mina\nO fantasma de um anão mineiro."})
        self.alvo = self.raiz / "Mina.md"
        mock.patch.object(geradores.aimg, "gerar_battlemap_boss", return_value=None).start()

    def tearDown(self):
        mock.patch.stopall()
        apagar(self.raiz)

    def _aventura(self, nd_ia="1/4", quantidade=1, base="Skeleton", nd_chefe=None, dados=None, objetivo="x", **campos):
        modulo = aventura()
        modulo.sala4.mapa_imagem = "inventado_pela_ia.png"
        modulo.sala4.capangas = [dnd.GrupoInimigos(nome="Mineiro Morto", quantidade=quantidade, nivel_de_desafio=nd_ia,
                                                   base_srd=base, papel="Cercam quem está na frente.")]
        if nd_chefe:
            modulo.oponente_principal.nivel_de_desafio = nd_chefe
        if dados:
            modulo.oponente_principal.quantidade_dados_vida = dados
        with ia_falsa(modulo.model_dump_json()) as ia, mock.patch.object(geradores.ev, "log") as log:
            self.assertTrue(geradores.gerar_aventura_completa(
                self.alvo, objetivo, requisicao=requisicao.nova("aventura", self.alvo, objetivo, **campos)))
        self.log = "\n".join(str(chamada.args[0]) for chamada in log.call_args_list)
        self.assertNotIn("encontro.log", self.log)
        return self.alvo.read_text(encoding="utf-8"), ia.ultima["contents"]

    def test_aventura_usa_o_grupo_do_mestre_e_mostra_a_dificuldade(self):
        texto, pedido = self._aventura(nivel_grupo=3, jogadores=3)
        self.assertIn("3 aventureiros de nível 3", pedido)
        self.assertIn("- 1 monstro(s) de mesmo ND: Médio a partir do ND", pedido)
        self.assertIn("1 monstro de ND 3 + 1 monstro de ND 1/4: encontro **Difícil** para 3 aventureiros de nível 3", texto)
        self.assertNotIn("XP", pedido + texto)
        self.assertIn("**1× Mineiro Morto** (ND 1/4; ficha: Skeleton, SRD 5.2): Cercam", texto)
        self.assertIn("> | **Resistência** |", texto)                            # a ficha completa, dentro do quadro
        self.assertIn("> - **Toque.** *Jogada de Ataque Corpo a Corpo:*", texto)
        self.assertNotIn("encontro.", texto)
        self.assertNotIn("inventado_pela_ia", texto)                             # sem imagem gerada, sem link quebrado

    def test_nd_do_capanga_vem_do_srd(self):
        texto, _ = self._aventura(nd_ia="1/2", base="Skeletons", nivel_grupo=3, jogadores=3)
        self.assertIn("(ND 1/4; ficha: Skeleton, SRD 5.2)", texto)
        self.assertIn("tem ND 1/4 no SRD 5.2, e não 1/2", self.log)
        texto, _ = self._aventura(nd_ia="1/2", base="Orc", nivel_grupo=3, jogadores=3)
        self.assertIn("(ND 1/2; ficha: Orc, fora do SRD 5.2: confira o ND)", texto)
        self.assertIn('não achei a criatura "Orc"', self.log)

    def test_quantidade_de_capangas_acerta_a_dificuldade(self):
        texto, _ = self._aventura(nd_chefe="4", quantidade=2, nivel_grupo=5, jogadores=4)      # Médio: faltam capangas
        self.assertIn("encontro **Difícil** para 4 aventureiros de nível 5", texto)
        self.assertRegex(self.log, r"Mineiro Morto passou de 2 para [3-7],")
        texto, _ = self._aventura(quantidade=6, nivel_grupo=3, jogadores=3)                   # Letal: sobram
        self.assertIn("**1× Mineiro Morto**", texto)
        for objetivo, grau in (("Quero uma luta final letal.", "Letal"), ("Há uma armadilha letal na sala 2.", "Difícil")):
            texto, _ = self._aventura(quantidade=6, objetivo=objetivo, nivel_grupo=3, jogadores=3)
            self.assertIn(f"encontro **{grau}** para", texto)

    def test_aventura_impossivel_avisa(self):
        texto, _ = self._aventura(nd_chefe="8", nivel_grupo=1, jogadores=4)
        self.assertIn("Sala 4: encontro Impossível", self.log)
        self.assertIn("**⚠️ Impossível** para 4 aventureiros de nível 1", texto)

    def test_pv_do_chefe_combinam_com_o_nd(self):
        texto, _ = self._aventura(nd_chefe="4", dados=5, nivel_grupo=5, jogadores=4)
        pv = int(texto.split("**Pontos de Vida:** ")[1].split()[0])
        self.assertTrue(85 <= pv <= 115, pv)
        self.assertIn(f"ajuste à tabela de poder do ND 4: PV 42 → {pv}; dano por rodada 11 → ", self.log)
        self.assertNotIn("ficha.", self.log)

    def test_sem_nivel_a_ia_recebe_a_tabela(self):
        texto, pedido = self._aventura()
        self.assertIn("\n20: ", pedido)
        self.assertNotIn("XP", pedido)
        self.assertIn("para 4 aventureiros de nível 3", texto)                    # o grupo que a IA escolheu

    def test_nd_pedido_pelo_mestre_vale(self):
        for foco, nd in (("Goblin épico de ND 1.", "1"), ("CR 1/4 minion", "1/4"), ("Entre ND 2 e ND 4", "5"), ("Um goblin", "5")):
            with ia_falsa(ficha_5e()):
                self.assertTrue(geradores.gerar_ficha(self.alvo, foco=foco))
            self.assertIn(f"**Nível de Desafio (ND):** {nd} — ", self.alvo.read_text(encoding="utf-8"), foco)
        texto, _ = self._aventura(objetivo="O chefe é um troll de ND 5, com esqueletos de ND 1/4.", nivel_grupo=5, jogadores=4)
        self.assertIn("1 monstro de ND 5 + ", texto)
        self.assertIn("você pediu ND 5, e a IA usou 3", self.log)

    def test_patamar_pedido_pelo_mestre_vale(self):
        for pedido, patamar in (("Goblin épico de ND 1, chefe final de uma aventura", "epico"), ("An epic goblin", "epico"),
                                ("Guarda de elite", "elite"), ("patamar: chefe", "chefe"), ("Dragão lendário", "lendario"),
                                ("Chefe de uma aventura épica", "comum"), ("Guarda a espada lendária", "comum"), ("", "comum")):
            ficha = montar()
            geradores._respeitar_patamar(ficha, pedido)
            self.assertEqual(ficha.patamar, patamar, pedido)
        for pedido, patamar in (("O chefe é um goblin épico.", "epico"), ("An epic boss waits.", "epico"),
                                ("Um dragão lendário dorme longe dali. O chefe é um goblin.", "comum")):
            ficha = montar()
            geradores._respeitar_patamar(ficha, pedido, so_do_chefe=True)
            self.assertEqual(ficha.patamar, patamar, pedido)

    def test_ficha_em_markdown_recebe_homebrew_e_dificuldade(self):
        opcao = {"nome": "Stonecunning Dead", "texto": "Knows every tunnel.", "tipo": "monster", "criatura": "Ghost",
                 "nd": "3", "ativacao": "passive", "credito": "Livro — Autora"}
        with mock.patch.object(homebrew, "candidatos", return_value=[opcao]), ia_falsa(ficha_5e()) as ia:
            self.assertTrue(geradores.gerar_ficha(self.alvo, requisicao=requisicao.nova("ficha", self.alvo, nivel_grupo=5)))
        self.assertIn("[fonte: Livro — Autora]", ia.ultima["contents"])
        self.assertIn("4 aventureiros de nível 5", ia.ultima["contents"])
        with ia_falsa(ficha_5e()) as ia:
            geradores.gerar_ficha(self.alvo)
        self.assertNotIn("aventureiros de nível", ia.ultima["contents"])
        self.assertNotIn("HOMEBREW", ia.ultima["contents"])


if __name__ == "__main__":
    unittest.main()
