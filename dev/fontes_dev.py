# -*- coding: utf-8 -*-
"""Fontes próprias do CaçaVagas Dev (o LinkedIn e o leitor de páginas vêm de ../fontes.py)."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import filtros as F  # noqa: E402
import fontes as S  # noqa: E402

HORA = int(time.time() // 3600)
ABERTOS = ("worldwide", "anywhere", "europe", "emea", "portugal", "remote", "global", "eu ", "cet", "gmt", "wet")


def _restricao(v, loc):
    """quando o anúncio remoto só aceita certos países, deixa isso escrito para o filtro o apanhar"""
    n = F.norm(loc or "")
    if n and not any(x in n + " " for x in ABERTOS):
        v["descricao"] = (v.get("descricao") or "") + f"\nCandidates must be located in: {loc}. {loc} only."


def remoteok_buscar(perfil, log, parar, titulo_ok):
    """API pública do Remote OK. Condição de uso: ligar para o anúncio no Remote OK e nomear a fonte
    (a página mostra 'Remote OK' e o link vai para o anúncio deles). Corre de 3 em 3 horas."""
    if HORA % 3:
        return None
    vagas = {}
    for tag in ("react", "node", "nestjs", "typescript"):
        if parar.is_set():
            break
        r = S.GET("https://remoteok.com/api", params={"tags": tag}, tentativas=2)
        time.sleep(4)
        if r.status_code != 200:
            raise S.ErroFonte(f"Remote OK respondeu {r.status_code}")
        try:
            dados = r.json()
        except ValueError:
            raise S.ErroFonte("Remote OK: resposta inválida")
        for j in dados[1:] if isinstance(dados, list) else []:
            if not isinstance(j, dict) or not j.get("url"):
                continue
            titulo = F.strip_html(j.get("position") or "")
            if j["url"] in vagas or not titulo_ok(titulo):
                continue
            desc = F.strip_html(j.get("description") or "") + "\nTags: " + ", ".join(j.get("tags") or [])
            loc = j.get("location") or "Remote"
            v = S.nova_vaga("Remote OK", j.get("company") or "", titulo, loc, j["url"], (j.get("date") or "")[:10],
                            desc, pais_hint="?", extra={"tipo": "api", "remoto": True})
            if j.get("salary_min") or j.get("salary_max"):
                v["extra"]["salario"] = {"min": j.get("salary_min"), "max": j.get("salary_max"), "moeda": "USD"}
            v["europa"] = True
            if v["pais"] != "PT":
                v["pais"] = "REMOTO"
            _restricao(v, loc)
            vagas[j["url"]] = v
    return list(vagas.values())


def remotive_buscar(perfil, log, parar, titulo_ok):
    """API pública do Remotive: pedem no máximo 4 pedidos por dia e link + nome da fonte. Corre de 6 em 6 horas."""
    if HORA % 6:
        return None
    r = S.GET("https://remotive.com/api/remote-jobs", params={"category": "software-dev"}, tentativas=1)
    if r.status_code != 200:
        raise S.ErroFonte(f"Remotive respondeu {r.status_code}")
    try:
        lista = r.json().get("jobs") or []
    except ValueError:
        raise S.ErroFonte("Remotive: resposta inválida")
    vagas = []
    for j in lista:
        titulo = F.strip_html(j.get("title") or "")
        if not j.get("url") or not titulo_ok(titulo):
            continue
        loc = j.get("candidate_required_location") or "Remote"
        desc = F.strip_html(j.get("description") or "")
        v = S.nova_vaga("Remotive", j.get("company_name") or "", titulo, loc, j["url"],
                        (j.get("publication_date") or "")[:10], desc, pais_hint="?",
                        extra={"tipo": "api", "remoto": True, "salario_txt": j.get("salary") or ""})
        v["europa"] = True
        if v["pais"] != "PT":
            v["pais"] = "REMOTO"
        _restricao(v, loc)
        vagas.append(v)
    return vagas


# páginas de portais portugueses lidas pelo leitor genérico (respeita o robots.txt de cada site)
PAGINAS = [
    {"nome": "ITJobs", "fonte": "ITJobs", "tipo": "pagina", "url": "https://www.itjobs.pt/emprego?q={termo}",
     "termos": "termos_paginas", "padrao_link": r"/oferta/\d+", "pais": "PT"},
    {"nome": "Landing.jobs", "fonte": "Landing.jobs", "tipo": "pagina", "url": "https://landing.jobs/jobs?q={termo}",
     "termos": "termos_paginas", "padrao_link": r"/at/[^/]+/[^/?#]+", "pais": "PT"},
]
