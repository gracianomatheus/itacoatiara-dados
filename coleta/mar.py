"""Mar: quem mede, quem preve e quando o Open-Meteo entra.

O GATILHO (funcao mar_agora):
  1. boia da Ilha do Pai (SiMCosta CDRJ-1), leitura de ate 90 min  -> normal
  2. sem ela, o gatilho dispara: o Open-Meteo e chamado na mesma rodada. Enquanto isso:
       boia RJ-4 com leitura de ate 2 h  -> mostra a RJ-4, que e medicao de verdade
       senao Open-Meteo                  -> mostra como ESTIMATIVA, nunca como medicao
       senao NOAA para a hora atual, senao INPE
  3. a boia voltou, o site volta para ela na rodada seguinte.
Na previsao dos proximos dias: media da NOAA (WaveWatch III) com o ECMWF, cada um corrigido pela boia; se faltar ou envelhecer, Open-Meteo.
"""
import datetime as dt, os, urllib.parse, xml.etree.ElementTree as ET
from .comum import (BRT, UTC, LAT, LON, FonteFalhou, baixa, baixa_json, hora, iso, num, rumo)

SIMCOSTA = "https://simcosta.furg.br/api/intrans_data"
BOIAS = {
    "ilha-do-pai": dict(id=518, nome="boia da Ilha do Pai", curto="Ilha do Pai", sigla="CDRJ-1", lugar="Mar aberto em frente a Niterói, a uns 6 km da praia", altura="HM0", validade=90, congelada=12,
                        campos="HM0,Tavg,Avg_Wv_Dir_N,Hsig_sea,Tp_sea,Dp_sea,Hsig_swell,Tp_swell,Dp_swell"),
    "rj-4": dict(id=12, nome="boia RJ-4, perto de Copacabana", curto="Copacabana", sigla="RJ-4", lugar="Do outro lado da entrada da baía, perto de Copacabana", altura="Hsig", validade=120, congelada=8,
                 campos="Hsig,HM0,Tp,Avg_Wv_Dir_N,Avg_W_Tmp1,Avg_Wnd_Sp,Avg_Wnd_Dir_N,Avg_Wnd_Dir"),
}
OM_MAR = ("https://marine-api.open-meteo.com/v1/marine?latitude=-22.99&longitude=-43.03&cell_selection=sea&timeformat=unixtime"
          "&past_days=1&forecast_days=9&hourly=wave_height,wave_direction,wave_period,swell_wave_height,swell_wave_direction,"
          "swell_wave_period,wind_wave_height,wind_wave_direction,wind_wave_period,sea_surface_temperature,sea_level_height_msl")
INPE = "http://servicos.cptec.inpe.br/XML/cidade/3464/dia/0/ondas.xml"      # 3464 = Niteroi


# ---------- SiMCosta: medicao ----------
def busca_boia(chave, agora):
    b, t = BOIAS[chave], int(agora.timestamp())
    q = urllib.parse.urlencode(dict(boiaID=b["id"], type="json", time1=t - 49 * 3600, time2=t, params=b["campos"]), safe=",")
    k = os.environ.get("SIMCOSTA_CHAVE", "").strip()                       # obrigatoria a partir de janeiro de 2027
    return baixa_json(SIMCOSTA + "?" + q, cabecalhos={"x-api-key": k} if k else None)


def _leituras(chave, linhas, agora):
    b = BOIAS[chave]
    if not isinstance(linhas, list):
        raise FonteFalhou("resposta sem lista: %s" % str(linhas)[:120])
    boas = [l for l in linhas if num(l.get(b["altura"]), 0.05, 14) is not None]
    return sorted((l for l in boas if hora(l["timestamp"]) <= agora + dt.timedelta(minutes=10)), key=lambda l: l["timestamp"])


def _pronta(chave, u):
    b = BOIAS[chave]
    d = lambda c: num(u.get(c), 0, 360)
    parte = lambda h, t, r: None if num(u.get(h), 0.02, 14) is None else dict(
        altura=round(num(u[h], 0, 14), 2), periodo=num(u.get(t), 1, 30), direcao=d(r))
    vaga, swell = parte("Hsig_sea", "Tp_sea", "Dp_sea"), parte("Hsig_swell", "Tp_swell", "Dp_swell")
    maior = max([p for p in (vaga, swell) if p and p["periodo"]], key=lambda p: p["altura"], default=None)
    return dict(altura=round(num(u[b["altura"]], 0, 14), 2),
                periodo=(maior or {}).get("periodo") or num(u.get("Tp"), 1, 30) or num(u.get("Tavg"), 1, 30),
                direcao=d("Avg_Wv_Dir_N") if d("Avg_Wv_Dir_N") is not None else (maior or {}).get("direcao"),
                swell=swell, vaga=vaga, hora=iso(u["timestamp"]), tipo="medido", fonte=chave, fonte_txt=b["nome"] + " (SiMCosta)",
                temp_agua=num(u.get("Avg_W_Tmp1"), 8, 35),
                vento=None if num(u.get("Avg_Wnd_Sp"), 0, 60) is None else dict(
                    kmh=round(float(u["Avg_Wnd_Sp"]) * 3.6),
                    direcao=d("Avg_Wnd_Dir_N") if d("Avg_Wnd_Dir_N") is not None else d("Avg_Wnd_Dir")))


def le_boia(chave, linhas, agora):
    b = BOIAS[chave]
    boas = [l for l in _leituras(chave, linhas, agora) if agora - hora(l["timestamp"]) <= dt.timedelta(hours=6)]
    if not boas:
        raise FonteFalhou("sem leitura de altura nas ultimas 6 h")
    idade = (agora - hora(boas[-1]["timestamp"])).total_seconds() / 60
    if idade > b["validade"]:
        raise FonteFalhou("ultima leitura ha %d min" % idade)
    # sensor travado repete tudo igual; mar de verdade nunca repete altura, periodo e direcao por horas
    marca = lambda l: tuple(l.get(c) for c in b["campos"].split(","))
    fim = boas[-b["congelada"]:]
    if len(fim) == b["congelada"] and len({marca(l) for l in fim}) == 1:
        raise FonteFalhou("sensor travado: %d leituras iguais" % b["congelada"])
    return _pronta(chave, boas[-1])


def painel_da_boia(chave, linhas, agora):
    """Para a pagina Boias: ultima leitura, mesmo que antiga (com a hora dela), e a altura nas ultimas 48 h."""
    L = _leituras(chave, linhas, agora)
    if not L:
        return None
    por_hora = {}
    for l in L:
        t = hora(l["timestamp"]).timestamp()
        k = int(round(t / 3600) * 3600)
        if abs(t - k) <= 1500 and (k not in por_hora or abs(t - k) < por_hora[k][0]):
            por_hora[k] = (abs(t - k), round(num(l[BOIAS[chave]["altura"]], 0, 14), 2))
    serie = [[iso(dt.datetime.fromtimestamp(k, UTC)), v[1]] for k, v in sorted(por_hora.items()) if k >= agora.timestamp() - 48 * 3600 - 1800]
    return dict(_pronta(chave, L[-1]), chave=chave, serie=serie, **{k: BOIAS[chave][k] for k in ("curto", "sigla", "lugar")})


# ---------- Open-Meteo: reserva ----------
def le_open_meteo(j):
    h = j["hourly"]
    if len(h["time"]) < 48 or not any(v is not None for v in h["wave_height"]):
        raise FonteFalhou("Open-Meteo sem ondas")
    g = lambda k, i: (h.get(k) or [None] * len(h["time"]))[i]
    serie = []
    for i, t in enumerate(h["time"]):
        if num(g("wave_height", i), 0, 14) is None:
            continue
        p = lambda n: None if num(g(n + "_height", i), 0.02, 14) is None else dict(
            altura=round(g(n + "_height", i), 2), periodo=g(n + "_period", i), direcao=g(n + "_direction", i))
        serie.append(dict(t=t, altura=round(g("wave_height", i), 2), periodo=g("wave_period", i), direcao=g("wave_direction", i),
                          swell=p("swell_wave"), vaga=p("wind_wave"), vento_kmh=None, vento_dir=None,
                          temp_agua=num(g("sea_surface_temperature", i), 8, 35)))
    nivel = [(t, v) for t, v in zip(h["time"], h.get("sea_level_height_msl") or []) if v is not None]
    return dict(fonte="open-meteo", serie=serie, nivel=nivel)


# ---------- INPE: segunda opiniao ----------
def le_inpe(xml, agora):
    r = ET.fromstring(xml)
    if hora(dt.datetime.strptime(r.findtext("atualizacao"), "%d-%m-%Y")) < agora - dt.timedelta(days=2):
        raise FonteFalhou("previsao do INPE velha")
    saida = []
    for p in ("manha", "tarde", "noite"):
        e = r.find(p)
        a = None if e is None else num(e.findtext("altura"), 0, 14)
        if a is not None:
            q = dt.datetime.strptime(e.findtext("dia").replace("h Z", ""), "%d-%m-%Y %H").replace(tzinfo=UTC)
            saida.append(dict(t=int(q.timestamp()), altura=a, direcao_txt=e.findtext("direcao")))
    if not saida:
        raise FonteFalhou("INPE sem altura de onda")
    return saida


# ---------- escolha ----------
def da_serie(serie, agora, folga_h=2):
    """O ponto da previsao mais perto de agora, se houver um perto o bastante."""
    t = agora.timestamp()
    p = min(serie or [], key=lambda x: abs(x["t"] - t), default=None)
    return p if p and abs(p["t"] - t) <= folga_h * 3600 else None


def _estimado(p, fonte, txt):
    partes = [x for x in (p.get("swell"), p.get("vaga")) if x and x.get("periodo")]
    maior = max(partes, key=lambda x: x["altura"], default={})
    return dict(altura=p["altura"], periodo=maior.get("periodo") or p.get("periodo"), direcao=p.get("direcao"), swell=p.get("swell"),
                vaga=p.get("vaga"), hora=iso(dt.datetime.fromtimestamp(p["t"], UTC)), tipo="estimado", fonte=fonte, fonte_txt=txt,
                temp_agua=p.get("temp_agua"), vento=None)


def mar_agora(agora, ilha, rj4, chama_open_meteo, noaa, inpe):
    """ilha e rj4: leitura pronta ou None. chama_open_meteo: funcao, so usada se o gatilho disparar."""
    if ilha:
        return dict(ilha, reserva=False), None
    om = chama_open_meteo()                                                # <- GATILHO: a boia mais perto nao respondeu
    if rj4:
        return dict(rj4, reserva=True), om
    p = da_serie((om or {}).get("serie"), agora)
    if p:
        return dict(_estimado(p, "open-meteo", "modelo Open-Meteo"), reserva=True), om
    p = da_serie((noaa or {}).get("serie"), agora)
    if p:
        return dict(_estimado(p, "noaa", "previsão da NOAA"), reserva=True), om
    p = da_serie(inpe, agora, 4)
    if p:
        return dict(altura=p["altura"], periodo=None, direcao=None, swell=None, vaga=None, vento=None, temp_agua=None, tipo="estimado",
                    hora=iso(dt.datetime.fromtimestamp(p["t"], UTC)), fonte="inpe", fonte_txt="previsão do INPE", reserva=True), om
    return None, om


def _perto(S, t, folga=5400):
    return S.get(t) or min((v for k, v in S.items() if abs(k - t) <= folga), key=lambda v: abs(v["t"] - t), default=None)


def confianca(altura, segundo, dia):
    """Do estudo de 28/12/2026. Ate 3 dias, com os modelos a menos de 40 cm um do outro: erro medio de 12 a 15 cm.
    No 5o dia: 16 cm com os dois proximos (ate 20 cm), 22 cm quando se afastam e 32 cm quando passam de 40 cm."""
    if altura is None or segundo is None:
        return None
    d = abs(altura - segundo)
    return ("alta" if d <= .4 else "media") if dia <= 3 else "media" if d <= .2 else "baixa"


def previsao(agora, p, gfs=None, ecmwf=None, fatores=None):
    """Hoje e mais 3 dias de 3 em 3 horas; do 4o ao 7o, so a tendencia."""
    if not p or not p.get("serie"):
        return None
    fa = fatores or {}
    k1, k2 = (fa.get("noaa", 1) if p["fonte"] == "noaa" else 1), fa.get("ecmwf", 1)
    S, G, E = ({x["t"]: x for x in (y or {}).get("serie", [])} for y in (p, gfs, ecmwf))
    hoje = agora.astimezone(BRT).replace(hour=0, minute=0, second=0, microsecond=0)

    def lado(d):
        r = None if d is None else rumo(d)
        return None if not r else "terral" if r in ("N", "NE", "NW") else "maral" if r in ("S", "SE", "SW") else "lateral"

    def em(dia, h):
        t = int((hoje + dt.timedelta(days=dia, hours=h)).timestamp())
        x = _perto(S, t)
        if not x:
            return None
        g, e = _perto(G, t), _perto(E, t)
        a, b = x["altura"] * k1, e and e["altura"] * k2
        h1 = a if b is None else (a + b) / 2                               # a altura publicada
        parte = lambda y: y and dict(altura=round(y["altura"] * h1 / max(x["altura"], .05), 1), periodo=y.get("periodo") and round(y["periodo"]), direcao=y.get("direcao") and round(y["direcao"]),
                                     rumo=None if y.get("direcao") is None else rumo(y["direcao"]))
        partes = [y for y in (x.get("swell"), x.get("vaga")) if y and y.get("periodo")]
        m = max(partes, key=lambda y: y["altura"], default={})
        per, dr = m.get("periodo") or x.get("periodo"), x.get("direcao") if x.get("direcao") is not None else m.get("direcao")
        v, vd = (g["vento"], g["direcao"]) if g else (x.get("vento_kmh"), x.get("vento_dir"))
        return dict(t=iso(dt.datetime.fromtimestamp(t, UTC)), hora=h, altura=round(h1, 1), modelo=round(a, 1), periodo=per and round(per), direcao=dr and round(dr), rumo=None if dr is None else rumo(dr),
                    swell=parte(x.get("swell")), vaga=parte(x.get("vaga")), vento=v, vento_dir=vd, vento_rumo=None if vd is None else rumo(vd), lado=lado(vd), rajada=g and g.get("rajada"),
                    temp=g and g.get("temp"), chuva=g and g.get("chuva"), segundo=None if b is None else round(b, 1), confianca=confianca(a, b, dia))
    horas = [x for x in (em(d, h) for d in range(4) for h in range(0, 24, 3)) if x]
    dias = []
    for i in range(8):
        L = [x for x in (em(i, h) for h in (6, 9, 12, 15, 18)) if x]
        L = [x for x in L if x["segundo"] is not None] or L                # depois do 4o dia o ECMWF so entra as 9h e as 15h
        c = [x["confianca"] for x in L if x["confianca"]]
        dias.append(dict(data=(hoje + dt.timedelta(days=i)).date().isoformat(), manha=em(i, 9), tarde=em(i, 15), min=min((x["altura"] for x in L), default=None), max=max((x["altura"] for x in L), default=None),
                         confianca=None if not c else "baixa" if "baixa" in c else "media" if "media" in c else "alta"))
    if sum(1 for d in dias if d["manha"] or d["tarde"]) < 3:
        return None
    for d in dias:                                                         # nos dias resumidos basta o essencial
        for q in ("manha", "tarde"):
            if d[q]:
                d[q] = {k: d[q][k] for k in ("hora", "altura", "periodo", "direcao", "rumo", "vento", "vento_dir", "vento_rumo", "lado", "segundo")}
    return dict(fonte=p["fonte"], rodada=p.get("rodada"), ajuste=k1, dias=dias, horas=horas, hoje=[x for x in (em(0, h) for h in (6, 9, 12, 15, 18)) if x],
                vento=dict(fonte="gfs", rodada=gfs["rodada"]) if G else dict(fonte=p["fonte"], rodada=p.get("rodada")), segundo=dict(fonte="ecmwf", rodada=ecmwf["rodada"]) if E else None)


def energia(altura):
    return round(1025 * 9.81 * altura * altura / 16)                       # J/m2
