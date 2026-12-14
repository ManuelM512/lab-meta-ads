#!/usr/bin/env python3
"""Imágenes de anuncio del infoproducto (M5-P2).

Plantillas HTML sobrias (portada, checklist, texto) capturadas a PNG con Playwright (opcional).
Sin Chromium quedan la plantilla HTML y el activo en estado `pendiente_render` (nunca `error`).

API pública:
    render_html(kind, size, texts, info_cfg) -> str
    png_size(path) -> (ancho, alto)
    render_assets(conn, offer_id, info_cfg, out_dir) -> list[int]      # ids de info_assets

Cada imagen es un activo `kind='ad_image'` con `asset_code` `A<id>` y pasa por `aprobar_pieza`, atada al hash del
contenido (el PNG, o la plantilla HTML mientras esté pendiente de render). El texto dentro de la imagen pasa por
compliance_lint como los textos de anuncio. Las imágenes no se generan con IA: no aplica la etiqueta "AI info".

CLI: --db P --offer OFFER_ID [--out DIR]
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sqlite3
import struct
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import approvals  # noqa: E402
import compliance_lint  # noqa: E402
from common import now_iso  # noqa: E402
from info_config import load_info_config, val  # noqa: E402

KINDS = ("portada", "checklist", "texto")
_DEFAULT_SIZES = [[1440, 1800], [1440, 1440], [1440, 2560]]
_PNG_SIG = b"\x89PNG\r\n\x1a\n"
_MAX_BULLETS = 5
_STATUS_PENDING_RENDER = "pendiente_render"


def _e(x: Any) -> str:
    return html.escape(str(x if x is not None else ""), quote=True)


def _j(raw: Any, default: Any) -> Any:
    if raw in (None, ""):
        return default
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def _sizes(info_cfg: dict) -> list[tuple[int, int]]:
    raw = val(info_cfg, "offer.image_sizes", _DEFAULT_SIZES) or _DEFAULT_SIZES
    out = []
    for s in raw:
        try:
            out.append((int(s[0]), int(s[1])))
        except (TypeError, ValueError, IndexError):
            continue
    return out or [(w, h) for w, h in _DEFAULT_SIZES]


def _zone(info_cfg: dict) -> tuple[int, int]:
    return int(val(info_cfg, "offer.safe_zone_top_px", 250)), int(val(info_cfg, "offer.safe_zone_bottom_px", 340))


def _is_story(size: tuple[int, int]) -> bool:
    return size[1] / max(1, size[0]) >= 1.7


# --------------------------------------------------------------------------- HTML

_CSS = """
:root{--k:1;--ink:#1A1816;--paper:#FFFBF5;--accent:#990F3D;--teal:#0D7680;--mute:#6b645c}
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:%(w)dpx;height:%(h)dpx;overflow:hidden;background:var(--paper);color:var(--ink);
  font-family:Georgia,'Times New Roman',serif}
.frame{width:%(w)dpx;height:%(h)dpx;display:flex;flex-direction:column;justify-content:center;
  padding:%(pt)dpx 110px %(pb)dpx;border-top:14px solid var(--accent)}
.eyebrow{font-family:Consolas,'Courier New',monospace;font-size:calc(var(--k)*34px);letter-spacing:.14em;
  text-transform:uppercase;color:var(--accent);margin-bottom:calc(var(--k)*28px)}
h1{font-size:calc(var(--k)*108px);line-height:1.08;font-weight:700;letter-spacing:-.01em}
h1.big{font-size:calc(var(--k)*132px)}
ul{list-style:none;margin-top:calc(var(--k)*48px);border-top:3px solid var(--ink)}
li{font-size:calc(var(--k)*50px);line-height:1.25;padding:calc(var(--k)*22px) 0;border-bottom:1px solid #d8d0c4}
li .n{font-family:Consolas,'Courier New',monospace;color:var(--accent);margin-right:26px}
li .box{display:inline-block;width:calc(var(--k)*40px);height:calc(var(--k)*40px);border:3px solid var(--teal);
  border-radius:2px;margin-right:28px;vertical-align:-4px}
.price{font-family:Consolas,'Courier New',monospace;font-size:calc(var(--k)*64px);color:var(--teal);
  margin-top:calc(var(--k)*40px);font-variant-numeric:tabular-nums}
.sheets{position:relative;height:calc(var(--k)*300px);margin-top:calc(var(--k)*50px)}
.sheet{position:absolute;top:0;width:420px;height:calc(var(--k)*290px);background:#fff;border:2px solid var(--ink);
  border-radius:2px;background-image:repeating-linear-gradient(#fff 0,#fff 34px,#e4ddd1 34px,#e4ddd1 36px)}
.sheet.s1{left:0;border-color:var(--mute)}.sheet.s2{left:150px;top:18px}.sheet.s3{left:300px;top:36px;border-color:var(--accent)}
.sheet:before{content:"";position:absolute;left:20px;top:20px;width:120px;height:12px;background:var(--accent)}
.rule{width:180px;border-top:6px solid var(--accent);margin-bottom:calc(var(--k)*40px)}
"""


def render_html(kind: str, size: tuple[int, int], texts: dict, info_cfg: dict) -> str:
    """Plantilla HTML autocontenida (sin recursos externos). Todo el texto va escapado."""
    if kind not in KINDS:
        raise ValueError(f"plantilla desconocida: {kind}")
    w, h = int(size[0]), int(size[1])
    top, bottom = _zone(info_cfg)
    story = _is_story((w, h))
    pt, pb = (top, bottom) if story else (110, 110)
    title = _e(texts.get("title") or "")
    headline = _e(texts.get("headline") or texts.get("title") or "")
    bullets = [str(b) for b in (texts.get("bullets") or [])][:_MAX_BULLETS + 1]
    price = str(texts.get("price") or "") if val(info_cfg, "offer.price_in_image", False) else ""
    price_html = f'<p class="price" data-crit>{_e(price)}</p>' if price else ""
    if kind == "portada":
        lis = "".join(f'<li data-crit><span class="n">{i:02d}</span>{_e(b)}</li>' for i, b in enumerate(bullets, 1))
        body = (f'<p class="eyebrow" data-crit>Guía práctica</p><h1 data-crit>{title}</h1>'
                f'<ul>{lis}</ul><div class="sheets"><div class="sheet s1"></div><div class="sheet s2"></div>'
                f'<div class="sheet s3"></div></div>{price_html}')
    elif kind == "checklist":
        lis = "".join(f'<li data-crit><span class="box"></span>{_e(b)}</li>' for b in bullets)
        body = (f'<p class="eyebrow" data-crit>Vista previa de la lista</p><h1 data-crit>{title}</h1>'
                f'<ul>{lis}</ul>{price_html}')
    else:
        body = f'<div class="rule"></div><h1 class="big" data-crit>{headline}</h1>{price_html}'
    css = _CSS % {"w": w, "h": h, "pt": pt, "pb": pb}
    return (f'<!DOCTYPE html>\n<html lang="es"><head><meta charset="utf-8"><title>{title}</title>'
            f'<style>{css}</style></head><body><div class="frame" id="frame" data-kind="{_e(kind)}">{body}</div>'
            "</body></html>\n")


# --------------------------------------------------------------------------- PNG

def png_size(path: Any) -> tuple[int, int]:
    """(ancho, alto) leído de la cabecera IHDR."""
    with open(path, "rb") as fh:
        head = fh.read(24)
    if len(head) < 24 or head[:8] != _PNG_SIG or head[12:16] != b"IHDR":
        raise ValueError(f"no es un PNG válido: {path}")
    return struct.unpack(">II", head[16:24])


_FIT_JS = """([top, bottom]) => {
  const frame = document.getElementById('frame');
  const crit = Array.from(document.querySelectorAll('[data-crit]'));
  const H = window.innerHeight, W = window.innerWidth;
  const bad = () => crit.some(e => { const r = e.getBoundingClientRect();
    return r.top < top || r.bottom > H - bottom || r.left < 40 || r.right > W - 40; });
  let adjusted = false;
  if (bad()) { frame.style.paddingTop = top + 'px'; frame.style.paddingBottom = bottom + 'px'; adjusted = true; }
  let k = 1;
  for (let i = 0; i < 12 && bad(); i++) { k *= 0.92; document.documentElement.style.setProperty('--k', k); }
  return {ok: !bad(), adjusted: adjusted, scale: k,
          rects: crit.map(e => { const r = e.getBoundingClientRect(); return [Math.round(r.top), Math.round(r.bottom)]; })};
}"""


def _sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _capture(jobs: list[dict], info_cfg: dict) -> dict[str, dict]:
    """Captura PNG de cada trabajo. Devuelve {asset_code: {"ok", "error", "safe"}}. Nunca lanza."""
    result: dict[str, dict] = {}
    if not jobs:
        return result
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        return {j["code"]: {"ok": False, "error": f"playwright no disponible ({type(exc).__name__})"} for j in jobs}
    top, bottom = _zone(info_cfg)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                for j in jobs:
                    try:
                        page = browser.new_page()
                        try:
                            page.set_viewport_size({"width": j["w"], "height": j["h"]})
                            page.set_content(j["html"], wait_until="load")
                            zone = [top, bottom] if _is_story((j["w"], j["h"])) else [0, 0]
                            fit = page.evaluate(_FIT_JS, zone)
                            page.screenshot(path=str(j["png"]), full_page=False)
                        finally:
                            page.close()
                        result[j["code"]] = {"ok": True, "safe": fit}
                    except Exception as exc:  # noqa: BLE001
                        result[j["code"]] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:200]}
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001
        msg = f"Chromium no disponible ({type(exc).__name__})"
        for j in jobs:
            result.setdefault(j["code"], {"ok": False, "error": msg})
    return result


# --------------------------------------------------------------------------- contenido

def _lint(texts: dict) -> dict:
    """Linter sobre cada cadena visible en la imagen. -> {"ok","rules","warnings"}."""
    pieces = [texts.get("title"), texts.get("headline"), texts.get("price")] + list(texts.get("bullets") or [])
    rules: list[str] = []
    warns: list[str] = []
    for t in pieces:
        if not t:
            continue
        res = compliance_lint.lint_text(str(t), proof_strict=True)
        rules += [v["rule_id"] for v in res["violations"] if v["severity"] == "block"]
        warns += [v["rule_id"] for v in res["violations"] if v["severity"] != "block"]
    return {"ok": not rules, "rules": sorted(set(rules)), "warnings": sorted(set(warns))}


def _clean(x: Any) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", str(x or ""))).strip()


def _usable_claims(conn: sqlite3.Connection, offer_id: int) -> list[dict]:
    """Promesas de la oferta aprobadas o pendientes (las rechazadas no salen en imagen)."""
    out = []
    for r in conn.execute("SELECT id, kind, text FROM info_claims WHERE offer_id=? ORDER BY id", (offer_id,)):
        snap = {"text": r["text"], "kind": r["kind"], "offer_id": offer_id}
        st = conn.execute("SELECT status FROM approvals WHERE subject_type='claim' AND subject_id=? AND "
                          "gate='aprobar_promesa' AND snapshot_sha256=?", (r["id"], approvals.content_hash(snap))).fetchone()
        if st and st[0] == "rechazado":
            continue
        out.append({"kind": r["kind"], "text": _clean(r["text"])})
    return out


def _texts_for(kind: str, offer: dict, oj: dict, claims: list[dict], info_cfg: dict) -> dict:
    name = _clean(oj.get("product_name")) or "Guía"
    includes = [_clean(x) for x in (oj.get("includes") or []) if _clean(x)][:_MAX_BULLETS]
    promise = next((c["text"] for c in claims if c["kind"] == "promesa"), "")
    texts: dict[str, Any] = {"title": name}
    if kind in ("portada", "checklist"):
        texts["bullets"] = includes or [c["text"] for c in claims if c["kind"] != "garantia"][:_MAX_BULLETS]
    else:
        texts["headline"] = promise or name
    if val(info_cfg, "offer.price_in_image", False) and offer.get("price") is not None:
        texts["price"] = f"{float(offer['price']):.2f} {offer.get('currency') or ''}".strip()
    return texts


def _snapshot(row: dict) -> dict:
    # Misma forma que info_offer._asset_snapshot: así info_kit y la sincronización ven el mismo hash.
    return {"asset_code": row["asset_code"], "text_json": _j(row["text_json"], {}), "sha256": row["sha256"]}


# --------------------------------------------------------------------------- orquestación

def render_assets(conn: sqlite3.Connection, offer_id: int, info_cfg: dict | None, out_dir: Any) -> list[int]:
    """Crea (idempotente) las imágenes de la oferta, las captura si hay Chromium y pide su aprobación.

    Devuelve los ids de info_assets de las imágenes vigentes de la oferta."""
    info_cfg = info_cfg or load_info_config()
    offer = conn.execute("SELECT * FROM info_offers WHERE id=?", (offer_id,)).fetchone()
    if offer is None:
        raise ValueError(f"oferta inexistente: {offer_id}")
    offer = dict(offer)
    oj = _j(offer.get("offer_json"), {})
    niche = offer.get("niche_slug") or ""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    claims = _usable_claims(conn, offer_id)
    sizes = _sizes(info_cfg)

    jobs: list[dict] = []
    ids: list[int] = []
    for i, kind in enumerate(KINDS):
        w, h = sizes[i % len(sizes)]
        variant = f"{kind}-{w}x{h}"
        texts = _texts_for(kind, offer, oj, claims, info_cfg)
        tj = json.dumps(texts, ensure_ascii=False, sort_keys=True)
        row = conn.execute("SELECT * FROM info_assets WHERE offer_id=? AND kind='ad_image' AND variant=? AND text_json=?",
                           (offer_id, variant, tj)).fetchone()
        if row is None:
            # el contenido cambió: las versiones previas sin aprobar dejan de ser vigentes
            conn.execute("UPDATE info_assets SET status='reemplazada' WHERE offer_id=? AND kind='ad_image' AND variant=? "
                         "AND status IN ('borrador','pendiente_render','bloqueada_lint','rechazado')", (offer_id, variant))
            lint = _lint(texts)
            html_doc = render_html(kind, (w, h), texts, info_cfg)
            cur = conn.execute(
                "INSERT INTO info_assets(offer_id, kind, variant, sha256, text_json, spec_json, lint_json, status, created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (offer_id, "ad_image", variant, hashlib.sha256(html_doc.encode("utf-8")).hexdigest(), tj,
                 json.dumps({"w": w, "h": h, "template": kind}, ensure_ascii=False),
                 json.dumps(lint, ensure_ascii=False), "bloqueada_lint" if not lint["ok"] else "borrador", now_iso()))
            aid = int(cur.lastrowid)
            conn.execute("UPDATE info_assets SET asset_code=? WHERE id=?", (f"A{aid}", aid))
            conn.commit()
            row = conn.execute("SELECT * FROM info_assets WHERE id=?", (aid,)).fetchone()
            fresh = True
        else:
            fresh = False
        row = dict(row)
        ids.append(row["id"])
        if row["status"] in ("bloqueada_lint", "reemplazada"):
            continue
        spec = _j(row["spec_json"], {})
        html_path = out / f"{row['asset_code']}.html"
        png_path = out / f"{row['asset_code']}.png"
        html_doc = render_html(kind, (w, h), texts, info_cfg)
        html_path.write_text(html_doc, encoding="utf-8")
        needs = fresh or row["status"] == _STATUS_PENDING_RENDER or not png_path.exists()
        if needs:
            jobs.append({"code": row["asset_code"], "id": row["id"], "html": html_doc, "w": w, "h": h,
                         "png": png_path, "html_path": html_path, "spec": spec, "row": row, "sha_html":
                         hashlib.sha256(html_doc.encode("utf-8")).hexdigest()})

    captured = _capture(jobs, info_cfg)
    for j in jobs:
        res = captured.get(j["code"], {"ok": False, "error": "sin resultado de captura"})
        spec = dict(j["spec"])
        spec["html_path"] = str(j["html_path"])
        if res["ok"] and j["png"].exists():
            safe = res.get("safe") or {}
            spec.update({"png_path": str(j["png"]), "safe_zone_ok": bool(safe.get("ok")),
                         "safe_zone_adjusted": bool(safe.get("adjusted")), "text_scale": safe.get("scale")})
            spec.pop("render_note", None)
            if not safe.get("ok"):
                lint = _j(j["row"]["lint_json"], {})
                lint.update({"ok": False, "rules": sorted(set(lint.get("rules", [])) | {"safe_zone"})})
                conn.execute("UPDATE info_assets SET status='bloqueada_lint', lint_json=?, spec_json=?, path=? WHERE id=?",
                             (json.dumps(lint, ensure_ascii=False), json.dumps(spec, ensure_ascii=False),
                              str(j["png"]), j["id"]))
            else:
                conn.execute("UPDATE info_assets SET status='borrador', path=?, sha256=?, spec_json=? WHERE id=?",
                             (str(j["png"]), _sha_file(j["png"]), json.dumps(spec, ensure_ascii=False), j["id"]))
        else:
            spec["render_note"] = res.get("error") or "sin render"
            conn.execute("UPDATE info_assets SET status=?, path=?, sha256=?, spec_json=? WHERE id=?",
                         (_STATUS_PENDING_RENDER, str(j["html_path"]), j["sha_html"],
                          json.dumps(spec, ensure_ascii=False), j["id"]))
    conn.commit()

    # Aprobaciones: solo para imágenes ya renderizadas (lo que la persona ve es el PNG que se aprueba).
    for aid in ids:
        a = dict(conn.execute("SELECT * FROM info_assets WHERE id=?", (aid,)).fetchone())
        if a["status"] not in ("borrador", "aprobado", "rechazado"):
            continue
        spec = _j(a["spec_json"], {})
        if not spec.get("png_path"):
            continue
        snap = _snapshot(a)
        approvals.request(conn, niche, "asset", aid, "aprobar_pieza", snap)
        st = conn.execute("SELECT status FROM approvals WHERE subject_type='asset' AND subject_id=? AND "
                          "gate='aprobar_pieza' AND snapshot_sha256=?", (aid, approvals.content_hash(snap))).fetchone()
        state = st[0] if st else "pendiente"
        new = {"aprobado": "aprobado", "rechazado": "rechazado"}.get(state, "borrador")
        if new != a["status"]:
            conn.execute("UPDATE info_assets SET status=? WHERE id=?", (new, aid))
    conn.commit()
    return ids


# --------------------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    import intel_db

    ap = argparse.ArgumentParser(description="Imágenes de anuncio del infoproducto")
    ap.add_argument("--db")
    ap.add_argument("--offer", type=int, required=True, metavar="OFFER_ID")
    ap.add_argument("--out", default=str(HERE / "info-assets"))
    args = ap.parse_args(argv)
    conn = intel_db.connect(args.db) if args.db else intel_db.connect()
    try:
        ids = render_assets(conn, args.offer, load_info_config(), Path(args.out) / str(args.offer))
        for r in conn.execute(f"SELECT asset_code, variant, status FROM info_assets WHERE id IN ({','.join('?' * len(ids))})", ids):
            print(f"{r['asset_code']}  {r['variant']}  {r['status']}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
