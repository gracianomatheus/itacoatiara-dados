"""ECMWF, o centro europeu de previsao: segundo modelo de ondas, usado para conferir o da NOAA.
Dados abertos, licenca CC BY 4.0. O arquivo .index diz em que pedaco do arquivo esta a altura de onda: baixa-se so isso (uns 400 KB)."""
import datetime as dt, json, time
from .comum import UTC, FonteFalhou, baixa, iso

BASE = "https://data.ecmwf.int/forecasts/%Y%m%d/%Hz/ifs/0p25/wave/%Y%m%d%H0000"
PONTO = (-23.0, -43.0)


def passos(ciclo):
    """De 3 em 3 horas nos 4 primeiros dias; depois, so 9h e 15h."""
    return list(range(0, 97, 3)) + [p for p in range(102, 193, 6) if (ciclo + dt.timedelta(hours=p)).hour in (12, 18)]


def ciclos(agora):
    c = agora.astimezone(UTC) - dt.timedelta(hours=8)                      # a rodada sai umas 7h40 depois
    c = c.replace(hour=c.hour // 12 * 12, minute=0, second=0, microsecond=0)
    return [c - dt.timedelta(hours=12 * i) for i in range(3)]


def altura(b):
    import eccodes as ec
    if b[:4] != b"GRIB":
        raise FonteFalhou("o ECMWF nao devolveu GRIB")
    m = ec.codes_new_from_message(b)
    try:
        p = ec.codes_grib_find_nearest(m, *PONTO)[0]
        if abs(p.lat - PONTO[0]) > .2 or abs((p.lon + 180) % 360 - 180 - PONTO[1]) > .2 or not 0 < p.value < 14:
            raise FonteFalhou("ponto do ECMWF sem onda")
        return round(float(p.value), 2)
    finally:
        ec.codes_release(m)


def coleta(agora, anterior, pega=None, pausa=1):
    pega = pega or (lambda u, faixa=None: baixa(u, limite=3_000_000, espera=40, cabecalhos={"Range": "bytes=%d-%d" % faixa} if faixa else None))
    erro = None
    for c in ciclos(agora):
        if anterior and anterior.get("rodada") == iso(c):
            return anterior
        P, serie, falhas = passos(c), [], 0
        ini = c.strftime(BASE)
        try:
            pega(f"{ini}-{P[-1]}h-wave-fc.index")
        except Exception as e:
            erro = e
            continue
        for p in P:
            try:
                L = [json.loads(l) for l in pega(f"{ini}-{p}h-wave-fc.index").decode().splitlines() if l.strip()]
                x = next(l for l in L if l["param"] == "swh")
                o, n = int(x["_offset"]), int(x["_length"])
                if not 1000 < n < 3_000_000:
                    raise FonteFalhou("tamanho estranho")
                b = pega(f"{ini}-{p}h-wave-fc.grib2", (o, o + n - 1))
                serie.append(dict(t=int((c + dt.timedelta(hours=p)).timestamp()), altura=altura(b)))
            except ImportError:
                raise
            except Exception as e:
                erro = e
                falhas += 1
                if falhas > 6:
                    raise FonteFalhou("ECMWF falhou em muitos horarios: %s" % erro)
            time.sleep(pausa)
        return dict(fonte="ecmwf", rodada=iso(c), serie=serie)
    raise FonteFalhou("nenhuma rodada do ECMWF disponivel: %s" % erro)
