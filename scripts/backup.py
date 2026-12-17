#!/usr/bin/env python3
"""Backup mensal do orçamento: lê a tabela `docs` do Supabase e gera um .xlsx.

Uso: python3 scripts/backup.py SAIDA.xlsx
A chave secreta do Supabase é injetada pelo proxy do ambiente na requisição (header apikey);
este script não guarda nem lê nenhuma chave.
"""
import json, subprocess, sys, datetime
from collections import defaultdict
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

URL = "https://zvkmikwfktjbwbboeszp.supabase.co/rest/v1/docs?select=path,col,data&limit=10000"
MES = ["JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ"]
BRL = '"R$" #,##0.00'
BOLD = Font(bold=True)
HEAD = PatternFill("solid", fgColor="EFE4D3")


def fetch():
    out = subprocess.run(["curl", "-sS", "--fail-with-body", "--max-time", "60", URL], capture_output=True, text=True)
    if out.returncode != 0:
        sys.exit("Falha ao ler o Supabase: " + (out.stdout or out.stderr)[:400])
    rows = json.loads(out.stdout)
    db = defaultdict(dict)
    for r in rows:
        db[r["col"]][r["path"].split("/", 1)[1]] = r["data"]
    return db


def n(v):
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def label(mid):
    y, m = mid.split("-")
    return f"{MES[int(m) - 1]}.{y[2:]}"


def main(dest):
    db = fetch()
    cfg = db.get("config", {}).get("main", {}) or {}
    prov_total = sum(n(i.get("ano")) / 12 for i in cfg.get("provisao", []) if "provisionar" in str(i.get("sit", "")).lower())

    def pessoa(nome):
        for p in cfg.get("pessoais", []):
            if p.get("nome") == nome:
                return sum(n(i.get("valor")) for i in p.get("items", []))
        return 0.0

    def bill_val(b):
        link = b.get("link")
        if link and b.get("auto") is not False:
            if link == "provisao":
                return prov_total
            if link.startswith("pessoais:"):
                return pessoa(link[9:])
        return n(b.get("valor"))

    def item(b):
        s = b.get("item", "")
        if b.get("rec") == "parcelado" and b.get("parc"):
            s += f" ({b['parc']}/{b.get('parcTotal')})"
        return s

    months = sorted(db.get("months", {}))
    bills = [b for b in db.get("bills", {}).values() if not b.get("skip")]
    dist = list(db.get("dist", {}).values())

    wb = Workbook()
    res = wb.active
    res.title = "Resumo"
    res.append(["Mês", "Renda", "Despesas", "% da renda", "Futuro planejado", "Hoje planejado", "Sem destino", "Realizado transferido", "Contas pagas"])
    for c in res[1]:
        c.font, c.fill = BOLD, HEAD

    for mid in months:
        m = db["months"][mid]
        inc = m.get("income", [])
        renda = sum(n(i.get("valor")) for i in inc)
        mb = [b for b in bills if b.get("month") == mid]
        md = sorted([d for d in dist if d.get("month") == mid], key=lambda d: n(d.get("ord")))
        desp = sum(bill_val(b) for b in mb)
        fut = sum(n(d.get("plan")) for d in md if d.get("grupo") == "Futuro")
        hoje = sum(n(d.get("plan")) for d in md if d.get("grupo") == "Hoje")
        real = sum(n(d.get("real")) for d in md)
        pagas = sum(1 for b in mb if b.get("pago"))
        res.append([label(mid), renda, desp, desp / renda if renda else 0, fut, hoje, renda - desp - fut - hoje, real, f"{pagas}/{len(mb)}"])

        ws = wb.create_sheet(label(mid))
        ws.append(["RENDA"]); ws.append(["Quem", "Observação", "Valor"])
        for i in inc:
            ws.append([i.get("quem"), i.get("obs"), n(i.get("valor"))])
        ws.append(["Total", "", renda]); ws.append([])
        ws.append(["DESPESAS"]); ws.append(["Categoria", "Item", "Valor", "Vencimento", "Como paga", "Tipo", "Recorrência", "Pago?"])
        for b in sorted(mb, key=lambda b: (b.get("cat", ""), b.get("item", ""))):
            ws.append([b.get("cat"), item(b), bill_val(b), f"Dia {int(b['dia']):02d}" if b.get("dia") else "", b.get("como"), b.get("tipo"), b.get("rec", "recorrente"), "Sim" if b.get("pago") else "Não"])
        ws.append(["Total", "", desp]); ws.append([])
        ws.append(["POR CATEGORIA"]); ws.append(["Categoria", "Valor", "% da renda"])
        cats = defaultdict(float)
        for b in mb:
            cats[b.get("cat") or "A classificar"] += bill_val(b)
        pct_rows = []
        for k, v in sorted(cats.items(), key=lambda kv: -kv[1]):
            ws.append([k, v, v / renda if renda else 0]); pct_rows.append(ws.max_row)
        ws.append([])
        ws.append(["DESTINOS DO SALDO"]); ws.append(["Grupo", "Destino", "Planejado", "Realizado", "Falta"])
        for d in md:
            ws.append([d.get("grupo"), d.get("destino"), n(d.get("plan")), n(d.get("real")), n(d.get("plan")) - n(d.get("real"))])
        ws.append([])
        ws.append(["A CONFERIR"]); ws.append(["Item", "Observação", "Valor", "Status"])
        for c in m.get("check", []):
            ws.append([c.get("item"), c.get("obs"), n(c.get("valor")), c.get("status")])
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, float):
                    c.number_format = BRL
                if isinstance(c.value, str) and c.value.isupper() and c.column == 1:
                    c.font = BOLD
        for r in pct_rows:
            ws.cell(row=r, column=3).number_format = "0.0%"
        ws.column_dimensions["A"].width = 24; ws.column_dimensions["B"].width = 30

    for row in res.iter_rows(min_row=2):
        for c in row[1:8]:
            c.number_format = BRL
        row[3].number_format = "0.0%"

    cx = wb.create_sheet("Caixinha")
    cx.append(["Data", "Pote", "Tipo", "Valor", "Observação"])
    saldo = defaultdict(float)
    for e in sorted(db.get("caixa", {}).values(), key=lambda e: e.get("data", "")):
        d = e.get("data", "")
        cx.append([f"{d[8:10]}/{d[5:7]}/{d[:4]}" if len(d) >= 10 else d, e.get("pote"), e.get("tipo"), n(e.get("valor")), e.get("obs")])
        saldo[e.get("pote")] += n(e.get("valor"))
    cx.append([]); cx.append(["Pote", "Saldo", "Meta", "% da meta"])
    for p in cfg.get("potes", []):
        s, mt = saldo.get(p["pote"], 0.0), n(p.get("meta"))
        cx.append([p["pote"], s, mt or None, s / mt if mt else None])
    cx.append(["Total", sum(saldo.values()), n(cfg.get("metaTotal")) or None])

    ca = wb.create_sheet("Casa Dengo")
    ca.append(["Data", "Etapa", "Item", "Fornecedor", "Valor", "Pago?", "De onde saiu"])
    for r in db.get("casa", {}).values():
        ca.append([r.get("data") or r.get("mes"), r.get("etapa"), r.get("item"), r.get("forn"), n(r.get("valor")), "Sim" if r.get("pago") else "Não", r.get("origem")])

    cp = wb.create_sheet("Compras")
    cp.append(["Mês", "Item", "Onde", "Comprado?"])
    for c in sorted(db.get("compras", {}).values(), key=lambda c: (c.get("month", ""), c.get("onde", ""), c.get("item", ""))):
        cp.append([label(c["month"]) if c.get("month") else "", c.get("item"), c.get("onde"), "Sim" if c.get("done") else "Não"])

    pl = wb.create_sheet("Planejamentos")
    pl.append(["Planejamento", "Tipo", "Começa", "Termina", "Observação", "Checklist", "Reservas", "Anotações"])
    for p in sorted(db.get("planos", {}).values(), key=lambda p: p.get("inicio") or "9"):
        tk = p.get("tarefas") or []
        pl.append([p.get("nome"), p.get("tipo"), p.get("inicio"), p.get("fim"), p.get("nota"),
                   "; ".join(("[x] " if t.get("ok") else "[ ] ") + str(t.get("t", "")) for t in tk),
                   "; ".join(" · ".join(str(x) for x in (r.get("t"), r.get("info"), r.get("link")) if x) for r in (p.get("reservas") or [])),
                   p.get("notas")])

    for ws in (cx, ca):
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, float):
                    c.number_format = BRL
    wb.save(dest)
    last = months[-1] if months else None
    print(json.dumps({"arquivo": dest, "meses": [label(x) for x in months], "ultimo_mes": label(last) if last else None,
                      "caixinha": round(sum(saldo.values()), 2), "gerado_em": datetime.datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "backup.xlsx")
