#!/usr/bin/env python3
"""Tests de info_kit (script plano con assert). Sin red. Archivos en .tmp_test_info_kit."""
import copy
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import approvals  # noqa: E402
import info_kit  # noqa: E402
import info_offer  # noqa: E402
import intel_db  # noqa: E402
from info_config import load_info_config  # noqa: E402

TMP = HERE / ".tmp_test_info_kit"
CHECKOUT = "https://pay.hotmart.com/X0000000B"


def seed(conn, country="MX", price=297.0, currency="MXN", name="Guia de agenda para estudios de yoga"):
    conn.execute("INSERT INTO info_detected(niche_slug, product_key, promise) VALUES('n', ?, 'Llena tu agenda')", (f"k{country}",))
    did = conn.execute("SELECT max(id) FROM info_detected").fetchone()[0]
    conn.execute("INSERT INTO info_transfers(detected_id, kind, target_country, target_industry, price_amount, price_currency) "
                 "VALUES(?,?,?,?,?,?)", (did, "region", country, "", price, currency))
    tid = conn.execute("SELECT max(id) FROM info_transfers").fetchone()[0]
    conn.execute("INSERT INTO info_products(transfer_id, niche_slug, name, language, locale, lifecycle) VALUES(?,?,?,?,?,?)",
                 (tid, "n", name, "es", f"es-{country}", "listo"))
    pid = conn.execute("SELECT max(id) FROM info_products").fetchone()[0]
    conn.execute("INSERT INTO info_product_versions(product_id, version, outline_json, files_json, status) VALUES(?,?,?,?,?)",
                 (pid, 1, json.dumps({"title": name, "sections": [{"title": "Paso 1"}, {"title": "Paso 2"}]}),
                  json.dumps([{"path": "guia.html", "kind": "guia"}]), "firmado"))
    vid = conn.execute("SELECT max(id) FROM info_product_versions").fetchone()[0]
    conn.execute("UPDATE info_products SET current_version_id=? WHERE id=?", (vid, pid))
    conn.commit()
    return pid


def approve_all(conn, simulated=False):
    for p in approvals.pending(conn):
        approvals.decide(conn, p["id"], "aprobado", "dueno", simulated=simulated)


def add_image(conn, offer_id, tmp):
    png = tmp / "img.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 20)
    cur = conn.execute("INSERT INTO info_assets(offer_id, kind, variant, path, sha256, spec_json, status) VALUES(?,?,?,?,?,?,?)",
                       (offer_id, "ad_image", "portada", str(png), "abc", '{"w":1440,"h":1800}', "borrador"))
    aid = cur.lastrowid
    conn.execute("UPDATE info_assets SET asset_code=? WHERE id=?", (f"A{aid}", aid))
    conn.commit()
    row = dict(conn.execute("SELECT * FROM info_assets WHERE id=?", (aid,)).fetchone())
    approvals.request(conn, "n", "asset", aid, "aprobar_pieza", info_kit._snap(row))
    return aid


def main() -> None:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    conn = None
    try:
        base = load_info_config()
        # la configuracion publicable: correo real (dominio .test, reservado y no de ejemplo) y hoja legal confirmada
        cfg = copy.deepcopy(base)
        cfg["create"]["support_email"] = {"value": "soporte@tienda-de-prueba.test", "source": "test", "confidence": "dueño"}
        cfg["offer"]["legal_withdrawal_days"]["confidence"] = "dueño"

        # correo de soporte: vacio, mal formado y de dominio de ejemplo bloquean; el dominio .test no
        for bad, why in (("", "vacío"), ("soporte@example.com", "de ejemplo"), ("x@example.org", "de ejemplo"),
                         ("x@ayuda.example.net", "de ejemplo"), ("sin-arroba", "mal formado")):
            c2 = copy.deepcopy(cfg)
            c2["create"]["support_email"]["value"] = bad
            assert why in info_kit._support_email_problem(c2), (bad, info_kit._support_email_problem(c2))
        assert info_kit._support_email_problem(cfg) == ""
        assert info_kit._support_email_problem(base) == "vacío"  # la configuracion de fabrica no trae correo

        conn = intel_db.connect(TMP / "intel.db")
        pid = seed(conn)
        oid = info_offer.build_offer(conn, pid, cfg)
        add_image(conn, oid, TMP)
        data, rep = TMP / "data", TMP / "rep"

        # tracking_url
        u = info_kit.tracking_url(CHECKOUT + "?a=1", "A7", cfg, oid)
        assert "utm_source=meta" in u and f"utm_campaign=o{oid}" in u and "utm_content=A7" in u and "a=1" in u, u
        assert "sck=A7" in u, u  # Hotmart
        assert "sck=" not in info_kit.tracking_url("https://pay.gumroad.com/l/x", "A7", cfg, oid)
        assert info_kit.tracking_url("", "A7", cfg) == ""

        # 1. checkout vacio: bloquea y no es publicable
        info_offer.run_stage  # existe
        approve_all(conn)  # promesas y textos (la pagina aun no existe)
        k = info_kit.build_kit(conn, oid, cfg, data, rep)
        assert k["publishable"] is False
        assert any("URL de cobro" in b for b in k["blockers"]), k["blockers"]
        rep_html = Path(k["report"]).read_text(encoding="utf-8")
        assert "Índice" in rep_html and ">Indice<" not in rep_html  # ortografía del enlace por defecto de render_page
        assert any("página de venta" in b for b in k["blockers"]), k["blockers"]  # pagina recien pedida, sin aprobar
        # URL de ejemplo bloquea
        info_offer.set_checkout(conn, oid, "https://example.com/pay", "dueno")
        k = info_kit.build_kit(conn, oid, cfg, data, rep)
        assert any("URL de cobro" in b for b in k["blockers"]), k["blockers"]

        # 2. todo real y aprobado por una persona -> publicable
        info_offer.set_checkout(conn, oid, CHECKOUT, "dueno")
        k = info_kit.build_kit(conn, oid, cfg, data, rep)  # re-pide la pagina con la URL real
        approve_all(conn)
        k = info_kit.build_kit(conn, oid, cfg, data, rep)
        assert k["publishable"] is True and k["blockers"] == [], k["blockers"]
        kdir = Path(k["dir"])
        assert kdir == data / "info-kit" / str(oid)
        html = (kdir / "page" / "index.html").read_text(encoding="utf-8")
        o = dict(conn.execute("SELECT * FROM info_offers WHERE id=?", (oid,)).fetchone())
        page = dict(conn.execute("SELECT * FROM info_assets WHERE kind='sales_page'").fetchone())
        assert f"{o['guarantee_days']} días" in html, html[:300]
        assert f"utm_content={page['asset_code']}" in html
        assert "297.00 MXN" in html
        assert "Botón de arrepentimiento" not in html  # MX
        copies = json.loads((kdir / "ads" / "copies.json").read_text(encoding="utf-8"))
        assert len(copies) == 3 and all("utm_content=" + c["asset_code"] in c["tracking_url"] for c in copies)
        assert any(f.suffix == ".png" for f in (kdir / "ads").iterdir())
        guide = (kdir / "upload-guide.html").read_text(encoding="utf-8")
        codes = [r[0] for r in conn.execute("SELECT asset_code FROM info_assets WHERE offer_id=?", (oid,))]
        assert len(codes) == 5 and all(c in guide for c in codes)
        assert "aprobar_plan_test" in guide and "Compra" in guide and "[A" in guide
        kit_json = json.loads((kdir / "kit.json").read_text(encoding="utf-8"))
        assert kit_json["publishable"] is True and len(kit_json["assets"]) == 5
        # titular de la pagina: el nombre del producto entero (sin el limite del titular de un anuncio) y nada cortado
        assert "<h1>Guia de agenda para estudios de yoga</h1>" in html, html[:400]
        assert len("Guia de agenda para estudios de yoga") > 27

        # bloqueos de publicacion: correo de soporte y plazo legal sin confirmar (cada uno por separado)
        cmail = copy.deepcopy(cfg)
        cmail["create"]["support_email"]["value"] = "soporte@example.com"
        kb = info_kit.build_kit(conn, oid, cmail, data, rep)
        assert kb["publishable"] is False and any("correo de soporte" in b and "ejemplo" in b for b in kb["blockers"]), kb["blockers"]
        assert not any("plazo legal de arrepentimiento" in b for b in kb["blockers"]), kb["blockers"]
        cmail["create"]["support_email"]["value"] = ""
        kb = info_kit.build_kit(conn, oid, cmail, data, rep)
        assert any("correo de soporte vacío" in b for b in kb["blockers"]), kb["blockers"]
        clegal = copy.deepcopy(cfg)
        clegal["offer"]["legal_withdrawal_days"]["confidence"] = "C"
        kb = info_kit.build_kit(conn, oid, clegal, data, rep)
        assert kb["publishable"] is False and len(kb["blockers"]) == 1, kb["blockers"]
        assert "offer.legal_withdrawal_days" in kb["blockers"][0] and "5 días en MX" in kb["blockers"][0], kb["blockers"]
        for conf in ("A", "dueño"):
            clegal["offer"]["legal_withdrawal_days"]["confidence"] = conf
            assert info_kit.build_kit(conn, oid, clegal, data, rep)["publishable"] is True
        # con la configuracion de fabrica (sin correo y con la hoja legal en C) no es publicable
        kb = info_kit.build_kit(conn, oid, base, data, rep)
        assert kb["publishable"] is False and any("correo de soporte" in b for b in kb["blockers"]) \
            and any("offer.legal_withdrawal_days" in b for b in kb["blockers"]), kb["blockers"]
        assert info_kit.build_kit(conn, oid, cfg, data, rep)["publishable"] is True  # y vuelve a serlo con la buena
        assert Path(k["report"]).is_file() and Path(k["report"]).name == f"kit-info-{oid}.html"

        # 3. un cambio en el contenido invalida la aprobacion vigente
        conn.execute("UPDATE info_claims SET text=text||' Nuevo.' WHERE id=(SELECT min(id) FROM info_claims WHERE offer_id=?)", (oid,))
        conn.commit()
        k = info_kit.build_kit(conn, oid, cfg, data, rep)
        assert k["publishable"] is False and any("promesa" in b for b in k["blockers"]), k["blockers"]

        # 4. aprobaciones simuladas: nunca publicable, salvo allow_simulated
        pid2 = seed(conn, country="AR", price=500.0, currency="ARS")
        oid2 = info_offer.build_offer(conn, pid2, cfg)
        info_offer.set_checkout(conn, oid2, CHECKOUT.replace("B", "C"), "dueno")
        add_image(conn, oid2, TMP)
        info_kit.build_kit(conn, oid2, cfg, data, rep)  # pide la pagina
        approve_all(conn, simulated=True)
        ks = info_kit.build_kit(conn, oid2, cfg, data, rep)
        assert ks["publishable"] is False, ks
        assert any("simulad" in b.lower() for b in ks["blockers"]), ks["blockers"]
        ka = info_kit.build_kit(conn, oid2, cfg, data, rep, allow_simulated=True)
        assert ka["publishable"] is True, ka["blockers"]
        assert (Path(ka["dir"]) / "kit.json").is_file()

        # 5. UY muestra el boton de arrepentimiento; el HTML escapa la promesa
        pid3 = seed(conn, country="UY", price=400.0, currency="UYU")
        oid3 = info_offer.build_offer(conn, pid3, cfg)
        conn.execute("UPDATE info_claims SET text=? WHERE id=(SELECT min(id) FROM info_claims WHERE offer_id=? AND kind='promesa')",
                     ("Plan <script>alert(1)</script> claro", oid3))
        conn.commit()
        info_offer.set_checkout(conn, oid3, CHECKOUT.replace("B", "D"), "dueno")
        info_kit.build_sales_page(conn, oid3, cfg, TMP / "uy")
        uy = (TMP / "uy" / "index.html").read_text(encoding="utf-8")
        assert "Botón de arrepentimiento" in uy and "10 días" in uy
        assert "<script>alert" not in uy and "&lt;script&gt;" in uy, uy[:600]
        assert "escribí a" in uy and "usá el soporte" in uy  # UY: voseo en la nota (texto al comprador)
        cfg_mx = copy.deepcopy(cfg)
        cfg_mx["transfer"]["target_markets"]["UY"]["voseo"]["value"] = False
        info_kit.build_sales_page(conn, oid3, cfg_mx, TMP / "uy_tuteo")
        tu = (TMP / "uy_tuteo" / "index.html").read_text(encoding="utf-8")
        assert "escribe a" in tu and "usa el soporte" in tu
        assert not [w for w in ("escribí", "usá", "tenés", "podés", "querés", "hacé", "mirá", "completá", "descargá", "abrí")
                    if w in tu.lower()], tu
        # idempotente: un solo asset sales_page por oferta
        info_kit.build_sales_page(conn, oid3, cfg, TMP / "uy")
        assert conn.execute("SELECT count(*) FROM info_assets WHERE offer_id=? AND kind='sales_page'", (oid3,)).fetchone()[0] == 1

        # 6. garantia menor al plazo legal bloquea
        conn.execute("UPDATE info_offers SET guarantee_days=3 WHERE id=?", (oid2,))
        conn.commit()
        kg = info_kit.build_kit(conn, oid2, cfg, data, rep, allow_simulated=True)
        assert any("garantía" in b for b in kg["blockers"]), kg["blockers"]

        # 7. un nombre o promesa con marcador "sin localizar" bloquea el kit, aunque todo lo demas este aprobado
        pid4 = seed(conn, country="CO", name="Plantilla para [tema sin localizar]")
        oid4 = info_offer.build_offer(conn, pid4, cfg)
        add_image(conn, oid4, TMP)
        info_offer.set_checkout(conn, oid4, CHECKOUT, "dueno")
        approve_all(conn)
        info_kit.build_kit(conn, oid4, cfg, data, rep)  # crea la pagina y pide su aprobacion
        approve_all(conn)
        k4 = info_kit.build_kit(conn, oid4, cfg, data, rep)
        assert k4["publishable"] is False and any("sin localizar" in b for b in k4["blockers"]), k4["blockers"]
        # la oferta guarda el nombre con el que se armo: corregirlo exige rehacer la oferta (el cambio solo en el producto no basta)
        print("OK test_info_kit")
    finally:
        if conn is not None:
            conn.close()
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
