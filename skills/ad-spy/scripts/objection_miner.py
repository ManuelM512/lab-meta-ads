#!/usr/bin/env python3
"""
Upgrade P1.6 — Objection Miner (skills/ad-spy/scripts/objection_miner.py).

Extrae comentarios públicos (JSON local, Arctic Shift Reddit comments API o permalink público
vía Playwright con detección limpia de login/CAPTCHA), los agrupa en 8–12 objeciones literales
con cita textual + link fuente y genera ángulos de anuncios de objeción.

Prioriza suscripción local (`claude-cli` / `agy-cli`) para clustering semántico profundo,
con modo `heuristic` 100% determinístico offline.

Uso:
  python skills/ad-spy/scripts/objection_miner.py --input-json skills/ad-spy/scripts/sample_comments.json --provider heuristic
  python skills/ad-spy/scripts/objection_miner.py --subreddits fleetmanagement,AutoMechanics --query "software" --provider auto
  python skills/ad-spy/scripts/objection_miner.py --ad-url "https://www.facebook.com/..." --provider auto
  python skills/ad-spy/scripts/objection_miner.py --ads-json ad-spy-data/holded-es/ads.json --max-ads 3 --provider auto
  python skills/ad-spy/scripts/objection_miner.py --input-txt mis_comentarios.txt --provider auto
"""

from __future__ import annotations

import argparse
import datetime as dt
import html as html_lib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = REPO_ROOT / "ad-spy-data"
DEFAULT_REPORTS_DIR = REPO_ROOT / "reportes"

OBJECTION_TAXONOMY: list[tuple[str, str, list[str], str]] = [
    (
        "adopcion_equipo",
        "El equipo no lo va a usar / fricción operativa",
        ["empleados", "equipo", "nadie", "engrasadas", "tipear", "cuaderno", "capacitando", "won't use", "team"],
        "Mostrar en 7s cómo se carga sin fricción (voz / 1 clic) en un entorno real.",
    ),
    (
        "precio_roi",
        "Precio percibido alto vs. Excel gratis",
        ["caro", "carísimo", "impagable", "precio", "cuesta", "expensive", "pricing", "excel"],
        "Contrastar el costo mensual contra el costo medido del problema + garantía condicional.",
    ),
    (
        "ya_tengo_solucion",
        "Ya tengo GPS / ERP / otra herramienta",
        ["ya tenemos", "ya tengo", "gps", "already use", "already have", "otro sistema"],
        "Posicionar como capa complementaria que resuelve lo que el incumbent no cubre.",
    ),
    (
        "migracion_tiempo",
        "Miedo a migrar datos / falta de tiempo",
        ["migrar", "historial", "planillas", "tiempo", "a mano", "setup", "migrate", "onboarding"],
        "Ofrecer 'migración hecha por nosotros en 48h' como parte de la oferta.",
    ),
    (
        "confianza_prueba",
        "Escepticismo / falta de prueba real",
        ["humo", "de verdad", "caso real", "números", "proof", "scam", "really works"],
        "Abrir el anuncio con pantalla real, números auditables y diagnóstico previo sin riesgo.",
    ),
    (
        "soporte_cobros_ocultos",
        "Mal soporte o cobros extra por desarrollo",
        ["soporte", "ajuste aparte", "cobran", "support", "hidden", "extra fee"],
        "Atacar explícitamente el modelo de precios opaco del incumbent (precio fijo todo incluido).",
    ),
    (
        "riesgo_tecnico",
        "Conectividad / dependencia técnica / fallos",
        ["internet", "se cae", "trabado", "offline", "bug", "crash", "slow"],
        "Demostrar tolerancia a fallos, flujo móvil liviano y exportación en formatos abiertos.",
    ),
]


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower().strip()).strip("-")[:50] or "objections"


def fetch_reddit_comments(subreddits: list[str], query: str, limit: int = 25) -> list[dict[str, str]]:
    comments: list[dict[str, str]] = []
    with httpx.Client(headers={"User-Agent": "windows:lab-meta-ads-objection-miner:v1.0"}, timeout=15.0) as client:
        for sub in subreddits:
            sub = sub.strip().lstrip("r/")
            if not sub:
                continue
            url = "https://arctic-shift.photon-reddit.com/api/comments/search?" + urllib.parse.urlencode(
                {"subreddit": sub, "body": query, "limit": str(limit), "sort": "desc"}
            )
            try:
                r = client.get(url)
                if r.status_code != 200:
                    continue
                for row in r.json().get("data", []):
                    body = (row.get("body") or "").strip().replace("\n", " ")
                    if not body or body in {"[removed]", "[deleted]"} or len(body) < 25:
                        continue
                    permalink = row.get("permalink") or f"/r/{sub}/"
                    comments.append(
                        {
                            "author": str(row.get("author") or "reddit_user"),
                            "text": body[:420],
                            "url": "https://www.reddit.com" + permalink,
                        }
                    )
            except Exception:
                continue
    return comments


UI_NOISE_EXACT = {
    "like", "reply", "share", "see more", "view more comments", "most relevant",
    "all comments", "newest", "sponsored", "learn more", "sign up", "send message",
    "me gusta", "responder", "compartir", "ver más", "ver más comentarios",
    "más relevantes", "todos los comentarios", "publicidad", "más información",
    "escribir un comentario...", "write a comment...", "author", "autor", "top fan",
}

ACCESS_GATE_SIGNALS = (
    "log in to continue",
    "you must log in",
    "inicia sesión para continuar",
    "debes iniciar sesión",
    "enter the characters you see",
    "security check",
    "captcha",
    "confirm you're human",
)


def _detect_access_gate(page_text: str) -> str | None:
    low = (page_text or "")[:3000].lower()
    for sig in ACCESS_GATE_SIGNALS:
        if sig in low:
            return f"Bloqueo detectado ({sig}). No se evade login ni CAPTCHA; usá --input-txt o --input-json con comentarios copiados manualmente."
    return None


def _extract_meta_graphql_comments(payload: Any, source_url: str, out: list[dict[str, str]]) -> None:
    """Recursively locate public comment objects inside Meta GraphQL JSON responses."""
    if isinstance(payload, dict):
        typename = str(payload.get("__typename") or "")
        # Pattern 1: GraphQL Comment node with body.text or preferred_body.text
        body_obj = payload.get("preferred_body") or payload.get("body")
        if isinstance(body_obj, dict) and isinstance(body_obj.get("text"), str):
            author_obj = payload.get("author")
            is_comment = (
                typename == "Comment"
                or "comment" in typename.lower()
                or (isinstance(author_obj, dict) and bool(author_obj.get("name")) and "created_time" in payload)
                or "comment_action_links" in payload
                or "feedback" in payload and isinstance(author_obj, dict)
            )
            if is_comment:
                txt = body_obj["text"].strip().replace("\n", " ")
                author = str((author_obj or {}).get("name") or "meta_user") if isinstance(author_obj, dict) else "meta_user"
                c_url = str(payload.get("url") or source_url)
                if txt:
                    out.append({"author": author, "text": txt[:420], "url": c_url, "source_type": "meta_graphql"})

        for v in payload.values():
            if isinstance(v, (dict, list)):
                _extract_meta_graphql_comments(v, source_url, out)
    elif isinstance(payload, list):
        for item in payload:
            if isinstance(item, (dict, list)):
                _extract_meta_graphql_comments(item, source_url, out)


def _parse_meta_graphql_text(raw_text: str, source_url: str, out: list[dict[str, str]]) -> None:
    text = (raw_text or "").strip()
    if text.startswith("for (;;);"):
        text = text[len("for (;;);"):].strip()
    if not text:
        return
    try:
        _extract_meta_graphql_comments(json.loads(text), source_url, out)
        return
    except json.JSONDecodeError:
        pass
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                _extract_meta_graphql_comments(json.loads(line), source_url, out)
            except json.JSONDecodeError:
                continue


def _clean_extracted_comments(
    raw_comments: list[dict[str, str]],
    exclude_copies: list[str] | None = None,
    min_chars: int = 18,
) -> list[dict[str, str]]:
    """Remove UI chrome, short timestamps, own ad copy and duplicates."""
    excluded_norms = [
        re.sub(r"\s+", " ", (c or "").strip().lower())
        for c in (exclude_copies or [])
        if c and len(c.strip()) >= 20
    ]
    seen: set[str] = set()
    cleaned: list[dict[str, str]] = []
    for item in raw_comments:
        txt = re.sub(r"\s+", " ", str(item.get("text") or "")).strip()
        low = txt.lower()
        if len(txt) < min_chars or low in UI_NOISE_EXACT:
            continue
        if re.fullmatch(r"\d+\s*[smhdw]|(\d+\s*(min|hr|hrs|d|sem|wk|y|año|años|mes|meses))", low):
            continue
        if any(low in ex or ex[:80] in low for ex in excluded_norms):
            continue
        norm_key = re.sub(r"[^a-z0-9áéíóúñ]+", "", low)
        if not norm_key or norm_key in seen:
            continue
        seen.add(norm_key)
        cleaned.append(
            {
                "author": str(item.get("author") or "public_user"),
                "text": txt[:420],
                "url": _safe_http_url(str(item.get("url") or "")),
                "source_type": str(item.get("source_type") or "public"),
            }
        )
    return cleaned


def load_plain_text_comments(txt_path: Path, source_url: str = "") -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for idx, line in enumerate(txt_path.read_text(encoding="utf-8").splitlines(), 1):
        clean = line.strip().lstrip("-*• ").strip()
        if len(clean) >= 15:
            rows.append({"author": f"comment_{idx}", "text": clean[:420], "url": source_url, "source_type": "manual_txt"})
    return _clean_extracted_comments(rows)


def fetch_meta_public_comments(
    urls: list[str],
    max_comments_per_url: int = 40,
    scrolls: int = 3,
    headless: bool = True,
    exclude_copies: list[str] | None = None,
    settle_ms: int = 3200,
) -> tuple[list[dict[str, str]], list[str]]:
    """
    Playwright extractor over public Meta/Facebook/Instagram permalinks.
    Intercepts public GraphQL comment payloads with visible DOM fallback.
    Stops cleanly without bypassing if a login wall or CAPTCHA is served.
    """
    from playwright.sync_api import Response, sync_playwright

    collected: list[dict[str, str]] = []
    warnings: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(
            viewport={"width": 1360, "height": 900},
            locale="es-ES",
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/126.0.0.0 Safari/537.36"
            ),
        )
        page = context.new_page()

        for target_url in urls:
            safe_u = _safe_http_url(target_url)
            if not safe_u:
                warnings.append(f"URL inválida omitida: {target_url}")
                continue
            gql_hits: list[dict[str, str]] = []

            def on_response(resp: Response) -> None:
                if "graphql" in resp.url and resp.status == 200:
                    try:
                        ct = resp.headers.get("content-type", "")
                        if any(t in ct for t in ("json", "javascript", "text")):
                            body_txt = resp.text()
                            if "comment" in body_txt.lower() or "preferred_body" in body_txt:
                                _parse_meta_graphql_text(body_txt, safe_u, gql_hits)
                    except Exception:
                        pass

            page.on("response", on_response)
            try:
                page.goto(safe_u, wait_until="domcontentloaded", timeout=35000)
                page.wait_for_timeout(settle_ms)

                # Dismiss standard optional cookie banners
                for lbl in ("Decline optional cookies", "Rechazar cookies opcionales", "Close", "Cerrar"):
                    btn = page.get_by_role("button", name=lbl)
                    if btn.count() > 0:
                        try:
                            btn.first.click(timeout=1200)
                            page.wait_for_timeout(600)
                            break
                        except Exception:
                            pass

                body_text = page.inner_text("body")[:3500] if page.locator("body").count() else ""
                gate = _detect_access_gate(body_text)
                if gate:
                    warnings.append(f"{safe_u} -> {gate}")
                    continue

                # Scroll & expand public comment threads if visible
                for _ in range(scrolls):
                    for expand_lbl in ("View more comments", "Ver más comentarios", "Load more comments"):
                        ebtn = page.get_by_text(expand_lbl, exact=False)
                        if ebtn.count() > 0:
                            try:
                                ebtn.first.click(timeout=1200)
                                page.wait_for_timeout(1200)
                            except Exception:
                                pass
                    page.evaluate("window.scrollBy(0, 900)")
                    page.wait_for_timeout(min(1400, settle_ms))

                dom_hits: list[dict[str, str]] = []
                if not gql_hits:
                    selectors = [
                        '[aria-label*="Comment" i] div[dir="auto"]',
                        '[aria-label*="Comentario" i] div[dir="auto"]',
                        'div[role="article"] div[dir="auto"]',
                    ]
                    for sel in selectors:
                        nodes = page.locator(sel)
                        cnt = min(nodes.count(), max_comments_per_url * 2)
                        for idx in range(cnt):
                            try:
                                t = nodes.nth(idx).inner_text(timeout=500).strip()
                                if t:
                                    dom_hits.append({"author": "meta_public_dom", "text": t, "url": safe_u, "source_type": "meta_dom"})
                            except Exception:
                                continue
                        if dom_hits:
                            break

                merged = _clean_extracted_comments(gql_hits + dom_hits, exclude_copies=exclude_copies)[:max_comments_per_url]
                if not merged:
                    warnings.append(f"{safe_u} -> Sin comentarios públicos accesibles (Meta Ad Library suele requerir el permalink del post público de la página o sesión).")
                collected.extend(merged)
            except Exception as exc:
                warnings.append(f"{safe_u} -> Error cargando página: {exc}")
            finally:
                page.remove_listener("response", on_response)

        browser.close()

    return _clean_extracted_comments(collected, exclude_copies=exclude_copies), warnings


def cluster_heuristic(comments: list[dict[str, str]]) -> list[dict[str, Any]]:
    buckets: dict[str, dict[str, Any]] = {}
    for c in comments:
        txt_low = c["text"].lower()
        matched = False
        for key, label, kws, ad_angle in OBJECTION_TAXONOMY:
            if any(kw in txt_low for kw in kws):
                b = buckets.setdefault(
                    key,
                    {
                        "category": key,
                        "objection_label": label,
                        "count": 0,
                        "quotes": [],
                        "suggested_ad_angle": ad_angle,
                    },
                )
                b["count"] += 1
                if len(b["quotes"]) < 3:
                    b["quotes"].append({"text": c["text"], "url": c.get("url", ""), "author": c.get("author", "")})
                matched = True
                break
        if not matched:
            b = buckets.setdefault(
                "otra_objecion",
                {
                    "category": "otra_objecion",
                    "objection_label": "Otras fricciones operativas detectadas",
                    "count": 0,
                    "quotes": [],
                    "suggested_ad_angle": "Responder directamente con demo corta mostrando el caso real.",
                },
            )
            b["count"] += 1
            if len(b["quotes"]) < 3:
                b["quotes"].append({"text": c["text"], "url": c.get("url", ""), "author": c.get("author", "")})

    out = list(buckets.values())
    out.sort(key=lambda x: x["count"], reverse=True)
    return out


def _validate_clusters_schema(parsed: Any) -> list[dict[str, Any]] | None:
    """
    Valida y normaliza el JSON devuelto por un LLM CLI antes de pasarlo a render_html.
    Evita crashes (AttributeError/ValueError) si el modelo devuelve quotes como strings o tipos inválidos.
    """
    if not isinstance(parsed, list) or not parsed:
        return None
    normalized: list[dict[str, Any]] = []
    for item in parsed:
        if not isinstance(item, dict):
            return None
        label = item.get("objection_label")
        if not isinstance(label, str) or not label.strip():
            return None
        category = item.get("category")
        cat_str = category.strip() if isinstance(category, str) and category.strip() else slugify(label)
        raw_count = item.get("count", 1)
        if isinstance(raw_count, bool):
            return None
        try:
            count_int = int(raw_count)
        except (TypeError, ValueError):
            return None
        if count_int < 1:
            count_int = 1
        angle = item.get("suggested_ad_angle")
        if not isinstance(angle, str) or not angle.strip():
            return None
        raw_quotes = item.get("quotes")
        if not isinstance(raw_quotes, list):
            return None
        clean_quotes: list[dict[str, str]] = []
        for q in raw_quotes:
            if not isinstance(q, dict):
                return None
            q_text = q.get("text")
            if not isinstance(q_text, str) or not q_text.strip():
                return None
            clean_quotes.append(
                {
                    "text": q_text.strip()[:420],
                    "url": _safe_http_url(str(q.get("url") or "")),
                    "author": str(q.get("author") or ""),
                }
            )
        normalized.append(
            {
                "category": cat_str,
                "objection_label": label.strip(),
                "count": count_int,
                "quotes": clean_quotes,
                "suggested_ad_angle": angle.strip(),
            }
        )
    return normalized if normalized else None


def cluster_with_cli(comments: list[dict[str, str]], provider: str) -> list[dict[str, Any]] | None:
    binary = "claude" if provider == "claude-cli" else "agy"
    exe = shutil.which(binary)
    if not exe:
        return None
    sample_txt = "\n".join(f"- [{i+1}] ({c.get('url','')}) {c['text']}" for i, c in enumerate(comments[:40]))
    prompt = (
        "Sos un estratega de anuncios de objeción. Agrupá estos comentarios públicos en 5 a 10 objeciones reales. "
        "Devolvé EXCLUSIVAMENTE un array JSON válido con objetos: "
        '[{"category":"slug","objection_label":"...","count":1,"quotes":[{"text":"cita literal","url":"..."}],"suggested_ad_angle":"hook de objeción 0-3s"}].\n\n'
        + sample_txt
    )
    if provider == "claude-cli":
        # Comentarios scrapeados = texto no confiable: sin herramientas ni conectores MCP.
        proc = subprocess.run([exe, "-p", "--output-format", "text", "--tools", "", "--strict-mcp-config"], input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
    else:
        proc = subprocess.run([exe, "-p", prompt, "--output-format", "text", "--disable-slash-commands", "--print-timeout", "90s"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=100)
    if proc.returncode != 0:
        return None
    out = (proc.stdout or "").strip()
    m = re.search(r"\[.*\]", out, re.DOTALL)
    if not m:
        return None
    try:
        parsed = json.loads(m.group(0))
        return _validate_clusters_schema(parsed)
    except Exception:
        return None


def _safe_http_url(url: str) -> str:
    """Allow only http/https schemes to prevent javascript:/data: href injection."""
    u = (url or "").strip()
    parsed = urllib.parse.urlparse(u)
    return u if parsed.scheme in {"http", "https"} and parsed.netloc else ""


def render_html(slug: str, source: str, total_comments: int, objections: list[dict[str, Any]], provider: str) -> str:
    now_str = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    rows = []
    for idx, o in enumerate(objections, 1):
        quote_parts = []
        for q in o.get("quotes", []):
            safe_url = _safe_http_url(str(q.get("url") or ""))
            link_html = f'<a target="_blank" rel="noopener noreferrer" href="{html_lib.escape(safe_url)}">[fuente]</a>' if safe_url else ""
            quote_parts.append(f'<div style="margin-bottom:6px; font-style:italic;">“{html_lib.escape(str(q.get("text", "")))}” {link_html}</div>')
        quotes_html = "".join(quote_parts)
        rows.append(
            f"""
            <tr>
              <td class="num"><strong>{idx:02d}</strong></td>
              <td><strong>{html_lib.escape(str(o.get('objection_label', '')))}</strong><br><code style="font-size:11px;">{html_lib.escape(str(o.get('category', '')))}</code></td>
              <td class="num">{int(o.get('count', 1))}</td>
              <td>{quotes_html}</td>
              <td>{html_lib.escape(str(o.get('suggested_ad_angle', '')))}</td>
            </tr>
            """
        )
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Objection Miner — {html_lib.escape(slug)}</title>
  <link rel="stylesheet" href="theme.css" />
  <style>td.num, th.num {{ text-align:right; font-family:var(--font-mono); font-variant-numeric:tabular-nums; }}</style>
</head>
<body>
  <header class="masthead">
    <div class="masthead-inner">
      <a class="brand" href="index.html">LAB <span>//</span> OBJECTION MINER (P1.6)</a>
      <nav class="top-nav"><a href="index.html">Índice</a><a href="guia-builds-tecnicos.html">Builds</a></nav>
    </div>
  </header>
  <main class="page">
    <div class="kicker-row">
      <span><span class="kicker-tag">MINERÍA DE OBJECIONES</span> &nbsp;/&nbsp; MOTOR: {html_lib.escape(provider.upper())}</span>
      <span>GENERADO: {now_str}</span>
    </div>
    <h1>Objeciones Reales para Anuncios: {html_lib.escape(slug)}</h1>
    <p class="dek">Fuente: {html_lib.escape(source)} · {total_comments} comentarios analizados &rarr; {len(objections)} clústeres de objeciones con citas literales y ángulo de anuncio sugerido.</p>
    <section>
      <div class="sec-head"><span class="sec-num">01</span><h2>Mapa de Objeciones y Ángulos de Anuncio</h2></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th class="num">#</th><th>Objeción</th><th class="num">Menciones</th><th>Citas Literales y Links</th><th>Ángulo de Anuncio (0–3s)</th></tr></thead>
          <tbody>{"".join(rows)}</tbody>
        </table>
      </div>
    </section>
  </main>
</body>
</html>
"""


def main() -> int:
    p = argparse.ArgumentParser(description="P1.6 — Objection Miner (Meta Public Permalinks / Reddit / JSON / TXT -> Objection Clusters)")
    p.add_argument("--input-json", type=Path, help="Archivo JSON local con comentarios")
    p.add_argument("--input-txt", type=Path, help="Archivo de texto plano con 1 comentario por línea (útil si Meta pide login)")
    p.add_argument("--ad-url", action="append", default=[], help="Permalink público de anuncio/post de Meta (repetible)")
    p.add_argument("--ads-json", type=Path, help="Archivo ads.json de spy_meta.py (extrae permalinks de los top N anuncios)")
    p.add_argument("--max-ads", type=int, default=3, help="Cantidad máxima de anuncios a visitar con --ads-json")
    p.add_argument("--scrolls", type=int, default=3, help="Scrolls en cada permalink con Playwright")
    p.add_argument("--max-comments", type=int, default=40, help="Máximo de comentarios por URL")
    p.add_argument("--headed", action="store_true", help="Mostrar navegador Chromium al extraer comentarios")
    p.add_argument("--subreddits", type=str, default="", help="Subreddits separados por coma (vía Arctic Shift)")
    p.add_argument("--query", type=str, default="software", help="Keyword para buscar comentarios en Arctic Shift")
    p.add_argument("--provider", choices=["auto", "claude-cli", "agy-cli", "heuristic"], default="auto")
    p.add_argument("--slug", type=str, default="")
    args = p.parse_args()

    comments: list[dict[str, str]] = []
    warnings: list[str] = []
    source_desc = ""
    if args.input_json:
        raw = json.loads(args.input_json.read_text(encoding="utf-8"))
        comments = raw.get("comments", [])
        source_desc = raw.get("source") or str(args.input_json)
        slug = args.slug or slugify(raw.get("slug") or args.input_json.stem)
    elif args.input_txt:
        comments = load_plain_text_comments(args.input_txt)
        source_desc = f"Texto manual ({args.input_txt.name})"
        slug = args.slug or slugify(args.input_txt.stem)
    elif args.ad_url or args.ads_json:
        target_urls: list[str] = list(args.ad_url)
        exclude_copies: list[str] = []
        if args.ads_json:
            ad_data = json.loads(args.ads_json.read_text(encoding="utf-8"))
            for ad in ad_data.get("ads", [])[: args.max_ads]:
                if ad.get("permalink"):
                    target_urls.append(str(ad["permalink"]))
                if ad.get("body"):
                    exclude_copies.append(str(ad["body"]))
            slug = args.slug or slugify(args.ads_json.parent.name + "-meta-comments")
            source_desc = f"Meta permalinks desde {args.ads_json}"
            if any("facebook.com/ads/library" in u for u in target_urls):
                print(
                    "[INFO] Los permalinks de Meta Ad Library no suelen mostrar comentarios sociales; "
                    "para resultados óptimos pasá el permalink público del post de FB/IG con --ad-url o usá --input-txt.",
                    file=sys.stderr,
                )
        else:
            slug = args.slug or slugify("meta-ad-comments")
            source_desc = f"Meta permalinks ({len(target_urls)} URLs)"
        comments, warnings = fetch_meta_public_comments(
            target_urls,
            max_comments_per_url=args.max_comments,
            scrolls=args.scrolls,
            headless=not args.headed,
            exclude_copies=exclude_copies,
        )
        for w in warnings:
            print(f"[WARN] {w}", file=sys.stderr)
    elif args.subreddits:
        subs = [s.strip() for s in args.subreddits.split(",") if s.strip()]
        comments = fetch_reddit_comments(subs, args.query)
        source_desc = f"Reddit Arctic Shift ({', '.join(subs)} · q={args.query})"
        slug = args.slug or slugify(f"{subs[0]}-{args.query}")
    else:
        p.error("Proporcioná --input-json, --input-txt, --ad-url, --ads-json o --subreddits.")

    # Los comentarios son texto de terceros. `agy -p` no permite desactivar herramientas
    # ni MCP, así que solo se usa con opt-in explícito (AI_RUNTIME_ALLOW_UNSAFE_AGY=1).
    agy_ok = os.getenv("AI_RUNTIME_ALLOW_UNSAFE_AGY", "").strip().lower() in {"1", "true", "yes"}
    provider = args.provider
    if provider == "auto":
        if shutil.which("claude"):
            provider = "claude-cli"
        elif shutil.which("agy") and agy_ok:
            provider = "agy-cli"
        else:
            provider = "heuristic"
    elif provider == "agy-cli" and not agy_ok:
        print("[AVISO] agy-cli no puede aislar herramientas para texto scrapeado: se usa el clustering "
              "heurístico. Para forzarlo: AI_RUNTIME_ALLOW_UNSAFE_AGY=1.")
        provider = "heuristic"

    objections = None
    if provider in {"claude-cli", "agy-cli"} and comments:
        objections = cluster_with_cli(comments, provider)
    if not objections:
        provider = "heuristic"
        objections = cluster_heuristic(comments)

    out_dir = DEFAULT_DATA_DIR / f"objections-{slug}"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_json = out_dir / "objections.json"
    out_json.write_text(
        json.dumps(
            {
                "slug": slug,
                "source": source_desc,
                "provider": provider,
                "total_comments": len(comments),
                "warnings": warnings,
                "objections": objections,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    out_html = DEFAULT_REPORTS_DIR / f"objeciones-{slug}.html"
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(render_html(slug, source_desc, len(comments), objections, provider), encoding="utf-8")

    print(f"[OK] {len(comments)} comentarios -> {len(objections)} clústeres de objeción ({provider})")
    print(f"[OK] JSON: {out_json}")
    print(f"[OK] HTML: {out_html}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
