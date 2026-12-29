"""Avisos oficiais que valem para Itacoatiara: Defesa Civil (Idap), INMET e Marinha.

Quem manda no tempo do aviso e o emissor: entra no inicio e sai no fim que ele informou.
Se uma fonte falhar, os avisos dela que ja valiam continuam ate o fim da validade.
"""
import csv, datetime as dt, html, io, re
import xml.etree.ElementTree as ET
from .comum import UTC, FonteFalhou, hora, iso, sem_acento

NITEROI = "3303302"
IDAP = "https://idapfile.mdr.gov.br/idap/api/rss/cap"
INMET = "https://apiprevmet3.inmet.gov.br/avisos/ativos"
MARINHA = "https://www.marinha.mil.br/chm/dados-do-smm-avisos-de-mau-tempo/avisos-de-mau-tempo"
CAP, ATOM = "{urn:oasis:names:tc:emergency:cap:1.2}", "{http://www.w3.org/2005/Atom}"
ROTULO = {1: "Atenção", 2: "Alerta", 3: "Alerta máximo"}
SEVERIDADE = {"minor": 1, "moderate": 1, "severe": 2, "extreme": 3}
GRAU = {"perigo potencial": 1, "perigo": 2, "grande perigo": 3}
NIVEL_CALOR = {2: 1, 3: 2, 4: 3}
DC, DCN, IN, MB = "Defesa Civil de Niterói", "Defesa Civil", "INMET", "Marinha do Brasil"
TIPOS = [("calor", r"\bcalor\b"), ("ressaca", r"ressaca"), ("chuva", r"chuva|tempestade|temporal|granizo|alagament|inunda|desliza|raios"),
         ("vento", r"vento|vendaval|rajada|ciclone"), ("umidade", r"umidade"), ("frio", r"frio|declinio de temperatura|geada")]


def tipo_de(texto):
    t = sem_acento(texto)
    return next((n for n, r in TIPOS if re.search(r, t)), "outro")


def le_idap(arq):
    """Decide pelo TEXTO, nao pelo campo event: a Defesa Civil ja mandou baixa umidade marcada como CHUVAS INTENSAS."""
    saida, cancelados, entradas = [], set(), 0
    for _, e in ET.iterparse(arq, events=("end",)):
        if e.tag != ATOM + "entry":
            continue
        entradas += 1
        a = e.find(".//" + CAP + "alert")
        if a is not None:
            g = lambda n: (a.findtext(".//" + CAP + n) or "").strip()
            geo = {(v.text or "").strip() for v in a.iterfind(".//" + CAP + "geocode/" + CAP + "value")}
            if NITEROI in geo and g("status") == "Actual":
                if g("msgType") in ("Cancel", "Update"):
                    cancelados.update(p for p in re.split(r"[\s,]+", g("references")) if p)
                if g("msgType") != "Cancel" and g("expires"):
                    tit = re.sub(r"^Defesa Civil:\s*(Niteroi:\s*)?", "", g("headline"))
                    t = sem_acento(tit + " " + g("description"))
                    # o titulo diz do que e o aviso; o texto longo cita outros assuntos
                    tipo = tipo_de(tit)
                    if tipo == "outro":
                        tipo = tipo_de(g("description"))
                    nivel, est = None, re.search(r"estagio de (alerta maximo|alerta|atencao)", t)
                    if tipo == "calor":
                        m = re.search(r"nivel\s*(?:de calor\s*)?([1-4])", t)
                        nivel = int(m[1]) if m else None
                        grav = NIVEL_CALOR.get(nivel, 1 if nivel is None else 0)
                    elif est:
                        grav = {"atencao": 1, "alerta": 2, "alerta maximo": 3}[est[1]]
                    else:
                        grav = SEVERIDADE.get(g("severity").lower(), 1)
                    saida.append(dict(id="idap-" + g("identifier"), _id=g("identifier"), fonte=DC if "niteroi" in sem_acento(g("senderName")) else DCN,
                                      tipo=tipo, nivel=nivel, gravidade=grav, inicio=iso(g("onset") or g("sent")), fim=iso(g("expires")),
                                      emitido=iso(g("sent")), titulo=tit, texto=g("description"), orientacao=g("instruction"), url=None))
        e.clear()
    if not entradas:
        raise FonteFalhou("feed do Idap vazio: o formato pode ter mudado")
    bons = [x for x in saida if not any(x["_id"] in c for c in cancelados)]
    for x in bons:
        x.pop("_id")
    return bons


def le_inmet(dados):
    if "hoje" not in dados:
        raise FonteFalhou("resposta do INMET sem a chave 'hoje'")
    vistos, j = {}, lambda v: " ".join(v) if isinstance(v, list) else (v or "")
    for a in list(dados.get("hoje") or []) + list(dados.get("futuro") or []):
        if NITEROI not in re.findall(r"\d{7}", str(a.get("geocodes"))) or a.get("encerrado"):
            continue
        grau = GRAU.get(sem_acento(a.get("severidade")))
        if grau:
            vistos[a["id"]] = dict(id="inmet-%s" % a["id"], fonte=IN, tipo=tipo_de(a["descricao"]), nivel=None, gravidade=grau, inicio=iso(a["inicio"]),
                                   fim=iso(a["fim"]), emitido=None, titulo="%s: %s" % (a["descricao"], a["severidade"].lower()),
                                   texto=j(a.get("riscos")).strip(), orientacao=j(a.get("instrucoes")).strip(), url="https://avisos.inmet.gov.br/%s" % a["id"])
    return list(vistos.values())


# ---------- Marinha ----------
# lugares da costa, do sul para o norte. Niteroi fica entre o Rio e Marica.
COSTA = ["chui", "rio grande", "mostardas", "tramandai", "torres", "cabo de santa marta", "laguna", "imbituba", "florianopolis", "itajai", "sao francisco do sul",
         "paranagua", "cananeia", "iguape", "santos", "sao sebastiao", "ilhabela", "ubatuba", "paraty", "parati", "angra dos reis", "ilha grande", "mangaratiba",
         "marambaia", "rio de janeiro", "niteroi", "marica", "saquarema", "arraial do cabo", "cabo frio", "armacao dos buzios", "buzios", "macae", "cabo de sao tome",
         "campos dos goytacazes", "sao joao da barra", "itapemirim", "guarapari", "vitoria", "linhares", "conceicao da barra", "caravelas", "abrolhos", "porto seguro",
         "ilheus", "salvador", "aracaju", "maceio", "recife", "joao pessoa", "natal", "touros", "fortaleza", "sao luis", "belem", "oiapoque"]
AQUI = COSTA.index("niteroi")
MESES = dict(jan=1, fev=2, mar=3, abr=4, mai=5, jun=6, jul=7, ago=8, set=9, out=10, nov=11, dez=12)


def cobre_niteroi(texto):
    """True, False ou None (nao deu para saber)."""
    t = sem_acento(texto)
    if re.search(r"\barea charlie\b", t):                                  # faixa costeira de Santa Marta a Cabo Frio
        return True
    pol = [(-(int(a) + int(b or 0) / 60), -(int(c) + int(d or 0) / 60)) for a, b, c, d in re.findall(r"\b(\d{2})(\d{2})?s\s*(\d{3})(\d{2})?w", t)]
    if len(pol) >= 3:                                                      # area no mar: Itacoatiara esta dentro do poligono?
        y, x, dentro = -23.0, -43.03, False
        for (y1, x1), (y2, x2) in zip(pol, pol[1:] + pol[:1]):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                dentro = not dentro
        return dentro
    achados = sorted((m.start(), COSTA.index(c)) for c in COSTA for m in [re.search(r"\b" + c + r"\b", t)] if m)
    if len(achados) >= 2:
        a, b = sorted((achados[0][1], achados[1][1]))
        return a <= AQUI <= b
    if len(achados) == 1:
        return True if achados[0][1] in (AQUI, COSTA.index("rio de janeiro")) else None
    return False if re.search(r"area (alfa|bravo|delta|echo|eco|foxtrot|golf|hotel|november)\b", t) else None


def _z(txt, emissao):
    """'290000Z' (dia, hora, minuto em UTC) para data completa, perto da emissao."""
    d, h, m = int(txt[:2]), int(txt[2:4]), int(txt[4:6])
    for salto in (0, 1, -1):
        mes = emissao.month - 1 + salto
        try:
            q = dt.datetime(emissao.year + mes // 12, mes % 12 + 1, d, h % 24, m, tzinfo=UTC) + dt.timedelta(days=h // 24)
        except ValueError:
            continue
        if dt.timedelta(days=-3) <= q - emissao <= dt.timedelta(days=12):
            return q
    raise FonteFalhou("data estranha no aviso da Marinha: " + txt)


def le_marinha(pagina):
    t = html.unescape(re.sub(r"<[^>]+>", "\n", re.sub(r"(?is)<(script|style).*?</\1>", " ", pagina)))
    s = re.sub(r"\s+", " ", t)
    n = sem_acento(s).upper()
    if "VERIFICACAO DE SEGURANCA" in n or "JUST A MOMENT" in n:
        raise FonteFalhou("o site da Marinha pediu verificacao contra robos")
    partes = re.split(r"(?=AVISO\s+N[Rº°O]*\.?\s*\d+/\d{4})", s, flags=re.I)[1:]
    if not partes:
        if re.search(r"NAO HA AVISO|SEM AVISO|NENHUM AVISO", n):
            return []
        raise FonteFalhou("pagina da Marinha sem nenhum aviso: o formato pode ter mudado")
    saida, vistos = [], set()
    for p in partes:
        num = re.match(r"AVISO\s+N[Rº°O]*\.?\s*(\d+/\d{4})", p, re.I)[1]
        u = sem_acento(p).upper()
        em = re.search(r"EMITIDO\s+AS\s+(\d{2})(\d{2})Z?\D+(\d{1,2})/([A-Z]{3})/(\d{4})", u)
        fim = re.search(r"VALIDO\s+ATE\s+(\d{6})\s*Z", u)
        if num in vistos or not em or not fim:
            continue
        vistos.add(num)
        cabe = re.split(r"EMITIDO", u)[0]
        tipo = "ressaca" if "RESSACA" in cabe else "vento" if "VENTO" in cabe else "mar" if "MAR" in cabe else "outro"
        k = re.search(r"V[ÁAáa]LIDO\s+AT[ÉEée]\s+\d{6}\s*Z", p)              # depois disso vem a versao em ingles
        corpo = p[re.search(r"EMITID", p, re.I).start():k.end() if k else 900]
        aqui = cobre_niteroi(re.sub(r"^.*?/\d{4}", "", corpo, count=1))
        if aqui is False or (aqui is None and tipo != "ressaca"):           # ressaca em trecho que nao entendi: mostra, por seguranca
            continue
        emis = dt.datetime(int(em[5]), MESES[em[4].lower()], int(em[3]), int(em[1]), int(em[2]), tzinfo=UTC)
        ini = re.search(r"A PARTIR DE\s+(\d{6})\s*Z", u)
        on = re.search(r"ONDAS? DE ([A-Z/]+)[^.]*?(\d(?:[.,]\d)?)\s*(?:/|A)\s*(\d(?:[.,]\d)?)\s*M", u)
        saida.append(dict(id="marinha-" + num.replace("/", "-"), fonte=MB, tipo=tipo, nivel=None, gravidade=2 if tipo == "ressaca" else 1,
                          inicio=iso(_z(ini[1], emis) if ini else emis), fim=iso(_z(fim[1], emis)), emitido=iso(emis),
                          titulo="Aviso de " + re.sub(r"^.*?AVISO DE ", "", cabe).strip().lower() if "AVISO DE " in cabe else "Aviso de mau tempo",
                          texto=corpo.strip(), orientacao="", url=MARINHA, a_conferir=aqui is None or None,
                          ondas=dict(de=on[1], min=float(on[2].replace(",", ".")), max=float(on[3].replace(",", "."))) if on else None))
    return saida


# ---------- junta, ordena e arquiva ----------
def monta(agora, lidos, anterior):
    """lidos: {fonte: lista ou None se falhou ou se nao foi consultada nesta rodada}."""
    antes, avisos = anterior or [], []
    for fontes, lista in lidos:
        avisos += lista if lista is not None else [a for a in antes if a["fonte"] in fontes]
    avisos = [a for a in avisos if hora(a["fim"]) > agora and a["gravidade"] > 0]
    # a Defesa Civil reemite o mesmo assunto no mesmo dia: fica so o mais novo entre os que ja comecaram
    novo = {}
    for a in sorted((a for a in avisos if a["fonte"] == DC and hora(a["inicio"]) <= agora), key=lambda a: a["emitido"]):
        novo[a["tipo"]] = a["id"]
    avisos = [a for a in avisos if not (a["fonte"] == DC and hora(a["inicio"]) <= agora and novo[a["tipo"]] != a["id"])]
    ordem = {DC: 0, MB: 1, DCN: 2, IN: 3}
    avisos.sort(key=lambda a: (hora(a["inicio"]) > agora, -a["gravidade"], ordem.get(a["fonte"], 9), a["inicio"]))
    return [limpa(dict(a, rotulo=ROTULO[a["gravidade"]])) for a in avisos]


def limpa(a):
    """Tamanho e link dentro do que a HostGator aceita. Um aviso estranho nao pode travar o site inteiro."""
    u = a.get("url")
    corta = lambda t, n: re.sub(r"\s+", " ", str(t or "")).strip()[:n]
    return dict(a, titulo=corta(a["titulo"], 300), texto=corta(a["texto"], 3000), orientacao=corta(a["orientacao"], 1500), fonte=corta(a["fonte"], 60),
                url=u if isinstance(u, str) and re.match(r"https://[a-z0-9.-]+\.(gov|mil)\.br/", u) and len(u) < 300 else None)


def arquiva(arquivo, avisos, agora):
    """Guarda para sempre todo aviso que ja valeu aqui. Atualiza o fim se o emissor mudou."""
    A = {a["id"]: a for a in arquivo or []}
    for a in avisos:
        if hora(a["inicio"]) <= agora:
            A[a["id"]] = {k: a[k] for k in ("id", "fonte", "tipo", "gravidade", "rotulo", "inicio", "fim", "titulo", "texto", "url")}
    return sorted(A.values(), key=lambda a: a["inicio"], reverse=True)


def em_csv(arquivo):
    s = io.StringIO()
    w = csv.writer(s, delimiter=";")
    w.writerow(["inicio", "fim", "fonte", "tipo", "nivel", "titulo", "texto"])
    for a in arquivo:
        # texto que comeca com = + - @ vira formula no Excel: recebe um apostrofo na frente
        w.writerow([re.sub(r"^([=+\-@])", r"'\1", re.sub(r"\s+", " ", str(a[k] or ""))) for k in ("inicio", "fim", "fonte", "tipo", "rotulo", "titulo", "texto")])
    return "\ufeff" + s.getvalue()
