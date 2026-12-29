"""Tempo, vento, chuva que ja caiu, sol e mare."""
import csv, datetime as dt, math, re
from .comum import BRT, LAT, LON, UTC, FonteFalhou, hora, iso, le_json, num, rumo, sem_acento

ESTACAO = "https://apiprevmet3.inmet.gov.br/estacao/proxima/3303302"
PREVISAO = "https://apiprevmet3.inmet.gov.br/previsao/3303302"
OM_TEMPO = ("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&timeformat=unixtime&past_days=2&forecast_days=1"
            "&current=temperature_2m,weather_code,wind_speed_10m,wind_direction_10m&hourly=precipitation" % (LAT, LON))
CEU_OM = [((0,), "Céu limpo"), ((1, 2), "Sol entre nuvens"), ((3,), "Nublado"), ((45, 48), "Neblina"), (range(51, 58), "Garoa"),
          (range(61, 68), "Chuva"), (range(80, 83), "Pancadas de chuva"), (range(95, 100), "Trovoadas")]


def indice_de_calor(t, ur):
    """Formula do servico meteorologico dos EUA (NWS, equacao de Rothfusz com ajustes). Entra e sai em Celsius."""
    f = t * 9 / 5 + 32
    simples = 0.5 * (f + 61 + (f - 68) * 1.2 + ur * 0.094)
    if (simples + f) / 2 < 80:
        h = simples
    else:
        h = (-42.379 + 2.04901523 * f + 10.14333127 * ur - 0.22475541 * f * ur - 6.83783e-3 * f * f
             - 5.481717e-2 * ur * ur + 1.22874e-3 * f * f * ur + 8.5282e-4 * f * ur * ur - 1.99e-6 * f * f * ur * ur)
        if ur < 13 and 80 <= f <= 112:
            h -= ((13 - ur) / 4) * ((17 - abs(f - 95)) / 17) ** 0.5
        elif ur > 85 and 80 <= f <= 87:
            h += ((ur - 85) / 10) * ((87 - f) / 5)
    return (h - 32) * 5 / 9


def le_estacao(j, agora):
    d = j["dados"]
    if d.get("CD_ESTACAO") != "A627":
        raise FonteFalhou("a estacao mudou: %s" % d.get("CD_ESTACAO"))
    h = str(d["HR_MEDICAO"]).zfill(4)                                      # hora em UTC
    q = dt.datetime.fromisoformat(d["DT_MEDICAO"]).replace(hour=int(h[:2]), minute=int(h[2:]), tzinfo=UTC)
    if q > agora + dt.timedelta(minutes=30) or agora - q > dt.timedelta(hours=3):
        raise FonteFalhou("medicao velha: %s" % iso(q))
    t = num(d.get("TEM_INS"), 5, 50)
    if t is None:
        raise FonteFalhou("estacao sem temperatura")
    v, ur = num(d.get("VEN_VEL"), 0, 60), num(d.get("UMD_INS"), 5, 100)
    return dict(temp=round(t), umidade=ur, indice=None if ur is None else round(indice_de_calor(t, ur)), chuva=num(d.get("CHUVA"), 0, 200), hora=iso(q), fonte="INMET, estação Niterói",
                vento=None if v is None else dict(kmh=round(v * 3.6), direcao=num(d.get("VEN_DIR"), 0, 360)))


# ---------- METAR: boletim do aeroporto Santos Dumont, a uns 15 km ----------
METAR = "https://aviationweather.gov/api/data/metar?ids=SBRJ&format=json&hours=3"


def le_metar(L, agora):
    L = [x for x in L if x.get("icaoId") == "SBRJ" and num(x.get("wspd"), 0, 120) is not None] if isinstance(L, list) else []
    if not L:
        raise FonteFalhou("METAR sem vento")
    x = max(L, key=lambda x: x["obsTime"])
    q = dt.datetime.fromtimestamp(x["obsTime"], UTC)
    if q > agora + dt.timedelta(minutes=30) or agora - q > dt.timedelta(minutes=130):
        raise FonteFalhou("METAR velho: %s" % iso(q))
    t = num(x.get("temp"), 5, 50)
    return dict(hora=iso(q), fonte="METAR, aeroporto Santos Dumont", temp=None if t is None else round(t),
                vento=dict(kmh=round(x["wspd"] * 1.852), direcao=num(x.get("wdir"), 0, 360)))      # "VRB" (variavel) vira sem direcao


def le_previsao(j, agora):
    a = agora.astimezone(BRT)
    dia = (j.get("3303302") or {}).get(a.strftime("%d/%m/%Y"))
    if not dia:
        raise FonteFalhou("INMET sem previsao para hoje")
    p = dia.get("manha" if a.hour < 12 else "tarde" if a.hour < 18 else "noite") or (dia if dia.get("resumo") else None)
    if not p or not p.get("resumo"):
        raise FonteFalhou("INMET sem resumo do periodo")
    return dict(resumo=re.sub(r"\s+", " ", p["resumo"]).strip().capitalize()[:60], maxima=num(p.get("temp_max"), 5, 50), minima=num(p.get("temp_min"), 0, 45))


def le_open_meteo(j, agora):
    c = j["current"]
    ceu = next((t for r, t in CEU_OM if c.get("weather_code") in r), None)
    t = agora.timestamp()
    ch = [p for q, p in zip(j["hourly"]["time"], j["hourly"]["precipitation"]) if t - 86400 < q <= t and p is not None]
    return dict(temp=round(c["temperature_2m"]), resumo=ceu, hora=iso(dt.datetime.fromtimestamp(c["time"], UTC)), fonte="Open-Meteo",
                vento=dict(kmh=round(c["wind_speed_10m"]), direcao=c["wind_direction_10m"]), chuva24=round(sum(ch), 1) if len(ch) >= 20 else None)


def soma_chuva(historico, leitura, agora):
    """Guarda a chuva de cada hora medida pelo INMET. So vale como 24 h se houver 20 horas ou mais."""
    H = dict(historico or {})
    if leitura and leitura.get("chuva") is not None:
        H[leitura["hora"]] = leitura["chuva"]
    H = {k: v for k, v in H.items() if hora(k) > agora - dt.timedelta(hours=72)}
    ult = [v for k, v in H.items() if hora(k) > agora - dt.timedelta(hours=24)]
    return H, (round(sum(ult), 1) if len(ult) >= 20 else None)


# ---------- sol (calculo astronomico, sem fonte externa) ----------
def sol(dia):
    n = dia.timetuple().tm_yday
    g = 2 * math.pi / 365 * (n - 1)
    eq = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    de = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
          - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    la = math.radians(LAT)
    ha = math.degrees(math.acos(math.cos(math.radians(90.833)) / (math.cos(la) * math.cos(de)) - math.tan(la) * math.tan(de)))
    f = lambda m: "%02d:%02d" % divmod(round(m - 180), 60)                 # UTC-3
    return dict(nasce=f(720 - 4 * (LON + ha) - eq), poe=f(720 - 4 * (LON - ha) - eq))


# ---------- mare ----------
def tabua(caminho, agora):
    """manual/mare.csv, da tabua da Marinha: data;hora;altura  (ex.: 2027-01-01;02:34;1,1)"""
    try:
        with open(caminho, encoding="utf-8-sig") as f:
            L = [l for l in csv.reader(f, delimiter=";") if len(l) >= 3 and re.match(r"\d{4}-\d{2}-\d{2}$", l[0].strip())]
    except OSError:
        return None
    P = sorted((dt.datetime.fromisoformat(a.strip() + "T" + b.strip().zfill(5)).replace(tzinfo=BRT), float(c.replace(",", "."))) for a, b, c, *_ in L)
    saida = []
    for i, (q, v) in enumerate(P):
        viz = [P[k][1] for k in (i - 1, i + 1) if 0 <= k < len(P)]
        if viz:
            saida.append(dict(t=iso(q), tipo="cheia" if v > sum(viz) / len(viz) else "baixa"))
    saida = [x for x in saida if agora - dt.timedelta(hours=14) < hora(x["t"]) < agora + dt.timedelta(hours=108)]
    return dict(fonte="Marinha do Brasil, tábua de marés", eventos=saida) if len(saida) >= 4 else None


def mare_do_modelo(nivel, agora):
    """Reserva: acha os picos do nivel do mar do Open-Meteo. So o horario, porque a altura do modelo nao tem a mesma referencia."""
    if not nivel or len(nivel) < 48:
        return None
    ev = []
    for (t0, a), (t1, b), (t2, c) in zip(nivel, nivel[1:], nivel[2:]):
        if (b >= a and b > c) or (b <= a and b < c):
            d = a - 2 * b + c
            t = t1 + (0.5 * (a - c) / d if d else 0) * 3600
            tipo = "cheia" if b > c else "baixa"
            if ev and ev[-1]["tipo"] == tipo or ev and t - ev[-1]["_t"] < 2 * 3600:
                continue
            ev.append(dict(_t=t, t=iso(dt.datetime.fromtimestamp(t, UTC)), tipo=tipo))
    ev = [dict(t=e["t"], tipo=e["tipo"]) for e in ev if agora - dt.timedelta(hours=14) < hora(e["t"]) < agora + dt.timedelta(hours=108)]
    return dict(fonte="modelo Open-Meteo", eventos=ev) if len(ev) >= 4 else None


def subindo(mare, agora):
    p = next((e for e in (mare or {}).get("eventos", []) if hora(e["t"]) > agora), None)
    return None if not p else p["tipo"] == "cheia"
