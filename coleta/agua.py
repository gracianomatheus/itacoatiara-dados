"""Qualidade da agua: boletim de Niteroi do INEA, em PDF de texto. Le os dois pontos de Itacoatiara.

O INEA costuma recusar servidor de fora do Brasil. Por isso ha dois caminhos:
1. direto no site do INEA;
2. pela copia que a rotina da HostGator deixa em /dados/inea-niteroi.json (mesmo PDF, sem mudanca).
Se o boletim vier diferente do esperado, nada muda: vale a ultima leitura boa ate vencer.
"""
import base64, binascii, datetime as dt, re, zlib
from .comum import BRT, FonteFalhou, baixa, baixa_json, sem_acento

PAGINA = "https://www.inea.rj.gov.br/niteroi/"
COPIA = "https://itacoatiara.niteroi.br/dados/inea-niteroi.json"
PONTOS = {"IA001": "Rua das Azaléias", "IA000": "Rua das Papoulas"}
LINK = re.compile(r"https?://www\.inea\.rj\.gov\.br/wp-content/uploads/\d{4}/\d\d/Niteroi-(\d\d)-(\d\d)-(\d\d)[\w-]*\.pdf", re.I)
MESES = "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split()


def data_do_link(url):
    m = LINK.fullmatch(url or "")
    if not m:
        raise FonteFalhou("link do boletim fora do padrao")
    d, mes, a = map(int, m.groups())
    try:
        return dt.date(2000 + a, mes, d)
    except ValueError:
        raise FonteFalhou("data impossivel no link do boletim")


def acha_link(html):
    L = [m.group(0) for m in LINK.finditer(html)]
    if not L:
        raise FonteFalhou("a pagina do INEA nao traz o boletim de Niteroi")
    return max(L, key=data_do_link).replace("http://", "https://")


def _textos(pdf):
    """[(x, y, texto)] de cada bloco de texto do PDF."""
    if not pdf.startswith(b"%PDF-"):
        raise FonteFalhou("o boletim nao e um PDF")
    fora = []
    for m in re.finditer(rb"/Length (\d+)[^>]*>>\s*stream\r?\n", pdf):
        try:
            t = zlib.decompressobj().decompress(pdf[m.end():m.end() + int(m.group(1))], 3_000_000).decode("cp1252", "replace")
        except zlib.error:
            continue
        for b in re.findall(r"\bBT\b(.*?)\bET\b", t, re.S):
            p = re.search(r"([\d.-]+) ([\d.-]+) Tm", b)
            s = "".join(re.findall(r"\(((?:\\.|[^\\()])*)\)", b)).strip()
            if p and s:
                fora.append((float(p.group(1)), float(p.group(2)), s))
    return fora


def le(pdf, url, agora):
    T, d = _textos(pdf), data_do_link(url)
    hoje = agora.astimezone(BRT).date()
    if not dt.timedelta(0) <= hoje - d <= dt.timedelta(days=90):
        raise FonteFalhou("boletim com data fora do esperado: %s" % d)
    tit = next((sem_acento(s) for _, _, s in T if "boletim de balneab" in sem_acento(s)), "")
    m = re.search(r"(\d{1,2}) de ([a-z]+) de \d{4}", tit)                   # o ano do titulo ja saiu errado (2025 em set/2026): so dia e mes contam
    if m and (int(m.group(1)), m.group(2)) != (d.day, MESES[d.month - 1]):
        raise FonteFalhou("o titulo do boletim e o link tem datas diferentes")
    pontos = []
    for cod, rua in PONTOS.items():
        y = [b for _, b, s in T if s == cod]
        r = {sem_acento(s) for _, b, s in T if len(y) == 1 and abs(b - y[0]) < 4 and sem_acento(s) in ("propria", "impropria")}
        if len(r) != 1:                                                    # o PDF repete o resultado na linha: os dois tem que bater
            raise FonteFalhou("nao achei o resultado do ponto %s" % cod)
        pontos.append(dict(codigo=cod, local=rua, resultado=r.pop()))
    return dict(coleta=d.isoformat(), resultado="impropria" if any(p["resultado"] == "impropria" for p in pontos) else "propria", pontos=pontos, url=url, origem="boletim do INEA")


def coleta(agora, anterior=None):
    erros = []

    def direto():
        url = acha_link(baixa(PAGINA, espera=12).decode("utf-8", "replace"))
        return url, lambda: baixa(url, espera=20)

    def copia():
        j = baixa_json(COPIA, espera=12)
        return j["url"], lambda: base64.b64decode(j["pdf"], validate=True)
    for nome, caminho in (("INEA", direto), ("copia da HostGator", copia)):
        try:
            url, pega = caminho()
            if anterior and anterior.get("url") == url:
                return anterior
            novo = le(pega(), url, agora)
            if anterior and novo["coleta"] < anterior["coleta"]:
                return anterior
            return novo
        except (FonteFalhou, OSError, ValueError, KeyError, TypeError, binascii.Error) as e:
            erros.append("%s: %s" % (nome, str(e)[:80]))
    raise FonteFalhou("; ".join(erros))


def escolhe(lido, manual):
    """O boletim lido sozinho e o que voce digitou: vale o mais novo; no empate, o pior resultado."""
    try:
        dt.date.fromisoformat((manual or {}).get("coleta", ""))
    except (ValueError, TypeError):
        return lido
    if not lido or manual["coleta"] > lido["coleta"]:
        return manual
    if manual["coleta"] == lido["coleta"] and sem_acento(str(manual.get("resultado"))) == "impropria" != lido["resultado"]:
        return manual
    return lido
