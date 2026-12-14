#!/usr/bin/env python3
"""Utilidades compartidas de Build 08 (opportunity machine).

API publica estable:
    REPO_ROOT, DEFAULT_CONFIG
    slugify(text) -> str
    now_iso() -> str                       (UTC, segundos, sufijo +00:00)
    load_config(path=None) -> dict         (defaults + machine.config.json + override parcial)
    data_dir(slug) -> Path                 (REPO_ROOT/intel-data/<slug>/, se crea)
    esc(value) -> str                      (HTML-escape; None -> "")
    Raw(str)                               (marca HTML ya escapado para table()/kpi_band())
    kpi_band(items) -> str
    table(headers, rows, numeric_cols=()) -> str
    note_box(text, tone="", label="") -> str
    render_page(title, kicker, dek, sections, nav=None) -> str
    write_report(name, html, reports_dir=None) -> Path
"""

from __future__ import annotations

import copy
import datetime as dt
import html as html_lib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Iterable, Sequence

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = Path(__file__).resolve().parent / "machine.config.json"

# Seccion 5 y 6 de notas/decisiones-y-plan-maquina-2026-12-13.md
DEFAULT_CONFIG: dict[str, Any] = {
    "persistent_days": 60,
    "min_persistent_competitors": 3,
    "test_budget_usd": [100, 300],
    "test_window_hours": 48,
    "ctr_min_pct": 1.2,
    "hook_rate_min_pct": 25,
    "quiz_completion_min_pct": 20,
    "deposit_rate_min_pct": 5,
    "min_presales": 2,
    "ltv_cpa_min": 3,
    "min_clicks_decide": 100,
    "score_attack": 65,
    "score_investigate": 45,
    "score_weights": {
        "demand": 30,
        "scaling": 15,
        "headroom": 15,
        "pain": 15,
        "offer_gap": 15,
        "confidence": 10,
    },
}


def slugify(text: str) -> str:
    """Minusculas ASCII con guiones; sin acentos. Vacio -> 'x'."""
    norm = unicodedata.normalize("NFKD", str(text or ""))
    norm = "".join(c for c in norm if not unicodedata.combining(c)).lower()
    norm = re.sub(r"[^a-z0-9]+", "-", norm).strip("-")
    return norm or "x"


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def _merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = copy.deepcopy(v)
    return base


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """Defaults de la spec, sobrescritos por el JSON (``machine.config.json`` junto al script
    si ``path`` es None). Override parcial: claves ausentes conservan el default; los dicts
    (``score_weights``) se fusionan clave a clave. Archivo inexistente o invalido -> defaults."""
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    p = Path(path) if path else CONFIG_PATH
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                _merge(cfg, data)
        except (OSError, ValueError):
            pass
    return cfg


def norm_fraction(value: Any, name: str) -> tuple[float | None, str | None]:
    """Normaliza una proporcion (margen, tasa de cierre...) a fracción 0–1.

    Devuelve ``(fraccion, aviso)``. ``None`` entra y sale como ``(None, None)``.
    Un valor en (1, 100] se interpreta como porcentaje, se divide por 100 y
    devuelve un aviso. Fuera de (0, 100] lanza ``ValueError`` (``name`` en el mensaje).
    """
    if value is None:
        return None, None
    m = float(value)
    if not 0 < m <= 100:
        raise ValueError(f"{name} fuera de rango (0, 100]: {value!r}")
    if m > 1:
        return m / 100.0, f"{name}={value!r} interpretado como porcentaje ({m / 100.0:.4g})"
    return m, None


def norm_margin(value: Any) -> tuple[float | None, str | None]:
    """``norm_fraction`` para ``margin_pct`` (misma firma y mensajes de siempre)."""
    return norm_fraction(value, "margin_pct")


def data_dir(slug: str) -> Path:
    """``REPO_ROOT/intel-data/<slug>/`` (creado). El slug se pasa por slugify."""
    d = REPO_ROOT / "intel-data" / slugify(slug)
    d.mkdir(parents=True, exist_ok=True)
    return d


# --------------------------------------------------------------------------- HTML

class Raw(str):
    """Cadena HTML ya segura: ``esc`` no la vuelve a escapar."""


def esc(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, Raw):
        return str(value)
    return html_lib.escape(str(value), quote=True)


def kpi_band(items: Sequence[dict[str, Any]]) -> str:
    """items: ``{"label", "value", "note"?, "tone"?}`` con tone en '', 'accent', 'teal', 'warn'."""
    cells = []
    for it in items:
        tone = it.get("tone") or ""
        if tone not in ("", "accent", "teal", "warn"):
            tone = ""
        cls = f"kpi-num {tone}".strip()
        note = f'<div class="kpi-note">{esc(it.get("note"))}</div>' if it.get("note") else ""
        cells.append(
            f'<div class="kpi-item"><div class="kpi-label">{esc(it.get("label"))}</div>'
            f'<div class="{cls}">{esc(it.get("value"))}</div>{note}</div>'
        )
    return f'<div class="kpi-band">{"".join(cells)}</div>'


def table(headers: Sequence[Any], rows: Iterable[Sequence[Any]], numeric_cols: Iterable[int] = ()) -> str:
    """Tabla ``table-wrap``. Celdas se escapan salvo que sean ``Raw``. ``numeric_cols`` = indices
    0-based alineados a la derecha (clase ``num``)."""
    num = set(numeric_cols)
    head = "".join(f'<th class="num">{esc(h)}</th>' if i in num else f"<th>{esc(h)}</th>" for i, h in enumerate(headers))
    body = []
    for row in rows:
        tds = "".join(f'<td class="num">{esc(c)}</td>' if i in num else f"<td>{esc(c)}</td>" for i, c in enumerate(row))
        body.append(f"<tr>{tds}</tr>")
    if not body:
        body.append(f'<tr><td colspan="{max(len(headers), 1)}" class="muted">Sin datos.</td></tr>')
    return f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def note_box(text: Any, tone: str = "", label: str = "") -> str:
    """Caja de nota; tone '', 'teal' o 'warn'."""
    cls = "note-box" + (f" {tone}" if tone in ("teal", "warn") else "")
    lbl = f'<strong class="lbl">{esc(label)}</strong> ' if label else ""
    return f'<div class="{cls}">{lbl}{esc(text)}</div>'


def render_page(
    title: str,
    kicker: str,
    dek: str,
    sections: Sequence[dict[str, str]],
    nav: Sequence[tuple[str, str]] | None = None,
) -> str:
    """Pagina completa estilo Monograph. ``sections``: ``{"num": "01", "title": ..., "html": ...}``
    (``html`` se inserta tal cual; escapar con ``esc`` antes). ``nav``: lista de (etiqueta, href)."""
    nav_html = "".join(f'<a href="{esc(h)}">{esc(l)}</a>' for l, h in (nav or [("Indice", "index.html")]))
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    secs = "".join(
        f'<section><div class="sec-head"><span class="sec-num">{esc(s.get("num", ""))}</span>'
        f'<h2>{esc(s.get("title", ""))}</h2></div>{s.get("html", "")}</section>'
        for s in sections
    )
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{esc(title)}</title>
  <link rel="stylesheet" href="theme.css" />
</head>
<body>
  <header class="masthead">
    <div class="masthead-inner">
      <a class="brand" href="index.html">LAB <span>//</span> META ADS &amp; AI RESEARCH</a>
      <nav class="top-nav">{nav_html}</nav>
    </div>
  </header>
  <main class="page">
    <div class="kicker-row">
      <span><span class="kicker-tag">{esc(kicker)}</span></span>
      <span>GENERADO: {stamp}</span>
    </div>
    <h1>{esc(title)}</h1>
    <p class="dek">{esc(dek)}</p>
    {secs}
  </main>
</body>
</html>
"""


def write_report(name: str, html: str, reports_dir: str | Path | None = None) -> Path:
    """Escribe ``reportes/<name>.html`` (UTF-8). ``name`` sin extension ni rutas."""
    base = Path(str(name)).name
    if base.lower().endswith(".html"):
        base = base[:-5]
    out_dir = Path(reports_dir) if reports_dir else REPO_ROOT / "reportes"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{base}.html"
    out.write_text(html, encoding="utf-8")
    return out
