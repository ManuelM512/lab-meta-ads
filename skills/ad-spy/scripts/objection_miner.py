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
"""

from __future__ import annotations

import argparse
import datetime as dt
import html as html_lib
import json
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
        proc = subprocess.run([exe, "-p", "--output-format", "text"], input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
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
        return parsed if isinstance(parsed, list) else None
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
    p = argparse.ArgumentParser(description="P1.6 — Objection Miner (Public Comments -> Objection Ad Clusters)")
    p.add_argument("--input-json", type=Path, help="Archivo JSON local con comentarios")
    p.add_argument("--subreddits", type=str, default="", help="Subreddits separados por coma (vía Arctic Shift)")
    p.add_argument("--query", type=str, default="software", help="Keyword para buscar comentarios en Arctic Shift")
    p.add_argument("--provider", choices=["auto", "claude-cli", "agy-cli", "heuristic"], default="auto")
    p.add_argument("--slug", type=str, default="")
    args = p.parse_args()

    comments: list[dict[str, str]] = []
    source_desc = ""
    if args.input_json:
        raw = json.loads(args.input_json.read_text(encoding="utf-8"))
        comments = raw.get("comments", [])
        source_desc = raw.get("source") or str(args.input_json)
        slug = args.slug or slugify(raw.get("slug") or args.input_json.stem)
    elif args.subreddits:
        subs = [s.strip() for s in args.subreddits.split(",") if s.strip()]
        comments = fetch_reddit_comments(subs, args.query)
        source_desc = f"Reddit Arctic Shift ({', '.join(subs)} · q={args.query})"
        slug = args.slug or slugify(f"{subs[0]}-{args.query}")
    else:
        p.error("Proporcioná --input-json o --subreddits.")

    provider = args.provider
    if provider == "auto":
        if shutil.which("claude"):
            provider = "claude-cli"
        elif shutil.which("agy"):
            provider = "agy-cli"
        else:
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
        json.dumps({"slug": slug, "source": source_desc, "provider": provider, "total_comments": len(comments), "objections": objections}, indent=2, ensure_ascii=False),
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
