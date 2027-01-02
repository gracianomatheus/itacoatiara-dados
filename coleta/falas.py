"""Textos da versao 4 do site, revisados com o Matheus em 01 e 02/01/2027. Vao no campo v4; o campo textos, da versao 3, segue igual ate a troca do site."""
from .comum import BRT, hora, rumo
from . import motor as M

CARD = M.CARDEAL


def tamanho(h):
    """O corte do mar liso usa o mesmo numero que aparece na tela: 0,4 m ja nao e liso."""
    return "liso" if float("%.1f" % h) < 0.4 else "pequena" if h < 1 else "media" if h < 1.5 else "grande"


TIT = dict(liso=("MAR", "LISO"), pequena=("ONDAS", "PEQUENAS"), media=("ONDAS", "MÉDIAS"))
ATREVA = ("NEM", "SE ATREVA!")


def de_dia(d, agora):
    s = d.get("sol") or {}
    try:
        return s["nasce"] <= agora.astimezone(BRT).strftime("%H:%M") < s["poe"]
    except (KeyError, TypeError):
        return False


def condicao(d, agora, vai):
    """itacoaradise, aqui, quer dizer HOJE VAI DAR PRAIA: tudo a favor, de dia, e so com a chave ligada."""
    k = M.condicao(d, agora)
    if k == "itacoaradise" and not (vai and tamanho(d["mar"]["altura"]) == "liso" and de_dia(d, agora)):
        return "dia-bom"
    return k


def textos(k, d, agora):
    m, a, v = d["mar"], d["agua"], d["vento"] or {}
    h = m["altura"] if m else None
    ond = None if h is None else "Ondas de %s m" % M.br(h)
    T = None if h is None else TIT.get(tamanho(h), ATREVA)
    dia = M.data_longa(a["coleta"]) if a["coleta"] else ""
    ruins = [p["local"] for p in a.get("pontos") or [] if p["resultado"] == "imprópria"]
    onde = " O resultado ruim foi em um dos dois pontos de coleta, em frente à %s." % ruins[0] if len(ruins) == 1 else ""
    vento = "O vento%s" % (" " + CARD[v["rumo"]] if v.get("rumo") else "")
    suja = "A água está suja e pode fazer mal. Não entre no mar, nem na Prainha. %s Análise do INEA de " + dia + "." + onde
    chuva = "Choveu nas últimas 24 horas, e a chuva leva sujeira para o mar. O INEA recomenda esperar 24 horas para entrar na água."
    sem_agua = "%s. Não sabemos se a água está limpa: %s" % (ond, "a última análise do INEA é de %s. Naquele dia, estava %s para banho." % (dia, a["ultima"]) if dia else "ainda não temos análise do INEA.")
    vai = "Mar liso, vento fraco e água própria para banho. Confira se a BANDEIRA VERDE está na praia indicada pelos guarda-vidas. Se sim, dá pra entrar no mar. Dia raro no Praião, aproveite!"
    liso = "%s e água própria para banho. Se tiver BANDEIRA VERDE, aproveite o Praião! Prefere mais tranquilidade? Vá na Prainha." % ond if h is not None and tamanho(h) == "liso" else None      # texto do Matheus, 01/01/2027
    mor = {
        "temporal": ("TEMPORAL", "Fique em casa. Se você mora perto de encosta e a sirene tocar, vá para o ponto de apoio da Defesa Civil. Dúvida ou perigo: ligue 199."),
        "ressaca": ("RESSACA", "Não entre no mar, não fique na beira nem suba a Pedra do Pampo. A onda pode bater lá em cima e levar você."),
        "impropria": ("ÁGUA IMPRÓPRIA", suja % "Aproveite a areia."),
        "calor": ("CALOR EXTREMO", "Evite a areia e o sol das 10h às 16h. Beba água mesmo sem sede e cuide de crianças, idosos e animais."),
        "chuva": ("AVISO DE CHUVA", "Há aviso oficial: pode chover forte. Se trovejar, saia da água e da areia."),
        "sem-coleta": ("SEM DADO DO MAR", "Estamos sem leitura recente do mar. Por isso, não dizemos como está a praia agora."),
        "mar-grande": (" ".join(ATREVA), "%s. Não entre no mar: a onda quebra com força na beira. É dia de assistir ao surfe." % ond),
        "mar-mexido": ("MAR MEXIDO", "%s, de %s km/h, deixou o mar agitado. %s. Melhor caminhar do que mergulhar." % (vento, v.get("kmh"), ond)),
        "choveu-ontem": ("CHUVA RECENTE", chuva),
        "agua-sem-dado": (" ".join(T or ()), sem_agua),
        "itacoaradise": ("HOJE VAI DAR PRAIA", vai),
        "dia-bom": (" ".join(T or ()), liso or "%s e água própria para banho. O Praião tem correnteza forte: entre só na Prainha." % ond),
    }[k]
    P, W = "Como está a praia hoje?", "Vale a viagem hoje?"
    vis = {
        "temporal": (W, "NÃO", "TEMPORAL", "Não venha agora. Se já está no bairro, fique num lugar fechado, longe da praia, das trilhas e das encostas."),
        "ressaca": (W, "NÃO", "MAR DE RESSACA", "Ressaca é mar muito forte e perigoso. Não entre na água, não fique na beira nem suba a Pedra do Pampo: a onda pode levar você."),
        "impropria": (P, "ÁGUA", "IMPRÓPRIA", suja % "Aproveite a areia, a trilha e os quiosques."),
        "calor": (P, "CALOR", "EXTREMO", "Deixe para vir depois das 16h. Traga água, chapéu e protetor, e faça a trilha outro dia."),
        "chuva": (P, "CHUVA", "AVISO OFICIAL", "Há aviso oficial: pode chover forte. Se estiver na praia, saia da água e da areia ao primeiro trovão."),
        "sem-coleta": (P, "SEM DADO", "CONFIRA ANTES", "Estamos sem leitura recente do mar. Antes de sair, veja a previsão do tempo."),
        "mar-grande": (P,) + ATREVA + ("%s. É perigoso entrar no mar. Venha pela vista e para ver o surfe." % ond,),
        "mar-mexido": (P, "MAR", "MEXIDO", "%s deixou o mar agitado. Venha pela vista, não pelo banho." % vento),
        "choveu-ontem": (P, "CHUVA", "RECENTE", chuva),
        "agua-sem-dado": (P, "ÁGUA", "SEM MEDIÇÃO", sem_agua),
        "itacoaradise": (P, "HOJE", "VAI DAR PRAIA", vai),
        "dia-bom": (P,) + (T or ("", "")) + (liso or "%s. Mesmo em dia assim, o Praião, que é a praia principal, tem correnteza forte. Entre só na Prainha, à direita de quem olha para o mar." % ond,),
    }[k]
    # nada grave pode ficar escondido atras de outra condicao
    extra = []
    if a["situacao"] == "imprópria" and k != "impropria":
        extra.append("A água está imprópria: não entre no mar.")
    if h is not None and h >= 1.5 and k in ("calor", "chuva", "impropria"):
        extra.append("O mar está grande, com ondas de %s m." % M.br(h))
    if any(x["tipo"] == "calor" and x["gravidade"] >= 2 and hora(x["inicio"]) <= agora for x in d["avisos"]) and k not in ("calor", "temporal"):
        extra.append("Calor extremo: evite o sol das 10h às 16h.")
    x = " " + " ".join(extra) if extra else ""
    s, vg = (m or {}).get("swell"), (m or {}).get("vaga")
    dom = max([p for p in (s, vg) if p and p.get("periodo")], key=lambda p: p["altura"], default=None)
    fr = []
    if m:
        if dom and dom.get("direcao") is not None:
            r, alt, per = CARD[rumo(dom["direcao"])], M.br(dom["altura"]), round(dom["periodo"])
            fr.append("Swell de %s: ondas de %s m a cada %d segundos." % (r, alt, per) if dom is s else "Ondas de %s m, formadas pelo vento, vindas do %s, a cada %d segundos." % (alt, r, per))
        else:
            fr.append(ond + ".")
        if v.get("rumo"):
            fr.append("Vento %s de %d km/h, %s." % (CARD[v["rumo"]], v["kmh"], dict(terral="da terra para o mar (terral): deixa a onda lisa", maral="do mar para a terra (maral)" + (": bagunça a onda" if v["kmh"] >= 12 else ", mas fraco: mexe pouco na onda"), lateral="de lado para a praia")[v["lado"]]))
    exp = "Hoje é só para quem tem muita experiência."
    if k == "temporal":
        S = ("TEMPORAL", "Fora da água: raio atinge quem está no mar e na areia.")
    elif k == "ressaca":
        S = ("RESSACA", " ".join(fr or ["Aviso oficial de ressaca."]) + " " + exp)
    elif not m:
        S = ("SEM DADO", "Não temos leitura recente. Com dado velho, o site não diz se tem onda.")
    else:
        S = ("MAR MEXIDO" if k == "mar-mexido" else "MAR GRANDE" if h >= 1.5 else " ".join(T),
             " ".join(fr) + (" Água imprópria na última análise do INEA." if a["situacao"] == "imprópria" else "") + (" Calor extremo: evite das 10h às 16h." if k == "calor" else ""))
    return dict(morador=dict(titulo=mor[0], frase=mor[1] + x), visitante=dict(pergunta=vis[0], grande=vis[1], sub=vis[2], frase=vis[3] + x), surfista=dict(titulo=S[0], frase=S[1]))


def pacote(d, agora, vai):
    """reserva: a tela que o site usa quando a condicao vence entre uma coleta e outra (fora do horario do calor, a noite, com a mare vazando)."""
    k = condicao(d, agora, vai)
    res = None
    if k in ("calor", "itacoaradise"):
        x = dict(d, avisos=[a for a in d["avisos"] if a["tipo"] != "calor"])
        kr = condicao(x, agora, False)
        res = dict(condicao=kr, textos=textos(kr, x, agora))
    return dict(condicao=k, textos=textos(k, d, agora), reserva=res)
