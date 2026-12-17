#!/usr/bin/env python3
"""Lembretes diários do brejinho (notificações no celular).

Uso: python3 scripts/lembretes.py [--dry-run]
- Lê a tabela `docs` do Supabase (a chave secreta é injetada pelo proxy do ambiente no header apikey;
  este script não guarda nem lê chave nenhuma do Supabase).
- A chave VAPID privada (que assina as notificações) fica no banco, na tabela `segredos`,
  que só a chave secreta lê (nem o site nem o backup enxergam).
- Envia para cada aparelho cadastrado em docs/push/* (cadastrado pelo app em Ajustes · Lembretes).
Lembretes:
  * contas não pagas que vencem hoje ou amanhã
  * reunião do mês, no dia escolhido em Ajustes, se ainda não foi feita
  * com --semanal: o recado da semana da Iara (roda às sextas, fim da tarde)
  * com --agua: lembrete de beber água e ir ao banheiro (manhã e tarde)
  * com --avisos: conta para uma o que a outra fez no app (pagou conta, transferiu, pôs itens na lista).
    Roda algumas vezes por dia; cada aparelho só recebe o que a *outra* pessoa fez.
"""
import datetime, json, subprocess, sys
from collections import defaultdict

URL = "https://zvkmikwfktjbwbboeszp.supabase.co/rest/v1/docs?select=path,col,data&col=in.(bills,months,config,push,caixa)&limit=10000"
SITE = "https://biancawborges-del.github.io/"
MES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]


def fetch():
    out = subprocess.run(["curl", "-sS", "--fail-with-body", "--max-time", "60", URL], capture_output=True, text=True)
    if out.returncode != 0:
        sys.exit("Falha ao ler o Supabase: " + (out.stdout or out.stderr)[:400])
    db = defaultdict(dict)
    for r in json.loads(out.stdout):
        db[r["col"]][r["path"].split("/", 1)[1]] = r["data"]
    return db


def eventos(desde):
    url = ("https://zvkmikwfktjbwbboeszp.supabase.co/rest/v1/docs?select=data&col=eq.eventos&data->>em=gte."
           + desde.strftime("%Y-%m-%dT%H:%M:%S") + "&limit=500")
    out = subprocess.run(["curl", "-sS", "--fail-with-body", "--max-time", "60", "-g", url], capture_output=True, text=True)
    if out.returncode != 0:
        sys.exit("Falha ao ler os eventos: " + (out.stdout or out.stderr)[:300])
    return sorted((r["data"] for r in json.loads(out.stdout)), key=lambda e: e.get("em", ""))


def nome_de(email):
    import re
    e = str(email or "")
    if not e:
        return "Uma de vocês"
    return "A Bia" if re.search(r"bianca|\bbia\b", e, re.I) else "A Thais"  # só as duas usam o app


def avisos(db, now_utc):
    """Um resumo por pessoa que fez algo; vai só para os aparelhos da outra."""
    janela = 12 if (now_utc - datetime.timedelta(hours=3)).hour < 11 else 4  # a primeira do dia cobre a noite
    evs = eventos(now_utc - datetime.timedelta(hours=janela, minutes=5))
    por = defaultdict(list)
    for e in evs:
        if e.get("quem") and e.get("texto") and e["texto"] not in por[e["quem"]]:
            por[e["quem"]].append(e["texto"])
    msgs = []
    for quem, xs in por.items():
        if len(xs) > 4:
            xs = xs[:3] + ["mais %d coisinhas" % (len(xs) - 3)]
        msgs.append({"title": NOME, "body": nome_de(quem) + " " + lista(xs) + ".", "tag": "avisos", "url": "./", "_de": quem})
    return msgs


def segredo(nome):
    url = "https://zvkmikwfktjbwbboeszp.supabase.co/rest/v1/segredos?select=valor&nome=eq." + nome
    out = subprocess.run(["curl", "-sS", "--fail-with-body", "--max-time", "30", url], capture_output=True, text=True)
    if out.returncode != 0:
        sys.exit("Falha ao ler a tabela segredos: " + (out.stdout or out.stderr)[:300])
    rows = json.loads(out.stdout)
    return rows[0]["valor"] if rows else {}


def n(v):
    try:
        return float(str(v).replace(",", ".")) if v not in (None, "") else 0.0
    except ValueError:
        return 0.0


def brl(v):
    return "R$ " + ("{:,.2f}".format(v)).replace(",", "X").replace(".", ",").replace("X", ".")


def next_mid(mid):
    y, m = map(int, mid.split("-"))
    return "%d-%02d" % (y + (m == 12), 1 if m == 12 else m + 1)


def prev_mid(mid):
    y, m = map(int, mid.split("-"))
    return "%d-%02d" % (y - (m == 1), 12 if m == 1 else m - 1)


NOME = "Iara"  # nome da sapinha (quem "fala" nos lembretes)


def lista(xs):
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " e " + xs[-1]


def vence(xs):
    return ("vence " if len(xs) == 1 else "vencem ") + lista(xs)


# Recados da semana: carinho e reflexão, um por semana, em rodízio. {pct} vem da caixinha;
# o recado que usa esse campo é pulado quando não há meta definida.
RECADOS = [
    "Uma pergunta pra hoje: o que deixou vocês felizes essa semana e não custou nada?",
    "Lembra de onde vocês estavam um ano atrás? Olha quanta coisa vocês construíram desde então.",
    "Hoje vale dizer uma pra outra uma coisa que admiram nela. Em voz alta, mesmo.",
    "A Casa Dengo está sendo construída um tijolinho por vez. Cada escolha de hoje é um pedacinho dela.",
    "Nem toda semana é leve. Se essa foi pesada, tudo bem: vocês seguem juntas, e isso já é muito.",
    "Riqueza também é ter com quem dividir o sofá, as contas e os sonhos.",
    "Um sonho de vocês que ainda não cabe no orçamento: falem dele hoje. Sonho falado começa a ganhar forma.",
    "Pausa pra respirar: cuidar do dinheiro juntas também é cuidar uma da outra.",
    "O que vocês fizeram essa semana que as de cinco anos atrás iam achar incrível?",
    "Gratidão de sexta: três coisas pequenas que deram certo essa semana. Vale qualquer coisa.",
    "A caixinha está em {pct} da meta. Não é só dinheiro: é o futuro que vocês estão escolhendo juntas.",
    "Uma casa é feita das conversas que acontecem nela. Que tal uma boa hoje?",
    "Já repararam como as contas pesam menos quando são divididas assim, com conversa? Mérito das duas.",
    "Qual foi a última vez que vocês riram até doer a barriga? Talvez seja hora de repetir.",
    "Pensamento de fim de semana: o que vocês querem que esse mês deixe de lembrança?",
    "Que lugar vocês querem conhecer juntas um dia? Anotem em algum canto. Sonho anotado vira plano.",
    "Paciência com o processo: nenhum brejo floresce de uma vez.",
    "O que você quer agradecer à outra essa semana? Às vezes a gente sente e esquece de dizer.",
    "Cada real guardado é um jeito silencioso de dizer: eu acredito no nosso futuro.",
    "Lembrete de sexta: vocês são um time muito bom.",
    "Dinheiro organizado é tempo e calma pra viver o que importa. E o que importa, hoje, é vocês duas.",
]


# Lembretes de cuidado: água e banheiro, em rodízio (manhã e tarde).
AGUA = [
    "Oi, meninas! Hora de um copo d'água. Eu aqui no brejo nunca fico sem, viu?",
    "Pausinha: bebam água e aproveitem pra ir ao banheiro. O corpo agradece.",
    "Passando pra lembrar: água! Um copo agora já faz diferença.",
    "Faz tempo que vocês não levantam? Banheiro, água e uma espreguiçada.",
    "Cadê a garrafinha? Enche e deixa por perto, por favor.",
    "Lembrete carinhoso: hidratar também é se cuidar. Um copo d'água agora?",
    "Ei! Segurar xixi não vale. Vai lá, e na volta bebe uma água.",
    "Sapinha hidratada é sapinha feliz. Vocês também. Bora beber água?",
    "Um gole agora, outro daqui a pouco. Assim o dia rende mais leve.",
    "Pausa de dois minutinhos: água, banheiro e respira fundo.",
    "Já beberam água desde a última vez que eu falei? Então tá na hora.",
    "Cuidando de vocês daqui do brejo: um copo d'água e uma ida ao banheiro.",
]


def agua(now_brt):
    k = now_brt.toordinal() * 2 + (1 if now_brt.hour >= 13 else 0)
    return {"title": NOME, "body": AGUA[k % len(AGUA)], "tag": "agua", "url": "./"}


def caixa_info(db, today):
    cfg = db.get("config", {}).get("main", {}) or {}
    meta = n(cfg.get("metaTotal"))
    total = sum(n(e.get("valor")) for e in db.get("caixa", {}).values())
    if not meta:
        return None
    info = {"pct": ("%d%%" % round(100 * total / meta)), "falta": brl(max(0.0, meta - total)), "dias": None}
    try:
        info["dias"] = (datetime.date.fromisoformat(str(cfg.get("metaData"))[:10]) - today).days
    except ValueError:
        pass
    return info


def recado(db, today):
    info = caixa_info(db, today)
    sem = (today - datetime.date(2026, 1, 2)).days // 7  # semanas corridas, sem repetir na virada do ano
    for k in range(len(RECADOS)):
        t = RECADOS[(sem + k * 7) % len(RECADOS)]  # se precisar pular, pula para um recado bem diferente
        if "{" in t:
            if not info or ("{dias}" in t and not (info["dias"] and info["dias"] > 0)) or ("{falta}" in t and info["falta"] == brl(0)):
                continue
            t = t.format(**info)
        return {"title": NOME, "body": t, "tag": "semana", "url": "./"}


def build(db, today):
    cfg = db.get("config", {}).get("main", {}) or {}
    pref = cfg.get("lembretes") or {}
    msgs = []
    # contas: as despesas do mês M vencem no mês M+1 (como no app: "Vencimentos em ...")
    if pref.get("contas", True):
        mid = prev_mid(today.strftime("%Y-%m"))
        hoje, amanha = [], []
        for b in db.get("bills", {}).values():
            if b.get("month") != mid or b.get("skip") or b.get("pago") or not b.get("dia"):
                continue
            try:
                y, m = map(int, next_mid(mid).split("-"))
                due = datetime.date(y, m, int(b["dia"]))
            except (ValueError, TypeError):
                continue
            item = b.get("item", "conta") + (" (" + brl(n(b.get("valor"))) + ")" if n(b.get("valor")) and not b.get("link") else "")
            if due == today:
                hoje.append(item)
            elif due == today + datetime.timedelta(days=1):
                amanha.append(item)
        if hoje or amanha:
            if hoje and amanha:
                txt = f"Oi, meninas! Hoje {vence(hoje)}. E amanhã {vence(amanha)}."
            elif hoje:
                txt = f"Oi, meninas! Hoje {vence(hoje)}. Já dá pra deixar pago?"
            else:
                txt = f"Oi, meninas! Amanhã {vence(amanha)}. Que tal já deixar pago hoje?"
            msgs.append({"title": NOME, "body": txt, "tag": "contas", "url": "./#orcamento/contas"})
    # reunião do mês
    if pref.get("reuniao", True):
        import calendar
        dia = min(int(n(pref.get("diaReuniao")) or 5), calendar.monthrange(today.year, today.month)[1])  # dia 31 em mês de 30 → último dia
        mid = today.strftime("%Y-%m")
        m = db.get("months", {}).get(mid)
        existe = m is not None
        feita = existe and bool((m.get("reuniao") or {}).get("feita") or next_mid(mid) in db.get("months", {}))
        if existe and not feita and today.day == dia:
            msgs.append({"title": NOME, "body": "Oi, meninas! Hoje é dia da reunião de " + MES[today.month - 1] + ". Separam uns minutinhos pra gente olhar o mês juntas?", "tag": "reuniao", "url": "./#reuniao"})
    return msgs


def main():
    dry = "--dry-run" in sys.argv
    today = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=3)).date()  # horário de Brasília
    db = fetch()
    if "--agua" in sys.argv:
        pref = (db.get("config", {}).get("main", {}) or {}).get("lembretes") or {}
        msgs = [agua(datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=3))] if pref.get("agua", True) else []
    elif "--avisos" in sys.argv:
        pref = (db.get("config", {}).get("main", {}) or {}).get("lembretes") or {}
        msgs = avisos(db, datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)) if pref.get("avisos", True) else []
    elif "--semanal" in sys.argv:
        pref = (db.get("config", {}).get("main", {}) or {}).get("lembretes") or {}
        msgs = [recado(db, today)] if pref.get("semanal", True) else []
    else:
        msgs = build(db, today)
    if "--mensagem" in sys.argv:  # recado avulso, escrito na hora
        msgs = [{"title": NOME, "body": sys.argv[sys.argv.index("--mensagem") + 1], "tag": "recado-" + datetime.datetime.now().strftime("%H%M%S"), "url": "./"}]
    if "--teste" in sys.argv:  # manda só uma notificação de teste para todos os aparelhos
        msgs = [{"title": NOME, "body": "Oi, meninas! Sou eu, a Iara, a sapinha do brejinho. Daqui pra frente eu aviso vocês das contas e do dia da reunião.", "tag": "teste", "url": "./"}]
    subs = list(db.get("push", {}).values())
    if "--aparelho" in sys.argv:  # manda só para um aparelho (id do documento em push/)
        alvo = sys.argv[sys.argv.index("--aparelho") + 1]
        subs = [v for k, v in db.get("push", {}).items() if k == alvo]
    print(json.dumps({"hoje": str(today), "aparelhos": len(subs), "lembretes": msgs}, ensure_ascii=False))
    if dry or not msgs:
        return
    vapid = segredo("vapid")
    if not vapid.get("private"):
        sys.exit("Falta a chave VAPID na tabela segredos (rode supabase/03-lembretes.sql).")
    from pywebpush import webpush, WebPushException
    ok = fail = 0
    for s in subs:
        for msg in msgs:
            if msg.get("_de") and str(msg["_de"]).lower() == str(s.get("quem", "")).lower():
                continue  # não avisa a pessoa do que ela mesma fez
            msg = {k: v for k, v in msg.items() if not k.startswith("_")}
            try:
                webpush(subscription_info={"endpoint": s["endpoint"], "keys": s["keys"]}, data=json.dumps(msg, ensure_ascii=False),
                        vapid_private_key=vapid["private"], vapid_claims={"sub": vapid.get("sub") or SITE}, ttl=12 * 3600,
                        headers={"Urgency": "high"})
                ok += 1
            except WebPushException as e:
                fail += 1
                code = getattr(e.response, "status_code", "?")
                print("falhou para", s.get("quem", "?"), code, "(aparelho desativado; reative em Ajustes)" if code in (404, 410) else str(e)[:200])
    print(json.dumps({"enviados": ok, "falhas": fail}))


if __name__ == "__main__":
    main()
