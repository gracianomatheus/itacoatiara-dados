"""Junta tudo e decide a condicao do dia. Os textos do site saem daqui, sempre a partir do dado."""
import datetime as dt
from .comum import BRT, hora, rumo
from .mar import energia
from .tempo import subindo

DIA = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
MES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
CARDEAL = dict(N="norte", NE="nordeste", E="leste", SE="sudeste", S="sul", SW="sudoeste", W="oeste", NW="noroeste")


def br(x, c=1):
    return ("%.*f" % (c, x)).replace(".", ",")


def data_longa(d):
    d = dt.date.fromisoformat(d)
    return "%d de %s" % (d.day, MES[d.month - 1])


def vento_pronto(v):
    if not v:
        return None
    r = None if v.get("direcao") is None else rumo(v["direcao"])
    # a praia olha para o sul: N, NE e NW sopram da terra; S, SE e SW sopram do mar
    return dict(v, rumo=r, lado=None if not r else "terral" if r in ("N", "NE", "NW") else "maral" if r in ("S", "SE", "SW") else "lateral")


def agua(manual, agora):
    """A classificacao vale ate a proxima analise, sempre com o dia da medicao na tela. So depois de 30 dias vira 'sem dado'."""
    m = manual or {}
    try:
        c = dt.date.fromisoformat(m.get("coleta", ""))
        r = {"propria": "própria", "própria": "própria", "impropria": "imprópria", "imprópria": "imprópria"}[str(m.get("resultado", "")).strip().lower()]
    except (ValueError, KeyError, TypeError):
        return dict(situacao="sem dado", coleta=None, ultima=None, enterococos=None, pontos=[], url=None)
    idade = (agora.astimezone(BRT).date() - c).days
    return dict(situacao=r if 0 <= idade <= 30 else "sem dado", coleta=c.isoformat(), ultima=r, enterococos=m.get("enterococos"),
                pontos=[dict(codigo=p["codigo"], local=p["local"], resultado=p["resultado"].replace("propria", "própria")) for p in m.get("pontos") or []], url=m.get("url"))


def tamanho(h):
    return "liso" if h < 0.5 else "pequeno" if h < 1 else "com onda" if h < 1.5 else "grande"


def condicao(d, agora):
    av = [a for a in d["avisos"] if hora(a["inicio"]) <= agora < hora(a["fim"])]
    tem = lambda tipos, g: any(a["tipo"] in tipos and a["gravidade"] >= g for a in av)
    mar, v = d["mar"], d["vento"] or {}
    if tem(("chuva", "vento", "outro"), 3):
        return "temporal"
    if tem(("ressaca",), 1):
        return "ressaca"
    if not mar:
        return "sem-coleta"
    if d["agua"]["situacao"] == "imprópria":
        return "impropria"
    if tem(("calor",), 2):
        return "calor"
    if tem(("chuva",), 1):
        return "chuva"
    h = mar["altura"]
    if h >= 1.5:
        return "mar-grande"
    if (v.get("kmh") or 0) >= 30 or ((v.get("kmh") or 0) >= 20 and v.get("lado") == "maral"):
        return "mar-mexido"
    if (d["chuva24"] or {}).get("mm", 0) >= 10:
        return "choveu-ontem"
    if d["agua"]["situacao"] == "sem dado":
        return "agua-sem-dado"
    brando = v.get("kmh") is not None and (v["kmh"] < 15 or (v.get("lado") == "terral" and v["kmh"] < 25)) and v.get("lado") != "maral"
    if h < 0.5 and brando and subindo(d["mare"], agora) and (d["chuva24"] or {}).get("mm", 99) < 1 and not av:
        return "itacoaradise"
    return "dia-bom"


def nota(d):
    """1 a 5. Ainda sem calibragem: so aparece quando o veredito for ligado."""
    m, v = d["mar"], d["vento"] or {}
    if not m or m["altura"] < 0.5:
        return 1
    n = 2 if m["altura"] < 1 else 3 if m["altura"] < 1.5 else 4
    p = m["periodo"] or 0
    n += (1 if p >= 12 and n > 2 else 0) - (1 if p < 8 else 0) - (1 if v.get("lado") == "maral" and (v.get("kmh") or 0) >= 15 else 0)
    return max(1, min(5, n))


def textos(k, d, ligado, agora):
    """Titulos e frases dos tres perfis. ligado = veredito publicado."""
    m, a, v = d["mar"], d["agua"], d["vento"] or {}
    h = m["altura"] if m else None
    ond = None if not m else "%s m" % br(h)
    T = tamanho(h).upper() if m else ""
    ult = "Última análise do INEA: %s, %s." % (data_longa(a["coleta"]), a["ultima"]) if a["coleta"] else "Ainda não há análise do INEA cadastrada."
    puxa = "A praia principal puxa: banho na Prainha ou no raso."
    ventos = "" if v.get("kmh") is None else "vento %s" % ("de %s" % CARDEAL[v["rumo"]] if v.get("rumo") else "fraco" if v["kmh"] < 12 else "de %d km/h" % v["kmh"])
    propria = a["situacao"] == "própria"
    ruins = [p["local"] for p in a.get("pontos") or [] if p["resultado"] == "imprópria"]
    onde = " O resultado ruim foi em um dos dois pontos de coleta, em frente à %s." % ruins[0] if len(ruins) == 1 else ""
    M = dict(
        temporal=("TEMPORAL", "Fique em casa. Se mora perto de encosta e a sirene tocar, vá para o ponto de apoio."),
        ressaca=("RESSACA", "Não entre no mar, não fique na beira nem suba a Pedra do Pampo. A onda pode bater lá em cima e levar você."),
        impropria=("IMPRÓPRIA", "Não entre na água, nem na Prainha. Aproveite a areia. Resultado da análise do INEA de %s.%s" % (data_longa(a["coleta"]) if a["coleta"] else "", onde)),
        calor=("CALOR EXTREMO", "Evite a areia e o sol das 10h às 16h. Beba água mesmo sem sede e cuide de crianças, idosos e animais."),
        chuva=("DIA DE CHUVA", "Há aviso oficial de chuva. Resolva a rua cedo e saia da água se trovejar."),
        **{"sem-coleta": ("SEM DADO DO MAR", "Não temos leitura recente do mar. Preferimos não dizer como está a praia com informação velha."),
           "mar-grande": ("MAR GRANDE", "Ondas de %s. Banho não: a praia principal quebra com força na beira. É dia de assistir ao surfe." % ond),
           "mar-mexido": ("MAR MEXIDO", "%s de %s km/h e ondas de %s. Melhor caminhar do que mergulhar." % ((ventos or "vento").capitalize(), v.get("kmh"), ond)),
           "choveu-ontem": ("CHOVEU ONTEM", "%s O INEA recomenda evitar o banho nas primeiras 24 horas depois da chuva." % ("Na última medição a água estava própria, mas choveu." if propria else "A água está sem medição recente e choveu.")),
           "agua-sem-dado": ("MAR " + T, "Ondas de %s, mas a água está sem medição recente. %s" % (ond, ult)),
           "itacoaradise": ("ITACOARADISE", "Mar liso, vento fraco, sem chuva e água própria. Dia raro: bom para banho no raso e na Prainha."),
           "dia-bom": ("DIA BOM", "Ondas de %s e água %s. %s" % (ond, a["situacao"], puxa))})[k]
    V = dict(   # pergunta, palavra grande, segunda linha, frase
        temporal=("Vale a viagem hoje?", "NÃO", "TEMPORAL", "Não venha agora. Se já está no bairro, fique num lugar fechado, longe da praia, das trilhas e das encostas."),
        ressaca=("Vale a viagem hoje?", "NÃO", "MAR DE RESSACA", "Não entre no mar nem suba a Pedra do Pampo. A onda pode varrer a areia e a pedra de repente."),
        impropria=("Vale a viagem hoje?", "TALVEZ", "ÁGUA IMPRÓPRIA", "Não entre na água, nem na Prainha. Aproveite a areia, a trilha e os quiosques. Análise do INEA de %s.%s" % (data_longa(a["coleta"]) if a["coleta"] else "", onde)),
        calor=("Vale a viagem hoje?", "SÓ CEDO", "CALOR EXTREMO", "Venha antes das 10h ou depois das 16h. Traga água, chapéu e protetor, e deixe a trilha para outro dia."),
        chuva=("Vale a viagem hoje?", "NÃO", "MELHOR OUTRO DIA", "Há aviso oficial de chuva. Se já estiver na praia, saia da água ao primeiro trovão."),
        **{"sem-coleta": ("Vale a viagem hoje?", "SEM DADO", "CONFIRA ANTES", "Não temos leitura recente do mar. Antes de sair, confira a previsão e as condições no local."),
           "mar-grande": ("Vale a viagem hoje?", "TALVEZ", "SÓ PRA OLHAR", "Mar grande: ondas de %s, perigosas para banho. Venha pela vista e pelo surfe." % ond),
           "mar-mexido": ("Vale a viagem hoje?", "TALVEZ", "SÓ PARA PASSEAR", "%s e mar agitado. Vale pela vista, não pelo banho." % (ventos or "vento forte").capitalize()),
           "choveu-ontem": ("Vale a viagem hoje?", "TALVEZ", "ESPERE PRA NADAR", M[1]),
           "agua-sem-dado": ("Vale a viagem hoje?", "TALVEZ", "ÁGUA SEM MEDIÇÃO", "Mar %s, mas sem medição recente da água. %s" % (T.lower(), ult)),
           "itacoaradise": ("Vale a viagem hoje?", "SIM", "ITACOARADISE", "Mar liso e água própria. Não há barracas fixas na areia: leve água, protetor e o seu lixo de volta."),
           "dia-bom": ("Vale a viagem hoje?", "SIM", "COM CUIDADO", "Ondas de %s. A praia principal puxa mesmo em dia assim: banho só na Prainha ou no raso." % ond)})[k]
    if not ligado:                                                         # sem veredito: so descreve
        MOR = {"dia-bom": "MAR " + T, "itacoaradise": "MAR LISO"}
        VIS = {"impropria": ("ÁGUA", "IMPRÓPRIA"), "calor": ("CALOR", "EXTREMO"), "chuva": ("CHUVA", "AVISO OFICIAL"), "mar-grande": ("MAR", "GRANDE"),
               "mar-mexido": ("MAR", "MEXIDO"), "choveu-ontem": ("CHOVEU", "ONTEM"), "agua-sem-dado": ("ÁGUA", "SEM MEDIÇÃO"), "itacoaradise": ("MAR", "LISO"), "dia-bom": ("MAR", T)}
        M = (MOR.get(k, M[0]), M[1] if k != "itacoaradise" else "Ondas de %s e água própria. %s" % (ond, puxa))
        if k in VIS:
            V = ("Como está a praia hoje?",) + VIS[k] + (V[3] if k != "itacoaradise" else "Ondas de %s e água própria. Mesmo com mar liso, prefira a Prainha ou o raso." % ond,)
    # nada grave pode ficar escondido atras de outra condicao
    extra = []
    if a["situacao"] == "imprópria" and k != "impropria":
        extra.append("A água está imprópria: não entre no mar.")
    if h is not None and h >= 1.5 and k in ("calor", "chuva", "impropria"):
        extra.append("O mar está grande, com ondas de %s." % ond)
    if any(x["tipo"] == "calor" and x["gravidade"] >= 2 for x in d["avisos"] if hora(x["inicio"]) <= agora) and k not in ("calor", "temporal"):
        extra.append("Calor extremo: evite o sol das 10h às 16h.")
    x = " " + " ".join(extra) if extra else ""
    # surfista
    s, vg = (m or {}).get("swell"), (m or {}).get("vaga")
    dom = max([p for p in (s, vg) if p and p.get("periodo")], key=lambda p: p["altura"], default=None)
    fr = []
    if m:
        if dom and dom.get("direcao") is not None:
            fr.append("%s de %s, %s m e %d s." % ("Swell" if dom is s else "Vaga de vento", CARDEAL[rumo(dom["direcao"])], br(dom["altura"]), round(dom["periodo"])))
        else:
            fr.append("Ondas de %s." % ond)
        if v.get("rumo"):
            fr.append("Vento %s de %d km/h%s." % (CARDEAL[v["rumo"]], v["kmh"], ", " + {"terral": "terral: alisa a onda", "maral": "do mar: mexe a onda", "lateral": "de lado"}[v["lado"]]))
    if k == "temporal":
        S = ("TEMPORAL", "Fora da água: raio atinge quem está no mar e na areia.")
    elif k == "ressaca":
        S = ("RESSACA", " ".join(fr) + " Só para quem tem muita experiência." if m else "Aviso oficial de ressaca. Só para quem tem muita experiência.")
    elif not m:
        S = ("SEM DADO", "Não temos leitura recente. Com dado velho, o site não diz se tem onda.")
    else:
        n = nota(d)
        t = ("FLAT" if h < 0.5 else "MAR MEXIDO" if k == "mar-mexido" else "DIA DE ONDA" if n >= 4 else "DÁ PRA CAIR") if ligado else ("MAR MEXIDO" if k == "mar-mexido" else "MAR " + T)
        S = (t, " ".join(fr) + (" Água imprópria na última análise do INEA." if a["situacao"] == "imprópria" else "") + (" Calor extremo: evite das 10h às 16h." if k == "calor" else ""))
    return dict(morador=dict(titulo=M[0], frase=M[1] + x), visitante=dict(pergunta=V[0], grande=V[1], sub=V[2], frase=V[3] + x), surfista=dict(titulo=S[0], frase=S[1]))


def boia_pronta(b):
    r = lambda x: None if not x else dict(x, rumo=None if x.get("direcao") is None else rumo(x["direcao"]))
    return dict(r(b), swell=r(b.get("swell")), vaga=r(b.get("vaga")), vento=vento_pronto(b.get("vento")))


def sem_calor(d, agora, ligado):
    """No dia de calor extremo, o site so mostra a tela vermelha das 9h30 as 17h. Fora disso usa esta condicao: a do mar, sem o calor."""
    x = dict(d, avisos=[a for a in d["avisos"] if a["tipo"] != "calor"])
    k = condicao(x, agora)
    k = "dia-bom" if k == "itacoaradise" else k                            # com aviso em vigor nao e dia de Itacoaradise
    return dict(condicao=k, textos=textos(k, x, ligado, agora))


def site(d, agora, ligado, vai=False):
    from . import falas
    k = condicao(d, agora)
    m = d["mar"]
    if m:
        m = dict(m, rumo=None if m.get("direcao") is None else rumo(m["direcao"]), tamanho=tamanho(m["altura"]), energia=energia(m["altura"]),
                 potencia=None if not m.get("periodo") else round(0.49 * m["altura"] ** 2 * m["periodo"], 1))
        for p in ("swell", "vaga"):
            if m.get(p):
                m[p] = dict(m[p], rumo=None if m[p].get("direcao") is None else rumo(m[p]["direcao"]))
        m.pop("vento", None)
    faixa = [a for a in d["avisos"] if hora(a["inicio"]) <= agora]
    return dict(versao=1, atualizado=hora(agora).isoformat(timespec="minutes"), veredito_publicado=ligado, condicao=k, textos=textos(k, d, ligado, agora), sem_calor=sem_calor(d, agora, ligado) if k == "calor" else None, v4=falas.pacote(d, agora, vai),
                nota=nota(d) if ligado else None, mar=m, vento=d["vento"], tempo=d["tempo"], chuva24=d["chuva24"], agua=d["agua"], mare=d["mare"], sol=d["sol"],
                previsao=d["previsao"], avisos=dict(lista=d["avisos"], sem_verificar=d["sem_verificar"]), fontes=d["fontes"])
