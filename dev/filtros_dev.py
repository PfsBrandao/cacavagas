# -*- coding: utf-8 -*-
"""
CaçaVagas Dev — regras de filtragem e encaixe (React / Node / NestJS, mid-senior).

Níveis:
  perfeita   -> cumpre tudo e tem salário confirmado acima do mínimo (aviso imediato)
  boa        -> cumpre tudo mas falta confirmar salário ou deslocações (resumo diário)
  descartada -> falha uma regra (fica escondida; encaixe máximo 25)
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import filtros as F  # noqa: E402

norm = F.norm

# concelhos da Área Metropolitana do Porto (+ freguesias/zonas frequentes nos anúncios)
AMP = ["porto", "oporto", "matosinhos", "maia", "vila nova de gaia", "gaia", "gondomar", "valongo", "ermesinde",
       "povoa de varzim", "vila do conde", "trofa", "santo tirso", "paredes", "espinho", "santa maria da feira",
       "feira", "sao joao da madeira", "oliveira de azemeis", "arouca", "vale de cambra", "leca da palmeira",
       "senhora da hora", "rio tinto", "aguas santas", "sao mamede de infesta", "boavista", "porto district",
       "distrito do porto", "area metropolitana do porto", "grande porto", "greater porto"]

RE_REMOTO = re.compile(r"(100\s?% remot|fully remote|full[- ]remote|remote[- ]first|remote only|work from anywhere|"
                       r"remote \(|\bremote\b|remoto|teletrabalho|trabalho a distancia|home ?office|anywhere)")
RE_REMOTO_FORTE = re.compile(r"(100\s?% remot|fully remote|full[- ]remote|remote[- ]first|remote only|100% remoto|"
                             r"totalmente remoto|remoto a 100|work from anywhere|teletrabalho total|full remoto)")
RE_HIBRIDO = re.compile(r"(hybrid|hibrido|h[ií]brida|regime misto|\d\s?(days?|dias?) (per|por|a|na) (week|semana)"
                        r"( (in|no) (the )?(office|escritorio))?)")
RE_PRESENCIAL = re.compile(r"(on[- ]?site|onsite|presencial|in[- ]office|office[- ]based|no escritorio a tempo inteiro)")
# híbrido "leve": até 2 deslocações por mês
RE_POUCAS_IDAS = re.compile(
    r"((1|2|one|two|uma|duas|um|dois)\s?(x|vez(es)?|times?|days?|dias?|visits?|deslocac\w*|idas?)\s?"
    r"(por|per|a|ao|each|every|/)\s?(month|mes)|once a month|twice a month|monthly (visit|meeting|onsite)|"
    r"mensalmente|1x/mes|2x/mes|occasional (office|visits?|travel)|ocasionalmente|deslocacoes pontuais|"
    r"visitas pontuais|quarterly|trimestral|remote with occasional)")
RE_SO_NOUTRO_PAIS = re.compile(
    r"((us|u\.s\.|usa|united states|canada|uk|united kingdom|germany|netherlands|brazil|latam|india|"
    r"north america|americas)[- ](based )?(only|residents? only|citizens? only)|"
    r"must (be )?(based|located|reside|live|residing) in (the )?(us|u\.s\.|usa|united states|canada|uk|"
    r"united kingdom|germany|netherlands|brazil|latin america|latam|india|north america|americas|"
    r"[a-z]+ state)|(authorized|eligible) to work in (the )?(us|united states|canada|uk)|"
    r"(est|pst|cst|mst|eastern|pacific|central) time zone (required|hours)|"
    r"overlap with (us|est|pst) (hours|time)|\bw-?2\b|green card|us citizen)")
RE_ABERTO = re.compile(r"(anywhere|worldwide|global(ly)?|\beurope\b|european|\bemea\b|\beu\b|eu-based|eu based|"
                       r"\bcet\b|\bcest\b|\bgmt\b|\bwet\b|\butc\s?[+-]?\s?[0-2]\b|portugal|lisbon|porto|"
                       r"any country|any location|location[- ]independent|remote from any)")
RE_TITULO_REGIAO = re.compile(r"(\blatam\b|latin america|\bbrazil|brasil|\bindia\b|\bapac\b|\bus only|\busa\b|"
                              r"\bcanada\b|mexico|argentina|colombia|philippines|\bus\b remote|remote us|"
                              r"\(us\)|- us\b|\bnorth america)")
RE_TITULO_LINGUA = re.compile(r"(developpeur|sviluppatore|desarrollador|entwickler|ontwikkelaar|programista|"
                              r"utvecklare|udvikler|kehittaja|\(h/f\)|\(f/h\)|\(h/m\)|ingeniero|ingenieur)")
RE_CONTRACTOR = re.compile(r"(\bb2b\b|contractor|freelanc|recibos? verdes|prestacao de servicos|independent contractor|"
                           r"\b1099\b|contract role|contract position|day rate|daily rate)")
RE_CONTRATO_TRAB = re.compile(r"(contrato de trabalho|sem termo|efetiv|permanent|full[- ]time employee|"
                              r"employment contract|contrato a termo|integracao nos quadros|quadros da empresa)")
RE_JUNIOR = re.compile(r"(\bjunior\b|\bjr\b|\bintern(ship)?\b|estagi|\btrainee\b|graduate program|entry[- ]level)")
RE_SENIOR = re.compile(r"(\bsenior\b|\bsr\b|\blead\b|\bstaff\b|\bprincipal\b|\bmid\b|\bmid[- ]level\b|\bpleno\b|"
                       r"\bsenior\b|\bii\b|\biii\b)")
RE_ESPANHOL = re.compile(r"((spanish|espanol|castellano) (is )?(required|mandatory|imprescindible|nativo|native|fluent)|"
                         r"(fluent|native|nativo|fluido) (in |en )?(spanish|espanol|castellano))")
RE_DEV = re.compile(r"(develop|engineer|programad|desenvolved|full[- ]?stack|front[- ]?end|back[- ]?end|software|"
                    r"tech lead|arquitet|architect)")

# câmbio aproximado para euros (só para comparar com o mínimo)
CAMBIO = {"EUR": 1.0, "USD": 0.92, "GBP": 1.17, "CHF": 1.05, "CAD": 0.67, "AUD": 0.6, "PLN": 0.23, "SEK": 0.087,
          "DKK": 0.134, "NOK": 0.085, "BRL": 0.17}
RE_DINHEIRO = re.compile(
    r"(?P<moeda1>€|eur|euros?|\$|usd|us\$|£|gbp|chf|cad|aud|pln|sek|dkk|nok)?\s?"
    r"(?P<a>\d{1,3}(?:[.,\s]\d{3})+|\d+(?:[.,]\d+)?)\s?(?P<k>k)?"
    r"(?:\s?(?P<moedaa>€|eur|euros?|usd|gbp|£|\$)(?![a-z]))?"
    r"(?:\s?(?:-|–|—|to|a|ate)\s?(?P<moeda2>€|eur|\$|usd|£|gbp)?\s?"
    r"(?P<b>\d{1,3}(?:[.,\s]\d{3})+|\d+(?:[.,]\d+)?)\s?(?P<k2>k)?)?"
    r"\s?(?P<moeda3>€|eur|euros?|usd|gbp|chf|£|\$)?"
    r"(?P<resto>[^.\n]{0,40})")
SIMBOLOS = {"€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR", "$": "USD", "usd": "USD", "us$": "USD",
            "£": "GBP", "gbp": "GBP", "chf": "CHF", "cad": "CAD", "aud": "AUD", "pln": "PLN", "sek": "SEK",
            "dkk": "DKK", "nok": "NOK"}
RE_CONTEXTO_SALARIO = re.compile(r"(salar|salary|remunerac|vencimento|compensation|\bpay\b|base pay|\bote\b|ordenado|"
                                 r"package|pacote|bruto|gross|annual|anual|per year|/year|/ano|p\.a\.|a year|"
                                 r"per month|/month|/mes|mensal|monthly|€|\$|£)")


def _numero(txt, k):
    t = txt.replace(" ", "")
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", t):
        v = float(re.sub(r"[.,]", "", t))
    else:
        v = float(t.replace(",", "."))
    return v * 1000 if k else v


def salario(texto, pais, dados=None):
    """
    devolve (min_eur_ano, max_eur_ano, texto) ou None.
    dados: valores estruturados da fonte (ex.: RemoteOK salary_min/max em USD por ano)
    """
    if dados and (dados.get("min") or dados.get("max")):
        f = CAMBIO.get(dados.get("moeda", "USD"), 1.0)
        mn, mx = dados.get("min") or dados.get("max"), dados.get("max") or dados.get("min")
        return round(mn * f), round(mx * f), f"{int(mn):,}–{int(mx):,} {dados.get('moeda', 'USD')}/ano".replace(",", ".")
    t = norm(texto or "")[:20000]
    melhores = []
    for m in RE_DINHEIRO.finditer(t):
        moeda = m.group("moeda1") or m.group("moedaa") or m.group("moeda2") or m.group("moeda3")
        k = bool(m.group("k") or m.group("k2"))
        if not moeda and not k:
            continue
        ctx = t[max(0, m.start() - 80):m.end() + 40]
        if not RE_CONTEXTO_SALARIO.search(ctx):
            continue
        if re.match(r"401\s?\(?k", t[m.start("a"):m.start("a") + 7]):
            continue  # plano de reforma americano "401k", não é salário
        try:
            a = _numero(m.group("a"), m.group("k") or (k and not m.group("b")))
            b = _numero(m.group("b"), m.group("k2") or m.group("k")) if m.group("b") else a
        except ValueError:
            continue
        if m.group("b") and m.group("k2") and not m.group("k") and a < 1000:
            a *= 1000  # "50-60k"
        if b < a:
            a, b = b, a
        resto = (m.group("resto") or "") + " " + ctx
        mensal = bool(re.search(r"(/\s?m[eê]s|por mes|per month|/month|mensal|monthly|a month|/m\b|x\s?14|14 meses)",
                                resto))
        diario = bool(re.search(r"(/day|per day|por dia|daily|day rate|/h\b|per hour|por hora|hourly)", resto))
        if diario:
            continue
        if not mensal and b < 15000:
            mensal = 800 <= b <= 15000  # números deste tamanho num anúncio são quase sempre mensais
        if b < 800 or b > 900000:
            continue
        mult = (14 if pais == "PT" or not pais else 12) if mensal else 1
        moeda_c = SIMBOLOS.get((moeda or "€").strip(), "EUR")
        f = CAMBIO.get(moeda_c, 1.0)
        mn, mx = a * mult * f, b * mult * f
        if mx < 10000:
            continue
        melhores.append((round(mn), round(mx), m.group(0).strip()[:60]))
    if not melhores:
        return None
    return max(melhores, key=lambda x: x[1])


def modalidade(texto):
    t = norm(texto)
    if RE_REMOTO_FORTE.search(t):
        return "remoto"
    h = bool(RE_HIBRIDO.search(t))
    r = bool(RE_REMOTO.search(t))
    p = bool(RE_PRESENCIAL.search(t))
    if h:
        return "hibrido"
    if r and not p:
        return "remoto"
    if p:
        return "presencial"
    return None


def na_amp(local, texto=""):
    t = norm(local or "")
    return any(re.search(r"\b" + re.escape(c) + r"\b", t) for c in AMP)


def titulo_ok(titulo, perfil):
    t = norm(titulo)
    if not RE_DEV.search(t):
        return False
    if any(F.contem_termo(t, x) for x in perfil["excluir_titulo"]):
        # "react native" vai pelo filtro de stack; aqui só tira títulos de outras áreas
        return False
    return True


def consultora(empresa, texto, perfil):
    e = norm(empresa or "")
    for c in perfil["consultoras"]:
        if re.search(r"(?<![a-z0-9])" + re.escape(norm(c)) + r"(?![a-z0-9])", e):
            return f"consultora ({c.strip()})"
    t = norm(texto or "")[:8000]
    for s in perfil["sinais_consultora"]:
        if norm(s) in t:
            return f"consultora/outsourcing (\"{s}\")"
    return None


def classificar(v, perfil):
    titulo, desc = v.get("titulo", ""), v.get("descricao", "") or ""
    texto = titulo + "\n" + desc
    t = norm(texto)
    pais = v.get("pais") or "?"
    ex = v.get("extra") or {}
    f = v.setdefault("flags", {})
    f["verificado"] = len(desc) > 200
    partes, motivos, etiquetas = [("Ponto de partida", 45)], [], []

    # --- stack
    stack = [n for n, rx in perfil["stack_principal"].items() if re.search(rx, t)]
    if "react native" in t and stack == ["React"] and "react native" in norm(titulo):
        stack = []  # vaga de mobile React Native, não web
    f["stack"] = stack
    if not stack:
        motivos.append("não pede React, Node nem NestJS")
    else:
        partes.append((f"Stack: {', '.join(stack)}", 10 * len(stack)))
    extras = [n for n, rx in perfil["tecnologias_extra"].items() if re.search(rx, t)]
    f["competencias"] = extras
    if extras:
        partes.append((f"{len(extras)} outras tecnologias que ela domina", min(15, 3 * len(extras))))

    # --- senioridade
    if RE_JUNIOR.search(norm(titulo)):
        motivos.append("vaga júnior / estágio")
    elif RE_SENIOR.search(norm(titulo)):
        partes.append(("Nível mid/senior/lead", 5))
    anos = F.anos_pedidos(desc) if desc else None
    f["anos"] = anos
    if anos and anos > perfil.get("anos_experiencia", 8):
        partes.append((f"Pede {anos}+ anos (ela tem {perfil.get('anos_experiencia', 8)})", -15))

    # --- línguas (só PT e EN)
    ling = F.linguas_exigidas(desc, perfil.get("linguas_permitidas", ["pt", "en"])) if desc else {}
    if RE_ESPANHOL.search(t):
        ling["es"] = "obrigatório"
    la = F.lingua_do_texto(desc) if desc else None
    f["linguas"] = ling
    if any(n == "obrigatório" for n in ling.values()) or (la and la not in ("pt", "en")):
        motivos.append("exige outra língua")

    # --- consultoras
    c = consultora(v.get("empresa"), desc, perfil)
    f["consultora"] = c
    if c:
        motivos.append(c)

    # --- regime e local
    mod = modalidade(texto + " " + (v.get("local") or ""))
    if ex.get("remoto") or ex.get("li_wt") == "2":
        mod = mod if mod in ("remoto", "hibrido") else "remoto"
    f["modalidade"] = mod
    amp = na_amp(v.get("local"), "")
    f["amp"] = amp
    confirmar = False
    if pais == "PT":
        if mod == "remoto":
            etiquetas.append(["Remoto", "ok"])
        elif amp:
            etiquetas.append(["Grande Porto" + (" · híbrido" if mod == "hibrido" else " · presencial" if mod == "presencial" else ""), "ok"])
        elif mod == "presencial":
            motivos.append("presencial fora do Grande Porto")
        elif mod == "hibrido":
            if RE_POUCAS_IDAS.search(t):
                etiquetas.append(["Híbrido leve (≤2 idas/mês)", "ok"])
            else:
                confirmar = True
                etiquetas.append(["Confirmar deslocações", "av"])
        else:
            confirmar = True
            etiquetas.append(["Confirmar regime", "av"])
    else:
        europa_loc = F.detetar_pais(v.get("local") or "", None)[1] if v.get("local") else False
        if mod != "remoto":
            motivos.append("fora de Portugal e não é full remote")
        elif RE_TITULO_REGIAO.search(norm(titulo)):
            motivos.append("remoto só para quem vive noutro país")
        elif not RE_ABERTO.search(t):
            if pais != "REMOTO" and (pais == "?" or not europa_loc):
                motivos.append("remoto só para quem vive noutro país")
            else:
                confirmar = True
                etiquetas.append(["Full remote · confirmar se aceita Portugal", "av"])
        elif RE_SO_NOUTRO_PAIS.search(t) or "candidates must be located in:" in t:
            motivos.append("remoto só para quem vive noutro país")
        else:
            etiquetas.append(["Full remote", "ok"])
    if RE_TITULO_LINGUA.search(norm(titulo)):
        motivos.append("anúncio noutra língua")
    if confirmar:
        partes.append(("Falta confirmar regime/deslocações", -10))

    # --- contrato
    contractor = bool(RE_CONTRACTOR.search(t))
    f["contractor"] = contractor
    if contractor and pais == "PT" and not RE_CONTRATO_TRAB.search(t):
        motivos.append("só contractor/B2B em Portugal")
    elif contractor and pais != "PT":
        etiquetas.append(["Contractor/B2B", ""])

    # --- salário
    minimo = perfil["salario_min_pt"] if pais == "PT" else perfil["salario_min_fora"]
    s = salario(desc + " " + (ex.get("salario_txt") or ""), pais, ex.get("salario"))
    sal_ok = False
    if s:
        mn, mx, txt = s
        f["salario"] = {"min": mn, "max": mx, "txt": txt}
        if mx < minimo:
            motivos.append(f"salário abaixo de {minimo // 1000} mil € ({round(mx / 1000)} mil €/ano)")
        elif mn >= minimo:
            sal_ok = True
            partes.append((f"Salário confirmado: {round(mn / 1000)}–{round(mx / 1000)} mil €/ano", 15))
            etiquetas.append([f"{round(mn / 1000)}–{round(mx / 1000)} mil €/ano", "ok"])
        else:
            partes.append((f"Salário {round(mn / 1000)}–{round(mx / 1000)} mil €: o mínimo da vaga fica abaixo", 0))
            etiquetas.append([f"{round(mn / 1000)}–{round(mx / 1000)} mil €/ano", "av"])
    else:
        f["salario"] = None
        partes.append(("Salário não indicado", -10))
        etiquetas.append(["Salário não indicado", "av"])

    total = sum(p for _, p in partes)
    total = max(0, min(100, total))
    if motivos:
        if total > 25:
            partes.append(("Fora dos filtros: encaixe máximo 25", 25 - total))
        total = min(total, 25)
        v["nivel"] = "descartada"
    elif sal_ok and not confirmar:
        v["nivel"] = "perfeita"
    else:
        v["nivel"] = "boa"
    v["pontuacao"] = total
    f["encaixe"] = partes
    f["motivos_descartada"] = motivos
    f["etiquetas"] = etiquetas
    f["setor"] = "Remoto" if mod == "remoto" else ("Grande Porto" if amp else "Portugal" if pais == "PT" else "")
    return v
