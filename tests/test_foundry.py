"""
Foundry VTT: listagem do projeto, geração (com cache), a ponte local (token, origem, rotas)
e a detecção do Silent Module na pasta de dados do Foundry.
IA falsa, sem rede: a ponte é testada em 127.0.0.1 numa porta livre.
"""
import http.client
import json
import tempfile
import unittest
from pathlib import Path

from tests import PASTA_TEMP
from tests.util import novo_projeto, apagar, usar_idioma, ia_falsa

import core.config as cfg
import engine.foundry as fvtt
import engine.ponte_foundry as ponte

FICHA = {
    "nome": "Borin", "tamanho": "med", "tipo_criatura": "humanoid", "subtipo": "anão", "alinhamento": "Neutro",
    "classe_armadura": 13, "pontos_de_vida": 22, "formula_pv": "4d8 + 4", "deslocamento_pes": 25, "voo_pes": 0,
    "natacao_pes": 0, "escalada_pes": 0, "forca": 14, "destreza": 10, "constituicao": 13, "inteligencia": 10,
    "sabedoria": 12, "carisma": 15, "testes_resistencia": ["con"], "pericias": ["prc"], "nivel_desafio": 0.5,
    "visao_escuro_pes": 60, "idiomas": ["Comum"], "resistencias": [], "imunidades": [], "imunidades_condicao": [],
    "ataques": [{"nome": "Martelo", "alcance": "melee", "classificacao": "weapon", "alcance_pes": 5,
                 "alcance_longo_pes": 0, "dados_quantidade": 1, "dados_faces": 8, "tipo_dano": "bludgeoning",
                 "descricao": "", "fonte": ""}],
    "habilidades": [], "biografia_publica": "Taverneiro caolho.", "biografia_mestre": "Deve um favor.\n\nMente sobre o olho.",
}
LOJA = {"nome": "Forja de Brasa", "dono": "Borin", "descricao": "Cheira a carvão.",
        "itens": [{"nome": "Espada Longa", "nome_srd": "Longsword", "tipo": "weapon", "preco_po": 18, "quantidade": 2,
                   "descricao": "Forjada aqui."}]}


def resposta_ia(chamada):
    nome = getattr(chamada.get("response_schema"), "__name__", "")
    return json.dumps(FICHA if nome == "FichaFoundry" else LOJA)


class TesteConteudo(unittest.TestCase):
    def setUp(self):
        usar_idioma("pt_br")
        self.raiz = novo_projeto({
            "NPCs/Borin.md": "# Borin\nTaverneiro.",
            "Lojas/Forja de Brasa.md": "---\ntype: loja\n---\n# Forja\n![[fachada.webp]]",
            "Segredos/Lich.md": "---\nstatus: segredo\ntype: npc\n---\n# Lich",
            "Reino.md": "# Reino",
        })
        (self.raiz / "NPCs" / "Borin.png").write_bytes(b"\x89PNG imagem")
        (self.raiz / "Imagens").mkdir()
        (self.raiz / "Imagens" / "fachada.webp").write_bytes(b"RIFF webp")

    def tearDown(self):
        apagar(self.raiz)

    def test_listagem_marca_npcs_lojas_e_imagens(self):
        itens = {i["arquivo"]: i for i in fvtt.listar_arquivos()}
        self.assertTrue(itens["NPCs/Borin.md"]["npc"])                       # pela pasta
        self.assertEqual(itens["NPCs/Borin.md"]["imagem"], "NPCs/Borin.png")   # mesmo nome
        self.assertTrue(itens["Lojas/Forja de Brasa.md"]["loja"])            # pela propriedade type
        self.assertEqual(itens["Lojas/Forja de Brasa.md"]["imagem"], "Imagens/fachada.webp")   # ![[...]] do texto
        self.assertTrue(itens["Segredos/Lich.md"]["npc"] and itens["Segredos/Lich.md"]["segredo"])
        self.assertFalse(itens["Reino.md"]["npc"] or itens["Reino.md"]["loja"])

    def test_nao_sai_da_pasta_do_projeto(self):
        with self.assertRaises(fvtt.ErroFoundry):
            fvtt.caminho_do_arquivo("../fora.md")
        with self.assertRaises(fvtt.ErroFoundry):
            fvtt.caminho_do_arquivo("Nao Existe.md")

    def test_ficha_com_cache(self):
        with ia_falsa(resposta_ia) as ia:
            ficha = fvtt.gerar_ficha("NPCs/Borin.md")
            self.assertEqual(ficha["biografia_mestre_html"], "<p>Deve um favor.</p><p>Mente sobre o olho.</p>")
            self.assertEqual(ficha["fonte"], "NPCs/Borin.md")
            self.assertIn("Taverneiro.", ia.ultima["contents"])
            self.assertTrue(ia.ultima["use_world_context"])
            fvtt.gerar_ficha("NPCs/Borin.md")                                 # cache: a IA não é chamada de novo
            self.assertEqual(len(ia.chamadas), 1)
            fvtt.gerar_ficha("NPCs/Borin.md", forcar=True)
            self.assertEqual(len(ia.chamadas), 2)
            import os, time
            caminho = self.raiz / "NPCs" / "Borin.md"
            os.utime(caminho, (time.time() + 10, time.time() + 10))           # o arquivo mudou: gera de novo
            fvtt.gerar_ficha("NPCs/Borin.md")
            self.assertEqual(len(ia.chamadas), 3)

    def test_loja(self):
        with ia_falsa(resposta_ia):
            loja = fvtt.gerar_loja("Lojas/Forja de Brasa.md")
        self.assertEqual(loja["itens"][0]["nome_srd"], "Longsword")
        self.assertEqual(loja["descricao_html"], "<p>Cheira a carvão.</p>")


class TestePonte(unittest.TestCase):
    def setUp(self):
        usar_idioma("pt_br")
        self.raiz = novo_projeto({"NPCs/Borin.md": "# Borin\nTaverneiro."})
        (self.raiz / "NPCs" / "Borin.png").write_bytes(b"\x89PNG imagem")
        self.assertTrue(ponte.iniciar(porta_escolhida=0))                     # porta livre qualquer
        self.porta = ponte.porta_em_uso()
        self.token = ponte.token()

    def tearDown(self):
        ponte.parar()
        apagar(self.raiz)

    def _pedido(self, metodo, caminho, corpo=None, token=True, origem="http://localhost:30000"):
        conexao = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=10)
        cabecalhos = {"Origin": origem}
        if token:
            cabecalhos["X-Silent-Token"] = self.token if token is True else token
        if corpo is not None:
            cabecalhos["Content-Type"] = "application/json"
        conexao.request(metodo, caminho, body=json.dumps(corpo) if corpo is not None else None, headers=cabecalhos)
        resposta = conexao.getresponse()
        dados = resposta.read()
        conexao.close()
        return resposta, dados

    def test_sem_token_nao_entra(self):
        resposta, dados = self._pedido("GET", "/status", token=False)
        self.assertEqual(resposta.status, 401)
        resposta, _ = self._pedido("GET", "/arquivos", token="errado")
        self.assertEqual(resposta.status, 401)

    def test_rotas_com_token(self):
        resposta, dados = self._pedido("GET", "/status")
        self.assertEqual(resposta.status, 200)
        self.assertEqual(json.loads(dados)["projeto"], self.raiz.name)
        self.assertEqual(resposta.getheader("Access-Control-Allow-Origin"), "http://localhost:30000")
        resposta, dados = self._pedido("GET", "/arquivos")
        self.assertEqual(json.loads(dados)["arquivos"][0]["imagem"], "NPCs/Borin.png")
        resposta, dados = self._pedido("GET", "/imagem?arquivo=NPCs/Borin.png")
        self.assertEqual((resposta.status, dados), (200, b"\x89PNG imagem"))
        self.assertEqual(resposta.getheader("Content-Type"), "image/png")
        resposta, _ = self._pedido("GET", "/imagem?arquivo=NPCs/Borin.md")   # só imagens
        self.assertEqual(resposta.status, 404)
        resposta, _ = self._pedido("GET", "/imagem?arquivo=../../x.png")
        self.assertEqual(resposta.status, 404)
        with ia_falsa(resposta_ia):
            resposta, dados = self._pedido("POST", "/ficha", {"arquivo": "NPCs/Borin.md"})
        self.assertEqual(resposta.status, 200)
        self.assertEqual(json.loads(dados)["nome"], "Borin")

    def test_porta_ocupada_por_outro_programa_avisa(self):
        self.assertNotEqual(self.porta, ponte.PORTA_PADRAO)                  # 0 = qualquer porta livre, não a padrão
        import socket
        outro = socket.socket()
        outro.bind(("127.0.0.1", 0))
        outro.listen(1)
        try:
            ponte.parar()
            self.assertFalse(ponte.iniciar(porta_escolhida=outro.getsockname()[1]))   # antes: "ligava" sem erro
            self.assertFalse(ponte.ativa())
        finally:
            outro.close()
            ponte.iniciar(porta_escolhida=0)

    def test_origem_de_fora_nao_recebe_cors(self):
        resposta, _ = self._pedido("GET", "/status", origem="https://site-qualquer.com")
        self.assertIsNone(resposta.getheader("Access-Control-Allow-Origin"))
        resposta, _ = self._pedido("OPTIONS", "/ficha", token=False)
        self.assertEqual(resposta.status, 204)
        self.assertEqual(resposta.getheader("Access-Control-Allow-Private-Network"), "true")
        self.assertIn("X-Silent-Token", resposta.getheader("Access-Control-Allow-Headers"))


LOJA_COM_EQUIPE = """---
tipo: loja
---
# Forja de Brasa

## 👤 O Dono
* **Nome e Raça/Gênero:** [[Borin]], Anão, Masculino.
* **Aparência:** Caolho.

## 👥 Ajudantes / Equipe
### [[Tessa Brasa]]
* **Função:** Aprendiz.
### Kael – O Mudo *(espião)*
* **Função:** Carregador. 🤫 Rouba carvão.

## 🪙 Produtos & Preços
| Item | Preço |
"""


class TesteVendedores(unittest.TestCase):
    def setUp(self):
        usar_idioma("pt_br")
        self.raiz = novo_projeto({
            "Lojas/Forja de Brasa.md": LOJA_COM_EQUIPE,
            "NPCs_Tavernas/Borin.md": "# Borin\nTaverneiro.",
            "Reino.md": "# Reino",
        })
        (self.raiz / "Lojas" / "Tessa Brasa.webp").write_bytes(b"RIFF webp")

    def tearDown(self):
        apagar(self.raiz)

    def test_pessoas_da_loja(self):
        import engine.vendedores as vendedores
        nomes = [p["nome"] for p in vendedores.pessoas(LOJA_COM_EQUIPE)]
        self.assertEqual(nomes, ["Borin", "Tessa Brasa", "Kael"])
        self.assertIn("Rouba carvão", vendedores.texto_da_pessoa(LOJA_COM_EQUIPE, "kael"))
        self.assertIsNone(vendedores.texto_da_pessoa(LOJA_COM_EQUIPE, "Ninguém"))
        self.assertEqual(vendedores.separar("Lojas/Forja de Brasa.md#Kael"), ("Lojas/Forja de Brasa.md", "Kael"))
        self.assertEqual(vendedores.separar("NPCs/Borin.md"), ("NPCs/Borin.md", None))

    def test_listagem_inclui_os_vendedores(self):
        itens = {i["arquivo"]: i for i in fvtt.listar_arquivos()}
        self.assertTrue(itens["NPCs_Tavernas/Borin.md"]["npc"])                       # pasta com complemento
        self.assertEqual(itens["NPCs_Tavernas/Borin.md"]["loja_origem"], "Lojas/Forja de Brasa.md")
        self.assertNotIn("Lojas/Forja de Brasa.md#Borin", itens)                       # já tem arquivo próprio
        tessa = itens["Lojas/Forja de Brasa.md#Tessa Brasa"]
        self.assertTrue(tessa["npc"] and not tessa["loja"])
        self.assertEqual(tessa["pasta"], "Lojas/Forja de Brasa")
        self.assertEqual(tessa["imagem"], "Lojas/Tessa Brasa.webp")
        self.assertIn("Lojas/Forja de Brasa.md#Kael", itens)
        self.assertTrue(itens["Lojas/Forja de Brasa.md"]["loja"])

    def test_ficha_do_vendedor(self):
        with ia_falsa(resposta_ia) as ia:
            ficha = fvtt.gerar_ficha("Lojas/Forja de Brasa.md#Kael")
            self.assertEqual(ficha["fonte"], "Lojas/Forja de Brasa.md#Kael")
            self.assertIn("Kael", ia.ultima["contents"])
            self.assertIn("Forja de Brasa", ia.ultima["contents"])
            fvtt.gerar_ficha("Lojas/Forja de Brasa.md#Tessa Brasa")                  # cache separado por pessoa
            self.assertEqual(len(ia.chamadas), 2)
            fvtt.gerar_ficha("Lojas/Forja de Brasa.md#Kael")
            self.assertEqual(len(ia.chamadas), 2)
        with self.assertRaises(fvtt.ErroFoundry):
            fvtt.gerar_ficha("Lojas/Forja de Brasa.md#Ninguém")
        with self.assertRaises(fvtt.ErroFoundry):
            fvtt.gerar_ficha("../fora.md#Kael")


class TesteModulo(unittest.TestCase):
    def test_versao_do_silentmodule_instalado(self):
        dados = Path(tempfile.mkdtemp(prefix="foundry_", dir=PASTA_TEMP))
        try:
            pasta = dados / "modules" / fvtt.ID_MODULO
            self.assertIsNone(fvtt.versao_modulo(pasta))                       # ainda não instalado
            pasta.mkdir(parents=True)
            (pasta / "module.json").write_text(json.dumps({"id": "silent-module", "version": "0.1.0"}), encoding="utf-8")
            self.assertEqual(fvtt.versao_modulo(pasta), "0.1.0")
        finally:
            apagar(dados)


if __name__ == "__main__":
    unittest.main()
