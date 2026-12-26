# -*- coding: utf-8 -*-
"""
CaçaVagas — robô na nuvem (corre no GitHub Actions de hora a hora).

  1. pesquisa portais das empresas + LinkedIn + jobRxiv (+ Jooble se houver chave)
  2. lê e classifica as vagas novas (perfeita / boa / descartada)
  3. guarda tudo no Supabase
  4. email imediato com as vagas PERFEITAS novas
  5. uma vez por dia (a partir das 8h de Lisboa): confirma se as vagas continuam abertas
     e envia o resumo diário com as vagas BOAS

Variáveis de ambiente (segredos do GitHub):
  CHAVE, GMAIL_APP_PASSWORD, EMAIL   (obrigatórias)
  JOOBLE_CHAVE                        (opcional)
"""
import json
import os
import re
import smtplib
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html import escape
from zoneinfo import ZoneInfo

import requests

import bar as B
import filtros as F
import fontes as S

PASTA = os.path.dirname(os.path.abspath(__file__))
SUPABASE_URL = os.environ.get("SUPABASE_URL", "https://bqzinbtdophiyveftctd.supabase.co")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "sb_publishable_U1h4r5oKYummaZyHI29Jkw_nxH4ETK9")
CHAVE = os.environ.get("CHAVE", "")
EMAIL = "".join((os.environ.get("EMAIL") or "pedrofsbrandao@gmail.com").split())
GMAIL_PASS = "".join(os.environ.get("GMAIL_APP_PASSWORD", "").split())
CHAVE = "".join(os.environ.get("CHAVE", "").split())
PAGINA = os.environ.get("PAGINA_URL", "")
LISBOA = ZoneInfo("Europe/Lisbon")
HORA_RESUMO = int(os.environ.get("HORA_RESUMO", "8"))
PARAR = threading.Event()
RELER = set()
ERROS = []


def log(msg):
    print(datetime.now(LISBOA).strftime("%H:%M:%S ") + str(msg), flush=True)


# ===================================================================== Supabase
def rpc(nome, **args):
    args = {"p_" + k: v for k, v in args.items()}
    args["p_chave"] = CHAVE
    for tentativa in range(4):
        try:
            r = requests.post(f"{SUPABASE_URL}/rest/v1/rpc/{nome}", json=args, timeout=60,
                              headers={"apikey": SUPABASE_KEY, "Authorization": f"Bearer {SUPABASE_KEY}",
                                       "Content-Type": "application/json"})
            if r.status_code < 300:
                return r.json() if r.text else None
            if r.status_code < 500:
                raise RuntimeError(f"Supabase {nome}: {r.status_code} {r.text[:300]}")
        except requests.RequestException as e:
            log(f"Supabase indisponível ({e}); nova tentativa…")
        time.sleep(5 * (tentativa + 1))
    raise RuntimeError(f"Supabase {nome} falhou repetidamente")


def config(k, v=None):
    return rpc("robo_config", k=k, v=v)


# ===================================================================== pesquisa
def carregar():
    perfil = json.load(open(os.path.join(PASTA, "perfil.json"), encoding="utf-8"))
    empresas = json.load(open(os.path.join(PASTA, "empresas.json"), encoding="utf-8"))
    try:
        corr = json.loads(config("empresas_corrigidas") or "{}")
    except Exception:
        corr = {}
    empresas = [dict(corr[e["nome"]], ativo=e.get("ativo", True)) if e["nome"] in corr else e for e in empresas]
    if os.environ.get("JOOBLE_CHAVE"):
        perfil["jooble_chave"] = os.environ["JOOBLE_CHAVE"]
    return perfil, empresas


def pesquisar(perfil, empresas):
    """devolve (lista de vagas, correções workday)"""
    todas, corrigidas = [], {}
    try:
        falhas = json.loads(config("falhas") or "{}")
    except Exception:
        falhas = {}
    hoje = date.today()

    def em_pausa(nome):
        f = falhas.get(nome)
        return bool(f and f["n"] >= 3 and (hoje - date.fromisoformat(f["ultima"])).days < 7)

    pausadas = [e["nome"] for e in empresas if em_pausa(e["nome"])]
    if pausadas:
        log(f"Em pausa (falharam 3 vezes seguidas): {', '.join(pausadas)}")
    emps = [e for e in empresas if e.get("ativo", True) and e["tipo"] in S.BUSCAR_EMPRESA and not em_pausa(e["nome"])]
    portais = ["linkedin", "jobrxiv", "eures"] + (["jooble"] if perfil.get("jooble_chave") else [])
    if DIA_DE_CONTAGEM["sim"]:
        portais.remove("linkedin")  # nesta ronda o LinkedIn fica para a contagem de candidatos (o limite de pedidos é curto)
        log("LinkedIn: esta ronda é para contar candidatos")

    def emp_tarefa(emp):
        fn = S.BUSCAR_EMPRESA[emp["tipo"]]
        try:
            return emp, emp, fn(emp, perfil, log, PARAR), None
        except Exception as e:  # noqa
            if emp["tipo"] == "workday" and "429" not in str(e) and not isinstance(e, S.WorkdayBloqueado) \
                    and not PARAR.is_set():
                c = S.workday_descobrir(emp, log)
                if c and (c["site"] != emp["site"] or c["wd"] != emp["wd"]):
                    try:
                        return emp, c, fn(c, perfil, log, PARAR), None
                    except Exception as e2:  # noqa
                        return emp, emp, [], str(e2)
            return emp, emp, [], str(e)

    def portais_tarefa():
        res = []
        for k in portais:
            try:
                v = S.BUSCAR_PORTAL[k]({}, perfil, log, PARAR)
                log(f"✓ {k}: {len(v)}")
                res += v
            except Exception as e:  # noqa
                log(f"✗ {k}: {e}")
                ERROS.append((k, str(e)[:200]))
        return res

    with ThreadPoolExecutor(max_workers=6) as pool:
        fp = pool.submit(portais_tarefa)
        for fut in as_completed([pool.submit(emp_tarefa, e) for e in emps]):
            orig, usada, vagas, erro = fut.result()
            if usada is not orig:
                corrigidas[orig["nome"]] = usada
            if erro:
                log(f"✗ {orig['nome']}: {erro}")
                ERROS.append((orig["nome"], erro[:200]))
                if "429" not in erro and "bloquear" not in erro:
                    f = falhas.get(orig["nome"], {"n": 0})
                    falhas[orig["nome"]] = {"n": f["n"] + 1, "ultima": hoje.isoformat(), "erro": erro[:150]}
            else:
                log(f"✓ {orig['nome']}: {len(vagas)}")
                falhas.pop(orig["nome"], None)
            for v in vagas:
                v["setor"] = orig.get("setor")
            todas += vagas
        todas += fp.result()
    config("falhas", json.dumps(falhas, ensure_ascii=False))
    return todas, corrigidas


def chave_dup(titulo, empresa):
    import re
    return re.sub(r"\W+", "", F.norm(titulo)) + "|" + re.sub(r"\W+", "", F.norm(empresa))[:10]


def processar(vagas, conhecidas, perfil, primeira_vez):
    """separa conhecidas (só 'tocar') das novas (classificar e inserir)"""
    tocar, novas = set(), {}
    dups = {chave_dup(r["titulo"] or "", r["empresa"] or "") for r in conhecidas.values()}
    limite = (date.today() - timedelta(days=int(perfil.get("dias_maximos", 30)) * 3)).isoformat()
    for v in vagas:
        if not v.get("europa", True):
            continue
        vid = S.id_vaga(v)
        if vid in conhecidas and not (vid in RELER and len(v.get("descricao") or "") > 200):
            tocar.add(vid)
            continue
        if vid in novas:
            continue
        F.classificar(v, perfil)
        setor = v.get("setor")
        if not setor and re.search(r"(univers|institut|instituto|college|school|hospital|centre for|center for|"
                                   r"research council|academy|academia|csic|cnrs|max planck|helmholtz|fraunhofer)",
                                   F.norm(v.get("empresa", ""))):
            setor = "Investigação / Academia"
        v["flags"]["setor"] = setor or ""
        if (v.get("extra") or {}).get("li_cand"):
            v["flags"]["candidatos"] = v["extra"]["li_cand"]
        extra = v.pop("flags_extra", None) or {}
        if extra.get("prazo"):
            v["flags"]["prazo"] = extra["prazo"]
            if extra["prazo"] < date.today().isoformat():
                v["aberta"] = 0
                v["motivo_fechada"] = "prazo terminou em " + extra["prazo"]
        if v.get("publicado") and v["publicado"] < limite:
            continue
        k = chave_dup(v["titulo"], v["empresa"])
        avisada = primeira_vez or v["nivel"] == "descartada" or not v.get("aberta", 1) or k in dups
        dups.add(k)
        novas[vid] = {
            "id": vid, "fonte": v["fonte"], "empresa": v["empresa"], "titulo": v["titulo"], "local": v["local"][:300],
            "pais": v["pais"] or "?", "url": v["url"], "publicado": v.get("publicado") or "",
            "descricao": (v.get("descricao") or "")[:20000], "extra": v.get("extra", {}), "flags": v["flags"],
            "pontuacao": v.get("pontuacao", 0), "nivel": v["nivel"], "aberta": bool(v.get("aberta", 1)),
            "motivo_fechada": v.get("motivo_fechada", ""), "avisada": avisada,
        }
    return tocar, list(novas.values())


def verificar_abertas(conhecidas, tocadas):
    """confirma, no site original, se as vagas guardadas continuam a aceitar candidaturas"""
    hoje = date.today().isoformat()
    agora = datetime.now(ZoneInfo("UTC"))
    fechar, ok, ver = [], [], []
    for vid, r in conhecidas.items():
        if not r["aberta"] or r["estado"] == "escondida" or r.get("nivel") == "descartada" and r["estado"] != "guardada":
            continue
        fl = r.get("flags") or {}
        if fl.get("prazo") and fl["prazo"] < hoje:
            fechar.append({"id": vid, "motivo": "prazo terminou em " + fl["prazo"]})
            continue
        if vid in tocadas:
            continue
        tipo = (r.get("extra") or {}).get("tipo")
        if tipo in (None, "visto"):
            try:
                uv = datetime.fromisoformat(r["ultimo_visto"].replace("Z", "+00:00"))
                if (agora - uv).days >= 4:
                    fechar.append({"id": vid, "motivo": "deixou de aparecer nas pesquisas"})
            except Exception:
                pass
            continue
        ver.append(r)
    log(f"A confirmar {len(ver)} vagas no site original…")

    def um(r):
        return r["id"], S.verificar({"url": r["url"], "extra": r.get("extra") or {}})

    li = [r for r in ver if (r.get("extra") or {}).get("tipo") == "linkedin"]
    outras = [r for r in ver if r not in li]
    with ThreadPoolExecutor(max_workers=8) as pool:
        fl = pool.submit(lambda: [um(r) for r in li])
        res = [f.result() for f in as_completed([pool.submit(um, r) for r in outras])] + fl.result()
    for vid, (aberta, motivo) in res:
        if aberta is False:
            fechar.append({"id": vid, "motivo": motivo})
        elif aberta is True:
            ok.append(vid)
    if fechar:
        rpc("robo_fechar", itens=fechar)
    if ok:
        rpc("robo_verificadas", ids=ok)
    log(f"{len(ok)} confirmadas abertas, {len(fechar)} fechadas.")
    return len(fechar)


def reclassificar_se_preciso(perfil):
    """se o perfil ou as regras mudaram, volta a classificar todas as vagas guardadas"""
    import hashlib
    h = hashlib.sha1()
    for nome in ("filtros.py", "perfil.json"):
        h.update(open(os.path.join(PASTA, nome), "rb").read())
    versao = h.hexdigest()[:12]
    if config("versao_regras") == versao:
        return
    log("As regras mudaram: a reclassificar as vagas guardadas…")
    depois, total = "", 0
    while True:
        lote = rpc("robo_para_reclassificar", depois=depois, limite=100) or []
        if not lote:
            break
        itens = []
        for r in lote:
            antigo = r.get("flags") or {}
            v = {"titulo": r["titulo"] or "", "descricao": r.get("descricao") or "", "pais": r.get("pais"),
                 "publicado": r.get("publicado") or "", "aberta": 1}
            F.classificar(v, perfil)
            for k in ("prazo", "setor", "candidatos"):
                if antigo.get(k) and not v["flags"].get(k):
                    v["flags"][k] = antigo[k]
            itens.append({"id": r["id"], "flags": v["flags"], "pontuacao": v["pontuacao"], "nivel": v["nivel"]})
        for i in range(0, len(itens), 50):
            rpc("robo_atualizar_class", itens=itens[i:i + 50])
        total += len(itens)
        depois = lote[-1]["id"]
    config("versao_regras", versao)
    log(f"{total} vagas reclassificadas.")


# ===================================================================== email
PAISES = F.NOMES_PAISES


def _dmy(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[0:4]}" if iso and len(iso) >= 10 else ""


def cartao_html(v):
    fl = v.get("flags") or {}
    etq = []
    if fl.get("relocalizacao") == "sim":
        etq.append(("#e6f4ea", "#1d7a3a", "✈ ajuda à relocalização"))
    if fl.get("visto") == "sim":
        etq.append(("#e6f4ea", "#1d7a3a", "patrocina visto"))
    if fl.get("prazo"):
        etq.append(("#fff4e0", "#a0620a", "candidaturas até " + _dmy(fl["prazo"])))
    if fl.get("phd") == "obrigatório":
        etq.append(("#e8eefc", "#2b59c3", "pede PhD — estás a terminar"))
    if fl.get("anos"):
        etq.append(("#eef0ee", "#4a534f", f"pede {fl['anos']}+ anos"))
    for l, n in (fl.get("linguas") or {}).items():
        etq.append(("#fff4e0", "#a0620a", f"{F.NOMES_LINGUAS.get(l, l)} é vantagem"))
    if fl.get("gmp") == "preferencial":
        etq.append(("#fff4e0", "#a0620a", "GMP é vantagem"))
    if not fl.get("verificado"):
        etq.append(("#eef0ee", "#4a534f", "anúncio não lido — confirma requisitos"))
    comp = fl.get("competencias") or []
    pais = PAISES.get(v.get("pais"), "")
    pub = f"Publicada a {_dmy(v['publicado'])}" if v.get("publicado") else "Data de publicação desconhecida"
    tags = "".join(f'<span style="display:inline-block;background:{b};color:{c};border-radius:9px;padding:1px 8px;'
                   f'font-size:12px;margin:2px 4px 0 0">{escape(t)}</span>' for b, c, t in etq)
    return f"""<div style="border:1px solid #e2e5e1;border-radius:10px;padding:12px 14px;margin:0 0 10px">
<div style="font-size:16px;font-weight:600"><a href="{escape(v['url'])}" style="color:#0f6b5c;text-decoration:none">{escape(v['titulo'])}</a></div>
<div style="color:#444;font-size:13.5px;margin-top:2px"><b>{escape(v.get('empresa') or '—')}</b> · {escape((v.get('local') or '')[:110])}{(' · ' + escape(pais)) if pais and F.norm(pais) not in F.norm(v.get('local') or '') else ''}</div>
<div style="color:#666;font-size:13px">{pub} · encaixe {v.get('pontuacao', 0)}/100{(' · ' + escape(', '.join(comp[:6]))) if comp else ''}</div>
<div style="margin-top:4px">{tags}</div></div>"""


def enviar(assunto, corpo_html):
    if not GMAIL_PASS:
        log("(sem GMAIL_APP_PASSWORD: email não enviado) " + assunto)
        return False
    if len(GMAIL_PASS) != 16 or not GMAIL_PASS.isalpha():
        log(f"Atenção: a palavra-passe de aplicação devia ter 16 letras; o segredo tem {len(GMAIL_PASS)} caracteres "
            f"({'só letras' if GMAIL_PASS.isalpha() else 'com caracteres que não são letras'}).")
    if "@" not in EMAIL:
        log("Atenção: o segredo EMAIL não parece um endereço de email.")
    msg = MIMEMultipart("alternative")
    msg["Subject"] = assunto
    msg["From"] = f"CaçaVagas <{EMAIL}>"
    msg["To"] = EMAIL
    rodape = (f'<p style="margin-top:16px"><a href="{escape(PAGINA)}" style="background:#0f6b5c;color:#fff;'
              f'padding:8px 14px;border-radius:7px;text-decoration:none">Abrir o CaçaVagas</a></p>' if PAGINA else "")
    html = (f'<div style="font-family:Segoe UI,Arial,sans-serif;max-width:640px;color:#1d2321">{corpo_html}{rodape}'
            f'<p style="color:#999;font-size:11.5px;margin-top:18px">Enviado automaticamente pelo CaçaVagas.</p></div>')
    msg.attach(MIMEText(html, "html", "utf-8"))
    for t in range(4):
        try:
            passo = "ligar"
            if t % 2 == 0:
                with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as s:
                    passo = "apresentar"
                    s.ehlo()
                    passo = "login"
                    s.login(EMAIL, GMAIL_PASS)
                    passo = "enviar"
                    s.sendmail(EMAIL, [EMAIL], msg.as_string())
            else:
                with smtplib.SMTP("smtp.gmail.com", 587, timeout=60) as s:
                    passo = "apresentar"
                    s.ehlo()
                    passo = "starttls"
                    s.starttls()
                    s.ehlo()
                    passo = "login"
                    s.login(EMAIL, GMAIL_PASS)
                    passo = "enviar"
                    s.sendmail(EMAIL, [EMAIL], msg.as_string())
            log("email enviado: " + assunto)
            return True
        except smtplib.SMTPAuthenticationError as e:
            log(f"o Gmail recusou o login ({e.smtp_code}): confirma os segredos EMAIL e GMAIL_APP_PASSWORD")
            ERROS.append(("email", "o Gmail recusou o login"))
            return False
        except Exception as e:  # noqa
            log(f"falha a enviar email no passo '{passo}' ({type(e).__name__}: {e})")
            time.sleep(8)
    return False


NTFY = {"topico": None}


def ntfy(titulo, mensagem, link=None, prioridade=3, etiquetas=None, topico=None, pagina=None):
    """notificação no telemóvel (app ntfy). O tópico fica guardado só no Supabase (privado)."""
    topico = topico or NTFY["topico"]
    if not topico:
        return False
    pagina = pagina or PAGINA
    dados = {"topic": topico, "title": titulo[:200], "message": mensagem[:3500], "priority": prioridade,
             "tags": etiquetas or []}
    if link:
        dados["click"] = link
    if pagina:
        dados["actions"] = [{"action": "view", "label": "Abrir CaçaVagas", "url": pagina, "clear": False}]
    for t in range(3):
        try:
            r = requests.post("https://ntfy.sh/", json=dados, timeout=30)
            if r.status_code < 300:
                return True
            log(f"ntfy respondeu {r.status_code}: {r.text[:150]}")
        except requests.RequestException as e:
            log(f"ntfy indisponível ({e})")
        time.sleep(5)
    return False


def linha_vaga(v):
    fl = v.get("flags") or {}
    partes = [", ".join(x for x in [(v.get("local") or "")[:60], PAISES.get(v.get("pais"), "")] if x)]
    if v.get("publicado"):
        partes.append("publicada a " + _dmy(v["publicado"]))
    partes.append(f"encaixe {v.get('pontuacao', 0)}")
    extras = []
    if fl.get("relocalizacao") == "sim":
        extras.append("✈ ajuda à relocalização")
    if fl.get("prazo"):
        extras.append("candidaturas até " + _dmy(fl["prazo"]))
    if fl.get("competencias"):
        extras.append("do teu CV: " + ", ".join(fl["competencias"][:4]))
    return " · ".join(p for p in partes if p) + ("\n" + " · ".join(extras) if extras else "")


def email_imediato():
    vagas = rpc("robo_por_avisar", tipo="imediato") or []
    if not vagas:
        return 0
    pt = [v for v in vagas if v.get("pais") == "PT"]
    fora = [v for v in vagas if v.get("pais") != "PT"]
    primeira = vagas[0]
    if len(vagas) == 1:
        assunto = f"⭐ {primeira['titulo']} — {primeira.get('empresa') or ''} ({PAISES.get(primeira.get('pais'), primeira.get('local', ''))})"
    else:
        assunto = f"⭐ {len(vagas)} vagas novas para ti: {primeira['titulo']} — {primeira.get('empresa') or ''} e mais {len(vagas) - 1}"
    corpo = ""
    if fora:
        corpo += f'<h2 style="font-size:17px">✈ Fora de Portugal, com ajuda à relocalização ({len(fora)})</h2>' + \
                 "".join(cartao_html(v) for v in fora)
    if pt:
        corpo += f'<h2 style="font-size:17px">🇵🇹 Em Portugal ({len(pt)})</h2>' + "".join(cartao_html(v) for v in pt)
    if NTFY["topico"]:
        ok = True
        for v in vagas[:8]:
            ok &= ntfy(f"⭐ {v['titulo']} — {v.get('empresa') or ''}", linha_vaga(v), v.get("url"), 4, ["star"])
        if len(vagas) > 8:
            ok &= ntfy(f"⭐ E mais {len(vagas) - 8} vagas perfeitas", "Abre o CaçaVagas para as veres todas.", PAGINA + "#novas", 4)
        if ok:
            log(f"{len(vagas)} vagas perfeitas enviadas para o telemóvel")
            rpc("robo_marcar_avisadas", ids=[v["id"] for v in vagas], tipo="imediato")
        return len(vagas)
    if enviar(assunto[:180], corpo):
        rpc("robo_marcar_avisadas", ids=[v["id"] for v in vagas], tipo="imediato")
    return len(vagas)


def email_resumo(fechadas):
    vagas = rpc("robo_por_avisar", tipo="resumo") or []
    erros = ""
    if ERROS:
        erros = ('<h3 style="font-size:14px;color:#a8322d">Fontes com problemas nesta pesquisa</h3><ul style="font-size:12.5px;color:#666">'
                 + "".join(f"<li>{escape(n)}: {escape(e)}</li>" for n, e in ERROS[:30]) + "</ul>")
    try:
        falhas = json.loads(config("falhas") or "{}")
    except Exception:
        falhas = {}
    pausa = [n for n, f in falhas.items() if f.get("n", 0) >= 3]
    if pausa:
        erros += ('<p style="font-size:12.5px;color:#666">Em pausa por falharem repetidamente (voltam a ser '
                  'tentadas dentro de 7 dias): ' + escape(", ".join(sorted(pausa))) + "</p>")
    if not vagas and not erros:
        return 0
    corpo = f'<h2 style="font-size:17px">Resumo diário — {len(vagas)} vagas boas novas</h2>' \
            f'<p style="color:#666;font-size:13px">Passam todos os teus filtros, mas o anúncio não fala de ' \
            f'relocalização (ou pede mais anos de experiência). {fechadas} vagas antigas fecharam e saíram da lista.</p>'
    porpais = {}
    for v in vagas:
        porpais.setdefault(PAISES.get(v.get("pais"), "Outros / desconhecido"), []).append(v)
    for p in sorted(porpais, key=lambda x: (-len(porpais[x]), x)):
        corpo += f'<h3 style="font-size:15px;margin:14px 0 6px">{escape(p)} ({len(porpais[p])})</h3>'
        corpo += "".join(cartao_html(v) for v in sorted(porpais[p], key=lambda v: v.get("publicado") or "", reverse=True))
    corpo += erros
    if NTFY["topico"]:
        if vagas:
            top = sorted(vagas, key=lambda v: -v.get("pontuacao", 0))[:6]
            msg = "\n".join(f"• {v['titulo']} — {v.get('empresa') or ''} ({PAISES.get(v.get('pais'), '?')})" for v in top)
            if len(vagas) > 6:
                msg += f"\n… e mais {len(vagas) - 6}"
            if pausa:
                msg += "\n\nFontes em pausa: " + ", ".join(sorted(pausa))[:300]
            if ntfy(f"Resumo diário: {len(vagas)} vagas boas novas", msg, PAGINA + "#novas", 3, ["newspaper"]):
                rpc("robo_marcar_avisadas", ids=[v["id"] for v in vagas], tipo="resumo")
        return len(vagas)
    if enviar(f"CaçaVagas — resumo diário: {len(vagas)} vagas boas", corpo):
        rpc("robo_marcar_avisadas", ids=[v["id"] for v in vagas], tipo="resumo")
    return len(vagas)


# ===================================================================== bar no Porto
DIA_DE_CONTAGEM = {"sim": False}


def contar_candidatos(conhecidas, hoje):
    """uma vez por dia: nas vagas do LinkedIn que te servem, publicadas há 1–14 dias, vê quantos candidatos têm"""
    if config("ultima_contagem") == hoje:
        return
    lim_novo = (date.today() - timedelta(days=1)).isoformat()
    lim_velho = (date.today() - timedelta(days=14)).isoformat()
    alvo = []
    for k, r in conhecidas.items():
        ex, fl = r.get("extra") or {}, r.get("flags") or {}
        pub = (r.get("publicado") or "")[:10] or str(r.get("primeiro_visto") or "")[:10]
        if (r.get("categoria") == "quimica" and ex.get("tipo") == "linkedin" and ex.get("id") and r.get("aberta")
                and r.get("nivel") in ("perfeita", "boa") and r.get("estado") not in ("escondida", "candidatei")
                and pub and lim_velho <= pub <= lim_novo):
            alvo.append((sum(p for _, p in fl.get("encaixe") or [] if isinstance(p, (int, float))), k, r))
    alvo.sort(key=lambda x: -x[0])
    itens, fechar = [], []
    for _, k, r in alvo[:25]:
        if PARAR.is_set():
            break
        try:
            aberta, c = S.linkedin_candidatos(r["extra"]["id"])
        except S.ErroFonte:
            log("   LinkedIn a limitar a contagem de candidatos; continua amanhã")
            break
        time.sleep(3)
        if aberta is False:
            fechar.append({"id": k, "motivo": "o LinkedIn diz que já não aceita candidaturas"})
        elif c:
            itens.append({"id": k, "flags": {"candidatos": c}})
    # um aviso por dia com as que passaram a ter pouca concorrência (cada vaga só é anunciada uma vez)
    novas_pouca = [(i, conhecidas[i["id"]]) for i in itens if i["flags"]["candidatos"]["menos25"]
                   and not (conhecidas[i["id"]].get("flags") or {}).get("pouca_avisada")]
    if novas_pouca:
        msg = "\n".join(f"• {r['titulo']} — {r.get('empresa') or ''} ({(r.get('local') or '')[:40]})"
                         for _, r in novas_pouca[:8])
        if len(novas_pouca) > 8:
            msg += f"\n… e mais {len(novas_pouca) - 8}"
        if ntfy(f"🔥 {len(novas_pouca)} vagas com menos de 25 candidatos", msg, (PAGINA or "") + "#pouca", 3, ["fire"]):
            for i, _ in novas_pouca:
                i["flags"]["pouca_avisada"] = hoje
    if itens:
        rpc("robo_juntar_flags", itens=itens)
    if fechar:
        rpc("robo_fechar", itens=fechar)
    log(f"Candidatos: {len(itens)} vagas contadas, {sum(1 for i in itens if i['flags']['candidatos']['menos25'])} "
        f"com menos de 25 · {len(fechar)} fechadas")
    config("diag_cand", json.dumps({"quando": hoje, "alvos": len(alvo), "contadas": len(itens), "fechadas": len(fechar),
                                    "amostra": S.LI_DIAG.get("amostra", "")[:600]}, ensure_ascii=False))
    if itens or not alvo:
        config("ultima_contagem", hoje)
    if itens:
        config("diag_cand_ok", hoje)


def correr_bar(conhecidas, hoje):
    topico = config("ntfy_topico_bar")
    pagina_bar = (PAGINA.rstrip("/") + "/bar.html") if PAGINA else None
    primeira = not config("bar_inicializado")
    if config("bar_intl_versao") != "2":  # regras do bar internacional mudaram: limpa para voltar a classificar
        velhas = [k for k, r in conhecidas.items() if r.get("categoria") == "bar"
                  and r.get("estado") not in ("guardada", "candidatei")
                  and ("zona" in (r.get("flags") or {}) or (r.get("flags") or {}).get("motivos_descartada")
                       and r.get("pais") != "PT")]
        if velhas:
            rpc("robo_apagar", ids=velhas)
            for k in velhas:
                conhecidas.pop(k, None)
        config("bar_intl_versao", "2")
        log(f"Bar: {len(velhas)} vagas internacionais limpas para reclassificar")
    lista = B.estacoes(config, log)
    geo = B.Geo(config, log)
    if lista:  # vagas de bar já guardadas antes de haver lista de estações: reavaliar
        rever = [r for r in conhecidas.values() if r.get("categoria") == "bar"
                 and not (r.get("flags") or {}).get("metro_verif") and r.get("estado") not in ("guardada", "candidatei")]
        itens = []
        for r in rever:
            v = {"titulo": r["titulo"] or "", "local": r.get("local") or "", "publicado": "", "descricao": ""}
            B.classificar(v, geo, lista)
            v["flags"]["verificado"] = (r.get("flags") or {}).get("verificado", False)
            for k in ("horario",):
                if (r.get("flags") or {}).get(k):
                    v["flags"][k] = r["flags"][k]
            itens.append({"id": r["id"], "flags": v["flags"], "pontuacao": v["pontuacao"], "nivel": v["nivel"]})
        for i in range(0, len(itens), 50):
            rpc("robo_atualizar_class", itens=itens[i:i + 50])
        if itens:
            log(f"Bar: {len(itens)} vagas reavaliadas com a distância ao metro")
    vagas, erros = B.pesquisar(config, log, PARAR)
    ERROS.extend(erros)
    intl_v = B.pesquisar_internacional(log, PARAR)
    vagas += intl_v
    intl_primeira = not config("bar_intl_inicializado")
    try:
        from collections import Counter
        config("diag_bar", json.dumps({"quando": datetime.now(LISBOA).strftime("%d/%m %H:%M"),
                                       "por_fonte": Counter(x.get("fonte") for x in vagas),
                                       "internacional_linkedin": len(intl_v), "erros": erros}, ensure_ascii=False)[:2000])
    except Exception:  # noqa
        pass
    tocar, novas = set(), {}
    for v in vagas:
        vid = S.id_vaga(v)
        if vid in conhecidas:
            tocar.add(vid)
            continue
        if vid in novas:
            continue
        pais, eu = F.detetar_pais(v.get("local") or "")
        # o Hosco devolve vagas de toda a Europa: só as de Portugal vão para as regras do Porto
        intl = v.pop("_intl", False) or pais not in ("PT", "?") or (pais == "?" and v.get("fonte") == "Hosco")
        if intl:
            if not B.titulo_intl(v["titulo"], v.get("descricao", "")):
                continue
            B.classificar_internacional(v)  # internacional, cruzeiros e laboratório de bebidas
        else:
            B.classificar(v, geo, lista)
            v["pais"] = "PT"
        novas[vid] = {"id": vid, "fonte": v["fonte"], "empresa": v["empresa"], "titulo": v["titulo"],
                      "local": (v["local"] or "")[:300], "pais": v.get("pais") or "PT", "url": v["url"],
                      "publicado": v.get("publicado") or "",
                      "descricao": (v.get("descricao") or "")[:20000], "extra": v.get("extra", {}), "flags": v["flags"],
                      "pontuacao": v["pontuacao"], "nivel": v["nivel"], "aberta": bool(v.get("aberta", 1)),
                      "motivo_fechada": v.get("motivo_fechada", ""), "categoria": "bar",
                      "avisada": primeira or v["nivel"] == "descartada" or (intl and intl_primeira)}
    geo.gravar()
    lst = list(novas.values())
    for i in range(0, len(lst), 40):
        rpc("robo_inserir", vagas=lst[i:i + 40])
    if tocar:
        rpc("robo_tocar", ids=list(tocar))
    log(f"Bar: {len(lst)} novas ({sum(1 for x in lst if x['nivel'] == 'perfeita')} perto do metro) · vistas de novo: {len(tocar)}")
    if primeira:
        config("bar_inicializado", hoje)
    if intl_primeira and any(x["nivel"] != "descartada" and (x["flags"] or {}).get("zona") for x in lst):
        config("bar_intl_inicializado", hoje)
    if topico and not config("bar_boas_vindas"):
        total = len(tocar) + len(lst)
        if ntfy("🍸 CaçaVagas Bar ligado", f"Já tenho {total} vagas de bar na zona do Porto. A partir de agora recebes aqui "
                f"as novas, em concelhos com metro.", pagina_bar, 4, ["cocktail"], topico, pagina_bar):
            config("bar_boas_vindas", hoje)
    if topico and not primeira:
        por = rpc("robo_por_avisar", tipo="imediato", categoria="bar") or []
        ok = True
        for v in por[:8]:
            fl = v.get("flags") or {}
            linha = (v.get("local") or "Porto")[:70]
            if fl.get("metro"):
                linha += f"\nMetro {fl['metro']} a ~{fl['metro_m']} m"
            if v.get("publicado"):
                linha += " · publicada a " + _dmy(v["publicado"])
            ok &= ntfy(f"🍸 {v['titulo']}" + (f" — {v['empresa']}" if v.get("empresa") else ""), linha, v.get("url"), 4,
                       ["cocktail"], topico, pagina_bar)
        if len(por) > 8:
            ok &= ntfy(f"🍸 E mais {len(por) - 8} vagas de bar", "Abre a página do bar.", pagina_bar + "#novas", 4, None, topico, pagina_bar)
        if por and ok:
            rpc("robo_marcar_avisadas", ids=[v["id"] for v in por], tipo="imediato")
        # resumo diário das vagas de bar internacionais, de cruzeiros e de laboratório de bebidas
        if datetime.now(ZoneInfo("Europe/Lisbon")).hour >= 8 and config("ultimo_resumo_bar") != hoje:
            boas = [v for v in (rpc("robo_por_avisar", tipo="resumo", categoria="bar") or []) if v.get("nivel") == "boa"]
            if boas:
                zonas = {"cruzeiro": "🚢", "lab": "🧪", "internacional": "🌍"}
                top = sorted(boas, key=lambda v: -v.get("pontuacao", 0))[:6]
                msg = "\n".join(f"{zonas.get((v.get('flags') or {}).get('zona'), '🍸')} {v['titulo']}"
                                 + (f" — {v['empresa']}" if v.get("empresa") else "")
                                 + (f" ({v['local'][:40]})" if v.get("local") else "") for v in top)
                if len(boas) > 6:
                    msg += f"\n… e mais {len(boas) - 6}"
                if ntfy(f"🍸 Resumo: {len(boas)} vagas de bar fora do Porto", msg, pagina_bar + "#novas", 3,
                        ["cocktail"], topico, pagina_bar):
                    rpc("robo_marcar_avisadas", ids=[v["id"] for v in boas], tipo="resumo")
            config("ultimo_resumo_bar", hoje)


# ===================================================================== principal
def main():
    if not CHAVE:
        sys.exit("Falta o segredo CHAVE.")
    inicio = time.time()
    agora = datetime.now(LISBOA)
    hoje = agora.date().isoformat()
    perfil, empresas = carregar()
    conhecidas = {r["id"]: r for r in (rpc("robo_conhecidas") or [])}
    apagar = []
    for i, r in conhecidas.items():
        if r.get("estado") in ("guardada", "candidatei") or r.get("categoria") == "bar":
            continue
        pais, eu = F.detetar_pais(r.get("local") or "", None)
        if not F.titulo_corresponde(r.get("titulo") or "", perfil) or not eu:
            apagar.append(i)
    if apagar:
        rpc("robo_apagar", ids=apagar)
        for i in apagar:
            conhecidas.pop(i, None)
        log(f"Limpeza: {len(apagar)} vagas guardadas já não passam nos filtros e foram removidas.")
    reler = [i for i, r in conhecidas.items() if not (r.get("flags") or {}).get("verificado") and r.get("aberta")
             and r.get("categoria") != "bar"
             and (r.get("extra") or {}).get("tipo") in ("workday", "smartrecruiters", "linkedin", "pagina")][:60]
    S.CONHECIDOS.update(set(conhecidas) - set(reler))
    global RELER
    RELER = set(reler)
    reclassificar_se_preciso(perfil)
    primeira_vez = not config("inicializado")
    log(f"{len(conhecidas)} vagas já conhecidas. Primeira execução: {primeira_vez}")

    limite = threading.Timer(int(os.environ.get("MINUTOS_MAX", "35")) * 60,
                             lambda: (log("Limite de tempo: a terminar com o que já foi encontrado."), PARAR.set()))
    limite.daemon = True
    limite.start()
    DIA_DE_CONTAGEM["sim"] = config("ultima_contagem") != hoje and agora.hour >= 6
    if DIA_DE_CONTAGEM["sim"]:
        try:
            contar_candidatos(conhecidas, hoje)
        except Exception as e:  # noqa
            log(f"Erro na contagem de candidatos: {e}")
    vagas, corrigidas = pesquisar(perfil, empresas)
    limite.cancel()
    if corrigidas:
        try:
            atual = json.loads(config("empresas_corrigidas") or "{}")
        except Exception:
            atual = {}
        atual.update(corrigidas)
        config("empresas_corrigidas", json.dumps(atual, ensure_ascii=False))

    tocar, novas = processar(vagas, conhecidas, perfil, primeira_vez)
    for i in range(0, len(novas), 40):
        rpc("robo_inserir", vagas=novas[i:i + 40])
    if tocar:
        rpc("robo_tocar", ids=list(tocar))
    niveis = {n: sum(1 for v in novas if v["nivel"] == n) for n in ("perfeita", "boa", "phd", "descartada")}
    log(f"Novas: {len(novas)} {niveis} · vistas de novo: {len(tocar)}")

    if primeira_vez:
        config("inicializado", hoje)
        config("ultimo_resumo", hoje)
    NTFY["topico"] = config("ntfy_topico")
    if not config("boas_vindas") and NTFY["topico"]:
        total = len(conhecidas) + len(novas)
        if ntfy("✅ CaçaVagas ligado", f"Já tenho {total} vagas guardadas. A partir de agora recebes aqui as vagas "
                f"perfeitas logo que saem, e um resumo por volta das {HORA_RESUMO}h.", PAGINA, 4, ["white_check_mark"]):
            config("boas_vindas", hoje)
    elif not config("boas_vindas"):
        total = len(conhecidas) + len(novas)
        if enviar("✅ CaçaVagas ligado",
               f"<h2 style='font-size:18px'>O CaçaVagas está a funcionar</h2>"
               f"<p>Já tenho <b>{total}</b> vagas guardadas. Abre a página para as veres, ordenadas por data de publicação.</p>"
               f"<p>A partir de agora, de hora a hora:</p><ul>"
               f"<li><b>Email imediato</b> quando surgir uma vaga nova em Portugal, ou fora de Portugal com ajuda à relocalização;</li>"
               f"<li><b>Resumo diário</b> por volta das {HORA_RESUMO}h com as outras vagas boas.</li></ul>"
               + (("<p style='color:#a8322d'>Fontes com problemas: " + escape(", ".join(n for n, _ in ERROS)) + "</p>") if ERROS else "")):
            config("boas_vindas", hoje)
    if not primeira_vez:
        email_imediato()
        if agora.hour >= HORA_RESUMO and config("ultimo_resumo") != hoje:
            conhecidas = {r["id"]: r for r in (rpc("robo_conhecidas") or [])}
            fechadas = verificar_abertas(conhecidas, tocar)
            email_resumo(fechadas)
            config("ultimo_resumo", hoje)

    try:
        correr_bar(conhecidas, hoje)
    except Exception as e:  # noqa
        log(f"Erro na pesquisa de bar: {e}")
        traceback.print_exc()

    if S.EURES_DIAG:
        try:
            config("diag_eures", json.dumps(S.EURES_DIAG, ensure_ascii=False)[:3000])
        except Exception:  # noqa
            pass
    config("ultima_pesquisa", json.dumps({
        "quando": datetime.now(LISBOA).isoformat(timespec="minutes"), "novas": len(novas),
        "perfeitas": niveis["perfeita"], "erros": [n for n, _ in ERROS], "segundos": int(time.time() - inicio)},
        ensure_ascii=False))
    log(f"Terminado em {int(time.time() - inicio)} s.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
