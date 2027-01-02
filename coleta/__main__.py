"""python3 -m coleta   -> le as fontes, decide e grava em dados/. Uma fonte fora do ar nunca derruba as outras."""
import datetime as dt, json, os, sys, tempfile, urllib.request
from . import agua as AG, avisos as AV, conferencia as CF, ecmwf as EC, gfs as GFS, mar as MAR, motor, noaa as NOAA, tempo as TP
from .comum import BRT, QUEM, UTC, FonteFalhou, baixa, baixa_json, grava, grava_texto, hora, iso, le_json

D, M = os.environ.get("DADOS", "dados"), os.environ.get("MANUAL", "manual")
# minutos entre consultas de cada fonte, por estado do tempo: normal, atencao, evento
RITMO = dict(boias=(0, 0, 0), noaa=(60, 60, 60), gfs=(60, 60, 60), ecmwf=(120, 120, 120), inpe=(360, 360, 360), estacao=(30, 30, 15), metar=(30, 30, 15), previsao_inmet=(180, 60, 60),
             idap=(30, 15, 15), inmet=(30, 15, 15), marinha=(60, 30, 30), agua=(60, 60, 60))


def grande(url):
    """O arquivo nacional do Idap tem uns 18 MB: vai para o disco."""
    f = tempfile.TemporaryFile()
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": QUEM}), timeout=90) as r:
        lido = 0
        while b := r.read(65536):
            lido += len(b)
            if lido > 80_000_000:
                raise FonteFalhou("arquivo do Idap grande demais")
            f.write(b)
    f.seek(0)
    return f


def roda(agora, estado, manual, rede):
    """Uma rodada inteira. rede: dicionario de funcoes que buscam cada fonte (trocadas nos testes)."""
    E = dict(estado or {})
    F, C = E.setdefault("fontes", {}), E.setdefault("cache", {})
    grau = {"normal": 0, "atencao": 1, "evento": 2}[E.get("estado_do_tempo", "normal")]

    def fonte(nome, le, validade_min, forca=False):
        """Consulta se estiver na hora; guarda o ultimo bom; devolve None se ele passou da validade."""
        f = F.setdefault(nome, {})
        r = RITMO.get(nome.split(":")[0], (0, 0, 0))[grau]
        if forca or f.get("falhas") or not f.get("tentou") or (agora - hora(f["tentou"])).total_seconds() >= (r - 3) * 60:
            f["tentou"] = iso(agora)
            for vez in (1, 2):
                try:
                    C[nome] = le()
                    f.update(ok=iso(agora), falhas=0, erro=None)
                    break
                except Exception as e:
                    f["erro"] = ("%s: %s" % (type(e).__name__, e))[:200]
                    if isinstance(e, FonteFalhou):                         # respondeu, mas nao serve: insistir nao muda
                        if nome.startswith("boias:"):
                            C.pop(nome, None)                              # boia com defeito: nem a leitura anterior serve
                        break
            if f["erro"]:
                f["falhas"] = f.get("falhas", 0) + 1
                f.setdefault("fora_desde", iso(agora))
                print("falhou  %-15s %s" % (nome, f["erro"]), file=sys.stderr)
            else:
                f.pop("fora_desde", None)
        ok = f.get("ok") and (agora - hora(f["ok"])).total_seconds() <= validade_min * 60
        return C.get(nome) if ok else None

    # ---- mar
    P = E.setdefault("paineis", {})

    def boia(k):
        def le():
            L = rede["boia"](k)
            P[k] = MAR.painel_da_boia(k, L, agora) or P.get(k)             # o painel mostra a ultima leitura com a hora dela, mesmo antiga
            return MAR.le_boia(k, L, agora)
        r = fonte("boias:" + k, le, 180)
        return r if r and (agora - hora(r["hora"])).total_seconds() <= MAR.BOIAS[k]["validade"] * 60 else None
    ilha, rj4 = boia("ilha-do-pai"), boia("rj-4")
    noaa = fonte("noaa", lambda: rede["noaa"](C.get("noaa")), 24 * 60)
    if noaa and (agora - hora(noaa["rodada"])).total_seconds() > 30 * 3600:
        noaa = None                                                        # rodada velha: a previsao passa para a reserva
    gfs = fonte("gfs", lambda: rede["gfs"](C.get("gfs")), 24 * 60)
    ecm = fonte("ecmwf", lambda: rede["ecmwf"](C.get("ecmwf")), 36 * 60)
    velha = lambda x, h: not x or (agora - hora(x["rodada"])).total_seconds() > h * 3600
    gfs, ecm = None if velha(gfs, 30) else gfs, None if velha(ecm, 42) else ecm
    ps = P.get("ilha-do-pai") or {}
    E["conferencia"] = CF.guarda(E.get("conferencia"), agora, [(hora(t).timestamp(), h) for t, h in ps.get("serie", [])], dict(noaa=noaa, ecmwf=ecm))
    fat = CF.fatores(E["conferencia"], agora)
    inpe = fonte("inpe", lambda: MAR.le_inpe(rede["inpe"](), agora), 24 * 60)
    pedido = {}

    def om_mar():
        if "x" not in pedido:
            pedido["x"] = fonte("open-meteo-mar", lambda: MAR.le_open_meteo(rede["om_mar"]()), 6 * 60, forca=True)
        return pedido["x"]
    mar, _ = MAR.mar_agora(agora, ilha, rj4, om_mar, noaa, inpe)
    prev = MAR.previsao(agora, noaa, gfs, ecm, fat) or MAR.previsao(agora, om_mar(), gfs, ecm, fat)
    if prev:
        prev["acerto"] = CF.acerto(E["conferencia"], agora, fat)
    motivo = None if ilha else (F["boias:ilha-do-pai"].get("erro") or "sem leitura recente")
    antes = E.get("gatilho") or {}
    if bool(motivo) != bool(antes.get("ativo")):
        E["historico_do_gatilho"] = ([dict(quando=iso(agora), ligou=bool(motivo), motivo=motivo, mostrando=(mar or {}).get("fonte"))] + E.get("historico_do_gatilho", []))[:200]
        print("GATILHO", "LIGOU: " + motivo if motivo else "desligou: a boia voltou", file=sys.stderr)
    E["gatilho"] = dict(ativo=bool(motivo), desde=(antes.get("desde") if antes.get("ativo") else iso(agora)) if motivo else None, motivo=motivo, mostrando=(mar or {}).get("fonte"))

    # ---- mare: tabua da Marinha; sem ela, modelo
    mare = TP.tabua(os.path.join(M, "mare.csv") if manual is None else manual["mare"], agora)
    if not mare:
        g = C.get("mare_modelo")
        if not g or (agora - hora(g["feito"])).total_seconds() > 12 * 3600:
            o = om_mar()
            novo = TP.mare_do_modelo((o or {}).get("nivel"), agora)
            if novo:
                g = C["mare_modelo"] = dict(feito=iso(agora), mare=novo)
        mare = g["mare"] if g and (agora - hora(g["feito"])).total_seconds() < 48 * 3600 else None

    # ---- tempo, vento e chuva
    est = fonte("estacao", lambda: TP.le_estacao(rede["estacao"](), agora), 150)
    pre = fonte("previsao_inmet", lambda: TP.le_previsao(rede["previsao_inmet"](), agora), 7 * 60)
    E["chuva"], mm = TP.soma_chuva(E.get("chuva"), est, agora)
    met = fonte("metar", lambda: TP.le_metar(rede["metar"](), agora), 130)
    op = [dict(x["vento"], hora=x["hora"], fonte=x.get("fonte_txt") or x["fonte"]) for x in (rj4, est, met) if x and x.get("vento")]
    vento = next((v for v in op if v.get("direcao") is not None), None)    # vento sem direcao serve pouco: tenta a proxima fonte
    omt = None
    if not vento or not est or not pre or mm is None:                      # so chama a reserva se faltar algo
        omt = fonte("open-meteo-tempo", lambda: TP.le_open_meteo(rede["om_tempo"](), agora), 120)
    if not vento and omt:
        vento = dict(omt["vento"], hora=omt["hora"], fonte=omt["fonte"])
    vento = vento or (op[0] if op else None)
    b = est or omt
    tempo = dict(temp=b["temp"], indice=b.get("indice"), hora=b["hora"], fonte=b["fonte"], resumo=(pre or {}).get("resumo") or (omt or {}).get("resumo")) if b else None
    chuva = dict(mm=mm, fonte="INMET, estação Niterói") if mm is not None else dict(mm=omt["chuva24"], fonte="Open-Meteo") if omt and omt["chuva24"] is not None else None

    if (mar or {}).get("temp_agua") is not None:
        ta = dict(valor=mar["temp_agua"], fonte=mar["fonte_txt"])
    elif rj4 and rj4.get("temp_agua") is not None:
        ta = dict(valor=rj4["temp_agua"], fonte=rj4["fonte_txt"])
    else:
        p = MAR.da_serie((C.get("open-meteo-mar") or {}).get("serie"), agora)
        ta = dict(valor=p["temp_agua"], fonte="modelo Open-Meteo") if p and p.get("temp_agua") else None

    # ---- agua: boletim do INEA, lido sozinho; o que estiver em manual/ so entra se for mais novo
    agua = fonte("agua", lambda: rede["agua"](C.get("agua")), 30 * 24 * 60)
    agua = AG.escolhe(agua, le_json(os.path.join(M, "agua.json")) if manual is None else manual["agua"])

    # ---- avisos
    man = (le_json(os.path.join(M, "avisos.json")) if manual is None else manual["avisos"]) or {}
    lidos = []
    for nome, le, de in (("idap", lambda: AV.le_idap(rede["idap"]()), (AV.DC, AV.DCN)), ("inmet", lambda: AV.le_inmet(rede["inmet"]()), (AV.IN,)),
                         ("marinha", lambda: AV.le_marinha(rede["marinha"]()), (AV.MB,))):
        fez = F.get(nome, {}).get("ok")
        r = fonte(nome, le, 10 ** 6)
        lidos.append((de, r if F[nome].get("ok") != fez else None))         # so troca se leu agora; senao mantem o que ja valia
    lista = AV.monta(agora, lidos, [a for a in E.get("avisos", []) if not a["id"].startswith("manual-")])
    for i, a in enumerate(man.get("avisos", [])):                          # avisos digitados por voce no GitHub
        try:
            if hora(a["fim"]) > agora:
                lista.append(AV.limpa(dict(id="manual-%s" % a.get("id", i), fonte=a["fonte"], tipo=a["tipo"], nivel=None, gravidade=int(a.get("gravidade", 2)), rotulo=AV.ROTULO[int(a.get("gravidade", 2))],
                                  inicio=iso(a["inicio"]), fim=iso(a["fim"]), emitido=iso(a["inicio"]), titulo=a["titulo"], texto=a.get("texto", ""), orientacao="", url=a.get("url"))))
        except (KeyError, ValueError, TypeError) as e:
            print("aviso manual ignorado: %s" % e, file=sys.stderr)
    lista.sort(key=lambda a: (hora(a["inicio"]) > agora, -a["gravidade"]))
    E["avisos"] = lista
    nomes = dict(idap="Defesa Civil", inmet="INMET", marinha="Marinha")
    sem = [n for k, n in nomes.items() if not F[k].get("ok") or (agora - hora(F[k]["ok"])).total_seconds() > 6 * 3600]

    d = dict(mar=mar, vento=motor.vento_pronto(vento), tempo=tempo, chuva24=chuva, mare=mare, sol=TP.sol(agora.astimezone(BRT).date()), previsao=prev,
             agua=motor.agua(agua, agora), avisos=lista, sem_verificar=sem,
             fontes={k: dict(ok=v.get("ok"), falhas=v.get("falhas", 0), fora_desde=v.get("fora_desde"), erro=v.get("erro")) for k, v in F.items()})
    cfg = (le_json(os.path.join(M, "config.json")) if manual is None else manual["config"]) or {}
    s = motor.site(d, agora, cfg.get("veredito_publicado") is True, cfg.get("hoje_vai_dar_praia") is True)
    s["gatilho"], s["temp_agua"] = E["gatilho"], ta
    s["boias"] = [motor.boia_pronta(P[k]) for k in MAR.BOIAS if P.get(k) and (agora - hora(P[k]["hora"])).total_seconds() < 45 * 86400]
    for b in s["boias"]:
        b["previsto"] = CF.previsto_ontem(E["conferencia"], agora, fat) if b["chave"] == "ilha-do-pai" else []
    # ---- estado do tempo para a proxima rodada
    vig = [a for a in lista if hora(a["inicio"]) <= agora]
    h = (mar or {}).get("altura") or 0
    E["estado_do_tempo"] = ("evento" if any(a["fonte"] in (AV.DC, AV.MB) or a["gravidade"] >= 3 for a in vig) or (est and (est.get("chuva") or 0) >= 10)
                            else "atencao" if vig or h >= 2.5 or (vento or {}).get("kmh", 0) >= 50 else "normal")
    return s, E


def valida(s):
    """Ultima barreira antes de gravar. A HostGator confere tudo de novo do outro lado."""
    assert s["versao"] == 1 and s["condicao"] and set(s["textos"]) == {"morador", "visitante", "surfista"}
    assert s["mar"] is None or 0 < s["mar"]["altura"] < 14
    assert s["mar"] is None or (s["mar"]["tipo"] == "medido") == (s["mar"]["fonte"] in MAR.BOIAS)      # modelo nunca se passa por medicao
    assert all(hora(a["fim"]) > hora(s["atualizado"]) for a in s["avisos"]["lista"])
    for x in (s["previsao"] or {}).get("horas", []):
        assert 0 <= x["altura"] < 20 and (x["segundo"] is None or 0 <= x["segundo"] < 20)
    json.dumps(s)


def main():
    agora = dt.datetime.now(UTC)
    rede = dict(agua=lambda ant: AG.coleta(agora, ant), boia=lambda k: MAR.busca_boia(k, agora), noaa=lambda ant: NOAA.coleta(agora, ant), gfs=lambda ant: GFS.coleta(agora, ant), ecmwf=lambda ant: EC.coleta(agora, ant), metar=lambda: baixa_json(TP.METAR), inpe=lambda: baixa(MAR.INPE),
                om_mar=lambda: baixa_json(MAR.OM_MAR), om_tempo=lambda: baixa_json(TP.OM_TEMPO), estacao=lambda: baixa_json(TP.ESTACAO),
                previsao_inmet=lambda: baixa_json(TP.PREVISAO), idap=lambda: grande(AV.IDAP), inmet=lambda: baixa_json(AV.INMET),
                marinha=lambda: baixa(AV.MARINHA).decode("utf-8", "replace"))
    s, E = roda(agora, le_json(D + "/estado.json"), None, rede)
    valida(s)
    arq = AV.arquiva(le_json(D + "/arquivo.json", []), E["avisos"], agora)
    grava(E, D + "/estado.json"); grava(arq, D + "/arquivo.json"); grava_texto(AV.em_csv(arq), D + "/avisos.csv")
    grava(s, D + "/site.json")                                             # por ultimo: e o arquivo que o site le
    print(json.dumps(dict(atualizado=s["atualizado"], condicao=s["condicao"], mar=(s["mar"] or {}).get("fonte"), altura=(s["mar"] or {}).get("altura"),
                          gatilho=s["gatilho"]["ativo"], previsao=(s["previsao"] or {}).get("fonte"), avisos=len(s["avisos"]["lista"]), sem_verificar=s["avisos"]["sem_verificar"]), ensure_ascii=False))
    resumo = os.environ.get("GITHUB_STEP_SUMMARY")                         # quadro que aparece na pagina da execucao no GitHub
    if resumo:
        ok = lambda f: "ok" if not f.get("erro") else "FALHOU: " + str(f["erro"]).replace("|", "/")
        with open(resumo, "a", encoding="utf-8") as f:
            f.write("## Mar agora: %s\n\nCondição: **%s** · Open-Meteo no lugar da boia: **%s**\n\n| Fonte | Situação |\n|---|---|\n" % (
                "%s m, %s" % (s["mar"]["altura"], s["mar"]["fonte_txt"]) if s["mar"] else "sem dado", s["condicao"], "sim, porque " + str(s["gatilho"]["motivo"]) if s["gatilho"]["ativo"] else "não"))
            f.writelines("| %s | %s |\n" % (k, ok(v)) for k, v in sorted(E["fontes"].items()))
    if not s["mar"] and len(s["avisos"]["sem_verificar"]) == 3:
        sys.exit("nada respondeu nesta rodada")


if __name__ == "__main__":
    main()
