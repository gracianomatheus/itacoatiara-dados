"""Funcoes usadas por todos os coletores: rede, hora, gravacao."""
import datetime as dt, json, os, tempfile, threading, time, unicodedata, urllib.request
from concurrent.futures import ThreadPoolExecutor

BRT = dt.timezone(dt.timedelta(hours=-3))
UTC = dt.timezone.utc
LAT, LON = -22.975, -43.033          # praia de Itacoatiara
QUEM = "itacoatiara.niteroi.br (coleta de dados publicos)"
RUMOS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


class FonteFalhou(Exception):
    pass


def baixa(url, limite=3_000_000, cabecalhos=None, espera=40):
    req = urllib.request.Request(url, headers={"User-Agent": QUEM, **(cabecalhos or {})})
    with urllib.request.urlopen(req, timeout=espera) as r:
        b = r.read(limite + 1)
    if len(b) > limite:
        raise FonteFalhou("resposta grande demais")
    return b


def baixa_json(url, **k):
    return json.loads(baixa(url, **k).decode("utf-8"))


def varios(itens, pega, pausa, limite_falhas=6, juntos=4):
    """Baixa varios pedacos, ate 4 ao mesmo tempo, com intervalo minimo entre os pedidos. Devolve {item: bytes ou erro}.
    Depois de muitas falhas para de insistir, para uma fonte fora do ar nao gastar a rodada inteira."""
    trava, ultimo, falhas = threading.Lock(), [0.0], [0]

    def vez():
        with trava:
            espera = ultimo[0] + pausa - time.monotonic()
            if espera > 0:
                time.sleep(espera)
            ultimo[0] = time.monotonic()

    def um(i):
        erro = None
        for n in (1, 2):
            if falhas[0] > limite_falhas:
                return erro or FonteFalhou("fonte com falhas demais")
            vez()
            try:
                return pega(i)
            except Exception as e:
                erro = e
                time.sleep(pausa * 4 * n)
        with trava:
            falhas[0] += 1
        return erro
    with ThreadPoolExecutor(juntos) as p:
        return dict(zip(itens, p.map(um, itens)))


def le_varios(passos, baixados, le, nome, limite_falhas=6):
    """Interpreta um por um, fora das tarefas paralelas: a biblioteca de GRIB nao gosta de ser usada em paralelo."""
    serie, falhas, erro = [], 0, None
    for p in passos:
        try:
            if isinstance(baixados[p], Exception):
                raise baixados[p]
            serie.append(le(p, baixados[p]))
        except ImportError:
            raise
        except Exception as e:
            erro, falhas = e, falhas + 1
            if falhas > limite_falhas:
                raise FonteFalhou("%s falhou em muitos horarios: %s" % (nome, erro))
    return serie


def sem_acento(t):
    return unicodedata.normalize("NFD", t or "").encode("ascii", "ignore").decode().lower()


def hora(t):
    d = t if isinstance(t, dt.datetime) else dt.datetime.fromisoformat(str(t).strip().replace("Z", "+00:00"))
    return (d if d.tzinfo else d.replace(tzinfo=BRT)).astimezone(BRT)


def iso(d):
    return hora(d).isoformat(timespec="minutes")


def rumo(graus):
    return RUMOS[int(((graus % 360) + 22.5) // 45) % 8]


def num(v, lo, hi):
    """Devolve o numero se ele existir e for possivel; senao None."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if lo <= v <= hi else None


def le_json(caminho, padrao=None):
    try:
        with open(caminho, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return padrao


def grava_texto(texto, caminho):
    """Grava num arquivo temporario e so depois troca, para nunca deixar arquivo pela metade."""
    os.makedirs(os.path.dirname(caminho) or ".", exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(caminho) or ".")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texto)
    os.chmod(tmp, 0o644)
    os.replace(tmp, caminho)


def grava(obj, caminho):
    grava_texto(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", caminho)
