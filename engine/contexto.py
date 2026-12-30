"""
Contexto por conexões: escolhe o que cada chamada de IA precisa ler, em vez de mandar o mundo inteiro.

O pedido é o ponto de partida (um arquivo, um texto ou os dois). Vão INTEIROS:
  - básico     arquivos com a propriedade "contexto: sempre" e a visão geral (arquivo na raiz com o nome do projeto)
  - citados    nível 1: o que o ponto de partida cita, por [[link]], pelo nome ou nas referências escolhidas
  - citam      nível 1: os arquivos que têm um [[link]] para o arquivo de partida
  - tags       nível 1: arquivos com uma tag em comum (só tags pouco usadas: uma tag geral não liga ninguém)
  - pasta      a pasta do arquivo de partida (não vale para a raiz do projeto)
  - busca      sem arquivo de partida (chat, Discord, diário...) ou com um sem ligações: os que mais falam do assunto
  - nível 2    o que os citados do nível 1 citam
Todo o resto vai em RESUMO de uma linha, tirado do próprio arquivo: a IA sabe que existe e não o contradiz.

Não há limite de tamanho. O nível 2 só segue o que os arquivos citam: seguir também quem os cita passaria
pelos arquivos que o mundo todo menciona e traria quase o projeto inteiro de volta.

Os jogadores (is_dm=False) passam antes pelo filtro de segredos: textos, nomes, ligações e resumos saem só
do que eles podem ver. A Auditoria de Lore não informa foco e continua recebendo o mundo inteiro.
"""
import math
import re
import threading
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import core.config as cfg
import core.eventos as ev
import core.propriedades as propriedades
import core.secret_filter as sf
import engine.project_utils as pu
from core.i18n import t, tc
from core.prompts import carregar_prompt

CHAVE_CONFIG = "contexto_por_conexoes"
ARQUIVO_ULTIMO = "ultimo_contexto.md"
CHARS_POR_TOKEN = 3.5
TAMANHO_RESUMO = 300            # caracteres
MIN_NOME = 4                    # nomes menores ("Rio") não contam como citação sem [[link]]
MAX_ARQUIVOS_POR_TAG = 8
RESULTADOS_BUSCA = 8

_WIKILINK = re.compile(r"(?<!!)\[\[([^\]\n]+)\]\]")
_TAG_NO_TEXTO = re.compile(r"(?<![\w#&/\[(])#([A-Za-zÀ-ÿ][\w/\-À-ÿ]*)")
_PALAVRA = re.compile(r"[a-z0-9]{3,}")
_VAZIAS = set("""
que com por uma uns dos das nos nas aos sao foi era tem ser ter vai sua seu ele ela eles elas nao sim mas meu
minha oi ola the and are was you who how why can our its his her not but for all any one get has had did
para como mais esse essa este esta isso isto aquele aquela sobre entre quando onde quem qual quais porque pode
podem deve devem seria fazer tenho temos voce voces nosso nossa seus suas dele dela deles delas muito muita
todos todas tudo cada ainda depois antes agora tambem apenas alguma algum foram sendo estao estava
that this these those with from what when where which who whom whose have has does could would should about into
your their there them they then than some very also just only will been were being more most each
""".split())

_lock = threading.Lock()
_cache = {}


@dataclass
class Foco:
    """De onde a chamada parte. 'arquivos' já estão no pedido (não vão de novo), a menos que no_pedido=False."""
    arquivos: list = field(default_factory=list)
    texto: str = ""                                  # objetivo, pergunta, anotações: os nomes citados são o nível 1
    historico: str = ""                              # conversa anterior: os citados vão, mas não abrem o nível 2
    referencias: list = field(default_factory=list)  # escolhidas na Requisição
    no_pedido: bool = True


def ligado() -> bool:
    return bool(cfg.obter(CHAVE_CONFIG, True))


def foco_do_personagem(nome: str, texto: str = "", historico: str = "") -> Foco:
    """O foco das conversas com um personagem: o arquivo dele (se houver) vai inteiro, com o que se liga a ele."""
    arquivo = mundo().resolver(nome or "")
    return Foco(arquivos=[arquivo] if arquivo else [], texto=f"{nome}\n{texto}", historico=historico, no_pedido=False)


def para_a_chamada(foco, is_dm: bool = True) -> str:
    """O contexto por conexões para o ask_ai, ou "" para usar o mundo inteiro (desligado, sem foco ou com erro)."""
    if foco is None or not ligado():
        return ""
    try:
        return montar(foco, is_dm)
    except Exception as e:                     # o filtro nunca impede uma geração
        ev.log(t("contexto.log_erro", erro=e))
        return ""


def foco_do_arquivo(arquivo, objetivo: str = "", requisicao=None) -> Foco:
    """O foco das chamadas que trabalham num arquivo (melhorar, aventura, ficha, conselho...)."""
    textos = [objetivo or ""]
    if requisicao:
        textos += [requisicao.objetivo or "", requisicao.diretrizes_extras or ""]
    return Foco(arquivos=[arquivo], texto="\n".join(textos), referencias=list(requisicao.referencias) if requisicao else [])


# ----------------------------------------------------------------------
# MAPA DO MUNDO (nomes, ligações, tags e palavras), guardado até algum arquivo mudar
# ----------------------------------------------------------------------
class Mundo:
    def __init__(self, is_dm: bool, termos):
        self.raiz = Path(pu.CAMINHO_PROJETO)
        self.pastas, self.visiveis = pu.listar_itens_visiveis(is_dm=is_dm, termos_secretos=termos)
        self.textos = dict(pu.documentos_do_contexto(is_dm=is_dm, termos_secretos=termos))
        self.nomes = {}                                   # nome normalizado -> arquivo (vale a maior versão _vNN)
        for arquivo in sorted(self.textos, key=_versao):
            self.nomes[pu.normalizar_nome(arquivo.stem)] = arquivo
        for arquivo, texto in self.textos.items():
            for apelido in propriedades.apelidos(texto):
                self.nomes.setdefault(pu.normalizar_nome(apelido), arquivo)
        self.nomes.pop("", None)
        longos = sorted((n for n in self.nomes if len(n) >= MIN_NOME), key=len, reverse=True)
        self._citacao = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, longos)) + r")(?!\w)") if longos else None
        self.cita = {a: self.links(texto) - {a} for a, texto in self.textos.items()}
        self.tags = {}
        for arquivo, texto in self.textos.items():
            for tag in _tags(texto):
                self.tags.setdefault(tag, set()).add(arquivo)
        self._frequencias = None

    def resolver(self, link: str):
        """O arquivo de um [[link]]: pelo nome, pelo apelido ou por um nome completo dentro dele
        ([[Príncipe Edric Valmor]] acha Edric Valmor; [[Ponte]] não vira Serraria da Ponte)."""
        alvo = link.split("|")[0].split("#")[0].strip().replace("\\", "/").rstrip("/").split("/")[-1]
        normal = pu.normalizar_nome(alvo)
        if normal in self.nomes:
            return self.nomes[normal]
        achado = self._citacao.search(normal) if self._citacao and normal else None
        return self.nomes[achado.group(0)] if achado else None

    def links(self, texto: str) -> set:
        return {a for a in (self.resolver(m.group(1)) for m in _WIKILINK.finditer(texto or "")) if a}

    def citados(self, texto: str) -> set:
        """Arquivos citados num texto por [[link]] ou pelo nome (ou apelido) completo."""
        achados = self.links(texto)
        if self._citacao and texto:
            achados |= {self.nomes[m.group(0)] for m in self._citacao.finditer(pu.normalizar_nome(texto))}
        return achados

    def pastas_citadas(self, texto: str) -> set:
        """Arquivos das pastas citadas pelo nome ("quais são as lojas?" -> pasta Lojas)."""
        normal = f" {re.sub(r'[^a-z0-9]+', ' ', pu.normalizar_nome(texto or ''))} "
        citadas = {p for p in self.pastas if len(p.name) >= MIN_NOME
                   and f" {pu.normalizar_nome(p.name)} " in normal}
        return {a for a in self.textos if a.parent in citadas}

    def buscar(self, texto: str, limite: int = RESULTADOS_BUSCA) -> list:
        """Os arquivos que mais falam das palavras do texto (BM25: palavras raras no mundo pesam mais)."""
        if self._frequencias is None:
            self._frequencias = {a: Counter(_palavras(f"{a.stem} {a.parent.name} {resumo(x)} " * 2 + x))
                                 for a, x in self.textos.items()}      # nome, pasta e resumo dizem do que o arquivo trata
        total = len(self._frequencias)
        if not total:
            return []
        media = sum(sum(f.values()) for f in self._frequencias.values()) / total or 1
        pontos = Counter()
        for palavra in set(_palavras(texto)):
            com = [a for a, f in self._frequencias.items() if palavra in f]
            if not com:
                continue
            peso = math.log(1 + (total - len(com) + 0.5) / (len(com) + 0.5))
            for a in com:
                f = self._frequencias[a]
                pontos[a] += peso * f[palavra] * 2.2 / (f[palavra] + 1.2 * (0.25 + 0.75 * sum(f.values()) / media))
        return [a for a, _ in pontos.most_common(limite)]


def _versao(arquivo: Path) -> int:
    achado = re.search(r"_v(\d+)$", arquivo.stem, re.IGNORECASE)
    return int(achado.group(1)) if achado else 0


def _palavras(texto: str) -> list:
    """Palavras com 3 letras ou mais, sem acento e sem o plural (lojas = loja)."""
    return [p.rstrip("s") for p in _PALAVRA.findall(pu.normalizar_nome(texto or "")) if p not in _VAZIAS]


def _tags(texto: str) -> set:
    linhas, corpo = propriedades.separar(texto)
    tags = {v.lower().lstrip("#") for v in propriedades.lista(texto, "tags")} if linhas else set()
    tags |= {m.group(1).lower() for m in _TAG_NO_TEXTO.finditer(corpo)}
    return tags - set(propriedades.VALORES_SEGREDO + propriedades.VALORES_RASCUNHO)


def mundo(is_dm: bool = True) -> Mundo:
    import engine.documento as documento
    termos = None if is_dm else sf.obter_termos_secretos_configurados()
    chave = (str(pu.CAMINHO_PROJETO), documento.assinatura_projeto(), tuple(termos or ()))
    with _lock:
        guardado = _cache.get(is_dm)
        if not guardado or guardado[0] != chave:
            guardado = (chave, Mundo(is_dm, termos))
            _cache[is_dm] = guardado
        return guardado[1]


# ----------------------------------------------------------------------
# ESCOLHA
# ----------------------------------------------------------------------
def _absoluto(caminho) -> Path:
    caminho = Path(caminho)
    return (caminho if caminho.is_absolute() else Path(pu.CAMINHO_PROJETO) / caminho).resolve()


def basicos(m: Mundo) -> set:
    nome_projeto = pu.normalizar_nome(pu.PASTA_PROJETO or "")
    return {a for a, texto in m.textos.items() if propriedades.sempre_no_contexto(texto)
            or (a.parent == m.raiz and pu.normalizar_nome(a.stem) == nome_projeto)}


def selecionar(foco: Foco, is_dm: bool = True) -> dict:
    """{arquivo: motivo} dos que vão inteiros, na ordem de importância. Vazio se o foco não levou a nada."""
    m = mundo(is_dm)
    reais = {a.resolve(): a for a in m.textos}
    partida = [_absoluto(a) for a in foco.arquivos]
    origem = {reais[a] for a in partida if a in reais}

    texto = foco.texto or ""
    if is_dm:                       # o arquivo de partida pode ser rascunho (fora do mundo): vale o texto do disco
        texto += "\n" + "\n".join(pu.ler_markdown(a) or "" for a in partida if a.is_file())
    citados = m.citados(texto) | {reais[a] for a in map(_absoluto, foco.referencias) if a in reais}
    citados -= origem
    citam = {a for a, alvos in m.cita.items() if alvos & origem}
    # Um arquivo com ligações já diz do que precisa; sem elas (arquivo novo) ou numa conversa, procura pelo assunto
    procurar = not (partida and foco.no_pedido) or not (citados or citam)
    da_pergunta = m.pastas_citadas(foco.texto) | set(m.buscar(foco.texto)) if procurar else set()
    da_conversa = m.citados(foco.historico)

    pastas = {a.parent for a in partida} - {m.raiz.resolve()}
    etapas = [
        ("partida", set() if foco.no_pedido else origem),
        ("basico", basicos(m)),
        ("citado", citados),
        ("cita", citam),
        ("tag", {a for grupo in m.tags.values() if len(grupo) <= MAX_ARQUIVOS_POR_TAG and grupo & origem for a in grupo}),
        ("pasta", {a for a in m.textos if a.resolve().parent in pastas}),
        ("busca", da_pergunta),
        ("conversa", da_conversa),
        ("nivel2", {b for a in citados for b in m.cita[a]}),
    ]
    escolhidos = {}
    for motivo, arquivos in etapas:
        for a in sorted(arquivos - (origem if foco.no_pedido else set())):
            escolhidos.setdefault(a, motivo)
    achou = set(escolhidos.values()) - {"basico", "partida"}      # nada levou a lugar nenhum: vai o mundo inteiro
    return escolhidos if achou else {}


# ----------------------------------------------------------------------
# TEXTO ENVIADO
# ----------------------------------------------------------------------
def resumo(texto: str) -> str:
    """O primeiro parágrafo de verdade do arquivo (sem títulos, tabelas e imagens), cortado numa palavra."""
    linhas = [l.strip() for l in propriedades.corpo_limpo(texto).splitlines()]
    paragrafos = "\n".join("" if l.startswith(("#", "|", "![", "---", "```", "<")) else l.lstrip("> ") for l in linhas).split("\n\n")
    limpos = [" ".join(p.split()) for p in paragrafos]
    escolhido = next((p for p in limpos if len(p) >= 40), " ".join(p for p in limpos if p))
    if len(escolhido) <= TAMANHO_RESUMO:
        return escolhido
    return escolhido[:TAMANHO_RESUMO].rsplit(" ", 1)[0] + "…"


def montar(foco: Foco, is_dm: bool = True) -> str:
    """O contexto desta chamada, ou "" quando ela deve receber o mundo inteiro (o foco não levou a nada)."""
    escolhidos = selecionar(foco, is_dm)
    if not escolhidos:
        ev.log(t("contexto.log_mundo_inteiro"))
        return ""
    m = mundo(is_dm)
    no_pedido = {_absoluto(a) for a in foco.arquivos} if foco.no_pedido else set()
    relativo = lambda a: a.relative_to(m.raiz).as_posix()

    inteiros = "\n".join(pu.formatar_bloco_contexto(relativo(a), m.textos[a]) for a in escolhidos)
    indice, resumidos = [f"[DIR] {relativo(p)}" for p in m.pastas], 0
    for a in m.visiveis:
        nota = ""
        if a.resolve() in no_pedido:
            nota = tc("contexto.no_pedido")
        elif a in escolhidos:
            nota = tc("contexto.inteiro")
        elif a in m.textos:
            nota, resumidos = resumo(m.textos[a]), resumidos + 1
        indice.append(f"- {relativo(a)}" + (f": {nota}" if nota else ""))
    texto = carregar_prompt("contexto_mundo", arquivos=inteiros.strip(), indice="\n".join(indice))

    completo = sum(len(x) for x in m.textos.values()) or 1
    ev.log(t("contexto.log_enviado", inteiros=len(escolhidos), resumos=resumidos,
             tokens=f"{len(texto) / CHARS_POR_TOKEN:,.0f}".replace(",", "."), pct=f"{min(1, len(texto) / completo):.0%}"))
    _registrar(escolhidos, relativo, texto)
    return texto


def _registrar(escolhidos: dict, relativo, texto: str):
    """Guarda em logs/ o que foi enviado na última chamada e por quê (para o Mestre conferir)."""
    linhas = [f"# {t('contexto.registro_titulo')}", "", pu.currentdate(), ""]
    linhas += [f"- {relativo(a)}: {t(f'contexto.motivo.{motivo}')}" for a, motivo in escolhidos.items()]
    try:
        pu.log_path(ARQUIVO_ULTIMO).write_text("\n".join(linhas) + "\n\n---\n\n" + texto, encoding="utf-8")
    except OSError:
        pass
