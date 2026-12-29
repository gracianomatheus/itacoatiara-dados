"""Funcoes usadas por todos os coletores: rede, hora, gravacao."""
import datetime as dt, json, os, tempfile, unicodedata, urllib.request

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
