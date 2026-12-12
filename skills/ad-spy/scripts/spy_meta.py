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
import hashlib
import html as html_lib
import json
import os
import re
import sqlite3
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


def _normalize_media_key(url: str) -> str:
    """Strip expiring CDN query parameters so identical creatives share the same media key."""
    if not url:
        return ""
    parsed = urllib.parse.urlparse(url)
    return Path(parsed.path).name.lower()


def compute_copy_fingerprint(page_id: str, body: str) -> str:
    norm_body = re.sub(r"\s+", " ", (body or "").strip().lower())
    norm_body = re.sub(r"https?://\S+", "", norm_body).strip()
    return hashlib.sha256(f"{page_id.strip()}|{norm_body}".encode("utf-8")).hexdigest()[:16]


def compute_fingerprint(page_id: str, body: str, media_url: str) -> str:
    norm_body = re.sub(r"\s+", " ", (body or "").strip().lower())
    norm_body = re.sub(r"https?://\S+", "", norm_body).strip()
    media_key = _normalize_media_key(media_url)
    raw_key = f"{page_id.strip()}|{norm_body}|{media_key}"
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:16]


def deduplicate_ads(ads: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int, int]:
    """
    1. Collapse exact duplicates by creative fingerprint (`page_id + norm_body + media_key`).
    2. Group creative variants sharing the same `copy_fingerprint` (`page_id + norm_body`)
       to compute real `copy_variant_count` across distinct media assets.
    """
    exact_groups: dict[str, list[dict[str, Any]]] = {}
    for ad in ads:
        pid = str(ad.get("page_id", ""))
        body = str(ad.get("body", ""))
        media_url = str(ad.get("video_url") or ad.get("preview_url") or "")
        fp = ad.get("fingerprint") or compute_fingerprint(pid, body, media_url)
        cfp = ad.get("copy_fingerprint") or compute_copy_fingerprint(pid, body)
        ad["fingerprint"] = fp
        ad["copy_fingerprint"] = cfp
        exact_groups.setdefault(fp, []).append(ad)

    deduped: list[dict[str, Any]] = []
    collapsed_exact = 0
    for grp in exact_groups.values():
        grp.sort(
            key=lambda a: (
                int(a.get("days_active") or 0),
                int(a.get("eu_total_reach") or 0),
                int(a.get("variations_count") or 1),
            ),
            reverse=True,
        )
        rep = dict(grp[0])
        if len(grp) > 1:
            collapsed_exact += 1
        rep["duplicate_count"] = len(grp)
        rep["duplicate_ad_ids"] = [str(x.get("ad_archive_id", "")) for x in grp]
        deduped.append(rep)

    # Count distinct creative variants sharing the same copy_fingerprint (for non-empty copy)
    copy_groups: dict[str, list[dict[str, Any]]] = {}
    for ad in deduped:
        if (ad.get("body") or "").strip():
            copy_groups.setdefault(ad["copy_fingerprint"], []).append(ad)

    copy_variant_groups = 0
    for grp in copy_groups.values():
        distinct_creatives = len(grp)
        if distinct_creatives > 1:
            copy_variant_groups += 1
        total_ads_same_copy = sum(int(x.get("duplicate_count") or 1) for x in grp)
        for ad in grp:
            ad["copy_variant_count"] = distinct_creatives
            ad["variations_count"] = max(int(ad.get("variations_count") or 1), distinct_creatives, total_ads_same_copy)
    for ad in deduped:
        ad.setdefault("copy_variant_count", 1)
        ad["variations_count"] = max(int(ad.get("variations_count") or 1), int(ad.get("duplicate_count") or 1))

    deduped.sort(key=lambda a: (a["days_active"], a["variations_count"]), reverse=True)
    return deduped, collapsed_exact, copy_variant_groups


def _ensure_snapshot_column(conn: sqlite3.Connection, col_name: str, col_def: str) -> None:
    existing = {row[1] for row in conn.execute("PRAGMA table_info(ad_snapshots)").fetchall()}
    if col_name not in existing:
        conn.execute(f"ALTER TABLE ad_snapshots ADD COLUMN {col_name} {col_def}")


def save_ad_snapshots(db_path: Path, slug: str, country: str, ads: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Persist daily ad snapshots in SQLite instead of overwriting history across runs."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    snap_date = dt.date.today().isoformat()
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ad_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                snapshot_date TEXT NOT NULL,
                slug TEXT NOT NULL,
                country TEXT NOT NULL,
                ad_archive_id TEXT NOT NULL,
                fingerprint TEXT NOT NULL,
                copy_fingerprint TEXT NOT NULL DEFAULT '',
                page_name TEXT NOT NULL,
                days_active INTEGER NOT NULL,
                variations_count INTEGER NOT NULL,
                copy_variant_count INTEGER NOT NULL DEFAULT 1,
                duplicate_count INTEGER NOT NULL DEFAULT 1,
                eu_total_reach INTEGER,
                data_quality TEXT NOT NULL DEFAULT 'missing',
                is_active INTEGER NOT NULL DEFAULT 1,
                UNIQUE(snapshot_date, slug, ad_archive_id)
            )
            """
        )
        # Migración segura para bases locales preexistentes
        _ensure_snapshot_column(conn, "copy_fingerprint", "TEXT NOT NULL DEFAULT ''")
        _ensure_snapshot_column(conn, "copy_variant_count", "INTEGER NOT NULL DEFAULT 1")

        for ad in ads:
            conn.execute(
                """
                INSERT INTO ad_snapshots (
                    snapshot_date, slug, country, ad_archive_id, fingerprint, copy_fingerprint, page_name,
                    days_active, variations_count, copy_variant_count, duplicate_count, eu_total_reach, data_quality, is_active
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(snapshot_date, slug, ad_archive_id) DO UPDATE SET
                    copy_fingerprint=excluded.copy_fingerprint,
                    days_active=excluded.days_active,
                    variations_count=excluded.variations_count,
                    copy_variant_count=excluded.copy_variant_count,
                    duplicate_count=excluded.duplicate_count,
                    eu_total_reach=COALESCE(excluded.eu_total_reach, ad_snapshots.eu_total_reach),
                    data_quality=excluded.data_quality,
                    is_active=excluded.is_active
                """,
                (
                    snap_date,
                    slug,
                    country,
                    str(ad["ad_archive_id"]),
                    str(ad.get("fingerprint", "")),
                    str(ad.get("copy_fingerprint", "")),
                    str(ad.get("page_name", "")),
                    int(ad.get("days_active") or 0),
                    int(ad.get("variations_count") or 1),
                    int(ad.get("copy_variant_count") or 1),
                    int(ad.get("duplicate_count") or 1),
                    ad.get("eu_total_reach"),
                    str(ad.get("data_quality") or "missing"),
                    1 if ad.get("is_active", True) else 0,
                ),
            )
        conn.commit()

        history: dict[str, dict[str, Any]] = {}
        for ad in ads:
            fp = str(ad.get("fingerprint", ""))
            row = conn.execute(
                "SELECT MIN(snapshot_date), COUNT(DISTINCT snapshot_date) FROM ad_snapshots WHERE fingerprint = ?",
                (fp,),
            ).fetchone()
            history[fp] = {
                "first_seen_snapshot": row[0] if row else snap_date,
                "snapshots_seen": int(row[1]) if row and row[1] else 1,
            }
        return history
    finally:
        conn.close()


def _parse_eu_reach_from_text(text: str) -> int | None:
    """Fallback parser for EU Transparency modal text (English/Spanish)."""
    patterns = [
        r"(?:EU\s+total\s+reach|Total\s+reach|Alcance\s+total(?:\s+en\s+la\s+UE)?)[:\s]+([0-9][0-9.,\s]{0,14})",
        r"([0-9][0-9.,]{1,12})\s+(?:people\s+reached\s+in\s+the\s+EU|personas\s+alcanzadas\s+en\s+la\s+UE)",
    ]
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            digits = re.sub(r"[^0-9]", "", m.group(1))
            if digits:
                val = int(digits)
                if val > 0:
                    return val
    return None


def _extract_reach_from_payload(payload: Any) -> int | None:
    if isinstance(payload, dict):
        if "eu_total_reach" in payload and isinstance(payload["eu_total_reach"], (int, float)) and payload["eu_total_reach"] > 0:
            return int(payload["eu_total_reach"])
        for v in payload.values():
            if isinstance(v, (dict, list)):
                found = _extract_reach_from_payload(v)
                if found:
                    return found
    elif isinstance(payload, list):
        for item in payload:
            if isinstance(item, (dict, list)):
                found = _extract_reach_from_payload(item)
                if found:
                    return found
    return None


def normalize_ad(
    raw: dict[str, Any],
    now_ts: float,
    cpm_b2b: float,
    freq: float,
    country: str = "ALL",
) -> dict[str, Any]:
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

    # EU / DSA transparency reach — distinguish 'ok' vs 'missing' (EU) vs 'not_applicable' (non-EU)
    aaa = raw.get("aaa_info") if isinstance(raw.get("aaa_info"), dict) else {}
    eu_reach = aaa.get("eu_total_reach")
    if eu_reach is None:
        eu_reach = raw.get("eu_total_reach")
    eu_reach_int = int(eu_reach) if isinstance(eu_reach, (int, float)) and eu_reach > 0 else None
    country_up = (country or "ALL").upper()
    if eu_reach_int is not None:
        data_quality = "ok"
    elif country_up in EU_COUNTRIES:
        data_quality = "missing"
    else:
        data_quality = "not_applicable"
    est_eu_spend = (
        round((eu_reach_int * freq / 1000.0) * cpm_b2b) if eu_reach_int else None
    )

    page_id = str(raw.get("page_id") or snap.get("page_id") or "")
    fingerprint = compute_fingerprint(page_id, body, video_url or preview_url)
    copy_fingerprint = compute_copy_fingerprint(page_id, body)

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
        "fingerprint": fingerprint,
        "copy_fingerprint": copy_fingerprint,
        "copy_variant_count": 1,
        "duplicate_count": 1,
        "duplicate_ad_ids": [ad_id],
        "permalink": f"https://www.facebook.com/ads/library/?id={ad_id}",
        "page_name": _first_non_empty(raw.get("page_name"), snap.get("page_name"), "Unknown"),
        "page_id": page_id,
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
        "data_quality": data_quality,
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
    country: str = "ALL",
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
    normalized = [normalize_ad(r, now_ts, cpm_b2b, freq, country=country) for r in raw_found.values()]
    # Sort longest-running & highest-variation winners first
    normalized.sort(key=lambda a: (a["days_active"], a["variations_count"]), reverse=True)
    return normalized, warning


def enrich_eu_reach_details(
    ads: list[dict[str, Any]],
    cpm_b2b: float,
    freq: float,
    limit: int = 5,
    headless: bool = True,
) -> int:
    """Open individual EU Ad Library detail pages to extract aaa_info.eu_total_reach when missing."""
    targets = [a for a in ads if a.get("eu_total_reach") is None][:limit]
    if not targets:
        return 0
    enriched = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(viewport={"width": 1280, "height": 900}, locale="en-US")
        page = context.new_page()
        for ad in targets:
            found_reach: list[int] = []

            def on_resp(resp: Response) -> None:
                if "graphql" in resp.url and resp.status == 200:
                    try:
                        txt = resp.text()
                        if "eu_total_reach" in txt:
                            for line in txt.splitlines():
                                line = line.strip()
                                if line.startswith("for (;;);"):
                                    line = line[9:].strip()
                                if not line.startswith("{"):
                                    continue
                                val = _extract_reach_from_payload(json.loads(line))
                                if val:
                                    found_reach.append(val)
                    except Exception:
                        pass

            page.on("response", on_resp)
            try:
                page.goto(ad["permalink"], wait_until="domcontentloaded", timeout=25000)
                page.wait_for_timeout(2800)
                for tab_lbl in ("EU transparency", "Transparencia de la UE"):
                    tab = page.get_by_text(tab_lbl, exact=False)
                    if tab.count() > 0:
                        try:
                            tab.first.click(timeout=1500)
                            page.wait_for_timeout(1400)
                            break
                        except Exception:
                            pass
                reach_val = found_reach[0] if found_reach else _parse_eu_reach_from_text(page.inner_text("body")[:6000])
                if reach_val and reach_val > 0:
                    ad["eu_total_reach"] = reach_val
                    ad["data_quality"] = "ok"
                    ad["est_eu_spend_usd"] = round((reach_val * freq / 1000.0) * cpm_b2b)
                    enriched += 1
            except Exception:
                pass
            finally:
                page.remove_listener("response", on_resp)
        browser.close()
    return enriched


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
    parser.add_argument("--fetch-eu-reach", action="store_true", help="Open top EU ad detail pages to extract aaa_info.eu_total_reach")
    parser.add_argument("--eu-reach-limit", type=int, default=5, help="Max detail pages to inspect when --fetch-eu-reach is set")
    parser.add_argument("--no-dedupe", action="store_true", help="Disable creative fingerprint deduplication")
    parser.add_argument("--snapshots-db", type=Path, default=DEFAULT_DATA_DIR / "ad_snapshots.db", help="SQLite DB for longitudinal ad snapshots")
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
        country=args.country.upper(),
    )

    if warning:
        console.print(f"[bold red]BLOCKED:[/bold red] {warning}")
        return 2

    filtered = [a for a in ads if a["days_active"] >= args.min_days]
    if args.advertiser:
        needle = args.advertiser.lower()
        filtered = [a for a in filtered if needle in a["page_name"].lower()]

    collapsed_groups = 0
    copy_variant_groups = 0
    if not args.no_dedupe:
        filtered, collapsed_groups, copy_variant_groups = deduplicate_ads(filtered)
    filtered = filtered[: args.max_ads]

    eu_enriched = 0
    if args.fetch_eu_reach and filtered:
        console.print(f"[cyan]Inspecting up to {args.eu_reach_limit} ad detail pages for EU transparency reach...[/cyan]")
        eu_enriched = enrich_eu_reach_details(
            filtered,
            cpm_b2b=args.cpm,
            freq=args.freq,
            limit=args.eu_reach_limit,
            headless=not args.headed,
        )

    out_dir = DEFAULT_DATA_DIR / slug
    img_dir = out_dir / "previews"
    vid_dir = out_dir / "videos"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Persist longitudinal snapshots in SQLite
    snap_hist = save_ad_snapshots(args.snapshots_db, slug, args.country.upper(), filtered)
    for ad in filtered:
        h = snap_hist.get(ad.get("fingerprint", ""), {})
        ad["first_seen_snapshot"] = h.get("first_seen_snapshot", "")
        ad["snapshots_seen"] = h.get("snapshots_seen", 1)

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
    eu_with_reach = sum(1 for a in filtered if a.get("data_quality") == "ok")
    payload = {
        "meta": {
            "label": label,
            "query": args.query,
            "country": args.country.upper(),
            "min_days": args.min_days,
            "target_url": target_url,
            "scraped_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "total_captured": len(ads),
            "duplicate_groups_collapsed": collapsed_groups,
            "copy_variant_groups_detected": copy_variant_groups,
            "total_kept": len(filtered),
            "eu_reach_captured": eu_with_reach,
            "eu_reach_missing": len(filtered) - eu_with_reach,
            "eu_reach_enriched_details": eu_enriched,
            "snapshots_db": str(args.snapshots_db),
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
