#!/usr/bin/env python3
"""
Meta Ad Library Scraper, Forensic Analyzer & Monograph HTML Archiver.

Uses Playwright to load the public Meta Ad Library, captures both initial SSR JSON
and live GraphQL responses (without needing the restricted Meta ads_archive API),
filters active ads by longevity/country, saves creative previews & optional MP4s,
and generates:
  1. Structured JSON (for Claude Code / ad-spy workflows)
  2. A Monograph visual HTML gallery linking reportes/theme.css

Usage examples:
  python skills/ad-spy/scripts/spy_meta.py --query "DocuClipper" --country ALL --max-ads 25
  python skills/ad-spy/scripts/spy_meta.py --query "Flipsnack" --country ES --min-days 30 --max-ads 30
  python skills/ad-spy/scripts/spy_meta.py --url "https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=ES&q=Auravant" --download-videos
"""

from __future__ import annotations

import argparse
import datetime as dt
import html as html_lib
import json
import os
import re
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any

import httpx
from playwright.sync_api import sync_playwright, Response
from rich.console import Console
from rich.table import Table

console = Console()

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = REPO_ROOT / "ad-spy-data"
DEFAULT_REPORTS_DIR = REPO_ROOT / "reportes"

EU_COUNTRIES = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR",
    "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK",
    "SI", "ES", "SE", "GB", "UK",
}


def slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")[:50] or "ad-spy"


def build_library_url(
    query: str | None,
    country: str,
    status: str,
    media_type: str,
    page_id: str | None = None,
) -> str:
    params: dict[str, str] = {
        "active_status": status,
        "ad_type": "all",
        "country": country.upper(),
        "media_type": media_type,
    }
    if page_id:
        params["view_all_page_id"] = page_id
        params["search_type"] = "page"
    elif query:
        params["q"] = query
        params["search_type"] = "keyword_unordered"
    return "https://www.facebook.com/ads/library/?" + urllib.parse.urlencode(params)


def extract_ad_objects(payload: Any, found: dict[str, dict[str, Any]]) -> None:
    """Recursively locate Meta Ad Library ad records inside SSR or GraphQL JSON."""
    if isinstance(payload, dict):
        ad_id = payload.get("ad_archive_id") or payload.get("adArchiveID")
        snap = payload.get("snapshot")
        if ad_id and isinstance(snap, dict):
            key = str(ad_id)
            existing = found.get(key)
            # Prefer record with richer metadata (e.g., aaa_info or start_date)
            if not existing or (
                not existing.get("aaa_info") and payload.get("aaa_info")
            ) or (
                not existing.get("start_date") and payload.get("start_date")
            ):
                found[key] = payload
        for v in payload.values():
            if isinstance(v, (dict, list)):
                extract_ad_objects(v, found)
    elif isinstance(payload, list):
        for item in payload:
            if isinstance(item, (dict, list)):
                extract_ad_objects(item, found)


def parse_json_payloads(raw_text: str, found: dict[str, dict[str, Any]]) -> None:
    """Meta GraphQL sometimes returns newline-delimited JSON objects or 'for (;;);' prefix."""
    text = raw_text.strip()
    if text.startswith("for (;;);"):
        text = text[len("for (;;);"):].strip()
    if not text:
        return
    try:
        data = json.loads(text)
        extract_ad_objects(data, found)
        return
    except json.JSONDecodeError:
        pass

    for line in text.splitlines():
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            data = json.loads(line)
            extract_ad_objects(data, found)
        except json.JSONDecodeError:
            continue


def _is_placeholder(text: str) -> bool:
    t = text.strip()
    return bool(re.fullmatch(r"\{\{[^}]+\}\}", t))


def _first_non_empty(*vals: Any) -> str:
    fallback = ""
    for v in vals:
        candidate = ""
        if isinstance(v, str) and v.strip():
            candidate = v.strip()
        elif isinstance(v, dict):
            t = v.get("text")
            if isinstance(t, str) and t.strip():
                candidate = t.strip()
        if candidate:
            if not _is_placeholder(candidate):
                return candidate
            if not fallback:
                fallback = candidate
    return fallback


def normalize_ad(raw: dict[str, Any], now_ts: float, cpm_b2b: float, freq: float) -> dict[str, Any]:
    ad_id = str(raw.get("ad_archive_id") or raw.get("adArchiveID") or "")
    snap = raw.get("snapshot") or {}
    cards = snap.get("cards") if isinstance(snap.get("cards"), list) else []
    first_card = cards[0] if cards and isinstance(cards[0], dict) else {}

    start_ts = raw.get("start_date")
    end_ts = raw.get("end_date")
    start_iso = ""
    days_active = 0
    if isinstance(start_ts, (int, float)) and start_ts > 0:
        start_dt = dt.datetime.fromtimestamp(start_ts, tz=dt.timezone.utc)
        start_iso = start_dt.strftime("%Y-%m-%d")
        ref_ts = end_ts if (not raw.get("is_active", True) and isinstance(end_ts, (int, float)) and end_ts > start_ts) else now_ts
        days_active = max(0, int((ref_ts - start_ts) // 86400))

    # Creative media extraction
    images = snap.get("images") if isinstance(snap.get("images"), list) else []
    videos = snap.get("videos") if isinstance(snap.get("videos"), list) else []

    image_url = ""
    video_url = ""
    video_poster = ""

    if videos and isinstance(videos[0], dict):
        v0 = videos[0]
        video_url = _first_non_empty(v0.get("video_hd_url"), v0.get("video_sd_url"))
        video_poster = _first_non_empty(v0.get("video_preview_image_url"))
    if not video_url and first_card:
        video_url = _first_non_empty(first_card.get("video_hd_url"), first_card.get("video_sd_url"))
        video_poster = video_poster or _first_non_empty(first_card.get("video_preview_image_url"))

    if images and isinstance(images[0], dict):
        image_url = _first_non_empty(
            images[0].get("resized_image_url"),
            images[0].get("original_image_url"),
        )
    if not image_url and first_card:
        image_url = _first_non_empty(
            first_card.get("resized_image_url"),
            first_card.get("original_image_url"),
        )

    preview_url = video_poster or image_url
    media_format = "video" if video_url else ("carousel" if len(cards) > 1 else "image")

    # Text fields (prefer real copy over Meta DCO {{product.*}} placeholders)
    card_bodies = [c.get("body") for c in cards if isinstance(c, dict)]
    card_titles = [c.get("title") for c in cards if isinstance(c, dict)]
    body = _first_non_empty(snap.get("body"), *card_bodies)
    title = _first_non_empty(snap.get("title"), *card_titles)
    cta_text = _first_non_empty(snap.get("cta_text"), first_card.get("cta_text"))
    link_url = _first_non_empty(snap.get("link_url"), first_card.get("link_url"))
    caption = _first_non_empty(snap.get("caption"), first_card.get("caption"))

    # EU / DSA transparency reach
    aaa = raw.get("aaa_info") if isinstance(raw.get("aaa_info"), dict) else {}
    eu_reach = aaa.get("eu_total_reach")
    if eu_reach is None:
        eu_reach = raw.get("eu_total_reach")
    eu_reach_int = int(eu_reach) if isinstance(eu_reach, (int, float)) and eu_reach > 0 else None
    est_eu_spend = (
        round((eu_reach_int * freq / 1000.0) * cpm_b2b) if eu_reach_int else None
    )

    collation_count = raw.get("collation_count") or 1
    if not isinstance(collation_count, int) or collation_count < 1:
        collation_count = 1

    # Longevity signal bucket
    if days_active >= 90:
        signal = "CONTROL (90d+)"
    elif days_active >= 30:
        signal = "WINNER (30-89d)"
    elif days_active >= 14:
        signal = "EARLY (14-29d)"
    else:
        signal = "TEST (<14d)"

    platforms = raw.get("publisher_platform") or []
    if not isinstance(platforms, list):
        platforms = []

    return {
        "ad_archive_id": ad_id,
        "permalink": f"https://www.facebook.com/ads/library/?id={ad_id}",
        "page_name": _first_non_empty(raw.get("page_name"), snap.get("page_name"), "Unknown"),
        "page_id": str(raw.get("page_id") or snap.get("page_id") or ""),
        "is_active": bool(raw.get("is_active", True)),
        "start_date": start_iso,
        "days_active": days_active,
        "signal": signal,
        "variations_count": collation_count,
        "format": media_format,
        "platforms": platforms,
        "title": title,
        "body": body,
        "cta_text": cta_text,
        "link_url": link_url,
        "caption": caption,
        "preview_url": preview_url,
        "image_url": image_url,
        "video_url": video_url,
        "eu_total_reach": eu_reach_int,
        "est_eu_spend_usd": est_eu_spend,
        "local_preview": "",
        "local_video": "",
    }


def download_asset(client: httpx.Client, url: str, dest: Path) -> bool:
    if not url:
        return False
    try:
        with client.stream("GET", url, timeout=20.0, follow_redirects=True) as resp:
            if resp.status_code != 200:
                return False
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "wb") as f:
                for chunk in resp.iter_bytes(8192):
                    f.write(chunk)
        return dest.exists() and dest.stat().st_size > 500
    except Exception:
        return False


def scrape_meta_ad_library(
    target_url: str,
    max_ads: int = 30,
    scrolls: int = 6,
    headless: bool = True,
    cpm_b2b: float = 30.0,
    freq: float = 1.6,
) -> tuple[list[dict[str, Any]], str | None]:
    raw_found: dict[str, dict[str, Any]] = {}
    warning: str | None = None

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(
            viewport={"width": 1440, "height": 960},
            locale="en-US",
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/126.0.0.0 Safari/537.36"
            ),
        )
        page = context.new_page()

        def on_response(resp: Response) -> None:
            url = resp.url
            if "graphql" in url or "/ads/library/async/" in url:
                try:
                    if resp.status == 200:
                        ct = resp.headers.get("content-type", "")
                        if "json" in ct or "javascript" in ct or "text" in ct:
                            parse_json_payloads(resp.text(), raw_found)
                except Exception:
                    pass

        page.on("response", on_response)

        console.print(f"[cyan]Opening Meta Ad Library:[/cyan] {target_url}")
        page.goto(target_url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(4500)

        # Detect CAPTCHA / login block cleanly (never attempt to bypass)
        body_text_sample = (page.inner_text("body")[:1500] if page.locator("body").count() else "").lower()
        if any(tok in body_text_sample for tok in ("enter the characters you see", "captcha", "security check", "log in to continue")):
            warning = "Meta served a CAPTCHA or login gate. Stop and open the URL manually in a browser."
            browser.close()
            return [], warning

        # Dismiss optional cookie banner if present
        for label in ("Decline optional cookies", "Allow essential and optional cookies", "Close", "Reject optional cookies"):
            btn = page.get_by_role("button", name=label)
            if btn.count() > 0:
                try:
                    btn.first.click(timeout=1500)
                    page.wait_for_timeout(800)
                    break
                except Exception:
                    pass

        # Parse initial SSR <script type="application/json"> payloads
        scripts = page.locator('script[type="application/json"]').all_inner_texts()
        for s in scripts:
            if "ad_archive_id" in s or "adArchiveID" in s:
                parse_json_payloads(s, raw_found)

        console.print(f"[dim]Initial SSR/GraphQL ads captured: {len(raw_found)}[/dim]")

        # Scroll to load additional GraphQL batches
        for i in range(scrolls):
            if len(raw_found) >= max_ads:
                break
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(2600)
            console.print(f"[dim]Scroll {i + 1}/{scrolls} -> {len(raw_found)} unique ads captured[/dim]")

        browser.close()

    now_ts = time.time()
    normalized = [normalize_ad(r, now_ts, cpm_b2b, freq) for r in raw_found.values()]
    # Sort longest-running & highest-variation winners first
    normalized.sort(key=lambda a: (a["days_active"], a["variations_count"]), reverse=True)
    return normalized, warning


def render_monograph_html(
    title_label: str,
    target_url: str,
    country: str,
    min_days: int,
    ads: list[dict[str, Any]],
    report_path: Path,
    cpm_b2b: float,
    freq: float,
) -> str:
    now_str = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    winners_30 = sum(1 for a in ads if a["days_active"] >= 30)
    controls_90 = sum(1 for a in ads if a["days_active"] >= 90)
    videos_n = sum(1 for a in ads if a["format"] == "video")
    total_eu_reach = sum(a["eu_total_reach"] or 0 for a in ads)

    cards_html: list[str] = []
    for idx, ad in enumerate(ads, 1):
        img_tag = ""
        if ad["local_preview"]:
            rel = os.path.relpath(ad["local_preview"], report_path.parent).replace("\\", "/")
            img_tag = f'<img src="{html_lib.escape(rel)}" alt="Ad creative {ad["ad_archive_id"]}" style="width:100%; max-height:260px; object-fit:cover; border:1px solid var(--border); margin-bottom:12px;" />'
        elif ad["preview_url"]:
            img_tag = f'<img src="{html_lib.escape(ad["preview_url"])}" alt="Ad creative {ad["ad_archive_id"]}" style="width:100%; max-height:260px; object-fit:cover; border:1px solid var(--border); margin-bottom:12px;" />'

        body_escaped = html_lib.escape((ad["body"] or "(Sin copy textual)").strip())
        if len(body_escaped) > 420:
            body_escaped = body_escaped[:420] + "..."
        title_escaped = html_lib.escape(ad["title"] or "(Sin titular)")
        page_escaped = html_lib.escape(ad["page_name"])
        cta_escaped = html_lib.escape(ad["cta_text"] or "—")
        eu_block = ""
        if ad["eu_total_reach"]:
            eu_block = (
                f' · <strong>EU Reach:</strong> {ad["eu_total_reach"]:,} '
                f'(est. ~${ad["est_eu_spend_usd"]:,})'
            )

        links = [f'<a target="_blank" href="{html_lib.escape(ad["permalink"])}">[META AD #{ad["ad_archive_id"]}]</a>']
        if ad["link_url"]:
            links.append(f'<a target="_blank" href="{html_lib.escape(ad["link_url"])}">[LANDING]</a>')
        if ad["video_url"]:
            links.append(f'<a class="vid" target="_blank" href="{html_lib.escape(ad["video_url"])}">[VIDEO MP4]</a>')

        top_cls = "top-accent" if ad["days_active"] >= 60 else "top-teal"
        cards_html.append(f"""
        <article class="box {top_cls}" style="display:flex; flex-direction:column; justify-content:space-between;">
          <div>
            <div class="dossier-kicker" style="display:flex; justify-content:space-between; gap:8px;">
              <span>#{idx:02d} · {html_lib.escape(ad["signal"])}</span>
              <span>{ad["days_active"]}d · {ad["variations_count"]} var · {ad["format"].upper()}</span>
            </div>
            <h4 style="margin-top:4px;">{page_escaped}</h4>
            <div style="font-family:var(--font-mono); font-size:11.5px; color:var(--muted); margin-bottom:10px;">
              Inicio: <strong>{ad["start_date"] or "N/D"}</strong> · CTA: <strong>{cta_escaped}</strong>{eu_block}
            </div>
            {img_tag}
            <p style="font-weight:700; color:var(--ink); font-size:14px; margin-bottom:6px;">{title_escaped}</p>
            <p style="font-family:var(--font-sans); font-size:13.5px; white-space:pre-line;">{body_escaped}</p>
          </div>
          <div class="ref-row" style="margin-top:12px;">
            {" ".join(links)}
          </div>
        </article>
        """)

    cards_grid = "\n".join(cards_html) if cards_html else '<div class="note-box warn"><strong class="lbl">Sin resultados con estos filtros</strong>No se encontraron anuncios que cumplan los filtros aplicados. Probá bajar <code>--min-days</code> o usar <code>--country ALL</code>.</div>'

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Ad Spy Capture — {html_lib.escape(title_label)}</title>
  <link rel="stylesheet" href="theme.css" />
</head>
<body>
  <header class="masthead">
    <div class="masthead-inner">
      <a class="brand" href="index.html">LAB <span>//</span> META ADS &amp; AI RESEARCH</a>
      <nav class="top-nav">
        <a href="index.html">Índice</a>
        <a href="ad-spy-4-industrias.html">04 · Ad Spy</a>
        <a href="playbooks-y-arquitectura-tecnica.html">05 · Playbooks &amp; Dev</a>
      </nav>
    </div>
  </header>

  <main class="page">
    <div class="kicker-row">
      <span><span class="kicker-tag">AD SPY CAPTURE</span> &nbsp;/&nbsp; META AD LIBRARY ARCHIVER (BUILD 01)</span>
      <span>CAPTURADO: {now_str}</span>
    </div>

    <h1>Captura en vivo: {html_lib.escape(title_label)}</h1>
    <p class="dek">
      Anuncios reales extraídos automáticamente desde Meta Ad Library ordenados por longevidad y número de variaciones activas. Filtrados con <code>country={html_lib.escape(country)}</code> y <code>min_days={min_days}</code>.
    </p>

    <div class="meta-bar">
      <span><strong>Fuente directa:</strong> <a target="_blank" href="{html_lib.escape(target_url)}">Abrir consulta en Meta Ad Library →</a></span>
      <span><strong>Proxy EU Spend:</strong> CPM ${cpm_b2b:.0f} · Freq {freq:.1f}x</span>
    </div>

    <div class="kpi-band">
      <div class="kpi-item">
        <div class="kpi-label">Anuncios Archivados</div>
        <div class="kpi-num">{len(ads)}</div>
        <div class="kpi-note">Ordenados por días activos y variaciones.</div>
      </div>
      <div class="kpi-item">
        <div class="kpi-label">Ganadores (&ge;30d)</div>
        <div class="kpi-num teal">{winners_30}</div>
        <div class="kpi-note">Superaron el filtro de apagado inicial.</div>
      </div>
      <div class="kpi-item">
        <div class="kpi-label">Controls (&ge;90d)</div>
        <div class="kpi-num accent">{controls_90}</div>
        <div class="kpi-note">Alta probabilidad de pauta rentable.</div>
      </div>
      <div class="kpi-item">
        <div class="kpi-label">Videos / EU Reach</div>
        <div class="kpi-num">{videos_n} vid</div>
        <div class="kpi-note">EU Reach sumado: {total_eu_reach:,}</div>
      </div>
    </div>

    <section>
      <div class="sec-head">
        <span class="sec-num">01</span>
        <h2>Galería Forense de Anuncios Capturados</h2>
      </div>
      <div class="grid-2">
        {cards_grid}
      </div>
    </section>
  </main>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Scrape active Meta Ad Library ads via Playwright GraphQL interception + Monograph HTML report."
    )
    parser.add_argument("--query", "-q", type=str, help="Keyword or advertiser name to search in Meta Ad Library")
    parser.add_argument("--page-id", type=str, help="Specific Facebook Page ID to inspect (view_all_page_id)")
    parser.add_argument("--url", type=str, help="Direct Meta Ad Library URL (overrides --query/--country/--page-id)")
    parser.add_argument("--country", "-c", type=str, default="ALL", help="2-letter country code (ALL, US, ES, GB, AR, UY, etc.)")
    parser.add_argument("--status", type=str, default="active", choices=["active", "inactive", "all"], help="Ad active status")
    parser.add_argument("--media", type=str, default="all", choices=["all", "video", "image", "meme"], help="Media type filter")
    parser.add_argument("--min-days", type=int, default=0, help="Only keep ads running at least N days (e.g. 30 for winners)")
    parser.add_argument("--advertiser", type=str, help="Optional case-insensitive substring filter on page_name")
    parser.add_argument("--max-ads", type=int, default=25, help="Maximum ads to keep in final output")
    parser.add_argument("--scrolls", type=int, default=6, help="Number of page scrolls to load GraphQL batches")
    parser.add_argument("--download-images", action="store_true", default=True, help="Download creative preview images locally (default: True)")
    parser.add_argument("--no-images", action="store_true", help="Skip downloading creative preview images")
    parser.add_argument("--download-videos", action="store_true", help="Also download MP4 video files for Build 02 teardown")
    parser.add_argument("--cpm", type=float, default=30.0, help="Estimated B2B CPM (USD) for EU Reach spend proxy")
    parser.add_argument("--freq", type=float, default=1.6, help="Estimated B2B frequency for EU Reach spend proxy")
    parser.add_argument("--headed", action="store_true", help="Show Chromium window instead of headless mode")
    parser.add_argument("--slug", type=str, help="Custom output folder/report slug")
    parser.add_argument("--no-html", action="store_true", help="Skip generating Monograph HTML report in reportes/")
    args = parser.parse_args()

    if not args.url and not args.query and not args.page_id:
        parser.error("Provide at least one of --query, --page-id, or --url.")

    target_url = args.url or build_library_url(
        query=args.query,
        country=args.country,
        status=args.status,
        media_type=args.media,
        page_id=args.page_id,
    )
    label = args.query or args.page_id or "custom-url"
    slug = args.slug or slugify(f"{label}-{args.country}")

    ads, warning = scrape_meta_ad_library(
        target_url=target_url,
        max_ads=max(args.max_ads * 2, 40),
        scrolls=args.scrolls,
        headless=not args.headed,
        cpm_b2b=args.cpm,
        freq=args.freq,
    )

    if warning:
        console.print(f"[bold red]BLOCKED:[/bold red] {warning}")
        return 2

    filtered = [a for a in ads if a["days_active"] >= args.min_days]
    if args.advertiser:
        needle = args.advertiser.lower()
        filtered = [a for a in filtered if needle in a["page_name"].lower()]
    filtered = filtered[: args.max_ads]

    out_dir = DEFAULT_DATA_DIR / slug
    img_dir = out_dir / "previews"
    vid_dir = out_dir / "videos"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Download local creative previews & optional videos
    do_images = not args.no_images
    if (do_images or args.download_videos) and filtered:
        with httpx.Client(headers={"User-Agent": "Mozilla/5.0"}) as client:
            for ad in filtered:
                if do_images and ad["preview_url"]:
                    dest = img_dir / f"{ad['ad_archive_id']}.jpg"
                    if download_asset(client, ad["preview_url"], dest):
                        ad["local_preview"] = str(dest)
                if args.download_videos and ad["video_url"]:
                    dest_v = vid_dir / f"{ad['ad_archive_id']}.mp4"
                    if download_asset(client, ad["video_url"], dest_v):
                        ad["local_video"] = str(dest_v)

    json_path = out_dir / "ads.json"
    payload = {
        "meta": {
            "label": label,
            "query": args.query,
            "country": args.country.upper(),
            "min_days": args.min_days,
            "target_url": target_url,
            "scraped_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "total_captured": len(ads),
            "total_kept": len(filtered),
        },
        "ads": filtered,
    }
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    # Summary table in terminal
    table = Table(title=f"Meta Ad Library Capture: {label} ({args.country.upper()})")
    table.add_column("#", justify="right", style="dim")
    table.add_column("Advertiser", style="bold")
    table.add_column("Days", justify="right")
    table.add_column("Var", justify="right")
    table.add_column("Fmt")
    table.add_column("Signal")
    table.add_column("EU Reach", justify="right")
    table.add_column("Title / Copy Preview")

    for i, a in enumerate(filtered[:15], 1):
        snippet = (a["title"] or a["body"] or "").replace("\n", " ")[:62]
        table.add_row(
            str(i),
            a["page_name"][:24],
            str(a["days_active"]),
            str(a["variations_count"]),
            a["format"],
            a["signal"],
            f"{a['eu_total_reach']:,}" if a["eu_total_reach"] else "—",
            snippet,
        )
    console.print(table)
    console.print(f"[green][OK] JSON saved:[/green] {json_path}")

    if not args.no_html:
        report_path = DEFAULT_REPORTS_DIR / f"spy-{slug}.html"
        html_out = render_monograph_html(
            title_label=f"{label} ({args.country.upper()})",
            target_url=target_url,
            country=args.country.upper(),
            min_days=args.min_days,
            ads=filtered,
            report_path=report_path,
            cpm_b2b=args.cpm,
            freq=args.freq,
        )
        report_path.write_text(html_out, encoding="utf-8")
        console.print(f"[green][OK] Monograph HTML saved:[/green] {report_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
