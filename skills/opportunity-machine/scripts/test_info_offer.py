#!/usr/bin/env python3
"""Tests de info_offer (script plano con assert). Sin red. DB temporal en .tmp_test_info_offer."""
import copy
import json
import shutil
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ai  # noqa: E402
import approvals  # noqa: E402
import info_offer as io_  # noqa: E402
import intel_db  # noqa: E402
from info_config import load_info_config  # noqa: E402

TMP = HERE / ".tmp_test_info_offer"


def raises(exc, fn, *a, **k) -> None:
    try:
        fn(*a, **k)
    except exc:
        return
    raise AssertionError(f"no lanzo {exc.__name__}")


def cfg_with(base, **over):
    c = copy.deepcopy(base)
    for k, v in over.items():
        c["offer"][k]["value"] = v
    return c


def seed(conn, country="UY", price=17.0, currency="USD", bump=True, signed=True, name="Guia de agenda para estudios de yoga"):
    conn.execute("INSERT INTO info_detected(niche_slug, product_key, promise) VALUES('n', ?, 'Llena tu agenda de clases ya')",
                 (f"k{country}{price}{bump}",))
    did = conn.execute("SELECT max(id) FROM info_detected").fetchone()[0]
    conn.execute("INSERT INTO info_transfers(detected_id, kind, target_country, target_industry, price_amount, price_currency) "
                 "VALUES(?,?,?,?,?,?)", (did, "region", country, "", price, currency))
    tid = conn.execute("SELECT max(id) FROM info_transfers").fetchone()[0]
    conn.execute("INSERT INTO info_products(transfer_id, niche_slug, name, language, locale, lifecycle) VALUES(?,?,?,?,?,?)",
                 (tid, "n", name, "es", f"es-{country}", "listo"))
    pid = conn.execute("SELECT max(id) FROM info_products").fetchone()[0]
    files = [{"path": "guia.html", "kind": "guia"}] + ([{"path": "bump/x.html", "kind": "bump"}] if bump else [])
    conn.execute("INSERT INTO info_product_versions(product_id, version, outline_json, files_json, status) VALUES(?,?,?,?,?)",
                 (pid, 1, json.dumps({"title": name, "sections": [{"title": "Paso 1"}], "bump": {"title": "Checklist extra"}}),
                  json.dumps(files), "firmado" if signed else "listo_para_firma"))
    vid = conn.execute("SELECT max(id) FROM info_product_versions").fetchone()[0]
    conn.execute("UPDATE info_products SET current_version_id=? WHERE id=?", (vid, pid))
    conn.commit()
    return pid


# --------------------------------------------------------------------------- titulares, tildes

_DANGLING = {"para", "de", "del", "la", "el", "los", "las", "tu", "y", "con", "en", "a", "un", "una", "al", "por", "o"}


def headline_tests() -> None:
    """Un texto nunca se corta en medio de la frase: se elige otra variante o la pieza queda bloqueada con el motivo."""
    base = load_info_config()
    cfg = cfg_with(base, guarantee_days_default=30)
    hmax = 27
    prod = {"name": "Plantilla para organizar tu boda", "locale": "es-MX", "language": "es"}
    copies = io_.make_copies({"guarantee_days": 30, "country": "MX"}, prod, cfg, "none")
    assert [c["angle"] for c in copies] == ["dolor", "resultado", "mecanismo"], copies
    topic = "organizar tu boda"
    allowed = {"Menos caos: " + prod["name"], "Menos caos: " + topic, "Sin caos: " + topic, "Menos caos, más orden",
               "Plan claro: " + prod["name"], "Plan claro: " + topic, "Un plan claro y listo",
               "Paso a paso: " + prod["name"], "Paso a paso: " + topic, "Paso a paso, sin enredos"}
    for c in copies:
        assert not c["blocked"] and len(c["headline"]) <= hmax, c
        assert c["headline"] in allowed, c["headline"]                      # una variante entera de la plantilla
        assert c["headline"].split()[-1].lower() not in _DANGLING, c["headline"]
        assert c["primary"].endswith("."), c["primary"]                      # termina una oracion completa
        assert "Plantilla para" != c["headline"][-14:], c["headline"]
    # el dolor: con el nombre (32) no entra; con el tema entra
    assert copies[0]["headline"] == "Sin caos: organizar tu boda", copies[0]["headline"]
    assert not any("Plantilla para" == c["headline"].split(": ")[-1] for c in copies)

    # nombre larguisimo: variante sin nombre ni tema, nunca cortada; el principal tambien sin cortar
    long_name = "Método completo para ordenar la agenda de tu estudio de yoga y pilates en toda la ciudad con clientes nuevos"
    for c in io_.make_copies({"guarantee_days": 30, "country": "MX"}, dict(prod, name=long_name), cfg, "none"):
        assert not c["blocked"] and len(c["headline"]) <= hmax and c["headline"] in allowed, c
        assert len(c["primary"]) <= 150 and c["primary"].endswith("."), c["primary"]

    # ninguna variante entra: la pieza queda bloqueada con el motivo, el texto no se corta
    tiny = copy.deepcopy(cfg)
    tiny["offer"]["ad_headline_max"]["value"] = 10
    for c in io_.make_copies({"guarantee_days": 30, "country": "MX"}, prod, tiny, "none"):
        assert c["blocked"] is True and "longitud" in c["rules"], c
        assert any("titular" in w and "10" in w for w in c["warnings"]), c["warnings"]
        assert c["headline"] in allowed, c["headline"]                      # sin recortar

    # idioma ingles: plantillas propias
    en = io_.make_copies({"guarantee_days": 30, "country": "US"},
                         {"name": "Template for planning your wedding", "locale": "en-US", "language": "en"}, cfg, "none")
    assert en and all(len(c["headline"]) <= hmax and not c["blocked"] and c["primary"].endswith(".") for c in en), en

    # con IA: un titular que no entra no se corta (bloquea) y el principal pierde oraciones enteras
    real = ai.run_json
    long_head = "Organiza toda tu boda con una sola plantilla clara"
    two = "Primero una oracion completa y util para quien organiza su boda con calma. " \
          "Despues otra oracion mas larga que ya no cabe en el limite de ciento cincuenta caracteres del texto principal."
    ai.run_json = lambda *a, **k: {"ok": True, "provider": "x", "raw": "", "data": {"copies": [
        {"angle": g, "primary": two, "headline": long_head, "description": "Reembolso completo dentro de 30 días."}
        for g in ("dolor", "resultado", "mecanismo")]}}
    try:
        got = io_.make_copies({"guarantee_days": 30, "country": "MX"}, prod, cfg, "x")
    finally:
        ai.run_json = real
    for c in got:
        assert c["headline"] == long_head and c["blocked"] is True and "longitud" in c["rules"], c
        assert c["primary"] == two.split(". ")[0] + "." and len(c["primary"]) <= 150, c["primary"]
        assert any("no entra en 27" in w for w in c["warnings"]), c["warnings"]


def accents_tests() -> None:
    """Los textos de plantilla de oferta, anuncios, pagina e imagenes van en espanol con ortografia completa."""
    import ast
    import re

    import ad_images
    import info_kit
    import product_build

    def strings(o):
        if isinstance(o, str):
            yield o
        elif isinstance(o, dict):
            for k, v in o.items():
                if k not in ("voseo", "tuteo"):
                    yield from strings(v)
                else:
                    yield from (x for x in strings(v))
        elif isinstance(o, (list, tuple)):
            for v in o:
                yield from strings(v)

    pools = {"info_offer._T": list(strings(io_._T["es"])), "info_kit._L": list(strings(info_kit._L["es"])),
             "product_build._MODULES": list(strings(product_build._MODULES["es"])) + list(strings(product_build._OBJ["es"]))
             + list(strings(product_build._L10N["es"])),
             "config offer.angles": list(strings(load_info_config()["offer"]["angles"]["value"]))}
    tree = ast.parse((HERE / "ad_images.py").read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "render_html")
    pools["ad_images.render_html"] = [n.value for n in ast.walk(fn) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                                      and re.search(r"[A-Za-z]{4}", n.value) and "<" not in n.value and "{" not in n.value]
    assert all(len(v) >= 3 for v in pools.values()), {k: len(v) for k, v in pools.items()}
    bare = re.compile(r"\b(?:\w+cion|\w+ciones|mas|tambien|facil|rapido|guia|guias|practica|practico|metodo|pagina|dias|seccion|"
                      r"ademas|despues|numero|unico|tendras|podras|aqui|asi)\b|[¿]\s*(?:como|que|cual|cuanto|donde)\b", re.I)
    bad = [(pool, t) for pool, texts in pools.items() for t in texts if bare.search(re.sub(r"\{[^}]*\}", " ", t))]
    assert not bad, f"texto de venta sin tilde: {bad}"
    # el detector detecta: una plantilla mala no pasa
    assert bare.search("Menos improvisacion y mas orden") and bare.search("¿Como recibo el material?")
    assert not bare.search("Menos improvisación y más orden") and not bare.search("¿Cómo recibo el material?")
    # y el texto generado del ciclo de una oferta real sale con tildes
    prod = {"name": "Plantilla para organizar tu boda", "locale": "es-MX", "language": "es"}
    for c in io_.make_copies({"guarantee_days": 30, "country": "MX"}, prod, load_info_config(), "none"):
        assert not bare.search(" ".join(str(v) for v in c.values() if isinstance(v, str))), c


def main() -> None:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    try:
        base = load_info_config()
        cfg7 = cfg_with(base, guarantee_days_default=7)
        # garantia
        assert io_.guarantee_days("UY", "hotmart", cfg7) == 15
        assert io_.guarantee_days("UY", "gumroad", cfg7) == 30
        assert io_.guarantee_days("UY", "hotmart", base) == 30
        assert io_.guarantee_days("ES", "hotmart", cfg7) == 7  # null: solo el defecto
        raises(ValueError, io_.guarantee_days, "UY", "hotmart", cfg_with(base, platform_guarantee_options={"hotmart": [7]}))
        raises(ValueError, io_.guarantee_days, "UY", "otra", base)

        conn = intel_db.connect(TMP / "intel.db")
        try:
            pid = seed(conn)
            oid = io_.build_offer(conn, pid, cfg7)
            o = dict(conn.execute("SELECT * FROM info_offers WHERE id=?", (oid,)).fetchone())
            assert o["guarantee_days"] == 15 and o["price"] == 17.0 and o["platform"] == "hotmart"
            assert 1.7 <= o["bump_price"] <= 6.8, o["bump_price"]
            oj = json.loads(o["offer_json"])
            assert "economics" in oj and ("net_per_order" in oj["economics"] or "error" in oj["economics"])
            assert io_.build_offer(conn, pid, cfg7) == oid  # idempotente

            assets = [dict(r) for r in conn.execute("SELECT * FROM info_assets WHERE offer_id=?", (oid,))]
            assert len(assets) == 3 and all(a["asset_code"] == f"A{a['id']}" for a in assets)
            for a in assets:
                t = json.loads(a["text_json"])
                assert len(t["headline"]) <= 27, t["headline"]
                assert 50 <= len(t["primary"]) <= 150, t["primary"]
            claims = [dict(r) for r in conn.execute("SELECT * FROM info_claims WHERE offer_id=?", (oid,))]
            kinds = {c["kind"] for c in claims}
            assert {"promesa", "garantia"} <= kinds
            assert any("15" in c["text"] for c in claims if c["kind"] == "garantia")
            pend = approvals.pending(conn)
            assert len(pend) == len(claims) + len(assets)
            assert {p["gate"] for p in pend} == {"aprobar_promesa", "aprobar_pieza"}

            # sin bump
            pid_nb = seed(conn, country="BR", price=30.0, currency="USD", bump=False)
            o_nb = io_.build_offer(conn, pid_nb, cfg7)
            r = dict(conn.execute("SELECT * FROM info_offers WHERE id=?", (o_nb,)).fetchone())
            assert r["bump_price"] is None and any("sin bump" in w for w in json.loads(r["offer_json"])["warnings"])
            # version sin firmar
            pid_un = seed(conn, country="CL", signed=False)
            raises(ValueError, io_.build_offer, conn, pid_un, cfg7)
            conn.execute("UPDATE info_products SET lifecycle='en_creacion' WHERE id=?", (pid_un,))
            conn.commit()

            # etapa: bloqueada con pendientes, ok tras aprobar todo
            ctx = types.SimpleNamespace(conn=conn, info_cfg=cfg7, slug="n", ddir=TMP, reports_dir=TMP / "rep",
                                        provider=lambda: "none", args=None)
            res = io_.run_stage(ctx)
            assert res["status"] == "blocked" and res["data"]["awaiting_approvals"], res
            n_claims = conn.execute("SELECT count(*) FROM info_claims").fetchone()[0]
            n_assets = conn.execute("SELECT count(*) FROM info_assets").fetchone()[0]
            for p in approvals.pending(conn):
                approvals.decide(conn, p["id"], "aprobado", "dueno")
            res = io_.run_stage(ctx)
            assert res["status"] == "ok" and res["data"]["approved_copies"] >= 1, res
            res2 = io_.run_stage(ctx)
            assert res2["status"] == "ok"
            assert conn.execute("SELECT count(*) FROM info_claims").fetchone()[0] == n_claims  # sin duplicar
            assert conn.execute("SELECT count(*) FROM info_assets").fetchone()[0] == n_assets
            assert conn.execute("SELECT count(*) FROM info_offers").fetchone()[0] == 2

            # claims_from
            cl = io_.claims_from([("headline", "Plan claro"), ("primary", "Una guia util. Incluye 12 plantillas. Cuesta $17."),
                                  ("description", "Reembolso completo dentro de 15 dias.")])
            got = {(c["kind"], c["text"]) for c in cl}
            assert ("promesa", "Plan claro") in got and ("promesa", "Una guia util.") in got
            assert ("cifra", "Incluye 12 plantillas.") in got and ("garantia", "Reembolso completo dentro de 15 dias.") in got
            assert not any("$17" in c["text"] for c in cl)

            # texto con resultado y plazo: nunca aprobable
            pid_bad = seed(conn, country="AR", price=20.0)
            real = ai.run_json
            bad = "duplicá tus ventas en 7 días"
            ai.run_json = lambda *a, **k: {"ok": True, "provider": "x", "raw": "", "data": {
                "copies": [{"angle": g, "primary": bad + " con esta guia practica para tu negocio", "headline": bad[:27],
                            "description": "Reembolso completo dentro de 30 dias."} for g in ("dolor", "resultado", "mecanismo")],
                "primary": bad, "headline": bad, "description": "Reembolso completo dentro de 30 dias."}}
            try:
                bo = io_.build_offer(conn, pid_bad, cfg7, provider="x")
            finally:
                ai.run_json = real
            ba = [dict(r) for r in conn.execute("SELECT * FROM info_assets WHERE offer_id=?", (bo,))]
            assert ba and all(a["status"] == "bloqueada_lint" for a in ba)
            assert not [p for p in approvals.pending(conn) if p["subject_type"] == "asset"
                        and p["subject_id"] in [a["id"] for a in ba]]
            assert conn.execute("SELECT count(*) FROM info_claims WHERE offer_id=?", (bo,)).fetchone()[0] == 0

            # make_copies sin IA: ninguna plantilla bloqueada, titulares cortos aun con nombre largo
            for c in io_.make_copies({"guarantee_days": 15, "country": "AR"},
                                     {"name": "Metodo completo para ordenar la agenda de tu estudio de yoga y pilates", "locale": "es-AR"},
                                     cfg7, "none"):
                assert len(c["headline"]) <= 27 and len(c["primary"]) <= 150 and not c["blocked"]

            # checkout y mapa
            raises(ValueError, io_.set_checkout, conn, oid, "javascript:alert(1)", "ana")
            raises(ValueError, io_.set_checkout, conn, oid, "https://pay.hotmart.com/X1", "maquina")
            io_.set_checkout(conn, oid, "https://pay.hotmart.com/X1", "ana")
            assert conn.execute("SELECT checkout_url FROM info_offers WHERE id=?", (oid,)).fetchone()[0].endswith("X1")
            io_.map_platform_product(conn, oid, "hotmart", "P1", "principal")
            io_.map_platform_product(conn, oid, "hotmart", "P2", "bump")
            raises(ValueError, io_.map_platform_product, conn, oid, "hotmart", "P3", "otro")
            assert conn.execute("SELECT role FROM platform_products WHERE external_product_id='P2'").fetchone()[0] == "bump"

            # estados de la oferta: borrador -> lista -> borrador -> lista -> en_test
            pid_s = seed(conn, country="MX", price=27.0, currency="USD", name="Plantilla para organizar tu boda")
            so = io_.build_offer(conn, pid_s, base)

            def status() -> str:
                return conn.execute("SELECT status FROM info_offers WHERE id=?", (so,)).fetchone()[0]
            assert status() == "borrador" and io_.refresh_status(conn, so) == "borrador"  # sin aprobaciones ni cobro
            for p in approvals.pending(conn):
                if p["subject_type"] in ("claim", "asset"):
                    approvals.decide(conn, p["id"], "aprobado", "ana")
            assert io_.refresh_status(conn, so) == "borrador"  # aprobado todo, pero sin URL de cobro
            io_.set_checkout(conn, so, "https://pay.hotmart.com/X7", "ana")
            assert status() == "lista", status()  # set_checkout recalcula
            # el texto de una pieza cambia despues de aprobada: la aprobacion deja de valer y vuelve a borrador
            row = conn.execute("SELECT id, text_json FROM info_assets WHERE offer_id=? AND kind='ad_copy' ORDER BY id", (so,)).fetchone()
            tj = json.loads(row["text_json"])
            tj["headline"] = tj["headline"] + " ya"
            conn.execute("UPDATE info_assets SET text_json=? WHERE id=?", (json.dumps(tj, ensure_ascii=False), row["id"]))
            conn.commit()
            assert io_.refresh_status(conn, so) == "borrador" and status() == "borrador"
            conn.execute("UPDATE info_assets SET status='rechazado' WHERE id=?", (row["id"],))  # una pieza rechazada no cuenta
            conn.commit()
            assert io_.refresh_status(conn, so) == "lista"
            # plan de test aprobado -> en_test (lo pone info_test_plan); refresh_status no lo toca
            import info_test_plan as tp
            ctx = types.SimpleNamespace(conn=conn, slug="n", reports_dir=TMP / "rep", info_cfg=base)
            conn.execute("UPDATE info_assets SET status='aprobado' WHERE offer_id=? AND status IN ('borrador','rechazado') "
                         "AND kind='ad_copy' AND id!=?", (so, row["id"]))
            conn.commit()
            r1 = tp.run_stage(ctx)
            assert r1["status"] == "blocked" and status() == "lista", (r1, status())  # el plan espera aprobacion
            for p in approvals.pending(conn):
                if p["gate"] == "aprobar_plan_test":
                    approvals.decide(conn, p["id"], "aprobado", "ana")
            r2 = tp.run_stage(ctx)
            assert r2["status"] in ("ok", "partial") and status() == "en_test", (r2, status(), [dict(x) for x in approvals.pending(conn)])
            assert io_.refresh_status(conn, so) == "en_test"
        finally:
            conn.close()
        headline_tests()
        accents_tests()
        print("test_info_offer OK")
    finally:
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
