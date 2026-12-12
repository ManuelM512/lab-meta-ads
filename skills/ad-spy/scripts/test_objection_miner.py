#!/usr/bin/env python3
"""
Tests unitarios para objection_miner.py (incluye extractor de comentarios públicos de Meta):
  1. Parsing recursivo de GraphQL de Meta (`preferred_body` / `Comment` / `comment_rendering_instance`)
  2. Filtrado de ruido de UI, timestamps, copy propio del anuncio y deduplicación
  3. Detección limpia de login wall / CAPTCHA (`_detect_access_gate`) sin evasión
  4. Sanitización XSS de esquemas href (`javascript:` bloqueado, `https://` permitido)
  5. Carga desde `--input-txt` (plan B manual) + clustering heurístico + render HTML
"""

from __future__ import annotations

import shutil
from pathlib import Path

from objection_miner import (
    _clean_extracted_comments,
    _detect_access_gate,
    _parse_meta_graphql_text,
    _safe_http_url,
    cluster_heuristic,
    load_plain_text_comments,
    render_html,
)


def main() -> int:
    # 1. Meta GraphQL comment parser (including 'for (;;);' prefix & NDJSON)
    gql_sample = (
        'for (;;);{"data":{"node":{"comment_rendering_instance":{"comment":{'
        '"__typename":"Comment",'
        '"author":{"name":"Carlos M."},'
        '"preferred_body":{"text":"Ya tenemos GPS en los camiones, ¿para qué pagaría otro sistema aparte?"},'
        '"url":"https://www.facebook.com/post/123?comment_id=1"}}}}}\n'
        '{"data":{"edges":[{"node":{"__typename":"Comment","author":{"name":"Ana R."},'
        '"body":{"text":"Se ve bien pero $150 al mes es carísimo frente a llevarlo en Excel."}}}]}}'
    )
    extracted: list[dict[str, str]] = []
    _parse_meta_graphql_text(gql_sample, "https://www.facebook.com/post/123", extracted)
    assert len(extracted) == 2
    assert extracted[0]["author"] == "Carlos M."
    assert "GPS" in extracted[0]["text"]

    # 2. Cleaning UI chrome, own ad copy, timestamps and duplicates
    ad_copy = "Organizá tu taller mecánico desde un solo lugar con nuestro sistema."
    dirty = extracted + [
        {"author": "ui", "text": "Responder", "url": "https://www.facebook.com/post/123"},
        {"author": "ui", "text": "2h", "url": "https://www.facebook.com/post/123"},
        {"author": "ad", "text": ad_copy, "url": "https://www.facebook.com/post/123"},
        {"author": "dup", "text": "Ya tenemos GPS en los camiones, ¿para qué pagaría otro sistema aparte?", "url": "https://www.facebook.com/post/123"},
    ]
    cleaned = _clean_extracted_comments(dirty, exclude_copies=[ad_copy])
    assert len(cleaned) == 2

    # 3. Clean access-gate detection (never bypasses login or CAPTCHA)
    assert _detect_access_gate("You must log in to continue viewing this post.") is not None
    assert _detect_access_gate("Inicia sesión para continuar en Facebook") is not None
    assert _detect_access_gate("Public post comments: great demo, how much does it cost?") is None

    # 4. XSS URL sanitization
    assert _safe_http_url("javascript:alert(1)") == ""
    assert _safe_http_url("data:text/html,<script>alert(1)</script>") == ""
    assert _safe_http_url("https://www.facebook.com/post/123") == "https://www.facebook.com/post/123"

    # 5. Plain-text fallback + clustering + Monograph HTML render
    local_tmp = Path(__file__).resolve().parent / ".tmp_test_obj"
    shutil.rmtree(local_tmp, ignore_errors=True)
    local_tmp.mkdir(parents=True, exist_ok=True)
    try:
        txt_file = local_tmp / "comments.txt"
        txt_file.write_text(
            "- Con las manos engrasadas nadie en mi taller va a tipear en la PC.\n"
            "- ¿Cómo sé que de verdad funciona y no es puro humo? Muestren un caso real.\n",
            encoding="utf-8",
        )
        txt_comments = load_plain_text_comments(txt_file, source_url="https://www.facebook.com/post/999")
        assert len(txt_comments) == 2
        clusters = cluster_heuristic(cleaned + txt_comments)
        assert len(clusters) >= 3
        html_out = render_html("meta-test", "Meta GraphQL + TXT", len(cleaned) + len(txt_comments), clusters, "heuristic")
        assert "javascript:" not in html_out
        assert "GPS" in html_out
    finally:
        shutil.rmtree(local_tmp, ignore_errors=True)

    print("[PASS] objection_miner.py checks passed (Meta GraphQL parser, UI/copy cleaner, gate detector, XSS guard, TXT loader, clustering)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
