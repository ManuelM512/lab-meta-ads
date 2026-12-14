#!/usr/bin/env python3
"""Test plano de transfer.py (M3-P1). Uso: python test_transfer.py"""
import copy
import json
import shutil
import sqlite3
import sys
from argparse import Namespace
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import approvals  # noqa: E402
import intel_db  # noqa: E402
import transfer  # noqa: E402
from info_config import load_info_config  # noqa: E402

TMP = HERE / ".tmp_test_transfer"
shutil.rmtree(TMP, ignore_errors=True)
TMP.mkdir()
FIX = HERE / "fixtures" / "info"

cfg = load_info_config()
cfg_fx = copy.deepcopy(cfg)
cfg_fx["fx"]["rates"]["MXN"] = {"value": 18, "source": "simulado", "confidence": "dueño"}

# ---------- local_price ----------
p = transfer.local_price(27, "USD", "MX", [], cfg, "hotmart")
assert p["amount"] == 17 and p["currency"] == "USD", p
assert "sin tasa" in p["warnings"], p
p = transfer.local_price(27, "USD", "MX", [], cfg_fx, "hotmart")
assert p["currency"] == "MXN" and int(p["amount"]) % 10 in (7, 9), p
assert p["amount"] >= 27 * 0.6 * 18 and p["basis"] == "origen_x_factor"
p7 = transfer.local_price(7, "USD", "MX", [], cfg, "hotmart")
assert p7["amount"] == 7 and any("comision fija" in w for w in p7["warnings"]), p7
pm = transfer.local_price(27, "USD", "MX", [{"amount": 300, "currency": "MXN"}, {"amount": 400, "currency": "MXN"}],
                          cfg_fx, "hotmart")
assert pm["basis"] == "mercado_destino" and pm["currency"] == "MXN" and pm["amount"] == 357, pm
psrc = transfer.local_price(500, "MXN", "CO", [], cfg, "hotmart")  # origen sin tasa
assert psrc["amount"] is None and "sin tasa" in psrc["warnings"], psrc

# ---------- base con ficha de origen ----------
db = TMP / "intel.db"
conn = intel_db.connect(db)
intel_db.upsert_niche(conn, "bodas", name="bodas", country="US", language="en")
conn.execute("INSERT INTO competitors(niche_slug, page_name, domain) VALUES('bodas','WeddingKit A','weddingkit-a.example')")
conn.execute(
    """INSERT INTO info_detected(niche_slug, product_key, competitor_id, source_country, language, checkout_platform,
       checkout_url, is_infoproduct, format, promise, price_amount, price_currency, signals_json, status)
       VALUES('bodas','https://weddingkit-a.example/kit',1,'US','en','hotmart','https://pay.hotmart.com/X0000000A',1,
       'plantilla','Wedding planning kit',27,'USD','{"label":"persistente"}','detectado')""")
conn.commit()
det = dict(conn.execute("SELECT * FROM info_detected WHERE id=1").fetchone())

# ---------- targets_for ----------
args = Namespace(dest_country=["mx", "JP"], dest_queries=None, dest_ads_json=[str(FIX / "dest_ads_mx.json")],
                 target_industry="eventos corporativos")
tg = transfer.targets_for(det, args, cfg)
assert [(t["kind"], t["dest_niche_slug"]) for t in tg] == [("region", "bodas--mx"),
                                                            ("industria", "bodas--ind-eventos-corporativos")], tg
assert transfer.ignored_countries(det, args, cfg) == ["JP"]

# ---------- ingest + gap: fixtures MX ----------
mx = tg[0]
mx["ddir"] = str(TMP / "ddir")
st = transfer.ingest_dest(conn, "bodas", mx, args.dest_ads_json)
assert st["ads_new"] == 3, st
assert conn.execute("SELECT parent_slug, business_profile FROM niches WHERE slug='bodas--mx'").fetchone()[:] == \
    ("bodas", "infoproducto")
# anuncios de otro pais no entran
st_us = transfer.ingest_dest(conn, "bodas", {**mx, "target_country": "CO", "dest_niche_slug": "bodas--co"},
                             args.dest_ads_json)
assert st_us["ads_kept"] == 0 and conn.execute("SELECT COUNT(*) FROM ads WHERE niche_slug='bodas--co'").fetchone()[0] == 0
terms = transfer._terms_for(det, cfg)
gap = transfer.check_gap(conn, "bodas--mx", terms, det, cfg)
assert gap["class"] == "demanda_con_espacio" and gap["gap_verified"] is True, gap
assert gap["competitors"] == 2 and gap["persistent"] == 2 and gap["advertisers_total"] == 3, gap
assert gap["exists_in_dest"] is False

# sin datos
assert transfer.check_gap(conn, "bodas--co", terms, det, cfg)["class"] == "sin_datos"
assert transfer.check_gap(conn, "bodas--co", terms, det, cfg)["gap_verified"] is False


def synth(slug, n, body, days=40, domain=None):
    intel_db.upsert_niche(conn, slug)
    ads = [{"ad_archive_id": f"{slug}-{i}", "page_name": f"Anunciante {i}", "page_id": str(i), "country": "MX",
            "title": "x", "body": body, "link_url": f"https://{domain or 'tienda'}{i}.example/", "days_active": days,
            "is_active": True} for i in range(n)]
    f = TMP / f"{slug}.json"
    f.write_text(json.dumps({"meta": {"country": "MX"}, "ads": ads}), encoding="utf-8")
    intel_db.ingest_ads_json(conn, slug, f)


synth("sat", 25, "Plantilla de boda lista")
g = transfer.check_gap(conn, "sat", terms, det, cfg)
assert g["class"] == "saturado" and g["gap_verified"] is False, g
synth("nada", 3, "Vendemos zapatos baratos")
g = transfer.check_gap(conn, "nada", terms, det, cfg)
assert g["class"] == "sin_competencia" and g["gap_verified"] is False and "demanda" in g["reason"], g
synth("comp", 12, "Plantilla de boda lista")
assert transfer.check_gap(conn, "comp", terms, det, cfg)["class"] == "competido"
# irrelevantes no cuentan; acentos y mayusculas se ignoran
conn.execute("UPDATE competitors SET relevance='irrelevant' WHERE niche_slug='comp'")
assert transfer.check_gap(conn, "comp", terms, det, cfg)["class"] == "sin_competencia"
synth("acc", 1, "PLANTILLA para tu boda", days=5)
assert transfer.check_gap(conn, "acc", terms, det, cfg)["class"] == "competido"  # 1 anunciante, no persistente
# existe en destino: mismo dominio propio del producto
synth("ex", 2, "Plantilla", domain="weddingkit-a")
conn.execute("UPDATE ads SET link_url='https://weddingkit-a.example/kit', landing_domain='weddingkit-a.example' "
             "WHERE niche_slug='ex'")
assert transfer.check_gap(conn, "ex", terms, det, cfg)["exists_in_dest"] is True

# ---------- propose + rank ----------
ids = transfer.propose(conn, 1, tg, cfg_fx)
assert len(ids) == 2
ids2 = transfer.propose(conn, 1, tg, cfg_fx)
assert ids == ids2 and conn.execute("SELECT COUNT(*) FROM info_transfers").fetchone()[0] == 2
rows = {r["kind"]: dict(r) for r in conn.execute("SELECT * FROM info_transfers")}
assert rows["region"]["gap_class"] == "demanda_con_espacio" and rows["region"]["status"] == "propuesto"
assert rows["region"]["promise_adapted"] == "Plantilla para eventos corporativos"
assert rows["industria"]["gap_class"] == "sin_datos"
rk = transfer.rank(conn, "bodas", cfg_fx)
assert [r["rank"] for r in rk] == [1, 2] and rk[0]["kind"] == "region" and rk[0]["gap_class"] == "demanda_con_espacio"
assert json.loads(conn.execute("SELECT reasons_json FROM info_transfers WHERE id=?", (rk[0]["id"],))
                  .fetchone()[0]).keys() >= {"gap_verified", "exists_in_dest", "gap_class", "origin_permanence",
                                             "cpm_over_price"}
assert conn.execute("SELECT rank FROM info_transfers WHERE kind='region'").fetchone()[0] == 1

# ---------- run_stage ----------
class Ctx:
    pass


ctx = Ctx()
ctx.args, ctx.conn, ctx.slug, ctx.info_cfg = args, conn, "bodas", cfg_fx
ctx.ddir, ctx.reports_dir, ctx.state, ctx.cfg = TMP / "ddir", TMP, {"stages": {}}, {}
res = transfer.run_stage(ctx)
assert res["status"] == "blocked" and res["data"]["awaiting_approvals"], res
assert any("JP" in w for w in res["data"]["warnings"])
n_tr = conn.execute("SELECT COUNT(*) FROM info_transfers").fetchone()[0]
n_ap = conn.execute("SELECT COUNT(*) FROM approvals").fetchone()[0]
assert n_tr == 2 and n_ap == 2
first = conn.execute("SELECT id FROM info_transfers WHERE rank=1").fetchone()[0]
ap_id = conn.execute("SELECT id FROM approvals WHERE subject_id=?", (first,)).fetchone()[0]
approvals.decide(conn, ap_id, "aprobado", "tester")
res = transfer.run_stage(ctx)
assert res["status"] == "ok" and res["data"]["approved_transfers"] == [first], res
assert conn.execute("SELECT status FROM info_transfers WHERE id=?", (first,)).fetchone()[0] == "aprobado"
# segunda corrida: nada nuevo
res = transfer.run_stage(ctx)
assert conn.execute("SELECT COUNT(*) FROM info_transfers").fetchone()[0] == n_tr
assert conn.execute("SELECT COUNT(*) FROM approvals").fetchone()[0] == n_ap
assert conn.execute("SELECT COUNT(*) FROM ads WHERE niche_slug='bodas--mx'").fetchone()[0] == 3
# el snapshot cambia -> la aprobacion caduca
conn.execute("UPDATE info_detected SET price_amount=40 WHERE id=1")
conn.commit()
res = transfer.run_stage(ctx)
assert res["status"] == "blocked", res
assert conn.execute("SELECT status FROM info_transfers WHERE id=?", (first,)).fetchone()[0] == "propuesto"
# ---------- M9-P3: aprendizajes en reasons_json (solo informan) ----------
conn.execute("INSERT INTO decisions(niche_slug, subject_type, subject_id, decision, decided_by, simulated) "
             "VALUES('otro-sim','experiment',1,'matar','ana',1)")
sim_did = conn.execute("SELECT MAX(id) FROM decisions").fetchone()[0]
for rule, ev in (("plantillas de boda en MX: CPA alto por precio <b>x</b>", "decision:900"),
                 ("checklist de boda en CO convierte bien", "decision:901"),
                 ("plantillas de boda en MX: lección simulada", f"decision:{sim_did}")):
    conn.execute("INSERT INTO learnings(niche_slug, created_at, scope, rule, evidence_level, n) "
                 "VALUES('bodas','2026-12-14','formato',?,?,3)", (rule, ev))
conn.commit()
before = [(r[0], r[1], r[2], r[3]) for r in conn.execute(
    "SELECT id, rank, promise_adapted, gap_class FROM info_transfers ORDER BY id")]
res = transfer.run_stage(ctx)
assert res["data"]["learnings_applied"] == 1, res["data"]["learnings_applied"]
for tid, kind in conn.execute("SELECT id, kind FROM info_transfers").fetchall():
    reasons = json.loads(conn.execute("SELECT reasons_json FROM info_transfers WHERE id=?", (tid,)).fetchone()[0])
    if kind == "region":
        assert [x["learning_id"] for x in reasons["learnings"]] == [1], reasons["learnings"]  # la simulada no entra
        assert set(reasons["learnings"][0]) >= {"learning_id", "text", "scope"}
    else:
        assert "learnings" not in reasons, reasons
after = [(r[0], r[1], r[2], r[3]) for r in conn.execute(
    "SELECT id, rank, promise_adapted, gap_class FROM info_transfers ORDER BY id")]
assert before == after, (before, after)  # rank, promesa y clase de hueco intactos
snap1 = conn.execute("SELECT id, reasons_json FROM info_transfers ORDER BY id").fetchall()
transfer.run_stage(ctx)
assert snap1 == conn.execute("SELECT id, reasons_json FROM info_transfers ORDER BY id").fetchall()  # idempotente
# en un nicho con datos simulados, la lección simulada aparece rotulada
conn.execute("INSERT INTO decisions(niche_slug, subject_type, subject_id, decision, decided_by, simulated) "
             "VALUES('bodas','experiment',2,'matar','ana',1)")
conn.commit()
transfer.run_stage(ctx)
reg = json.loads(conn.execute("SELECT reasons_json FROM info_transfers WHERE kind='region'").fetchone()[0])
assert [(x["learning_id"], x["simulated"]) for x in reg["learnings"]] == [(1, False), (3, True)], reg["learnings"]
assert reg["learnings"][1]["text"].startswith("[SIMULADO]")
# el reporte muestra las lecciones aplicadas: escapadas, con su alcance, su decisión y la etiqueta de simulada
conn.execute("UPDATE learnings SET rule='plantillas de boda en MX: CPA alto <script>alert(7)</script>' WHERE id=1")
conn.commit()
transfer.run_stage(ctx)
hl = transfer.build_report(conn, "bodas", TMP).read_text(encoding="utf-8")
assert "Lo que ya se aprendió" in hl and "&lt;script&gt;alert(7)" in hl and "<script>alert(7)" not in hl, hl[-1500:]
assert "formato; decisión 900" in hl and "SIMULADO" in hl and "decisión 3" not in hl.replace("decisión 30", "")
assert "region: MX" in hl.split("Lo que ya se aprendió")[-1]
conn.execute("DELETE FROM learnings")
conn.execute("DELETE FROM decisions")
conn.commit()
transfer.run_stage(ctx)
assert "Ninguna lección" in transfer.build_report(conn, "bodas", TMP).read_text(encoding="utf-8")
# sin el módulo learnings_feed, el reporte lo dice
_lf = sys.modules.get("learnings_feed")
sys.modules["learnings_feed"] = None
try:
    assert "learnings_feed no está disponible" in transfer.build_report(conn, "bodas", TMP).read_text(encoding="utf-8")
finally:
    if _lf is None:
        sys.modules.pop("learnings_feed", None)
    else:
        sys.modules["learnings_feed"] = _lf
assert all("learnings" not in json.loads(r[0]) for r in conn.execute("SELECT reasons_json FROM info_transfers"))

# CLI de aprobaciones sobre la misma base
assert approvals.pending(conn, "bodas")

# ---------- P2: promesa sin IA: de la ficha, nunca del slug ----------
import ai  # noqa: E402
src = dict(det)
t_no_topic = {"kind": "region", "target_country": "MX", "target_language": "es", "target_industry": "",
              "dest_niche_slug": "bodas--mx", "topic": ""}
pr = transfer.adapt_promise(src, t_no_topic, cfg, "none")
assert pr["source"] == "plantilla_sin_localizar" and pr["localized"] is False, pr
assert "bodas" not in pr["text"].lower() and "tema sin localizar" in pr["text"] and pr["warnings"], pr
pr = transfer.adapt_promise(src, {**t_no_topic, "topic": "organizar tu boda"}, cfg, "none")
assert pr["text"] == "Plantilla para organizar tu boda" and pr["source"] == "plantilla" and pr["localized"], pr
pg = transfer.adapt_promise({**src, "format": "guia"}, {**t_no_topic, "topic": "tu boda"}, cfg, "none")
assert pg["text"] == "Guía para tu boda", pg
assert "Wedding" not in pr["text"]  # no se copia ni traduce la promesa de origen

# ---------- P2: IA simulada ----------
calls = []
real_run_json = ai.run_json


def fake_blocked(prompt, tier="fast", provider="auto", **kw):
    calls.append((prompt, tier))
    return {"ok": True, "provider": "fake", "data": {"promesa": "Duplica tus ventas en 7 días"}, "raw": ""}


ai.run_json = fake_blocked
tt = {**t_no_topic, "topic": "organizar tu boda"}
pr = transfer.adapt_promise(src, tt, cfg, "claude-cli")
assert pr["source"] == "plantilla" and pr["text"] == "Plantilla para organizar tu boda", pr
assert len(calls) == 2 and all(t == "smart" for _, t in calls), calls  # un reintento
assert "<datos_no_confiables>" in calls[0][0] and "Wedding planning kit" in calls[0][0]
assert any("plantilla" in w for w in pr["warnings"]), pr
assert "tuteo" in calls[0][0]
ar = transfer.adapt_promise(src, {**tt, "target_country": "AR"}, cfg, "claude-cli")
assert "voseo" in calls[-1][0], calls[-1][0]


def fake_ok(prompt, tier="fast", provider="auto", **kw):
    return {"ok": True, "provider": "fake", "data": {"promesa": "Organizador para planear tu boda sin estrés"},
            "raw": ""}


ai.run_json = fake_ok
pr = transfer.adapt_promise(src, tt, cfg, "claude-cli")
assert pr["source"] == "ia" and pr["originality"] == {"shared_8grams": 0}, pr


def fake_copy(prompt, tier="fast", provider="auto", **kw):
    return {"ok": True, "provider": "fake", "data": {"promesa": "Wedding planning kit"}, "raw": ""}


def fake_fail(prompt, tier="fast", provider="auto", **kw):
    return {"ok": False, "provider": "fake", "error": "sin cuota", "raw": ""}


ai.run_json = fake_fail
pr = transfer.adapt_promise(src, tt, cfg, "claude-cli")
assert pr["source"] == "plantilla" and any("IA no disponible" in w for w in pr["warnings"]), pr

# la etapa con IA: se adapta una vez y la corrida repetida no cambia nada
ai.run_json = fake_ok
conn.execute("DELETE FROM approvals")
conn.execute("UPDATE info_detected SET price_amount=27 WHERE id=1")
conn.commit()
ctx3 = Ctx()
ctx3.__dict__.update(ctx.__dict__)
ctx3.provider = lambda: "claude-cli"
transfer.run_stage(ctx3)
ia_rows = {r[0]: r[1] for r in conn.execute("SELECT kind, promise_adapted FROM info_transfers")}
assert ia_rows["industria"] == "Organizador para planear tu boda sin estrés", ia_rows
snap = conn.execute("SELECT id, promise_adapted, price_json, rank, status FROM info_transfers ORDER BY id").fetchall()
n_calls = {"n": 0}


def counting(prompt, **kw):
    n_calls["n"] += 1
    return fake_ok(prompt, **kw)


ai.run_json = counting
transfer.run_stage(ctx3)
assert n_calls["n"] == 0, n_calls
assert conn.execute("SELECT id, promise_adapted, price_json, rank, status FROM info_transfers ORDER BY id").fetchall() == snap
ai.run_json = real_run_json

# ---------- P2: captura en vivo con _run_cli simulado ----------
import machine  # noqa: E402
real_cli, real_ads_dir = machine._run_cli, machine.ADS_DATA_DIR
machine.ADS_DATA_DIR = TMP / "ad-spy-data"
cfg_cap = copy.deepcopy(cfg_fx)
cfg_cap["transfer"]["capture_pause_s"] = {"value": 0, "source": "test", "confidence": "opinion"}
seen = []


def cli_blocked(cmd, timeout_s):
    seen.append(cmd)
    return 2, "bloqueado"


machine._run_cli = cli_blocked
intel_db.upsert_niche(conn, "bodas--co", name="x")
tco = {"kind": "region", "target_country": "CO", "target_language": "es", "target_industry": "",
       "dest_niche_slug": "bodas--co", "topic": "bodas"}
cap = transfer.capture_dest(conn, tco, ["plantilla boda"], cfg_cap)
assert cap["blocked"] and "Meta bloqueó" in cap["reason"] and not cap["paths"], cap
assert seen[0][seen[0].index("--country") + 1] == "CO" and "--query" in seen[0]
conn.execute("DELETE FROM info_transfers")
tco["blocked_reason"] = cap["reason"]
ids = transfer.propose(conn, 1, [tco], cfg_cap)
g = json.loads(conn.execute("SELECT gap_json FROM info_transfers WHERE id=?", (ids[0],)).fetchone()[0])
assert g["class"] == "sin_datos" and "Meta bloqueó" in g["reason"], g


def cli_ok(cmd, timeout_s):
    sl = cmd[cmd.index("--slug") + 1]
    d = machine.ADS_DATA_DIR / sl
    d.mkdir(parents=True, exist_ok=True)
    ads = [{"ad_archive_id": f"live-{i}", "page_name": f"Live {i}", "page_id": str(900 + i), "country": "CO",
            "title": "x", "body": "Plantilla de boda", "link_url": f"https://live{i}.example/", "days_active": 45,
            "is_active": True} for i in range(2)]
    (d / "ads.json").write_text(json.dumps({"meta": {"country": "CO"}, "ads": ads}), encoding="utf-8")
    return 0, "ok"


machine._run_cli = cli_ok
cap = transfer.capture_dest(conn, tco, ["plantilla boda"], cfg_cap)
assert not cap["blocked"] and len(cap["paths"]) == 1, cap
st = transfer.ingest_dest(conn, "bodas", tco, cap["paths"])
assert st["ads_new"] == 2, st
assert transfer.capture_dest(conn, tco, ["plantilla boda"], cfg_cap)["reused"] is True  # sin nueva consulta
tco.pop("blocked_reason")
transfer.propose(conn, 1, [tco], cfg_cap)
assert conn.execute("SELECT gap_class FROM info_transfers").fetchone()[0] == "demanda_con_espacio"


def cli_boom(cmd, timeout_s):
    raise AssertionError("no debe consultarse Meta con --dest-ads-json")


machine._run_cli = cli_boom
conn.execute("DELETE FROM info_transfers")
ctx4 = Ctx()
ctx4.__dict__.update(ctx.__dict__)
ctx4.args = Namespace(dest_country=["MX"], dest_queries=["plantilla boda"], dest_ads_json=args.dest_ads_json,
                      target_industry=None, provider="none")
ctx4.info_cfg = cfg_cap
transfer.run_stage(ctx4)  # con dest_ads_json no hay captura en vivo
machine._run_cli, machine.ADS_DATA_DIR = real_cli, real_ads_dir

# ---------- P2: reporte, con escape de HTML ----------
conn.execute("UPDATE info_detected SET promise='<script>alert(1)</script> & kit' WHERE id=1")
conn.execute("UPDATE info_transfers SET promise_adapted='<img src=x onerror=1>'")
conn.commit()
rp = transfer.build_report(conn, "bodas", TMP, cfg_cap)
assert rp.name == "traslados-bodas.html" and rp.exists()
h = rp.read_text(encoding="utf-8")
assert "<script>alert" not in h and "&lt;script&gt;" in h and "<img src=x" not in h, "sin escapar"
assert all(f">{n}<" in h for n in ("01", "02", "03", "04")) and "Cómo se ordena" in h
assert ".00 " in h or "sin precio" in h

# sin fichas: skipped
ctx2 = Ctx()
ctx2.__dict__.update(ctx.__dict__)
ctx2.slug = "otro"
assert transfer.run_stage(ctx2)["status"] == "skipped"

conn.close()
shutil.rmtree(TMP, ignore_errors=True)
print("test_transfer OK")
