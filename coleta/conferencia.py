"""Quanto a previsao erra. Guarda o que foi previsto, compara com a boia da Ilha do Pai e corrige o modelo por ela.

Correcao: razao entre o medido e o previsto para o dia seguinte, nos ultimos 45 dias.
Enquanto nao ha 12 dias de arquivo proprio, valem os numeros do estudo de 28/12/2026 (abaixo).
"""
import datetime as dt
from .comum import BRT, hora, iso

DIAS = (1, 3, 5, 7)
# Estudo de 28/12/2026: previsoes antigas dos mesmos modelos contra 92 dias da boia. Correcao aprendida na primeira
# metade (27/09 a 11/11) e testada na segunda (12/11 a 28/12, 1.125 horas). Erro medio em metros, ja corrigido.
# Sozinhos, ja corrigidos: NOAA 15, 18, 23 e 27 cm; ECMWF 12, 15, 17 e 26 cm. A media dos dois: 13, 15, 18 e 24 cm. O site usa a media.
INICIAL = dict(noaa=1.42, ecmwf=1.12)
ESTUDO = dict(de="2026-11-12", ate="2026-12-28", horas=1125, erro={"1": .13, "3": .15, "5": .18, "7": .24})


def _h3(t):
    return int(round(t / 10800) * 10800)


def guarda(C, agora, serie_boia, modelos):
    """C: o arquivo. serie_boia: [(t, altura)]. modelos: {nome: previsao com rodada e serie}."""
    C = C or dict(medido={}, previsto={}, rodadas={})
    for t, h in serie_boia or []:
        k = _h3(t)
        if abs(t - k) <= 1800:
            a = C["medido"].get(str(k))
            if not a or abs(t - k) <= a[1]:
                C["medido"][str(k)] = [round(h, 2), int(abs(t - k))]
    for nome, m in modelos.items():
        if not m or C["rodadas"].get(nome) == m["rodada"]:
            continue
        C["rodadas"][nome], r = m["rodada"], hora(m["rodada"]).timestamp()
        for x in m["serie"]:
            for d in DIAS:
                if d * 86400 <= x["t"] - r < d * 86400 + 43200:            # a rodada mais nova substitui a de antes
                    C["previsto"].setdefault(str(x["t"]), {})[nome + str(d)] = x["altura"]
    corte = agora.timestamp() - 92 * 86400
    for k in ("medido", "previsto"):
        C[k] = {t: v for t, v in C[k].items() if int(t) >= corte}
    return C


def pares(C, nome, dia, desde):
    return [(v[nome + str(dia)], C["medido"][t][0]) for t, v in C["previsto"].items() if nome + str(dia) in v and t in C["medido"] and int(t) >= desde]


def fatores(C, agora):
    f = {}
    for nome, padrao in INICIAL.items():
        P = pares(C, nome, 1, agora.timestamp() - 45 * 86400) if C else []
        f[nome] = round(min(1.7, max(.8, sum(o for _, o in P) / sum(x for x, _ in P))), 3) if len(P) >= 96 else padrao
    return f


def junta(v, dia, f):
    """A altura que o site publica: media dos dois modelos corrigidos; com um so, ele mesmo."""
    L = [v[n + str(dia)] * f[n] for n in ("noaa", "ecmwf") if n + str(dia) in v]
    return sum(L) / len(L) if L else None


def acerto(C, agora, f):
    """O quadro de erro que o site mostra. So troca o estudo inicial pelo arquivo proprio quando ha 30 dias dele."""
    P = {d: [(junta(v, d, f), C["medido"][t][0]) for t, v in C["previsto"].items() if "noaa%d" % d in v and t in C["medido"]] for d in DIAS} if C else {}
    if not P or min(len(p) for p in P.values()) < 240:
        return dict(ESTUDO, proprio=False)
    ts = [int(t) for t, v in C["previsto"].items() if "noaa1" in v and t in C["medido"]]
    dia = lambda t: dt.datetime.fromtimestamp(t, BRT).date().isoformat()
    return dict(de=dia(min(ts)), ate=dia(max(ts)), horas=len(P[1]) * 3, proprio=True, erro={str(d): round(sum(abs(x - o) for x, o in p) / len(p), 2) for d, p in P.items()})


def previsto_ontem(C, agora, f, horas=48):
    """O que a previsao dizia na vespera, para desenhar ao lado do que a boia mediu."""
    ini = agora.timestamp() - horas * 3600
    return [[iso(dt.datetime.fromtimestamp(int(t), BRT)), round(junta(v, 1, f), 2)] for t, v in sorted(C["previsto"].items()) if "noaa1" in v and ini <= int(t) <= agora.timestamp() + 5400]
