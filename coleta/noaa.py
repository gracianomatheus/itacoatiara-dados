"""NOAA GFS-Wave, que e o modelo WaveWatch III rodado pela NOAA: a mesma familia do Surfguru. Baixa so o recorte em frente a Itacoatiara, em GRIB2."""
import datetime as dt, time, sys
from .comum import UTC, FonteFalhou, baixa, iso

BASE = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfswave.pl"
VARS = ["HTSGW", "PERPW", "DIRPW", "SWELL", "SWPER", "SWDIR", "WVHGT", "WVPER", "WVDIR", "WIND", "WDIR"]
PONTO = (-23.0, -43.0)                                                     # no estudo de 28/12/2026, este ponto errou menos que o de 25 km ao largo
PASSOS = list(range(0, 193, 3))                                            # 8 dias, de 3 em 3 horas
# (disciplina, categoria, numero) -> nome
CODIGO = {(10, 0, 3): "altura", (10, 0, 11): "periodo", (10, 0, 10): "direcao", (10, 0, 8): "sw_h", (10, 0, 9): "sw_t",
          (10, 0, 7): "sw_d", (10, 0, 5): "vg_h", (10, 0, 6): "vg_t", (10, 0, 4): "vg_d", (0, 2, 1): "vento", (0, 2, 0): "vento_dir"}


def endereco(ciclo, passo):
    d, h = ciclo.strftime("%Y%m%d"), ciclo.strftime("%H")
    return (f"{BASE}?dir=%2Fgfs.{d}%2F{h}%2Fwave%2Fgridded&file=gfswave.t{h}z.global.0p25.f{passo:03d}.grib2&"
            + "&".join(f"var_{v}=on" for v in VARS) + "&subregion=&toplat=-23&bottomlat=-23.5&leftlon=316.75&rightlon=317.25")


def le_grib(b):
    """Devolve {nome: valor} no ponto de mar mais perto."""
    import eccodes as ec
    if b[:4] != b"GRIB":
        raise FonteFalhou("a NOAA nao devolveu GRIB: %r" % b[:60])
    achou, i = {}, 0
    while i < len(b) and b[i:i + 4] == b"GRIB":
        n = int.from_bytes(b[i + 8:i + 16], "big")
        m = ec.codes_new_from_message(b[i:i + n]); i += n
        try:
            g = lambda k: ec.codes_get(m, k)
            nome = CODIGO.get((g("discipline"), g("parameterCategory"), g("parameterNumber")))
            # o swell vem separado em 1, 2 e 3: vale o primeiro, que e o maior
            if not nome or nome in achou or (nome.startswith("sw_") and ec.codes_get_long(m, "typeOfFirstFixedSurface") == 241 and g("level") != 1):
                continue
            falta = g("missingValue")
            la, lo, v = (ec.codes_get_array(m, k) for k in ("latitudes", "longitudes", "values"))
            pts = [((a - PONTO[0]) ** 2 + ((o + 180) % 360 - 180 - PONTO[1]) ** 2, x) for a, o, x in zip(la, lo, v) if x != falta and x < 9000]
            if pts:
                achou[nome] = float(min(pts)[1])
        finally:
            ec.codes_release(m)
    return achou


def ponto(ciclo, passo, a):
    if "altura" not in a or not 0 < a["altura"] < 14:
        raise FonteFalhou("GRIB sem altura de onda")
    r = lambda k, n=1: None if a.get(k) is None else round(a[k], n)
    parte = lambda s: None if not a.get(s + "_h") else dict(altura=r(s + "_h", 2), periodo=r(s + "_t"), direcao=r(s + "_d", 0))
    return dict(t=int((ciclo + dt.timedelta(hours=passo)).timestamp()), altura=r("altura", 2), periodo=r("periodo"), direcao=r("direcao", 0),
                swell=parte("sw"), vaga=parte("vg"), vento_kmh=None if a.get("vento") is None else round(a["vento"] * 3.6), vento_dir=r("vento_dir", 0))


def ciclos(agora):
    c = agora.astimezone(UTC) - dt.timedelta(hours=4, minutes=30)
    c = c.replace(hour=c.hour // 6 * 6, minute=0, second=0, microsecond=0)
    return [c - dt.timedelta(hours=6 * i) for i in range(4)]


def coleta(agora, anterior, pega=None, pausa=0.6):
    """So baixa quando ha rodada nova. Se a nova estiver incompleta, tenta a de 6 h antes."""
    pega = pega or (lambda u: baixa(u, limite=400_000, espera=30))
    erro = None
    for c in ciclos(agora):
        if anterior and anterior.get("rodada") == iso(c):
            return anterior
        try:
            pega(endereco(c, PASSOS[-1]))                                  # o ultimo passo existe? entao a rodada fechou
        except Exception as e:
            erro = e
            continue
        serie, falhas = [], 0
        for p in PASSOS:
            for vez in (1, 2):
                try:
                    serie.append(ponto(c, p, le_grib(pega(endereco(c, p)))))
                    break
                except ImportError:
                    raise
                except Exception as e:
                    erro = e
                    time.sleep(pausa * 4 * vez)
            else:
                falhas += 1
                if falhas > 6:
                    raise FonteFalhou("NOAA falhou em muitos horarios: %s" % erro)
            time.sleep(pausa)                                              # a NOAA limita a 120 pedidos por minuto
        return dict(fonte="noaa", rodada=iso(c), serie=serie)
    raise FonteFalhou("nenhuma rodada da NOAA disponivel: %s" % erro)
