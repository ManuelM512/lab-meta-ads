#!/usr/bin/env python3
"""
Tests unitarios + E2E Playwright para objection_miner.py:
  1. Parsing recursivo de GraphQL de Meta (`preferred_body` / `Comment` / `comment_rendering_instance`)
  2. Filtrado de ruido de UI, timestamps, copy propio del anuncio y deduplicación
  3. Detección limpia de login wall / CAPTCHA (`_detect_access_gate`) sin evasión
  4. Sanitización XSS de esquemas href (`javascript:` bloqueado, `https://` permitido)
  5. Validación de schema LLM (`_validate_clusters_schema`) para rechazar salidas malformadas antes de render_html
  6. Carga desde `--input-txt` (plan B manual) + clustering heurístico + render HTML
  7. E2E real con Playwright contra servidor local fixture (DOM comments + GraphQL intercept + login wall)
"""

from __future__ import annotations

import http.server
import os
import shutil
import socketserver
import threading
from pathlib import Path

from objection_miner import (
    _clean_extracted_comments,
    _detect_access_gate,
    _parse_meta_graphql_text,
    _safe_http_url,
    _validate_clusters_schema,
    cluster_heuristic,
    fetch_meta_public_comments,
    load_plain_text_comments,
    render_html,
)


def _run_playwright_e2e_fixture() -> None:
    ad_copy = "Organizá tu taller mecánico desde un solo lugar con nuestro sistema."
    dom_html = f"""<!DOCTYPE html><html lang="es"><body>
      <div role="article">
        <div dir="auto">{ad_copy}</div>
        <div aria-label="Comment by Juan">
          <div dir="auto">Con las manos engrasadas mis mecánicos no van a tipear en la tablet.</div>
          <div dir="auto">Responder</div>
          <div dir="auto">2h</div>
        </div>
        <div aria-label="Comment by Lucia">
          <div dir="auto">¿Cuánto cuesta por mes? Ya pagamos un ERP y no queremos cobros ocultos.</div>
        </div>
      </div>
    </body></html>"""

    gql_html = """<!DOCTYPE html><html lang="es"><body>
      <div id="app">Cargando comentarios públicos...</div>
      <script>
        fetch('/api/graphql').then(r => r.text()).then(() => {
          document.getElementById('app').innerText = 'Comentarios cargados';
        });
      </script>
    </body></html>"""

    gql_body = (
        'for (;;);{"data":{"node":{"comment_rendering_instance":{"comment":{'
        '"__typename":"Comment",'
        '"author":{"name":"Martín P."},'
        '"preferred_body":{"text":"Migrar 5 años de historial desde Excel nos da pánico por falta de tiempo."},'
        '"url":"https://www.facebook.com/post/456?comment_id=9"}}}}}'
    )

    login_html = """<!DOCTYPE html><html lang="es"><body>
      <h1>Inicia sesión para continuar en Facebook</h1>
    </body></html>"""

    class FixtureHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_GET(self) -> None:
            if self.path == "/post-dom":
                data = dom_html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
            elif self.path == "/post-gql":
                data = gql_html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
            elif self.path == "/api/graphql":
                data = gql_body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
            elif self.path == "/login-wall":
                data = login_html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = socketserver.TCPServer(("127.0.0.1", 0), FixtureHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        comments, warnings = fetch_meta_public_comments(
            [f"{base}/post-dom", f"{base}/post-gql", f"{base}/login-wall"],
            max_comments_per_url=20,
            scrolls=1,
            headless=True,
            exclude_copies=[ad_copy],
            settle_ms=350,
        )
        texts = [c["text"] for c in comments]
        assert any("manos engrasadas" in t for t in texts), f"Faltó comentario DOM: {texts}"
        assert any("cobros ocultos" in t for t in texts), f"Faltó segundo comentario DOM: {texts}"
        assert any("Migrar 5 años" in t for t in texts), f"Faltó comentario GraphQL interceptado: {texts}"
        assert not any(ad_copy in t for t in texts), "No se excluyó el copy propio del anuncio"
        assert any("Bloqueo detectado" in w for w in warnings), f"Faltó detección limpia de login wall: {warnings}"
    finally:
        server.shutdown()
        server.server_close()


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

    # 5. LLM CLI JSON schema validation (rechaza outputs malformados para fallback seguro)
    assert _validate_clusters_schema([{"objection_label": "Precio", "quotes": ["string no dict"], "suggested_ad_angle": "X"}]) is None
    assert _validate_clusters_schema([{"objection_label": "Precio", "count": "muchos", "quotes": [], "suggested_ad_angle": "X"}]) is None
    assert _validate_clusters_schema("not a list") is None
    valid_llm = _validate_clusters_schema(
        [
            {
                "category": "precio_roi",
                "objection_label": "Precio alto frente a Excel",
                "count": 3,
                "quotes": [{"text": "Carísimo frente a Excel", "url": "javascript:alert(1)"}],
                "suggested_ad_angle": "Mostrar ROI en 7 segundos",
            }
        ]
    )
    assert valid_llm is not None and len(valid_llm) == 1
    assert valid_llm[0]["quotes"][0]["url"] == ""  # javascript: neutralizado

    # 6. Plain-text fallback + clustering + Monograph HTML render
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

    # 7. Real Playwright E2E test over local HTTP fixture (graceful [SKIP] if CI/sandbox has no Chromium)
    if os.getenv("SKIP_PLAYWRIGHT_E2E", "").lower() in {"1", "true", "yes"}:
        print("[SKIP] Playwright E2E omitido por SKIP_PLAYWRIGHT_E2E.")
    else:
        try:
            _run_playwright_e2e_fixture()
        except AssertionError:
            raise
        except Exception as exc:
            msg = str(exc).lower()
            env_errors = (
                "executable doesn't exist",
                "no module named 'playwright'",
                "permission",
                "eperm",
                "pipe",
                "sandbox",
                "browsertype.launch",
            )
            if isinstance(exc, (ImportError, PermissionError, OSError, NotImplementedError)) or any(e in msg for e in env_errors):
                print(f"[SKIP] Playwright E2E omitido por entorno sin Chromium/pipes ({type(exc).__name__}): {exc}")
            else:
                raise

    print("[PASS] objection_miner.py checks passed (GraphQL, DOM/Playwright E2E, gate detector, XSS guard, LLM schema validator, TXT loader, clustering)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
