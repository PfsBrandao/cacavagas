# -*- coding: utf-8 -*-
"""
CaçaVagas — Bar no Porto (página e notificações à parte).

Fontes: OLX Emprego (distrito do Porto) e LinkedIn (Porto).
Regra do metro: só concelhos servidos pelo Metro do Porto; quando o anúncio indica freguesia ou morada,
calcula a estação mais próxima (estações e moradas via OpenStreetMap, guardadas em cache no Supabase).
"""
import json
import math
import re
import threading
import time
from urllib.parse import quote_plus, urljoin

from bs4 import BeautifulSoup

import filtros as F
import fontes as S

CONCELHOS_METRO = ["porto", "matosinhos", "maia", "vila nova de gaia", "gaia", "gondomar", "vila do conde",
                   "povoa de varzim", "senhora da hora", "leca da palmeira", "custoias", "pedroucos", "rio tinto",
                   "fanzeres", "baguim do monte", "valbom", "sao mamede de infesta", "perafita", "guifoes",
                   "santa cruz do bispo", "lavra", "aguas santas", "moreira", "vila nova da telha", "mafamude",
                   "santa marinha", "oliveira do douro", "vilar de andorinho", "mafamude e vilar do paraiso",
                   "paranhos", "ramalde", "lordelo do ouro", "massarelos", "cedofeita", "santo ildefonso", "bonfim",
                   "campanha", "aldoar", "foz do douro", "nevogilde", "miragaia", "se", "sao nicolau", "vitoria",
                   "azurara", "aveleda", "mindelo", "vilar do pinheiro", "modivas", "argivai", "amorim", "beiriz"]
TERMOS_PESQUISA = ["barman", "bartender", "chefe de bar", "empregado de bar", "bar manager", "cocktail"]
TERMOS_EVENTOS = ["barman eventos", "bartender eventos", "extras", "catering", "staff eventos", "eventos", "casamentos"]
TERMOS_OLX = TERMOS_PESQUISA + ["bar", "mesa e bar", "empregada de bar", "barmaid", "rooftop", "discoteca"] + TERMOS_EVENTOS
# outros sites (agregadores e portais), lidos de forma genérica; o robô respeita o robots.txt de cada um
SITES = [
    {"nome": "Randstad", "url": "https://www.randstad.pt/empregos/q-{termo}/porto/porto/", "termos": "termos_agencia"},
    {"nome": "D'ACCORD", "url": "https://candidatos.daccord.pt/empregos", "termos": "termos_agencia",
     "padrao_link": "/emprego/"},
    {"nome": "Triangle Solutions RH", "url": "https://candidaturas.trianglerh.pt/Offers", "termos": "termos_agencia",
     "padrao_link": "(?i)/Offer"},
    # testados em 28/11/2026: Careerjet (404), Jora (403), Expresso Emprego (403), Bons Empregos (404),
    # Jooble (robots.txt proíbe), Talent.com e Sapo Emprego (vagas só aparecem com JavaScript) -> ficam como atalhos
    {"nome": "Hosco", "url": "https://www.hosco.com/en/jobs?keywords={termo}&locations=Porto"},
]
TITULOS = ["barman", "barmaid", "bartender", "bar tender", "empregado de bar", "empregada de bar", "empregado(a) de bar",
           "chefe de bar", "head bartender", "bar manager", "gerente de bar", "mixologist", "mixologista", "cocktail",
           "cocktails", "barback", "bar back", "bar"]
EXCLUIR = ["cozinh", "cozinheiro", "copeiro", "copa", "limpeza", "rececao", "rececionista", "barista", "pastel",
           "padeiro", "motorista", "estafeta", "talho", "peixaria", "loja", "vendedor", "comercial", "operador",
           "armazem", "seguranca", "porteiro", "dj", "estagio curricular", "customer", "public relations",
           "relacoes publicas", "promotor", "marketing", "recrutamento", "gestor de loja"]
PERTO_M, LONGE_M = 1200, 3000          # morada/freguesia: <1,2 km perto; >3 km fica de fora
UA_OSM = "CacaVagas/1.0 (pesquisa pessoal de emprego)"


TITULOS_EVENTO = ["eventos", "evento", "catering", "extras", "extra", "staff", "casamentos", "festival", "festivais"]
RE_BAR_TEXTO = re.compile(r"(\bbar\b|barman|barmaid|bartender|bebidas|cocktail|cocktails|cerveja|vinhos?\b|balcao de bar)")


def titulo_bar(t, desc=""):
    n = F.norm(t)
    if any(F.contem_termo(n, x) for x in TITULOS_EVENTO) and not any(x in n for x in ("cozinh", "copeiro", "limpeza")):
        if RE_BAR_TEXTO.search(F.norm(t + " " + (desc or "")[:2500])):
            return True
    if any(x in n for x in EXCLUIR) and not any(F.contem_termo(n, x) for x in ["barman", "bartender", "chefe de bar"]):
        return False
    return any(F.contem_termo(n, x) for x in TITULOS)


SEM_METRO = ["paredes", "penafiel", "valongo", "ermesinde", "alfena", "santo tirso", "trofa", "pacos de ferreira",
             "lousada", "felgueiras", "amarante", "marco de canaveses", "baiao", "espinho", "santa maria da feira",
             "feira", "oliveira de azemeis", "sao joao da madeira", "vila do conde rural", "famalicao",
             "vila nova de famalicao", "barcelos", "braga", "guimaraes", "aveiro", "arouca", "castelo de paiva"]


def concelho_com_metro(local):
    """True se o anúncio é de um concelho/freguesia servido pelo metro (ignora 'Porto' quando é só o distrito)"""
    partes = [F.norm(p) for p in re.split(r"[,;|·]| - ", local or "") if F.norm(p)]
    partes = [p for p in partes if p not in ("portugal", "distrito do porto", "porto district", "area metropolitana do porto")]
    if not partes:
        return False
    if any(any(F.contem_termo(p, x) for x in SEM_METRO) for p in partes):
        return False
    return any(any(F.contem_termo(p, c) for c in CONCELHOS_METRO) for p in partes)


# ------------------------------------------------------------------ OpenStreetMap
def _dist(a, b):
    r = 6371000
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def estacoes(config, log):
    """lista [(nome, lat, lon)] das estações do Metro do Porto; guardada em cache por 30 dias"""
    try:
        c = json.loads(config("metro_estacoes") or "{}")
        if c.get("estacoes") and time.time() - c.get("t", 0) < 30 * 86400:
            return c["estacoes"]
    except Exception:
        pass
    bb = "(40.95,-8.85,41.45,-8.45)"
    q = ("[out:json][timeout:90];("
         f'node["station"="light_rail"]{bb};node["station"="subway"]{bb};'
         f'node["railway"~"^(station|halt|stop)$"]["operator"~"Metro do Porto",i]{bb};'
         f'node["railway"~"^(station|halt|stop)$"]["network"~"Metro do Porto",i]{bb};'
         f'node["public_transport"~"^(station|stop_position)$"]["light_rail"="yes"]{bb};'
         ");out;")
    try:
        import requests
        els = []
        for servidor in ("https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
                         "https://maps.mail.ru/osm/tools/overpass/api/interpreter"):
            try:
                r = requests.post(servidor, data={"data": q}, timeout=120,
                                  headers={"User-Agent": UA_OSM, "Accept": "application/json"})
            except requests.RequestException as e:
                log(f"   Metro: {servidor.split('/')[2]} indisponível ({e})")
                continue
            if r.status_code == 200:
                els = (r.json() or {}).get("elements", [])
                break
            log(f"   Metro: {servidor.split('/')[2]} respondeu {r.status_code}")
        lista = {}
        for e in els:
            nome = (e.get("tags") or {}).get("name")
            tags = e.get("tags") or {}
            if tags.get("railway") == "tram_stop" or "lat" not in e or not nome:
                continue
            lista.setdefault(nome, (nome, e["lat"], e["lon"]))
        lista = list(lista.values())
        if len(lista) > 30:
            config("metro_estacoes", json.dumps({"t": time.time(), "estacoes": lista}, ensure_ascii=False))
            log(f"   Metro: {len(lista)} estações carregadas do OpenStreetMap")
            return lista
        log(f"   Metro: o OpenStreetMap devolveu só {len(lista)} estações")
    except Exception as e:  # noqa
        log(f"   Metro: não consegui carregar as estações ({e})")
    return []


class Geo:
    """moradas/freguesias -> coordenadas (Nominatim, 1 pedido/s, com cache no Supabase)"""

    def __init__(self, config, log):
        self.config, self.log = config, log
        try:
            self.cache = json.loads(config("geo_cache") or "{}")
        except Exception:
            self.cache = {}
        self.mudou = False
        self.ultimo = 0.0

    def coords(self, texto):
        chave = F.norm(texto)[:120]
        if not chave:
            return None
        if chave in self.cache:
            return self.cache[chave]
        espera = self.ultimo + 1.1 - time.time()
        if espera > 0:
            time.sleep(espera)
        self.ultimo = time.time()
        try:
            import requests
            r = requests.get("https://nominatim.openstreetmap.org/search", timeout=30,
                             params={"q": texto + ", Porto, Portugal", "format": "json", "limit": 1, "countrycodes": "pt"},
                             headers={"User-Agent": UA_OSM, "Accept-Language": "pt"})
            d = r.json() if r.status_code == 200 else []
            res = [float(d[0]["lat"]), float(d[0]["lon"])] if d else None
        except Exception:
            res = None
        self.cache[chave] = res
        self.mudou = True
        return res

    def gravar(self):
        if self.mudou:
            self.config("geo_cache", json.dumps(self.cache, ensure_ascii=False)[:900000])


def metro_mais_perto(local, geo, lista):
    """(nome, metros) da estação mais próxima, ou None se não houver localização precisa"""
    if not lista:
        return None
    partes = [p.strip() for p in re.split(r"[,;|·]| - ", local or "") if p.strip()]
    # só vale a pena se houver algo mais preciso do que o concelho (freguesia ou rua)
    precisas = [p for p in partes if F.norm(p) not in ("porto", "portugal", "distrito do porto", "porto district")]
    if not precisas:
        return None
    c = geo.coords(", ".join(precisas[:3]))
    if not c:
        return None
    melhor = min(lista, key=lambda e: _dist(c, (e[1], e[2])))
    return melhor[0], int(_dist(c, (melhor[1], melhor[2])))


# ------------------------------------------------------------------ OLX
def olx_buscar(log, parar):
    vagas = {}
    for termo, pagina in [(t, p) for t in TERMOS_OLX for p in (1, 2)]:
        if parar.is_set():
            break
        url = f"https://www.olx.pt/emprego/q-{quote_plus(termo).replace('+', '-')}/?search%5Bregion_id%5D=13" + \
              (f"&page={pagina}" if pagina > 1 else "")
        r = S.GET(url, tentativas=2)
        if r.status_code != 200:
            if pagina > 1:
                continue
            raise S.ErroFonte(f"OLX respondeu {r.status_code}")
        ads = _olx_estado(r.text)
        if ads is None:  # sem dados estruturados: ler os cartões
            ads = _olx_cartoes(r.text, r.url)
        if pagina > 1 and not ads:
            continue
        for a in ads:
            if a["url"] in vagas or not titulo_bar(a["titulo"], a.get("descricao", "")):
                continue
            v = S.nova_vaga("OLX", a.get("empresa", ""), a["titulo"], a.get("local", "Porto"), a["url"],
                            a.get("data", ""), a.get("descricao", ""), pais_hint="PT", extra={"tipo": "pagina"})
            vagas[a["url"]] = v
        time.sleep(1.0)
    if not vagas:
        log("   OLX: 0 vagas de bar nesta pesquisa")
    return list(vagas.values())


def _olx_estado(html):
    m = re.search(r'window\.__PRERENDERED_STATE__\s*=\s*"(.*?)";\s*(?:\n|window\.)', html, re.S)
    if not m:
        return None
    try:
        estado = json.loads(json.loads('"' + m.group(1) + '"'))
    except Exception:
        return None
    ads = (((estado.get("listing") or {}).get("listing") or {}).get("ads")) or []
    res = []
    for a in ads:
        loc = a.get("location") or {}
        local = ", ".join(x for x in [loc.get("districtName"), loc.get("cityName")] if x) or loc.get("regionName", "")
        res.append({"titulo": a.get("title", ""), "url": a.get("url", ""), "local": local,
                    "data": a.get("createdTime") or a.get("lastRefreshTime") or "",
                    "descricao": F.strip_html(a.get("description", "")),
                    "empresa": ((a.get("user") or {}).get("name") or "")})
    return res


def _olx_cartoes(html, base):
    soup = BeautifulSoup(html, "html.parser")
    res, vistos = [], set()
    for a in soup.find_all("a", href=True):
        if "/d/anuncio/" not in a["href"] and "/emprego/" not in a["href"]:
            continue
        url = urljoin(base, a["href"].split("?")[0])
        if url in vistos or not re.search(r"-ID[A-Za-z0-9]+\.html", url):
            continue
        cartao = a.find_parent(attrs={"data-cy": "l-card"}) or a.find_parent("div")
        tit = (cartao.find(["h4", "h6", "h3"]) if cartao else None)
        titulo = (tit.get_text(" ", strip=True) if tit else a.get_text(" ", strip=True))
        if not titulo:
            continue
        vistos.add(url)
        ld = cartao.select_one("[data-testid=location-date]") if cartao else None
        txt = ld.get_text(" ", strip=True) if ld else ""
        local, _, data = txt.partition(" - ")
        res.append({"titulo": titulo, "url": url, "local": local or "Porto", "data": data})
    return res


# ------------------------------------------------------------------ pesquisa completa
def pesquisar(config, log, parar):
    perfil_li = {"termos_titulo": TITULOS, "excluir_titulo": [], "termos_pesquisa_portais": TERMOS_PESQUISA,
                 "termos_pesquisa_pt": [], "termos_pesquisa_es": [],
                 "linkedin_locais": ["Porto, Portugal", "Vila Nova de Gaia, Portugal", "Matosinhos, Portugal"],
                 "linkedin_paginas": 2, "linkedin_detalhes": 25, "dias_maximos": 30}
    perfil_sites = {"termos_titulo": TITULOS + TITULOS_EVENTO, "excluir_titulo": [x for x in EXCLUIR if len(x) > 3],
                    "termos_bar": ["barman", "bartender", "empregado de bar", "chefe de bar"],
                    "termos_agencia": ["barman", "bartender", "bar", "eventos"]}
    vagas, erros = [], []
    for nome, fn in (("OLX", lambda: olx_buscar(log, parar)),
                     ("LinkedIn (bar)", lambda: S.linkedin_buscar({}, perfil_li, log, parar)),
                     ("EURES (bar)", lambda: S.eures_buscar({}, {}, log, parar, fonte="EURES",
                                                            pesquisas=[(t, ["pt11a"]) for t in ("barman", "bartender",
                                                                       "empregado de bar", "chefe de bar")],
                                                            titulo_ok=titulo_bar))):
        try:
            v = fn()
            log(f"✓ {nome}: {len(v)}")
            if nome.startswith("EURES"):
                for x in v:  # o EURES só diz a região (Área Metropolitana do Porto): procura o concelho no anúncio
                    t = F.norm(x["titulo"] + " " + x.get("descricao", ""))
                    c = next((c for c in SEM_METRO + CONCELHOS_METRO if re.search(r"\b" + re.escape(c) + r"\b", t)), None)
                    x["local"] = (c.title() + ", Portugal") if c else "Área Metropolitana do Porto (concelho por confirmar)"
            vagas += [x for x in v if titulo_bar(x["titulo"], x.get("descricao", ""))]
        except Exception as e:  # noqa
            log(f"✗ {nome}: {e}")
            erros.append((nome, str(e)[:150]))
    for site in SITES:
        if parar.is_set():
            break
        emp = {"nome": site["nome"], "fonte": site["nome"], "tipo": "pagina", "url": site["url"],
               "termos": site.get("termos", "termos_bar"), "pais": "PT"}
        if site.get("padrao_link"):
            emp["padrao_link"] = site["padrao_link"]
        try:
            v = S.pagina_buscar(emp, perfil_sites, log, parar)
            v = [x for x in v if titulo_bar(x["titulo"], x.get("descricao", ""))]
            log(f"✓ {site['nome']}: {len(v)}")
            vagas += v
        except Exception as e:  # noqa
            log(f"✗ {site['nome']}: {str(e)[:150]}")
    return vagas, erros


RE_PART = re.compile(r"(part.?time|meio.?tempo|tempo parcial|fins? de semana|fim.de.semana|\bextras?\b|\beventos?\b|"
                     r"\bsabados?\b|\bdomingos?\b|\b(1[0-9]|2[0-9]|[5-9])\s*h(oras)?\s*(por|/|semanais|por semana))")
RE_FULL = re.compile(r"(full.?time|tempo inteiro|tempo completo|horario completo|jornada completa|\b40\s*h(oras)?\b|"
                     r"contrato efetivo|efetivo)")


RE_EVENTO = re.compile(r"(\beventos?\b|casamentos?|catering|pontua(l|is)\b|servicos? pontua|\bextras?\b|freelanc|"
                       r"festivais?|festival|congressos?|\bfeiras?\b|banquetes?|jantares? de grupo|"
                       r"\b\d{1,2} de (janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)\b)")


def eventos(texto):
    return bool(RE_EVENTO.search(F.norm(texto)))


def horario(texto):
    """'part-time', 'full-time', 'ambos' ou None (não indicado)"""
    t = F.norm(texto)
    p, f = bool(RE_PART.search(t)), bool(RE_FULL.search(t))
    return "ambos" if p and f else "part-time" if p else "full-time" if f else None


def classificar(v, geo, lista):
    """nível 'perfeita' (concelho com metro e, se houver morada, perto de uma estação) ou 'descartada'"""
    local = v.get("local") or ""
    f = {"verificado": bool(v.get("descricao")), "setor": "Bar / hotelaria", "metro_verif": bool(lista)}
    motivos, partes = [], [("Ponto de partida", 60)]
    if not concelho_com_metro(local):
        motivos.append("fora dos concelhos com metro")
    est = metro_mais_perto(local, geo, lista) if not motivos else None
    if est:
        f["metro"], f["metro_m"] = est
        if est[1] <= PERTO_M:
            partes.append((f"Metro {est[0]} a ~{est[1]} m", 25))
        elif est[1] <= LONGE_M:
            partes.append((f"Metro {est[0]} a ~{round(est[1] / 1000, 1)} km", 5))
        else:
            motivos.append(f"longe do metro (~{round(est[1] / 1000, 1)} km de {est[0]})")
    n = F.norm(v["titulo"])
    if any(F.contem_termo(n, x) for x in ["chefe de bar", "head bartender", "bar manager", "mixologist", "mixologista",
                                          "cocktail", "cocktails"]):
        partes.append(("Chefe de bar / cocktails", 10))
    f["horario"] = horario(v["titulo"] + " " + (v.get("descricao") or "")[:1500])
    f["eventos"] = eventos(v["titulo"] + " " + (v.get("descricao") or "")[:2500])
    if f["eventos"]:
        partes.append(("Trabalho pontual / eventos", 5))
    if v.get("publicado"):
        try:
            from datetime import date
            idade = (date.today() - date.fromisoformat(v["publicado"])).days
            if max(0, 10 - idade // 3):
                partes.append((f"Publicada há {idade} dias", max(0, 10 - idade // 3)))
        except Exception:
            pass
    total = sum(p for _, p in partes)
    if total > 100:
        partes.append(("Encaixe máximo é 100", 100 - total))
        total = 100
    if motivos:
        if total > 25:
            partes.append(("Fora dos teus filtros: limite de 25", 25 - total))
        total = min(total, 25)
    f["motivos_descartada"] = motivos
    f["encaixe"] = [[t, p] for t, p in partes if p]
    v["flags"], v["pontuacao"] = f, total
    v["nivel"] = "descartada" if motivos else "perfeita"
    return v


# ===================================================================== internacional, cruzeiros e laboratório de bebidas
# Vão para a mesma página do bar, com filtros próprios (Internacional / Cruzeiros / Lab). Nunca são "perfeitas":
# chegam no resumo diário, para não encher o telemóvel.
TERMOS_INTL = ["head bartender", "mixologist", "cocktail bartender", "bar manager", "bartender luxury hotel",
               "senior bartender"]
TERMOS_LAB = ["beverage development", "drinks innovation", "beverage innovation", "drinks developer",
              "bar development", "flavourist", "beverage technologist", "liquid development"]
TERMOS_CRUZEIRO = ["cruise ship bartender", "bartender cruise", "cruise bar"]
LOCAIS_INTL = ["European Union", "Switzerland", "United Kingdom", "Norway"]

TITULOS_LAB = ["beverage", "drinks", "drink", "flavour", "flavor", "flavourist", "flavorist", "mixolog", "liquid",
               "bebidas", "aromas", "cocktail", "spirits", "bar"]
RE_LAB = re.compile(r"(\br&d\b|research (and|&) development|innovation|inovacao|innovacion|\bdevelop(ment|er)\b|"
                    r"\blab(oratory|oratorio)?\b|liquid development|flavou?rist|flavou?r (chemist|scientist|development)|"
                    r"desenvolvimento de (bebidas|produto)|i&d|bar lab|beverage technolog|food technolog)")
RE_CRUZEIRO = re.compile(r"(\bcruises?\b|\bcruise (ship|line)|cruzeiros?\b|cruceros?\b|crocier|kreuzfahrt|\bat sea\b|"
                         r"\bships?\b|\bnavios?\b|\bvessels?\b|onboard (a |our )?(ship|vessel)|"
                         r"royal caribbean|msc cruises|carnival cruise|celebrity cruises|viking (ocean|river|cruises)|"
                         r"norwegian cruise|princess cruise|costa crociere|aida cruises|tui cruises|virgin voyages|silversea|"
                         r"regent seven seas|oceania cruises|holland america|seabourn|\bponant\b|explora journeys|"
                         r"disney cruise|\bcunard\b|windstar|star clippers|hurtigruten|havila|azamara|uniworld|amawaterways)")
RE_LUXO = re.compile(r"(5[- ]?star|five[- ]star|5\s?estrelas|cinco estrelas|luxury|luxo|lujo|michelin|world'?s 50 best|"
                     r"50 best bars|top 50|forbes|relais|leading hotels|aman\b|four seasons|mandarin oriental|ritz|"
                     r"rosewood|belmond|six senses|peninsula|bulgari|cheval blanc|oetker|raffles|fairmont|"
                     r"waldorf|st\.? regis|edition hotel|soho house|nobu|palace|grand hotel)")
RE_BENEFICIOS = re.compile(r"(tips|gorjetas|propinas|service charge|accommodation|alojamento|alojamiento|housing|"
                           r"live[- ]in|staff (housing|room)|meals included|refeicoes|comidas incluidas|relocation)")
RE_SALARIO_BAR = re.compile(r"(€|eur|euros?|£|gbp|chf|\$|usd)\s?\d|\d[\d.,]*\s?(€|eur|euros?|£|gbp|chf|usd)")


def titulo_intl(t, desc=""):
    n = F.norm(t)
    if any(F.contem_termo(n, x) for x in ("cozinh", "chef de cuisine", "commis", "sous chef", "pastry", "waiter",
                                          "server", "housekeep", "receptionist", "sales", "marketing manager")):
        return False
    if titulo_bar(t, desc):
        return True
    return any(x in n for x in TITULOS_LAB) and bool(RE_LAB.search(n + " " + F.norm(desc or "")[:3000]))


def pesquisar_internacional(log, parar):
    """LinkedIn (Europa + Portugal para laboratório de bebidas + cruzeiros em qualquer lado)"""
    perfil = {"termos_titulo": TITULOS + TITULOS_LAB, "excluir_titulo": [], "termos_pesquisa_portais": TERMOS_INTL + TERMOS_LAB,
              "termos_pesquisa_pt": TERMOS_LAB[:4], "termos_pesquisa_es": [], "linkedin_locais": LOCAIS_INTL,
              "linkedin_paginas": 1, "linkedin_detalhes": 25, "linkedin_dias": 14}
    vagas = []
    try:
        v = S.linkedin_buscar({}, perfil, log, parar)
        perfil_c = dict(perfil, termos_pesquisa_portais=TERMOS_CRUZEIRO, termos_pesquisa_pt=[],
                        linkedin_locais=["Worldwide"])
        v += S.linkedin_buscar({}, perfil_c, log, parar)
        v = [x for x in v if titulo_intl(x["titulo"], x.get("descricao", ""))]
        log(f"✓ LinkedIn (bar internacional): {len(v)}")
        for x in v:
            x["_intl"] = True
        vagas += v
    except Exception as e:  # noqa
        log(f"✗ LinkedIn (bar internacional): {e}")
    return vagas


def classificar_internacional(v):
    titulo, desc = v.get("titulo", ""), v.get("descricao") or ""
    t = F.norm(titulo + "\n" + desc + "\n" + (v.get("empresa") or ""))
    loc = (v.get("local") or "").strip()
    pais, europa = F.detetar_pais(loc, loc if re.fullmatch(r"[A-Z]{2}", loc) else None)
    cruzeiro = bool(RE_CRUZEIRO.search(F.norm(titulo + " " + (v.get("empresa") or "") + " " + desc[:1500])))
    lab = bool(RE_LAB.search(F.norm(titulo))) or bool(re.search(r"flavou?r|aroma|beverage tech", F.norm(titulo))) or (bool(RE_LAB.search(t)) and
                                                  any(x in F.norm(titulo) for x in ("development", "innovation",
                                                                                    "flavour", "flavor", "r&d", "lab")))
    zona = "cruzeiro" if cruzeiro else ("lab" if lab else "internacional")
    f = {"verificado": len(desc) > 200, "metro_verif": True, "zona": zona, "lab": lab,
         "setor": {"cruzeiro": "Cruzeiros", "lab": "Laboratório de bebidas", "internacional": "Bar internacional"}[zona]}
    motivos, partes, etiquetas = [], [("Ponto de partida", 50)], []
    etiquetas.append([{"cruzeiro": "Cruzeiro", "lab": "Lab / I&D de bebidas", "internacional": "Internacional"}[zona], "uv"])

    # onde: Europa (UE/EEE/Suíça); Reino Unido só com patrocínio de visto; cruzeiros em qualquer lado
    if not cruzeiro:
        if pais == "PT" and not lab:
            motivos.append("em Portugal só contam as do Porto com metro")
        elif not europa or pais == "?":
            motivos.append("fora da Europa")
        elif pais == "GB":
            if F.visto_uk(desc) == "sim":
                etiquetas.append(["Patrocina visto UK", "ok"])
            else:
                motivos.append("Reino Unido sem patrocínio de visto")
    f["pais_vaga"] = pais

    # línguas: português, inglês e espanhol
    ling = F.linguas_exigidas(desc, ["pt", "en", "es"]) if desc else {}
    la = F.lingua_do_texto(desc) if desc else None
    if any(n == "obrigatório" for n in ling.values()) or (la and la not in ("pt", "en", "es")):
        motivos.append("exige outra língua")
    f["linguas"] = ling

    n = F.norm(titulo)
    if any(F.contem_termo(n, x) for x in ("head bartender", "bar manager", "mixologist", "mixologista", "chefe de bar",
                                          "cocktail", "head mixologist", "bar supervisor", "senior bartender")):
        partes.append(("Chefe de bar / mixologia", 10))
    if lab:
        partes.append(("Laboratório / desenvolvimento de bebidas", 15))
    if RE_LUXO.search(t):
        partes.append(("Hotel ou bar de topo", 10))
        etiquetas.append(["Topo de gama", "ok"])
    if RE_BENEFICIOS.search(t):
        partes.append(("Gorjetas, alojamento ou refeições incluídos", 5))
    if RE_SALARIO_BAR.search(t):
        partes.append(("Indica salário", 5))
    if F.relocalizacao(desc) == "sim":
        partes.append(("Ajuda à relocalização", 5))
        etiquetas.append(["Ajuda à relocalização", "ok"])
    f["horario"] = horario(titulo + " " + desc[:1500])
    total = max(0, min(100, sum(p for _, p in partes)))
    if motivos:
        if total > 25:
            partes.append(("Fora dos teus filtros: limite de 25", 25 - total))
        total = min(total, 25)
    f["motivos_descartada"] = motivos
    f["etiquetas"] = etiquetas
    f["encaixe"] = [[a, p] for a, p in partes if p]
    v["flags"], v["pontuacao"], v["pais"] = f, total, pais if pais else "?"
    v["nivel"] = "descartada" if motivos else "boa"
    return v
