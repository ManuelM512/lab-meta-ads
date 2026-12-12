#!/usr/bin/env python3
"""
Tests unitarios para spy_meta.py (P0.1, P0.2 y P0.3 de revisión):
  - Fingerprint determinístico ignorando query params CDN
  - copy_fingerprint agrupando variantes con distinto media (Holded / Kordata pattern)
  - Deduplicación exacta + conteo de variantes por copy (`copy_variant_count`)
  - data_quality: 'ok' (EU reach presente), 'missing' (EU sin reach), 'not_applicable' (US/UY/AR)
  - Snapshots SQLite portables (sin depender de ACLs de tempfile en DSH)
"""

from __future__ import annotations

import shutil
import sqlite3
import time
from pathlib import Path

from spy_meta import (
    _parse_eu_reach_from_text,
    compute_copy_fingerprint,
    compute_fingerprint,
    deduplicate_ads,
    normalize_ad,
    save_ad_snapshots,
)


def main() -> int:
    now = time.time()

    # 1. Exact creative fingerprint ignores whitespace, case and expiring CDN tokens
    fp1 = compute_fingerprint("page_1", "Organizá tu taller hoy", "https://scontent.fbcdn.net/v/img123.jpg?oe=AAA111")
    fp2 = compute_fingerprint("page_1", "  organizá   tu taller hoy ", "https://scontent.fbcdn.net/v/img123.jpg?oe=BBB222")
    assert fp1 == fp2

    # 2. Copy fingerprint matches variants with different media files
    cfp1 = compute_copy_fingerprint("page_1", "Organizá tu taller hoy")
    cfp2 = compute_copy_fingerprint("page_1", "  organizá tu   taller hoy  ")
    assert cfp1 == cfp2

    # 3. data_quality distinguishes EU 'missing' vs EU 'ok' vs non-EU 'not_applicable'
    raw_eu_missing = {
        "ad_archive_id": "1001",
        "page_id": "page_1",
        "page_name": "Kordata",
        "start_date": now - 60 * 86400,
        "snapshot": {
            "body": {"text": "Organizá tu taller hoy"},
            "images": [{"resized_image_url": "https://cdn.example/imgA.jpg?tok=1"}],
        },
    }
    raw_eu_dup_exact = {
        "ad_archive_id": "1002",
        "page_id": "page_1",
        "page_name": "Kordata",
        "start_date": now - 45 * 86400,
        "aaa_info": {"eu_total_reach": 25000},
        "snapshot": {
            "body": {"text": "Organizá tu taller hoy"},
            "images": [{"resized_image_url": "https://cdn.example/imgA.jpg?tok=2"}],
        },
    }
    raw_eu_media_variant = {
        "ad_archive_id": "1003",
        "page_id": "page_1",
        "page_name": "Kordata",
        "start_date": now - 50 * 86400,
        "snapshot": {
            "body": {"text": "Organizá tu taller hoy"},
            "images": [{"resized_image_url": "https://cdn.example/imgB_different_creative.jpg?tok=3"}],
        },
    }
    raw_us = {
        "ad_archive_id": "2001",
        "page_id": "page_us",
        "page_name": "Fleetio",
        "start_date": now - 20 * 86400,
        "snapshot": {"body": {"text": "Meet your fleet pit crew"}},
    }

    ad1 = normalize_ad(raw_eu_missing, now, cpm_b2b=30.0, freq=1.6, country="ES")
    ad2 = normalize_ad(raw_eu_dup_exact, now, cpm_b2b=30.0, freq=1.6, country="ES")
    ad3 = normalize_ad(raw_eu_media_variant, now, cpm_b2b=30.0, freq=1.6, country="ES")
    ad_us = normalize_ad(raw_us, now, cpm_b2b=30.0, freq=1.6, country="US")

    assert ad1["data_quality"] == "missing" and ad1["est_eu_spend_usd"] is None
    assert ad2["data_quality"] == "ok" and ad2["est_eu_spend_usd"] == 1200
    assert ad_us["data_quality"] == "not_applicable" and ad_us["est_eu_spend_usd"] is None

    # 4. Deduplicate exact duplicates (ad1 + ad2 -> 1) AND count distinct media variants sharing copy (imgA + imgB -> copy_variant_count=2)
    deduped, exact_collapsed, copy_groups = deduplicate_ads([ad1, ad2, ad3, ad_us])
    assert exact_collapsed == 1
    assert copy_groups == 1
    assert len(deduped) == 3  # imgA (collapsed 2), imgB (1), Fleetio (1)
    kordata_ads = [a for a in deduped if a["page_id"] == "page_1"]
    assert all(a["copy_variant_count"] == 2 and a["variations_count"] >= 3 for a in kordata_ads)

    # 5. EU reach text parser
    assert _parse_eu_reach_from_text("EU total reach: 42,500 people") == 42500
    assert _parse_eu_reach_from_text("Alcance total en la UE: 18.200") == 18200

    # 6. Portable workspace temp dir for SQLite snapshots + copy_fingerprint/copy_variant_count persistence
    local_tmp = Path(__file__).resolve().parent / ".tmp_test_ad_spy"
    shutil.rmtree(local_tmp, ignore_errors=True)
    local_tmp.mkdir(parents=True, exist_ok=True)
    try:
        db_file = local_tmp / "ad_snapshots.db"
        hist = save_ad_snapshots(db_file, "kordata-es", "ES", deduped)
        assert hist[kordata_ads[0]["fingerprint"]]["snapshots_seen"] == 1
        conn = sqlite3.connect(str(db_file))
        try:
            rows = conn.execute(
                "SELECT copy_fingerprint, copy_variant_count FROM ad_snapshots WHERE page_name = 'Kordata'"
            ).fetchall()
            assert len(rows) == 2
            assert all(r[0] == cfp1 and r[1] == 2 for r in rows), f"Persist inesperado: {rows}"
        finally:
            conn.close()
    finally:
        shutil.rmtree(local_tmp, ignore_errors=True)

    print("[PASS] spy_meta.py checks passed (creative/copy fingerprints, variant counting, EU data_quality, SQLite snapshots with copy_fingerprint)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
