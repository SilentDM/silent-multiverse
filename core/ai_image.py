# core/ai_image.py
import os, time, base64, urllib.parse, urllib.request
from pathlib import Path
from PIL import Image
from io import BytesIO
from google import genai
from google.genai import types
import engine.project_utils as pu
from core.i18n import t

PASTA_IMAGENS = pu.PASTA_DADOS_NEXUS / "images"
PASTA_IMAGENS.mkdir(parents=True, exist_ok=True)

# Modelo do Google para quem tiver faturamento/token pago ativo
MODELO_IMAGEM_GEMINI = "gemini-2.5-flash-image"

def obter_cliente_gemini():
    """Obtém o cliente GenAI com a chave armazenada no cofre."""
    api_key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not api_key:
        return None
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1beta", timeout=60_000))


def _gerar_via_gemini(prompt: str) -> Path:
    """Tenta gerar via API oficial do Gemini (funciona se houver cota/plano pago)."""
    client = obter_cliente_gemini()
    if not client:
        return None

    config = types.GenerateContentConfig(
        response_modalities=["IMAGE"],
        temperature=0.7
    )

    print(t("imagem.log_gemini", modelo=MODELO_IMAGEM_GEMINI))
    response = client.models.generate_content(
        model=MODELO_IMAGEM_GEMINI,
        contents=[prompt],
        config=config
    )

    if response and response.candidates:
        for part in response.candidates[0].content.parts:
            if getattr(part, "inline_data", None):
                raw_data = part.inline_data.data
                img_bytes = base64.b64decode(raw_data) if isinstance(raw_data, str) else raw_data

                img = Image.open(BytesIO(img_bytes))
                nome_arquivo = f"img_gemini_{int(time.time())}.png"
                caminho_saida = PASTA_IMAGENS / nome_arquivo
                img.save(caminho_saida, format="PNG")
                
                print(t("imagem.log_gemini_ok", nome=caminho_saida.name))
                return caminho_saida

    return None


def _gerar_via_pollinations(prompt: str, width: int = 768, height: int = 768) -> Path:
    """Fallback 100% gratuito e open-source via Pollinations (Flux / SDXL)."""
    print(t("imagem.log_pollinations"))
    prompt_encoded = urllib.parse.quote(prompt)
    url = f"https://image.pollinations.ai/prompt/{prompt_encoded}?width={width}&height={height}&nologo=true&seed={int(time.time())}"

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }

    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=45) as response:
        img_data = response.read()
        img = Image.open(BytesIO(img_data))

        nome_arquivo = f"img_free_{int(time.time())}.png"
        caminho_saida = PASTA_IMAGENS / nome_arquivo
        img.save(caminho_saida, format="PNG")

        print(t("imagem.log_pollinations_ok", nome=caminho_saida.name))
        return caminho_saida


def gerar_imagem_com_fallback(prompt: str, width: int = 768, height: int = 768) -> Path:
    """
    1. Tenta a API do Gemini (caso o usuário tenha chave paga / cota).
    2. Se der erro 429, limit: 0 ou qualquer falha, chaveia automaticamente para o Pollinations.
    """
    # 1. Tentativa com o Gemini
    try:
        caminho_gemini = _gerar_via_gemini(prompt)
        if caminho_gemini:
            return caminho_gemini
    except Exception as e:
        err_str = str(e).lower()
        if "429" in err_str or "resource_exhausted" in err_str or "limit: 0" in err_str:
            print(t("imagem.log_sem_cota"))
        else:
            print(t("imagem.log_falha_gemini", erro=e))

    # 2. Fallback garantido gratuito
    try:
        return _gerar_via_pollinations(prompt, width=width, height=height)
    except Exception as e:
        print(t("imagem.log_falha_total", erro=e))
        return None


# Em core/ai_image.py -> substituir gerar_portrait_persona:

def gerar_portrait_persona(nome: str, dados_persona: dict) -> Path:
    """
    Gera um retrato (1:1) do personagem.
    Prioriza o prompt em inglês gerado pela IA no schema, ou monta o prompt combinando os dados físicos.
    """
    prompt_ingles = dados_persona.get("prompt_visual_ingles", "").strip()

    if prompt_ingles and len(prompt_ingles) > 25:
        # Usa o prompt de arte em inglês já formatado
        prompt_final = prompt_ingles
        if "dark fantasy" not in prompt_final.lower():
            prompt_final += ", dark fantasy aesthetic, dramatic lighting, highly detailed face portrait bust, 8k"
    else:
        # Fallback de montagem direta caso o campo esteja vazio
        genero = dados_persona.get("genero", "character")
        raca = dados_persona.get("raca", "human")
        cabelo = dados_persona.get("cabelo", "dark hair")
        olhos = dados_persona.get("olhos", "piercing eyes")
        pele = dados_persona.get("tom_de_pele", "pale skin")
        vestes = dados_persona.get("vestimentas_e_acessorios", "traveling clothes")
        marcas = dados_persona.get("tracos_marcantes", "")
        psico = dados_persona.get("psicologia_e_temperamento", "")

        prompt_final = (
            f"Fantasy RPG character portrait bust of {nome}, a {raca} {genero}. "
            f"Facial details: {pele}, {olhos}, {cabelo}. "
            f"Clothing and accessories: {vestes}. Distinctive features: {marcas}. "
            f"Mood and expression: {psico}. "
            "Dark fantasy concept art, dramatic rim lighting, highly detailed face, neutral background, masterpiece, 8k"
        )

    print(t("imagem.log_prompt", prompt=prompt_final[:100]))
    return gerar_imagem_com_fallback(prompt_final, width=768, height=768)


def gerar_battlemap_boss(nome_sala: str, descricao_ambiente: str) -> Path:
    """Battlemap retangular (16:9) top-down."""
    prompt = (
        f"Top-down D&D tactical battlemap of {nome_sala}, {descricao_ambiente}, "
        "orthogonal aerial view, tabletop RPG battle map, dungeon tiles, atmospheric lighting, 8k"
    )
    return gerar_imagem_com_fallback(prompt, width=1024, height=576)