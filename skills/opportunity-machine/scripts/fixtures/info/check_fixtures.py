"""Comprueba los fixtures sinteticos de fixtures/info/ contra las cifras fijadas en la especificacion M10-P0.

Uso: python -I check_fixtures.py
"""
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parent


def load(rel):
    return json.loads((BASE / rel).read_text(encoding="utf-8"))


# ---------- source_ads.json ----------
src = load("source_ads.json")
assert src["meta"]["country"] == "US" and src["meta"]["language"] == "en"
ads = src["ads"]
assert len(ads) == 12, f"source_ads: {len(ads)} anuncios, se esperaban 12"
pages = Counter(a["page_name"] for a in ads)
assert len(pages) == 5, f"source_ads: {len(pages)} anunciantes, se esperaban 5"
assert pages == Counter({"WeddingKit A": 4, "PlannerCo": 3, "SaaS PlanIt": 2, "Lumen Desk Co": 2, "Gardenly Tools": 1}), pages

wk = [a for a in ads if a["page_name"] == "WeddingKit A"]
assert len(wk) == 4
assert all(45 <= a["days_active"] <= 120 for a in wk)
assert all(a["copy_variant_count"] >= 3 and a["duplicate_count"] >= 3 for a in wk)
assert all(a["link_url"] == "https://weddingkit-a.example/kit" for a in wk)
assert sum(1 for a in wk if a["eu_total_reach"] == 10000) == 1

pc = [a for a in ads if a["page_name"] == "PlannerCo"]
assert len(pc) == 3 and all(a["days_active"] == 60 for a in pc)
assert all(a["link_url"] == "https://plannerco.example/wedding" for a in pc)

sa = [a for a in ads if a["page_name"] == "SaaS PlanIt"]
assert len(sa) == 2
assert all(a["link_url"] == "https://planit-saas.example/pricing" for a in sa)
assert all("onth" in a["body"] for a in sa), "SaaS PlanIt debe mencionar suscripcion mensual"

for a in ads:
    for key in ["ad_archive_id", "page_name", "body", "title", "link_url", "days_active",
                "copy_variant_count", "duplicate_count", "data_quality"]:
        assert key in a, f"{a['ad_archive_id']} sin campo {key}"

# ---------- dest_ads_mx.json ----------
mx = load("dest_ads_mx.json")
assert mx["meta"]["country"] == "MX" and mx["meta"]["language"] == "es"
mx_ads = mx["ads"]
assert len({a["page_name"] for a in mx_ads}) == 3, "dest_ads_mx: se esperaban 3 anunciantes"
by_days = {a["days_active"]: a for a in mx_ads}
assert "plantilla" in by_days[35]["body"].lower() + by_days[35]["title"].lower()
assert "organizador de boda" in by_days[70]["body"].lower()
assert 5 in by_days

# ---------- insights ----------
acc = load("insights/account.json")
assert acc == {"id": "act_000000001", "name": "Cuenta simulada", "currency": "MXN",
               "timezone_name": "America/Mexico_City", "account_status": 1}, acc

p1 = load("insights/insights_p1.json")
p2 = load("insights/insights_p2.json")
assert p1["paging"]["next"] == "insights_p2.json"
assert "next" not in p2.get("paging", {})
assert len(p1["data"]) == 16, f"p1: {len(p1['data'])} filas, se esperaban 16"
assert len(p2["data"]) == 12, f"p2: {len(p2['data'])} filas, se esperaban 12"
rows = p1["data"] + p2["data"]
assert len(rows) == 28
assert p1["data"][0]["date_start"] == "2026-12-01" and p1["data"][-1]["date_start"] == "2026-12-04"
assert p2["data"][0]["date_start"] == "2026-12-05" and p2["data"][-1]["date_start"] == "2026-12-07"

purchases = defaultdict(int)
for r in rows:
    for field in ["ad_id", "ad_name", "adset_id", "campaign_id", "date_start", "date_stop", "spend",
                  "impressions", "reach", "frequency", "inline_link_clicks", "actions"]:
        assert field in r, f"fila sin {field}"
    assert isinstance(r["spend"], str) and isinstance(r["impressions"], str)
    types = {x["action_type"]: int(x["value"]) for x in r["actions"]}
    assert types["link_click"] == r["inline_link_clicks"]
    purchases[r["ad_name"]] += types["offsite_conversion.fb_pixel_purchase"]

assert purchases["Kit boda [A1]"] == 0
assert purchases["Kit boda [A2]"] == 10, purchases
assert purchases["Kit boda [A3]"] == 0
assert purchases["Kit boda [A4]"] == 4, purchases
assert len(purchases) == 4

# ---------- landings ----------
ld = BASE / "landings"
kit_a = (ld / "kit_a.html").read_text(encoding="utf-8")
kit_b = (ld / "kit_b.html").read_text(encoding="utf-8")
saas = (ld / "saas.html").read_text(encoding="utf-8")
assert "The Complete Wedding Planning Kit" in kit_a
assert "USD 27" in kit_a
assert '<a href="https://pay.hotmart.com/X0000000A?off=demo1">' in kit_a
assert "30-day money-back guarantee" in kit_a
assert "Seating chart templates USD 9" in kit_a
assert "What's inside" in kit_a
assert len(re.findall(r"<li>", kit_a.split("What's inside", 1)[1].split("</ul>", 1)[0])) == 6
assert "USD 19" in kit_b and "plannerco.gumroad.com/l/wedding" in kit_b
assert "guarantee" not in kit_b.lower()
assert "$12/month" in saas and "free trial" in saas.lower()
assert "pay.hotmart.com" in kit_a
landing_map = load("landings/map.json")
for link, fname in landing_map.items():
    assert (ld / fname).is_file(), f"map.json apunta a {fname} inexistente"

# ---------- privacidad: ningun @ fuera de @example ----------
for path in BASE.rglob("*"):
    if path.suffix in {".json", ".html"}:
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r"@", text):
            assert text[m.end():m.end() + 7] == "example", f"'@' no permitido en {path.name}"

print("check_fixtures: OK")
print(f"  source_ads: {len(ads)} anuncios, {len(pages)} anunciantes")
print(f"  dest_ads_mx: {len(mx_ads)} anuncios")
print(f"  insights: p1={len(p1['data'])} p2={len(p2['data'])} filas, compras por anuncio={dict(sorted(purchases.items()))}")
