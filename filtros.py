# -*- coding: utf-8 -*-
"""
Filtros do CaçaVagas:
  - correspondência do título com o perfil
  - países europeus
  - exigência de doutoramento (PhD)
  - exigência de carta de condução / carro
  - línguas exigidas (só PT, EN, ES permitidas)
  - prazo de candidatura (vaga ainda aberta?)
  - pontuação de relevância
"""
import re
import unicodedata
from datetime import date, datetime, timedelta


def norm(txt):
    """minúsculas, sem acentos, espaços simples"""
    if not txt:
        return ""
    txt = unicodedata.normalize("NFKD", str(txt))
    txt = "".join(c for c in txt if not unicodedata.combining(c))
    txt = txt.replace("ß", "ss")
    return re.sub(r"\s+", " ", txt.lower()).strip()


def strip_html(html):
    if not html:
        return ""
    txt = re.sub(r"(?is)<(script|style).*?</\1>", " ", str(html))
    txt = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</div>|</h\d>", "\n", txt)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = (txt.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<")
              .replace("&gt;", ">").replace("&quot;", '"').replace("&#39;", "'"))
    txt = re.sub(r"[ \t\r\f\v]+", " ", txt)
    txt = re.sub(r"\n\s*\n+", "\n", txt)
    return txt.strip()


def contem_termo(texto_norm, termo):
    """termo (já normalizado) aparece como palavra/expressão inteira?"""
    t = norm(termo)
    if not t:
        return False
    return re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", texto_norm) is not None


# ---------------------------------------------------------------- PAÍSES
PAISES = {
    "PT": ("Portugal", ["portugal", "lisboa", "lisbon", "porto", "oporto", "coimbra", "braga", "aveiro",
                        "loures", "sintra", "oeiras", "cantanhede", "trofa", "amadora", "setubal", "leiria",
                        "faro", "carnaxide", "queluz", "mem martins", "sao mamede de infesta", "maia"]),
    "ES": ("Espanha", ["spain", "espana", "espanha", "madrid", "barcelona", "valencia", "sevilla", "seville",
                       "bilbao", "zaragoza", "malaga", "granada", "salamanca", "leon", "pamplona", "navarra",
                       "catalonia", "cataluna", "parets del valles", "sant cugat", "alcobendas", "tres cantos",
                       "san sebastian de los reyes", "galicia", "vigo", "santiago de compostela", "murcia",
                       "valladolid", "toledo", "guadalajara", "terrassa", "badalona", "sabadell"]),
    "IE": ("Irlanda", ["ireland", "irlanda", "dublin", "cork", "galway", "limerick", "waterford", "sligo",
                       "kildare", "ringaskiddy", "grange castle", "carlow", "athlone", "clonmel", "dundalk",
                       "shannon", "kilkenny", "wexford", "meath", "tipperary", "mayo", "westport"]),
    "GB": ("Reino Unido", ["united kingdom", "reino unido", "uk", "england", "scotland", "wales",
                           "northern ireland", "london", "londres", "stevenage", "macclesfield", "slough",
                           "ware", "edinburgh", "glasgow", "manchester", "oxford", "loughborough", "reading",
                           "harlow", "barnard castle", "ulverston", "speke", "liverpool", "nottingham",
                           "leeds", "sheffield", "birmingham", "bristol", "belfast", "dundee", "aberdeen",
                           "abingdon", "milton park", "sandwich", "hertfordshire", "cheshire", "kent",
                           "sittingbourne", "huntingdon", "alderley park", "welwyn", "uxbridge"]),
    "FR": ("França", ["france", "franca", "francia", "paris", "lyon", "marseille", "toulouse", "strasbourg",
                      "lille", "nantes", "bordeaux", "montpellier", "tours", "orleans", "grenoble",
                      "marcy l'etoile", "val de reuil", "le trait", "vitry", "gentilly", "evreux", "compiegne"]),
    "DE": ("Alemanha", ["germany", "alemanha", "alemania", "deutschland", "berlin", "munich", "munchen",
                        "frankfurt", "hamburg", "cologne", "koln", "darmstadt", "mainz", "heidelberg",
                        "mannheim", "freiburg", "biberach", "ingelheim", "leverkusen", "marburg", "penzberg",
                        "jena", "dresden", "leipzig", "stuttgart", "dusseldorf", "hannover", "gottingen",
                        "wuppertal", "monheim", "halle", "planegg", "martinsried", "tubingen", "konstanz",
                        "ulm", "laupheim", "bad homburg", "wiesbaden", "idstein", "illertissen"]),
    "NL": ("Países Baixos", ["netherlands", "holanda", "paises baixos", "paises bajos", "nederland",
                             "amsterdam", "leiden", "utrecht", "rotterdam", "eindhoven", "nijmegen", "oss",
                             "groningen", "the hague", "den haag", "delft", "breda", "boxmeer", "haarlem",
                             "maastricht", "leiderdorp", "bilthoven", "zwolle", "heerlen"]),
    "BE": ("Bélgica", ["belgium", "belgica", "belgie", "belgique", "brussels", "bruxelles", "brussel",
                       "antwerp", "antwerpen", "anvers", "ghent", "gent", "leuven", "liege", "wavre",
                       "beerse", "geel", "puurs", "rixensart", "braine", "louvain", "gosselies", "mont-saint-guibert",
                       "verviers", "bornem", "zaventem", "mechelen", "hasselt", "namur", "charleroi", "seneffe"]),
    "LU": ("Luxemburgo", ["luxembourg", "luxemburgo"]),
    "CH": ("Suíça", ["switzerland", "suica", "suiza", "schweiz", "suisse", "svizzera", "basel", "basle",
                     "bale", "zurich", "geneva", "geneve", "genf", "lausanne", "bern", "berne", "visp",
                     "stein", "kaiseraugst", "schaffhausen", "zug", "neuchatel", "monthey", "lugano",
                     "fribourg", "aubonne", "vevey", "baar", "rotkreuz", "allschwil", "schlieren", "sion",
                     "boudry", "couvet", "eysins", "nyon", "luzern", "lucerne", "solothurn", "stucki"]),
    "AT": ("Áustria", ["austria", "osterreich", "vienna", "wien", "linz", "graz", "salzburg", "innsbruck",
                       "kundl", "schaftenau", "orth an der donau", "krems"]),
    "IT": ("Itália", ["italy", "italia", "milan", "milano", "rome", "roma", "turin", "torino", "naples",
                      "napoli", "florence", "firenze", "siena", "bologna", "parma", "verona", "pisa",
                      "latina", "pomezia", "catania", "bari", "genova", "padova", "pavia", "monza", "varese",
                      "aprilia", "anagni", "rosia", "ivrea", "colleretto giacosa"]),
    "DK": ("Dinamarca", ["denmark", "dinamarca", "danmark", "copenhagen", "kobenhavn", "aarhus", "odense",
                         "bagsvaerd", "kalundborg", "hillerod", "malov", "soborg", "gentofte", "lyngby",
                         "ballerup", "valby", "hoersholm", "horsholm", "aalborg"]),
    "SE": ("Suécia", ["sweden", "suecia", "sverige", "stockholm", "gothenburg", "goteborg", "malmo",
                      "uppsala", "lund", "sodertalje", "molndal", "umea", "strangnas", "solna", "linkoping"]),
    "NO": ("Noruega", ["norway", "noruega", "norge", "oslo", "bergen", "trondheim", "lillestrom", "elverum"]),
    "FI": ("Finlândia", ["finland", "finlandia", "suomi", "helsinki", "espoo", "turku", "tampere", "oulu",
                         "kuopio"]),
    "IS": ("Islândia", ["iceland", "islandia", "reykjavik", "hafnarfjordur"]),
    "PL": ("Polónia", ["poland", "polonia", "polska", "warsaw", "warszawa", "krakow", "cracow", "wroclaw",
                       "poznan", "gdansk", "lodz", "lublin", "katowice", "starogard", "malbork"]),
    "CZ": ("Chéquia", ["czech", "czechia", "chequia", "republica checa", "prague", "praha", "brno",
                       "ostrava", "hradec kralove", "olomouc"]),
    "SK": ("Eslováquia", ["slovakia", "eslovaquia", "bratislava", "kosice"]),
    "HU": ("Hungria", ["hungary", "hungria", "magyarorszag", "budapest", "debrecen", "godollo", "szeged"]),
    "SI": ("Eslovénia", ["slovenia", "eslovenia", "ljubljana", "novo mesto", "menges", "kranj"]),
    "HR": ("Croácia", ["croatia", "croacia", "hrvatska", "zagreb", "split", "rijeka"]),
    "RO": ("Roménia", ["romania", "romenia", "bucharest", "bucuresti", "cluj", "iasi", "timisoara", "brasov"]),
    "BG": ("Bulgária", ["bulgaria", "sofia", "plovdiv", "varna"]),
    "GR": ("Grécia", ["greece", "grecia", "hellas", "athens", "atenas", "thessaloniki", "patras"]),
    "CY": ("Chipre", ["cyprus", "chipre", "nicosia", "limassol", "larnaca"]),
    "MT": ("Malta", ["malta", "valletta", "hal far"]),
    "EE": ("Estónia", ["estonia", "tallinn", "tartu"]),
    "LV": ("Letónia", ["latvia", "letonia", "riga"]),
    "LT": ("Lituânia", ["lithuania", "lituania", "vilnius", "kaunas"]),
    "RS": ("Sérvia", ["serbia", "servia", "belgrade", "beograd", "novi sad"]),
}
NOMES_PAISES = {k: v[0] for k, v in PAISES.items()}

# marcadores de locais fora da Europa (têm prioridade, ex.: "Cambridge, MA")
FORA_EUROPA = [
    "united states", "usa", "u.s.", "estados unidos", "canada", "mexico", "brazil", "brasil", "argentina",
    "chile", "colombia", "peru", "puerto rico", "india", "china", "japan", "singapore", "korea", "taiwan",
    "hong kong", "macau", "macao", "australia", "new zealand", "south africa", "israel", "turkey", "turkiye",
    "egypt", "saudi", "costa rica", "panama", "guatemala", "dominican", "united arab emirates", "uae", "dubai", "qatar", "philippines", "malaysia", "thailand",
    "vietnam", "indonesia", "pakistan", "nigeria", "kenya", "morocco", "russia", "ukraine",
    "massachusetts", "new jersey", "california", "pennsylvania", "north carolina", "new york", "illinois",
    "texas", "maryland", "indiana", "connecticut", "ohio", "washington", "colorado", "michigan", "minnesota",
    "boston", "cambridge, ma", "san diego", "san francisco", "durham, nc", "raritan", "titusville",
    "framingham", "lexington, ma", "rahway", "kenilworth", "groton", "kalamazoo", "st. louis", "saint louis",
    "toronto", "montreal", "shanghai", "beijing", "bangalore", "bengaluru", "hyderabad", "mumbai", "tokyo",
    "sydney", "melbourne", "seoul",
] + ['alabama', 'alaska', 'arizona', 'arkansas', 'delaware', 'florida', 'georgia, usa', 'hawaii', 'idaho', 'iowa', 'kansas', 'kentucky', 'louisiana', 'maine', 'mississippi', 'missouri', 'montana', 'nebraska', 'nevada', 'new hampshire', 'new mexico', 'north dakota', 'oklahoma', 'oregon', 'rhode island', 'south carolina', 'south dakota', 'tennessee', 'utah', 'vermont', 'virginia', 'west virginia', 'wisconsin', 'wyoming', 'memphis', 'houston', 'dallas', 'chicago', 'philadelphia', 'seattle', 'atlanta', 'denver', 'pittsburgh', 'baltimore', 'st louis', 'research triangle', 'rockville', 'gaithersburg', 'bethesda', 'new haven', 'ann arbor', 'madison, wi', 'nashville']
US_ESTADO = re.compile(r"(?:,|\s)\s*(?:al|ak|az|ar|ca|co|ct|de|fl|ga|hi|id|il|in|ia|ks|ky|la|me|md|ma|mi|mn|ms|mo|mt|"
                       r"ne|nv|nh|nj|nm|ny|nc|nd|oh|ok|or|pa|ri|sc|sd|tn|tx|ut|vt|va|wa|wv|wi|wy|pr)(?:\s+\d{5})?\s*$")

ISO_ALIAS = {"UK": "GB", "EL": "GR"}


def detetar_pais(local, codigo_hint=None):
    """
    Devolve (codigo, eh_europa)
       ("PT", True)   -> país europeu identificado
       (None, False)  -> claramente fora da Europa
       ("?", True)    -> não deu para saber (fica, marcado com '?')
    """
    if codigo_hint:
        c = ISO_ALIAS.get(codigo_hint.upper(), codigo_hint.upper())
        if c in PAISES:
            return c, True
        if len(c) == 2:
            return None, False
    t = norm(local)
    if not t:
        return "?", True
    iso3 = {"prt": "PT", "esp": "ES", "irl": "IE", "gbr": "GB", "fra": "FR", "deu": "DE", "nld": "NL", "bel": "BE",
            "lux": "LU", "che": "CH", "aut": "AT", "ita": "IT", "dnk": "DK", "swe": "SE", "nor": "NO", "fin": "FI",
            "pol": "PL", "cze": "CZ", "svk": "SK", "hun": "HU", "svn": "SI", "hrv": "HR", "rou": "RO", "bgr": "BG",
            "grc": "GR", "cyp": "CY", "mlt": "MT", "est": "EE", "lva": "LV", "ltu": "LT", "srb": "RS", "isl": "IS"}
    fora3 = {"usa", "can", "bra", "mex", "ind", "chn", "jpn", "kor", "sgp", "aus", "arg", "col", "chl", "zaf", "isr",
             "tur", "are", "sau", "twn", "hkg", "phl", "mys", "tha", "vnm", "idn", "per", "pri", "cri", "egy"}
    fora2 = {"us", "ca", "br", "mx", "in", "cn", "jp", "kr", "sg", "au", "nz", "za", "il", "tr", "ae", "sa", "qa",
             "tw", "hk", "ar", "cl", "co", "pe", "pr", "cr", "ph", "my", "th", "vn", "id", "eg"}
    for m3 in re.findall(r"(?:^|[(;|]\s*)([a-z]{3})(?:\s*-|\))", t):
        if m3 in iso3:
            return iso3[m3], True
        if m3 in fora3:
            return None, False
    m2 = re.search(r",\s*([a-z]{2})\s*$", t)
    if m2:
        c = ISO_ALIAS.get(m2.group(1).upper(), m2.group(1).upper())
        if c in PAISES:
            return c, True
        if m2.group(1) in fora2:
            return None, False
    # códigos tipo "PT-Loures" (iCIMS) ou "..., PT"
    m = re.match(r"^([a-z]{2})-", t)
    if m:
        c = ISO_ALIAS.get(m.group(1).upper(), m.group(1).upper())
        if c in PAISES:
            return c, True
    europa = None
    for cod, (_nome, termos) in PAISES.items():
        for termo in termos:
            if contem_termo(t, termo):
                europa = cod
                break
        if europa:
            break
    fora = any(contem_termo(t, f) for f in FORA_EUROPA) or US_ESTADO.search(t + " ")
    if europa and not fora:
        return europa, True
    if europa and fora:
        # ex.: "Dublin, Ireland; Boston, MA" -> tem localização europeia: fica
        if ";" in t or "|" in t or " / " in t:
            return europa, True
        return None, False
    if fora:
        return None, False
    if re.search(r"\b(europe|europa|emea|eu)\b", t):
        return "EU", True
    if re.search(r"\b(remote|remoto|home ?office|anywhere)\b", t):
        return "?", True
    return "?", True


# ---------------------------------------------------------------- LÍNGUAS
LINGUAS = {
    "de": ("alemão", ["german", "deutsch", "deutschkenntnisse", "alemao", "aleman", "allemand", "tedesco", "duits"]),
    "fr": ("francês", ["french", "francais", "frances", "franzosisch", "francese", "frans"]),
    "nl": ("neerlandês", ["dutch", "flemish", "nederlands", "neerlandes", "holandes", "vlaams",
                          "niederlandisch", "neerlandais", "nederlandse taal"]),
    "it": ("italiano", ["italian", "italiano", "italien", "italienisch", "italiaans"]),
    "da": ("dinamarquês", ["danish", "dansk", "dinamarques", "danes", "danois", "danisch", "deens"]),
    "sv": ("sueco", ["swedish", "svenska", "sueco", "suedois", "schwedisch", "zweeds"]),
    "no": ("norueguês", ["norwegian", "norsk", "noruegues", "noruego", "norvegien", "norwegisch"]),
    "fi": ("finlandês", ["finnish", "suomi", "finlandes", "finnois", "finnisch"]),
    "pl": ("polaco", ["polish language", "polish (", "fluent polish", "polski", "polaco", "polonais", "polnisch",
                      "polish speaker", "polish and english", "english and polish"]),
    "cs": ("checo", ["czech language", "fluent czech", "cestina", "czech and english", "english and czech", "checo"]),
    "hu": ("húngaro", ["hungarian", "magyar", "hungaro"]),
    "el": ("grego", ["greek language", "fluent greek", "greek and english", "english and greek", "grego", "griego"]),
    "ro": ("romeno", ["romanian", "romana", "romeno", "rumano"]),
    "sk": ("eslovaco", ["slovak", "slovencina", "eslovaco"]),
    "sl": ("esloveno", ["slovenian", "slovene", "slovenscina", "esloveno"]),
    "hr": ("croata", ["croatian", "hrvatski", "croata"]),
    "bg": ("búlgaro", ["bulgarian", "bulgaro"]),
    "lt": ("lituano", ["lithuanian", "lituano"]),
    "lv": ("letão", ["latvian", "letao", "leton"]),
    "et": ("estónio", ["estonian", "estonio"]),
    "ca": ("catalão", ["catalan", "catala", "catalao"]),
    "eu": ("basco", ["basque", "euskera", "euskara", "basco", "vasco"]),
}
NOMES_LINGUAS = {k: v[0] for k, v in LINGUAS.items()}
NOMES_LINGUAS.update({"pt": "português", "en": "inglês", "es": "espanhol"})

PALAVRAS_SUAVES = re.compile(
    r"(plus|advantage|advantageous|asset|desirable|nice to have|preferred|preferable|beneficial|bonus|"
    r"would be good|is a benefit|helpful|vantagem|valoriza|preferencial|desejavel|deseable|se valorara|"
    r"valorable|ventaja|un atout|souhaite|von vorteil|wunschenswert|wenn moglich|optional|opcional)")
PALAVRAS_FORTES = re.compile(
    r"(fluent|fluency|native|mother tongue|proficien|required|require|essential|must|mandatory|excellent|"
    r"very good|good command|command of|business level|working knowledge|knowledge of|skills in|"
    r"\bc1\b|\bc2\b|\bb2\b|written and spoken|spoken and written|written and verbal|verbal and written|"
    r"bilingual|fliessend|fliesend|verhandlungssicher|sehr gute|gute|kenntnisse|sprachkenntnisse|"
    r"obrigatorio|fluente|dominio|imprescindivel|imprescindible|requerido|nivel alto|nivel avanzado|"
    r"courant|maitrise|exige|indispensable|vloeiend|beheersing|ottima conoscenza|"
    r"languages?\s*:|language skills|idiomas?\s*:|linguas?\s*:)")

# palavras muito frequentes por língua, para saber em que língua está escrito o anúncio
STOP = {
    "en": "the and of to in for with you will our are is be on as we this your experience team",
    "pt": "de que e o a os as para com uma um em do da dos das na no experiencia equipa voce sera",
    "es": "de que y el la los las para con una un en del al por experiencia equipo usted sera tu",
    "de": "und der die das mit fur von zu im den ist wir sie ein eine auf bei erfahrung unser ihre",
    "fr": "et le la les des pour avec une un dans du vous nous est sur au experience notre votre",
    "nl": "en de het van een voor met je wij bij zijn op ervaring onze jouw ons is te",
    "it": "e il di la per con una un del della che sono nel alla esperienza nostro tuo gli",
    "da": "og at det er en til med for af vi du som har pa erfaring vores dig",
    "sv": "och att det ar en till med for av vi du som har pa erfarenhet var dig",
    "pl": "i w na z do sie jest dla oraz nie od jak doswiadczenie pracy",
    "fi": "ja on tai kanssa sinun meidan etta ovat tyo kokemus",
}
STOP = {k: set(v.split()) for k, v in STOP.items()}


def lingua_do_texto(texto):
    palavras = re.findall(r"[a-z]+", norm(texto)[:6000])
    if len(palavras) < 25:
        return None
    contagem = {l: sum(1 for p in palavras if p in s) for l, s in STOP.items()}
    melhor = max(contagem, key=contagem.get)
    if contagem[melhor] < 6:
        return None
    # PT e ES partilham muitas palavras: tanto faz, ambas permitidas
    return melhor


# frases do tipo "vontade de aprender X": o Pedro pode aprender, só não pode ser exigido saber já
RE_APRENDER = re.compile(r"(willing(ness)? to learn|eager(ness)? to learn|keen to learn|desire to learn|"
                         r"motivat\w* to learn|interest(ed)? in learning|open(ness)? to learn|ability to learn|"
                         r"will(ing)? to be trained|training (will be|is) provided|full training|we will train|"
                         r"no (prior )?experience (is )?(required|needed|necessary)|"
                         r"vontade de aprender|disponibilidade para aprender|interesse em aprender|formacao (sera )?dada|"
                         r"formacao inicial|ganas de aprender|disposicion para aprender|se dara formacion|"
                         r"lernbereitschaft|bereitschaft.{0,20}zu lernen)")
# frases em que a empresa fala de si ("com anos de experiência na indústria atrás de nós")
RE_EMPRESA_FALA = re.compile(r"(behind us|\bour (\d+\+? )?(years|decades)|\bwe (have|bring|ve)\b|\bwe are\b|"
                             r"\bwith (over |more than )?\d+ (years|decades)|since \d{4}|founded|a nossa experiencia|"
                             r"\bnossos? \d+ anos|\bcom mais de \d+ anos)")
RE_CANDIDATO = re.compile(r"(\byou\b|\byour\b|candidate|applicant|ideal|required|requirement|must|should|"
                          r"\bdeve\b|requisit|procuramos|perfil)")


def sem_aprender(t):
    """tira as frases que só pedem vontade de aprender"""
    return "\n".join(f for f in re.split(r"(?<=[.;!?\n])", t) if not RE_APRENDER.search(f))


def linguas_exigidas(texto, permitidas):
    """devolve {codigo: 'obrigatório'|'preferencial'} para línguas não permitidas mencionadas"""
    t = sem_aprender(norm(texto))
    res = {}
    for cod, (_nome, termos) in LINGUAS.items():
        if cod in permitidas:
            continue
        for termo in termos:
            tt = norm(termo)
            for m in re.finditer(r"(?<![a-z])" + re.escape(tt) + r"(?![a-z])", t):
                # evitar "German site", "Germany", "French Guiana", "Danish company" sem contexto de língua
                ini, fim = max(0, m.start() - 90), min(len(t), m.end() + 90)
                janela = t[ini:fim]
                janela = t[max(0, m.start() - 60):min(len(t), m.end() + 60)]
                if RE_CTX_LINGUA.search(janela):
                    nivel = "preferencial" if PALAVRAS_SUAVES.search(janela) else "obrigatório"
                    if res.get(cod) != "obrigatório":
                        res[cod] = nivel
        # títulos alemães tipo "Chemielaborant (m/w/d)"
    return res


RE_CTX_LINGUA = re.compile(
    r"(language|lingua|idioma|sprache|langue|taal|fluent|fluency|fluently|native|speak|speaking|spoken|"
    r"written|proficien|\bc1\b|\bc2\b|\bb1\b|\bb2\b|bilingual|mother tongue|kenntnisse|fluente|fluido|"
    r"dominio|courant|vloeiend|and english|english and|e ingles|y ingles|und englisch|englisch und|"
    r"et anglais|en engels|communication skills|verbal|knowledge|skills|conhecimento|conocimiento|niveau|"
    r"advantage|a plus|is a plus|asset|desirable|vantagem|valoriza|ventaja|valorable)")

TITULO_ESTRANGEIRO = [
    "m/w/d", "w/m/d", "m/w/x", "laborant", "chemiker", "mitarbeiter", "sachbearbeiter", "fachkraft",
    "pruefer", "prufer", "technicien", "chimiste", "ingenieur", "analyste", "laborantin",
    "analist", "medewerker", "laboratoriummedewerker", "chemicus", "tecnico di laboratorio", "chimico",
    "laborantka", "laboratorni", "kemist", "kemiker", "laboratorietekniker", "laborator", "vegyesz",
    "fur", "und ", "kontrolle", "qualitatskontrolle", "qualitatssicherung", "analytik", "pharmazeut",
]


def titulo_noutra_lingua(titulo):
    t = norm(titulo)
    return any(contem_termo(t, w.strip()) for w in TITULO_ESTRANGEIRO)


# ---------------------------------------------------------------- PhD
RE_PHD = re.compile(r"((?<![a-z])ph\.?\s?d(?![a-z])|doctorate|doctoral degree|doutoramento|doutorado|"
                    r"doctorado|doctorat|promoviert|abgeschlossene promotion|dottorato|post-?doc)")
RE_ALTERNATIVA = re.compile(r"(bachelor|\bbsc\b|\bb\.sc|\bba\b|master|\bmsc\b|\bm\.sc|degree in|licenciatura|"
                            r"mestrado|grado|licenciado|diploma|hnc|hnd|or equivalent|ou equivalente|"
                            r"o equivalente|or relevant experience|years of experience)")
RE_PHD_OBRIG = re.compile(r"(required|requires|essential|must|mandatory|minimum|obrigatorio|imprescindivel|"
                          r"imprescindible|requerido|necessario|necesario|need|you have|you hold|completed)")


def exige_phd(titulo, texto):
    """None | 'obrigatório' | 'preferencial'"""
    tt = norm(titulo)
    if re.search(r"(post-?doc|postdoctoral|phd student|phd position|doctoral (candidate|researcher)|"
                 r"doutorand|doktorand)", tt):
        return "obrigatório"
    t = norm(texto)
    # abreviaturas com pontos ("Ph.D. or M.Sc.") partiam a frase a meio e escondiam a alternativa
    t = re.sub(r"(?<![a-z])ph\.\s?d\.?", "phd", t)
    t = re.sub(r"(?<![a-z])([mb])\.\s?(sc|s|a|eng)\.?(?![a-z])", lambda m: m.group(1) + m.group(2), t)
    pior = None
    for m in RE_PHD.finditer(t):
        ini = max(t.rfind(".", 0, m.start()), t.rfind("\n", 0, m.start()), m.start() - 160)
        fim_p = [x for x in (t.find(".", m.end()), t.find("\n", m.end())) if x != -1]
        fim = min(fim_p + [m.end() + 160])
        frase = t[max(0, ini):fim]
        if RE_ALTERNATIVA.search(frase):
            pior = pior or None  # "BSc/MSc or PhD" -> OK
            continue
        if PALAVRAS_SUAVES.search(frase):
            pior = pior or "preferencial"
            continue
        if RE_PHD_OBRIG.search(frase) or re.search(r"(qualification|requirement|education|requisitos|formacao|formacion)", frase):
            return "obrigatório"
        pior = pior or "preferencial"
    return pior


# ---------------------------------------------------------------- CARRO
RE_CARRO = re.compile(
    r"(driving licen[cs]e|driver'?s licen[cs]e|drivers licen[cs]e|full clean licen[cs]e|valid licen[cs]e to drive|"
    r"own (car|vehicle|transport)|access to (a )?(car|vehicle)|willing(ness)? to drive|company car|"
    r"carta de conducao|carta de conducao|viatura propria|carro proprio|veiculo proprio|carta de condu|"
    r"carnet de conducir|permiso de conducir|vehiculo propio|coche propio|carne de conducir|"
    r"permis de conduire|permis b|vehicule personnel|vehicule|fuhrerschein|fahrerlaubnis|eigener pkw|"
    r"rijbewijs|patente di guida|patente b|korkort|korekort|forerkort|prawo jazdy|ajokortti)")


def exige_carro(texto):
    return bool(RE_CARRO.search(norm(texto)))


# ---------------------------------------------------------------- PRAZO / ABERTA
MESES = {m: i + 1 for i, ms in enumerate([
    "jan january janeiro enero janvier januar", "feb february fevereiro febrero fevrier februar",
    "mar march marco marzo mars marz", "apr april abril avril", "may maio mayo mai",
    "jun june junho junio juin juni", "jul july julho julio juillet juli", "aug august agosto aout",
    "sep sept september setembro septiembre septembre", "oct october outubro octubre octobre oktober",
    "nov november novembro noviembre novembre", "dec december dezembro diciembre decembre dezember"])
    for m in ms.split()}

RE_PRAZO = re.compile(
    r"(closing date|application deadline|deadline for applications|apply by|applications close|"
    r"closes on|close on|posting end date|end date|anticipated to close on|data limite|prazo de candidatura|"
    r"candidaturas ate|fecha limite|plazo de presentacion|date limite|bewerbungsfrist|einsendeschluss|"
    r"sluitingsdatum|scadenza)[^0-9a-z]{0,25}(.{0,40})")


def _parse_data_livre(s):
    s = norm(s)
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        return _d(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.search(r"(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})", s)
    if m:
        a = int(m.group(3)); a = a + 2000 if a < 100 else a
        return _d(a, int(m.group(2)), int(m.group(1)))
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s*(?:de\s+|of\s+)?([a-z]{3,10})\.?,?\s*(?:de\s+)?(\d{4})", s)
    if m and m.group(2)[:3] in MESES or (m and m.group(2) in MESES):
        mes = MESES.get(m.group(2)) or MESES.get(m.group(2)[:3])
        return _d(int(m.group(3)), mes, int(m.group(1)))
    m = re.search(r"([a-z]{3,10})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", s)
    if m and (m.group(1) in MESES or m.group(1)[:3] in MESES):
        mes = MESES.get(m.group(1)) or MESES.get(m.group(1)[:3])
        return _d(int(m.group(3)), mes, int(m.group(2)))
    return None


def _d(a, m, d):
    try:
        return date(a, m, d)
    except Exception:
        return None


def prazo_candidatura(texto):
    """data-limite encontrada no anúncio (date) ou None"""
    t = norm(texto)
    for m in RE_PRAZO.finditer(t):
        d = _parse_data_livre(m.group(2))
        if d:
            return d
    return None


RE_FECHADA = re.compile(
    r"(no longer accepting applications|no longer available|this job (has )?(expired|closed)|"
    r"position (has been )?(filled|closed)|job is closed|posting (has )?closed|vaga (encerrada|fechada|expirada)|"
    r"oferta (cerrada|caducada|expirada)|ya no acepta|n.o aceita mais candidaturas|"
    r"diese stelle ist nicht mehr|nicht mehr verfugbar|n'est plus disponible|offre expiree|"
    r"the job you are looking for is no longer|sorry, this job)")


def texto_indica_fechada(texto):
    return bool(RE_FECHADA.search(norm(texto)))


# ---------------------------------------------------------------- DATAS
def parse_data(valor):
    """aceita ISO, epoch (s ou ms), 'Posted 3 Days Ago', 'há 2 dias', '2 weeks ago' -> 'AAAA-MM-DD' ou ''"""
    if valor is None or valor == "":
        return ""
    hoje = date.today()
    if isinstance(valor, (int, float)):
        v = valor / 1000 if valor > 10 ** 11 else valor
        try:
            return datetime.utcfromtimestamp(v).date().isoformat()
        except Exception:
            return ""
    s = norm(valor)
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return m.group(0)
    if re.search(r"(today|hoje|hoy|just now|agora|heute|aujourd)", s):
        return hoje.isoformat()
    if re.search(r"(yesterday|ontem|ayer|gestern|hier)", s):
        return (hoje - timedelta(days=1)).isoformat()
    m = re.search(r"(\d+)\+?\s*(minute|hour|hora|day|dia|week|semana|month|mes|year|ano)", s)
    if m:
        n = int(m.group(1)); u = m.group(2)
        dias = {"minute": 0, "hour": 0, "hora": 0, "day": 1, "dia": 1, "week": 7, "semana": 7,
                "month": 30, "mes": 30, "year": 365, "ano": 365}[u] * n
        return (hoje - timedelta(days=dias)).isoformat()
    d = _parse_data_livre(s)
    if d:
        return d.isoformat()
    try:  # RFC 2822 (RSS)
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(str(valor)).date().isoformat()
    except Exception:
        return ""


# ---------------------------------------------------------------- TÍTULO / PONTUAÇÃO
def titulo_corresponde(titulo, perfil):
    t = norm(titulo)
    permitido = any(contem_termo(t, x) for x in perfil.get("permitir_titulo", []))
    if not permitido and any(contem_termo(t, x) for x in perfil.get("excluir_titulo", [])):
        return False
    return any(contem_termo(t, x) for x in perfil.get("termos_titulo", []))


def pontuar(vaga, perfil):
    """devolve a pontuação e guarda em vaga['_encaixe'] a explicação de cada parcela"""
    t = norm(vaga.get("titulo", ""))
    partes = [("Ponto de partida", 50)]
    forte = [x for x in perfil.get("termos_fortes", []) if contem_termo(t, x)]
    if forte:
        partes.append((f"Título muito próximo do teu perfil ({forte[0]})", 20))
    bonus = [x for x in perfil.get("bonificar_titulo", []) if contem_termo(t, x)]
    if bonus:
        partes.append(("Nível de entrada no título (" + ", ".join(bonus[:3]) + ")", 8 * len(bonus)))
    penal = [x for x in perfil.get("penalizar_titulo", []) if contem_termo(t, x)]
    if penal:
        partes.append(("Cargo mais sénior (" + ", ".join(penal[:3]) + ")", -15 * len(penal)))
    if vaga.get("pais") in perfil.get("paises_preferidos", []):
        partes.append(("País preferido", 6))
    f = vaga.get("flags", {})
    if f.get("phd") == "preferencial":
        partes.append(("PhD é vantagem", -10))
    if any(v == "preferencial" for v in f.get("linguas", {}).values()):
        partes.append(("Outra língua é vantagem", -5))
    pub = vaga.get("publicado")
    if pub:
        try:
            idade = (date.today() - date.fromisoformat(pub)).days
            if max(0, 10 - idade // 3):
                partes.append((f"Publicada há {idade} dias", max(0, 10 - idade // 3)))
        except Exception:
            pass
    vaga["_encaixe"] = partes
    return max(0, min(100, sum(p for _, p in partes)))


def analisar(vaga, perfil):
    """preenche vaga['flags'] com base no título + descrição"""
    perm = set(perfil.get("linguas_permitidas", ["pt", "en", "es"]))
    titulo = vaga.get("titulo", "")
    desc = vaga.get("descricao", "") or ""
    flags = {"verificado": len(desc) > 200}
    flags["phd"] = exige_phd(titulo, desc)
    flags["carro"] = exige_carro(desc + " " + titulo)
    flags["linguas"] = linguas_exigidas(desc, perm) if desc else {}
    la = lingua_do_texto(desc) if desc else None
    flags["lingua_anuncio"] = la if (la and la not in perm) else None
    flags["titulo_estrangeiro"] = titulo_noutra_lingua(titulo)
    pz = prazo_candidatura(desc) if desc else None
    flags["prazo"] = pz.isoformat() if pz else None
    if pz and pz < date.today():
        vaga["aberta"] = 0
        vaga["motivo_fechada"] = "prazo terminou em " + pz.isoformat()
    if desc and texto_indica_fechada(desc[:3000]):
        vaga["aberta"] = 0
        vaga["motivo_fechada"] = "o anúncio diz que já não aceita candidaturas"
    vaga["flags"] = flags
    vaga["pontuacao"] = pontuar(vaga, perfil)
    return vaga


# ================================================================ PERFIL DO PEDRO (versão nuvem)
# ---- relocalização
RE_RELOC_NAO = re.compile(
    r"(no relocation|relocation (assistance |support |package )?(is )?not (available|offered|provided|possible)|"
    r"unable to (offer|provide) relocation|not (able|eligible) .{0,30}relocation|without relocation|"
    r"cannot (offer|provide) relocation|relocation (will )?not be (provided|offered)|"
    r"only apply if (this location is )?accessible|sem apoio (de|a|para) (re)?localiza|"
    r"sin (ayuda de )?reubicacion|no se ofrece reubicacion|pas de relocalisation)")
RE_RELOC_SIM = re.compile(
    r"(relocation (assistance|package|support|allowance|bonus|benefits?|costs?|help|program)|"
    r"relocation (is|will be) (available|provided|offered|supported)|support (with|for) (your )?relocation|"
    r"help (with|you) relocat|assist(ance)? (with|in) relocat|relocation available|we (offer|provide) relocation|"
    r"relocation to [a-z]+ (is )?(supported|available)|international mobility package|"
    r"apoio (a|à|na|para a|de) (re)?localiza|ajuda (de|na|para a) (re)?localiza|pacote de (re)?localiza|"
    r"apoio a mudanca|reubicacion|ayuda (a|para|con) la (re)?ubicacion|paquete de (re)?ubicacion|"
    r"aide a la (re)?localisation|umzugskosten|umzugsunterstutzung|relocation-paket|relocation package)")


def relocalizacao(texto):
    t = norm(texto)
    if RE_RELOC_NAO.search(t):
        return "nao"
    if RE_RELOC_SIM.search(t):
        return "sim"
    return None


# ---- visto (Reino Unido)
RE_VISTO_NAO = re.compile(
    r"((no|not|unable to|cannot|can ?not|can't|will not|won't|do not|does not|don't) .{0,25}(offer |provide )?"
    r"(visa )?sponsor|sponsorship (is )?not (available|offered|provided|possible)|without (the need for )?"
    r"(visa )?sponsorship|must (have|hold|already have) .{0,30}right to (work|live)|"
    r"(full |existing )?right to work in the (uk|united kingdom) (is )?(required|essential)|"
    r"eligible to work in the (uk|united kingdom) without)")
RE_VISTO_SIM = re.compile(
    r"(visa sponsorship (is |may be )?(available|offered|provided|considered)|we (can|will|are able to) sponsor|"
    r"sponsorship (is )?available|skilled worker (visa|sponsorship)|able to sponsor|offer (visa )?sponsorship)")


def visto_uk(texto):
    t = norm(texto)
    if RE_VISTO_NAO.search(t):
        return "nao"
    if RE_VISTO_SIM.search(t):
        return "sim"
    return None


# ---- experiência GMP exigida
RE_GMP = re.compile(r"(c?gmp|gxp|glp|good manufacturing practice|good laboratory practice|regulated (lab|laboratory|environment))")


def exige_gmp(texto):
    """'obrigatório' se pede EXPERIÊNCIA em ambiente GMP/GLP; 'preferencial' se é vantagem; None se não pede"""
    t = sem_aprender(norm(texto))
    pior = None
    for m in RE_GMP.finditer(t):
        ini = max(t.rfind(".", 0, m.start()), t.rfind("\n", 0, m.start()), m.start() - 200)
        fins = [x for x in (t.find(".", m.end()), t.find("\n", m.end())) if x != -1]
        frase = t[max(0, ini):min(fins + [m.end() + 200])]
        if not re.search(r"(experience|experiencia|background|track record|worked|working in|proven|hands-on|"
                         r"anos|years|ervaring|erfahrung)", frase):
            continue  # é só uma tarefa do cargo ("trabalhar segundo GMP"), não um requisito de experiência
        if PALAVRAS_SUAVES.search(frase) or re.search(r"(or (any )?other regulated|or similar|or equivalent|"
                                                     r"ou similar|ou equivalente|o similar)", frase):
            pior = pior or "preferencial"  # GMP é só uma das opções aceites
            continue
        return "obrigatório"
    return pior


# ---- experiência na indústria exigida
RE_INDUSTRIA = re.compile(
    r"(industry|industrial|in (a|an) (pharmaceutical|chemical|biotech|commercial|contract|cro|cdmo|manufacturing|gmp|qc|"
    r"regulated|production|quality control) (company|environment|setting|laboratory|lab|organi[sz]ation|facility)|"
    r"pharmaceutical (company|environment|setting|sector|qc|laboratory|lab)|commercial (lab|laboratory|setting|environment)|"
    r"contract (research|testing|laboratory|manufacturing)|\bcro\b|\bcdmo\b|manufacturing environment|"
    r"industria|industrie|sector privado|setor privado|empresa farmaceutica|laboratorio farmaceutico)")
RE_EXPERIENCIA = re.compile(r"(experience|experienced|experiencia|background|track record|worked|working in|"
                            r"erfahrung|ervaring|years|anos|anos de)")
RE_ACADEMIA_OK = re.compile(r"(academ|universit|or (relevant )?research|research or industr|industry or academ|"
                            r"industr\w*\s?(or|/|and/or|ou|o)\s?(\w+ )?(research|r&d|investigac|academ|lab)|"
                            r"(research|investigac\w*|academ\w*)\s?(or|/|and/or|ou|o)\s?(\w+ )?industr|"
                            r"industria ou investigacao|investigacao ou industria|industria o investigacion|"
                            r"industrial or academic|academic or industrial|or equivalent|ou academ|o academ)")


def exige_industria(texto):
    """'obrigatório' se exige experiência na indústria; 'preferencial' se é vantagem; None se não pede"""
    t = sem_aprender(norm(texto))
    pior = None
    for m in RE_INDUSTRIA.finditer(t):
        ini = max(t.rfind(".", 0, m.start()), t.rfind("\n", 0, m.start()), m.start() - 220)
        fins = [x for x in (t.find(".", m.end()), t.find("\n", m.end())) if x != -1]
        frase = t[max(0, ini):min(fins + [m.end() + 220])]
        if not RE_EXPERIENCIA.search(frase) or RE_ACADEMIA_OK.search(frase):
            continue  # fala da indústria mas não como requisito, ou aceita experiência académica
        if RE_EMPRESA_FALA.search(frase) and not RE_CANDIDATO.search(frase):
            continue  # é a empresa a falar da sua própria experiência
        if PALAVRAS_SUAVES.search(frase):
            pior = pior or "preferencial"
            continue
        return "obrigatório"
    return pior


# ---- ensaios biológicos / biologia (o Pedro não tem esta formação)
RE_BIO = re.compile(
    r"(bio-?assays?|biological assays?|cell[- ]based|cell cultur|mammalian cell|elisa\b|immuno-?assays?|"
    r"potency assays?|binding assays?|ligand binding|molecular biology|\bq?pcr\b|flow cytometr|"
    r"ensaios? biologic|ensayos? biologic|cultura(s)? celula|cultivo(s)? celula|biologia molecular|"
    r"microbiological (testing|methods|analysis)|protein (characteri[sz]ation|analysis|purification)|"
    r"antibod|monoclonal|biologics|virus|viral vector|bioanalytical)")
RE_SABER = re.compile(r"(experience|experienced|knowledge|familiar|hands-on|hands on|proficien|expertise|skills?\b|"
                      r"background|understanding of|trained in|competenc|experiencia|conhecimento|conocimiento|"
                      r"dominio|erfahrung|kenntnis)")
RE_BIO_TITULO = re.compile(r"(biolog|protein|bioassay|bioanaly|cell|virus|viral|microbiolog|molecular|antibod|"
                           r"immuno|elisa|pcr|vaccin)")


def exige_bio(titulo, texto):
    """'obrigatório' se a vaga pede experiência em ensaios biológicos/biologia; 'preferencial' se é vantagem"""
    if RE_BIO_TITULO.search(norm(titulo)):
        return "obrigatório"
    t = sem_aprender(norm(texto))
    pior = None
    for m in RE_BIO.finditer(t):
        ini = max(t.rfind(".", 0, m.start()), t.rfind("\n", 0, m.start()), m.start() - 220)
        fins = [x for x in (t.find(".", m.end()), t.find("\n", m.end())) if x != -1]
        frase = t[max(0, ini):min(fins + [m.end() + 220])]
        if not RE_SABER.search(frase):
            continue  # só fala do assunto (ex.: "empresa de biológicos"), não o pede
        if PALAVRAS_SUAVES.search(frase):
            pior = pior or "preferencial"
            continue
        return "obrigatório"
    return pior


# ---- anos de experiência pedidos
RE_ANOS = re.compile(
    r"(?:minimum (?:of )?|at least |min\.? |minimo (?:de )?|al menos |pelo menos )?(\d{1,2})\s*\+?\s*"
    r"(?:-|–|to|a)?\s*(?:\d{1,2}\s*)?\+?\s*(?:years?|yrs|anos|anos de|anos|años)\b(?:\s+\w+){0,5}?\s+"
    r"(?:of\s+)?(?:\w+\s+){0,4}?(?:experience|experiencia|work experience|industry|industrial)")


def anos_pedidos(texto):
    t = norm(texto)
    anos = [int(m.group(1)) for m in RE_ANOS.finditer(t) if 0 < int(m.group(1)) <= 15]
    return max(anos) if anos else None


def competencias(texto, lista):
    t = norm(texto)
    return [c for c in lista if contem_termo(t, c)]


# ---- classificação final
RE_CLINICO = re.compile(
    r"(analises clinicas|tecnicos? (superior )?de analises|colheitas?\b|laboratorio(s)? (de )?(analises )?clinico|"
    r"diagnostico medico|patologia clinica|cientista biomedic|biomedical scientist|medical laborator|"
    r"clinical laborator|phlebotom|\bhcpc\b|ibms|tecnico de diagnostico e terapeutica|cedula profissional)")


def clinico(texto):
    """vagas de análises clínicas / diagnóstico médico (pedem formação e cédula da área da saúde)"""
    return bool(RE_CLINICO.search(norm(texto)))


RE_SINTESE = re.compile(
    r"(organic synthesis|synthetic chemistry|multi-?step synthesis|synthetic routes?|route scouting|"
    r"medicinal chemistry|synthesi[sz]e (novel|new|target) (compounds|molecules)|retrosynth|"
    r"sintese organica|sintesis organica|rutas? sintetica|vias? de sintese)")
RE_ANALITICO = re.compile(r"(analytic|analitic|qc\b|quality control|controlo de qualidade|control de calidad|hplc|"
                          r"chromatograph|cromatograf|lc-ms|gc-ms|laboratory analyst|lab analyst)")


def sintese(titulo, desc):
    """vaga de síntese: título sem nada de análise e anúncio a falar de síntese orgânica / química medicinal"""
    if RE_ANALITICO.search(norm(titulo)):
        return False
    return len(set(m.group(0) for m in RE_SINTESE.finditer(norm(desc)))) >= 1


# títulos ambíguos ("QC Analyst", "Analytical Scientist") também aparecem em tech, finança e dados:
# nesses casos o anúncio tem de falar de laboratório/química
RE_LAB_TEXTO = re.compile(r"(laborat|chemi|chemis|quimic|hplc|uplc|\bgc\b|gc-ms|lc-ms|chromatogra|cromatogra|spectro|"
                          r"espectro|titrat|titula|\bsamples?\b|amostras?|muestras?|analytical method|metodos? analitic|"
                          r"\bgmp\b|\bglp\b|\blims\b|pharma|farmac|reagent|reagente|wet chemistry|ftir|nmr|"
                          r"dissolution|stability|estabilidade|raw materials?|materias? primas?|iso 17025)")
RE_TECH_TEXTO = re.compile(r"(software|\bsql\b|python|selenium|test cases?|test automation|\bapi\b|front-?end|"
                           r"back-?end|\bkyc\b|\baml\b|anti-money|financial crime|fraud|compliance analyst|"
                           r"call cent|customer (service|support)|dashboards?|power bi|tableau|data pipeline|"
                           r"user stories|agile|scrum|jira)")
RE_TITULO_AMBIGUO = re.compile(r"^(senior |junior |sr\.? |jr\.? )?(qc|qa|quality( control| assurance)?|analytical"
                               r"( r&d| development)?|r&d)( analyst| scientist| specialist| associate)?\b")


def nao_laboratorio(titulo, desc):
    """vaga com título ambíguo cujo anúncio é de tech/finança e não de laboratório"""
    if not desc or len(desc) < 300:
        return False
    if re.search(r"(chemi|quimic|hplc|laborat|\blab\b|chromat|cromat|spectr|espectr|formulat|stability|qc chem)",
                 norm(titulo)):
        return False  # o próprio título já é de laboratório
    t = norm(desc)
    if len(RE_LAB_TEXTO.findall(t)) >= 2:
        return False
    return bool(RE_TECH_TEXTO.search(t)) or len(RE_LAB_TEXTO.findall(t)) == 0


def classificar(vaga, perfil):
    """
    acrescenta flags (relocalização, visto, gmp, anos, competências) e define vaga['nivel']:
      'perfeita'   -> email imediato
      'boa'        -> resumo diário
      'descartada' -> não aparece nem é enviada
    """
    analisar(vaga, perfil)
    f = vaga["flags"]
    desc = vaga.get("descricao", "") or ""
    pais = vaga.get("pais")
    f["relocalizacao"] = relocalizacao(desc) if desc else None
    f["visto"] = visto_uk(desc) if (desc and pais == "GB") else None
    f["gmp"] = exige_gmp(desc) if desc else None
    f["anos"] = anos_pedidos(desc) if desc else None
    f["industria"] = exige_industria(desc) if desc else None
    comp = competencias(desc + " " + vaga.get("titulo", ""), perfil.get("competencias_cv", []))
    f["competencias"] = comp
    partes = list(vaga.pop("_encaixe", []) or [("Ponto de partida", 50)])
    if comp:
        partes.append((f"{len(comp)} técnicas do teu CV no anúncio", min(20, 4 * len(comp))))
    if f["relocalizacao"] == "sim":
        partes.append(("Oferece ajuda à relocalização", 10))
    if f["anos"] and f["anos"] >= int(perfil.get("anos_max", 5)):
        partes.append((f"Pede {f['anos']}+ anos de experiência", -15))
    if f["gmp"] == "preferencial":
        partes.append(("Experiência GMP é vantagem", -5))
    if f["industria"] == "preferencial":
        partes.append(("Experiência na indústria é vantagem", -5))
    f["biologia"] = exige_bio(vaga.get("titulo", ""), desc)
    if f["biologia"] == "obrigatório":
        partes.append(("Pede experiência em ensaios biológicos / biologia", -25))
    elif f["biologia"] == "preferencial":
        partes.append(("Ensaios biológicos são vantagem", -8))
    total = sum(p for _, p in partes)
    if total > 100:
        partes.append(("Encaixe máximo é 100", 100 - total))
    elif total < 0:
        partes.append(("Encaixe mínimo é 0", -total))
    vaga["pontuacao"] = max(0, min(100, total))

    motivos = []
    if f.get("carro"):
        motivos.append("pede carta/carro")
    if any(n == "obrigatório" for n in f.get("linguas", {}).values()) or f.get("lingua_anuncio"):
        motivos.append("exige outra língua")
    if f["gmp"] == "obrigatório" and not perfil.get("aceitar_gmp", False):
        motivos.append("exige experiência GMP")
    if f["industria"] == "obrigatório" and pais != "PT" and not perfil.get("aceitar_industria", False):
        motivos.append("exige experiência na indústria")
    if pais not in ("PT",) and f["relocalizacao"] == "nao":
        motivos.append("sem relocalização")
    if pais == "GB" and f["visto"] == "nao":
        motivos.append("Reino Unido sem patrocínio de visto")
    f["tech"] = nao_laboratorio(vaga.get("titulo", ""), desc)
    if f["tech"]:
        motivos.append("não é de laboratório (tech/finança/dados)")
    f["clinico"] = clinico(vaga.get("titulo", "") + " " + desc[:4000])
    if f["clinico"]:
        motivos.append("análises clínicas / saúde")
    f["sintese"] = sintese(vaga.get("titulo", ""), desc[:5000])
    if f["sintese"]:
        motivos.append("vaga de síntese")
    f["motivos_descartada"] = motivos
    pede_phd = f.get("phd") == "obrigatório" or bool(
        re.search(r"post-?doc|postdoctoral|research fellow|lecturer|assistant professor", norm(vaga.get("titulo", ""))))

    if motivos:
        nivel = "descartada"
        if vaga["pontuacao"] > 25:  # fora dos teus filtros: não pode ter encaixe alto
            partes.append(("Fora dos teus filtros: limite de 25", 25 - vaga["pontuacao"]))
            vaga["pontuacao"] = 25
    elif pede_phd:
        nivel = "phd"       # só aparece na página se ligares "mostrar vagas que pedem PhD"; não manda email
    elif pais == "PT":
        nivel = "perfeita"  # em Portugal: manda todas
    elif not f.get("verificado"):
        nivel = "boa"       # não deu para ler o anúncio
    elif f["relocalizacao"] == "sim" and (pais != "GB" or f["visto"] == "sim") \
            and not (f["anos"] and f["anos"] >= int(perfil.get("anos_max", 5))) \
            and vaga["pontuacao"] >= int(perfil.get("pontuacao_minima_perfeita", 55)):
        nivel = "perfeita"
    else:
        nivel = "boa"
    vaga["nivel"] = nivel
    f["encaixe"] = [[texto, pontos] for texto, pontos in partes if pontos]
    return vaga
