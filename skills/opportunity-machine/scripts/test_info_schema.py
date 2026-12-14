#!/usr/bin/env python3
"""Tests de info_schema (script plano con assert). Sin red. DB temporal en .tmp_test_info_schema."""
import shutil
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import info_schema  # noqa: E402
import intel_db  # noqa: E402

TMP = HERE / ".tmp_test_info_schema"

NEW_TABLES = ["info_detected", "info_estimates", "info_transfers", "info_products", "info_product_versions",
              "info_offers", "info_claims", "info_assets", "approvals", "platform_products", "sales_events", "sales",
              "ad_accounts", "ad_entities", "ad_daily_metrics", "ad_recommendations", "decisions"]


def cols(conn, t):
    return {r[1]: r for r in conn.execute(f"PRAGMA table_info({t})")}


def main() -> None:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    try:
        # DB "vieja": esquema previo sin tablas ni columnas de infoproducto
        path = TMP / "old.db"
        old = sqlite3.connect(str(path))
        old.executescript(intel_db.SCHEMA)
        old.execute("INSERT INTO niches(slug, name) VALUES('viejo','Viejo')")
        old.execute("INSERT INTO experiments(niche_slug) VALUES('viejo')")
        old.commit()
        old.close()

        conn = intel_db.connect(path)  # migra
        try:
            info_schema.init_info_schema(conn)  # segunda vez: idempotente
            intel_db.init_schema(conn)  # y tercera, por init_schema
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for t in NEW_TABLES:
                assert t in tables, t
            assert conn.execute("SELECT business_profile, parent_slug FROM niches").fetchone()[:] == ("b2b", None)
            e = conn.execute("SELECT profile, funnel_type, info_offer_id FROM experiments").fetchone()
            assert e[:] == ("b2b", "quiz", None), e[:]

            # defaults
            conn.execute("INSERT INTO info_detected(niche_slug, product_key) VALUES('n','k')")
            conn.execute("INSERT INTO info_transfers(detected_id, kind) VALUES(1,'region')")
            conn.execute("INSERT INTO info_products(niche_slug) VALUES('n')")
            conn.execute("INSERT INTO info_product_versions(product_id, version) VALUES(1,1)")
            conn.execute("INSERT INTO info_offers(niche_slug) VALUES('n')")
            conn.execute("INSERT INTO info_assets(asset_code) VALUES('A1')")
            conn.execute("INSERT INTO approvals(subject_type, subject_id, gate, snapshot_sha256) VALUES('asset',1,'g','h')")
            conn.execute("INSERT INTO ad_recommendations(run_date, ad_id, rule_id) VALUES('2026-01-01','1','r')")
            conn.execute("INSERT INTO sales(platform, transaction_id, role) VALUES('p','t','principal')")
            conn.execute("INSERT INTO decisions(niche_slug) VALUES('n')")
            g = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
            assert g("SELECT status FROM info_detected") == "detectado"
            assert g("SELECT status FROM info_transfers") == "propuesto"
            assert g("SELECT lifecycle FROM info_products") == "en_creacion"
            assert g("SELECT status FROM info_product_versions") == "generado"
            assert g("SELECT status FROM info_offers") == "borrador"
            assert g("SELECT status FROM info_assets") == "borrador"
            assert g("SELECT status FROM approvals") == "pendiente" and g("SELECT simulated FROM approvals") == 0
            assert g("SELECT status FROM ad_recommendations") == "pendiente"
            assert g("SELECT simulated FROM sales") == 0 and g("SELECT simulated FROM decisions") == 0

            # tipos y unicidad
            assert cols(conn, "info_detected")["price_amount"][2] == "REAL"
            assert cols(conn, "info_detected")["guarantee_days"][2] == "INTEGER"
            assert cols(conn, "ad_daily_metrics")["spend"][2] == "REAL"
            assert cols(conn, "info_detected")["id"][5] == 1
            try:
                conn.execute("INSERT INTO info_detected(niche_slug, product_key) VALUES('n','k')")
                raise AssertionError("UNIQUE no aplicado")
            except sqlite3.IntegrityError:
                pass
            try:
                conn.execute("INSERT INTO info_assets(asset_code) VALUES('A1')")
                raise AssertionError("asset_code UNIQUE no aplicado")
            except sqlite3.IntegrityError:
                pass
            # un traslado no se repite aunque la industria destino quede vacia (NULL romperia el UNIQUE)
            import sqlite3 as _sq
            conn.execute("INSERT INTO info_transfers(detected_id, kind, target_country) VALUES(77,'region','MX')")
            try:
                conn.execute("INSERT INTO info_transfers(detected_id, kind, target_country) VALUES(77,'region','MX')")
                raise AssertionError('debia rechazar el traslado duplicado')
            except _sq.IntegrityError:
                pass
        finally:
            conn.close()
        print("test_info_schema OK")
    finally:
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
