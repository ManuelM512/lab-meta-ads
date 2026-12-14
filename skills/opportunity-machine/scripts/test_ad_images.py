#!/usr/bin/env python3
"""Tests de ad_images (script plano con assert). Sin red. DB temporal en .tmp_test_ad_images."""
import json
import shutil
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ad_images  # noqa: E402
import approvals  # noqa: E402
import intel_db  # noqa: E402
from info_config import load_info_config  # noqa: E402

TMP = HERE / ".tmp_test_ad_images"


def make_png(path: Path, w: int, h: int) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xff" * (w * 3) for _ in range(h))
    path.write_bytes(ad_images._PNG_SIG + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def seed_offer(conn, name="Guia de agenda para estudios de yoga", includes=None) -> int:
    includes = includes or ["Plantilla semanal", "Guion de mensajes", "Checklist de cierre"]
    oj = {"product_name": name, "includes": includes, "country": "MX"}
    conn.execute("INSERT INTO info_offers(niche_slug, platform, currency, price, offer_json, status) VALUES(?,?,?,?,?,?)",
                 ("n", "hotmart", "MXN", 297.0, json.dumps(oj, ensure_ascii=False), "borrador"))
    oid = conn.execute("SELECT max(id) FROM info_offers").fetchone()[0]
    conn.execute("INSERT INTO info_claims(offer_id, kind, text, source) VALUES(?,?,?,?)",
                 (oid, "promesa", "Ordena tu agenda de clases en un solo lugar", "ad_copy"))
    conn.commit()
    return oid


def main() -> None:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    try:
        cfg = load_info_config()
        # png_size
        make_png(TMP / "t.png", 7, 5)
        assert ad_images.png_size(TMP / "t.png") == (7, 5)
        (TMP / "bad.png").write_bytes(b"nope" * 10)
        try:
            ad_images.png_size(TMP / "bad.png")
            raise AssertionError("debia fallar")
        except ValueError:
            pass

        # HTML: escapa, sin precio por defecto, sin recursos externos
        h = ad_images.render_html("portada", (1440, 1800), {"title": "<script>alert(1)</script>", "bullets": ["<b>x</b>"],
                                                            "price": "297.00 MXN"}, cfg)
        assert "<script>alert" not in h and "&lt;script&gt;" in h and "&lt;b&gt;" in h
        assert "297.00" not in h and "http" not in h
        import copy
        cfg_p = copy.deepcopy(cfg)
        cfg_p["offer"]["price_in_image"]["value"] = True
        assert "297.00 MXN" in ad_images.render_html("texto", (1440, 2560), {"headline": "Hola", "price": "297.00 MXN"}, cfg_p)
        for k in ad_images.KINDS:
            assert "<!DOCTYPE html>" in ad_images.render_html(k, (1440, 1440), {"title": "T", "headline": "H", "bullets": ["a"]}, cfg)

        conn = intel_db.connect(TMP / "intel.db")
        try:
            # --- sin Chromium (forzado)
            orig = ad_images._capture
            ad_images._capture = lambda jobs, c: {j["code"]: {"ok": False, "error": "Chromium no disponible"} for j in jobs}
            oid = seed_offer(conn)
            ids = ad_images.render_assets(conn, oid, cfg, TMP / "a" / str(oid))
            rows = [dict(r) for r in conn.execute("SELECT * FROM info_assets WHERE offer_id=? AND kind='ad_image'", (oid,))]
            assert len(ids) == 3 and len(rows) == 3
            assert {r["status"] for r in rows} == {"pendiente_render"}, rows
            assert all(r["asset_code"] == f"A{r['id']}" and Path(r["path"]).suffix == ".html" and Path(r["path"]).exists()
                       for r in rows)
            assert not approvals.pending(conn), "sin PNG no se pide aprobacion"
            assert len(ad_images.render_assets(conn, oid, cfg, TMP / "a" / str(oid))) == 3  # idempotente
            assert conn.execute("SELECT count(*) FROM info_assets WHERE kind='ad_image'").fetchone()[0] == 3
            ad_images._capture = orig

            # --- texto bloqueado por el linter
            oid2 = seed_offer(conn, name="Gana 10000 dolares sin esfuerzo garantizado", includes=["a"])
            ad_images._capture = lambda jobs, c: {}
            ids2 = ad_images.render_assets(conn, oid2, cfg, TMP / "a" / str(oid2))
            st2 = {conn.execute("SELECT status FROM info_assets WHERE id=?", (i,)).fetchone()[0] for i in ids2}
            assert st2 == {"bloqueada_lint"}, st2
            ad_images._capture = orig

            # --- con Chromium (si hay)
            chromium = True
            try:
                from playwright.sync_api import sync_playwright
                with sync_playwright() as p:
                    p.chromium.launch().close()
            except Exception:  # noqa: BLE001
                chromium = False
            if not chromium:
                print("SKIP render con Chromium: no disponible")
            else:
                ids = ad_images.render_assets(conn, oid, cfg, TMP / "a" / str(oid))
                rows = [dict(r) for r in conn.execute("SELECT * FROM info_assets WHERE offer_id=? AND kind='ad_image' "
                                                      "AND status<>'reemplazada'", (oid,))]
                assert len(rows) == 3, [r["status"] for r in rows]
                assert sorted(ad_images.png_size(r["path"]) for r in rows) == sorted(
                    [(1440, 1800), (1440, 1440), (1440, 2560)])
                top, bottom = ad_images._zone(cfg)
                for r in rows:
                    assert r["status"] == "borrador" and Path(r["path"]).suffix == ".png", r["status"]
                    spec = json.loads(r["spec_json"])
                    assert spec["safe_zone_ok"] is True
                    assert r["sha256"] == ad_images._sha_file(Path(r["path"]))
                    assert approvals.is_approved(conn, "asset", r["id"], "aprobar_pieza", ad_images._snapshot(r)) is False
                assert len([p for p in approvals.pending(conn) if p["gate"] == "aprobar_pieza"]) == 3
                # 9:16: rectangulos criticos dentro de la zona segura
                from playwright.sync_api import sync_playwright
                story = next(r for r in rows if json.loads(r["spec_json"])["h"] == 2560)
                tj = json.loads(story["text_json"])
                with sync_playwright() as p:
                    b = p.chromium.launch()
                    pg = b.new_page(viewport={"width": 1440, "height": 2560})
                    pg.set_content(ad_images.render_html("texto", (1440, 2560), tj, cfg))
                    fit = pg.evaluate(ad_images._FIT_JS, [top, bottom])
                    b.close()
                assert fit["ok"] and all(t >= top and bt <= 2560 - bottom for t, bt in fit["rects"]), fit
                # aprobar -> estado y snapshot atados al hash
                ap = next(p for p in approvals.pending(conn) if p["subject_id"] == story["id"])
                approvals.decide(conn, ap["id"], "aprobado", "tester")
                ad_images.render_assets(conn, oid, cfg, TMP / "a" / str(oid))
                st = conn.execute("SELECT status FROM info_assets WHERE id=?", (story["id"],)).fetchone()[0]
                assert st == "aprobado", st
        finally:
            conn.close()
        print("OK test_ad_images")
    finally:
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
