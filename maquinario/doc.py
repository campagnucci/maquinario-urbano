"""Coletor do Diário Oficial da Cidade de São Paulo (DOC-SP), sistema epubli da Prefeitura.

Não há API pública: lemos a "edição online" do dia, uma página HTML com todas as publicações.
- GET  md_epubli_controlador.php?acao=edicao_consultar&dta=DD/MM/AAAA   -> última edição do dia
- POST o mesmo endereço com hdnIdEdicao=<id>                             -> outra edição do dia (normal ou extra)
Cada publicação vem num <article class="publicacao">, precedida dos cabeçalhos de seção (h1.veiculoSecao),
órgão (h2.orgao) e unidade (h3.unidade). A página de um dia útil tem de 2 a 4 mil publicações (~60 MB).
"""

from __future__ import annotations

import html
import re
import urllib.parse
from datetime import date
from html.parser import HTMLParser

from .common import ErroColeta, agora_sp, dias, http_texto, log, normalizar

BASE = "https://diariooficial.prefeitura.sp.gov.br/md_epubli_controlador.php"
MAX_TEXTO = 8000

# Tipos de publicação que nunca interessam ao observatório e que, por terem texto padronizado
# (com nomes de sistemas, "processo eletrônico" etc.), passariam à toa pela peneira. Comparação sem acento e
# caixa, pelo começo do nome do tipo. Edite à vontade.
TIPOS_IGNORADOS = tuple(normalizar(t) for t in (
    "Férias", "Licença", "Adicionais", "Averbação", "Promoção/Progressão", "Movimentação de Pessoal",
    "Edital de Licenças Médicas", "Edital de Convocação para perícia médica", "Aposentadoria", "Pensão",
    "Abono", "Evolução Funcional", "Readaptação", "Exoneração", "Nomeação", "Designação", "Substituição",
    "Apostila", "Frequência", "Despacho de Edificações", "GeoInfra", "Despacho de Poda", "Auto de Infração",
    "Decisão Tributária", "Notificação Orientativa", "Intimação", "[TCM] Intimação", "SIMPROC",
    "Comunique-se", "Extrato de Termo de Doação", "Despacho deferido", "Despacho indeferido", "Despacho Documental",
    "Despacho Autorizatório-Ação Judicial", "Despacho - Torno sem Efeito", "Penalidade", "Notificação",
))

# Termos da peneira que, no Diário Oficial, aparecem quase sempre por acaso: "processo eletrônico" é o rodapé de
# todo documento do SEI, "vigilância" vem de vigilância sanitária ou de contratos de vigilantes, "internet" vem de
# "edital disponível na internet" e "banco de dados" do modelo de despacho disciplinar da GCM. Câmeras, conectividade
# e monitoramento continuam pegos por termos próprios (camera*, wi-fi, banda larga, videomonitoramento etc.).
TERMOS_IGNORADOS = {"processo eletronico", "vigilancia", "assinatura eletronica", "internet", "banco de dados"}


def ajustar_termos(termos: list[str]) -> list[str]:
    return [t for t in termos if normalizar(t) not in TERMOS_IGNORADOS]


def ignorado(tipo: str) -> bool:
    t = normalizar(tipo)
    return any(t.startswith(p) for p in TIPOS_IGNORADOS)


def _decodificar(corpo: bytes) -> str:
    try:
        return corpo.decode("utf-8")
    except UnicodeDecodeError:
        return corpo.decode("cp1252", errors="replace")


def baixar(dia: date, id_edicao: str | None = None) -> str:
    dta = dia.strftime("%d/%m/%Y")
    if id_edicao is None:
        corpo = http_texto(BASE, {"acao": "edicao_consultar", "dta": dta}, timeout=180)
    else:
        dados = {"hdnDtaEdicao": dta, "hdnTipoEdicao": "C", "hdnBolEdicaoGerada": "false", "hdnIdEdicao": id_edicao}
        corpo = http_texto(f"{BASE}?acao=edicao_consultar", dados=dados, timeout=180)
    return _decodificar(corpo)


_RX_SELECT = re.compile(r'<select id="selectEdicoes".*?</select>', re.S)
_RX_OPCAO = re.compile(r'<option value="(\d+)"([^>]*)>([^<]*)')
_RX_TITULO = re.compile(r'class="edicaotitulo">([^<]*)')


def edicoes(pagina: str) -> tuple[str | None, list[str]]:
    """Devolve (edição exibida, outras edições do mesmo dia)."""
    bloco = _RX_SELECT.search(pagina)
    if not bloco:
        return None, []
    atual, outras = None, []
    for valor, attrs, _ in _RX_OPCAO.findall(bloco.group(0)):
        if "selected" in attrs:
            atual = valor
        else:
            outras.append(valor)
    return atual, outras


def numero_edicao(pagina: str) -> str | None:
    m = _RX_TITULO.search(pagina)
    if not m:
        return None
    t = " ".join(html.unescape(m.group(1)).split())
    return None if t in ("", "-") else t


class _Leitor(HTMLParser):
    """Percorre a edição e monta uma lista de publicações com seus cabeçalhos."""

    CABECALHOS = {("h1", "veiculoSecao"): "secao", ("h2", "orgao"): "orgao", ("h3", "unidade"): "unidade"}
    BLOCOS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "table"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.publicacoes: list[dict] = []
        self.ctx = {"secao": None, "orgao": None, "unidade": None}
        self.pub: dict | None = None
        self.campo: str | None = None   # o que está sendo capturado agora
        self.tag_campo: str | None = None
        self.prof = 0                   # profundidade da tag do campo (tags iguais aninhadas)
        self.buf: list[str] = []

    def _abrir(self, campo: str, tag: str):
        self.campo, self.tag_campo, self.prof, self.buf = campo, tag, 1, []

    def _fechar(self):
        texto = "".join(self.buf)
        campo, self.campo, self.tag_campo = self.campo, None, None
        if campo in self.ctx:
            self.ctx[campo] = " ".join(texto.split()) or None
            if campo == "orgao":
                self.ctx["unidade"] = None
            elif campo == "secao":
                self.ctx["orgao"] = self.ctx["unidade"] = None
        elif self.pub is not None:
            if campo == "tipo":
                # "Despacho   |   Documento: 17023219" (o link do documento às vezes vem sem </a>)
                t = " ".join(texto.split())
                m = re.search(r"Documento:\s*(\d+)", t)
                self.pub["documento"] = m.group(1) if m else None
                self.pub["tipo"] = t.split("|")[0].strip() if "|" in t else re.sub(r"Documento:.*$", "", t).strip()
            elif campo == "conteudo":
                linhas = [" ".join(l.split()) for l in texto.splitlines()]
                self.pub["texto"] = "\n".join(l for l in linhas if l)

    def _guardar(self):
        if self.pub is not None:
            self.publicacoes.append(self.pub)
            self.pub = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.campo:
            if tag == self.tag_campo:
                self.prof += 1
            if self.campo == "tipo" and tag == "a" and self.pub is not None and not self.pub.get("url"):
                self.pub["url"] = a.get("href")
            elif tag in self.BLOCOS:
                self.buf.append("\n")
            return
        classes = (a.get("class") or "").split()
        if tag == "article" and "publicacao" in classes:
            self._guardar()
            self.pub = {**self.ctx, "tipo": "", "documento": None, "url": None, "texto": ""}
            return
        for (t, c), campo in self.CABECALHOS.items():
            if tag == t and c in classes:
                self._guardar()
                self._abrir(campo, tag)
                return
        if self.pub is not None:
            if tag == "h4" and "tipoDocumento" in classes:
                self._abrir("tipo", "h4")
            elif tag == "div" and "conteudo" in classes:
                self._abrir("conteudo", "div")

    def handle_startendtag(self, tag, attrs):
        if self.campo and tag in self.BLOCOS:
            self.buf.append("\n")

    def handle_endtag(self, tag):
        if self.campo:
            if tag == self.tag_campo:
                self.prof -= 1
                if self.prof == 0:
                    self._fechar()
            elif tag in self.BLOCOS:
                self.buf.append("\n")
            return
        if tag == "article":
            self._guardar()

    def handle_data(self, data):
        if self.campo:
            self.buf.append(data)

    def close(self):
        super().close()
        if self.campo:
            self._fechar()
        self._guardar()


def ler_publicacoes(pagina: str) -> list[dict]:
    inicio = pagina.find("diarioaberto-conteudo")
    leitor = _Leitor()
    leitor.feed(pagina[inicio:] if inicio >= 0 else pagina)
    leitor.close()
    return leitor.publicacoes


def _tipo_limpo(tipo: str) -> str:
    return (tipo or "").strip() or "Publicação"


_RX_ROTULO = re.compile(r"^(assunto|objeto|ementa|s[ií]ntese)[^:]{0,40}:\s*(.+)$", re.I)
_RX_GENERICA = re.compile(
    r"^(processo|sei\b|interessad|despacho\s*:?$|extrato|documento|n[uú]mero|dados d|s[ií]ntese|data\b|"
    r"[a-z]{2,6}/[a-z/]+$)", re.I)


def _titulo(texto: str, tipo: str) -> str:
    """Escolhe uma linha que diga do que se trata: 'Assunto:'/'Objeto:', ou a primeira linha não genérica."""
    linhas = [l.strip() for l in (texto or "").splitlines() if l.strip()]
    for rotulo in ("objeto", "ementa", "assunto", "s[ií]ntese"):
        for i, linha in enumerate(linhas[:20]):
            m = _RX_ROTULO.match(linha)
            if m and re.match(rotulo, m.group(1), re.I) and len(m.group(2)) >= 12:
                return m.group(2)[:300]
            if re.fullmatch(rf"{rotulo}[^:]{{0,40}}:?", linha, re.I) and i + 1 < len(linhas):
                return linhas[i + 1][:300]
    for linha in linhas[:15]:
        if len(linha) >= 25 and not _RX_GENERICA.match(linha):
            return linha[:300]
    return linhas[0][:300] if linhas else tipo


def para_item(pub: dict, dia: date, edicao: str | None) -> dict | None:
    doc = re.sub(r"\D", "", pub.get("documento") or "")
    if not doc:
        return None
    tipo = _tipo_limpo(pub.get("tipo"))
    texto = (pub.get("texto") or "").strip()
    orgao = pub.get("orgao")
    unidade = pub.get("unidade")
    return {
        "id": f"doc-{doc}",
        "fonte": "doc",
        "tipo": "ato",
        "subtipo": tipo,
        "referencia": f"{tipo} · doc. {doc} · {orgao or pub.get('secao') or 'DOC-SP'}",
        "titulo": _titulo(texto, tipo),
        "texto": texto[:MAX_TEXTO],
        "data": dia.isoformat(),
        "orgao_autor": orgao,
        "unidade": unidade,
        "secao": pub.get("secao"),
        "edicao": edicao,
        "documento": doc,
        "autores": [],
        "eventos": [],
        "status": "Publicado",
        "fase": None,
        "valor": None,
        "url_fonte": pub.get("url") or f"{BASE}?acao=edicao_consultar&dta={urllib.parse.quote(dia.strftime('%d/%m/%Y'))}",
        "url_pdf": None,
        "coletado_em": agora_sp().isoformat(timespec="seconds"),
    }


def coletar_dia(dia: date) -> list[dict]:
    pagina = baixar(dia)
    atual, outras = edicoes(pagina)
    paginas = [pagina]
    for id_ed in outras:
        try:
            paginas.append(baixar(dia, id_ed))
        except ErroColeta as e:
            log.warning("doc: edição %s de %s falhou: %s", id_ed, dia, e)
    itens: dict[str, dict] = {}
    total = ignorados = 0
    for pag in paginas:
        edicao = numero_edicao(pag)
        for pub in ler_publicacoes(pag):
            total += 1
            if ignorado(pub.get("tipo") or ""):
                ignorados += 1
                continue
            it = para_item(pub, dia, edicao)
            if it:
                itens[it["id"]] = it
    log.info("doc: %s, %d edição(ões), %d publicações, %d de tipos ignorados", dia, len(paginas), total, ignorados)
    return list(itens.values())


def coletar(inicio: date, fim: date) -> list[dict]:
    itens: dict[str, dict] = {}
    falhas = n = 0
    for dia in dias(inicio, fim):
        n += 1
        try:
            for it in coletar_dia(dia):
                itens[it["id"]] = it
        except ErroColeta as e:
            falhas += 1
            log.warning("doc: %s falhou: %s", dia, e)
            if "indisponível" in str(e):
                raise ErroColeta(f"doc: servidor indisponível ({e})") from e
    if n and falhas == n:
        raise ErroColeta("doc: todos os dias falharam")
    log.info("doc: %d publicações no período", len(itens))
    return list(itens.values())


def mesclar(antigo: dict | None, novo: dict) -> dict:
    """Publicação é imutável: mantém o que já existe (classificação e edições manuais)."""
    return antigo or novo
