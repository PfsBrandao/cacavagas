# -*- coding: utf-8 -*-
"""
CaçaVagas Dev — robô na nuvem (GitHub Actions, de hora a hora). Independente do CaçaVagas de química:
tabelas próprias (dev_vagas / dev_config), página própria (docs/dev/), chave da página própria e tópico ntfy próprio.
"""
import hashlib
import json
import os
import sys
import threading
import time
import traceback
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)
import filtros as F  # noqa: E402
import fontes as S  # noqa: E402
import filtros_dev as D  # noqa: E402
import fontes_dev as FD  # noqa: E402

SUPABASE_URL = "https://bqzinbtdophiyveftctd.supabase.co"
SUPABASE_KEY = "sb_publishable_U1h4r5oKYummaZyHI29Jkw_nxH4ETK9"
CHAVE = "".join(os.environ.get("CHAVE", "").split())  # chave do robô (a mesma do CaçaVagas; a página dela tem outra)
PAGINA = os.environ.get("PAGINA_URL", "")
LISBOA = ZoneInfo("Europe/Lisbon")
PARAR = threading.Event()
ERROS = []


def log(msg):
    print(datetime.now(LISBOA).strftime("%H:%M:%S ") + str(msg), flush=True)


def rpc(nome, **args):
    args = {"p_" + k: v for k, v in args.items()}
    args["p_chave"] = CHAVE
    for tentativa in range(4):
        try:
            r = requests.post(f"{SUPABASE_URL}/rest/v1/rpc/dev_{nome}", json=args, timeout=60,
                              headers={"apikey": SUPABASE_KEY, "Authorization": f"Bearer {SUPABASE_KEY}",
                                       "Content-Type": "application/json"})
            if r.status_code < 300:
                return r.json() if r.text else None
            if r.status_code < 500:
                raise RuntimeError(f"Supabase dev_{nome}: {r.status_code} {r.text[:300]}")
        except requests.RequestException as e:
            log(f"Supabase indisponível ({e}); nova tentativa…")
        time.sleep(5 * (tentativa + 1))
    raise RuntimeError(f"Supabase dev_{nome} falhou repetidamente")


def config(k, v=None):
    return rpc("robo_config", k=k, v=v)


# ------------------------------------------------------------------ notificações
def ntfy(topico, titulo, mensagem, link=None, prioridade=3, etiquetas=None):
    if not topico:
        return False
    dados = {"topic": topico, "title": titulo[:200], "message": mensagem[:3500], "priority": prioridade,
             "tags": etiquetas or []}
    if link:
        dados["click"] = link
    if PAGINA:
        dados["actions"] = [{"action": "view", "label": "Abrir CaçaVagas Dev", "url": PAGINA, "clear": False}]
    for _ in range(3):
        try:
            r = requests.post("https://ntfy.sh/", json=dados, timeout=30)
            if r.status_code < 300:
                return True
            log(f"ntfy respondeu {r.status_code}")
        except requests.RequestException as e:
            log(f"ntfy indisponível ({e})")
        time.sleep(5)
    return False


def linha(v):
    f = v.get("flags") or {}
    partes = [v.get("local") or "", ", ".join(f.get("stack") or [])]
    if f.get("salario"):
        s = f["salario"]
        partes.append(f"{round(s['min'] / 1000)}–{round(s['max'] / 1000)} mil €/ano")
    return " · ".join(p for p in partes if p)


def avisar(topico):
    por = rpc("robo_por_avisar", tipo="imediato") or []
    if por:
        ok = True
        for v in por[:8]:
            ok &= ntfy(topico, f"⭐ {v['titulo']} — {v.get('empresa') or ''}", linha(v), v.get("url"), 4, ["star"])
        if len(por) > 8:
            ok &= ntfy(topico, f"⭐ E mais {len(por) - 8} vagas perfeitas", "Abre o CaçaVagas Dev.",
                       (PAGINA + "#novas") if PAGINA else None, 4)
        if ok:
            rpc("robo_marcar_avisadas", ids=[v["id"] for v in por], tipo="imediato")
            log(f"{len(por)} vagas perfeitas enviadas")
    agora = datetime.now(LISBOA)
    hoje = agora.date().isoformat()
    if agora.hour >= 8 and config("ultimo_resumo") != hoje:
        boas = rpc("robo_por_avisar", tipo="resumo") or []
        if boas:
            top = sorted(boas, key=lambda v: -v.get("pontuacao", 0))[:6]
            msg = "\n".join(f"• {v['titulo']} — {v.get('empresa') or ''}" for v in top)
            if len(boas) > 6:
                msg += f"\n… e mais {len(boas) - 6}"
            if ntfy(topico, f"Resumo diário: {len(boas)} vagas boas novas", msg,
                    (PAGINA + "#novas") if PAGINA else None, 3, ["newspaper"]):
                rpc("robo_marcar_avisadas", ids=[v["id"] for v in boas], tipo="resumo")
        config("ultimo_resumo", hoje)


# ------------------------------------------------------------------ pesquisa
def pesquisar(perfil):
    tok = lambda t: D.titulo_ok(t, perfil)  # noqa: E731
    perfil_li = dict(perfil, excluir_titulo=perfil["excluir_titulo"])
    perfil_pag = dict(perfil, termos_paginas=["react", "node", "nestjs"])
    tarefas = [
        ("LinkedIn", lambda: S.linkedin_buscar({}, perfil_li, log, PARAR)),
        ("Remote OK", lambda: FD.remoteok_buscar(perfil, log, PARAR, tok)),
        ("Remotive", lambda: FD.remotive_buscar(perfil, log, PARAR, tok)),
    ] + [(p["nome"], (lambda p=p: S.pagina_buscar(p, perfil_pag, log, PARAR))) for p in FD.PAGINAS]
    vagas = []
    for nome, fn in tarefas:
        if PARAR.is_set():
            break
        try:
            v = fn()
            if v is None:
                log(f"   {nome}: não é a vez desta hora")
                continue
            v = [x for x in v if tok(x["titulo"])]
            log(f"✓ {nome}: {len(v)}")
            vagas += v
        except Exception as e:  # noqa
            log(f"✗ {nome}: {e}")
            ERROS.append((nome, str(e)[:150]))
    return vagas


def processar(vagas, conhecidas, perfil, primeira_vez):
    tocar, novas = set(), {}
    for v in vagas:
        vid = S.id_vaga(v)
        if vid in conhecidas:
            tocar.add(vid)
            continue
        if vid in novas:
            continue
        D.classificar(v, perfil)
        novas[vid] = {
            "id": vid, "fonte": v["fonte"], "empresa": v.get("empresa") or "", "titulo": v["titulo"],
            "local": (v.get("local") or "")[:300], "pais": v.get("pais") or "?", "url": v["url"],
            "publicado": v.get("publicado") or "", "descricao": (v.get("descricao") or "")[:20000],
            "extra": v.get("extra", {}), "flags": v["flags"], "pontuacao": v.get("pontuacao", 0),
            "nivel": v["nivel"], "aberta": bool(v.get("aberta", 1)), "motivo_fechada": v.get("motivo_fechada", ""),
            "avisada": primeira_vez or v["nivel"] == "descartada", "categoria": "dev",
        }
    return tocar, list(novas.values())


def reclassificar(perfil, conhecidas):
    """quando as regras mudam, volta a classificar as vagas guardadas"""
    h = hashlib.sha1((open(os.path.join(AQUI, "filtros_dev.py"), "rb").read() +
                      open(os.path.join(AQUI, "perfil.json"), "rb").read())).hexdigest()[:12]
    if config("versao_regras") == h:
        return
    depois, itens = "", []
    while True:
        lote = rpc("robo_para_reclassificar", depois=depois, limite=200) or []
        if not lote:
            break
        for r in lote:
            c = conhecidas.get(r["id"]) or {}
            v = {"titulo": r["titulo"], "descricao": r.get("descricao") or "", "pais": r.get("pais"),
                 "empresa": c.get("empresa") or "", "local": c.get("local") or "", "extra": c.get("extra") or {},
                 "flags": {}}
            D.classificar(v, perfil)
            itens.append({"id": r["id"], "flags": v["flags"], "pontuacao": v["pontuacao"], "nivel": v["nivel"]})
        depois = lote[-1]["id"]
    for i in range(0, len(itens), 200):
        rpc("robo_atualizar_class", itens=itens[i:i + 200])
    config("versao_regras", h)
    log(f"Regras mudaram: {len(itens)} vagas reclassificadas")


def main():
    if not CHAVE:
        sys.exit("Falta o segredo CHAVE")
    t0 = time.time()
    threading.Timer(30 * 60, PARAR.set).start()
    perfil = json.load(open(os.path.join(AQUI, "perfil.json"), encoding="utf-8"))
    conhecidas = {r["id"]: r for r in (rpc("robo_conhecidas") or [])}
    S.CONHECIDOS.update(conhecidas.keys()) if hasattr(S, "CONHECIDOS") else None
    primeira_vez = not config("inicializado")
    reclassificar(perfil, conhecidas)

    vagas = pesquisar(perfil)
    tocar, novas = processar(vagas, conhecidas, perfil, primeira_vez)
    if tocar:
        rpc("robo_tocar", ids=list(tocar))
    for i in range(0, len(novas), 100):
        rpc("robo_inserir", vagas=novas[i:i + 100])
    niveis = {n: sum(1 for v in novas if v["nivel"] == n) for n in ("perfeita", "boa", "descartada")}
    log(f"Novas: {len(novas)} {niveis} · vistas de novo: {len(tocar)}")

    # vagas que deixaram de aparecer há mais de 14 dias saem da lista
    limite = datetime.now(timezone.utc) - timedelta(days=14)
    velhas = [{"id": k, "motivo": "deixou de aparecer nas pesquisas"} for k, r in conhecidas.items()
              if r.get("aberta") and k not in tocar and r.get("ultimo_visto")
              and (r.get("extra") or {}).get("tipo") != "manual"
              and datetime.fromisoformat(r["ultimo_visto"].replace("Z", "+00:00")) < limite]
    if velhas:
        rpc("robo_fechar", itens=velhas)

    topico = config("ntfy_topico")
    if primeira_vez:
        total = len([v for v in novas if v["nivel"] != "descartada"])
        if ntfy(topico, "✅ CaçaVagas Dev ligado",
                f"Já encontrei {total} vagas de React/Node/NestJS. A partir de agora recebes aqui as vagas perfeitas "
                f"logo que saem e um resumo diário das boas.", PAGINA, 4, ["white_check_mark"]):
            config("inicializado", date.today().isoformat())
    else:
        avisar(topico)

    config("ultima_pesquisa", json.dumps({
        "quando": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M+00:00"), "novas": len(novas),
        "perfeitas": niveis["perfeita"], "erros": [n for n, _ in ERROS], "segundos": round(time.time() - t0)}))
    log(f"Terminado em {round(time.time() - t0)} s.")
    PARAR.set()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        PARAR.set()
        sys.exit(1)
    os._exit(0)
