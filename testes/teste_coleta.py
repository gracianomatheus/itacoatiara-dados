"""python3 -m unittest testes.teste_coleta   (nao usa a internet)

Reais, gravados em 27 e 28/12/2026: boias, INPE, Idap, avisos, estacao e previsao do INMET (campos), GRIB da NOAA (ondas e vento), previsoes do dia 28.
Montados a partir do formato conhecido: pagina da Marinha, Open-Meteo, GRIB do ECMWF e boletim do INEA (trechos copiados do no. 85, de 21/12/2026).
"""
import base64, copy, datetime as dt, io, json, os, unittest, zlib
from unittest import mock
from coleta import agua as AG, avisos as AV, conferencia as CF, ecmwf, gfs, mar as MAR, motor, noaa, tempo as TP
from coleta.__main__ import roda, valida
from coleta.comum import UTC, FonteFalhou, hora

P = os.path.join(os.path.dirname(__file__), "amostras")
import pathlib
txt = lambda n: pathlib.Path(P, n).read_text(encoding="utf-8")
js = lambda n: json.loads(txt(n))
AGORA = dt.datetime(2026, 12, 28, 14, 0, tzinfo=UTC)                       # 11h em Niteroi


def om_mar(agora=AGORA, h=0.5):
    t0 = int(agora.replace(hour=3, minute=0).timestamp()) - 86400
    T = [t0 + 3600 * i for i in range(240)]
    import math
    return dict(hourly=dict(time=T, wave_height=[h] * 240, wave_direction=[145] * 240, wave_period=[7.8] * 240, swell_wave_height=[h * .8] * 240, swell_wave_direction=[150] * 240,
                            swell_wave_period=[9.5] * 240, wind_wave_height=[.2] * 240, wind_wave_direction=[90] * 240, wind_wave_period=[3] * 240, sea_surface_temperature=[23.4] * 240,
                            sea_level_height_msl=[math.sin((t - t0) / 44712 * 2 * math.pi) for t in T]))


def om_tempo(agora=AGORA, chuva=0):
    t0 = int(agora.replace(hour=0, minute=0).timestamp()) - 86400
    return dict(current=dict(time=int(agora.timestamp()), temperature_2m=28.4, weather_code=2, wind_speed_10m=11, wind_direction_10m=60),
                hourly=dict(time=[t0 + 3600 * i for i in range(48)], precipitation=[chuva] * 48))


def previsao_inmet(agora=AGORA):
    p = dict(uf="RJ", entidade="Niterói", resumo="Muitas nuvens", tempo="", temp_max=32, temp_min=25, dir_vento="S-SW", int_vento="Fracos", nascer="05h08", ocaso="18h40")
    return {"3303302": {hora(agora).strftime("%d/%m/%Y"): dict(manha=p, tarde=p, noite=p)}}


def serie_noaa(agora=AGORA, h=0.6):
    c = noaa.ciclos(agora)[0]
    return dict(fonte="noaa", rodada=c.isoformat(), serie=[noaa.ponto(c, p, dict(altura=h, periodo=9, direcao=160, sw_h=h * .9, sw_t=10, sw_d=165, vg_h=.2, vg_t=3, vg_d=80, vento=4, vento_dir=45)) for p in noaa.PASSOS])


def serie_real():
    """Previsoes de 28/12/2026 dos tres modelos, no formato que os coletores devolvem."""
    L = [[float(x) if x else None for x in l.split(";")] for l in txt("previsao-2026-12-28.csv").splitlines()[1:]]
    p = lambda h, t, d: None if not h else dict(altura=h, periodo=t, direcao=d)
    r = lambda d, h: dt.datetime(2026, 12, d, h, tzinfo=UTC).isoformat()
    n = dict(fonte="noaa", rodada=r(28, 12), serie=[dict(t=int(l[0] * 3600), altura=l[1], periodo=l[2], direcao=l[3], swell=p(*l[4:7]), vaga=p(*l[7:10]), vento_kmh=None, vento_dir=None) for l in L])
    g = dict(fonte="gfs", rodada=r(28, 12), serie=[dict(t=int(l[0] * 3600), vento=round(l[11]), direcao=round(l[12]), rajada=round(max(l[11], l[13])), temp=round(l[14]), chuva=0) for l in L if l[11] is not None])
    return n, g, dict(fonte="ecmwf", rodada=r(28, 0), serie=[dict(t=int(l[0] * 3600), altura=l[10]) for l in L])


def serie_gfs(agora=AGORA, v=9, d=45):
    c = noaa.ciclos(agora)[0]
    return dict(fonte="gfs", rodada=c.isoformat(), serie=[dict(t=int((c + dt.timedelta(hours=p)).timestamp()), vento=v, direcao=d, rajada=v + 5, temp=27, chuva=0) for p in gfs.PASSOS])


def serie_ecmwf(agora=AGORA, h=0.6):
    c = ecmwf.ciclos(agora)[0]
    return dict(fonte="ecmwf", rodada=c.isoformat(), serie=[dict(t=int((c + dt.timedelta(hours=p)).timestamp()), altura=h) for p in ecmwf.passos(c)])


def metar(agora=AGORA):
    return [dict(icaoId="SBRJ", obsTime=int(agora.timestamp()) - 600, temp=28, wdir=170, wspd=13, rawOb="METAR SBRJ 282000Z 17013KT 9999 FEW010 28/26 Q1014")]


def link(d="21-12-26"):
    return "https://www.inea.rj.gov.br/wp-content/uploads/2026/12/Niteroi-%s.pdf" % d


def boletim(ia1="P", ia0="P", titulo="21 )4(d)-2(e )5(D)-6(E)-3(Z)-2(E)-3(M)-9(B)-6(R)-6(O)7( )7(d)-2(e )5(202)-2(6"):
    """PDF no formato do INEA: texto picado em pedacos, resultado escrito duas vezes por linha."""
    r = {"P": ("(P)-2(r)14(ó)-11(p)13(r)14(i)-7(a)", "(P)-3(r)4(ó)-4(p)-4(r)4(ia)"), "I": ("(I)6(m)-9(p)13(r)14(ó)-11(p)13(r)14(i)-7(a)", "(Im)13(p)-4(r)4(ó)-4(p)-4(r)4(ia)"), "X": ("(P)-2(r)14(ó)-11(p)13(r)14(i)-7(a)", "(Im)13(p)-4(r)4(ó)-4(p)-4(r)4(ia)"), "-": ("(-)", "(-)")}
    b = lambda x, y, t: "BT\r\n/F2 9.84 Tf\r\n1 0 0 1 %s %s Tm\r\n0 g\r\n0 G\r\n[%s] TJ\r\nET\r\nQ\r\n" % (x, y, t)
    c = b(241.1, 574.32, "(B)-6(O)7(L)-2(E)-3(T)-17(I)7(M)-9( )7(D)-6(E)-3( )7(B)-6(A)22(L)-2(N)-6(E)-3(A)22(B)-6(I)7(L)-2(I)7(D)-6(A)22(D)-6(E)-3( )7(D)-6(E)-3( )7(P)-3(R)-6(A)22(I)7(A)22(S)-3( )7(-)4( )7( )7(N)-6(I)7(T)-17(E)-3(R)-6(Ó)7(I)7( )7(-)4( )7(N)-6(º)-5(85 )4(-)4( )7(%s)" % titulo)
    c += b(255.89, 181.46, "(II)-5(0)-4(0)-4(1)") + b(624.58, 183.5, r["I"][0]) + b(669.34, 181.46, r["I"][1])
    for cod, y, rua, v in (("1", 169.22, "(Ru)-4(a)-4( d)-6(a)-4(s A)-5(z)12(a)-4(léia)-4(s)", ia1), ("0", 156.74, "(Ru)-4(a)-4( d)-6(a)-4(s P)-5(a)-4(p)-4(o)-4(u)-4(las)", ia0)):
        c += b(253.97, y, "(IA)-5(0)-4(0)-4(%s)" % cod) + b(389.21, y, rua) + b(626.38, round(y + 2.04, 2), r[v][0]) + b(674.14, y, r[v][1])
    c += b(126.26, 141.5, "(Balneabilidade Imprópria)") + b(135.86, 129.26, "(\\\\(CONAMA 274/2000\\\\))")
    z = zlib.compress(c.encode("cp1252"))
    return b"%PDF-1.7\r\n4 0 obj\r\n<</Filter/FlateDecode/Length " + str(len(z)).encode() + b">>\r\nstream\r\n" + z + b"\r\nendstream\r\nendobj\r\n6 0 obj\r\n<</Type/XObject/Filter/DCTDecode/Length 4>>\r\nstream\r\nabcd\r\nendstream\r\n%%EOF"


def cai():
    raise OSError("fora do ar")


def rede(agora=AGORA, **troca):
    def anda(L):                                                           # traz as leituras reais para perto de "agora"
        d = agora - AGORA
        return [dict(l, timestamp=(hora(l["timestamp"]) + d).astimezone(UTC).isoformat()) for l in L]
    est = js("inmet-estacao.json"); est["dados"].update(DT_MEDICAO=agora.date().isoformat(), HR_MEDICAO="%02d00" % agora.hour)
    R = dict(ilha=lambda: anda(js("boia-ilha-do-pai.json")), rj4=lambda: anda(js("boia-rj4.json")), noaa=lambda ant: serie_noaa(agora), gfs=lambda ant: serie_gfs(agora), ecmwf=lambda ant: serie_ecmwf(agora), metar=lambda: metar(agora), agua=lambda ant: cai(), inpe=lambda: txt("inpe.xml"), om_mar=lambda: om_mar(agora),
             om_tempo=lambda: om_tempo(agora), estacao=lambda: est, previsao_inmet=lambda: previsao_inmet(agora), idap=lambda: io.BytesIO(b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>1</id></entry></feed>'),
             inmet=lambda: dict(hoje=[], futuro=[]), marinha=lambda: "<p>Nao ha avisos em vigor. SEM AVISO</p>")
    R.update(troca)
    ch = []
    def conta(n):
        f = R[n]
        def g(*a):
            ch.append(n); return f(*a)
        return g
    r = {n: conta(n) for n in R}
    r["boia"] = lambda k: r["ilha" if k == "ilha-do-pai" else "rj4"]()
    r["_"] = ch
    return r


def manual(agua=("propria", "2026-12-22"), veredito=False, avisos=(), mare=None):
    return dict(agua=dict(resultado=agua[0], coleta=agua[1]), config=dict(veredito_publicado=veredito), avisos=dict(avisos=list(avisos)), mare=mare or "nao-existe.csv")


class Gatilho(unittest.TestCase):
    def ve(self, estado=None, agora=AGORA, m=None, **t):
        r = rede(agora, **t); s, E = roda(agora, estado, m or manual(), r); valida(s)
        return s, E, r["_"]

    def test_boia_no_ar(self):
        s, E, c = self.ve()
        self.assertEqual((s["mar"]["fonte"], s["mar"]["tipo"], s["mar"]["altura"], s["mar"]["reserva"]), ("ilha-do-pai", "medido", 0.73, False))
        self.assertEqual((s["mar"]["periodo"], s["mar"]["swell"]["periodo"], s["mar"]["vaga"]["altura"]), (7.11, 12.19, 0.71))
        self.assertFalse(s["gatilho"]["ativo"]); self.assertEqual(s["previsao"]["fonte"], "noaa")

    def test_sem_mare_a_calcular_o_open_meteo_nem_e_chamado(self):
        _, E, _ = self.ve()
        s, _, c = self.ve(E, AGORA + dt.timedelta(minutes=15))
        self.assertNotIn("om_mar", c)

    def test_ilha_do_pai_cai_chama_open_meteo_na_mesma_rodada(self):
        _, E, _ = self.ve()
        s, E, c = self.ve(E, AGORA + dt.timedelta(hours=2), ilha=cai)
        self.assertIn("om_mar", c); self.assertTrue(s["gatilho"]["ativo"])
        self.assertEqual((s["mar"]["fonte"], s["mar"]["tipo"], s["mar"]["reserva"]), ("rj-4", "medido", True))
        self.assertTrue(E["historico_do_gatilho"][0]["ligou"])

    def test_falha_curta_nao_dispara(self):
        _, E, _ = self.ve()
        s, _, _ = self.ve(E, AGORA + dt.timedelta(minutes=45), ilha=cai)
        self.assertFalse(s["gatilho"]["ativo"]); self.assertEqual(s["mar"]["fonte"], "ilha-do-pai")

    def test_as_duas_boias_caem_entra_open_meteo_como_estimativa(self):
        s, _, _ = self.ve(ilha=cai, rj4=cai)
        self.assertEqual((s["mar"]["fonte"], s["mar"]["tipo"], s["mar"]["periodo"]), ("open-meteo", "estimado", 9.5))
        self.assertNotIn("SiMCosta", s["mar"]["fonte_txt"])

    def test_depois_noaa_depois_inpe_depois_nada(self):
        s, _, _ = self.ve(ilha=cai, rj4=cai, om_mar=cai); self.assertEqual(s["mar"]["fonte"], "noaa")
        s, _, _ = self.ve(ilha=cai, rj4=cai, om_mar=cai, noaa=lambda a: cai()); self.assertEqual((s["mar"]["fonte"], s["previsao"]), ("inpe", None))
        s, _, _ = self.ve(ilha=cai, rj4=cai, om_mar=cai, noaa=lambda a: cai(), inpe=cai); self.assertEqual((s["mar"], s["condicao"]), (None, "sem-coleta"))

    def test_volta_sozinho(self):
        _, E, _ = self.ve(ilha=cai)
        s, E, _ = self.ve(E, AGORA + dt.timedelta(minutes=15))
        self.assertEqual((s["mar"]["fonte"], s["gatilho"]["ativo"]), ("ilha-do-pai", False)); self.assertFalse(E["historico_do_gatilho"][0]["ligou"])

    def test_chave_recusada_e_leitura_velha_e_sensor_travado_e_valor_absurdo(self):
        velha = lambda: [dict(l, timestamp=l["timestamp"].replace("T13", "T09")) for l in js("boia-ilha-do-pai.json")]
        base = js("boia-ilha-do-pai.json")[-1]
        trav = lambda: [dict(base, timestamp="2026-12-28T%02d:%02d:00Z" % (11 + i // 6, i % 6 * 10)) for i in range(18)]
        for f in (lambda: dict(error="Unauthorized"), velha, trav, lambda: [dict(base, HM0=99)], lambda: []):
            s, _, c = self.ve(ilha=f, rj4=cai)
            self.assertEqual(s["mar"]["fonte"], "open-meteo", s["gatilho"]); self.assertTrue(s["gatilho"]["motivo"])

    def test_noaa_cai_previsao_vem_do_open_meteo(self):
        s, _, _ = self.ve(noaa=lambda a: cai())
        self.assertEqual((s["previsao"]["fonte"], len(s["previsao"]["dias"]), s["mar"]["fonte"]), ("open-meteo", 8, "ilha-do-pai"))

    def test_rodada_velha_da_noaa_nao_serve(self):
        v = serie_noaa(AGORA - dt.timedelta(days=2)); s, _, _ = self.ve(noaa=lambda a: v)
        self.assertEqual(s["previsao"]["fonte"], "open-meteo")

    def test_vento_sem_direcao_na_boia_usa_a_estacao(self):
        s, _, _ = self.ve(); self.assertEqual((s["vento"]["kmh"], s["vento"]["rumo"], s["vento"]["fonte"]), (13, "N", "INMET, estação Niterói")); self.assertEqual(s["temp_agua"]["valor"], 24.57)

    def test_vento_chuva_e_temperatura_tem_reserva(self):
        s, _, c = self.ve(rj4=cai, estacao=cai, metar=cai, previsao_inmet=cai)
        self.assertEqual((s["vento"]["kmh"], s["tempo"]["temp"], s["tempo"]["resumo"], s["tempo"]["fonte"]), (11, 28, "Sol entre nuvens", "Open-Meteo"))


class Condicao(unittest.TestCase):
    def k(self, m=None, estado=None, **t):
        s, E = roda(AGORA, estado, m or manual(), rede(**t)); valida(s); return s
    boia = staticmethod(lambda h: (lambda: [dict(js("boia-ilha-do-pai.json")[-1], HM0=h, Hsig_sea=h * .3, Hsig_swell=h * .9)]))

    def test_tamanhos(self):
        for h, t in ((0.4, "MAR LISO"), (0.7, "MAR PEQUENO"), (1.2, "MAR COM ONDA"), (1.8, "MAR GRANDE")):
            s = self.k(ilha=self.boia(h)); self.assertEqual((s["textos"]["morador"]["titulo"], s["textos"]["surfista"]["titulo"]), (t, t)); self.assertIsNone(s["nota"])
            self.assertNotIn(s["textos"]["visitante"]["grande"], ("SIM", "TALVEZ"))

    def test_nunca_diz_itacoaradise_com_veredito_desligado(self):
        for h in (.3, .4, .7, 1.2, 2, 3.5):
            self.assertNotRegex(json.dumps(self.k(ilha=self.boia(h))["textos"], ensure_ascii=False), r"ITACOARADISE|DIA DE ONDA|DIA BOM|DÁ PRA CAIR")

    def test_veredito_ligado(self):
        s = self.k(manual(veredito=True), ilha=self.boia(2.0)); self.assertEqual(s["textos"]["surfista"]["titulo"], "DIA DE ONDA"); self.assertEqual(s["nota"], 5)

    def test_textos_da_versao_4(self):
        for h, t in ((.3, "MAR LISO"), (.4, "ONDAS PEQUENAS"), (.9, "ONDAS PEQUENAS"), (1.2, "ONDAS MÉDIAS"), (1.8, "NEM SE ATREVA!")):
            v = self.k(ilha=self.boia(h))["v4"]["textos"]; self.assertEqual(v["morador"]["titulo"], t); self.assertEqual(v["visitante"]["grande"] + " " + v["visitante"]["sub"], t)
            self.assertEqual(v["surfista"]["titulo"], "MAR GRANDE" if h > 1.5 else t); self.assertNotRegex(json.dumps(v, ensure_ascii=False), r"no raso|None|%s|VAI DAR")

    def test_bandeira_verde_so_com_mar_liso(self):
        for h, sim in ((.3, True), (.4, False), (1.2, False), (1.8, False)):
            v = self.k(ilha=self.boia(h))["v4"]["textos"]
            for p in ("morador", "visitante"):
                self.assertEqual("BANDEIRA VERDE" in v[p]["frase"], sim); self.assertEqual("correnteza" in v[p]["frase"], .4 <= h < 1.5)

    def test_maral_fraco_nao_bagunca(self):
        from coleta import falas
        for kmh, t in ((8, "mexe pouco"), (20, "bagunça")):
            d = dict(mar=dict(altura=.8, periodo=7, direcao=180), vento=motor.vento_pronto(dict(kmh=kmh, direcao=180)), avisos=[], agua=dict(situacao="própria", coleta="2026-12-22", ultima="própria", pontos=[]))
            self.assertIn(t, falas.textos("dia-bom", d, AGORA)["surfista"]["frase"])

    def test_hoje_vai_dar_praia_exige_tudo(self):
        from coleta import falas
        base = dict(mar=dict(altura=.3, periodo=7, direcao=180), vento=motor.vento_pronto(dict(kmh=6, direcao=45)), chuva24=dict(mm=0), avisos=[], sol=dict(nasce="05:10", poe="18:39"),
                    agua=dict(situacao="própria", coleta="2026-12-22", ultima="própria", pontos=[]), mare=dict(eventos=[dict(t="2026-12-28T13:00-03:00", tipo="cheia")]))
        quando = dt.datetime(2026, 12, 28, 13, 0, tzinfo=UTC); noite = dt.datetime(2026, 12, 28, 5, 0, tzinfo=UTC)
        p = falas.pacote(base, quando, True); self.assertEqual((p["condicao"], p["textos"]["morador"]["titulo"]), ("itacoaradise", "HOJE VAI DAR PRAIA"))
        self.assertIn("BANDEIRA VERDE", p["textos"]["visitante"]["frase"]); self.assertEqual(p["reserva"]["textos"]["morador"]["titulo"], "MAR LISO")
        for d, q, lig in ((base, quando, False), (base, noite, True), (dict(base, mar=dict(base["mar"], altura=.4)), quando, True), (dict(base, vento=motor.vento_pronto(dict(kmh=16, direcao=180))), quando, True),
                          (dict(base, mare=dict(eventos=[dict(t="2026-12-28T13:00-03:00", tipo="baixa")])), quando, True), (dict(base, chuva24=dict(mm=2)), quando, True), (dict(base, agua=dict(base["agua"], situacao="imprópria")), quando, True),
                          (dict(base, avisos=[dict(tipo="umidade", gravidade=1, inicio="2026-12-28T00:00-03:00", fim="2026-12-28T23:00-03:00")]), quando, True)):
            self.assertNotIn("VAI DAR", json.dumps(falas.pacote(d, q, lig), ensure_ascii=False))

    def test_itacoaradise_exige_tudo(self):
        d = dict(mar=dict(altura=.4), vento=motor.vento_pronto(dict(kmh=6, direcao=45)), chuva24=dict(mm=0), agua=dict(situacao="própria"), avisos=[],
                 mare=dict(eventos=[dict(t="2026-12-28T13:00-03:00", tipo="cheia")]))
        self.assertEqual(motor.condicao(d, AGORA), "itacoaradise")
        for c, v in (("mar", dict(altura=.6)), ("vento", motor.vento_pronto(dict(kmh=8, direcao=180))), ("chuva24", dict(mm=4)), ("chuva24", None), ("vento", None), ("agua", dict(situacao="sem dado")),
                     ("mare", dict(eventos=[dict(t="2026-12-28T13:00-03:00", tipo="baixa")]))):
            self.assertNotEqual(motor.condicao(dict(d, **{c: v}), AGORA), "itacoaradise", c)

    def test_agua(self):
        s = self.k(manual(("impropria", "2026-12-22"))); self.assertEqual((s["condicao"], s["textos"]["morador"]["titulo"]), ("impropria", "IMPRÓPRIA"))
        for q, r in (("propria", "própria"), ("impropria", "imprópria")):                                 # a classificacao fica, com o dia da medicao
            s = self.k(manual((q, "2026-12-01"))); self.assertEqual((s["agua"]["situacao"], s["agua"]["coleta"]), (r, "2026-12-01"))
        s = self.k(manual(("propria", "2026-11-27"))); self.assertEqual((s["condicao"], s["agua"]["situacao"]), ("agua-sem-dado", "sem dado"))
        s = self.k(manual(("", ""))); self.assertEqual(s["agua"]["situacao"], "sem dado"); self.assertNotIn("None", json.dumps(s["textos"]))
        s = self.k(manual(("propria", "2027-05-01"))); self.assertEqual(s["agua"]["situacao"], "sem dado")

    def test_varios_pedidos_juntos(self):
        import threading, time
        from coleta.comum import le_varios, varios
        agora, pico, t, tr, vistos = [0], [0], [], threading.Lock(), {}
        def pega(i):
            with tr:
                agora[0] += 1; pico[0] = max(pico[0], agora[0]); t.append(time.monotonic()); vistos[i] = vistos.get(i, 0) + 1
            time.sleep(.03)
            with tr:
                agora[0] -= 1
            if i == 5 and vistos[i] == 1: raise OSError("tropeco")          # falha uma vez e volta
            if i == 7: raise OSError("sempre fora")
            return b"%d" % i
        r = varios(range(20), pega, .01)
        self.assertEqual(le_varios(range(20), r, lambda i, b: int(b), "X"), [i for i in range(20) if i != 7])
        self.assertLessEqual(pico[0], 4); self.assertGreater(pico[0], 1); self.assertGreater(min(b - a for a, b in zip(sorted(t), sorted(t)[1:])), .005)
        n = []
        r = varios(range(200), lambda i: n.append(i) or cai(), 0)           # fonte fora do ar: desiste cedo
        self.assertLess(len(n), 40)
        with self.assertRaises(FonteFalhou): le_varios(range(200), r, lambda i, b: b, "X")

    def test_boletim_do_inea(self):
        L = lambda **k: AG.le(boletim(**k), link(), AGORA)
        self.assertEqual((L()["coleta"], L()["resultado"], [p["codigo"] for p in L()["pontos"]]), ("2026-12-21", "propria", ["IA001", "IA000"]))
        self.assertEqual((L(ia1="I")["resultado"], L(ia0="I")["resultado"], L(ia1="I", ia0="I")["resultado"]), ("impropria",) * 3)
        self.assertEqual(L(titulo="21 de DEZEMBRO de 2025")["coleta"], "2026-12-21")         # o INEA ja errou o ano no titulo
        for ruim in (dict(titulo="14 de DEZEMBRO de 2026"), dict(ia1="X"), dict(ia0="-")):
            with self.assertRaises(FonteFalhou):
                L(**ruim)
        for pdf, u in ((b"<html>bloqueado</html>", link()), (boletim(), link("21-12-25")), (boletim(), link("99-99-26")), (boletim(), "https://exemplo.com/Niteroi-21-12-26.pdf"), (boletim()[:300], link())):
            with self.assertRaises(FonteFalhou):
                AG.le(pdf, u, AGORA)

    def test_boletim_pelos_dois_caminhos(self):
        pag = ('<a href="%s"><strong>Último Boletim Divulgado</strong></a>' % link()).encode()
        ped = []
        def direto(u, **k):
            ped.append(u); return pag if u == AG.PAGINA else boletim()
        def bloqueia(u, **k):
            raise OSError("timed out")
        copia = lambda u, **k: dict(url=link(), pdf=base64.b64encode(boletim(ia1="I")).decode())
        with mock.patch.object(AG, "baixa", direto), mock.patch.object(AG, "baixa_json", bloqueia):
            r = AG.coleta(AGORA); self.assertEqual(r["resultado"], "propria")
            ped.clear(); self.assertIs(AG.coleta(AGORA, r), r); self.assertEqual(ped, [AG.PAGINA])      # boletim ja lido: nao baixa de novo
        with mock.patch.object(AG, "baixa", bloqueia), mock.patch.object(AG, "baixa_json", copia):
            self.assertEqual(AG.coleta(AGORA)["resultado"], "impropria")
        with mock.patch.object(AG, "baixa", bloqueia), mock.patch.object(AG, "baixa_json", bloqueia):
            with self.assertRaises(FonteFalhou):
                AG.coleta(AGORA)

    def test_agua_lida_sozinha_no_site(self):
        so = manual(("", ""))
        s = self.k(so, agua=lambda a: AG.le(boletim(), link(), AGORA)); self.assertEqual((s["agua"]["situacao"], s["agua"]["coleta"], s["agua"]["url"]), ("própria", "2026-12-21", link()))
        s = self.k(so, agua=lambda a: AG.le(boletim(ia1="I"), link(), AGORA)); self.assertEqual((s["condicao"], s["agua"]["situacao"]), ("impropria", "imprópria"))
        self.assertIn("um dos dois pontos de coleta, em frente à Rua das Azaléias", s["textos"]["morador"]["frase"]); self.assertIn("Azaléias", s["textos"]["visitante"]["frase"])
        s = self.k(so, agua=lambda a: AG.le(boletim(ia1="I", ia0="I"), link(), AGORA)); self.assertNotIn("um dos dois", s["textos"]["morador"]["frase"])
        novo, velho, ruim = manual(("impropria", "2026-12-26")), manual(("impropria", "2026-12-14")), manual(("impropria", "2026-12-21"))
        bom = dict(agua=lambda a: AG.le(boletim(), link(), AGORA))
        self.assertEqual([self.k(m, **bom)["agua"]["situacao"] for m in (novo, velho, ruim)], ["imprópria", "própria", "imprópria"])

    def test_boletim_sobrevive_a_queda_e_vence(self):
        ok = lambda a: AG.le(boletim(), link(), AGORA)
        s, E = roda(AGORA, None, manual(("", "")), rede(agua=ok))
        for dias, espera in ((2, "própria"), (23, "própria"), (24, "sem dado")):                        # 21/12 + 30 dias = 20/01
            d = AGORA + dt.timedelta(days=dias); s, _ = roda(d, copy.deepcopy(E), manual(("", "")), rede(d)); self.assertEqual(s["agua"]["situacao"], espera)

    def test_ressaca_da_marinha(self):
        s = self.k(marinha=lambda: txt("marinha.html"), ilha=self.boia(3.2))
        self.assertEqual(s["condicao"], "ressaca"); self.assertIn("Pedra do Pampo", s["textos"]["morador"]["frase"]); self.assertIn("Pedra do Pampo", s["textos"]["visitante"]["frase"])
        self.assertEqual([a["id"] for a in s["avisos"]["lista"]], ["marinha-871-2026"])
        a = s["avisos"]["lista"][0]; self.assertEqual((a["inicio"], a["fim"], a["ondas"]["max"]), ("2026-12-28T09:00-03:00", "2027-01-01T00:00-03:00", 3.5))

    def test_mar_grande_sem_aviso_nao_cita_o_pampo(self):
        self.assertNotIn("Pampo", json.dumps(self.k(ilha=self.boia(2.8))["textos"], ensure_ascii=False))

    def test_agua_impropria_nunca_fica_escondida(self):
        for t in (dict(marinha=lambda: txt("marinha.html")), dict(ilha=self.boia(2)), dict(ilha=cai, rj4=cai, om_mar=cai, noaa=lambda a: cai(), inpe=cai)):
            s = self.k(manual(("impropria", "2026-12-22")), **t)
            for p in ("morador", "visitante"):
                self.assertRegex(s["textos"][p]["frase"].lower(), "imprópria|não entre na água")

    def test_marinha_bloqueada(self):
        s = self.k(marinha=lambda: "<h1>Executando verificação de segurança</h1>"); self.assertEqual(s["avisos"]["sem_verificar"], ["Marinha"])

    def test_aviso_some_na_hora_e_sobrevive_a_queda_da_fonte(self):
        s, E = roda(AGORA, None, manual(), rede(marinha=lambda: txt("marinha.html")))
        d = AGORA + dt.timedelta(days=1); s, E = roda(d, E, manual(), rede(d, marinha=cai)); self.assertEqual(s["condicao"], "ressaca")
        d = dt.datetime(2027, 1, 1, 3, 1, tzinfo=UTC); s, E = roda(d, E, manual(), rede(d, marinha=cai)); self.assertEqual(s["avisos"]["lista"], [])

    def test_aviso_manual(self):
        a = dict(fonte="Marinha do Brasil", tipo="ressaca", titulo="Aviso de ressaca", inicio="2026-12-28T09:00", fim="2026-12-30T21:00")
        s = self.k(manual(avisos=[a, dict(titulo="incompleto")])); self.assertEqual((s["condicao"], len(s["avisos"]["lista"])), ("ressaca", 1))

    def test_calor_real_de_27_de_dezembro(self):
        ag = dt.datetime(2026, 12, 27, 21, 0, tzinfo=UTC)
        s, E = roda(ag, None, manual(), rede(ag, idap=lambda: io.BytesIO(pathlib.Path(P, "idap.xml").read_bytes()), inmet=lambda: js("inmet-avisos.json")))
        v = s["avisos"]["lista"]; self.assertEqual(s["condicao"], "calor"); self.assertEqual((v[0]["fonte"], v[0]["nivel"], v[0]["tipo"]), ("Defesa Civil de Niterói", 4, "calor"))
        f = s["sem_calor"]; self.assertNotIn(f["condicao"], ("calor", "itacoaradise")); self.assertEqual(set(f["textos"]), {"morador", "visitante", "surfista"}); self.assertNotIn("alor extremo", json.dumps(f, ensure_ascii=False))
        self.assertIn("umidade", {a["tipo"] for a in v} | {"umidade"}); self.assertEqual(sum(a["tipo"] == "calor" and a["fonte"].startswith("Defesa") for a in v), 1)

    def test_choveu(self):
        s = self.k(estacao=cai, metar=cai, om_tempo=lambda: om_tempo(chuva=.5)); self.assertEqual((s["condicao"], s["chuva24"]["mm"]), ("choveu-ontem", 12))


class Partes(unittest.TestCase):
    def test_trechos_da_costa(self):
        for t, r in (("RESSACA ENTRE ILHABELA E SAO JOAO DA BARRA", True), ("ENTRE ARRAIAL DO CABO E VITORIA", False), ("ENTRE LAGUNA E SANTOS", False), ("ÁREA CHARLIE", True), ("ÁREA ALFA", False),
                     ("ENTRE RIO DE JANEIRO E CABO FRIO", True), ("22S044W, 22S041W, 26S041W E 26S044W", True), ("33S030W, 33S020W, 36S020W E 36S030W", False), ("COSTA LESTE", None)):
            self.assertIs(AV.cobre_niteroi(t), r, t)

    def test_marinha_ignora_script_e_versao_em_ingles(self):
        self.assertEqual([a["id"] for a in AV.le_marinha(txt("marinha.html"))], ["marinha-871-2026"])

    def test_mare(self):
        ev = TP.mare_do_modelo(MAR.le_open_meteo(om_mar())["nivel"], AGORA)["eventos"]
        self.assertTrue(all(a["tipo"] != b["tipo"] for a, b in zip(ev, ev[1:])))
        difs = [(hora(b["t"]) - hora(a["t"])).total_seconds() / 3600 for a, b in zip(ev, ev[1:])]; self.assertTrue(all(5.9 < d < 6.5 for d in difs), difs)

    def test_csv_sem_formula(self):
        c = AV.em_csv([dict(inicio="1", fim="2", fonte="x", tipo="y", rotulo="z", titulo="=HYPERLINK(1)", texto=None)]); self.assertIn("'=HYPERLINK", c)

    def test_noaa_grib(self):
        import eccodes as ec, numpy as np
        def msg(disc, cat, n, valor, nivel=None):
            m = ec.codes_grib_new_from_samples("regular_ll_sfc_grib2")
            for k, v in dict(discipline=disc, Ni=3, Nj=3, latitudeOfFirstGridPointInDegrees=-23, longitudeOfFirstGridPointInDegrees=316.75, latitudeOfLastGridPointInDegrees=-23.5, longitudeOfLastGridPointInDegrees=317.25,
                             iDirectionIncrementInDegrees=.25, jDirectionIncrementInDegrees=.25, parameterCategory=cat, parameterNumber=n, typeOfFirstFixedSurface=241 if nivel else 1, bitmapPresent=1, missingValue=9999).items(): ec.codes_set(m, k, v)
            if nivel: ec.codes_set(m, "scaledValueOfFirstFixedSurface", nivel); ec.codes_set(m, "scaleFactorOfFirstFixedSurface", 0)
            v = np.full(9, float(valor)); v[0:3] = 9999; ec.codes_set_values(m, v); b = ec.codes_get_message(m); ec.codes_release(m); return b
        b = msg(10, 0, 3, 1.4) + msg(10, 0, 11, 11) + msg(10, 0, 8, .3, 2) + msg(10, 0, 8, 1.2, 1) + msg(10, 0, 9, 12, 1) + msg(10, 0, 7, 185, 1) + msg(0, 2, 1, 5)
        ped = []
        r = noaa.coleta(AGORA, None, pega=lambda u: ped.append(u) or b, pausa=0)
        x = r["serie"][0]; self.assertEqual((x["altura"], x["periodo"], x["swell"]["altura"], x["swell"]["direcao"], x["vento_kmh"]), (1.4, 11, 1.2, 185, 18)); self.assertEqual(len(ped), 66)
        self.assertIs(noaa.coleta(AGORA, r, pega=cai), r)                  # sem rodada nova nao baixa nada
        with self.assertRaises(Exception): noaa.coleta(AGORA, None, pega=lambda u: b"<html>", pausa=0)

    def test_grib_real_da_noaa(self):
        """Arquivos baixados do NOMADS em 28/12/2026, rodada das 6 e das 12 UTC."""
        b = lambda n: pathlib.Path(P, n).read_bytes()
        self.assertEqual({k: round(v, 2) for k, v in noaa.le_grib(b("noaa-ondas.grib2")).items()}, dict(altura=.49, vento=4.33, vento_dir=203.75))
        x = gfs.ponto(dt.datetime(2026, 12, 28, 12, tzinfo=UTC), 9, gfs.le_grib(b("gfs-vento.grib2")))
        self.assertEqual((x["vento"], x["direcao"], x["rajada"]), (14, 138, 19))

    def test_ecmwf_baixa_so_o_pedaco(self):
        import eccodes as ec, numpy as np
        m = ec.codes_grib_new_from_samples("regular_ll_sfc_grib2")
        for k, v in dict(Ni=1440, Nj=721, latitudeOfFirstGridPointInDegrees=90, longitudeOfFirstGridPointInDegrees=180, latitudeOfLastGridPointInDegrees=-90, longitudeOfLastGridPointInDegrees=179.75,
                         iDirectionIncrementInDegrees=.25, jDirectionIncrementInDegrees=.25, bitsPerValue=16).items(): ec.codes_set(m, k, v)
        v = np.full(1440 * 721, .5); v[(np.repeat(np.linspace(90, -90, 721), 1440) == -23) & (np.tile((180 + np.arange(1440) * .25) % 360, 721) == 317)] = 1.37
        ec.codes_set(m, "packingType", "grid_ccsds"); ec.codes_set_values(m, v); g = ec.codes_get_message(m)
        ped = []
        def pega(u, faixa=None):
            ped.append((u, faixa))
            return g if faixa else b'{"param":"mwd","_offset":0,"_length":5000}\n{"param":"swh","_offset":5000,"_length":%d}\n' % len(g)
        r = ecmwf.coleta(AGORA, None, pega=pega, pausa=0)
        self.assertEqual({x["altura"] for x in r["serie"]}, {1.37}); self.assertEqual(len(r["serie"]), 41); self.assertIn((5000, 4999 + len(g)), [f for _, f in ped])
        self.assertIs(ecmwf.coleta(AGORA, r, pega=cai), r)


class Previsao(unittest.TestCase):
    def test_boia_corrige_e_segundo_modelo_confere(self):
        n, g, e = serie_real(); p = MAR.previsao(AGORA, n, g, e, CF.INICIAL)
        self.assertEqual((len(p["horas"]), len(p["dias"]), p["ajuste"]), (32, 8, 1.42))
        x = next(x for x in p["horas"] if x["t"].startswith("2026-12-29T09"))
        self.assertEqual((x["modelo"], x["segundo"], x["altura"], x["vento"], x["lado"], x["confianca"]), (1.1, 1.0, 1.0, 4, "lateral", "alta"))
        self.assertEqual({x["confianca"] for x in p["horas"]} - {"alta", "media", "baixa"}, set())
        self.assertIn(p["dias"][7]["confianca"], ("media", "baixa")); self.assertIsNone(MAR.confianca(1, None, 1))

    def test_sem_segundo_modelo_e_sem_gfs_continua(self):
        s, E = roda(AGORA, None, manual(), rede(AGORA, ecmwf=lambda a: cai(), gfs=lambda a: cai())); valida(s); p = s["previsao"]
        self.assertEqual((p["fonte"], p["segundo"], p["vento"]["fonte"], p["horas"][5]["confianca"], p["horas"][5]["vento"]), ("noaa", None, "noaa", None, 14))

    def test_noaa_cai_ecmwf_confere_o_open_meteo(self):
        s, E = roda(AGORA, None, manual(), rede(AGORA, noaa=lambda a: cai())); valida(s)
        self.assertEqual((s["previsao"]["fonte"], s["previsao"]["ajuste"], s["previsao"]["segundo"]["fonte"]), ("open-meteo", 1, "ecmwf"))

    def test_correcao_so_troca_com_arquivo_proprio(self):
        ini = AGORA - dt.timedelta(days=60); C = None
        for i in range(60 * 4):                                            # o modelo diz sempre 1,0 m; a boia mede 1,2 m
            t = ini + dt.timedelta(hours=6 * i); r = noaa.ciclos(t)[0]
            C = CF.guarda(C, t, [(t.timestamp() // 10800 * 10800 - 10800 * k, 1.2) for k in (0, 1)], dict(noaa=dict(rodada=r.isoformat(), serie=[dict(t=int(r.timestamp()) + 10800 * k, altura=1.0) for k in range(65)])))
            if i == 20: self.assertEqual(CF.fatores(C, t), CF.INICIAL); self.assertFalse(CF.acerto(C, t, CF.INICIAL)["proprio"])
        f = CF.fatores(C, AGORA); self.assertEqual((f["noaa"], f["ecmwf"]), (1.2, 1.12))
        a = CF.acerto(C, AGORA, f); self.assertTrue(a["proprio"]); self.assertEqual(a["erro"]["1"], 0); self.assertTrue(CF.previsto_ontem(C, AGORA, f))

    def test_metar_entra_quando_boia_e_inmet_caem(self):
        s, E = roda(AGORA, None, manual(), rede(AGORA, rj4=cai, estacao=cai)); valida(s)
        self.assertEqual((s["vento"]["fonte"], s["vento"]["kmh"], s["vento"]["rumo"]), ("METAR, aeroporto Santos Dumont", 24, "S"))

    def test_painel_mostra_leitura_antiga_com_a_hora_dela(self):
        L = [dict(l, timestamp=(hora(l["timestamp"]) - dt.timedelta(hours=9)).astimezone(UTC).isoformat()) for l in js("boia-ilha-do-pai.json")]
        s, E = roda(AGORA, None, manual(), rede(AGORA, ilha=lambda: L)); valida(s)
        self.assertEqual(s["mar"]["fonte"], "rj-4"); b = s["boias"][0]
        self.assertEqual((b["chave"], b["altura"]), ("ilha-do-pai", .73)); self.assertLess(hora(b["hora"]), AGORA - dt.timedelta(hours=8))


if __name__ == "__main__":
    unittest.main()
