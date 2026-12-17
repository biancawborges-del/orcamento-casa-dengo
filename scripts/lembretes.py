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


# Recados da semana: um por semana, em rodízio. {pct}, {falta} e {dias} vêm da caixinha;
# recados que usam esses campos são pulados quando não há meta definida.
RECADOS = [
    "Sexta chegou. Que tal abrir a geladeira juntas e inventar um jantar com o que tem? Costuma sair o melhor da semana.",
    "Passando pra lembrar: ficou algum gasto da semana fora do brejinho? Dois minutinhos agora deixam a reunião do mês bem mais leve.",
    "A caixinha já está em {pct} da meta. Cada fim de semana tranquilo empurra ela mais um pouquinho.",
    "Uma pergunta pra hoje: o que deixou vocês felizes essa semana e não custou nada?",
    "Fim de semana bom não precisa de muito: uma panela no fogo, uma música boa e vocês duas.",
    "Já marcaram as contas que pagaram? Ver a barrinha enchendo é bom demais.",
    "Que tal montar juntas o cardápio da semana que vem? A lista de compras sai quase sozinha e o mercado rende mais.",
    "A Casa Dengo está sendo construída um tijolinho por vez. Cada escolha de hoje é um pedacinho dela.",
    "Faltam {falta} pra completar a caixinha, e {dias} dias até a data da meta. Vocês estão mais perto do que parece.",
    "Sexta é dia de celebrar a semana: uma receita nova, a mesa posta com capricho, aquele vinho que estava guardado.",
    "Pausa pra respirar: cuidar do dinheiro juntas também é cuidar uma da outra.",
    "Teve algum gasto inesperado essa semana? Anota no brejinho enquanto ainda lembram do valor.",
    "Ideia pra hoje: cozinhar em dobro. O almoço de amanhã agradece, e o domingo também.",
    "Pensamento de fim de semana: o que vocês querem que esse mês deixe de lembrança?",
    "Lembrete carinhoso: guardaram os comprovantes? Dá pra anexar direto na conta, no brejinho.",
    "Os melhores planos de sexta à noite às vezes são um filme, pipoca de panela e a coberta no sofá.",
]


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
    if "--semanal" in sys.argv:
        pref = (db.get("config", {}).get("main", {}) or {}).get("lembretes") or {}
        msgs = [recado(db, today)] if pref.get("semanal", True) else []
    else:
        msgs = build(db, today)
    if "--teste" in sys.argv:  # manda só uma notificação de teste para todos os aparelhos
        msgs = [{"title": NOME, "body": "Oi, meninas! Sou eu, a Iara, a sapinha do brejinho. Daqui pra frente eu aviso vocês das contas e do dia da reunião.", "tag": "teste", "url": "./"}]
    subs = list(db.get("push", {}).values())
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
            try:
                webpush(subscription_info={"endpoint": s["endpoint"], "keys": s["keys"]}, data=json.dumps(msg, ensure_ascii=False),
                        vapid_private_key=vapid["private"], vapid_claims={"sub": vapid.get("sub") or SITE}, ttl=12 * 3600)
                ok += 1
            except WebPushException as e:
                fail += 1
                code = getattr(e.response, "status_code", "?")
                print("falhou para", s.get("quem", "?"), code, "(aparelho desativado; reative em Ajustes)" if code in (404, 410) else str(e)[:200])
    print(json.dumps({"enviados": ok, "falhas": fail}))


if __name__ == "__main__":
    main()
