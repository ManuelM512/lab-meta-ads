#!/usr/bin/env python3
"""Tests de product_build (script plano con assert). Sin red. Base y archivos en .tmp_test_product_build."""
import hashlib
import json
import shutil
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import approvals  # noqa: E402
import intel_db  # noqa: E402
import product_build as pb  # noqa: E402
from info_config import load_info_config  # noqa: E402

TMP = HERE / ".tmp_test_product_build"
SRC_TEXT = "uno dos tres cuatro cinco seis siete ocho nueve diez once doce"


class Ctx:
    def __init__(self, conn, slug, ddir, rdir):
        self.conn, self.slug, self.ddir, self.reports_dir = conn, slug, ddir, rdir
        self.info_cfg = load_info_config()

    def provider(self):
        return "none"


def setup(tmp: Path, name: str):
    conn = intel_db.connect(tmp / f"{name}.db")
    intel_db.upsert_niche(conn, "n1", "N1", "UY", "es")
    conn.execute("INSERT INTO competitors(niche_slug, page_name) VALUES('n1','Rival')")
    conn.execute("INSERT INTO landings(niche_slug, competitor_id, url, canonical_url) VALUES('n1',1,'http://x','http://x')")
    conn.execute("INSERT INTO landing_snapshots(landing_id, captured_at, content_hash, text_excerpt) VALUES(1,'2026-01-01','h',?)", (SRC_TEXT,))
    conn.execute("INSERT INTO ads(niche_slug, ad_archive_id, competitor_id, body) VALUES('n1','a1',1,'cuerpo del anuncio ajeno')")
    conn.execute("""INSERT INTO info_detected(niche_slug, product_key, competitor_id, landing_id, language, format, promise,
        syllabus_json, is_infoproduct) VALUES('n1','k',1,1,'es','plantilla','Planilla de presupuesto',?,1)""",
                 (json.dumps(["Modulo uno", "Modulo dos"], ensure_ascii=False),))
    conn.execute("""INSERT INTO info_transfers(detected_id, kind, target_country, target_language, target_industry, dest_niche_slug,
        gap_class, price_amount, price_currency, promise_adapted) VALUES(1,'region','MX','es','','n1--mx','demanda_con_espacio',17,'USD','Planilla para tu negocio')""")
    conn.commit()
    return conn


def approve_transfer(conn):
    t = dict(conn.execute("SELECT * FROM info_transfers WHERE id=1").fetchone())
    aid = approvals.request(conn, "n1", "transfer", 1, "elegir_traslado", pb._transfer_snapshot(t))
    approvals.decide(conn, aid, "aprobado", "dueño")


def fake_module(name, **fns):
    m = types.ModuleType(name)
    for k, v in fns.items():
        setattr(m, k, v)
    sys.modules[name] = m


def block_hooks():
    for n in ("product_content", "product_export"):
        sys.modules[n] = None  # fuerza el default aunque otro paquete ya haya creado el modulo
    sys.modules.pop("originality", None)  # el control real de originalidad se usa siempre


def status_of(conn, vid):
    return conn.execute("SELECT status FROM info_product_versions WHERE id=?", (vid,)).fetchone()[0]


def outline_tests() -> None:
    """Se traslada el modelo, no el contenido: del competidor solo cuenta el numero de modulos y el formato."""
    from compliance_lint import words
    cfg = load_info_config()
    syl = ["Master wedding timeline", "Budget sheet with deposit tracker", "Vendor contact tracker",
           "Guest list and RSVP tracker", "Printable checklists for each month", "Day-of schedule template"]
    det = {"format": "plantilla", "language": "en", "promise": "The Complete Wedding Planning Kit",
           "syllabus_json": json.dumps(syl)}
    tr = {"target_country": "MX", "target_language": "es", "promise_adapted": "Plantilla para organizar tu boda"}
    o = pb.outline_for(tr, det, cfg)
    texts = [s for s in o["sections"] if s["kind"] == "texto"]
    assert len(texts) == 6 and o["language"] == "es" and o["locale"] == "es-MX", o
    theirs = {" ".join(words(x)) for x in syl}
    mine = [s["title"] for s in o["sections"]] + [b for s in o["sections"] for b in s["bullets"]]
    mine += [o["sheets"][0]["title"], o["bump"]["title"]] + o["bump"]["bullets"]
    assert not [m for m in mine if " ".join(words(m)) in theirs], mine
    blob = " ".join(mine).lower()
    assert not any(w in blob for w in ("timeline", "tracker", "template", "schedule", "budget", "vendor")), blob
    assert "organizar tu boda" in texts[0]["title"] and texts[0]["title"] != "Master wedding timeline", texts[0]
    assert len({s["title"] for s in texts}) == 6  # titulos distintos entre si
    # los modulos de la plantilla llevan tildes
    assert any("Cómo" in m or "Revisión" in m for m in mine), mine
    # mismo formato, otro numero de modulos del origen
    assert len([s for s in pb.outline_for(tr, dict(det, syllabus_json=json.dumps(syl[:2])), cfg)["sections"] if s["kind"] == "texto"]) == 2
    # sin temario de origen: modulos por defecto, tambien propios
    assert len([s for s in pb.outline_for(tr, dict(det, syllabus_json="[]"), cfg)["sections"] if s["kind"] == "texto"]) == 4
    # destino en ingles: plantillas en ingles con el tema
    oe = pb.outline_for({"target_country": "US", "target_language": "en", "promise_adapted": "Template for planning your wedding"}, det, cfg)
    te = [s["title"] for s in oe["sections"] if s["kind"] == "texto"]
    assert te[0] == "Where to start: planning your wedding" and not [t for t in te if " ".join(words(t)) in theirs], te
    # el tema se extrae de la promesa adaptada
    assert pb.topic_of("Plantilla para organizar tu boda") == "organizar tu boda" and pb.topic_of("Planificador") == "Planificador"


def main() -> None:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    saved = {n: sys.modules.get(n, "ausente") for n in ("product_content", "product_export", "originality")}
    try:
        block_hooks()
        cfg = load_info_config()
        outline_tests()

        # sin traslado aprobado -> skipped
        conn = setup(TMP, "a")
        r = pb.run_stage(Ctx(conn, "n1", TMP / "da", TMP / "ra"))
        assert r["status"] == "skipped", r
        assert conn.execute("SELECT COUNT(*) FROM info_products").fetchone()[0] == 0

        # traslado aprobado -> blocked, v1 listo_para_firma, archivos con sha correcto
        approve_transfer(conn)
        ctx = Ctx(conn, "n1", TMP / "da", TMP / "ra")
        r = pb.run_stage(ctx)
        assert r["status"] == "blocked" and len(r["data"]["awaiting_approvals"]) == 1, r
        prod = dict(conn.execute("SELECT * FROM info_products").fetchone())
        assert prod["locale"] == "es-MX" and prod["name"] == "Planilla para tu negocio", prod
        # contrato de union (M10-P1): el producto lleva el slug de la CORRIDA (nicho de origen), no el del destino;
        # info_offer, info_test_plan y el tablero filtran por ctx.slug y por eso lo necesitan asi
        assert prod["niche_slug"] == "n1", prod
        v = dict(conn.execute("SELECT * FROM info_product_versions").fetchone())
        assert v["version"] == 1 and v["status"] == "listo_para_firma", v["status"]
        vdir = TMP / "da" / "products" / str(prod["id"]) / "v1"
        files = json.loads(v["files_json"])
        paths = {f["path"] for f in files}
        assert {"export/guia.html", "export/LEEME.txt", "export/planilla-planilla.csv", "export/bump/checklist.html",
                "content/s01.md"} <= paths, paths
        for f in files:
            assert hashlib.sha256((vdir / f["path"]).read_bytes()).hexdigest() == f["sha256"], f
        assert any(f["kind"] == "bump" for f in files)
        prov = json.loads(v["provenance_json"])
        assert prov["fallback_used"] is True and "[COMPLETAR]" not in (vdir / "content/s01.md").read_text(encoding="utf-8")
        assert "support_email" in " ".join(json.loads(v["qa_json"])["warnings"])
        leeme = (vdir / "export" / "LEEME.txt").read_text(encoding="utf-8").lower()  # destino MX: tuteo
        assert not [w for w in ("escribí", "usá", "tenés", "podés", "querés", "hacé", "mirá", "completá", "descargá", "abrí",
                                "seguí", "escribinos") if w in leeme] and "abre guia.html" in leeme, leeme
        assert any((TMP / "ra").glob("producto-*-v1-control.html"))
        ctl = next((TMP / "ra").glob("producto-*-v1-control.html"))
        assert "sin localizar" not in ctl.read_text(encoding="utf-8").lower()
        # un nombre con marcador "sin localizar" se advierte en el informe de control
        conn.execute("UPDATE info_products SET name='Plantilla para [tema sin localizar]' WHERE id=?", (prod["id"],))
        conn.commit()
        pb.write_control_report(conn, v["id"], TMP / "ra")
        assert "Sin localizar" in ctl.read_text(encoding="utf-8") and "no será publicable" in ctl.read_text(encoding="utf-8")
        conn.execute("UPDATE info_products SET name=? WHERE id=?", (prod["name"], prod["id"]))
        conn.commit()
        pb.write_control_report(conn, v["id"], TMP / "ra")
        assert "sin localizar" not in ctl.read_text(encoding="utf-8").lower()
        assert pb.run_stage(ctx)["status"] == "blocked"  # idempotente: no duplica versiones
        assert conn.execute("SELECT COUNT(*) FROM info_product_versions").fetchone()[0] == 1

        # firma -> firmado, listo, ok
        ap = approvals.pending(conn)
        assert len(ap) == 1 and ap[0]["gate"] == "firmar_producto"
        approvals.decide(conn, ap[0]["id"], "aprobado", "dueño")
        r = pb.run_stage(ctx)
        assert r["status"] == "ok", r
        prod = dict(conn.execute("SELECT * FROM info_products").fetchone())
        assert prod["lifecycle"] == "listo" and prod["current_version_id"] == v["id"]
        assert status_of(conn, v["id"]) == "firmado"

        # edicion humana -> v2 con human_edits y aprobacion nueva
        p1 = vdir / "content/s01.md"
        p1.write_text(p1.read_text(encoding="utf-8") + "\n- Una linea agregada por una persona\n", encoding="utf-8")
        try:
            pb.build_version(conn, prod["id"], cfg, "none", TMP / "da", edited_from=v["id"], by="")
            raise AssertionError("debio exigir by")
        except ValueError:
            pass
        v2 = pb.build_version(conn, prod["id"], cfg, "none", TMP / "da", edited_from=v["id"], by="Ana")
        row2 = dict(conn.execute("SELECT * FROM info_product_versions WHERE id=?", (v2,)).fetchone())
        assert row2["version"] == 2 and row2["status"] == "listo_para_firma"
        edits = json.loads(row2["provenance_json"])["human_edits"]
        assert len(edits) == 1 and edits[0]["file"] == "content/s01.md" and edits[0]["lines_changed"] == 2, edits
        assert edits[0]["sha_before"] != edits[0]["sha_after"]
        pend = approvals.pending(conn)
        assert len(pend) == 1 and pend[0]["subject_id"] == v2
        assert status_of(conn, v["id"]) == "firmado"  # la firma anterior no aplica a la v2
        conn.close()

        # generador con cifra sin fuente -> pendiente_verificacion, sin aprobacion; mark_fact la pide
        conn = setup(TMP, "b")
        approve_transfer(conn)
        fake_module("product_content", generate=lambda o, s, c, p: {
            "sections": [{"id": x["id"], "markdown": f"# {x['title']}\n\ntexto propio\n"} for x in o["sections"]],
            "facts": [{"text": "IVA 22%", "source": "", "status": "needs_check"}], "provenance": {"provider": "sim"}})
        ctx = Ctx(conn, "n1", TMP / "db", TMP / "rb")
        r = pb.run_stage(ctx)
        assert r["status"] == "partial", r
        assert not [a for a in approvals.pending(conn) if a["gate"] == "firmar_producto"]
        vid = conn.execute("SELECT id FROM info_product_versions").fetchone()[0]
        assert status_of(conn, vid) == "pendiente_verificacion"
        assert json.loads(conn.execute("SELECT provenance_json FROM info_product_versions").fetchone()[0])["fallback_used"] is False
        try:
            pb.mark_fact(conn, vid, 0, "Ana")
            raise AssertionError("debio exigir fuente o ilustrativa")
        except ValueError:
            pass
        pb.mark_fact(conn, vid, 0, "Ana", source="DGI 2026")
        assert status_of(conn, vid) == "listo_para_firma"
        assert len([a for a in approvals.pending(conn) if a["gate"] == "firmar_producto"]) == 1
        pb.mark_fact(conn, vid, 0, "Ana", illustrative=True)  # re-marcar cambia el snapshot: sigue una sola pendiente
        assert len([a for a in approvals.pending(conn) if a["gate"] == "firmar_producto"]) == 1
        conn.close()

        # generador que copia 9+ palabras de la fuente -> qa_fallida, sin aprobacion
        conn = setup(TMP, "c")
        approve_transfer(conn)
        fake_module("product_content", generate=lambda o, s, c, p: {
            "sections": [{"id": x["id"], "markdown": f"# t\n\n{SRC_TEXT}\n"} for x in o["sections"]], "facts": [], "provenance": {}})
        r = pb.run_stage(Ctx(conn, "n1", TMP / "dc", TMP / "rc"))
        vid = conn.execute("SELECT id FROM info_product_versions").fetchone()[0]
        assert status_of(conn, vid) == "qa_fallida" and r["status"] == "partial", r
        orig = json.loads(conn.execute("SELECT originality_json FROM info_product_versions").fetchone()[0])
        assert orig["passed"] is False and orig["max_shared_run"] >= 8 and orig["spans"], orig
        assert approvals.pending(conn) == []
        conn.close()

        # control de originalidad ausente o que lanza -> no pasa y no se puede firmar (nunca un control mas debil)
        for variant in ("ausente", "lanza"):
            conn = setup(TMP, "o" + variant[0])
            approve_transfer(conn)
            if variant == "ausente":
                sys.modules["originality"] = None
            else:
                def boom(*a, **k):
                    raise RuntimeError("fallo simulado")
                fake_module("originality", check=boom)
            try:
                pb.run_stage(Ctx(conn, "n1", TMP / ("do" + variant[0]), TMP / ("ro" + variant[0])))
            finally:
                sys.modules.pop("originality", None)
            vid = conn.execute("SELECT id FROM info_product_versions").fetchone()[0]
            orig = json.loads(conn.execute("SELECT originality_json FROM info_product_versions").fetchone()[0])
            assert orig["passed"] is False and orig["reason"] == "control de originalidad no disponible", orig
            assert status_of(conn, vid) == "qa_fallida" and approvals.pending(conn) == [], variant
            conn.close()

        # generador que devuelve None -> fallback_used
        conn = setup(TMP, "d")
        approve_transfer(conn)
        fake_module("product_content", generate=lambda o, s, c, p: None)
        pb.run_stage(Ctx(conn, "n1", TMP / "dd", TMP / "rd"))
        prov = json.loads(conn.execute("SELECT provenance_json FROM info_product_versions").fetchone()[0])
        assert prov["fallback_used"] is True and "None" in prov["fallback_reason"], prov
        conn.close()
        print("OK test_product_build")
    finally:
        for n, m in saved.items():
            if m == "ausente":
                sys.modules.pop(n, None)
            else:
                sys.modules[n] = m
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
