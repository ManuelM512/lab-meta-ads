#!/usr/bin/env python3
"""
Tests unitarios para P0.1 y P0.2 de spy_meta.py:
  - Fingerprint determinístico ignorando query params expirables del CDN
  - Deduplicación real de grupos repetidos con conteo de variaciones
  - data_quality='missing' cuando no hay reach UE (sin calcular gasto falso) vs 'ok'
  - Persistencia histórica en SQLite (ad_snapshots)
"""

from __future__ import annotations

import tempfile
import time
from pathlib import Path

from spy_meta import (
    _parse_eu_reach_from_text,
    compute_fingerprint,
    deduplicate_ads,
    normalize_ad,
    save_ad_snapshots,
)


def main() -> int:
    now = time.time()

    # 1. Fingerprint estable ante distintos tokens CDN
    fp1 = compute_fingerprint("page_1", "Organizá tu taller hoy", "https://scontent.fbcdn.net/v/img123.jpg?oe=AAA111")
    fp2 = compute_fingerprint("page_1", "  organizá   tu taller hoy ", "https://scontent.fbcdn.net/v/img123.jpg?oe=BBB222")
    assert fp1 == fp2, "Fingerprint should ignore whitespace, case and CDN query params"

    # 2. normalize_ad marca data_quality='missing' cuando eu_total_reach es None
    raw_no_reach = {
        "ad_archive_id": "1001",
        "page_id": "page_1",
        "page_name": "Kordata",
        "start_date": now - 60 * 86400,
        "snapshot": {
            "body": {"text": "Organizá tu taller hoy"},
            "images": [{"resized_image_url": "https://cdn.example/img123.jpg?tok=1"}],
        },
    }
    raw_dup_with_reach = {
        "ad_archive_id": "1002",
        "page_id": "page_1",
        "page_name": "Kordata",
        "start_date": now - 45 * 86400,
        "aaa_info": {"eu_total_reach": 25000},
        "snapshot": {
            "body": {"text": "Organizá   tu taller hoy"},
            "images": [{"resized_image_url": "https://cdn.example/img123.jpg?tok=2"}],
        },
    }

    ad1 = normalize_ad(raw_no_reach, now, cpm_b2b=30.0, freq=1.6)
    ad2 = normalize_ad(raw_dup_with_reach, now, cpm_b2b=30.0, freq=1.6)
    assert ad1["data_quality"] == "missing" and ad1["est_eu_spend_usd"] is None
    assert ad2["data_quality"] == "ok" and ad2["est_eu_spend_usd"] == 1200

    # 3. Deduplicación colapsa los 2 anuncios duplicados en 1 grupo con duplicate_count=2
    deduped, collapsed = deduplicate_ads([ad1, ad2])
    assert len(deduped) == 1
    assert collapsed == 1
    assert deduped[0]["duplicate_count"] == 2
    assert deduped[0]["variations_count"] == 2

    # 4. Parser fallback de texto EU transparency
    assert _parse_eu_reach_from_text("EU total reach: 42,500 people") == 42500
    assert _parse_eu_reach_from_text("Alcance total en la UE: 18.200") == 18200

    # 5. Snapshots SQLite persistentes
    tmp_db = Path(tempfile.mkdtemp(prefix="spy_snap_")) / "ad_snapshots.db"
    hist = save_ad_snapshots(tmp_db, "kordata-es", "ES", deduped)
    assert hist[deduped[0]["fingerprint"]]["snapshots_seen"] == 1

    print("[PASS] spy_meta.py P0.1 & P0.2 checks passed (fingerprint, dedupe, data_quality, EU reach parser, SQLite snapshots)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
