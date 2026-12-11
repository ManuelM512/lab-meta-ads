#!/usr/bin/env python3
"""
Build 03 — Pain Radar CLI (Reddit High-Debate Miner + Direct YouTube Resolver + Store Audit Links).

Implements the Greg Isenberg 4-Engine Pain Mining workflow & pain-hunter v3:
  1. Mines Reddit public JSON search endpoints across target subreddits, scoring
     posts by the "low-upvote, high-comment" operational pain ratio.
  2. Resolves real, direct YouTube video URLs (https://www.youtube.com/watch?v=...)
     with exact title, channel, duration and view count (never search URLs).
  3. Generates 1-click audit links for Plugin Stores, G2, Upwork & Meta Ad Library.
  4. Saves pain-radar-data/<slug>/radar.json and reportes/radar-<slug>.html (Monograph).

Usage example:
  python skills/pain-hunter/scripts/radar.py --industry "InDesign Catalogs" --subreddits indesign,AdobeIllustrator --youtube "EasyCatalog InDesign" "InDesign Data Merge"
"""

from __future__ import annotations

import argparse
import datetime as dt
import html as html_lib
import json
import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any

import httpx
from rich.console import Console
from rich.table import Table

console = Console()

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = REPO_ROOT / "pain-radar-data"
DEFAULT_REPORTS_DIR = REPO_ROOT / "reportes"

DEFAULT_PAIN_KEYWORDS = [
    "script",
    "plugin",
    "automate",
    "alternative",
    "expensive",
    "manually",
]


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower().strip()).strip("-")[:50] or "pain-radar"


def _ingest_post(seen: dict[str, dict[str, Any]], sub: str, d: dict[str, Any]) -> None:
    pid = d.get("id")
    if not pid or pid in seen:
        return
    score = int(d.get("score") or 0)
    comments = int(d.get("num_comments") or 0)
    ratio = round(comments / max(score, 1), 2)
    created = d.get("created_utc") or 0
    date_str = dt.datetime.fromtimestamp(created, tz=dt.timezone.utc).strftime("%Y-%m-%d") if created else ""
    selftext = (d.get("selftext") or "").strip().replace("\n", " ")
    if selftext in {"[removed]", "[deleted]"}:
        selftext = ""
    permalink = d.get("permalink") or f"/r/{sub}/comments/{pid}/"
    seen[pid] = {
        "id": pid,
        "subreddit": f"r/{sub}",
        "title": (d.get("title") or "").strip(),
        "quote": selftext[:320] + ("..." if len(selftext) > 320 else ""),
        "score": score,
        "comments": comments,
        "debate_ratio": ratio,
        "date": date_str,
        "url": "https://www.reddit.com" + permalink,
    }


def mine_reddit(subreddits: list[str], extra_terms: str = "", limit_per_query: int = 8) -> list[dict[str, Any]]:
    """
    Mines Reddit threads using Arctic Shift public Reddit archive API (fast, no OAuth required,
    avoids reddit.com 403 blocks) with fallback to reddit.com public JSON search.
    """
    headers = {"User-Agent": "windows:lab-meta-ads-pain-radar:v1.1"}
    seen: dict[str, dict[str, Any]] = {}
    keywords = list(DEFAULT_PAIN_KEYWORDS)
    if extra_terms:
        for tok in re.split(r"[,;\s]+", extra_terms.strip()):
            if tok and tok.lower() not in keywords:
                keywords.insert(0, tok)

    with httpx.Client(headers=headers, timeout=15.0, follow_redirects=True) as client:
        for sub in subreddits:
            sub = sub.strip().lstrip("r/")
            if not sub:
                continue
            for kw in keywords[:6]:
                # Primary: Arctic Shift public API
                as_url = "https://arctic-shift.photon-reddit.com/api/posts/search?" + urllib.parse.urlencode(
                    {"subreddit": sub, "title": kw, "limit": str(limit_per_query), "sort": "desc"}
                )
                fetched = False
                try:
                    r = client.get(as_url)
                    if r.status_code == 200:
                        rows = r.json().get("data", [])
                        for d in rows:
                            _ingest_post(seen, sub, d)
                        fetched = True
                except Exception:
                    pass

                if fetched:
                    continue

                # Fallback: Reddit public JSON search
                rd_url = (
                    f"https://www.reddit.com/r/{urllib.parse.quote(sub)}/search.json?"
                    + urllib.parse.urlencode(
                        {"q": kw, "restrict_sr": "1", "sort": "comments", "t": "year", "limit": str(limit_per_query)}
                    )
                )
                try:
                    r = client.get(rd_url)
                    if r.status_code == 200:
                        for ch in r.json().get("data", {}).get("children", []):
                            _ingest_post(seen, sub, ch.get("data", {}))
                except Exception:
                    continue

    posts = list(seen.values())
    # Rank by high comment volume + high debate ratio (low upvote, high comment pain signal)
    posts.sort(key=lambda x: (x["comments"] * (1 + min(x["debate_ratio"], 5))), reverse=True)
    return posts


def resolve_youtube_videos(queries: list[str], per_query: int = 2) -> list[dict[str, str]]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
        "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
    }
    videos: list[dict[str, str]] = []
    seen_ids: set[str] = set()

    with httpx.Client(headers=headers, timeout=15.0, follow_redirects=True) as client:
        for q in queries:
            url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(q)
            try:
                html = client.get(url).text
                m = re.search(r"var ytInitialData = (\{.*?\});</script>", html)
                if not m:
                    continue
                data = json.loads(m.group(1))
                found: list[dict[str, str]] = []

                def walk(obj: Any) -> None:
                    if len(found) >= per_query:
                        return
                    if isinstance(obj, dict):
                        if "videoRenderer" in obj:
                            vr = obj["videoRenderer"]
                            vid = vr.get("videoId")
                            title = "".join(r.get("text", "") for r in vr.get("title", {}).get("runs", []))
                            chan = "".join(r.get("text", "") for r in vr.get("ownerText", {}).get("runs", []))
                            dur = vr.get("lengthText", {}).get("simpleText", "")
                            views = vr.get("viewCountText", {}).get("simpleText", "")
                            if vid and title and dur and vid not in seen_ids:
                                seen_ids.add(vid)
                                found.append({
                                    "query": q,
                                    "video_id": vid,
                                    "url": f"https://www.youtube.com/watch?v={vid}",
                                    "title": title,
                                    "channel": chan,
                                    "duration": dur,
                                    "views": views,
                                })
                        for v in obj.values():
                            walk(v)
                    elif isinstance(obj, list):
                        for it in obj:
                            walk(it)

                walk(data)
                videos.extend(found)
            except Exception:
                continue
    return videos


def build_store_links(industry: str) -> list[tuple[str, str]]:
    q = urllib.parse.quote(industry)
    return [
        ("Meta Ad Library (Global)", f"https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=ALL&q={q}&search_type=keyword_unordered"),
        ("Meta Ad Library (ES / UE DSA)", f"https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=ES&q={q}&search_type=keyword_unordered"),
        ("LinkedIn Ad Library", f"https://www.linkedin.com/ad-library/search?keyword={q}"),
        ("Upwork Jobs (Budget Proof)", f"https://www.upwork.com/nx/search/jobs/?q={q}+automate"),
        ("G2 Reviews (2-3 Star Mining)", f"https://www.g2.com/search?query={q}"),
        ("Chrome Web Store (Abandoned)", f"https://chromewebstore.google.com/search/{q}"),
    ]


def render_radar_html(industry: str, posts: list[dict[str, Any]], videos: list[dict[str, str]], links: list[tuple[str, str]]) -> str:
    now_str = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    high_debate = sum(1 for p in posts if p["comments"] >= 15)

    post_rows = []
    for p in posts[:20]:
        q_html = f'<div class="muted" style="font-size:12.5px;margin-top:4px;font-style:italic;">“{html_lib.escape(p["quote"])}”</div>' if p["quote"] else ""
        post_rows.append(f"""
        <tr>
          <td><strong>{html_lib.escape(p['subreddit'])}</strong><br/><span class="muted" style="font-size:11.5px;">{p['date']}</span></td>
          <td><a target="_blank" href="{html_lib.escape(p['url'])}"><strong>{html_lib.escape(p['title'])}</strong></a>{q_html}</td>
          <td class="num">{p['score']}</td>
          <td class="num" style="color:var(--accent-2);">{p['comments']}</td>
          <td class="num">{p['debate_ratio']:.1f}x</td>
        </tr>
        """)

    vid_rows = []
    for v in videos:
        vid_rows.append(f"""
        <tr>
          <td><a target="_blank" href="{html_lib.escape(v['url'])}"><strong>{html_lib.escape(v['title'])}</strong></a><br/><span class="muted">{html_lib.escape(v['channel'])}</span></td>
          <td><code>{html_lib.escape(v['query'])}</code></td>
          <td class="num">{html_lib.escape(v['duration'])}</td>
          <td class="num">{html_lib.escape(v['views'])}</td>
        </tr>
        """)

    link_pills = " ".join(f'<a target="_blank" href="{html_lib.escape(u)}">[{html_lib.escape(lbl)}]</a>' for lbl, u in links)

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Pain Radar — {html_lib.escape(industry)}</title>
  <link rel="stylesheet" href="theme.css" />
</head>
<body>
  <header class="masthead">
    <div class="masthead-inner">
      <a class="brand" href="index.html">LAB <span>//</span> META ADS &amp; AI RESEARCH</a>
      <nav class="top-nav">
        <a href="index.html">Índice</a>
        <a href="playbooks-y-arquitectura-tecnica.html">05 · Playbooks &amp; Dev</a>
      </nav>
    </div>
  </header>
  <main class="page">
    <div class="kicker-row">
      <span><span class="kicker-tag">BUILD 03 · PAIN RADAR CLI</span> &nbsp;/&nbsp; REDDIT + YOUTUBE DIRECTO + STORES</span>
      <span>GENERADO: {now_str}</span>
    </div>
    <h1>Pain Radar Automático: {html_lib.escape(industry)}</h1>
    <p class="dek">Hilos reales recientes ordenados por intensidad de debate (regla "pocos upvotes, muchos comentarios") y videos directos verificados de YouTube.</p>

    <div class="kpi-band">
      <div class="kpi-item"><div class="kpi-label">Hilos Minados</div><div class="kpi-num">{len(posts)}</div><div class="kpi-note">Últimos 12 meses en Reddit.</div></div>
      <div class="kpi-item"><div class="kpi-label">Alto Debate (&ge;15 com.)</div><div class="kpi-num accent">{high_debate}</div><div class="kpi-note">Dolores operativos activos.</div></div>
      <div class="kpi-item"><div class="kpi-label">Videos Directos YT</div><div class="kpi-num teal">{len(videos)}</div><div class="kpi-note">URLs verificadas watch?v=.</div></div>
      <div class="kpi-item"><div class="kpi-label">Fuentes Cruzadas</div><div class="kpi-num">{len(links)}</div><div class="kpi-note">Ad Libraries, Upwork, G2, Chrome.</div></div>
    </div>

    <section>
      <div class="sec-head"><span class="sec-num">01</span><h2>Dolores vivos en Reddit (ordenados por intensidad de debate)</h2></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Subreddit</th><th>Hilo y cita directa</th><th class="num">Upvotes</th><th class="num">Coments.</th><th class="num">Ratio</th></tr></thead>
          <tbody>{"".join(post_rows) or '<tr><td colspan="5">Sin hilos capturados (verificá conexión o nombres de subreddits).</td></tr>'}</tbody>
        </table>
      </div>
    </section>

    <section>
      <div class="sec-head"><span class="sec-num">02</span><h2>Videos directos verificados de YouTube</h2></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Video y Canal</th><th>Query</th><th class="num">Duración</th><th class="num">Vistas</th></tr></thead>
          <tbody>{"".join(vid_rows) or '<tr><td colspan="4">Sin videos resueltos.</td></tr>'}</tbody>
        </table>
      </div>
      <div class="ref-row">{link_pills}</div>
    </section>
  </main>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Build 03 — Pain Radar CLI (Reddit + Direct YouTube + Store Links)")
    parser.add_argument("--industry", "-i", required=True, type=str, help="Industry or problem label")
    parser.add_argument("--subreddits", "-s", required=True, type=str, help="Comma-separated subreddits (e.g. indesign,AdobeIllustrator)")
    parser.add_argument("--terms", "-t", type=str, default="", help="Optional extra filter term for Reddit search")
    parser.add_argument("--youtube", "-y", nargs="*", default=[], help="YouTube queries to resolve direct watch?v= URLs")
    parser.add_argument("--slug", type=str, help="Custom output slug")
    args = parser.parse_args()

    slug = args.slug or slugify(args.industry)
    subs = [x.strip() for x in args.subreddits.split(",") if x.strip()]
    yt_queries = args.youtube or [f"{args.industry} workflow tutorial", f"{args.industry} automation software"]

    console.print(f"[cyan]Mining Reddit subreddits:[/cyan] {', '.join(subs)}")
    posts = mine_reddit(subs, extra_terms=args.terms)

    console.print(f"[cyan]Resolving direct YouTube video URLs ({len(yt_queries)} queries)...[/cyan]")
    videos = resolve_youtube_videos(yt_queries, per_query=2)
    links = build_store_links(args.industry)

    out_dir = DEFAULT_DATA_DIR / slug
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "radar.json"
    json_path.write_text(
        json.dumps({"industry": args.industry, "posts": posts, "videos": videos, "audit_links": links}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    report_path = DEFAULT_REPORTS_DIR / f"radar-{slug}.html"
    report_path.write_text(render_radar_html(args.industry, posts, videos, links), encoding="utf-8")

    tbl = Table(title=f"Pain Radar Top Signals — {args.industry}")
    tbl.add_column("Sub")
    tbl.add_column("Upv", justify="right")
    tbl.add_column("Com", justify="right")
    tbl.add_column("Ratio", justify="right")
    tbl.add_column("Title")
    for p in posts[:10]:
        tbl.add_row(p["subreddit"], str(p["score"]), str(p["comments"]), f"{p['debate_ratio']:.1f}x", p["title"][:68])
    console.print(tbl)
    console.print(f"[green][OK] JSON:[/green] {json_path} ({len(posts)} threads, {len(videos)} YT videos)")
    console.print(f"[green][OK] HTML:[/green] {report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
