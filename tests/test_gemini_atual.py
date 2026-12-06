"""
O catálogo atual do Gemini (dezembro de 2026): só modelos de texto entram na lista, os mais novos ficam na frente,
a temperatura só vai para quem aceita, sobrecarga (503) e resposta vazia não travam o pedido, e o cache explícito
só é tentado em quem tem. Sem rede.
"""
import os
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import tests  # noqa: F401  (isola a pasta de dados)

import core.ai_gemini as ag
import core.cache_gemini as cg
import core.modelos_gemini as modelos
import engine.project_utils as pu

TEXTO = ["generateContent", "countTokens", "createCachedContent", "batchGenerateContent"]
SEM_CACHE = ["generateContent", "countTokens", "batchGenerateContent"]


def modelo_api(nome, entrada=1_048_576, saida=65_536, acoes=TEXTO):
    return SimpleNamespace(name=f"models/{nome}", display_name=nome, input_token_limit=entrada,
                           output_token_limit=saida, supported_actions=acoes)


# Recorte do que a API listou em 03/12/2026
CATALOGO = [
    modelo_api("gemini-2.5-flash"), modelo_api("gemini-2.5-flash-lite"), modelo_api("gemini-3.8-flash"),
    modelo_api("gemini-3.6-flash"), modelo_api("gemini-3.5-flash-lite"), modelo_api("gemini-flash-latest"),
    modelo_api("gemini-4-hydrogen", acoes=SEM_CACHE), modelo_api("gemma-4-31b-it", 262_144, 32_768, SEM_CACHE),
    # Nada disto escreve lore:
    modelo_api("gemini-3-pro-image", 131_072, 32_768, SEM_CACHE), modelo_api("gemini-3.1-flash-image", 65_536),
    modelo_api("gemini-omni-1.2-flash", 131_072), modelo_api("lyria-3-pro-preview"),
    modelo_api("gemini-2.5-computer-use-preview-10-2025", 131_072), modelo_api("gemini-3.1-pro-preview-customtools"),
    modelo_api("deep-research-preview-04-2026"), modelo_api("antigravity-preview-latest"),
    modelo_api("genie-4", acoes=[]), modelo_api("gemini-4-live", 131_072, acoes=["bidiGenerateContent"]),
    modelo_api("gemini-3.8-flash-tts", 8_192), modelo_api("nano-banana-pro-preview", 131_072),
    modelo_api("gemini-embedding-2", 8_192, 1, ["embedContent"]),
]
TEXTO_OK = {"models/gemini-2.5-flash", "models/gemini-2.5-flash-lite", "models/gemini-3.8-flash",
            "models/gemini-3.6-flash", "models/gemini-3.5-flash-lite", "models/gemini-flash-latest",
            "models/gemini-4-hydrogen", "models/gemma-4-31b-it"}

SOBRECARGA = Exception("503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing "
                       "high demand. Spikes in demand are usually temporary. Please try again later.'}}")


class ClienteFalso:
    def __init__(self, respostas=None, catalogo=CATALOGO):
        self.pedidos, self.configs = [], []
        self.respostas = respostas or {}
        self.models = SimpleNamespace(list=lambda: list(catalogo), generate_content=self._gerar)

    def _gerar(self, model, contents, config=None):
        self.pedidos.append(model)
        self.configs.append(config)
        resposta = self.respostas.get(model, "Uma frase sombria.")
        if isinstance(resposta, Exception):
            raise resposta
        if resposta is None:      # sem texto: bloqueio ou tokens esgotados
            return SimpleNamespace(text=None, prompt_feedback=None,
                                   candidates=[SimpleNamespace(finish_reason="MAX_TOKENS")])
        return SimpleNamespace(text=resposta)


class TesteCatalogoAtual(unittest.TestCase):
    def setUp(self):
        self.chave = os.environ.get("GOOGLE_API_KEY")
        os.environ["GOOGLE_API_KEY"] = "chave-teste"
        if pu.log_path("models.json").exists():
            pu.log_path("models.json").unlink()

    def tearDown(self):
        mock.patch.stopall()
        if self.chave is None:
            os.environ.pop("GOOGLE_API_KEY", None)
        else:
            os.environ["GOOGLE_API_KEY"] = self.chave

    def _cliente(self, cliente):
        mock.patch.object(ag, "get_gemini_client", return_value=cliente).start()
        return cliente

    def _nomes(self):
        return [m["name"] for m in modelos.listar()]

    def test_so_modelos_de_texto_e_os_mais_novos_na_frente(self):
        self._cliente(ClienteFalso())
        modelos.atualizar_lista()
        nomes = self._nomes()
        self.assertEqual(set(nomes), TEXTO_OK)
        posicao = {nome: i for i, nome in enumerate(nomes)}
        self.assertEqual(nomes[0], "models/gemini-4-hydrogen")
        self.assertLess(posicao["models/gemini-3.8-flash"], posicao["models/gemini-3.6-flash"])
        self.assertLess(posicao["models/gemini-3.6-flash"], posicao["models/gemini-2.5-flash"])
        self.assertLess(posicao["models/gemini-3.6-flash"], posicao["models/gemini-3.5-flash-lite"])   # lite depois
        self.assertEqual(nomes[-1], "models/gemma-4-31b-it")
        cache = {m["name"]: m["suporta_cache"] for m in modelos.listar()}
        self.assertTrue(cache["models/gemini-3.8-flash"])
        self.assertFalse(cache["models/gemini-4-hydrogen"])      # Gemini 4: só cache implícito

    def test_lista_de_versao_antiga_e_refeita_e_ignorada_no_pedido(self):
        antiga = [{"name": "models/lyria-3-pro-preview", "maxinputtokens": 1_048_576},
                  {"name": "models/gemini-3-pro-image", "maxinputtokens": 131_072},
                  {"name": "models/gemini-2.5-flash", "maxinputtokens": 1_048_576}]
        pu.salvar_json_seguro(pu.log_path("models.json"), antiga, pu.LOCK_MODELS)
        cliente = self._cliente(ClienteFalso())
        ag.generate_content_with_fallback("oi", ag.types.GenerateContentConfig())
        self.assertEqual(cliente.pedidos, ["models/gemini-2.5-flash"])     # a música e a imagem nem foram tentadas
        modelos.atualizar_se_necessario()                                   # lista recente, mas de versão antiga
        self.assertEqual(set(self._nomes()), TEXTO_OK)

    def test_temperatura_so_para_quem_aceita_e_saida_no_limite_do_modelo(self):
        cliente = self._cliente(ClienteFalso())
        modelos.atualizar_lista()
        config = ag.types.GenerateContentConfig(temperature=0.6, max_output_tokens=ag.MAX_TOKENS)
        for nome, aceita in (("models/gemini-3.8-flash", False), ("models/gemini-flash-latest", False),
                             ("models/gemini-4-hydrogen", False), ("models/gemini-2.5-flash", True),
                             ("models/gemma-4-31b-it", True)):
            modelo = next(m for m in modelos.listar() if m["name"] == nome)
            ajustada = ag._ajustar_config_ao_modelo(config, modelo)
            self.assertEqual(ajustada.temperature, 0.6 if aceita else None, nome)
            self.assertTrue(ajustada.automatic_function_calling.disable)
        gemma = next(m for m in modelos.listar() if m["name"] == "models/gemma-4-31b-it")
        gemma["maxoutputtokens"] = 8_192
        self.assertEqual(ag._ajustar_config_ao_modelo(config, gemma).max_output_tokens, 8_192)
        self.assertEqual(config.temperature, 0.6)                           # a original não muda
        ag.generate_content_with_fallback("oi", config)
        self.assertIsNone(cliente.configs[-1].temperature)                  # o primeiro (Gemini 4) não recebeu

    def test_sobrecarga_deixa_de_lado_por_pouco_tempo_sem_contar_falha(self):
        self._cliente(ClienteFalso())
        modelos.atualizar_lista()
        primeiro, segundo = self._nomes()[:2]
        cliente = self._cliente(ClienteFalso(respostas={primeiro: SOBRECARGA}))
        antes = time.time()
        resposta = ag.generate_content_with_fallback("oi", ag.types.GenerateContentConfig())
        self.assertEqual(resposta.text, "Uma frase sombria.")
        self.assertEqual(cliente.pedidos, [primeiro, segundo])
        dados = {m["name"]: m for m in modelos.listar()}[primeiro]
        self.assertEqual(dados["attempts"], 0)
        self.assertAlmostEqual(dados["resting_until"], antes + ag.DESCANSO_SOBRECARGA, delta=5)
        resultado = modelos.testar(primeiro)                                 # o botão Testar também
        self.assertFalse(resultado["ok"])
        self.assertIsNotNone(resultado["descanso_ate"])

    def test_modelo_aposentado_fica_de_lado_por_dias(self):
        self._cliente(ClienteFalso())
        modelos.atualizar_lista()
        primeiro, segundo = self._nomes()[:2]
        aposentado = Exception(f"404 NOT_FOUND. {{'error': {{'code': 404, 'message': 'This model {primeiro} is no "
                               "longer available to new users.', 'status': 'NOT_FOUND'}}")
        cliente = self._cliente(ClienteFalso(respostas={primeiro: aposentado}))
        antes = time.time()
        ag.generate_content_with_fallback("oi", ag.types.GenerateContentConfig())
        self.assertEqual(cliente.pedidos, [primeiro, segundo])
        dados = {m["name"]: m for m in modelos.listar()}[primeiro]
        self.assertEqual(dados["attempts"], 0)
        self.assertAlmostEqual(dados["resting_until"], antes + ag.DESCANSO_INDISPONIVEL, delta=5)
        modelos.atualizar_lista()                                            # a lista nova não o traz de volta antes
        self.assertTrue(ag.modelo_descansando({m["name"]: m for m in modelos.listar()}[primeiro]))

    def test_resposta_vazia_conta_como_falha_e_passa_ao_proximo(self):
        self._cliente(ClienteFalso())
        modelos.atualizar_lista()
        primeiro, segundo = self._nomes()[:2]
        cliente = self._cliente(ClienteFalso(respostas={primeiro: None}))
        with mock.patch("builtins.print") as impresso:
            resposta = ag.generate_content_with_fallback("oi", ag.types.GenerateContentConfig())
        self.assertEqual(resposta.text, "Uma frase sombria.")
        self.assertEqual(cliente.pedidos, [primeiro, segundo])
        dados = {m["name"]: m for m in modelos.listar()}[primeiro]
        self.assertEqual((dados["attempts"], dados["success"]), (1, 0))
        self.assertIn("MAX_TOKENS", " ".join(str(c) for c in impresso.call_args_list))

    def test_cliente_fixa_a_api_v1beta(self):
        with mock.patch.object(ag.genai, "Client") as cliente:
            ag.get_gemini_client(timeout_seconds=10)
            ag.get_gemini_client(timeout_seconds=None)
        for chamada in cliente.call_args_list:
            self.assertEqual(chamada.kwargs["http_options"].api_version, "v1beta")


class ArquivoFalso:
    def __init__(self, estados):
        self.estados = list(estados)
        self.name = "files/bundle"

    @property
    def state(self):
        return SimpleNamespace(name=self.estados[0])

    def avancar(self):
        if len(self.estados) > 1:
            self.estados.pop(0)
        return self


class TesteContextoDoMundo(unittest.TestCase):
    def setUp(self):
        self.chave = os.environ.get("GOOGLE_API_KEY")
        os.environ["GOOGLE_API_KEY"] = "chave-teste-contexto"
        cg.reativar_cache()
        mock.patch.object(pu, "montar_contexto_mundo", return_value="mundo").start()

    def tearDown(self):
        mock.patch.stopall()
        cg.reativar_cache()
        if pu.log_path("Gemini_cache_id.json").exists():
            pu.log_path("Gemini_cache_id.json").unlink()
        if self.chave is None:
            os.environ.pop("GOOGLE_API_KEY", None)
        else:
            os.environ["GOOGLE_API_KEY"] = self.chave

    def test_cache_explicito_so_em_quem_tem(self):
        pu.salvar_json_seguro(pu.log_path("models.json"), [
            {"name": "models/gemini-4-hydrogen", "suporta_cache": False},
            {"name": "models/gemini-3.6-flash", "suporta_cache": True, "resting_until": time.time() + 600},
            {"name": "models/gemini-3.8-flash", "suporta_cache": True}], pu.LOCK_MODELS)
        arquivo = ArquivoFalso(["ACTIVE"])
        cliente = mock.Mock()
        cliente.caches.create.side_effect = Exception("400 INVALID_ARGUMENT. Cached content is too small.")
        cliente.files.upload.return_value = arquivo
        with mock.patch.object(cg.ag, "get_gemini_client", return_value=cliente):
            registro = cg.force_rebuild_world_context()
        tentados = {c.kwargs["model"] for c in cliente.caches.create.call_args_list}
        self.assertEqual(tentados, {"models/gemini-3.8-flash"})       # sem o Gemini 4 e sem quem está sem cota
        self.assertEqual(registro["type"], "file")

    def test_contexto_salvo_vale_so_para_o_mesmo_caminho(self):
        pu.salvar_json_seguro(pu.log_path("Gemini_cache_id.json"), {
            "projeto_origem": pu.PASTA_PROJETO, "caminho_origem": os.path.join("outro_disco", pu.PASTA_PROJETO),
            "dm": {"type": "file", "id": "files/de-outro-projeto"}}, pu.LOCK_MODELS)
        cg.reativar_cache()
        pu.salvar_json_seguro(cg.pu.log_path(cg.ARQUIVO_STATUS_CACHE),
                              {"chave": cg._hash_chave(), "sem_suporte": True}, pu.LOCK_MODELS)
        cliente = mock.Mock()
        cliente.files.upload.return_value = ArquivoFalso(["ACTIVE"])
        with mock.patch.object(cg.ag, "get_gemini_client", return_value=cliente):
            registro = cg.prepare_world_context(is_dm=True)
            self.assertEqual(registro["id"], "files/bundle")             # mesmo nome de pasta, outro caminho
            self.assertEqual(cg.prepare_world_context(is_dm=True)["id"], "files/bundle")
        self.assertEqual(cliente.files.upload.call_count, 2)            # reaproveitado na segunda vez (DM + jogadores)

    def test_upload_travado_ou_com_erro_nao_espera_para_sempre(self):
        cliente = mock.Mock()
        travado = ArquivoFalso(["PROCESSING"])
        cliente.files.get.side_effect = lambda name: travado.avancar()
        with mock.patch.object(cg.time, "sleep"):
            with self.assertRaises(TimeoutError):
                cg._esperar_arquivo(cliente, travado, espera_maxima=0.05)
            falhou = ArquivoFalso(["PROCESSING", "FAILED"])
            cliente.files.get.side_effect = lambda name: falhou.avancar()
            with self.assertRaises(RuntimeError):
                cg._esperar_arquivo(cliente, falhou)
            pronto = ArquivoFalso(["PROCESSING", "PROCESSING", "ACTIVE"])
            cliente.files.get.side_effect = lambda name: pronto.avancar()
            self.assertEqual(cg._esperar_arquivo(cliente, pronto).state.name, "ACTIVE")


if __name__ == "__main__":
    unittest.main()
