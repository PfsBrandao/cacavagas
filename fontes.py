# -*- coding: utf-8 -*-
"""
Fontes de vagas do CaçaVagas.

Tipos de fonte (campo "tipo" em empresas.json):
  workday, smartrecruiters, greenhouse, lever, ashby, recruitee, icims  -> portais de carreiras das empresas
  pagina    -> qualquer página de resultados (link com {termo}), lida de forma genérica
  link      -> só um atalho para abrir no browser (não é pesquisado automaticamente)
Portais gerais: linkedin, jooble, jobrxiv
"""
import json
import re
import threading
import time
from urllib.parse import quote, quote_plus, urljoin, urlparse

import warnings

import requests
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

import filtros as F

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")
TIMEOUT = 25
_local = threading.local()


class ErroFonte(Exception):
    pass


# ids de vagas já guardadas: para estas não se volta a descarregar o anúncio completo
CONHECIDOS = set()


def id_vaga(v):
    import hashlib
    ex = v.get("extra") or {}
    if ex.get("tipo") == "linkedin" and ex.get("id"):
        base = "linkedin:" + ex["id"]
    else:
        base = ex.get("api") or v.get("url") or (v.get("fonte", "") + v.get("titulo", "") + v.get("empresa", ""))
    base = base.split("#")[0].rstrip("/").lower()
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:16]


def conhecida(v):
    if id_vaga(v) in CONHECIDOS:
        v["conhecida"] = True
        return True
    return False


def sessao():
    s = getattr(_local, "s", None)
    if s is None:
        s = requests.Session()
        s.headers.update({"User-Agent": UA, "Accept-Language": "en-GB,en;q=0.9,pt;q=0.8,es;q=0.7"})
        _local.s = s
    return s


_TRAVAO = threading.Lock()
_ULTIMO = {"t": 0.0}
WD_BLOQUEIOS = {"seguidos": 0}


class WorkdayBloqueado(ErroFonte):
    pass


def _travar(url):
    """o Workday bloqueia (429) se recebe pedidos depressa demais: no máximo ~1,5 pedidos/segundo no total"""
    if "myworkdayjobs.com" not in url:
        return
    with _TRAVAO:
        if WD_BLOQUEIOS["seguidos"] >= 4:
            raise WorkdayBloqueado("o Workday está a bloquear pedidos (429); tenta na próxima hora")
        espera = _ULTIMO["t"] + 2.0 - time.time()
        if espera > 0:
            time.sleep(espera)
        _ULTIMO["t"] = time.time()


def pedido(metodo, url, tentativas=3, **kw):
    kw.setdefault("timeout", TIMEOUT)
    ultimo = None
    wd = "myworkdayjobs.com" in url
    for i in range(2 if wd else tentativas):
        try:
            _travar(url)
            r = sessao().request(metodo, url, **kw)
            if wd:
                WD_BLOQUEIOS["seguidos"] = WD_BLOQUEIOS["seguidos"] + 1 if r.status_code == 429 else 0
            if r.status_code in (429, 502, 503, 504):
                ultimo = r
                time.sleep((30 if wd else 4) * (i + 1))
                continue
            return r
        except WorkdayBloqueado:
            raise
        except requests.RequestException as e:
            ultimo = e
            time.sleep(2 * (i + 1))
    if isinstance(ultimo, requests.Response):
        return ultimo
    raise ErroFonte(f"sem ligação a {urlparse(url).netloc}: {ultimo}")


def GET(url, **kw):
    return pedido("GET", url, **kw)


def POST(url, **kw):
    return pedido("POST", url, **kw)


def nova_vaga(fonte, empresa, titulo, local, url, publicado="", descricao="", pais_hint=None, extra=None):
    pais, eu = F.detetar_pais(local, pais_hint)
    return {
        "fonte": fonte, "empresa": (empresa or "").strip(), "titulo": F.strip_html(titulo).strip(),
        "local": (local or "").strip(), "pais": pais, "europa": eu, "url": url,
        "publicado": F.parse_data(publicado), "descricao": descricao or "", "extra": extra or {},
        "aberta": 1,
    }


def termos(perfil, chave):
    return [t for t in perfil.get(chave, []) if t.strip()]


# ======================================================================= WORKDAY
WD_SITES_COMUNS = ["External", "Careers", "careers", "External_Careers", "ExternalCareers", "Search",
                   "SearchJobs", "jobs", "Jobs", "External_Career_Site", "en-US"]
WD_NUMEROS = ["wd1", "wd3", "wd5", "wd103", "wd12", "wd501", "wd502", "wd2", "wd10"]


def _wd_base(emp):
    return f"https://{emp['tenant']}.{emp['wd']}.myworkdayjobs.com"


def _wd_api(emp):
    return f"{_wd_base(emp)}/wday/cxs/{emp['tenant']}/{emp['site']}"


def _wd_teste(emp):
    try:
        r = POST(_wd_api(emp) + "/jobs", json={"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""},
                 tentativas=1, timeout=15)
        return r.status_code == 200 and "jobPostings" in r.text
    except ErroFonte:
        return False


def workday_descobrir(emp, log=print):
    """tenta corrigir 'wd' e 'site' de uma empresa Workday. Devolve emp corrigida ou None."""
    if _wd_teste(emp):
        return emp
    numeros = [emp.get("wd")] + [w for w in WD_NUMEROS if w != emp.get("wd")]
    for wd in numeros:
        cand = dict(emp, wd=wd)
        base = _wd_base(cand)
        try:
            r = GET(base + "/", tentativas=1, timeout=15, allow_redirects=True)
        except ErroFonte:
            continue
        if r.status_code >= 500 and r.status_code != 503:
            continue
        sites = []
        m = re.search(r"myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([^/?#]+)", r.url)
        if m and m.group(1) not in ("wday", ""):
            sites.append(m.group(1))
        sites += re.findall(r"/wday/cxs/%s/([A-Za-z0-9_\-]+)" % re.escape(emp["tenant"]), r.text or "")
        sites += [emp.get("site")] + WD_SITES_COMUNS + [
            emp["tenant"] + "Careers", emp["tenant"] + "_Careers", emp["tenant"].upper(),
            emp["tenant"].capitalize() + "Careers", emp["tenant"].capitalize() + "_Careers"]
        vistos = set()
        for s in sites:
            if not s or s in vistos:
                continue
            vistos.add(s)
            c2 = dict(cand, site=s)
            if _wd_teste(c2):
                log(f"   {emp['nome']}: endereço corrigido para {c2['wd']}/{c2['site']}")
                return c2
    return None


def workday_buscar(emp, perfil, log, parar):
    api = _wd_api(emp)
    base = _wd_base(emp)
    encontrados = {}
    falhas = 0
    for termo in termos(perfil, "termos_pesquisa_workday") or termos(perfil, "termos_pesquisa_empresas"):
        for offset in range(0, perfil.get("max_por_termo_workday", 20), 20):
            if parar.is_set():
                return []
            r = POST(api + "/jobs", json={"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": termo})
            if r.status_code != 200:
                falhas += 1
                if falhas >= 2 and not encontrados:
                    raise ErroFonte(f"Workday respondeu {r.status_code}")
                break
            posts = (r.json() or {}).get("jobPostings", []) or []
            for p in posts:
                path = p.get("externalPath")
                if not path or path in encontrados:
                    continue
                if not F.titulo_corresponde(p.get("title", ""), perfil):
                    continue
                local = p.get("locationsText", "")
                pais, eu = F.detetar_pais(local)
                if not eu:
                    continue
                encontrados[path] = p
            if len(posts) < 20:
                break
    vagas = []
    for path, p in encontrados.items():
        if parar.is_set():
            break
        v = nova_vaga("Empresa", emp["nome"], p.get("title", ""), p.get("locationsText", ""),
                      f"{base}/en-US/{emp['site']}{path}", p.get("postedOn", ""),
                      extra={"tipo": "workday", "api": api + path})
        if conhecida(v):
            vagas.append(v)
            continue
        _wd_detalhe(v)
        if v["europa"]:
            vagas.append(v)
    return vagas


def _wd_detalhe(v):
    try:
        r = GET(v["extra"]["api"], tentativas=2)
    except ErroFonte:
        return
    if r.status_code in (404, 410):
        v["aberta"] = 0
        v["motivo_fechada"] = "removida do portal"
        return
    if r.status_code != 200:
        return
    info = (r.json() or {}).get("jobPostingInfo", {}) or {}
    v["descricao"] = F.strip_html(info.get("jobDescription", ""))
    locs = [info.get("location", "")] + list(info.get("additionalLocations", []) or [])
    locs = [l for l in locs if l]
    if locs:
        v["local"] = " ; ".join(locs)
    pais_desc = (info.get("country") or {}).get("descriptor", "")
    pais, eu = F.detetar_pais(" ; ".join(locs + [pais_desc]))
    if pais_desc:
        p2, eu2 = F.detetar_pais(pais_desc)
        if p2 and p2 != "?":
            pais, eu = p2, eu2
        elif not eu2:
            pais, eu = None, False
    v["pais"], v["europa"] = pais, eu
    if info.get("startDate"):
        v["publicado"] = F.parse_data(info["startDate"])
    if info.get("canApply") is False:
        v["aberta"] = 0
        v["motivo_fechada"] = "o portal já não aceita candidaturas"
    if info.get("endDate"):
        fim = F.parse_data(info["endDate"])
        if fim:
            v.setdefault("flags_extra", {})["prazo"] = fim
            from datetime import date
            if fim < date.today().isoformat():
                v["aberta"] = 0
                v["motivo_fechada"] = "prazo terminou em " + fim


def workday_verificar(v):
    r = GET(v["extra"]["api"], tentativas=2)
    if r.status_code in (404, 410):
        return False, "removida do portal"
    if r.status_code == 200:
        info = (r.json() or {}).get("jobPostingInfo", {}) or {}
        if info.get("canApply") is False:
            return False, "o portal já não aceita candidaturas"
        return True, ""
    return None, f"resposta {r.status_code}"


# ======================================================================= SMARTRECRUITERS
def smartrecruiters_buscar(emp, perfil, log, parar):
    cid = emp["id"]
    vistos = {}
    for termo in termos(perfil, "termos_pesquisa_empresas"):
        for offset in range(0, 300, 100):
            if parar.is_set():
                return []
            r = GET(f"https://api.smartrecruiters.com/v1/companies/{cid}/postings",
                    params={"q": termo, "limit": 100, "offset": offset})
            if r.status_code != 200:
                raise ErroFonte(f"SmartRecruiters respondeu {r.status_code}")
            d = r.json() or {}
            cont = d.get("content", []) or []
            for p in cont:
                if p.get("id") in vistos or not F.titulo_corresponde(p.get("name", ""), perfil):
                    continue
                loc = p.get("location", {}) or {}
                local = loc.get("fullLocation") or ", ".join(x for x in [loc.get("city"), loc.get("region"),
                                                                         (loc.get("country") or "").upper()] if x)
                pais, eu = F.detetar_pais(local, loc.get("country"))
                if eu:
                    vistos[p["id"]] = (p, local, loc.get("country"))
            if len(cont) < 100:
                break
    vagas = []
    for pid, (p, local, cc) in vistos.items():
        if parar.is_set():
            break
        api = f"https://api.smartrecruiters.com/v1/companies/{cid}/postings/{pid}"
        v = nova_vaga("Empresa", emp["nome"], p.get("name", ""), local,
                      f"https://jobs.smartrecruiters.com/{cid}/{pid}", p.get("releasedDate", ""),
                      pais_hint=cc, extra={"tipo": "smartrecruiters", "api": api})
        if conhecida(v):
            vagas.append(v)
            continue
        try:
            r = GET(api, tentativas=2)
            if r.status_code == 200:
                d = r.json() or {}
                secs = ((d.get("jobAd") or {}).get("sections") or {})
                v["descricao"] = "\n".join(F.strip_html((s or {}).get("text", "")) for s in secs.values())
                v["url"] = d.get("postingUrl") or d.get("applyUrl") or v["url"]
                if d.get("active") is False:
                    v["aberta"] = 0
                    v["motivo_fechada"] = "anúncio inativo"
            elif r.status_code == 404:
                v["aberta"] = 0
                v["motivo_fechada"] = "removida do portal"
        except ErroFonte:
            pass
        vagas.append(v)
    return vagas


def smartrecruiters_verificar(v):
    r = GET(v["extra"]["api"], tentativas=2)
    if r.status_code == 404:
        return False, "removida do portal"
    if r.status_code == 200:
        if (r.json() or {}).get("active") is False:
            return False, "anúncio inativo"
        return True, ""
    return None, f"resposta {r.status_code}"


# ======================================================================= GREENHOUSE / LEVER / ASHBY / RECRUITEE
def greenhouse_buscar(emp, perfil, log, parar):
    t = emp["id"]
    r = GET(f"https://boards-api.greenhouse.io/v1/boards/{t}/jobs", params={"content": "true"})
    if r.status_code != 200:
        raise ErroFonte(f"Greenhouse respondeu {r.status_code}")
    vagas = []
    for j in (r.json() or {}).get("jobs", []):
        if not F.titulo_corresponde(j.get("title", ""), perfil):
            continue
        v = nova_vaga("Empresa", emp["nome"], j.get("title"), (j.get("location") or {}).get("name", ""),
                      j.get("absolute_url"), j.get("first_published") or j.get("updated_at"),
                      F.strip_html(F.strip_html(j.get("content", ""))),
                      extra={"tipo": "greenhouse", "api": f"https://boards-api.greenhouse.io/v1/boards/{t}/jobs/{j.get('id')}"})
        if v["europa"]:
            vagas.append(v)
    return vagas


def lever_buscar(emp, perfil, log, parar):
    c = emp["id"]
    for host in ("api.lever.co", "api.eu.lever.co"):
        r = GET(f"https://{host}/v0/postings/{c}", params={"mode": "json"})
        if r.status_code == 200 and isinstance(r.json(), list):
            break
    else:
        raise ErroFonte(f"Lever respondeu {r.status_code}")
    vagas = []
    for j in r.json():
        if not F.titulo_corresponde(j.get("text", ""), perfil):
            continue
        cat = j.get("categories") or {}
        desc = (j.get("descriptionPlain") or "") + "\n" + "\n".join(
            (l.get("text", "") + "\n" + F.strip_html(l.get("content", ""))) for l in (j.get("lists") or [])) + \
            "\n" + (j.get("additionalPlain") or "")
        local = cat.get("location") or ", ".join(cat.get("allLocations") or [])
        v = nova_vaga("Empresa", emp["nome"], j.get("text"), local, j.get("hostedUrl"), j.get("createdAt"), desc,
                      pais_hint=j.get("country"),
                      extra={"tipo": "lever", "api": f"https://{host}/v0/postings/{c}/{j.get('id')}"})
        if v["europa"]:
            vagas.append(v)
    return vagas


def ashby_buscar(emp, perfil, log, parar):
    n = emp["id"]
    r = GET(f"https://api.ashbyhq.com/posting-api/job-board/{n}")
    if r.status_code != 200:
        raise ErroFonte(f"Ashby respondeu {r.status_code}")
    vagas = []
    for j in (r.json() or {}).get("jobs", []):
        if not F.titulo_corresponde(j.get("title", ""), perfil):
            continue
        v = nova_vaga("Empresa", emp["nome"], j.get("title"), j.get("location", ""), j.get("jobUrl"),
                      j.get("publishedAt"), j.get("descriptionPlain") or F.strip_html(j.get("descriptionHtml", "")),
                      extra={"tipo": "pagina_simples"})
        if v["europa"]:
            vagas.append(v)
    return vagas


def recruitee_buscar(emp, perfil, log, parar):
    c = emp["id"]
    r = GET(f"https://{c}.recruitee.com/api/offers/")
    if r.status_code != 200:
        raise ErroFonte(f"Recruitee respondeu {r.status_code}")
    vagas = []
    for j in (r.json() or {}).get("offers", []):
        if not F.titulo_corresponde(j.get("title", ""), perfil):
            continue
        v = nova_vaga("Empresa", emp["nome"], j.get("title"), j.get("location", ""), j.get("careers_url"),
                      j.get("published_at") or j.get("created_at"),
                      F.strip_html((j.get("description") or "") + "\n" + (j.get("requirements") or "")),
                      pais_hint=j.get("country_code"),
                      extra={"tipo": "api404", "api": f"https://{c}.recruitee.com/api/offers/{j.get('slug')}"})
        if v["europa"]:
            vagas.append(v)
    return vagas


def api404_verificar(v):
    r = GET(v["extra"]["api"], tentativas=2)
    if r.status_code in (404, 410):
        return False, "removida do portal"
    if r.status_code == 200:
        return True, ""
    return None, f"resposta {r.status_code}"


# ======================================================================= iCIMS
def icims_buscar(emp, perfil, log, parar):
    host = emp["host"]
    achados = {}
    for termo in termos(perfil, "termos_pesquisa_empresas"):
        if parar.is_set():
            return []
        r = GET(f"https://{host}/jobs/search", params={"ss": "1", "searchKeyword": termo, "in_iframe": "1"})
        if r.status_code != 200:
            raise ErroFonte(f"iCIMS respondeu {r.status_code}")
        soup = BeautifulSoup(r.text, "html.parser")
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if not re.search(r"/jobs/\d+/[^?#]*job", href):
                continue
            url = urljoin(f"https://{host}/", href.split("?")[0])
            titulo = a.get_text(" ", strip=True)
            titulo = re.sub(r"^(job title|title)\s*", "", titulo, flags=re.I)
            if url in achados or not F.titulo_corresponde(titulo, perfil):
                continue
            achados[url] = titulo
    vagas = []
    for url, titulo in achados.items():
        if parar.is_set():
            break
        v = nova_vaga("Empresa", emp["nome"], titulo, "", url, extra={"tipo": "pagina"})
        if conhecida(v):
            vagas.append(v)
            continue
        try:
            r = GET(url + "?in_iframe=1", tentativas=2)
            txt = BeautifulSoup(r.text, "html.parser").get_text("\n", strip=True)
            m = re.search(r"Job Locations?\s*\n?\s*([^\n]+)", txt)
            if m:
                v["local"] = m.group(1).strip()
            m = re.search(r"Posted Date[^\n(]*\((\d{4}/\d{1,2}/\d{1,2})", txt)
            if m:
                a, me, d = m.group(1).split("/")
                v["publicado"] = f"{a}-{int(me):02d}-{int(d):02d}"
            v["descricao"] = txt[:20000]
            v["pais"], v["europa"] = F.detetar_pais(v["local"])
        except ErroFonte:
            pass
        if v["europa"]:
            vagas.append(v)
    return vagas


# ======================================================================= regras dos sites (robots.txt)
_ROBOTS = {}


def permitido(url):
    """respeita o robots.txt de cada site: se proibir programas nesta página, não se pesquisa"""
    from urllib.robotparser import RobotFileParser
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _ROBOTS:
        rp = RobotFileParser()
        try:
            r = sessao().get(base + "/robots.txt", timeout=15)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except requests.RequestException:
            rp.parse([])
        _ROBOTS[base] = rp
    return _ROBOTS[base].can_fetch("*", url)


# ======================================================================= PÁGINA GENÉRICA
def pagina_buscar(emp, perfil, log, parar):
    """lê uma página de resultados (com {termo} no link) e apanha os links cujo texto parece uma vaga"""
    modelo = emp["url"]
    chave = emp.get("termos", "termos_pesquisa_empresas")
    lista = termos(perfil, chave) if "{termo}" in modelo else [""]
    achados = {}
    ultima_pagina = None
    for termo in lista:
        if parar.is_set():
            return []
        url = modelo.replace("{termo}", quote_plus(termo))
        if emp.get("respeitar_robots", True) and not permitido(url):
            raise ErroFonte("as regras do site (robots.txt) não permitem pesquisa automática")
        r = GET(url)
        ultima_pagina = r
        if r.status_code != 200:
            raise ErroFonte(f"a página respondeu {r.status_code}")
        soup = BeautifulSoup(r.text, "html.parser")
        for a in soup.find_all("a", href=True):
            titulo = a.get_text(" ", strip=True) or a.get("title") or a.get("aria-label") or ""
            if not titulo:  # cartões em que o link não tem texto: usar o título do cartão
                cartao = a.find_parent(["article", "li"]) or a.parent
                cab = cartao.find(["h2", "h3", "h4"]) if cartao else None
                titulo = cab.get_text(" ", strip=True) if cab else ""
            if not (4 <= len(titulo) <= 160):
                continue
            href = urljoin(r.url, a["href"])
            if href in achados or href.rstrip("/") == r.url.rstrip("/"):
                continue
            if emp.get("padrao_link") and not re.search(emp["padrao_link"], href):
                continue
            if not F.titulo_corresponde(titulo, perfil):
                continue
            # contexto à volta do link (empresa / local / data)
            bloco = a.find_parent(["li", "article", "tr"]) or a.find_parent("div")
            contexto = bloco.get_text(" | ", strip=True)[:400] if bloco else ""
            achados[href] = (titulo, contexto)
        # vagas em dados estruturados da página
        for tit, u, loc, empresa_json, data_json in _vagas_em_json(r.text, r.url):
            if u in achados or not F.titulo_corresponde(tit, perfil):
                continue
            if emp.get("padrao_link") and not re.search(emp["padrao_link"], u):
                continue
            achados[u] = (tit, " | ".join(x for x in [empresa_json, loc, str(data_json)[:25]] if x))
    if not achados and ultima_pagina is not None:
        # diagnóstico: o que há na página quando não se encontra nenhuma vaga
        sp = BeautifulSoup(ultima_pagina.text, "html.parser")
        tit = sp.title.get_text(strip=True) if sp.title else ""
        exemplos = [f"{a.get_text(' ', strip=True)[:50]} -> {a['href'][:90]}" for a in sp.find_all("a", href=True)
                    if len(a.get_text(strip=True)) > 12][:25]
        log(f"   {emp['nome']}: 0 vagas; página '{tit[:80]}' ({len(ultima_pagina.text)} bytes, "
            f"estado {ultima_pagina.status_code}). Links: " + " | ".join(exemplos))
        if emp.get("diagnostico"):
            corpo = ultima_pagina.text
            for m in list(re.finditer(emp["diagnostico"], corpo, re.I))[2:6]:
                log(f"   {emp['nome']} excerto: " + re.sub(r"\s+", " ", corpo[max(0, m.start() - 300):m.end() + 300]))
    vagas = []
    for href, (titulo, contexto) in list(achados.items())[:80]:
        if parar.is_set():
            break
        nome_emp = emp["nome"]
        if emp.get("fonte"):  # portal de emprego: tentar tirar a empresa do texto à volta do link
            partes = [x.strip(" |·-") for x in contexto.split(" | ") if x.strip(" |·-") and x.strip(" |·-") != titulo]
            nome_emp = partes[0][:80] if partes and not re.search(r"\d{1,2}[-/.]\d{1,2}", partes[0]) \
                and len(partes[0]) > 3 and not partes[0].isdigit() else ""
        v = nova_vaga(emp.get("fonte", "Empresa"), nome_emp, titulo, emp.get("local_padrao", ""), href,
                      extra={"tipo": "pagina"})
        if conhecida(v):
            vagas.append(v)
            continue
        if emp.get("fonte") and contexto:
            v["local"] = " · ".join(x.strip(" |·-") for x in contexto.split(" | ")[1:4] if x.strip(" |·-") not in ("", nome_emp)) or v["local"]
        try:
            r = GET(href, tentativas=2)
            if r.status_code in (404, 410):
                continue
            soup = BeautifulSoup(r.text, "html.parser")
            for s in soup(["script", "style", "nav", "header", "footer"]):
                s.decompose()
            txt = soup.get_text("\n", strip=True)
            v["descricao"] = txt[:20000]
            _jsonld(r.text, v)
            _microdados(soup, v)
            if not v["publicado"]:
                m = re.search(r"(\d{1,2}[-/.]\d{1,2}[-/.]\d{4}|\d{4}-\d{2}-\d{2})", contexto)
                if m:
                    v["publicado"] = F.parse_data(m.group(1))
        except ErroFonte:
            pass
        if not v["local"]:
            v["local"] = contexto
        v["pais"], v["europa"] = F.detetar_pais(v["local"], emp.get("pais"))
        if v["europa"]:
            vagas.append(v)
    return vagas


def _vagas_em_json(html, base):
    """muitos sites trazem as vagas em dados estruturados (JSON-LD, __NEXT_DATA__, estado da app) e não em links"""
    achados = []
    blocos = re.findall(r'<script[^>]+type="application/(?:ld\+)?json"[^>]*>(.*?)</script>', html, re.S | re.I)
    blocos += re.findall(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S | re.I)
    vistos = set()

    def texto_local(x):
        if isinstance(x, str):
            return x
        if isinstance(x, dict):
            ad = x.get("address") if isinstance(x.get("address"), dict) else x
            return ", ".join(str(ad.get(k)) for k in ("addressLocality", "city", "cityName", "name", "addressRegion",
                                                       "region", "addressCountry", "country") if isinstance(ad.get(k), str))
        if isinstance(x, list) and x:
            return texto_local(x[0])
        return ""

    def andar(o, prof=0):
        if prof > 12 or len(achados) > 400:
            return
        if isinstance(o, dict):
            tit = o.get("title") or o.get("jobTitle") or (o.get("name") if "JobPosting" in str(o.get("@type")) else None)
            url = o.get("url") or o.get("link") or o.get("jobUrl") or o.get("applyUrl") or o.get("href")
            if isinstance(tit, str) and isinstance(url, str) and 4 <= len(tit) <= 160 and not url.startswith("#"):
                u = urljoin(base, url)
                if u not in vistos and u.rstrip("/") != base.rstrip("/"):
                    vistos.add(u)
                    loc = texto_local(o.get("jobLocation") or o.get("location") or o.get("formattedLocation")
                                      or o.get("city") or o.get("locationName") or "")
                    emp = o.get("hiringOrganization") or o.get("company") or o.get("companyName") or ""
                    if isinstance(emp, dict):
                        emp = emp.get("name", "")
                    achados.append((F.strip_html(tit), u, loc if isinstance(loc, str) else "",
                                    emp if isinstance(emp, str) else "",
                                    o.get("datePosted") or o.get("date") or o.get("publishedAt") or ""))
            for v in o.values():
                andar(v, prof + 1)
        elif isinstance(o, list):
            for v in o:
                andar(v, prof + 1)
    for b in blocos:
        try:
            andar(json.loads(b.strip()))
        except Exception:
            continue
    return achados


def _jsonld(html, v):
    """muitas páginas de vagas têm dados estruturados schema.org/JobPosting"""
    for bloco in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            d = json.loads(bloco.strip())
        except Exception:
            continue
        for item in (d if isinstance(d, list) else d.get("@graph", [d]) if isinstance(d, dict) else []):
            if not isinstance(item, dict) or "JobPosting" not in str(item.get("@type")):
                continue
            if item.get("datePosted"):
                v["publicado"] = F.parse_data(item["datePosted"])
            if item.get("validThrough"):
                v.setdefault("flags_extra", {})["prazo"] = F.parse_data(item["validThrough"])
            if item.get("hiringOrganization", {}) and (not v["empresa"] or v.get("fonte") != "Empresa"):
                v["empresa"] = (item.get("hiringOrganization") or {}).get("name", "")
            loc = item.get("jobLocation")
            if loc:
                locs = loc if isinstance(loc, list) else [loc]
                partes = []
                for l in locs:
                    ad = (l or {}).get("address", {}) or {}
                    if isinstance(ad, dict):
                        partes.append(", ".join(str(ad.get(k, "")) for k in
                                                ("addressLocality", "addressRegion", "addressCountry") if ad.get(k)))
                if any(partes):
                    v["local"] = " ; ".join(p for p in partes if p)
            if item.get("description") and len(v.get("descricao", "")) < 300:
                v["descricao"] = F.strip_html(item["description"])
            return


def _microdados(soup, v):
    """portais SAP SuccessFactors e outros usam microdados (itemprop) ou atributos próprios"""
    def val(sel):
        el = soup.select_one(sel)
        if not el:
            return ""
        return (el.get("content") or el.get("datetime") or el.get_text(" ", strip=True) or "").strip()
    if not v["publicado"]:
        d = val("[itemprop=datePosted]") or val("[data-careersite-propertyid=date]")
        if d:
            v["publicado"] = F.parse_data(d)
    if not v["local"]:
        partes = [val(x) for x in ("[itemprop=addressLocality]", "[data-careersite-propertyid=city]",
                                   "[itemprop=addressRegion]", "[itemprop=addressCountry]",
                                   "[data-careersite-propertyid=country]")]
        partes = [x for x in partes if x]
        if partes:
            v["local"] = ", ".join(dict.fromkeys(partes))
        else:
            loc = val("[data-careersite-propertyid=location]") or val(".jobGeoLocation") or val(".job-location")
            if loc:
                v["local"] = loc


def netempregos_buscar(emp, perfil, log, parar):
    """Net-Empregos: visita primeiro a página inicial (cookies) e depois pesquisa; experimenta vários formatos"""
    base = "https://www.net-empregos.com"
    GET(base + "/", tentativas=2)
    modelos = [base + "/pesquisa-empregos.asp?chaves={t}&cidade=&categoria=0&zona=0&tipo=0",
               base + "/pesquisa-empregos.asp?chaves={t}",
               base + "/pesquisa-empregos.asp?page=1&chaves={t}&cidade=&categoria=0&zona=0&tipo=0",
               base + "/emprego-{s}.asp"]
    escolhido = emp.get("modelo_ok")
    if escolhido:
        modelos = [escolhido] + [m for m in modelos if m != escolhido]
    for modelo in modelos:
        achou = 0
        for termo in termos(perfil, "termos_pesquisa_pt")[:1]:
            url = modelo.replace("{t}", quote_plus(termo)).replace("{s}", re.sub(r"\W+", "-", F.norm(termo)))
            r = GET(url, tentativas=2, headers={"Referer": base + "/"})
            achou = len(re.findall(r'href="(?:https?://www\.net-empregos\.com)?/\d{5,}/', r.text))
            tit = re.search(r"<title>(.*?)</title>", r.text, re.S | re.I)
            log(f"   Net-Empregos: {url[len(base):][:70]} -> '{(tit.group(1).strip() if tit else '')[:50]}', {achou} links de ofertas")
        if achou:
            emp2 = dict(emp, url=modelo.replace("{t}", "{termo}").replace("{s}", "{termo}"), padrao_link=r"/\d{5,}/")
            emp2["modelo_ok"] = modelo
            return pagina_buscar(emp2, perfil, log, parar)
    raise ErroFonte("o Net-Empregos mostra a página de login em vez dos resultados")


def pagina_verificar(v):
    r = GET(v["url"], tentativas=2)
    if r.status_code in (404, 410):
        return False, "a página da vaga já não existe"
    if r.status_code != 200:
        return None, f"resposta {r.status_code}"
    if F.texto_indica_fechada(BeautifulSoup(r.text, "html.parser").get_text(" ", strip=True)[:20000]):
        return False, "a página diz que já não aceita candidaturas"
    # redirecionou para a página de pesquisa/início -> vaga removida
    if getattr(r, "history", None) and r.url and \
            urlparse(r.url).path.rstrip("/") in ("", "/jobs", "/careers", "/search") and \
            urlparse(v["url"]).path.rstrip("/") not in ("", "/jobs", "/careers", "/search"):
        return False, "o link agora vai para a página inicial"
    return True, ""


# ======================================================================= LINKEDIN
LI_LISTA = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
LI_DETALHE = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{}"


def _li_id(url):
    m = re.search(r"(\d{8,})", url or "")
    return m.group(1) if m else None


def linkedin_buscar(cfg, perfil, log, parar):
    dias = int(perfil.get("linkedin_dias", 7))  # corre de hora a hora: 7 dias chegam e poupam páginas
    pesquisas = []
    for loc in perfil.get("linkedin_locais", ["European Union", "United Kingdom", "Switzerland", "Norway"]):
        pesquisas += [(t, loc) for t in termos(perfil, "termos_pesquisa_portais")]
    # Portugal e Espanha primeiro; o resto roda de hora a hora. O LinkedIn corta ao fim de poucos
    # pedidos, e antes as mesmas primeiras pesquisas repetiam-se sempre e as últimas nunca corriam.
    ib = [(t, "Portugal") for t in termos(perfil, "termos_pesquisa_pt")] + \
         [(t, "Spain") for t in termos(perfil, "termos_pesquisa_es")]
    mistura = []
    for i in range(max(len(ib), len(pesquisas))):
        if i < len(ib):
            mistura.append(ib[i])
        mistura += pesquisas[i * 4:(i + 1) * 4] if len(ib) else []
    mistura += pesquisas[max(len(ib), 1) * 4:] if len(ib) else pesquisas
    pesquisas = list(dict.fromkeys(mistura))
    if pesquisas:
        k = int(time.time() // 3600) * 5 % len(pesquisas)
        pesquisas = pesquisas[k:] + pesquisas[:k]
    achados = {}
    bloqueios = 0
    for termo, loc in pesquisas:
        for start in range(0, 25 * int(perfil.get("linkedin_paginas", 2)), 25):
            if parar.is_set():
                return []
            extra_p = (perfil.get("linkedin_params_por_local") or {}).get(loc, {})
            r = GET(LI_LISTA, params=dict({"keywords": termo, "location": loc, "f_TPR": f"r{dias * 86400}",
                                           "start": start},
                                          **({"sortBy": "DD"} if perfil.get("linkedin_por_data") else {}),
                                          **extra_p), tentativas=2)
            time.sleep(3)
            if r.status_code == 429:
                bloqueios += 1
                log("   LinkedIn pediu para abrandar; a esperar 30 s…")
                time.sleep(30)
                if bloqueios >= 3:
                    log("   LinkedIn continua a limitar; paro aqui (resultados parciais).")
                    pesquisas = []
                    break
                continue
            if r.status_code != 200 or not r.text.strip():
                break
            soup = BeautifulSoup(r.text, "html.parser")
            cartoes = soup.select("div.base-card, div.job-search-card, li")
            n = 0
            for c in cartoes:
                a = c.select_one("a.base-card__full-link, a[href*='/jobs/view/']")
                tt = c.select_one("h3")
                if not a or not tt:
                    continue
                url = a["href"].split("?")[0]
                jid = _li_id(url) or _li_id(c.get("data-entity-urn", ""))
                if not jid or jid in achados:
                    continue
                n += 1
                titulo = tt.get_text(" ", strip=True)
                if not F.titulo_corresponde(titulo, perfil):
                    continue
                emp = c.select_one("h4")
                lc = c.select_one(".job-search-card__location")
                dt = c.select_one("time")
                achados[jid] = nova_vaga(
                    "LinkedIn", emp.get_text(" ", strip=True) if emp else "", titulo,
                    lc.get_text(" ", strip=True) if lc else "", url,
                    (dt.get("datetime") if dt else "") or (dt.get_text(strip=True) if dt else ""),
                    extra=dict({"tipo": "linkedin", "id": jid},
                               **({"li_loc": loc, "li_wt": extra_p.get("f_WT")} if extra_p else {})))
            if n < 10:
                break
        if not pesquisas:
            break
    vagas = [v for v in achados.values() if v["europa"]]
    # detalhes (descrição) das primeiras N — o LinkedIn limita pedidos
    for v in [x for x in vagas if not conhecida(x)][: int(perfil.get("linkedin_detalhes", 80))]:
        if parar.is_set():
            break
        _li_detalhe(v)
        time.sleep(1.2)
    return vagas


def _li_candidatos(soup):
    """o que o LinkedIn diz sobre o número de candidatos (sem sessão iniciada só dá patamares)"""
    el = soup.select_one(".num-applicants__caption, figcaption.num-applicants__caption, .num-applicants__figure")
    txt = el.get_text(" ", strip=True) if el else ""
    if not txt:
        m = re.search(r"(be among the first \d+ applicants|over \d+ applicants|\d+ applicants?)", soup.get_text(" "), re.I)
        txt = m.group(0) if m else ""
    if not txt:
        return None
    n = F.norm(txt)
    m = re.search(r"first (\d+)", n)
    num = re.search(r"(\d+)\s*(applicant|candidat)", n)
    if m:
        menos, valor = int(m.group(1)) <= 25, None
    elif "over" in n or "mais de" in n:
        menos, valor = False, None
    else:
        valor = int(num.group(1)) if num else None
        menos = valor is not None and valor < 25
    return {"txt": txt[:80], "n": valor, "menos25": menos, "quando": time.strftime("%Y-%m-%d")}


LI_DIAG = {}


def linkedin_candidatos(jid):
    """(aberta, candidatos) de uma vaga do LinkedIn; levanta ErroFonte se o LinkedIn limitar"""
    r = GET(LI_DETALHE.format(jid), tentativas=1)
    if r.status_code == 429:
        raise ErroFonte("LinkedIn a limitar")
    if r.status_code == 404:
        return False, None
    if r.status_code != 200:
        return None, None
    soup = BeautifulSoup(r.text, "html.parser")
    c = _li_candidatos(soup)
    if not c and "amostra" not in LI_DIAG:
        t = r.text
        i = max(t.lower().find("applicant"), t.lower().find("candidat"))
        LI_DIAG["amostra"] = t[max(0, i - 300):i + 200] if i >= 0 else "sem 'applicant' · " + re.sub(r"\s+", " ", soup.get_text(" "))[:300]
    fechada = soup.select_one(".closed-job") or re.search(r"no longer accepting applications", soup.get_text(" "), re.I)
    return (False if fechada else True), c


def _li_detalhe(v):
    try:
        r = GET(LI_DETALHE.format(v["extra"]["id"]), tentativas=2)
    except ErroFonte:
        return
    if r.status_code == 404:
        v["aberta"] = 0
        v["motivo_fechada"] = "removida do LinkedIn"
        return
    if r.status_code != 200:
        return
    soup = BeautifulSoup(r.text, "html.parser")
    d = soup.select_one(".show-more-less-html__markup, .description__text")
    if d:
        v["descricao"] = d.get_text("\n", strip=True)
    c = _li_candidatos(soup)
    if c:
        v.setdefault("extra", {})["li_cand"] = c
    txt = soup.get_text(" ", strip=True)
    if soup.select_one(".closed-job") or re.search(r"no longer accepting applications", txt, re.I):
        v["aberta"] = 0
        v["motivo_fechada"] = "o LinkedIn diz que já não aceita candidaturas"


def linkedin_verificar(v):
    r = GET(LI_DETALHE.format(v["extra"]["id"]), tentativas=2)
    time.sleep(1.0)
    if r.status_code == 404:
        return False, "removida do LinkedIn"
    if r.status_code != 200:
        return None, f"resposta {r.status_code}"
    soup = BeautifulSoup(r.text, "html.parser")
    if soup.select_one(".closed-job") or re.search(r"no longer accepting applications", soup.get_text(" "), re.I):
        return False, "o LinkedIn diz que já não aceita candidaturas"
    return True, ""


# ======================================================================= JOOBLE (agregador, precisa de chave grátis)
JOOBLE_DOM = {"GB": "uk", "GR": "gr", "CZ": "cz"}


def jooble_buscar(cfg, perfil, log, parar):
    chave = (perfil.get("jooble_chave") or "").strip()
    if not chave:
        raise ErroFonte("falta a chave Jooble (grátis) — vê Definições")
    vagas = {}
    for cc in perfil.get("paises", []):
        if parar.is_set():
            break
        lista = termos(perfil, "termos_pesquisa_portais")
        if cc == "PT":
            lista = lista + termos(perfil, "termos_pesquisa_pt")
        if cc == "ES":
            lista = lista + termos(perfil, "termos_pesquisa_es")
        dom = JOOBLE_DOM.get(cc, cc.lower())
        for termo in lista:
            try:
                r = POST(f"https://{dom}.jooble.org/api/{chave}",
                         json={"keywords": termo, "location": "", "page": "1"}, tentativas=2)
            except ErroFonte:
                break
            if r.status_code == 403 or r.status_code == 401:
                raise ErroFonte("a chave Jooble não foi aceite")
            if r.status_code != 200:
                break
            for j in (r.json() or {}).get("jobs", []):
                link = j.get("link")
                if not link or link in vagas or not F.titulo_corresponde(j.get("title", ""), perfil):
                    continue
                v = nova_vaga("Jooble", j.get("company", ""), j.get("title", ""), j.get("location", ""), link,
                              j.get("updated", ""), F.strip_html(j.get("snippet", "")), pais_hint=cc,
                              extra={"tipo": "visto", "origem": j.get("source", "")})
                vagas[link] = v
            time.sleep(0.3)
    return list(vagas.values())


# ======================================================================= jobRxiv (RSS)
def jobrxiv_buscar(cfg, perfil, log, parar):
    import xml.etree.ElementTree as ET
    vagas = {}
    for termo in termos(perfil, "termos_pesquisa_portais"):
        if parar.is_set():
            break
        r = GET("https://jobrxiv.org/", params={"feed": "job_feed", "search_keywords": termo})
        if r.status_code != 200:
            raise ErroFonte(f"jobRxiv respondeu {r.status_code}")
        try:
            raiz = ET.fromstring(r.content)
        except ET.ParseError:
            raise ErroFonte("jobRxiv: feed inválido")
        for it in raiz.iter("item"):
            campos = {}
            for c in it:
                campos[c.tag.split("}")[-1].lower()] = (c.text or "")
            link = campos.get("link")
            if not link or link in vagas or not F.titulo_corresponde(campos.get("title", ""), perfil):
                continue
            v = nova_vaga("jobRxiv", campos.get("company", ""), campos.get("title", ""), campos.get("location", ""),
                          link, campos.get("pubdate", ""),
                          F.strip_html(campos.get("encoded") or campos.get("description", "")),
                          extra={"tipo": "pagina"})
            if v["europa"]:
                vagas[link] = v
    return list(vagas.values())


# ======================================================================= EURES (portal europeu de emprego)
# Pesquisa pública usada pelo próprio site (sem conta nem chave). O robots.txt de europa.eu não bloqueia
# /eures e pede 10 s entre pedidos, por isso há uma pausa de 11 s entre pesquisas.
EURES_BASE = "https://europa.eu/eures"
EURES_API = EURES_BASE + "/api/jv-searchengine/public/jv-search/search"
EURES_DIAG = {}
NUTS_NOMES = {
    "PT11A": "Área Metropolitana do Porto", "PT11": "Norte", "PT19": "Centro", "PT16": "Centro",
    "PT1A": "Grande Lisboa", "PT17": "Lisboa", "PT1B": "Península de Setúbal", "PT1C": "Alentejo",
    "PT1D": "Oeste e Vale do Tejo", "PT18": "Alentejo", "PT15": "Algarve", "PT20": "Açores", "PT30": "Madeira",
    "ES11": "Galicia", "ES12": "Asturias", "ES13": "Cantabria", "ES21": "País Vasco", "ES22": "Navarra",
    "ES23": "La Rioja", "ES24": "Aragón", "ES30": "Madrid", "ES41": "Castilla y León",
    "ES42": "Castilla-La Mancha", "ES43": "Extremadura", "ES51": "Cataluña", "ES52": "Comunidad Valenciana",
    "ES53": "Illes Balears", "ES61": "Andalucía", "ES62": "Murcia", "ES70": "Canarias"}


def _nuts_nome(codigo):
    c = str(codigo or "").upper()
    for n in range(len(c), 2, -1):
        if c[:n] in NUTS_NOMES:
            return NUTS_NOMES[c[:n]]
    return None


_EURES_T = {"t": 0.0}


def _eures_pausa():
    espera = _EURES_T["t"] + 11 - time.time()
    if espera > 0:
        time.sleep(espera)
    _EURES_T["t"] = time.time()


def _eures_cabecalhos():
    return {"Content-Type": "application/json", "Accept": "application/json, text/plain, */*",
            "Origin": "https://europa.eu", "Referer": EURES_BASE + "/portal/jv-se/search?lang=pt"}


def _eures_texto(x):
    if isinstance(x, dict):
        return x.get("name") or x.get("value") or x.get("label") or ""
    return x or ""


def _eures_local(jv):
    partes, pais = [], None
    for k in ("locations", "location", "workLocations"):
        for l in (jv.get(k) or []) if isinstance(jv.get(k), list) else ([jv.get(k)] if jv.get(k) else []):
            if isinstance(l, dict):
                partes += [l.get(c) for c in ("cityName", "city", "municipality", "regionName", "region") if l.get(c)]
                pais = pais or l.get("countryCode") or l.get("country")
            elif isinstance(l, str):
                partes.append(l)
    mapa = jv.get("locationMap") or {}
    if isinstance(mapa, dict):
        for p, regioes in mapa.items():
            pais = pais or p
            for r in regioes or []:
                if not partes and _nuts_nome(r):
                    partes.append(_nuts_nome(r))
    pais = (pais or "").upper()[:2] or None
    if pais and partes:
        nome = F.PAISES.get(pais) if hasattr(F, "PAISES") else None
        partes.append(nome[0] if isinstance(nome, (tuple, list)) else (nome or pais))
    return ", ".join(dict.fromkeys(str(p) for p in partes if p)), pais


def _eures_data(x):
    if isinstance(x, (int, float)) and x > 10 ** 11:
        return time.strftime("%Y-%m-%d", time.gmtime(x / 1000))
    return str(x or "")[:10]


def eures_buscar(cfg, perfil, log, parar, pesquisas=None, titulo_ok=None, fonte="EURES"):
    """pesquisas: lista de (termo, [códigos de país em minúsculas] ou [])"""
    if pesquisas is None:
        pesquisas = [(t, ["pt"]) for t in termos(perfil, "termos_pesquisa_pt")] + \
                    [(t, ["es"]) for t in termos(perfil, "termos_pesquisa_es")] + \
                    [(t, []) for t in termos(perfil, "termos_pesquisa_portais")]
    titulo_ok = titulo_ok or (lambda t: F.titulo_corresponde(t, perfil))
    vagas, falhas = {}, 0
    for termo, paises in pesquisas:
        if parar.is_set():
            break
        corpo = {"resultsPerPage": 50, "page": 1, "sortSearch": "MOST_RECENT",
                 "keywords": [{"keyword": termo, "specificSearchCode": "EVERYWHERE"}],
                 "publicationPeriod": "LAST_MONTH", "occupationUris": [], "skillUris": [],
                 "requiredExperienceCodes": [], "positionScheduleCodes": [], "sectorCodes": [],
                 "educationAndQualificationLevelCodes": [], "positionOfferingCodes": [], "locationCodes": paises,
                 "euresFlagCodes": [], "otherBenefitsCodes": [], "requiredLanguages": [], "minNumberPost": None,
                 "sessionId": "cacavagas", "requestLanguage": "pt"}
        _eures_pausa()
        r = POST(EURES_API, json=corpo, headers=_eures_cabecalhos(), tentativas=2)
        EURES_DIAG.update({"estado": r.status_code, "termo": termo})
        try:
            dados = r.json()
        except ValueError:
            dados = None
        if r.status_code != 200 or not isinstance(dados, dict):
            falhas += 1
            EURES_DIAG["resposta"] = r.text[:400]
            if falhas >= 2:
                raise ErroFonte(f"EURES respondeu {r.status_code}: {r.text[:120]}")
            continue
        lista = dados.get("jvs") or dados.get("data") or dados.get("results") or []
        EURES_DIAG["total"] = dados.get("numberRecords")
        if lista and "chaves" not in EURES_DIAG:
            EURES_DIAG["chaves"] = sorted(lista[0].keys())
            EURES_DIAG["exemplo"] = {k: (str(v)[:150]) for k, v in lista[0].items() if k != "description"}
        for jv in lista:
            jid = str(jv.get("id") or jv.get("jvId") or "")
            titulo = F.strip_html(jv.get("title") or "")
            if not jid or jid in vagas or not titulo_ok(titulo):
                continue
            local, pais = _eures_local(jv)
            emp = _eures_texto(jv.get("employer")) or _eures_texto(jv.get("employerName"))
            desc = F.strip_html(jv.get("description") or "")
            v = nova_vaga(fonte, emp, titulo, local, f"{EURES_BASE}/portal/jv-se/jv-details/{quote(jid, safe='')}?lang=pt",
                          _eures_data(jv.get("creationDate") or jv.get("publicationDate") or
                                      jv.get("lastModificationDate")),
                          desc, pais_hint=pais, extra={"tipo": "eures", "id": jid})
            if v["europa"]:
                vagas[jid] = v
    return list(vagas.values())


# ======================================================================= despacho
BUSCAR_EMPRESA = {
    "workday": workday_buscar, "smartrecruiters": smartrecruiters_buscar, "greenhouse": greenhouse_buscar,
    "lever": lever_buscar, "ashby": ashby_buscar, "recruitee": recruitee_buscar, "icims": icims_buscar,
    "pagina": pagina_buscar, "netempregos": netempregos_buscar,
}
BUSCAR_PORTAL = {"linkedin": linkedin_buscar, "jooble": jooble_buscar, "jobrxiv": jobrxiv_buscar,
                 "eures": eures_buscar}

VERIFICAR = {
    "workday": workday_verificar, "smartrecruiters": smartrecruiters_verificar, "greenhouse": api404_verificar,
    "lever": api404_verificar, "api404": api404_verificar, "linkedin": linkedin_verificar,
    "pagina": pagina_verificar, "pagina_simples": pagina_verificar,
}


def verificar(v):
    """(True|False|None, motivo). None = não deu para confirmar."""
    tipo = (v.get("extra") or {}).get("tipo")
    fn = VERIFICAR.get(tipo)
    if not fn:
        return None, "sem verificação direta"
    try:
        return fn(v)
    except Exception as e:  # noqa
        return None, str(e)[:120]


def testar_empresa(emp, perfil, log=print):
    """teste rápido + auto-correção. devolve (ok, mensagem, emp_corrigida)"""
    tipo = emp.get("tipo")
    try:
        if tipo == "workday":
            c = workday_descobrir(emp, log)
            if c:
                return True, "OK", c
            return False, "não encontrei o portal Workday (cola o link de uma vaga desta empresa para corrigir)", emp
        if tipo == "link":
            return True, "atalho (abre no browser)", emp
        perfil_teste = dict(perfil, termos_pesquisa_empresas=termos(perfil, "termos_pesquisa_empresas")[:1])
        BUSCAR_EMPRESA[tipo](emp, perfil_teste, log, threading.Event())
        return True, "OK", emp
    except Exception as e:  # noqa
        return False, str(e)[:200], emp


def detetar_portal(url, nome=""):
    """a partir de um link (página de carreiras ou de uma vaga) cria a entrada da empresa"""
    url = url.strip()
    nome = nome.strip()
    m = re.search(r"https?://([\w-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([^/?#]+)", url)
    if m and m.group(3) != "wday":
        return {"nome": nome or m.group(1).capitalize(), "tipo": "workday", "tenant": m.group(1),
                "wd": m.group(2), "site": m.group(3)}
    m = re.search(r"https?://([\w-]+)\.(wd\d+)\.myworkdayjobs\.com", url)
    if m:
        return {"nome": nome or m.group(1).capitalize(), "tipo": "workday", "tenant": m.group(1),
                "wd": m.group(2), "site": "External"}
    m = re.search(r"(?:jobs|careers)\.smartrecruiters\.com/([^/?#]+)|smartrecruiters\.com/([A-Za-z0-9]+)", url)
    if m:
        cid = m.group(1) or m.group(2)
        return {"nome": nome or cid, "tipo": "smartrecruiters", "id": cid}
    m = re.search(r"greenhouse\.io/(?:embed/job_board\?for=)?([^/?#&]+)", url)
    if m and m.group(1) not in ("v1",):
        return {"nome": nome or m.group(1), "tipo": "greenhouse", "id": m.group(1)}
    m = re.search(r"jobs\.(?:eu\.)?lever\.co/([^/?#]+)", url)
    if m:
        return {"nome": nome or m.group(1), "tipo": "lever", "id": m.group(1)}
    m = re.search(r"jobs\.ashbyhq\.com/([^/?#]+)", url)
    if m:
        return {"nome": nome or m.group(1), "tipo": "ashby", "id": m.group(1)}
    m = re.search(r"https?://([\w-]+)\.recruitee\.com", url)
    if m:
        return {"nome": nome or m.group(1), "tipo": "recruitee", "id": m.group(1)}
    m = re.search(r"https?://([\w.-]+\.icims\.com)", url)
    if m:
        return {"nome": nome or m.group(1).split(".")[0], "tipo": "icims", "host": m.group(1)}
    return {"nome": nome or urlparse(url).netloc, "tipo": "pagina", "url": url}
