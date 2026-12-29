"""NOAA GFS: vento, rajada, temperatura e chuva previstos na costa de Itacoatiara. Mesma origem do Surfguru."""
import datetime as dt, math, time
from .comum import FonteFalhou, baixa, iso
from .noaa import ciclos

BASE = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl"
PONTO = (-23.0, -43.0)                                                     # ponto da grade mais perto da praia, sobre o mar
PASSOS = list(range(0, 193, 3))
CODIGO = {(0, 2, 2): "u", (0, 2, 3): "v", (0, 2, 22): "rajada", (0, 0, 0): "temp", (0, 1, 7): "chuva"}


def endereco(ciclo, passo):
    d, h = ciclo.strftime("%Y%m%d"), ciclo.strftime("%H")
    return (f"{BASE}?dir=%2Fgfs.{d}%2F{h}%2Fatmos&file=gfs.t{h}z.pgrb2.0p25.f{passo:03d}"
            "&var_UGRD=on&var_VGRD=on&var_GUST=on&var_TMP=on&var_PRATE=on&lev_10_m_above_ground=on&lev_2_m_above_ground=on&lev_surface=on"
            "&subregion=&toplat=-22.75&bottomlat=-23.25&leftlon=316.75&rightlon=317.25")


def le_grib(b):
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
            nivel = (ec.codes_get_long(m, "typeOfFirstFixedSurface"), g("level"))
            if not nome or (nome in "uv" and nivel != (103, 10)) or (nome == "temp" and nivel != (103, 2)):
                continue
            if nome == "chuva" and ec.codes_get_long(m, "productDefinitionTemplateNumber") != 8 and "chuva" in achou:
                continue                                                   # prefere a media do periodo a taxa do instante
            la, lo, v = (ec.codes_get_array(m, k) for k in ("latitudes", "longitudes", "values"))
            achou[nome] = float(min(((a - PONTO[0]) ** 2 + ((o + 180) % 360 - 180 - PONTO[1]) ** 2, float(x)) for a, o, x in zip(la, lo, v))[1])
        finally:
            ec.codes_release(m)
    return achou


def ponto(ciclo, passo, a):
    if "u" not in a or "v" not in a:
        raise FonteFalhou("GRIB sem vento")
    kmh = math.hypot(a["u"], a["v"]) * 3.6
    if kmh > 250:
        raise FonteFalhou("vento impossivel")
    return dict(t=int((ciclo + dt.timedelta(hours=passo)).timestamp()), vento=round(kmh), direcao=round(math.degrees(math.atan2(-a["u"], -a["v"])) % 360),
                rajada=None if "rajada" not in a else round(max(a["rajada"] * 3.6, kmh)), temp=None if "temp" not in a else round(a["temp"] - 273.15),
                chuva=None if "chuva" not in a else round(a["chuva"] * 3600, 1))              # mm por hora


def coleta(agora, anterior, pega=None, pausa=0.6):
    pega = pega or (lambda u: baixa(u, limite=400_000, espera=30))
    erro = None
    for c in ciclos(agora):
        if anterior and anterior.get("rodada") == iso(c):
            return anterior
        try:
            pega(endereco(c, PASSOS[-1]))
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
                    raise FonteFalhou("GFS falhou em muitos horarios: %s" % erro)
            time.sleep(pausa)
        return dict(fonte="gfs", rodada=iso(c), serie=serie)
    raise FonteFalhou("nenhuma rodada do GFS disponivel: %s" % erro)
