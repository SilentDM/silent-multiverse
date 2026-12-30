# Em engine/project_utils.py
import sys, os, re, json, threading, unicodedata, difflib, zipfile, ctypes, shutil
import core.propriedades as propriedades
import core.secret_filter as sf
from core.i18n import t, tc
from pathlib import Path
from datetime import datetime

# Identifica o diretório onde o executável (.exe) ou o script (main.py) está rodando
if getattr(sys, 'frozen', False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent.parent

# 🟢 PASTA CENTRAL DE DADOS DO NEXUS (Ao lado do executável)
# SILENT_DATA_DIR permite usar outra pasta (os testes automáticos usam uma pasta temporária
# para nunca tocar nas configurações e memórias reais).
PASTA_DADOS_NEXUS = Path(os.environ.get("SILENT_DATA_DIR") or (BASE_DIR / ".silent_data")).resolve()

# Todas as subpastas agora vivem exclusivamente dentro de .silent_data
PASTA_LOGS = PASTA_DADOS_NEXUS / "logs"
PASTA_MEMORIES = PASTA_DADOS_NEXUS / "memories"
PASTA_EXPORTS = PASTA_DADOS_NEXUS / "exports"
PASTA_TEMPLATES = PASTA_DADOS_NEXUS / "Templates"
PASTA_ESTILO_NOME = os.getenv("PASTA_ESTILO", "Style")
CAMINHO_ESTILO = PASTA_DADOS_NEXUS / PASTA_ESTILO_NOME
PASTA_DISCORD_KNOWLEDGE = PASTA_DADOS_NEXUS / "Discord_Knowledge"

PROJECT_ROOT = BASE_DIR

def inicializar_estrutura_silent_data():
    """Garante que a pasta .silent_data e todas as suas subpastas existam."""
    PASTA_DADOS_NEXUS.mkdir(parents=True, exist_ok=True)
    
    for subpasta in [PASTA_LOGS, PASTA_MEMORIES, PASTA_EXPORTS, PASTA_TEMPLATES, CAMINHO_ESTILO, PASTA_DISCORD_KNOWLEDGE]:
        subpasta.mkdir(parents=True, exist_ok=True)

    # 🛡️ No Windows, define o atributo nativo de pasta Oculta (Hidden)
    if sys.platform == "win32":
        try:
            # 0x02 = FILE_ATTRIBUTE_HIDDEN
            ctypes.windll.kernel32.SetFileAttributesW(str(PASTA_DADOS_NEXUS), 0x02)
        except Exception:
            pass

inicializar_estrutura_silent_data()

IGNORELIST = [
    ".silent_data",  
    ".obsidian",
    ".git",
    ".trash",
]


def eh_rascunho(texto: str) -> bool:
    """Rascunhos ficam fora do contexto da IA: propriedade "status: rascunho/draft" (ou a linha antiga)."""
    return propriedades.eh_rascunho(texto)

ARQUIVO_ORDEM_GLOBAL = PASTA_LOGS / "folder_orders.json"


CAMINHO_PROJETO = None
PASTA_PROJETO = None

TAG_ALVO = ["<-- TO DO:", "<-- TO DO", "<-- TODO:", "<-- TODO", "<-- todo","<-- To do:", "<-- to-do:", "<-- to-do", "<-- to do:", "<-- to do","<-- To Do:", "<-- To Do", "<-- To-Do:", "<-- To-Do", "<-- To-do:", "<-- To-do", "<-- Todo:"]


# Sinalizador global de cancelamento + cancelamento de uma tarefa só (cada ação roda na sua thread)
_CANCEL_EVENT = threading.Event()
_ACOES_CANCELADAS = set()
_acao_da_thread = threading.local()

STOP_WORDS = {
    "de", "da", "do", "das", "dos", "em", "no", "na", "nos", "nas", 
    "o", "a", "os", "as", "e", "the", "of", "and", "in", "on", "para", "com"}

# --- TRAVAS DE CONCORRÊNCIA PARA ARQUIVOS COMPARTILHADOS ---
LOCK_MODELS = threading.Lock()
LOCK_CHANGELOG = threading.Lock()
LOCK_FOLDER_ORDERS = threading.Lock()

# ----------------------------------------------------------------------
# MODELOS INICIAIS (Templates/ e Style/ que acompanham o programa)
# ----------------------------------------------------------------------
# Ficam em locale/<idioma>/modelos/ e são copiados para a .silent_data.
# O registro guarda o idioma instalado e o hash de cada arquivo copiado, para
# saber quais ainda são a cópia original (nunca editados) ao trocar de idioma.
PASTAS_MODELOS = ("Templates", PASTA_ESTILO_NOME)


def _hash_arquivo(caminho: Path) -> str:
    import hashlib
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


def _idioma_configurado(pasta_dados: Path) -> str:
    """Idioma salvo no settings.json (lido direto, sem depender de core.config)."""
    try:
        return json.loads((pasta_dados / "logs" / "settings.json").read_text(encoding="utf-8")).get("idioma") or "pt_br"
    except Exception:
        return "pt_br"


def pasta_modelos_iniciais(idioma: str) -> Path:
    import core.i18n as i18n
    return i18n.pasta_locale() / i18n.normalizar_idioma(idioma) / "modelos"


def instalar_modelos_iniciais(idioma: str = None, pasta_dados: Path = None) -> list:
    """
    Copia os modelos iniciais do idioma para a pasta de dados. Devolve os caminhos copiados.

    - Primeira vez: uma pasta (Templates ou Style) sem nenhum .md recebe todos os modelos dela.
      Pastas que já têm arquivos (instalações antigas) ficam como estão.
    - Modelo novo numa versão nova do programa (nunca oferecido antes): é copiado uma vez, se faltar.
    - Modelo que mudou numa versão nova: a cópia que o usuário nunca editou é atualizada.
    - Troca de idioma: os modelos que ainda são a cópia original são trocados pela versão
      do novo idioma. Arquivos editados ou criados pelo usuário nunca são alterados.
    """
    pasta_dados = Path(pasta_dados or PASTA_DADOS_NEXUS)
    idioma = idioma or _idioma_configurado(pasta_dados)
    origem = pasta_modelos_iniciais(idioma)
    arquivo_registro = pasta_dados / "logs" / "modelos_iniciais.json"
    try:
        registro = json.loads(arquivo_registro.read_text(encoding="utf-8"))
    except Exception:
        registro = None

    instalados = dict(registro.get("arquivos", {})) if registro else {}
    conhecidos = set(registro.get("conhecidos", instalados)) if registro else set()
    troca_idioma = bool(registro) and registro.get("idioma") != idioma
    copiados, substituir = [], set()
    if troca_idioma:
        # Modelos antigos nunca editados saem para dar lugar à versão do novo idioma
        for relativo, hash_original in list(instalados.items()):
            destino = pasta_dados / relativo
            if destino.is_file() and _hash_arquivo(destino) == hash_original:
                try:
                    destino.unlink()
                    substituir.add(relativo)
                except OSError:
                    pass
            instalados.pop(relativo)

    for nome_pasta in PASTAS_MODELOS:
        pasta_origem = origem / ("Style" if nome_pasta == PASTA_ESTILO_NOME else nome_pasta)
        pasta_destino = pasta_dados / nome_pasta
        if not pasta_origem.is_dir():
            continue
        primeira_vez = registro is None and not any(pasta_destino.glob("*.md"))
        pasta_destino.mkdir(parents=True, exist_ok=True)
        for arq in sorted(pasta_origem.rglob("*.md")):          # inclui subpastas (ex.: Templates/misterio/)
            subcaminho = arq.relative_to(pasta_origem).as_posix()
            relativo = f"{nome_pasta}/{subcaminho}"
            novo_na_versao = registro is not None and relativo not in conhecidos
            conhecidos.add(relativo)
            destino = pasta_destino / subcaminho
            # Modelo que mudou numa versão nova do programa: a cópia nunca editada é atualizada
            if (destino.is_file() and relativo in instalados and _hash_arquivo(destino) == instalados[relativo]
                    and _hash_arquivo(arq) != instalados[relativo]):
                try:
                    shutil.copy2(arq, destino)
                    instalados[relativo] = _hash_arquivo(destino)
                    copiados.append(str(destino))
                except OSError:
                    pass
                continue
            if destino.exists() or not (primeira_vez or novo_na_versao or relativo in substituir):
                continue
            try:
                destino.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(arq, destino)
                instalados[relativo] = _hash_arquivo(destino)
                copiados.append(str(destino))
            except OSError:
                pass

    novo_registro = {"idioma": idioma, "arquivos": instalados, "conhecidos": sorted(conhecidos)}
    if novo_registro != registro:
        try:
            arquivo_registro.parent.mkdir(parents=True, exist_ok=True)
            arquivo_registro.write_text(json.dumps(novo_registro, indent=2), encoding="utf-8")
        except OSError:
            pass
    return copiados

instalar_modelos_iniciais()

def obter_projetos_recentes():
    """Retorna a lista de caminhos de projetos recentes salvos nas configurações."""
    arquivo_settings = PASTA_LOGS / "settings.json"
    if arquivo_settings.exists():
        try:
            with open(arquivo_settings, "r", encoding="utf-8") as f:
                dados = json.load(f)
                return dados.get("projetos_recentes", [])
        except Exception:
            pass
    return []

def definir_projeto_ativo(caminho_bruto):
    """
    Define e ativa o projeto informado (seja um caminho absoluto em qualquer
    disco ou um nome de pasta relativo dentro da pasta do programa).
    """
    global CAMINHO_PROJETO, PASTA_PROJETO
    
    caminho_obj = Path(caminho_bruto).resolve()
    
    # Se o caminho não existir, cria a pasta automaticamente
    caminho_obj.mkdir(parents=True, exist_ok=True)
    
    CAMINHO_PROJETO = caminho_obj
    PASTA_PROJETO = caminho_obj.name

    # Atualiza as configurações centrais e o histórico de recentes
    arquivo_settings = PASTA_LOGS / "settings.json"
    dados = {}
    if arquivo_settings.exists():
        try:
            with open(arquivo_settings, "r", encoding="utf-8") as f:
                dados = json.load(f)
        except Exception:
            pass

    dados["caminho_projeto_ativo"] = str(caminho_obj)
    
    recentes = dados.get("projetos_recentes", [])
    str_caminho = str(caminho_obj)
    if str_caminho in recentes:
        recentes.remove(str_caminho)
    recentes.insert(0, str_caminho)
    dados["projetos_recentes"] = recentes[:10]  # Guarda os últimos 10 projetos

    try:
        with open(arquivo_settings, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Erro ao salvar projeto ativo: {e}")  # pode ocorrer durante a importação (sem traduções ainda)

    return CAMINHO_PROJETO

# Inicialização padrão do projeto
arquivo_settings = PASTA_LOGS / "settings.json"
caminho_inicial = None
if arquivo_settings.exists():
    try:
        with open(arquivo_settings, "r", encoding="utf-8") as f:
            caminho_inicial = json.load(f).get("caminho_projeto_ativo")
    except Exception:
        pass

if not caminho_inicial:
    caminho_inicial = os.getenv("PASTA_PROJETO", "Projeto")
    if not os.path.isabs(caminho_inicial):
        caminho_inicial = BASE_DIR / caminho_inicial

definir_projeto_ativo(caminho_inicial)

def ler_json_seguro(caminho: Path, lock: threading.Lock, padrao=None):
    """Lê um arquivo JSON de forma thread-safe utilizando uma trava exclusiva."""
    if padrao is None:
        padrao = {}
    with lock:
        if not caminho.exists():
            return padrao
        try:
            with open(caminho, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(t("projeto.erro_ler_json", nome=caminho.name, erro=e))
            return padrao

def salvar_json_seguro(caminho: Path, dados, lock: threading.Lock, indent=4):
    """Escreve dados em um arquivo JSON de forma thread-safe e atômica."""
    with lock:
        try:
            caminho.parent.mkdir(parents=True, exist_ok=True)
            caminho_tmp = caminho.with_suffix(".tmp")
            with open(caminho_tmp, "w", encoding="utf-8") as f:
                json.dump(dados, f, ensure_ascii=False, indent=indent)
            caminho_tmp.replace(caminho)  # Substituição atômica no sistema de arquivos
        except Exception as e:
            print(t("projeto.erro_salvar_json", nome=caminho.name, erro=e))

def anexar_jsonl_seguro(caminho: Path, registro: dict, lock: threading.Lock):
    """Anexa um novo objeto como linha (.jsonl) de forma thread-safe."""
    with lock:
        try:
            caminho.parent.mkdir(parents=True, exist_ok=True)
            linha = json.dumps(registro, ensure_ascii=False) + "\n"
            with open(caminho, "a", encoding="utf-8") as f:
                f.write(linha)
        except Exception as e:
            print(t("projeto.erro_anexar", nome=caminho.name, erro=e))

def obter_caminho_base():
    """Retorna o caminho raiz correto rodando como script .py ou como .exe compilado."""
    if getattr(sys, 'frozen', False):
        return Path(sys._MEIPASS) # Pasta temporária do PyInstaller
    return Path(__file__).resolve().parent.parent

ROOT_EMBUTIDO = obter_caminho_base()

def normalizar_nome(nome: str) -> str:
    """Normaliza o nome removendo extensão, sufixos de versão, acentos e separadores."""
    nome = str(nome).strip()
    if nome.lower().endswith(".md"):  # Remove só a extensão .md (Path.stem cortaria "St. Gregor" em "St")
        nome = nome[:-3]
    nome = re.sub(r'_v\d+$', '', nome, flags=re.IGNORECASE)  # Remove sufixos como _v01
    nome = unicodedata.normalize("NFKD", nome).encode("ASCII", "ignore").decode("ASCII")
    nome = nome.lower().strip()
    # Substitui separadores comuns (underlines, hífens, pontos) por espaços
    nome = re.sub(r'[_\-+.]', ' ', nome)
    nome = re.sub(r'\s+', ' ', nome).strip()
    return nome

def extrair_palavras_chave(nome: str):
    """Retorna o nome normalizado completo e uma lista com suas palavras-chave relevantes."""
    norm = normalizar_nome(nome)
    palavras = norm.split()
    
    # Filtra palavras curtas (<=2 letras) e stop words (de, da, do...)
    # Também remove 's' do final para tratar singular/plural simples
    palavras_relevantes = []
    for p in palavras:
        if len(p) > 2 and p not in STOP_WORDS:
            if p.endswith('s') and len(p) > 3:
                p = p[:-1]
            palavras_relevantes.append(p)
            
    return norm, palavras_relevantes

def existe_nome_parecido(nome_proposto: str, pasta_destino: Path, limiar: float = 0.65):
    if not pasta_destino.exists():
        return None

    alvo_norm, alvo_kw = extrair_palavras_chave(nome_proposto)

    for item in pasta_destino.iterdir():
        existente_norm, existente_kw = extrair_palavras_chave(item.name)

        # 1. Comparação Direta por Porcentagem de Similaridade (ex: Segredo vs Segreod)
        similaridade = difflib.SequenceMatcher(None, alvo_norm, existente_norm).ratio()
        if similaridade >= limiar:
            return item.name

        # 2. Inclusão por Substring (ex: "Eras" em "Eras_de_Tauril" ou vice-versa)
        if len(existente_norm) >= 3 and len(alvo_norm) >= 3:
            if existente_norm in alvo_norm or alvo_norm in existente_norm:
                return item.name

        # 3. Interseção de Palavras-Chave Principais (ex: "Eras" compartilhada como token)
        for kw_alvo in alvo_kw:
            for kw_existente in existente_kw:
                if kw_alvo == kw_existente or kw_alvo in kw_existente or kw_existente in kw_alvo:
                    return item.name

    return None

def log_path(nome):
    return PASTA_LOGS / nome

# Palavras interrogativas (PT e EN) -> dica de foco enviada junto da pergunta ao bot
_INTENCOES = [
    (("onde", "where"), "intencao.local"),
    (("quando", "when"), "intencao.tempo"),
    (("quem", "who"), "intencao.entidade"),
    (("como", "how"), "intencao.metodo"),
    (("por que", "porque", "why"), "intencao.causa"),
]


def detectar_intencao(pergunta):
    from core.i18n import tc
    palavras = re.findall(r"[\w']+", pergunta.lower())
    texto = " ".join(palavras)
    for gatilhos, chave in _INTENCOES:
        if any((g in palavras) if " " not in g else (g in texto) for g in gatilhos):
            return tc(chave)
    return ""


def currentdate():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def _nome_revela_segredo(relativo: Path, termos_secretos) -> bool:
    """True se o nome do arquivo (sem extensão) ou de alguma pasta do caminho contém um termo secreto."""
    partes = list(relativo.parts[:-1]) + [relativo.stem] if relativo.suffix else list(relativo.parts)
    return any(sf.contem_termo_secreto(parte, termos_secretos) for parte in partes)

def listar_itens_visiveis(is_dm: bool = True, termos_secretos=None, root=None):
    """
    Lista (pastas, arquivos .md) do projeto que podem aparecer na estrutura/índice do contexto.
    - Sempre ignora pastas da IGNORELIST (.obsidian, .git, .trash...).
    - Para jogadores (is_dm=False), oculta arquivos totalmente secretos e qualquer
      pasta/arquivo cujo NOME contenha um termo secreto, para não vazar segredos pelos nomes.
    """
    raiz = Path(root if root is not None else CAMINHO_PROJETO)
    if not raiz.exists():
        return [], []
    termos = None
    if not is_dm:
        termos = termos_secretos if termos_secretos is not None else sf.obter_termos_secretos_configurados()

    pastas, arquivos = [], []
    for caminho in sorted(raiz.rglob("*")):
        relativo = caminho.relative_to(raiz)
        if any(ignore in relativo.parts for ignore in IGNORELIST):
            continue
        if caminho.is_dir():
            if termos and _nome_revela_segredo(relativo, termos):
                continue
            pastas.append(caminho)
        elif caminho.suffix == ".md":
            if termos:
                if _nome_revela_segredo(relativo, termos):
                    continue
                content = ler_markdown(caminho)
                if content is not None:
                    _, motivo = avaliar_conteudo_para_contexto(content, is_dm=False, termos_secretos=termos,
                                                               caminho_relativo=relativo)
                    if motivo == "segredo":
                        continue
            arquivos.append(caminho)
    return pastas, arquivos

def gerar_indice(root=None, is_dm: bool = True, termos_secretos=None):
    root = Path(root if root is not None else CAMINHO_PROJETO)
    if not root.exists():
        return "{}"
    pastas, arquivos = listar_itens_visiveis(is_dm=is_dm, termos_secretos=termos_secretos, root=root)

    # Índice: pasta -> arquivos .md diretamente dentro dela ("ROOT" = raiz do projeto)
    indice = {"ROOT": []}
    for pasta in pastas:
        indice[str(pasta.relative_to(root))] = []
    for arq in arquivos:
        chave = str(arq.parent.relative_to(root))
        indice.setdefault("ROOT" if chave == "." else chave, []).append(arq.name)
    return json.dumps(
        indice,
        ensure_ascii=False,
        indent=2
    )

def build_tree(root=None):
    if root is None:
        root = CAMINHO_PROJETO
    root = Path(root)
    if not root.exists():
        return "Pasta não encontrada."
    linhas = [root.name]
    def walk(path, prefix=""):
        itens = sorted(
            path.iterdir(),
            key=lambda p: (p.is_file(), p.name.lower())
        )
        for i, item in enumerate(itens):
            ultimo = i == len(itens) - 1
            branch = "└── " if ultimo else "├── "
            linhas.append(
                prefix + branch + item.name
            )
            if item.is_dir():
                novo_prefix = (
                    prefix + "    "
                    if ultimo
                    else prefix + "│   "
                )
                walk(item, novo_prefix)
    walk(root)
    return "\n".join(linhas)

def carregar_estrutura_projeto(is_dm: bool = True, termos_secretos=None):
    raiz = Path(CAMINHO_PROJETO)
    pastas, arquivos = listar_itens_visiveis(is_dm=is_dm, termos_secretos=termos_secretos)
    conjunto_pastas = set(pastas)
    resultado = []
    for caminho in sorted(pastas + arquivos):
        relativo = caminho.relative_to(raiz)
        resultado.append(f"[DIR] {relativo}" if caminho in conjunto_pastas else f"[FILE] {relativo}")
    return "\n".join(resultado)

def arquivo_em_pasta_ignorada(f_path: Path) -> bool:
    """True se o arquivo está dentro de uma pasta da IGNORELIST (.obsidian, .git, .trash...)."""
    return any(ignore in Path(f_path).parts for ignore in IGNORELIST)

def ler_markdown(f_path: Path):
    """Lê um .md em UTF-8 (com fallback para latin1). Retorna None se o arquivo for ilegível."""
    try:
        with open(f_path, "r", encoding="utf-8") as file_obj:
            return file_obj.read()
    except UnicodeDecodeError:
        try:
            with open(f_path, "r", encoding="latin1") as file_obj:
                return file_obj.read()
        except Exception:
            return None
    except Exception:
        return None

def avaliar_conteudo_para_contexto(content: str, is_dm: bool = True, termos_secretos=None, caminho_relativo=None):
    """
    Aplica as MESMAS regras usadas para montar o contexto do mundo enviado à IA.
    Retorna (conteudo_filtrado, motivo_exclusao). Se o arquivo entra no contexto,
    motivo_exclusao é None; caso contrário conteudo_filtrado é "" e o motivo é:
    'vazio', 'todo', 'rascunho', 'marcador' ou 'segredo'.
    Para jogadores, se 'caminho_relativo' for informado e o nome do arquivo ou de
    uma de suas pastas contiver um termo secreto, o arquivo inteiro é ocultado.
    """
    if not is_dm and caminho_relativo is not None:
        if termos_secretos is None:
            termos_secretos = sf.obter_termos_secretos_configurados()
        if _nome_revela_segredo(Path(caminho_relativo), termos_secretos):
            return "", "segredo"
    if not content.strip():
        return "", "vazio"
    # Ignora arquivos que possuam tags de TODO ou marcações ignoradas
    if any(tag in content for tag in TAG_ALVO):
        return "", "todo"
    if eh_rascunho(content):
        return "", "rascunho"
    if any(ignore in content for ignore in IGNORELIST):
        return "", "marcador"

    content_filtrado = sf.filtrar_conteudo_por_permissao(content, is_dm=is_dm, termos_custom=termos_secretos)
    if not content_filtrado:
        return "", "segredo"
    return content_filtrado, None

def formatar_bloco_contexto(nome_arquivo: str, conteudo_filtrado: str) -> str:
    return f"\n==== {nome_arquivo} ====\n{conteudo_filtrado}\n"

def nomes_ocultos_para_jogadores(termos_secretos=None, root=None) -> list:
    """Nomes (sem .md) dos arquivos do projeto que os jogadores não podem ver: o próprio nome já seria um spoiler."""
    raiz = Path(root if root is not None else CAMINHO_PROJETO)
    if not raiz.exists():
        return []
    termos = termos_secretos if termos_secretos is not None else sf.obter_termos_secretos_configurados()
    _, visiveis = listar_itens_visiveis(is_dm=False, termos_secretos=termos, root=raiz)
    visiveis = set(visiveis)
    return sorted({p.stem for p in raiz.rglob("*.md") if not arquivo_em_pasta_ignorada(p.relative_to(raiz))
                   and p not in visiveis})


def termos_de_referencia(nomes) -> list:
    """Formas de citar um arquivo ([[Nome]], [[Nome|...]], [[Nome#...]], Nome.md), para o filtro de segredos."""
    termos = []
    for nome in nomes:
        termos += [f"[[{nome}]]", f"[[{nome}|", f"[[{nome}#", f"{nome}.md"]
    return termos


def documentos_do_contexto(is_dm: bool = True, termos_secretos=None) -> list:
    """[(arquivo, texto já filtrado)] de tudo o que a IA pode ler (para jogadores, sem os segredos)."""
    caminho = Path(CAMINHO_PROJETO)
    if not caminho.exists():
        print(t("projeto.pasta_nao_encontrada", nome=PASTA_PROJETO))
        return []

    documentos = []
    termos = None
    if not is_dm:
        termos = termos_secretos if termos_secretos is not None else sf.obter_termos_secretos_configurados()
        # Um texto público que cita um arquivo secreto (ex.: [[Roteiro e Segredos]]) revelaria o nome dele:
        # o parágrafo com a citação sai do contexto dos jogadores, como os que citam um termo secreto
        termos = termos + termos_de_referencia(nomes_ocultos_para_jogadores(termos))

    # Itera diretamente sobre todos os .md canônicos do cofre
    for f_path in sorted(caminho.rglob("*.md")):
        if arquivo_em_pasta_ignorada(f_path):
            continue

        content = ler_markdown(f_path)
        if content is None:
            continue

        content_filtrado, _ = avaliar_conteudo_para_contexto(
            content, is_dm=is_dm, termos_secretos=termos, caminho_relativo=f_path.relative_to(caminho)
        )
        if not content_filtrado:
            continue

        documentos.append((f_path, content_filtrado))

    return documentos

def carregar_projeto(is_dm: bool = True):
    return "\n\n".join(formatar_bloco_contexto(arquivo.name, texto) for arquivo, texto in documentos_do_contexto(is_dm=is_dm))

def montar_contexto_mundo(is_dm: bool = True) -> str:
    """Bundle completo do mundo (estrutura + índice + conteúdo filtrado), igual ao enviado às IAs."""
    # Lê os termos secretos uma única vez para os trechos do contexto dos jogadores
    termos = None if is_dm else sf.obter_termos_secretos_configurados()
    return (
        carregar_estrutura_projeto(is_dm=is_dm, termos_secretos=termos) + "\n\n" +
        gerar_indice(is_dm=is_dm, termos_secretos=termos) + "\n\n" +
        carregar_projeto(is_dm=is_dm)
    )

def request_cancellation(acao: str = None):
    """Pede a parada de todas as tarefas em execução, ou só da tarefa 'acao'."""
    if acao:
        _ACOES_CANCELADAS.add(acao)
    else:
        _CANCEL_EVENT.set()

def reset_cancellation():
    """Reseta o sinalizador antes de iniciar uma nova tarefa."""
    _CANCEL_EVENT.clear()

def esquecer_parada(acao: str):
    """Apaga o pedido de parada da tarefa 'acao' (quando ela começa de novo)."""
    _ACOES_CANCELADAS.discard(acao)

def definir_acao_da_thread(acao: str = None):
    """A thread atual passa a rodar a tarefa 'acao' (is_cancelled passa a ver a parada só dela)."""
    _acao_da_thread.nome = acao

def is_cancelled() -> bool:
    """Verifica se o usuário pediu para interromper a execução (de tudo ou da tarefa desta thread)."""
    return _CANCEL_EVENT.is_set() or getattr(_acao_da_thread, "nome", None) in _ACOES_CANCELADAS

def carregar_mapa_ordens():
    """Lê o arquivo central de ordenação usando a trava thread-safe."""
    return ler_json_seguro(ARQUIVO_ORDEM_GLOBAL, LOCK_FOLDER_ORDERS, padrao={})

def salvar_ordem_pasta(caminho_pasta, lista_nomes_itens):
    """Salva a lista ordenada usando a gravação atômica e thread-safe."""
    try:
        caminho_obj = Path(caminho_pasta).resolve()
        raiz_obj = Path(CAMINHO_PROJETO).resolve()
        rel_key = str(caminho_obj.relative_to(raiz_obj))
    except ValueError:
        rel_key = "ROOT"

    if rel_key == ".":
        rel_key = "ROOT"
        
    chave_projeto = f"{PASTA_PROJETO}::{rel_key}"

    mapa = carregar_mapa_ordens()
    mapa[chave_projeto] = lista_nomes_itens
    salvar_json_seguro(ARQUIVO_ORDEM_GLOBAL, mapa, LOCK_FOLDER_ORDERS, indent=2)

def obter_itens_ordenados(caminho_pasta):
    """Retorna a lista de itens da pasta ordenados de acordo com a preferência salva."""
    try:
        todos_itens = [i for i in os.listdir(caminho_pasta) if not i.startswith(".")]
    except Exception:
        return []

    try:
        caminho_obj = Path(caminho_pasta).resolve()
        raiz_obj = Path(CAMINHO_PROJETO).resolve()
        rel_key = str(caminho_obj.relative_to(raiz_obj))
    except ValueError:
        rel_key = "ROOT"

    if rel_key == ".":
        rel_key = "ROOT"
    chave_projeto = f"{PASTA_PROJETO}::{rel_key}"
    mapa = carregar_mapa_ordens()

    if chave_projeto in mapa:
        ordem_salva = mapa[chave_projeto]
        def sort_key(nome_item):
            if nome_item in ordem_salva:
                return (0, ordem_salva.index(nome_item))
            return (1, nome_item.lower())
        return sorted(todos_itens, key=sort_key)

    # Caso não tenha ordem gravada ainda, usa ordem alfabética padrão
    return sorted(todos_itens, key=lambda x: x.lower())

def criar_backup_projeto():
    """Compacta a pasta de controle .silent_data e o projeto ativo em um arquivo .zip."""
    data_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    nome_zip = f"backup_{PASTA_PROJETO}_{data_str}.zip"

    raiz_volume = Path(BASE_DIR.anchor)
    caminho_destino = raiz_volume / nome_zip

    # Testa permissão de escrita na raiz do disco (ex: D:\ ou E:\), senão salva na pasta do app
    try:
        teste_perm = raiz_volume / f".test_perm_{data_str}"
        teste_perm.touch()
        teste_perm.unlink()
    except (PermissionError, OSError):
        caminho_destino = BASE_DIR / nome_zip

    pastas_para_backup = [
        (".silent_data", PASTA_DADOS_NEXUS),
        (PASTA_PROJETO, CAMINHO_PROJETO)
    ]

    total_arquivos = 0
    with zipfile.ZipFile(caminho_destino, "w", zipfile.ZIP_DEFLATED) as zipf:
        for nome_rel, pasta_path in pastas_para_backup:
            if pasta_path and pasta_path.exists() and pasta_path.is_dir():
                for arq in pasta_path.rglob("*"):
                    if arq.is_file():
                        if arq.name.startswith("backup_") and arq.suffix == ".zip":
                            continue
                        rel_path = Path(nome_rel) / arq.relative_to(pasta_path)
                        zipf.write(arq, arcname=rel_path)
                        total_arquivos += 1

    return caminho_destino, total_arquivos

def carregar_conhecimento_discord(guild_id: str = "global") -> str:
    """Carrega todos os arquivos .md gerados pelo scraper para o servidor especificado."""
    pasta_servidor = PASTA_DISCORD_KNOWLEDGE / f"server_{guild_id}"
    if not pasta_servidor.exists():
        # Fallback para pasta global se não houver pasta específica
        pasta_servidor = PASTA_DISCORD_KNOWLEDGE

    conteudo = []
    for arq in sorted(pasta_servidor.glob("*.md")):
        try:
            with open(arq, "r", encoding="utf-8", errors="ignore") as f:
                texto = f.read().strip()
                if texto:
                    conteudo.append(f"=== CANAL DISCORD: #{arq.stem} ===\n{texto}")
        except Exception as e:
            print(t("projeto.erro_conhecimento_discord", nome=arq.name, erro=e))

    return "\n\n".join(conteudo)


def gravar_markdown(arquivo, texto: str, original: str = None, segredo=None, rascunho=None):
    """
    Grava um arquivo .md do projeto escrito por Silent, no formato do Obsidian: as propriedades do
    'original' são mantidas (a IA reescreve só o texto), os marcadores antigos viram propriedades e
    segredo/rascunho ligam ou desligam a propriedade status. Edições do Mestre no Editor não passam aqui.
    """
    if original is not None:
        texto = propriedades.mesclar(original, texto)
    texto = propriedades.normalizar(texto, segredo=segredo, rascunho=rascunho)
    Path(arquivo).write_text(texto.rstrip() + "\n", encoding="utf-8")


def garantir_marcadores_arquivo(arquivo: Path, segredo: bool, tirar_rascunho: bool = True):
    """Tira o rascunho (o arquivo entra no contexto da IA) e marca o arquivo como segredo se pedido."""
    texto = arquivo.read_text(encoding="utf-8", errors="ignore")
    novo = propriedades.normalizar(texto, segredo=True if segredo else None, rascunho=False if tirar_rascunho else None)
    if novo.rstrip() != texto.rstrip():
        arquivo.write_text(novo.rstrip() + "\n", encoding="utf-8")
