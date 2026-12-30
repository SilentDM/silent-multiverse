"""
As pessoas de uma loja (donos e ajudantes) como NPCs separados para o Silent Module.

Uma loja do projeto guarda o dono e a equipe dentro do próprio arquivo, em seções como "## 👤 O Dono" e
"## 👥 Ajudantes / Equipe". Aqui cada pessoa vira uma entrada própria ("Lojas/Forja.md#Borin"), para o Mestre
criar a ficha de todos os vendedores de uma vez. Sem dependências: só texto.
"""
import re

SEPARADOR = "#"
# Títulos de seção que guardam pessoas (dono, dona, donos, ajudantes, equipe...), em português e inglês
_TITULO_PESSOAS = re.compile(
    r"\b(donos?|donas?|propriet[aá]ri[oa]s?|ajudantes?|equipe|funcion[aá]ri[oa]s?|owners?|staff|helpers?|employees?)\b",
    re.IGNORECASE)
_LINHA_NOME = re.compile(r"^\s*[*-]\s*\*\*(nome|name)\b[^:]*:\*\*\s*(.+)$", re.IGNORECASE)


def separar(arquivo: str):
    """("Lojas/Forja.md", "Borin") para "Lojas/Forja.md#Borin"; (arquivo, None) quando não é uma pessoa."""
    base, sep, pessoa = (arquivo or "").rpartition(SEPARADOR)
    if sep and base.lower().endswith(".md") and pessoa.strip():
        return base, pessoa.strip()
    return arquivo, None


def juntar(arquivo: str, pessoa: str) -> str:
    return f"{arquivo}{SEPARADOR}{pessoa}"


def limpar_nome(texto: str, cortar_na_virgula: bool = False) -> str:
    """Nome legível a partir de um título ou da linha "Nome e Raça": sem [[links]], negrito nem (parênteses)."""
    nome = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", r"\2", texto or "")
    nome = re.sub(r"\[\[([^\]]+)\]\]", r"\1", nome)
    nome = re.sub(r"\([^)]*\)", "", nome)
    nome = re.split(r"\s[–—-]\s", nome)[0]                    # "Tallon Grisp – O Patriota Aposentado"
    nome = nome.replace("*", "").replace("_", " ").replace("🤫", "")
    if cortar_na_virgula:
        nome = nome.split(",")[0]
    nome = re.sub(r"\s+", " ", nome).strip(" .:;-–—")
    return nome


def _secoes(texto: str):
    """[(título da seção ##, linhas)] do arquivo, sem a parte antes do primeiro ##."""
    secoes, atual = [], None
    for linha in (texto or "").splitlines():
        if re.match(r"^##\s+[^#]", linha):
            atual = (linha[2:].strip(), [])
            secoes.append(atual)
        elif atual is not None:
            atual[1].append(linha)
    return secoes


def pessoas(texto: str) -> list:
    """
    [{"nome", "texto"}] das pessoas da loja, na ordem do arquivo.
    Cada "### Nome" numa seção de pessoas é uma pessoa; uma seção sem ### (comum no dono) usa a linha
    "**Nome e Raça/Gênero:**" como nome e a seção inteira como texto.
    """
    achadas, vistos = [], set()

    def guardar(nome, linhas):
        chave = nome.lower()
        if nome and chave not in vistos:
            vistos.add(chave)
            achadas.append({"nome": nome, "texto": "\n".join(linhas).strip()})

    for titulo, linhas in _secoes(texto):
        if not _TITULO_PESSOAS.search(titulo):
            continue
        blocos, atual = [], None
        for linha in linhas:
            if re.match(r"^###\s+", linha):
                atual = (linha[3:].strip(), [linha])
                blocos.append(atual)
            elif atual is not None:
                atual[1].append(linha)
        if blocos:
            for cabecalho, corpo in blocos:
                guardar(limpar_nome(cabecalho), corpo)
            continue
        for linha in linhas:
            achado = _LINHA_NOME.match(linha)
            if achado:
                guardar(limpar_nome(achado.group(2), cortar_na_virgula=True), linhas)
                break
    return achadas


def texto_da_pessoa(texto: str, nome: str):
    """O trecho do arquivo sobre essa pessoa (ou None se ela não está mais na loja)."""
    alvo = (nome or "").strip().lower()
    for pessoa in pessoas(texto):
        if pessoa["nome"].lower() == alvo:
            return pessoa["texto"]
    return None
